"""
Enrichment Runner - Phase 3
Processes all professors in batches, saves progress incrementally.
Outputs:
  citation_data/enriched_researchers_v2.json
  citation_data/phd_students_database.json
  citation_data/enrichment_log.json
"""

import json
import time
import logging
import os
import re
from pathlib import Path
from datetime import datetime
from typing import Optional

from professor_enricher import (
    enrich_professor,
    s2_search_author,
    s2_get_author_papers,
    s2_get_author_details,
    _keyword_similarity,
    _is_recent,
    guess_email,
    INTEREST_KEYWORDS,
    _s2_get,
    S2_RATE_LIMIT,
)

# ── Configuration ─────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
CITATION_DIR = BASE_DIR / "citation_data"

INPUT_ENRICHED  = CITATION_DIR / "enriched_researchers.json"
INPUT_SEMANTIC  = CITATION_DIR / "semantic_ranked_researchers_v2.json"
OUTPUT_ENRICHED = CITATION_DIR / "enriched_researchers_v2.json"
OUTPUT_STUDENTS = CITATION_DIR / "phd_students_database.json"
OUTPUT_LOG      = CITATION_DIR / "enrichment_log.json"

BATCH_SIZE = 5
TOP_N      = 15   # process top N professors fully

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S"
)
log = logging.getLogger(__name__)

# ── Load / merge source data ───────────────────────────────────────────────────

def load_source_data():
    """Merge enriched + semantic data into a unified professor list."""
    enriched_data = {}
    if INPUT_ENRICHED.exists():
        enriched_data = json.loads(INPUT_ENRICHED.read_text())

    semantic_data = {}
    if INPUT_SEMANTIC.exists():
        semantic_data = json.loads(INPUT_SEMANTIC.read_text())

    # Build lookup tables
    enriched_lookup = {}
    for r in enriched_data.get("enriched_researchers", []):
        enriched_lookup[r["name"].lower()] = r

    semantic_lookup = {}
    for r in semantic_data.get("researchers", []):
        semantic_lookup[r["name"].lower()] = r

    # Combined ordered list (semantic rank first, then enriched-only)
    all_names_ordered = []
    seen = set()
    for r in semantic_data.get("researchers", []):
        n = r["name"].lower()
        if n not in seen:
            all_names_ordered.append(n)
            seen.add(n)
    for r in enriched_data.get("enriched_researchers", []):
        n = r["name"].lower()
        if n not in seen:
            all_names_ordered.append(n)
            seen.add(n)

    professors = []
    for name_lower in all_names_ordered:
        sem = semantic_lookup.get(name_lower, {})
        enr = enriched_lookup.get(name_lower, {})
        name = sem.get("name") or enr.get("name") or name_lower
        institution = sem.get("institution") or enr.get("institution", "Unknown")
        s2_id = sem.get("s2_author_id") or enr.get("s2_author_id")

        prof = {
            "name": name,
            "institution": institution,
            "s2_author_id": s2_id,
            "rank": sem.get("rank") or enr.get("rank"),
            "semantic_score": sem.get("semantic_score") or enr.get("score", 0),
            "avg_similarity": sem.get("avg_similarity", 0),
            "research_areas": sem.get("research_areas") or enr.get("research_areas", []),
            "citation_count": sem.get("citation_count") or enr.get("citation_count", 0),
            "h_index": sem.get("h_index") or enr.get("s2_h_index"),
            "s2_citation_count": sem.get("s2_citation_count") or enr.get("s2_citation_count"),
            "s2_paper_count": enr.get("s2_paper_count"),
            "top_papers": sem.get("top_papers", []),
            "phd_students": enr.get("phd_students", []),
            "phd_student_count": enr.get("phd_student_count", 0),
            "why_valuable": sem.get("why_relevant") or enr.get("why_valuable", ""),
            "email": enr.get("email"),
            "lab_name": enr.get("lab_name"),
            "lab_url": enr.get("lab_url"),
            "s2_enriched": enr.get("s2_enriched", False),
            "enriched_at": enr.get("enriched_at"),
        }
        professors.append(prof)

    return professors


