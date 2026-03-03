#!/usr/bin/env python3
"""
paper_author_role_classifier.py
================================
Classifies authors of academic papers into roles: ADVISOR, PHD_STUDENT, or POSTDOC.

Algorithm Design
----------------
Author position in a paper's author list is a well-established heuristic in Computer
Science. The norm (not universal but dominant in CS/HCI/SE) is:

    - First 1-2 authors: primary contributors, typically PhD students doing the work.
    - Last 1-2 authors: senior/PI authors who supervised, typically advisors.
    - Middle authors: collaborators, postdocs, or co-advisors.

We augment positional heuristics with h-index data from Semantic Scholar to resolve
ambiguity. A high h-index first-author is likely a postdoc or senior researcher, not a
student. A low h-index last-author might be a junior faculty member, not a full PI.

Confidence is computed as a weighted blend of:
    1. Positional score   (0-1, from author list position)
    2. H-index ratio      (coauthor h-index vs. paper median h-index)
    3. Paper count signal (very few papers → more likely student)

Usage
-----
    classifier = AuthorRoleClassifier()
    results = classifier.classify_paper_authors(paper_id="649def34f8be52c8b66281af98ae884c1ab278b")
    for r in results:
        print(r)

    # or standalone:
    python paper_author_role_classifier.py
"""

import json
import logging
import math
import time
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from datetime import datetime, timedelta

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
log = logging.getLogger("paper_author_role_classifier")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
S2_CACHE_DIR = Path(__file__).parent / "s2_cache"
S2_CACHE_TTL_DAYS = 30
S2_BASE_URL = "https://api.semanticscholar.org/graph/v1"
S2_RATE_LIMIT_SLEEP = 1.2  # seconds between requests (free tier ~1 req/sec)

# Author-list position thresholds (fractions of total author count)
ADVISOR_POSITION_THRESHOLD = 0.75   # last 25 % of list → advisor signal
STUDENT_POSITION_THRESHOLD = 0.25   # first 25 % of list → student signal

# H-index ratio thresholds (relative to paper median)
# A ratio < STUDENT_H_RATIO strongly suggests student/junior status
STUDENT_H_RATIO = 0.4
# A ratio > ADVISOR_H_RATIO strongly suggests PI/advisor status
ADVISOR_H_RATIO = 1.6

# Very small paper counts → strongly junior
STUDENT_MAX_PAPERS = 20


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------
class AuthorRole(str, Enum):
    ADVISOR = "ADVISOR"
    PHD_STUDENT = "PHD_STUDENT"
    POSTDOC = "POSTDOC"
    UNKNOWN = "UNKNOWN"


@dataclass
class AuthorClassification:
    """Result for a single author in a paper."""
    author_id: Optional[str]
    name: str
    position_index: int          # 0-based index in author list
    total_authors: int
    position_fraction: float     # position_index / (total_authors - 1)
    h_index: int
    paper_count: int
    citation_count: int
    role: AuthorRole
    confidence: float            # 0.0 – 1.0
    signals: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        d = asdict(self)
        d["role"] = self.role.value
        return d

    def __str__(self) -> str:
        return (
            f"{self.name:<30s} pos={self.position_index}/{self.total_authors - 1}"
            f"  h={self.h_index:<4d}  papers={self.paper_count:<4d}"
            f"  → {self.role.value:<12s} (conf={self.confidence:.2f})"
        )


@dataclass
class PaperClassificationResult:
    """Full classification result for one paper."""
    paper_id: str
    title: str
    year: Optional[int]
    venue: Optional[str]
    authors: List[AuthorClassification]
    classified_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict:
        return {
            "paper_id": self.paper_id,
            "title": self.title,
            "year": self.year,
            "venue": self.venue,
            "classified_at": self.classified_at,
            "authors": [a.to_dict() for a in self.authors],
        }

    def advisors(self) -> List[AuthorClassification]:
        return [a for a in self.authors if a.role == AuthorRole.ADVISOR]

    def students(self) -> List[AuthorClassification]:
        return [a for a in self.authors if a.role == AuthorRole.PHD_STUDENT]

    def postdocs(self) -> List[AuthorClassification]:
        return [a for a in self.authors if a.role == AuthorRole.POSTDOC]


# ---------------------------------------------------------------------------
# Cache helpers (shared with semantic_scholar.py conventions)
# ---------------------------------------------------------------------------

