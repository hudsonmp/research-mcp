#!/usr/bin/env python3
"""
Researcher List Expander

Expands the researcher list from 15 to 50-100 using semantic analysis,
enriches with Semantic Scholar data, and prioritizes CMU/Stanford/MIT researchers.
"""

import json
import time
from pathlib import Path
from typing import List, Dict, Optional
from datetime import datetime
from semanticscholar import SemanticScholar
from collections import defaultdict


class ResearcherListExpander:
    """
    Expands and enriches researcher list using semantic analysis.
    """

    def __init__(self):
        """Initialize expander with Semantic Scholar API."""
        self.s2 = SemanticScholar()
        self.priority_institutions = ["Carnegie Mellon", "Stanford", "MIT", "Berkeley"]
        self.target_researchers = [
            "Ken Koedinger",
            "Chris Piech",
            "Armando Fox",
            "Dan Garcia",
            "Mark Guzdial"
        ]

    def load_existing_researchers(self, path: str) -> List[Dict]:
        """Load existing enriched researchers."""
        with open(path, 'r') as f:
            data = json.load(f)
        return data.get("enriched_researchers", [])

    def load_semantic_researchers(self, path: str) -> List[Dict]:
        """Load semantically discovered researchers."""
        with open(path, 'r') as f:
            data = json.load(f)
        return data.get("researchers", [])

    def merge_researcher_data(
        self,
        existing: List[Dict],
        semantic: List[Dict]
    ) -> Dict[str, Dict]:
        """
        Merge existing and semantic researcher data.

        Args:
            existing: Existing enriched researchers (citation-based)
            semantic: Semantic analysis researchers

        Returns:
            Dict mapping name to merged data
        """
        merged = {}

        # Add existing researchers
        for researcher in existing:
            name = researcher["name"]
            merged[name] = {
                **researcher,
                "source": "citation_mining",
                "has_semantic_data": False
            }

        # Add/merge semantic researchers
        for researcher in semantic:
            name = researcher["name"]

            if name in merged:
                # Merge data
                merged[name]["semantic_score"] = researcher.get("total_semantic_score", 0)
                merged[name]["semantic_avg_similarity"] = researcher.get("avg_similarity", 0)
                merged[name]["semantic_paper_count"] = researcher.get("paper_count", 0)
                merged[name]["has_semantic_data"] = True
                merged[name]["source"] = "both"
            else:
                # New researcher from semantic analysis
                merged[name] = {
                    "name": name,
                    "semantic_score": researcher.get("total_semantic_score", 0),
                    "semantic_avg_similarity": researcher.get("avg_similarity", 0),
                    "semantic_paper_count": researcher.get("paper_count", 0),
                    "citation_count": 0,
                    "source": "semantic_only",
                    "has_semantic_data": True,
                    "papers": researcher.get("papers", [])
                }

        return merged

    def search_semantic_scholar(self, author_name: str) -> Optional[Dict]:
        """
        Search for author on Semantic Scholar.

        Args:
            author_name: Author name to search

        Returns:
            Author data or None
        """
        try:
            time.sleep(0.5)  # Rate limiting

            # Search for author
            results = self.s2.search_author(author_name, limit=5)

            if not results:
                return None

            # Find best match
            best_match = None
            best_score = 0

            for author in results:
                # Simple name matching
                author_name_lower = author_name.lower()
                result_name_lower = author.name.lower()

                # Calculate similarity (simple substring matching)
                if author_name_lower in result_name_lower or result_name_lower in author_name_lower:
                    score = len(set(author_name_lower.split()) & set(result_name_lower.split()))
                    if score > best_score:
                        best_score = score
                        best_match = author

            if best_match:
                return {
                    "s2_author_id": best_match.authorId,
                    "name": best_match.name,
                    "h_index": getattr(best_match, 'hIndex', None),
                    "citation_count": getattr(best_match, 'citationCount', None),
                    "paper_count": getattr(best_match, 'paperCount', None),
                    "url": f"https://www.semanticscholar.org/author/{best_match.authorId}",
                    "affiliations": getattr(best_match, 'affiliations', [])
                }

            return None

        except Exception as e:
            print(f"  Error searching for {author_name}: {e}")
            return None

    def enrich_with_semantic_scholar(
        self,
        researchers: Dict[str, Dict],
        skip_existing: bool = True
    ) -> Dict[str, Dict]:
        """
        Enrich researchers with Semantic Scholar data.

        Args:
            researchers: Dict of researchers to enrich
            skip_existing: Skip researchers already enriched

        Returns:
            Enriched researchers dict
        """
        print(f"\n{'=' * 60}")
        print("ENRICHING WITH SEMANTIC SCHOLAR")
        print(f"{'=' * 60}")

        enriched_count = 0
        skipped_count = 0
        failed_count = 0

        for i, (name, data) in enumerate(researchers.items(), 1):
            # Skip if already has S2 data and skip_existing is True
            if skip_existing and "s2_author_id" in data:
                skipped_count += 1
                continue

            print(f"[{i}/{len(researchers)}] Searching: {name}")

            # Search S2
            s2_data = self.search_semantic_scholar(name)

            if s2_data:
                # Add S2 data
                data["s2_enriched"] = True
                data["s2_author_id"] = s2_data["s2_author_id"]
                data["s2_h_index"] = s2_data["h_index"]
                data["s2_citation_count"] = s2_data["citation_count"]
                data["s2_paper_count"] = s2_data["paper_count"]
                data["s2_url"] = s2_data["url"]
                data["s2_affiliations"] = s2_data["affiliations"]

                # Check for priority institution
                data["is_priority_institution"] = any(
                    inst in str(s2_data["affiliations"])
                    for inst in self.priority_institutions
                )

                enriched_count += 1
                print(f"  ✓ Found (h-index: {s2_data['h_index']}, citations: {s2_data['citation_count']})")
            else:
                failed_count += 1
                print(f"  ✗ Not found")

        print(f"\n{'=' * 60}")
        print(f"Enriched: {enriched_count}")
        print(f"Skipped: {skipped_count}")
        print(f"Failed: {failed_count}")
        print(f"{'=' * 60}")

        return researchers

    def rank_researchers(
        self,
        researchers: Dict[str, Dict],
        weights: Optional[Dict[str, float]] = None
    ) -> List[Dict]:
        """
        Rank researchers using multiple signals.

        Args:
            researchers: Dict of researchers
            weights: Weights for different signals

        Returns:
            Sorted list of researchers
        """
        if weights is None:
            weights = {
                "semantic_score": 2.0,
                "citation_count": 1.0,
                "h_index": 1.5,
                "priority_institution": 10.0,
                "target_researcher": 20.0
            }

        ranked = []
        for name, data in researchers.items():
            # Calculate composite score
            score = 0.0

            # Semantic score
            if "semantic_score" in data:
                score += data["semantic_score"] * weights["semantic_score"]

            # Citation count (from corpus)
            if "citation_count" in data:
                score += data["citation_count"] * weights["citation_count"]

            # H-index
            if "s2_h_index" in data and data["s2_h_index"]:
                score += data["s2_h_index"] * weights["h_index"]

            # Priority institution bonus
            if data.get("is_priority_institution", False):
                score += weights["priority_institution"]

            # Target researcher bonus
            if any(target.lower() in name.lower() for target in self.target_researchers):
                score += weights["target_researcher"]
                data["is_target_researcher"] = True

            data["composite_score"] = score
            ranked.append(data)

        # Sort by composite score
        ranked.sort(key=lambda x: x["composite_score"], reverse=True)

        # Add rank
        for i, researcher in enumerate(ranked, 1):
            researcher["rank"] = i

        return ranked

    def save_expanded_list(
        self,
        researchers: List[Dict],
        output_path: str,
        metadata: Optional[Dict] = None
    ):
        """Save expanded researcher list."""
        output_data = {
            "total_researchers": len(researchers),
            "expansion_method": "semantic_plus_citation",
            "expanded_at": datetime.now().isoformat(),
            "metadata": metadata or {},
            "researchers": researchers
        }

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, 'w') as f:
            json.dump(output_data, f, indent=2)

        print(f"\n✓ Expanded list saved to: {output_path}")

    def generate_report(
        self,
        researchers: List[Dict],
        output_path: str
    ):
        """Generate analysis report."""
        report = {
            "summary": {
                "total_researchers": len(researchers),
                "from_citation_only": sum(1 for r in researchers if r.get("source") == "citation_mining"),
                "from_semantic_only": sum(1 for r in researchers if r.get("source") == "semantic_only"),
                "from_both": sum(1 for r in researchers if r.get("source") == "both"),
                "priority_institution": sum(1 for r in researchers if r.get("is_priority_institution", False)),
                "target_researchers_found": sum(1 for r in researchers if r.get("is_target_researcher", False)),
                "s2_enriched": sum(1 for r in researchers if r.get("s2_enriched", False))
            },
            "target_researchers": [
                {
                    "name": r["name"],
                    "rank": r["rank"],
                    "composite_score": r["composite_score"],
                    "institution": r.get("s2_affiliations", []),
                    "found": True
                }
                for r in researchers if r.get("is_target_researcher", False)
            ],
            "priority_institution_researchers": [
                {
                    "name": r["name"],
                    "rank": r["rank"],
                    "institution": r.get("s2_affiliations", [])
                }
                for r in researchers if r.get("is_priority_institution", False)
            ][:20],  # Top 20
            "top_20_overall": [
                {
                    "rank": r["rank"],
                    "name": r["name"],
                    "composite_score": r["composite_score"],
                    "source": r.get("source"),
                    "semantic_score": r.get("semantic_score", 0),
                    "citation_count": r.get("citation_count", 0),
                    "h_index": r.get("s2_h_index")
                }
                for r in researchers[:20]
            ]
        }

        with open(output_path, 'w') as f:
            json.dump(report, f, indent=2)

        print(f"✓ Report saved to: {output_path}")

        # Print summary
        print(f"\n{'=' * 60}")
        print("EXPANSION SUMMARY")
        print(f"{'=' * 60}")
        print(f"Total researchers: {report['summary']['total_researchers']}")
        print(f"  From citation only: {report['summary']['from_citation_only']}")
        print(f"  From semantic only: {report['summary']['from_semantic_only']}")
        print(f"  From both sources: {report['summary']['from_both']}")
        print(f"  At priority institutions: {report['summary']['priority_institution']}")
        print(f"  Target researchers found: {report['summary']['target_researchers_found']}")
        print(f"  Enriched with S2: {report['summary']['s2_enriched']}")


