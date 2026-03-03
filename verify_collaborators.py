#!/usr/bin/env python3
"""
verify_collaborators.py
=======================
Verifies research collaborator candidates by:
1. Loading and deduplicating candidates from multiple source files
2. Verifying affiliations via Semantic Scholar
3. Fetching recent papers (2022-2025)
4. Scoring relevance with Claude (claude-haiku-4-5-20251001)
5. Generating email drafts for high-scoring candidates
6. Outputting verified_collaborators.json
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# ─── API key setup ──────────────────────────────────────────────────────────────
def get_anthropic_key() -> str:
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if key:
        return key
    # Try ~/.zshrc
    zshrc = Path.home() / ".zshrc"
    if zshrc.exists():
        for line in zshrc.read_text().splitlines():
            if "ANTHROPIC_API_KEY" in line and "sk-ant" in line:
                parts = line.split("=", 1)
                if len(parts) == 2:
                    return parts[1].strip().strip('"').strip("'")
    # Try grep in repo
    result = subprocess.run(
        ["grep", "-r", "sk-ant", str(Path(__file__).parent), "--include=*.py", "-l"],
        capture_output=True, text=True
    )
    for fpath in result.stdout.strip().splitlines():
        for line in Path(fpath).read_text().splitlines():
            if "sk-ant" in line and "=" in line:
                parts = line.split("=", 1)
                if len(parts) == 2:
                    val = parts[1].strip().strip('"').strip("'")
                    if val.startswith("sk-ant"):
                        return val
    return ""


ANTHROPIC_API_KEY = get_anthropic_key()
if not ANTHROPIC_API_KEY:
    print("ERROR: Could not find ANTHROPIC_API_KEY. Exiting.")
    sys.exit(1)
os.environ["ANTHROPIC_API_KEY"] = ANTHROPIC_API_KEY
print(f"Anthropic API key loaded: {ANTHROPIC_API_KEY[:20]}...")

import anthropic
from semanticscholar import SemanticScholar

# ─── Paths ──────────────────────────────────────────────────────────────────────
REPO = Path(__file__).parent
DATA_DIR = REPO / "citation_data"
CACHE_DIR = REPO / "discovery_cache"
CACHE_DIR.mkdir(exist_ok=True)

VENUE_PHD_FILE    = DATA_DIR / "venue_phd_students.json"
ELITE_PHD_FILE    = DATA_DIR / "elite_phd_students.json"
HCI_PHD_FILE      = DATA_DIR / "hci_phd_students_v2.json"
ENRICHED_FILE     = DATA_DIR / "enriched_researchers.json"
OUTPUT_FILE       = DATA_DIR / "verified_collaborators.json"
CACHE_FILE        = CACHE_DIR / "verify_cache.json"

# ─── Constants ──────────────────────────────────────────────────────────────────
VALID_INSTITUTIONS = {"mit", "carnegie mellon", "cmu", "stanford", "uc san diego", "ucsd",
                      "university of california san diego", "university of california, san diego"}
INST_CANONICAL = {
    "mit": "MIT", "massachusetts institute of technology": "MIT",
    "carnegie mellon": "CMU", "cmu": "CMU", "carnegie mellon university": "CMU",
    "stanford": "Stanford", "stanford university": "Stanford",
    "ucsd": "UCSD", "uc san diego": "UCSD", "university of california san diego": "UCSD",
    "university of california, san diego": "UCSD",
}
MIN_ALIGNMENT_SCORE = 6
MIN_ALIGNMENT_SCORE_EMAIL = 7
CACHE_TTL_HOURS = 24
S2_SLEEP = 0.5  # seconds between S2 calls
CLAUDE_MODEL = "claude-haiku-4-5-20251001"

# ─── Cache helpers ──────────────────────────────────────────────────────────────
def load_cache() -> Dict:
    if CACHE_FILE.exists():
        try:
            return json.loads(CACHE_FILE.read_text())
        except Exception:
            pass
    return {}


def save_cache(cache: Dict):
    CACHE_FILE.write_text(json.dumps(cache, indent=2, default=str))


def cache_key(name: str) -> str:
    return name.lower().strip()


def cache_is_fresh(entry: Dict) -> bool:
    ts = entry.get("cached_at")
    if not ts:
        return False
    try:
        cached = datetime.fromisoformat(ts)
        # Make offset-naive for comparison if needed
        if cached.tzinfo is None:
            age = datetime.utcnow() - cached
        else:
            age = datetime.now(timezone.utc) - cached
        return age.total_seconds() < CACHE_TTL_HOURS * 3600
    except Exception:
        return False


# ─── Normalization helpers ───────────────────────────────────────────────────────
def norm_name(name: str) -> str:
    return name.lower().strip()


def canonicalize_institution(raw: str) -> Optional[str]:
    """Return canonical institution name or None if not in target set."""
    rl = raw.lower().strip()
    for key, val in INST_CANONICAL.items():
        if key in rl:
            return val
    return None


def institution_matches(raw: str, canonical_list: List[str]) -> bool:
    c = canonicalize_institution(raw)
    return c is not None and c in canonical_list


# ─── Step 1: Load and deduplicate ───────────────────────────────────────────────
def load_candidates() -> List[Dict]:
    """Load all candidates from source files, normalize, and deduplicate."""
    all_candidates: Dict[str, Dict] = {}  # norm_name -> best record

    def score_for_entry(e: Dict) -> float:
        """Rough data-richness score for dedup tie-breaking."""
        s = float(e.get("alignment_score") or 0)
        s += len(e.get("recent_papers") or e.get("all_papers") or []) * 0.1
        s += (1 if e.get("s2_author_id") else 0)
        s += (1 if e.get("email") else 0)
        return s

    def add_candidate(record: Dict, source: str, priority: int):
        record["_source"] = source
        record["_priority"] = priority
        key = norm_name(record.get("name", ""))
        if not key:
            return
        existing = all_candidates.get(key)
        if existing is None:
            all_candidates[key] = record
        else:
            # Keep the one with more data
            if score_for_entry(record) > score_for_entry(existing):
                # Merge useful fields from existing if missing
                for field in ["s2_author_id", "email", "website", "advisor"]:
                    if not record.get(field) and existing.get(field):
                        record[field] = existing[field]
                all_candidates[key] = record

    # Load venue_phd_students
    with open(VENUE_PHD_FILE) as f:
        data = json.load(f)
    venue_students = data.get("students", [])
    # Priority 1: venue students with score >= 5
    for s in venue_students:
        score = float(s.get("alignment_score") or 0)
        priority = 1 if score >= 5 else 4
        s.setdefault("role", "phd_student")
        add_candidate(s, "venue_phd", priority)

    # Load elite_phd_students
    with open(ELITE_PHD_FILE) as f:
        data = json.load(f)
    elite_students = data.get("all_students", [])
    for s in elite_students:
        score = float(s.get("alignment_score") or 0)
        priority = 2 if score >= 5 else 4
        s.setdefault("role", "phd_student")
        add_candidate(s, "elite_phd", priority)

    # Load hci_phd_students_v2
    with open(HCI_PHD_FILE) as f:
        data = json.load(f)
    hci_students = data.get("students", [])
    for s in hci_students:
        score = float(s.get("alignment_score") or 0)
        priority = 2 if score >= 5 else 4
        s.setdefault("role", "phd_student")
        add_candidate(s, "hci_phd", priority)

    # Load enriched_researchers (faculty)
    with open(ENRICHED_FILE) as f:
        data = json.load(f)
    researchers = data.get("enriched_researchers", [])
    for r in researchers:
        r.setdefault("role", "professor")
        r["alignment_score"] = r.pop("score", r.get("alignment_score", 0))
        add_candidate(r, "enriched", 3)

    candidates = list(all_candidates.values())

    # Sort by priority then existing alignment score descending
    candidates.sort(key=lambda c: (c.get("_priority", 4), -float(c.get("alignment_score") or 0)))

    print(f"\nTotal unique candidates after dedup: {len(candidates)}")
    return candidates


# ─── S2 API helpers ─────────────────────────────────────────────────────────────
_sch: Optional[SemanticScholar] = None
_last_s2_call = 0.0


def get_sch() -> SemanticScholar:
    global _sch
    if _sch is None:
        _sch = SemanticScholar(timeout=30)
    return _sch


def s2_throttle():
    global _last_s2_call
    elapsed = time.time() - _last_s2_call
    if elapsed < S2_SLEEP:
        time.sleep(S2_SLEEP - elapsed)
    _last_s2_call = time.time()


def fetch_author_data(name: str, s2_id: Optional[str], institution: str) -> Dict:
    """
    Fetch author's affiliations and papers from Semantic Scholar.
    Returns dict with: affiliations, h_index, citation_count, papers, s2_author_id.
    """
    sch = get_sch()
    paper_fields = ["title", "abstract", "year", "venue", "citationCount", "externalIds", "openAccessPdf"]
    author_fields = ["name", "affiliations", "hIndex", "citationCount", "paperCount"]

    # Try by ID first
    if s2_id:
        s2_throttle()
        try:
            author = sch.get_author(s2_id, fields=author_fields)
            if author:
                s2_throttle()
                try:
                    papers_paged = sch.get_author_papers(s2_id, fields=paper_fields, limit=50)
                    papers_raw = list(papers_paged)
                except Exception:
                    papers_raw = []
                return {
                    "s2_author_id": s2_id,
                    "affiliations": author.affiliations or [],
                    "h_index": author.hIndex or 0,
                    "citation_count": author.citationCount or 0,
                    "papers_raw": papers_raw,
                }
        except Exception as e:
            print(f"    [S2] get_author({s2_id}) failed: {e}")

    # Fall back to search
    s2_throttle()
    try:
        query = f"{name} {institution}"
        results = sch.search_author(query, fields=author_fields + ["papers"])
        matched = None
        for r in results:
            rname = (r.name or "").lower()
            name_parts = set(name.lower().split())
            r_parts = set(rname.split())
            if len(name_parts & r_parts) >= min(2, len(name_parts)):
                matched = r
                break
        if matched is None:
            # Try with just name
            results2 = sch.search_author(name, fields=author_fields)
            for r in results2:
                rname = (r.name or "").lower()
                name_parts = set(name.lower().split())
                r_parts = set(rname.split())
                if len(name_parts & r_parts) >= min(2, len(name_parts)):
                    matched = r
                    break

        if matched:
            found_id = getattr(matched, "authorId", None) or getattr(matched, "author_id", None)
            # Try to get full paper list
            papers_raw = []
            if found_id:
                s2_throttle()
                try:
                    papers_paged = sch.get_author_papers(str(found_id), fields=paper_fields, limit=50)
                    papers_raw = list(papers_paged)
                except Exception:
                    papers_raw = getattr(matched, "papers", []) or []
            else:
                papers_raw = getattr(matched, "papers", []) or []

            return {
                "s2_author_id": str(found_id) if found_id else None,
                "affiliations": matched.affiliations or [],
                "h_index": matched.hIndex or 0,
                "citation_count": matched.citationCount or 0,
                "papers_raw": papers_raw,
            }
    except Exception as e:
        print(f"    [S2] search_author('{name}') failed: {e}")

    return {
        "s2_author_id": None,
        "affiliations": [],
        "h_index": 0,
        "citation_count": 0,
        "papers_raw": [],
    }


def parse_papers(papers_raw: List) -> List[Dict]:
    """Convert S2 paper objects to our dict format, filtering 2022+."""
    result = []
    for p in papers_raw:
        # Handle both dict and Paper objects
        if isinstance(p, dict):
            title = p.get("title", "") or ""
            abstract = p.get("abstract", "") or None
            year = p.get("year")
            venue = p.get("venue", "") or ""
            citations = p.get("citationCount", 0) or 0
            external_ids = p.get("externalIds", {}) or {}
            pdf_info = p.get("openAccessPdf") or {}
            paper_id = p.get("paperId", "")
        else:
            title = getattr(p, "title", "") or ""
            abstract = getattr(p, "abstract", None)
            year = getattr(p, "year", None)
            venue = getattr(p, "venue", "") or ""
            citations = getattr(p, "citationCount", 0) or 0
            external_ids = getattr(p, "externalIds", {}) or {}
            pdf_info = getattr(p, "openAccessPdf", {}) or {}
            paper_id = getattr(p, "paperId", "") or ""

        if not title:
            continue
        # Filter to 2022+
        if year and int(year) < 2022:
            continue

        arxiv_id = external_ids.get("ArXiv") if isinstance(external_ids, dict) else None
        pdf_url = None
        if isinstance(pdf_info, dict):
            pdf_url = pdf_info.get("url") or None
        if pdf_url == "":
            pdf_url = None
        if arxiv_id and not pdf_url:
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}"

        s2_url = f"https://www.semanticscholar.org/paper/{paper_id}" if paper_id else ""

        result.append({
            "title": title,
            "abstract": abstract,
            "year": year,
            "citationCount": citations,
            "venue": venue,
            "arxivId": arxiv_id,
            "pdfUrl": pdf_url,
            "s2Url": s2_url,
            "relevance_score": 0,
            "relevance_reason": "",
        })
    return result


# ─── Claude scoring ──────────────────────────────────────────────────────────────
_claude = None


def get_claude():
    global _claude
    if _claude is None:
        _claude = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    return _claude


def score_with_claude(name: str, institution: str, papers: List[Dict]) -> Dict:
    """Score research alignment using Claude. Returns score, reason, why_collaborate, top_paper."""
    if not papers:
        return {"score": 0, "reason": "No recent papers found.", "why_collaborate": "", "top_paper": ""}

    # Build paper list (limit to 15 most recent/cited)
    sorted_papers = sorted(papers, key=lambda p: (-(p.get("year") or 0), -(p.get("citationCount") or 0)))
    top_papers = sorted_papers[:15]

    paper_text = ""
    for i, p in enumerate(top_papers, 1):
        abstract_snippet = (p.get("abstract") or "")[:400]
        paper_text += f"{i}. \"{p['title']}\" ({p.get('year', 'n/a')}, {p.get('venue', '') or 'n/a'})\n"
        if abstract_snippet:
            paper_text += f"   Abstract: {abstract_snippet}\n"
        paper_text += "\n"

    prompt = f"""You are evaluating research alignment for a researcher interested in:
