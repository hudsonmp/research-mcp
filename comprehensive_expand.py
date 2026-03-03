#!/usr/bin/env python3
"""
Comprehensive Researcher Expansion

Extracts ALL authors from ChromaDB papers, performs semantic ranking,
and expands to 50-100 researchers with focus on target researchers.
"""

import json
import re
import chromadb
from chromadb.config import Settings
from pathlib import Path
from datetime import datetime
from collections import defaultdict
from sentence_transformers import SentenceTransformer


def is_metadata_artifact(name: str) -> bool:
    """Check if name is metadata artifact."""
    artifacts = [
        r'(?i)university', r'(?i)institute', r'(?i)college',
        r'(?i)total\s+(citations|downloads)', r'(?i)open\s+access',
        r'(?i)copyright', r'(?i)all\s+rights\s+reserved',
        r'(?i)school\s+of', r'(?i)department\s+of',
        r'(?i)state\s+university', r'(?i)united\s+states',
        r'(?i)^(north|south|east|west)', r'^[A-Z]{2,}$',
        r'^\d+$', r'^[^a-zA-Z]+$',
    ]
    for pattern in artifacts:
        if re.search(pattern, name):
            return True
    if len(name) < 3 or not re.search(r'[a-zA-Z]', name):
        return True
    return False


def extract_authors_from_papers(chroma_path: str = "chroma_db") -> dict:
    """Extract all authors from papers in ChromaDB."""
    print(f"\n{'=' * 60}")
    print("EXTRACTING AUTHORS FROM CHROMADB")
    print(f"{'=' * 60}")

    client = chromadb.PersistentClient(
        path=chroma_path,
        settings=Settings(anonymized_telemetry=False)
    )

    collection = client.get_collection('research_papers')
    all_data = collection.get()

    print(f"Total chunks in collection: {len(all_data['ids'])}")

    # Track authors by paper
    author_papers = defaultdict(lambda: {"papers": set(), "chunks": []})

    for i, (metadata, text, chunk_id) in enumerate(zip(all_data['metadatas'], all_data['documents'], all_data['ids'])):
        if 'authors' in metadata:
            authors_str = metadata['authors']
            filename = metadata.get('filename', 'unknown')
            title = metadata.get('title', 'unknown')

            # Split authors
            parts = re.split(r'[,;&]|\band\b', authors_str)
            for part in parts:
                clean_name = part.strip().strip('[]\'\"')

                if clean_name and not is_metadata_artifact(clean_name):
                    author_papers[clean_name]["papers"].add(filename)
                    author_papers[clean_name]["chunks"].append({
                        "text": text,
                        "filename": filename,
                        "title": title,
                        "chunk_id": chunk_id
                    })

    # Convert sets to lists
    authors = {}
    for name, data in author_papers.items():
        authors[name] = {
            "name": name,
            "paper_count": len(data["papers"]),
            "chunk_count": len(data["chunks"]),
            "papers": list(data["papers"]),
            "chunks": data["chunks"][:10]  # Keep first 10 chunks for reference
        }

    print(f"Extracted {len(authors)} unique authors")
    return authors


def perform_semantic_ranking(
    authors: dict,
    model_name: str = "all-MiniLM-L6-v2"
) -> dict:
    """Perform semantic ranking on authors based on research queries."""
    print(f"\n{'=' * 60}")
    print("SEMANTIC RANKING")
    print(f"{'=' * 60}")

    # Load embedding model
    print(f"Loading model: {model_name}")
    model = SentenceTransformer(model_name)

    # Research interest queries
    queries = [
        "requirement engineering education software engineering pedagogy",
        "AI large language models computer science education programming",
        "educational technology learning analytics CS courses",
        "automated feedback programming assignments code review",
        "intelligent tutoring systems software engineering",
        "novice programmer learning debugging problem solving",
        "code generation AI assistants programming education",
    ]

    # Generate query embeddings
    print("Generating query embeddings...")
    query_embeddings = model.encode(queries)

    # Score each author
    print("Scoring authors...")
    for i, (name, data) in enumerate(authors.items()):
        if (i + 1) % 50 == 0:
            print(f"  Processed {i+1}/{len(authors)} authors")

        # Get author's chunk texts (up to 5)
        chunk_texts = [c["text"] for c in data["chunks"][:5]]

        if not chunk_texts:
            data["semantic_score"] = 0.0
            data["avg_similarity"] = 0.0
            continue

        # Generate embeddings for author's chunks
        chunk_embeddings = model.encode(chunk_texts)

        # Calculate average similarity to queries
        similarities = []
        for chunk_emb in chunk_embeddings:
            for query_emb in query_embeddings:
                # Cosine similarity
                sim = float(chunk_emb @ query_emb / (
                    (chunk_emb @ chunk_emb) ** 0.5 * (query_emb @ query_emb) ** 0.5
                ))
                similarities.append(sim)

        if similarities:
            data["semantic_score"] = sum(similarities)
            data["avg_similarity"] = sum(similarities) / len(similarities)
        else:
            data["semantic_score"] = 0.0
            data["avg_similarity"] = 0.0

    print(f"✓ Semantic scoring complete")
    return authors


