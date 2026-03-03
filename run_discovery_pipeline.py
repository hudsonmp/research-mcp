#!/usr/bin/env python3
"""
Complete Research Discovery Pipeline Orchestrator

Runs the full 6-step pipeline:
1. Discover and vectorize Google Docs notes (via MCP)
2. Find papers matching each note
3. Extract and rank authors by alignment
4. Discover PhD students for top authors
5. Verify student alignment via research profiles
6. Build collaboration graph

Usage:
    python run_discovery_pipeline.py --google-docs  # Fetch from Google Drive MCP
    python run_discovery_pipeline.py --skip-docs    # Use existing notes DB
"""

import json
import argparse
from pathlib import Path
from datetime import datetime
import sys

# Import pipeline components
from notes_vectorizer import NotesVectorizer
from author_discovery import AuthorDiscovery
from phd_student_discovery import discover_phd_students
from alignment_verifier import AlignmentVerifier
from collaboration_graph_builder import CollaborationGraphBuilder


class ResearchDiscoveryPipeline:
    """
    Orchestrates the complete research discovery pipeline.
    """

    def __init__(self, output_dir: str = "/Users/hudsonmitchell-pullman/research-mcp/citation_data"):
        """
        Initialize pipeline.

        Args:
            output_dir: Directory to save all outputs
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.results = {
            "pipeline_start": datetime.now().isoformat(),
            "steps_completed": []
        }

    def step1_vectorize_notes(
        self,
        google_docs_data: list = None,
        use_test_data: bool = False
    ):
        """
        Step 1: Vectorize Google Docs notes.

        Args:
            google_docs_data: List of Google Docs from MCP
            use_test_data: Use test data instead of real docs
        """
        print("\n" + "=" * 60)
        print("STEP 1: VECTORIZE GOOGLE DOCS NOTES")
        print("=" * 60)

        vectorizer = NotesVectorizer()

        if use_test_data:
            print("\nUsing test data...")
            test_notes = [
                {
                    "doc_id": "test_note_1",
                    "title": "AI in Software Engineering Education",
                    "content": """
                    Exploring how AI and LLMs can support requirement engineering pedagogy.
                    Key interests: educational scaffolding, learning analytics, developer tools.
                    Need to find collaborators working on CS education and SE tools.
                    """,
                    "url": "https://docs.google.com/document/d/test1"
                },
                {
                    "doc_id": "test_note_2",
                    "title": "Human-Computer Interaction Research",
                    "content": """
                    Interested in HCI for software development environments.
                    Focus areas: usability of programming tools, interaction design,
                    developer productivity. Looking for researchers in this space.
                    """,
                    "url": "https://docs.google.com/document/d/test2"
                }
            ]
            google_docs_data = test_notes

        if not google_docs_data:
            print("ERROR: No Google Docs provided. Use --google-docs or --test-data")
            return False

        # Add each doc to vector store
        total_chunks = 0
        for doc in google_docs_data:
            chunks = vectorizer.add_google_doc(
                doc_id=doc.get("doc_id", doc.get("id")),
                title=doc.get("title", doc.get("name")),
                content=doc.get("content", ""),
                url=doc.get("url", ""),
                metadata=doc.get("metadata", {})
            )
            total_chunks += chunks

        # Get stats
        stats = vectorizer.get_stats()

        self.results["step1_notes"] = {
            "status": "completed",
            "total_notes": stats["total_notes"],
            "total_chunks": stats["total_chunks"],
            "completed_at": datetime.now().isoformat()
        }

        print(f"\nStep 1 complete: {stats['total_notes']} notes indexed")
        return True

    def step2_discover_authors(self, top_k_papers: int = 10, min_similarity: float = 0.3):
        """
        Step 2: Discover authors aligned with notes.

        Args:
            top_k_papers: Papers to match per note
            min_similarity: Minimum similarity threshold
        """
        print("\n" + "=" * 60)
        print("STEP 2: DISCOVER ALIGNED AUTHORS")
        print("=" * 60)

        discovery = AuthorDiscovery()

        results = discovery.discover_aligned_authors(
            top_k_papers_per_note=top_k_papers,
            min_similarity=min_similarity
        )

        # Save results
        output_path = self.output_dir / "aligned_authors.json"
        discovery.save_results(results, str(output_path))

        self.results["step2_authors"] = {
            "status": "completed",
            "total_authors": results["total_authors"],
            "output_file": str(output_path),
            "completed_at": datetime.now().isoformat()
        }

        print(f"\nStep 2 complete: {results['total_authors']} authors discovered")
        return results

    def step3_discover_phd_students(self, author_results: dict, top_n_authors: int = 30):
        """
        Step 3: Discover PhD students for top authors.

        Args:
            author_results: Results from step 2
            top_n_authors: Number of top authors to process
        """
        print("\n" + "=" * 60)
        print("STEP 3: DISCOVER PHD STUDENTS")
        print("=" * 60)

        top_authors = author_results["ranked_authors"][:top_n_authors]

        print(f"\nProcessing top {len(top_authors)} authors...")

        all_students = []
        advisor_data = []

        for i, author in enumerate(top_authors, 1):
            author_name = author["name"]
            print(f"\n[{i}/{len(top_authors)}] {author_name}")

            try:
                result = discover_phd_students(author_name)

                if result.get("students"):
                    # Add advisor info to each student
                    for student in result["students"]:
                        student["advisor_name"] = author_name
                        student["advisor_weighted_score"] = author["weighted_score"]

                    all_students.extend(result["students"])
                    advisor_data.append(result)

            except Exception as e:
                print(f"  Error processing {author_name}: {e}")
                continue

        # Save results
        output_data = {
            "total_advisors": len(advisor_data),
            "total_students": len(all_students),
            "advisors": advisor_data,
            "discovered_at": datetime.now().isoformat()
        }

        output_path = self.output_dir / "phd_students_discovered.json"
        with open(output_path, 'w') as f:
            json.dump(output_data, f, indent=2)

        self.results["step3_students"] = {
            "status": "completed",
            "total_students": len(all_students),
            "total_advisors": len(advisor_data),
            "output_file": str(output_path),
            "completed_at": datetime.now().isoformat()
        }

        print(f"\nStep 3 complete: {len(all_students)} students discovered")
        return output_data

    def step4_verify_alignment(self, students_data: dict, min_alignment: float = 0.5):
        """
        Step 4: Verify research alignment for students.

        Args:
            students_data: Results from step 3
            min_alignment: Minimum alignment threshold
        """
        print("\n" + "=" * 60)
        print("STEP 4: VERIFY STUDENT ALIGNMENT")
        print("=" * 60)

        # Extract all students
        all_students = []
        for advisor_data in students_data.get("advisors", []):
            students = advisor_data.get("students", [])
            all_students.extend(students)

        print(f"\nVerifying {len(all_students)} students...")

        verifier = AlignmentVerifier()
        results = verifier.verify_students_batch(
            all_students,
            min_alignment=min_alignment
        )

        # Save results
        output_path = self.output_dir / "verified_students.json"
        verifier.save_results(results, str(output_path))

        self.results["step4_verification"] = {
            "status": "completed",
            "total_verified": results["total_students"],
            "high_alignment_count": results["high_alignment_count"],
            "output_file": str(output_path),
            "completed_at": datetime.now().isoformat()
        }

        print(f"\nStep 4 complete: {results['high_alignment_count']} high-alignment students")
        return results

    def step5_build_graph(self, author_results: dict, verification_results: dict):
        """
        Step 5: Build collaboration graph.

        Args:
            author_results: Results from step 2
            verification_results: Results from step 4
        """
        print("\n" + "=" * 60)
        print("STEP 5: BUILD COLLABORATION GRAPH")
        print("=" * 60)

        # Mock notes data (would come from notes DB in full implementation)
        notes_data = {
            "total_notes": author_results.get("total_notes", 0)
        }

        builder = CollaborationGraphBuilder()
        graph = builder.build_graph(
            notes_data,
            author_results,
            verification_results
        )

        # Save graph
        output_path = self.output_dir.parent / "collaboration_graph.json"
        builder.save_graph(graph, str(output_path))

        self.results["step5_graph"] = {
            "status": "completed",
            "total_nodes": graph["metadata"]["total_nodes"],
            "total_edges": graph["metadata"]["total_edges"],
            "output_file": str(output_path),
            "completed_at": datetime.now().isoformat()
        }

        print(f"\nStep 5 complete: Graph with {graph['metadata']['total_nodes']} nodes")
        return graph

    def save_pipeline_summary(self):
        """Save complete pipeline summary."""
        self.results["pipeline_end"] = datetime.now().isoformat()

        summary_path = self.output_dir / "pipeline_summary.json"
        with open(summary_path, 'w') as f:
            json.dump(self.results, f, indent=2)

        print("\n" + "=" * 60)
        print("PIPELINE COMPLETE")
        print("=" * 60)
        print(f"\nSummary saved to: {summary_path}")
        print("\nKey outputs:")
        for step, data in self.results.items():
            if isinstance(data, dict) and "output_file" in data:
                print(f"  - {data['output_file']}")

    def run_full_pipeline(
        self,
        google_docs_data: list = None,
        use_test_data: bool = False,
        top_n_authors: int = 30,
        min_alignment: float = 0.5
    ):
        """
        Run the complete pipeline.

        Args:
            google_docs_data: Google Docs from MCP
            use_test_data: Use test data
            top_n_authors: Number of top authors to process
            min_alignment: Alignment threshold
        """
        print("\n" + "=" * 60)
        print("RESEARCH DISCOVERY PIPELINE")
        print("=" * 60)
        print(f"Started at: {self.results['pipeline_start']}")

        try:
            # Step 1: Vectorize notes
            if not self.step1_vectorize_notes(google_docs_data, use_test_data):
                return False

            # Step 2: Discover authors
            author_results = self.step2_discover_authors()

            # Step 3: Discover PhD students
            students_data = self.step3_discover_phd_students(
                author_results,
                top_n_authors=top_n_authors
            )

            # Step 4: Verify alignment
            verification_results = self.step4_verify_alignment(
                students_data,
                min_alignment=min_alignment
            )

            # Step 5: Build graph
            graph = self.step5_build_graph(author_results, verification_results)

            # Save summary
            self.save_pipeline_summary()

            return True

        except Exception as e:
            print(f"\nPIPELINE ERROR: {e}")
            import traceback
            traceback.print_exc()
            return False


def main():
    """Run pipeline with command-line arguments."""
    parser = argparse.ArgumentParser(description="Research Discovery Pipeline")
    parser.add_argument(
        "--google-docs",
        action="store_true",
        help="Fetch Google Docs via MCP (requires MCP setup)"
    )
    parser.add_argument(
        "--test-data",
        action="store_true",
        help="Use test data instead of real Google Docs"
    )
    parser.add_argument(
        "--skip-docs",
        action="store_true",
        help="Skip note vectorization (use existing notes DB)"
    )
    parser.add_argument(
        "--top-authors",
        type=int,
        default=30,
        help="Number of top authors to process (default: 30)"
    )
    parser.add_argument(
        "--min-alignment",
        type=float,
        default=0.5,
        help="Minimum alignment score threshold (default: 0.5)"
    )

    args = parser.parse_args()

    # Initialize pipeline
    pipeline = ResearchDiscoveryPipeline()

    # Determine docs source
    google_docs_data = None

    if args.google_docs:
        print("Google Drive MCP integration would go here")
        print("For now, please use --test-data or --skip-docs")
        return

    if args.skip_docs:
        print("Skipping note vectorization, using existing notes DB...")
        # Jump to step 2
        discovery = AuthorDiscovery()
        author_results = discovery.discover_aligned_authors()

        output_path = pipeline.output_dir / "aligned_authors.json"
        discovery.save_results(author_results, str(output_path))

        students_data = pipeline.step3_discover_phd_students(
            author_results,
            top_n_authors=args.top_authors
        )

        verification_results = pipeline.step4_verify_alignment(
            students_data,
            min_alignment=args.min_alignment
        )

        graph = pipeline.step5_build_graph(author_results, verification_results)

        pipeline.save_pipeline_summary()

    else:
        # Run full pipeline
        pipeline.run_full_pipeline(
            google_docs_data=google_docs_data,
            use_test_data=args.test_data,
            top_n_authors=args.top_authors,
            min_alignment=args.min_alignment
        )


if __name__ == "__main__":
    main()
