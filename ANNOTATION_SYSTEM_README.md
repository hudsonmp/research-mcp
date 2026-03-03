# Enhanced PDF Annotation System

## Overview

The Enhanced PDF Annotation System provides advanced semantic analysis and annotation capabilities for research papers. It automatically extracts research questions, methodologies, and findings, then highlights passages based on relevance to your research interests.

## Features

### Core Capabilities

1. **Semantic Analysis**
   - Auto-extract research questions
   - Identify methodologies and approaches
   - Detect key findings and results
   - Calculate relevance scores using embeddings

2. **Color-Coded Highlighting**
   - **Gold**: High relevance passages (>0.7 similarity)
   - **Light Blue**: Medium relevance (0.5-0.7)
   - **Orange**: Research questions
   - **Cyan**: Methodology descriptions
   - **Light Green**: Key findings

3. **Email-Ready Snippets**
   - Auto-formatted citations
   - Context-aware passage selection
   - Ready for copy-paste into emails

4. **Batch Processing**
   - Annotate multiple papers at once
   - Process entire researcher collections
   - Track progress and results

5. **Vector Store Integration**
   - ChromaDB semantic search
   - Fast similarity matching
   - Persistent embeddings

## Installation

### Prerequisites

```bash
pip install pymupdf sentence-transformers chromadb numpy
```

### Configuration

The system uses `config.json`:

```json
{
  "papers_directory": "/path/to/papers",
  "chroma_persist_directory": "/path/to/chroma_db",
  "embedding_model": "all-MiniLM-L6-v2",
  "chunk_size": 800,
  "chunk_overlap": 100
}
```

## Usage

### 1. Single Paper Annotation

```python
from enhanced_pdf_annotator import EnhancedPDFAnnotator

annotator = EnhancedPDFAnnotator()

result = annotator.annotate_paper(
    pdf_path="/path/to/paper.pdf",
    research_interests="requirements engineering education with AI",
    researcher_name="Dr. Jane Smith",
    top_k_passages=10
)

print(f"High relevance passages: {result.high_relevance_count}")
print(f"Research questions found: {len(result.research_questions)}")
print(f"Annotated PDF: {result.annotated_pdf_path}")
```

### 2. Batch Annotation

```python
papers = [
    "/path/to/paper1.pdf",
    "/path/to/paper2.pdf",
    "/path/to/paper3.pdf"
]

research_interests = """
Requirements engineering, AI in education,
large language models for software engineering
"""

results = annotator.batch_annotate_papers(
    papers,
    research_interests,
    researcher_names={
        "/path/to/paper1.pdf": "Dr. Smith",
        "/path/to/paper2.pdf": "Dr. Jones"
    }
)

print(f"Annotated {len(results)} papers")
```

### 3. Using the Batch Script

```bash
python batch_annotate_researchers.py
```

This script:
- Loads top researchers from semantic ranking
- Finds their papers
- Batch annotates all papers
- Generates a summary report

### 4. Accessing Results

```python
# Get annotation summary
summary = annotator.get_annotation_summary()
print(f"Total papers annotated: {summary['total_annotated_papers']}")

# Get specific annotation
annotation = annotator.get_annotation_by_paper_id("paper_id")
print(annotation)
```

## API Endpoints

### POST `/api/annotations/annotate`

Annotate a single paper.

**Request:**
```json
{
  "pdf_path": "/path/to/paper.pdf",
  "research_interests": "your research interests",
  "researcher_name": "Dr. Name",
  "top_k_passages": 10
}
```

**Response:**
```json
{
  "status": "success",
  "paper_id": "paper_id",
  "paper_title": "Paper Title",
  "total_passages": 15,
  "high_relevance_count": 5,
  "medium_relevance_count": 7,
  "low_relevance_count": 3,
  "research_questions_count": 3,
  "methodologies_count": 2,
  "findings_count": 5,
  "annotated_pdf_path": "/path/to/annotated.pdf",
  "best_snippets": [...]
}
```

### POST `/api/annotations/batch`

Batch annotate multiple papers.

**Request:**
```json
{
  "paper_paths": ["/path/to/paper1.pdf", "/path/to/paper2.pdf"],
  "research_interests": "your research interests",
  "researcher_names": {
    "/path/to/paper1.pdf": "Dr. Smith"
  }
}
```

### GET `/api/annotations/summary`

Get overall annotation statistics.

**Response:**
```json
{
  "total_annotated_papers": 25,
  "total_passages_extracted": 378,
  "total_high_relevance_passages": 42,
  "last_updated": "2026-02-18T12:00:00",
  "batch_runs": 3
}
```

