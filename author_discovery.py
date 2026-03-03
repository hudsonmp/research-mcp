#!/usr/bin/env python3
"""
Author Discovery via Conceptual Alignment

Finds authors whose papers match conceptually with user's Google Docs notes.
Uses semantic similarity between notes and paper chunks to rank authors.
"""

import json
import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer
from pathlib import Path
from typing import List, Dict, Tuple
from collections import defaultdict
from datetime import datetime


class AuthorDiscovery:
    """
    Discovers authors aligned with user's research interests by analyzing
    semantic overlap between Google Docs notes and research papers.
    """

    def __init__(
        self,
        papers_db_path: str = "/Users/hudsonmitchell-pullman/research-mcp/chroma_db",
        notes_db_path: str = "/Users/hudsonmitchell-pullman/research-mcp/chroma_db_notes",
        model_name: str = "all-MiniLM-L6-v2"
    ):
        """
        Initialize author discovery system.

        Args:
            papers_db_path: Path to papers ChromaDB
            notes_db_path: Path to notes ChromaDB
            model_name: Embedding model name
        """
        print("Initializing Author Discovery System...")

        # Load embedding model
        print(f"Loading model: {model_name}")
        self.embedding_model = SentenceTransformer(model_name)

        # Initialize papers database
        print(f"Loading papers DB: {papers_db_path}")
        self.papers_client = chromadb.PersistentClient(
            path=papers_db_path,
            settings=Settings(anonymized_telemetry=False)
        )
        self.papers_collection = self.papers_client.get_collection("research_papers")

        # Initialize notes database
        print(f"Loading notes DB: {notes_db_path}")
        self.notes_client = chromadb.PersistentClient(
            path=notes_db_path,
            settings=Settings(anonymized_telemetry=False)
        )
        self.notes_collection = self.notes_client.get_collection("research_notes")

        print("Initialization complete\n")

    def find_matching_papers_for_note(
        self,
        note_text: str,
        top_k: int = 10
    ) -> List[Dict]:
        """
        Find papers most similar to a note.

        Args:
            note_text: Text content of the note
            top_k: Number of top matching papers

        Returns:
            List of matching paper chunks with metadata
        """
        # Generate embedding for note
        note_embedding = self.embedding_model.encode([note_text]).tolist()

        # Search papers collection
        results = self.papers_collection.query(
            query_embeddings=note_embedding,
            n_results=top_k
        )

        # Format results
        matches = []
        if results["documents"] and results["documents"][0]:
            for i, doc in enumerate(results["documents"][0]):
                matches.append({
                    "text": doc,
                    "metadata": results["metadatas"][0][i],
                    "similarity": 1 - results["distances"][0][i],
                    "id": results["ids"][0][i]
                })

        return matches

    def discover_aligned_authors(
        self,
        top_k_papers_per_note: int = 10,
        min_similarity: float = 0.3
    ) -> Dict:
        """
        Discover authors aligned with user's notes.

        Process:
        1. For each note, find top-k most similar paper chunks
        2. Extract authors from matching papers
        3. Weight authors by: similarity_score * frequency
        4. Rank authors by weighted score

        Args:
            top_k_papers_per_note: How many papers to match per note
            min_similarity: Minimum similarity threshold

        Returns:
            Dict with ranked authors and alignment details
        """
        print("=" * 60)
        print("DISCOVERING ALIGNED AUTHORS")
        print("=" * 60)

        # Get all notes
        print("\nStep 1: Loading notes...")
        notes_data = self.notes_collection.get()

        # Group chunks by doc_id to get unique notes
        notes_by_doc = defaultdict(list)
        for i, metadata in enumerate(notes_data["metadatas"]):
            doc_id = metadata["doc_id"]
            notes_by_doc[doc_id].append({
                "text": notes_data["documents"][i],
                "metadata": metadata
            })

        print(f"Found {len(notes_by_doc)} unique notes")

        # Track author scores
        author_scores = defaultdict(lambda: {
            "total_score": 0.0,
            "paper_count": 0,
            "matching_papers": [],
            "note_alignments": []
        })

        # Process each note
        print(f"\nStep 2: Finding matching papers for each note...")
        note_to_papers_mapping = {}

        for doc_id, chunks in notes_by_doc.items():
            note_title = chunks[0]["metadata"]["title"]
            print(f"\n  Processing: {note_title}")

            # Combine all chunks for this note
            note_text = " ".join([chunk["text"] for chunk in chunks])

            # Find matching papers
            matches = self.find_matching_papers_for_note(
                note_text,
                top_k=top_k_papers_per_note
            )

            # Filter by similarity threshold
            matches = [m for m in matches if m["similarity"] >= min_similarity]

            print(f"    Found {len(matches)} matching papers (similarity >= {min_similarity})")

            # Store mapping
            note_to_papers_mapping[doc_id] = {
                "title": note_title,
                "matches": matches
            }

            # Extract authors and update scores
            paper_authors_seen = set()  # Track papers to avoid double-counting

            for match in matches:
                filename = match["metadata"]["filename"]
                authors_str = match["metadata"]["authors"]
                similarity = match["similarity"]
                paper_title = match["metadata"]["title"]

                # Skip if we've already counted this paper for this note
                if filename in paper_authors_seen:
                    continue
                paper_authors_seen.add(filename)

                # Parse authors (stored as string, comma-separated)
                authors = [a.strip() for a in authors_str.split(",") if a.strip()]

                # Update author scores
                for author in authors:
                    author_scores[author]["total_score"] += similarity
                    author_scores[author]["paper_count"] += 1

                    # Track matching paper
                    if filename not in [p["filename"] for p in author_scores[author]["matching_papers"]]:
                        author_scores[author]["matching_papers"].append({
                            "filename": filename,
                            "title": paper_title,
                            "similarity": similarity
                        })

                    # Track note alignment
                    author_scores[author]["note_alignments"].append({
                        "note_title": note_title,
                        "note_doc_id": doc_id,
                        "similarity": similarity
                    })

        # Rank authors
        print(f"\nStep 3: Ranking authors...")
        ranked_authors = []

        for author, data in author_scores.items():
            # Calculate weighted score
            weighted_score = data["total_score"] * (1 + 0.1 * data["paper_count"])

            # Deduplicate matching papers
            unique_papers = {p["filename"]: p for p in data["matching_papers"]}.values()

            ranked_authors.append({
                "name": author,
                "weighted_score": weighted_score,
                "avg_similarity": data["total_score"] / max(1, len(data["note_alignments"])),
                "paper_count": data["paper_count"],
                "unique_papers": len(unique_papers),
                "matching_papers": sorted(
                    list(unique_papers),
                    key=lambda x: x["similarity"],
                    reverse=True
                )[:5],  # Top 5 papers
                "note_alignments": sorted(
                    data["note_alignments"],
                    key=lambda x: x["similarity"],
                    reverse=True
                )[:3]  # Top 3 note alignments
            })

        # Sort by weighted score
        ranked_authors.sort(key=lambda x: x["weighted_score"], reverse=True)

        # Build result
        result = {
            "total_notes": len(notes_by_doc),
            "total_authors": len(ranked_authors),
            "min_similarity": min_similarity,
            "top_k_papers_per_note": top_k_papers_per_note,
            "ranked_authors": ranked_authors,
            "note_to_papers_mapping": note_to_papers_mapping,
            "analyzed_at": datetime.now().isoformat()
        }

        # Print summary
        print(f"\n{'=' * 60}")
        print(f"AUTHOR DISCOVERY RESULTS")
        print(f"{'=' * 60}")
        print(f"Total notes analyzed: {len(notes_by_doc)}")
        print(f"Total authors found: {len(ranked_authors)}")
        print(f"\nTop 10 aligned authors:\n")

        for i, author in enumerate(ranked_authors[:10], 1):
            print(f"{i}. {author['name']}")
            print(f"   Weighted Score: {author['weighted_score']:.2f}")
            print(f"   Avg Similarity: {author['avg_similarity']:.3f}")
            print(f"   Matching Papers: {author['unique_papers']}")
            print()

        return result

    def save_results(self, results: Dict, output_path: str):
        """Save results to JSON file."""
        with open(output_path, 'w') as f:
            json.dump(results, f, indent=2)
        print(f"\nResults saved to: {output_path}")


def main():
    """Run author discovery."""
    discovery = AuthorDiscovery()

    # Discover aligned authors
    results = discovery.discover_aligned_authors(
        top_k_papers_per_note=10,
        min_similarity=0.3
    )

    # Save results
    output_path = "/Users/hudsonmitchell-pullman/research-mcp/citation_data/aligned_authors.json"
    discovery.save_results(results, output_path)

    # Return top 30 authors for next phase
    top_30_authors = results["ranked_authors"][:30]
    print(f"\n{'=' * 60}")
    print(f"TOP 30 AUTHORS FOR PHD STUDENT DISCOVERY")
    print(f"{'=' * 60}")
    for i, author in enumerate(top_30_authors, 1):
        print(f"{i}. {author['name']} (score: {author['weighted_score']:.2f})")

    return results


if __name__ == "__main__":
    main()
