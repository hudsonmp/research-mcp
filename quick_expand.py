#!/usr/bin/env python3
"""
Quick Researcher List Expander

Merges citation and semantic data without full S2 enrichment for speed.
"""

import json
from pathlib import Path
from datetime import datetime


def main():
    print("\n" + "=" * 60)
    print("QUICK RESEARCHER LIST EXPANDER")
    print("=" * 60)

    # Load existing researchers
    print("\nLoading existing researchers...")
    with open("citation_data/enriched_researchers.json", 'r') as f:
        existing_data = json.load(f)
    existing = existing_data.get("enriched_researchers", [])
    print(f"  Loaded {len(existing)} existing researchers")

    # Load semantic researchers
    print("\nLoading semantic researchers...")
    with open("citation_data/semantic_analysis_from_notes.json", 'r') as f:
        semantic_data = json.load(f)
    semantic = semantic_data.get("researchers", [])
    print(f"  Loaded {len(semantic)} semantic researchers")

    # Merge by name
    merged = {}

    # Add existing researchers
    for r in existing:
        name = r["name"]
        merged[name] = {
            **r,
            "source": "citation",
            "has_semantic": False
        }

    # Add/merge semantic researchers
    for r in semantic:
        name = r["name"]

        # Clean up the name (remove brackets and extra quotes)
        clean_name = name.strip("[]'\"")

        if clean_name in merged:
            # Merge
            merged[clean_name]["semantic_score"] = r.get("total_semantic_score", 0)
            merged[clean_name]["semantic_avg_sim"] = r.get("avg_similarity", 0)
            merged[clean_name]["has_semantic"] = True
            merged[clean_name]["source"] = "both"
        else:
            # New researcher
            merged[clean_name] = {
                "name": clean_name,
                "semantic_score": r.get("total_semantic_score", 0),
                "semantic_avg_sim": r.get("avg_similarity", 0),
                "paper_count": r.get("paper_count", 0),
                "citation_count": 0,
                "source": "semantic",
                "has_semantic": True,
                "papers": r.get("papers", [])
            }

    # Calculate composite scores
    print("\nRanking researchers...")
    researchers = []

    # Target researchers
    targets = ["Ken Koedinger", "Kenneth Koedinger", "Chris Piech", "Armando Fox", "Dan Garcia", "Mark Guzdial"]

    for name, data in merged.items():
        # Calculate score
        score = 0.0

        # Semantic score (highest weight)
        if "semantic_score" in data:
            score += data["semantic_score"] * 2.0

        # Citation count
        if "citation_count" in data:
            score += data["citation_count"] * 1.0

        # H-index bonus
        if "s2_h_index" in data and data["s2_h_index"]:
            score += data["s2_h_index"] * 1.5

        # Target researcher bonus
        is_target = any(t.lower() in name.lower() for t in targets)
        if is_target:
            score += 50.0
            data["is_target"] = True

        # Priority institution bonus
        inst = data.get("institution", "").lower()
        if any(x in inst for x in ["carnegie mellon", "stanford", "mit", "berkeley"]):
            score += 10.0
            data["is_priority"] = True

        data["composite_score"] = score
        researchers.append(data)

    # Sort by score
    researchers.sort(key=lambda x: x["composite_score"], reverse=True)

    # Add rank
    for i, r in enumerate(researchers, 1):
        r["rank"] = i

    # Take top 100
    top_100 = researchers[:100]

    # Save
    print("\nSaving expanded list...")
    output = {
        "total_researchers": len(top_100),
        "expansion_method": "semantic_plus_citation_merged",
        "expanded_at": datetime.now().isoformat(),
        "metadata": {
            "original_count": len(existing),
            "semantic_count": len(semantic),
            "merged_count": len(merged),
            "final_count": len(top_100)
        },
        "researchers": top_100
    }

    with open("citation_data/enriched_researchers_expanded.json", 'w') as f:
        json.dump(output, f, indent=2)

    print(f"✓ Saved to: citation_data/enriched_researchers_expanded.json")

    # Print summary
    print(f"\n{'=' * 60}")
    print("EXPANSION SUMMARY")
    print(f"{'=' * 60}")
    print(f"Total researchers: {len(top_100)}")
    print(f"From citation: {sum(1 for r in top_100 if r['source'] == 'citation')}")
    print(f"From semantic: {sum(1 for r in top_100 if r['source'] == 'semantic')}")
    print(f"From both: {sum(1 for r in top_100 if r['source'] == 'both')}")
    print(f"Target researchers: {sum(1 for r in top_100 if r.get('is_target', False))}")
    print(f"Priority institutions: {sum(1 for r in top_100 if r.get('is_priority', False))}")

    # Print top 30
    print(f"\n{'=' * 60}")
    print("TOP 30 RESEARCHERS")
    print(f"{'=' * 60}")
    for r in top_100[:30]:
        print(f"{r['rank']:2d}. {r['name']}")
        print(f"    Score: {r['composite_score']:.1f} | Source: {r['source']}")
        if r.get("is_target"):
            print(f"    ⭐ TARGET RESEARCHER")
        if r.get("is_priority"):
            print(f"    🎓 Priority Institution")

    return top_100


if __name__ == "__main__":
    main()
