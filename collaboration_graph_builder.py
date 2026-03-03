#!/usr/bin/env python3
"""
Collaboration Graph Builder

Creates a network graph showing relationships between:
- User's research interests (from notes)
- Aligned papers
- Authors
- PhD students
- Research areas

Outputs JSON graph with nodes and edges for visualization.
"""

import json
from pathlib import Path
from typing import Dict, List, Set
from datetime import datetime
from collections import defaultdict


class CollaborationGraphBuilder:
    """
    Builds a collaboration network graph from discovery pipeline results.
    """

    def __init__(self):
        """Initialize graph builder."""
        self.nodes = []
        self.edges = []
        self.node_ids = set()

    def add_node(
        self,
        node_id: str,
        node_type: str,
        label: str,
        metadata: Dict = None
    ):
        """
        Add a node to the graph.

        Args:
            node_id: Unique identifier
            node_type: Type (user, note, paper, author, student, topic)
            label: Display label
            metadata: Additional metadata
        """
        if node_id in self.node_ids:
            return  # Skip duplicates

        self.node_ids.add(node_id)
        self.nodes.append({
            "id": node_id,
            "type": node_type,
            "label": label,
            "metadata": metadata or {}
        })

    def add_edge(
        self,
        source_id: str,
        target_id: str,
        edge_type: str,
        weight: float = 1.0,
        metadata: Dict = None
    ):
        """
        Add an edge to the graph.

        Args:
            source_id: Source node ID
            target_id: Target node ID
            edge_type: Type of relationship
            weight: Edge weight (e.g., similarity score)
            metadata: Additional metadata
        """
        self.edges.append({
            "source": source_id,
            "target": target_id,
            "type": edge_type,
            "weight": round(weight, 3),
            "metadata": metadata or {}
        })

    def build_graph(
        self,
        notes_data: Dict,
        aligned_authors_data: Dict,
        verified_students_data: Dict
    ) -> Dict:
        """
        Build complete collaboration graph.

        Args:
            notes_data: User's research notes
            aligned_authors_data: Results from author discovery
            verified_students_data: Results from student verification

        Returns:
            Graph dict with nodes and edges
        """
        print("=" * 60)
        print("BUILDING COLLABORATION GRAPH")
        print("=" * 60)

        # Add user node
        self.add_node(
            node_id="user",
            node_type="user",
            label="Your Research",
            metadata={"notes_count": notes_data.get("total_notes", 0)}
        )

        # Add note nodes
        print("\nAdding notes...")
        note_to_papers = aligned_authors_data.get("note_to_papers_mapping", {})

        for doc_id, note_info in note_to_papers.items():
            note_id = f"note_{doc_id}"
            self.add_node(
                node_id=note_id,
                node_type="note",
                label=note_info["title"],
                metadata={"doc_id": doc_id}
            )

            # Connect user to note
            self.add_edge(
                source_id="user",
                target_id=note_id,
                edge_type="authored"
            )

        # Add paper and author nodes
        print("Adding papers and authors...")
        papers_added = set()
        authors_added = set()

        ranked_authors = aligned_authors_data.get("ranked_authors", [])

        for author_data in ranked_authors:
            author_name = author_data["name"]
            author_id = f"author_{author_name.replace(' ', '_')}"

            # Add author node
            if author_id not in self.node_ids:
                self.add_node(
                    node_id=author_id,
                    node_type="author",
                    label=author_name,
                    metadata={
                        "weighted_score": author_data["weighted_score"],
                        "avg_similarity": author_data["avg_similarity"],
                        "paper_count": author_data["paper_count"]
                    }
                )
                authors_added.add(author_id)

            # Add author's papers
            for paper in author_data.get("matching_papers", []):
                paper_filename = paper["filename"]
                paper_id = f"paper_{paper_filename.replace('.', '_').replace(' ', '_')}"

                # Add paper node
                if paper_id not in self.node_ids:
                    self.add_node(
                        node_id=paper_id,
                        node_type="paper",
                        label=paper["title"][:50] + "..." if len(paper["title"]) > 50 else paper["title"],
                        metadata={
                            "filename": paper_filename,
                            "title": paper["title"],
                            "similarity": paper["similarity"]
                        }
                    )
                    papers_added.add(paper_id)

                # Connect author to paper
                self.add_edge(
                    source_id=author_id,
                    target_id=paper_id,
                    edge_type="authored",
                    weight=1.0
                )

            # Connect notes to papers through alignment
            for note_alignment in author_data.get("note_alignments", []):
                note_doc_id = note_alignment["note_doc_id"]
                note_id = f"note_{note_doc_id}"
                similarity = note_alignment["similarity"]

                # Find matching papers for this note-author pair
                for paper in author_data.get("matching_papers", []):
                    paper_id = f"paper_{paper['filename'].replace('.', '_').replace(' ', '_')}"

                    # Connect note to paper
                    self.add_edge(
                        source_id=note_id,
                        target_id=paper_id,
                        edge_type="similar_to",
                        weight=similarity
                    )

        # Add PhD student nodes
        print("Adding PhD students...")
        students_added = set()

        verified_students = verified_students_data.get("verified_students", [])

        for student in verified_students:
            student_name = student.get("student_name", student.get("name", "Unknown"))
            student_id = f"student_{student_name.replace(' ', '_')}"

            # Add student node
            if student_id not in self.node_ids:
                self.add_node(
                    node_id=student_id,
                    node_type="student",
                    label=student_name,
                    metadata={
                        "alignment_score": student.get("alignment_score", 0),
                        "alignment_level": student.get("alignment_level", "unknown"),
                        "h_index": student.get("h_index", 0),
                        "papers_with_advisor": student.get("papers_with_advisor", 0)
                    }
                )
                students_added.add(student_id)

            # Connect student to advisor (if we have the advisor in our graph)
            # Note: We need to track which advisor this student belongs to
            # For now, connect students to authors based on shared papers
            advisor_name = student.get("advisor_name")
            if advisor_name:
                advisor_id = f"author_{advisor_name.replace(' ', '_')}"
                if advisor_id in self.node_ids:
                    self.add_edge(
                        source_id=advisor_id,
                        target_id=student_id,
                        edge_type="advises",
                        weight=1.0
                    )

            # Connect student to user based on alignment
            alignment_score = student.get("alignment_score", 0)
            if alignment_score >= 0.5:  # High alignment threshold
                self.add_edge(
                    source_id="user",
                    target_id=student_id,
                    edge_type="potential_collaboration",
                    weight=alignment_score,
                    metadata={"alignment_level": student.get("alignment_level")}
                )

        # Build graph structure
        graph = {
            "metadata": {
                "created_at": datetime.now().isoformat(),
                "total_nodes": len(self.nodes),
                "total_edges": len(self.edges),
                "node_counts": {
                    "user": 1,
                    "notes": len([n for n in self.nodes if n["type"] == "note"]),
                    "papers": len(papers_added),
                    "authors": len(authors_added),
                    "students": len(students_added)
                }
            },
            "nodes": self.nodes,
            "edges": self.edges
        }

        # Print summary
        print(f"\n{'=' * 60}")
        print(f"GRAPH BUILT SUCCESSFULLY")
        print(f"{'=' * 60}")
        print(f"Total nodes: {len(self.nodes)}")
        print(f"  - User: 1")
        print(f"  - Notes: {graph['metadata']['node_counts']['notes']}")
        print(f"  - Papers: {len(papers_added)}")
        print(f"  - Authors: {len(authors_added)}")
        print(f"  - Students: {len(students_added)}")
        print(f"Total edges: {len(self.edges)}")

        return graph

    def save_graph(self, graph: Dict, output_path: str):
        """Save graph to JSON file."""
        with open(output_path, 'w') as f:
            json.dump(graph, f, indent=2)
        print(f"\nGraph saved to: {output_path}")


