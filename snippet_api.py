"""
API Server for PDF Snippet Generation

Provides REST API endpoints for generating and managing email snippets
from research papers.
"""

from fastapi import FastAPI, HTTPException, Body
from pydantic import BaseModel, Field
from typing import List, Optional, Dict
from pathlib import Path
import uvicorn

from pdf_annotator import PDFAnnotator


# Pydantic models for API
class SnippetGenerationRequest(BaseModel):
    """Request model for generating snippets."""
    paper_id: str = Field(..., description="Paper identifier (filename without .pdf)")
    researcher_name: str = Field(..., description="Name of the researcher to contact")
    email_context: str = Field(
        ...,
        description="Context for email (e.g., 'initial outreach', 'collaboration proposal', 'paper discussion')"
    )
    user_research_topic: Optional[str] = Field(
        None,
        description="Description of user's research topic"
    )
    top_k: int = Field(3, description="Number of snippets to generate", ge=1, le=10)
    papers_directory: Optional[str] = Field(
        None,
        description="Override default papers directory"
    )


class SnippetResponse(BaseModel):
    """Response model for snippet generation."""
    snippets: List[Dict]
    suggested_order: List[int]
    researcher_name: str
    email_context: str
    paper_title: str
    paper_path: str


class PassageExtractionRequest(BaseModel):
    """Request model for extracting passages."""
    paper_id: str = Field(..., description="Paper identifier")
    query: str = Field(..., description="Search query for relevant passages")
    top_k: int = Field(5, description="Number of passages to extract", ge=1, le=20)
    context_sentences: int = Field(2, description="Number of context sentences", ge=0, le=5)
    papers_directory: Optional[str] = Field(None, description="Override default papers directory")


class AnnotatePDFRequest(BaseModel):
    """Request model for creating annotated PDFs."""
    paper_id: str = Field(..., description="Paper identifier")
    query: str = Field(..., description="Query used to extract passages")
    top_k: int = Field(3, description="Number of passages to highlight", ge=1, le=10)
    papers_directory: Optional[str] = Field(None, description="Override default papers directory")


class LibraryQueryRequest(BaseModel):
    """Request model for querying snippet library."""
    paper_id: str = Field(..., description="Paper identifier")
    query: Optional[str] = Field(None, description="Specific query to retrieve")


# Initialize FastAPI app
app = FastAPI(
    title="Research Paper Snippet API",
    description="API for extracting and formatting research paper snippets for email outreach",
    version="1.0.0"
)

# Initialize annotator
annotator = PDFAnnotator()

# Default papers directory
DEFAULT_PAPERS_DIR = "/Users/hudsonmitchell-pullman/Desktop/Research/Papers"


def get_paper_path(paper_id: str, papers_directory: Optional[str] = None) -> str:
    """
    Get full path to a paper file.

    Args:
        paper_id: Paper identifier (with or without .pdf)
        papers_directory: Optional override for papers directory

    Returns:
        Full path to PDF file

    Raises:
        HTTPException: If paper not found
    """
    base_dir = Path(papers_directory) if papers_directory else Path(DEFAULT_PAPERS_DIR)

    # Handle paper_id with or without .pdf extension
    if not paper_id.endswith('.pdf'):
        paper_id = f"{paper_id}.pdf"

    paper_path = base_dir / paper_id

    if not paper_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"Paper not found: {paper_id} in {base_dir}"
        )

    return str(paper_path)


@app.get("/")
async def root():
    """Root endpoint with API information."""
    return {
        "message": "Research Paper Snippet API",
        "version": "1.0.0",
        "endpoints": {
            "/api/snippets/generate": "Generate email snippets for a paper",
            "/api/snippets/extract": "Extract key passages from a paper",
            "/api/snippets/annotate": "Create annotated PDF with highlights",
            "/api/snippets/library": "Query snippet library",
            "/api/papers/list": "List all available papers",
            "/health": "Health check"
        }
    }


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy"}


@app.post("/api/snippets/generate", response_model=SnippetResponse)
async def generate_snippets(request: SnippetGenerationRequest):
    """
    Generate formatted email snippets for contacting a researcher.

    This endpoint finds the most relevant passages in a paper and formats them
    for inclusion in an outreach email.
    """
    try:
        # Get paper path
        paper_path = get_paper_path(request.paper_id, request.papers_directory)

        # Generate snippets
        result = annotator.generate_email_snippets(
            pdf_path=paper_path,
            researcher_name=request.researcher_name,
            email_context=request.email_context,
            user_research_topic=request.user_research_topic or "",
            top_k=request.top_k
        )

        # Get paper metadata
        from pdf_processor import PDFProcessor
        processor = PDFProcessor()
        metadata = processor.extract_metadata(paper_path)

        result["paper_title"] = metadata.get("title", "Unknown")
        result["paper_path"] = paper_path

        return result

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating snippets: {str(e)}")


