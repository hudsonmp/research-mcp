"""
Batch Annotation Script for Top Researcher Papers

This script automatically annotates papers from top researchers
based on semantic ranking and research alignment.
"""

import json
from pathlib import Path
from typing import List, Dict
import glob

from enhanced_pdf_annotator import EnhancedPDFAnnotator


def load_top_researchers(limit: int = 20) -> List[Dict]:
    """Load top researchers from semantic ranking."""
    ranking_file = Path("/Users/hudsonmitchell-pullman/research-mcp/citation_data/semantic_ranked_researchers_v2.json")

    if not ranking_file.exists():
        # Fallback
        ranking_file = Path("/Users/hudsonmitchell-pullman/research-mcp/citation_data/enriched_researchers.json")

    if not ranking_file.exists():
        print("Error: No researcher ranking file found")
        return []

    with open(ranking_file, 'r') as f:
        data = json.load(f)

    researchers = data.get("researchers", data.get("enriched_researchers", []))

    return researchers[:limit]


def find_papers_for_researcher(researcher_name: str, papers_dir: str) -> List[str]:
    """
    Find papers associated with a researcher.

    Args:
        researcher_name: Name of the researcher
        papers_dir: Directory containing papers

    Returns:
        List of paper paths
    """
    # For this demo, we'll use all papers in the directory
    # In a real system, you'd match papers to researchers via metadata
    papers_dir_path = Path(papers_dir)

    if not papers_dir_path.exists():
        return []

    # Get all PDFs
    pdf_files = list(papers_dir_path.glob("*.pdf"))

    # Limit to a reasonable number per researcher
    return [str(p) for p in pdf_files[:3]]


def batch_annotate_top_researchers(
    research_interests: str,
    top_n_researchers: int = 10,
    papers_dir: str = "/Users/hudsonmitchell-pullman/Desktop/Research/Papers"
):
    """
    Batch annotate papers from top researchers.

    Args:
        research_interests: User's research interests
        top_n_researchers: Number of top researchers to process
        papers_dir: Directory containing papers
    """
    print("="*70)
    print("BATCH ANNOTATION FOR TOP RESEARCHERS")
    print("="*70)

    # Initialize annotator
    annotator = EnhancedPDFAnnotator()

    # Load top researchers
    print(f"\nLoading top {top_n_researchers} researchers...")
    researchers = load_top_researchers(limit=top_n_researchers)

    if not researchers:
        print("Error: No researchers found")
        return

    print(f"Found {len(researchers)} researchers")

    # Collect all papers
    all_papers = []
    researcher_map = {}

    print("\nFinding papers for each researcher...")
    for researcher in researchers:
        name = researcher.get("name", "Unknown")
        print(f"  - {name}")

        papers = find_papers_for_researcher(name, papers_dir)

        for paper in papers:
            all_papers.append(paper)
            researcher_map[paper] = name

        print(f"    Found {len(papers)} papers")

    if not all_papers:
        print("\nError: No papers found")
        return

    print(f"\nTotal papers to annotate: {len(all_papers)}")
    print(f"Research interests: {research_interests}")

    # Batch annotate
    results = annotator.batch_annotate_papers(
        all_papers,
        research_interests,
        researcher_map
    )

    # Print summary
    print("\n" + "="*70)
    print("ANNOTATION SUMMARY")
    print("="*70)

    total_high_rel = sum(r.high_relevance_count for r in results)
    total_passages = sum(r.total_passages for r in results)

    print(f"\nPapers annotated: {len(results)}")
    print(f"Total passages extracted: {total_passages}")
    print(f"High relevance passages: {total_high_rel}")

    # Top papers by relevance
    results_sorted = sorted(results, key=lambda r: r.high_relevance_count, reverse=True)

    print("\n" + "-"*70)
    print("TOP 10 PAPERS BY RELEVANCE")
    print("-"*70)

    for i, result in enumerate(results_sorted[:10]):
        print(f"\n{i+1}. {result.paper_title}")
        print(f"   Researcher: {result.researcher_name}")
        print(f"   High relevance passages: {result.high_relevance_count}")
        print(f"   Research questions: {len(result.research_questions)}")
        print(f"   Key findings: {len(result.findings)}")
        print(f"   Annotated PDF: {Path(result.annotated_pdf_path).name}")

    # Save summary report
    report_path = Path("/Users/hudsonmitchell-pullman/research-mcp/annotation_report.json")
    report_data = {
        "research_interests": research_interests,
        "total_researchers": len(researchers),
        "total_papers": len(results),
        "total_passages": total_passages,
        "total_high_relevance": total_high_rel,
        "top_papers": [
            {
                "paper_id": r.paper_id,
                "paper_title": r.paper_title,
                "researcher_name": r.researcher_name,
                "high_relevance_count": r.high_relevance_count,
                "annotated_pdf_path": r.annotated_pdf_path
            }
            for r in results_sorted[:20]
        ]
    }

    with open(report_path, 'w') as f:
        json.dump(report_data, f, indent=2)

    print(f"\n\nReport saved to: {report_path}")
    print(f"\nAnnotation database: {annotator.annotation_db_path}")
    print("\n" + "="*70)


def annotate_specific_papers(
    paper_paths: List[str],
    research_interests: str
):
    """
    Annotate specific papers.

    Args:
        paper_paths: List of paper paths
        research_interests: Research interests for relevance scoring
    """
    annotator = EnhancedPDFAnnotator()

    print(f"\nAnnotating {len(paper_paths)} papers...")
    print(f"Research interests: {research_interests}\n")

    results = annotator.batch_annotate_papers(
        paper_paths,
        research_interests
    )

    print(f"\nComplete! Annotated {len(results)} papers")

    return results


if __name__ == "__main__":
    # Example 1: Batch annotate from top researchers
    research_interests = """
    Requirements engineering education, AI-assisted learning,
    large language models in software engineering,
    computing education research, pedagogical approaches
    """

    batch_annotate_top_researchers(
        research_interests=research_interests,
        top_n_researchers=5
    )

    # Example 2: Annotate specific papers
    # specific_papers = [
    #     "/Users/hudsonmitchell-pullman/Desktop/Research/Papers/llms4re.pdf",
    #     "/Users/hudsonmitchell-pullman/Desktop/Research/Papers/clarifyGPT.pdf"
    # ]
    #
    # annotate_specific_papers(
    #     specific_papers,
    #     research_interests
    # )
