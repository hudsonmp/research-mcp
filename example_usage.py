#!/usr/bin/env python3
"""
Example Usage - Research Discovery Pipeline

This file shows practical examples of using the pipeline
for common research discovery tasks.
"""

from notes_vectorizer import NotesVectorizer
from author_discovery import AuthorDiscovery
from phd_student_discovery import discover_phd_students
from alignment_verifier import AlignmentVerifier
from collaboration_graph_builder import CollaborationGraphBuilder
import json


def example1_basic_workflow():
    """
    Example 1: Basic workflow - Add note, find authors, discover students.
    """
    print("\n" + "=" * 60)
    print("EXAMPLE 1: BASIC WORKFLOW")
    print("=" * 60)

    # Step 1: Add a research note
    print("\n1. Adding research note...")
    vectorizer = NotesVectorizer()

    vectorizer.add_google_doc(
        doc_id="my_research_interests",
        title="Research Interests",
        content="""
        I'm interested in using AI and large language models to improve
        software engineering education. Specifically:

        - Requirement engineering pedagogy
        - Automated feedback systems for CS students
        - Developer productivity tools
        - Human-computer interaction in software development

        Looking for collaborators in CS education, HCI, and software engineering.
        """,
        url="https://docs.google.com/document/d/example"
    )

    print("✓ Note added to vector database")

    # Step 2: Find aligned authors
    print("\n2. Finding aligned authors...")
    discovery = AuthorDiscovery()
    author_results = discovery.discover_aligned_authors(
        top_k_papers_per_note=10,
        min_similarity=0.3
    )

    print(f"✓ Found {author_results['total_authors']} aligned authors")
    print("\nTop 5 authors:")
    for i, author in enumerate(author_results['ranked_authors'][:5], 1):
        print(f"  {i}. {author['name']} (score: {author['weighted_score']:.2f})")

    # Step 3: Discover PhD students for top author
    if author_results['ranked_authors']:
        top_author = author_results['ranked_authors'][0]['name']
        print(f"\n3. Discovering PhD students for: {top_author}")

        student_data = discover_phd_students(top_author)

        if student_data.get('students'):
            print(f"✓ Found {len(student_data['students'])} students")
            for student in student_data['students'][:3]:
                print(f"  - {student['name']}")
        else:
            print("  No students found")


def example2_find_specific_research_area():
    """
    Example 2: Find collaborators for a specific research area.
    """
    print("\n" + "=" * 60)
    print("EXAMPLE 2: FIND COLLABORATORS FOR SPECIFIC AREA")
    print("=" * 60)

    # Define your specific research area
    research_area = """
    Human-centered AI for software development tools.
    Interested in:
    - AI pair programming assistants
    - Code completion and suggestion systems
    - Developer experience and productivity
    - Empirical studies of AI tools
    """

    # Add focused note
    print("\n1. Adding focused research note...")
    vectorizer = NotesVectorizer()
    vectorizer.add_google_doc(
        doc_id="ai_dev_tools",
        title="AI for Developer Tools",
        content=research_area,
        url="https://example.com"
    )

    # Discover with higher threshold for quality
    print("\n2. Finding highly-aligned authors...")
    discovery = AuthorDiscovery()
    results = discovery.discover_aligned_authors(
        top_k_papers_per_note=15,
        min_similarity=0.5  # Higher threshold
    )

    print(f"\n✓ Found {results['total_authors']} highly-aligned authors")
    print("\nPotential collaborators:")
    for author in results['ranked_authors'][:10]:
        print(f"\n  {author['name']}")
        print(f"    Alignment score: {author['weighted_score']:.2f}")
        print(f"    Matching papers: {author['paper_count']}")
        if author['matching_papers']:
            print(f"    Top paper: {author['matching_papers'][0]['title'][:60]}...")


def example3_export_high_alignment_students():
    """
    Example 3: Export high-alignment students for outreach.
    """
    print("\n" + "=" * 60)
    print("EXAMPLE 3: EXPORT HIGH-ALIGNMENT STUDENTS")
    print("=" * 60)

    # Load discovered students
    students_file = "citation_data/phd_students_discovered.json"
    try:
        with open(students_file) as f:
            students_data = json.load(f)
    except FileNotFoundError:
        print(f"\nError: {students_file} not found")
        print("Run the discovery pipeline first.")
        return

    # Extract all students
    all_students = []
    for advisor in students_data.get('advisors', []):
        students = advisor.get('students', [])
        for student in students:
            student['advisor_name'] = advisor['advisor']['name']
        all_students.extend(students)

    print(f"\nLoaded {len(all_students)} students")

    # Verify alignment
    print("\nVerifying alignment with your research...")
    verifier = AlignmentVerifier()
    results = verifier.verify_students_batch(all_students, min_alignment=0.6)

    # Export high-alignment students
    high_students = results['high_alignment_students']

    print(f"\n✓ Found {len(high_students)} high-alignment students")

    # Create CSV export
    import csv
    output_file = "high_alignment_students.csv"

    with open(output_file, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=[
            'Name', 'Alignment Score', 'H-Index',
            'Papers with Advisor', 'Advisor', 'URL'
        ])
        writer.writeheader()

        for student in high_students:
            writer.writerow({
                'Name': student['student_name'],
                'Alignment Score': f"{student['alignment_score']:.3f}",
                'H-Index': student.get('h_index', 'N/A'),
                'Papers with Advisor': student.get('papers_with_advisor', 'N/A'),
                'Advisor': student.get('advisor_name', 'Unknown'),
                'URL': student.get('url', '')
            })

    print(f"\n✓ Exported to {output_file}")


