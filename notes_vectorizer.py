#!/usr/bin/env python3
"""
Google Docs Notes Vectorizer

Discovers research-related Google Docs using MCP, extracts content,
creates embeddings, and stores them in ChromaDB for alignment analysis.
"""

import json
import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer
from pathlib import Path
from typing import List, Dict, Optional
from datetime import datetime
import sys


class NotesVectorizer:
    """
    Vectorizes Google Docs notes for semantic alignment with research papers.
    """

    def __init__(
        self,
        chroma_db_path: str = "/Users/hudsonmitchell-pullman/research-mcp/chroma_db_notes",
        model_name: str = "all-MiniLM-L6-v2"
    ):
        """
        Initialize notes vectorizer with ChromaDB and embedding model.

        Args:
            chroma_db_path: Path to ChromaDB storage for notes
            model_name: Sentence transformer model name (same as papers)
        """
        self.chroma_db_path = Path(chroma_db_path)
        self.chroma_db_path.mkdir(parents=True, exist_ok=True)

        # Initialize ChromaDB client
        print(f"Initializing ChromaDB at: {self.chroma_db_path}")
        self.client = chromadb.PersistentClient(
            path=str(self.chroma_db_path),
            settings=Settings(anonymized_telemetry=False)
        )

        # Initialize embedding model (same as papers for consistency)
        print(f"Loading embedding model: {model_name}")
        self.embedding_model = SentenceTransformer(model_name)
        print("Model loaded successfully")

        # Create or get collection
        self.collection = self.client.get_or_create_collection(
            name="research_notes",
            metadata={"description": "Google Docs research notes embeddings"}
        )

    def chunk_text(self, text: str, chunk_size: int = 500, overlap: int = 50) -> List[str]:
        """
        Chunk text into overlapping segments.

        Args:
            text: Text to chunk
            chunk_size: Size of each chunk in characters
            overlap: Overlap between chunks

        Returns:
            List of text chunks
        """
        if not text:
            return []

        chunks = []
        start = 0
        while start < len(text):
            end = start + chunk_size
            chunk = text[start:end]

            if chunk.strip():  # Only add non-empty chunks
                chunks.append(chunk.strip())

            start += (chunk_size - overlap)

        return chunks

    def add_google_doc(
        self,
        doc_id: str,
        title: str,
        content: str,
        url: str,
        metadata: Optional[Dict] = None
    ) -> int:
        """
        Add a Google Doc to the vector store.

        Args:
            doc_id: Google Doc ID
            title: Document title
            content: Full document content
            url: Google Doc URL
            metadata: Additional metadata

        Returns:
            Number of chunks added
        """
        print(f"\nProcessing: {title}")

        # Chunk the content
        chunks = self.chunk_text(content)

        if not chunks:
            print(f"  No chunks extracted from {title}")
            return 0

        # Prepare batch data
        texts = []
        metadatas = []
        ids = []
        embeddings_list = []

        for i, chunk in enumerate(chunks):
            chunk_metadata = {
                "doc_id": doc_id,
                "title": title,
                "url": url,
                "chunk_id": str(i),
                "total_chunks": str(len(chunks)),
                "indexed_at": datetime.now().isoformat(),
                **(metadata or {})
            }

            texts.append(chunk)
            metadatas.append(chunk_metadata)
            ids.append(f"{doc_id}_chunk_{i}")

        # Generate embeddings
        print(f"  Generating embeddings for {len(chunks)} chunks...")
        embeddings_list = self.embedding_model.encode(texts, show_progress_bar=False).tolist()

        # Add to ChromaDB
        self.collection.add(
            embeddings=embeddings_list,
            documents=texts,
            metadatas=metadatas,
            ids=ids
        )

        print(f"  Added {len(chunks)} chunks from '{title}'")
        return len(chunks)

    def search_similar_to_note(
        self,
        note_content: str,
        n_results: int = 10
    ) -> List[Dict]:
        """
        Search for similar content within notes.

        Args:
            note_content: Note content to search for
            n_results: Number of results

        Returns:
            List of similar note chunks
        """
        query_embedding = self.embedding_model.encode([note_content]).tolist()

        results = self.collection.query(
            query_embeddings=query_embedding,
            n_results=n_results
        )

        formatted_results = []
        if results["documents"] and results["documents"][0]:
            for i, doc in enumerate(results["documents"][0]):
                formatted_results.append({
                    "text": doc,
                    "metadata": results["metadatas"][0][i],
                    "similarity": 1 - results["distances"][0][i],
                    "id": results["ids"][0][i]
                })

        return formatted_results

    def get_all_notes(self) -> List[Dict]:
        """
        Get all indexed notes with metadata.

        Returns:
            List of unique documents
        """
        all_items = self.collection.get()

        # Deduplicate by doc_id
        notes_map = {}
        for i, metadata in enumerate(all_items["metadatas"]):
            doc_id = metadata["doc_id"]
            if doc_id not in notes_map:
                notes_map[doc_id] = {
                    "doc_id": doc_id,
                    "title": metadata["title"],
                    "url": metadata["url"],
                    "indexed_at": metadata.get("indexed_at"),
                }

        return list(notes_map.values())

    def get_note_chunks(self, doc_id: str) -> List[Dict]:
        """
        Get all chunks for a specific note.

        Args:
            doc_id: Google Doc ID

        Returns:
            List of chunks
        """
        results = self.collection.get(
            where={"doc_id": doc_id}
        )

        formatted_results = []
        if results["documents"]:
            for i, doc in enumerate(results["documents"]):
                formatted_results.append({
                    "text": doc,
                    "metadata": results["metadatas"][i],
                    "id": results["ids"][i]
                })

        return formatted_results

    def get_stats(self) -> Dict:
        """Get collection statistics."""
        count = self.collection.count()
        all_items = self.collection.get()

        unique_docs = set()
        for metadata in all_items["metadatas"]:
            unique_docs.add(metadata["doc_id"])

        return {
            "total_chunks": count,
            "total_notes": len(unique_docs),
            "collection_name": self.collection.name
        }


