"""
Vector store module using ChromaDB for semantic search over research papers.
"""

import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer
from typing import List, Dict, Optional
import json
from pathlib import Path


class VectorStore:
    """Manages ChromaDB vector database for research paper embeddings."""

    def __init__(self, config_path: str = "config.json"):
        """Initialize ChromaDB and embedding model."""
        with open(config_path, 'r') as f:
            self.config = json.load(f)

        # Initialize ChromaDB with persistent storage
        persist_dir = self.config.get("chroma_persist_directory")
        Path(persist_dir).mkdir(parents=True, exist_ok=True)

        self.client = chromadb.PersistentClient(
            path=persist_dir,
            settings=Settings(anonymized_telemetry=False)
        )

        # Initialize embedding model
        model_name = self.config.get("embedding_model", "all-MiniLM-L6-v2")
        print(f"Loading embedding model: {model_name}...")
        self.embedding_model = SentenceTransformer(model_name)
        print("Embedding model loaded.")

        # Get or create collection
        self.collection = self.client.get_or_create_collection(
            name="research_papers",
            metadata={"description": "Research paper embeddings for semantic search"}
        )

    def add_document(self, document: Dict) -> None:
        """
        Add a document with its chunks to the vector store.

        Args:
            document: Dictionary with 'metadata' and 'chunks'
        """
        metadata = document["metadata"]
        chunks = document["chunks"]

        if not chunks:
            print(f"No chunks for {metadata['filename']}, skipping...")
            return

        # Prepare data for batch insertion
        texts = []
        metadatas = []
        ids = []

        for chunk in chunks:
            chunk_text = chunk["text"]
            texts.append(chunk_text)

            # Create comprehensive metadata for each chunk
            chunk_metadata = {
                "filename": metadata["filename"],
                "filepath": metadata["filepath"],
                "title": metadata["title"],
                "authors": str(metadata["authors"])[:500],  # Limit size
                "year": str(metadata.get("year", "")),
                "chunk_id": str(chunk["chunk_id"]),
                "page": str(chunk["estimated_page"]),
                "abstract": metadata.get("abstract", "")[:500],  # Limit size
            }
            metadatas.append(chunk_metadata)

            # Create unique ID
            doc_id = f"{metadata['filename']}_{chunk['chunk_id']}"
            ids.append(doc_id)

        # Generate embeddings
        print(f"Generating embeddings for {len(texts)} chunks from {metadata['filename']}...")
        embeddings = self.embedding_model.encode(texts, show_progress_bar=False).tolist()

        # Add to ChromaDB
        self.collection.add(
            embeddings=embeddings,
            documents=texts,
            metadatas=metadatas,
            ids=ids
        )

        print(f"Added {len(texts)} chunks from {metadata['filename']}")

    def search(
        self,
        query: str,
        n_results: int = 5,
        filter_dict: Optional[Dict] = None
    ) -> List[Dict]:
        """
        Semantic search for relevant paper chunks.

        Args:
            query: Search query
            n_results: Number of results to return
            filter_dict: Optional metadata filters

        Returns:
            List of results with text, metadata, and similarity scores
        """
        # Generate query embedding
        query_embedding = self.embedding_model.encode([query]).tolist()

        # Search
        results = self.collection.query(
            query_embeddings=query_embedding,
            n_results=n_results,
            where=filter_dict if filter_dict else None
        )

        # Format results
        formatted_results = []
        if results["documents"] and results["documents"][0]:
            for i, doc in enumerate(results["documents"][0]):
                formatted_results.append({
                    "text": doc,
                    "metadata": results["metadatas"][0][i],
                    "similarity": 1 - results["distances"][0][i],  # Convert distance to similarity
                    "id": results["ids"][0][i]
                })

        return formatted_results

    def get_document_chunks(self, filename: str) -> List[Dict]:
        """
        Get all chunks for a specific document.

        Args:
            filename: Name of the PDF file

        Returns:
            List of chunks with metadata
        """
        results = self.collection.get(
            where={"filename": filename}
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

    def list_all_documents(self, category: Optional[str] = None) -> List[Dict]:
        """
        List all indexed documents.

        Args:
            category: Optional category filter (from filepath)

        Returns:
            List of unique documents with metadata
        """
        # Get all items
        all_items = self.collection.get()

        # Extract unique documents
        documents = {}
        for i, metadata in enumerate(all_items["metadatas"]):
            filename = metadata["filename"]

            # Apply category filter if specified
            if category:
                filepath = metadata.get("filepath", "")
                if category not in filepath:
                    continue

            if filename not in documents:
                documents[filename] = {
                    "filename": filename,
                    "title": metadata.get("title", "Unknown"),
                    "authors": metadata.get("authors", ""),
                    "year": metadata.get("year", ""),
                    "filepath": metadata.get("filepath", ""),
                    "abstract": metadata.get("abstract", "")
                }

        return list(documents.values())

    def find_similar_to_document(self, filename: str, n_results: int = 5) -> List[Dict]:
        """
        Find documents similar to a given document using its abstract/introduction.

        Args:
            filename: Name of the source PDF file
            n_results: Number of similar documents to return

        Returns:
            List of similar documents
        """
        # Get the document's chunks
        chunks = self.get_document_chunks(filename)

        if not chunks:
            return []

        # Use the first chunk (usually contains abstract/intro) for similarity
        first_chunk_text = chunks[0]["text"]

        # Search for similar content
        results = self.search(first_chunk_text, n_results=n_results * 3)  # Get more results to filter

        # Filter out chunks from the same document and deduplicate
        similar_docs = {}
        for result in results:
            result_filename = result["metadata"]["filename"]
            if result_filename != filename and result_filename not in similar_docs:
                similar_docs[result_filename] = {
                    "filename": result_filename,
                    "title": result["metadata"].get("title", "Unknown"),
                    "authors": result["metadata"].get("authors", ""),
                    "year": result["metadata"].get("year", ""),
                    "similarity": result["similarity"],
                    "matching_text": result["text"][:200] + "..."
                }

                if len(similar_docs) >= n_results:
                    break

        return list(similar_docs.values())

    def search_by_author(self, author_name: str) -> List[Dict]:
        """
        Search for papers by author name.

        Args:
            author_name: Author name to search for

        Returns:
            List of documents by that author
        """
        all_docs = self.list_all_documents()

        # Filter by author (case-insensitive partial match)
        matching_docs = []
        author_name_lower = author_name.lower()

        for doc in all_docs:
            authors_str = doc.get("authors", "").lower()
            if author_name_lower in authors_str:
                matching_docs.append(doc)

        return matching_docs

    def get_collection_stats(self) -> Dict:
        """Get statistics about the collection."""
        count = self.collection.count()
        all_items = self.collection.get()

        # Count unique documents
        unique_docs = set()
        for metadata in all_items["metadatas"]:
            unique_docs.add(metadata["filename"])

        return {
            "total_chunks": count,
            "total_documents": len(unique_docs),
            "collection_name": self.collection.name
        }

    def document_exists(self, filename: str) -> bool:
        """
        Check if a document has already been indexed.

        Args:
            filename: Name of the PDF file

        Returns:
            True if document exists, False otherwise
        """
        results = self.collection.get(
            where={"filename": filename},
            limit=1
        )
        return len(results["ids"]) > 0


if __name__ == "__main__":
    # Test the vector store
    vs = VectorStore()

    # Print stats
    stats = vs.get_collection_stats()
    print(f"Collection stats: {stats}")

    # Test search
    results = vs.search("requirement engineering education", n_results=3)
    for i, result in enumerate(results):
        print(f"\n{i+1}. {result['metadata']['title']}")
        print(f"   Similarity: {result['similarity']:.3f}")
        print(f"   {result['text'][:150]}...")
