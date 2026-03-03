"""
Enhanced PDF Annotation System with Batch Processing and Semantic Matching

This module provides advanced annotation capabilities including:
- Batch annotation of researcher papers
- Auto-extraction of key research elements
- Color-coded relevance highlighting
- Email-ready snippet generation
- Visual highlights with annotations
- ChromaDB integration for semantic matching
"""

import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, asdict
import fitz  # PyMuPDF
from sentence_transformers import SentenceTransformer
import numpy as np
from datetime import datetime
from collections import defaultdict

from pdf_processor import PDFProcessor
from vector_store import VectorStore


@dataclass
class ResearchElement:
    """Extracted research element from papers."""
    element_type: str  # 'question', 'methodology', 'finding'
    text: str
    page: int
    confidence: float
    supporting_context: str


@dataclass
class AnnotatedPassage:
    """Enhanced passage with annotations."""
    text: str
    page: int
    passage_type: str
    relevance_score: float
    relevance_category: str  # 'high', 'medium', 'low'
    email_formatted: str
    context_before: str
    context_after: str
    sentence_range: Tuple[int, int]
    highlight_color: Tuple[float, float, float]
    annotation_note: str
    citation_text: str


@dataclass
class BatchAnnotationResult:
    """Results from batch annotation."""
    paper_id: str
    paper_title: str
    paper_path: str
    researcher_name: str
    total_passages: int
    high_relevance_count: int
    medium_relevance_count: int
    low_relevance_count: int
    research_questions: List[ResearchElement]
    methodologies: List[ResearchElement]
    findings: List[ResearchElement]
    annotated_pdf_path: str
    annotation_timestamp: str
    best_snippets_for_email: List[AnnotatedPassage]


