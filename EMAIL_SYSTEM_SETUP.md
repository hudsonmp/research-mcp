# Email System Setup Guide

Complete guide for setting up the contact discovery and Gmail integration system.

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Gmail API Setup](#gmail-api-setup)
3. [Optional: Search API Setup](#optional-search-api-setup)
4. [Installation](#installation)
5. [Basic Usage](#basic-usage)
6. [Advanced Features](#advanced-features)
7. [Troubleshooting](#troubleshooting)

## Prerequisites

- Python 3.10+
- Google Account
- (Optional) Serper API key for enhanced contact discovery

## Gmail API Setup

### Step 1: Create Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com)
2. Create a new project or select existing one
3. Name it something like "Research Email System"

### Step 2: Enable Gmail API

1. In the Cloud Console, go to **APIs & Services > Library**
2. Search for "Gmail API"
3. Click **Enable**

### Step 3: Create OAuth 2.0 Credentials

1. Go to **APIs & Services > Credentials**
2. Click **Create Credentials > OAuth 2.0 Client ID**
3. If prompted, configure the OAuth consent screen:
   - User Type: **External** (for testing) or **Internal** (if you have Google Workspace)
   - App name: "Research Email System"
   - User support email: Your email
   - Developer contact: Your email
   - Scopes: You can leave this empty for now
   - Test users: Add your email address

4. Create OAuth 2.0 Client ID:
   - Application type: **Desktop app**
   - Name: "Research Email Client"
   - Click **Create**

5. Download the credentials:
   - Click the download icon next to your newly created OAuth client
   - Save as \`credentials.json\` in the project root directory

### Step 4: Authenticate

```bash
# Run the authentication script
python gmail_service.py --authenticate
```

This will:
- Open a browser window
- Ask you to sign in with your Google account
- Request permissions to send emails
- Save a \`token.json\` file for future use

**Important**: Keep \`credentials.json\` and \`token.json\` private! Add them to \`.gitignore\`.

## Optional: Search API Setup

For enhanced contact discovery, you can use either Serper API or Google Custom Search API.

### Option 1: Serper API (Recommended)

Serper is easier to set up and has generous free tier.

1. Go to [https://serper.dev](https://serper.dev)
2. Sign up for a free account (2,500 free queries/month)
3. Get your API key from the dashboard
4. Add to \`config.json\`:

```json
{
  "serper_api_key": "your-serper-api-key-here",
  "papers_directory": "papers"
}
```

Or set as environment variable:
```bash
export SERPER_API_KEY="your-serper-api-key-here"
```

### Option 2: Google Custom Search API

1. Go to [Google Cloud Console](https://console.cloud.google.com)
2. Enable **Custom Search API**
3. Create API key
4. Set up Custom Search Engine at [https://programmablesearchengine.google.com/](https://programmablesearchengine.google.com/)
5. Get your Search Engine ID (CSE ID)
6. Add to \`config.json\`:

```json
{
  "google_api_key": "your-google-api-key",
  "google_cse_id": "your-search-engine-id"
}
```

## Installation

1. **Install Python dependencies**:

```bash
pip install -r requirements.txt
```

The requirements include:
- \`google-auth\` - Google authentication
- \`google-auth-oauthlib\` - OAuth2 flow
- \`google-api-python-client\` - Gmail API client
- \`requests\` - HTTP requests for search APIs
- \`semanticscholar\` - Semantic Scholar API

2. **Verify installation**:

```bash
python -c "import gmail_service; print('Gmail service loaded successfully')"
python -c "import contact_discovery; print('Contact discovery loaded successfully')"
```

## Basic Usage

### 1. Discover Contact Information

Discover contacts for a single researcher:

```python
from contact_discovery import ContactDiscovery

discovery = ContactDiscovery()
contact = discovery.discover_contact(
    researcher_name="Tongshuang Wu",
    institution="Carnegie Mellon University",
    s2_author_id="35232494"
)

print(f"Emails found: {contact.emails}")
print(f"Confidence: {contact.confidence_score}")
print(f"Profiles: {contact.google_scholar}")
```

### 2. Batch Discover Contacts

Discover contacts for all researchers:

```bash
python contact_discovery.py
```

This will:
- Load researchers from \`citation_data/enriched_researchers.json\`
- Search for email addresses and profiles
- Cache results in \`contact_cache/\`
- Save consolidated data to \`citation_data/researcher_contacts.json\`

### 3. Compose Email

```python
from gmail_service import GmailService

gmail = GmailService()
gmail.authenticate()

# Get available templates
templates = gmail.list_templates()

# Compose email
draft = gmail.compose_email(
    template_name="collaboration",
    researcher_context={
        "name": "Tongshuang Wu",
        "email": "tongshuang@cs.cmu.edu",
        "institution": "Carnegie Mellon University",
        "research_areas": ["AI in Education", "HCI"],
        "papers": [{"title": "PromptChainer: Chaining Large Language Model Prompts"}]
    },
    sender_info={
        "name": "Your Name",
        "affiliation": "Your University",
        "research_area": "Requirements Engineering Education"
    },
    custom_fields={
        "snippet": "I was particularly intrigued by your work on prompt chaining..."
    }
)

print(draft.subject)
print(draft.body)
```

### 4. Send Email

```python
# Send email
result = gmail.send_email(draft)
print(f"Email sent! Message ID: {result['id']}")

# Or create draft
result = gmail.create_draft(draft)
print(f"Draft created! Draft ID: {result['id']}")
```

### 5. Discover and Index Papers

```python
from paper_discovery import PaperDiscovery

discovery = PaperDiscovery()

# Discover papers for a researcher
result = discovery.discover_and_index_papers(
    researcher={
        "name": "Tongshuang Wu",
        "s2_author_id": "35232494"
    },
    max_papers=10,
    min_citations=10,
    download_pdfs=True
)

print(f"Papers discovered: {result['papers_discovered']}")
print(f"Papers downloaded: {result['papers_downloaded']}")
print(f"Papers indexed: {result['papers_indexed']}")
```

## Advanced Features

### Custom Email Templates

Create custom templates by editing \`email_templates/templates.json\`:

```json
{
  "my_custom_template": {
    "name": "my_custom_template",
    "subject": "Custom Subject - {research_area}",
    "body": "Dear {researcher_name},\n\nCustom message here...",
    "category": "general",
    "description": "My custom template"
  }
}
```

### Using Annotation Snippets

```python
# Get snippets from annotated papers
snippets = gmail.get_snippets("Tongshuang Wu")

# Use in email
custom_fields = {
    "snippet": snippets[0]["email_formatted"]
}
```

### API Integration

Start the FastAPI server:

```bash
python fastapi_bridge.py
```

Then use the REST API:

```bash
# Search for contact
curl -X POST http://localhost:8000/api/email/search-contact \
  -H "Content-Type: application/json" \
  -d '{
    "researcher_name": "Tongshuang Wu",
    "institution": "Carnegie Mellon University"
  }'

# Get templates
curl http://localhost:8000/api/email/templates

# Compose email
curl -X POST http://localhost:8000/api/email/compose \
  -H "Content-Type: application/json" \
  -d '{
    "researcher_name": "Tongshuang Wu",
    "template_name": "collaboration",
    "sender_name": "Your Name",
    "sender_affiliation": "Your University",
    "sender_research_area": "Requirements Engineering"
  }'
```

### Rate Limiting

The system includes built-in rate limiting:
- 1-2 second delays between API calls
- 30-day contact cache to minimize redundant searches
- Exponential backoff on errors

To adjust:

```python
discovery = ContactDiscovery()
# Customize delays in discover_contact method
time.sleep(3)  # Increase delay
```

## Troubleshooting

### Gmail Authentication Issues

**Problem**: "Access blocked: This app's request is invalid"

**Solution**:
1. Go to OAuth consent screen in Google Cloud Console
2. Add your email to "Test users"
3. Ensure app is in "Testing" mode (not "Production")

**Problem**: "Token has been expired or revoked"

**Solution**:
```bash
rm token.json
python gmail_service.py --authenticate
```

### Contact Discovery Issues

**Problem**: "No emails found"

**Causes**:
- Researcher doesn't have public email
- Search API not configured
- Rate limits exceeded

**Solutions**:
1. Check if Serper API key is set
2. Try manually searching for researcher's email
3. Check researcher's faculty page directly

**Problem**: "Rate limit exceeded"

**Solution**:
```python
# Increase delays in contact_discovery.py
time.sleep(5)  # Line ~240
```

### Paper Discovery Issues

**Problem**: "No PDFs downloaded"

**Causes**:
- Papers behind paywall
- No open access versions
- ArXiv ID not available

**Solutions**:
1. Lower \`min_citations\` threshold
2. Check papers manually on Semantic Scholar
3. Papers without open access PDFs will be skipped (expected behavior)

### API Errors

**Problem**: "Gmail service not available"

**Solution**:
```bash
# Check if credentials exist
ls credentials.json token.json

# Re-authenticate
python gmail_service.py --authenticate
```

**Problem**: "Contact discovery service not available"

**Solution**:
```bash
# Check imports
python -c "from contact_discovery import ContactDiscovery; print('OK')"
```

## Security Best Practices

1. **Never commit credentials**:
   ```bash
   # Add to .gitignore
   echo "credentials.json" >> .gitignore
   echo "token.json" >> .gitignore
   echo "config.json" >> .gitignore
   ```

2. **Use environment variables** for API keys:
   ```bash
   export SERPER_API_KEY="your-key"
   export GOOGLE_API_KEY="your-key"
   ```

3. **Rotate OAuth tokens** periodically:
   ```bash
   rm token.json
   python gmail_service.py --authenticate
   ```

4. **Limit OAuth scopes** to only what you need (already configured in code)

5. **Use OAuth consent screen** test mode until production-ready

## Usage Limits

### Gmail API
- **Quota**: 1 billion requests/day (more than enough)
- **Rate limit**: 250 requests/second
- **Daily send limit**:
  - Free Gmail: 500 emails/day
  - Google Workspace: 2,000 emails/day

### Semantic Scholar API
- **Rate limit**: 100 requests/second
- **Recommended**: 1 request/second (implemented in code)

### Serper API (Free Tier)
- **Quota**: 2,500 searches/month
- **Rate limit**: Reasonable usage

### Google Custom Search API (Free Tier)
- **Quota**: 100 searches/day
- **Cost**: $5/1,000 queries after free tier

## Next Steps

1. **Set up frontend**: See \`EMAIL_COMPOSER_UI.md\` for React components
2. **Batch operations**: Run contact discovery overnight for all researchers
3. **Customize templates**: Create domain-specific email templates
4. **Integration**: Connect with annotation system for smart snippets
5. **Automation**: Set up scheduled paper discovery for new publications

## Example Workflow

Complete workflow from researcher discovery to email:

```bash
# 1. Discover contacts
python contact_discovery.py

# 2. Discover papers
python paper_discovery.py

# 3. Annotate papers (if not already done)
python enhanced_pdf_annotator.py

# 4. Start API server
python fastapi_bridge.py

# 5. Use frontend to compose and send emails
# See EMAIL_COMPOSER_UI.md
```

## Support

For issues or questions:
1. Check this guide first
2. Review code comments in:
   - \`gmail_service.py\`
   - \`contact_discovery.py\`
   - \`paper_discovery.py\`
3. Check API documentation at http://localhost:8000/docs
