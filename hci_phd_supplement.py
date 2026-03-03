#!/usr/bin/env python3
"""
hci_phd_supplement.py
=====================
Supplemental crawl to add UCSD students + retry failed pages.
Merges results into hci_phd_students_v2.json.
"""

import json
import logging
import os
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Set

import requests

# ---------------------------------------------------------------------------
# Bootstrap API keys
# ---------------------------------------------------------------------------

def _load_anthropic_key() -> str:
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
    if key:
        os.environ["ANTHROPIC_API_KEY"] = key
    return key

ANTHROPIC_KEY = _load_anthropic_key()
FIRECRAWL_KEY = "fc-d7c2016af07849bca5e53a88d0540802"

import anthropic
from firecrawl import FirecrawlApp

claude = anthropic.Anthropic(api_key=ANTHROPIC_KEY)
firecrawl = FirecrawlApp(api_key=FIRECRAWL_KEY)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger("hci_phd_supplement")

REPO_ROOT = Path(__file__).parent
CITATION_DATA_DIR = REPO_ROOT / "citation_data"
OUTPUT_FILE = CITATION_DATA_DIR / "hci_phd_students_v2.json"
CHROMA_DB_PATH = str(REPO_ROOT / "chroma_db")

_last_firecrawl_ts = 0.0
_last_s2_ts = 0.0

# ---------------------------------------------------------------------------
# Supplemental target pages (UCSD + retries)
# ---------------------------------------------------------------------------

SUPPLEMENT_PAGES = [
    # UCSD - Design Lab (main)
    {"url": "https://designlab.ucsd.edu/people/", "institution": "UCSD", "department": "Design Lab", "page_type": "people"},
    {"url": "https://designlab.ucsd.edu/", "institution": "UCSD", "department": "Design Lab", "page_type": "people"},
    # UCSD - Cognitive Science
    {"url": "https://cogsci.ucsd.edu/graduates/phd-program/current-students.html", "institution": "UCSD", "department": "Cognitive Science", "page_type": "students"},
    {"url": "https://cogsci.ucsd.edu/people/", "institution": "UCSD", "department": "Cognitive Science", "page_type": "people"},
    # UCSD CSE HCI group
    {"url": "https://cse.ucsd.edu/research/research-groups/human-computer-interaction", "institution": "UCSD", "department": "CSE", "page_type": "research"},
    {"url": "https://hci.ucsd.edu", "institution": "UCSD", "department": "Design Lab", "page_type": "people"},
    # Specific UCSD faculty lab pages
    {"url": "https://haijunxia.ucsd.edu/", "institution": "UCSD", "department": "CSE", "page_type": "lab", "faculty": "Haijun Xia"},
    {"url": "https://haijunxia.ucsd.edu/people", "institution": "UCSD", "department": "CSE", "page_type": "lab", "faculty": "Haijun Xia"},
    {"url": "https://homes.cs.washington.edu/~nasmith/", "institution": "UCSD", "department": "CSE", "page_type": "lab", "faculty": "Skip (UW)"},
    {"url": "https://toby.li/", "institution": "UCSD", "department": "Design Lab", "page_type": "lab", "faculty": "Toby Jia-Jun Li"},
    {"url": "https://toby.li/people", "institution": "UCSD", "department": "Design Lab", "page_type": "lab", "faculty": "Toby Jia-Jun Li"},
    # UCSD Communication dept (HCI-adjacent)
    {"url": "https://communication.ucsd.edu/people/grad-students.html", "institution": "UCSD", "department": "Communication", "page_type": "students"},
    # UCSD informatics/interaction design
    {"url": "https://iat.ucsd.edu/people/", "institution": "UCSD", "department": "IAT", "page_type": "people"},
    # Additional CMU pages that failed
    {"url": "https://s3d.cmu.edu/people/core-faculty.html", "institution": "CMU", "department": "S3D", "page_type": "faculty"},
    {"url": "https://hcii.cmu.edu/people/students", "institution": "CMU", "department": "HCII", "page_type": "students"},
    # Additional Stanford pages
    {"url": "https://cs.stanford.edu/research/areas/human-computer-interaction", "institution": "Stanford", "department": "CS", "page_type": "research"},
    {"url": "https://hci.stanford.edu/people", "institution": "Stanford", "department": "HCI Group", "page_type": "people"},
    {"url": "https://www.cs.stanford.edu/people/students", "institution": "Stanford", "department": "CS", "page_type": "students"},
    # Stanford individual faculty lab pages
    {"url": "https://hci.stanford.edu/msb/group/", "institution": "Stanford", "department": "HCI Group", "page_type": "lab", "faculty": "Michael Bernstein"},
    {"url": "https://hci.stanford.edu/msb/", "institution": "Stanford", "department": "HCI Group", "page_type": "lab", "faculty": "Michael Bernstein"},
    {"url": "https://makeabilitylab.cs.uw.edu/", "institution": "Stanford", "department": "HCI Group", "page_type": "lab", "faculty": "skip UW"},
    # MIT CSAIL HCI groups
    {"url": "https://groups.csail.mit.edu/uid/", "institution": "MIT", "department": "CSAIL", "page_type": "lab", "faculty": "Stefanie Mueller/David Karger"},
    {"url": "https://haystack.csail.mit.edu/", "institution": "MIT", "department": "CSAIL", "page_type": "lab", "faculty": "David Karger"},
    {"url": "https://haystack.csail.mit.edu/people.html", "institution": "MIT", "department": "CSAIL", "page_type": "people", "faculty": "David Karger"},
    {"url": "https://www.mit.edu/~6.831/", "institution": "MIT", "department": "CSAIL", "page_type": "research", "faculty": "Rob Miller"},
    # UCSD Halıcıoğlu Data Science Institute
    {"url": "https://datascience.ucsd.edu/people/", "institution": "UCSD", "department": "HDSI", "page_type": "people"},
    # Additional CMU faculty lab pages
    {"url": "https://www.cs.cmu.edu/~jbigham/people.html", "institution": "CMU", "department": "HCII", "page_type": "lab", "faculty": "Jeff Bigham"},
    {"url": "https://www.cs.cmu.edu/~sherryw/", "institution": "CMU", "department": "HCII", "page_type": "lab", "faculty": "Tongshuang Wu"},
    {"url": "http://makeabilitylab.io/", "institution": "UCSD", "department": "CSE", "page_type": "lab", "faculty": "Jon Froehlich"},
    {"url": "https://www.karimaleahmad.com/group", "institution": "CMU", "department": "HCII", "page_type": "lab", "faculty": "Karim Hamdan"},
    # UCSD CSE faculty HCI
    {"url": "https://cseweb.ucsd.edu/~jbigham/", "institution": "UCSD", "department": "CSE", "page_type": "lab", "faculty": "Jeff Bigham - skip UCSD"},
    {"url": "https://interactive.ucsd.edu/", "institution": "UCSD", "department": "IAT", "page_type": "people"},
    # Additional Stanford HAI
    {"url": "https://hai.stanford.edu/people?role=phd-students", "institution": "Stanford", "department": "HAI", "page_type": "students"},
    {"url": "https://hai.stanford.edu/people?role=student-fellows", "institution": "Stanford", "department": "HAI", "page_type": "students"},
]


