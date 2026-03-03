#!/usr/bin/env python3
"""
Command-Line Interface for PDF Snippet System

Provides easy command-line access to snippet extraction and email formatting.
"""

import argparse
import sys
import json
from pathlib import Path
from pdf_annotator import PDFAnnotator


def extract_command(args):
    """Extract key passages from a paper."""
    annotator = PDFAnnotator()

    paper_path = args.paper
    if not Path(paper_path).exists():
        # Try in default papers directory
        default_dir = Path("/Users/hudsonmitchell-pullman/Desktop/Research/Papers")
        paper_path = default_dir / args.paper
        if not paper_path.exists():
            paper_path = default_dir / f"{args.paper}.pdf"

    if not Path(paper_path).exists():
        print(f"Error: Paper not found: {args.paper}")
        sys.exit(1)

    print(f"Extracting passages from: {paper_path.name}")
    print(f"Query: {args.query}")
    print(f"Top {args.top_k} results\n")

    snippets = annotator.extract_key_passages(
        pdf_path=str(paper_path),
        query=args.query,
        top_k=args.top_k,
        context_sentences=args.context
    )

    if args.format == "text":
        for i, snippet in enumerate(snippets, 1):
            print(f"\n{'='*80}")
            print(f"Passage {i}")
            print(f"{'='*80}")
            print(f"Page: {snippet.page}")
            print(f"Type: {snippet.type}")
            print(f"Relevance: {snippet.relevance_score:.3f}")
            print(f"\n{snippet.text}")

            if args.show_context:
                if snippet.context_before:
                    print(f"\nContext before: ...{snippet.context_before[-150:]}")
                if snippet.context_after:
                    print(f"Context after: {snippet.context_after[:150]}...")

    elif args.format == "email":
        print("\nEmail-formatted snippets:\n")
        for i, snippet in enumerate(snippets, 1):
            print(f"\n{snippet.email_formatted}\n")
            print("-" * 80)

    elif args.format == "json":
        output = [
            {
                "text": s.text,
                "page": s.page,
                "type": s.type,
                "relevance_score": s.relevance_score,
                "context_before": s.context_before,
                "context_after": s.context_after
            }
            for s in snippets
        ]
        print(json.dumps(output, indent=2))

    # Save to library if requested
    if args.save:
        annotator.save_snippets_to_library(str(paper_path), snippets, args.query)
        print(f"\n✓ Saved {len(snippets)} snippets to library")


def generate_command(args):
    """Generate email snippets for outreach."""
    annotator = PDFAnnotator()

    paper_path = args.paper
    if not Path(paper_path).exists():
        default_dir = Path("/Users/hudsonmitchell-pullman/Desktop/Research/Papers")
        paper_path = default_dir / args.paper
        if not paper_path.exists():
            paper_path = default_dir / f"{args.paper}.pdf"

    if not Path(paper_path).exists():
        print(f"Error: Paper not found: {args.paper}")
        sys.exit(1)

    print(f"Generating email snippets for: {paper_path.name}")
    print(f"Researcher: {args.researcher}")
    print(f"Context: {args.context}")
    print(f"User research: {args.research}\n")

    result = annotator.generate_email_snippets(
        pdf_path=str(paper_path),
        researcher_name=args.researcher,
        email_context=args.context,
        user_research_topic=args.research,
        top_k=args.top_k
    )

    print(f"\nGenerated {len(result['snippets'])} snippets:\n")
    print("="*80)

    for i, snippet in enumerate(result['snippets'], 1):
        print(f"\nSNIPPET {i}")
        print("-"*80)
        print(snippet['email_formatted'])
        print()

    print("="*80)
    print("\nEmail Template:\n")
    print(f"Dear {args.researcher},\n")
    print("I recently read your paper and found it highly relevant to my research.\n")
    print("[INSERT SNIPPETS HERE]\n")
    print("I would be interested in discussing this further.\n")
    print("Best regards,")
    print("[Your name]")


def annotate_command(args):
    """Create annotated PDF with highlights."""
    annotator = PDFAnnotator()

    paper_path = args.paper
    if not Path(paper_path).exists():
        default_dir = Path("/Users/hudsonmitchell-pullman/Desktop/Research/Papers")
        paper_path = default_dir / args.paper
        if not paper_path.exists():
            paper_path = default_dir / f"{args.paper}.pdf"

    if not Path(paper_path).exists():
        print(f"Error: Paper not found: {args.paper}")
        sys.exit(1)

    print(f"Creating annotated PDF: {paper_path.name}")
    print(f"Query: {args.query}")
    print(f"Highlights: {args.top_k}\n")

    # Extract passages
    snippets = annotator.extract_key_passages(
        pdf_path=str(paper_path),
        query=args.query,
        top_k=args.top_k
    )

    # Create annotated PDF
    output_path = annotator.highlight_passage_in_pdf(
        pdf_path=str(paper_path),
        snippets=snippets,
        output_path=args.output
    )

    print(f"\n✓ Created annotated PDF: {output_path}")
    print(f"  Highlights: {len(snippets)}")

    # Show highlight breakdown
    type_counts = {}
    for snippet in snippets:
        type_counts[snippet.type] = type_counts.get(snippet.type, 0) + 1

    print("\nHighlight types:")
    for ptype, count in sorted(type_counts.items()):
        print(f"  - {ptype}: {count}")


