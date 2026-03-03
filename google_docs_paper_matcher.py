#!/usr/bin/env python3
"""
google_docs_paper_matcher.py
============================
Creates a mapping from Google Docs note sections → relevant papers → likely authors.

Algorithm Design
----------------
This module bridges the user's written research thinking (in Google Docs) with the
broader academic literature. It answers the question:

    "For each paragraph or theme in my notes, which papers are most relevant
     and who wrote them?"

This is useful for:
    - Identifying potential collaborators for each specific research idea.
    - Surfacing missing citations before writing.
    - Finding PhD students working on each sub-theme of the notes.

The pipeline has four stages:

Stage 1 – Note Segmentation
    The raw Google Docs content (from google_docs_notes.json or ChromaDB) is
    split into semantically meaningful sections. We use a sliding window with
    a topic-boundary heuristic: sections are divided at blank lines, numbered
    items, or headers (lines starting with digits or uppercase). Each section
    becomes a "note chunk" for downstream processing.

Stage 2 – ChromaDB Local Match
    For each note chunk, we query the local papers ChromaDB (2225 chunks from
    94 PDFs) to find which downloaded papers are thematically closest. This
    gives immediate, offline matches without any API call.

Stage 3 – Semantic Scholar Expansion
    For each note chunk, we also construct a targeted keyword query from the
    chunk text using simple TF-IDF-style term extraction (no external library
    needed) and search Semantic Scholar. Results are embedded and ranked by
    cosine similarity to the note chunk embedding.

Stage 4 – Author Extraction and Deduplication
    All matched papers have their author lists extracted. Authors are associated
    with the note section(s) that triggered their paper's inclusion. This
    produces the final mapping:
        note_section → [{paper, relevance_score, authors}]

The output JSON has two views:
    1. by_section  – note sections as top-level keys
    2. by_author   – author names as top-level keys, with which notes/papers
                     connect them back to the research

Usage
-----
    matcher = GoogleDocsPaperMatcher()
    mapping = matcher.build_mapping(top_k_local=10, top_k_s2=15)
    matcher.save(mapping, output_path=Path("./s2_cache/gdocs_mapping.json"))

    python google_docs_paper_matcher.py
"""

import json
import logging
import math
import re
import string
import time
from collections import defaultdict, Counter
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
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
log = logging.getLogger("google_docs_paper_matcher")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
REPO_ROOT         = Path(__file__).parent
PAPERS_CHROMA     = REPO_ROOT / "chroma_db_old"
NOTES_CHROMA      = REPO_ROOT / "chroma_db_notes"
NOTES_JSON        = REPO_ROOT / "google_docs_notes.json"
S2_CACHE_DIR      = REPO_ROOT / "s2_cache"
S2_CACHE_TTL      = 30   # days
S2_BASE_URL       = "https://api.semanticscholar.org/graph/v1"
S2_RATE_SLEEP     = 1.5  # seconds

EMBEDDING_MODEL   = "all-MiniLM-L6-v2"

# Chunking parameters
CHUNK_MIN_LEN     = 60   # chars: ignore very short snippets
CHUNK_MAX_LEN     = 500  # chars: max chunk size before splitting

# TF-IDF keyword extraction
TOP_KEYWORDS      = 8    # keywords per note chunk to use in S2 query

# English stopwords (sufficient for keyword extraction without NLTK)
STOPWORDS: Set[str] = {
    "a","an","the","and","or","but","in","on","at","to","for","of","with",
    "by","from","as","is","was","are","were","be","been","being","have",
    "has","had","do","does","did","will","would","could","should","may",
    "might","must","shall","this","that","these","those","it","its","we",
    "i","you","he","she","they","them","their","our","my","your","his","her",
    "not","no","if","then","than","so","also","which","who","what","when",
    "where","how","all","any","each","both","more","most","other","some",
    "such","into","through","during","before","after","above","below",
    "between","out","up","about","against","between","into","during","while",
}


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclass
class AuthorRef:
    """An author associated with a matched paper."""
    author_id: Optional[str]
    name: str
    h_index: int
    paper_count: int
    s2_url: str

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class PaperMatch:
    """A paper matched to a note section."""
    paper_id: str
    title: str
    year: Optional[int]
    venue: Optional[str]
    abstract_snippet: str
    similarity_score: float
    source: str                         # "local_corpus" or "s2_search"
    authors: List[AuthorRef]
    s2_url: str

    def to_dict(self) -> Dict:
        d = asdict(self)
        d["authors"] = [a.to_dict() for a in self.authors]
        return d