### GET `/api/annotations/{paper_id}`

Get annotation details for a specific paper.

### GET `/api/annotations/{paper_id}/pdf`

Download the annotated PDF.

### GET `/api/annotations/list/all`

List all annotated papers.

## Output Files

### 1. Annotated PDFs

Location: `/Users/hudsonmitchell-pullman/research-mcp/annotated_pdfs/`

PDFs with:
- Color-coded highlights
- Annotation popups
- Relevance scores

### 2. Annotation Database

Location: `/Users/hudsonmitchell-pullman/research-mcp/annotation_database.json`

Contains:
- All annotation metadata
- Batch processing history
- Paper-specific results

### 3. Batch Reports

Location: `/Users/hudsonmitchell-pullman/research-mcp/annotation_report.json`

Summary of batch annotation runs.

## Dashboard Integration

### React Component

Use `AnnotatedPDFViewer.tsx` to display annotations in your dashboard:

```tsx
import AnnotatedPDFViewer from './AnnotatedPDFViewer';

function Dashboard() {
  return (
    <div>
      <AnnotatedPDFViewer />
    </div>
  );
}
```

Features:
- View all annotated papers
- See relevance scores
- Download annotated PDFs
- Browse email snippets
- Filter by researcher

## Data Flow

```
1. PDF Input
   ↓
2. Text Extraction (PyMuPDF)
   ↓
3. Metadata Parsing
   ↓
4. Research Element Extraction
   - Questions
   - Methodologies
   - Findings
   ↓
5. Vector Store Indexing (ChromaDB)
   ↓
6. Semantic Search (Sentence Transformers)
   ↓
7. Relevance Scoring
   ↓
8. Color-Coded Annotation
   ↓
9. Email Snippet Generation
   ↓
10. Database Storage
```

## Testing

Run the test suite:

```bash
python test_enhanced_annotation.py
```

Tests include:
- Single paper annotation
- Batch annotation
- Annotation quality
- Database persistence

## Performance

- **Single paper**: ~30-60 seconds (depends on length)
- **Batch (10 papers)**: ~5-10 minutes
- **Vector search**: <1 second
- **PDF highlighting**: ~2-5 seconds

## Troubleshooting

### Issue: No text extracted from PDF

**Solution:** Check if PDF is image-based. Use OCR preprocessing if needed.

### Issue: Low relevance scores

**Solution:**
- Make research interests more specific
- Ensure paper is relevant to your interests
- Check embedding model is loaded

### Issue: Annotation database not found

**Solution:** Run at least one annotation to create the database.

### Issue: ChromaDB errors

**Solution:**
- Check ChromaDB directory exists
- Ensure write permissions
- Clear and reinitialize if corrupted

## Advanced Usage

### Custom Color Schemes

```python
annotator.color_map['high'] = (0.2, 0.8, 0.2)  # Green
annotator.color_map['medium'] = (1.0, 0.8, 0.0)  # Yellow
```

### Custom Relevance Thresholds

```python
annotator.high_relevance_threshold = 0.8
annotator.medium_relevance_threshold = 0.6
```

### Extract Specific Elements Only

```python
# Just research questions
questions = annotator.extract_research_questions(full_text)

# Just methodologies
methods = annotator.extract_methodologies(full_text)

# Just findings
findings = annotator.extract_key_findings(full_text)
```

## Integration with Email System

The annotation system integrates with the email template system:

```python
# Get best snippets for a paper
result = annotator.annotate_paper(pdf_path, research_interests)

for snippet in result.best_snippets_for_email:
    # snippet.email_formatted is ready to paste into email
    print(snippet.email_formatted)
```

## Future Enhancements

- [ ] Support for multi-language papers
- [ ] Custom extraction patterns
- [ ] Integration with reference managers
- [ ] Collaborative annotation
- [ ] Export to LaTeX/Word
- [ ] Advanced visualization dashboards

## File Structure

```
research-mcp/
├── enhanced_pdf_annotator.py      # Main annotation system
├── batch_annotate_researchers.py  # Batch processing script
├── test_enhanced_annotation.py    # Test suite
├── fastapi_bridge.py              # API endpoints (updated)
├── AnnotatedPDFViewer.tsx         # React component
├── annotation_database.json       # Annotation storage
├── annotation_report.json         # Batch reports
└── annotated_pdfs/                # Output directory
    └── paper_annotated.pdf
```

## Support

For issues or questions, refer to:
- Test suite: `test_enhanced_annotation.py`
- Example usage: See `__main__` section in scripts
- API docs: http://localhost:8000/docs (when server running)

## License

Part of the Research MCP system.
