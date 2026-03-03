# PDF Highlighting and Annotation System for Email Snippets

A comprehensive system for extracting highlighted snippets from research papers and formatting them for email outreach to researchers.

## Overview

This system enables you to:
1. Extract key passages from research papers using semantic search
2. Classify passages by type (key findings, methodology, research gaps, etc.)
3. Format snippets for inclusion in professional emails
4. Create annotated PDFs with color-coded highlights
5. Build a library of reusable snippets

## System Components

### Core Files

- **`pdf_annotator.py`**: Main annotation and extraction engine
  - Extract key passages using ChromaDB semantic search
  - Classify passage types automatically
  - Format snippets for email inclusion
  - Create annotated PDFs with highlights
  - Manage snippet library

- **`snippet_api.py`**: REST API server
  - POST /api/snippets/generate - Generate email snippets
  - POST /api/snippets/extract - Extract passages
  - POST /api/snippets/annotate - Create annotated PDFs
  - GET /api/papers/list - List available papers

- **`snippet_cli.py`**: Command-line interface
  - Easy access to all functionality via terminal
  - Multiple output formats (text, email, JSON)

- **`test_snippet_system.py`**: Comprehensive test suite
- **`snippet_examples.py`**: Usage examples for different scenarios

### Data Files

- **`snippet_library.json`**: Cached snippets for quick retrieval
- **`annotated_pdfs/`**: Directory for annotated PDF outputs

## Installation

The system integrates with your existing research-mcp environment:

```bash
# Already installed dependencies (from requirements.txt):
# - pymupdf (PyMuPDF)
# - chromadb
# - sentence-transformers
# - fastapi
# - uvicorn
```

## Usage

### 1. Command-Line Interface

#### Extract passages for reading:
```bash
python snippet_cli.py extract llms4re.pdf "requirements engineering LLM" --top-k 5
```

#### Generate email snippets:
```bash
python snippet_cli.py generate llms4re.pdf \
  --researcher "Dr. Jane Smith" \
  --context "initial outreach collaboration" \
  --research "AI-assisted requirements engineering education" \
  --top-k 3
```

#### Create annotated PDF:
```bash
python snippet_cli.py annotate llms4re.pdf "methodology findings" \
  --top-k 8 \
  --output ~/Desktop/annotated.pdf
```

#### Query snippet library:
```bash
# List all indexed papers
python snippet_cli.py library list

# Get snippets for a specific paper
python snippet_cli.py library get --paper llms4re

# Show statistics
python snippet_cli.py library stats
```

### 2. Python API

```python
from pdf_annotator import PDFAnnotator

# Initialize
annotator = PDFAnnotator()

# Extract key passages
snippets = annotator.extract_key_passages(
    pdf_path="/path/to/paper.pdf",
    query="requirements engineering methodology",
    top_k=5,
    context_sentences=2
)

# Display snippets
for snippet in snippets:
    print(f"Page {snippet.page} - {snippet.type}")
    print(snippet.email_formatted)
    print()

# Generate email snippets
result = annotator.generate_email_snippets(
    pdf_path="/path/to/paper.pdf",
    researcher_name="Dr. Alex Johnson",
    email_context="initial outreach",
    user_research_topic="AI in requirements elicitation",
    top_k=3
)

# Create annotated PDF
annotated_path = annotator.highlight_passage_in_pdf(
    pdf_path="/path/to/paper.pdf",
    snippets=snippets
)
```

### 3. REST API

Start the server:
```bash
python snippet_api.py
```

Access the API:
- Swagger UI: http://localhost:8000/docs
- API endpoint: http://localhost:8000/api/snippets/generate

Example request:
```bash
curl -X POST http://localhost:8000/api/snippets/generate \
  -H "Content-Type: application/json" \
  -d '{
    "paper_id": "llms4re",
    "researcher_name": "Dr. Smith",
    "email_context": "collaboration proposal",
    "user_research_topic": "LLM-assisted RE",
    "top_k": 3
  }'
```