def main():
    """Main expansion workflow."""
    print("\n" + "=" * 60)
    print("RESEARCHER LIST EXPANDER")
    print("=" * 60)

    expander = ResearcherListExpander()

    # Load existing data
    print("\nLoading existing researchers...")
    existing = expander.load_existing_researchers(
        "/Users/hudsonmitchell-pullman/research-mcp/citation_data/enriched_researchers.json"
    )
    print(f"  Loaded {len(existing)} existing researchers")

    # Load semantic analysis results
    print("\nLoading semantic analysis results...")
    semantic_path = "/Users/hudsonmitchell-pullman/research-mcp/citation_data/semantic_analysis_from_notes.json"

    # Check if semantic analysis exists, if not use the v2 file
    if not Path(semantic_path).exists():
        semantic_path = "/Users/hudsonmitchell-pullman/research-mcp/citation_data/semantic_ranked_researchers_v2.json"

    semantic = expander.load_semantic_researchers(semantic_path)
    print(f"  Loaded {len(semantic)} semantic researchers")

    # Merge data
    print("\nMerging researcher data...")
    merged = expander.merge_researcher_data(existing, semantic)
    print(f"  Total unique researchers: {len(merged)}")

    # Enrich with Semantic Scholar
    enriched = expander.enrich_with_semantic_scholar(
        merged,
        skip_existing=True  # Skip already enriched
    )

    # Rank researchers
    print("\nRanking researchers...")
    ranked = expander.rank_researchers(enriched)

    # Take top 100
    top_100 = ranked[:100]

    # Save expanded list
    output_path = "/Users/hudsonmitchell-pullman/research-mcp/citation_data/enriched_researchers_expanded.json"
    expander.save_expanded_list(
        top_100,
        output_path,
        metadata={
            "original_count": len(existing),
            "semantic_count": len(semantic),
            "merged_count": len(merged),
            "final_count": len(top_100)
        }
    )

    # Generate report
    report_path = "/Users/hudsonmitchell-pullman/research-mcp/citation_data/expansion_report.json"
    expander.generate_report(top_100, report_path)

    # Print top researchers
    print(f"\n{'=' * 60}")
    print("TOP 25 RESEARCHERS")
    print(f"{'=' * 60}")
    for researcher in top_100[:25]:
        print(f"{researcher['rank']:2d}. {researcher['name']}")
        print(f"    Score: {researcher['composite_score']:.1f} | "
              f"Source: {researcher.get('source', 'unknown')} | "
              f"H-index: {researcher.get('s2_h_index', 'N/A')}")
        if researcher.get("is_target_researcher"):
            print(f"    ⭐ TARGET RESEARCHER")
        if researcher.get("is_priority_institution"):
            print(f"    🎓 Priority Institution")

    return top_100


if __name__ == "__main__":
    main()
