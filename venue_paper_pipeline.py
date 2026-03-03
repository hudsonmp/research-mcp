#!/usr/bin/env python3
"""
venue_paper_pipeline.py  v2 — OpenAlex Edition
───────────────────────────────────────────────
Uses OpenAlex (free, no API key, 100k req/day) instead of Semantic Scholar.

Why OpenAlex:
  - S2 free tier = 100 req/5 min — we burned through it. OpenAlex = 100k/day.
  - OpenAlex has first-class venue filtering via source.display_name
  - OpenAlex has first-class institution filtering via authorships.institutions
  - No more "empty venue" false positives — confirmed venue match required

Pipeline:
  1. Query OpenAlex for papers at each venue (CHI/SIGCSE/AIED/L@S/ICER/ITiCSE/EDM) since 2024
  2. For each paper, check if any author is affiliated with MIT/CMU/Stanford/UCSD
  3. Score each qualifying author with Claude (shared scoring_engine.py, cached system prompt)
  4. STREAM: write to verified_collaborators.json after each qualifying author found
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
CACHE_FILE   = CACHE_DIR / "openalex_cache.json"

CITATION_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

OA_BASE  = "https://api.openalex.org"
HEADERS  = {"User-Agent": "mailto:research-dashboard@example.com"}

# ── Venues ────────────────────────────────────────────────────────────────────
VENUES = {
    "CHI": {
        "search": "CHI Conference on Human Factors in Computing Systems",
        "confirm_kws": ["chi ", "human factors in computing", "acm chi"],
    },
    "SIGCSE": {
        "search": "ACM Technical Symposium on Computer Science Education",
        "confirm_kws": ["sigcse", "computer science education symposium"],
    },
    "AIED": {
        "search": "International Conference on Artificial Intelligence in Education",
        "confirm_kws": ["artificial intelligence in education", "aied"],
    },
    "L@S": {
        "search": "ACM Conference on Learning at Scale",
        "confirm_kws": ["learning at scale", "l@s"],
    },
    "ICER": {
        "search": "International Computing Education Research Conference",
        "confirm_kws": ["computing education research", "icer"],
    },
    "ITiCSE": {
        "search": "Innovation and Technology in Computer Science Education",
        "confirm_kws": ["iticse", "innovation and technology in computer science"],
    },
    "EDM": {
        "search": "International Conference on Educational Data Mining",
        "confirm_kws": ["educational data mining", "edm"],
    },
}

TARGET_INSTITUTIONS = {
    "MIT":      ["massachusetts institute of technology", "mit.edu", " mit "],
    "CMU":      ["carnegie mellon university", "carnegie mellon", "cmu.edu"],
    "Stanford": ["stanford university", "stanford.edu"],
    "UCSD":     ["university of california, san diego", "uc san diego", "ucsd.edu"],
}

SCORE_THRESHOLD = 6
CACHE_TTL = 7 * 24 * 3600  # 7 days


# ── Cache ──────────────────────────────────────────────────────────────────────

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


# ── OpenAlex helpers ───────────────────────────────────────────────────────────

def oa_get(path: str, params: dict, retries: int = 3) -> dict:
    url = f"{OA_BASE}/{path}"
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, headers=HEADERS, timeout=20)
            if r.status_code == 429:
                w = 5 * (attempt + 1)
                print(f"  [rate-limit] sleeping {w}s ...")
                time.sleep(w)
                continue
            if r.ok:
                return r.json()
            print(f"  [warn] OA {r.status_code}: {r.text[:100]}")
            return {}
        except requests.RequestException as e:
            if attempt < retries - 1:
                time.sleep(2)
            else:
                print(f"  [error] {e}")
    return {}


def get_venue_papers(venue_name: str, cfg: dict, year_from: int = 2024) -> list:
    """
    Fetch papers from OpenAlex using display_name.search filter.
    STRICT: only include papers where the source display_name explicitly
    matches one of our confirm_kws — eliminates false positives.
    """
    params = {
        "filter": (
            f"primary_location.source.display_name.search:{cfg['search']},"
            f"publication_year:{year_from}-"
        ),
        "select": "id,title,publication_year,authorships,primary_location,"
                  "cited_by_count,open_access",
        "per-page": 200,
        "cursor": "*",
    }

    all_papers = []
    cursor = "*"

    for page in range(5):  # max 1000 papers per venue
        params["cursor"] = cursor
        data = oa_get("works", params)
        results = data.get("results", [])
        if not results:
            break
        all_papers.extend(results)
        next_cursor = (data.get("meta") or {}).get("next_cursor")
        if not next_cursor:
            break
        cursor = next_cursor
        time.sleep(0.1)

    # STRICT venue confirmation: source name must explicitly match
    confirmed = []
    for p in all_papers:
        src_name = ((p.get("primary_location") or {}).get("source") or {}).get("display_name", "").lower()
        if any(kw in src_name for kw in cfg["confirm_kws"]):
            confirmed.append(p)

    return confirmed


def check_institution(authorship: dict) -> tuple[bool, str]:
    """Check if an authorship contains a target institution. Returns (match, canonical)."""
    for inst in (authorship.get("institutions") or []):
        name = (inst.get("display_name") or "").lower()
        for canon, variants in TARGET_INSTITUTIONS.items():
            if any(v in name for v in variants):
                return True, canon
    return False, ""


def get_author_works(oa_author_id: str, cache: dict, year_from: int = 2022) -> list:
    """Fetch recent works for a given OpenAlex author ID."""
    aid = oa_author_id.split("/")[-1]
    key = f"aw_{aid}_{year_from}"
    cached = cache_get(cache, key)
    if cached is not None:
        return cached

    time.sleep(0.15)
    data = oa_get("works", {
        "filter": f"author.id:{aid},publication_year:{year_from}-",
        "select": "id,title,abstract_inverted_index,publication_year,"
                  "primary_location,cited_by_count,open_access",
        "per-page": 50,
        "sort": "cited_by_count:desc",
    })

    works = data.get("results", [])
    # Reconstruct abstract from inverted index
    for w in works:
        inv = w.pop("abstract_inverted_index", None)
        if inv:
            try:
                pos_word = {pos: word for word, positions in inv.items() for pos in positions}
                w["abstract"] = " ".join(pos_word[i] for i in sorted(pos_word))
            except Exception:
                w["abstract"] = ""
        else:
            w["abstract"] = ""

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
    if h >= 20 or wc >= 80 or cit >= 3000:
        return "professor"
    return "phd_student"


def works_to_papers(works: list) -> list:
    out = []
    for w in works[:10]:
        loc  = w.get("primary_location") or {}
        src  = loc.get("source") or {}
        oa   = w.get("open_access") or {}
        out.append({
            "title":         w.get("title") or "",
            "abstract":      (w.get("abstract") or "")[:500],
            "year":          w.get("publication_year"),
            "citationCount": w.get("cited_by_count", 0),
            "venue":         src.get("display_name") or "",
            "arxivId":       None,
            "pdfUrl":        oa.get("oa_url") or loc.get("pdf_url"),
            "s2Url":         None,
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


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("Venue Pipeline v2 — OpenAlex Edition")
    print("=" * 60)

    sys.path.insert(0, str(BASE_DIR))
    from scoring_engine import score_researcher, get_scorer
    scorer = get_scorer()
    print(f"Scoring engine ready ({len(scorer._system_prompt):,} char system prompt, cached)\n")

    cache = load_cache()
    db    = load_db()
    existing_names = {c["name"].lower().strip() for c in db.get("collaborators", [])}
    print(f"Loaded {db['total']} existing collaborators\n")

    # ── Step 1: Collect papers per venue ─────────────────────────────────────
    target_authors: dict[str, dict] = {}  # oa_author_id -> {name, institution, venues, papers}

    for venue_name, cfg in VENUES.items():
        print(f"Querying {venue_name}...")
        papers = get_venue_papers(venue_name, cfg)
        print(f"  {len(papers)} confirmed {venue_name} papers (strict venue match)")

        for paper in papers:
            for auth in (paper.get("authorships") or []):
                is_target, canon = check_institution(auth)
                if not is_target:
                    continue
                author = auth.get("author") or {}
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
                target_authors[oa_id]["venues"].add(venue_name)

        by_inst = {}
        for a in target_authors.values():
            by_inst[a["institution"]] = by_inst.get(a["institution"], 0) + 1
        print(f"  Running target-institution total: {len(target_authors)} {by_inst}")

    print(f"\nFinal: {len(target_authors)} target-institution authors to score\n")

    # ── Step 2: Score each author ─────────────────────────────────────────────
    total = len(target_authors)
    for i, (oa_id, info) in enumerate(target_authors.items(), 1):
        name        = info["name"]
        institution = info["institution"]
        venues      = sorted(info["venues"])

        if name.lower().strip() in existing_names:
            print(f"  [{i}/{total}] Skip {name} — already in DB")
            continue

        works = get_author_works(oa_id, cache)
        if not works:
            print(f"  [{i}/{total}] Skip {name} ({institution}) — no works")
            continue

        stats = get_author_stats(oa_id, cache)
        role  = classify_role(stats)
        h_idx = (stats.get("summary_stats") or {}).get("h_index", 0) or 0
        cited = stats.get("cited_by_count", 0) or 0

        scoring = score_researcher(name=name, institution=institution, role=role, papers=works)
        score   = scoring.get("score", 0)
        print(f"  [{i}/{total}] {name} ({institution}, {role}) score={score}", end="")

        if score < SCORE_THRESHOLD:
            print(" → filtered")
            continue

        print(" → INCLUDED ✓")

        papers_out = works_to_papers(works)
        top_title  = scoring.get("top_paper_title", "")
        for p in papers_out:
            if top_title and top_title.lower() in p["title"].lower():
                p["relevance_score"]  = score
                p["relevance_reason"] = scoring.get("reason", "")
                break

        collab = {
            "name":            name,
            "s2_author_id":    oa_id,
            "institution":     institution,
            "role":            role,
            "advisor":         None,
            "email":           None,
            "website":         None,
            "h_index":         h_idx,
            "citation_count":  cited,
            "alignment_score": score,
            "alignment_reason": scoring.get("reason", ""),
            "why_collaborate": scoring.get("why_collaborate", ""),
            "research_areas":  [],
            "venues_published": venues,
            "verified":        True,
            "top_papers":      papers_out,
            "email_draft":     None,
        }

        # STREAM write immediately
        db["collaborators"].append(collab)
        existing_names.add(name.lower().strip())
        save_db(db)
        print(f"     → DB now has {db['total']} collaborators")

        time.sleep(0.2)

    print(f"\n{'=' * 60}")
    print(f"Done! DB total: {db['total']}")
    print(f"Cache: {scorer.cache_stats()}")
    print("\nAll collaborators:")
    for c in sorted(db.get("collaborators", []),
                    key=lambda x: x.get("alignment_score", 0), reverse=True):
        print(f"  [{c['alignment_score']}/10] {c['name']} ({c['institution']}, {c['role']}) {c['venues_published']}")


if __name__ == "__main__":
    main()
