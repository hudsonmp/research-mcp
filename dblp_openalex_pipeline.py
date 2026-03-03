#!/usr/bin/env python3
"""
dblp_openalex_pipeline.py
──────────────────────────
Two-hop approach:
  1. DBLP  → get complete paper DOI list for each conference/year
  2. OpenAlex → batch-lookup those DOIs to get author + institution data
  3. Filter for MIT/CMU/Stanford/UCSD authors
  4. Score with scoring_engine.py
  5. Stream-write qualifying researchers to verified_collaborators.json
"""

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_DIR     = Path("/Users/hudsonmitchell-pullman/research-mcp")
CITATION_DIR = BASE_DIR / "citation_data"
CACHE_DIR    = BASE_DIR / "discovery_cache"
OUTPUT_FILE  = CITATION_DIR / "verified_collaborators.json"
DOI_CACHE    = CACHE_DIR / "conference_dois.json"
WORK_CACHE   = CACHE_DIR / "oa_work_cache.json"

CITATION_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

OA_BASE  = "https://api.openalex.org"
OA_HEADS = {"User-Agent": "mailto:research-dashboard@example.com"}
DBLP_HEADS = {"User-Agent": "Mozilla/5.0 (compatible; research-pipeline/1.0)"}

SCORE_THRESHOLD = 5

# ── Conference DBLP paths ──────────────────────────────────────────────────────
# Format: (venue_label, dblp_url)
# DBLP conference pages list ALL papers with DOIs in a single HTML page.
CONFERENCES = [
    # CHI
    ("CHI",     "https://dblp.org/db/conf/chi/chi2025.html"),
    ("CHI",     "https://dblp.org/db/conf/chi/chi2024.html"),
    ("CHI",     "https://dblp.org/db/conf/chi/chi2023.html"),
    # SIGCSE (some years have two volumes)
    ("SIGCSE",  "https://dblp.org/db/conf/sigcse/sigcse2025.html"),
    ("SIGCSE",  "https://dblp.org/db/conf/sigcse/sigcse2025-1.html"),
    ("SIGCSE",  "https://dblp.org/db/conf/sigcse/sigcse2025-2.html"),
    ("SIGCSE",  "https://dblp.org/db/conf/sigcse/sigcse2024.html"),
    ("SIGCSE",  "https://dblp.org/db/conf/sigcse/sigcse2024-1.html"),
    ("SIGCSE",  "https://dblp.org/db/conf/sigcse/sigcse2024-2.html"),
    ("SIGCSE",  "https://dblp.org/db/conf/sigcse/sigcse2023.html"),
    # AIED
    ("AIED",    "https://dblp.org/db/conf/aied/aied2025.html"),
    ("AIED",    "https://dblp.org/db/conf/aied/aied2024.html"),
    ("AIED",    "https://dblp.org/db/conf/aied/aied2023.html"),
    # L@S (DBLP key: lats)
    ("L@S",     "https://dblp.org/db/conf/lats/lats2025.html"),
    ("L@S",     "https://dblp.org/db/conf/lats/lats2024.html"),
    ("L@S",     "https://dblp.org/db/conf/lats/lats2023.html"),
    # ICER
    ("ICER",    "https://dblp.org/db/conf/icer/icer2025.html"),
    ("ICER",    "https://dblp.org/db/conf/icer/icer2025-1.html"),
    ("ICER",    "https://dblp.org/db/conf/icer/icer2025-2.html"),
    ("ICER",    "https://dblp.org/db/conf/icer/icer2024.html"),
    ("ICER",    "https://dblp.org/db/conf/icer/icer2024-1.html"),
    ("ICER",    "https://dblp.org/db/conf/icer/icer2024-2.html"),
    ("ICER",    "https://dblp.org/db/conf/icer/icer2023.html"),
    # ITiCSE
    ("ITiCSE",  "https://dblp.org/db/conf/iticse/iticse2025.html"),
    ("ITiCSE",  "https://dblp.org/db/conf/iticse/iticse2024.html"),
    ("ITiCSE",  "https://dblp.org/db/conf/iticse/iticse2023.html"),
    # EDM
    ("EDM",     "https://dblp.org/db/conf/edm/edm2025.html"),
    ("EDM",     "https://dblp.org/db/conf/edm/edm2024.html"),
    ("EDM",     "https://dblp.org/db/conf/edm/edm2023.html"),
    # UIST (bonus: highly relevant HCI+AI venue)
    ("UIST",    "https://dblp.org/db/conf/uist/uist2025.html"),
    ("UIST",    "https://dblp.org/db/conf/uist/uist2024.html"),
    ("UIST",    "https://dblp.org/db/conf/uist/uist2023.html"),
    # IUI (Intelligent User Interfaces – AI+HCI overlap)
    ("IUI",     "https://dblp.org/db/conf/iui/iui2025.html"),
    ("IUI",     "https://dblp.org/db/conf/iui/iui2024.html"),
    ("IUI",     "https://dblp.org/db/conf/iui/iui2023.html"),
]