def scrape_page(url: str, delay: float = 2.0) -> str:
    """Scrape with Firecrawl, fall back to requests."""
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
        content = getattr(result, "markdown", None) or ""
        if not content and hasattr(result, "get"):
            content = result.get("markdown", "") or ""
        if content and len(content) > 100:
            log.info("  Firecrawl OK: %s (%d chars)", url, len(content))
            return content
    except Exception as e:
        log.warning("  Firecrawl failed for %s: %s", url, e)

    try:
        r = requests.get(url, timeout=20, headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
        })
        if r.status_code == 200:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(r.text, "html.parser")
            for tag in soup(["script", "style", "nav", "footer"]):
                tag.decompose()
            text = soup.get_text(separator="\n", strip=True)
            log.info("  Requests OK: %s (%d chars)", url, len(text))
            return text[:10000]
    except Exception as e:
        log.warning("  Requests failed for %s: %s", url, e)
    return ""


def extract_people_claude(content: str, page_url: str, page_type: str, institution: str, department: str, faculty: str = "") -> Dict:
    """Use Claude to extract people."""
    if not content or len(content) < 50:
        return {"faculty": [], "phd_students": []}

    faculty_context = f"This is the lab page of {faculty}. " if faculty else ""

    try:
        resp = claude.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=4096,
            messages=[{
                "role": "user",
                "content": f"""Extract people from this {page_type} page at {page_url}.
{faculty_context}Institution: {institution}, Department: {department}

Return ONLY valid JSON (no other text, no markdown fences):
{{
  "faculty": [
    {{
      "name": "Full Name",
      "title": "Professor title",
      "research_areas": ["area1", "area2"],
      "website": "https://...",
      "email": "user@domain.edu",
      "lab_page": "https://..."
    }}
  ],
  "phd_students": [
    {{
      "name": "Full Name",
      "advisor": "{faculty if faculty else 'Advisor Name or null'}",
      "year": "year in program or null",
      "research_areas": ["area1"],
      "website": "https://...",
      "email": "user@domain.edu"
    }}
  ]
}}

Rules:
- Include ALL people listed — do NOT filter by research area
- For lab pages, students listed are PhD students advised by {faculty if faculty else 'the faculty member'}
- If field not present, use null
- Be inclusive — list every person found

Page content:
{content[:6000]}"""
            }]
        )
        text = resp.content[0].text.strip()
        # Strip markdown fences if present
        text = re.sub(r'^```(?:json)?\s*', '', text)
        text = re.sub(r'\s*```$', '', text)
        match = re.search(r'\{[\s\S]*\}', text)
        if match:
            data = json.loads(match.group())
            log.info("  Claude: %d faculty, %d students from %s",
                     len(data.get("faculty", [])), len(data.get("phd_students", [])), page_url)
            return data
    except Exception as e:
        log.warning("  Claude extraction failed for %s: %s", page_url, e)
    return {"faculty": [], "phd_students": []}


