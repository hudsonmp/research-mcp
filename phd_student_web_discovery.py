#!/usr/bin/env python3
"""
PhD Student Discovery via Web Scraping

Uses browser automation to:
1. Search for researcher's faculty/lab page
2. Parse student listings from their webpage
3. Verify students on Semantic Scholar
4. Combine with co-authorship data
"""

import json
import re
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime

from semantic_scholar import SemanticScholarCache


class WebStudentDiscovery:
    """Discover PhD students by scraping faculty pages."""

    def __init__(self, use_browser: bool = True):
        self.use_browser = use_browser
        self.s2_cache = SemanticScholarCache()

    def search_faculty_page(self, researcher_name: str, institution: str = None) -> Optional[str]:
        """
        Search for researcher's faculty page URL.

        Args:
            researcher_name: Name of researcher
            institution: Optional institution name to improve search

        Returns:
            Faculty page URL or None
        """
        # Build search query
        query = f"{researcher_name}"
        if institution:
            query += f" {institution}"
        query += " faculty page students"

        print(f"  🔍 Searching: {query}")

        # TODO: Use browser automation or SerpAPI to search
        # For now, construct likely URLs based on common patterns

        # Common faculty page patterns:
        potential_urls = []

        if institution:
            inst_short = institution.lower().split()[0]

            # Pattern 1: /~username
            username = researcher_name.lower().replace(' ', '')
            potential_urls.append(f"https://www.{inst_short}.edu/~{username}")

            # Pattern 2: /people/name
            name_slug = researcher_name.lower().replace(' ', '-')
            potential_urls.append(f"https://www.{inst_short}.edu/people/{name_slug}")

            # Pattern 3: cs.department/~name
            potential_urls.append(f"https://www.cs.{inst_short}.edu/~{username}")

        # Return first potential (in real implementation, would verify these)
        return potential_urls[0] if potential_urls else None

    def extract_students_from_page(self, url: str) -> List[Dict]:
        """
        Extract student names from faculty page HTML.

        Args:
            url: Faculty page URL

        Returns:
            List of student dicts with names and roles
        """
        print(f"  📄 Parsing: {url}")

        # TODO: Use browser automation to fetch and parse page
        # Would use mcp__claude-in-chrome tools here

        # For now, return placeholder
        # In real implementation:
        # 1. Navigate to URL
        # 2. Read page content
        # 3. Find "Students", "Lab Members", "PhD Students" sections
        # 4. Extract names and roles

        students = []

        return students

    def verify_student_on_s2(self, student_name: str, advisor_id: str) -> Optional[Dict]:
        """
        Verify student exists on Semantic Scholar and check co-authorship.

        Args:
            student_name: Student name from web
            advisor_id: Advisor's S2 author ID

        Returns:
            Student profile with verification status
        """
        # Search for student on S2
        profile = self.s2_cache.find_researcher(student_name)

        if not profile:
            return {
                'name': student_name,
                'verified': False,
                'source': 'web_only',
                'note': 'Not found on Semantic Scholar'
            }

        # Get details
        student_id = profile.get('s2_author_id')
        student_details = self.s2_cache.get_author_details(student_id)

        if not student_details:
            return {
                'name': student_name,
                'verified': False,
                'source': 'web_only'
            }

        # Check if they have papers with advisor
        # (This would require analyzing papers, simplified here)

        return {
            'name': student_details['name'],
            's2_author_id': student_id,
            'h_index': student_details.get('h_index', 0),
            'citation_count': student_details.get('citation_count', 0),
            'paper_count': student_details.get('paper_count', 0),
            'verified': True,
            'source': 'web_and_s2',
            'url': student_details.get('url')
        }