def load_existing_output() -> dict:
    """Load previously saved v2 output (for resume)."""
    if OUTPUT_ENRICHED.exists():
        try:
            return json.loads(OUTPUT_ENRICHED.read_text())
        except Exception:
            pass
    return {"enriched_researchers": [], "run_at": None}


def load_log() -> dict:
    """Load existing enrichment log."""
    if OUTPUT_LOG.exists():
        try:
            return json.loads(OUTPUT_LOG.read_text())
        except Exception:
            pass
    return {"processed": [], "entries": []}


def save_output(professors: list, run_at: str):
    """Save enriched researchers v2."""
    data = {
        "papers_analyzed": 90,
        "total_citations": sum(p.get("citation_count", 0) for p in professors),
        "enriched_count": len(professors),
        "total_researchers": len(professors),
        "run_at": run_at,
        "enriched_researchers": professors
    }
    OUTPUT_ENRICHED.write_text(json.dumps(data, indent=2))
    log.info("Saved %d professors to %s", len(professors), OUTPUT_ENRICHED)


def save_log(log_data: dict):
    OUTPUT_LOG.write_text(json.dumps(log_data, indent=2))


# ── PhD-student-to-outreach assessment ───────────────────────────────────────

def assess_student_for_outreach(student: dict, advisor_name: str, advisor_institution: str) -> dict:
    """Build a standardised student record for the database."""
    name = student.get("name", "")
    s2_id = student.get("s2_author_id")

    # Try to get more info from S2 if available but not yet fetched
    recent_papers = student.get("recent_papers", [])
    if s2_id and not recent_papers:
        import time as _t
        _t.sleep(S2_RATE_LIMIT)
        papers = s2_get_author_papers(s2_id)
        recent_papers = [
            {"title": p.get("title"), "year": p.get("year"), "citations": p.get("citationCount", 0)}
            for p in papers if (p.get("year") or 0) >= 2023
        ][:5]
        is_active = _is_recent(papers)
        # Recompute similarity
        all_text = " ".join([name, " ".join(p.get("title", "") for p in papers[:10])])
        sim = _keyword_similarity(all_text)
    else:
        is_active = student.get("is_active", True)
        sim = student.get("semantic_similarity", 0.0)
        if not sim:
            all_text = name + " " + student.get("research_area", "")
            sim = _keyword_similarity(all_text)

    sim = round(float(sim), 4)
    recommended = sim >= 0.35 and is_active

    # Build email if not present
    email = student.get("email")
    if not email and advisor_institution and advisor_institution != "Unknown":
        email = guess_email(name, advisor_institution)

    return {
        "name": name,
        "advisor": advisor_name,
        "institution": advisor_institution,
        "email": email,
        "website": student.get("website"),
        "s2_author_id": s2_id,
        "s2_url": f"https://www.semanticscholar.org/author/{s2_id}" if s2_id else None,
        "research_areas": [student.get("research_area", "")] if student.get("research_area") else [],
        "h_index": student.get("h_index", 0),
        "citation_count": student.get("citation_count", 0),
        "is_active": is_active,
        "recent_papers": recent_papers,
        "semantic_similarity_to_corpus": sim,
        "recommended_for_outreach": recommended,
        "confidence": student.get("confidence", "medium"),
        "source": student.get("source", "s2"),
    }


# ── S2-only enrichment (for professors without a homepage) ────────────────────