@app.post("/api/snippets/extract")
async def extract_passages(request: PassageExtractionRequest):
    """
    Extract key passages from a paper based on a search query.

    Returns raw passages with metadata and relevance scores.
    """
    try:
        # Get paper path
        paper_path = get_paper_path(request.paper_id, request.papers_directory)

        # Extract passages
        snippets = annotator.extract_key_passages(
            pdf_path=paper_path,
            query=request.query,
            top_k=request.top_k,
            context_sentences=request.context_sentences
        )

        # Convert to dict
        snippets_dict = [
            {
                "text": s.text,
                "page": s.page,
                "type": s.type,
                "relevance_score": s.relevance_score,
                "context_before": s.context_before,
                "context_after": s.context_after,
                "email_formatted": s.email_formatted
            }
            for s in snippets
        ]

        return {
            "paper_id": request.paper_id,
            "query": request.query,
            "passages": snippets_dict,
            "count": len(snippets_dict)
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error extracting passages: {str(e)}")


@app.post("/api/snippets/annotate")
async def annotate_pdf(request: AnnotatePDFRequest):
    """
    Create an annotated PDF with highlighted passages.

    Generates a new PDF with color-coded highlights for different passage types.
    """
    try:
        # Get paper path
        paper_path = get_paper_path(request.paper_id, request.papers_directory)

        # Extract passages
        snippets = annotator.extract_key_passages(
            pdf_path=paper_path,
            query=request.query,
            top_k=request.top_k
        )

        # Create annotated PDF
        annotated_path = annotator.highlight_passage_in_pdf(
            pdf_path=paper_path,
            snippets=snippets
        )

        return {
            "original_pdf": paper_path,
            "annotated_pdf": annotated_path,
            "highlights_count": len(snippets),
            "passage_types": list(set(s.type for s in snippets))
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error annotating PDF: {str(e)}")


@app.post("/api/snippets/library")
async def query_library(request: LibraryQueryRequest):
    """
    Query the snippet library for previously extracted snippets.

    Returns cached snippets to avoid re-processing.
    """
    try:
        snippets = annotator.get_snippets_from_library(
            paper_id=request.paper_id,
            query=request.query
        )

        return {
            "paper_id": request.paper_id,
            "query": request.query,
            "snippets": snippets,
            "count": len(snippets)
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error querying library: {str(e)}")


@app.get("/api/papers/list")
async def list_papers(directory: Optional[str] = None):
    """
    List all available papers in the papers directory.

    Args:
        directory: Optional override for papers directory

    Returns:
        List of available papers with metadata
    """
    try:
        papers_dir = Path(directory) if directory else Path(DEFAULT_PAPERS_DIR)

        if not papers_dir.exists():
            raise HTTPException(
                status_code=404,
                detail=f"Papers directory not found: {papers_dir}"
            )

        # Get all PDF files
        pdf_files = list(papers_dir.glob("*.pdf"))

        papers = []
        for pdf_path in pdf_files:
            papers.append({
                "paper_id": pdf_path.stem,
                "filename": pdf_path.name,
                "path": str(pdf_path),
                "size_mb": round(pdf_path.stat().st_size / (1024 * 1024), 2)
            })

        # Sort by filename
        papers.sort(key=lambda x: x["filename"])

        return {
            "directory": str(papers_dir),
            "count": len(papers),
            "papers": papers
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error listing papers: {str(e)}")


@app.get("/api/library/stats")
async def library_stats():
    """Get statistics about the snippet library."""
    try:
        library = annotator.snippet_library

        total_papers = len(library)
        total_queries = sum(len(paper_data.get("queries", {})) for paper_data in library.values())
        total_snippets = sum(
            len(query_data.get("snippets", []))
            for paper_data in library.values()
            for query_data in paper_data.get("queries", {}).values()
        )

        return {
            "total_papers": total_papers,
            "total_queries": total_queries,
            "total_snippets": total_snippets,
            "papers": list(library.keys())
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting stats: {str(e)}")


def start_server(host: str = "0.0.0.0", port: int = 8000):
    """Start the API server."""
    print(f"\nStarting Research Paper Snippet API on {host}:{port}")
    print(f"Papers directory: {DEFAULT_PAPERS_DIR}")
    print(f"\nAPI Documentation available at: http://{host}:{port}/docs")
    print(f"OpenAPI schema available at: http://{host}:{port}/openapi.json\n")

    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    start_server()
