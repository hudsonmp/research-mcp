"""
Supplementary expansion:
1. Crawl individual CMU LTI student profile pages for PhD students
2. Crawl additional CMU HCII pages (next sections of the page that went past 7k)
3. Crawl more Stanford pages: SALT (education), EMNLP-aligned labs
4. Crawl MIT Media Lab groups and individual students
5. Re-score and merge all into elite_phd_students.json
"""

import os, sys, json, time, logging, requests, re
from pathlib import Path
from firecrawl import FirecrawlApp
import anthropic

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("/tmp/elite_phd_discovery.log", mode="a"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger(__name__)

FIRECRAWL_API_KEY = "fc-d7c2016af07849bca5e53a88d0540802"
firecrawl = FirecrawlApp(api_key=FIRECRAWL_API_KEY)
claude = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

BASE_DIR = Path(__file__).parent
CITATION_DATA_DIR = BASE_DIR / "citation_data"
OUTPUT_FILE = CITATION_DATA_DIR / "elite_phd_students.json"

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

def scrape(url: str) -> str:
    try:
        result = firecrawl.scrape(url, formats=["markdown"], only_main_content=True)
        content = getattr(result, "markdown", None) or ""
        if not content and isinstance(result, dict):
            content = result.get("markdown", "") or ""
        return content
    except Exception as e:
        log.warning(f"  scrape error {url}: {e}")
        return ""


def ask_claude(prompt: str, max_tokens: int = 4096) -> str:
    resp = claude.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )
    return resp.content[0].text.strip()


def parse_json_safely(text: str):
    text = re.sub(r"^```[a-z]*\n?", "", text.strip())
    text = re.sub(r"\n?```$", "", text)
    try:
        return json.loads(text)
    except Exception:
        return None


# ── Extract LTI profile URLs from listing page ───────────────────────────────

def get_lti_profile_urls() -> list:
    """Parse LTI listing page to get individual student URLs."""
    content = scrape("https://lti.cmu.edu/people/students/")
    if not content:
        return []
    # Extract all profile links
    urls = re.findall(r"https://lti\.cmu\.edu/people/students/[\w\-]+\.html", content)
    # Deduplicate preserving order
    seen = set()
    unique = []
    for u in urls:
        if u not in seen:
            seen.add(u)
            unique.append(u)
    log.info(f"Found {len(unique)} LTI student profile URLs")
    return unique


def crawl_lti_profile(url: str) -> dict:
    """Crawl a single LTI student page and extract structured info."""
    content = scrape(url)
    if len(content) < 100:
        return {}
    prompt = f"""Extract PhD student info from this CMU LTI student bio page.
Return ONLY valid JSON (no markdown fences):
{{"name": "...", "research_areas": [...], "advisor": "...", "email": "...", "website": "...", "year": "...", "degree": "..."}}

If this is NOT a PhD student (e.g., master's only), return: {{"not_phd": true}}

Page content:
{content[:4000]}"""
    raw = ask_claude(prompt, max_tokens=512)
    data = parse_json_safely(raw)
    if not data or data.get("not_phd"):
        return {}
    return data


# ── Additional lab pages ──────────────────────────────────────────────────────

EXTRA_URLS = [
    # CMU
    ("CMU", "HCII-full", "https://hcii.cmu.edu/people/phd-students"),  # re-crawl full content
    ("CMU", "S3D-faculty", "https://s3d.cmu.edu/people/core-faculty.html"),  # may list PhD student groups
    ("CMU", "Robotics", "https://www.ri.cmu.edu/ri-people/?cn-s=&cn-cat=graduate-students"),
    # Stanford
    ("Stanford", "SALT", "https://salt.stanford.edu/people"),
    ("Stanford", "CS-PhD", "https://profiles.stanford.edu/aq?departments=department%3Acomputer-science&experience=current-student&name="),
    ("Stanford", "HCI-research", "https://hci.stanford.edu/research/"),
    # MIT
    ("MIT", "UID", "https://uid.csail.mit.edu/"),
    ("MIT", "MIT-OpenLearning", "https://openlearning.mit.edu/courses-programs/digital-learning-lab"),
    ("MIT", "Computational-Cog", "https://cocosci.mit.edu/people"),
    ("MIT", "EECS-grads", "https://www.eecs.mit.edu/people/graduate-students/"),
]


