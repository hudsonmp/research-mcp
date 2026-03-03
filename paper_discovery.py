"""
Paper Discovery Module
Discovers additional papers for researchers and adds them to ChromaDB.
"""

import json
import os
import time
from pathlib import Path
from typing import Dict, List, Optional, Any
import requests
from semanticscholar import SemanticScholar
from vector_store import VectorStore
from pdf_processor import PDFProcessor


class PaperDiscovery:
    """Discover and download papers for researchers"""

    def __init__(self, config_path: str = "config.json"):
        self.config_path = Path(config_path)
        self.config = self.load_config()
        self.s2 = SemanticScholar()
        self.vector_store = VectorStore(str(self.config_path))
        self.pdf_processor = PDFProcessor(str(self.config_path))

        # Directories
        self.papers_dir = Path(self.config.get("papers_directory", "papers"))
        self.papers_dir.mkdir(exist_ok=True)
        self.discovered_papers_dir = self.papers_dir / "discovered"
        self.discovered_papers_dir.mkdir(exist_ok=True)

        # Discovery cache
        self.cache_dir = Path(__file__).parent / "discovery_cache"
        self.cache_dir.mkdir(exist_ok=True)

    def load_config(self) -> Dict:
        """Load configuration"""
        if self.config_path.exists():
            with open(self.config_path, 'r') as f:
                return json.load(f)
        return {}

    def discover_papers_for_researcher(self, s2_author_id: str,
                                      max_papers: int = 20,
                                      min_citations: int = 5) -> List[Dict]:
        """
        Discover papers for a researcher using Semantic Scholar.

        Args:
            s2_author_id: Semantic Scholar author ID
            max_papers: Maximum number of papers to discover
            min_citations: Minimum citation count filter

        Returns:
            List of paper metadata dicts
        """
        try:
            # Get author details
            author = self.s2.get_author(s2_author_id)
            if not author:
                print(f"Author {s2_author_id} not found")
                return []

            print(f"Discovering papers for {author.name}...")

            # Get papers
            papers = []
            if hasattr(author, 'papers') and author.papers:
                for paper in author.papers[:max_papers]:
                    # Filter by citation count
                    citation_count = paper.citationCount if hasattr(paper, 'citationCount') else 0
                    if citation_count < min_citations:
                        continue

                    # Get full paper details
                    try:
                        paper_id = paper.paperId
                        paper_details = self.s2.get_paper(paper_id)

                        if paper_details:
                            paper_data = {
                                "paperId": paper_id,
                                "title": paper_details.title or "Unknown",
                                "year": paper_details.year,
                                "citationCount": citation_count,
                                "abstract": paper_details.abstract or "",
                                "authors": [
                                    {"name": a.name, "authorId": a.authorId}
                                    for a in (paper_details.authors or [])
                                ],
                                "venue": getattr(paper_details, 'venue', None),
                                "openAccessPdf": getattr(paper_details, 'openAccessPdf', None),
                                "externalIds": getattr(paper_details, 'externalIds', {}),
                                "url": f"https://www.semanticscholar.org/paper/{paper_id}"
                            }

                            papers.append(paper_data)

                        # Rate limiting
                        time.sleep(1)

                    except Exception as e:
                        print(f"Error fetching paper {paper.paperId}: {e}")
                        continue

            return papers

        except Exception as e:
            print(f"Error discovering papers for author {s2_author_id}: {e}")
            return []

    def download_paper_pdf(self, paper: Dict) -> Optional[str]:
        """
        Download PDF for a paper if available.

        Checks:
        1. Open Access PDF from Semantic Scholar
        2. ArXiv (if ArXiv ID available)
        3. DOI resolver (if DOI available)

        Args:
            paper: Paper metadata dict

        Returns:
            Path to downloaded PDF or None if not available
        """
        paper_id = paper["paperId"]
        title = paper["title"]

        # Clean title for filename
        safe_title = "".join(c for c in title if c.isalnum() or c in (' ', '-', '_')).strip()
        safe_title = safe_title[:100]  # Limit length

        # Check if already downloaded
        existing_files = list(self.discovered_papers_dir.glob(f"*{paper_id}*.pdf"))
        if existing_files:
            print(f"  PDF already exists: {existing_files[0].name}")
            return str(existing_files[0])

        # Try open access PDF
        open_access = paper.get("openAccessPdf")
        if open_access and isinstance(open_access, dict):
            pdf_url = open_access.get("url")
            if pdf_url:
                try:
                    print(f"  Downloading from open access: {pdf_url}")
                    response = requests.get(pdf_url, timeout=30)
                    if response.status_code == 200:
                        pdf_path = self.discovered_papers_dir / f"{safe_title}_{paper_id}.pdf"
                        with open(pdf_path, 'wb') as f:
                            f.write(response.content)
                        print(f"  ✓ Downloaded: {pdf_path.name}")
                        return str(pdf_path)
                except Exception as e:
                    print(f"  Error downloading from open access: {e}")

        # Try ArXiv
        external_ids = paper.get("externalIds", {})
        arxiv_id = external_ids.get("ArXiv")
        if arxiv_id:
            try:
                arxiv_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"
                print(f"  Downloading from ArXiv: {arxiv_url}")
                response = requests.get(arxiv_url, timeout=30)
                if response.status_code == 200:
                    pdf_path = self.discovered_papers_dir / f"{safe_title}_{paper_id}.pdf"
                    with open(pdf_path, 'wb') as f:
                        f.write(response.content)
                    print(f"  ✓ Downloaded from ArXiv: {pdf_path.name}")
                    return str(pdf_path)
            except Exception as e:
                print(f"  Error downloading from ArXiv: {e}")

        print(f"  No downloadable PDF found")
        return None

    def add_paper_to_chroma(self, pdf_path: str, paper_metadata: Dict) -> bool:
        """
        Process PDF and add to ChromaDB vector store.

        Args:
            pdf_path: Path to PDF file
            paper_metadata: Paper metadata from Semantic Scholar

        Returns:
            True if successful, False otherwise
        """
        try:
            # Extract metadata
            metadata = {
                "filename": Path(pdf_path).name,
                "title": paper_metadata.get("title", "Unknown"),
                "authors": ", ".join([a["name"] for a in paper_metadata.get("authors", [])]),
                "year": paper_metadata.get("year", 0),
                "paperId": paper_metadata.get("paperId", ""),
                "citationCount": paper_metadata.get("citationCount", 0),
                "venue": paper_metadata.get("venue", ""),
                "abstract": paper_metadata.get("abstract", "")
            }

            # Process PDF and add to vector store
            print(f"  Processing PDF and adding to ChromaDB...")
            self.pdf_processor.process_pdf(pdf_path, metadata)
            print(f"  ✓ Added to ChromaDB")

            return True

        except Exception as e:
            print(f"  Error adding to ChromaDB: {e}")
            return False

    def discover_and_index_papers(self, researcher: Dict,
                                 max_papers: int = 10,
                                 min_citations: int = 5,
                                 download_pdfs: bool = True) -> Dict:
        """
        Discover papers for a researcher and optionally download/index them.

        Args:
            researcher: Researcher dict with 's2_author_id', 'name', etc.
            max_papers: Maximum papers to discover
            min_citations: Minimum citation threshold
            download_pdfs: Whether to download PDFs and add to ChromaDB

        Returns:
            Discovery summary dict
        """
        s2_author_id = researcher.get("s2_author_id")
        if not s2_author_id:
            print(f"No Semantic Scholar ID for {researcher['name']}")
            return {
                "researcher": researcher["name"],
                "papers_discovered": 0,
                "papers_downloaded": 0,
                "papers_indexed": 0
            }

        print(f"\n{'='*60}")
        print(f"Discovering papers for: {researcher['name']}")
        print(f"{'='*60}")

        # Discover papers
        papers = self.discover_papers_for_researcher(
            s2_author_id,
            max_papers=max_papers,
            min_citations=min_citations
        )

        print(f"\nFound {len(papers)} papers (citations >= {min_citations})")

        # Download and index if requested
        papers_downloaded = 0
        papers_indexed = 0

        if download_pdfs and papers:
            print(f"\nDownloading PDFs...")
            for i, paper in enumerate(papers, 1):
                print(f"\n[{i}/{len(papers)}] {paper['title'][:60]}...")

                # Download PDF
                pdf_path = self.download_paper_pdf(paper)
                if pdf_path:
                    papers_downloaded += 1

                    # Add to ChromaDB
                    if self.add_paper_to_chroma(pdf_path, paper):
                        papers_indexed += 1

                # Rate limiting
                time.sleep(2)

        # Save results
        cache_file = self.cache_dir / f"{s2_author_id}_discovered_papers.json"
        with open(cache_file, 'w') as f:
            json.dump({
                "researcher": researcher["name"],
                "s2_author_id": s2_author_id,
                "papers_discovered": len(papers),
                "papers_downloaded": papers_downloaded,
                "papers_indexed": papers_indexed,
                "papers": papers,
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
            }, f, indent=2)

        return {
            "researcher": researcher["name"],
            "papers_discovered": len(papers),
            "papers_downloaded": papers_downloaded,
            "papers_indexed": papers_indexed
        }

    def batch_discover(self, researchers: List[Dict],
                      max_papers_per_researcher: int = 10,
                      min_citations: int = 5) -> List[Dict]:
        """
        Batch discover papers for multiple researchers.

        Args:
            researchers: List of researcher dicts
            max_papers_per_researcher: Max papers per researcher
            min_citations: Min citation threshold

        Returns:
            List of discovery summaries
        """
        results = []

        for i, researcher in enumerate(researchers):
            print(f"\n\n{'#'*60}")
            print(f"# Researcher {i+1}/{len(researchers)}")
            print(f"{'#'*60}")

            result = self.discover_and_index_papers(
                researcher,
                max_papers=max_papers_per_researcher,
                min_citations=min_citations,
                download_pdfs=True
            )

            results.append(result)

            # Rate limiting between researchers
            time.sleep(3)

        # Print summary
        print(f"\n\n{'='*60}")
        print("PAPER DISCOVERY SUMMARY")
        print(f"{'='*60}")

        total_discovered = sum(r["papers_discovered"] for r in results)
        total_downloaded = sum(r["papers_downloaded"] for r in results)
        total_indexed = sum(r["papers_indexed"] for r in results)

        print(f"\nTotal researchers: {len(researchers)}")
        print(f"Total papers discovered: {total_discovered}")
        print(f"Total PDFs downloaded: {total_downloaded}")
        print(f"Total papers indexed: {total_indexed}")

        print(f"\nPer-researcher breakdown:")
        for result in results:
            print(f"  {result['researcher']}: {result['papers_discovered']} discovered, "
                  f"{result['papers_downloaded']} downloaded, {result['papers_indexed']} indexed")

        return results


def main():
    """Example usage"""
    # Load researchers
    data_dir = Path(__file__).parent / "citation_data"
    enriched_file = data_dir / "enriched_researchers.json"

    if not enriched_file.exists():
        print("No enriched_researchers.json found")
        return

    with open(enriched_file, 'r') as f:
        data = json.load(f)

    researchers = data.get("enriched_researchers", [])

    # Select top researchers with S2 IDs
    researchers_to_process = [
        r for r in researchers[:10]
        if r.get("s2_author_id")
    ]

    if not researchers_to_process:
        print("No researchers with Semantic Scholar IDs found")
        return

    print(f"Processing {len(researchers_to_process)} researchers...")

    # Discover papers
    discovery = PaperDiscovery()
    results = discovery.batch_discover(
        researchers_to_process,
        max_papers_per_researcher=10,
        min_citations=10  # Higher threshold for quality
    )

    # Save summary
    output_file = data_dir / "paper_discovery_summary.json"
    with open(output_file, 'w') as f:
        json.dump({
            "total_researchers": len(results),
            "results": results,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
        }, f, indent=2)

    print(f"\n✓ Summary saved to {output_file}")


if __name__ == "__main__":
    main()
