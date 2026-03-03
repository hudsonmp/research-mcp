#!/usr/bin/env python3
"""
Conference Author Discovery
===========================
Discovers researchers from MIT, CMU, Stanford, UCSD who publish at
CHI, AIED, and L@S (2021-2025).

Design goals
------------
* Minimise S2 API calls to avoid 429 throttling (no API key → 1 req/sec).
* Use the S2 /paper/search endpoint to pull papers by venue keyword,
  collect author IDs, then look up affiliations only for authors we
  haven't seen before.
* Cache everything: once an author detail or paper list is fetched it is
  never re-fetched on subsequent runs.
* Score alignment with Claude Haiku; emit email drafts for score >= 5.
"""

import json
import os
import time
import re
from datetime import datetime, timezone
from pathlib import Path
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

import subprocess
import requests

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

BASE_DIR    = Path(__file__).parent
DATA_DIR    = BASE_DIR / "citation_data"
CACHE_DIR   = BASE_DIR / "discovery_cache"
OUTPUT_FILE = DATA_DIR / "conference_researchers.json"
CACHE_FILE  = CACHE_DIR / "conference_author_cache.json"

DATA_DIR.mkdir(exist_ok=True)
CACHE_DIR.mkdir(exist_ok=True)

TARGET_INSTITUTIONS = ["MIT", "CMU", "Stanford", "UCSD"]
TARGET_CONFERENCES  = ["CHI", "AIED", "L@S"]
TARGET_YEARS        = set(range(2021, 2026))

S2_BASE    = "https://api.semanticscholar.org/graph/v1"
S2_HEADERS: Dict[str, str] = {}
if os.environ.get("SEMANTIC_SCHOLAR_API_KEY"):
    S2_HEADERS["x-api-key"] = os.environ["SEMANTIC_SCHOLAR_API_KEY"]

# Load API key from environment or ~/.zshrc
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
if not ANTHROPIC_API_KEY:
    try:
        result = subprocess.run(
            ["bash", "-c", "source ~/.zshrc 2>/dev/null; echo $ANTHROPIC_API_KEY"],
            capture_output=True, text=True, timeout=5
        )
        ANTHROPIC_API_KEY = result.stdout.strip()
    except Exception:
        pass
CLAUDE_MODEL      = "claude-haiku-4-5-20251001"

# Sleep between S2 calls: 2 seconds is very conservative but safe without API key
S2_SLEEP = 2.0

RESEARCH_INTERESTS = [
    "AI/LLMs applied to CS education",
    "Context optimization and retrieval for LLMs",
    "Human-computer interaction for learning",
    "Requirements engineering and formal methods",
    "Intelligent tutoring systems",
]

INST_KEYWORDS: Dict[str, List[str]] = {
    "MIT":      ["mit", "massachusetts institute of technology"],
    "CMU":      ["cmu", "carnegie mellon"],
    "Stanford": ["stanford"],
    "UCSD":     ["ucsd", "uc san diego", "university of california san diego",
                 "university of california, san diego"],
}

CONF_PATTERNS: Dict[str, List[str]] = {
    "CHI":  ["chi", "human factors in computing", "human-computer interaction"],
    "AIED": ["aied", "artificial intelligence in education", "ai in education"],
    "L@S":  ["l@s", "learning at scale", "las 20", "acm conference on learning"],
}

# Minimal set of targeted paper searches (query, conference_label)
# Chosen to get high-recall results with few queries.
PAPER_SEARCHES: List[Tuple[str, str]] = [
    # CHI — broad venue search
    ("CHI conference human factors computing systems", "CHI"),
    # AIED — broad
    ("AIED artificial intelligence education conference", "AIED"),
    # L@S — broad
    ("learning at scale conference ACM", "L@S"),
    # Institution-targeted fallback searches
    ("MIT Stanford CMU UCSD human computer interaction CHI 2022 2023 2024", "CHI"),
    ("MIT Stanford CMU UCSD artificial intelligence education AIED 2022 2023 2024", "AIED"),
    ("MIT Stanford CMU UCSD learning scale online education 2022 2023 2024", "L@S"),
]

# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------

_cache: Dict[str, Any] = {}


def load_cache() -> None:
    global _cache
    if CACHE_FILE.exists():
        try:
            with open(CACHE_FILE) as f:
                _cache = json.load(f)
            print(f"[cache] {len(_cache)} entries loaded")
        except Exception as e:
            print(f"[cache] load error: {e}")


