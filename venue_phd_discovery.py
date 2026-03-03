"""
venue_phd_discovery.py
─────────────────────
Discovers PhD students who published at AIED, ICER, CHI, TOCHI, SIGCSE, CSCW,
UIST, EDM, ICDL from MIT / CMU / Stanford / UCSD (2020-2025), scores them
against research interests via Claude Haiku, and saves the results.

Strategy:
  - Query S2 combining venue name + institution name to get relevant papers
  - Fall back to looking for affiliation strings in the author's paper metadata
  - Classify role by h-index / paper count heuristics
  - Score alignment with Claude Haiku

Output: /Users/hudsonmitchell-pullman/research-mcp/citation_data/venue_phd_students.json
Cache : /Users/hudsonmitchell-pullman/research-mcp/discovery_cache/venue_phd_cache.json
"""

import json
import os
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

import anthropic
import requests

# ── Paths ──────────────────────────────────────────────────────────────────────
BASE_DIR     = Path(__file__).parent
CITATION_DIR = BASE_DIR / "citation_data"
CACHE_DIR    = BASE_DIR / "discovery_cache"
OUTPUT_FILE  = CITATION_DIR / "venue_phd_students.json"
CACHE_FILE   = CACHE_DIR / "venue_phd_cache.json"

CITATION_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# ── Config ─────────────────────────────────────────────────────────────────────
VENUES = {
    "AIED":   ["Artificial Intelligence in Education", "AIED 20", "Int. Conf. Artificial Intelligence Education"],
    "ICER":   ["ICER", "Computing Education Research Conference", "International Computing Education Research"],
    "CHI":    ["CHI Conference", "Human Factors in Computing Systems", "CHI '2", "CHI Extended Abstracts"],
    "TOCHI":  ["TOCHI", "ACM Transactions on Computer-Human Interaction"],
    "SIGCSE": ["SIGCSE", "Technical Symposium on Computer Science Education", "Proceedings of the 5"],
    "CSCW":   ["CSCW", "Computer-Supported Cooperative Work", "ACM CSCW"],
    "UIST":   ["UIST", "User Interface Software and Technology"],
    "EDM":    ["Educational Data Mining", "EDM 20"],
    "ICDL":   ["International Conference on Development and Learning", "ICDL"],
}

INSTITUTIONS = {
    "MIT": {
        "query_terms": ["MIT", "Massachusetts Institute of Technology"],
        "affiliation_keywords": ["massachusetts institute of technology", "mit.edu", " mit "],
    },
    "CMU": {
        "query_terms": ["Carnegie Mellon", "CMU"],
        "affiliation_keywords": ["carnegie mellon", "cmu.edu", "carnegie-mellon"],
    },
    "Stanford": {
        "query_terms": ["Stanford"],
        "affiliation_keywords": ["stanford university", "stanford.edu"],
    },
    "UCSD": {
        "query_terms": ["UC San Diego", "UCSD"],
        "affiliation_keywords": ["university of california san diego", "uc san diego", "ucsd.edu", "ucsd"],
    },
}

YEAR_RANGE = (2020, 2025)
S2_BASE    = "https://api.semanticscholar.org/graph/v1"
RATE_SLEEP = 2.0   # seconds between API calls; conservative to avoid rate limits

# ── Cache ──────────────────────────────────────────────────────────────────────
_cache: dict = {}

def load_cache() -> None:
    global _cache
    if CACHE_FILE.exists():
        try:
            _cache = json.loads(CACHE_FILE.read_text())
            print(f"[cache] Loaded {len(_cache)} cached entries")
        except Exception:
            _cache = {}

def save_cache() -> None:
    try:
        CACHE_FILE.write_text(json.dumps(_cache, indent=2))
    except Exception as exc:
        print(f"[cache] Save error: {exc}", flush=True)

def cache_get(key: str):
    return _cache.get(key)

def cache_set(key: str, value) -> None:
    _cache[key] = value

