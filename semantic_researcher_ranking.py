#!/usr/bin/env python3
"""
Semantic Researcher Ranking System

Ranks researchers based on semantic similarity to user's notes, NOT citation count.
Key insight: Someone cited once in a highly relevant paper (0.9 semantic match)
should rank higher than someone cited 10 times in tangentially related papers (0.3 match).
"""

import json
import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer
from pathlib import Path
from typing import List, Dict, Optional, Set
from datetime import datetime
from collections import defaultdict
import numpy as np
from dataclasses import dataclass, asdict


@dataclass
class ResearcherScore:
    """Semantic-based researcher score"""
    name: str
    semantic_score: float  # SUM of paper similarity scores
    avg_similarity: float  # Average similarity across papers
    paper_count: int
    citation_count: int  # For comparison with old method
    institution: str
    research_areas: List[str]
    top_papers: List[Dict]
    s2_author_id: Optional[str] = None
    h_index: Optional[int] = None
    s2_citation_count: Optional[int] = None
    why_relevant: str = ""
    note_alignments: List[Dict] = None

    def __post_init__(self):
        if self.note_alignments is None:
            self.note_alignments = []


class SemanticResearcherRanking:
    """
    Ranks researchers by semantic alignment with user's notes.
    Prioritizes conceptual relevance over citation frequency.
    """

    def __init__(
        self,
        papers_db_path: str = "/Users/hudsonmitchell-pullman/research-mcp/chroma_db",
        notes_db_path: str = "/Users/hudsonmitchell-pullman/research-mcp/chroma_db_notes",
        model_name: str = "all-MiniLM-L6-v2"
    ):
        """
        Initialize semantic ranking system.

        Args:
            papers_db_path: Path to papers ChromaDB
            notes_db_path: Path to notes ChromaDB
            model_name: Embedding model name
        """
        print("=" * 60)
        print("INITIALIZING SEMANTIC RESEARCHER RANKING SYSTEM")
        print("=" * 60)

        # Load embedding model
        print(f"\nLoading embedding model: {model_name}")
        self.embedding_model = SentenceTransformer(model_name)

        # Load papers database
        print(f"Loading papers database: {papers_db_path}")
        self.papers_client = chromadb.PersistentClient(
            path=papers_db_path,
            settings=Settings(anonymized_telemetry=False)
        )
        self.papers_collection = self.papers_client.get_collection("research_papers")

        # Load notes database
        print(f"Loading notes database: {notes_db_path}")
        self.notes_client = chromadb.PersistentClient(
            path=notes_db_path,
            settings=Settings(anonymized_telemetry=False)
        )
        self.notes_collection = self.notes_client.get_collection("research_notes")

        # Priority institutions
        self.priority_institutions = [
            "Carnegie Mellon University", "CMU",
            "Stanford", "Stanford University",
            "MIT", "Massachusetts Institute of Technology",
            "Berkeley", "UC Berkeley", "University of California, Berkeley"
        ]

        print("\nInitialization complete")

    def get_user_notes_embeddings(self) -> List[np.ndarray]:
        """
        Get embeddings for all user note chunks.

        Returns:
            List of embedding vectors
        """
        print("\nRetrieving user notes embeddings...")
        notes_data = self.notes_collection.get(include=["embeddings", "documents"])

        if not notes_data["embeddings"]:
            print("WARNING: No note embeddings found!")
            return []

        embeddings = [np.array(emb) for emb in notes_data["embeddings"]]
        print(f"  Loaded {len(embeddings)} note chunk embeddings")
        return embeddings

    def calculate_paper_similarity_to_notes(
        self,
        paper_chunks: List[Dict],
        note_embeddings: List[np.ndarray]
    ) -> float:
        """
        Calculate semantic similarity between a paper and user's notes.

        Args:
            paper_chunks: List of paper chunks with embeddings
            note_embeddings: User's note embeddings

        Returns:
            Average maximum similarity score
        """
        if not paper_chunks or not note_embeddings:
            return 0.0

        max_similarities = []

        # For each paper chunk, find maximum similarity to any note chunk
        for chunk in paper_chunks:
            chunk_emb = np.array(chunk["embedding"])

            # Calculate similarity to all note embeddings
            similarities = []
            for note_emb in note_embeddings:
                sim = np.dot(chunk_emb, note_emb) / (
                    np.linalg.norm(chunk_emb) * np.linalg.norm(note_emb)
                )
                similarities.append(sim)

            max_similarities.append(max(similarities))

        # Return average of max similarities
        return float(np.mean(max_similarities))

    def _deduplicate_papers(
        self,
        papers_by_filename: Dict[str, List[Dict]]
    ) -> Dict[str, List[Dict]]:
        """
        Deduplicate papers based on title, authors, and year.

        When multiple filenames have the same metadata, keep only one.

        Args:
            papers_by_filename: Dict mapping filename to paper chunks

        Returns:
            Deduplicated dict with one representative filename per unique paper
        """
        print("\nDeduplicating papers by metadata...")

        # Create paper signatures (title + authors + year)
        paper_signatures = {}
        filename_to_signature = {}

        for filename, chunks in papers_by_filename.items():
            metadata = chunks[0]["metadata"]
            title = metadata.get("title", "").strip().lower()
            authors = str(metadata.get("authors", "")).strip().lower()
            year = str(metadata.get("year", "")).strip()

            # Create unique signature
            signature = f"{title}||{authors}||{year}"
            filename_to_signature[filename] = signature

            # Track first occurrence of each signature
            if signature not in paper_signatures:
                paper_signatures[signature] = filename

        # Build deduplicated dict
        deduplicated = {}
        duplicates_removed = 0

        for filename, chunks in papers_by_filename.items():
            signature = filename_to_signature[filename]
            canonical_filename = paper_signatures[signature]

            # Only keep the first filename for each signature
            if filename == canonical_filename:
                deduplicated[filename] = chunks
            else:
                duplicates_removed += 1
                print(f"  Removing duplicate: {filename} (duplicate of {canonical_filename})")

        print(f"  Removed {duplicates_removed} duplicate papers")
        print(f"  Unique papers: {len(deduplicated)}")

        return deduplicated

    def extract_authors_from_papers(
        self,
        min_similarity: float = 0.6,
        priority_boost: float = 1.2,
        priority_threshold: float = 0.5
    ) -> Dict[str, ResearcherScore]:
        """
        Extract and rank authors based on semantic similarity of their papers.

        Args:
            min_similarity: Minimum similarity score to include paper
            priority_boost: Score multiplier for priority institutions
            priority_threshold: Lower threshold for priority institutions

        Returns:
            Dict mapping author name to ResearcherScore
        """
        print("\n" + "=" * 60)
        print("EXTRACTING AUTHORS FROM SEMANTICALLY RELEVANT PAPERS")
        print("=" * 60)
        print(f"\nMinimum similarity threshold: {min_similarity}")
        print(f"Priority institution boost: {priority_boost}x")
        print(f"Priority institution threshold: {priority_threshold}")

        # Get user notes embeddings
        note_embeddings = self.get_user_notes_embeddings()

        if not note_embeddings:
            print("ERROR: No note embeddings available")
            return {}

        # Get all papers
        print("\nRetrieving all papers from database...")
        all_papers = self.papers_collection.get(
            include=["embeddings", "metadatas", "documents"]
        )

        # Group chunks by filename
        print("Grouping chunks by paper...")
        papers_by_filename = defaultdict(list)
        for i in range(len(all_papers["ids"])):
            filename = all_papers["metadatas"][i]["filename"]
            papers_by_filename[filename].append({
                "embedding": all_papers["embeddings"][i],
                "metadata": all_papers["metadatas"][i],
                "text": all_papers["documents"][i]
            })

        print(f"Found {len(papers_by_filename)} unique filenames")

        # Deduplicate papers with same metadata
        papers_by_filename = self._deduplicate_papers(papers_by_filename)

        # Calculate similarity for each paper
        print("\nCalculating semantic similarity for each paper...")
        paper_similarities = {}

        # Track all similarities for debugging
        all_similarities = []

        for filename, chunks in papers_by_filename.items():
            similarity = self.calculate_paper_similarity_to_notes(chunks, note_embeddings)
            all_similarities.append(similarity)

            # Get paper metadata
            metadata = chunks[0]["metadata"]

            # Check if from priority institution
            institution = metadata.get("institution", "")
            is_priority = any(
                pri_inst.lower() in institution.lower()
                for pri_inst in self.priority_institutions
            )

            # Determine threshold
            threshold = priority_threshold if is_priority else min_similarity

            if similarity >= threshold:
                # Apply boost for priority institutions
                final_score = similarity * priority_boost if is_priority else similarity

                paper_similarities[filename] = {
                    "similarity": similarity,
                    "final_score": final_score,
                    "metadata": metadata,
                    "chunks": chunks,
                    "is_priority": is_priority
                }

        print(f"  Papers above threshold: {len(paper_similarities)}")

        if all_similarities:
            print(f"\n  Similarity distribution:")
            print(f"    Max: {max(all_similarities):.3f}")
            print(f"    Min: {min(all_similarities):.3f}")
            print(f"    Mean: {np.mean(all_similarities):.3f}")
            print(f"    Median: {np.median(all_similarities):.3f}")
            print(f"    75th percentile: {np.percentile(all_similarities, 75):.3f}")
            print(f"    90th percentile: {np.percentile(all_similarities, 90):.3f}")

        # Extract authors and aggregate scores
        print("\nAggregating scores by author...")
        author_scores = defaultdict(lambda: {
            "papers": [],
            "total_score": 0.0,
            "similarities": [],
            "institutions": set(),
            "s2_author_id": None,
            "h_index": None,
            "s2_citation_count": None
        })

        for filename, paper_data in paper_similarities.items():
            metadata = paper_data["metadata"]
            authors_str = metadata.get("authors", "")

            # Parse authors (handle string format)
            if isinstance(authors_str, str):
                # Remove brackets and quotes, split by comma
                authors_str = authors_str.strip("[]'\"")
                authors = [a.strip().strip("'\"") for a in authors_str.split(",")]
            else:
                authors = []

            for author in authors:
                if not author or author == "Unknown":
                    continue

                author_scores[author]["papers"].append({
                    "filename": filename,
                    "title": metadata.get("title", "Unknown"),
                    "similarity": paper_data["similarity"],
                    "final_score": paper_data["final_score"],
                    "year": metadata.get("year", ""),
                    "is_priority": paper_data["is_priority"]
                })
                author_scores[author]["total_score"] += paper_data["final_score"]
                author_scores[author]["similarities"].append(paper_data["similarity"])

        # Create ResearcherScore objects
        print("\nCreating researcher score objects...")
        researchers = {}

        for author_name, data in author_scores.items():
            papers = data["papers"]

            # Sort papers by similarity
            papers.sort(key=lambda x: x["similarity"], reverse=True)

            # Determine institution (from most recent/highest similarity paper)
            institution = "Unknown"
            for paper in papers:
                filename = paper["filename"]
                if filename in papers_by_filename:
                    meta = papers_by_filename[filename][0]["metadata"]
                    inst = meta.get("institution", "")
                    if inst and inst != "Unknown":
                        institution = inst
                        break

            # Extract research areas (simple keyword extraction from titles)
            research_areas = self._extract_research_areas(papers)

            # Create researcher score
            researcher = ResearcherScore(
                name=author_name,
                semantic_score=round(data["total_score"], 3),
                avg_similarity=round(float(np.mean(data["similarities"])), 3),
                paper_count=len(papers),
                citation_count=0,  # Will update if we have enriched data
                institution=institution,
                research_areas=research_areas,
                top_papers=papers[:5],  # Top 5 most relevant papers
                s2_author_id=data["s2_author_id"],
                h_index=data["h_index"],
                s2_citation_count=data["s2_citation_count"],
                why_relevant=self._generate_relevance_explanation(papers, research_areas)
            )

            researchers[author_name] = researcher

        print(f"  Created {len(researchers)} researcher profiles")
        return researchers

    def _extract_research_areas(self, papers: List[Dict]) -> List[str]:
        """Extract research areas from paper titles using keywords."""
        keywords = defaultdict(int)

        # Common CS education keywords
        area_keywords = {
            "education": ["education", "teaching", "learning", "pedagogy"],
            "AI/LLM": ["AI", "LLM", "GPT", "language model", "ChatGPT", "generative"],
            "programming": ["programming", "code", "coding", "software"],
            "requirements": ["requirement", "specification", "RE"],
            "HCI": ["interaction", "HCI", "interface", "usability"],
            "tools": ["tool", "system", "platform", "framework"],
        }

        for paper in papers:
            title = paper.get("title", "").lower()
            for area, keywords_list in area_keywords.items():
                if any(kw.lower() in title for kw in keywords_list):
                    keywords[area] += 1

        # Return top 3 areas
        sorted_areas = sorted(keywords.items(), key=lambda x: x[1], reverse=True)
        return [area for area, count in sorted_areas[:3]]

    def _generate_relevance_explanation(
        self,
        papers: List[Dict],
        research_areas: List[str]
    ) -> str:
        """Generate explanation of why researcher is relevant."""
        avg_sim = np.mean([p["similarity"] for p in papers])

        explanation = f"High semantic match (avg: {avg_sim:.2f}) across {len(papers)} paper(s)"
        if research_areas:
            explanation += f" in {', '.join(research_areas)}"

        return explanation

    def merge_with_enriched_data(
        self,
        researchers: Dict[str, ResearcherScore],
        enriched_file: str = "/Users/hudsonmitchell-pullman/research-mcp/citation_data/enriched_researchers.json"
    ) -> Dict[str, ResearcherScore]:
        """
        Merge semantic scores with existing citation/S2 enriched data.

        Args:
            researchers: Semantic-ranked researchers
            enriched_file: Path to enriched researchers JSON

        Returns:
            Updated researchers dict
        """
        print("\n" + "=" * 60)
        print("MERGING WITH ENRICHED DATA")
        print("=" * 60)

        enriched_path = Path(enriched_file)
        if not enriched_path.exists():
            print(f"  No enriched data found at {enriched_file}")
            return researchers

        with open(enriched_path) as f:
            enriched_data = json.load(f)

        enriched_researchers = enriched_data.get("enriched_researchers", [])
        print(f"\nLoaded {len(enriched_researchers)} enriched researcher profiles")

        # Create lookup by name
        enriched_lookup = {r["name"]: r for r in enriched_researchers}

        # Merge data
        merged_count = 0
        for name, researcher in researchers.items():
            if name in enriched_lookup:
                enriched = enriched_lookup[name]
                researcher.citation_count = enriched.get("citation_count", 0)
                researcher.s2_author_id = enriched.get("s2_author_id")
                researcher.h_index = enriched.get("s2_h_index")
                researcher.s2_citation_count = enriched.get("s2_citation_count")

                # Update institution if better
                if enriched.get("institution") and enriched["institution"] != "Unknown":
                    researcher.institution = enriched["institution"]

                # Update research areas if available
                if enriched.get("research_areas"):
                    researcher.research_areas = enriched["research_areas"]

                merged_count += 1

        print(f"  Merged data for {merged_count}/{len(researchers)} researchers")
        return researchers

    def rank_researchers(
        self,
        top_n: int = 50,
        min_similarity: float = 0.6,
        priority_boost: float = 1.2,
        priority_threshold: float = 0.5
    ) -> List[ResearcherScore]:
        """
        Rank researchers by semantic relevance.

        Args:
            top_n: Number of top researchers to return
            min_similarity: Minimum similarity threshold
            priority_boost: Score boost for priority institutions
            priority_threshold: Lower threshold for priority institutions

        Returns:
            List of top researchers sorted by semantic score
        """
        print("\n" + "=" * 60)
        print(f"RANKING TOP {top_n} RESEARCHERS BY SEMANTIC RELEVANCE")
        print("=" * 60)

        # Extract authors with semantic scores
        researchers = self.extract_authors_from_papers(
            min_similarity=min_similarity,
            priority_boost=priority_boost,
            priority_threshold=priority_threshold
        )

        # Merge with enriched data
        researchers = self.merge_with_enriched_data(researchers)

        # Sort by semantic score
        ranked = sorted(
            researchers.values(),
            key=lambda r: r.semantic_score,
            reverse=True
        )[:top_n]

        # Print results
        print(f"\n{'=' * 60}")
        print(f"TOP {len(ranked)} SEMANTICALLY RANKED RESEARCHERS")
        print(f"{'=' * 60}\n")

        for i, researcher in enumerate(ranked[:20], 1):
            print(f"{i}. {researcher.name}")
            print(f"   Semantic Score: {researcher.semantic_score:.3f} (avg: {researcher.avg_similarity:.3f})")
            print(f"   Papers: {researcher.paper_count} | Citations in corpus: {researcher.citation_count}")
            print(f"   Institution: {researcher.institution}")
            if researcher.h_index:
                print(f"   H-Index: {researcher.h_index}")
            print(f"   Areas: {', '.join(researcher.research_areas)}")
            print(f"   Relevance: {researcher.why_relevant}")
            print()

        return ranked

    def save_results(
        self,
        ranked_researchers: List[ResearcherScore],
        output_dir: str = "/Users/hudsonmitchell-pullman/research-mcp/citation_data"
    ):
        """
        Save ranking results to JSON files.

        Args:
            ranked_researchers: Ranked list of researchers
            output_dir: Output directory
        """
        print("\n" + "=" * 60)
        print("SAVING RESULTS")
        print("=" * 60)

        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        # Save main semantic ranking
        semantic_ranked_file = output_path / "semantic_ranked_researchers.json"
        semantic_data = {
            "total_researchers": len(ranked_researchers),
            "ranking_method": "semantic_similarity",
            "ranked_at": datetime.now().isoformat(),
            "researchers": [
                {
                    "rank": i + 1,
                    **asdict(r)
                }
                for i, r in enumerate(ranked_researchers)
            ]
        }

        with open(semantic_ranked_file, 'w') as f:
            json.dump(semantic_data, f, indent=2)
        print(f"\n  Saved: {semantic_ranked_file}")

        # Load old citation-based ranking for comparison
        enriched_file = output_path / "enriched_researchers.json"
        if enriched_file.exists():
            with open(enriched_file) as f:
                citation_data = json.load(f)

            citation_ranked = citation_data.get("enriched_researchers", [])

            # Create comparison
            comparison = self._create_comparison(ranked_researchers, citation_ranked)

            comparison_file = output_path / "researcher_comparison.json"
            with open(comparison_file, 'w') as f:
                json.dump(comparison, f, indent=2)
            print(f"  Saved: {comparison_file}")

            # Find missing researchers
            missing = self._find_missing_researchers(ranked_researchers, citation_ranked)

            missing_file = output_path / "missing_researchers.json"
            with open(missing_file, 'w') as f:
                json.dump(missing, f, indent=2)
            print(f"  Saved: {missing_file}")

        print("\n" + "=" * 60)
        print("RESULTS SAVED SUCCESSFULLY")
        print("=" * 60)

    def _create_comparison(
        self,
        semantic_ranked: List[ResearcherScore],
        citation_ranked: List[Dict]
    ) -> Dict:
        """Create comparison between semantic and citation rankings."""
        # Create lookups
        semantic_lookup = {r.name: i + 1 for i, r in enumerate(semantic_ranked)}
        citation_lookup = {r["name"]: i + 1 for i, r in enumerate(citation_ranked)}

        comparison = {
            "semantic_top_15": [],
            "citation_top_15": [],
            "new_in_semantic": [],
            "dropped_from_citation": []
        }

        # Top 15 from each method
        for i, researcher in enumerate(semantic_ranked[:15], 1):
            citation_rank = citation_lookup.get(researcher.name, None)
            comparison["semantic_top_15"].append({
                "rank": i,
                "name": researcher.name,
                "semantic_score": researcher.semantic_score,
                "citation_rank": citation_rank,
                "rank_change": f"+{citation_rank - i}" if citation_rank else "NEW"
            })

        for i, researcher in enumerate(citation_ranked[:15], 1):
            semantic_rank = semantic_lookup.get(researcher["name"], None)
            comparison["citation_top_15"].append({
                "rank": i,
                "name": researcher["name"],
                "citation_count": researcher.get("citation_count", 0),
                "semantic_rank": semantic_rank,
                "rank_change": f"+{semantic_rank - i}" if semantic_rank else "DROPPED"
            })

        # New in semantic top 15
        semantic_top_15_names = {r.name for r in semantic_ranked[:15]}
        citation_top_15_names = {r["name"] for r in citation_ranked[:15]}

        comparison["new_in_semantic"] = [
            r.name for r in semantic_ranked[:15]
            if r.name not in citation_top_15_names
        ]

        comparison["dropped_from_citation"] = [
            r["name"] for r in citation_ranked[:15]
            if r["name"] not in semantic_top_15_names
        ]

        return comparison

    def _find_missing_researchers(
        self,
        semantic_ranked: List[ResearcherScore],
        citation_ranked: List[Dict]
    ) -> Dict:
        """Find high-value researchers not in citation top 15."""
        citation_top_15 = {r["name"] for r in citation_ranked[:15]}

        missing = {
            "high_value_missing": [],
            "explanation": "Researchers with high semantic scores but not in citation-based top 15"
        }

        for researcher in semantic_ranked:
            if researcher.name not in citation_top_15 and researcher.semantic_score >= 0.6:
                missing["high_value_missing"].append({
                    "name": researcher.name,
                    "semantic_score": researcher.semantic_score,
                    "avg_similarity": researcher.avg_similarity,
                    "paper_count": researcher.paper_count,
                    "citation_count": researcher.citation_count,
                    "institution": researcher.institution,
                    "why_relevant": researcher.why_relevant,
                    "top_paper": researcher.top_papers[0] if researcher.top_papers else None
                })

        return missing


def main():
    """Run semantic researcher ranking."""
    ranker = SemanticResearcherRanking()

    # Rank researchers (adjusted threshold based on distribution)
    ranked = ranker.rank_researchers(
        top_n=50,
        min_similarity=0.3,  # Adjusted from 0.6 based on distribution
        priority_boost=1.2,
        priority_threshold=0.25  # Adjusted from 0.5
    )

    # Save results
    ranker.save_results(ranked)

    print(f"\n\nFinal Stats:")
    print(f"  Total researchers ranked: {len(ranked)}")
    if ranked:
        print(f"  Average semantic score: {np.mean([r.semantic_score for r in ranked]):.3f}")
        print(f"  Top researcher: {ranked[0].name} (score: {ranked[0].semantic_score:.3f})")
    else:
        print("  No researchers found with current threshold!")


if __name__ == "__main__":
    main()
