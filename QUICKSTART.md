# Research Discovery Pipeline - Quick Start Guide

## What This Does

Finds researchers and PhD students whose work aligns with YOUR research interests by:
1. Analyzing your Google Docs research notes
2. Matching them against 94 indexed research papers
3. Discovering authors of matching papers
4. Finding their PhD students via Semantic Scholar
5. Verifying alignment with your interests
6. Building a collaboration network graph

## 5-Minute Quick Start

### Option 1: Test Run (No Setup Required)

```bash
cd /Users/hudsonmitchell-pullman/research-mcp
source venv/bin/activate

# Run with test data
python run_discovery_pipeline.py --test-data --top-authors 10
```

**Output Files:**
- `citation_data/aligned_authors.json` - Ranked authors
- `citation_data/phd_students_discovered.json` - PhD students found
- `citation_data/verified_students.json` - High-alignment students
- `collaboration_graph.json` - Network graph

### Option 2: Use Existing Notes Database

If you already ran the vectorizer:

```bash
python run_discovery_pipeline.py --skip-docs --top-authors 30
```

### Option 3: With Real Google Docs

```bash
# 1. Fetch notes from Google Drive (mock example)
python google_drive_integration_example.py

# 2. Run pipeline with fetched notes
python run_discovery_pipeline.py --google-docs
```

## Step-by-Step Walkthrough

### 1. Vectorize Your Research Notes

```python
from notes_vectorizer import NotesVectorizer

# Initialize
vectorizer = NotesVectorizer()

# Add a note
vectorizer.add_google_doc(
    doc_id="note_001",
    title="My Research Ideas",
    content="""
    I'm interested in AI for software engineering education.
    Specifically: requirement engineering, developer tools,
    and learning analytics.
    """,
    url="https://docs.google.com/document/d/..."
)

# Check stats
stats = vectorizer.get_stats()
print(f"Indexed {stats['total_notes']} notes")
```

### 2. Discover Aligned Authors

```python
from author_discovery import AuthorDiscovery

# Initialize
discovery = AuthorDiscovery()

# Find authors
results = discovery.discover_aligned_authors(
    top_k_papers_per_note=10,  # Papers to match per note
    min_similarity=0.3          # Similarity threshold
)

# View top authors
for author in results['ranked_authors'][:10]:
    print(f"{author['name']}: {author['weighted_score']:.2f}")
```

### 3. Discover PhD Students

```python
from phd_student_discovery import discover_phd_students

# For a specific author
result = discover_phd_students("Author Name")

print(f"Found {len(result['students'])} PhD students")
for student in result['students']:
    print(f"  - {student['name']} ({student['papers_with_advisor']} papers)")
```

### 4. Verify Alignment

```python
from alignment_verifier import AlignmentVerifier

# Load students from step 3
import json
with open('citation_data/phd_students_discovered.json') as f:
    data = json.load(f)

all_students = []
for advisor in data['advisors']:
    all_students.extend(advisor['students'])

# Verify alignment
verifier = AlignmentVerifier()
results = verifier.verify_students_batch(all_students, min_alignment=0.5)

# View high-alignment students
for student in results['high_alignment_students'][:10]:
    print(f"{student['student_name']}: {student['alignment_score']:.3f}")
```

### 5. Build Collaboration Graph

```python
from collaboration_graph_builder import CollaborationGraphBuilder

# Load results from previous steps
import json
with open('citation_data/aligned_authors.json') as f:
    author_results = json.load(f)
with open('citation_data/verified_students.json') as f:
    verified_results = json.load(f)

# Build graph
builder = CollaborationGraphBuilder()
graph = builder.build_graph(
    {"total_notes": 5},
    author_results,
    verified_results
)

# Save
builder.save_graph(graph, 'collaboration_graph.json')

print(f"Graph: {graph['metadata']['total_nodes']} nodes, {graph['metadata']['total_edges']} edges")
```

## Understanding the Output

### aligned_authors.json

```json
{
  "ranked_authors": [
    {
      "name": "John Doe",
      "weighted_score": 15.8,      // Higher = better alignment
      "avg_similarity": 0.82,       // Average similarity to your notes
      "paper_count": 12,            // Papers matching your notes
      "matching_papers": [...]      // Top matching papers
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
      "alignment_score": 0.85,      // 0-1, higher = better
      "alignment_level": "high",    // high/medium/low/minimal
      "h_index": 4,
      "papers_with_advisor": 6,
      "advisor_name": "John Doe"
    }
  ]
}
```

### collaboration_graph.json

