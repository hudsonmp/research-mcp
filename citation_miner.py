#!/usr/bin/env python3
"""
Citation mining tool that extracts references from PDFs and builds a research network.
"""
import re
import json
import PyPDF2
import pymupdf
from pathlib import Path
from collections import defaultdict, Counter
from typing import List, Dict, Set, Tuple
import anthropic
import os

class CitationMiner:
    """Extract and analyze citations from research papers."""

    def __init__(self, papers_dir: str, api_key: str = None):
        self.papers_dir = Path(papers_dir)
        self.api_key = api_key or os.environ.get('ANTHROPIC_API_KEY')
        self.client = anthropic.Anthropic(api_key=self.api_key)
        self.citations_db = defaultdict(list)  # paper -> list of citations
        self.author_papers = defaultdict(list)  # author -> list of papers
        self.author_affiliations = {}  # author -> institution

    def extract_references_section(self, pdf_path: Path) -> str:
        """Extract the references/bibliography section from a PDF."""
        try:
            doc = pymupdf.open(pdf_path)
            full_text = ""
            references_started = False

            for page in doc:
                text = page.get_text()

                # Look for references section markers
                if not references_started:
                    if re.search(r'\b(References|Bibliography|Works Cited|REFERENCES)\b', text):
                        references_started = True
                        # Find where references actually start
                        match = re.search(r'\b(References|Bibliography|Works Cited|REFERENCES)\b', text)
                        text = text[match.start():]

                if references_started:
                    full_text += text + "\n"

            doc.close()
            return full_text
        except Exception as e:
            print(f"Error extracting references from {pdf_path.name}: {e}")
            return ""

    def parse_citations_with_claude(self, references_text: str, paper_name: str) -> List[Dict]:
        """Use Claude to parse citations and extract structured information."""

        if not references_text or len(references_text) < 100:
            return []

        # Truncate if too long (Claude has context limits)
        if len(references_text) > 50000:
            references_text = references_text[:50000]

        prompt = f"""Parse this references section from an academic paper and extract structured citation information.

For each citation, extract:
1. Authors (all authors if listed, or first author + "et al")
2. Year
3. Title
4. Venue (journal/conference)
5. Whether it's related to: requirement engineering, software engineering education, HCI, educational technology, or AI/LLMs in education

Return ONLY a JSON array of citations. Each citation should be:
{{
  "authors": ["Author Name", ...],
  "year": "YYYY",
  "title": "Paper Title",
  "venue": "Conference/Journal Name",
  "relevance_tags": ["requirement_engineering", "cs_education", "hci", "educational_tech", "ai_education"],
  "likely_relevant": true/false
}}

Only include citations that appear to be academic papers. Skip books, websites, and tools unless they're highly relevant to the research areas above.

References section:
{references_text}"""

        try:
            message = self.client.messages.create(
                model="claude-3-7-sonnet-20250219",
                max_tokens=16000,
                messages=[{"role": "user", "content": prompt}]
            )

            response_text = message.content[0].text

            # Extract JSON from response
            json_match = re.search(r'\[.*\]', response_text, re.DOTALL)
            if json_match:
                citations = json.loads(json_match.group())
                return citations
            else:
                print(f"No JSON found in Claude response for {paper_name}")
                return []

        except Exception as e:
            print(f"Error parsing citations with Claude for {paper_name}: {e}")
            return []

    def extract_author_affiliations_with_claude(self, pdf_path: Path) -> Dict[str, str]:
        """Extract author names and affiliations from first few pages."""
        try:
            doc = pymupdf.open(pdf_path)
            # Get first 2 pages (where authors/affiliations usually are)
            first_pages = ""
            for i in range(min(2, len(doc))):
                first_pages += doc[i].get_text() + "\n"
            doc.close()

            prompt = f"""Extract the authors and their institutional affiliations from this paper header.

Return ONLY a JSON object mapping author names to institutions:
{{
  "Author Name": "Institution Name",
  ...
}}

If an author's institution isn't listed, use "Unknown". If you can't find author information, return an empty object.

Paper header:
{first_pages[:3000]}"""

            message = self.client.messages.create(
                model="claude-3-5-haiku-20241022",  # Use Haiku for speed
                max_tokens=2000,
                messages=[{"role": "user", "content": prompt}]
            )

            response_text = message.content[0].text
            json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
            return {}

        except Exception as e:
            print(f"Error extracting affiliations from {pdf_path.name}: {e}")
            return {}

    def mine_all_papers(self, limit: int = None):
        """Mine citations from all papers in the directory."""
        pdf_files = list(self.papers_dir.glob("**/*.pdf"))
        if limit:
            pdf_files = pdf_files[:limit]

        print(f"\n{'='*60}")
        print(f"CITATION MINING: {len(pdf_files)} papers")
        print(f"{'='*60}\n")

        for i, pdf_path in enumerate(pdf_files, 1):
            print(f"[{i}/{len(pdf_files)}] Processing: {pdf_path.name}")

            # Extract author affiliations
            affiliations = self.extract_author_affiliations_with_claude(pdf_path)
            self.author_affiliations.update(affiliations)

            # Extract and parse citations
            references_text = self.extract_references_section(pdf_path)
            citations = self.parse_citations_with_claude(references_text, pdf_path.name)

            self.citations_db[pdf_path.name] = citations

            # Build author -> papers mapping
            for citation in citations:
                for author in citation.get('authors', []):
                    self.author_papers[author].append({
                        'title': citation.get('title', ''),
                        'year': citation.get('year', ''),
                        'venue': citation.get('venue', ''),
                        'tags': citation.get('relevance_tags', [])
                    })

            print(f"  ✓ Found {len(citations)} citations")

        print(f"\n{'='*60}")
        print(f"Mining complete!")
        print(f"{'='*60}\n")

    def find_prolific_authors(self, min_papers: int = 3) -> List[Tuple[str, int, List]]:
        """Find authors who appear frequently in citations."""
        author_counts = []
        for author, papers in self.author_papers.items():
            if len(papers) >= min_papers:
                tags = set()
                for paper in papers:
                    tags.update(paper['tags'])
                author_counts.append((author, len(papers), list(tags), papers))

        # Sort by paper count descending
        author_counts.sort(key=lambda x: x[1], reverse=True)
        return author_counts

    def analyze_research_network_with_claude(self, top_n: int = 50) -> Dict:
        """Use Claude to analyze the citation network and identify key researchers."""

        prolific = self.find_prolific_authors(min_papers=2)[:top_n]

        # Build summary for Claude
        authors_summary = []
        for author, count, tags, papers in prolific:
            affiliation = self.author_affiliations.get(author, "Unknown")
            authors_summary.append({
                'name': author,
                'citation_count': count,
                'affiliation': affiliation,
                'research_tags': tags,
                'sample_papers': [p['title'] for p in papers[:3]]
            })

        prompt = f"""Analyze this citation network from {len(self.citations_db)} research papers and identify the most promising researchers to contact for collaboration on requirement engineering education, CS education, and AI-assisted learning.

Citation data:
{json.dumps(authors_summary, indent=2)}

For each researcher, assess:
1. Research relevance (0-10 score)
2. Likely institution (if you can infer from affiliation or known researchers)
3. Primary research areas
4. Why they'd be valuable to contact
5. Estimated seniority (junior/mid/senior based on publication patterns)

Return a JSON array of the top 20 most relevant researchers:
[
  {{
    "name": "Author Name",
    "relevance_score": 9,
    "institution": "University Name",
    "research_areas": ["requirement engineering", "cs education"],
    "why_valuable": "Brief explanation",
    "seniority": "senior",
    "citation_count": 5
  }},
  ...
]

Focus on researchers who:
- Work on CS/SE education, HCI, or educational technology
- Have recent work (2020+) on AI in education or programming pedagogy
- Are at research universities (CMU, Stanford, MIT, UW, etc.)
- Are NOT Amy Ko, Brad Myers, or other already-identified researchers"""

        try:
            message = self.client.messages.create(
                model="claude-3-7-sonnet-20250219",
                max_tokens=8000,
                messages=[{"role": "user", "content": prompt}]
            )

            response_text = message.content[0].text
            json_match = re.search(r'\[.*\]', response_text, re.DOTALL)
            if json_match:
                researchers = json.loads(json_match.group())
                return {
                    'researchers': researchers,
                    'total_authors_analyzed': len(prolific),
                    'total_papers_mined': len(self.citations_db)
                }
            return {}

        except Exception as e:
            print(f"Error analyzing network with Claude: {e}")
            return {}

    def save_results(self, output_dir: Path):
        """Save mining results to JSON files."""
        output_dir.mkdir(exist_ok=True)

        # Save full citations database
        with open(output_dir / 'citations_db.json', 'w') as f:
            json.dump(self.citations_db, f, indent=2)

        # Save author -> papers mapping
        with open(output_dir / 'author_papers.json', 'w') as f:
            json.dump(self.author_papers, f, indent=2)

        # Save author affiliations
        with open(output_dir / 'author_affiliations.json', 'w') as f:
            json.dump(self.author_affiliations, f, indent=2)

        print(f"\n✓ Results saved to {output_dir}/")