def save_cache() -> None:
    try:
        with open(CACHE_FILE, "w") as f:
            json.dump(_cache, f)
    except Exception as e:
        print(f"[cache] save error: {e}")


def cget(key: str) -> Optional[Any]:
    return _cache.get(key)


def cset(key: str, val: Any) -> None:
    _cache[key] = val


# ---------------------------------------------------------------------------
# S2 API
# ---------------------------------------------------------------------------

def s2_get(path: str, params: Dict[str, Any], retries: int = 5) -> Optional[Dict]:
    url = f"{S2_BASE}{path}"
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, headers=S2_HEADERS, timeout=30)
            if r.status_code == 200:
                return r.json()
            elif r.status_code == 429:
                wait = min(15 * 2 ** attempt, 120)
                print(f"  [429] sleeping {wait}s …")
                time.sleep(wait)
            elif r.status_code in (500, 502, 503, 504):
                wait = 5 * (attempt + 1)
                print(f"  [HTTP {r.status_code}] sleeping {wait}s …")
                time.sleep(wait)
            elif r.status_code == 404:
                return None
            else:
                print(f"  [HTTP {r.status_code}]")
                break
        except requests.exceptions.Timeout:
            print(f"  [timeout] retry {attempt+1}")
            time.sleep(5)
        except Exception as e:
            print(f"  [err] {e}")
            time.sleep(5)
    return None


def api_sleep() -> None:
    """Standard sleep between API calls."""
    time.sleep(S2_SLEEP)


def search_papers(query: str, max_results: int = 300) -> List[Dict]:
    ckey = f"ps:{query}:{max_results}"
    if (hit := cget(ckey)) is not None:
        return hit

    papers: List[Dict] = []
    offset = 0
    batch  = 100
    fields = "paperId,title,authors,year,venue,externalIds"
    yr     = f"{min(TARGET_YEARS)}-{max(TARGET_YEARS)}"

    while len(papers) < max_results:
        data = s2_get("/paper/search", {
            "query": query, "year": yr,
            "fields": fields, "limit": batch, "offset": offset,
        })
        api_sleep()
        if not data:
            break
        chunk = data.get("data", [])
        if not chunk:
            break
        papers.extend(chunk)
        total = data.get("total", 0)
        offset += batch
        if offset >= min(total, max_results):
            break

    cset(ckey, papers)
    save_cache()
    return papers


def fetch_author_basic(aid: str) -> Optional[Dict]:
    ckey = f"ab:{aid}"
    if (hit := cget(ckey)) is not None:
        return hit

    data = s2_get(f"/author/{aid}",
                  {"fields": "name,affiliations,paperCount,citationCount,hIndex,homepage"})
    api_sleep()
    if data:
        cset(ckey, data)
        save_cache()
    return data


def fetch_author_papers(aid: str) -> List[Dict]:
    ckey = f"ap:{aid}"
    if (hit := cget(ckey)) is not None:
        return hit

    papers: List[Dict] = []
    offset = 0
    batch  = 100
    fields = "paperId,title,year,abstract,venue,citationCount,externalIds,authors"

    while len(papers) < 300:
        data = s2_get(f"/author/{aid}/papers",
                      {"fields": fields, "limit": batch, "offset": offset})
        api_sleep()
        if not data:
            break
        chunk = data.get("data", [])
        if not chunk:
            break
        papers.extend(chunk)
        if len(chunk) < batch:
            break
        offset += batch

    cset(ckey, papers)
    save_cache()
    return papers


# ---------------------------------------------------------------------------
# Domain logic
# ---------------------------------------------------------------------------

def detect_institution(affiliations: List[str]) -> Optional[str]:
    text = " ".join(affiliations or []).lower()
    for inst, kws in INST_KEYWORDS.items():
        if any(kw in text for kw in kws):
            return inst
    return None


def venue_to_conf(venue: str) -> Optional[str]:
    v = (venue or "").lower()
    for conf, pats in CONF_PATTERNS.items():
        if any(p in v for p in pats):
            return conf
    return None


def classify_role(h: int, pc: int, ya: int) -> str:
    h, pc, ya = h or 0, pc or 0, ya or 0
    if h >= 15 or (pc >= 40 and ya >= 8):
        return "professor"
    if h <= 8 and pc <= 25 and ya <= 8:
        return "phd_student"
    return "unknown"


def years_active_fn(papers: List[Dict]) -> int:
    yrs = [p["year"] for p in papers if p.get("year")]
    return (max(yrs) - min(yrs) + 1) if yrs else 0


