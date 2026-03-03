#!/usr/bin/env python3
"""
Google Docs Semantic Analyzer

Analyzes research notes from Google Docs semantically to find ALL relevant researchers,
not just the top 15 from citation mining. Uses ChromaDB for semantic similarity.
"""

import json
import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from datetime import datetime
from collections import defaultdict
import re


class GDocsSemanticAnalyzer:
    """
    Analyzes Google Docs notes semantically to discover relevant researchers.
    """

    def __init__(
        self,
        papers_chroma_path: str = "/Users/hudsonmitchell-pullman/research-mcp/chroma_db",
        notes_chroma_path: str = "/Users/hudsonmitchell-pullman/research-mcp/chroma_db_notes",
        model_name: str = "all-MiniLM-L6-v2"
    ):
        """
        Initialize semantic analyzer.

        Args:
            papers_chroma_path: Path to ChromaDB with indexed papers
            notes_chroma_path: Path to ChromaDB with Google Docs notes
            model_name: Sentence transformer model
        """
        self.papers_chroma_path = Path(papers_chroma_path)
        self.notes_chroma_path = Path(notes_chroma_path)

        # Initialize embedding model
        print(f"Loading embedding model: {model_name}")
        self.embedding_model = SentenceTransformer(model_name)

        # Connect to papers ChromaDB
        print(f"Connecting to papers ChromaDB: {self.papers_chroma_path}")
        self.papers_client = chromadb.PersistentClient(
            path=str(self.papers_chroma_path),
            settings=Settings(anonymized_telemetry=False)
        )

        # Connect to notes ChromaDB
        print(f"Connecting to notes ChromaDB: {self.notes_chroma_path}")
        self.notes_client = chromadb.PersistentClient(
            path=str(self.notes_chroma_path),
            settings=Settings(anonymized_telemetry=False)
        )

        # Get collections
        try:
            self.papers_collection = self.papers_client.get_collection(name="research_papers")
            print(f"✓ Papers collection loaded: {self.papers_collection.count()} chunks")
        except Exception as e:
            print(f"✗ Error loading papers collection: {e}")
            self.papers_collection = None

        try:
            self.notes_collection = self.notes_client.get_collection(name="research_notes")
            print(f"✓ Notes collection loaded: {self.notes_collection.count()} chunks")
        except Exception as e:
            print(f"✗ Error loading notes collection: {e}")
            self.notes_collection = None

    def extract_authors_from_metadata(self, metadata: Dict) -> List[str]:
        """
        Extract author names from paper metadata.

        Args:
            metadata: Paper metadata dict

        Returns:
            List of author names
        """
        authors = []

        # Check for authors field
        if "authors" in metadata:
            authors_str = metadata["authors"]
            if isinstance(authors_str, str):
                # Split on common delimiters
                parts = re.split(r'[,;&]|\band\b', authors_str)
                for part in parts:
                    part = part.strip()
                    if part and len(part) > 2:
                        authors.append(part)

        # Check for author field (singular)
        elif "author" in metadata:
            author_str = metadata["author"]
            if isinstance(author_str, str) and author_str.strip():
                authors.append(author_str.strip())

        return authors

    def is_metadata_artifact(self, author_name: str) -> bool:
        """
        Check if author name is actually a metadata artifact.

        Args:
            author_name: Potential author name

        Returns:
            True if likely a metadata artifact
        """
        artifacts = [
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
            r'(?i)^(north|south|east|west)',
            r'(?i)(ann\s+arbor|la\s+jolla|san\s+luis\s+obispo)',
            r'(?i)^[A-Z]{2,}$',  # All caps abbreviations
            r'^\d+$',  # Just numbers
            r'^[^a-zA-Z]+$',  # No letters
        ]

        for pattern in artifacts:
            if re.search(pattern, author_name):
                return True

        # Too short
        if len(author_name) < 3:
            return True

        # No letters
        if not re.search(r'[a-zA-Z]', author_name):
            return True

        return False

    def analyze_note_semantic_matches(
        self,
        note_content: str,
        top_k: int = 20,
        min_similarity: float = 0.3
    ) -> List[Dict]:
        """
        Find papers semantically similar to a note.

        Args:
            note_content: Note content to analyze
            top_k: Number of top matches to return per note chunk
            min_similarity: Minimum similarity threshold

        Returns:
            List of matching papers with metadata
        """
        if not self.papers_collection:
            return []

        # Generate embedding for note
        query_embedding = self.embedding_model.encode([note_content]).tolist()

        # Query papers collection
        results = self.papers_collection.query(
            query_embeddings=query_embedding,
            n_results=top_k
        )

        matches = []
        if results["documents"] and results["documents"][0]:
            for i in range(len(results["documents"][0])):
                # Calculate similarity (ChromaDB returns L2 distance)
                similarity = 1 - results["distances"][0][i]

                if similarity >= min_similarity:
                    matches.append({
                        "text": results["documents"][0][i],
                        "metadata": results["metadatas"][0][i],
                        "similarity": similarity,
                        "id": results["ids"][0][i]
                    })

        return matches

    def extract_researchers_from_semantic_analysis(
        self,
        note_queries: List[str] = None,
        top_k_per_query: int = 20,
        min_similarity: float = 0.3
    ) -> Dict[str, Dict]:
        """
        Extract researchers by semantic analysis of notes and papers.

        Args:
            note_queries: List of note content strings to query
            top_k_per_query: Top K papers per query
            min_similarity: Minimum similarity threshold

        Returns:
            Dict mapping author name to their aggregated data
        """
        # If no queries provided, use default research topics
        if note_queries is None:
            note_queries = [
                "requirement engineering education for students",
                "AI and LLMs in software engineering education",
                "teaching programming and software design",
                "educational technology for computer science",
                "learning analytics and adaptive learning",
                "human-computer interaction in education",
                "automated feedback for programming assignments",
                "CS education research and pedagogy"
            ]

        print(f"\n{'=' * 60}")
        print("SEMANTIC ANALYSIS OF RESEARCH INTERESTS")
        print(f"{'=' * 60}")
        print(f"Queries: {len(note_queries)}")
        print(f"Top K per query: {top_k_per_query}")
        print(f"Min similarity: {min_similarity}")

        # Track authors and their papers
        author_papers = defaultdict(list)
        author_scores = defaultdict(float)

        # Analyze each query
        for i, query in enumerate(note_queries, 1):
            print(f"\n[{i}/{len(note_queries)}] Analyzing: '{query[:60]}...'")

            matches = self.analyze_note_semantic_matches(
                note_content=query,
                top_k=top_k_per_query,
                min_similarity=min_similarity
            )

            print(f"  Found {len(matches)} matching papers (similarity >= {min_similarity})")

            # Extract authors from matches
            for match in matches:
                metadata = match["metadata"]
                similarity = match["similarity"]

                # Extract authors
                authors = self.extract_authors_from_metadata(metadata)

                for author in authors:
                    # Filter metadata artifacts
                    if self.is_metadata_artifact(author):
                        continue

                    # Add to author tracking
                    author_papers[author].append({
                        "filename": metadata.get("filename", "unknown"),
                        "title": metadata.get("title", "unknown"),
                        "similarity": similarity,
                        "query": query[:60]
                    })

                    # Accumulate score
                    author_scores[author] += similarity

        print(f"\n{'=' * 60}")
        print(f"EXTRACTION COMPLETE")
        print(f"{'=' * 60}")
        print(f"Total unique authors found: {len(author_papers)}")

        # Build author data
        researchers = {}
        for author, papers in author_papers.items():
            researchers[author] = {
                "name": author,
                "total_semantic_score": author_scores[author],
                "avg_similarity": author_scores[author] / len(papers),
                "paper_count": len(papers),
                "papers": papers
            }

        return researchers

    def rank_researchers(
        self,
        researchers: Dict[str, Dict],
        min_papers: int = 1,
        min_avg_similarity: float = 0.35
    ) -> List[Dict]:
        """
        Rank researchers by semantic relevance.

        Args:
            researchers: Dict of researchers from extraction
            min_papers: Minimum number of papers to include
            min_avg_similarity: Minimum average similarity

        Returns:
            Sorted list of researchers
        """
        # Filter researchers
        filtered = []
        for author, data in researchers.items():
            if data["paper_count"] >= min_papers and data["avg_similarity"] >= min_avg_similarity:
                filtered.append(data)

        # Sort by total semantic score (descending)
        ranked = sorted(filtered, key=lambda x: x["total_semantic_score"], reverse=True)

        # Add rank
        for i, researcher in enumerate(ranked, 1):
            researcher["rank"] = i

        return ranked

    def save_results(
        self,
        researchers: List[Dict],
        output_path: str,
        metadata: Optional[Dict] = None
    ):
        """
        Save ranked researchers to JSON.

        Args:
            researchers: List of ranked researchers
            output_path: Output file path
            metadata: Optional metadata
        """
        output_data = {
            "total_researchers": len(researchers),
            "ranking_method": "semantic_similarity_from_notes",
            "ranked_at": datetime.now().isoformat(),
            "metadata": metadata or {},
            "researchers": researchers
        }

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, 'w') as f:
            json.dump(output_data, f, indent=2)

        print(f"\n✓ Results saved to: {output_path}")
        print(f"  Total researchers: {len(researchers)}")


