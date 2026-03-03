# Annotation System Integration Guide

## Quick Start

### 1. Test the System

```bash
# Basic validation
python -c "from enhanced_pdf_annotator import EnhancedPDFAnnotator; print('✓ System ready')"

# Run full test suite
python test_enhanced_annotation.py
```

### 2. Annotate a Single Paper

```python
from enhanced_pdf_annotator import EnhancedPDFAnnotator

annotator = EnhancedPDFAnnotator()

result = annotator.annotate_paper(
    pdf_path="/path/to/paper.pdf",
    research_interests="requirements engineering education AI",
    researcher_name="Dr. Jane Smith"
)

print(f"High relevance passages: {result.high_relevance_count}")
print(f"Annotated PDF: {result.annotated_pdf_path}")
```

### 3. Batch Process Top Researchers

```bash
python batch_annotate_researchers.py
```

### 4. Start API Server

```bash
python fastapi_bridge.py
```

Then visit: http://localhost:8000/docs

## API Usage Examples

### Annotate a Paper (POST)

```bash
curl -X POST http://localhost:8000/api/annotations/annotate \
  -H "Content-Type: application/json" \
  -d '{
    "pdf_path": "/path/to/paper.pdf",
    "research_interests": "AI education",
    "researcher_name": "Dr. Smith",
    "top_k_passages": 10
  }'
```

### Get Annotation Summary (GET)

```bash
curl http://localhost:8000/api/annotations/summary
```

### Download Annotated PDF (GET)

```bash
curl http://localhost:8000/api/annotations/paper_id/pdf \
  --output annotated.pdf
```

## Dashboard Integration

### 1. Install React Component

Copy `AnnotatedPDFViewer.tsx` to your dashboard's components directory:

```bash
cp AnnotatedPDFViewer.tsx /path/to/dashboard/src/components/
```

### 2. Add Route

In your React app:

```tsx
import AnnotatedPDFViewer from './components/AnnotatedPDFViewer';

// Add to your router
<Route path="/annotations" element={<AnnotatedPDFViewer />} />
```

### 3. Configure API Endpoint

Update the API_BASE in the component if needed:

```tsx
const API_BASE = process.env.REACT_APP_API_URL || 'http://localhost:8000/api';
```

## Integration with Existing Pipeline

### 1. With Semantic Ranking

```python
from semantic_researcher_ranking_v2 import SemanticResearcherRanker
from enhanced_pdf_annotator import EnhancedPDFAnnotator

# Get top researchers
ranker = SemanticResearcherRanker()
top_researchers = ranker.rank_researchers()

# Annotate their papers
annotator = EnhancedPDFAnnotator()

for researcher in top_researchers[:10]:
    papers = find_papers_for_researcher(researcher['name'])

    for paper in papers:
        result = annotator.annotate_paper(
            paper,
            research_interests=ranker.research_interests,
            researcher_name=researcher['name']
        )
```

### 2. With Email System

```python
from enhanced_pdf_annotator import EnhancedPDFAnnotator
from gmail_service import GmailService

annotator = EnhancedPDFAnnotator()
gmail = GmailService()

# Annotate paper
result = annotator.annotate_paper(pdf_path, research_interests)

# Use snippets in email
for snippet in result.best_snippets_for_email:
    print(snippet.email_formatted)

    # Can be directly inserted into email template
    email_body = f"""
    Dear Professor {researcher_name},

    I was particularly interested in your work:

    {snippet.email_formatted}

    Best regards,
    """
```

### 3. With Citation Mining

```python
from citation_miner import CitationMiner
from enhanced_pdf_annotator import EnhancedPDFAnnotator

miner = CitationMiner()
annotator = EnhancedPDFAnnotator()

# Get highly cited papers
top_papers = miner.get_top_papers(limit=50)

# Annotate each
for paper in top_papers:
    if paper['pdf_path']:
        result = annotator.annotate_paper(
            paper['pdf_path'],
            research_interests,
            researcher_name=paper['first_author']
        )
```

## Workflow Examples

### Workflow 1: Discover → Annotate → Email