def main():
    """Main execution."""
    import sys

    if 'ANTHROPIC_API_KEY' not in os.environ:
        print("Error: ANTHROPIC_API_KEY environment variable not set")
        sys.exit(1)

    papers_dir = "/Users/hudsonmitchell-pullman/Desktop/Research/Papers"
    output_dir = Path("/Users/hudsonmitchell-pullman/research-mcp/citation_data")

    # Initialize miner
    miner = CitationMiner(papers_dir)

    # Mine first 10 papers (for testing - remove limit for full mining)
    print("Starting citation mining...")
    print("Note: This will make API calls to Claude for each paper\n")

    miner.mine_all_papers(limit=90)  # Start with 20 papers

    # Find prolific authors
    print("\n" + "="*60)
    print("TOP AUTHORS BY CITATION COUNT")
    print("="*60 + "\n")

    prolific = miner.find_prolific_authors(min_papers=2)
    for i, (author, count, tags, _) in enumerate(prolific[:30], 1):
        affiliation = miner.author_affiliations.get(author, "Unknown")
        print(f"{i}. {author} ({count} papers)")
        print(f"   Institution: {affiliation}")
        print(f"   Tags: {', '.join(tags)}\n")

    # Analyze network with Claude
    print("\n" + "="*60)
    print("ANALYZING RESEARCH NETWORK WITH CLAUDE")
    print("="*60 + "\n")

    analysis = miner.analyze_research_network_with_claude(top_n=50)

    if analysis:
        print(f"\nIdentified {len(analysis['researchers'])} promising researchers:\n")
        for i, researcher in enumerate(analysis['researchers'][:15], 1):
            print(f"{i}. {researcher['name']} - Score: {researcher['relevance_score']}/10")
            print(f"   {researcher.get('institution', 'Unknown')}")
            print(f"   {', '.join(researcher.get('research_areas', []))}")
            print(f"   Citations in corpus: {researcher.get('citation_count', 0)}")
            print(f"   Why: {researcher.get('why_valuable', '')}\n")

        # Save analysis
        with open(output_dir / 'researcher_analysis.json', 'w') as f:
            json.dump(analysis, f, indent=2)

    # Save all results
    miner.save_results(output_dir)

    print("\n" + "="*60)
    print("Citation mining complete!")
    print(f"Results saved to: {output_dir}/")
    print("="*60)


if __name__ == "__main__":
    main()
