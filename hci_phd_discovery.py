#!/usr/bin/env python3
"""
hci_phd_discovery.py
====================
Comprehensive HCI PhD student discovery system for MIT, CMU, Stanford, and UCSD.

Approach: Lab pages are ground truth. Crawl official department/lab pages first,
then enrich discovered students with Semantic Scholar data and ChromaDB alignment scoring.

No co-authorship inference — only officially listed students from faculty/lab pages.
"""

import json
import logging
import os
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

# ---------------------------------------------------------------------------
# Bootstrap API keys
# ---------------------------------------------------------------------------

def _load_anthropic_key() -> str:
    """Load ANTHROPIC_API_KEY from environment or shell profile."""
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        try:
            result = subprocess.run(
                ["zsh", "-c", "source ~/.zshrc 2>/dev/null; echo $ANTHROPIC_API_KEY"],
                capture_output=True, text=True, timeout=10,
            )
            key = result.stdout.strip()
        except Exception:
            pass
    if not key:
        # Try reading .env in home dir
        env_path = Path.home() / ".env"
        if env_path.exists():
            for line in env_path.read_text().splitlines():
                if "ANTHROPIC_API_KEY" in line and "=" in line:
                    key = line.split("=", 1)[1].strip()
                    break
    if key:
        os.environ["ANTHROPIC_API_KEY"] = key
    return key

ANTHROPIC_KEY = _load_anthropic_key()
FIRECRAWL_KEY = "fc-d7c2016af07849bca5e53a88d0540802"

import anthropic
from firecrawl import FirecrawlApp

claude = anthropic.Anthropic(api_key=ANTHROPIC_KEY)
firecrawl = FirecrawlApp(api_key=FIRECRAWL_KEY)

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("hci_phd_discovery")

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).parent
CITATION_DATA_DIR = REPO_ROOT / "citation_data"
CITATION_DATA_DIR.mkdir(exist_ok=True)
OUTPUT_FILE = CITATION_DATA_DIR / "hci_phd_students_v2.json"
CHROMA_DB_PATH = str(REPO_ROOT / "chroma_db")

# ---------------------------------------------------------------------------
# Target URLs
# ---------------------------------------------------------------------------

TARGET_PAGES = [
    # ---- CMU HCII ----
    {"url": "https://hcii.cmu.edu/people/faculty", "institution": "CMU", "department": "HCII", "page_type": "faculty"},
    {"url": "https://hcii.cmu.edu/people/phd-students", "institution": "CMU", "department": "HCII", "page_type": "students"},
    {"url": "https://hcii.cmu.edu/research", "institution": "CMU", "department": "HCII", "page_type": "research"},
    # ---- CMU LTI ----
    {"url": "https://lti.cmu.edu/people/faculty", "institution": "CMU", "department": "LTI", "page_type": "faculty"},
    # ---- CMU S3D ----
    {"url": "https://s3d.cmu.edu/people/core-faculty.html", "institution": "CMU", "department": "S3D", "page_type": "faculty"},
    # ---- Stanford HCI ----
    {"url": "https://hci.stanford.edu/people/", "institution": "Stanford", "department": "HCI Group", "page_type": "people"},
    {"url": "https://hci.stanford.edu/research/", "institution": "Stanford", "department": "HCI Group", "page_type": "research"},
    {"url": "https://hai.stanford.edu/people", "institution": "Stanford", "department": "HAI", "page_type": "people"},
    # ---- MIT ----
    {"url": "https://www.csail.mit.edu/research/human-computer-interaction", "institution": "MIT", "department": "CSAIL", "page_type": "research"},
    {"url": "https://hci.mit.edu/", "institution": "MIT", "department": "HCI Engineering", "page_type": "people"},
    {"url": "https://www.media.mit.edu/groups/", "institution": "MIT", "department": "Media Lab", "page_type": "groups"},
    # ---- UCSD ----
    {"url": "https://designlab.ucsd.edu/people/", "institution": "UCSD", "department": "Design Lab", "page_type": "people"},
    {"url": "https://cse.ucsd.edu/research/research-groups/human-computer-interaction", "institution": "UCSD", "department": "CSE", "page_type": "research"},
    {"url": "https://cogsci.ucsd.edu/graduate/current-students.html", "institution": "UCSD", "department": "Cognitive Science", "page_type": "students"},
    {"url": "https://hci.ucsd.edu", "institution": "UCSD", "department": "Design Lab", "page_type": "people"},
]