TARGET_INSTITUTIONS = {
    "MIT":      ["massachusetts institute of technology", "mit media lab", " mit "],
    "CMU":      ["carnegie mellon", "cmu.edu"],
    "Stanford": ["stanford university", "stanford.edu"],
    "UCSD":     ["university of california, san diego", "uc san diego", "ucsd"],
}

# ── DBLP helpers ───────────────────────────────────────────────────────────────

def fetch_dblp_dois(venue_label: str, url: str) -> list[str]:
    """
    Fetch a DBLP conference proceedings page and extract all paper DOIs.
    Returns list of DOI strings (e.g. '10.1145/3613904.3641954').
    """
    try:
        r = requests.get(url, headers=DBLP_HEADS, timeout=30)
        if r.status_code == 404:
            return []  # This volume doesn't exist for this year
        if not r.ok:
            print(f"  [warn] DBLP {r.status_code} for {url}")
            return []
        soup = BeautifulSoup(r.text, "html.parser")
        dois = []
        for entry in soup.find_all("li", class_="entry"):
            for a in entry.find_all("a", href=True):
                href = a.get("href", "")
                # Match any DOI link from doi.org (not just ACM)
                if "doi.org/10." in href and "/proceedings/" not in href.lower():
                    doi = href.replace("https://doi.org/", "").replace("http://doi.org/", "")
                    # Skip proceedings-level DOIs (no dot in suffix after main proceedings DOI)
                    if doi.count("/") >= 1:  # Has at least one slash = specific paper
                        dois.append(doi)
                    break
        return dois
    except Exception as e:
        print(f"  [error] DBLP fetch {url}: {e}")
        return []


# ── OpenAlex helpers ──────────────────────────────────────────────────────────

def oa_get(path: str, params: dict, retries: int = 3) -> dict:
    url = f"{OA_BASE}/{path}"
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, headers=OA_HEADS, timeout=25)
            if r.status_code == 429:
                w = 8 * (attempt + 1)
                print(f"  [rate-limit] sleeping {w}s...")
                time.sleep(w)
                continue
            if r.ok:
                return r.json()
            print(f"  [warn] OA {r.status_code}: {r.text[:100]}")
            return {}
        except requests.RequestException as e:
            if attempt < retries - 1:
                time.sleep(3)
            else:
                print(f"  [error] OA {e}")
    return {}


def batch_lookup_dois(dois: list[str], batch_size: int = 50) -> list[dict]:
    """
    Query OpenAlex for a list of DOIs in batches.
    Returns list of work records with authorships + institutions.
    """
    all_works = []
    for start in range(0, len(dois), batch_size):
        chunk = dois[start:start + batch_size]
        doi_filter = "|".join(f"https://doi.org/{d}" for d in chunk)
        data = oa_get("works", {
            "filter": f"doi:{doi_filter}",
            "select": "id,doi,title,publication_year,authorships,abstract_inverted_index,cited_by_count",
            "per-page": batch_size,
        })
        all_works.extend(data.get("results", []))
        time.sleep(0.15)
    return all_works


def check_institution(authorship: dict) -> tuple[bool, str]:
    """Returns (is_target, canonical_name)."""
    for inst in (authorship.get("institutions") or []):
        name_lower = (inst.get("display_name") or "").lower()
        for canon, variants in TARGET_INSTITUTIONS.items():
            if any(v in name_lower for v in variants):
                return True, canon
    return False, ""


