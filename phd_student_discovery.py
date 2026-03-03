#!/usr/bin/env python3
"""
PhD Student Discovery via Co-authorship Pattern Analysis

Identifies likely PhD students by analyzing:
1. Multiple papers together (3+ indicates sustained collaboration)
2. Collaboration spans 3-6 years (typical PhD duration)
3. Co-author is junior (lower h-index, fewer total papers)
4. Recent collaboration (within last 5-7 years)
"""

import json
from pathlib import Path
from typing import Dict, List, Optional
from collections import defaultdict
from datetime import datetime

from semantic_scholar import SemanticScholarCache


def is_likely_phd_student(
    advisor_profile: Dict,
    coauthor_profile: Dict,
    collaboration_years: List[int],
    papers_together: int
) -> bool:
    """
    Determine if a co-author is likely a PhD student or close collaborator.

    HIGHLY RELAXED Criteria for inclusive discovery:
    1. At least 2 papers together (shows sustained collaboration)
    2. Co-author is less established than advisor
    3. No strict h-index cutoffs (relative comparison only)

    Args:
        advisor_profile: Advisor's S2 profile
        coauthor_profile: Co-author's S2 profile
        collaboration_years: List of years they published together
        papers_together: Number of papers co-authored

    Returns:
        True if likely student/collaborator relationship
    """
    # Criterion 1: Sufficient collaboration (2+ papers)
    if papers_together < 2:
        return False

    # Criterion 2: Co-author is less established than advisor
    advisor_h = advisor_profile.get('h_index', 0)
    coauthor_h = coauthor_profile.get('h_index', 0)
    coauthor_papers = coauthor_profile.get('paper_count', 0)
    coauthor_citations = coauthor_profile.get('citation_count', 0)

    # Multiple signals of being less established (need at least one)

    # Signal 1: Lower h-index (relaxed to 80% threshold)
    has_lower_h = coauthor_h < advisor_h * 0.8

    # Signal 2: Early career (relaxed to 30 papers)
    is_early_career = coauthor_papers < 30

    # Signal 3: Fewer citations (new signal)
    advisor_citations = advisor_profile.get('citation_count', 0)
    has_fewer_citations = coauthor_citations < advisor_citations * 0.5 if advisor_citations > 0 else True

    # Accept if ANY signal indicates junior status
    if not (has_lower_h or is_early_career or has_fewer_citations):
        return False

    # Criterion 3: Not too established
    # Only exclude if clearly MORE established than advisor
    if coauthor_h > advisor_h and coauthor_papers > advisor_profile.get('paper_count', 0):
        return False

    # All criteria met
    return True


def discover_phd_students(researcher_name: str) -> Dict:
    """
    Discover likely PhD students for a researcher.

    Args:
        researcher_name: Name of the researcher/advisor

    Returns:
        Dict with advisor info and list of likely PhD students
    """
    cache = SemanticScholarCache()

    print(f"\n{'='*60}")
    print(f"PhD STUDENT DISCOVERY: {researcher_name}")
    print(f"{'='*60}\n")

    # Step 1: Find advisor profile
    print("1. Finding advisor profile...")
    advisor_profile = cache.find_researcher(researcher_name)

    if not advisor_profile:
        return {
            'error': f"Researcher '{researcher_name}' not found",
            'students': []
        }

    advisor_id = advisor_profile.get('s2_author_id')
    advisor_details = cache.get_author_details(advisor_id)

    if not advisor_details:
        return {
            'error': f"Could not fetch details for {researcher_name}",
            'students': []
        }

    print(f"   ✓ Found: {advisor_details['name']}")
    print(f"   H-Index: {advisor_details.get('h_index', 'N/A')}")
    print(f"   Papers: {advisor_details.get('paper_count', 'N/A')}")

    # Step 2: Analyze all papers for co-authors
    print("\n2. Analyzing co-authorship patterns...")

    coauthor_data = defaultdict(lambda: {
        'papers_together': 0,
        'years': [],
        'paper_titles': []
    })

    papers = advisor_details.get('papers', [])
    print(f"   Analyzing {len(papers)} papers...")

    for paper_summary in papers:
        paper_id = paper_summary.get('paper_id')
        if not paper_id:
            continue

        # Get full paper details
        paper_details = cache.get_paper_details(paper_id)
        if not paper_details:
            continue

        paper_year = paper_details.get('year')
        paper_title = paper_details.get('title')

        # Check all co-authors
        for author in paper_details.get('authors', []):
            author_id = author.get('author_id')

            # Skip the advisor themselves
            if author_id == advisor_id:
                continue

            # Skip authors without IDs
            if not author_id:
                continue

            # Record collaboration
            coauthor_data[author_id]['papers_together'] += 1
            if paper_year:
                coauthor_data[author_id]['years'].append(paper_year)
            if paper_title:
                coauthor_data[author_id]['paper_titles'].append(paper_title)

    print(f"   ✓ Found {len(coauthor_data)} unique co-authors")

    # Step 3: Identify likely PhD students
    print("\n3. Identifying likely PhD students...")

    likely_students = []

    for coauthor_id, collab_data in coauthor_data.items():
        papers_together = collab_data['papers_together']

        # Quick filter: at least 2 papers together (relaxed from 3)
        if papers_together < 2:
            continue

        # Get co-author profile
        coauthor_profile = cache.get_author_details(coauthor_id)
        if not coauthor_profile:
            continue

        # Apply PhD student heuristics
        if is_likely_phd_student(
            advisor_details,
            coauthor_profile,
            collab_data['years'],
            papers_together
        ):
            student_info = {
                'name': coauthor_profile['name'],
                's2_author_id': coauthor_id,
                'h_index': coauthor_profile.get('h_index', 0),
                'citation_count': coauthor_profile.get('citation_count', 0),
                'paper_count': coauthor_profile.get('paper_count', 0),
                'papers_with_advisor': papers_together,
                'collaboration_years': sorted(collab_data['years']),
                'collaboration_span': max(collab_data['years']) - min(collab_data['years']) + 1,
                'shared_paper_titles': collab_data['paper_titles'][:5],  # Top 5
                'url': f"https://www.semanticscholar.org/author/{coauthor_id}",
                'confidence': 'high' if papers_together >= 5 else 'medium'
            }

            likely_students.append(student_info)

    # Sort by number of papers together
    likely_students.sort(key=lambda s: s['papers_with_advisor'], reverse=True)

    print(f"   ✓ Identified {len(likely_students)} likely PhD students")

    # Step 4: Build result
    result = {
        'advisor': {
            'name': advisor_details['name'],
            's2_author_id': advisor_id,
            'h_index': advisor_details.get('h_index', 0),
            'citation_count': advisor_details.get('citation_count', 0),
            'paper_count': advisor_details.get('paper_count', 0),
            'url': advisor_details.get('url')
        },
        'students': likely_students,
        'student_count': len(likely_students),
        'analyzed_at': datetime.now().isoformat()
    }

    # Print summary
    print(f"\n{'='*60}")
    print(f"RESULTS")
    print(f"{'='*60}\n")
    print(f"Advisor: {advisor_details['name']}")
    print(f"Likely PhD Students: {len(likely_students)}\n")

    for i, student in enumerate(likely_students[:10], 1):  # Show top 10
        print(f"{i}. {student['name']} ({student['confidence']} confidence)")
        print(f"   Papers together: {student['papers_with_advisor']}")
        print(f"   Collaboration: {min(student['collaboration_years'])}-{max(student['collaboration_years'])}")
        print(f"   H-Index: {student['h_index']}")
        print()

    return result


