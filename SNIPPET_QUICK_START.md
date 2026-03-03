# PDF Snippet System - Quick Start Guide

## 5-Minute Quick Start

### 1. Extract Passages for Email

```bash
cd /Users/hudsonmitchell-pullman/research-mcp

# Extract email-ready snippets
python snippet_cli.py generate llms4re.pdf \
  --researcher "Dr. Sarah Chen" \
  --context "initial outreach" \
  --research "AI-assisted requirements engineering" \
  --top-k 2
```

**Output**: Ready-to-paste email snippets with proper formatting

### 2. Create Annotated PDF for Reading

```bash
# Highlight key passages in PDF
python snippet_cli.py annotate clarifyGPT.pdf \
  "requirements clarification NLP" \
  --top-k 8
```

**Output**: Color-coded PDF in `annotated_pdfs/` directory

### 3. Search Papers by Topic

```bash
# Find relevant passages
python snippet_cli.py extract endUserSoftwareEngineering.pdf \
  "end user programming tools" \
  --top-k 5 \
  --format text
```

**Output**: List of relevant passages with page numbers

## Common Commands

### Generate Email Snippets
```bash
python snippet_cli.py generate PAPER_NAME.pdf \
  --researcher "Dr. Name" \
  --context "EMAIL_CONTEXT" \
  --research "YOUR_RESEARCH_TOPIC" \
  --top-k 3
```

**Contexts**:
- "initial outreach"
- "collaboration proposal"
- "paper discussion"
- "conference follow-up"

### Extract Passages
```bash
python snippet_cli.py extract PAPER_NAME.pdf "SEARCH_QUERY" \
  --format email     # Email-formatted
  --format text      # Plain text
  --format json      # JSON output
  --show-context     # Include surrounding text
  --save            # Save to library
```

### Create Annotated PDF
```bash
python snippet_cli.py annotate PAPER_NAME.pdf "QUERY" \
  --top-k 10 \
  --output ~/Desktop/annotated.pdf
```

### Query Library
```bash
python snippet_cli.py library list                    # All papers
python snippet_cli.py library get --paper PAPER_NAME  # Specific paper
python snippet_cli.py library stats                   # Statistics
```

## Python Quick Examples

### Example 1: Simple Extraction
```python
from pdf_annotator import PDFAnnotator

annotator = PDFAnnotator()
snippets = annotator.extract_key_passages(
    pdf_path="/path/to/paper.pdf",
    query="your search query",
    top_k=5
)

for s in snippets:
    print(f"{s.type} (p.{s.page}): {s.text[:100]}...")
```

### Example 2: Email Generation
```python
result = annotator.generate_email_snippets(
    pdf_path="/path/to/paper.pdf",
    researcher_name="Dr. Smith",
    email_context="initial outreach",
    user_research_topic="your research area",
    top_k=3
)

for snippet in result["snippets"]:
    print(snippet["email_formatted"])
    print()
```

### Example 3: Annotated PDF
```python
snippets = annotator.extract_key_passages(
    pdf_path="/path/to/paper.pdf",
    query="methodology findings",
    top_k=8
)

output = annotator.highlight_passage_in_pdf(
    pdf_path="/path/to/paper.pdf",
    snippets=snippets
)
print(f"Created: {output}")
```

## REST API Quick Start

### Start Server
```bash
python snippet_api.py
# Server runs on http://localhost:8000
# Docs at http://localhost:8000/docs
```

### Generate Snippets (curl)
```bash
curl -X POST http://localhost:8000/api/snippets/generate \
  -H "Content-Type: application/json" \
  -d '{
    "paper_id": "llms4re",
    "researcher_name": "Dr. Smith",
    "email_context": "collaboration",
    "user_research_topic": "LLM in RE",
    "top_k": 3
  }'
```

### List Papers
```bash
curl http://localhost:8000/api/papers/list
```

## Email Template

After generating snippets, use this template:

```
Subject: Research Collaboration - [Topic]

Dear [Researcher Name],

I recently read your paper "[Paper Title]" and found it highly relevant
to my research on [your topic].

[PASTE SNIPPET 1]

[PASTE SNIPPET 2]

I would be very interested in discussing potential collaboration
opportunities or getting your insights on [specific topic].

Would you be available for a brief call in the coming weeks?

Best regards,
[Your Name]
[Your Institution]
[Your Email]
```

## Workflow Examples

### Workflow 1: Initial Outreach
1. Find researcher's paper you want to discuss
2. Generate 2-3 email snippets:
   ```bash
   python snippet_cli.py generate paper.pdf \
     --researcher "Dr. Name" \
     --context "initial outreach" \
     --research "your research" \
     --top-k 2
   ```
3. Copy snippets into email template
4. Customize connection to your research
5. Send!

### Workflow 2: Paper Reading
1. Download paper
2. Create annotated version:
   ```bash
   python snippet_cli.py annotate paper.pdf \
     "key findings methodology" --top-k 10
   ```
3. Open annotated PDF
4. Color-coded highlights guide your reading

### Workflow 3: Literature Review
1. Batch process papers:
   ```bash
   for f in papers/*.pdf; do
     python snippet_cli.py extract "$f" "your topic" \
       --top-k 5 --save
   done
   ```
2. Query library:
   ```bash
   python snippet_cli.py library list
   ```
3. Retrieve snippets as needed

## Tips for Best Results

### Query Writing
✅ **Good**: "requirements elicitation with large language models"
❌ **Bad**: "requirements"

✅ **Good**: "end user programming methodology"
❌ **Bad**: "programming"

### Number of Snippets
- **Email**: 2-3 snippets (don't overwhelm)
- **Reading**: 8-12 highlights
- **Review**: 5 snippets per paper

### Passage Types
Focus your query on what you need:
- **Key findings**: "results findings demonstrated"
- **Methods**: "methodology approach algorithm"
- **Gaps**: "limitation gap unexplored future"
- **Related**: "prior work previous research"

## Troubleshooting

**"Paper not found"**
- Use full path or place in `/Users/hudsonmitchell-pullman/Desktop/Research/Papers/`

**"Low relevance scores"**
- Make query more specific
- Try different keywords
- Check if paper actually covers topic

**"No snippets generated"**
- Paper might not be indexed yet (first run takes longer)
- Check query spelling
- Verify PDF is readable (not scanned image)

## Next Steps

1. **Run tests**: `python test_snippet_system.py`
2. **Try examples**: `python snippet_examples.py`
3. **Read full docs**: See `SNIPPET_SYSTEM_README.md`
4. **Start API**: `python snippet_api.py`

## File Locations

```
Papers:     /Users/hudsonmitchell-pullman/Desktop/Research/Papers/
Annotated:  /Users/hudsonmitchell-pullman/research-mcp/annotated_pdfs/
Library:    /Users/hudsonmitchell-pullman/research-mcp/snippet_library.json
ChromaDB:   /Users/hudsonmitchell-pullman/research-mcp/chroma_db/
```

## One-Line Examples

```bash
# Quick email snippets
python snippet_cli.py generate llms4re.pdf --researcher "Dr. X" --context "collaboration" --research "AI RE" --top-k 2

# Annotate for reading
python snippet_cli.py annotate paper.pdf "findings" --top-k 10

# Search papers
python snippet_cli.py extract paper.pdf "requirements engineering" --format email

# Check library
python snippet_cli.py library stats
```

---

**Ready to start?** Try this:
```bash
python snippet_cli.py generate llms4re.pdf \
  --researcher "Test User" \
  --context "initial outreach" \
  --research "requirements engineering with AI" \
  --top-k 2
```