# Additional lab pages to crawl (faculty personal pages with student lists)
EXTRA_FACULTY_PAGES = [
    # CMU HCII faculty
    {"url": "https://www.cs.cmu.edu/~sherryw/group.html", "institution": "CMU", "department": "HCII", "faculty": "Tongshuang Wu"},
    {"url": "https://www.cs.cmu.edu/~jbigham/", "institution": "CMU", "department": "HCII", "faculty": "Jeff Bigham"},
    {"url": "https://www.andrew.cmu.edu/user/aseemb/", "institution": "CMU", "department": "HCII", "faculty": "Aseem Bhatt"},
    {"url": "https://haijunxia.ucsd.edu/group", "institution": "UCSD", "department": "Design Lab", "faculty": "Haijun Xia"},
    {"url": "https://hci.stanford.edu/msb/people/", "institution": "Stanford", "department": "HCI Group", "faculty": "Michael Bernstein"},
    {"url": "https://graphics.stanford.edu/~maneesh/group.html", "institution": "Stanford", "department": "HCI Group", "faculty": "Maneesh Agrawala"},
    {"url": "https://userinterfaces.aalto.fi/", "institution": "CMU", "department": "HCII", "faculty": "Antti Oulasvirta"},
    {"url": "https://www.cs.cmu.edu/~amaas/people.html", "institution": "CMU", "department": "LTI", "faculty": "Alex Hauptmann"},
    # Stanford
    {"url": "https://nlp.stanford.edu/people/", "institution": "Stanford", "department": "NLP Group", "faculty": "Multiple"},
    {"url": "https://ai.stanford.edu/people/", "institution": "Stanford", "department": "AI Lab", "faculty": "Multiple"},
    # MIT Media Lab groups
    {"url": "https://www.media.mit.edu/groups/fluid-interfaces/people/", "institution": "MIT", "department": "Media Lab - Fluid Interfaces", "faculty": "Pattie Maes"},
    {"url": "https://www.media.mit.edu/groups/human-dynamics/people/", "institution": "MIT", "department": "Media Lab - Human Dynamics", "faculty": "Alex Pentland"},
    {"url": "https://www.media.mit.edu/groups/lifelong-kindergarten/people/", "institution": "MIT", "department": "Media Lab - LLK", "faculty": "Mitch Resnick"},
    {"url": "https://www.media.mit.edu/groups/personal-robots/people/", "institution": "MIT", "department": "Media Lab - Personal Robots", "faculty": "Cynthia Breazeal"},
    {"url": "https://www.media.mit.edu/groups/responsive-environments/people/", "institution": "MIT", "department": "Media Lab - Responsive Environments", "faculty": "Joseph Paradiso"},
    # MIT CSAIL
    {"url": "https://groups.csail.mit.edu/uid/", "institution": "MIT", "department": "CSAIL - UI Design", "faculty": "Stefanie Mueller"},
    # UCSD Design Lab
    {"url": "https://designlab.ucsd.edu/", "institution": "UCSD", "department": "Design Lab", "faculty": "Multiple"},
    {"url": "https://d.ucsd.edu/research/", "institution": "UCSD", "department": "Cognitive Science Design", "faculty": "Multiple"},
]

# ---------------------------------------------------------------------------
# Web scraping
# ---------------------------------------------------------------------------

_last_firecrawl_ts = 0.0
_last_s2_ts = 0.0


def _throttle(last_ts_attr: str, delay: float) -> None:
    """Simple global rate limiter."""
    pass  # handled inline below


def scrape_page(url: str, delay: float = 2.0) -> str:
    """Scrape a page with Firecrawl, fall back to requests+bs4."""
    global _last_firecrawl_ts
    elapsed = time.time() - _last_firecrawl_ts
    if elapsed < delay:
        time.sleep(delay - elapsed)
    _last_firecrawl_ts = time.time()

    try:
        result = firecrawl.scrape(
            url,
            formats=["markdown"],
            only_main_content=True,
            timeout=30000,
        )
        content = getattr(result, "markdown", None) or result.get("markdown", "") if hasattr(result, "get") else (getattr(result, "markdown", "") or "")
        if not content and hasattr(result, "markdown"):
            content = result.markdown or ""
        if content and len(content) > 100:
            log.info("  Firecrawl OK: %s (%d chars)", url, len(content))
            return content
    except Exception as e:
        log.warning("  Firecrawl failed for %s: %s", url, e)

    # Fallback: plain requests
    try:
        r = requests.get(url, timeout=20, headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
        })
        if r.status_code == 200:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(r.text, "html.parser")
            # Remove scripts/styles
            for tag in soup(["script", "style", "nav", "footer", "header"]):
                tag.decompose()
            text = soup.get_text(separator="\n", strip=True)
            log.info("  Requests fallback OK: %s (%d chars)", url, len(text))
            return text[:10000]
        else:
            log.warning("  HTTP %d for %s", r.status_code, url)
    except Exception as e:
        log.warning("  Requests fallback failed for %s: %s", url, e)

    return ""


