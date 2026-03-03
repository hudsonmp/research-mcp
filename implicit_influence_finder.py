#!/usr/bin/env python3
"""
implicit_influence_finder.py
============================
Discovers papers that likely influenced the user's research notes even when those
papers are not directly cited or downloaded.

Algorithm Design
----------------
A researcher's writing style, terminology choices, and conceptual framing are
shaped by papers they have read - even papers they never formally cite. This tool
surfaces those "implicit influences" via a two-stage semantic cascade:

Stage 1 - Note Embedding
    The content of the user's Google Docs notes (already indexed in ChromaDB) is
    embedded with the same sentence-transformer model used for the paper corpus.
    This gives us a semantic fingerprint of the user's thinking.

Stage 2 - Semantic Scholar Venue Search
    We search Semantic Scholar for recent papers from target venues (SIGCSE, ICER,
    L@S, CHI, CSCW, NeurIPS Education, ICSE, etc.) and embed their abstracts.

Stage 3 - Cosine Similarity Ranking
    We compute cosine similarity between each note chunk and each candidate paper
    abstract. Papers are ranked by their maximum similarity to any note chunk.

Stage 4 - Local Corpus Cross-reference
    We also query our local ChromaDB (chroma_db_old with 2225 chunks) to find which
    downloaded papers are most similar to each note. This anchors the results.

The output is a ranked list of papers likely to have shaped the notes, with the
matching note excerpt shown alongside each paper for human review.

Key venues targeted (CS Education, HCI, AI+Education):
    - SIGCSE (ACM Technical Symposium on CS Education)
    - ICER (International Computing Education Research)
    - L@S (Learning at Scale)
    - CHI (ACM Conference on Human Factors in Computing Systems)
    - CSCW (Computer-Supported Cooperative Work)
    - EDM (Educational Data Mining)
    - ICSE (International Conference on Software Engineering)
    - NeurIPS Education Workshop
    - AIED (Artificial Intelligence in Education)

Usage
-----
    finder = ImplicitInfluenceFinder()
    results = finder.find_influences(top_k_per_note=20, top_k_venues=10)
    for r in results:
        print(r)

    python implicit_influence_finder.py
"""

import json
import logging
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from datetime import datetime, timedelta

import backoff
import requests
import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("implicit_influence_finder")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).parent

PAPERS_CHROMA_PATH = REPO_ROOT / "chroma_db_old"   # 2225 chunks, has content
NOTES_CHROMA_PATH  = REPO_ROOT / "chroma_db_notes" # 5 chunks from Google Docs
NOTES_JSON_PATH    = REPO_ROOT / "google_docs_notes.json"
S2_CACHE_DIR       = REPO_ROOT / "s2_cache"
S2_CACHE_TTL_DAYS  = 30

EMBEDDING_MODEL = "all-MiniLM-L6-v2"

S2_BASE_URL = "https://api.semanticscholar.org/graph/v1"
S2_RATE_LIMIT_SLEEP = 1.5  # seconds between requests

# Target venues - search terms are tuned to S2's venue field
TARGET_VENUES: List[Dict[str, Any]] = [
    {"name": "SIGCSE",           "query": "computer science education",         "venue_filter": "SIGCSE"},
    {"name": "ICER",             "query": "computing education research",        "venue_filter": "ICER"},
    {"name": "L@S",              "query": "learning at scale education AI",      "venue_filter": "L@S"},
    {"name": "CHI",              "query": "human computer interaction education","venue_filter": "CHI"},
    {"name": "CSCW",             "query": "collaborative learning software",     "venue_filter": "CSCW"},
    {"name": "AIED",             "query": "artificial intelligence education",   "venue_filter": "AIED"},
    {"name": "EDM",              "query": "educational data mining learning",    "venue_filter": "EDM"},
    {"name": "ICSE",             "query": "software engineering education LLM",  "venue_filter": "ICSE"},
    {"name": "NeurIPS Education","query": "LLM tutoring educational scaffolding","venue_filter": None},
    {"name": "RE",               "query": "requirements engineering education LLM","venue_filter": "RE"},
]

