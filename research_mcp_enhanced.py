#!/usr/bin/env python3
"""
Enhanced Research MCP Server with Claude API integration for intelligent analysis.
"""

from fastmcp import FastMCP
from typing import Optional, List, Dict
from pathlib import Path
from vector_store import VectorStore
from pdf_processor import PDFProcessor
import json
import anthropic
import os

# Initialize FastMCP server
mcp = FastMCP("research-papers-enhanced")

# Global instances
_vector_store = None
_pdf_processor = None
_config = None
_claude_client = None


def get_claude_client():
    """Get Claude API client."""
    global _claude_client
    if _claude_client is None:
        api_key = os.environ.get('ANTHROPIC_API_KEY')
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY environment variable not set")
        _claude_client = anthropic.Anthropic(api_key=api_key)
    return _claude_client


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
    Semantic search across research papers with intelligent ranking.

    Args:
        query: Search query
        n_results: Number of results (max 20)

    Returns:
        Ranked list of relevant paper sections
    """
    n_results = min(n_results, 20)
    vs = get_vector_store()
    results = vs.search(query, n_results=n_results)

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
            "text": result["text"][:600] + "..." if len(result["text"]) > 600 else result["text"]
        })

    return formatted


@mcp.tool()
def analyze_paper_with_claude(filename: str, question: str) -> Dict:
    """
    Ask Claude to analyze a specific paper and answer questions about it.

    Args:
        filename: PDF filename (e.g., "llms4re.pdf")
        question: Question to ask about the paper

    Returns:
        Claude's analysis of the paper
    """
    vs = get_vector_store()
    chunks = vs.get_document_chunks(filename)

    if not chunks:
        return {"error": f"Paper not found: {filename}"}

    # Get paper content (first 15k chars to stay within context)
    paper_text = "\n\n".join([chunk["text"] for chunk in chunks[:20]])
    if len(paper_text) > 15000:
        paper_text = paper_text[:15000] + "\n\n[Content truncated...]"

    # Get paper metadata
    metadata = chunks[0]["metadata"] if chunks else {}

    prompt = f"""Analyze this research paper and answer the question.

Paper: {metadata.get('title', filename)}
Authors: {metadata.get('authors', 'Unknown')}
Year: {metadata.get('year', 'Unknown')}

Content:
{paper_text}

Question: {question}

Provide a detailed, evidence-based answer citing specific sections from the paper."""

    try:
        client = get_claude_client()
        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=4000,
            messages=[{"role": "user", "content": prompt}]
        )

        return {
            "paper": filename,
            "question": question,
            "analysis": message.content[0].text,
            "metadata": metadata
        }

    except Exception as e:
        return {"error": f"Analysis failed: {str(e)}"}


@mcp.tool()
def compare_papers_with_claude(filenames: List[str], comparison_question: str) -> Dict:
    """
    Use Claude to compare multiple papers and identify relationships.

    Args:
        filenames: List of 2-4 paper filenames
        comparison_question: What to compare (e.g., "methodologies", "findings", "limitations")

    Returns:
        Claude's comparative analysis
    """
    if len(filenames) < 2 or len(filenames) > 4:
        return {"error": "Provide 2-4 papers to compare"}

    vs = get_vector_store()
    papers_content = []

    for filename in filenames:
        chunks = vs.get_document_chunks(filename)
        if chunks:
            text = "\n".join([c["text"] for c in chunks[:10]])[:5000]
            metadata = chunks[0]["metadata"]
            papers_content.append({
                "filename": filename,
                "title": metadata.get("title", filename),
                "authors": metadata.get("authors", "Unknown"),
                "year": metadata.get("year", "Unknown"),
                "content": text
            })

    if not papers_content:
        return {"error": "No papers found"}

    # Build comparison prompt
    papers_text = ""
    for i, paper in enumerate(papers_content, 1):
        papers_text += f"\n\n===== PAPER {i} =====\n"
        papers_text += f"Title: {paper['title']}\n"
        papers_text += f"Authors: {paper['authors']}\n"
        papers_text += f"Year: {paper['year']}\n\n"
        papers_text += paper['content']

    prompt = f"""Compare these research papers and analyze: {comparison_question}

{papers_text}

Provide a structured comparison highlighting:
1. Key similarities
2. Key differences
3. Complementary insights
4. Potential conflicts or contradictions
5. How these papers relate to each other"""

    try:
        client = get_claude_client()
        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=6000,
            messages=[{"role": "user", "content": prompt}]
        )

        return {
            "papers": [p["filename"] for p in papers_content],
            "comparison_focus": comparison_question,
            "analysis": message.content[0].text
        }

    except Exception as e:
        return {"error": f"Comparison failed: {str(e)}"}


@mcp.tool()
def synthesize_research_with_claude(topic: str, max_papers: int = 10) -> Dict:
    """
    Use Claude to synthesize findings across multiple papers on a topic.

    Args:
        topic: Research topic to synthesize (e.g., "scaffolding in programming education")
        max_papers: Maximum number of papers to include (default 10)

    Returns:
        Claude's synthesis of research findings
    """
    vs = get_vector_store()

    # Search for relevant papers
    results = vs.search(topic, n_results=max_papers * 3)

    # Get unique papers
    seen_papers = set()
    paper_chunks = []

    for result in results:
        filename = result["metadata"]["filename"]
        if filename not in seen_papers and len(seen_papers) < max_papers:
            seen_papers.add(filename)
            paper_chunks.append(result)

    if not paper_chunks:
        return {"error": f"No papers found for topic: {topic}"}

    # Build synthesis prompt
    papers_text = ""
    for i, chunk in enumerate(paper_chunks, 1):
        papers_text += f"\n\n===== PAPER {i}: {chunk['metadata']['title']} =====\n"
        papers_text += f"Authors: {chunk['metadata']['authors']}\n"
        papers_text += f"Year: {chunk['metadata']['year']}\n\n"
        papers_text += chunk['text'][:3000]

    prompt = f"""Synthesize the research findings on: {topic}