def decode_abstract(inv: dict | None) -> str:
    if not inv:
        return ""
    try:
        pos_word = {pos: word for word, positions in inv.items() for pos in positions}
        return " ".join(pos_word[i] for i in sorted(pos_word))
    except Exception:
        return ""


# ── Author enrichment ─────────────────────────────────────────────────────────

def get_author_recent_works(oa_author_id: str, work_cache: dict) -> list:
    aid = oa_author_id.split("/")[-1]
    key = f"aworks_{aid}"
    if key in work_cache:
        return work_cache[key]
    time.sleep(0.15)
    data = oa_get("works", {
        "filter": f"author.id:{aid},publication_year:2022-",
        "select": "id,title,abstract_inverted_index,publication_year,primary_location,cited_by_count",
        "per-page": 30,
        "sort": "cited_by_count:desc",
    })
    works = []
    for w in data.get("results", []):
        inv = w.pop("abstract_inverted_index", None)
        w["abstract"] = decode_abstract(inv)
        src = ((w.get("primary_location") or {}).get("source") or {})
        w["venue"] = src.get("display_name", "")
        works.append(w)
    work_cache[key] = works
    return works


def get_author_current_institution(oa_author_id: str, work_cache: dict) -> tuple[bool, str]:
    """
    Fetch the author's OpenAlex profile to check last_known_institutions.
    This reflects their CURRENT affiliation (from most recent papers indexed),
    not just the affiliation listed on one conference paper from 2023-2025.

    Returns (still_at_target, canonical_institution_name).
    """
    aid = oa_author_id.split("/")[-1]
    key = f"acurr_{aid}"
    if key in work_cache:
        cached = work_cache[key]
        return cached.get("ok", False), cached.get("canon", "")

    time.sleep(0.15)
    data = oa_get(f"authors/{aid}", {
        "select": "id,display_name,last_known_institutions"
    })
    insts = data.get("last_known_institutions") or []
    for inst in insts:
        name_lower = (inst.get("display_name") or "").lower()
        for canon, variants in TARGET_INSTITUTIONS.items():
            if any(v in name_lower for v in variants):
                work_cache[key] = {"ok": True, "canon": canon}
                return True, canon
    work_cache[key] = {"ok": False, "canon": ""}
    return False, ""


def get_author_stats(oa_author_id: str, work_cache: dict) -> dict:
    aid = oa_author_id.split("/")[-1]
    key = f"astats_{aid}"
    if key in work_cache:
        return work_cache[key]
    time.sleep(0.15)
    data = oa_get(f"authors/{aid}", {
        "select": "works_count,cited_by_count,summary_stats"
    })
    work_cache[key] = data
    return data


def classify_role(stats: dict) -> str:
    h  = (stats.get("summary_stats") or {}).get("h_index", 0) or 0
    wc = stats.get("works_count", 0) or 0
    ct = stats.get("cited_by_count", 0) or 0
    return "professor" if (h >= 15 or wc >= 60 or ct >= 2000) else "phd_student"


def works_to_papers(works: list) -> list:
    out = []
    for w in works[:10]:
        out.append({
            "title":            w.get("title") or "",
            "abstract":         (w.get("abstract") or "")[:500],
            "year":             w.get("publication_year"),
            "citationCount":    w.get("cited_by_count", 0),
            "venue":            w.get("venue", ""),
            "arxivId":          None,
            "pdfUrl":           ((w.get("primary_location") or {}).get("landing_page_url")),
            "relevance_score":  None,
            "relevance_reason": None,
        })
    return out


# ── DB helpers ────────────────────────────────────────────────────────────────

def load_db() -> dict:
    if OUTPUT_FILE.exists():
        try:
            return json.loads(OUTPUT_FILE.read_text())
        except Exception:
            pass
    return {"collaborators": [], "total": 0, "verified_at": None}