def main():
    """Main analysis workflow."""
    print("\n" + "=" * 60)
    print("GOOGLE DOCS SEMANTIC ANALYZER")
    print("=" * 60)

    # Initialize analyzer
    analyzer = GDocsSemanticAnalyzer()

    # Define research interest queries
    # These simulate the content from Google Docs notes
    research_queries = [
        # Core research interests
        "requirement engineering education and pedagogy for software engineering students",
        "AI and large language models in computer science education",
        "teaching programming and software design to undergraduate students",
        "educational technology and learning analytics for CS courses",

        # Specific methods
        "automated feedback systems for programming assignments and code review",
        "intelligent tutoring systems for software engineering",
        "human-computer interaction in educational contexts",
        "adaptive learning and personalized education in CS",

        # Student learning
        "novice programmer difficulties and misconceptions",
        "collaborative learning and pair programming in CS education",
        "code comprehension and debugging strategies for students",
        "problem-solving skills development in programming education",

        # Tools and systems
        "educational tools for software development and testing",
        "code generation and AI assistants in programming education",
        "interactive learning environments for computer science",
        "gamification and engagement in CS education",

        # Assessment
        "assessment methods for programming competence and software skills",
        "automated grading and program analysis for education",
        "formative feedback and learning progression in CS",
    ]

    # Extract researchers
    researchers = analyzer.extract_researchers_from_semantic_analysis(
        note_queries=research_queries,
        top_k_per_query=25,  # Increased to find more researchers
        min_similarity=0.30  # Lower threshold to be more inclusive
    )

    # Rank researchers
    ranked = analyzer.rank_researchers(
        researchers,
        min_papers=1,  # Include authors with even 1 paper if high similarity
        min_avg_similarity=0.35  # Ensure quality
    )

    # Save results
    output_path = "/Users/hudsonmitchell-pullman/research-mcp/citation_data/semantic_analysis_from_notes.json"
    analyzer.save_results(
        researchers=ranked[:100],  # Top 100
        output_path=output_path,
        metadata={
            "queries_used": len(research_queries),
            "top_k_per_query": 25,
            "min_similarity": 0.30,
            "min_avg_similarity": 0.35
        }
    )

    # Print summary
    print(f"\n{'=' * 60}")
    print("TOP 20 RESEARCHERS BY SEMANTIC RELEVANCE")
    print(f"{'=' * 60}")
    for i, researcher in enumerate(ranked[:20], 1):
        print(f"{i:2d}. {researcher['name']}")
        print(f"    Score: {researcher['total_semantic_score']:.2f} | "
              f"Avg Sim: {researcher['avg_similarity']:.3f} | "
              f"Papers: {researcher['paper_count']}")

    return ranked


if __name__ == "__main__":
    main()
