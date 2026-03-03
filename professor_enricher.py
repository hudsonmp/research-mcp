"""
Professor Enricher - Phase 2
Scrapes professor/lab pages and extracts PhD students, emails, papers.
Uses Semantic Scholar API + BeautifulSoup (fallback when Firecrawl unavailable).
"""

import os
import re
import json
import time
import logging
import requests
from pathlib import Path
from datetime import datetime
from typing import Optional
from bs4 import BeautifulSoup

# Try Firecrawl; fall back silently if no key configured
try:
    from firecrawl import FirecrawlApp
    _firecrawl_available = True
except ImportError:
    _firecrawl_available = False

import anthropic

# ── Configuration ─────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
CITATION_DIR = BASE_DIR / "citation_data"
S2_CACHE_DIR = BASE_DIR / "s2_cache"
S2_CACHE_DIR.mkdir(exist_ok=True)

S2_API_BASE = "https://api.semanticscholar.org/graph/v1"
S2_RATE_LIMIT = 2.0          # seconds between requests
SIMILARITY_THRESHOLD = 0.35  # cosine-similarity cutoff for student relevance
FIRECRAWL_API_KEY = os.environ.get("FIRECRAWL_API_KEY", "")

# Research interest embedding keywords (used for similarity scoring)
INTEREST_KEYWORDS = {
    "cs education", "programming education", "llm", "large language model",
    "ai in education", "requirement engineering", "requirements engineering",
    "software engineering education", "code generation", "github copilot",
    "generative ai", "ai tutor", "intelligent tutoring", "novice programmers",
    "computing education", "prompt engineering"
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S"
)
log = logging.getLogger(__name__)

# ── Helpers ────────────────────────────────────────────────────────────────────

def _s2_get(path: str, params: dict = None, retries: int = 3) -> Optional[dict]:
    """Rate-limited Semantic Scholar GET with retry."""
    url = f"{S2_API_BASE}{path}"
    for attempt in range(retries):
        try:
            time.sleep(S2_RATE_LIMIT)
            r = requests.get(url, params=params, timeout=15,
                             headers={"User-Agent": "ResearchEnricher/1.0"})
            if r.status_code == 429:
                log.warning("S2 rate-limited; sleeping 10s")
                time.sleep(10)
                continue
            if r.status_code == 200:
                return r.json()
            log.warning("S2 %s → %d", path, r.status_code)
            return None
        except Exception as exc:
            log.error("S2 request error (%s): %s", path, exc)
            time.sleep(3)
    return None


def _web_get(url: str, timeout: int = 15) -> Optional[str]:
    """Plain HTTP GET, returns text."""
    try:
        r = requests.get(url, timeout=timeout,
                         headers={"User-Agent": "Mozilla/5.0 ResearchBot/1.0"})
        if r.status_code == 200:
            return r.text
        return None
    except Exception as exc:
        log.debug("HTTP error %s: %s", url, exc)
        return None


def _scrape_url(url: str) -> str:
    """
    Try Firecrawl first; fall back to requests+BeautifulSoup.
    Returns markdown-ish text suitable for Claude extraction.
    """
    if _firecrawl_available and FIRECRAWL_API_KEY:
        try:
            app = FirecrawlApp(api_key=FIRECRAWL_API_KEY)
            result = app.scrape_url(url, params={"formats": ["markdown"]})
            md = result.get("markdown") or ""
            if md:
                return md[:8000]
        except Exception as exc:
            log.debug("Firecrawl failed for %s: %s", url, exc)

    # BeautifulSoup fallback
    html = _web_get(url)
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    text = soup.get_text(separator="\n", strip=True)
    # Collapse runs of blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text[:8000]


def _claude_extract(content: str, prompt: str) -> dict:
    """Call Claude to extract structured data from page content."""
    if not content.strip():
        return {}
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        log.error("ANTHROPIC_API_KEY not set")
        return {}
    client = anthropic.Anthropic(api_key=api_key)
    try:
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=2048,
            messages=[{
                "role": "user",
                "content": f"{prompt}\n\nPage content:\n{content}\n\nReturn valid JSON only."
            }]
        )
        raw = response.content[0].text.strip()
        # Strip markdown code fences if present
        raw = re.sub(r"^```(?:json)?", "", raw).strip()
        raw = re.sub(r"```$", "", raw).strip()
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        log.warning("Claude JSON parse error: %s", exc)
        return {}
    except Exception as exc:
        log.error("Claude API error: %s", exc)
        return {}


