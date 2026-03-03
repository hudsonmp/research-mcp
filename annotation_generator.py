"""
PDF Annotation Generator
Loads PDFs with PyMuPDF, extracts text with position data,
uses Claude to identify key passages, and saves structured annotations.
"""

import json
import os
import re
import fitz  # PyMuPDF
import anthropic
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple


PAPERS_DIR = Path("/Users/hudsonmitchell-pullman/Desktop/Research/Papers")
CACHE_DIR = Path("/Users/hudsonmitchell-pullman/research-mcp/annotation_cache")

# Category color mapping
CATEGORY_COLORS = {
    "KEY_FINDING": "#FFD700",       # Gold/yellow
    "METHODOLOGY": "#4A90D9",       # Blue
    "RELEVANCE": "#50C878",         # Green
    "RESEARCH_GAP": "#FF8C69",      # Salmon/orange
    "FUTURE_WORK": "#DA70D6",       # Orchid/purple
}

RESEARCH_INTERESTS = """
- AI/LLMs in CS education (using large language models to teach programming, debugging, code review)
- Requirement engineering pedagogy (teaching requirements elicitation, specification, validation)
- PhD student research opportunities in CS education and software engineering
- Novel methodologies in educational technology (scaffolding, worked examples, adaptive learning)
- Software testing education and approaches
- End-user programming and accessibility
- Metacognitive scaffolding in STEM education
"""


def extract_text_with_positions(pdf_path: str) -> List[Dict[str, Any]]:
    """Extract text blocks with their positions from a PDF."""
    doc = fitz.open(pdf_path)
    blocks = []

    for page_num, page in enumerate(doc):
        # Extract text blocks with positions
        text_dict = page.get_text("dict")
        for block in text_dict.get("blocks", []):
            if block.get("type") == 0:  # Text block
                full_text = ""
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        full_text += span.get("text", "")
                    full_text += " "
                full_text = full_text.strip()
                if len(full_text) > 20:  # Skip very short blocks
                    bbox = block.get("bbox", [0, 0, 0, 0])
                    blocks.append({
                        "page": page_num + 1,  # 1-indexed
                        "text": full_text,
                        "rect": {
                            "x1": bbox[0],
                            "y1": bbox[1],
                            "x2": bbox[2],
                            "y2": bbox[3]
                        },
                        "page_width": page.rect.width,
                        "page_height": page.rect.height,
                    })

    doc.close()
    return blocks


def get_full_paper_text(pdf_path: str, max_chars: int = 10000) -> str:
    """Extract full text from PDF, limited to max_chars."""
    doc = fitz.open(pdf_path)
    text = ""
    for page in doc:
        text += page.get_text("text") + "\n\n"
        if len(text) > max_chars:
            break
    doc.close()
    return text[:max_chars]


def get_paper_title(pdf_path: str) -> str:
    """Attempt to extract paper title from first page."""
    doc = fitz.open(pdf_path)
    if len(doc) == 0:
        doc.close()
        return Path(pdf_path).stem

    first_page = doc[0]
    blocks = first_page.get_text("dict").get("blocks", [])

    # Find the largest font text on first page (usually the title)
    best_text = ""
    best_size = 0

    for block in blocks:
        if block.get("type") == 0:
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    size = span.get("size", 0)
                    text = span.get("text", "").strip()
                    if size > best_size and len(text) > 10:
                        best_size = size
                        best_text = text

    doc.close()
    return best_text if best_text else Path(pdf_path).stem


def find_text_rect_in_pdf(doc: fitz.Document, search_text: str, target_page: Optional[int] = None) -> Optional[Dict]:
    """Find the bounding rectangle of text in a PDF."""
    if not search_text or len(search_text) < 10:
        return None

    # Normalize search text
    search_clean = " ".join(search_text.split())[:100]  # Use first 100 chars

    search_pages = range(len(doc))
    if target_page is not None:
        # Start from target page
        target_idx = target_page - 1
        if 0 <= target_idx < len(doc):
            search_pages = list(range(target_idx, len(doc))) + list(range(0, target_idx))

    for page_idx in search_pages:
        page = doc[page_idx]
        # Try progressively shorter search strings
        for length in [80, 60, 40, 20]:
            snippet = search_clean[:length]
            rects = page.search_for(snippet, quads=False)
            if rects:
                r = rects[0]
                return {
                    "page": page_idx + 1,
                    "rect": {
                        "x1": r.x0,
                        "y1": r.y0,
                        "x2": r.x1,
                        "y2": r.y1
                    }
                }

    return None


