"""
PDF Annotation and Email Snippet Extraction System

This module provides intelligent passage selection and email formatting
for research paper snippets to be included in outreach emails.
"""

import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, asdict
import fitz  # PyMuPDF
from sentence_transformers import SentenceTransformer
import numpy as np

from pdf_processor import PDFProcessor
from vector_store import VectorStore


@dataclass
class PassageType:
    """Types of passages in research papers."""
    KEY_FINDING = "key_finding"
    METHODOLOGY = "methodology_description"
    RESEARCH_GAP = "research_gap_identification"
    FUTURE_WORK = "future_work_suggestion"
    RELATED_WORK = "related_work"
    INTRODUCTION = "introduction"
    CONCLUSION = "conclusion"


@dataclass
class Snippet:
    """Represents a highlighted snippet from a paper."""
    text: str
    page: int
    type: str
    relevance_score: float
    email_formatted: str
    context_before: str
    context_after: str
    sentence_range: Tuple[int, int]  # Start and end sentence indices in chunk


class PDFAnnotator:
    """Extracts and formats key passages from research papers for email inclusion."""

    def __init__(self, config_path: str = "config.json"):
        """Initialize the annotator with PDF processor and vector store."""
        self.config_path = config_path
        with open(config_path, 'r') as f:
            self.config = json.load(f)

        self.pdf_processor = PDFProcessor(config_path)
        self.vector_store = VectorStore(config_path)
        self.embedding_model = self.vector_store.embedding_model

        # Load snippet library path
        self.snippet_library_path = Path("/Users/hudsonmitchell-pullman/research-mcp/snippet_library.json")
        self.snippet_library = self._load_snippet_library()

        # Annotated PDFs directory
        self.annotated_pdfs_dir = Path("/Users/hudsonmitchell-pullman/research-mcp/annotated_pdfs")
        self.annotated_pdfs_dir.mkdir(parents=True, exist_ok=True)

    def _load_snippet_library(self) -> Dict:
        """Load existing snippet library or create new one."""
        if self.snippet_library_path.exists():
            with open(self.snippet_library_path, 'r') as f:
                return json.load(f)
        return {}

    def _save_snippet_library(self):
        """Save snippet library to disk."""
        with open(self.snippet_library_path, 'w') as f:
            json.dump(self.snippet_library, f, indent=2)

    def extract_key_passages(
        self,
        pdf_path: str,
        query: str,
        top_k: int = 5,
        context_sentences: int = 2
    ) -> List[Snippet]:
        """
        Find most relevant passages in a paper using semantic search.

        Args:
            pdf_path: Path to the PDF file
            query: Research topic or query to find relevant passages
            top_k: Number of top passages to extract
            context_sentences: Number of sentences before/after for context

        Returns:
            List of Snippet objects with formatted passages
        """
        # Get the filename
        filename = Path(pdf_path).name

        # Ensure document is indexed
        if not self.vector_store.document_exists(filename):
            print(f"Indexing {filename}...")
            result = self.pdf_processor.process_pdf(pdf_path)
            self.vector_store.add_document(result)

        # Search for relevant chunks
        results = self.vector_store.search(query, n_results=top_k)

        snippets = []
        for result in results:
            # Extract the passage and context
            chunk_text = result["text"]
            metadata = result["metadata"]

            # Split into sentences for context extraction
            sentences = self._split_sentences(chunk_text)

            # Find the most relevant sentence(s) within the chunk
            best_sentence_idx, best_sentences = self._find_best_sentences(
                sentences, query, max_sentences=3
            )

            # Get context
            context_before = self._get_context_before(
                sentences, best_sentence_idx, context_sentences
            )
            context_after = self._get_context_after(
                sentences, best_sentence_idx + len(best_sentences), context_sentences
            )

            # Determine passage type
            passage_type = self._classify_passage_type(chunk_text)

            # Create snippet
            snippet_text = " ".join(best_sentences)

            snippet = Snippet(
                text=snippet_text,
                page=int(metadata.get("page", 1)),
                type=passage_type,
                relevance_score=result["similarity"],
                email_formatted="",  # Will be filled by format_snippet
                context_before=context_before,
                context_after=context_after,
                sentence_range=(best_sentence_idx, best_sentence_idx + len(best_sentences))
            )

            # Format for email
            snippet.email_formatted = self.format_snippet_for_email(
                snippet, metadata
            )

            snippets.append(snippet)

        return snippets

    def _split_sentences(self, text: str) -> List[str]:
        """Split text into sentences."""
        # Simple sentence splitter (can be improved with NLTK)
        sentences = re.split(r'(?<=[.!?])\s+', text)
        return [s.strip() for s in sentences if s.strip()]

    def _find_best_sentences(
        self,
        sentences: List[str],
        query: str,
        max_sentences: int = 3
    ) -> Tuple[int, List[str]]:
        """
        Find the most relevant sentences within a chunk.

        Returns:
            Tuple of (start_index, list of best sentences)
        """
        if not sentences:
            return 0, []

        # Encode all sentences
        sentence_embeddings = self.embedding_model.encode(sentences)
        query_embedding = self.embedding_model.encode([query])[0]

        # Calculate similarities
        similarities = np.dot(sentence_embeddings, query_embedding)

        # Find best starting point
        best_idx = np.argmax(similarities)

        # Get up to max_sentences starting from best
        end_idx = min(best_idx + max_sentences, len(sentences))
        best_sentences = sentences[best_idx:end_idx]

        return best_idx, best_sentences

    def _get_context_before(
        self,
        sentences: List[str],
        start_idx: int,
        num_sentences: int
    ) -> str:
        """Get context sentences before the main passage."""
        start = max(0, start_idx - num_sentences)
        context_sentences = sentences[start:start_idx]
        return " ".join(context_sentences)

    def _get_context_after(
        self,
        sentences: List[str],
        end_idx: int,
        num_sentences: int
    ) -> str:
        """Get context sentences after the main passage."""
        end = min(len(sentences), end_idx + num_sentences)
        context_sentences = sentences[end_idx:end]
        return " ".join(context_sentences)

    def _classify_passage_type(self, text: str) -> str:
        """
        Classify the type of passage based on keywords and patterns.

        Args:
            text: The passage text

        Returns:
            Passage type string
        """
        text_lower = text.lower()

        # Check for different passage types
        if any(keyword in text_lower for keyword in [
            "we found", "results show", "demonstrated that", "our findings",
            "we observed", "evidence suggests", "significantly"
        ]):
            return PassageType.KEY_FINDING

        if any(keyword in text_lower for keyword in [
            "we propose", "our approach", "methodology", "we implement",
            "algorithm", "procedure", "framework", "our method"
        ]):
            return PassageType.METHODOLOGY

        if any(keyword in text_lower for keyword in [
            "however", "lacking", "gap", "unexplored", "limited work",
            "insufficient", "no prior work", "remains unclear"
        ]):
            return PassageType.RESEARCH_GAP

        if any(keyword in text_lower for keyword in [
            "future work", "future research", "next steps", "plan to",
            "will explore", "intend to", "ongoing work"
        ]):
            return PassageType.FUTURE_WORK

        if any(keyword in text_lower for keyword in [
            "previous work", "prior research", "related work", "et al.",
            "proposed by", "studied by"
        ]):
            return PassageType.RELATED_WORK

        if any(keyword in text_lower for keyword in [
            "in conclusion", "to summarize", "in summary", "we have shown",
            "this paper presented"
        ]):
            return PassageType.CONCLUSION

        # Default to introduction if in early part of text
        return PassageType.INTRODUCTION

    def format_snippet_for_email(
        self,
        snippet: Snippet,
        metadata: Dict,
        user_research_topic: Optional[str] = None
    ) -> str:
        """
        Format a snippet for inclusion in an email.

        Args:
            snippet: Snippet object
            metadata: Paper metadata
            user_research_topic: Optional description of user's research

        Returns:
            Formatted string ready for email
        """
        title = metadata.get("title", "Unknown Paper")
        authors = metadata.get("authors", "Unknown Authors")

        # Parse authors if it's a string representation of a list
        if isinstance(authors, str) and authors.startswith("["):
            try:
                authors_list = eval(authors)
                if len(authors_list) > 2:
                    authors_display = f"{authors_list[0]} et al."
                else:
                    authors_display = " and ".join(authors_list)
            except:
                authors_display = authors
        else:
            authors_display = authors

        # Create formatted snippet based on type
        type_intros = {
            PassageType.KEY_FINDING: f"In their work on {title}, {authors_display} found that:",
            PassageType.METHODOLOGY: f"In their work on {title}, {authors_display} describe:",
            PassageType.RESEARCH_GAP: f"As noted in {title}, {authors_display} identify:",
            PassageType.FUTURE_WORK: f"In {title}, {authors_display} suggest:",
            PassageType.RELATED_WORK: f"As discussed in {title}:",
            PassageType.CONCLUSION: f"In {title}, {authors_display} conclude:",
            PassageType.INTRODUCTION: f"As described in {title}:"
        }

        intro = type_intros.get(snippet.type, f"In {title}:")

        formatted = f'''{intro}

    "{snippet.text}"
    (Source: {title}, p. {snippet.page})'''

        # Add optional connection to user's research
        if user_research_topic:
            formatted += f"\n\nThis relates to my research on {user_research_topic} because [INSERT CONNECTION]."

        return formatted

    def highlight_passage_in_pdf(
        self,
        pdf_path: str,
        snippets: List[Snippet],
        output_path: Optional[str] = None
    ) -> str:
        """
        Create an annotated PDF with highlighted passages.

        Args:
            pdf_path: Path to original PDF
            snippets: List of snippets to highlight
            output_path: Optional custom output path

        Returns:
            Path to annotated PDF
        """
        if output_path is None:
            filename = Path(pdf_path).stem
            output_path = self.annotated_pdfs_dir / f"{filename}_annotated.pdf"

        # Open PDF
        doc = fitz.open(pdf_path)

        # Color map for different passage types
        color_map = {
            PassageType.KEY_FINDING: (1, 1, 0),  # Yellow
            PassageType.METHODOLOGY: (0, 1, 1),  # Cyan
            PassageType.RESEARCH_GAP: (1, 0.5, 0),  # Orange
            PassageType.FUTURE_WORK: (0.5, 1, 0.5),  # Light green
            PassageType.RELATED_WORK: (0.8, 0.8, 1),  # Light blue
            PassageType.CONCLUSION: (1, 0.8, 0.8),  # Light red
            PassageType.INTRODUCTION: (0.9, 0.9, 0.9)  # Light gray
        }

        for snippet in snippets:
            page_num = snippet.page - 1  # Convert to 0-indexed

            if page_num < 0 or page_num >= len(doc):
                continue

            page = doc[page_num]

            # Search for text on page
            text_instances = page.search_for(snippet.text[:100])  # Search first part

            if text_instances:
                # Highlight found text
                color = color_map.get(snippet.type, (1, 1, 0))

                for inst in text_instances:
                    highlight = page.add_highlight_annot(inst)
                    highlight.set_colors(stroke=color)
                    highlight.update()

        # Save annotated PDF
        doc.save(str(output_path))
        doc.close()

        print(f"Annotated PDF saved to: {output_path}")
        return str(output_path)

    def save_snippets_to_library(
        self,
        pdf_path: str,
        snippets: List[Snippet],
        query: str
    ):
        """
        Save snippets to the snippet library.

        Args:
            pdf_path: Path to PDF file
            snippets: List of snippets
            query: Query used to extract snippets
        """
        paper_id = Path(pdf_path).stem

        if paper_id not in self.snippet_library:
            self.snippet_library[paper_id] = {
                "pdf_path": pdf_path,
                "queries": {}
            }

        # Store snippets for this query
        self.snippet_library[paper_id]["queries"][query] = {
            "snippets": [
                {
                    "text": s.text,
                    "page": s.page,
                    "type": s.type,
                    "relevance_score": s.relevance_score,
                    "email_formatted": s.email_formatted,
                    "context_before": s.context_before,
                    "context_after": s.context_after
                }
                for s in snippets
            ],
            "extracted_at": str(Path(pdf_path).stat().st_mtime)
        }

        self._save_snippet_library()
        print(f"Saved {len(snippets)} snippets to library for paper: {paper_id}")

    def get_snippets_from_library(
        self,
        paper_id: str,
        query: Optional[str] = None
    ) -> List[Dict]:
        """
        Retrieve snippets from the library.

        Args:
            paper_id: Paper identifier (filename without extension)
            query: Optional specific query to retrieve

        Returns:
            List of snippet dictionaries
        """
        if paper_id not in self.snippet_library:
            return []

        paper_data = self.snippet_library[paper_id]

        if query and query in paper_data["queries"]:
            return paper_data["queries"][query]["snippets"]

        # Return all snippets if no query specified
        all_snippets = []
        for q, data in paper_data["queries"].items():
            all_snippets.extend(data["snippets"])

        return all_snippets

    def generate_email_snippets(
        self,
        pdf_path: str,
        researcher_name: str,
        email_context: str,
        user_research_topic: str,
        top_k: int = 3
    ) -> Dict:
        """
        Generate snippets for an email to a researcher.

        Args:
            pdf_path: Path to their paper
            researcher_name: Name of the researcher
            email_context: Context for the email (e.g., "initial outreach", "collaboration")
            user_research_topic: Description of user's research
            top_k: Number of snippets to generate

        Returns:
            Dictionary with snippets and suggested order
        """
        # Extract relevant passages
        query = f"{email_context} {user_research_topic}"
        snippets = self.extract_key_passages(pdf_path, query, top_k=top_k)

        # Sort by relevance and type priority
        type_priority = {
            PassageType.KEY_FINDING: 1,
            PassageType.RESEARCH_GAP: 2,
            PassageType.METHODOLOGY: 3,
            PassageType.FUTURE_WORK: 4,
            PassageType.RELATED_WORK: 5,
            PassageType.CONCLUSION: 6,
            PassageType.INTRODUCTION: 7
        }

        snippets_sorted = sorted(
            snippets,
            key=lambda s: (type_priority.get(s.type, 10), -s.relevance_score)
        )

        # Save to library
        self.save_snippets_to_library(pdf_path, snippets_sorted, query)

        return {
            "snippets": [asdict(s) for s in snippets_sorted],
            "suggested_order": [i for i in range(len(snippets_sorted))],
            "researcher_name": researcher_name,
            "email_context": email_context
        }