def discover_students_coauthorship_only(
    researcher_name: str,
    min_papers: int = 2  # Reduced from 3
) -> Dict:
    """
    Discover PhD students using ONLY co-authorship patterns.
    Removed restrictive year constraints.

    Args:
        researcher_name: Name of researcher
        min_papers: Minimum papers together (default: 2, more lenient)

    Returns:
        Dict with potential students
    """
    cache = SemanticScholarCache()

    print(f"\n{'='*60}")
    print(f"CO-AUTHORSHIP ANALYSIS: {researcher_name}")
    print(f"{'='*60}\n")

    # Get advisor profile
    print("1. Finding advisor profile...")
    advisor_profile = cache.find_researcher(researcher_name)

    if not advisor_profile:
        return {'error': f"Researcher '{researcher_name}' not found", 'students': []}

    advisor_id = advisor_profile.get('s2_author_id')
    advisor_details = cache.get_author_details(advisor_id)

    if not advisor_details:
        return {'error': f"Could not fetch details", 'students': []}

    print(f"   ✓ Found: {advisor_details['name']}")
    print(f"   H-Index: {advisor_details.get('h_index', 'N/A')}")

    # Analyze co-authors
    print("\n2. Analyzing co-authors...")

    from collections import defaultdict
    coauthor_data = defaultdict(lambda: {
        'papers_together': 0,
        'years': [],
        'paper_titles': []
    })

    papers = advisor_details.get('papers', [])
    print(f"   Checking {len(papers)} papers...")

    for paper_summary in papers:
        paper_id = paper_summary.get('paper_id')
        if not paper_id:
            continue

        paper_details = cache.get_paper_details(paper_id)
        if not paper_details:
            continue

        paper_year = paper_details.get('year')
        paper_title = paper_details.get('title')

        for author in paper_details.get('authors', []):
            author_id = author.get('author_id')

            if author_id == advisor_id or not author_id:
                continue

            coauthor_data[author_id]['papers_together'] += 1
            if paper_year:
                coauthor_data[author_id]['years'].append(paper_year)
            if paper_title:
                coauthor_data[author_id]['paper_titles'].append(paper_title)

    print(f"   ✓ Found {len(coauthor_data)} co-authors")

    # Identify potential students (relaxed criteria)
    print("\n3. Identifying potential students...")

    potential_students = []

    for coauthor_id, collab_data in coauthor_data.items():
        papers_together = collab_data['papers_together']

        # Relaxed filter: at least 2 papers together
        if papers_together < min_papers:
            continue

        # Get co-author profile
        coauthor_profile = cache.get_author_details(coauthor_id)
        if not coauthor_profile:
            continue

        # Check if co-author is junior (likely student)
        advisor_h = advisor_details.get('h_index', 0)
        coauthor_h = coauthor_profile.get('h_index', 0)

        # RELAXED: Just check if they're more junior
        # Removed year constraints completely
        is_junior = coauthor_h < advisor_h * 0.6

        # Include if junior OR if they have few papers total
        coauthor_paper_count = coauthor_profile.get('paper_count', 0)
        is_early_career = coauthor_paper_count < 20

        if is_junior or is_early_career:
            collaboration_years = sorted(collab_data['years']) if collab_data['years'] else []

            student_info = {
                'name': coauthor_profile['name'],
                's2_author_id': coauthor_id,
                'h_index': coauthor_h,
                'citation_count': coauthor_profile.get('citation_count', 0),
                'paper_count': coauthor_paper_count,
                'papers_with_advisor': papers_together,
                'collaboration_years': collaboration_years,
                'collaboration_span': (max(collaboration_years) - min(collaboration_years) + 1) if collaboration_years else 0,
                'shared_paper_titles': collab_data['paper_titles'][:5],
                'url': f"https://www.semanticscholar.org/author/{coauthor_id}",
                'confidence': 'high' if papers_together >= 4 else 'medium',
                'detection_method': 'co-authorship'
            }

            potential_students.append(student_info)

    # Sort by papers together
    potential_students.sort(key=lambda s: s['papers_with_advisor'], reverse=True)

    print(f"   ✓ Found {len(potential_students)} potential students/collaborators")

    # Print results
    print(f"\n{'='*60}")
    print(f"POTENTIAL STUDENTS/COLLABORATORS")
    print(f"{'='*60}\n")

    for i, student in enumerate(potential_students[:15], 1):
        print(f"{i}. {student['name']} ({student['confidence']} confidence)")
        print(f"   Papers together: {student['papers_with_advisor']}")
        if student['collaboration_years']:
            years_str = f"{min(student['collaboration_years'])}-{max(student['collaboration_years'])}"
        else:
            years_str = "Unknown"
        print(f"   Years: {years_str}")
        print(f"   H-Index: {student['h_index']} | Total papers: {student['paper_count']}")
        print()

    return {
        'advisor': {
            'name': advisor_details['name'],
            's2_author_id': advisor_id,
            'h_index': advisor_details.get('h_index', 0)
        },
        'potential_students': potential_students,
        'student_count': len(potential_students),
        'analyzed_at': datetime.now().isoformat()
    }


if __name__ == "__main__":
    # Test with relaxed criteria
    print("Testing relaxed PhD student discovery...")
    result = discover_students_coauthorship_only("Tongshuang Wu", min_papers=2)

    # Save result
    output_file = Path("citation_data/students_tongshuang_wu_relaxed.json")
    with open(output_file, 'w') as f:
        json.dump(result, f, indent=2)

    print(f"\n✓ Results saved to: {output_file}")