def extract_people_claude(content: str, page_url: str, page_type: str, institution: str, department: str) -> Dict:
    """Use Claude to extract faculty + PhD students from scraped page content."""
    if not content or len(content) < 50:
        return {"faculty": [], "phd_students": []}

    try:
        resp = claude.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=4096,
            messages=[{
                "role": "user",
                "content": f"""Extract people from this {page_type} page at {page_url}.
Institution: {institution}, Department: {department}

Return ONLY valid JSON with two arrays (no other text):
{{
  "faculty": [
    {{
      "name": "Full Name",
      "title": "Professor/Assistant Professor/etc",
      "research_areas": ["area1", "area2"],
      "website": "https://...",
      "email": "user@domain.edu",
      "lab_page": "https://..."
    }}
  ],
  "phd_students": [
    {{
      "name": "Full Name",
      "advisor": "Advisor Name or null",
      "year": "1st year/2nd year/etc or null",
      "research_areas": ["area1"],
      "website": "https://...",
      "email": "user@domain.edu"
    }}
  ]
}}

Rules:
- Include ALL people listed (do NOT filter by research area)
- For student pages, list every student as a phd_student
- For faculty pages, list every faculty member
- If a page lists students under a professor's group, set advisor to that professor
- If field not present, use null
- Be inclusive — include all HCI, CS, CogSci, InfoSci, Design PhD students listed
- Do not make up people not mentioned in the content

Page content (first 6000 chars):
{content[:6000]}"""
            }]
        )
        text = resp.content[0].text.strip()
        # Extract JSON
        match = re.search(r'\{[\s\S]*\}', text)
        if match:
            data = json.loads(match.group())
            fac = data.get("faculty", [])
            stu = data.get("phd_students", [])
            log.info("  Claude extracted: %d faculty, %d students from %s", len(fac), len(stu), page_url)
            return data
    except json.JSONDecodeError as e:
        log.warning("  JSON parse error from Claude for %s: %s", page_url, e)
    except Exception as e:
        log.warning("  Claude extraction failed for %s: %s", page_url, e)

    return {"faculty": [], "phd_students": []}


def extract_links_from_content(content: str, base_url: str, keywords: List[str]) -> List[str]:
    """Extract URLs from scraped content that match keywords."""
    urls = []
    # Match markdown links and raw URLs
    patterns = [
        r'\[([^\]]*)\]\((https?://[^\)]+)\)',  # markdown [text](url)
        r'(https?://[^\s\)\"\'<>]+)',          # raw URLs
    ]
    for pat in patterns:
        for match in re.finditer(pat, content):
            url = match.group(2) if len(match.groups()) >= 2 else match.group(1)
            url = url.rstrip(".,;")
            text_part = match.group(1) if len(match.groups()) >= 2 else url
            combined = (text_part + " " + url).lower()
            if any(kw.lower() in combined for kw in keywords):
                urls.append(url)
    return list(set(urls))


# ---------------------------------------------------------------------------
# Semantic Scholar enrichment
# ---------------------------------------------------------------------------

def s2_search_person(name: str, institution: str) -> Dict:
    """Search Semantic Scholar for a person by name + institution."""
    global _last_s2_ts
    elapsed = time.time() - _last_s2_ts
    if elapsed < 1.5:
        time.sleep(1.5 - elapsed)
    _last_s2_ts = time.time()

    try:
        r = requests.get(
            "https://api.semanticscholar.org/graph/v1/author/search",
            params={
                "query": f"{name} {institution}",
                "fields": "name,hIndex,citationCount,paperCount,papers.title,papers.year,papers.abstract,papers.venue,affiliations",
            },
            timeout=15,
            headers={"User-Agent": "research-mcp-hci-discovery/1.0"},
        )
        if r.status_code == 200:
            results = r.json().get("data", [])
            if results:
                # Pick best match by name similarity
                for res in results[:5]:
                    if _name_matches(res.get("name", ""), name):
                        return res
                return results[0]
        elif r.status_code == 429:
            log.warning("S2 rate limit hit, sleeping 60s")
            time.sleep(60)
    except Exception as e:
        log.warning("S2 search failed for %s: %s", name, e)
    return {}


