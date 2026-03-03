# Research Discovery Pipeline

A complete end-to-end system for discovering researchers and PhD students aligned with your research interests by analyzing semantic overlap between your Google Docs notes and academic papers.

## Overview

This pipeline combines:
- **94 indexed research PDFs** in ChromaDB (existing)
- **Google Docs research notes** (via MCP integration)
- **Semantic Scholar API** for author/student discovery
- **Sentence-transformers** (all-MiniLM-L6-v2) for embeddings

## Architecture

```
User's Google Docs Notes
         ↓
    [Vectorizer] → ChromaDB (notes)
         ↓
    [Author Discovery] ← ChromaDB (papers)
         ↓
    Ranked Authors by Alignment
         ↓
    [PhD Student Discovery] ← Semantic Scholar API
         ↓
    Discovered Students
         ↓
    [Alignment Verifier]
         ↓
    High-Alignment Students
         ↓
    [Graph Builder]
         ↓
    Collaboration Network (JSON)
```

## Pipeline Steps

### Step 1: Notes Vectorization
**Script:** `notes_vectorizer.py`

- Fetches research notes from Google Drive (via MCP)
- Chunks text into 500-character segments with 50-char overlap
- Generates embeddings using all-MiniLM-L6-v2
- Stores in ChromaDB at `chroma_db_notes/`

**Output:** ChromaDB collection "research_notes"

### Step 2: Author Discovery
**Script:** `author_discovery.py`

- For each note, finds top-10 most similar paper chunks from papers DB
- Extracts authors from matching papers
- Ranks authors by weighted score: `similarity_score × (1 + 0.1 × frequency)`
- Filters by minimum similarity threshold (default: 0.3)

**Output:** `citation_data/aligned_authors.json`

### Step 3: PhD Student Discovery
**Script:** Uses `phd_student_discovery.py`

- Takes top-30 aligned authors
- Uses Semantic Scholar API to fetch co-authorship patterns
- Identifies likely PhD students via:
  - 3+ papers together
  - Junior status (lower h-index)
  - Collaboration timespan

**Output:** `citation_data/phd_students_discovered.json`

### Step 4: Alignment Verification
**Script:** `alignment_verifier.py`

- For each discovered student, calculates semantic similarity between:
  - Student's research profile (papers, abstracts, interests)
  - User's aggregated notes
- Scores students on 0-1 scale
- Flags high-alignment students (score ≥ 0.5)

**Output:** `citation_data/verified_students.json`

### Step 5: Collaboration Graph
**Script:** `collaboration_graph_builder.py`

- Builds network graph with nodes:
  - User (you)
  - Research notes
  - Papers
  - Authors
  - PhD students
- Edges represent:
  - `authored`: Author → Paper
  - `similar_to`: Note → Paper (with similarity weight)
  - `advises`: Author → Student
  - `potential_collaboration`: User → Student (high alignment)

**Output:** `collaboration_graph.json`

## Installation

```bash
cd /Users/hudsonmitchell-pullman/research-mcp

# Activate virtual environment
source venv/bin/activate

# Install dependencies (already done)
pip install -r requirements.txt
```

## Usage

### Full Pipeline with Test Data

```bash
python run_discovery_pipeline.py --test-data --top-authors 30
```

### Using Existing Notes DB (Skip Step 1)

```bash
python run_discovery_pipeline.py --skip-docs --top-authors 30
```

### With Google Drive MCP (requires MCP setup)

```bash
python run_discovery_pipeline.py --google-docs --top-authors 30 --min-alignment 0.5
```

### Running Individual Steps

```python
# Step 1: Vectorize notes
from notes_vectorizer import NotesVectorizer
vectorizer = NotesVectorizer()
vectorizer.add_google_doc(
    doc_id="doc123",
    title="Research Ideas",
    content="...",
    url="https://docs.google.com/..."
)

# Step 2: Discover authors
from author_discovery import AuthorDiscovery
discovery = AuthorDiscovery()
results = discovery.discover_aligned_authors(
    top_k_papers_per_note=10,
    min_similarity=0.3
)

# Step 3: Discover PhD students
from phd_student_discovery import discover_phd_students
students = discover_phd_students("Author Name")

# Step 4: Verify alignment
from alignment_verifier import AlignmentVerifier
verifier = AlignmentVerifier()
verified = verifier.verify_students_batch(all_students)

# Step 5: Build graph
from collaboration_graph_builder import CollaborationGraphBuilder
builder = CollaborationGraphBuilder()
graph = builder.build_graph(notes_data, authors_data, verified_data)
```

## Configuration

### Key Parameters

- `top_k_papers_per_note`: Papers to match per note (default: 10)
- `min_similarity`: Minimum similarity threshold (default: 0.3)
- `top_n_authors`: Authors to process for PhD discovery (default: 30)
- `min_alignment`: Alignment threshold for flagging students (default: 0.5)

### Embedding Model

All components use **all-MiniLM-L6-v2** for consistency:
- 384-dimensional embeddings
- Fast inference (~100 docs/sec)
- Same model used for papers DB

### ChromaDB Paths

- Papers: `/Users/hudsonmitchell-pullman/research-mcp/chroma_db`
- Notes: `/Users/hudsonmitchell-pullman/research-mcp/chroma_db_notes`

