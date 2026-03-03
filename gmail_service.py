"""
Gmail API Integration Service
Handles OAuth2 authentication and email operations for researcher outreach.
"""

import os
import json
import base64
from pathlib import Path
from typing import Dict, List, Optional, Any
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from dataclasses import dataclass, asdict

# Google API imports
try:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    GMAIL_AVAILABLE = True
except ImportError:
    GMAIL_AVAILABLE = False
    print("Google API libraries not installed. Run: pip install google-auth google-auth-oauthlib google-auth-httplib2 google-api-python-client")


# Gmail API scopes
SCOPES = [
    'https://www.googleapis.com/auth/gmail.send',
    'https://www.googleapis.com/auth/gmail.compose',
    'https://www.googleapis.com/auth/gmail.modify'
]


@dataclass
class EmailTemplate:
    """Email template structure"""
    name: str
    subject: str
    body: str
    category: str  # collaboration, feedback, phd_inquiry, general
    description: str


@dataclass
class EmailDraft:
    """Email draft structure"""
    to: str
    subject: str
    body: str
    cc: Optional[str] = None
    bcc: Optional[str] = None
    attachments: List[str] = None
    researcher_context: Optional[Dict] = None

    def __post_init__(self):
        if self.attachments is None:
            self.attachments = []


class GmailService:
    """Gmail API service for sending research emails"""

    def __init__(self, credentials_path: str = "credentials.json", token_path: str = "token.json"):
        if not GMAIL_AVAILABLE:
            raise ImportError("Google API libraries not installed")

        self.credentials_path = Path(credentials_path)
        self.token_path = Path(token_path)
        self.service = None
        self.templates_dir = Path(__file__).parent / "email_templates"
        self.templates_dir.mkdir(exist_ok=True)

        # Load templates
        self.templates = self._load_templates()

    def authenticate(self) -> bool:
        """
        Authenticate with Gmail API using OAuth2

        Returns:
            True if authentication successful, False otherwise
        """
        creds = None

        # Load existing token
        if self.token_path.exists():
            try:
                creds = Credentials.from_authorized_user_file(str(self.token_path), SCOPES)
            except Exception as e:
                print(f"Error loading credentials: {e}")

        # Refresh or get new credentials
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except Exception as e:
                    print(f"Error refreshing credentials: {e}")
                    creds = None

            if not creds:
                if not self.credentials_path.exists():
                    print(f"Credentials file not found at {self.credentials_path}")
                    print("Download OAuth2 credentials from Google Cloud Console")
                    return False

                try:
                    flow = InstalledAppFlow.from_client_secrets_file(
                        str(self.credentials_path), SCOPES
                    )
                    creds = flow.run_local_server(port=0)
                except Exception as e:
                    print(f"Authentication error: {e}")
                    return False

            # Save credentials
            try:
                with open(self.token_path, 'w') as token:
                    token.write(creds.to_json())
            except Exception as e:
                print(f"Error saving credentials: {e}")

        # Build service
        try:
            self.service = build('gmail', 'v1', credentials=creds)
            print("✓ Gmail API authenticated successfully")
            return True
        except Exception as e:
            print(f"Error building Gmail service: {e}")
            return False

    def _load_templates(self) -> Dict[str, EmailTemplate]:
        """Load email templates from JSON file"""
        template_file = self.templates_dir / "templates.json"

        # Default templates
        default_templates = {
            "collaboration": EmailTemplate(
                name="collaboration",
                subject="Research Collaboration Opportunity - {research_area}",
                body="""Dear Professor {researcher_name},

I hope this email finds you well. I am reaching out to explore potential collaboration opportunities related to {research_area}.

I have been following your work on {specific_papers} and believe there are strong synergies with my research on requirements engineering pedagogy in the AI era.

{personalized_snippet}

Would you be interested in discussing potential collaboration? I would be happy to schedule a brief call at your convenience.

Best regards,
{sender_name}
{sender_affiliation}""",
                category="collaboration",
                description="General collaboration inquiry"
            ),
            "feedback": EmailTemplate(
                name="feedback",
                subject="Request for Feedback - {topic}",
                body="""Dear Professor {researcher_name},

I am currently developing a research proposal on {topic} and would greatly value your expert feedback.

Given your extensive work on {research_area}, particularly {specific_papers}, your insights would be invaluable in shaping this research direction.

{personalized_snippet}

Would you have time for a brief review? I can share a concise summary at your convenience.

Thank you for considering this request.

Best regards,
{sender_name}
{sender_affiliation}""",
                category="feedback",
                description="Request for research feedback"
            ),
            "phd_inquiry": EmailTemplate(
                name="phd_inquiry",
                subject="PhD Student Collaboration Inquiry",
                body="""Dear Professor {researcher_name},

I am interested in exploring potential collaboration opportunities with PhD students working on {research_area} under your supervision.

My research focuses on {my_research_area}, and I believe there could be valuable mutual learning opportunities, particularly given your work on {specific_papers}.

{personalized_snippet}

Would you be open to connecting me with students working in this area?

Best regards,
{sender_name}
{sender_affiliation}""",
                category="phd_inquiry",
                description="Inquiry about PhD student collaborations"
            ),
            "paper_discussion": EmailTemplate(
                name="paper_discussion",
                subject="Discussion of Your Paper: {paper_title}",
                body="""Dear Professor {researcher_name},

I recently read your paper "{paper_title}" and found it highly relevant to my research on {my_research_area}.

{personalized_snippet}

I would love to discuss {specific_aspect} further. Would you be available for a brief conversation?

Best regards,
{sender_name}
{sender_affiliation}""",
                category="general",
                description="Discuss specific paper"
            ),
            "conference_meeting": EmailTemplate(
                name="conference_meeting",
                subject="Meeting at {conference_name}",
                body="""Dear Professor {researcher_name},

I noticed you will be attending {conference_name}. I would love to connect in person to discuss our shared interests in {research_area}.

{personalized_snippet}

Would you have time for a brief meeting during the conference?

Best regards,
{sender_name}
{sender_affiliation}""",
                category="general",
                description="Schedule conference meeting"
            )
        }

        # Load custom templates if available
        if template_file.exists():
            try:
                with open(template_file, 'r') as f:
                    custom = json.load(f)
                    for name, data in custom.items():
                        default_templates[name] = EmailTemplate(**data)
            except Exception as e:
                print(f"Error loading custom templates: {e}")

        return default_templates

    def save_templates(self):
        """Save templates to JSON file"""
        template_file = self.templates_dir / "templates.json"
        templates_dict = {name: asdict(template) for name, template in self.templates.items()}

        with open(template_file, 'w') as f:
            json.dump(templates_dict, f, indent=2)

    def get_template(self, template_name: str) -> Optional[EmailTemplate]:
        """Get email template by name"""
        return self.templates.get(template_name)

    def list_templates(self) -> List[Dict]:
        """List all available templates"""
        return [
            {
                "name": template.name,
                "category": template.category,
                "description": template.description,
                "subject": template.subject
            }
            for template in self.templates.values()
        ]

    def compose_email(self, template_name: str, researcher_context: Dict,
                     sender_info: Dict, custom_fields: Dict = None) -> EmailDraft:
        """
        Compose email from template with researcher context

        Args:
            template_name: Name of template to use
            researcher_context: Dict with researcher info (name, papers, research_areas, etc.)
            sender_info: Dict with sender info (name, affiliation, research_area)
            custom_fields: Additional custom fields for template

        Returns:
            EmailDraft object
        """
        template = self.get_template(template_name)
        if not template:
            raise ValueError(f"Template '{template_name}' not found")

        # Prepare template variables
        variables = {
            "researcher_name": researcher_context.get("name", ""),
            "institution": researcher_context.get("institution", ""),
            "research_area": ", ".join(researcher_context.get("research_areas", [])),
            "sender_name": sender_info.get("name", ""),
            "sender_affiliation": sender_info.get("affiliation", ""),
            "my_research_area": sender_info.get("research_area", ""),
            "personalized_snippet": custom_fields.get("snippet", "") if custom_fields else "",
        }

        # Add specific papers if available
        papers = researcher_context.get("papers", [])
        if papers:
            variables["specific_papers"] = papers[0].get("title", "") if isinstance(papers[0], dict) else str(papers[0])
            variables["paper_title"] = variables["specific_papers"]

        # Add any custom fields
        if custom_fields:
            variables.update(custom_fields)

        # Format subject and body
        try:
            subject = template.subject.format(**variables)
            body = template.body.format(**variables)
        except KeyError as e:
            print(f"Missing template variable: {e}")
            subject = template.subject
            body = template.body

        # Get email address
        email = researcher_context.get("email", "")
        if isinstance(email, list):
            email = email[0] if email else ""

        draft = EmailDraft(
            to=email,
            subject=subject,
            body=body,
            researcher_context=researcher_context
        )

        return draft

    def create_message(self, draft: EmailDraft) -> Dict:
        """
        Create email message for Gmail API

        Args:
            draft: EmailDraft object

        Returns:
            Gmail API message dict
        """
        message = MIMEMultipart()
        message['to'] = draft.to
        message['subject'] = draft.subject

        if draft.cc:
            message['cc'] = draft.cc
        if draft.bcc:
            message['bcc'] = draft.bcc

        # Add body
        message.attach(MIMEText(draft.body, 'plain'))

        # Add attachments
        for attachment_path in draft.attachments:
            try:
                path = Path(attachment_path)
                if path.exists():
                    with open(path, 'rb') as f:
                        part = MIMEBase('application', 'octet-stream')
                        part.set_payload(f.read())
                        encoders.encode_base64(part)
                        part.add_header('Content-Disposition', f'attachment; filename={path.name}')
                        message.attach(part)
            except Exception as e:
                print(f"Error attaching file {attachment_path}: {e}")

        # Encode message
        raw_message = base64.urlsafe_b64encode(message.as_bytes()).decode('utf-8')
        return {'raw': raw_message}

    def send_email(self, draft: EmailDraft) -> Dict:
        """
        Send email via Gmail API

        Args:
            draft: EmailDraft object

        Returns:
            Gmail API response dict
        """
        if not self.service:
            if not self.authenticate():
                raise RuntimeError("Gmail authentication failed")

        try:
            message = self.create_message(draft)
            result = self.service.users().messages().send(
                userId='me',
                body=message
            ).execute()

            print(f"✓ Email sent to {draft.to} (ID: {result['id']})")
            return result

        except HttpError as error:
            print(f"Gmail API error: {error}")
            raise

    def create_draft(self, draft: EmailDraft) -> Dict:
        """
        Create draft email in Gmail

        Args:
            draft: EmailDraft object

        Returns:
            Gmail API draft response
        """
        if not self.service:
            if not self.authenticate():
                raise RuntimeError("Gmail authentication failed")

        try:
            message = self.create_message(draft)
            draft_body = {'message': message}

            result = self.service.users().drafts().create(
                userId='me',
                body=draft_body
            ).execute()

            print(f"✓ Draft created for {draft.to} (ID: {result['id']})")
            return result

        except HttpError as error:
            print(f"Gmail API error: {error}")
            raise


