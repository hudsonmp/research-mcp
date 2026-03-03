"""
Email Integration Example
Complete end-to-end example of using the email system.
"""

import json
from pathlib import Path
from contact_discovery import ContactDiscovery
from paper_discovery import PaperDiscovery

# Optional: Gmail service (requires OAuth setup)
try:
    from gmail_service import GmailService
    GMAIL_AVAILABLE = True
except ImportError:
    GMAIL_AVAILABLE = False
    print("Gmail service not available. Install Google API libraries.")


def example_1_discover_single_contact():
    """Example 1: Discover contact for a single researcher"""
    print("\n" + "="*60)
    print("EXAMPLE 1: Discover Contact for Single Researcher")
    print("="*60)

    discovery = ContactDiscovery()

    # Discover contact information
    contact = discovery.discover_contact(
        researcher_name="Tongshuang Wu",
        institution="Carnegie Mellon University",
        s2_author_id="35232494"
    )

    # Display results
    print(f"\nResearcher: {contact.name}")
    print(f"Institution: {contact.institution}")
    print(f"Confidence Score: {contact.confidence_score * 100:.0f}%")

    if contact.emails:
        print(f"\nEmails Found ({len(contact.emails)}):")
        for email in contact.emails:
            print(f"  - {email}")
    else:
        print("\nNo emails found")

    print(f"\nProfiles:")
    if contact.google_scholar:
        print(f"  Google Scholar: {contact.google_scholar}")
    if contact.semantic_scholar:
        print(f"  Semantic Scholar: {contact.semantic_scholar}")
    if contact.github:
        print(f"  GitHub: {contact.github}")
    if contact.personal_website:
        print(f"  Website: {contact.personal_website}")

    print(f"\nAdditional Papers Found: {len(contact.additional_papers)}")
    for i, paper in enumerate(contact.additional_papers[:5], 1):
        print(f"  {i}. {paper['title'][:60]}...")
        print(f"     Citations: {paper['citationCount']}, Year: {paper['year']}")

    return contact


def example_2_batch_discover_contacts():
    """Example 2: Batch discover contacts for top researchers"""
    print("\n" + "="*60)
    print("EXAMPLE 2: Batch Discover Contacts")
    print("="*60)

    # Load researchers
    data_dir = Path(__file__).parent / "citation_data"
    enriched_file = data_dir / "enriched_researchers.json"

    with open(enriched_file, 'r') as f:
        data = json.load(f)

    # Get top 5 researchers
    researchers = data.get("enriched_researchers", [])[:5]

    # Prepare for batch discovery
    researcher_list = []
    for r in researchers:
        researcher_list.append({
            "name": r["name"],
            "institution": r.get("institution", "Unknown"),
            "s2_author_id": r.get("s2_author_id")
        })

    print(f"\nDiscovering contacts for {len(researcher_list)} researchers...")

    # Run batch discovery
    discovery = ContactDiscovery()
    output_file = data_dir / "researcher_contacts_example.json"

    contacts = discovery.batch_discover(
        researcher_list,
        output_file=str(output_file)
    )

    # Summary
    emails_found = sum(1 for c in contacts if c.emails)
    print(f"\n✓ Batch discovery complete")
    print(f"  Total researchers: {len(contacts)}")
    print(f"  Contacts with emails: {emails_found}")
    print(f"  Average confidence: {sum(c.confidence_score for c in contacts) / len(contacts):.2f}")
    print(f"  Results saved to: {output_file}")

    return contacts


def example_3_compose_email(contact):
    """Example 3: Compose email using template"""
    print("\n" + "="*60)
    print("EXAMPLE 3: Compose Email from Template")
    print("="*60)

    if not GMAIL_AVAILABLE:
        print("\n⚠ Gmail service not available")
        print("Install Google API libraries: pip install google-auth google-auth-oauthlib google-api-python-client")
        return None

    gmail = GmailService()

    # Show available templates
    templates = gmail.list_templates()
    print(f"\nAvailable templates ({len(templates)}):")
    for template in templates:
        print(f"  - {template['name']}: {template['description']}")

    # Prepare researcher context
    researcher_context = {
        "name": contact.name,
        "email": contact.emails[0] if contact.emails else "researcher@example.com",
        "institution": contact.institution,
        "research_areas": contact.research_areas,
        "papers": contact.additional_papers[:3]
    }

    # Prepare sender info
    sender_info = {
        "name": "Your Name",
        "affiliation": "Your University",
        "research_area": "Requirements Engineering Education"
    }

    # Custom snippet
    custom_fields = {
        "snippet": "I was particularly intrigued by your work on AI-assisted writing systems and their potential applications in software engineering education."
    }

    # Compose email
    draft = gmail.compose_email(
        template_name="collaboration",
        researcher_context=researcher_context,
        sender_info=sender_info,
        custom_fields=custom_fields
    )

    # Display composed email
    print(f"\n{'='*60}")
    print("COMPOSED EMAIL DRAFT")
    print(f"{'='*60}")
    print(f"To: {draft.to}")
    print(f"Subject: {draft.subject}")
    print(f"\n{draft.body}")
    print(f"{'='*60}")

    return draft