# ── Semantic Scholar helpers ───────────────────────────────────────────────────

def s2_search_author(name: str) -> Optional[dict]:
    """Search S2 for an author by name; return best match."""
    cache_key = S2_CACHE_DIR / f"author_search_{name.lower().replace(' ', '_')}.json"
    if cache_key.exists():
        try:
            return json.loads(cache_key.read_text())
        except Exception:
            pass
    data = _s2_get("/author/search", {"query": name, "fields": "authorId,name,affiliations,homepage,citationCount,hIndex,paperCount"})
    if not data or not data.get("data"):
        return None
    # Pick best match by name similarity
    best = None
    best_score = 0
    name_lower = name.lower()
    for author in data["data"]:
        aname = author.get("name", "").lower()
        # Simple token overlap score
        score = len(set(name_lower.split()) & set(aname.split()))
        if score > best_score:
            best_score = score
            best = author
    if best:
        cache_key.write_text(json.dumps(best, indent=2))
    return best


def s2_get_author_papers(author_id: str, limit: int = 50) -> list:
    """Fetch recent papers for an author."""
    cache_key = S2_CACHE_DIR / f"author_papers_{author_id}.json"
    if cache_key.exists():
        try:
            cached = json.loads(cache_key.read_text())
            if isinstance(cached, list):
                return cached
        except Exception:
            pass
    fields = "paperId,title,year,citationCount,authors,abstract,externalIds"
    data = _s2_get(f"/author/{author_id}/papers",
                   {"fields": fields, "limit": limit, "sort": "citationCount"})
    papers = data.get("data", []) if data else []
    cache_key.write_text(json.dumps(papers, indent=2))
    return papers


def s2_get_author_details(author_id: str) -> Optional[dict]:
    """Fetch full author profile from S2."""
    cache_key = S2_CACHE_DIR / f"author_detail_{author_id}.json"
    if cache_key.exists():
        try:
            return json.loads(cache_key.read_text())
        except Exception:
            pass
    fields = "authorId,name,affiliations,homepage,citationCount,hIndex,paperCount"
    data = _s2_get(f"/author/{author_id}", {"fields": fields})
    if data:
        cache_key.write_text(json.dumps(data, indent=2))
    return data


# ── Core: enrich one professor ─────────────────────────────────────────────────

INSTITUTION_DOMAINS = {
    "carnegie mellon university": "cmu.edu",
    "carnegie mellon": "cmu.edu",
    "stanford university": "stanford.edu",
    "stanford": "stanford.edu",
    "mit": "mit.edu",
    "massachusetts institute of technology": "mit.edu",
    "harvard university": "harvard.edu",
    "harvard": "harvard.edu",
    "uc berkeley": "berkeley.edu",
    "university of california, berkeley": "berkeley.edu",
    "university of california berkeley": "berkeley.edu",
    "uc san diego": "ucsd.edu",
    "university of california, san diego": "ucsd.edu",
    "university of california san diego": "ucsd.edu",
    "university of washington": "uw.edu",
    "university of auckland": "auckland.ac.nz",
    "university college dublin": "ucd.ie",
    "abilene christian university": "acu.edu",
    "university of helsinki": "helsinki.fi",
    "aalto university": "aalto.fi",
    "virginia tech": "vt.edu",
    "virginia polytechnic institute": "vt.edu",
    "unc charlotte": "uncc.edu",
    "university of north carolina at charlotte": "uncc.edu",
    "victoria university of wellington": "vuw.ac.nz",
    "university of toronto": "utoronto.ca",
    "university of british columbia": "ubc.ca",
    "georgia tech": "gatech.edu",
    "georgia institute of technology": "gatech.edu",
    "illinois institute of technology": "iit.edu",
    "university of illinois": "illinois.edu",
    "university of michigan": "umich.edu",
    "penn state": "psu.edu",
    "pennsylvania state university": "psu.edu",
    "purdue university": "purdue.edu",
    "ohio state university": "osu.edu",
    "university of texas": "utexas.edu",
    "university of california, irvine": "uci.edu",
    "uc irvine": "uci.edu",
    "university of southern california": "usc.edu",
    "columbia university": "columbia.edu",
    "cornell university": "cornell.edu",
    "yale university": "yale.edu",
    "princeton university": "princeton.edu",
    "duke university": "duke.edu",
    "north carolina state university": "ncsu.edu",
    "nc state": "ncsu.edu",
}