def library_command(args):
    """Query snippet library."""
    annotator = PDFAnnotator()

    if args.action == "list":
        library = annotator.snippet_library
        print(f"\nSnippet Library: {len(library)} papers\n")

        for paper_id, data in library.items():
            queries = data.get("queries", {})
            total_snippets = sum(len(q.get("snippets", [])) for q in queries.values())

            print(f"  {paper_id}")
            print(f"    Queries: {len(queries)}")
            print(f"    Snippets: {total_snippets}")

    elif args.action == "get":
        if not args.paper:
            print("Error: --paper required for 'get' action")
            sys.exit(1)

        paper_id = Path(args.paper).stem
        snippets = annotator.get_snippets_from_library(paper_id, args.query)

        print(f"\nRetrieved {len(snippets)} snippets for {paper_id}\n")

        for i, snippet in enumerate(snippets, 1):
            print(f"\n{i}. {snippet.get('type', 'unknown')} (page {snippet.get('page', '?')})")
            print(f"   Score: {snippet.get('relevance_score', 0):.3f}")
            print(f"   Text: {snippet.get('text', '')[:100]}...")

    elif args.action == "stats":
        library = annotator.snippet_library

        total_papers = len(library)
        total_queries = sum(len(data.get("queries", {})) for data in library.values())
        total_snippets = sum(
            len(query_data.get("snippets", []))
            for paper_data in library.values()
            for query_data in paper_data.get("queries", {}).values()
        )

        print("\nSnippet Library Statistics:")
        print(f"  Papers indexed: {total_papers}")
        print(f"  Unique queries: {total_queries}")
        print(f"  Total snippets: {total_snippets}")


def main():
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        description="PDF Snippet Extraction and Email Formatting Tool",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Extract passages
  snippet_cli.py extract llms4re.pdf "requirements engineering" --top-k 5

  # Generate email snippets
  snippet_cli.py generate llms4re.pdf --researcher "Dr. Smith" \\
    --context "initial outreach" --research "AI in RE"

  # Create annotated PDF
  snippet_cli.py annotate llms4re.pdf "methodology findings" --top-k 8

  # Query library
  snippet_cli.py library list
  snippet_cli.py library get --paper llms4re
        """
    )

    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # Extract command
    extract_parser = subparsers.add_parser("extract", help="Extract key passages")
    extract_parser.add_argument("paper", help="Path to PDF or paper name")
    extract_parser.add_argument("query", help="Search query")
    extract_parser.add_argument("--top-k", type=int, default=5, help="Number of results")
    extract_parser.add_argument("--context", type=int, default=2, help="Context sentences")
    extract_parser.add_argument("--format", choices=["text", "email", "json"], default="text")
    extract_parser.add_argument("--show-context", action="store_true", help="Show context")
    extract_parser.add_argument("--save", action="store_true", help="Save to library")

    # Generate command
    generate_parser = subparsers.add_parser("generate", help="Generate email snippets")
    generate_parser.add_argument("paper", help="Path to PDF or paper name")
    generate_parser.add_argument("--researcher", required=True, help="Researcher name")
    generate_parser.add_argument("--context", required=True, help="Email context")
    generate_parser.add_argument("--research", required=True, help="Your research topic")
    generate_parser.add_argument("--top-k", type=int, default=3, help="Number of snippets")

    # Annotate command
    annotate_parser = subparsers.add_parser("annotate", help="Create annotated PDF")
    annotate_parser.add_argument("paper", help="Path to PDF or paper name")
    annotate_parser.add_argument("query", help="Search query")
    annotate_parser.add_argument("--top-k", type=int, default=5, help="Number of highlights")
    annotate_parser.add_argument("--output", help="Output path")

    # Library command
    library_parser = subparsers.add_parser("library", help="Query snippet library")
    library_parser.add_argument("action", choices=["list", "get", "stats"])
    library_parser.add_argument("--paper", help="Paper ID")
    library_parser.add_argument("--query", help="Specific query")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    # Route to appropriate command
    if args.command == "extract":
        extract_command(args)
    elif args.command == "generate":
        generate_command(args)
    elif args.command == "annotate":
        annotate_command(args)
    elif args.command == "library":
        library_command(args)


if __name__ == "__main__":
    main()