class EnhancedPDFAnnotator:
    """Advanced PDF annotation system with semantic analysis."""

    def __init__(self, config_path: str = "config.json"):
        """Initialize the enhanced annotator."""
        self.config_path = config_path
        with open(config_path, 'r') as f:
            self.config = json.load(f)

        self.pdf_processor = PDFProcessor(config_path)
        self.vector_store = VectorStore(config_path)
        self.embedding_model = self.vector_store.embedding_model

        # Paths
        self.annotated_pdfs_dir = Path("/Users/hudsonmitchell-pullman/research-mcp/annotated_pdfs")
        self.annotated_pdfs_dir.mkdir(parents=True, exist_ok=True)

        self.annotation_db_path = Path("/Users/hudsonmitchell-pullman/research-mcp/annotation_database.json")
        self.annotation_db = self._load_annotation_db()

        # Relevance thresholds
        self.high_relevance_threshold = 0.7
        self.medium_relevance_threshold = 0.5

        # Color coding for relevance
        self.color_map = {
            'high': (1, 0.92, 0.23),      # Gold
            'medium': (0.68, 0.85, 0.90), # Light blue
            'low': (0.90, 0.90, 0.90),    # Light gray
            'question': (1, 0.65, 0),      # Orange
            'methodology': (0, 0.75, 1),   # Cyan
            'finding': (0.56, 1, 0)        # Light green
        }

    def _load_annotation_db(self) -> Dict:
        """Load annotation database."""
        if self.annotation_db_path.exists():
            with open(self.annotation_db_path, 'r') as f:
                return json.load(f)
        return {
            "annotations": {},
            "batch_results": [],
            "last_updated": None
        }

    def _save_annotation_db(self):
        """Save annotation database."""
        self.annotation_db["last_updated"] = datetime.now().isoformat()
        with open(self.annotation_db_path, 'w') as f:
            json.dump(self.annotation_db, f, indent=2)

    def extract_research_questions(self, text: str) -> List[ResearchElement]:
        """
        Extract research questions from paper text.

        Args:
            text: Full paper text

        Returns:
            List of identified research questions
        """
        questions = []

        # Split into sentences
        sentences = re.split(r'(?<=[.!?])\s+', text)

        # Patterns for research questions
        question_indicators = [
            r'research question',
            r'RQ\d+',
            r'we ask',
            r'we investigate',
            r'we explore',
            r'seeks to answer',
            r'aims? to (?:understand|determine|investigate|explore)',
            r'how (?:can|does|do|might)',
            r'what (?:is|are) the',
            r'why (?:is|are|does|do)'
        ]

        for i, sentence in enumerate(sentences):
            sentence_lower = sentence.lower()

            # Check for question indicators
            for pattern in question_indicators:
                if re.search(pattern, sentence_lower):
                    # Get context
                    context_start = max(0, i - 1)
                    context_end = min(len(sentences), i + 2)
                    context = ' '.join(sentences[context_start:context_end])

                    # Estimate page (rough)
                    estimated_page = (i * 300 // len(sentences)) + 1

                    questions.append(ResearchElement(
                        element_type='question',
                        text=sentence.strip(),
                        page=estimated_page,
                        confidence=0.8 if '?' in sentence else 0.6,
                        supporting_context=context
                    ))
                    break

        return questions[:10]  # Limit to top 10

    def extract_methodologies(self, text: str) -> List[ResearchElement]:
        """
        Extract methodology descriptions from paper text.

        Args:
            text: Full paper text

        Returns:
            List of identified methodologies
        """
        methodologies = []

        # Look for methodology section
        methodology_section_match = re.search(
            r'(?i)(methodology|methods?|approach|experimental setup|study design)\s*\n(.*?)(?=\n\s*\n[A-Z]|\n\d+\.)',
            text,
            re.DOTALL
        )

        if methodology_section_match:
            method_text = methodology_section_match.group(2)

            # Split into sentences
            sentences = re.split(r'(?<=[.!?])\s+', method_text)

            method_indicators = [
                r'we (?:implement|develop|design|create|build|use|employ|adopt)',
                r'our (?:approach|method|system|framework|algorithm)',
                r'we propose',
                r'procedure',
                r'participants',
                r'data collection',
                r'analysis method'
            ]

            for i, sentence in enumerate(sentences[:20]):  # First 20 sentences of method section
                sentence_lower = sentence.lower()

                for pattern in method_indicators:
                    if re.search(pattern, sentence_lower):
                        # Get context
                        context_start = max(0, i - 1)
                        context_end = min(len(sentences), i + 2)
                        context = ' '.join(sentences[context_start:context_end])

                        methodologies.append(ResearchElement(
                            element_type='methodology',
                            text=sentence.strip(),
                            page=0,  # Would need better page estimation
                            confidence=0.75,
                            supporting_context=context
                        ))
                        break

        return methodologies[:5]  # Top 5

    def extract_key_findings(self, text: str) -> List[ResearchElement]:
        """
        Extract key findings from paper text.

        Args:
            text: Full paper text

        Returns:
            List of identified findings
        """
        findings = []

        # Split into sentences
        sentences = re.split(r'(?<=[.!?])\s+', text)

        finding_indicators = [
            r'we found',
            r'results? (?:show|demonstrate|indicate|suggest|reveal)',
            r'our findings',
            r'we observed',
            r'evidence suggests',
            r'significantly',
            r'p\s*[<>=]\s*0\.\d+',
            r'statistically significant',
            r'we discovered',
            r'analysis revealed'
        ]

        for i, sentence in enumerate(sentences):
            sentence_lower = sentence.lower()

            for pattern in finding_indicators:
                if re.search(pattern, sentence_lower):
                    # Skip if too short
                    if len(sentence.split()) < 8:
                        continue

                    # Get context
                    context_start = max(0, i - 1)
                    context_end = min(len(sentences), i + 2)
                    context = ' '.join(sentences[context_start:context_end])

                    # Estimate page
                    estimated_page = (i * 300 // len(sentences)) + 1

                    findings.append(ResearchElement(
                        element_type='finding',
                        text=sentence.strip(),
                        page=estimated_page,
                        confidence=0.8,
                        supporting_context=context
                    ))
                    break

        return findings[:10]  # Top 10

    def calculate_relevance_category(self, score: float) -> str:
        """Categorize relevance score."""
        if score >= self.high_relevance_threshold:
            return 'high'
        elif score >= self.medium_relevance_threshold:
            return 'medium'
        else:
            return 'low'

    def annotate_paper(
        self,
        pdf_path: str,
        research_interests: str,
        researcher_name: str = "",
        top_k_passages: int = 10
    ) -> BatchAnnotationResult:
        """
        Fully annotate a single paper with semantic analysis.

        Args:
            pdf_path: Path to PDF file
            research_interests: User's research interests for relevance scoring
            researcher_name: Name of the paper's author
            top_k_passages: Number of passages to extract

        Returns:
            BatchAnnotationResult with comprehensive annotations
        """
        print(f"\n{'='*60}")
        print(f"Annotating: {Path(pdf_path).name}")
        print(f"{'='*60}")

        # Extract metadata
        metadata = self.pdf_processor.extract_metadata(pdf_path)
        paper_title = metadata.get('title', 'Unknown')
        full_text = metadata.get('full_text', '')

        if not full_text:
            print("Warning: No text extracted from PDF")
            return None

        # Extract research elements
        print("\n1. Extracting research questions...")
        questions = self.extract_research_questions(full_text)
        print(f"   Found {len(questions)} research questions")

        print("\n2. Extracting methodologies...")
        methodologies = self.extract_methodologies(full_text)
        print(f"   Found {len(methodologies)} methodology descriptions")

        print("\n3. Extracting key findings...")
        findings = self.extract_key_findings(full_text)
        print(f"   Found {len(findings)} key findings")

        # Index document if not already indexed
        filename = Path(pdf_path).name
        if not self.vector_store.document_exists(filename):
            print("\n4. Indexing document in vector store...")
            result = self.pdf_processor.process_pdf(pdf_path)
            self.vector_store.add_document(result)
        else:
            print("\n4. Document already indexed")

        # Semantic search for relevant passages
        print(f"\n5. Searching for passages relevant to: '{research_interests}'...")
        search_results = self.vector_store.search(research_interests, n_results=top_k_passages)

        # Filter to only this document
        doc_results = [r for r in search_results if r['metadata']['filename'] == filename]

        # Create annotated passages
        annotated_passages = []
        relevance_counts = {'high': 0, 'medium': 0, 'low': 0}

        print(f"\n6. Creating annotated passages ({len(doc_results)} found)...")
        for result in doc_results:
            chunk_text = result["text"]
            chunk_metadata = result["metadata"]
            relevance_score = result["similarity"]

            # Categorize relevance
            relevance_cat = self.calculate_relevance_category(relevance_score)
            relevance_counts[relevance_cat] += 1

            # Get color
            color = self.color_map[relevance_cat]

            # Create annotation note
            annotation_note = f"Relevance: {relevance_cat.upper()} ({relevance_score:.2f})"

            # Create citation text
            authors = chunk_metadata.get('authors', 'Unknown')
            if isinstance(authors, str) and authors.startswith('['):
                try:
                    authors_list = eval(authors)
                    if len(authors_list) > 2:
                        citation_authors = f"{authors_list[0]} et al."
                    else:
                        citation_authors = " and ".join(authors_list)
                except:
                    citation_authors = authors
            else:
                citation_authors = str(authors)

            year = chunk_metadata.get('year', '')
            citation_text = f"{citation_authors} ({year})" if year else citation_authors

            # Format for email
            email_formatted = f'''In their work "{paper_title}", {citation_authors} describe:

    "{chunk_text[:300]}..."

    (Relevance: {relevance_cat.upper()} | Page {chunk_metadata.get('page', '?')})'''

            passage = AnnotatedPassage(
                text=chunk_text,
                page=int(chunk_metadata.get("page", 1)),
                passage_type='relevant_passage',
                relevance_score=relevance_score,
                relevance_category=relevance_cat,
                email_formatted=email_formatted,
                context_before="",
                context_after="",
                sentence_range=(0, 0),
                highlight_color=color,
                annotation_note=annotation_note,
                citation_text=citation_text
            )

            annotated_passages.append(passage)

        # Sort by relevance
        annotated_passages.sort(key=lambda x: x.relevance_score, reverse=True)

        # Create annotated PDF
        print("\n7. Creating annotated PDF with highlights...")
        annotated_pdf_path = self.create_annotated_pdf(
            pdf_path,
            annotated_passages,
            questions,
            methodologies,
            findings
        )

        # Select best snippets for email (high relevance only)
        best_snippets = [p for p in annotated_passages if p.relevance_category == 'high'][:3]

        # Create result
        result = BatchAnnotationResult(
            paper_id=Path(pdf_path).stem,
            paper_title=paper_title,
            paper_path=pdf_path,
            researcher_name=researcher_name,
            total_passages=len(annotated_passages),
            high_relevance_count=relevance_counts['high'],
            medium_relevance_count=relevance_counts['medium'],
            low_relevance_count=relevance_counts['low'],
            research_questions=questions,
            methodologies=methodologies,
            findings=findings,
            annotated_pdf_path=annotated_pdf_path,
            annotation_timestamp=datetime.now().isoformat(),
            best_snippets_for_email=best_snippets
        )

        # Save to database
        self._save_annotation_result(result)

        print(f"\n{'='*60}")
        print("ANNOTATION COMPLETE")
        print(f"{'='*60}")
        print(f"High relevance passages: {relevance_counts['high']}")
        print(f"Medium relevance passages: {relevance_counts['medium']}")
        print(f"Low relevance passages: {relevance_counts['low']}")
        print(f"Annotated PDF: {annotated_pdf_path}")
        print(f"{'='*60}\n")

        return result

    def create_annotated_pdf(
        self,
        pdf_path: str,
        passages: List[AnnotatedPassage],
        questions: List[ResearchElement],
        methodologies: List[ResearchElement],
        findings: List[ResearchElement]
    ) -> str:
        """
        Create a PDF with color-coded highlights and annotations.

        Args:
            pdf_path: Original PDF path
            passages: Annotated passages to highlight
            questions: Research questions to mark
            methodologies: Methodology descriptions to mark
            findings: Key findings to mark

        Returns:
            Path to annotated PDF
        """
        filename = Path(pdf_path).stem
        output_path = self.annotated_pdfs_dir / f"{filename}_annotated.pdf"

        # Open PDF
        doc = fitz.open(pdf_path)

        # Add highlights for passages
        for passage in passages:
            page_num = passage.page - 1

            if page_num < 0 or page_num >= len(doc):
                continue

            page = doc[page_num]

            # Search for text (use first 80 chars for better matching)
            search_text = passage.text[:80].strip()
            text_instances = page.search_for(search_text)

            if text_instances:
                for inst in text_instances:
                    # Add highlight
                    highlight = page.add_highlight_annot(inst)
                    highlight.set_colors(stroke=passage.highlight_color)
                    highlight.update()

                    # Add annotation popup
                    annot = page.add_text_annot(
                        inst.tl,  # Top-left corner
                        passage.annotation_note
                    )
                    annot.set_info(title="Relevance Score", content=passage.annotation_note)
                    annot.update()

        # Add markers for research questions (orange)
        for question in questions[:5]:  # Top 5 only
            if question.page > 0 and question.page <= len(doc):
                page = doc[question.page - 1]
                search_text = question.text[:60].strip()
                instances = page.search_for(search_text)

                if instances:
                    for inst in instances:
                        highlight = page.add_highlight_annot(inst)
                        highlight.set_colors(stroke=self.color_map['question'])
                        highlight.update()

                        annot = page.add_text_annot(inst.tl, "Research Question")
                        annot.update()

        # Save
        doc.save(str(output_path))
        doc.close()

        return str(output_path)

    def batch_annotate_papers(
        self,
        paper_paths: List[str],
        research_interests: str,
        researcher_names: Optional[Dict[str, str]] = None
    ) -> List[BatchAnnotationResult]:
        """
        Batch annotate multiple papers.

        Args:
            paper_paths: List of PDF paths
            research_interests: User's research interests
            researcher_names: Optional mapping of paper path to researcher name

        Returns:
            List of annotation results
        """
        results = []
        researcher_names = researcher_names or {}

        print(f"\n{'#'*60}")
        print(f"BATCH ANNOTATION: {len(paper_paths)} papers")
        print(f"Research interests: {research_interests}")
        print(f"{'#'*60}\n")

        for i, pdf_path in enumerate(paper_paths):
            print(f"\n[{i+1}/{len(paper_paths)}] Processing: {Path(pdf_path).name}")

            researcher_name = researcher_names.get(pdf_path, "")

            try:
                result = self.annotate_paper(
                    pdf_path,
                    research_interests,
                    researcher_name
                )

                if result:
                    results.append(result)

            except Exception as e:
                print(f"Error annotating {pdf_path}: {e}")
                continue

        # Save batch results
        self.annotation_db["batch_results"].append({
            "timestamp": datetime.now().isoformat(),
            "research_interests": research_interests,
            "total_papers": len(paper_paths),
            "successful": len(results),
            "results": [r.paper_id for r in results]
        })
        self._save_annotation_db()

        print(f"\n{'#'*60}")
        print(f"BATCH COMPLETE: {len(results)}/{len(paper_paths)} successful")
        print(f"{'#'*60}\n")

        return results

    def _save_annotation_result(self, result: BatchAnnotationResult):
        """Save individual annotation result to database."""
        result_dict = {
            "paper_id": result.paper_id,
            "paper_title": result.paper_title,
            "paper_path": result.paper_path,
            "researcher_name": result.researcher_name,
            "total_passages": result.total_passages,
            "high_relevance_count": result.high_relevance_count,
            "medium_relevance_count": result.medium_relevance_count,
            "low_relevance_count": result.low_relevance_count,
            "research_questions_count": len(result.research_questions),
            "methodologies_count": len(result.methodologies),
            "findings_count": len(result.findings),
            "annotated_pdf_path": result.annotated_pdf_path,
            "annotation_timestamp": result.annotation_timestamp,
            "best_snippets_count": len(result.best_snippets_for_email)
        }

        self.annotation_db["annotations"][result.paper_id] = result_dict
        self._save_annotation_db()

    def get_annotation_summary(self) -> Dict:
        """Get summary of all annotations."""
        total_papers = len(self.annotation_db["annotations"])
        total_high_rel = sum(a["high_relevance_count"] for a in self.annotation_db["annotations"].values())
        total_passages = sum(a["total_passages"] for a in self.annotation_db["annotations"].values())

        return {
            "total_annotated_papers": total_papers,
            "total_passages_extracted": total_passages,
            "total_high_relevance_passages": total_high_rel,
            "last_updated": self.annotation_db.get("last_updated"),
            "batch_runs": len(self.annotation_db.get("batch_results", []))
        }

    def get_annotation_by_paper_id(self, paper_id: str) -> Optional[Dict]:
        """Retrieve annotation for a specific paper."""
        return self.annotation_db["annotations"].get(paper_id)


if __name__ == "__main__":
    # Test the enhanced annotator
    annotator = EnhancedPDFAnnotator()

    # Test on a single paper
    test_pdf = "/Users/hudsonmitchell-pullman/Desktop/Research/Papers/llms4re.pdf"
    research_interests = "requirements engineering education with large language models and AI tools"

    result = annotator.annotate_paper(
        test_pdf,
        research_interests,
        researcher_name="Dr. Smith"
    )

    if result:
        print("\n=== ANNOTATION RESULTS ===")
        print(f"Paper: {result.paper_title}")
        print(f"Total passages: {result.total_passages}")
        print(f"High relevance: {result.high_relevance_count}")
        print(f"Research questions found: {len(result.research_questions)}")
        print(f"Methodologies found: {len(result.methodologies)}")
        print(f"Key findings found: {len(result.findings)}")
        print(f"\nBest snippets for email: {len(result.best_snippets_for_email)}")

        for i, snippet in enumerate(result.best_snippets_for_email):
            print(f"\n--- Snippet {i+1} ---")
            print(snippet.email_formatted[:200] + "...")
