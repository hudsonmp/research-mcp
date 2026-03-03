"""
Elite PhD Discovery Script
Crawls MIT, CMU, and Stanford lab pages to find PhD students
aligned with AI education, context optimization, HCI cognition,
requirement engineering, and intelligent tutoring research.
"""

import os
import sys
import json
import time
import logging
import requests
import re
from pathlib import Path
from datetime import datetime
from typing import Optional

import anthropic
from firecrawl import FirecrawlApp

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("/tmp/elite_phd_discovery.log"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger(__name__)

# ── Clients ───────────────────────────────────────────────────────────────────
FIRECRAWL_API_KEY = "fc-d7c2016af07849bca5e53a88d0540802"
firecrawl = FirecrawlApp(api_key=FIRECRAWL_API_KEY)
claude = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

# ── Paths ─────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
CITATION_DATA_DIR = BASE_DIR / "citation_data"
CITATION_DATA_DIR.mkdir(exist_ok=True)
OUTPUT_FILE = CITATION_DATA_DIR / "elite_phd_students.json"

# ── Research interest profile ─────────────────────────────────────────────────
RESEARCH_INTERESTS = """
1. AI/LLMs applied to CS education and pedagogy – automated tutoring, code explanation,
   curriculum generation, student modeling, formative feedback.
2. Context optimization and compression for LLMs – context window management, RAG,
   retrieval-augmented generation, prompt compression, long-context reasoning.
3. HCI for human cognition – attention, memory, learning, cognitive load, reading,
   note-taking, knowledge management, augmented cognition.
4. Requirements engineering and software specification – natural language requirements,
   specification mining, formal verification from prose, traceability.
5. Intelligent tutoring systems and automated feedback – adaptive learning, knowledge
   tracing, hint generation, misconception detection, educational data mining.
"""

# ── Target URLs ───────────────────────────────────────────────────────────────
CMU_URLS = [
    ("CMU", "HCII", "https://hcii.cmu.edu/people/phd-students"),
    ("CMU", "LTI", "https://lti.cmu.edu/people/students/"),
    ("CMU", "SCS/ISR", "https://www.isri.cmu.edu/people/grad-students.html"),
    ("CMU", "S3D", "https://s3d.cmu.edu/people/graduate-students.html"),
    ("CMU", "CS", "https://csd.cmu.edu/people/grad-students"),
]

STANFORD_URLS = [
    ("Stanford", "HCI", "https://hci.stanford.edu/people/"),
    ("Stanford", "HAI", "https://hai.stanford.edu/people"),
    ("Stanford", "NLP", "https://nlp.stanford.edu/people.shtml"),
    ("Stanford", "AI Lab", "https://ai.stanford.edu/people/students"),
    ("Stanford", "SNAP", "https://snap.stanford.edu/"),
]

MIT_URLS = [
    ("MIT", "CSAIL", "https://www.csail.mit.edu/research"),
    ("MIT", "HCI Eng", "https://hci.mit.edu/people"),
    ("MIT", "Education", "https://education.mit.edu/people"),
    ("MIT", "Media Lab", "https://www.media.mit.edu/groups/"),
    ("MIT", "EECS", "https://www.eecs.mit.edu/research/graduate-research/"),
]

ALL_URLS = CMU_URLS + STANFORD_URLS + MIT_URLS


# ── Crawl helpers ─────────────────────────────────────────────────────────────

def crawl_lab_page(url: str) -> str:
    """Scrape a lab page with Firecrawl, return markdown text."""
    try:
        log.info(f"Crawling: {url}")
        result = firecrawl.scrape(url, formats=["markdown"], only_main_content=True)
        # result is a Document object; access .markdown attribute
        content = getattr(result, "markdown", None) or ""
        if not content and isinstance(result, dict):
            content = result.get("markdown", "") or ""
        log.info(f"  Got {len(content)} chars from {url}")
        return content
    except Exception as e:
        log.warning(f"  Firecrawl error on {url}: {e}")
        return ""


def extract_students_from_page(content: str, institution: str, department: str) -> list:
    """Use Claude to pull structured PhD student records from scraped markdown."""
    if not content.strip():
        return []
    prompt = f"""You are parsing a university lab webpage for {institution} ({department}).

Extract every PhD student listed. For each student return a JSON object with exactly these keys:
- "name": full name string
- "research_areas": list of strings (topics from their bio/description)
- "advisor": advisor name string or ""
- "website": personal URL string or ""
- "email": email address string or ""
- "year": year or status string (e.g. "3rd year", "G3", "graduating 2025") or ""

Rules:
- Only include PhD students, NOT faculty, postdocs, staff, or alumni (unless clearly labelled current).
- If the page has no student listings at all, return [].
- Return ONLY a valid JSON array, no prose, no markdown fences.

Page content (first 7000 chars):
{content[:7000]}"""
    try:
        resp = claude.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=4096,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = resp.content[0].text.strip()
        # Strip potential markdown fences
        raw = re.sub(r"^```[a-z]*\n?", "", raw)
        raw = re.sub(r"\n?```$", "", raw)
        students = json.loads(raw)
        if not isinstance(students, list):
            return []
        log.info(f"  Extracted {len(students)} students from {institution}/{department}")
        return students
    except Exception as e:
        log.warning(f"  Claude extraction error ({institution}/{department}): {e}")
        return []


# ── Semantic Scholar lookup ───────────────────────────────────────────────────

def search_semantic_scholar(name: str, institution: str) -> dict:
    """Return author metadata + recent papers from Semantic Scholar."""
    try:
        url = "https://api.semanticscholar.org/graph/v1/author/search"
        params = {
            "query": f"{name} {institution}",
            "fields": "name,hIndex,citationCount,paperCount,papers.title,papers.year,papers.abstract",
            "limit": 3,
        }
        resp = requests.get(url, params=params, timeout=15)
        if resp.status_code != 200:
            return {}
        data = resp.json().get("data", [])
        if not data:
            return {}
        # Take top result
        author = data[0]
        papers = author.get("papers", [])
        # Sort newest first
        papers.sort(key=lambda p: p.get("year") or 0, reverse=True)
        recent = [p for p in papers if (p.get("year") or 0) >= 2023]
        return {
            "s2_name": author.get("name", ""),
            "h_index": author.get("hIndex", 0),
            "citation_count": author.get("citationCount", 0),
            "paper_count": author.get("paperCount", 0),
            "recent_papers": [
                {"title": p.get("title", ""), "year": p.get("year"), "abstract": (p.get("abstract") or "")[:300]}
                for p in recent[:5]
            ],
            "is_active": len(recent) > 0,
        }
    except Exception as e:
        log.warning(f"  S2 error for {name}: {e}")
        return {}


def crawl_student_website(url: str) -> str:
    """Crawl a student's personal site for their research statement."""
    if not url or not url.startswith("http"):
        return ""
    try:
        result = firecrawl.scrape(url, formats=["markdown"], only_main_content=True)
        content = getattr(result, "markdown", None) or ""
        if not content and isinstance(result, dict):
            content = result.get("markdown", "") or ""
        return content[:3000]
    except Exception as e:
        log.debug(f"  Could not crawl student site {url}: {e}")
        return ""


# ── Alignment scoring ─────────────────────────────────────────────────────────

def score_student_alignment(student: dict, s2_data: dict, website_text: str) -> dict:
    """Ask Claude to rate 1-10 fit and give a 1-sentence reason."""
    research_blob = " | ".join(student.get("research_areas", []))
    papers_blob = "; ".join(
        f"{p['title']} ({p['year']})" for p in s2_data.get("recent_papers", [])
    )
    prompt = f"""Rate how well this PhD student's research fits with these interest areas:

INTEREST AREAS:
{RESEARCH_INTERESTS}

STUDENT: {student.get('name', '')} @ {student.get('institution', '')} ({student.get('department', '')})
RESEARCH AREAS: {research_blob}
ADVISOR: {student.get('advisor', '')}
RECENT PAPERS (2023-2026): {papers_blob or 'none found'}
WEBSITE SNIPPET: {website_text[:500] if website_text else 'none'}

Respond with ONLY valid JSON, no markdown:
{{"score": <integer 1-10>, "reason": "<one sentence>", "recommended_for_outreach": <true or false>, "why_reach_out": "<one sentence or empty string>"}}

Score guide: 8-10 = strong direct overlap; 6-7 = moderate overlap; 4-5 = tangential; 1-3 = poor fit."""
    try:
        resp = claude.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=256,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = resp.content[0].text.strip()
        raw = re.sub(r"^```[a-z]*\n?", "", raw)
        raw = re.sub(r"\n?```$", "", raw)
        return json.loads(raw)
    except Exception as e:
        log.warning(f"  Scoring error for {student.get('name')}: {e}")
        return {"score": 0, "reason": "scoring error", "recommended_for_outreach": False, "why_reach_out": ""}


# ── Main pipeline ─────────────────────────────────────────────────────────────

def run_discovery():
    log.info("=" * 70)
    log.info("ELITE PhD DISCOVERY  —  MIT / CMU / Stanford")
    log.info("=" * 70)

    all_students = []
    seen_names = set()

    for (institution, department, url) in ALL_URLS:
        log.info(f"\n--- {institution} / {department} ---")
        content = crawl_lab_page(url)
        raw_students = extract_students_from_page(content, institution, department)

        for s in raw_students:
            name = (s.get("name") or "").strip()
            if not name or name.lower() in seen_names:
                continue
            seen_names.add(name.lower())

            record = {
                "name": name,
                "institution": institution,
                "department": department,
                "advisor": s.get("advisor", ""),
                "research_areas": s.get("research_areas", []),
                "email": s.get("email", ""),
                "website": s.get("website", ""),
                "year": s.get("year", ""),
                # will be filled below
                "alignment_score": 0.0,
                "alignment_reason": "",
                "recommended_for_outreach": False,
                "why_reach_out": "",
                "recent_papers": [],
                "is_active": False,
                "h_index": 0,
                "citation_count": 0,
            }
            all_students.append(record)

        # Polite delay between pages
        time.sleep(1.5)

    log.info(f"\nTotal unique students found from page crawls: {len(all_students)}")

    # ── Deep profiling ────────────────────────────────────────────────────────
    log.info("\nStarting deep profiling (S2 + website + scoring)...")

    for i, student in enumerate(all_students):
        name = student["name"]
        inst = student["institution"]
        log.info(f"[{i+1}/{len(all_students)}] Profiling: {name} ({inst})")

        # 1. Semantic Scholar
        s2 = search_semantic_scholar(name, inst)
        if s2:
            student["recent_papers"] = s2.get("recent_papers", [])
            student["is_active"] = s2.get("is_active", False)
            student["h_index"] = s2.get("h_index", 0)
            student["citation_count"] = s2.get("citation_count", 0)

        # 2. Personal website
        website_text = crawl_student_website(student.get("website", ""))

        # 3. Alignment score
        score_data = score_student_alignment(student, s2 or {}, website_text)
        student["alignment_score"] = float(score_data.get("score", 0))
        student["alignment_reason"] = score_data.get("reason", "")
        student["recommended_for_outreach"] = bool(score_data.get("recommended_for_outreach", False))
        student["why_reach_out"] = score_data.get("why_reach_out", "")

        time.sleep(0.8)   # rate-limit courtesy

    # ── Sort and save ─────────────────────────────────────────────────────────
    all_students.sort(key=lambda s: s["alignment_score"], reverse=True)
    top_matches = [s for s in all_students if s["alignment_score"] >= 6.0]

    output = {
        "discovery_date": "2026-02-18",
        "institutions_crawled": ["MIT", "CMU", "Stanford"],
        "total_students_found": len(all_students),
        "top_matches_count": len(top_matches),
        "top_matches": top_matches,
        "all_students": all_students,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    log.info(f"\nSaved {len(all_students)} students to {OUTPUT_FILE}")
    log.info(f"Top matches (score >= 6): {len(top_matches)}")
    log.info("\nTop 10 by alignment score:")
    for s in all_students[:10]:
        log.info(f"  {s['alignment_score']:4.1f}  {s['name']}  ({s['institution']}/{s['department']})")

    return output


if __name__ == "__main__":
    run_discovery()
