"""
Contact Discovery Module
Searches for researcher contact information and academic profiles from multiple sources.
"""

import json
import os
import time
import re
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict
import requests
from semanticscholar import SemanticScholar


@dataclass
class ContactInfo:
    """Contact information for a researcher"""
    name: str
    emails: List[str]
    institution: str
    department: Optional[str] = None
    personal_website: Optional[str] = None
    google_scholar: Optional[str] = None
    semantic_scholar: Optional[str] = None
    github: Optional[str] = None
    twitter: Optional[str] = None
    linkedin: Optional[str] = None
    faculty_page: Optional[str] = None
    research_areas: List[str] = None
    additional_papers: List[Dict[str, Any]] = None
    confidence_score: float = 0.0
    sources: List[str] = None
    last_updated: str = None

    def __post_init__(self):
        if self.research_areas is None:
            self.research_areas = []
        if self.additional_papers is None:
            self.additional_papers = []
        if self.sources is None:
            self.sources = []


class ContactDiscovery:
    """Discover contact information for researchers using multiple sources"""

    def __init__(self, config_path: str = "config.json"):
        self.config_path = Path(config_path)
        self.config = self.load_config()
        self.s2 = SemanticScholar()
        self.cache_dir = Path(__file__).parent / "contact_cache"
        self.cache_dir.mkdir(exist_ok=True)

        # Load API keys from config or environment
        self.serper_api_key = os.getenv("SERPER_API_KEY") or self.config.get("serper_api_key")
        self.google_api_key = os.getenv("GOOGLE_API_KEY") or self.config.get("google_api_key")
        self.google_cse_id = os.getenv("GOOGLE_CSE_ID") or self.config.get("google_cse_id")

    def load_config(self) -> Dict:
        """Load configuration"""
        if self.config_path.exists():
            with open(self.config_path, 'r') as f:
                return json.load(f)
        return {}

    def extract_email_from_text(self, text: str) -> List[str]:
        """Extract email addresses from text using regex"""
        email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
        emails = re.findall(email_pattern, text)

        # Filter out common false positives
        filtered = []
        exclude_patterns = ['example.com', 'test.com', 'domain.com', 'email.com']
        for email in emails:
            if not any(pattern in email.lower() for pattern in exclude_patterns):
                filtered.append(email.lower())

        return list(set(filtered))  # Remove duplicates

    def search_google(self, query: str, num_results: int = 10) -> List[Dict]:
        """Search Google using Custom Search API"""
        if not self.google_api_key or not self.google_cse_id:
            print("Google API credentials not configured")
            return []

        url = "https://www.googleapis.com/customsearch/v1"
        params = {
            "key": self.google_api_key,
            "cx": self.google_cse_id,
            "q": query,
            "num": min(num_results, 10)
        }

        try:
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()

            results = []
            for item in data.get("items", []):
                results.append({
                    "title": item.get("title", ""),
                    "link": item.get("link", ""),
                    "snippet": item.get("snippet", "")
                })

            return results
        except Exception as e:
            print(f"Google search error: {e}")
            return []

    def search_serper(self, query: str, num_results: int = 10) -> List[Dict]:
        """Search using Serper API (alternative to Google)"""
        if not self.serper_api_key:
            print("Serper API key not configured")
            return []

        url = "https://google.serper.dev/search"
        headers = {
            "X-API-KEY": self.serper_api_key,
            "Content-Type": "application/json"
        }
        payload = {
            "q": query,
            "num": num_results
        }

        try:
            response = requests.post(url, json=payload, headers=headers, timeout=10)
            response.raise_for_status()
            data = response.json()

            results = []
            for item in data.get("organic", []):
                results.append({
                    "title": item.get("title", ""),
                    "link": item.get("link", ""),
                    "snippet": item.get("snippet", "")
                })

            return results
        except Exception as e:
            print(f"Serper search error: {e}")
            return []

    def search_semantic_scholar(self, author_name: str) -> Optional[Dict]:
        """Search Semantic Scholar for author profile"""
        try:
            # Search for author
            results = self.s2.search_author(author_name, limit=5)

            if results:
                # Get the most likely match
                best_match = results[0]

                # Get full author details
                author_id = best_match.get('authorId')
                if author_id:
                    author_details = self.s2.get_author(author_id)
                    return author_details

            return None
        except Exception as e:
            print(f"Semantic Scholar search error for {author_name}: {e}")
            return None

    def discover_contact(self, researcher_name: str, institution: str = None,
                        s2_author_id: str = None) -> ContactInfo:
        """
        Discover contact information for a researcher

        Args:
            researcher_name: Full name of researcher
            institution: Institution name (optional, helps with search)
            s2_author_id: Semantic Scholar author ID if known

        Returns:
            ContactInfo object with discovered information
        """
        contact = ContactInfo(
            name=researcher_name,
            emails=[],
            institution=institution or "Unknown",
            sources=[],
            last_updated=time.strftime("%Y-%m-%d")
        )

        # Check cache first
        cache_file = self.cache_dir / f"{researcher_name.lower().replace(' ', '_')}_contact.json"
        if cache_file.exists():
            try:
                with open(cache_file, 'r') as f:
                    cached = json.load(f)
                    # Return cached if less than 30 days old
                    if cached.get('last_updated'):
                        from datetime import datetime, timedelta
                        cached_date = datetime.strptime(cached['last_updated'], "%Y-%m-%d")
                        if datetime.now() - cached_date < timedelta(days=30):
                            print(f"Using cached contact for {researcher_name}")
                            return ContactInfo(**cached)
            except Exception as e:
                print(f"Cache read error: {e}")

        print(f"\nDiscovering contact information for {researcher_name}...")

        # 1. Semantic Scholar Profile
        if s2_author_id:
            try:
                s2_author = self.s2.get_author(s2_author_id)
                if s2_author:
                    contact.semantic_scholar = f"https://www.semanticscholar.org/author/{s2_author_id}"
                    contact.sources.append("Semantic Scholar")

                    # Extract homepage if available
                    if hasattr(s2_author, 'homepage') and s2_author.homepage:
                        contact.personal_website = s2_author.homepage

                    # Get additional papers
                    if hasattr(s2_author, 'papers') and s2_author.papers:
                        for paper in s2_author.papers[:10]:  # Limit to 10 most recent
                            contact.additional_papers.append({
                                "paperId": paper.paperId,
                                "title": paper.title,
                                "year": paper.year,
                                "citationCount": paper.citationCount if hasattr(paper, 'citationCount') else 0,
                                "url": f"https://www.semanticscholar.org/paper/{paper.paperId}"
                            })
            except Exception as e:
                print(f"S2 profile error: {e}")
        elif not s2_author_id:
            # Search for author if ID not provided
            s2_result = self.search_semantic_scholar(researcher_name)
            if s2_result:
                author_id = s2_result.get('authorId')
                if author_id:
                    contact.semantic_scholar = f"https://www.semanticscholar.org/author/{author_id}"
                    contact.sources.append("Semantic Scholar")

        # 2. Search for email using Google/Serper
        search_queries = [
            f'"{researcher_name}" email {institution or ""}',
            f'"{researcher_name}" contact {institution or ""}',
            f'"{researcher_name}" faculty {institution or ""}'
        ]

        for query in search_queries:
            # Try Serper first (more generous API limits)
            results = self.search_serper(query, num_results=10)
            if not results:
                results = self.search_google(query, num_results=10)

            for result in results:
                # Extract emails from snippets
                emails = self.extract_email_from_text(result['snippet'])
                for email in emails:
                    if email not in contact.emails:
                        contact.emails.append(email)
                        contact.sources.append(f"Search: {query[:50]}...")

                # Identify profile pages
                link = result['link'].lower()
                title = result['title'].lower()

                if 'scholar.google' in link:
                    contact.google_scholar = result['link']
                elif 'github.com' in link and researcher_name.lower().replace(' ', '') in link:
                    contact.github = result['link']
                elif 'twitter.com' in link or 'x.com' in link:
                    contact.twitter = result['link']
                elif 'linkedin.com' in link:
                    contact.linkedin = result['link']
                elif any(term in link for term in ['faculty', 'people', 'staff', 'directory']):
                    if not contact.faculty_page:
                        contact.faculty_page = result['link']
                elif any(term in title for term in ['homepage', 'personal', researcher_name.lower()]):
                    if not contact.personal_website:
                        contact.personal_website = result['link']

            # Rate limiting
            time.sleep(1)

        # 3. Institution-specific search
        if institution:
            inst_query = f'site:{self._get_institution_domain(institution)} "{researcher_name}"'
            results = self.search_serper(inst_query, num_results=5)
            if not results:
                results = self.search_google(inst_query, num_results=5)

            for result in results:
                emails = self.extract_email_from_text(result['snippet'])
                for email in emails:
                    if email not in contact.emails:
                        contact.emails.append(email)
                        contact.sources.append("Institution search")

                if not contact.faculty_page and 'faculty' in result['link'].lower():
                    contact.faculty_page = result['link']

        # Calculate confidence score
        confidence = 0.0
        if contact.emails:
            confidence += 0.4
        if contact.semantic_scholar:
            confidence += 0.2
        if contact.faculty_page or contact.personal_website:
            confidence += 0.2
        if contact.google_scholar:
            confidence += 0.1
        if contact.github or contact.twitter or contact.linkedin:
            confidence += 0.1

        contact.confidence_score = round(confidence, 2)

        # Save to cache
        try:
            with open(cache_file, 'w') as f:
                json.dump(asdict(contact), f, indent=2)
        except Exception as e:
            print(f"Cache write error: {e}")

        return contact

    def _get_institution_domain(self, institution: str) -> str:
        """Get likely domain for an institution"""
        domain_map = {
            "Carnegie Mellon": "cmu.edu",
            "Stanford": "stanford.edu",
            "MIT": "mit.edu",
            "Harvard": "harvard.edu",
            "Berkeley": "berkeley.edu",
            "University of Washington": "uw.edu",
            "Georgia Tech": "gatech.edu",
            "University of Michigan": "umich.edu",
            "Cornell": "cornell.edu",
            "Princeton": "princeton.edu"
        }

        for key, domain in domain_map.items():
            if key.lower() in institution.lower():
                return domain

        # Default: try to construct from institution name
        name = institution.lower().replace("university of ", "").replace(" ", "")
        return f"{name}.edu"

    def batch_discover(self, researchers: List[Dict], output_file: str = None) -> List[ContactInfo]:
        """
        Batch discover contacts for multiple researchers

        Args:
            researchers: List of researcher dicts with 'name' and optionally 'institution', 's2_author_id'
            output_file: Path to save results JSON (optional)

        Returns:
            List of ContactInfo objects
        """
        contacts = []

        for i, researcher in enumerate(researchers):
            print(f"\n[{i+1}/{len(researchers)}] Processing {researcher['name']}...")

            contact = self.discover_contact(
                researcher_name=researcher['name'],
                institution=researcher.get('institution'),
                s2_author_id=researcher.get('s2_author_id')
            )

            contacts.append(contact)

            # Rate limiting
            time.sleep(2)

        # Save results
        if output_file:
            output_path = Path(output_file)
            output_path.parent.mkdir(parents=True, exist_ok=True)

            results = {
                "total_researchers": len(contacts),
                "contacts_with_email": sum(1 for c in contacts if c.emails),
                "average_confidence": sum(c.confidence_score for c in contacts) / len(contacts) if contacts else 0,
                "last_updated": time.strftime("%Y-%m-%d"),
                "contacts": [asdict(c) for c in contacts]
            }

            with open(output_path, 'w') as f:
                json.dump(results, f, indent=2)

            print(f"\n✓ Saved {len(contacts)} contacts to {output_path}")

        return contacts