def extract_students_from_page(content: str, institution: str, department: str) -> list:
    if not content.strip():
        return []
    prompt = f"""Parse this university lab webpage for {institution} ({department}).

Extract PhD students. For each, return JSON with keys:
- "name": full name
- "research_areas": list of topic strings
- "advisor": string or ""
- "website": URL string or ""
- "email": string or ""
- "year": string or ""

Return ONLY a valid JSON array (no markdown). If no PhD students found, return [].

Page content (first 8000 chars):
{content[:8000]}"""
    raw = ask_claude(prompt, max_tokens=4096)
    data = parse_json_safely(raw)
    if not isinstance(data, list):
        return []
    log.info(f"  Extracted {len(data)} students from {institution}/{department}")
    return data


def search_semantic_scholar(name: str, institution: str) -> dict:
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
        author = data[0]
        papers = author.get("papers", [])
        papers.sort(key=lambda p: p.get("year") or 0, reverse=True)
        recent = [p for p in papers if (p.get("year") or 0) >= 2023]
        return {
            "h_index": author.get("hIndex", 0),
            "citation_count": author.get("citationCount", 0),
            "paper_count": author.get("paperCount", 0),
            "recent_papers": [
                {"title": p.get("title", ""), "year": p.get("year"),
                 "abstract": (p.get("abstract") or "")[:300]}
                for p in recent[:5]
            ],
            "is_active": len(recent) > 0,
        }
    except Exception as e:
        log.debug(f"S2 error for {name}: {e}")
        return {}


def score_alignment(student: dict, s2: dict, website_text: str) -> dict:
    research_blob = " | ".join(student.get("research_areas", []))
    papers_blob = "; ".join(
        f"{p['title']} ({p['year']})" for p in s2.get("recent_papers", [])
    )
    prompt = f"""Rate fit for these interests:
{RESEARCH_INTERESTS}

STUDENT: {student.get('name')} @ {student.get('institution')} ({student.get('department')})
RESEARCH: {research_blob}
ADVISOR: {student.get('advisor','')}
PAPERS (2023+): {papers_blob or 'none found'}
WEBSITE: {website_text[:400] if website_text else 'none'}

Return ONLY valid JSON:
{{"score": <1-10 int>, "reason": "<one sentence>", "recommended_for_outreach": <true/false>, "why_reach_out": "<one sentence or empty>"}}"""
    raw = ask_claude(prompt, max_tokens=256)
    data = parse_json_safely(raw)
    if not data:
        return {"score": 0, "reason": "", "recommended_for_outreach": False, "why_reach_out": ""}
    return data


# ── Main ──────────────────────────────────────────────────────────────────────