def guess_email(name: str, institution: str) -> str:
    """Generate institutional email from name + institution."""
    parts = name.lower().split()
    if len(parts) < 2:
        return f"{name.lower().replace(' ', '.')}@institution.edu"
    first, last = parts[0], parts[-1]
    domain = None
    inst_lower = institution.lower().strip()
    for key, dom in INSTITUTION_DOMAINS.items():
        if key in inst_lower or inst_lower in key:
            domain = dom
            break
    if not domain:
        # crude: take first real word of institution
        words = [w for w in inst_lower.split() if len(w) > 3 and w not in {"the", "of", "at", "and"}]
        domain = (words[0] if words else "institution") + ".edu"
    return f"{first}.{last}@{domain}"


def _keyword_similarity(text: str) -> float:
    """Rough similarity to our research interests based on keyword overlap."""
    text_lower = text.lower()
    matches = sum(1 for kw in INTEREST_KEYWORDS if kw in text_lower)
    return min(1.0, matches / max(len(INTEREST_KEYWORDS) * 0.3, 1))


def _is_recent(papers: list) -> bool:
    """Check whether any paper was published 2023-2026."""
    for p in papers:
        yr = p.get("year") or 0
        if int(yr) >= 2023:
            return True
    return False


def enrich_professor(professor: dict, log_entries: list) -> dict:
    """
    Given a professor record, enrich with:
    - Affiliation from S2
    - Email (S2 homepage-based or guessed)
    - Lab name / URL (from page scrape + Claude)
    - PhD students found on lab page
    - Each student enriched via S2
    Returns updated professor dict.
    """
    name = professor.get("name", "Unknown")
    s2_id = professor.get("s2_author_id")
    institution = professor.get("institution", "Unknown")
    log.info("=== Enriching: %s (s2=%s) ===", name, s2_id)
    log_entries.append({"professor": name, "started": datetime.now().isoformat()})

    # ── Step 1: Fetch/confirm S2 author ───────────────────────────────────────
    s2_detail = None
    homepage = None

    if s2_id:
        s2_detail = s2_get_author_details(s2_id)
    else:
        # Search by name
        s2_detail = s2_search_author(name)
        if s2_detail:
            s2_id = s2_detail.get("authorId")
            professor["s2_author_id"] = s2_id

    if s2_detail:
        # Update institution if missing
        affiliations = s2_detail.get("affiliations", [])
        if affiliations and institution in ("Unknown", "", None):
            institution = affiliations[0] if isinstance(affiliations[0], str) else affiliations[0].get("name", institution)
            professor["institution"] = institution
        homepage = s2_detail.get("homepage")
        if s2_id:
            professor["s2_author_id"] = s2_id
        professor["s2_h_index"] = s2_detail.get("hIndex")
        professor["s2_citation_count"] = s2_detail.get("citationCount")
        professor["s2_paper_count"] = s2_detail.get("paperCount")

    log_entries[-1]["s2_resolved"] = bool(s2_detail)
    log_entries[-1]["s2_id"] = s2_id
    log_entries[-1]["institution"] = institution

    # ── Step 2: Scrape homepage / faculty page ─────────────────────────────────
    page_content = ""
    lab_url = None

    if homepage:
        log.info("  Scraping homepage: %s", homepage)
        page_content = _scrape_url(homepage)

    if not page_content and institution != "Unknown":
        # Try constructing a faculty page URL from institution domain
        parts = name.lower().split()
        if len(parts) >= 2:
            domain = None
            inst_lower = institution.lower()
            for key, dom in INSTITUTION_DOMAINS.items():
                if key in inst_lower:
                    domain = dom
                    break
            if domain:
                guessed_url = f"https://www.{domain}/~{parts[0]}{parts[-1]}"
                log.info("  Trying guessed faculty page: %s", guessed_url)
                page_content = _scrape_url(guessed_url)

    # ── Step 3: Claude extraction ──────────────────────────────────────────────
    extracted = {}
    if page_content:
        prompt = """Extract from this faculty/lab page:
1. "email": professor's email address (string or null)
2. "lab_name": name of their lab or research group (string or null)
3. "lab_url": URL of their lab website (string or null)
4. "phd_students": list of objects {name, year_started, research_area, website, email}
5. "recent_papers": list of objects {title, year, venue} for papers 2023-2026

Return a single JSON object with these keys."""
        extracted = _claude_extract(page_content, prompt)
        log.info("  Claude extracted: email=%s, students=%d, papers=%d",
                 extracted.get("email"),
                 len(extracted.get("phd_students", [])),
                 len(extracted.get("recent_papers", [])))
        log_entries[-1]["scraped_homepage"] = bool(page_content)
        log_entries[-1]["claude_extracted"] = bool(extracted)

    # ── Step 4: Apply extracted data ──────────────────────────────────────────
    if extracted.get("email") and "@" in extracted["email"]:
        professor["email"] = extracted["email"]
    else:
        professor["email"] = guess_email(name, institution)

    if extracted.get("lab_name"):
        professor["lab_name"] = extracted["lab_name"]
    if extracted.get("lab_url"):
        lab_url = extracted["lab_url"]
        professor["lab_url"] = lab_url

    # ── Step 5: Scrape lab page for more students ──────────────────────────────
    lab_students_raw = []
    if lab_url and lab_url != homepage:
        log.info("  Scraping lab page: %s", lab_url)
        lab_content = _scrape_url(lab_url)
        if lab_content:
            lab_prompt = """From this lab/research group page, extract all current PhD students and postdocs:
For each person: {name, role (phd_student/postdoc/researcher), year, research_area, website, email}
Also note any recently graduated students (past 3 years).
Return JSON: {"current_students": [...], "graduated_students": [...]}"""
            lab_data = _claude_extract(lab_content, lab_prompt)
            lab_students_raw = lab_data.get("current_students", [])
            log.info("  Lab page: %d students found", len(lab_students_raw))

    # Merge page students
    all_page_students = extracted.get("phd_students", []) + lab_students_raw

    # ── Step 6: Enrich students via Semantic Scholar ───────────────────────────
    existing_students = professor.get("phd_students", [])
    existing_names = {s.get("name", "").lower() for s in existing_students}

    enriched_students = list(existing_students)  # keep existing

    for stud in all_page_students:
        stud_name = stud.get("name", "").strip()
        if not stud_name or stud_name.lower() in existing_names:
            continue

        log.info("    Student lookup: %s", stud_name)
        s2_stud = s2_search_author(stud_name)
        if not s2_stud:
            # Add with minimal info
            enriched_students.append({
                "name": stud_name,
                "s2_author_id": None,
                "h_index": 0,
                "citation_count": 0,
                "paper_count": 0,
                "research_area": stud.get("research_area", ""),
                "website": stud.get("website"),
                "email": stud.get("email"),
                "is_active": True,
                "confidence": "low",
                "source": "web_scrape"
            })
            existing_names.add(stud_name.lower())
            continue

        stud_id = s2_stud.get("authorId")
        stud_papers = s2_get_author_papers(stud_id) if stud_id else []
        is_active = _is_recent(stud_papers)
        recent_papers = [
            {"title": p.get("title"), "year": p.get("year"), "citations": p.get("citationCount", 0)}
            for p in stud_papers if (p.get("year") or 0) >= 2023
        ][:5]

        # Compute rough similarity
        all_text = " ".join([
            stud_name,
            stud.get("research_area", ""),
            " ".join(p.get("title", "") for p in stud_papers[:10])
        ])
        sim = _keyword_similarity(all_text)

        enriched_students.append({
            "name": stud_name,
            "s2_author_id": stud_id,
            "h_index": s2_stud.get("hIndex", 0),
            "citation_count": s2_stud.get("citationCount", 0),
            "paper_count": s2_stud.get("paperCount", 0),
            "research_area": stud.get("research_area", ""),
            "website": stud.get("website"),
            "email": stud.get("email"),
            "is_active": is_active,
            "recent_papers": recent_papers,
            "semantic_similarity": round(sim, 3),
            "confidence": "medium",
            "source": "web_scrape+s2"
        })
        existing_names.add(stud_name.lower())

    professor["phd_students"] = enriched_students
    professor["phd_student_count"] = len(enriched_students)
    professor["enriched_at"] = datetime.now().isoformat()
    professor["s2_enriched"] = True

    log_entries[-1]["students_found"] = len(enriched_students)
    log_entries[-1]["completed"] = datetime.now().isoformat()
    log.info("  Done: %d total students, email=%s", len(enriched_students), professor.get("email"))
    return professor