def conf_papers_for(papers: List[Dict]) -> List[str]:
    result: Set[str] = set()
    for p in papers:
        yr = p.get("year")
        if yr not in TARGET_YEARS:
            continue
        conf = venue_to_conf(p.get("venue", ""))
        if conf:
            result.add(f"{conf} {yr}")
    return sorted(result)


def build_recent_papers(papers: List[Dict]) -> List[Dict]:
    out = []
    for p in papers:
        out.append({
            "title":         p.get("title", ""),
            "year":          p.get("year") or 0,
            "abstract":      (p.get("abstract") or "")[:500],
            "venue":         p.get("venue", "") or "",
            "citationCount": p.get("citationCount", 0),
            "arxivId":       (p.get("externalIds") or {}).get("ArXiv"),
            "s2Url": (
                f"https://www.semanticscholar.org/paper/{p['paperId']}"
                if p.get("paperId") else None
            ),
        })
    out.sort(key=lambda x: x.get("year") or 0, reverse=True)
    return out


def infer_relationships(
    target_id: str, papers: List[Dict], target_h: int
) -> Tuple[Optional[str], List[str]]:
    counts: Dict[str, Dict] = defaultdict(
        lambda: {"n": 0, "name": "", "min_yr": 9999})
    for p in papers:
        yr = p.get("year") or 0
        for a in p.get("authors", []):
            aid = a.get("authorId")
            if not aid or aid == target_id:
                continue
            counts[aid]["n"] += 1
            counts[aid]["name"] = a.get("name", "")
            counts[aid]["min_yr"] = min(counts[aid]["min_yr"], yr)

    top = sorted(
        [(aid, inf) for aid, inf in counts.items() if inf["n"] >= 3],
        key=lambda x: x[1]["n"], reverse=True
    )[:4]

    advisor: Optional[str] = None
    students: List[str] = []
    cur_yr = datetime.now().year

    for aid, inf in top:
        co = fetch_author_basic(aid)
        if not co:
            continue
        ch   = co.get("hIndex") or 0
        name = co.get("name", inf["name"])
        if target_h <= 8 and ch > target_h + 5 and advisor is None:
            advisor = name
        if target_h >= 10 and ch < target_h - 5 and ch <= 8:
            if (cur_yr - inf["min_yr"]) <= 8:
                students.append(name)

    return advisor, students


# ---------------------------------------------------------------------------
# Claude scoring
# ---------------------------------------------------------------------------

