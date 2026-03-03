# Research Email & Contact Discovery System

A comprehensive system for discovering researcher contact information, managing email templates, and automating personalized outreach with Gmail integration.

## Features

### 1. Multi-Source Contact Discovery
- **Semantic Scholar API**: Verified academic profiles and papers
- **Google/Serper Search**: Email addresses from web searches
- **Institution Pages**: Faculty directory scraping
- **Social Media**: GitHub, Twitter, LinkedIn profiles
- **Smart Caching**: 30-day cache to minimize redundant searches
- **Confidence Scoring**: Reliability metrics for each contact

### 2. Gmail API Integration
- **OAuth2 Authentication**: Secure Google account integration
- **Email Templates**: Pre-built templates for different outreach types
- **Draft Creation**: Save emails as Gmail drafts for review
- **Direct Sending**: Send emails directly via Gmail API
- **Attachment Support**: Include PDFs and other files

### 3. Paper Discovery & Indexing
- **Automatic Discovery**: Find new papers for researchers via Semantic Scholar
- **PDF Download**: Fetch open-access PDFs from ArXiv and other sources
- **ChromaDB Integration**: Add papers to vector database for semantic search
- **Citation Filtering**: Quality control via minimum citation thresholds

### 4. Annotation Integration
- **Smart Snippets**: Use annotated paper passages in emails
- **Relevance Scoring**: Highlight most relevant content
- **Email Formatting**: Pre-formatted snippets ready for insertion

### 5. REST API
- **FastAPI Backend**: RESTful endpoints for all features
- **React Integration**: Ready for frontend dashboard
- **Background Tasks**: Long-running operations run async
- **Error Handling**: Comprehensive error messages

## Quick Start

### Installation

```bash
# Install dependencies
pip install -r requirements.txt

# Install Google API libraries (for Gmail)
pip install google-auth google-auth-oauthlib google-auth-httplib2 google-api-python-client
```

### Gmail Setup (5 minutes)