def _name_matches(s2_name: str, target_name: str) -> bool:
    """Check if two names are similar enough."""
    s2_parts = set(s2_name.lower().split())
    target_parts = set(target_name.lower().split())
    # At least 2 matching parts (or last name matches)
    common = s2_parts & target_parts
    if len(common) >= 2:
        return True
    # Check last name
    if s2_parts and target_parts:
        s2_last = list(s2_parts)[-1]
        target_last = list(target_parts)[-1]
        if s2_last == target_last and len(s2_last) > 3:
            return True
    return False


def is_student_active(papers: List[Dict]) -> bool:
    """Check if student has published recently (2022+)."""
    for p in papers or []:
        year = p.get("year") or 0
        if year >= 2022:
            return True
    return False


# ---------------------------------------------------------------------------
# ChromaDB alignment scoring
# ---------------------------------------------------------------------------

_chroma_collection = None
_embedding_model = None


def _init_chroma():
    """Initialize ChromaDB and embedding model (lazy)."""
    global _chroma_collection, _embedding_model
    if _chroma_collection is not None:
        return

    try:
        import chromadb
        from sentence_transformers import SentenceTransformer

        client = chromadb.PersistentClient(path=CHROMA_DB_PATH)
        # Try known collection names
        for name in ["research_papers", "papers"]:
            try:
                _chroma_collection = client.get_collection(name)
                log.info("ChromaDB collection loaded: %s (%d docs)", name, _chroma_collection.count())
                break
            except Exception:
                pass

        _embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
        log.info("SentenceTransformer loaded.")
    except Exception as e:
        log.error("Failed to init ChromaDB/embeddings: %s", e)


def score_alignment(student_research: str) -> float:
    """Query ChromaDB with student's research description, return similarity score."""
    _init_chroma()
    if not _chroma_collection or not student_research.strip():
        return 0.0

    try:
        results = _chroma_collection.query(
            query_texts=[student_research],
            n_results=5,
        )
        if results and results.get("distances"):
            dists = results["distances"][0]
            if dists:
                avg_dist = sum(dists) / len(dists)
                # L2 distance → approximate cosine similarity
                score = float(1.0 - avg_dist / 2.0)
                return max(0.0, min(1.0, score))
    except Exception as e:
        log.warning("ChromaDB query failed: %s", e)
    return 0.0


def claude_assess_fit(student: Dict) -> Dict:
    """Use Claude to assess research fit for top candidates."""
    try:
        papers_titles = [p.get("title", "") for p in student.get("recent_papers", [])[:3]]
        resp = claude.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=300,
            messages=[{
                "role": "user",
                "content": f"""Rate this PhD student's research fit (1-10) for someone interested in:
- AI/LLM systems for intelligent interfaces
- Context optimization and information retrieval
- Human cognition, attention, memory, and learning
- Requirement engineering and software specification
- HCI methods and user studies
- Educational technology and learning systems

Student: {student.get('name')}
Institution: {student.get('institution')}
Department: {student.get('department')}
Advisor: {student.get('advisor')}
Research areas: {student.get('research_areas')}
Recent papers: {papers_titles}

Return ONLY JSON (no other text):
{{"score": 7, "reason": "one sentence explaining fit", "hci_category": "one of: AI+HCI | Cognition+HCI | Systems+HCI | Education+HCI | Methods+HCI | Design+HCI | Other"}}"""
            }]
        )
        text = resp.content[0].text.strip()
        match = re.search(r'\{[\s\S]*?\}', text)
        if match:
            return json.loads(match.group())
    except Exception as e:
        log.warning("Claude fit assessment failed for %s: %s", student.get("name"), e)

    # Heuristic fallback based on research areas
    areas_text = " ".join(student.get("research_areas", [])).lower()
    score = 5
    category = "Other"
    if any(kw in areas_text for kw in ["llm", "language model", "gpt", "ai", "machine learning", "nlp"]):
        score = 7
        category = "AI+HCI"
    elif any(kw in areas_text for kw in ["cognit", "memory", "attention", "learning", "perception"]):
        score = 7
        category = "Cognition+HCI"
    elif any(kw in areas_text for kw in ["education", "teaching", "learning system", "tutor"]):
        score = 7
        category = "Education+HCI"
    elif any(kw in areas_text for kw in ["interface", "interaction", "user study", "usability"]):
        score = 6
        category = "Methods+HCI"
    elif any(kw in areas_text for kw in ["system", "software", "tool", "platform"]):
        score = 5
        category = "Systems+HCI"

    return {"score": score, "reason": "Heuristic assessment based on research areas", "hci_category": category}