def setup_gmail_oauth():
    """
    Interactive setup for Gmail OAuth2 credentials

    Instructions:
    1. Go to Google Cloud Console (console.cloud.google.com)
    2. Create a new project or select existing
    3. Enable Gmail API
    4. Create OAuth 2.0 credentials (Desktop app)
    5. Download credentials.json to this directory
    """
    print("\n" + "="*60)
    print("Gmail OAuth2 Setup Instructions")
    print("="*60)
    print("\n1. Go to: https://console.cloud.google.com")
    print("2. Create/select a project")
    print("3. Enable Gmail API:")
    print("   - APIs & Services > Library")
    print("   - Search 'Gmail API' > Enable")
    print("4. Create credentials:")
    print("   - APIs & Services > Credentials")
    print("   - Create Credentials > OAuth 2.0 Client ID")
    print("   - Application type: Desktop app")
    print("5. Download credentials.json")
    print("6. Place credentials.json in:", Path(__file__).parent)
    print("\nOnce credentials.json is ready, run:")
    print("  python gmail_service.py --authenticate")
    print("="*60)


def main():
    """Example usage and setup"""
    import sys

    if "--setup" in sys.argv:
        setup_gmail_oauth()
        return

    if "--authenticate" in sys.argv or not Path("token.json").exists():
        gmail = GmailService()
        if gmail.authenticate():
            print("\n✓ Gmail authentication successful!")
            print("You can now use the Gmail API to send emails.")
        return

    # Example: Compose and send email
    gmail = GmailService()

    # Example researcher context
    researcher = {
        "name": "Jane Smith",
        "email": "jane.smith@university.edu",
        "institution": "Stanford University",
        "research_areas": ["AI in Education", "Human-Computer Interaction"],
        "papers": [{"title": "LLMs for Interactive Learning"}]
    }

    # Sender info
    sender = {
        "name": "Your Name",
        "affiliation": "Your University",
        "research_area": "Requirements Engineering Education"
    }

    # Compose email
    draft = gmail.compose_email(
        template_name="collaboration",
        researcher_context=researcher,
        sender_info=sender,
        custom_fields={
            "snippet": "I was particularly intrigued by your approach to adaptive learning systems."
        }
    )

    print("\n" + "="*60)
    print("EMAIL DRAFT")
    print("="*60)
    print(f"To: {draft.to}")
    print(f"Subject: {draft.subject}")
    print(f"\n{draft.body}")
    print("="*60)

    # Uncomment to actually send:
    # gmail.send_email(draft)

    # Or create draft:
    # gmail.create_draft(draft)


if __name__ == "__main__":
    main()
