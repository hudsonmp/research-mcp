#!/usr/bin/env python3
"""
Research MCP Server - Provides semantic search and analysis for research papers.
"""

from fastmcp import FastMCP
from typing import Optional, List, Dict
from pathlib import Path
from vector_store import VectorStore
from pdf_processor import PDFProcessor
import json

# Initialize FastMCP server
mcp = FastMCP("research-papers")

# Global instances (initialized on first use)
_vector_store = None
_pdf_processor = None
_config = None


def get_vector_store() -> VectorStore:
    """Lazy initialization of vector store."""
    global _vector_store
    if _vector_store is None:
        config_path = Path(__file__).parent / "config.json"
        _vector_store = VectorStore(str(config_path))
    return _vector_store


def get_pdf_processor() -> PDFProcessor:
    """Lazy initialization of PDF processor."""
    global _pdf_processor
    if _pdf_processor is None:
        config_path = Path(__file__).parent / "config.json"
        _pdf_processor = PDFProcessor(str(config_path))
    return _pdf_processor


def get_config() -> dict:
    """Load configuration."""
    global _config
    if _config is None:
        config_path = Path(__file__).parent / "config.json"
        with open(config_path, 'r') as f:
            _config = json.load(f)
    return _config


@mcp.tool()
def search_papers(query: str, n_results: int = 5) -> List[Dict]:
    """
    Semantic search across all research papers.

    Args:
        query: Search query (e.g., "requirement engineering pedagogy", "LLMs for software engineering")
        n_results: Number of results to return (default: 5, max: 20)

    Returns:
        List of relevant paper chunks with metadata and similarity scores
    """
    n_results = min(n_results, 20)  # Cap at 20 results
    vs = get_vector_store()

    results = vs.search(query, n_results=n_results)

    # Format results for readability
    formatted = []
    for i, result in enumerate(results, 1):
        formatted.append({
            "rank": i,
            "filename": result["metadata"]["filename"],
            "title": result["metadata"]["title"],
            "authors": result["metadata"]["authors"],
            "year": result["metadata"]["year"],
            "page": result["metadata"]["page"],
            "similarity_score": round(result["similarity"], 3),
            "relevant_text": result["text"][:500] + "..." if len(result["text"]) > 500 else result["text"]
        })

    return formatted


@mcp.tool()
def get_paper_summary(filename: str) -> Dict:
    """
    Get comprehensive summary of a specific paper.

    Args:
        filename: Name of the PDF file (e.g., "llms4re.pdf")

    Returns:
        Dictionary with paper metadata, abstract, and summary information
    """
    vs = get_vector_store()

    # Get document chunks
    chunks = vs.get_document_chunks(filename)

    if not chunks:
        return {
            "error": f"Paper '{filename}' not found in the index",
            "suggestion": "Use list_all_papers() to see available papers"
        }

    # Extract metadata from first chunk
    metadata = chunks[0]["metadata"]

    # Get first few chunks for context (abstract + intro)
    intro_text = ""
    for chunk in chunks[:3]:
        intro_text += chunk["text"] + "\n\n"

    return {
        "filename": filename,
        "title": metadata["title"],
        "authors": metadata["authors"],
        "year": metadata["year"],
        "abstract": metadata["abstract"],
        "num_chunks": len(chunks),
        "intro_excerpt": intro_text[:1000] + "..." if len(intro_text) > 1000 else intro_text,
        "filepath": metadata["filepath"]
    }


@mcp.tool()
def list_all_papers(category: Optional[str] = None) -> List[Dict]:
    """
    List all indexed research papers.

    Args:
        category: Optional filter by subdirectory name
                  Options: "related works (read)", "tangential", "neuro-edu", or None for all

    Returns:
        List of all papers with basic metadata
    """
    vs = get_vector_store()

    documents = vs.list_all_documents(category=category)

    # Format for readability
    formatted = []
    for doc in documents:
        formatted.append({
            "filename": doc["filename"],
            "title": doc["title"],
            "authors": doc["authors"][:100] + "..." if len(doc["authors"]) > 100 else doc["authors"],
            "year": doc["year"],
            "category": _extract_category(doc["filepath"])
        })

    # Sort by year (newest first) and then by title
    formatted.sort(key=lambda x: (-(int(x["year"]) if x["year"] and x["year"].isdigit() else 0), x["title"]))

    return {
        "total_papers": len(formatted),
        "filter_applied": category if category else "None (showing all)",
        "papers": formatted
    }


@mcp.tool()
def find_related_papers(filename: str, n_results: int = 5) -> List[Dict]:
    """
    Find papers similar to a given paper based on content similarity.

    Args:
        filename: Name of the PDF file to find papers related to
        n_results: Number of similar papers to return (default: 5)

    Returns:
        List of similar papers with similarity scores
    """
    vs = get_vector_store()

    similar = vs.find_similar_to_document(filename, n_results=n_results)

    if not similar:
        return {
            "error": f"Could not find similar papers for '{filename}'",
            "suggestion": "Check that the filename is correct using list_all_papers()"
        }

    # Format results
    formatted = []
    for i, doc in enumerate(similar, 1):
        formatted.append({
            "rank": i,
            "filename": doc["filename"],
            "title": doc["title"],
            "authors": doc["authors"][:100] + "..." if len(doc["authors"]) > 100 else doc["authors"],
            "year": doc["year"],
            "similarity_score": round(doc["similarity"], 3),
            "why_similar": doc["matching_text"]
        })

    return {
        "source_paper": filename,
        "similar_papers": formatted
    }


@mcp.tool()
def search_by_author(author_name: str) -> List[Dict]:
    """
    Search for papers by author name.

    Args:
        author_name: Author name or partial name to search for (case-insensitive)

    Returns:
        List of papers by that author
    """
    vs = get_vector_store()

    papers = vs.search_by_author(author_name)

    if not papers:
        return {
            "query": author_name,
            "found": 0,
            "papers": [],
            "suggestion": "Try a different spelling or just the last name"
        }

    # Format results
    formatted = []
    for doc in papers:
        formatted.append({
            "filename": doc["filename"],
            "title": doc["title"],
            "authors": doc["authors"],
            "year": doc["year"]
        })

    # Sort by year (newest first)
    formatted.sort(key=lambda x: -(int(x["year"]) if x["year"] and x["year"].isdigit() else 0))

    return {
        "query": author_name,
        "found": len(formatted),
        "papers": formatted
    }


@mcp.tool()
def get_research_constitution() -> str:
    """
    Retrieve the research constitution document.

    Returns:
        Content of the research constitution markdown file
    """
    constitution_path = Path.home() / "Desktop" / "Research" / "research_constitution.md"

    if not constitution_path.exists():
        return "Research constitution not yet generated. Please run the constitution generation process first."

    with open(constitution_path, 'r') as f:
        content = f.read()

    return content


def _extract_category(filepath: str) -> str:
    """Extract category from filepath."""
    path = Path(filepath)
    papers_dir = Path(get_config()["papers_directory"])

    try:
        rel_path = path.relative_to(papers_dir)
        if len(rel_path.parts) > 1:
            return rel_path.parts[0]
    except ValueError:
        pass

    return "Uncategorized"


if __name__ == "__main__":
    # Run the MCP server
    mcp.run()