def run_expansion():
    log.info("=" * 70)
    log.info("PHASE 2 EXPANSION — LTI profiles + extra labs")
    log.info("=" * 70)

    # Load existing students
    existing_data = {}
    if OUTPUT_FILE.exists():
        with open(OUTPUT_FILE) as f:
            existing_data = json.load(f)
    existing_students = existing_data.get("all_students", [])
    seen_names = {s["name"].lower() for s in existing_students}
    log.info(f"Loaded {len(existing_students)} existing students")

    new_students = []

    # 1. Crawl individual LTI PhD profiles
    log.info("\n--- CMU LTI individual profiles ---")
    lti_urls = get_lti_profile_urls()
    time.sleep(1)

    # Filter to just PhD (not master's) by crawling a sample then targeting
    # We'll crawl in batches of 5 and filter
    phd_profiles = []
    for i, url in enumerate(lti_urls[:80]):  # First 80 student URLs
        log.info(f"  LTI profile [{i+1}/80]: {url}")
        data = crawl_lti_profile(url)
        if data and data.get("name"):
            degree = data.get("degree", "").lower()
            # Keep if degree says PhD or is ambiguous (we'll filter by score later)
            if "master" in degree and "ph" not in degree and "phd" not in degree:
                log.debug(f"    Skipping master's student: {data.get('name')}")
                continue
            phd_profiles.append((data, url))
            log.info(f"    Found PhD: {data.get('name')} — {data.get('research_areas', [])[:2]}")
        time.sleep(0.6)

    for data, url in phd_profiles:
        name = (data.get("name") or "").strip()
        if not name or name.lower() in seen_names:
            continue
        seen_names.add(name.lower())
        record = {
            "name": name,
            "institution": "CMU",
            "department": "LTI",
            "advisor": data.get("advisor", ""),
            "research_areas": data.get("research_areas", []),
            "email": data.get("email", ""),
            "website": url,
            "year": data.get("year", ""),
            "alignment_score": 0.0,
            "alignment_reason": "",
            "recommended_for_outreach": False,
            "why_reach_out": "",
            "recent_papers": [],
            "is_active": False,
            "h_index": 0,
            "citation_count": 0,
        }
        new_students.append(record)

    # 2. Crawl extra lab pages
    for (institution, department, url) in EXTRA_URLS:
        log.info(f"\n--- {institution} / {department} ---")
        content = scrape(url)
        if not content:
            continue
        raw = extract_students_from_page(content, institution, department)
        for s in raw:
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
                "alignment_score": 0.0,
                "alignment_reason": "",
                "recommended_for_outreach": False,
                "why_reach_out": "",
                "recent_papers": [],
                "is_active": False,
                "h_index": 0,
                "citation_count": 0,
            }
            new_students.append(record)
        time.sleep(1.5)

    log.info(f"\nNew students to profile: {len(new_students)}")

    # 3. Deep profile new students
    for i, student in enumerate(new_students):
        name = student["name"]
        inst = student["institution"]
        log.info(f"[{i+1}/{len(new_students)}] Profiling: {name} ({inst}/{student['department']})")

        s2 = search_semantic_scholar(name, inst)
        if s2:
            student["recent_papers"] = s2.get("recent_papers", [])
            student["is_active"] = s2.get("is_active", False)
            student["h_index"] = s2.get("h_index", 0)
            student["citation_count"] = s2.get("citation_count", 0)

        # Crawl personal website if different from profile URL
        website_text = ""
        ws = student.get("website", "")
        if ws and ws.startswith("http") and "lti.cmu.edu" not in ws:
            try:
                result = firecrawl.scrape(ws, formats=["markdown"], only_main_content=True)
                website_text = (getattr(result, "markdown", None) or "")[:3000]
            except Exception:
                pass

        score_data = score_alignment(student, s2 or {}, website_text)
        student["alignment_score"] = float(score_data.get("score", 0))
        student["alignment_reason"] = score_data.get("reason", "")
        student["recommended_for_outreach"] = bool(score_data.get("recommended_for_outreach", False))
        student["why_reach_out"] = score_data.get("why_reach_out", "")

        time.sleep(0.8)

    # 4. Merge and save
    all_students = existing_students + new_students
    all_students.sort(key=lambda s: s.get("alignment_score", 0), reverse=True)
    top_matches = [s for s in all_students if s.get("alignment_score", 0) >= 6.0]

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

    log.info(f"\nTotal students in DB: {len(all_students)}")
    log.info(f"Top matches (score >= 6): {len(top_matches)}")
    log.info("\nTop 15 by alignment score:")
    for s in all_students[:15]:
        log.info(f"  {s.get('alignment_score',0):4.1f}  {s['name']}  ({s['institution']}/{s['department']})")

    return output


if __name__ == "__main__":
    run_expansion()