def call_claude_for_annotations(paper_text: str, filename: str) -> List[Dict[str, Any]]:
    """Use Claude to identify key passages in the paper."""
    client = anthropic.Anthropic(api_key=os.environ.get('ANTHROPIC_API_KEY'))

    prompt = f"""Analyze this academic paper and identify the most important passages for a researcher interested in:
{RESEARCH_INTERESTS}

For each important passage, provide:
1. The exact verbatim text excerpt (10-50 words, copy exactly from the paper so we can locate it)
2. Category: KEY_FINDING | METHODOLOGY | RELEVANCE | RESEARCH_GAP | FUTURE_WORK
3. A comment (1-3 sentences) explaining why it's relevant to the research interests above
4. Importance score 1-10
5. A snippet formatted for email outreach (cite the paper professionally)

Identify 8-15 passages. Focus on:
- KEY_FINDING: Major results, conclusions, discoveries
- METHODOLOGY: How the study was conducted, novel approaches
- RELEVANCE: Directly connects to the research interests listed
- RESEARCH_GAP: Problems identified, open questions
- FUTURE_WORK: Stated future directions

Paper filename: {filename}
Paper text:
{paper_text}

Return ONLY a valid JSON array. No markdown, no explanation. Format:
[
  {{
    "text": "exact verbatim excerpt from paper",
    "category": "KEY_FINDING",
    "comment": "Why this is relevant...",
    "importance": 9,
    "snippet_for_email": "According to the authors, '...' This suggests..."
  }}
]"""

    try:
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=4096,
            messages=[{
                "role": "user",
                "content": prompt
            }]
        )

        content = response.content[0].text.strip()

        # Extract JSON from response
        # Try to find JSON array
        json_match = re.search(r'\[[\s\S]*\]', content)
        if json_match:
            annotations = json.loads(json_match.group())
            return annotations
        else:
            print(f"  Warning: Could not find JSON array in Claude response for {filename}")
            return []

    except json.JSONDecodeError as e:
        print(f"  Warning: JSON parse error for {filename}: {e}")
        return []
    except Exception as e:
        print(f"  Error calling Claude for {filename}: {e}")
        return []


def generate_annotations(pdf_path: str) -> Dict[str, Any]:
    """Generate full annotations for a PDF file."""
    filename = Path(pdf_path).name

    print(f"\nAnnotating: {filename}")
    print(f"  Extracting text...")

    # Get paper text and title
    paper_text = get_full_paper_text(pdf_path, max_chars=8000)
    if not paper_text.strip():
        print(f"  Warning: No text extracted from {filename}")
        return {"filename": filename, "title": filename, "annotations": [], "error": "no text"}

    title = get_paper_title(pdf_path)
    print(f"  Title: {title[:60]}...")

    # Extract text blocks with positions for later coordinate lookup
    print(f"  Extracting position data...")
    blocks = extract_text_with_positions(pdf_path)

    # Call Claude
    print(f"  Calling Claude for annotation analysis...")
    raw_annotations = call_claude_for_annotations(paper_text, filename)
    print(f"  Got {len(raw_annotations)} raw annotations")

    if not raw_annotations:
        return {
            "filename": filename,
            "title": title,
            "annotations": [],
            "error": "claude_returned_empty"
        }

    # Map annotations to PDF coordinates
    print(f"  Mapping to PDF coordinates...")
    doc = fitz.open(pdf_path)
    annotations = []

    for raw in raw_annotations:
        text = raw.get("text", "").strip()
        category = raw.get("category", "RELEVANCE")
        comment = raw.get("comment", "")
        importance = raw.get("importance", 5)
        snippet_for_email = raw.get("snippet_for_email", f'"{text}"')

        if not text:
            continue

        # Ensure valid category
        if category not in CATEGORY_COLORS:
            category = "RELEVANCE"

        color = CATEGORY_COLORS[category]

        # Find position in PDF
        location = find_text_rect_in_pdf(doc, text)

        annotation = {
            "page": location["page"] if location else 1,
            "text": text,
            "category": category,
            "color": color,
            "comment": comment,
            "importance": int(importance) if isinstance(importance, (int, float)) else 5,
            "rect": location["rect"] if location else {"x1": 72, "y1": 72, "x2": 400, "y2": 90},
            "snippet_for_email": snippet_for_email
        }
        annotations.append(annotation)

    doc.close()

    # Sort by importance desc
    annotations.sort(key=lambda x: x["importance"], reverse=True)

    result = {
        "filename": filename,
        "title": title,
        "annotations": annotations,
        "total_annotations": len(annotations),
        "categories": {
            cat: len([a for a in annotations if a["category"] == cat])
            for cat in CATEGORY_COLORS.keys()
        }
    }

    print(f"  Done: {len(annotations)} annotations mapped")
    return result


def load_or_generate_annotations(filename: str) -> Dict[str, Any]:
    """Load from cache or generate fresh annotations."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    cache_file = CACHE_DIR / f"{filename}.json"
    if cache_file.exists():
        with open(cache_file, 'r', encoding='utf-8') as f:
            cached = json.load(f)
        print(f"  Loaded from cache: {filename}")
        return cached

    # Find PDF in papers directory (search recursively)
    pdf_path = None
    for path in PAPERS_DIR.rglob("*.pdf"):
        if path.name == filename:
            pdf_path = str(path)
            break

    if not pdf_path:
        return {"filename": filename, "title": filename, "annotations": [], "error": "file_not_found"}

    result = generate_annotations(pdf_path)

    # Save to cache
    with open(cache_file, 'w', encoding='utf-8') as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    return result


if __name__ == "__main__":
    # Test with one paper
    test_files = list(PAPERS_DIR.glob("*.pdf"))
    if test_files:
        result = generate_annotations(str(test_files[0]))
        print(json.dumps(result, indent=2)[:2000])