Papers to analyze:
{papers_text}

Provide a comprehensive synthesis that includes:
1. **Consensus findings**: What do these papers agree on?
2. **Methodological approaches**: What methods are commonly used?
3. **Key insights**: What are the most important takeaways?
4. **Gaps and contradictions**: Where do papers disagree or leave questions unanswered?
5. **Implications for practice**: How should these findings inform practice?
6. **Future research directions**: What questions remain?

Focus on synthesizing across papers, not summarizing each individually."""

    try:
        client = get_claude_client()
        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=8000,
            messages=[{"role": "user", "content": prompt}]
        )

        return {
            "topic": topic,
            "papers_analyzed": len(seen_papers),
            "synthesis": message.content[0].text,
            "papers_included": [c["metadata"]["filename"] for c in paper_chunks]
        }

    except Exception as e:
        return {"error": f"Synthesis failed: {str(e)}"}


@mcp.tool()
def find_research_gaps_with_claude(research_area: str) -> Dict:
    """
    Use Claude to identify research gaps and opportunities based on the corpus.

    Args:
        research_area: Area to analyze (e.g., "requirement engineering education")

    Returns:
        Analysis of research gaps and opportunities
    """
    vs = get_vector_store()

    # Search for papers in this area
    results = vs.search(research_area, n_results=30)

    if not results:
        return {"error": f"No papers found in: {research_area}"}

    # Get content from top papers
    content = ""
    for i, result in enumerate(results[:20], 1):
        content += f"\n\n--- Paper {i}: {result['metadata']['title']} ---\n"
        content += result['text'][:2000]

    prompt = f"""Analyze this research corpus on "{research_area}" and identify research gaps, opportunities, and future directions.

Research content:
{content}

Provide:
1. **Well-studied areas**: What topics have substantial research coverage?
2. **Research gaps**: What important questions remain unanswered?
3. **Methodological gaps**: What research methods are underutilized?
4. **Emerging opportunities**: What new directions show promise?
5. **Interdisciplinary connections**: What fields could provide valuable insights?
6. **Practical implications**: What real-world problems need more research attention?

Be specific and cite evidence from the papers."""

    try:
        client = get_claude_client()
        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=6000,
            messages=[{"role": "user", "content": prompt}]
        )

        return {
            "research_area": research_area,
            "papers_analyzed": len(results),
            "gap_analysis": message.content[0].text
        }

    except Exception as e:
        return {"error": f"Gap analysis failed: {str(e)}"}


@mcp.tool()
def get_citation_network_insights() -> Dict:
    """
    Get insights from the citation network analysis.

    Returns:
        Summary of citation network data and top researchers
    """
    citation_data_dir = Path(__file__).parent / "citation_data"

    # Load researcher analysis if available
    analysis_file = citation_data_dir / "researcher_analysis.json"
    if analysis_file.exists():
        with open(analysis_file, 'r') as f:
            data = json.load(f)
            return {
                "status": "available",
                "total_researchers": len(data.get('researchers', [])),
                "top_researchers": data.get('researchers', [])[:10],
                "total_papers_mined": data.get('total_papers_mined', 0)
            }

    return {
        "status": "not_available",
        "message": "Run citation_miner.py first to generate citation network data"
    }


@mcp.tool()
def list_all_papers(category: Optional[str] = None) -> List[Dict]:
    """
    List all indexed papers with metadata.

    Args:
        category: Optional subdirectory filter ("related works (read)", "tangential", "neuro-edu", or None for all)

    Returns:
        List of all papers with metadata
    """
    vs = get_vector_store()
    all_docs = vs.list_all_documents()

    if category:
        all_docs = [doc for doc in all_docs if category.lower() in doc.get('path', '').lower()]

    return sorted(all_docs, key=lambda x: x.get('year', '0'), reverse=True)


@mcp.tool()
def get_research_constitution() -> str:
    """
    Get the research constitution document.

    Returns:
        Full text of the research constitution
    """
    constitution_path = Path.home() / "Desktop" / "Research" / "research_constitution.md"

    if constitution_path.exists():
        with open(constitution_path, 'r') as f:
            return f.read()
    else:
        return "Research constitution not found. Run generate_constitution.py first."


if __name__ == "__main__":
    # Run the MCP server
    mcp.run()