# ── S2 helpers ─────────────────────────────────────────────────────────────────
def s2_get(path: str, params: dict, retries: int = 2) -> dict | None:
    """Single S2 API call with caching and rate limiting."""
    cache_key = f"{path}?{json.dumps(params, sort_keys=True)}"
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    time.sleep(RATE_SLEEP)
    url = f"{S2_BASE}{path}"
    for attempt in range(retries + 1):
        try:
            resp = requests.get(url, params=params, timeout=20)
            if resp.status_code == 200:
                data = resp.json()
                cache_set(cache_key, data)
                save_cache()
                return data
            elif resp.status_code == 429:
                wait = 60 * (attempt + 1)  # 60s, 120s, 180s
                print(f"[s2] Rate limited – sleeping {wait}s", flush=True)
                time.sleep(wait)
                continue
            else:
                print(f"[s2] HTTP {resp.status_code} for {path}", flush=True)
                return None
        except Exception as exc:
            if attempt < retries:
                time.sleep(10)
                continue
            print(f"[s2] Exception for {path}: {exc}", flush=True)
            return None
    return None

# ── Institution detection ──────────────────────────────────────────────────────
def detect_institution_from_affiliation(affiliations: list[str]) -> str | None:
    """Check if affiliations string matches any target institution."""
    aff_str = " ".join(affiliations or []).lower()
    for inst, info in INSTITUTIONS.items():
        for kw in info["affiliation_keywords"]:
            if kw in aff_str:
                return inst
    return None

# ── Role classification ────────────────────────────────────────────────────────
def classify_role(h_index: int, paper_count: int, years_active: int) -> str:
    if h_index >= 20 or paper_count >= 60 or years_active >= 10:
        return "professor"
    elif h_index <= 12 and paper_count <= 40 and years_active <= 8:
        return "phd_student"
    return "unknown"

# ── Venue matching ─────────────────────────────────────────────────────────────
def match_venue(paper_venue: str, keywords: list[str]) -> bool:
    if not paper_venue:
        return False
    v = paper_venue.lower()
    for kw in keywords:
        if kw.lower() in v:
            return True
    return False

def canonical_venue(paper_venue: str) -> str | None:
    for name, keywords in VENUES.items():
        if match_venue(paper_venue, keywords):
            return name
    return None

# ── Step 1 – paper search combining venue + institution ───────────────────────
def search_papers_for_venue_and_institution(
    venue_name: str,
    venue_keywords: list[str],
    inst_name: str,
    inst_query_terms: list[str],
) -> list[dict]:
    """Search papers at venue from institution. Returns paper dicts."""
    seen_ids: set[str] = set()
    papers: list[dict] = []

    for v_kw in venue_keywords[:2]:       # 2 venue keywords
        for i_term in inst_query_terms[:1]:  # 1 institution term per venue keyword
            query = f"{v_kw} {i_term}"
            data = s2_get(
                "/paper/search",
                {
                    "query": query,
                    "fields": "paperId,title,abstract,year,venue,citationCount,"
                              "externalIds,authors,openAccessPdf",
                    "limit": 100,
                },
            )
            if not data:
                continue
            for paper in data.get("data", []):
                pid = paper.get("paperId")
                if not pid or pid in seen_ids:
                    continue
                yr = paper.get("year") or 0
                if yr < YEAR_RANGE[0] or yr > YEAR_RANGE[1]:
                    continue
                paper_venue_str = paper.get("venue", "")
                if not match_venue(paper_venue_str, VENUES[venue_name]):
                    continue
                seen_ids.add(pid)
                papers.append(paper)

    print(f"  [{venue_name}+{inst_name}] Found {len(papers)} candidate papers", flush=True)
    return papers

# ── Fetch author profile ───────────────────────────────────────────────────────
def fetch_author(author_id: str) -> dict | None:
    return s2_get(
        f"/author/{author_id}",
        {"fields": "name,affiliations,hIndex,paperCount,citationCount,papers"},
    )

# ── Fetch all papers for author ────────────────────────────────────────────────
def fetch_all_papers(author_id: str) -> list[dict]:
    data = s2_get(
        f"/author/{author_id}/papers",
        {
            "fields": "paperId,title,abstract,year,venue,citationCount,"
                      "externalIds,openAccessPdf,authors",
            "limit": 200,
        },
    )
    if not data:
        return []
    return data.get("data", [])

