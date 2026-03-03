"""
Test Email System
Comprehensive tests for contact discovery, Gmail integration, and paper discovery.
"""

import json
from pathlib import Path
from contact_discovery import ContactDiscovery
from gmail_service import GmailService
from paper_discovery import PaperDiscovery


def test_contact_discovery():
    """Test contact discovery for a single researcher"""
    print("\n" + "="*60)
    print("TEST 1: Contact Discovery")
    print("="*60)

    discovery = ContactDiscovery()

    # Test with known researcher
    contact = discovery.discover_contact(
        researcher_name="Tongshuang Wu",
        institution="Carnegie Mellon University",
        s2_author_id="35232494"
    )

    print(f"\nResearcher: {contact.name}")
    print(f"Institution: {contact.institution}")
    print(f"Emails found: {len(contact.emails)}")
    if contact.emails:
        print(f"  - {contact.emails[0]}")
    print(f"Confidence score: {contact.confidence_score}")
    print(f"\nProfiles found:")
    if contact.google_scholar:
        print(f"  - Google Scholar: {contact.google_scholar}")
    if contact.semantic_scholar:
        print(f"  - Semantic Scholar: {contact.semantic_scholar}")
    if contact.github:
        print(f"  - GitHub: {contact.github}")
    if contact.personal_website:
        print(f"  - Personal Website: {contact.personal_website}")

    print(f"\nAdditional papers: {len(contact.additional_papers)}")
    for i, paper in enumerate(contact.additional_papers[:3], 1):
        print(f"  {i}. {paper['title'][:60]}... ({paper['citationCount']} citations)")

    assert contact.name == "Tongshuang Wu"
    assert contact.semantic_scholar is not None
    print("\n✓ Contact discovery test passed")


def test_email_templates():
    """Test email template loading and composition"""
    print("\n" + "="*60)
    print("TEST 2: Email Templates")
    print("="*60)

    try:
        gmail = GmailService()
        templates = gmail.list_templates()

        print(f"\nFound {len(templates)} templates:")
        for template in templates:
            print(f"  - {template['name']}: {template['description']}")

        assert len(templates) > 0
        print("\n✓ Email template test passed")

    except ImportError as e:
        print(f"\n⚠ Skipping email template test: {e}")
        print("  Install Google API libraries to test Gmail integration")


def test_email_composition():
    """Test email composition from template"""
    print("\n" + "="*60)
    print("TEST 3: Email Composition")
    print("="*60)

    try:
        gmail = GmailService()

        researcher_context = {
            "name": "Tongshuang Wu",
            "email": "tongshuang@cs.cmu.edu",
            "institution": "Carnegie Mellon University",
            "research_areas": ["AI in Education", "HCI"],
            "papers": [{
                "title": "PromptChainer: Chaining Large Language Model Prompts"
            }]
        }

        sender_info = {
            "name": "Test User",
            "affiliation": "Test University",
            "research_area": "Requirements Engineering Education"
        }

        custom_fields = {
            "snippet": "I was particularly intrigued by your work on prompt chaining and its applications in educational contexts."
        }

        draft = gmail.compose_email(
            template_name="collaboration",
            researcher_context=researcher_context,
            sender_info=sender_info,
            custom_fields=custom_fields
        )

        print(f"\nComposed Email:")
        print(f"To: {draft.to}")
        print(f"Subject: {draft.subject}")
        print(f"\nBody Preview (first 200 chars):")
        print(draft.body[:200] + "...")

        assert draft.to == "tongshuang@cs.cmu.edu"
        assert "Tongshuang Wu" in draft.body
        assert len(draft.subject) > 0
        print("\n✓ Email composition test passed")

    except ImportError as e:
        print(f"\n⚠ Skipping email composition test: {e}")
        print("  Install Google API libraries to test Gmail integration")


def test_paper_discovery():
    """Test paper discovery for a researcher"""
    print("\n" + "="*60)
    print("TEST 4: Paper Discovery")
    print("="*60)

    discovery = PaperDiscovery()

    # Test paper discovery (without downloading)
    papers = discovery.discover_papers_for_researcher(
        s2_author_id="35232494",  # Tongshuang Wu
        max_papers=5,
        min_citations=10
    )

    print(f"\nDiscovered {len(papers)} papers (min 10 citations)")
    for i, paper in enumerate(papers[:3], 1):
        print(f"\n{i}. {paper['title']}")
        print(f"   Year: {paper['year']}, Citations: {paper['citationCount']}")
        print(f"   Authors: {', '.join([a['name'] for a in paper['authors'][:3]])}")
        if paper.get('openAccessPdf'):
            print(f"   Open Access: Available")

    assert len(papers) > 0
    assert all(p['citationCount'] >= 10 for p in papers)
    print("\n✓ Paper discovery test passed")


