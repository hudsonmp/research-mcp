# PDF Annotation System - Quick Reference

## 🚀 Quick Start (3 Commands)

```bash
# 1. Test the system
python -c "from enhanced_pdf_annotator import EnhancedPDFAnnotator; print('✓ Ready')"

# 2. Annotate papers from top researchers
python batch_annotate_researchers.py

# 3. Start API server
python fastapi_bridge.py
```

## 📝 Common Tasks

### Annotate a Single Paper

```python
from enhanced_pdf_annotator import EnhancedPDFAnnotator

annotator = EnhancedPDFAnnotator()
result = annotator.annotate_paper(
    "/path/to/paper.pdf",
    "AI in requirements engineering education"
)
print(f"Annotated: {result.annotated_pdf_path}")
```

### Batch Annotate Multiple Papers

```python
papers = ["/path/to/paper1.pdf", "/path/to/paper2.pdf"]
results = annotator.batch_annotate_papers(papers, "your research interests")
```

### Get Annotation Summary

```python
summary = annotator.get_annotation_summary()
print(f"Total papers: {summary['total_annotated_papers']}")
```

### Retrieve Specific Annotation

```python
annotation = annotator.get_annotation_by_paper_id("paper_id")
```

## 🌐 API Quick Reference

```bash
# Annotate paper
curl -X POST localhost:8000/api/annotations/annotate \
  -H "Content-Type: application/json" \
  -d '{"pdf_path": "/path/to/paper.pdf", "research_interests": "AI education"}'

# Get summary
curl localhost:8000/api/annotations/summary

# Download annotated PDF
curl localhost:8000/api/annotations/paper_id/pdf -o annotated.pdf
```

## 🎨 Color Legend

| Color | Meaning | Score Range |
|-------|---------|-------------|
| 🟡 Gold | High Relevance | ≥ 0.7 |
| 🔵 Light Blue | Medium Relevance | 0.5 - 0.7 |
| ⚪ Gray | Low Relevance | < 0.5 |
| 🟠 Orange | Research Question | - |
| 🔷 Cyan | Methodology | - |
| 🟢 Light Green | Key Finding | - |

## 📊 Understanding Results

```python
result = annotator.annotate_paper(...)

# Counts
result.total_passages          # All passages found
result.high_relevance_count    # Gold highlights
result.medium_relevance_count  # Blue highlights
result.low_relevance_count     # Gray highlights

# Research elements
len(result.research_questions) # Questions extracted
len(result.methodologies)      # Methods extracted
len(result.findings)           # Findings extracted

# Email snippets
result.best_snippets_for_email # Top snippets for email
```

## 📁 File Locations

| File | Location |
|------|----------|
| Annotated PDFs | `/Users/hudsonmitchell-pullman/research-mcp/annotated_pdfs/` |
| Database | `/Users/hudsonmitchell-pullman/research-mcp/annotation_database.json` |
| Batch Reports | `/Users/hudsonmitchell-pullman/research-mcp/annotation_report.json` |
| ChromaDB | `/Users/hudsonmitchell-pullman/research-mcp/chroma_db/` |

## 🔧 Customization

```python
# Change relevance thresholds
annotator.high_relevance_threshold = 0.8
annotator.medium_relevance_threshold = 0.6

# Change colors (RGB 0-1)
annotator.color_map['high'] = (0.2, 0.8, 0.2)  # Green
```

## ⚡ Performance Tips

```python
# Quick scan (5 passages)
result = annotator.annotate_paper(pdf, interests, top_k_passages=5)

# Deep analysis (20 passages)
result = annotator.annotate_paper(pdf, interests, top_k_passages=20)

# Batch processing in chunks
for i in range(0, len(papers), 10):
    chunk = papers[i:i+10]
    annotator.batch_annotate_papers(chunk, interests)
```

## 🐛 Troubleshooting

| Problem | Solution |
|---------|----------|
| ChromaDB error | `rm -rf chroma_db && mkdir chroma_db` |
| No text extracted | Check if PDF is text-based (not image) |
| Low relevance scores | Make research interests more specific |
| API won't start | `pip install fastapi uvicorn` |

## 📖 Documentation

- **Full Guide**: `ANNOTATION_SYSTEM_README.md`
- **Integration**: `ANNOTATION_INTEGRATION_GUIDE.md`
- **Architecture**: `ANNOTATION_SYSTEM_ARCHITECTURE.md`
- **This Reference**: `ANNOTATION_QUICK_REFERENCE.md`