def merge_with_existing(authors: dict, existing_path: str) -> dict:
    """Merge with existing enriched researchers."""
    print(f"\n{'=' * 60}")
    print("MERGING WITH EXISTING DATA")
    print(f"{'=' * 60}")

    with open(existing_path, 'r') as f:
        existing_data = json.load(f)

    existing = {r["name"]: r for r in existing_data["enriched_researchers"]}

    merged = {}
    for name, data in authors.items():
        if name in existing:
            # Merge
            merged[name] = {
                **existing[name],
                **data,
                "source": "both",
                "citation_count": existing[name].get("citation_count", 0),
                "s2_enriched": existing[name].get("s2_enriched", False)
            }
        else:
            merged[name] = {
                **data,
                "source": "new",
                "citation_count": 0
            }

    print(f"Total merged researchers: {len(merged)}")
    return merged


def rank_and_save(researchers: dict, output_path: str):
    """Rank researchers and save top 100."""
    print(f"\n{'=' * 60}")
    print("RANKING RESEARCHERS")
    print(f"{'=' * 60}")

    targets = ["Ken Koedinger", "Kenneth Koedinger", "Chris Piech", "Armando Fox", "Dan Garcia", "Mark Guzdial"]

    ranked = []
    for name, data in researchers.items():
        # Calculate composite score
        score = 0.0

        # Semantic score (highest weight)
        score += data.get("semantic_score", 0) * 2.0

        # Paper count
        score += data.get("paper_count", 0) * 0.5

        # Citation count
        score += data.get("citation_count", 0) * 1.0

        # H-index
        if "s2_h_index" in data and data["s2_h_index"]:
            score += data["s2_h_index"] * 1.5

        # Target bonus
        is_target = any(t.lower() in name.lower() for t in targets)
        if is_target:
            score += 100.0
            data["is_target"] = True

        # Priority institution bonus
        inst = str(data.get("institution", "")) + str(data.get("s2_affiliations", ""))
        if any(x in inst.lower() for x in ["carnegie mellon", "stanford", "mit", "berkeley"]):
            score += 15.0
            data["is_priority"] = True

        data["composite_score"] = score
        ranked.append(data)

    # Sort
    ranked.sort(key=lambda x: x["composite_score"], reverse=True)

    # Add rank
    for i, r in enumerate(ranked, 1):
        r["rank"] = i

    # Take top 100
    top_100 = ranked[:100]

    # Remove chunks (too large for JSON)
    for r in top_100:
        if "chunks" in r:
            del r["chunks"]

    # Save
    output_data = {
        "total_researchers": len(top_100),
        "expansion_method": "comprehensive_chromadb_extraction",
        "expanded_at": datetime.now().isoformat(),
        "metadata": {
            "total_extracted": len(researchers),
            "filtered_to": len(top_100)
        },
        "researchers": top_100
    }

    with open(output_path, 'w') as f:
        json.dump(output_data, f, indent=2)

    print(f"✓ Saved to: {output_path}")

    # Print summary
    print(f"\n{'=' * 60}")
    print("EXPANSION SUMMARY")
    print(f"{'=' * 60}")
    print(f"Total researchers: {len(top_100)}")
    print(f"Target researchers: {sum(1 for r in top_100 if r.get('is_target', False))}")
    print(f"Priority institutions: {sum(1 for r in top_100 if r.get('is_priority', False))}")
    print(f"S2 enriched: {sum(1 for r in top_100 if r.get('s2_enriched', False))}")

    # Print top 40
    print(f"\n{'=' * 60}")
    print("TOP 40 RESEARCHERS")
    print(f"{'=' * 60}")
    for r in top_100[:40]:
        flags = []
        if r.get("is_target"):
            flags.append("⭐ TARGET")
        if r.get("is_priority"):
            flags.append("🎓 PRIORITY")

        print(f"{r['rank']:2d}. {r['name']}")
        print(f"    Score: {r['composite_score']:.1f} | Papers: {r.get('paper_count', 0)} | "
              f"Sem: {r.get('avg_similarity', 0):.3f}")
        if flags:
            print(f"    {' '.join(flags)}")

    return top_100


def main():
    print("\n" + "=" * 60)
    print("COMPREHENSIVE RESEARCHER EXPANSION")
    print("=" * 60)

    # Step 1: Extract all authors from ChromaDB
    authors = extract_authors_from_papers()

    # Step 2: Perform semantic ranking
    authors = perform_semantic_ranking(authors)

    # Step 3: Merge with existing enriched data
    merged = merge_with_existing(authors, "citation_data/enriched_researchers.json")

    # Step 4: Rank and save top 100
    top_100 = rank_and_save(merged, "citation_data/enriched_researchers_expanded.json")

    # Also save a report
    report = {
        "summary": "Comprehensive expansion using all ChromaDB authors",
        "total_extracted": len(authors),
        "total_final": len(top_100),
        "target_researchers_found": [
            r["name"] for r in top_100 if r.get("is_target", False)
        ],
        "methodology": [
            "1. Extracted all unique authors from ChromaDB papers collection",
            "2. Performed semantic similarity scoring against research queries",
            "3. Merged with existing citation-mined researchers",
            "4. Ranked by composite score (semantic + citations + h-index + bonuses)",
            "5. Selected top 100 researchers"
        ]
    }

    with open("citation_data/expansion_report.json", 'w') as f:
        json.dump(report, f, indent=2)

    print(f"\n✓ Report saved to: citation_data/expansion_report.json")

    return top_100


if __name__ == "__main__":
    main()