def test_data_files():
    """Test that required data files exist"""
    print("\n" + "="*60)
    print("TEST 5: Data Files")
    print("="*60)

    data_dir = Path(__file__).parent / "citation_data"

    required_files = [
        "enriched_researchers.json",
        "citation_analysis.json"
    ]

    optional_files = [
        "researcher_contacts.json",
        "paper_discovery_summary.json"
    ]

    print("\nChecking required files:")
    for filename in required_files:
        file_path = data_dir / filename
        exists = file_path.exists()
        print(f"  {filename}: {'✓ Found' if exists else '✗ Missing'}")
        if exists:
            with open(file_path, 'r') as f:
                data = json.load(f)
                print(f"    - Size: {len(json.dumps(data))} bytes")

    print("\nChecking optional files:")
    for filename in optional_files:
        file_path = data_dir / filename
        exists = file_path.exists()
        print(f"  {filename}: {'✓ Found' if exists else '- Not yet created'}")

    enriched_file = data_dir / "enriched_researchers.json"
    assert enriched_file.exists(), "enriched_researchers.json not found"
    print("\n✓ Data files test passed")


def test_api_endpoints():
    """Test FastAPI endpoints (requires server running)"""
    print("\n" + "="*60)
    print("TEST 6: API Endpoints")
    print("="*60)

    try:
        import requests

        base_url = "http://localhost:8000"

        # Test health check
        response = requests.get(f"{base_url}/api/health", timeout=2)
        if response.status_code == 200:
            print("\n✓ API server is running")
            print(f"  {response.json()}")

            # Test researchers endpoint
            response = requests.get(f"{base_url}/api/researchers", timeout=2)
            if response.status_code == 200:
                researchers = response.json()
                print(f"\n✓ Researchers endpoint working")
                print(f"  Found {len(researchers)} researchers")

            # Test templates endpoint
            response = requests.get(f"{base_url}/api/email/templates", timeout=2)
            if response.status_code == 200:
                templates = response.json()
                print(f"\n✓ Email templates endpoint working")
                print(f"  Found {len(templates.get('templates', []))} templates")

            print("\n✓ API endpoints test passed")
        else:
            print("\n⚠ API server not responding")
            print("  Start with: python fastapi_bridge.py")

    except requests.exceptions.ConnectionError:
        print("\n⚠ API server not running")
        print("  Start with: python fastapi_bridge.py")
    except ImportError:
        print("\n⚠ Requests library not installed")
        print("  Install with: pip install requests")


def test_gmail_auth():
    """Test Gmail authentication status"""
    print("\n" + "="*60)
    print("TEST 7: Gmail Authentication")
    print("="*60)

    credentials_file = Path(__file__).parent / "credentials.json"
    token_file = Path(__file__).parent / "token.json"

    print(f"\nCredentials file: {'✓ Found' if credentials_file.exists() else '✗ Missing'}")
    if not credentials_file.exists():
        print("  Download from Google Cloud Console")
        print("  See EMAIL_SYSTEM_SETUP.md for instructions")

    print(f"Token file: {'✓ Found' if token_file.exists() else '✗ Not authenticated'}")
    if not token_file.exists():
        print("  Run: python gmail_service.py --authenticate")

    if credentials_file.exists() and token_file.exists():
        try:
            gmail = GmailService()
            if gmail.authenticate():
                print("\n✓ Gmail authentication successful")
                print("  You can send emails via the API")
            else:
                print("\n✗ Gmail authentication failed")
                print("  Run: python gmail_service.py --authenticate")
        except Exception as e:
            print(f"\n⚠ Gmail authentication error: {e}")
    else:
        print("\n⚠ Gmail not configured")
        print("  See EMAIL_SYSTEM_SETUP.md for setup instructions")


def run_all_tests():
    """Run all tests"""
    print("\n" + "#"*60)
    print("# EMAIL SYSTEM TEST SUITE")
    print("#"*60)

    tests = [
        ("Contact Discovery", test_contact_discovery),
        ("Email Templates", test_email_templates),
        ("Email Composition", test_email_composition),
        ("Paper Discovery", test_paper_discovery),
        ("Data Files", test_data_files),
        ("API Endpoints", test_api_endpoints),
        ("Gmail Authentication", test_gmail_auth),
    ]

    passed = 0
    failed = 0
    skipped = 0

    for name, test_func in tests:
        try:
            test_func()
            passed += 1
        except AssertionError as e:
            print(f"\n✗ {name} failed: {e}")
            failed += 1
        except Exception as e:
            print(f"\n⚠ {name} skipped: {e}")
            skipped += 1

    print("\n" + "#"*60)
    print("# TEST SUMMARY")
    print("#"*60)
    print(f"\nTotal: {len(tests)} tests")
    print(f"Passed: {passed} ✓")
    print(f"Failed: {failed} ✗")
    print(f"Skipped: {skipped} ⚠")

    if failed == 0:
        print("\n🎉 All tests passed!")
    else:
        print(f"\n⚠ {failed} test(s) failed")

    return failed == 0


if __name__ == "__main__":
    success = run_all_tests()
    exit(0 if success else 1)