```python
# 1. Discover researchers
from semantic_researcher_ranking_v2 import SemanticResearcherRanker
ranker = SemanticResearcherRanker()
researchers = ranker.rank_researchers()

# 2. Annotate papers
from enhanced_pdf_annotator import EnhancedPDFAnnotator
annotator = EnhancedPDFAnnotator()

papers = [...]  # Get papers for top researchers
results = annotator.batch_annotate_papers(papers, ranker.research_interests)

# 3. Generate emails with snippets
from gmail_service import GmailService
gmail = GmailService()

for result in results:
    if result.high_relevance_count >= 3:
        # This researcher is highly relevant
        snippets = result.best_snippets_for_email

        email = gmail.compose_email(
            template_name='collaboration',
            researcher_context={
                'name': result.researcher_name,
                'paper_title': result.paper_title,
                'snippets': [s.email_formatted for s in snippets]
            },
            sender_info={...}
        )
```

### Workflow 2: Paper Discovery → Batch Annotation → Dashboard

```python
# 1. Discover papers
import glob
papers = glob.glob('/path/to/papers/*.pdf')

# 2. Batch annotate
from enhanced_pdf_annotator import EnhancedPDFAnnotator
annotator = EnhancedPDFAnnotator()

results = annotator.batch_annotate_papers(
    papers,
    research_interests="AI in education"
)

# 3. Results automatically saved to database
# View in dashboard at: http://localhost:5173/annotations

# 4. Download top annotated papers
for result in sorted(results, key=lambda r: r.high_relevance_count, reverse=True)[:5]:
    print(f"Download: {result.annotated_pdf_path}")
```

### Workflow 3: Selective Deep Annotation

```python
from enhanced_pdf_annotator import EnhancedPDFAnnotator

annotator = EnhancedPDFAnnotator()

# First pass: Quick annotation
quick_results = annotator.batch_annotate_papers(
    all_papers,
    research_interests,
    top_k_passages=5  # Fast, fewer passages
)

# Find high-relevance papers
high_rel_papers = [
    r.paper_path for r in quick_results
    if r.high_relevance_count >= 3
]

# Second pass: Deep annotation
deep_results = annotator.batch_annotate_papers(
    high_rel_papers,
    research_interests,
    top_k_passages=20  # Thorough, more passages
)
```

## Database Schema

### annotation_database.json

```json
{
  "annotations": {
    "paper_id": {
      "paper_title": "...",
      "researcher_name": "...",
      "total_passages": 15,
      "high_relevance_count": 5,
      "medium_relevance_count": 7,
      "low_relevance_count": 3,
      "research_questions_count": 3,
      "methodologies_count": 2,
      "findings_count": 5,
      "annotated_pdf_path": "...",
      "annotation_timestamp": "2026-02-18T...",
      "best_snippets_count": 3
    }
  },
  "batch_results": [
    {
      "timestamp": "...",
      "research_interests": "...",
      "total_papers": 10,
      "successful": 9,
      "results": ["paper_id1", "paper_id2", ...]
    }
  ],
  "last_updated": "..."
}
```

## Customization

### Custom Color Schemes

```python
annotator.color_map = {
    'high': (0.2, 0.8, 0.2),      # Green
    'medium': (1.0, 0.8, 0.0),    # Yellow
    'low': (0.7, 0.7, 0.7),       # Gray
    'question': (1.0, 0.5, 0.0),  # Orange
    'methodology': (0.0, 0.5, 1.0),  # Blue
    'finding': (0.5, 1.0, 0.0)    # Light green
}
```

### Custom Relevance Thresholds

```python
annotator.high_relevance_threshold = 0.8  # Default: 0.7
annotator.medium_relevance_threshold = 0.6  # Default: 0.5
```

### Custom Research Element Patterns

Modify in `enhanced_pdf_annotator.py`:

```python
# Add custom research question patterns
question_indicators = [
    r'research question',
    r'we hypothesize',  # Add custom pattern
    r'we propose to investigate',  # Add custom pattern
    ...
]
```

## Troubleshooting

### ChromaDB Errors

If you get ChromaDB schema errors:

