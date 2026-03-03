#!/usr/bin/env python3
"""
institution_venue_pipeline.py
──────────────────────────────
Institution-first discovery: query OpenAlex for all MIT/CMU/Stanford/UCSD papers
published 2023-present, then filter by DOI prefix to find papers at target
conference proceedings (CHI, SIGCSE, AIED, L@S, ICER, ITiCSE, EDM, UIST, CSCW).

Why institution-first:
  - OpenAlex's venue/source index for recent ACM proceedings is nearly empty
  - OpenAlex's institution tagging is comprehensive and up-to-date
  - Conference proceedings have distinctive DOI prefixes we can match against
"""

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE_DIR     = Path("/Users/hudsonmitchell-pullman/research-mcp")
CITATION_DIR = BASE_DIR / "citation_data"
CACHE_DIR    = BASE_DIR / "discovery_cache"
OUTPUT_FILE  = CITATION_DIR / "verified_collaborators.json"
CACHE_FILE   = CACHE_DIR / "inst_venue_cache.json"

CITATION_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

OA_BASE = "https://api.openalex.org"
HEADERS = {"User-Agent": "mailto:research-dashboard@example.com"}

SCORE_THRESHOLD = 5

# ── OpenAlex institution IDs ───────────────────────────────────────────────────
INSTITUTIONS = {
    "MIT":      "I63966007",
    "CMU":      "I74973139",
    "Stanford": "I97018004",
    "UCSD":     "I36258959",
}

# ── Target conference DOI prefixes ────────────────────────────────────────────
# Each key maps to (canonical_venue_name, doi_prefix)
VENUE_DOI_PREFIXES = {
    # CHI
    "10.1145/3706598": "CHI",   # 2025
    "10.1145/3613904": "CHI",   # 2024
    "10.1145/3544548": "CHI",   # 2023
    # SIGCSE
    "10.1145/3641554": "SIGCSE", # 2025 v1
    "10.1145/3641555": "SIGCSE", # 2025 v2
    "10.1145/3626252": "SIGCSE", # 2024 v1
    "10.1145/3626253": "SIGCSE", # 2024 v2
    "10.1145/3545945": "SIGCSE", # 2023
    # L@S
    "10.1145/3698205": "L@S",   # 2025
    "10.1145/3657604": "L@S",   # 2024
    "10.1145/3573051": "L@S",   # 2023
    # ICER
    "10.1145/3702652": "ICER",  # 2025 v1
    "10.1145/3702653": "ICER",  # 2025 v2
    "10.1145/3632620": "ICER",  # 2024
    "10.1145/3568813": "ICER",  # 2023
    # ITiCSE
    "10.1145/3724363": "ITiCSE", # 2025
    "10.1145/3649217": "ITiCSE", # 2024
    "10.1145/3587102": "ITiCSE", # 2023
    # UIST (bonus — highly relevant HCI venue)
    "10.1145/3746059": "UIST",  # 2025
    "10.1145/3654777": "UIST",  # 2024
    "10.1145/3586183": "UIST",  # 2023
    # CSCW (PACMHCI)  — these are journal articles, doi prefix differs
    # AIED papers use Springer DOIs (10.1007/978-3-031-*)
    # EDM papers use Zenodo DOIs (10.5281/zenodo.*)
}

# For Springer AIED and EDM, we'll do separate keyword+institution queries
EXTRA_VENUE_SEARCHES = [
    # (venue_label, title_keyword_filter)
    ("AIED", "artificial intelligence in education"),
    ("EDM",  "educational data mining"),
]

# ── Cache helpers ─────────────────────────────────────────────────────────────

CACHE_TTL = 7 * 24 * 3600  # 7 days

def load_cache() -> dict:
    if CACHE_FILE.exists():
        try:
            return json.loads(CACHE_FILE.read_text())
        except Exception:
            pass
    return {}

def save_cache(cache: dict) -> None:
    try:
        CACHE_FILE.write_text(json.dumps(cache, indent=2))
    except Exception:
        pass

def cache_get(cache: dict, key: str):
    e = cache.get(key)
    if e and time.time() - e.get("_at", 0) < CACHE_TTL:
        return e.get("data")
    return None

def cache_set(cache: dict, key: str, data) -> None:
    cache[key] = {"_at": time.time(), "data": data}

# ── OpenAlex helpers ──────────────────────────────────────────────────────────

