"""
Indexer module for scanning and processing PDF research papers.
"""

import json
from pathlib import Path
from typing import List, Dict
from pdf_processor import PDFProcessor
from vector_store import VectorStore


class PaperIndexer:
    """Scans directory for PDFs and indexes them in the vector store."""

    def __init__(self, config_path: str = "config.json"):
        """Initialize indexer with PDF processor and vector store."""
        with open(config_path, 'r') as f:
            self.config = json.load(f)

        self.papers_directory = Path(self.config.get("papers_directory"))
        self.processor = PDFProcessor(config_path)
        self.vector_store = VectorStore(config_path)

    def scan_papers(self) -> List[Path]:
        """
        Recursively scan papers directory for PDF files.

        Returns:
            List of Path objects for all PDFs found
        """
        if not self.papers_directory.exists():
            raise FileNotFoundError(f"Papers directory not found: {self.papers_directory}")

        # Recursively find all PDF files
        pdf_files = list(self.papers_directory.rglob("*.pdf"))

        print(f"Found {len(pdf_files)} PDF files in {self.papers_directory}")

        return pdf_files

    def index_paper(self, pdf_path: Path, force: bool = False) -> bool:
        """
        Index a single paper.

        Args:
            pdf_path: Path to PDF file
            force: If True, reindex even if already exists

        Returns:
            True if indexed successfully, False otherwise
        """
        filename = pdf_path.name

        # Check if already indexed (unless force=True)
        if not force and self.vector_store.document_exists(filename):
            print(f"Skipping {filename} (already indexed)")
            return False

        try:
            # Process the PDF
            print(f"Processing {filename}...")
            document = self.processor.process_pdf(str(pdf_path))

            # Add to vector store
            self.vector_store.add_document(document)

            return True

        except Exception as e:
            print(f"Error indexing {filename}: {str(e)}")
            return False

    def index_all(self, force: bool = False) -> Dict[str, int]:
        """
        Index all papers in the papers directory.

        Args:
            force: If True, reindex all papers even if already indexed

        Returns:
            Dictionary with indexing statistics
        """
        pdf_files = self.scan_papers()

        stats = {
            "total_found": len(pdf_files),
            "newly_indexed": 0,
            "skipped": 0,
            "errors": 0
        }

        for i, pdf_path in enumerate(pdf_files, 1):
            print(f"\n[{i}/{len(pdf_files)}] {pdf_path.name}")

            try:
                was_indexed = self.index_paper(pdf_path, force=force)

                if was_indexed:
                    stats["newly_indexed"] += 1
                else:
                    stats["skipped"] += 1

            except Exception as e:
                print(f"Error: {str(e)}")
                stats["errors"] += 1

        # Print final statistics
        print("\n" + "="*60)
        print("INDEXING COMPLETE")
        print("="*60)
        print(f"Total PDFs found: {stats['total_found']}")
        print(f"Newly indexed: {stats['newly_indexed']}")
        print(f"Skipped (already indexed): {stats['skipped']}")
        print(f"Errors: {stats['errors']}")

        # Get collection stats
        collection_stats = self.vector_store.get_collection_stats()
        print(f"\nVector Store Stats:")
        print(f"  Total documents: {collection_stats['total_documents']}")
        print(f"  Total chunks: {collection_stats['total_chunks']}")

        return stats

    def get_categories(self) -> List[str]:
        """
        Get list of categories (subdirectories) in papers directory.

        Returns:
            List of category names
        """
        categories = set()

        for pdf_path in self.scan_papers():
            # Get relative path from papers directory
            rel_path = pdf_path.relative_to(self.papers_directory)

            # If in a subdirectory, add that as a category
            if len(rel_path.parts) > 1:
                category = rel_path.parts[0]
                categories.add(category)

        return sorted(list(categories))


def main():
    """Main indexing function."""
    import argparse

    parser = argparse.ArgumentParser(description="Index research papers")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force reindexing of all papers"
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Show collection statistics only"
    )

    args = parser.parse_args()

    indexer = PaperIndexer()

    if args.stats:
        # Just show stats
        stats = indexer.vector_store.get_collection_stats()
        print(f"Vector Store Statistics:")
        print(f"  Total documents: {stats['total_documents']}")
        print(f"  Total chunks: {stats['total_chunks']}")
        print(f"  Collection: {stats['collection_name']}")

        print(f"\nCategories:")
        for category in indexer.get_categories():
            print(f"  - {category}")
    else:
        # Run indexing
        indexer.index_all(force=args.force)


if __name__ == "__main__":
    main()