if __name__ == "__main__":
    # Test the annotator
    annotator = PDFAnnotator()

    # Test PDF
    test_pdf = "/Users/hudsonmitchell-pullman/Desktop/Research/Papers/llms4re.pdf"

    # Extract passages
    print("\n=== Extracting Key Passages ===")
    query = "requirements engineering with large language models education"
    snippets = annotator.extract_key_passages(test_pdf, query, top_k=5)

    print(f"\nFound {len(snippets)} relevant passages:\n")
    for i, snippet in enumerate(snippets):
        print(f"\n{i+1}. Type: {snippet.type} | Page: {snippet.page} | Score: {snippet.relevance_score:.3f}")
        print(f"Text: {snippet.text[:150]}...")
        print(f"\nEmail Format:\n{snippet.email_formatted}\n")
        print("-" * 80)

    # Save to library
    annotator.save_snippets_to_library(test_pdf, snippets, query)

    # Test email snippet generation
    print("\n=== Generating Email Snippets ===")
    result = annotator.generate_email_snippets(
        pdf_path=test_pdf,
        researcher_name="Dr. Smith",
        email_context="initial outreach collaboration",
        user_research_topic="AI-assisted requirements engineering education",
        top_k=3
    )

    print(f"\nGenerated {len(result['snippets'])} snippets for email")

    # Test annotated PDF creation
    print("\n=== Creating Annotated PDF ===")
    annotated_path = annotator.highlight_passage_in_pdf(test_pdf, snippets[:3])
    print(f"Created annotated PDF: {annotated_path}")
