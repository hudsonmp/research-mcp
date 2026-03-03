#!/usr/bin/env python3
"""
Semantic Scholar API integration with caching and rate limiting.

Provides functions to:
- Find researchers by name
- Get researcher profiles with h-index and citation counts
- Fetch paper metadata with abstracts
- Discover PhD students through co-authorship analysis
- Enrich local citation data with S2 metrics
"""

import json
import time
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime, timedelta

from semanticscholar import SemanticScholar
from semanticscholar.Author import Author
from semanticscholar.Paper import Paper


class SemanticScholarCache:
    """
    Wrapper around Semantic Scholar API with caching and rate limiting.

    Free tier limits: 100 requests per 5 minutes
    Cache strategy: Store all API responses locally to minimize requests
    """

    def __init__(self, cache_dir: str = "s2_cache"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(exist_ok=True)
        self._client = None
        self._request_times: List[float] = []
        self._rate_limit_window = 300  # 5 minutes in seconds
        self._rate_limit_max = 100

    @property
    def client(self) -> SemanticScholar:
        """Lazy initialization of S2 client."""
        if self._client is None:
            self._client = SemanticScholar()
        return self._client

    def _check_rate_limit(self):
        """
        Check and enforce rate limits.
        Blocks if too many requests in the window.
        """
        now = time.time()

        # Remove requests older than the window
        self._request_times = [
            t for t in self._request_times
            if now - t < self._rate_limit_window
        ]

        # Check if we're at the limit
        if len(self._request_times) >= self._rate_limit_max:
            # Calculate wait time
            oldest_in_window = self._request_times[0]
            wait_time = self._rate_limit_window - (now - oldest_in_window)
            if wait_time > 0:
                print(f"⏳ Rate limit reached. Waiting {wait_time:.1f}s...")
                time.sleep(wait_time + 1)  # +1 for safety

        # Record this request
        self._request_times.append(now)

    def _get_cache_path(self, cache_key: str) -> Path:
        """Get cache file path for a given key."""
        # Sanitize key for filename
        safe_key = "".join(c if c.isalnum() or c in "-_" else "_" for c in cache_key)
        return self.cache_dir / f"{safe_key}.json"

    def _read_cache(self, cache_key: str) -> Optional[Dict]:
        """Read from cache if exists and not expired."""
        cache_file = self._get_cache_path(cache_key)

        if not cache_file.exists():
            return None

        try:
            with open(cache_file) as f:
                cached = json.load(f)

            # Check expiry (30 days)
            cached_time = datetime.fromisoformat(cached.get('cached_at', '2000-01-01'))
            if datetime.now() - cached_time > timedelta(days=30):
                return None

            return cached.get('data')
        except (json.JSONDecodeError, KeyError):
            return None

    def _write_cache(self, cache_key: str, data: Dict):
        """Write to cache."""
        cache_file = self._get_cache_path(cache_key)

        cached_data = {
            'cached_at': datetime.now().isoformat(),
            'data': data
        }

        with open(cache_file, 'w') as f:
            json.dump(cached_data, f, indent=2)

    def find_researcher(self, name: str) -> Optional[Dict]:
        """
        Find researcher by name on Semantic Scholar.

        Args:
            name: Researcher name (e.g., "Tongshuang Wu")

        Returns:
            Researcher profile dict or None if not found
        """
        cache_key = f"author_search_{name}"

        # Check cache first
        cached = self._read_cache(cache_key)
        if cached is not None:
            print(f"  📦 Using cached data for {name}")
            return cached

        # API call
        print(f"  🌐 Searching Semantic Scholar for: {name}")
        self._check_rate_limit()

        try:
            authors = self.client.search_author(name)

            if not authors or len(authors) == 0:
                print(f"  ⚠️  No results found for {name}")
                return None

            # Get first match (usually most relevant)
            author = authors[0]

            # Build profile
            profile = {
                'name': author.name,
                's2_author_id': author.authorId,
                'url': f"https://www.semanticscholar.org/author/{author.authorId}",
                'found_at': datetime.now().isoformat()
            }

            # Cache and return
            self._write_cache(cache_key, profile)
            return profile

        except Exception as e:
            print(f"  ✗ Error searching for {name}: {e}")
            return None

    def get_author_details(self, author_id: str) -> Optional[Dict]:
        """
        Get detailed author profile from Semantic Scholar.

        Args:
            author_id: Semantic Scholar author ID

        Returns:
            Detailed profile with h-index, citations, papers, etc.
        """
        cache_key = f"author_{author_id}"

        # Check cache
        cached = self._read_cache(cache_key)
        if cached is not None:
            print(f"  📦 Using cached author details for {author_id}")
            return cached

        # API call
        print(f"  🌐 Fetching author details for {author_id}")
        self._check_rate_limit()

        try:
            author: Author = self.client.get_author(author_id)

            # Extract paper summaries (top 20)
            papers_summary = []
            for paper in (author.papers or [])[:20]:
                # Paper is an object, use attributes
                papers_summary.append({
                    'paper_id': getattr(paper, 'paperId', None),
                    'title': getattr(paper, 'title', None),
                    'year': getattr(paper, 'year', None),
                    'citation_count': getattr(paper, 'citationCount', 0)
                })

            # Build detailed profile (using getattr for safety)
            profile = {
                's2_author_id': getattr(author, 'authorId', None),
                'name': getattr(author, 'name', 'Unknown'),
                'aliases': getattr(author, 'aliases', []) or [],
                'affiliations': getattr(author, 'affiliations', []) or [],
                'homepage': getattr(author, 'homepage', None),
                'h_index': getattr(author, 'hIndex', 0) or 0,
                'citation_count': getattr(author, 'citationCount', 0) or 0,
                'paper_count': len(author.papers) if author.papers else 0,
                'papers': papers_summary,
                'url': f"https://www.semanticscholar.org/author/{getattr(author, 'authorId', '')}",
                'fetched_at': datetime.now().isoformat()
            }

            # Cache and return
            self._write_cache(cache_key, profile)
            return profile

        except Exception as e:
            print(f"  ✗ Error fetching author {author_id}: {e}")
            return None

    def get_paper_details(self, paper_id: str) -> Optional[Dict]:
        """
        Get detailed paper metadata from Semantic Scholar.

        Args:
            paper_id: Semantic Scholar paper ID

        Returns:
            Paper metadata with abstract, authors, citations, etc.
        """
        cache_key = f"paper_{paper_id}"

        # Check cache
        cached = self._read_cache(cache_key)
        if cached is not None:
            return cached

        # API call
        self._check_rate_limit()

        try:
            paper: Paper = self.client.get_paper(paper_id)

            # Extract author info
            authors_info = []
            for author in paper.authors or []:
                authors_info.append({
                    'author_id': getattr(author, 'authorId', None),
                    'name': getattr(author, 'name', None)
                })

            # Build metadata
            metadata = {
                's2_paper_id': paper.paperId,
                'title': paper.title,
                'abstract': paper.abstract,
                'year': paper.year,
                'authors': authors_info,
                'citation_count': paper.citationCount or 0,
                'reference_count': paper.referenceCount or 0,
                'influential_citation_count': paper.influentialCitationCount or 0,
                'venue': paper.venue,
                'fields_of_study': paper.fieldsOfStudy or [],
                'is_open_access': paper.isOpenAccess,
                'url': f"https://www.semanticscholar.org/paper/{paper.paperId}",
                'fetched_at': datetime.now().isoformat()
            }

            # Cache and return
            self._write_cache(cache_key, metadata)
            return metadata

        except Exception as e:
            print(f"  ✗ Error fetching paper {paper_id}: {e}")
            return None

    def get_researcher_papers(self, author_id: str, limit: int = 10) -> List[Dict]:
        """
        Get recent/top papers for a researcher.

        Args:
            author_id: Semantic Scholar author ID
            limit: Max number of papers to return

        Returns:
            List of paper metadata dicts
        """
        author_details = self.get_author_details(author_id)

        if not author_details:
            return []

        # Get papers and sort by citations
        papers = author_details.get('papers', [])
        sorted_papers = sorted(
            papers,
            key=lambda p: p.get('citation_count', 0),
            reverse=True
        )

        # Get full details for top papers
        detailed_papers = []
        for paper_summary in sorted_papers[:limit]:
            paper_id = paper_summary.get('paper_id')
            if paper_id:
                paper_details = self.get_paper_details(paper_id)
                if paper_details:
                    detailed_papers.append(paper_details)

        return detailed_papers


def find_researcher(name: str) -> Optional[Dict]:
    """
    Convenience function to find a researcher.

    Args:
        name: Researcher name

    Returns:
        Researcher profile or None
    """
    cache = SemanticScholarCache()
    profile = cache.find_researcher(name)

    if profile:
        # Get full details
        author_id = profile.get('s2_author_id')
        if author_id:
            return cache.get_author_details(author_id)

    return None


def get_researcher_papers_with_highlights(name: str, limit: int = 10) -> List[Dict]:
    """
    Get top papers for a researcher with abstracts (highlights).

    Args:
        name: Researcher name
        limit: Max papers to return

    Returns:
        List of paper dicts with highlights
    """
    cache = SemanticScholarCache()

    # Find researcher
    profile = cache.find_researcher(name)
    if not profile:
        return []

    author_id = profile.get('s2_author_id')
    if not author_id:
        return []

    # Get papers
    return cache.get_researcher_papers(author_id, limit=limit)


if __name__ == "__main__":
    # Test the module
    print("Testing Semantic Scholar integration...")
    print()

    # Test with Tongshuang Wu
    print("Searching for: Tongshuang Wu")
    profile = find_researcher("Tongshuang Wu")

    if profile:
        print(f"\n✓ Found: {profile['name']}")
        print(f"  H-Index: {profile.get('h_index', 'N/A')}")
        print(f"  Citations: {profile.get('citation_count', 'N/A')}")
        print(f"  Papers: {profile.get('paper_count', 'N/A')}")
        print(f"  URL: {profile.get('url')}")

        print("\n  Top 3 papers:")
        for i, paper in enumerate(profile.get('papers', [])[:3], 1):
            print(f"    {i}. {paper['title']} ({paper['year']})")
            print(f"       Citations: {paper['citation_count']}")
    else:
        print("✗ Not found")