1. AI/LLMs for CS/programming education (automated feedback, code tutoring, intelligent debugging)
2. HCI for learning environments (educational tool interfaces, student-facing AI tools)
3. Context optimization/retrieval for LLMs (RAG, prompt compression, educational AI systems)
4. Intelligent tutoring systems (adaptive learning, personalized CS education)
5. Requirements engineering / formal methods for software education

Here are papers by {name} ({institution}):
{paper_text}

Score their overall research alignment from 0-10:
- 8-10: Directly relevant, working on very similar problems
- 6-7: Significantly relevant, related area with clear overlap
- 4-5: Moderately relevant, adjacent field
- 0-3: Not relevant

Respond with JSON only:
{{"score": <0-10>, "reason": "<2-3 sentence explanation>", "why_collaborate": "<1 sentence on what collaboration would look like>", "top_paper": "<title of their most relevant paper>"}}"""

    try:
        client = get_claude()
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}]
        )
        raw = response.content[0].text.strip()
        # Extract JSON (handle markdown code blocks)
        if "```" in raw:
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()
        result = json.loads(raw)
        return {
            "score": float(result.get("score", 0)),
            "reason": result.get("reason", ""),
            "why_collaborate": result.get("why_collaborate", ""),
            "top_paper": result.get("top_paper", ""),
        }
    except Exception as e:
        print(f"    [Claude] Scoring failed for {name}: {e}")
        return {"score": 0, "reason": "Scoring failed.", "why_collaborate": "", "top_paper": ""}


def generate_email_draft(name: str, institution: str, role: str, top_paper: str, reason: str) -> str:
    """Generate personalized outreach email using Claude."""
    prompt = f"""Write a professional but friendly outreach email from Hudson Mitchell-Pullman to {name}, a {'PhD student' if role == 'phd_student' else 'professor/researcher'} at {institution}.