def oa_get(path: str, params: dict, retries: int = 3) -> dict:
    url = f"{OA_BASE}/{path}"
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, headers=HEADERS, timeout=25)
            if r.status_code == 429:
                w = 8 * (attempt + 1)
                print(f"  [rate-limit] sleeping {w}s...")
                time.sleep(w)
                continue
            if r.ok:
                return r.json()
            print(f"  [warn] OA {r.status_code}: {r.text[:120]}")
            return {}
        except requests.RequestException as e:
            if attempt < retries - 1:
                time.sleep(3)
            else:
                print(f"  [error] {e}")
    return {}


def get_institution_papers(inst_id: str, inst_name: str, year_from: int = 2023) -> list:
    """
    Fetch papers from one institution published since year_from.
    Filters to Computer Science / HCI / Education topics via concept IDs
    to avoid downloading papers from unrelated departments (medicine, chemistry, etc.).
    Returns a flat list of work dicts (with 'doi', 'title', 'authorships', etc.).
    """
    # OpenAlex concept IDs — filter to relevant fields only
    # C41008148 = Computer Science, C136764020 = HCI, C2780993759 = Education
    # C199360897 = Machine Learning, C154945302 = Artificial Intelligence
    # C17744445  = Political Science (exclude), C71924100 = Medicine (exclude)
    CS_CONCEPTS = "C41008148|C136764020|C2780993759|C199360897|C154945302|C121332964|C33923547"

    all_papers = []
    cursor = "*"
    page = 0
    print(f"  Fetching {inst_name} CS/HCI/Education papers from {year_from}...")
    while True:
        params = {
            "filter": (
                f"authorships.institutions.id:{inst_id},"
                f"publication_year:{year_from}-,"
                f"concepts.id:{CS_CONCEPTS}"
            ),
            "select": "id,doi,title,publication_year,authorships,primary_location,cited_by_count,abstract_inverted_index",
            "per-page": 200,
            "cursor": cursor,
        }
        data = oa_get("works", params)
        results = data.get("results", [])
        if not results:
            break
        all_papers.extend(results)
        page += 1
        next_cursor = (data.get("meta") or {}).get("next_cursor")
        if not next_cursor:
            break
        cursor = next_cursor
        time.sleep(0.12)
        if page % 5 == 0:
            print(f"    ...{len(all_papers)} papers so far (page {page})")

    print(f"  {inst_name}: {len(all_papers)} total papers")
    return all_papers


def doi_to_venue(doi: str | None) -> str | None:
    """Return venue name if the DOI matches a known conference proceedings prefix."""
    if not doi:
        return None
    # Normalize: strip https://doi.org/ prefix
    doi_clean = doi.replace("https://doi.org/", "").lower()
    for prefix, venue in VENUE_DOI_PREFIXES.items():
        if doi_clean.startswith(prefix.lower()):
            return venue
    # Check AIED (Springer 10.1007/978-3-031-*)
    if doi_clean.startswith("10.1007/978-3-031-6430"):  # AIED 2024
        return "AIED"
    if doi_clean.startswith("10.1007/978-3-031-3627"):  # AIED 2023
        return "AIED"
    if doi_clean.startswith("10.1007/978-3-031-9841"):  # AIED 2025
        return "AIED"
    # EDM (Zenodo 10.5281/*)
    if doi_clean.startswith("10.5281/zenodo."):
        return None  # Too broad — Zenodo has everything; handle separately
    return None


def decode_abstract(inv: dict | None) -> str:
    if not inv:
        return ""
    try:
        pos_word = {pos: word for word, positions in inv.items() for pos in positions}
        return " ".join(pos_word[i] for i in sorted(pos_word))
    except Exception:
        return ""


# ── Author helpers ────────────────────────────────────────────────────────────

def get_author_recent_works(oa_author_id: str, cache: dict) -> list:
    aid = oa_author_id.split("/")[-1]
    key = f"aworks_{aid}"
    cached = cache_get(cache, key)
    if cached is not None:
        return cached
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
    cache_set(cache, key, works)
    save_cache(cache)
    return works


def get_author_stats(oa_author_id: str, cache: dict) -> dict:
    aid = oa_author_id.split("/")[-1]
    key = f"astats_{aid}"
    cached = cache_get(cache, key)
    if cached is not None:
        return cached
    time.sleep(0.15)
    data = oa_get(f"authors/{aid}", {
        "select": "works_count,cited_by_count,summary_stats"
    })
    cache_set(cache, key, data)
    save_cache(cache)
    return data