```json
{
  "nodes": [
    {"id": "user", "type": "user"},
    {"id": "note_1", "type": "note"},
    {"id": "paper_123", "type": "paper"},
    {"id": "author_johndoe", "type": "author"},
    {"id": "student_janesmith", "type": "student"}
  ],
  "edges": [
    {"source": "note_1", "target": "paper_123", "type": "similar_to", "weight": 0.82},
    {"source": "user", "target": "student_janesmith", "type": "potential_collaboration"}
  ]
}
```

## Common Workflows

### Find Collaborators for a Specific Research Area

```bash
# 1. Create a focused note
echo "Interested in XYZ research area..." > my_note.txt

# 2. Vectorize it
python -c "
from notes_vectorizer import NotesVectorizer
v = NotesVectorizer()
v.add_google_doc('note1', 'XYZ Research', open('my_note.txt').read(), '')
"

# 3. Run discovery with high threshold
python run_discovery_pipeline.py --skip-docs --top-authors 20 --min-alignment 0.7
```

### Update Notes and Re-run

```bash
# Notes are stored persistently in chroma_db_notes/
# Just add new notes and re-run

python -c "
from notes_vectorizer import NotesVectorizer
v = NotesVectorizer()
v.add_google_doc('note2', 'New Ideas', 'New research directions...', '')
"

python run_discovery_pipeline.py --skip-docs
```

### Export High-Alignment Students for Outreach

```python
import json
import pandas as pd

# Load verified students
with open('citation_data/verified_students.json') as f:
    data = json.load(f)

# Filter high-alignment
high_students = [
    s for s in data['verified_students']
    if s['alignment_score'] >= 0.7
]

# Create outreach list
outreach = pd.DataFrame([
    {
        'Name': s['student_name'],
        'Alignment': f"{s['alignment_score']:.2f}",
        'H-Index': s['h_index'],
        'Advisor': s.get('advisor_name', 'Unknown'),
        'URL': f"https://semanticscholar.org/author/{s['s2_author_id']}"
    }
    for s in high_students
])

outreach.to_csv('high_alignment_students.csv', index=False)
print(f"Exported {len(outreach)} students to CSV")
```

## Tuning Parameters

### For Broader Discovery

```bash
python run_discovery_pipeline.py \
  --test-data \
  --top-authors 50 \
  --min-alignment 0.3  # Lower threshold
```

### For Focused/High-Quality Results

```bash
python run_discovery_pipeline.py \
  --test-data \
  --top-authors 15 \
  --min-alignment 0.7  # Higher threshold
```

### For Fast Testing

```bash
python run_discovery_pipeline.py \
  --test-data \
  --top-authors 5 \
  --min-alignment 0.5
```

## Visualizing the Graph

### Option 1: JSON Viewer

Open `collaboration_graph.json` in any JSON viewer or browser

### Option 2: Python NetworkX

```python
import json
import networkx as nx
import matplotlib.pyplot as plt

# Load graph
with open('collaboration_graph.json') as f:
    data = json.load(f)

# Create NetworkX graph
G = nx.DiGraph()

for node in data['nodes']:
    G.add_node(node['id'], **node)

for edge in data['edges']:
    G.add_edge(edge['source'], edge['target'], **edge)

# Plot
pos = nx.spring_layout(G)
nx.draw(G, pos, with_labels=True, node_color='lightblue')
plt.savefig('collaboration_network.png')
```

### Option 3: Interactive Plotly

```python
import json
import plotly.graph_objects as go
import networkx as nx

# Load and create graph (same as above)
with open('collaboration_graph.json') as f:
    data = json.load(f)

G = nx.DiGraph()
for node in data['nodes']:
    G.add_node(node['id'], **node)
for edge in data['edges']:
    G.add_edge(edge['source'], edge['target'])

# Create interactive plot
pos = nx.spring_layout(G)
edge_trace = go.Scatter(...)  # Define edges
node_trace = go.Scatter(...)  # Define nodes

fig = go.Figure(data=[edge_trace, node_trace])
fig.write_html('collaboration_network.html')
```

## Troubleshooting

**"No authors found"**
→ Lower `--min-alignment` threshold

**"Rate limit error"**
→ Wait 5 minutes (Semantic Scholar API limit)

**"ChromaDB not found"**
→ Run `python notes_vectorizer.py` first

**"Empty results"**
→ Check that notes contain research keywords

## Next Steps

1. **Add more notes** to improve alignment
2. **Lower thresholds** for broader discovery
3. **Export results** to CSV for outreach
4. **Visualize graph** with NetworkX/Plotly
5. **Iterate** based on discovered researchers

## Support

For issues or questions, check:
- `PIPELINE_README.md` - Full documentation
- `google_drive_integration_example.py` - MCP integration
- Individual script files for detailed implementation
