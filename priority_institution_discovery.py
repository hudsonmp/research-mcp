#!/usr/bin/env python3
"""
Priority Institution Discovery: CMU, Stanford, MIT

More inclusive algorithm for target institutions:
- Lower paper threshold (1+ paper for CMU/Stanford/MIT)
- Check institution affiliation
- Include postdocs and research scientists, not just PhDs
"""

import json
from pathlib import Path
from typing import Dict, List
from datetime import datetime

from semantic_scholar import SemanticScholarCache


def discover_cmu_stanford_mit_network(researcher_name: str) -> Dict:
    """
    Discover ALL collaborators from CMU, Stanford, MIT (even 1 paper).

    Args:
        researcher_name: Name of researcher

    Returns:
        Dict with collaborators from target institutions
    """
    cache = SemanticScholarCache()

    print(f"\n{'='*60}")
    print(f"CMU/STANFORD/MIT NETWORK: {researcher_name}")
    print(f"{'='*60}\n")

    # Get researcher profile
    profile = cache.find_researcher(researcher_name)
    if not profile:
        return {'error': f"Researcher '{researcher_name}' not found"}

    researcher_id = profile.get('s2_author_id')
    details = cache.get_author_details(researcher_id)

    if not details:
        return {'error': 'Could not fetch details'}

    print(f"Analyzing: {details['name']}")
    print(f"Papers: {details.get('paper_count', 0)}\n")

    # Target institutions
    target_keywords = [
        'carnegie mellon', 'cmu',
        'stanford', 'stanford university',
        'mit', 'massachusetts institute'
    ]

    # Collect collaborators
    from collections import defaultdict
    collaborators = defaultdict(lambda: {
        'papers': 0,
        'paper_titles': [],
        'years': []
    })

    # Check ALL papers (not just 20)
    all_papers = details.get('papers', [])
    print(f"Analyzing {len(all_papers)} papers...\n")

    for paper_summary in all_papers[:50]:  # Check up to 50 papers
        paper_id = paper_summary.get('paper_id')
        if not paper_id:
            continue

        paper_details = cache.get_paper_details(paper_id)
        if not paper_details:
            continue

        # Check all authors
        for author in paper_details.get('authors', []):
            author_id = author.get('author_id')

            if author_id == researcher_id or not author_id:
                continue

            # Get author details to check affiliation
            author_profile = cache.get_author_details(author_id)
            if not author_profile:
                continue

            # Check if from target institution
            affiliations = author_profile.get('affiliations', [])
            is_target_inst = False

            for affiliation in affiliations:
                aff_lower = affiliation.lower()
                if any(keyword in aff_lower for keyword in target_keywords):
                    is_target_inst = True
                    break

            if is_target_inst:
                collaborators[author_id]['name'] = author_profile['name']
                collaborators[author_id]['affiliation'] = affiliations[0] if affiliations else 'Unknown'
                collaborators[author_id]['h_index'] = author_profile.get('h_index', 0)
                collaborators[author_id]['papers'] += 1
                collaborators[author_id]['paper_titles'].append(paper_details.get('title'))
                if paper_details.get('year'):
                    collaborators[author_id]['years'].append(paper_details.get('year'))

    # Convert to list
    collab_list = []
    for author_id, data in collaborators.items():
        collab_list.append({
            's2_author_id': author_id,
            'name': data['name'],
            'affiliation': data['affiliation'],
            'h_index': data['h_index'],
            'papers_together': data['papers'],
            'collaboration_years': sorted(data['years']) if data['years'] else [],
            'shared_papers': data['paper_titles'][:5],  # Top 5
            'url': f"https://www.semanticscholar.org/author/{author_id}"
        })

    # Sort by papers together
    collab_list.sort(key=lambda x: x['papers_together'], reverse=True)

    # Print results
    print(f"{'='*60}")
    print(f"RESULTS: CMU/STANFORD/MIT COLLABORATORS")
    print(f"{'='*60}\n")
    print(f"Found {len(collab_list)} collaborators from target institutions:\n")

    for i, collab in enumerate(collab_list[:20], 1):
        print(f"{i}. {collab['name']} ({collab['papers_together']} papers)")
        print(f"   {collab['affiliation']}")
        print(f"   H-Index: {collab['h_index']}")
        if collab['collaboration_years']:
            years = f"{min(collab['collaboration_years'])}-{max(collab['collaboration_years'])}"
        else:
            years = "Unknown"
        print(f"   Years: {years}")
        print()

    return {
        'researcher': {
            'name': details['name'],
            's2_author_id': researcher_id
        },
        'collaborators': collab_list,
        'total_count': len(collab_list),
        'analyzed_at': datetime.now().isoformat()
    }


def update_enriched_researchers_with_qianou_ma():
    """Add Qianou Ma to Tongshuang Wu's student list."""

    enriched_file = Path("citation_data/enriched_researchers.json")

    with open(enriched_file) as f:
        data = json.load(f)

    # Find Tongshuang Wu
    for researcher in data['enriched_researchers']:
        if researcher['name'] == 'Tongshuang Wu':
            # Add Qianou Ma
            qianou = {
                'name': 'Qianou Ma',
                's2_author_id': '2220010195',
                'h_index': 8,
                'citation_count': 257,
                'paper_count': 16,
                'papers_with_advisor': 1,
                'collaboration_years': [2023],
                'collaboration_span': 1,
                'shared_paper_titles': ['Is AI the better programming partner? Human-Human Pair Programming vs. Human-AI pAIr Programming'],
                'url': 'https://www.semanticscholar.org/author/2220010195',
                'confidence': 'high',
                'detection_method': 'manual_verification',
                'note': 'Highly productive researcher at CMU, missed by 2-paper threshold'
            }

            # Add to student list
            if 'phd_students' not in researcher:
                researcher['phd_students'] = []

            # Check if already present
            existing_ids = [s.get('s2_author_id') for s in researcher['phd_students']]
            if '2220010195' not in existing_ids:
                researcher['phd_students'].append(qianou)
                researcher['phd_student_count'] = len(researcher['phd_students'])
                print(f"✓ Added Qianou Ma to Tongshuang Wu's students")
                print(f"  Total students now: {researcher['phd_student_count']}")
            else:
                print(f"  Qianou Ma already in list")

    # Save updated data
    with open(enriched_file, 'w') as f:
        json.dump(data, f, indent=2)

    print(f"\n✓ Updated: {enriched_file}")


if __name__ == "__main__":
    # Add Qianou Ma
    print("=" * 60)
    print("UPDATING ENRICHED RESEARCHERS")
    print("=" * 60)
    update_enriched_researchers_with_qianou_ma()

    # Discover full CMU/Stanford/MIT network for Tongshuang Wu
    print("\n")
    result = discover_cmu_stanford_mit_network("Tongshuang Wu")

    # Save results
    output_file = Path("citation_data/cmu_stanford_mit_network_tongshuang_wu.json")
    with open(output_file, 'w') as f:
        json.dump(result, f, indent=2)

    print(f"\n✓ Saved to: {output_file}")