class _S2Cache:
    """
    Lightweight file-based cache for Semantic Scholar API responses.

    Each entry is stored as JSON with a 'cached_at' timestamp. Entries older
    than S2_CACHE_TTL_DAYS days are treated as expired and re-fetched.
    """

    def __init__(self, cache_dir: Path = S2_CACHE_DIR):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)
        return self.cache_dir / f"{safe}.json"

    def get(self, key: str) -> Optional[Dict]:
        p = self._path(key)
        if not p.exists():
            return None
        try:
            with p.open() as f:
                blob = json.load(f)
            cached_at = datetime.fromisoformat(blob.get("cached_at", "2000-01-01"))
            if datetime.now() - cached_at > timedelta(days=S2_CACHE_TTL_DAYS):
                log.debug("Cache expired for key=%s", key)
                return None
            return blob.get("data")
        except (json.JSONDecodeError, KeyError, ValueError):
            return None

    def set(self, key: str, data: Any) -> None:
        p = self._path(key)
        with p.open("w") as f:
            json.dump({"cached_at": datetime.now().isoformat(), "data": data}, f, indent=2)


# ---------------------------------------------------------------------------
# Semantic Scholar thin client (raw requests, not the semanticscholar package,
# so we can control field selection precisely)
# ---------------------------------------------------------------------------

class S2Client:
    """
    Minimal Semantic Scholar REST client with exponential backoff and caching.

    The semanticscholar package is also available in the venv but doesn't
    expose fine-grained field selection for batch author lookups. Using raw
    requests keeps the implementation transparent.
    """

    def __init__(self):
        self._cache = _S2Cache()
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "research-mcp-classifier/1.0"})
        self._last_request_ts: float = 0.0

    def _throttle(self):
        """Ensure at least S2_RATE_LIMIT_SLEEP seconds between requests."""
        elapsed = time.time() - self._last_request_ts
        if elapsed < S2_RATE_LIMIT_SLEEP:
            sleep_for = S2_RATE_LIMIT_SLEEP - elapsed
            log.debug("Throttling %.2f s", sleep_for)
            time.sleep(sleep_for)
        self._last_request_ts = time.time()

    @backoff.on_exception(
        backoff.expo,
        (requests.exceptions.RequestException,),
        max_tries=6,
        max_time=120,
        on_backoff=lambda details: log.warning(
            "S2 API backoff #%d, waiting %.1f s (reason: %s)",
            details["tries"], details["wait"], details.get("exception", "?"),
        ),
    )
    def _get(self, url: str, params: Optional[Dict] = None) -> Dict:
        self._throttle()
        resp = self._session.get(url, params=params, timeout=30)
        if resp.status_code == 429:
            log.warning("S2 rate limit hit (429). Sleeping 60 s.")
            time.sleep(60)
            resp.raise_for_status()
        resp.raise_for_status()
        return resp.json()

    def get_paper(self, paper_id: str) -> Optional[Dict]:
        """
        Fetch paper metadata including full author list with h-indices.

        Fields requested: paperId, title, year, venue, authors (with hIndex,
        paperCount, citationCount).
        """
        cache_key = f"paper_full_{paper_id}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            log.info("Cache hit: paper %s", paper_id)
            return cached

        log.info("Fetching paper %s from S2 ...", paper_id)
        url = f"{S2_BASE_URL}/paper/{paper_id}"
        params = {
            "fields": (
                "paperId,title,year,venue,"
                "authors.authorId,authors.name,"
                "authors.hIndex,authors.paperCount,authors.citationCount"
            )
        }
        try:
            data = self._get(url, params)
            self._cache.set(cache_key, data)
            return data
        except Exception as exc:
            log.error("Failed to fetch paper %s: %s", paper_id, exc)
            return None

    def get_author(self, author_id: str) -> Optional[Dict]:
        """
        Fetch author profile with hIndex, paperCount, citationCount.
        """
        cache_key = f"author_profile_{author_id}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            log.info("Cache hit: author %s", author_id)
            return cached

        log.info("Fetching author %s from S2 ...", author_id)
        url = f"{S2_BASE_URL}/author/{author_id}"
        params = {"fields": "authorId,name,hIndex,paperCount,citationCount,affiliations"}
        try:
            data = self._get(url, params)
            self._cache.set(cache_key, data)
            return data
        except Exception as exc:
            log.error("Failed to fetch author %s: %s", author_id, exc)
            return None

    def search_paper(self, query: str, limit: int = 5) -> List[Dict]:
        """Search for papers by title/keyword."""
        cache_key = f"paper_search_{query}_{limit}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        log.info("Searching papers: '%s'", query)
        url = f"{S2_BASE_URL}/paper/search"
        params = {
            "query": query,
            "limit": limit,
            "fields": "paperId,title,year,venue,authors",
        }
        try:
            data = self._get(url, params)
            results = data.get("data", [])
            self._cache.set(cache_key, results)
            return results
        except Exception as exc:
            log.error("Paper search failed: %s", exc)
            return []