# ---------------------------------------------------------------------------
# Deduplication helpers
# ---------------------------------------------------------------------------

def normalize_name(name: str) -> str:
    """Normalize a name for deduplication."""
    return re.sub(r"\s+", " ", name.strip().lower())


def deduplicate_students(students: List[Dict]) -> List[Dict]:
    """Remove duplicate students by normalized name."""
    seen: Dict[str, Dict] = {}
    for s in students:
        key = normalize_name(s.get("name", ""))
        if not key or len(key) < 3:
            continue
        if key not in seen:
            seen[key] = s
        else:
            # Merge: keep the one with more data
            existing = seen[key]
            # Prefer entry with advisor info
            if not existing.get("advisor") and s.get("advisor"):
                seen[key] = s
            # Merge research areas
            existing_areas = set(existing.get("research_areas", []))
            new_areas = set(s.get("research_areas", []))
            seen[key]["research_areas"] = list(existing_areas | new_areas)
            # Prefer non-null fields
            for field in ["email", "website", "year_in_program", "s2_h_index", "s2_citations"]:
                if not seen[key].get(field) and s.get(field):
                    seen[key][field] = s[field]
    return list(seen.values())


# ---------------------------------------------------------------------------
# Main discovery pipeline
# ---------------------------------------------------------------------------