# ── Find advisor ───────────────────────────────────────────────────────────────
def find_advisor(student_papers: list[dict], student_id: str) -> tuple[str, str]:
    """Most frequent senior co-author in >=2 papers."""
    coauthor_counts: dict[str, int] = {}
    coauthor_names:  dict[str, str] = {}

    for paper in student_papers:
        for author in paper.get("authors", []):
            aid = author.get("authorId")
            if not aid or aid == student_id:
                continue
            coauthor_counts[aid] = coauthor_counts.get(aid, 0) + 1
            coauthor_names[aid]  = author.get("name", "")

    candidates = [(aid, cnt) for aid, cnt in coauthor_counts.items() if cnt >= 2]
    if not candidates:
        return "", ""

    candidates.sort(key=lambda x: -x[1])
    best_id, best_name, best_h = "", "", -1

    for aid, _ in candidates[:5]:
        ainfo = fetch_author(aid)
        if not ainfo:
            continue
        h = ainfo.get("hIndex", 0) or 0
        if h > best_h:
            best_h    = h
            best_id   = aid
            best_name = ainfo.get("name", "")

    return best_name, best_id

# ── Alignment scoring via Claude Haiku ────────────────────────────────────────
def score_alignment(
    name: str,
    institution: str,
    papers: list[dict],
) -> tuple[int, str, list[str]]:
    """Returns (score 0-10, reason, top_papers)."""
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        return 5, "No ANTHROPIC_API_KEY", []

    client = anthropic.Anthropic(api_key=api_key)

    paper_lines = "\n".join(
        f'- [{p.get("year","?")}] {p.get("title","")}: '
        f'{(p.get("abstract") or "")[:200]}'
        for p in papers[:10]
    )

    try:
        msg = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=350,
            system=(
                "You are a research alignment scorer. "
                "Score 0-10 how well this PhD student's work matches the given interests. "
                'Respond ONLY with valid JSON: '
                '{"score": 7, "reason": "...", "top_papers": ["title1", "title2"]}'
            ),
            messages=[{
                "role": "user",
                "content": (
                    "Research interests:\n"
                    "1. AI/LLMs applied to CS education\n"
                    "2. HCI for learning environments\n"
                    "3. Context optimization for LLMs\n"
                    "4. Intelligent tutoring systems\n"
                    "5. Requirements engineering / formal methods\n\n"
                    f"PhD Student: {name} at {institution}\n"
                    f"Their papers:\n{paper_lines}\n\n"
                    "Score their alignment 0-10."
                ),
            }],
        )
        raw = msg.content[0].text.strip()
        # Strip markdown code blocks
        if "```" in raw:
            parts = raw.split("```")
            for part in parts:
                part = part.strip()
                if part.startswith("json"):
                    part = part[4:].strip()
                try:
                    result = json.loads(part)
                    break
                except Exception:
                    continue
            else:
                return 5, "Parse error", []
        else:
            result = json.loads(raw)

        return (
            int(result.get("score", 5)),
            result.get("reason", ""),
            result.get("top_papers", []),
        )
    except Exception as exc:
        print(f"  [claude] Error for {name}: {exc}", flush=True)
        return 5, "Scoring error", []

# ── Email draft ────────────────────────────────────────────────────────────────
def generate_email_draft(student: dict) -> str:
    first  = student["name"].split()[0]
    papers = student.get("submission_history", [])
    ref    = (
        f'I was particularly interested in your paper "{papers[0]["title"]}" ({papers[0]["year"]}).'
        if papers else "Your research profile caught my attention."
    )
    areas  = ", ".join(student.get("research_areas", [])[:3]) or "AI in education"
    reason = student.get("alignment_reason", "")
    reason_line = f"\nThe synergy I see: {reason}" if reason else ""

    return (
        f"Subject: Research Collaboration Inquiry — {student['name']}\n\n"
        f"Hi {first},\n\n"
        f"{ref} Your work in {areas} aligns closely with my research on AI for CS education "
        f"and context optimization for LLMs.{reason_line}\n\n"
        f"I'm a PhD student at [Your Institution] focused on requirements engineering pedagogy "
        f"in the AI era. I'd love to connect — would you be open to a 20-minute virtual chat "
        f"at your convenience?\n\n"
        f"Best regards,\n[Your name]\n[Your institution]\n[Your email]"
    )

