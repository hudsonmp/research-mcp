# Research MCP Server with Citation Analysis

An intelligent research infrastructure that indexes papers, mines citations, and uses Claude API to provide deep insights.

## Components

### 1. Core MCP Server (`research_mcp_enhanced.py`)

Enhanced MCP server with Claude API integration providing:

**Standard Tools:**
- `search_papers(query, n_results)` - Semantic search across corpus
- `list_all_papers(category)` - List all indexed papers
- `get_research_constitution()` - Get research synthesis document

**Claude-Powered Tools:**
- `analyze_paper_with_claude(filename, question)` - Ask Claude questions about specific papers
- `compare_papers_with_claude(filenames, comparison_question)` - Compare 2-4 papers
- `synthesize_research_with_claude(topic, max_papers)` - Synthesize findings across papers on a topic
- `find_research_gaps_with_claude(research_area)` - Identify research gaps and opportunities
- `get_citation_network_insights()` - Get citation network analysis results

### 2. Citation Mining (`citation_miner.py`)

Automatically extracts citations from your PDF corpus and uses Claude to:
- Parse references sections
- Extract author names and affiliations
- Identify research tags (requirement engineering, CS education, HCI, etc.)
- Analyze prolific authors
- Find promising researchers to contact

**Output:**
- `citation_data/citations_db.json` - Full citation database
- `citation_data/author_papers.json` - Author -> papers mapping
- `citation_data/author_affiliations.json` - Author -> institution mapping
- `citation_data/researcher_analysis.json` - Top researchers identified by Claude

### 3. Research Visualization (`research_visualizer.py`)

Creates interactive HTML visualizations:
- **Network graph**: Citation relationships between papers, authors, and works
- **Author analysis dashboard**: Top authors, research areas, publication trends
- **Topic clusters**: Co-occurrence network of research topics

**Output:**
- `citation_data/research_network.html` - Interactive network visualization
- `citation_data/author_analysis.html` - Multi-panel dashboard
- `citation_data/topic_clusters.html` - Topic relationship visualization

## Usage

### Quick Start

```bash
# Set API key
export ANTHROPIC_API_KEY=your_key_here

# Run full analysis pipeline
./run_citation_analysis.sh
```

### Step-by-Step

```bash
# 1. Mine citations (uses Claude API)
python citation_miner.py

# 2. Generate visualizations
python research_visualizer.py

# 3. Use enhanced MCP server (add to ~/.mcp.json)
python research_mcp_enhanced.py
```

### Using the Enhanced MCP Server

Update `~/.mcp.json`:

```json
{
  "research": {
    "command": "/Users/hudsonmitchell-pullman/research-mcp/venv/bin/python",
    "args": [
      "/Users/hudsonmitchell-pullman/research-mcp/research_mcp_enhanced.py"
    ],
    "env": {
      "ANTHROPIC_API_KEY": "your_key_here"
    }
  }
}
```

Then restart Claude Code.

### Example MCP Tool Usage

```python
# Analyze a specific paper
analyze_paper_with_claude(
    filename="llms4re.pdf",
    question="What methodology did they use and what were the limitations?"
)

# Compare papers
compare_papers_with_claude(
    filenames=["req-eng-education.pdf", "scaffoldProblemSolving.pdf"],
    comparison_question="How do these papers approach teaching requirement engineering?"
)

# Synthesize research on a topic
synthesize_research_with_claude(
    topic="metacognitive scaffolding in programming education",
    max_papers=8
)

# Find research gaps
find_research_gaps_with_claude(
    research_area="requirement engineering education"
)
```

## How Citation Mining Works

1. **Extract References**: Parses PDF references sections using PyMuPDF
2. **Parse with Claude**: Sends references to Claude for structured extraction
3. **Extract Affiliations**: Gets author institutions from paper headers
4. **Build Network**: Creates citation graph connecting papers and authors
5. **Analyze with Claude**: Identifies prolific authors and promising researchers
6. **Visualize**: Generates interactive HTML visualizations

## Cost Estimate

Citation mining uses Claude API:
- **Haiku** for author affiliations (~$0.001 per paper)
- **Sonnet** for citation parsing and analysis (~$0.02 per paper)

For 94 papers: ~$2-3 total

## Architecture

```
Papers (PDFs)
    ↓
PDF Processor → Chunks → Vector Store (ChromaDB)
    ↓                          ↓
Citation Miner              Search/Retrieve
    ↓                          ↓
Claude API ← → MCP Server → Claude Code
    ↓
Visualizations (HTML)
```

## Files

- `citation_miner.py` - Citation extraction and analysis
- `research_visualizer.py` - Visualization generation
- `research_mcp_enhanced.py` - Enhanced MCP server with Claude integration
- `run_citation_analysis.sh` - Full pipeline runner
- `pdf_processor.py` - PDF text extraction
- `vector_store.py` - ChromaDB interface
- `indexer.py` - Paper indexing
- `config.json` - Configuration
- `requirements.txt` - Python dependencies

## Next Steps

1. Run citation analysis to find researchers
2. Explore visualizations to understand research landscape
3. Use MCP tools to synthesize findings
4. Identify collaboration opportunities
5. Draft outreach based on citation network insights