def classify_role(stats: dict) -> str:
    h = (stats.get("summary_stats") or {}).get("h_index", 0) or 0
    wc = stats.get("works_count", 0) or 0
    cit = stats.get("cited_by_count", 0) or 0
    if h >= 15 or wc >= 60 or cit >= 2000:
        return "professor"
    return "phd_student"


def works_to_papers(works: list) -> list:
    out = []
    for w in works[:10]:
        out.append({
            "title":         w.get("title") or "",
            "abstract":      (w.get("abstract") or "")[:500],
            "year":          w.get("publication_year"),
            "citationCount": w.get("cited_by_count", 0),
            "venue":         w.get("venue", ""),
            "arxivId":       None,
            "pdfUrl":        ((w.get("primary_location") or {}).get("landing_page_url")),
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
    print("Institution-Venue Pipeline (DOI-prefix matching)")
    print("=" * 60)

    sys.path.insert(0, str(BASE_DIR))
    from scoring_engine import score_researcher, get_scorer
    scorer = get_scorer()
    print(f"Scorer ready ({len(scorer._system_prompt):,} char system prompt, cached)\n")

    cache = load_cache()
    db    = load_db()
    existing_names = {c["name"].lower().strip() for c in db.get("collaborators", [])}
    print(f"Loaded {db['total']} existing collaborators\n")

    # ── Step 1: Collect all institution papers ────────────────────────────────
    # Map: (author_oa_id) -> {name, institution, venues: set, oa_id}
    target_authors: dict[str, dict] = {}

    for inst_name, inst_id in INSTITUTIONS.items():
        papers = get_institution_papers(inst_id, inst_name)
        matched = 0
        for paper in papers:
            doi   = paper.get("doi") or ""
            venue = doi_to_venue(doi)
            if not venue:
                continue
            matched += 1
            # Find the specific author from this institution
            for authorship in (paper.get("authorships") or []):
                # Check this authorship has our institution
                inst_ids_in_auth = [
                    (i.get("id") or "").split("/")[-1]
                    for i in (authorship.get("institutions") or [])
                ]
                if inst_id not in inst_ids_in_auth:
                    continue
                author = authorship.get("author") or {}
                oa_id  = author.get("id", "")
                if not oa_id:
                    continue
                if oa_id not in target_authors:
                    target_authors[oa_id] = {
                        "oa_id":       oa_id,
                        "name":        author.get("display_name", ""),
                        "institution": inst_name,
                        "venues":      set(),
                    }
                target_authors[oa_id]["venues"].add(venue)

        print(f"  {inst_name}: {matched} papers matched conference venues "
              f"→ {sum(1 for a in target_authors.values() if a['institution'] == inst_name)} unique authors so far")

    print(f"\nTotal target-institution+venue authors: {len(target_authors)}\n")

    # ── Step 2: Score each author ─────────────────────────────────────────────
    total = len(target_authors)
    added = 0
    for i, (oa_id, info) in enumerate(target_authors.items(), 1):
        name        = info["name"]
        institution = info["institution"]
        venues      = sorted(info["venues"])

        if name.lower().strip() in existing_names:
            print(f"  [{i}/{total}] Skip {name} — already in DB")
            continue

        works = get_author_recent_works(oa_id, cache)
        if not works:
            print(f"  [{i}/{total}] Skip {name} ({institution}) — no works found")
            continue

        stats = get_author_stats(oa_id, cache)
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
        print(f"  [{i}/{total}] {name} ({institution}, {role}) venues={venues} score={score}", end="")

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
        print(f"     → DB now has {db['total']} collaborators (added {added} this run)")

        time.sleep(0.2)

    print(f"\n{'=' * 60}")
    print(f"Done! Added {added} new collaborators. DB total: {db['total']}")
    print(f"Cache: {scorer.cache_stats()}")
    print("\nAll collaborators (sorted by score):")
    for c in sorted(db.get("collaborators", []),
                    key=lambda x: x.get("alignment_score", 0), reverse=True):
        print(f"  [{c['alignment_score']}/10] {c['name']} ({c['institution']}, {c['role']}) "
              f"{c.get('venues_published', [])}")


if __name__ == "__main__":
    main()