# Keyword queries derived from known note content themes
NOTE_THEMES = [
    "LLM requirement engineering education scaffolding",
    "automated feedback requirement specification",
    "learning analytics software engineering courses",
    "AI tutoring systems programming education",
    "developer tools productivity AI",
    "HCI software engineering education",
    "large language models educational technology",
    "novice programmers requirement elicitation",
    "intelligent tutoring system feedback",
    "code generation student learning outcomes",
]


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

class _S2Cache:
    def __init__(self, cache_dir: Path = S2_CACHE_DIR):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)
        return self.cache_dir / f"iif_{safe}.json"

    def get(self, key: str) -> Optional[Any]:
        p = self._path(key)
        if not p.exists():
            return None
        try:
            with p.open() as f:
                blob = json.load(f)
            cached_at = datetime.fromisoformat(blob.get("cached_at", "2000-01-01"))
            if datetime.now() - cached_at > timedelta(days=S2_CACHE_TTL_DAYS):
                return None
            return blob.get("data")
        except Exception:
            return None

    def set(self, key: str, data: Any) -> None:
        p = self._path(key)
        with p.open("w") as f:
            json.dump({"cached_at": datetime.now().isoformat(), "data": data}, f, indent=2)


# ---------------------------------------------------------------------------
# Result data model
# ---------------------------------------------------------------------------

@dataclass
class ImplicitInfluence:
    """A paper that likely influenced the notes, with evidence."""
    paper_id: str
    title: str
    year: Optional[int]
    venue: Optional[str]
    authors: List[str]
    abstract: Optional[str]
    semantic_similarity: float          # cosine sim to best matching note chunk
    matching_note_title: str            # which note it matched
    matching_note_excerpt: str          # the note text that triggered the match
    discovery_method: str               # "venue_search", "theme_search", "local_corpus"
    citation_count: int = 0
    s2_url: str = ""

    def to_dict(self) -> Dict:
        return asdict(self)

    def __str__(self) -> str:
        return (
            f"[{self.semantic_similarity:.3f}] {self.title[:60]} "
            f"({self.year}, {self.venue}) — {', '.join(self.authors[:2])}"
        )


# ---------------------------------------------------------------------------
# Semantic Scholar thin client
# ---------------------------------------------------------------------------