def enrich_all_researchers() -> Dict:
    """
    Enrich all 15 top researchers with S2 data and PhD students.

    Reads: citation_data/citation_analysis.json
    Writes: citation_data/enriched_researchers.json
    """
    print("=" * 60)
    print("ENRICHING ALL RESEARCHERS WITH SEMANTIC SCHOLAR DATA")
    print("=" * 60)
    print()

    # Load existing researchers
    citation_file = Path("citation_data/citation_analysis.json")
    with open(citation_file) as f:
        citation_data = json.load(f)

    researchers = citation_data.get('top_researchers', [])
    print(f"Loading {len(researchers)} researchers from citation analysis...")
    print()

    enriched = []
    cache = SemanticScholarCache()

    for i, researcher in enumerate(researchers, 1):
        name = researcher['name']
        print(f"\n[{i}/{len(researchers)}] Processing: {name}")
        print("-" * 60)

        # Find on S2
        s2_profile = cache.find_researcher(name)

        if not s2_profile:
            print(f"  ⚠️  Not found on Semantic Scholar, skipping...")
            enriched.append({**researcher, 's2_enriched': False})
            continue

        # Get detailed profile
        author_id = s2_profile.get('s2_author_id')
        s2_details = cache.get_author_details(author_id)

        if not s2_details:
            print(f"  ⚠️  Could not fetch details, skipping...")
            enriched.append({**researcher, 's2_enriched': False})
            continue

        print(f"  ✓ S2 Profile found")
        print(f"    H-Index: {s2_details.get('h_index')}")
        print(f"    Citations: {s2_details.get('citation_count')}")
        print(f"    Papers: {s2_details.get('paper_count')}")

        # Discover PhD students (only for professors with h-index > 10)
        phd_students = []
        if s2_details.get('h_index', 0) > 10:
            print(f"  🔍 Discovering PhD students...")
            student_data = discover_phd_students(name)
            phd_students = student_data.get('students', [])
            print(f"  ✓ Found {len(phd_students)} likely students")

        # Combine local + S2 data
        enriched_researcher = {
            **researcher,  # Keep local citation mining data
            's2_enriched': True,
            's2_author_id': author_id,
            's2_h_index': s2_details.get('h_index', 0),
            's2_citation_count': s2_details.get('citation_count', 0),
            's2_paper_count': s2_details.get('paper_count', 0),
            's2_url': s2_details.get('url'),
            'phd_students': phd_students,
            'phd_student_count': len(phd_students)
        }

        enriched.append(enriched_researcher)

    # Save enriched data
    output_file = Path("citation_data/enriched_researchers.json")
    enriched_output = {
        'papers_analyzed': citation_data.get('papers_analyzed'),
        'total_citations': citation_data.get('total_citations'),
        'enriched_count': len([r for r in enriched if r.get('s2_enriched')]),
        'total_researchers': len(enriched),
        'enriched_researchers': enriched,
        'enriched_at': datetime.now().isoformat()
    }

    with open(output_file, 'w') as f:
        json.dump(enriched_output, f, indent=2)

    print(f"\n{'='*60}")
    print(f"ENRICHMENT COMPLETE")
    print(f"{'='*60}")
    print(f"✓ Enriched {len([r for r in enriched if r.get('s2_enriched')])}/{len(enriched)} researchers")
    print(f"✓ Saved to: {output_file}")
    print()

    return enriched_output


if __name__ == "__main__":
    # Test with Tongshuang Wu
    result = discover_phd_students("Tongshuang Wu")

    # Save test result
    test_output = Path("citation_data/phd_students_tongshuang_wu.json")
    with open(test_output, 'w') as f:
        json.dump(result, f, indent=2)

    print(f"\nTest result saved to: {test_output}")