def example_4_send_or_draft(draft):
    """Example 4: Send email or save as draft"""
    print("\n" + "="*60)
    print("EXAMPLE 4: Send Email or Save as Draft")
    print("="*60)

    if not GMAIL_AVAILABLE or not draft:
        print("\n⚠ Skipping - Gmail not available or no draft")
        return

    gmail = GmailService()

    # Authenticate
    if not gmail.authenticate():
        print("\n✗ Gmail authentication failed")
        print("Run: python gmail_service.py --authenticate")
        return

    # Choice: send or save as draft
    print("\nOptions:")
    print("  1. Save as Gmail draft (recommended for review)")
    print("  2. Send email immediately")
    print("  3. Skip")

    choice = input("\nChoose option (1/2/3): ").strip()

    if choice == "1":
        # Create draft
        result = gmail.create_draft(draft)
        print(f"\n✓ Draft created in Gmail")
        print(f"  Draft ID: {result.get('id')}")
        print(f"  You can review and send from Gmail")

    elif choice == "2":
        # Confirm before sending
        print(f"\n⚠ About to send email to: {draft.to}")
        confirm = input("Are you sure? (yes/no): ").strip().lower()

        if confirm == "yes":
            result = gmail.send_email(draft)
            print(f"\n✓ Email sent!")
            print(f"  Message ID: {result.get('id')}")
        else:
            print("\n✗ Send cancelled")

    else:
        print("\n✗ Skipped")


def example_5_discover_papers():
    """Example 5: Discover and index papers for a researcher"""
    print("\n" + "="*60)
    print("EXAMPLE 5: Discover and Index Papers")
    print("="*60)

    discovery = PaperDiscovery()

    researcher = {
        "name": "Tongshuang Wu",
        "s2_author_id": "35232494"
    }

    print(f"\nDiscovering papers for {researcher['name']}...")

    # Discover papers (without downloading to save time in example)
    papers = discovery.discover_papers_for_researcher(
        s2_author_id=researcher["s2_author_id"],
        max_papers=5,
        min_citations=10
    )

    print(f"\n✓ Found {len(papers)} papers (min 10 citations)")

    for i, paper in enumerate(papers, 1):
        print(f"\n{i}. {paper['title']}")
        print(f"   Year: {paper['year']}, Citations: {paper['citationCount']}")
        print(f"   Venue: {paper.get('venue', 'Unknown')}")

        if paper.get('openAccessPdf'):
            print(f"   Open Access: ✓ Available")
        else:
            print(f"   Open Access: ✗ Not available")

    # Show how to download and index
    print(f"\n{'='*60}")
    print("To download PDFs and add to ChromaDB:")
    print(f"{'='*60}")
    print("""
result = discovery.discover_and_index_papers(
    researcher=researcher,
    max_papers=10,
    min_citations=10,
    download_pdfs=True  # Downloads and indexes
)
""")


def example_6_api_usage():
    """Example 6: Using the REST API"""
    print("\n" + "="*60)
    print("EXAMPLE 6: REST API Usage")
    print("="*60)

    print("\nFirst, start the API server:")
    print("  python fastapi_bridge.py")

    print("\nThen use these endpoints:")

    examples = [
        {
            "title": "Search for Contact",
            "method": "POST",
            "url": "http://localhost:8000/api/email/search-contact",
            "body": {
                "researcher_name": "Tongshuang Wu",
                "institution": "Carnegie Mellon University"
            }
        },
        {
            "title": "Get Email Templates",
            "method": "GET",
            "url": "http://localhost:8000/api/email/templates",
            "body": None
        },
        {
            "title": "Compose Email",
            "method": "POST",
            "url": "http://localhost:8000/api/email/compose",
            "body": {
                "researcher_name": "Tongshuang Wu",
                "template_name": "collaboration",
                "sender_name": "Your Name",
                "sender_affiliation": "Your University",
                "sender_research_area": "Requirements Engineering"
            }
        },
        {
            "title": "Send Email",
            "method": "POST",
            "url": "http://localhost:8000/api/email/send",
            "body": {
                "to": "researcher@university.edu",
                "subject": "Research Collaboration",
                "body": "Dear Professor...",
                "create_draft_only": True
            }
        }
    ]

    for example in examples:
        print(f"\n{example['title']}:")
        print(f"  {example['method']} {example['url']}")
        if example['body']:
            print(f"  Body: {json.dumps(example['body'], indent=2)}")


def main():
    """Run all examples"""
    print("\n" + "#"*60)
    print("# EMAIL SYSTEM - COMPLETE EXAMPLES")
    print("#"*60)

    # Example 1: Discover single contact
    contact = example_1_discover_single_contact()

    # Example 2: Batch discover contacts
    # Uncomment to run (takes time):
    # contacts = example_2_batch_discover_contacts()

    # Example 3: Compose email
    draft = example_3_compose_email(contact)

    # Example 4: Send or save draft
    # Uncomment to actually send/draft:
    # example_4_send_or_draft(draft)

    # Example 5: Discover papers
    example_5_discover_papers()

    # Example 6: API usage examples
    example_6_api_usage()

    print("\n" + "#"*60)
    print("# EXAMPLES COMPLETE")
    print("#"*60)

    print("\nNext steps:")
    print("  1. Set up Gmail OAuth: python gmail_service.py --setup")
    print("  2. Authenticate: python gmail_service.py --authenticate")
    print("  3. Run batch discovery: python contact_discovery.py")
    print("  4. Discover papers: python paper_discovery.py")
    print("  5. Start API: python fastapi_bridge.py")
    print("  6. Use frontend UI (see EMAIL_COMPOSER_UI.md)")

    print("\nDocumentation:")
    print("  - EMAIL_SYSTEM_README.md - Main user guide")
    print("  - EMAIL_SYSTEM_SETUP.md - Setup instructions")
    print("  - EMAIL_COMPOSER_UI.md - React UI components")
    print("  - CONTACT_EMAIL_SYSTEM_SUMMARY.md - Implementation summary")


if __name__ == "__main__":
    main()