# ---------------------------------------------------------------------------
# Core classifier
# ---------------------------------------------------------------------------

class AuthorRoleClassifier:
    """
    Classifies authors of a paper as ADVISOR, PHD_STUDENT, or POSTDOC.

    Algorithm
    ---------
    For each author we compute three component scores in [0, 1]:

    1. **Positional score**: Maps the author's list position to a role signal.
       - position_fraction near 0 (first author) → student signal high.
       - position_fraction near 1 (last author)  → advisor signal high.

    2. **H-index ratio**: author.h_index / median_h_index_of_paper_authors.
       - Very low ratio (< STUDENT_H_RATIO) → student signal.
       - Very high ratio (> ADVISOR_H_RATIO) → advisor signal.

    3. **Paper count signal**: Few papers (< STUDENT_MAX_PAPERS) → student.

    We then combine these into a final role decision with a weighted vote:
        - Position weight: 0.50 (strongest single signal in CS)
        - H-index ratio:   0.35
        - Paper count:     0.15

    Confidence reflects how consistently the signals agree.
    """

    WEIGHTS = {"position": 0.50, "h_ratio": 0.35, "paper_count": 0.15}

    def __init__(self):
        self.s2 = S2Client()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def classify_paper_authors(
        self, paper_id: str
    ) -> Optional[PaperClassificationResult]:
        """
        Fetch a paper from Semantic Scholar and classify all its authors.

        Args:
            paper_id: Semantic Scholar paper ID (40-char hex string).

        Returns:
            PaperClassificationResult, or None if the paper cannot be fetched.
        """
        log.info("Classifying authors for paper: %s", paper_id)
        paper_data = self.s2.get_paper(paper_id)
        if paper_data is None:
            log.error("Could not fetch paper %s", paper_id)
            return None

        raw_authors = paper_data.get("authors", [])
        if not raw_authors:
            log.warning("Paper %s has no author data", paper_id)
            return None

        # Enrich authors with full profile data (hIndex may already be present
        # in the paper endpoint, but paper_count and citationCount might not be)
        enriched = self._enrich_authors(raw_authors)

        # Compute median h-index across all authors in this paper
        h_values = [a["h_index"] for a in enriched if a["h_index"] > 0]
        median_h = _median(h_values) if h_values else 1.0

        # Classify each author
        n = len(enriched)
        classifications: List[AuthorClassification] = []
        for i, author in enumerate(enriched):
            pos_frac = i / (n - 1) if n > 1 else 0.5
            classification = self._classify_single_author(
                author=author,
                position_index=i,
                total_authors=n,
                position_fraction=pos_frac,
                median_h=median_h,
            )
            classifications.append(classification)

        result = PaperClassificationResult(
            paper_id=paper_data.get("paperId", paper_id),
            title=paper_data.get("title", "Unknown"),
            year=paper_data.get("year"),
            venue=paper_data.get("venue"),
            authors=classifications,
        )
        log.info(
            "Classified %d authors for '%s'", len(classifications), result.title[:60]
        )
        return result

    def classify_author_list(
        self,
        authors: List[Dict],
        fetch_h_indices: bool = True,
    ) -> List[AuthorClassification]:
        """
        Classify a list of author dicts (each with at minimum 'name' and
        optionally 'authorId', 'hIndex', 'paperCount', 'citationCount').

        Args:
            authors: Raw author list (as returned from S2 or manual input).
            fetch_h_indices: If True, attempt to enrich with S2 API data.

        Returns:
            List of AuthorClassification objects.
        """
        if fetch_h_indices:
            enriched = self._enrich_authors(authors)
        else:
            enriched = [self._normalize_author(a) for a in authors]

        h_values = [a["h_index"] for a in enriched if a["h_index"] > 0]
        median_h = _median(h_values) if h_values else 1.0

        n = len(enriched)
        results = []
        for i, author in enumerate(enriched):
            pos_frac = i / (n - 1) if n > 1 else 0.5
            results.append(
                self._classify_single_author(
                    author=author,
                    position_index=i,
                    total_authors=n,
                    position_fraction=pos_frac,
                    median_h=median_h,
                )
            )
        return results

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _enrich_authors(self, raw_authors: List[Dict]) -> List[Dict]:
        """
        Given a raw author list (from a paper's author field), fetch full
        profiles for any author missing hIndex / paperCount data.
        """
        enriched = []
        for author in raw_authors:
            norm = self._normalize_author(author)

            # If h_index is still unknown and we have an ID, fetch the profile
            if norm["h_index"] == 0 and norm["author_id"]:
                profile = self.s2.get_author(norm["author_id"])
                if profile:
                    norm["h_index"] = profile.get("hIndex") or 0
                    norm["paper_count"] = profile.get("paperCount") or 0
                    norm["citation_count"] = profile.get("citationCount") or 0

            enriched.append(norm)
        return enriched

    @staticmethod
    def _normalize_author(author: Dict) -> Dict:
        """Normalise a raw author dict into a consistent internal structure."""
        return {
            "author_id": author.get("authorId"),
            "name": author.get("name", "Unknown"),
            "h_index": int(author.get("hIndex") or author.get("h_index") or 0),
            "paper_count": int(
                author.get("paperCount") or author.get("paper_count") or 0
            ),
            "citation_count": int(
                author.get("citationCount") or author.get("citation_count") or 0
            ),
        }

    def _classify_single_author(
        self,
        author: Dict,
        position_index: int,
        total_authors: int,
        position_fraction: float,
        median_h: float,
    ) -> AuthorClassification:
        """
        Apply the weighted scoring model and return an AuthorClassification.

        Scores for each role are computed independently; the role with the
        highest aggregate score wins. Confidence = winner_score - runner_up_score.
        """
        h = author["h_index"]
        papers = author["paper_count"]
        h_ratio = h / median_h if median_h > 0 else 0.0

        # ---- Positional scores ----
        # ADVISOR signal peaks at position_fraction = 1.0 (last author)
        pos_advisor = _sigmoid(position_fraction, center=ADVISOR_POSITION_THRESHOLD, steepness=10)
        # PHD_STUDENT signal peaks at position_fraction = 0.0 (first author)
        pos_student = _sigmoid(1 - position_fraction, center=ADVISOR_POSITION_THRESHOLD, steepness=10)
        # POSTDOC signal peaks in the middle
        pos_postdoc = 1.0 - abs(position_fraction - 0.5) * 2

        # ---- H-index ratio scores ----
        # Advisor: high ratio
        h_advisor = _sigmoid(h_ratio, center=ADVISOR_H_RATIO, steepness=3)
        # Student: low ratio
        h_student = _sigmoid(1 / (h_ratio + 0.1), center=1 / (STUDENT_H_RATIO + 0.1), steepness=3)
        # Postdoc: intermediate
        h_postdoc = math.exp(-((h_ratio - 1.0) ** 2) / 0.5)

        # ---- Paper count scores ----
        pc_student = _sigmoid(1 / (papers + 1), center=1 / (STUDENT_MAX_PAPERS + 1), steepness=5)
        pc_advisor = 1 - pc_student
        pc_postdoc = math.exp(-((papers - 30) ** 2) / (2 * 400))  # Gaussian around 30

        # ---- Weighted aggregation ----
        w = self.WEIGHTS
        score_advisor = (
            w["position"] * pos_advisor
            + w["h_ratio"] * h_advisor
            + w["paper_count"] * pc_advisor
        )
        score_student = (
            w["position"] * pos_student
            + w["h_ratio"] * h_student
            + w["paper_count"] * pc_student
        )
        score_postdoc = (
            w["position"] * pos_postdoc
            + w["h_ratio"] * h_postdoc
            + w["paper_count"] * pc_postdoc
        )

        scores = {
            AuthorRole.ADVISOR: score_advisor,
            AuthorRole.PHD_STUDENT: score_student,
            AuthorRole.POSTDOC: score_postdoc,
        }
        sorted_roles = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        winner_role, winner_score = sorted_roles[0]
        _, runner_up_score = sorted_roles[1]

        confidence = min(1.0, winner_score - runner_up_score + 0.5)

        signals = {
            "position_fraction": round(position_fraction, 3),
            "h_ratio": round(h_ratio, 3),
            "median_h_paper": round(median_h, 1),
            "pos_scores": {
                "advisor": round(pos_advisor, 3),
                "student": round(pos_student, 3),
                "postdoc": round(pos_postdoc, 3),
            },
            "h_scores": {
                "advisor": round(h_advisor, 3),
                "student": round(h_student, 3),
                "postdoc": round(h_postdoc, 3),
            },
            "pc_scores": {
                "advisor": round(pc_advisor, 3),
                "student": round(pc_student, 3),
                "postdoc": round(pc_postdoc, 3),
            },
            "final_scores": {r.value: round(s, 3) for r, s in scores.items()},
        }

        return AuthorClassification(
            author_id=author["author_id"],
            name=author["name"],
            position_index=position_index,
            total_authors=total_authors,
            position_fraction=round(position_fraction, 3),
            h_index=h,
            paper_count=papers,
            citation_count=author["citation_count"],
            role=winner_role,
            confidence=round(confidence, 3),
            signals=signals,
        )