class _S2Client:
    def __init__(self):
        self._cache = _S2Cache()
        self._session = requests.Session()
        self._session.headers["User-Agent"] = "research-mcp-influence/1.0"
        self._last_ts: float = 0.0

    def _throttle(self):
        elapsed = time.time() - self._last_ts
        if elapsed < S2_RATE_LIMIT_SLEEP:
            time.sleep(S2_RATE_LIMIT_SLEEP - elapsed)
        self._last_ts = time.time()

    @backoff.on_exception(
        backoff.expo,
        (requests.exceptions.RequestException,),
        max_tries=6,
        max_time=120,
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

    def search_papers(
        self,
        query: str,
        limit: int = 50,
        fields_of_study: Optional[List[str]] = None,
        year_start: int = 2018,
    ) -> List[Dict]:
        """Search S2 for papers matching a query string."""
        cache_key = f"search_{query}_{limit}_{year_start}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            log.debug("Cache hit: search '%s'", query)
            return cached

        log.info("S2 search: '%s' (limit=%d)", query, limit)
        params: Dict[str, Any] = {
            "query": query,
            "limit": limit,
            "fields": "paperId,title,abstract,year,venue,authors,citationCount",
            "publicationDateOrYear": f"{year_start}-",
        }
        if fields_of_study:
            params["fieldsOfStudy"] = ",".join(fields_of_study)

        try:
            data = self._get(f"{S2_BASE_URL}/paper/search", params)
            results = data.get("data", [])
            log.info("  Found %d papers", len(results))
            self._cache.set(cache_key, results)
            return results
        except Exception as exc:
            log.error("Search failed for '%s': %s", query, exc)
            return []


# ---------------------------------------------------------------------------
# Main finder class
# ---------------------------------------------------------------------------

class ImplicitInfluenceFinder:
    """
    Discovers papers implicitly influencing the user's Google Docs notes.

    Works in three complementary discovery passes:
        1. Venue-targeted search   – papers from SIGCSE, ICER, CHI, etc.
        2. Theme-based search      – keyword queries derived from note content.
        3. Local corpus similarity – use existing ChromaDB to surface papers
                                     already downloaded that strongly match notes.
    All three passes are scored by semantic similarity to note embeddings.
    """

    def __init__(
        self,
        embedding_model: str = EMBEDDING_MODEL,
        papers_chroma: str = str(PAPERS_CHROMA_PATH),
        notes_chroma: str = str(NOTES_CHROMA_PATH),
        notes_json: str = str(NOTES_JSON_PATH),
    ):
        log.info("Initialising ImplicitInfluenceFinder ...")

        # Embedding model
        log.info("Loading sentence-transformer: %s", embedding_model)
        self.model = SentenceTransformer(embedding_model)

        # S2 client
        self.s2 = _S2Client()

        # ChromaDB - papers
        log.info("Connecting to papers ChromaDB: %s", papers_chroma)
        try:
            self._papers_client = chromadb.PersistentClient(
                path=papers_chroma,
                settings=Settings(anonymized_telemetry=False),
            )
            self._papers_col = self._papers_client.get_collection("research_papers")
            log.info("  Papers collection: %d chunks", self._papers_col.count())
        except Exception as exc:
            log.warning("Could not load papers ChromaDB: %s", exc)
            self._papers_col = None

        # ChromaDB - notes
        log.info("Connecting to notes ChromaDB: %s", notes_chroma)
        try:
            self._notes_client = chromadb.PersistentClient(
                path=notes_chroma,
                settings=Settings(anonymized_telemetry=False),
            )
            self._notes_col = self._notes_client.get_collection("research_notes")
            log.info("  Notes collection: %d chunks", self._notes_col.count())
        except Exception as exc:
            log.warning("Could not load notes ChromaDB: %s", exc)
            self._notes_col = None

        # Load raw notes JSON as fallback text source
        self._notes_json_path = Path(notes_json)
        self._raw_notes = self._load_raw_notes()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def find_influences(
        self,
        top_k_per_note: int = 20,
        top_k_venues: int = 50,
        deduplicate: bool = True,
        min_similarity: float = 0.25,
    ) -> List[ImplicitInfluence]:
        """
        Run all three discovery passes and return a ranked list of influences.

        Args:
            top_k_per_note:  Max candidate papers returned per note chunk in semantic search.
            top_k_venues:    Max papers fetched per venue query.
            deduplicate:     Remove duplicate paper IDs, keeping highest score.
            min_similarity:  Minimum cosine similarity to include in results.

        Returns:
            List of ImplicitInfluence sorted by semantic_similarity descending.
        """
        log.info("Starting implicit influence discovery ...")

        # Step 1: Get note embeddings + raw text
        note_chunks = self._get_note_chunks()
        if not note_chunks:
            log.error("No note chunks available. Aborting.")
            return []
        log.info("Loaded %d note chunks for similarity computation.", len(note_chunks))

        # Embed all note chunks once
        note_texts = [c["text"] for c in note_chunks]
        log.info("Embedding %d note chunks ...", len(note_texts))
        note_embeddings = self.model.encode(note_texts, show_progress_bar=True, normalize_embeddings=True)

        all_candidates: List[Dict] = []

        # ---- Pass 1: Venue-targeted search ----
        log.info("=== Pass 1: Venue-targeted S2 search ===")
        for venue_cfg in TARGET_VENUES:
            papers = self.s2.search_papers(
                query=venue_cfg["query"],
                limit=top_k_venues,
                fields_of_study=["Computer Science", "Education"],
            )
            for p in papers:
                p["_discovery"] = "venue_search"
                p["_venue_name"] = venue_cfg["name"]
            all_candidates.extend(papers)
            log.info("  %s: %d papers retrieved", venue_cfg["name"], len(papers))

        # ---- Pass 2: Theme-based search ----
        log.info("=== Pass 2: Theme-based S2 search ===")
        for theme in NOTE_THEMES:
            papers = self.s2.search_papers(query=theme, limit=30)
            for p in papers:
                p["_discovery"] = "theme_search"
                p["_theme"] = theme
            all_candidates.extend(papers)

        # ---- Pass 3: Local corpus similarity ----
        log.info("=== Pass 3: Local corpus cross-reference ===")
        local_results = self._local_corpus_candidates(note_texts, top_k_per_note)
        all_candidates.extend(local_results)

        log.info("Total raw candidates: %d", len(all_candidates))

        # ---- Score candidates by semantic similarity ----
        log.info("Scoring candidates by semantic similarity to notes ...")
        scored: List[ImplicitInfluence] = []
        seen_ids = set()

        for paper in all_candidates:
            pid = paper.get("paperId") or paper.get("paper_id")
            if not pid:
                continue

            abstract = paper.get("abstract") or ""
            title    = paper.get("title", "")
            text_to_embed = (title + " " + abstract).strip()
            if not text_to_embed:
                continue

            # Embed the paper text
            paper_emb = self.model.encode(text_to_embed, normalize_embeddings=True)

            # Find best-matching note chunk
            best_sim = -1.0
            best_note_idx = 0
            for i, ne in enumerate(note_embeddings):
                sim = float(ne @ paper_emb)  # dot product of normalised vecs = cosine
                if sim > best_sim:
                    best_sim = sim
                    best_note_idx = i

            if best_sim < min_similarity:
                continue

            # Deduplicate (keep highest score)
            if deduplicate and pid in seen_ids:
                for existing in scored:
                    if existing.paper_id == pid and existing.semantic_similarity < best_sim:
                        existing.semantic_similarity = best_sim
                continue
            seen_ids.add(pid)

            note_chunk = note_chunks[best_note_idx]
            excerpt = note_chunk["text"][:200].replace("\n", " ")

            raw_authors = paper.get("authors", [])
            author_names = [
                a.get("name", "Unknown") if isinstance(a, dict) else str(a)
                for a in raw_authors
            ]

            influence = ImplicitInfluence(
                paper_id=pid,
                title=title,
                year=paper.get("year"),
                venue=paper.get("venue") or paper.get("_venue_name") or "",
                authors=author_names,
                abstract=abstract[:500] if abstract else None,
                semantic_similarity=round(best_sim, 4),
                matching_note_title=note_chunk.get("note_title", "Unknown Note"),
                matching_note_excerpt=excerpt,
                discovery_method=paper.get("_discovery", "unknown"),
                citation_count=paper.get("citationCount", 0) or 0,
                s2_url=f"https://www.semanticscholar.org/paper/{pid}",
            )
            scored.append(influence)

        # Sort by similarity descending
        scored.sort(key=lambda x: x.semantic_similarity, reverse=True)

        log.info(
            "Discovery complete. %d papers above min_similarity=%.2f",
            len(scored), min_similarity
        )
        return scored

    def save_results(self, results: List[ImplicitInfluence], output_path: Optional[Path] = None):
        """Persist results to JSON."""
        if output_path is None:
            output_path = REPO_ROOT / "s2_cache" / "implicit_influences.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w") as f:
            json.dump(
                {
                    "generated_at": datetime.now().isoformat(),
                    "total": len(results),
                    "results": [r.to_dict() for r in results],
                },
                f,
                indent=2,
            )
        log.info("Results saved to %s", output_path)
        return output_path

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_note_chunks(self) -> List[Dict]:
        """
        Retrieve note text chunks from ChromaDB notes collection, falling back
        to the raw JSON notes file if ChromaDB is unavailable.

        Returns a list of dicts with keys: 'text', 'note_title'.
        """
        chunks = []

        # Primary: ChromaDB notes
        if self._notes_col is not None:
            try:
                n = self._notes_col.count()
                if n > 0:
                    result = self._notes_col.get(limit=n, include=["documents", "metadatas"])
                    for doc, meta in zip(result["documents"], result["metadatas"]):
                        if doc and doc.strip():
                            chunks.append({
                                "text": doc.strip(),
                                "note_title": meta.get("title", "Unknown Note"),
                            })
                    log.info("Loaded %d note chunks from ChromaDB.", len(chunks))
                    return chunks
            except Exception as exc:
                log.warning("ChromaDB notes read failed: %s", exc)

        # Fallback: raw JSON file
        log.info("Falling back to raw notes JSON: %s", self._notes_json_path)
        return self._chunks_from_raw_notes()

    def _load_raw_notes(self) -> List[Dict]:
        if not self._notes_json_path.exists():
            log.warning("Notes JSON not found: %s", self._notes_json_path)
            return []
        try:
            with self._notes_json_path.open() as f:
                data = json.load(f)
            return data.get("notes", [])
        except Exception as exc:
            log.warning("Could not load notes JSON: %s", exc)
            return []

    def _chunks_from_raw_notes(self) -> List[Dict]:
        """Split raw note content into 400-char chunks for embedding."""
        chunks = []
        for note in self._raw_notes:
            content = (note.get("content") or "").strip()
            title   = note.get("title", "Unknown Note")
            if not content:
                continue
            # Simple sliding-window chunking
            chunk_size = 400
            step = 300
            for start in range(0, len(content), step):
                chunk_text = content[start : start + chunk_size].strip()
                if len(chunk_text) < 50:
                    continue
                chunks.append({"text": chunk_text, "note_title": title})
        log.info("Generated %d chunks from raw notes JSON.", len(chunks))
        return chunks

    def _local_corpus_candidates(
        self, note_texts: List[str], top_k: int
    ) -> List[Dict]:
        """
        Use ChromaDB semantic search on the local papers corpus to find which
        downloaded papers most strongly match the note content.
        """
        if self._papers_col is None or self._papers_col.count() == 0:
            log.warning("Papers ChromaDB unavailable; skipping local corpus pass.")
            return []

        candidates = []
        seen_titles = set()

        for note_text in note_texts:
            # ChromaDB query with embedding
            query_emb = self.model.encode(note_text, normalize_embeddings=True).tolist()
            try:
                result = self._papers_col.query(
                    query_embeddings=[query_emb],
                    n_results=min(top_k, self._papers_col.count()),
                    include=["documents", "metadatas", "distances"],
                )
            except Exception as exc:
                log.warning("ChromaDB query failed: %s", exc)
                continue

            if not result["metadatas"]:
                continue

            for meta, dist in zip(result["metadatas"][0], result["distances"][0]):
                title = meta.get("title", "")
                if not title or title in seen_titles:
                    continue
                seen_titles.add(title)

                # ChromaDB returns L2 distance; convert to approximate cosine sim
                # For normalized embeddings: cosine_sim ≈ 1 - (dist / 2)
                approx_sim = max(0.0, 1.0 - dist / 2.0)

                # Build a synthetic paper dict compatible with the scoring loop
                candidates.append({
                    "paperId": None,  # no S2 ID for local papers
                    "paper_id": f"local_{meta.get('filename', '')}",
                    "title": title,
                    "abstract": meta.get("abstract", ""),
                    "year": meta.get("year"),
                    "venue": meta.get("venue", ""),
                    "authors": _parse_authors_from_metadata(meta.get("authors", "")),
                    "citationCount": 0,
                    "_discovery": "local_corpus",
                    "_local_sim": approx_sim,
                })

        log.info("Local corpus pass found %d unique paper chunks.", len(candidates))
        return candidates


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_authors_from_metadata(authors_str: str) -> List[Dict]:
    """
    The local ChromaDB stores authors as a stringified Python list.
    Try to parse it back; fall back to treating it as a single name string.
    """
    if not authors_str:
        return []
    try:
        import ast
        parsed = ast.literal_eval(authors_str)
        if isinstance(parsed, list):
            return [{"name": str(a)} for a in parsed]
    except Exception:
        pass
    return [{"name": authors_str[:100]}]


# ---------------------------------------------------------------------------
# CLI / main
# ---------------------------------------------------------------------------

def main():
    """
    Standalone demo: run implicit influence discovery on the existing notes and
    print the top 25 results.
    """
    print("=" * 70)
    print("IMPLICIT INFLUENCE FINDER - Demo")
    print("=" * 70)

    finder = ImplicitInfluenceFinder()
    results = finder.find_influences(
        top_k_per_note=20,
        top_k_venues=30,
        min_similarity=0.20,
    )

    if not results:
        print("No influences found.")
        return

    print(f"\nTop {min(25, len(results))} implicit influences:\n")
    for i, r in enumerate(results[:25], 1):
        print(f"{i:>3}. [{r.semantic_similarity:.3f}] {r.title[:65]}")
        print(f"       {r.year}  |  {r.venue[:30]}  |  {', '.join(r.authors[:2])}")
        print(f"       Note: '{r.matching_note_excerpt[:80]}...'")
        print(f"       via: {r.discovery_method}  |  {r.s2_url}")
        print()

    out = finder.save_results(results)
    print(f"Full results saved to: {out}")


if __name__ == "__main__":
    main()
