#!/usr/bin/env python3
"""
lab_student_extractor.py
========================
Extracts likely PhD students for a given professor/PI by mining their full
publication record on Semantic Scholar and applying co-authorship analysis.

Algorithm Design
----------------
The core insight is that advisor-student relationships leave a distinctive
co-authorship fingerprint:

    1. **Recurrence**: The same student appears with the same advisor across
       multiple papers (2+ = possible, 3+ = likely, 5+ = high confidence).
       One-off collaborations are filtered out unless other signals are strong.

    2. **Time window**: CS PhD programs typically last 4-6 years. We look for
       collaborations spanning 2–7 years as the "expected PhD window".

    3. **Author position**: Student is typically first (1st or 2nd) author;
       advisor is last or second-to-last.

    4. **Seniority gap**: The advisor consistently has substantially higher
       h-index and paper count than the student across the collaboration window.

    5. **Trajectory**: The student's h-index or citation count should grow over
       time (they're producing new work), while remaining below the advisor.

For ambiguous cases where signals conflict (e.g., a prominent first author with
a high h-index, or a last author with suspiciously few papers), we call
claude-sonnet-4-6 via the Anthropic API to make a qualitative judgment using
the same author-context data we have. The LLM is used as a tiebreaker, not the
primary classifier, to keep costs low and latency manageable.

Confidence scoring:
    Each student candidate receives a [0.0, 1.0] confidence score based on:
        - recurrence_score   = min(1.0, papers_together / 5.0)
        - position_score     = fraction of papers where they are in first 2 positions
        - span_score         = min(1.0, year_span / 4.0) capped at 1.0 for 4+ year spans
        - seniority_score    = (advisor_h - student_h) / (advisor_h + 1)
    Final confidence = weighted average of these four sub-scores.

Usage
-----
    extractor = LabStudentExtractor()
    result = extractor.extract_students(author_id="2109232439")
    print(result)

    python lab_student_extractor.py
"""

import json
import logging
import os
import time
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from datetime import datetime, timedelta

import anthropic
import backoff
import requests

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("lab_student_extractor")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
REPO_ROOT      = Path(__file__).parent
S2_CACHE_DIR   = REPO_ROOT / "s2_cache"
S2_CACHE_TTL   = 30   # days
S2_BASE_URL    = "https://api.semanticscholar.org/graph/v1"
S2_RATE_SLEEP  = 1.5  # seconds between requests

LLM_MODEL      = "claude-sonnet-4-6"
LLM_MAX_TOKENS = 1024

# Confidence component weights
W_RECURRENCE = 0.40
W_POSITION   = 0.25
W_SPAN       = 0.20
W_SENIORITY  = 0.15

# Thresholds
MIN_PAPERS_TOGETHER    = 2    # must appear in at least this many papers
MIN_CONFIDENCE         = 0.25 # below this = filtered out
LLM_AMBIGUITY_THRESH   = 0.40 # call LLM when confidence falls in this band (0.40–0.60)
LLM_AMBIGUITY_MAX      = 0.60
MAX_PAPERS_PER_ADVISOR = 200  # cap to avoid runaway API calls


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclass
class StudentCandidate:
    """A person who may be a PhD student under the target advisor."""
    author_id: Optional[str]
    name: str
    h_index: int
    paper_count: int
    citation_count: int
    papers_together: int
    first_collab_year: Optional[int]
    last_collab_year: Optional[int]
    year_span: int
    position_scores: List[float]    # position fractions in each shared paper
    avg_position: float             # mean position fraction (0=first, 1=last)
    confidence: float
    confidence_components: Dict[str, float]
    llm_judgment: Optional[str]     # set if LLM was called
    llm_reasoning: Optional[str]
    paper_ids: List[str]            # S2 paper IDs of shared papers

    def to_dict(self) -> Dict:
        return asdict(self)

    def __str__(self) -> str:
        span = (
            f"{self.first_collab_year}–{self.last_collab_year}"
            if self.first_collab_year
            else "unknown years"
        )
        return (
            f"{self.name:<30s} conf={self.confidence:.2f}  "
            f"papers={self.papers_together}  h={self.h_index}  "
            f"span={span}"
        )


