"""
Usage Examples for PDF Snippet System

Demonstrates various use cases for extracting and formatting
research paper snippets for email outreach.
"""

from pathlib import Path
from pdf_annotator import PDFAnnotator
import json


class SnippetExamples:
    """Collection of usage examples for the snippet system."""

    def __init__(self):
        self.annotator = PDFAnnotator()
        self.papers_dir = Path("/Users/hudsonmitchell-pullman/Desktop/Research/Papers")

    def example_1_initial_outreach(self):
        """
        Example 1: Generate snippets for initial outreach email
        to a researcher whose work is related to yours.
        """
        print("\n" + "=" * 80)
        print("EXAMPLE 1: Initial Outreach Email")
        print("=" * 80)

        paper_path = self.papers_dir / "llms4re.pdf"

        result = self.annotator.generate_email_snippets(
            pdf_path=str(paper_path),
            researcher_name="Dr. Sarah Chen",
            email_context="initial outreach - interested in collaboration",
            user_research_topic="AI-assisted requirements engineering in educational contexts",
            top_k=2
        )

        print("\nGenerated Email Snippets:")
        print("-" * 80)

        for i, snippet in enumerate(result["snippets"], 1):
            print(f"\nSnippet {i}:")
            print(snippet["email_formatted"])
            print()

        print("\nHow to use in email:")
        print("-" * 80)
        print("""
Dear Dr. Chen,

I recently read your paper on [topic] and found it highly relevant to my
research on AI-assisted requirements engineering in educational contexts.

{INSERT SNIPPET 1 HERE}

{INSERT SNIPPET 2 HERE}

I would be interested in discussing potential collaboration opportunities.

Best regards,
[Your name]
        """)

    def example_2_paper_discussion(self):
        """
        Example 2: Prepare snippets for discussing a specific
        aspect of a paper with the author.
        """
        print("\n" + "=" * 80)
        print("EXAMPLE 2: Paper Discussion - Specific Questions")
        print("=" * 80)

        paper_path = self.papers_dir / "clarifyGPT.pdf"

        # Extract passages about a specific topic
        snippets = self.annotator.extract_key_passages(
            pdf_path=str(paper_path),
            query="natural language processing requirements clarification methodology",
            top_k=3,
            context_sentences=1
        )

        print(f"\nFound {len(snippets)} relevant passages about methodology:")
        print("-" * 80)

        for i, snippet in enumerate(snippets, 1):
            print(f"\nPassage {i} (Page {snippet.page}, Type: {snippet.type}):")
            print(f"Score: {snippet.relevance_score:.3f}")
            print(f"\nContext before: ...{snippet.context_before[-100:]}" if snippet.context_before else "")
            print(f"\nMain passage: {snippet.text}")
            print(f"\nContext after: {snippet.context_after[:100]}..." if snippet.context_after else "")
            print("-" * 80)

        print("\nHow to use for questions:")
        print("""
Dear Professor [Name],

I have a question about the methodology described in your paper.
Specifically, regarding this passage on page {page}:

    "{snippet_text}"

Could you elaborate on [specific question]?

Thank you,
[Your name]
        """)

    def example_3_literature_review(self):
        """
        Example 3: Extract key findings from multiple papers
        for literature review.
        """
        print("\n" + "=" * 80)
        print("EXAMPLE 3: Literature Review - Key Findings")
        print("=" * 80)

        papers = ["llms4re.pdf", "clarifyGPT.pdf", "endUserSoftwareEngineering.pdf"]
        query = "requirements engineering software development"

        all_findings = []

        for paper in papers:
            paper_path = self.papers_dir / paper

            if not paper_path.exists():
                continue

            print(f"\nProcessing: {paper}")

            snippets = self.annotator.extract_key_passages(
                pdf_path=str(paper_path),
                query=query,
                top_k=2
            )

            # Filter for key findings
            findings = [s for s in snippets if "finding" in s.type.lower()]

            all_findings.extend([
                {
                    "paper": paper,
                    "snippet": s
                }
                for s in findings
            ])

        print(f"\n\nCollected {len(all_findings)} key findings across {len(papers)} papers")
        print("-" * 80)

        for i, finding in enumerate(all_findings, 1):
            snippet = finding["snippet"]
            print(f"\n{i}. From {finding['paper']} (Page {snippet.page}):")
            print(f"   {snippet.text[:200]}...")

    def example_4_collaboration_proposal(self):
        """
        Example 4: Generate snippets highlighting research gaps
        for collaboration proposal.
        """
        print("\n" + "=" * 80)
        print("EXAMPLE 4: Collaboration Proposal - Research Gaps")
        print("=" * 80)

        paper_path = self.papers_dir / "llms4re.pdf"

        # Look specifically for research gaps
        snippets = self.annotator.extract_key_passages(
            pdf_path=str(paper_path),
            query="research gap limitation future work unexplored",
            top_k=4
        )

        # Filter for gap-related passages
        gaps = [s for s in snippets if "gap" in s.type.lower() or "future" in s.type.lower()]

        print(f"\nFound {len(gaps)} passages about research gaps/future work:")
        print("-" * 80)

        for i, gap in enumerate(gaps, 1):
            print(f"\n{i}. {gap.email_formatted}")

        print("\n\nCollaboration Proposal Template:")
        print("-" * 80)
        print("""
Dear Dr. [Name],

I've been following your excellent work on [topic]. In your recent paper,
you identified several important areas for future research:

{INSERT GAP SNIPPETS HERE}

My research group has been working on [your research], which could
directly address some of these gaps. I believe there could be strong
synergies between our approaches.

Would you be interested in exploring a potential collaboration?

Best regards,
[Your name]
        """)

    def example_5_annotated_reading(self):
        """
        Example 5: Create an annotated PDF for focused reading
        with color-coded highlights.
        """
        print("\n" + "=" * 80)
        print("EXAMPLE 5: Annotated PDF for Reading")
        print("=" * 80)

        paper_path = self.papers_dir / "llms4re.pdf"

        # Extract diverse passage types
        snippets = self.annotator.extract_key_passages(
            pdf_path=str(paper_path),
            query="requirements engineering LLM methodology findings",
            top_k=8
        )

        print(f"\nCreating annotated PDF with {len(snippets)} highlights")
        print("Color coding:")
        print("  - Yellow: Key Findings")
        print("  - Cyan: Methodology")
        print("  - Orange: Research Gaps")
        print("  - Light Green: Future Work")
        print("  - Light Blue: Related Work")

        annotated_path = self.annotator.highlight_passage_in_pdf(
            pdf_path=str(paper_path),
            snippets=snippets
        )

        print(f"\nAnnotated PDF created: {annotated_path}")

        # Show breakdown by type
        type_counts = {}
        for snippet in snippets:
            type_counts[snippet.type] = type_counts.get(snippet.type, 0) + 1

        print("\nHighlight breakdown:")
        for ptype, count in sorted(type_counts.items()):
            print(f"  {ptype}: {count}")

    def example_6_batch_processing(self):
        """
        Example 6: Batch process multiple papers and build
        a comprehensive snippet library.
        """
        print("\n" + "=" * 80)
        print("EXAMPLE 6: Batch Processing for Snippet Library")
        print("=" * 80)

        papers = list(self.papers_dir.glob("*.pdf"))[:5]  # Process first 5
        query = "requirements engineering software development"

        print(f"\nProcessing {len(papers)} papers...")
        print("-" * 80)

        for i, paper_path in enumerate(papers, 1):
            print(f"\n{i}. {paper_path.name}")

            try:
                snippets = self.annotator.extract_key_passages(
                    pdf_path=str(paper_path),
                    query=query,
                    top_k=3
                )

                self.annotator.save_snippets_to_library(
                    str(paper_path),
                    snippets,
                    query
                )

                print(f"   ✓ Extracted and saved {len(snippets)} snippets")

            except Exception as e:
                print(f"   ✗ Error: {str(e)}")

        # Show library stats
        library = self.annotator.snippet_library

        print("\n\nSnippet Library Statistics:")
        print("-" * 80)
        print(f"Total papers indexed: {len(library)}")

        total_snippets = sum(
            len(query_data.get("snippets", []))
            for paper_data in library.values()
            for query_data in paper_data.get("queries", {}).values()
        )
        print(f"Total snippets stored: {total_snippets}")

    def example_7_context_aware_snippets(self):
        """
        Example 7: Generate different snippets for different
        email contexts from the same paper.
        """
        print("\n" + "=" * 80)
        print("EXAMPLE 7: Context-Aware Snippet Generation")
        print("=" * 80)

        paper_path = self.papers_dir / "llms4re.pdf"

        contexts = [
            {
                "name": "Initial Outreach",
                "context": "introducing myself and my research interests",
                "topic": "educational applications of LLMs in requirements engineering"
            },
            {
                "name": "Collaboration Proposal",
                "context": "proposing joint research project",
                "topic": "developing AI tools for requirements elicitation"
            },
            {
                "name": "Conference Follow-up",
                "context": "following up after meeting at conference",
                "topic": "discussing methodology and potential extensions"
            }
        ]

        for ctx in contexts:
            print(f"\n\nContext: {ctx['name']}")
            print("-" * 80)

            result = self.annotator.generate_email_snippets(
                pdf_path=str(paper_path),
                researcher_name="Dr. Alex Johnson",
                email_context=ctx["context"],
                user_research_topic=ctx["topic"],
                top_k=2
            )

            print(f"\nGenerated {len(result['snippets'])} snippets:")

            for i, snippet in enumerate(result["snippets"], 1):
                print(f"\n  Snippet {i} ({snippet['type']}):")
                lines = snippet["email_formatted"].split('\n')
                for line in lines[:3]:  # Show first 3 lines
                    print(f"    {line}")


def main():
    """Run all examples."""
    examples = SnippetExamples()

    print("=" * 80)
    print("PDF SNIPPET SYSTEM - USAGE EXAMPLES")
    print("=" * 80)

    examples.example_1_initial_outreach()
    examples.example_2_paper_discussion()
    examples.example_3_literature_review()
    examples.example_4_collaboration_proposal()
    examples.example_5_annotated_reading()
    examples.example_6_batch_processing()
    examples.example_7_context_aware_snippets()

    print("\n\n" + "=" * 80)
    print("EXAMPLES COMPLETE")
    print("=" * 80)
    print("\nFor more information, see:")
    print("  - pdf_annotator.py: Core functionality")
    print("  - snippet_api.py: REST API server")
    print("  - test_snippet_system.py: Test suite")
    print("=" * 80)


if __name__ == "__main__":
    main()