def run_discovery() -> Dict:
    """Run the full HCI PhD student discovery pipeline."""
    log.info("=" * 65)
    log.info("HCI PhD DISCOVERY - Starting")
    log.info("Target institutions: MIT, CMU, Stanford, UCSD")
    log.info("=" * 65)

    all_students: List[Dict] = []
    all_faculty: List[Dict] = []
    labs_crawled: List[Dict] = []
    crawl_errors: List[Dict] = []
    faculty_lab_pages: List[Dict] = []  # faculty pages to crawl next

    # -----------------------------------------------------------------------
    # Phase 1: Crawl main department/lab pages
    # -----------------------------------------------------------------------
    log.info("\n--- Phase 1: Crawling main department pages ---")

    for page_info in TARGET_PAGES:
        url = page_info["url"]
        institution = page_info["institution"]
        department = page_info["department"]
        page_type = page_info["page_type"]

        log.info("Crawling: %s [%s/%s]", url, institution, department)

        content = scrape_page(url)
        if not content:
            crawl_errors.append({
                "url": url,
                "institution": institution,
                "department": department,
                "error": "Empty or failed response",
                "timestamp": datetime.now().isoformat(),
            })
            continue

        labs_crawled.append({
            "url": url,
            "institution": institution,
            "department": department,
            "page_type": page_type,
            "chars_scraped": len(content),
            "status": "success",
            "timestamp": datetime.now().isoformat(),
        })

        # Extract people
        people = extract_people_claude(content, url, page_type, institution, department)

        # Process faculty
        for fac in people.get("faculty", []):
            name = fac.get("name", "").strip()
            if not name or len(name) < 3:
                continue
            fac_entry = {
                "name": name,
                "title": fac.get("title"),
                "institution": institution,
                "department": department,
                "research_areas": fac.get("research_areas", []),
                "website": fac.get("website"),
                "email": fac.get("email"),
                "lab_page": fac.get("lab_page"),
                "source_page": url,
            }
            all_faculty.append(fac_entry)
            # Queue faculty personal/lab pages for crawling
            for lab_url in [fac.get("website"), fac.get("lab_page")]:
                if lab_url and lab_url.startswith("http"):
                    faculty_lab_pages.append({
                        "url": lab_url,
                        "institution": institution,
                        "department": department,
                        "faculty": name,
                    })

        # Process students
        for stu in people.get("phd_students", []):
            if not stu or not isinstance(stu, dict):
                continue
            name = (stu.get("name") or "").strip()
            if not name or len(name) < 3:
                continue
            student_entry = {
                "name": name,
                "institution": institution,
                "department": department,
                "advisor": stu.get("advisor"),
                "advisor_lab_page": url,
                "year_in_program": stu.get("year"),
                "research_areas": stu.get("research_areas", []),
                "website": stu.get("website"),
                "email": stu.get("email"),
                "source_page": url,
                "discovery_method": "department_page",
            }
            all_students.append(student_entry)

        # Also look for linked lab/people pages
        student_links = extract_links_from_content(
            content, url,
            ["people", "students", "group", "lab", "team", "members", "phd", "graduate"]
        )
        for link_url in student_links[:5]:  # cap to avoid explosion
            if link_url != url and institution.lower() in link_url.lower() or any(
                domain in link_url for domain in ["cmu.edu", "stanford.edu", "mit.edu", "ucsd.edu"]
            ):
                faculty_lab_pages.append({
                    "url": link_url,
                    "institution": institution,
                    "department": department,
                    "faculty": "discovered_link",
                })

    log.info("Phase 1 complete: %d faculty, %d students found so far", len(all_faculty), len(all_students))

    # -----------------------------------------------------------------------
    # Phase 2: Crawl additional known faculty lab pages
    # -----------------------------------------------------------------------
    log.info("\n--- Phase 2: Crawling additional faculty lab pages ---")

    # Combine discovered + predefined extra pages
    all_lab_pages = faculty_lab_pages + EXTRA_FACULTY_PAGES
    # Deduplicate by URL
    seen_urls: Set[str] = set()
    unique_lab_pages = []
    for p in all_lab_pages:
        if p["url"] not in seen_urls:
            seen_urls.add(p["url"])
            unique_lab_pages.append(p)

    log.info("Total lab/people pages to crawl: %d", len(unique_lab_pages))

    for page_info in unique_lab_pages[:80]:  # cap at 80 to avoid runaway
        url = page_info["url"]
        institution = page_info["institution"]
        department = page_info["department"]
        faculty_name = page_info.get("faculty", "unknown")

        # Skip already-crawled URLs
        if url in seen_urls and url not in [p["url"] for p in EXTRA_FACULTY_PAGES]:
            continue
        seen_urls.add(url)

        log.info("  Lab page: %s [%s/%s - %s]", url, institution, department, faculty_name)

        content = scrape_page(url, delay=2.5)
        if not content:
            crawl_errors.append({
                "url": url,
                "institution": institution,
                "faculty": faculty_name,
                "error": "Empty response from lab page",
                "timestamp": datetime.now().isoformat(),
            })
            continue

        labs_crawled.append({
            "url": url,
            "institution": institution,
            "department": department,
            "page_type": "lab_people",
            "faculty": faculty_name,
            "chars_scraped": len(content),
            "status": "success",
            "timestamp": datetime.now().isoformat(),
        })

        people = extract_people_claude(content, url, "lab_people", institution, department)

        # Faculty from lab pages
        for fac in people.get("faculty", []):
            name = fac.get("name", "").strip()
            if name and len(name) >= 3:
                all_faculty.append({
                    "name": name,
                    "title": fac.get("title"),
                    "institution": institution,
                    "department": department,
                    "research_areas": fac.get("research_areas", []),
                    "website": fac.get("website"),
                    "email": fac.get("email"),
                    "lab_page": url,
                    "source_page": url,
                })

        # Students from lab pages (these are ground truth!)
        for stu in people.get("phd_students", []):
            if not stu or not isinstance(stu, dict):
                continue
            name = (stu.get("name") or "").strip()
            if not name or len(name) < 3:
                continue
            advisor = stu.get("advisor") or (faculty_name if faculty_name != "unknown" and faculty_name != "Multiple" and faculty_name != "discovered_link" else None)
            student_entry = {
                "name": name,
                "institution": institution,
                "department": department,
                "advisor": advisor,
                "advisor_lab_page": url,
                "year_in_program": stu.get("year"),
                "research_areas": stu.get("research_areas", []),
                "website": stu.get("website"),
                "email": stu.get("email"),
                "source_page": url,
                "discovery_method": "lab_page_ground_truth",
            }
            all_students.append(student_entry)

    log.info("Phase 2 complete: %d faculty, %d students total (pre-dedup)", len(all_faculty), len(all_students))

    # -----------------------------------------------------------------------
    # Phase 3: Targeted crawls for specific known-good student pages
    # -----------------------------------------------------------------------
    log.info("\n--- Phase 3: Targeted student list pages ---")

    targeted_pages = [
        # UCSD HCI student pages
        {"url": "https://design.ucsd.edu/people", "institution": "UCSD", "department": "Design Lab", "page_type": "people"},
        {"url": "https://cogsci.ucsd.edu/graduates/phd-program/current-students.html", "institution": "UCSD", "department": "Cognitive Science", "page_type": "students"},
        # CMU HCII student roster
        {"url": "https://hcii.cmu.edu/people/students", "institution": "CMU", "department": "HCII", "page_type": "students"},
        # Stanford HCI
        {"url": "https://hci.stanford.edu/people", "institution": "Stanford", "department": "HCI Group", "page_type": "people"},
        {"url": "https://cs.stanford.edu/research/areas/human-computer-interaction", "institution": "Stanford", "department": "CS", "page_type": "research"},
        # MIT
        {"url": "https://www.media.mit.edu/groups/", "institution": "MIT", "department": "Media Lab", "page_type": "groups"},
        {"url": "https://www.csail.mit.edu/research/human-computer-interaction", "institution": "MIT", "department": "CSAIL", "page_type": "research"},
        # Additional CMU LTI student page
        {"url": "https://lti.cmu.edu/people/students/", "institution": "CMU", "department": "LTI", "page_type": "students"},
        # Stanford HAI
        {"url": "https://hai.stanford.edu/people?role=student", "institution": "Stanford", "department": "HAI", "page_type": "students"},
    ]

    for page_info in targeted_pages:
        url = page_info["url"]
        if url in seen_urls:
            continue
        seen_urls.add(url)

        institution = page_info["institution"]
        department = page_info["department"]
        page_type = page_info["page_type"]

        log.info("  Targeted: %s", url)
        content = scrape_page(url, delay=2.0)
        if not content:
            crawl_errors.append({
                "url": url,
                "institution": institution,
                "error": "Empty response",
                "timestamp": datetime.now().isoformat(),
            })
            continue

        labs_crawled.append({
            "url": url,
            "institution": institution,
            "department": department,
            "page_type": page_type,
            "chars_scraped": len(content),
            "status": "success",
        })

        people = extract_people_claude(content, url, page_type, institution, department)
        for stu in people.get("phd_students", []):
            if not stu or not isinstance(stu, dict):
                continue
            name = (stu.get("name") or "").strip()
            if name and len(name) >= 3:
                all_students.append({
                    "name": name,
                    "institution": institution,
                    "department": department,
                    "advisor": stu.get("advisor"),
                    "advisor_lab_page": url,
                    "year_in_program": stu.get("year"),
                    "research_areas": stu.get("research_areas", []),
                    "website": stu.get("website"),
                    "email": stu.get("email"),
                    "source_page": url,
                    "discovery_method": "targeted_student_page",
                })
        for fac in people.get("faculty", []):
            name = fac.get("name", "").strip()
            if name and len(name) >= 3:
                all_faculty.append({
                    "name": name,
                    "title": fac.get("title"),
                    "institution": institution,
                    "department": department,
                    "research_areas": fac.get("research_areas", []),
                    "website": fac.get("website"),
                    "email": fac.get("email"),
                    "source_page": url,
                })

    log.info("Phase 3 complete: %d students total (pre-dedup)", len(all_students))

    # -----------------------------------------------------------------------
    # Phase 4: Deduplicate students + faculty
    # -----------------------------------------------------------------------
    log.info("\n--- Phase 4: Deduplication ---")
    all_students = deduplicate_students(all_students)
    log.info("After dedup: %d unique students", len(all_students))

    # Deduplicate faculty
    seen_faculty: Dict[str, Dict] = {}
    for f in all_faculty:
        key = normalize_name(f.get("name", ""))
        if key and key not in seen_faculty:
            seen_faculty[key] = f
    all_faculty_dedup = list(seen_faculty.values())

    # -----------------------------------------------------------------------
    # Phase 5: Enrich students with Semantic Scholar
    # -----------------------------------------------------------------------
    log.info("\n--- Phase 5: Semantic Scholar enrichment ---")

    enriched_students = []
    for i, student in enumerate(all_students):
        name = student.get("name", "")
        institution = student.get("institution", "")
        log.info("  [%d/%d] Enriching: %s (%s)", i + 1, len(all_students), name, institution)

        s2_data = s2_search_person(name, institution)

        papers = []
        if s2_data:
            raw_papers = s2_data.get("papers", [])
            papers = [
                {
                    "title": p.get("title", ""),
                    "year": p.get("year"),
                    "venue": p.get("venue", ""),
                    "abstract": p.get("abstract", ""),
                }
                for p in raw_papers
                if p.get("title")
            ]
            papers.sort(key=lambda p: p.get("year") or 0, reverse=True)
            papers = papers[:5]

        student["s2_author_id"] = s2_data.get("authorId")
        student["s2_h_index"] = s2_data.get("hIndex") or 0
        student["s2_citations"] = s2_data.get("citationCount") or 0
        student["s2_paper_count"] = s2_data.get("paperCount") or 0
        student["is_active"] = is_student_active(papers)
        student["recent_papers"] = papers

        enriched_students.append(student)

    log.info("Semantic Scholar enrichment complete.")

    # -----------------------------------------------------------------------
    # Phase 6: ChromaDB alignment scoring
    # -----------------------------------------------------------------------
    log.info("\n--- Phase 6: ChromaDB alignment scoring ---")

    for student in enriched_students:
        # Build research description from areas + paper titles
        areas = " ".join(student.get("research_areas", []))
        paper_titles = " ".join(p.get("title", "") for p in student.get("recent_papers", []))
        research_desc = f"{areas} {paper_titles}".strip()

        student["chromadb_similarity"] = score_alignment(research_desc)

    log.info("ChromaDB scoring complete.")

    # -----------------------------------------------------------------------
    # Phase 7: Claude fit assessment (all students)
    # -----------------------------------------------------------------------
    log.info("\n--- Phase 7: Claude fit assessment ---")

    for i, student in enumerate(enriched_students):
        log.info("  [%d/%d] Assessing: %s", i + 1, len(enriched_students), student.get("name"))
        fit = claude_assess_fit(student)
        student["alignment_score"] = fit.get("score", 5)
        student["alignment_reason"] = fit.get("reason", "")
        student["hci_category"] = fit.get("hci_category", "Other")
        # Small delay to avoid hammering Claude API
        time.sleep(0.5)

    log.info("Claude assessment complete.")

    # -----------------------------------------------------------------------
    # Phase 8: Sort by alignment score (include ALL students)
    # -----------------------------------------------------------------------
    enriched_students.sort(key=lambda s: (s.get("alignment_score", 0), s.get("chromadb_similarity", 0)), reverse=True)

    # -----------------------------------------------------------------------
    # Build output
    # -----------------------------------------------------------------------
    output = {
        "discovery_date": "2026-02-18",
        "institutions": ["MIT", "CMU", "Stanford", "UCSD"],
        "scope": "All HCI and HCI-adjacent research",
        "total_students": len(enriched_students),
        "students": enriched_students,
        "faculty_discovered": all_faculty_dedup,
        "labs_crawled": labs_crawled,
        "crawl_errors": crawl_errors,
        "stats": {
            "by_institution": {},
            "by_hci_category": {},
            "by_department": {},
            "active_students": sum(1 for s in enriched_students if s.get("is_active")),
            "with_advisor": sum(1 for s in enriched_students if s.get("advisor")),
            "with_email": sum(1 for s in enriched_students if s.get("email")),
            "total_labs_crawled": len(labs_crawled),
            "total_crawl_errors": len(crawl_errors),
        },
    }

    # Compute distribution stats
    for s in enriched_students:
        inst = s.get("institution", "Unknown")
        output["stats"]["by_institution"][inst] = output["stats"]["by_institution"].get(inst, 0) + 1
        cat = s.get("hci_category", "Other")
        output["stats"]["by_hci_category"][cat] = output["stats"]["by_hci_category"].get(cat, 0) + 1
        dept = s.get("department", "Unknown")
        output["stats"]["by_department"][dept] = output["stats"]["by_department"].get(dept, 0) + 1

    # Save
    OUTPUT_FILE.write_text(json.dumps(output, indent=2, ensure_ascii=False))
    log.info("\n=== DONE ===")
    log.info("Total students discovered: %d", len(enriched_students))
    log.info("Output saved to: %s", OUTPUT_FILE)
    log.info("Institution breakdown: %s", json.dumps(output["stats"]["by_institution"], indent=2))
    log.info("Category breakdown: %s", json.dumps(output["stats"]["by_hci_category"], indent=2))

    return output


if __name__ == "__main__":
    result = run_discovery()
    print(f"\nDiscovery complete!")
    print(f"Total students: {result['total_students']}")
    print(f"Output: {OUTPUT_FILE}")
    print(f"Institution breakdown: {json.dumps(result['stats']['by_institution'], indent=2)}")