# ---------------------------------------------------------------------------
# Math utilities
# ---------------------------------------------------------------------------

def _sigmoid(x: float, center: float = 0.5, steepness: float = 10) -> float:
    """Smooth step function centred at `center`. Returns value in (0, 1)."""
    try:
        return 1.0 / (1.0 + math.exp(-steepness * (x - center)))
    except OverflowError:
        return 0.0 if x < center else 1.0


def _median(values: List[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    mid = n // 2
    return (s[mid - 1] + s[mid]) / 2.0 if n % 2 == 0 else float(s[mid])


# ---------------------------------------------------------------------------
# CLI / main
# ---------------------------------------------------------------------------

def main():
    """
    Standalone demo: classify authors of a well-known CS education paper.

    Uses the Semantic Scholar paper ID for "Sparks of AGI" (a famous LLM paper)
    as a demo target with multiple authors of varying seniority.

    Replace DEMO_PAPER_ID with any Semantic Scholar paper ID.
    """
    # "Do Replication Studies Have Value?" - a CS Education paper with clear hierarchy
    DEMO_PAPER_ID = "649def34f8be52c8b66281af98ae884c1ab278b"

    print("=" * 70)
    print("PAPER AUTHOR ROLE CLASSIFIER - Demo")
    print("=" * 70)

    classifier = AuthorRoleClassifier()
    result = classifier.classify_paper_authors(paper_id=DEMO_PAPER_ID)

    if result is None:
        print(f"Could not classify paper {DEMO_PAPER_ID}")
        print("Trying a direct author list example instead...")

        # Fallback: manual example list
        demo_authors = [
            {"name": "Alice Chen", "authorId": None, "hIndex": 2, "paperCount": 5},
            {"name": "Bob Martinez", "authorId": None, "hIndex": 8, "paperCount": 40},
            {"name": "Prof. Carol Davis", "authorId": None, "hIndex": 35, "paperCount": 180},
        ]
        classifications = classifier.classify_author_list(demo_authors, fetch_h_indices=False)
        print("\nManual example classifications:")
        for c in classifications:
            print(f"  {c}")
        return

    print(f"\nPaper: {result.title}")
    print(f"Venue: {result.venue}  |  Year: {result.year}")
    print(f"\n{'Author':<30s} {'Pos':>4s} {'h':>4s} {'Papers':>6s} {'Role':<14s} {'Conf':>5s}")
    print("-" * 70)
    for a in result.authors:
        print(
            f"  {a.name:<28s} {a.position_index:>4d} {a.h_index:>4d} "
            f"{a.paper_count:>6d} {a.role.value:<14s} {a.confidence:>5.2f}"
        )

    print("\nSummary:")
    print(f"  Advisors ({len(result.advisors())}):    " + ", ".join(a.name for a in result.advisors()))
    print(f"  PhD Students ({len(result.students())}): " + ", ".join(a.name for a in result.students()))
    print(f"  Postdocs ({len(result.postdocs())}):    " + ", ".join(a.name for a in result.postdocs()))

    # Save result
    out_path = Path(__file__).parent / "s2_cache" / f"classification_{DEMO_PAPER_ID[:12]}.json"
    with out_path.open("w") as f:
        json.dump(result.to_dict(), f, indent=2)
    print(f"\nResult saved to: {out_path}")


if __name__ == "__main__":
    main()
