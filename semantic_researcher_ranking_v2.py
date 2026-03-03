#!/usr/bin/env python3
"""
Semantic Researcher Ranking System v2

Enhanced version with author name filtering to remove metadata artifacts.
"""

import json
import re
from semantic_researcher_ranking import SemanticResearcherRanking, ResearcherScore
from typing import List, Dict
from pathlib import Path
from datetime import datetime
import numpy as np


class SemanticResearcherRankingV2(SemanticResearcherRanking):
    """Enhanced version with better author filtering."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Patterns to exclude from author names
        self.exclude_patterns = [
            r'(?i)university',
            r'(?i)institute',
            r'(?i)college',
            r'(?i)total\s+(citations|downloads)',
            r'(?i)open\s+access',
            r'(?i)copyright',
            r'(?i)all\s+rights\s+reserved',
            r'(?i)federal',
            r'(?i)carnegie\s+mellon',
            r'(?i)stanford',
            r'(?i)harvard',
            r'(?i)berkeley',
            r'(?i)mit\b',
            r'(?i)school\s+of',
            r'(?i)department\s+of',
            r'(?i)state\s+university',
            r'(?i)united\s+states',
            r'(?i)^(north|south|east|west)',  # Directions (North Carolina State, etc.)
            r'(?i)(ann\s+arbor|la\s+jolla|san\s+luis\s+obispo)',  # City names
            r'(?i)^[A-Z]{2,}$',  # All caps acronyms (likely institutions)
        ]

    def is_valid_author_name(self, name: str) -> bool:
        """
        Check if a name is a valid author (not metadata artifact).

        Args:
            name: Author name to validate

        Returns:
            True if valid author name, False otherwise
        """
        if not name or name == "Unknown":
            return False

        # Check against exclude patterns
        for pattern in self.exclude_patterns:
            if re.search(pattern, name):
                return False

        # Must have at least 2 characters
        if len(name) < 2:
            return False

        # Should contain at least one letter
        if not re.search(r'[a-zA-Z]', name):
            return False

        # Heuristic: Real author names typically have 2-5 words
        word_count = len(name.split())
        if word_count == 1 or word_count > 6:
            # Allow single names if they look like surnames
            if word_count == 1 and not re.search(r'(?i)(university|institute|college|total|access)', name):
                pass  # OK
            elif word_count > 6:
                return False

        return True

    def extract_authors_from_papers(
        self,
        min_similarity: float = 0.3,
        priority_boost: float = 1.2,
        priority_threshold: float = 0.25
    ) -> Dict[str, ResearcherScore]:
        """
        Extract and rank authors with filtering for valid names.
        """
        # Get base results
        researchers = super().extract_authors_from_papers(
            min_similarity, priority_boost, priority_threshold
        )

        # Filter out invalid author names
        valid_researchers = {}
        filtered_count = 0

        for name, researcher in researchers.items():
            if self.is_valid_author_name(name):
                valid_researchers[name] = researcher
            else:
                filtered_count += 1

        print(f"\nFiltered out {filtered_count} invalid author names")
        print(f"Remaining valid researchers: {len(valid_researchers)}")

        return valid_researchers


def main():
    """Run enhanced semantic researcher ranking."""
    print("=" * 60)
    print("SEMANTIC RESEARCHER RANKING V2 (ENHANCED)")
    print("=" * 60)

    ranker = SemanticResearcherRankingV2()

    # Rank researchers
    ranked = ranker.rank_researchers(
        top_n=50,
        min_similarity=0.3,
        priority_boost=1.2,
        priority_threshold=0.25
    )

    # Save results
    output_dir = Path("/Users/hudsonmitchell-pullman/research-mcp/citation_data")

    # Save v2 results separately
    v2_file = output_dir / "semantic_ranked_researchers_v2.json"
    v2_data = {
        "total_researchers": len(ranked),
        "ranking_method": "semantic_similarity_v2_filtered",
        "ranked_at": datetime.now().isoformat(),
        "filtering": {
            "excluded_patterns": ranker.exclude_patterns,
            "note": "Metadata artifacts filtered out"
        },
        "researchers": [
            {
                "rank": i + 1,
                "name": r.name,
                "semantic_score": r.semantic_score,
                "avg_similarity": r.avg_similarity,
                "paper_count": r.paper_count,
                "citation_count": r.citation_count,
                "institution": r.institution,
                "research_areas": r.research_areas,
                "top_papers": r.top_papers,
                "s2_author_id": r.s2_author_id,
                "h_index": r.h_index,
                "s2_citation_count": r.s2_citation_count,
                "why_relevant": r.why_relevant,
                "note_alignments": r.note_alignments
            }
            for i, r in enumerate(ranked)
        ]
    }

    with open(v2_file, 'w') as f:
        json.dump(v2_data, f, indent=2)
    print(f"\n✓ Saved enhanced results to: {v2_file}")

    # Print summary
    print(f"\n{'=' * 60}")
    print(f"TOP {min(20, len(ranked))} RESEARCHERS (V2 FILTERED)")
    print(f"{'=' * 60}\n")

    for i, r in enumerate(ranked[:20], 1):
        print(f"{i}. {r.name}")
        print(f"   Semantic Score: {r.semantic_score:.3f} (avg: {r.avg_similarity:.3f})")
        print(f"   Papers: {r.paper_count} | Citations: {r.citation_count}")
        print(f"   Institution: {r.institution}")
        if r.h_index:
            print(f"   H-Index: {r.h_index}")
        if r.research_areas:
            print(f"   Areas: {', '.join(r.research_areas)}")
        print(f"   Top paper: {r.top_papers[0]['title'][:70]}..." if r.top_papers else "")
        print()

    # Highlight specific researchers of interest
    print(f"\n{'=' * 60}")
    print("RESEARCHERS OF SPECIAL INTEREST")
    print(f"{'=' * 60}\n")

    target_researchers = [
        "Kenneth Koedinger", "Ken Koedinger",
        "Chris Piech", "Christopher Piech",
        "Armando Fox",
        "Dan Garcia", "Daniel Garcia",
        "Mark Guzdial"
    ]

    found_targets = []
    for i, r in enumerate(ranked, 1):
        for target in target_researchers:
            if target.lower() in r.name.lower():
                found_targets.append((i, r))
                print(f"✓ FOUND: {r.name} (Rank #{i})")
                print(f"  Semantic Score: {r.semantic_score:.3f}")
                print(f"  Papers: {r.paper_count} | Avg Similarity: {r.avg_similarity:.3f}")
                print(f"  Institution: {r.institution}")
                print(f"  Top Paper: {r.top_papers[0]['title']}" if r.top_papers else "")
                print()

    if not found_targets:
        print("None of the target researchers found in current corpus.")
        print("Consider expanding paper collection or using targeted S2 search.")

    return ranked


if __name__ == "__main__":
    main()