def save_db(db: dict) -> None:
    db["total"] = len(db.get("collaborators", []))
    db["verified_at"] = datetime.now(timezone.utc).isoformat()
    OUTPUT_FILE.write_text(json.dumps(db, indent=2))


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("DBLP → OpenAlex Pipeline")
    print("=" * 60)

    sys.path.insert(0, str(BASE_DIR))
    from scoring_engine import score_researcher, get_scorer
    scorer = get_scorer()
    print(f"Scorer ready ({len(scorer._system_prompt):,} char system prompt, cached)\n")

    db    = load_db()
    existing_names = {c["name"].lower().strip() for c in db.get("collaborators", [])}
    print(f"Loaded {db['total']} existing collaborators\n")

    # Load work cache (to avoid re-fetching author works/stats)
    work_cache: dict = {}
    if WORK_CACHE.exists():
        try:
            work_cache = json.loads(WORK_CACHE.read_text())
        except Exception:
            pass

    def flush_work_cache():
        try:
            WORK_CACHE.write_text(json.dumps(work_cache, indent=2))
        except Exception:
            pass

    # ── Step 1: Collect DOIs from DBLP ───────────────────────────────────────
    # Map: conference_doi -> (venue_label)
    all_conference_dois: list[tuple[str, str]] = []  # [(doi, venue), ...]

    # Try to load from cache
    if DOI_CACHE.exists():
        try:
            cached_dois = json.loads(DOI_CACHE.read_text())
            all_conference_dois = [(d["doi"], d["venue"]) for d in cached_dois]
            print(f"Loaded {len(all_conference_dois)} DOIs from cache\n")
        except Exception:
            pass

    if not all_conference_dois:
        print("Fetching DOIs from DBLP...")
        doi_cache_data = []
        seen_dblp_urls = set()
        for venue_label, dblp_url in CONFERENCES:
            if dblp_url in seen_dblp_urls:
                continue
            seen_dblp_urls.add(dblp_url)
            dois = fetch_dblp_dois(venue_label, dblp_url)
            if dois:
                print(f"  {venue_label} ({dblp_url.split('/')[-1]}): {len(dois)} papers")
                for d in dois:
                    all_conference_dois.append((d, venue_label))
                    doi_cache_data.append({"doi": d, "venue": venue_label})
            time.sleep(0.5)  # Be polite to DBLP

        # Save DOI cache
        try:
            DOI_CACHE.write_text(json.dumps(doi_cache_data, indent=2))
        except Exception:
            pass
        print(f"\nTotal DOIs collected: {len(all_conference_dois)}\n")

    # ── Step 2: Batch-lookup DOIs in OpenAlex ────────────────────────────────
    # Map: oa_author_id -> {name, institution, venues: set}
    target_authors: dict[str, dict] = {}

    print("Looking up DOIs in OpenAlex for institution filtering...")
    doi_list = [d for d, _ in all_conference_dois]
    doi_to_venue = {d: v for d, v in all_conference_dois}

    # Process in batches of 50 DOIs
    batch_size = 50
    found_papers = 0
    for start in range(0, len(doi_list), batch_size):
        chunk = doi_list[start:start + batch_size]
        doi_filter = "|".join(f"https://doi.org/{d}" for d in chunk)
        data = oa_get("works", {
            "filter": f"doi:{doi_filter}",
            "select": "id,doi,title,authorships",
            "per-page": batch_size,
        })
        results = data.get("results", [])
        for work in results:
            found_papers += 1
            doi_clean = (work.get("doi") or "").replace("https://doi.org/", "").lower()
            venue = doi_to_venue.get(doi_clean, "")
            for authorship in (work.get("authorships") or []):
                is_target, canon = check_institution(authorship)
                if not is_target:
                    continue
                author = authorship.get("author") or {}
                oa_id  = author.get("id", "")
                if not oa_id:
                    continue
                if oa_id not in target_authors:
                    target_authors[oa_id] = {
                        "oa_id":       oa_id,
                        "name":        author.get("display_name", ""),
                        "institution": canon,
                        "venues":      set(),
                    }
                if venue:
                    target_authors[oa_id]["venues"].add(venue)

        if (start // batch_size + 1) % 10 == 0:
            print(f"  Processed {start + len(chunk)}/{len(doi_list)} DOIs, "
                  f"found {len(target_authors)} target-institution authors so far...")
        time.sleep(0.12)

    print(f"\nOpenAlex found {found_papers}/{len(doi_list)} papers")
    print(f"Target-institution authors found: {len(target_authors)}")

    # Institution breakdown
    by_inst: dict[str, int] = {}
    for a in target_authors.values():
        by_inst[a["institution"]] = by_inst.get(a["institution"], 0) + 1
    print(f"By institution: {by_inst}\n")

    # ── Step 3: Score each author ─────────────────────────────────────────────
    total = len(target_authors)
    added = 0
    for i, (oa_id, info) in enumerate(target_authors.items(), 1):
        name        = info["name"]
        institution = info["institution"]
        venues      = sorted(info["venues"])

        if name.lower().strip() in existing_names:
            print(f"  [{i}/{total}] Skip {name} — already in DB")
            continue

        # ── Current-institution verification (OpenAlex last_known_institutions) ─
        # Paper affiliation tells us where they were when the paper was submitted;
        # last_known_institutions reflects their most recently indexed work's home.
        still_there, confirmed_inst = get_author_current_institution(oa_id, work_cache)
        if not still_there:
            print(f"  [{i}/{total}] Skip {name} — no longer at {institution} (last_known not target)")
            flush_work_cache()
            continue
        institution = confirmed_inst  # Use the confirmed current institution

        works = get_author_recent_works(oa_id, work_cache)
        if not works:
            print(f"  [{i}/{total}] Skip {name} ({institution}) — no recent works found")
            continue

        stats = get_author_stats(oa_id, work_cache)
        role  = classify_role(stats)
        h_idx = (stats.get("summary_stats") or {}).get("h_index", 0) or 0
        cited = stats.get("cited_by_count", 0) or 0

        papers_for_scoring = [
            {
                "title":    w.get("title", ""),
                "year":     w.get("publication_year"),
                "venue":    w.get("venue", ""),
                "abstract": (w.get("abstract") or "")[:300],
            }
            for w in works[:10]
        ]

        scoring = score_researcher(
            name=name,
            institution=institution,
            role=role,
            papers=papers_for_scoring,
        )
        score = scoring.get("score", 0)
        print(
            f"  [{i}/{total}] {name} ({institution}, {role}) "
            f"venues={venues} h={h_idx} score={score}",
            end=""
        )

        if score < SCORE_THRESHOLD:
            print(" → filtered")
            continue

        print(" → INCLUDED ✓")
        added += 1

        papers_out = works_to_papers(works)
        top_title  = scoring.get("top_paper_title", "")
        for p in papers_out:
            if top_title and top_title.lower() in p["title"].lower():
                p["relevance_score"]  = score
                p["relevance_reason"] = scoring.get("reason", "")
                break

        collab = {
            "name":             name,
            "s2_author_id":     oa_id,
            "institution":      institution,
            "role":             role,
            "advisor":          None,
            "email":            None,
            "website":          None,
            "h_index":          h_idx,
            "citation_count":   cited,
            "alignment_score":  score,
            "alignment_reason": scoring.get("reason", ""),
            "why_collaborate":  scoring.get("why_collaborate", ""),
            "research_areas":   [],
            "venues_published": venues,
            "verified":         True,
            "top_papers":       papers_out,
            "email_draft":      None,
        }

        db["collaborators"].append(collab)
        existing_names.add(name.lower().strip())
        save_db(db)
        flush_work_cache()
        print(f"     → DB now has {db['total']} collaborators (added {added} this run)")

        time.sleep(0.2)

    print(f"\n{'=' * 60}")
    print(f"Done! Added {added} new collaborators. DB total: {db['total']}")
    print(f"Cache: {scorer.cache_stats()}")
    print("\nAll collaborators (sorted by score):")
    for c in sorted(db.get("collaborators", []),
                    key=lambda x: x.get("alignment_score", 0), reverse=True):
        print(f"  [{c['alignment_score']}/10] {c['name']} "
              f"({c['institution']}, {c['role']}) {c.get('venues_published', [])}")


if __name__ == "__main__":
    main()