```bash
rm -rf /path/to/chroma_db
mkdir -p /path/to/chroma_db
python -c "from enhanced_pdf_annotator import EnhancedPDFAnnotator; a = EnhancedPDFAnnotator()"
```

### No Text Extracted

Check if PDF is text-based:

```python
import fitz
doc = fitz.open('paper.pdf')
text = doc[0].get_text()
print(f"First page has {len(text)} characters")
```

If empty, the PDF might be image-based. Use OCR preprocessing.

### Low Relevance Scores

Try:
1. More specific research interests
2. Ensure paper is actually relevant
3. Check embedding model is loaded:

```python
print(annotator.embedding_model)
```

### API Not Starting

Check dependencies:

```bash
pip install fastapi uvicorn python-multipart
```

Start with debug mode:

```bash
uvicorn fastapi_bridge:app --reload --log-level debug
```

## Performance Optimization

### Batch Processing

For large batches (100+ papers):

```python
# Process in chunks
chunk_size = 10
for i in range(0, len(papers), chunk_size):
    chunk = papers[i:i+chunk_size]
    results = annotator.batch_annotate_papers(chunk, research_interests)
    # Save results incrementally
```

### Caching

Annotations are cached in the database. To avoid re-processing:

```python
# Check if already annotated
paper_id = Path(pdf_path).stem
existing = annotator.get_annotation_by_paper_id(paper_id)

if not existing:
    # Only annotate if not already done
    result = annotator.annotate_paper(pdf_path, research_interests)
```

### Parallel Processing

For CPU-bound tasks:

```python
from multiprocessing import Pool

def annotate_one(paper_path):
    annotator = EnhancedPDFAnnotator()
    return annotator.annotate_paper(paper_path, research_interests)

with Pool(4) as p:
    results = p.map(annotate_one, paper_paths)
```

## Export Options

### Export to JSON

```python
import json

result = annotator.annotate_paper(pdf_path, research_interests)

# Convert to dict
result_dict = {
    'paper_id': result.paper_id,
    'paper_title': result.paper_title,
    'high_relevance_count': result.high_relevance_count,
    'questions': [q.text for q in result.research_questions],
    'findings': [f.text for f in result.findings],
    'snippets': [s.email_formatted for s in result.best_snippets_for_email]
}

with open('annotation_result.json', 'w') as f:
    json.dump(result_dict, f, indent=2)
```

### Export to CSV

```python
import csv

results = annotator.batch_annotate_papers(papers, research_interests)

with open('annotations.csv', 'w', newline='') as f:
    writer = csv.writer(f)
    writer.writerow(['Paper Title', 'Researcher', 'High Rel', 'Medium Rel', 'Questions', 'Findings'])

    for r in results:
        writer.writerow([
            r.paper_title,
            r.researcher_name,
            r.high_relevance_count,
            r.medium_relevance_count,
            len(r.research_questions),
            len(r.findings)
        ])
```

### Export Snippets to Markdown

```python
result = annotator.annotate_paper(pdf_path, research_interests)

with open('snippets.md', 'w') as f:
    f.write(f"# Snippets from {result.paper_title}\n\n")

    for i, snippet in enumerate(result.best_snippets_for_email):
        f.write(f"## Snippet {i+1}\n\n")
        f.write(f"**Relevance:** {snippet.relevance_category} ({snippet.relevance_score:.2f})\n\n")
        f.write(f"{snippet.email_formatted}\n\n")
        f.write("---\n\n")
```

## Next Steps

1. Run test suite: `python test_enhanced_annotation.py`
2. Annotate sample papers: `python batch_annotate_researchers.py`
3. Start API server: `python fastapi_bridge.py`
4. View in dashboard: http://localhost:5173/annotations
5. Integrate with email system for outreach

## Support Files

- **Main System**: `enhanced_pdf_annotator.py`
- **Batch Script**: `batch_annotate_researchers.py`
- **Test Suite**: `test_enhanced_annotation.py`
- **API**: `fastapi_bridge.py` (endpoints added)
- **UI Component**: `AnnotatedPDFViewer.tsx`
- **Documentation**: `ANNOTATION_SYSTEM_README.md`
- **Integration Guide**: This file