# ── Save output ────────────────────────────────────────────────────────────────
def save_output(students: list[dict]) -> None:
    data = {
        "fetched_at": datetime.utcnow().isoformat() + "Z",
        "venues_searched": list(VENUES.keys()),
        "institutions": list(INSTITUTIONS.keys()),
        "year_range": list(YEAR_RANGE),
        "total_students": len(students),
        "students": students,
    }
    OUTPUT_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    print(f"[save] {len(students)} students → {OUTPUT_FILE}", flush=True)

# ── Main pipeline ──────────────────────────────────────────────────────────────
def main() -> None:
    print("=== Venue PhD Discovery ===", flush=True)
    print(f"Output: {OUTPUT_FILE}", flush=True)
    load_cache()

    # Load existing output to resume
    all_students: dict[str, dict] = {}
    professor_ids: set[str] = set()

    if OUTPUT_FILE.exists():
        try:
            existing = json.loads(OUTPUT_FILE.read_text())
            for s in existing.get("students", []):
                all_students[s["s2_author_id"]] = s
            print(f"[resume] Loaded {len(all_students)} existing students", flush=True)
        except Exception:
            pass

    for venue_name, venue_keywords in VENUES.items():
        for inst_name, inst_info in INSTITUTIONS.items():
            print(f"\n=== {venue_name} + {inst_name} ===", flush=True)

            papers = search_papers_for_venue_and_institution(
                venue_name,
                venue_keywords,
                inst_name,
                inst_info["query_terms"],
            )

            for paper in papers:
                paper_year  = paper.get("year", 0) or 0
                paper_title = paper.get("title", "")
                paper_venue_str = paper.get("venue", "")
                citations   = paper.get("citationCount", 0) or 0

                ext     = paper.get("externalIds") or {}
                arxiv   = ext.get("ArXiv")
                pdf_url = (paper.get("openAccessPdf") or {}).get("url")

                for author in paper.get("authors", []):
                    author_id   = author.get("authorId")
                    author_name = author.get("name", "")

                    if not author_id:
                        continue
                    if author_id in professor_ids:
                        continue

                    # Already processed this student — just update submission history
                    if author_id in all_students:
                        hist = all_students[author_id]["submission_history"]
                        canon = canonical_venue(paper_venue_str) or venue_name
                        if not any(h["title"] == paper_title for h in hist):
                            hist.append({
                                "venue":     canon,
                                "year":      paper_year,
                                "title":     paper_title,
                                "citations": citations,
                            })
                            if canon not in all_students[author_id]["venues_published"]:
                                all_students[author_id]["venues_published"].append(canon)
                        continue

                    # Fetch author profile
                    print(f"  Checking: {author_name} ({author_id})", flush=True)
                    ainfo = fetch_author(author_id)
                    if not ainfo:
                        continue

                    # Check affiliation – S2 often returns empty; accept the student
                    # if we found them via venue+institution search query
                    affiliations  = ainfo.get("affiliations") or []
                    aff_inst      = detect_institution_from_affiliation(affiliations)
                    # We accept this author because we searched specifically for inst_name papers
                    effective_inst = aff_inst or inst_name

                    h_index    = ainfo.get("hIndex", 0) or 0
                    paper_count = ainfo.get("paperCount", 0) or 0
                    papers_meta = ainfo.get("papers", [])
                    years       = [p["year"] for p in papers_meta if p.get("year")]
                    years_active = (max(years) - min(years) + 1) if len(years) >= 2 else 1

                    role = classify_role(h_index, paper_count, years_active)
                    if role == "professor":
                        professor_ids.add(author_id)
                        print(f"    -> professor, skipping", flush=True)
                        continue

                    # Fetch all papers for this student
                    print(f"    Fetching all papers for {author_name}…", flush=True)
                    all_papers_raw = fetch_all_papers(author_id)

                    # Structured paper list
                    structured_papers: list[dict] = []
                    for p in all_papers_raw:
                        pext  = p.get("externalIds") or {}
                        ppdf  = (p.get("openAccessPdf") or {}).get("url")
                        structured_papers.append({
                            "paperId":       p.get("paperId", ""),
                            "title":         p.get("title", ""),
                            "abstract":      p.get("abstract") or "",
                            "year":          p.get("year"),
                            "venue":         p.get("venue", ""),
                            "citationCount": p.get("citationCount", 0) or 0,
                            "arxivId":       pext.get("ArXiv"),
                            "pdfUrl":        ppdf,
                            "s2Url":         f"https://semanticscholar.org/paper/{p.get('paperId', '')}",
                        })

                    # Submission history at target venues
                    submission_history: list[dict] = []
                    venues_published:   list[str]  = []

                    for p in structured_papers:
                        cv = canonical_venue(p["venue"])
                        if cv and p.get("year", 0) >= YEAR_RANGE[0]:
                            if not any(h["title"] == p["title"] for h in submission_history):
                                submission_history.append({
                                    "venue":     cv,
                                    "year":      p["year"] or 0,
                                    "title":     p["title"],
                                    "citations": p["citationCount"],
                                })
                            if cv not in venues_published:
                                venues_published.append(cv)

                    # Ensure the triggering paper is in the history
                    trigger_cv = canonical_venue(paper_venue_str) or venue_name
                    if not any(h["title"] == paper_title for h in submission_history):
                        submission_history.append({
                            "venue":     trigger_cv,
                            "year":      paper_year,
                            "title":     paper_title,
                            "citations": citations,
                        })
                    if trigger_cv not in venues_published:
                        venues_published.append(trigger_cv)

                    submission_history.sort(key=lambda x: -x["year"])

                    # Find advisor
                    print(f"    Finding advisor for {author_name}…", flush=True)
                    advisor_name, advisor_id = find_advisor(structured_papers, author_id)

                    # Score alignment
                    print(f"    Scoring alignment for {author_name}…", flush=True)
                    score, reason, top_papers = score_alignment(
                        author_name, effective_inst, structured_papers
                    )

                    research_areas = list(dict.fromkeys(venues_published))  # preserve order, dedupe

                    student_entry = {
                        "name":              author_name,
                        "s2_author_id":      author_id,
                        "institution":       effective_inst,
                        "department":        "",
                        "affiliation_raw":   ", ".join(affiliations),
                        "email":             "",
                        "website":           "",
                        "advisor":           advisor_name,
                        "advisor_s2_id":     advisor_id,
                        "h_index":           h_index,
                        "citation_count":    ainfo.get("citationCount", 0) or 0,
                        "paper_count":       paper_count,
                        "role":              role,
                        "alignment_score":   score,
                        "alignment_reason":  reason,
                        "top_matching_papers": top_papers,
                        "research_areas":    research_areas,
                        "venues_published":  venues_published,
                        "submission_history": submission_history,
                        "all_papers":        structured_papers,
                        "email_draft":       "",
                    }
                    student_entry["email_draft"] = generate_email_draft(student_entry)

                    all_students[author_id] = student_entry
                    print(
                        f"    -> {role} | inst={effective_inst} | score={score} "
                        f"| total={len(all_students)}",
                        flush=True,
                    )

                    # Save progress every 10 new students
                    if len(all_students) % 10 == 0:
                        students_list = sorted(
                            all_students.values(),
                            key=lambda s: -s["alignment_score"],
                        )
                        save_output(list(students_list))

    # Final save
    students_list = sorted(all_students.values(), key=lambda s: -s["alignment_score"])
    save_output(list(students_list))
    print(f"\nDone. {len(students_list)} PhD students found.", flush=True)


if __name__ == "__main__":
    main()