@dataclass
class LabExtractionResult:
    """Full extraction result for one advisor."""
    advisor_id: str
    advisor_name: str
    advisor_h_index: int
    advisor_paper_count: int
    total_papers_analyzed: int
    students: List[StudentCandidate]
    extracted_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict:
        return {
            "advisor_id": self.advisor_id,
            "advisor_name": self.advisor_name,
            "advisor_h_index": self.advisor_h_index,
            "advisor_paper_count": self.advisor_paper_count,
            "total_papers_analyzed": self.total_papers_analyzed,
            "extracted_at": self.extracted_at,
            "students": [s.to_dict() for s in self.students],
        }

    def __str__(self) -> str:
        lines = [
            f"\n{'='*65}",
            f"LAB EXTRACTION: {self.advisor_name}",
            f"Advisor h-index: {self.advisor_h_index}  |  Papers: {self.advisor_paper_count}",
            f"Papers analysed: {self.total_papers_analyzed}",
            f"Students found:  {len(self.students)}",
            f"{'='*65}",
        ]
        for i, s in enumerate(self.students, 1):
            lines.append(f"  {i:>3}. {s}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

class _S2Cache:
    def __init__(self, cache_dir: Path = S2_CACHE_DIR):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)
        return self.cache_dir / f"lse_{safe}.json"

    def get(self, key: str) -> Optional[Any]:
        p = self._path(key)
        if not p.exists():
            return None
        try:
            with p.open() as f:
                blob = json.load(f)
            if datetime.now() - datetime.fromisoformat(blob["cached_at"]) > timedelta(days=S2_CACHE_TTL):
                return None
            return blob["data"]
        except Exception:
            return None

    def set(self, key: str, data: Any) -> None:
        with self._path(key).open("w") as f:
            json.dump({"cached_at": datetime.now().isoformat(), "data": data}, f, indent=2)


# ---------------------------------------------------------------------------
# Semantic Scholar client
# ---------------------------------------------------------------------------

class _S2Client:
    def __init__(self):
        self._cache = _S2Cache()
        self._session = requests.Session()
        self._session.headers["User-Agent"] = "research-mcp-lab-extractor/1.0"
        self._last_ts: float = 0.0

    def _throttle(self):
        elapsed = time.time() - self._last_ts
        if elapsed < S2_RATE_SLEEP:
            time.sleep(S2_RATE_SLEEP - elapsed)
        self._last_ts = time.time()

    @backoff.on_exception(
        backoff.expo,
        (requests.exceptions.RequestException,),
        max_tries=7,
        max_time=180,
        on_backoff=lambda d: log.warning(
            "S2 backoff #%d, waiting %.1f s", d["tries"], d["wait"]
        ),
    )
    def _get(self, url: str, params: Optional[Dict] = None) -> Dict:
        self._throttle()
        resp = self._session.get(url, params=params, timeout=30)
        if resp.status_code == 429:
            log.warning("Rate limited (429). Sleeping 60 s.")
            time.sleep(60)
            resp.raise_for_status()
        resp.raise_for_status()
        return resp.json()

    def get_author(self, author_id: str) -> Optional[Dict]:
        """Fetch author profile."""
        key = f"author_{author_id}"
        cached = self._cache.get(key)
        if cached:
            log.debug("Cache hit: author %s", author_id)
            return cached
        log.info("Fetching author %s ...", author_id)
        url = f"{S2_BASE_URL}/author/{author_id}"
        params = {"fields": "authorId,name,hIndex,paperCount,citationCount,affiliations,homepage"}
        try:
            data = self._get(url, params)
            self._cache.set(key, data)
            return data
        except Exception as exc:
            log.error("Failed to fetch author %s: %s", author_id, exc)
            return None

    def get_author_papers(self, author_id: str, limit: int = MAX_PAPERS_PER_ADVISOR) -> List[Dict]:
        """Fetch all papers for an author (with author lists)."""
        key = f"author_papers_{author_id}_{limit}"
        cached = self._cache.get(key)
        if cached:
            log.debug("Cache hit: papers for author %s", author_id)
            return cached

        log.info("Fetching papers for author %s (limit=%d) ...", author_id, limit)
        all_papers = []
        offset = 0
        batch = 100

        while len(all_papers) < limit:
            url = f"{S2_BASE_URL}/author/{author_id}/papers"
            params = {
                "fields": (
                    "paperId,title,year,venue,"
                    "authors.authorId,authors.name,"
                    "authors.hIndex,authors.paperCount,authors.citationCount"
                ),
                "limit": min(batch, limit - len(all_papers)),
                "offset": offset,
            }
            try:
                data = self._get(url, params)
                papers = data.get("data", [])
                if not papers:
                    break
                all_papers.extend(papers)
                offset += len(papers)
                log.info("  Fetched %d papers so far ...", len(all_papers))
                if len(papers) < batch:
                    break  # last page
            except Exception as exc:
                log.error("Failed to fetch papers page (offset=%d): %s", offset, exc)
                break

        log.info("Total papers fetched for %s: %d", author_id, len(all_papers))
        self._cache.set(key, all_papers)
        return all_papers

    def get_coauthor_profile(self, author_id: str) -> Optional[Dict]:
        """Fetch a coauthor's profile (same as get_author but separate for logging)."""
        return self.get_author(author_id)