## Passage Types

The system automatically classifies passages into:

1. **Key Finding** - Research results and discoveries
2. **Methodology** - Research methods and approaches
3. **Research Gap** - Identified limitations or unexplored areas
4. **Future Work** - Suggested next steps
5. **Related Work** - References to prior research
6. **Conclusion** - Summary and conclusions
7. **Introduction** - Background and motivation

## Annotated PDF Color Coding

- Yellow: Key Findings
- Cyan: Methodology
- Orange: Research Gaps
- Light Green: Future Work
- Light Blue: Related Work
- Light Red: Conclusions
- Light Gray: Introduction

## Email Snippet Formats

The system generates professionally formatted snippets:

```
In their work on [Paper Title], [Authors] found that:

    "[Extracted passage from paper]"
    (Source: [Paper Title], p. [Page])

This relates to my research on [Your Research] because...
```

## Use Cases

### 1. Initial Outreach Email

Extract relevant findings to introduce yourself:

```python
result = annotator.generate_email_snippets(
    pdf_path="paper.pdf",
    researcher_name="Dr. Smith",
    email_context="initial outreach - interested in collaboration",
    user_research_topic="AI-assisted requirements engineering",
    top_k=2
)
```

### 2. Collaboration Proposal

Find research gaps that align with your work:

```python
snippets = annotator.extract_key_passages(
    pdf_path="paper.pdf",
    query="research gap limitation future work",
    top_k=4
)

# Filter for gaps and future work
gaps = [s for s in snippets if "gap" in s.type or "future" in s.type]
```

### 3. Paper Discussion

Extract passages about specific methodology:

```python
snippets = annotator.extract_key_passages(
    pdf_path="paper.pdf",
    query="methodology experimental design",
    top_k=3,
    context_sentences=2  # Extra context for detailed questions
)
```

### 4. Literature Review

Batch process multiple papers:

```python
for paper_path in paper_list:
    snippets = annotator.extract_key_passages(
        pdf_path=paper_path,
        query="requirements engineering software development",
        top_k=3
    )
    annotator.save_snippets_to_library(paper_path, snippets, query)
```

### 5. Focused Reading

Create annotated PDF for studying:

```python
snippets = annotator.extract_key_passages(
    pdf_path="paper.pdf",
    query="methodology findings future work",
    top_k=10
)

annotated_path = annotator.highlight_passage_in_pdf(
    pdf_path="paper.pdf",
    snippets=snippets
)
```

## Test Results

All tests passed successfully:

- ✓ Passage Extraction (3/3 papers)
- ✓ Passage Classification (4/4 types)
- ✓ Email Formatting (3/3 contexts)
- ✓ Library Storage and Retrieval
- ✓ Email Generation Workflow
- ✓ Annotated PDF Creation

**Success Rate: 100%**

See `test_results.json` for detailed results.

## Examples

Run the examples script to see all use cases:

```bash
python snippet_examples.py
```

This demonstrates:
- Example 1: Initial Outreach Email
- Example 2: Paper Discussion - Specific Questions
- Example 3: Literature Review - Key Findings
- Example 4: Collaboration Proposal - Research Gaps
- Example 5: Annotated PDF for Reading
- Example 6: Batch Processing for Snippet Library
- Example 7: Context-Aware Snippet Generation

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    User Interface                        │
│  (CLI / Python API / REST API)                          │
└─────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────┐
│                   PDF Annotator                          │
│  - extract_key_passages()                               │
│  - classify_passage_type()                              │
│  - format_snippet_for_email()                           │
│  - highlight_passage_in_pdf()                           │
│  - generate_email_snippets()                            │
└─────────────────────────────────────────────────────────┘
           │                    │                  │
           ▼                    ▼                  ▼