def s2_only_enrich(professor: dict, log_entries: list) -> dict:
    """
    When no homepage is available, still enrich:
    - S2 profile data (affiliation, h-index)
    - Co-author-based PhD student detection
    - Email guess from institution
    """
    name = professor.get("name", "Unknown")
    log.info("  S2-only enrichment for %s", name)

    s2_id = professor.get("s2_author_id")
    institution = professor.get("institution", "Unknown")

    # Search S2 if no ID
    if not s2_id:
        s2_detail = s2_search_author(name)
        if s2_detail:
            s2_id = s2_detail.get("authorId")
            professor["s2_author_id"] = s2_id
            affiliations = s2_detail.get("affiliations", [])
            if affiliations and institution in ("Unknown", "", None):
                institution = affiliations[0] if isinstance(affiliations[0], str) \
                    else affiliations[0].get("name", institution)
                professor["institution"] = institution
            professor["s2_h_index"] = s2_detail.get("hIndex")
            professor["s2_citation_count"] = s2_detail.get("citationCount")
            professor["s2_paper_count"] = s2_detail.get("paperCount")
            log.info("    Found S2 ID: %s, institution: %s", s2_id, institution)
    else:
        s2_detail = s2_get_author_details(s2_id)
        if s2_detail:
            affiliations = s2_detail.get("affiliations", [])
            if affiliations and institution in ("Unknown", "", None):
                institution = affiliations[0] if isinstance(affiliations[0], str) \
                    else affiliations[0].get("name", institution)
                professor["institution"] = institution
            professor["s2_h_index"] = s2_detail.get("hIndex")
            professor["s2_citation_count"] = s2_detail.get("citationCount")
            professor["s2_paper_count"] = s2_detail.get("paperCount")

    # Set email if missing
    if not professor.get("email"):
        professor["email"] = guess_email(name, institution)

    # Find PhD student candidates via co-author analysis (if we have S2 ID)
    existing_students = professor.get("phd_students", [])
    existing_names = {s.get("name", "").lower() for s in existing_students}

    if s2_id and len(existing_students) < 3:
        papers = s2_get_author_papers(s2_id, limit=30)
        # Find frequent co-authors (proxy for students)
        coauthor_counts = {}
        coauthor_info = {}
        for paper in papers:
            yr = paper.get("year") or 0
            if yr < 2021:
                continue
            for author in paper.get("authors", []):
                aid = author.get("authorId")
                aname = author.get("name", "")
                if not aid or aname.lower() == name.lower():
                    continue
                coauthor_counts[aid] = coauthor_counts.get(aid, 0) + 1
                coauthor_info[aid] = aname

        # Candidates: co-authors appearing in 2+ recent papers
        candidates = [(aid, cnt) for aid, cnt in coauthor_counts.items() if cnt >= 2]
        candidates.sort(key=lambda x: -x[1])

        for aid, cnt in candidates[:5]:
            aname = coauthor_info[aid]
            if aname.lower() in existing_names:
                continue
            # Check if this looks like a student (lower h-index)
            detail = s2_get_author_details(aid)
            if not detail:
                continue
            h = detail.get("hIndex", 0) or 0
            prof_h = professor.get("s2_h_index") or professor.get("h_index") or 20
            # Student heuristic: h-index substantially lower than professor's
            if h > 0 and h < (prof_h * 0.8):
                stud_papers = s2_get_author_papers(aid, limit=20)
                recent = [p for p in stud_papers if (p.get("year") or 0) >= 2023]
                if recent:
                    existing_students.append({
                        "name": aname,
                        "s2_author_id": aid,
                        "h_index": h,
                        "citation_count": detail.get("citationCount", 0),
                        "paper_count": detail.get("paperCount", 0),
                        "papers_with_advisor": cnt,
                        "confidence": "medium",
                        "source": "s2_coauthor",
                        "is_active": True,
                        "recent_papers": [
                            {"title": p.get("title"), "year": p.get("year")}
                            for p in recent[:3]
                        ]
                    })
                    existing_names.add(aname.lower())
                    log.info("    Added co-author student: %s (h=%d, %d shared papers)", aname, h, cnt)

    professor["phd_students"] = existing_students
    professor["phd_student_count"] = len(existing_students)
    professor["enriched_at"] = datetime.now().isoformat()
    professor["s2_enriched"] = True

    log_entries.append({
        "professor": name,
        "method": "s2_only",
        "s2_id": s2_id,
        "institution": institution,
        "students_found": len(existing_students),
        "completed": datetime.now().isoformat()
    })
    return professor


# ── Main runner ────────────────────────────────────────────────────────────────

