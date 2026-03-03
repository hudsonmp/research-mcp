"""
PDF Processing module for extracting text and metadata from research papers.
"""

import fitz  # PyMuPDF
import re
from typing import Dict, List, Optional
from pathlib import Path
import json


class PDFProcessor:
    """Handles PDF text extraction and metadata parsing for research papers."""

    def __init__(self, config_path: str = "config.json"):
        """Initialize PDF processor with configuration."""
        with open(config_path, 'r') as f:
            self.config = json.load(f)

        self.chunk_size = self.config.get("chunk_size", 800)
        self.chunk_overlap = self.config.get("chunk_overlap", 100)

    def extract_metadata(self, pdf_path: str) -> Dict[str, any]:
        """
        Extract metadata from PDF including title, authors, abstract, year.

        Args:
            pdf_path: Path to the PDF file

        Returns:
            Dictionary with metadata: title, authors, abstract, year, full_text
        """
        try:
            doc = fitz.open(pdf_path)

            # Extract metadata from PDF properties first
            pdf_metadata = doc.metadata

            # Get text from first 3 pages for metadata extraction
            first_pages_text = ""
            for page_num in range(min(3, len(doc))):
                first_pages_text += doc[page_num].get_text()

            # Extract components
            title = self._extract_title(first_pages_text, pdf_metadata)
            authors = self._extract_authors(first_pages_text, pdf_metadata)
            abstract = self._extract_abstract(first_pages_text)
            year = self._extract_year(first_pages_text, pdf_metadata)

            # Get full text
            full_text = ""
            for page in doc:
                full_text += page.get_text()

            # Save page count before closing
            num_pages = len(doc)
            doc.close()

            return {
                "title": title,
                "authors": authors,
                "abstract": abstract,
                "year": year,
                "full_text": full_text,
                "num_pages": num_pages
            }

        except Exception as e:
            print(f"Error processing {pdf_path}: {str(e)}")
            return {
                "title": Path(pdf_path).stem,
                "authors": [],
                "abstract": "",
                "year": None,
                "full_text": "",
                "num_pages": 0,
                "error": str(e)
            }

    def _extract_title(self, text: str, metadata: Dict) -> str:
        """Extract paper title from text or metadata."""
        # Try PDF metadata first
        if metadata and metadata.get("title"):
            return metadata["title"]

        # Look for title in first few lines
        lines = text.split('\n')[:15]

        # Title is usually one of the first lines, often in all caps or title case
        # and longer than a few words
        for line in lines:
            line = line.strip()
            if len(line) > 20 and len(line) < 200:
                # Filter out common non-title patterns
                if not any(x in line.lower() for x in ['abstract', 'introduction', 'arxiv', 'doi:', 'http']):
                    return line

        # Fallback: return first non-empty substantial line
        for line in lines:
            line = line.strip()
            if len(line) > 15:
                return line

        return "Unknown Title"

    def _extract_authors(self, text: str, metadata: Dict) -> List[str]:
        """Extract author names from text or metadata."""
        # Try PDF metadata first
        if metadata and metadata.get("author"):
            author_str = metadata["author"]
            # Split by common delimiters
            authors = re.split(r'[,;]|\band\b', author_str)
            return [a.strip() for a in authors if a.strip()]

        # Look for author patterns in first page
        lines = text.split('\n')[:30]
        authors = []

        # Common patterns: names after title, before abstract
        # Usually contains capital letters and possibly affiliations
        for i, line in enumerate(lines):
            line = line.strip()
            # Skip if it looks like a title or section header
            if i < 5:
                continue
            if 'abstract' in line.lower():
                break

            # Look for name-like patterns
            if re.search(r'^[A-Z][a-z]+\s+[A-Z][a-z]+', line):
                # Extract names
                names = re.findall(r'[A-Z][a-z]+\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?', line)
                authors.extend(names)

        return authors[:10]  # Limit to reasonable number

    def _extract_abstract(self, text: str) -> str:
        """Extract abstract from paper text."""
        # Look for "Abstract" section
        abstract_match = re.search(
            r'(?i)abstract\s*[:\-]?\s*(.*?)(?=\n\s*\n|\n(?:1\.|introduction|keywords))',
            text,
            re.DOTALL
        )

        if abstract_match:
            abstract = abstract_match.group(1).strip()
            # Clean up the abstract
            abstract = re.sub(r'\s+', ' ', abstract)
            return abstract[:1000]  # Limit length

        return ""

    def _extract_year(self, text: str, metadata: Dict) -> Optional[int]:
        """Extract publication year from text or metadata."""
        # Try PDF metadata creation date
        if metadata and metadata.get("creationDate"):
            year_match = re.search(r'(\d{4})', metadata["creationDate"])
            if year_match:
                year = int(year_match.group(1))
                if 1990 <= year <= 2026:
                    return year

        # Look for year patterns in first page
        year_matches = re.findall(r'\b(19\d{2}|20\d{2})\b', text[:2000])
        for year_str in year_matches:
            year = int(year_str)
            if 1990 <= year <= 2026:
                return year

        return None

    def chunk_text(self, text: str, metadata: Dict) -> List[Dict]:
        """
        Split text into overlapping chunks for embedding.

        Args:
            text: Full text to chunk
            metadata: Metadata about the document

        Returns:
            List of chunks with metadata
        """
        # Simple word-based chunking (approximate token count)
        words = text.split()
        chunks = []

        # Calculate chunk sizes in words (rough approximation: 1 token ≈ 0.75 words)
        chunk_words = int(self.chunk_size * 0.75)
        overlap_words = int(self.chunk_overlap * 0.75)

        start = 0
        chunk_id = 0

        while start < len(words):
            end = start + chunk_words
            chunk_words_list = words[start:end]
            chunk_text = ' '.join(chunk_words_list)

            # Estimate which page this chunk might be from
            # (rough estimate: ~300 words per page)
            estimated_page = (start // 300) + 1

            chunks.append({
                "chunk_id": chunk_id,
                "text": chunk_text,
                "chunk_index": chunk_id,
                "estimated_page": min(estimated_page, metadata.get("num_pages", 1)),
                "word_count": len(chunk_words_list)
            })

            chunk_id += 1
            start += (chunk_words - overlap_words)

        return chunks

    def process_pdf(self, pdf_path: str) -> Dict:
        """
        Full processing pipeline for a PDF.

        Args:
            pdf_path: Path to PDF file

        Returns:
            Dictionary with metadata and chunks
        """
        metadata = self.extract_metadata(pdf_path)

        if metadata["full_text"]:
            chunks = self.chunk_text(metadata["full_text"], metadata)
        else:
            chunks = []

        return {
            "metadata": {
                "title": metadata["title"],
                "authors": metadata["authors"],
                "abstract": metadata["abstract"],
                "year": metadata["year"],
                "num_pages": metadata["num_pages"],
                "filename": Path(pdf_path).name,
                "filepath": pdf_path
            },
            "chunks": chunks
        }


if __name__ == "__main__":
    # Test the processor
    processor = PDFProcessor()

    # Test with a sample PDF
    test_pdf = "/Users/hudsonmitchell-pullman/Desktop/Research/Papers/related works (read)/llms4re.pdf"
    result = processor.process_pdf(test_pdf)

    print(f"Title: {result['metadata']['title']}")
    print(f"Authors: {result['metadata']['authors']}")
    print(f"Year: {result['metadata']['year']}")
    print(f"Abstract: {result['metadata']['abstract'][:200]}...")
    print(f"Number of chunks: {len(result['chunks'])}")