## 🧪 Testing

```bash
# Run all tests
python test_enhanced_annotation.py

# Test single paper
python -c "from enhanced_pdf_annotator import EnhancedPDFAnnotator; \
  a = EnhancedPDFAnnotator(); \
  r = a.annotate_paper('/path/to/paper.pdf', 'research interests'); \
  print(f'High relevance: {r.high_relevance_count}')"
```

## 💡 Example Workflows

### Find Most Relevant Papers

```python
papers = glob.glob('/papers/*.pdf')
results = annotator.batch_annotate_papers(papers, "AI education")
top_papers = sorted(results, key=lambda r: r.high_relevance_count, reverse=True)
print(f"Top paper: {top_papers[0].paper_title}")
```

### Extract Snippets for Email

```python
result = annotator.annotate_paper(pdf, interests)
for snippet in result.best_snippets_for_email:
    print(snippet.email_formatted)
```

### Export to CSV

```python
import csv
with open('results.csv', 'w') as f:
    writer = csv.writer(f)
    writer.writerow(['Title', 'High Rel', 'Questions', 'Findings'])
    for r in results:
        writer.writerow([r.paper_title, r.high_relevance_count,
                        len(r.research_questions), len(r.findings)])
```

## 🔗 Integration Points

```python
# With semantic ranking
from semantic_researcher_ranking import SemanticResearcherRanker
ranker = SemanticResearcherRanker()
researchers = ranker.rank_researchers()
# Then annotate their papers

# With email system
from gmail_service import GmailService
gmail = GmailService()
# Use annotation snippets in email templates

# With dashboard
# View at: http://localhost:5173/annotations
```

## 📞 API Endpoints

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/api/annotations/annotate` | Annotate single paper |
| POST | `/api/annotations/batch` | Batch annotate |
| GET | `/api/annotations/summary` | Get statistics |
| GET | `/api/annotations/{id}` | Get annotation |
| GET | `/api/annotations/{id}/pdf` | Download PDF |
| GET | `/api/annotations/list/all` | List all |

## 🎯 Best Practices

1. **Be Specific**: Use detailed research interests for better relevance
2. **Batch Process**: Group papers for efficiency
3. **Check Results**: Review high-relevance papers first
4. **Cache Results**: Database stores annotations automatically
5. **Export PDFs**: Download annotated PDFs for offline review

## 📈 Metrics

```python
summary = annotator.get_annotation_summary()
# {
#   'total_annotated_papers': 25,
#   'total_passages_extracted': 378,
#   'total_high_relevance_passages': 42,
#   'last_updated': '2026-02-18...',
#   'batch_runs': 3
# }
```

## 🛠️ Development

```bash
# Activate venv
source venv/bin/activate

# Install dependencies
pip install pymupdf sentence-transformers chromadb numpy fastapi uvicorn

# Run tests
python test_enhanced_annotation.py

# Start server
python fastapi_bridge.py
```

## 🚨 Important Notes

- Annotations are cached in database
- ChromaDB persists embeddings
- Annotated PDFs saved separately
- Original PDFs never modified
- Processing time: ~30-60s per paper
- Batch processing: ~6min for 10 papers

## 🎓 Learning Resources

1. Read `ANNOTATION_SYSTEM_README.md` for detailed usage
2. Check `ANNOTATION_INTEGRATION_GUIDE.md` for integration
3. Review `test_enhanced_annotation.py` for examples
4. Explore `enhanced_pdf_annotator.py` for implementation

## 📦 Output Structure

```
annotated_pdfs/
├── paper1_annotated.pdf    (highlighted PDF)
├── paper2_annotated.pdf
└── ...

annotation_database.json    (metadata)
annotation_report.json      (batch summaries)
```

## ⌨️ Command Cheat Sheet

```bash
# Validate system
python -c "from enhanced_pdf_annotator import EnhancedPDFAnnotator; a = EnhancedPDFAnnotator()"

# Batch annotate
python batch_annotate_researchers.py

# Run tests
python test_enhanced_annotation.py

# Start API
python fastapi_bridge.py

# API docs
open http://localhost:8000/docs

# Dashboard
open http://localhost:5173/annotations
```