1. **Get OAuth credentials** from [Google Cloud Console](https://console.cloud.google.com)
   - Enable Gmail API
   - Create OAuth 2.0 Client ID (Desktop app)
   - Download as `credentials.json`

2. **Authenticate**:
   ```bash
   python gmail_service.py --authenticate
   ```
   - Opens browser for Google sign-in
   - Saves `token.json` for future use

See [EMAIL_SYSTEM_SETUP.md](EMAIL_SYSTEM_SETUP.md) for detailed instructions.

### Optional: Enhanced Search (Recommended)

Sign up for [Serper API](https://serper.dev) (2,500 free searches/month):

```json
// config.json
{
  "serper_api_key": "your-key-here"
}
```

## Usage Examples

### Discover Contact Information

```python
from contact_discovery import ContactDiscovery

discovery = ContactDiscovery()

# Single researcher
contact = discovery.discover_contact(
    researcher_name="Tongshuang Wu",
    institution="Carnegie Mellon University",
    s2_author_id="35232494"
)

print(f"Emails: {contact.emails}")
print(f"Google Scholar: {contact.google_scholar}")
print(f"Confidence: {contact.confidence_score}")
```

**Batch discovery**:
```bash
python contact_discovery.py
```

### Compose and Send Email

```python
from gmail_service import GmailService

gmail = GmailService()
gmail.authenticate()

# Compose from template
draft = gmail.compose_email(
    template_name="collaboration",
    researcher_context={
        "name": "Jane Doe",
        "email": "jane@university.edu",
        "institution": "Stanford University",
        "research_areas": ["AI in Education"],
        "papers": [{"title": "Teaching with LLMs"}]
    },
    sender_info={
        "name": "Your Name",
        "affiliation": "Your University",
        "research_area": "Requirements Engineering"
    },
    custom_fields={
        "snippet": "I was intrigued by your work on..."
    }
)

# Send or save as draft
gmail.send_email(draft)
# OR
gmail.create_draft(draft)
```

### Discover and Index Papers

```python
from paper_discovery import PaperDiscovery

discovery = PaperDiscovery()

result = discovery.discover_and_index_papers(
    researcher={
        "name": "Jane Doe",
        "s2_author_id": "123456"
    },
    max_papers=10,
    min_citations=10,
    download_pdfs=True  # Download and add to ChromaDB
)

print(f"Papers discovered: {result['papers_discovered']}")
print(f"PDFs downloaded: {result['papers_downloaded']}")
print(f"Papers indexed: {result['papers_indexed']}")
```

### Use REST API

Start the server:
```bash
python fastapi_bridge.py
# API running at http://localhost:8000
# Docs at http://localhost:8000/docs
```

Example requests:

```bash
# Search for contact
curl -X POST http://localhost:8000/api/email/search-contact \
  -H "Content-Type: application/json" \
  -d '{
    "researcher_name": "Jane Doe",
    "institution": "Stanford University"
  }'

# Get email templates
curl http://localhost:8000/api/email/templates

# Compose email
curl -X POST http://localhost:8000/api/email/compose \
  -H "Content-Type: application/json" \
  -d '{
    "researcher_name": "Jane Doe",
    "template_name": "collaboration",
    "sender_name": "Your Name",
    "sender_affiliation": "Your University",
    "sender_research_area": "Requirements Engineering",
    "custom_snippet": "I was intrigued by..."
  }'

# Send email
curl -X POST http://localhost:8000/api/email/send \
  -H "Content-Type: application/json" \
  -d '{
    "to": "jane@university.edu",
    "subject": "Research Collaboration",
    "body": "Dear Professor Doe...",
    "create_draft_only": false
  }'
```

## File Structure

```
research-mcp/
├── contact_discovery.py          # Contact search module
├── gmail_service.py               # Gmail API integration
├── paper_discovery.py             # Paper discovery & indexing
├── fastapi_bridge.py              # REST API server
├── test_email_system.py           # Test suite
├── EMAIL_SYSTEM_SETUP.md          # Detailed setup guide
├── EMAIL_COMPOSER_UI.md           # React UI components
├── EMAIL_SYSTEM_README.md         # This file
│
├── email_templates/               # Email templates (JSON)
│   └── templates.json
│
├── contact_cache/                 # Contact discovery cache
│   └── researcher_name_contact.json
│
├── discovery_cache/               # Paper discovery cache
│   └── author_id_discovered_papers.json
│
├── citation_data/                 # Research data
│   ├── enriched_researchers.json
│   ├── researcher_contacts.json  # Consolidated contacts
│   └── paper_discovery_summary.json
│
├── credentials.json               # Gmail OAuth credentials (DO NOT COMMIT)
└── token.json                     # Gmail auth token (DO NOT COMMIT)
```

## Email Templates

### Available Templates

1. **collaboration** - General collaboration inquiry
2. **feedback** - Request for research feedback
3. **phd_inquiry** - PhD student collaboration
4. **paper_discussion** - Discuss specific paper
5. **conference_meeting** - Schedule conference meeting

### Template Variables

Templates support dynamic variables:
- `{researcher_name}` - Researcher's name
- `{institution}` - Institution name
- `{research_area}` - Research areas
- `{specific_papers}` - Paper titles
- `{sender_name}` - Your name
- `{sender_affiliation}` - Your institution
- `{my_research_area}` - Your research area
- `{personalized_snippet}` - Custom snippet from annotations

### Custom Templates

Create custom templates in `email_templates/templates.json`:

```json
{
  "my_template": {
    "name": "my_template",
    "subject": "Custom Subject - {research_area}",
    "body": "Dear {researcher_name},\n\nYour custom message...\n\nBest,\n{sender_name}",
    "category": "general",
    "description": "My custom template"
  }
}
```

## API Endpoints

### Contact Discovery
- `POST /api/email/search-contact` - Search for researcher contact
- `GET /api/email/contacts` - List all cached contacts
- `POST /api/email/batch-discover` - Batch discover contacts

### Email Operations
- `GET /api/email/templates` - Get available templates
- `POST /api/email/compose` - Compose email from template
- `POST /api/email/send` - Send email via Gmail
- `GET /api/email/snippets/{researcher_name}` - Get annotation snippets

### Paper Discovery
- Integrated via `paper_discovery.py` module
- Can be added as API endpoints if needed

### Researchers
- `GET /api/researchers` - Get all researchers
- `GET /api/researchers/expanded` - Get expanded dataset
- `GET /api/researchers/{name}/students` - Get PhD students

See API docs at http://localhost:8000/docs

## Testing

Run the test suite:

```bash
python test_email_system.py
```

Tests cover:
1. Contact discovery functionality
2. Email template loading
3. Email composition from templates
4. Paper discovery
5. Data file integrity
6. API endpoints (if server running)
7. Gmail authentication status

## Rate Limits & Best Practices

### Rate Limits
- **Gmail API**: 500 emails/day (free), 2,000/day (Workspace)
- **Semantic Scholar**: 100 req/sec (code limits to 1/sec)
- **Serper API**: 2,500 searches/month (free tier)

### Best Practices

1. **Use Contact Cache**: Searches are cached for 30 days
2. **Batch Operations**: Run overnight for large datasets
3. **Rate Limiting**: Built-in delays prevent API throttling
4. **Error Handling**: Graceful fallbacks for missing data
5. **Privacy**: Never commit `credentials.json` or `token.json`
6. **Testing**: Use drafts before sending actual emails

### Respectful Emailing

- **Personalize**: Use snippets from their papers
- **Be Concise**: Keep emails under 200 words
- **Clear Purpose**: State why you're reaching out
- **No Spam**: Limit to 1-2 emails per researcher
- **Track Responses**: Note who replied to avoid duplicates

## Integration with Dashboard

See [EMAIL_COMPOSER_UI.md](EMAIL_COMPOSER_UI.md) for:
- React/TypeScript components
- Email composer modal
- Template selector
- Snippet insertion
- Contact search interface
- Email preview

Quick integration:

```typescript
import EmailComposerModal from './components/email/EmailComposerModal';

// Add to ResearcherCard component
<button onClick={() => setEmailModalOpen(true)}>
  Email Researcher
</button>

<EmailComposerModal
  isOpen={emailModalOpen}
  onClose={() => setEmailModalOpen(false)}
  researcher={researcher}
  senderInfo={senderInfo}
/>
```

## Troubleshooting

### Gmail Authentication
**Problem**: "Access blocked: This app's request is invalid"
**Solution**: Add email to test users in OAuth consent screen

**Problem**: "Token expired"
**Solution**: `rm token.json && python gmail_service.py --authenticate`

### Contact Discovery
**Problem**: No emails found
**Solution**:
- Verify Serper API key is set
- Check researcher has public email
- Try manual search to verify data exists

### Paper Discovery
**Problem**: No PDFs downloaded
**Solution**:
- Many papers are behind paywalls (expected)
- Lower `min_citations` threshold
- Check Semantic Scholar for open access status

See [EMAIL_SYSTEM_SETUP.md](EMAIL_SYSTEM_SETUP.md) for detailed troubleshooting.

## Security

**Critical**: Never commit these files:
- `credentials.json` - OAuth credentials
- `token.json` - Auth token
- `config.json` - API keys
- `.anthropic_api_key` - Anthropic key

All are in `.gitignore` but verify:
```bash
git status --ignored
```

Use environment variables for API keys:
```bash
export SERPER_API_KEY="your-key"
export GOOGLE_API_KEY="your-key"
```

## Workflow Example

Complete workflow from discovery to email:

```bash
# 1. Discover contacts (one-time or periodic)
python contact_discovery.py

# 2. Discover new papers (optional)
python paper_discovery.py

# 3. Annotate papers for snippets (optional)
python enhanced_pdf_annotator.py

# 4. Start API server
python fastapi_bridge.py

# 5. Use REST API or Python to compose/send emails
# See usage examples above
```

## Future Enhancements

Potential additions:
- [ ] Email tracking (opens, clicks)
- [ ] Response management
- [ ] A/B testing for templates
- [ ] Scheduled sending
- [ ] Follow-up automation
- [ ] CRM integration
- [ ] Analytics dashboard
- [ ] Email thread tracking
- [ ] Bulk operations UI
- [ ] Template versioning

## Support & Documentation

- **Setup Guide**: [EMAIL_SYSTEM_SETUP.md](EMAIL_SYSTEM_SETUP.md)
- **UI Components**: [EMAIL_COMPOSER_UI.md](EMAIL_COMPOSER_UI.md)
- **API Docs**: http://localhost:8000/docs
- **Code Comments**: See individual module files

## License

Part of the research-mcp project. See main project README for license.

## Acknowledgments

Built with:
- [Semantic Scholar API](https://www.semanticscholar.org/product/api) - Academic data
- [Gmail API](https://developers.google.com/gmail/api) - Email integration
- [Serper API](https://serper.dev) - Google search
- [FastAPI](https://fastapi.tiangolo.com/) - REST API framework
- [ChromaDB](https://www.trychroma.com/) - Vector database