def main():
    """Example usage"""
    # Load existing researchers
    data_dir = Path(__file__).parent / "citation_data"
    enriched_file = data_dir / "enriched_researchers.json"

    if not enriched_file.exists():
        print("No enriched_researchers.json found")
        return

    with open(enriched_file, 'r') as f:
        data = json.load(f)

    researchers = data.get("enriched_researchers", [])[:15]  # Start with top 15

    # Prepare researcher list
    researcher_list = []
    for r in researchers:
        researcher_list.append({
            "name": r["name"],
            "institution": r.get("institution", "Unknown"),
            "s2_author_id": r.get("s2_author_id")
        })

    # Discover contacts
    discovery = ContactDiscovery()
    output_file = data_dir / "researcher_contacts.json"
    contacts = discovery.batch_discover(researcher_list, output_file=str(output_file))

    # Print summary
    print("\n" + "="*60)
    print("CONTACT DISCOVERY SUMMARY")
    print("="*60)

    for contact in contacts:
        print(f"\n{contact.name} ({contact.institution})")
        print(f"  Confidence: {contact.confidence_score}")
        print(f"  Emails: {', '.join(contact.emails) if contact.emails else 'Not found'}")
        print(f"  Profiles: ", end="")
        profiles = []
        if contact.google_scholar:
            profiles.append("Google Scholar")
        if contact.semantic_scholar:
            profiles.append("Semantic Scholar")
        if contact.github:
            profiles.append("GitHub")
        if contact.twitter:
            profiles.append("Twitter")
        print(", ".join(profiles) if profiles else "None")


if __name__ == "__main__":
    main()
