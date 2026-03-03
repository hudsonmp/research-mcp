#!/usr/bin/env python3
"""
Fix citation_analysis.json by properly extracting researcher data from log and markdown files.
"""

import json
import re
from pathlib import Path
from typing import Dict, List

def parse_top_researchers_md() -> Dict[str, Dict]:
    """Parse TOP_RESEARCHERS.md for clean researcher data."""
    md_file = Path("citation_data/TOP_RESEARCHERS.md")

    if not md_file.exists():
        print(f"ERROR: {md_file} not found")
        return {}

    content = md_file.read_text()
    researchers = {}
    current_researcher = None

    for line in content.split('\n'):
        # Match headers like "### 1. Tongshuang Wu - 10/10"
        match = re.match(r'###\s+(\d+)\.\s+(.+?)\s+-\s+(\d+)/10', line)
        if match:
            rank = int(match.group(1))
            name = match.group(2)
            score = int(match.group(3))
            current_researcher = name
            researchers[name] = {
                'rank': rank,
                'name': name,
                'score': score,
                'institution': '',
                'research_areas': [],
                'citation_count': 0,
                'why_valuable': ''
            }
        elif current_researcher and line.startswith('- **Institution**:'):
            institution = line.split(':', 1)[1].strip()
            researchers[current_researcher]['institution'] = institution
        elif current_researcher and line.startswith('- **Research**:'):
            research = line.split(':', 1)[1].strip()
            researchers[current_researcher]['research_areas'] = [r.strip() for r in research.split(',')]
        elif current_researcher and line.startswith('- **Citation Count**:'):
            count_match = re.search(r'(\d+)', line)
            if count_match:
                researchers[current_researcher]['citation_count'] = int(count_match.group(1))
        elif current_researcher and line.startswith('- **Why Valuable**:'):
            why = line.split(':', 1)[1].strip()
            researchers[current_researcher]['why_valuable'] = why

    return researchers

def parse_researcher_analysis_txt() -> Dict[str, Dict]:
    """Parse researcher_analysis.txt for detailed data."""
    txt_file = Path("citation_data/researcher_analysis.txt")

    if not txt_file.exists():
        print(f"WARNING: {txt_file} not found, using markdown only")
        return {}

    content = txt_file.read_text()
    researchers = {}
    current_researcher = None

    for line in content.split('\n'):
        # Match entries like "1. Tongshuang Wu - Score: 10/10"
        match = re.match(r'(\d+)\.\s+(.+?)\s+-\s+Score:\s+(\d+)/10', line)
        if match:
            rank = int(match.group(1))
            name = match.group(2).strip()
            score = int(match.group(3))
            current_researcher = name
            researchers[name] = {
                'rank': rank,
                'name': name,
                'score': score,
                'institution': '',
                'research_areas': [],
                'citation_count': 0,
                'why_valuable': ''
            }
        elif current_researcher and not line.strip().startswith('Why:') and not line.strip().startswith('Citations'):
            # Check if it's an institution line
            if researchers[current_researcher]['institution'] == '' and line.strip() and not ',' in line:
                researchers[current_researcher]['institution'] = line.strip()
            # Check if it's research areas (comma-separated)
            elif ',' in line.strip() and researchers[current_researcher]['research_areas'] == []:
                areas = [a.strip() for a in line.strip().split(',')]
                researchers[current_researcher]['research_areas'] = areas
        elif current_researcher and 'Citations in corpus:' in line:
            count_match = re.search(r'(\d+)', line)
            if count_match:
                researchers[current_researcher]['citation_count'] = int(count_match.group(1))
        elif current_researcher and line.strip().startswith('Why:'):
            why = line.replace('Why:', '').strip()
            researchers[current_researcher]['why_valuable'] = why

    return researchers

def merge_researcher_data(md_data: Dict, txt_data: Dict) -> List[Dict]:
    """Merge data from both sources, preferring MD for structure."""
    merged = []

    # Start with MD data (cleaner)
    for name, data in md_data.items():
        merged.append(data)

    # Fill in missing data from TXT
    for researcher in merged:
        name = researcher['name']
        if name in txt_data:
            txt_researcher = txt_data[name]
            # Fill in any missing fields
            if not researcher['institution'] and txt_researcher['institution']:
                researcher['institution'] = txt_researcher['institution']
            if not researcher['research_areas'] and txt_researcher['research_areas']:
                researcher['research_areas'] = txt_researcher['research_areas']
            if not researcher['citation_count'] and txt_researcher['citation_count']:
                researcher['citation_count'] = txt_researcher['citation_count']
            if not researcher['why_valuable'] and txt_researcher['why_valuable']:
                researcher['why_valuable'] = txt_researcher['why_valuable']

    # Sort by rank
    merged.sort(key=lambda x: x['rank'])
    return merged

def main():
    print("=" * 60)
    print("FIXING CITATION ANALYSIS JSON")
    print("=" * 60)
    print()

    # Parse both sources
    print("Parsing TOP_RESEARCHERS.md...")
    md_data = parse_top_researchers_md()
    print(f"  Found {len(md_data)} researchers")

    print("Parsing researcher_analysis.txt...")
    txt_data = parse_researcher_analysis_txt()
    print(f"  Found {len(txt_data)} researchers")

    # Merge data
    print("\nMerging researcher data...")
    researchers = merge_researcher_data(md_data, txt_data)
    print(f"  Final count: {len(researchers)} researchers")

    # Create output structure
    output = {
        "papers_analyzed": 90,
        "total_citations": 2586,
        "unique_researchers": len(researchers),
        "top_researchers": researchers,
        "analysis_date": "2026-02-18"
    }

    # Save to JSON
    output_file = Path("citation_data/citation_analysis.json")
    print(f"\nSaving to {output_file}...")

    with open(output_file, 'w') as f:
        json.dump(output, f, indent=2)

    print("✓ JSON file regenerated successfully")

    # Validate
    print("\nValidating JSON...")
    try:
        with open(output_file) as f:
            data = json.load(f)
        print("✓ JSON is valid")

        # Check for issues
        issues = []
        for r in data['top_researchers']:
            if not r.get('institution'):
                issues.append(f"{r['name']}: missing institution")
            if not r.get('research_areas'):
                issues.append(f"{r['name']}: missing research areas")
            if 'Traceback' in r.get('institution', ''):
                issues.append(f"{r['name']}: has Traceback in institution")

        if issues:
            print("\n⚠ Issues found:")
            for issue in issues:
                print(f"  - {issue}")
        else:
            print("✓ No issues found")

        print(f"\nTop 3 researchers:")
        for r in data['top_researchers'][:3]:
            print(f"  {r['rank']}. {r['name']} ({r['score']}/10) - {r['institution']}")
            print(f"     Citations: {r['citation_count']}")

    except json.JSONDecodeError as e:
        print(f"✗ JSON validation failed: {e}")

    print("\n" + "=" * 60)
    print("DONE")
    print("=" * 60)

if __name__ == "__main__":
    main()
