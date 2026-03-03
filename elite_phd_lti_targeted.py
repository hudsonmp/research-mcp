"""
Targeted CMU LTI PhD profile crawl.
Samples 60 profiles to find PhD students with relevant research,
then merges into the main database.
"""
import os, sys, json, time, re, requests
from pathlib import Path
from firecrawl import FirecrawlApp
import anthropic

FIRECRAWL_API_KEY = "fc-d7c2016af07849bca5e53a88d0540802"
fc = FirecrawlApp(api_key=FIRECRAWL_API_KEY)
claude = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

OUTPUT_FILE = Path("/Users/hudsonmitchell-pullman/research-mcp/citation_data/elite_phd_students.json")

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

def scrape(url):
    try:
        r = fc.scrape(url, formats=["markdown"], only_main_content=True)
        return getattr(r, "markdown", None) or ""
    except Exception as e:
        print(f"  scrape err: {e}")
        return ""

def ask(prompt, max_tokens=512):
    r = claude.messages.create(model="claude-sonnet-4-6", max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}])
    return r.content[0].text.strip()

def parse_json(text):
    text = re.sub(r"^```[a-z]*\n?", "", text.strip())
    text = re.sub(r"\n?```$", "", text)
    try:
        return json.loads(text)
    except Exception:
        return None

def search_s2(name, institution):
    try:
        url = "https://api.semanticscholar.org/graph/v1/author/search"
        params = {"query": f"{name} {institution}",
                  "fields": "name,hIndex,citationCount,paperCount,papers.title,papers.year,papers.abstract",
                  "limit": 3}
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
            "recent_papers": [{"title": p.get("title",""), "year": p.get("year"),
                               "abstract": (p.get("abstract") or "")[:300]} for p in recent[:5]],
            "is_active": len(recent) > 0,
        }
    except Exception as e:
        return {}

def score(student, s2, website_text):
    research_blob = " | ".join(student.get("research_areas", []))
    papers_blob = "; ".join(f"{p['title']} ({p['year']})" for p in s2.get("recent_papers", []))
    prompt = f"""Rate fit for these interests:
{RESEARCH_INTERESTS}

STUDENT: {student.get('name')} @ {student.get('institution')} ({student.get('department')})
RESEARCH: {research_blob}
ADVISOR: {student.get('advisor','')}
PAPERS (2023+): {papers_blob or 'none found'}
WEBSITE: {website_text[:400] if website_text else 'none'}

Return ONLY valid JSON:
{{"score": <1-10 int>, "reason": "<one sentence>", "recommended_for_outreach": <true/false>, "why_reach_out": "<one sentence or empty>"}}"""
    raw = ask(prompt, max_tokens=256)
    data = parse_json(raw)
    if not data:
        return {"score": 0, "reason": "", "recommended_for_outreach": False, "why_reach_out": ""}
    return data


def crawl_lti_profile(url):
    content = scrape(url)
    if len(content) < 100:
        return {}
    prompt = f"""Extract info from this CMU LTI student bio page.
Return ONLY valid JSON (no markdown):
{{"name": "...", "research_areas": [...], "advisor": "...", "email": "...", "website": "...", "year": "...", "degree": "..."}}

If NOT a PhD student, return: {{"not_phd": true}}

Page:
{content[:5000]}"""
    raw = ask(prompt, max_tokens=600)
    data = parse_json(raw)
    if not data or data.get("not_phd"):
        return {}
    degree = (data.get("degree") or "").lower()
    # Skip master's-only
    if any(m in degree for m in ["master", "mcs", "mlt", "mlis", "mlt", "miis"]) and "ph" not in degree:
        return {}
    return data


def main():
    # Load existing
    with open(OUTPUT_FILE) as f:
        existing_data = json.load(f)
    existing = existing_data.get("all_students", [])
    seen = {s["name"].lower() for s in existing}
    print(f"Loaded {len(existing)} existing students")

    # Get all LTI URLs
    print("Fetching LTI listing...")
    content = scrape("https://lti.cmu.edu/people/students/")
    urls = list(dict.fromkeys(re.findall(r"https://lti\.cmu\.edu/people/students/[\w\-]+\.html", content)))
    print(f"Found {len(urls)} LTI profile URLs")

    # Sample widely across the alphabet – take every 4th profile to get ~100
    sample = urls[::4][:80]
    print(f"Sampling {len(sample)} profiles")

    new_students = []
    for i, url in enumerate(sample):
        print(f"[{i+1}/{len(sample)}] {url}")
        data = crawl_lti_profile(url)
        if not data or not data.get("name"):
            time.sleep(0.4)
            continue
        name = data["name"].strip()
        if name.lower() in seen:
            time.sleep(0.3)
            continue
        seen.add(name.lower())

        s2 = search_s2(name, "CMU")
        website_text = ""
        ws = data.get("website", "")
        if ws and ws.startswith("http") and "lti.cmu.edu" not in ws:
            wc = scrape(ws)
            website_text = wc[:3000]

        score_data = score(
            {"name": name, "institution": "CMU", "department": "LTI",
             "advisor": data.get("advisor",""), "research_areas": data.get("research_areas",[])},
            s2 or {}, website_text
        )

        record = {
            "name": name,
            "institution": "CMU",
            "department": "LTI",
            "advisor": data.get("advisor", ""),
            "research_areas": data.get("research_areas", []),
            "email": data.get("email", ""),
            "website": data.get("website", "") or url,
            "year": data.get("year", ""),
            "alignment_score": float(score_data.get("score", 0)),
            "alignment_reason": score_data.get("reason", ""),
            "recommended_for_outreach": bool(score_data.get("recommended_for_outreach", False)),
            "why_reach_out": score_data.get("why_reach_out", ""),
            "recent_papers": (s2 or {}).get("recent_papers", []),
            "is_active": (s2 or {}).get("is_active", False),
            "h_index": (s2 or {}).get("h_index", 0),
            "citation_count": (s2 or {}).get("citation_count", 0),
        }
        new_students.append(record)
        print(f"  -> {name} | score={score_data.get('score',0)} | research={data.get('research_areas',[][:2])}")
        time.sleep(0.7)

    print(f"\nFound {len(new_students)} new LTI PhD students")

    all_students = existing + new_students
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
    with open(OUTPUT_FILE, "w") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"\nTotal students: {len(all_students)}")
    print(f"Top matches (>=6): {len(top_matches)}")
    print("\nTop 15:")
    for s in all_students[:15]:
        print(f"  {s.get('alignment_score',0):4.1f}  {s['name']}  ({s['institution']}/{s['department']})")


if __name__ == "__main__":
    main()