def s2_search_person(name: str, institution: str) -> Dict:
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
                "fields": "name,hIndex,citationCount,paperCount,papers.title,papers.year,papers.abstract,papers.venue",
            },
            timeout=15,
            headers={"User-Agent": "research-mcp/1.0"},
        )
        if r.status_code == 200:
            results = r.json().get("data", [])
            if results:
                return results[0]
        elif r.status_code == 429:
            log.warning("S2 rate limit, sleeping 60s")
            time.sleep(60)
    except Exception as e:
        log.warning("S2 failed for %s: %s", name, e)
    return {}


def score_alignment(student_research: str) -> float:
    try:
        import chromadb
        client = chromadb.PersistentClient(path=CHROMA_DB_PATH)
        collection = client.get_collection("research_papers")
        if not student_research.strip():
            return 0.0
        results = collection.query(query_texts=[student_research], n_results=5)
        if results and results.get("distances"):
            dists = results["distances"][0]
            if dists:
                return float(max(0.0, min(1.0, 1.0 - sum(dists) / len(dists) / 2.0)))
    except Exception as e:
        log.warning("ChromaDB error: %s", e)
    return 0.0


def claude_assess_fit(student: Dict) -> Dict:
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
{{"score": 7, "reason": "one sentence", "hci_category": "one of: AI+HCI | Cognition+HCI | Systems+HCI | Education+HCI | Methods+HCI | Design+HCI | Other"}}"""
            }]
        )
        text = resp.content[0].text.strip()
        text = re.sub(r'^```(?:json)?\s*', '', text)
        text = re.sub(r'\s*```$', '', text)
        match = re.search(r'\{[\s\S]*?\}', text)
        if match:
            return json.loads(match.group())
    except Exception as e:
        log.warning("Claude assess failed for %s: %s", student.get("name"), e)
    return {"score": 5, "reason": "Could not assess", "hci_category": "Other"}


def normalize_name(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower())


def main():
    log.info("=== HCI PhD SUPPLEMENT - UCSD + retries ===")

    # Load existing data
    existing_data = json.loads(OUTPUT_FILE.read_text())
    existing_students = existing_data.get("students", [])

    # Build set of existing names for dedup
    existing_names: Set[str] = {normalize_name(s.get("name", "")) for s in existing_students}

    new_students: List[Dict] = []
    new_faculty: List[Dict] = []
    new_labs_crawled: List[Dict] = []
    new_errors: List[Dict] = []

    for page_info in SUPPLEMENT_PAGES:
        url = page_info["url"]
        institution = page_info["institution"]
        department = page_info["department"]
        page_type = page_info["page_type"]
        faculty = page_info.get("faculty", "")

        # Skip non-target institutions (for pages I wrongly included above)
        if institution not in ["MIT", "CMU", "Stanford", "UCSD"]:
            continue
        if "skip" in faculty.lower() if faculty else False:
            continue

        log.info("Crawling: %s [%s/%s]", url, institution, department)
        content = scrape_page(url, delay=2.5)

        if not content:
            new_errors.append({"url": url, "institution": institution, "error": "Empty", "timestamp": datetime.now().isoformat()})
            continue

        new_labs_crawled.append({
            "url": url, "institution": institution, "department": department,
            "page_type": page_type, "chars_scraped": len(content),
            "status": "success", "timestamp": datetime.now().isoformat(),
        })

        people = extract_people_claude(content, url, page_type, institution, department, faculty)

        for fac in people.get("faculty", []):
            name = fac.get("name", "").strip()
            if name and len(name) >= 3:
                new_faculty.append({
                    "name": name, "title": fac.get("title"), "institution": institution,
                    "department": department, "research_areas": fac.get("research_areas", []),
                    "website": fac.get("website"), "email": fac.get("email"), "source_page": url,
                })

        for stu in people.get("phd_students", []):
            if not stu or not isinstance(stu, dict):
                continue
            name = (stu.get("name") or "").strip()
            if not name or len(name) < 3:
                continue
            key = normalize_name(name)
            if key in existing_names:
                log.info("  Already have: %s", name)
                continue

            advisor = stu.get("advisor") or (faculty if faculty and "skip" not in faculty.lower() else None)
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
                "discovery_method": "supplement_crawl",
            }
            new_students.append(student_entry)
            existing_names.add(key)

    log.info("New students found (pre-enrich): %d", len(new_students))

    # Enrich with S2
    log.info("--- Enriching with Semantic Scholar ---")
    for i, student in enumerate(new_students):
        log.info("  [%d/%d] %s (%s)", i+1, len(new_students), student["name"], student["institution"])
        s2 = s2_search_person(student["name"], student["institution"])
        papers = []
        if s2:
            raw = s2.get("papers", [])
            papers = [{"title": p.get("title",""), "year": p.get("year"), "venue": p.get("venue",""), "abstract": p.get("abstract","")} for p in raw if p.get("title")]
            papers.sort(key=lambda p: p.get("year") or 0, reverse=True)
            papers = papers[:5]

        student["s2_author_id"] = s2.get("authorId")
        student["s2_h_index"] = s2.get("hIndex") or 0
        student["s2_citations"] = s2.get("citationCount") or 0
        student["s2_paper_count"] = s2.get("paperCount") or 0
        student["is_active"] = any((p.get("year") or 0) >= 2022 for p in papers)
        student["recent_papers"] = papers

        # ChromaDB score
        desc = " ".join(student.get("research_areas", [])) + " " + " ".join(p.get("title","") for p in papers)
        student["chromadb_similarity"] = score_alignment(desc.strip())

    # Claude fit assessment
    log.info("--- Claude fit assessment ---")
    for i, student in enumerate(new_students):
        log.info("  [%d/%d] %s", i+1, len(new_students), student["name"])
        fit = claude_assess_fit(student)
        student["alignment_score"] = fit.get("score", 5)
        student["alignment_reason"] = fit.get("reason", "")
        student["hci_category"] = fit.get("hci_category", "Other")
        time.sleep(0.3)

    # Merge into existing data
    all_students = existing_students + new_students
    all_students.sort(key=lambda s: (s.get("alignment_score", 0), s.get("chromadb_similarity", 0)), reverse=True)

    # Update faculty list
    all_faculty = existing_data.get("faculty_discovered", []) + new_faculty
    seen_fac = {}
    for f in all_faculty:
        key = normalize_name(f.get("name", ""))
        if key not in seen_fac:
            seen_fac[key] = f
    all_faculty = list(seen_fac.values())

    # Recompute stats
    stats = {
        "by_institution": {},
        "by_hci_category": {},
        "by_department": {},
        "active_students": sum(1 for s in all_students if s.get("is_active")),
        "with_advisor": sum(1 for s in all_students if s.get("advisor")),
        "with_email": sum(1 for s in all_students if s.get("email")),
        "total_labs_crawled": len(existing_data.get("labs_crawled", [])) + len(new_labs_crawled),
        "total_crawl_errors": len(existing_data.get("crawl_errors", [])) + len(new_errors),
    }
    for s in all_students:
        inst = s.get("institution", "Unknown")
        stats["by_institution"][inst] = stats["by_institution"].get(inst, 0) + 1
        cat = s.get("hci_category", "Other")
        stats["by_hci_category"][cat] = stats["by_hci_category"].get(cat, 0) + 1
        dept = s.get("department", "Unknown")
        stats["by_department"][dept] = stats["by_department"].get(dept, 0) + 1

    output = {
        "discovery_date": "2026-02-18",
        "institutions": ["MIT", "CMU", "Stanford", "UCSD"],
        "scope": "All HCI and HCI-adjacent research",
        "total_students": len(all_students),
        "students": all_students,
        "faculty_discovered": all_faculty,
        "labs_crawled": existing_data.get("labs_crawled", []) + new_labs_crawled,
        "crawl_errors": existing_data.get("crawl_errors", []) + new_errors,
        "stats": stats,
    }

    OUTPUT_FILE.write_text(json.dumps(output, indent=2, ensure_ascii=False))
    log.info("=== SUPPLEMENT DONE ===")
    log.info("Total students: %d (added %d new)", len(all_students), len(new_students))
    log.info("Institution breakdown: %s", stats["by_institution"])
    print(f"\nSupplement complete! Total: {len(all_students)} students")
    print(f"New students added: {len(new_students)}")
    print(f"Institution breakdown: {stats['by_institution']}")


if __name__ == "__main__":
    main()