def test_vectorizer():
    """Test the notes vectorizer with sample data."""
    print("=" * 60)
    print("TESTING NOTES VECTORIZER")
    print("=" * 60)

    vectorizer = NotesVectorizer()

    # Test with sample data
    sample_notes = [
        {
            "doc_id": "test_doc_1",
            "title": "Research Ideas on AI in Education",
            "content": """
            I'm interested in how large language models can be used to support
            requirement engineering education. The key challenge is helping students
            understand stakeholder needs and translate them into formal specifications.

            Recent papers suggest that LLMs could provide scaffolding for novice
            requirement engineers. This aligns with constructivist learning theories.
            """,
            "url": "https://docs.google.com/document/d/test_doc_1"
        },
        {
            "doc_id": "test_doc_2",
            "title": "Notes on PhD Student Mentoring",
            "content": """
            Looking for potential collaborators in HCI and software engineering education.
            Particularly interested in researchers who work on developer tools and
            learning analytics. Need to find PhD students working on similar topics.
            """,
            "url": "https://docs.google.com/document/d/test_doc_2"
        }
    ]

    # Add test notes
    total_chunks = 0
    for note in sample_notes:
        chunks_added = vectorizer.add_google_doc(
            doc_id=note["doc_id"],
            title=note["title"],
            content=note["content"],
            url=note["url"]
        )
        total_chunks += chunks_added

    # Get stats
    stats = vectorizer.get_stats()
    print(f"\n{'=' * 60}")
    print(f"VECTORIZER STATS")
    print(f"{'=' * 60}")
    print(f"Total notes: {stats['total_notes']}")
    print(f"Total chunks: {stats['total_chunks']}")

    # Test search
    print(f"\n{'=' * 60}")
    print(f"TESTING SEARCH")
    print(f"{'=' * 60}")
    query = "requirement engineering education"
    results = vectorizer.search_similar_to_note(query, n_results=3)

    print(f"\nQuery: '{query}'")
    print(f"Found {len(results)} results:\n")
    for i, result in enumerate(results, 1):
        print(f"{i}. {result['metadata']['title']}")
        print(f"   Similarity: {result['similarity']:.3f}")
        print(f"   Text: {result['text'][:100]}...")
        print()


if __name__ == "__main__":
    test_vectorizer()