## Outputs

### aligned_authors.json
```json
{
  "total_authors": 150,
  "ranked_authors": [
    {
      "name": "John Doe",
      "weighted_score": 12.5,
      "avg_similarity": 0.78,
      "paper_count": 8,
      "matching_papers": [...],
      "note_alignments": [...]
    }
  ]
}
```

### verified_students.json
```json
{
  "high_alignment_students": [
    {
      "student_name": "Jane Smith",
      "alignment_score": 0.82,
      "alignment_level": "high",
      "h_index": 3,
      "papers_with_advisor": 5,
      "advisor_name": "John Doe"
    }
  ]
}
```

### collaboration_graph.json
```json
{
  "nodes": [
    {"id": "user", "type": "user", "label": "Your Research"},
    {"id": "note_1", "type": "note", "label": "Research Ideas"},
    {"id": "paper_123", "type": "paper", "label": "AI in Education"},
    {"id": "author_johndoe", "type": "author", "label": "John Doe"},
    {"id": "student_janesmith", "type": "student", "label": "Jane Smith"}
  ],
  "edges": [
    {"source": "user", "target": "note_1", "type": "authored"},
    {"source": "note_1", "target": "paper_123", "type": "similar_to", "weight": 0.78},
    {"source": "author_johndoe", "target": "paper_123", "type": "authored"},
    {"source": "author_johndoe", "target": "student_janesmith", "type": "advises"},
    {"source": "user", "target": "student_janesmith", "type": "potential_collaboration", "weight": 0.82}
  ]
}
```

## Data Flow

1. **Input:** Google Docs notes (raw text)
2. **Process:** Chunk → Embed → Store in ChromaDB
3. **Match:** Query papers DB with note embeddings
4. **Extract:** Authors from matching papers
5. **Rank:** Authors by alignment score
6. **Discover:** PhD students via Semantic Scholar
7. **Verify:** Student alignment with notes
8. **Build:** Collaboration network graph
9. **Output:** JSON graph for visualization

## Performance

- **Notes vectorization:** ~1 second per note (with chunking)
- **Author discovery:** ~5 seconds for 10 notes
- **PhD student discovery:** ~10 seconds per author (with caching)
- **Alignment verification:** ~0.5 seconds per student
- **Graph building:** ~2 seconds

**Total for 10 notes, 30 authors:**
- ~6-8 minutes (with Semantic Scholar API delays)

## Caching

All Semantic Scholar API calls are cached in `s2_cache/`:
- Author profiles
- Paper metadata
- Co-authorship data
- 30-day cache expiry

## Google Drive MCP Integration

### Setup (Required for --google-docs)

1. Install Google Drive MCP server
2. Configure MCP in Claude Desktop settings
3. Authenticate with Google account

### MCP Functions Used

- `search()`: Find research-related Google Docs
- `getGoogleDocContent()`: Fetch document text

### Example MCP Usage

```python
# In run_discovery_pipeline.py (when --google-docs is enabled)
from mcp import use_mcp_tool

# Search for research notes
docs = use_mcp_tool("google-drive", "search", {
    "query": "research notes OR project ideas",
    "mimeType": "application/vnd.google-apps.document"
})

# Fetch content
for doc in docs:
    content = use_mcp_tool("google-drive", "getGoogleDocContent", {
        "documentId": doc["id"]
    })
```

## Troubleshooting

### Issue: No authors found
- **Solution:** Lower `min_similarity` threshold (try 0.2)
- **Cause:** Notes may be too different from paper content

### Issue: No PhD students discovered
- **Solution:** Increase `top_n_authors` or use more established authors
- **Cause:** Junior authors may not have PhD students yet

### Issue: ChromaDB collection not found
- **Solution:** Run `notes_vectorizer.py` standalone first
- **Cause:** Notes DB not initialized

### Issue: Semantic Scholar rate limit
- **Solution:** Wait 5 minutes or use cached data
- **Cause:** 100 requests per 5-minute window exceeded

## Future Enhancements

1. **Web scraping** for student profiles (faculty pages, personal sites)
2. **Citation network** analysis for research impact
3. **Topic modeling** for research area clustering
4. **Interactive visualization** (D3.js, Plotly, or NetworkX)
5. **Email suggestions** for outreach
6. **Conference recommendations** based on alignment

## File Structure

```
research-mcp/
├── notes_vectorizer.py          # Step 1: Vectorize Google Docs
├── author_discovery.py          # Step 2: Find aligned authors
├── phd_student_discovery.py     # Step 3: Discover students
├── alignment_verifier.py        # Step 4: Verify alignment
├── collaboration_graph_builder.py # Step 5: Build graph
├── run_discovery_pipeline.py    # Orchestrator
├── chroma_db/                   # Papers vector DB (existing)
├── chroma_db_notes/             # Notes vector DB (new)
├── s2_cache/                    # Semantic Scholar cache
└── citation_data/               # Pipeline outputs
    ├── aligned_authors.json
    ├── phd_students_discovered.json
    ├── verified_students.json
    └── pipeline_summary.json
```

## License

MIT

## Credits

Built using:
- **ChromaDB** - Vector database
- **Sentence-Transformers** - Embedding model
- **Semantic Scholar API** - Academic graph
- **FastMCP** - MCP server framework