def load_pipeline_results():
    """Load results from all pipeline stages."""
    base_path = Path("/Users/hudsonmitchell-pullman/research-mcp/citation_data")

    # Load aligned authors
    aligned_authors_path = base_path / "aligned_authors.json"
    if not aligned_authors_path.exists():
        raise FileNotFoundError(f"Aligned authors not found: {aligned_authors_path}")

    with open(aligned_authors_path) as f:
        aligned_authors_data = json.load(f)

    # Load verified students
    verified_students_path = base_path / "verified_students.json"
    if not verified_students_path.exists():
        raise FileNotFoundError(f"Verified students not found: {verified_students_path}")

    with open(verified_students_path) as f:
        verified_students_data = json.load(f)

    # Create mock notes data (in real implementation, load from notes DB)
    notes_data = {
        "total_notes": aligned_authors_data.get("total_notes", 0)
    }

    return notes_data, aligned_authors_data, verified_students_data


def main():
    """Build collaboration graph from pipeline results."""
    print("Loading pipeline results...")

    try:
        notes_data, aligned_authors_data, verified_students_data = load_pipeline_results()
    except FileNotFoundError as e:
        print(f"Error: {e}")
        print("\nPlease run the full pipeline first:")
        print("  1. notes_vectorizer.py")
        print("  2. author_discovery.py")
        print("  3. alignment_verifier.py")
        return

    # Build graph
    builder = CollaborationGraphBuilder()
    graph = builder.build_graph(
        notes_data,
        aligned_authors_data,
        verified_students_data
    )

    # Save graph
    output_path = "/Users/hudsonmitchell-pullman/research-mcp/collaboration_graph.json"
    builder.save_graph(graph, output_path)

    return graph


if __name__ == "__main__":
    main()