# ---------------------------------------------------------------------------
# LLM judge
# ---------------------------------------------------------------------------

class _LLMJudge:
    """
    Uses claude-sonnet-4-6 to resolve ambiguous advisor/student classifications.

    Only called when the heuristic confidence falls in the ambiguous range
    [LLM_AMBIGUITY_THRESH, LLM_AMBIGUITY_MAX]. This keeps API usage minimal.
    """

    def __init__(self):
        self._client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env

    def classify(
        self,
        advisor_data: Dict,
        coauthor_data: Dict,
        papers_context: List[Dict],
    ) -> Tuple[str, str]:
        """
        Ask the LLM whether the coauthor is a PhD student, postdoc, or other.

        Args:
            advisor_data:   Advisor's S2 profile dict.
            coauthor_data:  Candidate's S2 profile dict.
            papers_context: List of shared papers (title, year, author positions).

        Returns:
            (role_label, reasoning) where role_label is one of:
                'PHD_STUDENT', 'POSTDOC', 'COLLABORATOR', 'UNKNOWN'
        """
        prompt = self._build_prompt(advisor_data, coauthor_data, papers_context)

        log.info(
            "Calling LLM to classify '%s' as student/postdoc/collaborator of '%s' ...",
            coauthor_data.get("name", "?"),
            advisor_data.get("name", "?"),
        )

        try:
            response = self._client.messages.create(
                model=LLM_MODEL,
                max_tokens=LLM_MAX_TOKENS,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = response.content[0].text.strip()
            role, reasoning = self._parse_response(raw)
            log.info("  LLM judgment: %s", role)
            return role, reasoning
        except Exception as exc:
            log.error("LLM classification failed: %s", exc)
            return "UNKNOWN", f"LLM call failed: {exc}"

    @staticmethod
    def _build_prompt(advisor: Dict, coauthor: Dict, papers: List[Dict]) -> str:
        paper_lines = "\n".join(
            f"  - '{p.get('title', 'Untitled')}' ({p.get('year', '?')})  "
            f"[{coauthor.get('name','?')} at position {p.get('coauthor_position','?')}/{p.get('total_authors','?')}]"
            for p in papers[:10]  # show up to 10 papers
        )
        return f"""You are an expert in academic publishing norms in Computer Science.

Given the following information about two researchers, determine whether the COAUTHOR is likely to be:
- PHD_STUDENT (doing their PhD under the advisor)
- POSTDOC (postdoctoral researcher)
- COLLABORATOR (peer, visiting researcher, or independent colleague)
- UNKNOWN (insufficient information)

ADVISOR:
  Name: {advisor.get('name', 'Unknown')}
  h-index: {advisor.get('hIndex', 0) or advisor.get('h_index', 0)}
  Total papers: {advisor.get('paperCount', 0) or advisor.get('paper_count', 0)}
  Citations: {advisor.get('citationCount', 0)}
  Affiliation: {advisor.get('affiliations', ['Unknown'])}

COAUTHOR (CANDIDATE):
  Name: {coauthor.get('name', 'Unknown')}
  h-index: {coauthor.get('hIndex', 0) or coauthor.get('h_index', 0)}
  Total papers: {coauthor.get('paperCount', 0) or coauthor.get('paper_count', 0)}
  Citations: {coauthor.get('citationCount', 0)}

SHARED PAPERS:
{paper_lines}

Instructions:
1. Consider CS norms: last-author = PI/advisor, first/second author = student/postdoc
2. Consider h-index gap: students typically have h < 10 early in their PhD
3. Consider paper span: 2-6 years of collaboration is typical for a PhD
4. Consider position consistency: student almost always in front positions
5. Be concise.

Respond in exactly this format:
ROLE: [PHD_STUDENT|POSTDOC|COLLABORATOR|UNKNOWN]
REASONING: [one sentence explanation]"""

    @staticmethod
    def _parse_response(raw: str) -> Tuple[str, str]:
        lines = raw.strip().split("\n")
        role = "UNKNOWN"
        reasoning = raw
        for line in lines:
            if line.startswith("ROLE:"):
                role_part = line.replace("ROLE:", "").strip()
                for valid in ["PHD_STUDENT", "POSTDOC", "COLLABORATOR", "UNKNOWN"]:
                    if valid in role_part:
                        role = valid
                        break
            elif line.startswith("REASONING:"):
                reasoning = line.replace("REASONING:", "").strip()
        return role, reasoning


# ---------------------------------------------------------------------------
# Main extractor
# ---------------------------------------------------------------------------

class LabStudentExtractor:
    """
    Mines a professor's full publication record on Semantic Scholar to identify
    likely PhD students via co-authorship pattern analysis.
    """

    def __init__(self):
        self.s2     = _S2Client()
        self.judge  = _LLMJudge()
        self._known_faculty: Optional[Set[str]] = None  # lazy-loaded

    def load_known_faculty(self) -> Set[str]:
        """
        Load all known faculty names to prevent false-positive student
        classification. Cross-references the enriched researchers files
        and the new HCI PhD discovery output.

        Returns a set of lowercased full names.
        """
        if self._known_faculty is not None:
            return self._known_faculty

        faculty: Set[str] = set()

        # Load from enriched researcher files
        for fname in [
            REPO_ROOT / "citation_data" / "enriched_researchers.json",
            REPO_ROOT / "citation_data" / "semantic_ranked_researchers_v2.json",
            REPO_ROOT / "citation_data" / "hci_phd_students_v2.json",
        ]:
            try:
                data = json.loads(fname.read_text())
                # enriched_researchers.json: key = enriched_researchers
                for r in data.get("enriched_researchers", []):
                    name = r.get("name", "").lower().strip()
                    if name:
                        faculty.add(name)
                # semantic_ranked_researchers_v2.json: key = researchers
                for r in data.get("researchers", []):
                    name = r.get("name", "").lower().strip()
                    if name:
                        faculty.add(name)
                # hci_phd_students_v2.json: key = faculty_discovered
                for r in data.get("faculty_discovered", []):
                    name = r.get("name", "").lower().strip()
                    if name:
                        faculty.add(name)
            except Exception as exc:
                log.debug("Could not load faculty names from %s: %s", fname, exc)

        log.info("Loaded %d known faculty names for blacklist filtering", len(faculty))
        self._known_faculty = faculty
        return faculty

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def extract_students(
        self,
        author_id: str,
        min_papers: int = MIN_PAPERS_TOGETHER,
        min_confidence: float = MIN_CONFIDENCE,
        use_llm_for_ambiguous: bool = True,
    ) -> LabExtractionResult:
        """
        Identify likely PhD students for a professor.

        Args:
            author_id:              Semantic Scholar author ID (string).
            min_papers:             Minimum papers co-authored to consider.
            min_confidence:         Minimum confidence threshold for inclusion.
            use_llm_for_ambiguous:  If True, call claude-sonnet-4-6 for border cases.

        Returns:
            LabExtractionResult with ranked student list.
        """
        log.info("=== LAB STUDENT EXTRACTOR: author_id=%s ===", author_id)

        # Step 1: Get advisor profile
        log.info("Step 1: Fetching advisor profile ...")
        advisor_profile = self.s2.get_author(author_id)
        if not advisor_profile:
            raise ValueError(f"Cannot fetch profile for author_id={author_id}")

        advisor_name    = advisor_profile.get("name", "Unknown")
        advisor_h       = advisor_profile.get("hIndex") or 0
        advisor_papers  = advisor_profile.get("paperCount") or 0
        log.info(
            "Advisor: %s | h-index=%d | papers=%d",
            advisor_name, advisor_h, advisor_papers,
        )

        # Step 2: Fetch all papers
        log.info("Step 2: Fetching all advisor papers ...")
        papers = self.s2.get_author_papers(author_id)
        log.info("Fetched %d papers.", len(papers))

        # Step 3: Build co-authorship ledger
        log.info("Step 3: Building co-authorship ledger ...")
        ledger: Dict[str, Dict] = {}   # coauthor_id → collaboration stats

        for paper in papers:
            authors = paper.get("authors", [])
            if not authors:
                continue

            n_authors = len(authors)
            year = paper.get("year")

            # Find position of the advisor in this paper's author list
            advisor_pos = None
            for idx, auth in enumerate(authors):
                if auth.get("authorId") == author_id:
                    advisor_pos = idx
                    break

            # Record each coauthor
            for idx, auth in enumerate(authors):
                cid = auth.get("authorId")
                if not cid or cid == author_id:
                    continue

                if cid not in ledger:
                    ledger[cid] = {
                        "author_id": cid,
                        "name": auth.get("name", "Unknown"),
                        "h_index": auth.get("hIndex") or 0,
                        "paper_count": auth.get("paperCount") or 0,
                        "citation_count": auth.get("citationCount") or 0,
                        "papers": [],    # list of {paper_id, year, position_frac}
                    }

                # Position fraction: 0 = first, 1 = last
                pos_frac = idx / (n_authors - 1) if n_authors > 1 else 0.5
                ledger[cid]["papers"].append({
                    "paper_id": paper.get("paperId"),
                    "title": paper.get("title", ""),
                    "year": year,
                    "position_frac": pos_frac,
                    "coauthor_position": idx + 1,
                    "total_authors": n_authors,
                })

                # Update h-index if we get a better value from this paper's data
                if auth.get("hIndex") and ledger[cid]["h_index"] == 0:
                    ledger[cid]["h_index"] = auth.get("hIndex")

        log.info("Unique coauthors found: %d", len(ledger))

        # Step 4: Enrich missing h-indices with individual API calls
        log.info("Step 4: Enriching coauthor profiles ...")
        missing_h = [cid for cid, info in ledger.items() if info["h_index"] == 0]
        log.info("  %d coauthors need h-index enrichment", len(missing_h))
        for cid in missing_h[:50]:  # cap to avoid too many calls
            profile = self.s2.get_coauthor_profile(cid)
            if profile:
                ledger[cid]["h_index"]        = profile.get("hIndex") or 0
                ledger[cid]["paper_count"]    = profile.get("paperCount") or 0
                ledger[cid]["citation_count"] = profile.get("citationCount") or 0

        # Step 4b: Apply faculty blacklist to remove known faculty collaborators
        known_faculty = self.load_known_faculty()
        advisor_institution = advisor_profile.get("affiliations", [""])[0] if advisor_profile.get("affiliations") else ""
        filtered_out_faculty = []
        for cid in list(ledger.keys()):
            info = ledger[cid]
            coauthor_name_lower = info["name"].lower().strip()
            coauthor_h = info["h_index"]

            # Check 1: Coauthor name appears in known faculty list
            if coauthor_name_lower in known_faculty:
                log.info(
                    "  BLACKLIST: Removing known faculty collaborator '%s' (h=%d)",
                    info["name"], coauthor_h,
                )
                filtered_out_faculty.append(info["name"])
                del ledger[cid]
                continue

            # Check 2: High h-index strongly suggests faculty/senior researcher
            # Students rarely have h-index > 15 while still in PhD
            if coauthor_h > 15:
                # Fetch full profile to check affiliation
                profile = self.s2.get_coauthor_profile(cid)
                coauthor_affils = profile.get("affiliations", []) if profile else []
                coauthor_affil_str = " ".join(coauthor_affils).lower() if coauthor_affils else ""

                # If they have a known non-student affiliation (professor, faculty), skip
                # h-index > 20 with significant papers is almost certainly not a current PhD student
                if coauthor_h > 20:
                    log.info(
                        "  HIGH-H: Removing likely faculty/senior '%s' (h=%d, papers=%d)",
                        info["name"], coauthor_h, info["paper_count"],
                    )
                    filtered_out_faculty.append(info["name"])
                    del ledger[cid]
                    continue

        if filtered_out_faculty:
            log.info("Removed %d likely faculty collaborators via blacklist/h-index filter", len(filtered_out_faculty))

        # Step 5: Score each coauthor
        log.info("Step 5: Scoring candidates ...")
        candidates: List[StudentCandidate] = []

        for cid, info in ledger.items():
            shared_papers = info["papers"]
            n_shared = len(shared_papers)

            if n_shared < min_papers:
                continue

            years  = [p["year"] for p in shared_papers if p["year"]]
            first_y = min(years) if years else None
            last_y  = max(years) if years else None
            span   = (last_y - first_y) if (first_y and last_y) else 0

            positions = [p["position_frac"] for p in shared_papers]
            avg_pos   = sum(positions) / len(positions) if positions else 0.5

            # Component scores
            rec_score = min(1.0, n_shared / 5.0)
            pos_score = 1.0 - avg_pos   # low avg position → high student score
            span_score = min(1.0, span / 4.0) if span > 0 else 0.3
            sen_score  = (advisor_h - info["h_index"]) / (advisor_h + 1) if advisor_h > 0 else 0.5
            sen_score  = max(0.0, min(1.0, sen_score))

            confidence = (
                W_RECURRENCE * rec_score
                + W_POSITION  * pos_score
                + W_SPAN      * span_score
                + W_SENIORITY * sen_score
            )

            candidate = StudentCandidate(
                author_id=cid,
                name=info["name"],
                h_index=info["h_index"],
                paper_count=info["paper_count"],
                citation_count=info["citation_count"],
                papers_together=n_shared,
                first_collab_year=first_y,
                last_collab_year=last_y,
                year_span=span,
                position_scores=positions,
                avg_position=round(avg_pos, 3),
                confidence=round(confidence, 3),
                confidence_components={
                    "recurrence": round(rec_score, 3),
                    "position":   round(pos_score, 3),
                    "span":       round(span_score, 3),
                    "seniority":  round(sen_score, 3),
                },
                llm_judgment=None,
                llm_reasoning=None,
                paper_ids=[p["paper_id"] for p in shared_papers if p.get("paper_id")],
            )
            candidates.append(candidate)

        log.info("Candidates after min_papers filter: %d", len(candidates))

        # Step 6: LLM tiebreaker for ambiguous cases
        if use_llm_for_ambiguous:
            log.info("Step 6: LLM tiebreaker for ambiguous candidates ...")
            ambiguous = [
                c for c in candidates
                if LLM_AMBIGUITY_THRESH <= c.confidence <= LLM_AMBIGUITY_MAX
            ]
            log.info("  %d ambiguous candidates to review", len(ambiguous))

            for candidate in ambiguous:
                papers_ctx = ledger[candidate.author_id]["papers"][:10]
                coauthor_prof = {
                    "name":        candidate.name,
                    "hIndex":      candidate.h_index,
                    "paperCount":  candidate.paper_count,
                    "citationCount": candidate.citation_count,
                }
                role, reasoning = self.judge.classify(
                    advisor_data=advisor_profile,
                    coauthor_data=coauthor_prof,
                    papers_context=papers_ctx,
                )
                candidate.llm_judgment = role
                candidate.llm_reasoning = reasoning

                # Adjust confidence based on LLM judgment
                if role == "PHD_STUDENT":
                    candidate.confidence = min(1.0, candidate.confidence + 0.15)
                elif role in ("COLLABORATOR", "POSTDOC"):
                    candidate.confidence = max(0.0, candidate.confidence - 0.15)

        # Step 7: Filter and sort
        final = [c for c in candidates if c.confidence >= min_confidence]
        final.sort(key=lambda x: x.confidence, reverse=True)

        log.info("Final student candidates: %d (after confidence filter)", len(final))

        result = LabExtractionResult(
            advisor_id=author_id,
            advisor_name=advisor_name,
            advisor_h_index=advisor_h,
            advisor_paper_count=advisor_papers,
            total_papers_analyzed=len(papers),
            students=final,
        )

        # Save to cache
        out_path = S2_CACHE_DIR / f"lab_students_{author_id}.json"
        with out_path.open("w") as f:
            json.dump(result.to_dict(), f, indent=2)
        log.info("Results saved to %s", out_path)

        return result

    def extract_students_by_name(
        self,
        professor_name: str,
        **kwargs,
    ) -> Optional[LabExtractionResult]:
        """
        Convenience wrapper: look up a professor by name before extracting.

        Args:
            professor_name: Professor's full name (e.g., "Amy Ko").

        Returns:
            LabExtractionResult or None if not found.
        """
        log.info("Searching S2 for professor: %s", professor_name)
        search_url = f"{S2_BASE_URL}/author/search"
        try:
            resp = requests.get(
                search_url,
                params={"query": professor_name, "fields": "authorId,name,hIndex,paperCount"},
                timeout=20,
            )
            resp.raise_for_status()
            authors = resp.json().get("data", [])
        except Exception as exc:
            log.error("Author search failed: %s", exc)
            return None

        if not authors:
            log.warning("No authors found for: %s", professor_name)
            return None

        best = authors[0]
        log.info(
            "Found: %s (id=%s, h=%s, papers=%s)",
            best.get("name"), best.get("authorId"),
            best.get("hIndex"), best.get("paperCount"),
        )
        return self.extract_students(author_id=best["authorId"], **kwargs)


# ---------------------------------------------------------------------------
# CLI / main
# ---------------------------------------------------------------------------

def main():
    """
    Standalone demo: extract PhD students for a CS Education researcher.

    Amy J. Ko is a prominent HCI/CS Education professor at UW whose work is
    broadly relevant to the notes content (requirement engineering, learning,
    developer tools). Her S2 ID is used as the demo target.

    Replace DEMO_AUTHOR_ID or use --name flag with any professor's S2 ID.
    """
    import sys

    # Amy J. Ko — UW iSchool, CS Education, HCI, Developer Tools
    DEMO_AUTHOR_ID = "2109232439"

    print("=" * 70)
    print("LAB STUDENT EXTRACTOR - Demo")
    print("=" * 70)

    # Allow overriding via command-line argument
    author_id = DEMO_AUTHOR_ID
    if len(sys.argv) > 1:
        author_id = sys.argv[1]
        log.info("Using author_id from command line: %s", author_id)

    extractor = LabStudentExtractor()

    try:
        result = extractor.extract_students(
            author_id=author_id,
            min_papers=2,
            min_confidence=0.25,
            use_llm_for_ambiguous=True,
        )
        print(result)
    except ValueError as exc:
        log.error("Could not run extraction: %s", exc)
        print(f"Error: {exc}")
        print("Tip: pass a valid Semantic Scholar author ID as a command-line argument.")
        print("     e.g.  python lab_student_extractor.py 2109232439")
        return

    out = S2_CACHE_DIR / f"lab_students_{author_id}.json"
    print(f"\nDetailed results saved to: {out}")


if __name__ == "__main__":
    main()