@dataclass
class NoteSection:
    """A segmented section of a Google Doc note."""
    doc_title: str
    section_index: int
    text: str
    keywords: List[str]
    matched_papers: List[PaperMatch] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {
            "doc_title": self.doc_title,
            "section_index": self.section_index,
            "text_preview": self.text[:200],
            "keywords": self.keywords,
            "matched_papers": [p.to_dict() for p in self.matched_papers],
        }


@dataclass
class FullMapping:
    """The complete note → paper → author mapping."""
    generated_at: str
    total_sections: int
    total_unique_papers: int
    total_unique_authors: int
    by_section: List[Dict]            # list of NoteSection dicts
    by_author: Dict[str, List[Dict]]  # author_name → [{paper, note_section}]

    def to_dict(self) -> Dict:
        return {
            "generated_at": self.generated_at,
            "total_sections": self.total_sections,
            "total_unique_papers": self.total_unique_papers,
            "total_unique_authors": self.total_unique_authors,
            "by_section": self.by_section,
            "by_author": self.by_author,
        }


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

class _Cache:
    def __init__(self, cache_dir: Path = S2_CACHE_DIR):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)
        return self.cache_dir / f"gdpm_{safe}.json"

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
# S2 client
# ---------------------------------------------------------------------------

class _S2Client:
    def __init__(self):
        self._cache = _Cache()
        self._session = requests.Session()
        self._session.headers["User-Agent"] = "research-mcp-gdocs-matcher/1.0"
        self._last_ts: float = 0.0

    def _throttle(self):
        elapsed = time.time() - self._last_ts
        if elapsed < S2_RATE_SLEEP:
            time.sleep(S2_RATE_SLEEP - elapsed)
        self._last_ts = time.time()

    @backoff.on_exception(
        backoff.expo,
        (requests.exceptions.RequestException,),
        max_tries=6,
        max_time=120,
        on_backoff=lambda d: log.warning(
            "S2 backoff #%d, wait %.1f s", d["tries"], d["wait"]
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

    def search(self, query: str, limit: int = 20) -> List[Dict]:
        """Search S2 for papers."""
        key = f"search_{query}_{limit}"
        cached = self._cache.get(key)
        if cached:
            return cached
        log.info("S2 search: '%s'", query[:60])
        try:
            data = self._get(
                f"{S2_BASE_URL}/paper/search",
                {
                    "query": query,
                    "limit": limit,
                    "fields": (
                        "paperId,title,abstract,year,venue,citationCount,"
                        "authors.authorId,authors.name,"
                        "authors.hIndex,authors.paperCount"
                    ),
                },
            )
            results = data.get("data", [])
            self._cache.set(key, results)
            return results
        except Exception as exc:
            log.error("Search failed ('%s'): %s", query, exc)
            return []


# ---------------------------------------------------------------------------
# Text utilities
# ---------------------------------------------------------------------------

def _tokenize(text: str) -> List[str]:
    """Lowercase, strip punctuation, tokenize."""
    text = text.lower()
    text = text.translate(str.maketrans("", "", string.punctuation))
    return [w for w in text.split() if w and w not in STOPWORDS and len(w) > 2]


def _tfidf_keywords(text: str, corpus_freqs: Optional[Counter] = None, top_n: int = TOP_KEYWORDS) -> List[str]:
    """
    Extract the most discriminative keywords from a text using TF-IDF heuristic.

    When corpus_freqs is provided (word → document count across corpus),
    we weight each word's frequency in `text` by log(corpus_size / df).
    Without corpus_freqs, we fall back to pure term frequency.

    Args:
        text:          Input text.
        corpus_freqs:  Optional Counter of corpus document frequencies.
        top_n:         Number of keywords to return.

    Returns:
        List of keyword strings.
    """
    tokens = _tokenize(text)
    if not tokens:
        return []

    tf = Counter(tokens)
    total = len(tokens)

    if corpus_freqs:
        corpus_size = sum(corpus_freqs.values()) or 1
        scored = {
            word: (count / total) * math.log(1 + corpus_size / (corpus_freqs.get(word, 1)))
            for word, count in tf.items()
        }
    else:
        scored = {word: count / total for word, count in tf.items()}

    return [w for w, _ in sorted(scored.items(), key=lambda x: x[1], reverse=True)][:top_n]


def _segment_note(title: str, content: str) -> List[Tuple[int, str]]:
    """
    Split note content into semantically meaningful sections.

    Heuristic boundaries:
        - Two or more consecutive blank lines
        - Numbered items (e.g., "1.", "2.")
        - Lines that look like headers (ALL CAPS or ending with ':')
        - Bullet lists (lines starting with '-', '*', '•')

    Returns:
        List of (section_index, section_text) tuples.
    """
    # Normalize whitespace
    content = content.strip()
    lines = content.split("\n")

    sections = []
    current_lines = []

    def _flush():
        chunk = " ".join(l.strip() for l in current_lines if l.strip())
        if len(chunk) >= CHUNK_MIN_LEN:
            sections.append(chunk)
        current_lines.clear()

    boundary_pattern = re.compile(
        r"^(\d+[\.\)]|[-*•]|\s{0,4}[A-Z][A-Z\s]{3,}:?$)"
    )

    for line in lines:
        stripped = line.strip()
        is_boundary = (
            not stripped                                # blank line
            or boundary_pattern.match(stripped)         # bullet / numbered / header
        )
        if is_boundary and current_lines:
            _flush()
        current_lines.append(line)

    _flush()  # don't forget the last section

    # Further split sections that are too long
    split_sections = []
    for chunk in sections:
        if len(chunk) <= CHUNK_MAX_LEN:
            split_sections.append(chunk)
        else:
            # Split at sentence boundaries
            sentences = re.split(r"(?<=[.!?])\s+", chunk)
            acc = ""
            for sent in sentences:
                if len(acc) + len(sent) > CHUNK_MAX_LEN and acc:
                    split_sections.append(acc.strip())
                    acc = sent
                else:
                    acc += " " + sent
            if acc.strip():
                split_sections.append(acc.strip())

    return list(enumerate(split_sections))


def _parse_authors(raw_authors: Any) -> List[AuthorRef]:
    """Parse a raw authors field into AuthorRef list."""
    if not raw_authors:
        return []

    # If it's a stringified Python list (from local ChromaDB)
    if isinstance(raw_authors, str):
        try:
            import ast
            parsed = ast.literal_eval(raw_authors)
            if isinstance(parsed, list):
                raw_authors = [{"name": str(a)} for a in parsed]
        except Exception:
            return [AuthorRef(None, raw_authors[:60], 0, 0, "")]

    if not isinstance(raw_authors, list):
        return []

    result = []
    for a in raw_authors:
        if isinstance(a, dict):
            aid = a.get("authorId")
            name = a.get("name", "Unknown")
            h = int(a.get("hIndex") or 0)
            pc = int(a.get("paperCount") or 0)
            url = f"https://www.semanticscholar.org/author/{aid}" if aid else ""
        elif isinstance(a, str):
            aid, name, h, pc, url = None, a, 0, 0, ""
        else:
            continue
        result.append(AuthorRef(aid, name, h, pc, url))
    return result


# ---------------------------------------------------------------------------
# Main matcher class
# ---------------------------------------------------------------------------

class GoogleDocsPaperMatcher:
    """
    Matches Google Docs note sections to relevant academic papers and authors.

    Output structure:
        mapping.by_section  → list of {section_text, keywords, matched_papers}
        mapping.by_author   → {author_name: [{paper_title, note_section, score}]}
    """

    def __init__(
        self,
        embedding_model: str = EMBEDDING_MODEL,
        papers_chroma: str = str(PAPERS_CHROMA),
        notes_chroma: str = str(NOTES_CHROMA),
        notes_json: str = str(NOTES_JSON),
    ):
        log.info("Initialising GoogleDocsPaperMatcher ...")

        log.info("Loading sentence-transformer: %s", embedding_model)
        self.model = SentenceTransformer(embedding_model)

        self.s2 = _S2Client()

        # Papers ChromaDB
        log.info("Connecting to papers ChromaDB: %s", papers_chroma)
        try:
            self._papers_client = chromadb.PersistentClient(
                path=papers_chroma,
                settings=Settings(anonymized_telemetry=False),
            )
            self._papers_col = self._papers_client.get_collection("research_papers")
            log.info("  %d chunks in papers collection.", self._papers_col.count())
        except Exception as exc:
            log.warning("Papers ChromaDB unavailable: %s", exc)
            self._papers_col = None

        # Notes ChromaDB
        log.info("Connecting to notes ChromaDB: %s", notes_chroma)
        try:
            self._notes_client = chromadb.PersistentClient(
                path=notes_chroma,
                settings=Settings(anonymized_telemetry=False),
            )
            self._notes_col = self._notes_client.get_collection("research_notes")
            log.info("  %d chunks in notes collection.", self._notes_col.count())
        except Exception as exc:
            log.warning("Notes ChromaDB unavailable: %s", exc)
            self._notes_col = None

        # Raw notes JSON (authoritative source for segmentation)
        self._notes_json = Path(notes_json)
        self._raw_notes = self._load_notes_json()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def build_mapping(
        self,
        top_k_local: int = 10,
        top_k_s2: int = 15,
        min_similarity: float = 0.20,
    ) -> FullMapping:
        """
        Build the complete note section → paper → author mapping.

        Args:
            top_k_local:     Max papers to retrieve from local ChromaDB per section.
            top_k_s2:        Max papers to retrieve from S2 per section.
            min_similarity:  Minimum cosine similarity threshold.

        Returns:
            FullMapping dataclass with by_section and by_author views.
        """
        log.info("Building Google Docs → Paper → Author mapping ...")

        # Step 1: Segment all notes
        sections = self._segment_all_notes()
        log.info("Total note sections: %d", len(sections))

        if not sections:
            log.error("No note sections found. Check notes JSON / ChromaDB.")
            return FullMapping(
                generated_at=datetime.now().isoformat(),
                total_sections=0,
                total_unique_papers=0,
                total_unique_authors=0,
                by_section=[],
                by_author={},
            )

        # Step 2: Build corpus word frequencies (for TF-IDF keyword extraction)
        all_texts = [s.text for s in sections]
        corpus_freq = self._build_corpus_freq(all_texts)

        # Step 3: Embed all sections at once (batch is efficient)
        log.info("Embedding %d note sections ...", len(sections))
        embeddings = self.model.encode(
            all_texts, show_progress_bar=True, normalize_embeddings=True
        )

        # Step 4: Extract keywords and assign to sections
        for i, section in enumerate(sections):
            section.keywords = _tfidf_keywords(section.text, corpus_freq)
            log.debug(
                "Section %d keywords: %s", i, ", ".join(section.keywords[:5])
            )

        # Step 5: For each section, match papers
        seen_paper_ids: Set[str] = set()
        author_index: Dict[str, List[Dict]] = defaultdict(list)

        for i, section in enumerate(sections):
            log.info(
                "Processing section %d/%d: '%s'",
                i + 1, len(sections), section.text[:60],
            )
            emb = embeddings[i]

            # -- Local corpus match --
            local_matches = self._local_match(emb, top_k_local, min_similarity)

            # -- S2 search --
            query = " ".join(section.keywords[:6])
            s2_papers  = self.s2.search(query, limit=top_k_s2)
            s2_matches = self._score_s2_papers(s2_papers, emb, min_similarity)

            # Combine and deduplicate within section
            all_matches = local_matches + s2_matches
            all_matches.sort(key=lambda x: x.similarity_score, reverse=True)

            seen_in_section: Set[str] = set()
            unique_matches: List[PaperMatch] = []
            for pm in all_matches:
                if pm.paper_id not in seen_in_section:
                    seen_in_section.add(pm.paper_id)
                    unique_matches.append(pm)

            section.matched_papers = unique_matches

            # Build author index
            for pm in unique_matches:
                seen_paper_ids.add(pm.paper_id)
                for author in pm.authors:
                    author_index[author.name].append({
                        "paper_title":     pm.title,
                        "paper_id":        pm.paper_id,
                        "paper_year":      pm.year,
                        "paper_venue":     pm.venue,
                        "relevance_score": pm.similarity_score,
                        "note_section":    section.text[:150],
                        "note_doc":        section.doc_title,
                        "s2_url":          pm.s2_url,
                        "author_h_index":  author.h_index,
                        "author_url":      author.s2_url,
                    })

        # Step 6: Build final mapping
        unique_authors = len(author_index)
        log.info(
            "Mapping complete: %d sections, %d unique papers, %d unique authors",
            len(sections), len(seen_paper_ids), unique_authors,
        )

        mapping = FullMapping(
            generated_at=datetime.now().isoformat(),
            total_sections=len(sections),
            total_unique_papers=len(seen_paper_ids),
            total_unique_authors=unique_authors,
            by_section=[s.to_dict() for s in sections],
            by_author={k: sorted(v, key=lambda x: x["relevance_score"], reverse=True)
                       for k, v in author_index.items()},
        )
        return mapping

    def save(self, mapping: FullMapping, output_path: Optional[Path] = None) -> Path:
        """Persist the mapping to JSON."""
        if output_path is None:
            output_path = S2_CACHE_DIR / "gdocs_paper_mapping.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w") as f:
            json.dump(mapping.to_dict(), f, indent=2)
        log.info("Mapping saved to %s", output_path)
        return output_path

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _load_notes_json(self) -> List[Dict]:
        if not self._notes_json.exists():
            log.warning("Notes JSON not found: %s", self._notes_json)
            return []
        try:
            with self._notes_json.open() as f:
                data = json.load(f)
            notes = data.get("notes", [])
            log.info("Loaded %d notes from JSON.", len(notes))
            return notes
        except Exception as exc:
            log.warning("Could not load notes JSON: %s", exc)
            return []

    def _segment_all_notes(self) -> List[NoteSection]:
        """Segment all raw notes into sections."""
        sections: List[NoteSection] = []
        for note in self._raw_notes:
            title   = note.get("title", "Unknown")
            content = (note.get("content") or "").strip()
            if not content:
                continue
            for idx, text in _segment_note(title, content):
                sections.append(
                    NoteSection(
                        doc_title=title,
                        section_index=idx,
                        text=text,
                        keywords=[],
                    )
                )
        log.info("Segmented into %d sections from %d notes.", len(sections), len(self._raw_notes))
        return sections

    @staticmethod
    def _build_corpus_freq(texts: List[str]) -> Counter:
        """Build document frequency counter for TF-IDF keyword extraction."""
        freq: Counter = Counter()
        for text in texts:
            words = set(_tokenize(text))
            freq.update(words)
        return freq

    def _local_match(
        self, query_emb, top_k: int, min_sim: float
    ) -> List[PaperMatch]:
        """Query local ChromaDB for top_k matching paper chunks."""
        if self._papers_col is None or self._papers_col.count() == 0:
            return []

        try:
            result = self._papers_col.query(
                query_embeddings=[query_emb.tolist()],
                n_results=min(top_k, self._papers_col.count()),
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc:
            log.warning("ChromaDB query failed: %s", exc)
            return []

        matches = []
        seen_titles: Set[str] = set()

        for meta, dist in zip(
            result["metadatas"][0], result["distances"][0]
        ):
            title = meta.get("title", "")
            if not title or title in seen_titles:
                continue
            seen_titles.add(title)

            # L2 distance → approximate cosine similarity
            sim = max(0.0, 1.0 - dist / 2.0)
            if sim < min_sim:
                continue

            filename = meta.get("filename", "")
            pid = f"local_{filename}"

            authors = _parse_authors(meta.get("authors", ""))

            matches.append(
                PaperMatch(
                    paper_id=pid,
                    title=title,
                    year=meta.get("year"),
                    venue=meta.get("venue", "local PDF"),
                    abstract_snippet=meta.get("abstract", "")[:300],
                    similarity_score=round(sim, 4),
                    source="local_corpus",
                    authors=authors,
                    s2_url="",
                )
            )

        return matches

    def _score_s2_papers(
        self, papers: List[Dict], query_emb, min_sim: float
    ) -> List[PaperMatch]:
        """Embed S2 paper abstracts and score against the note embedding."""
        if not papers:
            return []

        texts = [
            (p.get("title", "") + " " + (p.get("abstract") or "")).strip()
            for p in papers
        ]
        # Batch encode
        paper_embs = self.model.encode(texts, normalize_embeddings=True)

        matches = []
        for paper, p_emb in zip(papers, paper_embs):
            sim = float(query_emb @ p_emb)
            if sim < min_sim:
                continue

            pid = paper.get("paperId", "")
            authors = _parse_authors(paper.get("authors", []))

            abstract = paper.get("abstract") or ""

            matches.append(
                PaperMatch(
                    paper_id=pid or f"s2_{paper.get('title','')[:20]}",
                    title=paper.get("title", "Unknown"),
                    year=paper.get("year"),
                    venue=paper.get("venue", ""),
                    abstract_snippet=abstract[:300],
                    similarity_score=round(sim, 4),
                    source="s2_search",
                    authors=authors,
                    s2_url=f"https://www.semanticscholar.org/paper/{pid}" if pid else "",
                )
            )

        return matches


# ---------------------------------------------------------------------------
# CLI / main
# ---------------------------------------------------------------------------

def main():
    """
    Standalone demo: build and print a note → paper → author mapping.
    """
    print("=" * 70)
    print("GOOGLE DOCS PAPER MATCHER - Demo")
    print("=" * 70)

    matcher = GoogleDocsPaperMatcher()
    mapping  = matcher.build_mapping(top_k_local=8, top_k_s2=10, min_similarity=0.20)

    print(f"\nSummary:")
    print(f"  Sections analysed:  {mapping.total_sections}")
    print(f"  Unique papers:      {mapping.total_unique_papers}")
    print(f"  Unique authors:     {mapping.total_unique_authors}")

    print("\n--- BY SECTION (top 3 papers each) ---")
    for sec in mapping.by_section[:5]:
        print(f"\n[{sec['doc_title']}] Section {sec['section_index']}")
        print(f"  Preview: '{sec['text_preview'][:80]}...'")
        print(f"  Keywords: {', '.join(sec['keywords'][:5])}")
        for pm in sec["matched_papers"][:3]:
            author_names = ", ".join(a["name"] for a in pm["authors"][:2])
            print(
                f"    [{pm['similarity_score']:.3f}] {pm['title'][:55]} "
                f"({pm['year']}) — {author_names}"
            )

    print("\n--- BY AUTHOR (top 10 authors by max relevance) ---")
    by_author_sorted = sorted(
        mapping.by_author.items(),
        key=lambda x: max(p["relevance_score"] for p in x[1]),
        reverse=True,
    )
    for author_name, papers in by_author_sorted[:10]:
        best = papers[0]
        print(
            f"  {author_name:<30s} best_score={best['relevance_score']:.3f} "
            f"  via: '{best['paper_title'][:45]}'"
        )

    out = matcher.save(mapping)
    print(f"\nFull mapping saved to: {out}")


if __name__ == "__main__":
    main()