┌──────────────────┐  ┌──────────────┐  ┌──────────────┐
│  PDF Processor   │  │ Vector Store │  │   PyMuPDF    │
│  (Text Extract)  │  │  (ChromaDB)  │  │ (Annotation) │
└──────────────────┘  └──────────────┘  └──────────────┘
                             │
                             ▼
                    ┌──────────────────┐
                    │ Sentence Trans.  │
                    │  (Embeddings)    │
                    └──────────────────┘
```

## Snippet Library Format

```json
{
  "paper_id": {
    "pdf_path": "/path/to/paper.pdf",
    "queries": {
      "query_text": {
        "snippets": [
          {
            "text": "Passage text...",
            "page": 5,
            "type": "key_finding",
            "relevance_score": 0.89,
            "email_formatted": "Formatted snippet...",
            "context_before": "Prior context...",
            "context_after": "Following context..."
          }
        ],
        "extracted_at": "timestamp"
      }
    }
  }
}
```

## Performance

- **Indexing Speed**: ~5-10 seconds per paper (one-time)
- **Extraction Speed**: ~1-2 seconds for 5 snippets
- **Annotated PDF**: ~2-3 seconds to generate
- **Library Cache**: Instant retrieval of cached snippets

## Tips and Best Practices

### 1. Writing Effective Queries

- **Specific**: "requirements elicitation methodology" > "requirements"
- **Multi-aspect**: "LLM requirements engineering education"
- **Context-aware**: Include email context in query for better relevance

### 2. Choosing Top-K

- **Email snippets**: 2-3 (avoid overwhelming recipient)
- **Literature review**: 5-8 (comprehensive coverage)
- **Annotated PDF**: 8-12 (focused reading)

### 3. Using Context Sentences

- **Default (2)**: Good for most use cases
- **More (3-4)**: When you need deeper understanding
- **Less (1)**: For quick scanning

### 4. Building Your Library

Process papers in batches:
```bash
for paper in papers/*.pdf; do
  python snippet_cli.py extract "$paper" "your query" --save
done
```

### 5. Email Integration

1. Extract snippets
2. Review and select 2-3 most relevant
3. Customize connection to your research
4. Add personal introduction and closing

## Troubleshooting

### Paper not found
```bash
# Use full path or just filename if in default directory
python snippet_cli.py extract /full/path/to/paper.pdf "query"
# or
python snippet_cli.py extract paper.pdf "query"
```

### Low relevance scores
- Refine your query to be more specific
- Try different phrasings
- Ensure paper is relevant to query

### Highlights not appearing
- Text might be in images (OCR needed)
- Very long passages might not match exactly
- Check page numbers in snippet metadata

### Memory issues
- Process papers one at a time
- Reduce top_k value
- Clear ChromaDB cache if needed

## Future Enhancements

Potential additions:
- [ ] Multi-paper snippet comparison
- [ ] Citation extraction and linking
- [ ] Email template library
- [ ] Snippet quality scoring
- [ ] Export to various formats (Markdown, LaTeX)
- [ ] Integration with email clients
- [ ] OCR support for scanned papers

## Files Reference

### Created Files
```
/Users/hudsonmitchell-pullman/research-mcp/
├── pdf_annotator.py           # Core annotation engine
├── snippet_api.py             # REST API server
├── snippet_cli.py             # Command-line interface
├── test_snippet_system.py     # Test suite
├── snippet_examples.py        # Usage examples
├── snippet_library.json       # Cached snippets
├── test_results.json          # Test output
├── annotated_pdfs/           # Annotated PDF outputs
│   └── llms4re_annotated.pdf
└── SNIPPET_SYSTEM_README.md  # This file
```

### Integration Points
- Uses existing `pdf_processor.py` for text extraction
- Uses existing `vector_store.py` for semantic search
- Uses existing `config.json` for configuration
- Uses existing ChromaDB instance

## Support

For issues or questions:
1. Check test results: `cat test_results.json`
2. Run examples: `python snippet_examples.py`
3. Review API docs: http://localhost:8000/docs (when server running)

## License

Part of the research-mcp project.