def example4_visualize_collaboration_network():
    """
    Example 4: Visualize the collaboration network.
    """
    print("\n" + "=" * 60)
    print("EXAMPLE 4: VISUALIZE COLLABORATION NETWORK")
    print("=" * 60)

    # Load graph
    graph_file = "collaboration_graph.json"
    try:
        with open(graph_file) as f:
            graph = json.load(f)
    except FileNotFoundError:
        print(f"\nError: {graph_file} not found")
        print("Run the full pipeline first.")
        return

    print(f"\nLoaded graph:")
    print(f"  Nodes: {graph['metadata']['total_nodes']}")
    print(f"  Edges: {graph['metadata']['total_edges']}")

    # Analyze node types
    node_types = {}
    for node in graph['nodes']:
        node_type = node['type']
        node_types[node_type] = node_types.get(node_type, 0) + 1

    print(f"\nNode breakdown:")
    for node_type, count in node_types.items():
        print(f"  {node_type}: {count}")

    # Find high-value connections
    print(f"\nHigh-value connections (potential collaborations):")
    collaboration_edges = [
        e for e in graph['edges']
        if e['type'] == 'potential_collaboration'
    ]

    for edge in collaboration_edges[:10]:
        # Find student node
        student_node = next(
            (n for n in graph['nodes'] if n['id'] == edge['target']),
            None
        )
        if student_node:
            print(f"  → {student_node['label']} (alignment: {edge['weight']:.3f})")

    print("\n✓ Use NetworkX or Plotly to create interactive visualization")


def example5_incremental_updates():
    """
    Example 5: Incrementally update with new research notes.
    """
    print("\n" + "=" * 60)
    print("EXAMPLE 5: INCREMENTAL UPDATES")
    print("=" * 60)

    # Check existing notes
    vectorizer = NotesVectorizer()
    stats = vectorizer.get_stats()

    print(f"\nCurrent notes database:")
    print(f"  Total notes: {stats['total_notes']}")
    print(f"  Total chunks: {stats['total_chunks']}")

    # Add new note
    print(f"\nAdding new research note...")
    new_note = """
    New direction: Exploring AI-assisted code review tools.

    Interested in:
    - Automated bug detection
    - Code quality analysis
    - Developer feedback loops
    - Learning from code review patterns
    """

    vectorizer.add_google_doc(
        doc_id="code_review_ai",
        title="AI Code Review Research",
        content=new_note,
        url="https://example.com"
    )

    # Check updated stats
    stats = vectorizer.get_stats()
    print(f"\n✓ Updated notes database:")
    print(f"  Total notes: {stats['total_notes']}")
    print(f"  Total chunks: {stats['total_chunks']}")

    print("\nNext: Re-run author discovery to find researchers in this new area")


def main():
    """
    Run example workflows.
    """
    print("\n" + "=" * 60)
    print("RESEARCH DISCOVERY PIPELINE - EXAMPLE USAGE")
    print("=" * 60)

    examples = [
        ("Basic Workflow", example1_basic_workflow),
        ("Find Specific Research Area", example2_find_specific_research_area),
        ("Export High-Alignment Students", example3_export_high_alignment_students),
        ("Visualize Network", example4_visualize_collaboration_network),
        ("Incremental Updates", example5_incremental_updates)
    ]

    print("\nAvailable examples:")
    for i, (name, _) in enumerate(examples, 1):
        print(f"  {i}. {name}")

    print("\nTo run a specific example:")
    print("  python example_usage.py")
    print("\nOr import and run programmatically:")
    print("  from example_usage import example1_basic_workflow")
    print("  example1_basic_workflow()")

    # Run example 1 by default
    print("\n" + "=" * 60)
    print("RUNNING EXAMPLE 1 (Basic Workflow)")
    print("=" * 60)

    try:
        example1_basic_workflow()
    except Exception as e:
        print(f"\nError: {e}")
        print("Make sure you have run the pipeline at least once.")


if __name__ == "__main__":
    main()