def run():
    run_at = datetime.now().isoformat()
    log.info("Starting enrichment run at %s", run_at)

    professors = load_source_data()
    log.info("Loaded %d professors total", len(professors))

    existing_output = load_existing_output()
    existing_enriched = {
        p["name"].lower(): p
        for p in existing_output.get("enriched_researchers", [])
    }

    log_data = load_log()
    processed_set = set(log_data.get("processed", []))
    log_entries = log_data.get("entries", [])

    # Take top N by rank
    to_process = [p for p in professors if p.get("rank") is not None]
    to_process.sort(key=lambda x: x.get("rank") or 9999)
    to_process = to_process[:TOP_N]

    # Fill any extra from unranked
    ranked_names = {p["name"].lower() for p in to_process}
    for p in professors:
        if p["name"].lower() not in ranked_names and len(to_process) < TOP_N + 5:
            to_process.append(p)

    to_process = to_process[:TOP_N]
    log.info("Will process %d professors", len(to_process))

    # Track all enriched professors (start from existing)
    all_enriched = dict(existing_enriched)

    # Process in batches
    for batch_start in range(0, len(to_process), BATCH_SIZE):
        batch = to_process[batch_start:batch_start + BATCH_SIZE]
        log.info("--- Batch %d-%d ---", batch_start + 1, batch_start + len(batch))

        for prof in batch:
            name_lower = prof["name"].lower()

            # Skip already processed (unless we want a refresh)
            if name_lower in processed_set and name_lower in all_enriched:
                log.info("Skipping already-processed: %s", prof["name"])
                continue

            try:
                # Full web enrichment if we have a known S2 ID with homepage
                homepage = None
                if prof.get("s2_author_id"):
                    detail = s2_get_author_details(prof["s2_author_id"])
                    if detail:
                        homepage = detail.get("homepage")

                if homepage:
                    enriched = enrich_professor(prof, log_entries)
                else:
                    enriched = s2_only_enrich(prof, log_entries)

                all_enriched[name_lower] = enriched
                processed_set.add(name_lower)

                # Incremental save
                save_output(list(all_enriched.values()), run_at)
                log_data["processed"] = list(processed_set)
                log_data["entries"] = log_entries
                save_log(log_data)

            except Exception as exc:
                log.error("Failed to enrich %s: %s", prof["name"], exc)
                log_entries.append({
                    "professor": prof["name"],
                    "error": str(exc),
                    "failed_at": datetime.now().isoformat()
                })

        log.info("Batch done. Sleeping 3s before next batch...")
        time.sleep(3)

    # ── Build PhD students database ───────────────────────────────────────────
    log.info("Building PhD students database...")
    all_students = []
    seen_student_names = set()

    for prof in all_enriched.values():
        advisor_name = prof.get("name", "")
        advisor_inst = prof.get("institution", "Unknown")
        for stud in prof.get("phd_students", []):
            stud_name = stud.get("name", "").strip()
            if not stud_name:
                continue
            dedup_key = f"{stud_name.lower()}|{advisor_name.lower()}"
            if dedup_key in seen_student_names:
                continue
            seen_student_names.add(dedup_key)
            assessed = assess_student_for_outreach(stud, advisor_name, advisor_inst)
            all_students.append(assessed)

    # Sort: recommended first, then by similarity
    all_students.sort(key=lambda s: (-int(s["recommended_for_outreach"]), -s["semantic_similarity_to_corpus"]))

    students_db = {
        "generated_at": run_at,
        "total_students": len(all_students),
        "recommended_count": sum(1 for s in all_students if s["recommended_for_outreach"]),
        "students": all_students
    }
    OUTPUT_STUDENTS.write_text(json.dumps(students_db, indent=2))
    log.info("Saved %d students (%d recommended) to %s",
             len(all_students),
             students_db["recommended_count"],
             OUTPUT_STUDENTS)

    # Final log save
    log_data["run_completed"] = datetime.now().isoformat()
    log_data["total_processed"] = len(processed_set)
    log_data["total_students"] = len(all_students)
    save_log(log_data)

    log.info("=== Enrichment complete ===")
    log.info("  Professors enriched: %d", len(all_enriched))
    log.info("  PhD students found:  %d", len(all_students))
    log.info("  Recommended:         %d", students_db["recommended_count"])
    return all_enriched, all_students


if __name__ == "__main__":
    run()