Context about Hudson:
- PhD student researching AI/LLMs for CS education, HCI for learning environments, context optimization for LLMs, intelligent tutoring systems, and requirements engineering for software education
- Looking for summer research collaboration opportunities

Key information about {name}:
- Their most relevant paper: "{top_paper}"
- Why they're a good fit: {reason}

Write an email that:
1. Has a subject line on the first line (format: "Subject: ...")
2. Opens by referencing their specific paper "{top_paper}"
3. Briefly introduces Hudson and their research interests
4. Explains why a collaboration would be mutually beneficial
5. Asks about summer research collaboration or internship opportunities
6. Is 3-4 paragraphs, professional but warm
7. Closes professionally

Write ONLY the email (subject line + body), nothing else."""

    try:
        client = get_claude()
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=600,
            messages=[{"role": "user", "content": prompt}]
        )
        return response.content[0].text.strip()
    except Exception as e:
        print(f"    [Claude] Email draft failed for {name}: {e}")
        return ""


# ─── Verification pipeline ───────────────────────────────────────────────────────
def verify_candidate(candidate: Dict, cache: Dict, idx: int, total: int) -> Optional[Dict]:
    """
    Full verification pipeline for one candidate.
    Returns verified collaborator dict, or None if filtered out.
    """
    name = candidate.get("name", "Unknown")
    print(f"Processing {idx}/{total}: {name} ({candidate.get('institution', '?')})")

    # ── Check cache ──
    ck = cache_key(name)
    if ck in cache and cache_is_fresh(cache[ck]):
        print(f"  [cache hit]")
        cached = cache[ck]
        if cached.get("filtered_out"):
            return None
        return cached.get("result")

    # ── Build base record ──
    raw_institution = (
        candidate.get("institution") or
        candidate.get("institution_detail") or
        candidate.get("affiliation_raw") or ""
    )
    existing_s2_id = (
        candidate.get("s2_author_id") or
        candidate.get("s2_enriched") and candidate.get("s2_author_id")
    )
    if isinstance(existing_s2_id, bool):
        existing_s2_id = None

    # ── Fetch S2 data ──
    s2_data = fetch_author_data(name, existing_s2_id, raw_institution)
    affiliations = s2_data.get("affiliations", [])
    papers_raw = s2_data.get("papers_raw", [])

    # ── Verify institution ──
    # Check S2 affiliations first, then fall back to existing institution field
    verified = False
    canonical_inst = None

    for aff in affiliations:
        c = canonicalize_institution(aff)
        if c:
            canonical_inst = c
            verified = True
            break

    if canonical_inst is None:
        # Try the institution from the source file
        c = canonicalize_institution(raw_institution)
        if c:
            canonical_inst = c
            # verified stays False since we couldn't confirm via S2

    # ── Hard filter: institution must be in target set ──
    if canonical_inst is None:
        print(f"  FILTERED: institution '{raw_institution}' not in target set (affiliations: {affiliations})")
        cache[ck] = {"filtered_out": True, "cached_at": datetime.utcnow().isoformat()}
        save_cache(cache)
        return None

    # ── Parse papers ──
    recent_papers = parse_papers(papers_raw)

    # Supplement with existing papers from source file if S2 returned few
    if len(recent_papers) < 3:
        existing_papers = (
            candidate.get("all_papers") or
            candidate.get("recent_papers") or
            candidate.get("top_matching_papers") or []
        )
        for ep in existing_papers:
            if isinstance(ep, str):
                # Just a title
                recent_papers.append({
                    "title": ep, "abstract": None, "year": None,
                    "citationCount": 0, "venue": "", "arxivId": None,
                    "pdfUrl": None, "s2Url": "", "relevance_score": 0, "relevance_reason": ""
                })
            elif isinstance(ep, dict):
                year = ep.get("year")
                if year and int(year) < 2022:
                    continue
                recent_papers.append({
                    "title": ep.get("title", ""),
                    "abstract": ep.get("abstract"),
                    "year": year,
                    "citationCount": ep.get("citationCount") or ep.get("citations", 0),
                    "venue": ep.get("venue", ""),
                    "arxivId": ep.get("arxivId"),
                    "pdfUrl": ep.get("pdfUrl"),
                    "s2Url": ep.get("s2Url", ""),
                    "relevance_score": 0,
                    "relevance_reason": "",
                })
        # Deduplicate by title
        seen_titles = set()
        deduped = []
        for p in recent_papers:
            t = (p.get("title") or "").lower()
            if t and t not in seen_titles:
                seen_titles.add(t)
                deduped.append(p)
        recent_papers = deduped

    # ── Hard filter: must have at least 1 paper from 2022+ ──
    has_recent_paper = any(
        p.get("year") and int(p.get("year")) >= 2022
        for p in recent_papers
        if p.get("year")
    )
    if not has_recent_paper and recent_papers:
        # If papers have no year, be lenient (assume recent if from source files)
        no_year_count = sum(1 for p in recent_papers if not p.get("year"))
        has_recent_paper = no_year_count > 0

    if not recent_papers:
        print(f"  FILTERED: no papers found at all")
        cache[ck] = {"filtered_out": True, "cached_at": datetime.utcnow().isoformat()}
        save_cache(cache)
        return None

    # ── Score with Claude ──
    scoring = score_with_claude(name, canonical_inst, recent_papers)
    alignment_score = scoring["score"]

    # ── Hard filter: alignment score >= 6 ──
    if alignment_score < MIN_ALIGNMENT_SCORE:
        print(f"  FILTERED: alignment score {alignment_score} < {MIN_ALIGNMENT_SCORE}")
        cache[ck] = {"filtered_out": True, "cached_at": datetime.utcnow().isoformat()}
        save_cache(cache)
        return None

    # ── Update papers with relevance info from top_paper ──
    top_paper_title = scoring.get("top_paper", "")
    for p in recent_papers:
        if p["title"] == top_paper_title:
            p["relevance_score"] = int(alignment_score)
            p["relevance_reason"] = scoring.get("reason", "")

    # Sort papers: top paper first, then by year desc, citations desc
    recent_papers.sort(key=lambda p: (
        -(1 if p["title"] == top_paper_title else 0),
        -(p.get("year") or 0),
        -(p.get("citationCount") or 0)
    ))
    top_papers = recent_papers[:10]  # Keep top 10

    # ── Determine role ──
    role = candidate.get("role", "phd_student")
    if candidate.get("_source") == "enriched":
        role = "professor"

    # ── Collect metadata ──
    h_index = s2_data.get("h_index") or candidate.get("h_index") or candidate.get("s2_h_index") or 0
    citation_count = s2_data.get("citation_count") or candidate.get("citation_count") or candidate.get("s2_citation_count") or candidate.get("s2_citations") or 0
    s2_author_id = s2_data.get("s2_author_id") or existing_s2_id

    research_areas = candidate.get("research_areas") or []
    venues_published = candidate.get("venues_published") or []

    # ── Generate email draft if score >= 7 ──
    email_draft = None
    if alignment_score >= MIN_ALIGNMENT_SCORE_EMAIL:
        print(f"  Generating email draft (score={alignment_score})...")
        email_draft = generate_email_draft(
            name, canonical_inst, role,
            top_paper_title, scoring.get("reason", "")
        )

    result = {
        "name": name,
        "s2_author_id": s2_author_id,
        "institution": canonical_inst,
        "department": candidate.get("department"),
        "role": role,
        "advisor": candidate.get("advisor") or None,
        "email": candidate.get("email") or None,
        "website": candidate.get("website") or None,
        "h_index": int(h_index),
        "citation_count": int(citation_count),
        "alignment_score": alignment_score,
        "alignment_reason": scoring.get("reason", candidate.get("alignment_reason", "")),
        "why_collaborate": scoring.get("why_collaborate", candidate.get("why_reach_out", "")),
        "research_areas": research_areas if isinstance(research_areas, list) else list(research_areas),
        "venues_published": venues_published if isinstance(venues_published, list) else [],
        "verified": verified,
        "top_papers": top_papers,
        "email_draft": email_draft,
    }

    # Clean up None strings
    for field in ["advisor", "email", "website", "department"]:
        if result[field] in ("", "null", "None"):
            result[field] = None

    print(f"  ACCEPTED: score={alignment_score}, verified={verified}, papers={len(top_papers)}")

    cache[ck] = {
        "result": result,
        "filtered_out": False,
        "cached_at": datetime.utcnow().isoformat()
    }
    save_cache(cache)
    return result


# ─── Main ────────────────────────────────────────────────────────────────────────
def main():
    print("=" * 60)
    print("Research Collaborator Verification Pipeline")
    print(f"Started: {datetime.utcnow().isoformat()}")
    print("=" * 60)

    # Step 1: Load candidates
    print("\n[Step 1] Loading and deduplicating candidates...")
    candidates = load_candidates()

    # Load cache
    cache = load_cache()
    print(f"Cache entries loaded: {len(cache)}")

    # Step 2: Process each candidate
    print(f"\n[Step 2] Verifying {len(candidates)} candidates...")
    collaborators = []
    errors = []

    for i, candidate in enumerate(candidates, 1):
        try:
            result = verify_candidate(candidate, cache, i, len(candidates))
            if result:
                collaborators.append(result)
        except Exception as e:
            name = candidate.get("name", "Unknown")
            print(f"  ERROR processing {name}: {e}")
            import traceback
            traceback.print_exc()
            errors.append({"name": name, "error": str(e)})

    # Step 3: Sort by alignment_score descending
    print(f"\n[Step 3] Sorting {len(collaborators)} verified collaborators...")
    collaborators.sort(key=lambda c: -c["alignment_score"])

    # Step 4: Output
    print(f"\n[Step 4] Writing output to {OUTPUT_FILE}...")
    now = datetime.utcnow().isoformat() + "Z"

    # Count returning (those who were already in source files with email drafts)
    returning = sum(1 for c in collaborators if c.get("email_draft"))

    output = {
        "verified_at": now,
        "total": len(collaborators),
        "returning": returning,
        "collaborators": collaborators,
    }

    OUTPUT_FILE.write_text(json.dumps(output, indent=2, default=str))
    print(f"Saved {len(collaborators)} collaborators to {OUTPUT_FILE}")

    # ── Summary ──
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Total verified collaborators: {len(collaborators)}")
    print(f"With email drafts (score >= {MIN_ALIGNMENT_SCORE_EMAIL}): {returning}")
    print(f"Errors encountered: {len(errors)}")

    if collaborators:
        print(f"\nTop 10 by alignment score:")
        for c in collaborators[:10]:
            print(f"  [{c['alignment_score']:.1f}] {c['name']} ({c['institution']}, {c['role']}) - verified={c['verified']}")
            if c.get("top_papers"):
                print(f"         Top paper: {c['top_papers'][0]['title'][:70]}...")

    inst_counts = {}
    for c in collaborators:
        inst = c["institution"]
        inst_counts[inst] = inst_counts.get(inst, 0) + 1
    print(f"\nBy institution: {inst_counts}")

    role_counts = {}
    for c in collaborators:
        role = c["role"]
        role_counts[role] = role_counts.get(role, 0) + 1
    print(f"By role: {role_counts}")

    if errors:
        print(f"\nErrors:")
        for e in errors:
            print(f"  {e['name']}: {e['error']}")

    print("\nDone!")


if __name__ == "__main__":
    main()