def _safe_parse_claude_json(text: str) -> Dict:
    """Parse Claude JSON response with regex fallback for malformed JSON."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        score_match  = re.search(r'"alignment_score"\s*:\s*(\d+)', text)
        reason_match = re.search(r'"alignment_reason"\s*:\s*"([^"]*)"', text)
        return {
            "alignment_score":  int(score_match.group(1)) if score_match else 0,
            "alignment_reason": reason_match.group(1) if reason_match else "",
            "email_draft":      None,
        }


def score_with_claude(r: Dict) -> Tuple[int, str, Optional[str]]:
    if not ANTHROPIC_API_KEY:
        return 0, "No API key", None

    recent = r.get("recent_papers", [])
    if not isinstance(recent, list):
        recent = []

    papers_text = "\n".join(
        f"- [{p.get('venue','')} {p.get('year','')}] {p.get('title','')}: "
        f"{(p.get('abstract') or '')[:160]}"
        for p in recent[:8]
        if isinstance(p, dict)
    ) or "No papers."

    prompt = (
        f"Researcher: {r['name']}\n"
        f"Institution: {r['institution']}\n"
        f"Role: {r['role']}\n"
        f"H-index: {r.get('h_index', 0)}\n"
        f"Target conference papers: {', '.join(r.get('conference_papers', [])) or 'none'}\n\n"
        f"Recent publications:\n{papers_text}\n\n"
        "Rate 0-10 alignment with these research interests:\n"
        + "\n".join(f"- {ri}" for ri in RESEARCH_INTERESTS)
        + "\n\nRespond with JSON. Escape any quotes inside string values with \\\":\n"
        '{"alignment_score": <int 0-10>, "alignment_reason": "<1-2 sentences>", '
        '"email_draft": <null if score<5, else "~80 word personalized outreach email">}'
    )

    try:
        import anthropic
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        msg = client.messages.create(
            model=CLAUDE_MODEL, max_tokens=700,
            messages=[{"role": "user", "content": prompt}]
        )
        obj   = _safe_parse_claude_json(msg.content[0].text)
        score = int(obj.get("alignment_score", 0))
        return score, obj.get("alignment_reason", ""), (obj.get("email_draft") if score >= 5 else None)
    except Exception as e:
        print(f"  [claude] {r['name']}: {e}")
        return 0, f"Error: {e}", None


# ---------------------------------------------------------------------------
# Progress save
# ---------------------------------------------------------------------------

def save_progress(researchers: List[Dict]) -> None:
    out = {
        "fetched_at":        datetime.now(timezone.utc).isoformat(),
        "conferences":       TARGET_CONFERENCES,
        "years":             sorted(TARGET_YEARS),
        "total_researchers": len(researchers),
        "researchers":       researchers,
    }
    try:
        with open(OUTPUT_FILE, "w") as f:
            json.dump(out, f, indent=2, default=str)
        print(f"  [save] {len(researchers)} researchers")
    except Exception as e:
        print(f"  [save] error: {e}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

# Seed S2 author IDs for known HCI/AI-Ed researchers at target institutions.
# Used as a fallback when the S2 search API is rate-limited.
SEED_AUTHOR_IDS: List[Tuple[str, str]] = [
    # CMU (confirmed active)
    ("2219650178", "CMU"),   # Jordan Taylor
    ("1564555946", "UCSD"),  # Stephen MacNeil
    ("2165225404", "CMU"),   # Sireesh Gururaja
    ("35232494",   "CMU"),   # Tongshuang Sherry Wu
    ("1381444447", "CMU"),   # Emmy Liu
    ("2149163534", "CMU"),   # Shuyan Zhou
    ("21626987",   "CMU"),   # Aman Madaan
    ("2313931",    "CMU"),   # Jaromir Savelka
    ("2139750731", "CMU"),   # Jeremiah Milbauer
    ("50685571",   "CMU"),   # Jenny T Liang
    ("2061499362", "CMU"),   # Vijay Viswanathan
    ("1741060",    "MIT"),   # Yiyu Cai
    ("144793710",  "UCSD"),  # James Prather
    # Additional seeds added for future API-enabled enrichment
    ("2191697788", "CMU"),   # Jeffrey Bigham
    ("2109416809", "CMU"),   # Amy Pavel
    ("2056413756", "Stanford"), # Michael Bernstein
    ("40516563",   "Stanford"), # James Landay
    ("145014983",  "Stanford"), # Diyi Yang
    ("5590752",    "Stanford"), # Chris Piech
    ("2165684454", "CMU"),   # Vincent Aleven
    ("144509151",  "CMU"),   # Ken Koedinger
    ("2108258394", "UCSD"),  # Steven Dow
    ("2083006741", "UCSD"),  # Nadir Weibel
]


def run() -> Dict[str, Any]:
    load_cache()

    # ── Phase 1: Paper searches to collect author IDs ──────────────────────
    print("\n=== Phase 1: Paper searches ===")

    # author_id -> {name, conf_paper_labels: set}
    author_map: Dict[str, Dict] = {}
    seen_pids: Set[str] = set()

    for query, conf_label in PAPER_SEARCHES:
        papers = search_papers(query, max_results=300)
        hits   = 0
        for p in papers:
            pid  = p.get("paperId", "")
            year = p.get("year")
            if (pid and pid in seen_pids) or year not in TARGET_YEARS:
                continue
            if pid:
                seen_pids.add(pid)
            hits += 1

            # Tag with whatever conf we guessed from the query;
            # we'll refine with venue_to_conf() later.
            vl = f"{conf_label} {year}"
            for a in p.get("authors", []):
                aid = a.get("authorId")
                if not aid:
                    continue
                if aid not in author_map:
                    author_map[aid] = {"name": a.get("name", ""), "conf_papers": set()}
                author_map[aid]["conf_papers"].add(vl)

        print(f"  {query[:55]!r} -> {len(papers)} papers, {hits} in target years")

    print(f"Candidate authors collected: {len(author_map)}")
    save_cache()

    # ── Phase 2: Filter by institution affiliation ─────────────────────────
    print("\n=== Phase 2: Checking affiliations ===")

    target: List[Dict] = []
    checked = 0
    total   = len(author_map)

    for aid, info in author_map.items():
        checked += 1
        if checked % 100 == 0:
            print(f"  {checked}/{total} checked, {len(target)} matched …")
            save_cache()

        basic = fetch_author_basic(aid)
        if not basic:
            continue
        inst = detect_institution(basic.get("affiliations", []))
        if not inst:
            continue

        target.append({
            "name":            basic.get("name", info["name"]),
            "institution":     inst,
            "s2_author_id":    aid,
            "h_index":         basic.get("hIndex") or 0,
            "paper_count":     basic.get("paperCount") or 0,
            "website":         basic.get("homepage") or None,
            "_conf_papers_hint": sorted(info["conf_papers"]),
        })

    print(f"Authors at target institutions: {len(target)}")

    # Supplement with seed authors if search returned few/no results
    existing_aids_in_target = {a["s2_author_id"] for a in target}
    seed_additions = 0
    for seed_aid, seed_inst in SEED_AUTHOR_IDS:
        if seed_aid in existing_aids_in_target:
            continue
        seed_basic = fetch_author_basic(seed_aid)
        if not seed_basic:
            continue
        target.append({
            "name":            seed_basic.get("name", f"Author {seed_aid}"),
            "institution":     seed_inst,
            "s2_author_id":    seed_aid,
            "h_index":         seed_basic.get("hIndex") or 0,
            "paper_count":     seed_basic.get("paperCount") or 0,
            "website":         seed_basic.get("homepage") or None,
            "_conf_papers_hint": [],
        })
        existing_aids_in_target.add(seed_aid)
        seed_additions += 1

    if seed_additions:
        print(f"Added {seed_additions} researchers from seed list")

    save_cache()

    # ── Phase 3: Enrich – fetch papers, classify role, infer relationships ─
    print("\n=== Phase 3: Enriching authors ===")

    enriched: List[Dict] = []
    for i, auth in enumerate(target):
        if i % 10 == 0:
            print(f"  {i}/{len(target)}: {auth['name']} ({auth['institution']}) …")

        aid    = auth["s2_author_id"]
        papers = fetch_author_papers(aid)

        # Derive accurate conference paper labels from actual venue field
        conf_pps = set(auth["_conf_papers_hint"])
        conf_pps.update(conf_papers_for(papers))

        ya   = years_active_fn(papers)
        h    = auth["h_index"]
        pc   = auth["paper_count"] or len(papers)
        role = classify_role(h, pc, ya)
        adv, students = infer_relationships(aid, papers, h)

        entry: Dict[str, Any] = {
            "name":             auth["name"],
            "institution":      auth["institution"],
            "role":             role,
            "s2_author_id":     aid,
            "h_index":          h,
            "paper_count":      pc,
            "years_active":     ya,
            "email":            None,
            "website":          auth.get("website"),
            "advisor":          adv,
            "phd_students":     students,
            "recent_papers":    build_recent_papers(papers),
            "conference_papers": sorted(conf_pps),
            "alignment_score":  0,
            "alignment_reason": "",
            "email_draft":      None,
        }
        # Only include researchers with conference papers (CHI/AIED/L@S)
        if conf_pps:
            enriched.append(entry)
        else:
            print(f"  Skipping {auth['name']}: no target conference papers found")

        if (i + 1) % 10 == 0:
            save_progress(enriched)

    save_progress(enriched)
    print(f"Enriched {len(enriched)} authors.")

    # ── Phase 4: Claude alignment scoring ─────────────────────────────────
    print("\n=== Phase 4: Claude alignment scoring ===")
    for i, r in enumerate(enriched):
        if i % 5 == 0:
            print(f"  Scoring {i}/{len(enriched)}: {r['name']} …")
        score, reason, draft = score_with_claude(r)
        r["alignment_score"]  = score
        r["alignment_reason"] = reason
        r["email_draft"]      = draft
        time.sleep(0.3)

        if (i + 1) % 10 == 0:
            save_progress(enriched)

    save_progress(enriched)

    return {
        "fetched_at":        datetime.now(timezone.utc).isoformat(),
        "conferences":       TARGET_CONFERENCES,
        "years":             sorted(TARGET_YEARS),
        "total_researchers": len(enriched),
        "researchers":       enriched,
    }


def main() -> None:
    print("=" * 60)
    print("Conference Author Discovery")
    print(f"Conferences:  {TARGET_CONFERENCES}")
    print(f"Years:        {sorted(TARGET_YEARS)}")
    print(f"Institutions: {TARGET_INSTITUTIONS}")
    print(f"Output:       {OUTPUT_FILE}")
    print("=" * 60)

    result = run()

    with open(OUTPUT_FILE, "w") as f:
        json.dump(result, f, indent=2, default=str)

    n  = result["total_researchers"]
    n5 = sum(1 for r in result["researchers"] if r.get("alignment_score", 0) >= 5)
    print(f"\nDone. {n} researchers, {n5} with score >= 5.")
    print(f"Saved -> {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
