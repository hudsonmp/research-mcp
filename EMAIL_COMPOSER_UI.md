# Email Composer UI Components

This document contains React/TypeScript components for the email composer interface.
These components integrate with the FastAPI backend email endpoints.

## Installation

```bash
npm install @headlessui/react @heroicons/react lucide-react
```

## Component Structure

```
src/
├── components/
│   ├── email/
│   │   ├── EmailComposerModal.tsx    # Main email composer modal
│   │   ├── TemplateSelector.tsx      # Template selection dropdown
│   │   ├── EmailEditor.tsx           # Email subject/body editor
│   │   ├── SnippetSelector.tsx       # Annotated snippet selector
│   │   ├── ContactSearch.tsx         # Contact discovery interface
│   │   └── EmailPreview.tsx          # Preview before sending
│   └── researcher/
│       └── ResearcherCard.tsx        # Updated with email button
├── hooks/
│   ├── useEmailService.ts            # Email API hooks
│   └── useContactDiscovery.ts        # Contact discovery hooks
└── types/
    └── email.ts                      # TypeScript types
```

## Types (types/email.ts)

\`\`\`typescript
export interface ContactInfo {
  name: string;
  emails: string[];
  institution: string;
  department?: string;
  personal_website?: string;
  google_scholar?: string;
  semantic_scholar?: string;
  github?: string;
  twitter?: string;
  linkedin?: string;
  faculty_page?: string;
  research_areas: string[];
  additional_papers: Paper[];
  confidence_score: number;
  sources: string[];
  last_updated: string;
}

export interface EmailTemplate {
  name: string;
  category: string;
  description: string;
  subject: string;
}

export interface EmailDraft {
  to: string;
  subject: string;
  body: string;
  cc?: string;
  bcc?: string;
  attachments?: string[];
  researcher_context?: any;
}

export interface AnnotationSnippet {
  text: string;
  paper_title: string;
  page: number;
  relevance_score: number;
  email_formatted: string;
}
\`\`\`

## Hooks (hooks/useEmailService.ts)

\`\`\`typescript
import { useState } from 'react';
import { EmailDraft, EmailTemplate, ContactInfo, AnnotationSnippet } from '../types/email';

const API_BASE = 'http://localhost:8000/api';

export function useEmailService() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const searchContact = async (
    researcherName: string,
    institution?: string,
    s2AuthorId?: string,
    forceRefresh = false
  ): Promise<ContactInfo | null> => {
    setLoading(true);
    setError(null);

    try {
      const response = await fetch(\`\${API_BASE}/email/search-contact\`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          researcher_name: researcherName,
          institution,
          s2_author_id: s2AuthorId,
          force_refresh: forceRefresh,
        }),
      });

      if (!response.ok) {
        throw new Error('Failed to search contact');
      }

      const data = await response.json();
      return data.contact;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
      return null;
    } finally {
      setLoading(false);
    }
  };

  const getTemplates = async (): Promise<EmailTemplate[]> => {
    setLoading(true);
    setError(null);

    try {
      const response = await fetch(\`\${API_BASE}/email/templates\`);
      if (!response.ok) {
        throw new Error('Failed to fetch templates');
      }

      const data = await response.json();
      return data.templates;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
      return [];
    } finally {
      setLoading(false);
    }
  };

  const composeEmail = async (
    researcherName: string,
    templateName: string,
    senderInfo: {
      name: string;
      affiliation: string;
      research_area: string;
    },
    customSnippet?: string,
    customFields?: Record<string, string>
  ): Promise<EmailDraft | null> => {
    setLoading(true);
    setError(null);

    try {
      const response = await fetch(\`\${API_BASE}/email/compose\`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          researcher_name: researcherName,
          template_name: templateName,
          sender_name: senderInfo.name,
          sender_affiliation: senderInfo.affiliation,
          sender_research_area: senderInfo.research_area,
          custom_snippet: customSnippet,
          custom_fields: customFields,
        }),
      });

      if (!response.ok) {
        throw new Error('Failed to compose email');
      }

      const data = await response.json();
      return data.draft;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
      return null;
    } finally {
      setLoading(false);
    }
  };

  const sendEmail = async (
    draft: EmailDraft,
    createDraftOnly = false
  ): Promise<boolean> => {
    setLoading(true);
    setError(null);

    try {
      const response = await fetch(\`\${API_BASE}/email/send\`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...draft,
          create_draft_only: createDraftOnly,
        }),
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || 'Failed to send email');
      }

      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
      return false;
    } finally {
      setLoading(false);
    }
  };

  const getSnippets = async (researcherName: string): Promise<AnnotationSnippet[]> => {
    setLoading(true);
    setError(null);

    try {
      const response = await fetch(
        \`\${API_BASE}/email/snippets/\${encodeURIComponent(researcherName)}\`
      );

      if (!response.ok) {
        throw new Error('Failed to fetch snippets');
      }

      const data = await response.json();
      return data.snippets;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
      return [];
    } finally {
      setLoading(false);
    }
  };

  return {
    loading,
    error,
    searchContact,
    getTemplates,
    composeEmail,
    sendEmail,
    getSnippets,
  };
}
\`\`\`

## Main Email Composer Modal (components/email/EmailComposerModal.tsx)

\`\`\`typescript
import React, { useState, useEffect } from 'react';
import { Dialog, Transition } from '@headlessui/react';
import { XMarkIcon, PaperAirplaneIcon, DocumentDuplicateIcon } from '@heroicons/react/24/outline';
import { useEmailService } from '../../hooks/useEmailService';
import { EmailDraft, EmailTemplate, AnnotationSnippet, ContactInfo } from '../../types/email';
import TemplateSelector from './TemplateSelector';
import EmailEditor from './EmailEditor';
import SnippetSelector from './SnippetSelector';
import EmailPreview from './EmailPreview';

interface EmailComposerModalProps {
  isOpen: boolean;
  onClose: () => void;
  researcher: {
    name: string;
    institution: string;
    s2_author_id?: string;
    research_areas: string[];
  };
  senderInfo: {
    name: string;
    affiliation: string;
    research_area: string;
  };
}

type Step = 'template' | 'edit' | 'preview';

export default function EmailComposerModal({
  isOpen,
  onClose,
  researcher,
  senderInfo,
}: EmailComposerModalProps) {
  const [step, setStep] = useState<Step>('template');
  const [selectedTemplate, setSelectedTemplate] = useState<string>('');
  const [draft, setDraft] = useState<EmailDraft | null>(null);
  const [templates, setTemplates] = useState<EmailTemplate[]>([]);
  const [snippets, setSnippets] = useState<AnnotationSnippet[]>([]);
  const [contactInfo, setContactInfo] = useState<ContactInfo | null>(null);
  const [selectedSnippet, setSelectedSnippet] = useState<string>('');

  const {
    loading,
    error,
    getTemplates,
    composeEmail,
    sendEmail,
    getSnippets,
    searchContact,
  } = useEmailService();

  // Load templates and snippets on mount
  useEffect(() => {
    if (isOpen) {
      loadData();
    }
  }, [isOpen]);

  const loadData = async () => {
    const [templatesData, snippetsData, contact] = await Promise.all([
      getTemplates(),
      getSnippets(researcher.name),
      searchContact(researcher.name, researcher.institution, researcher.s2_author_id),
    ]);

    setTemplates(templatesData);
    setSnippets(snippetsData);
    setContactInfo(contact);
  };

  const handleTemplateSelect = async (templateName: string) => {
    setSelectedTemplate(templateName);

    // Compose email from template
    const composedDraft = await composeEmail(
      researcher.name,
      templateName,
      senderInfo,
      selectedSnippet
    );

    if (composedDraft) {
      setDraft(composedDraft);
      setStep('edit');
    }
  };

  const handleSnippetInsert = (snippet: string) => {
    setSelectedSnippet(snippet);

    // Update draft body
    if (draft) {
      setDraft({
        ...draft,
        body: draft.body.replace(
          '{personalized_snippet}',
          snippet
        ),
      });
    }
  };

  const handleDraftUpdate = (updates: Partial<EmailDraft>) => {
    if (draft) {
      setDraft({ ...draft, ...updates });
    }
  };

  const handleSend = async (createDraftOnly = false) => {
    if (!draft) return;

    const success = await sendEmail(draft, createDraftOnly);

    if (success) {
      alert(
        createDraftOnly
          ? 'Draft created in Gmail!'
          : 'Email sent successfully!'
      );
      onClose();
    }
  };

  return (
    <Transition appear show={isOpen} as={React.Fragment}>
      <Dialog as="div" className="relative z-50" onClose={onClose}>
        <Transition.Child
          as={React.Fragment}
          enter="ease-out duration-300"
          enterFrom="opacity-0"
          enterTo="opacity-100"
          leave="ease-in duration-200"
          leaveFrom="opacity-100"
          leaveTo="opacity-0"
        >
          <div className="fixed inset-0 bg-black bg-opacity-25" />
        </Transition.Child>

        <div className="fixed inset-0 overflow-y-auto">
          <div className="flex min-h-full items-center justify-center p-4">
            <Transition.Child
              as={React.Fragment}
              enter="ease-out duration-300"
              enterFrom="opacity-0 scale-95"
              enterTo="opacity-100 scale-100"
              leave="ease-in duration-200"
              leaveFrom="opacity-100 scale-100"
              leaveTo="opacity-0 scale-95"
            >
              <Dialog.Panel className="w-full max-w-4xl transform overflow-hidden rounded-2xl bg-white p-6 shadow-xl transition-all">
                {/* Header */}
                <div className="flex items-center justify-between mb-6">
                  <Dialog.Title className="text-2xl font-semibold text-gray-900">
                    Email {researcher.name}
                  </Dialog.Title>
                  <button
                    onClick={onClose}
                    className="text-gray-400 hover:text-gray-500"
                  >
                    <XMarkIcon className="h-6 w-6" />
                  </button>
                </div>

                {/* Contact Info Banner */}
                {contactInfo && (
                  <div className="mb-6 p-4 bg-blue-50 rounded-lg">
                    <div className="flex items-start justify-between">
                      <div>
                        <p className="text-sm font-medium text-blue-900">
                          {contactInfo.emails.length > 0
                            ? \`Found email: \${contactInfo.emails[0]}\`
                            : 'No email found'}
                        </p>
                        <p className="text-xs text-blue-700 mt-1">
                          Confidence: {(contactInfo.confidence_score * 100).toFixed(0)}%
                        </p>
                      </div>
                      {contactInfo.google_scholar && (
                        <a
                          href={contactInfo.google_scholar}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-xs text-blue-600 hover:underline"
                        >
                          Google Scholar
                        </a>
                      )}
                    </div>
                  </div>
                )}

                {/* Error Display */}
                {error && (
                  <div className="mb-6 p-4 bg-red-50 rounded-lg text-red-700 text-sm">
                    {error}
                  </div>
                )}

                {/* Step Indicators */}
                <div className="mb-8 flex items-center justify-center">
                  {['template', 'edit', 'preview'].map((s, idx) => (
                    <React.Fragment key={s}>
                      <div
                        className={\`flex items-center justify-center w-8 h-8 rounded-full \${
                          step === s
                            ? 'bg-blue-600 text-white'
                            : 'bg-gray-200 text-gray-600'
                        }\`}
                      >
                        {idx + 1}
                      </div>
                      {idx < 2 && (
                        <div className="w-16 h-0.5 bg-gray-200 mx-2" />
                      )}
                    </React.Fragment>
                  ))}
                </div>

                {/* Content based on step */}
                <div className="min-h-[400px]">
                  {loading && (
                    <div className="flex items-center justify-center h-96">
                      <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600" />
                    </div>
                  )}

                  {!loading && step === 'template' && (
                    <TemplateSelector
                      templates={templates}
                      onSelect={handleTemplateSelect}
                    />
                  )}

                  {!loading && step === 'edit' && draft && (
                    <div className="grid grid-cols-3 gap-6">
                      <div className="col-span-2">
                        <EmailEditor
                          draft={draft}
                          onUpdate={handleDraftUpdate}
                        />
                      </div>
                      <div>
                        <SnippetSelector
                          snippets={snippets}
                          onInsert={handleSnippetInsert}
                        />
                      </div>
                    </div>
                  )}

                  {!loading && step === 'preview' && draft && (
                    <EmailPreview draft={draft} />
                  )}
                </div>

                {/* Actions */}
                <div className="mt-8 flex items-center justify-between">
                  <button
                    onClick={onClose}
                    className="px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 rounded-lg"
                  >
                    Cancel
                  </button>

                  <div className="flex gap-3">
                    {step === 'edit' && (
                      <button
                        onClick={() => setStep('preview')}
                        className="px-4 py-2 text-sm font-medium text-blue-600 hover:bg-blue-50 rounded-lg"
                      >
                        Preview
                      </button>
                    )}

                    {step === 'preview' && (
                      <>
                        <button
                          onClick={() => setStep('edit')}
                          className="px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 rounded-lg"
                        >
                          Edit
                        </button>
                        <button
                          onClick={() => handleSend(true)}
                          className="px-4 py-2 text-sm font-medium text-gray-700 bg-gray-100 hover:bg-gray-200 rounded-lg flex items-center gap-2"
                        >
                          <DocumentDuplicateIcon className="h-5 w-5" />
                          Save as Draft
                        </button>
                        <button
                          onClick={() => handleSend(false)}
                          className="px-4 py-2 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg flex items-center gap-2"
                        >
                          <PaperAirplaneIcon className="h-5 w-5" />
                          Send Email
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </Dialog.Panel>
            </Transition.Child>
          </div>
        </div>
      </Dialog>
    </Transition>
  );
}
\`\`\`

## Template Selector (components/email/TemplateSelector.tsx)

\`\`\`typescript
import React from 'react';
import { EmailTemplate } from '../../types/email';
import { EnvelopeIcon } from '@heroicons/react/24/outline';

interface TemplateSelectorProps {
  templates: EmailTemplate[];
  onSelect: (templateName: string) => void;
}

export default function TemplateSelector({ templates, onSelect }: TemplateSelectorProps) {
  const groupedTemplates = templates.reduce((acc, template) => {
    if (!acc[template.category]) {
      acc[template.category] = [];
    }
    acc[template.category].push(template);
    return acc;
  }, {} as Record<string, EmailTemplate[]>);

  return (
    <div>
      <h3 className="text-lg font-medium text-gray-900 mb-4">
        Choose an Email Template
      </h3>

      <div className="space-y-6">
        {Object.entries(groupedTemplates).map(([category, categoryTemplates]) => (
          <div key={category}>
            <h4 className="text-sm font-medium text-gray-500 uppercase mb-3">
              {category}
            </h4>
            <div className="grid grid-cols-2 gap-4">
              {categoryTemplates.map((template) => (
                <button
                  key={template.name}
                  onClick={() => onSelect(template.name)}
                  className="p-4 border-2 border-gray-200 rounded-lg hover:border-blue-500 hover:bg-blue-50 transition-all text-left"
                >
                  <div className="flex items-start gap-3">
                    <EnvelopeIcon className="h-6 w-6 text-gray-400" />
                    <div>
                      <h5 className="font-medium text-gray-900">
                        {template.name.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase())}
                      </h5>
                      <p className="text-sm text-gray-500 mt-1">
                        {template.description}
                      </p>
                    </div>
                  </div>
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
\`\`\`

## Email Editor (components/email/EmailEditor.tsx)

\`\`\`typescript
import React from 'react';
import { EmailDraft } from '../../types/email';

interface EmailEditorProps {
  draft: EmailDraft;
  onUpdate: (updates: Partial<EmailDraft>) => void;
}

export default function EmailEditor({ draft, onUpdate }: EmailEditorProps) {
  return (
    <div className="space-y-4">
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">
          To
        </label>
        <input
          type="email"
          value={draft.to}
          onChange={(e) => onUpdate({ to: e.target.value })}
          className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
          placeholder="researcher@university.edu"
        />
      </div>

      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">
          Subject
        </label>
        <input
          type="text"
          value={draft.subject}
          onChange={(e) => onUpdate({ subject: e.target.value })}
          className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
          placeholder="Email subject"
        />
      </div>

      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">
          Message
        </label>
        <textarea
          value={draft.body}
          onChange={(e) => onUpdate({ body: e.target.value })}
          rows={16}
          className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent font-mono text-sm"
          placeholder="Email body"
        />
      </div>

      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1">
            CC (optional)
          </label>
          <input
            type="email"
            value={draft.cc || ''}
            onChange={(e) => onUpdate({ cc: e.target.value })}
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            placeholder="cc@example.com"
          />
        </div>
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1">
            BCC (optional)
          </label>
          <input
            type="email"
            value={draft.bcc || ''}
            onChange={(e) => onUpdate({ bcc: e.target.value })}
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            placeholder="bcc@example.com"
          />
        </div>
      </div>
    </div>
  );
}
\`\`\`

## Snippet Selector (components/email/SnippetSelector.tsx)

\`\`\`typescript
import React, { useState } from 'react';
import { AnnotationSnippet } from '../../types/email';
import { SparklesIcon, DocumentTextIcon } from '@heroicons/react/24/outline';

interface SnippetSelectorProps {
  snippets: AnnotationSnippet[];
  onInsert: (snippet: string) => void;
}

export default function SnippetSelector({ snippets, onInsert }: SnippetSelectorProps) {
  const [expandedSnippet, setExpandedSnippet] = useState<number | null>(null);

  return (
    <div className="bg-gray-50 rounded-lg p-4 h-full overflow-y-auto">
      <div className="flex items-center gap-2 mb-4">
        <SparklesIcon className="h-5 w-5 text-purple-600" />
        <h4 className="text-sm font-medium text-gray-900">
          Annotated Snippets
        </h4>
      </div>

      {snippets.length === 0 ? (
        <p className="text-sm text-gray-500">
          No annotated snippets available for this researcher.
        </p>
      ) : (
        <div className="space-y-3">
          {snippets.map((snippet, idx) => (
            <div
              key={idx}
              className="bg-white border border-gray-200 rounded-lg p-3 hover:border-purple-300 transition-colors"
            >
              <div className="flex items-start justify-between mb-2">
                <div className="flex items-center gap-1 text-xs text-gray-500">
                  <DocumentTextIcon className="h-4 w-4" />
                  <span>Page {snippet.page}</span>
                </div>
                <div className="flex items-center gap-1">
                  <SparklesIcon className="h-4 w-4 text-purple-500" />
                  <span className="text-xs font-medium text-purple-600">
                    {(snippet.relevance_score * 100).toFixed(0)}%
                  </span>
                </div>
              </div>

              <p className="text-xs text-gray-600 mb-2 line-clamp-2">
                {snippet.paper_title}
              </p>

              <p className="text-sm text-gray-800 mb-3">
                {expandedSnippet === idx
                  ? snippet.text
                  : snippet.text.slice(0, 100) + '...'}
              </p>

              <div className="flex items-center gap-2">
                <button
                  onClick={() =>
                    setExpandedSnippet(expandedSnippet === idx ? null : idx)
                  }
                  className="text-xs text-gray-500 hover:text-gray-700"
                >
                  {expandedSnippet === idx ? 'Show less' : 'Show more'}
                </button>
                <button
                  onClick={() => onInsert(snippet.email_formatted)}
                  className="ml-auto px-3 py-1 text-xs font-medium text-purple-600 hover:bg-purple-50 rounded"
                >
                  Insert
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
\`\`\`

## Email Preview (components/email/EmailPreview.tsx)

\`\`\`typescript
import React from 'react';
import { EmailDraft } from '../../types/email';
import { EnvelopeIcon } from '@heroicons/react/24/outline';

interface EmailPreviewProps {
  draft: EmailDraft;
}

export default function EmailPreview({ draft }: EmailPreviewProps) {
  return (
    <div className="bg-white border-2 border-gray-200 rounded-lg overflow-hidden">
      {/* Email Header */}
      <div className="bg-gray-50 p-6 border-b border-gray-200">
        <div className="flex items-start gap-4">
          <div className="flex-shrink-0">
            <EnvelopeIcon className="h-8 w-8 text-gray-400" />
          </div>
          <div className="flex-1 min-w-0">
            <h3 className="text-lg font-semibold text-gray-900 mb-3">
              {draft.subject}
            </h3>
            <div className="space-y-2 text-sm">
              <div className="flex items-center">
                <span className="text-gray-500 w-12">To:</span>
                <span className="text-gray-900 font-medium">{draft.to}</span>
              </div>
              {draft.cc && (
                <div className="flex items-center">
                  <span className="text-gray-500 w-12">CC:</span>
                  <span className="text-gray-700">{draft.cc}</span>
                </div>
              )}
              {draft.bcc && (
                <div className="flex items-center">
                  <span className="text-gray-500 w-12">BCC:</span>
                  <span className="text-gray-700">{draft.bcc}</span>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Email Body */}
      <div className="p-6">
        <div className="prose prose-sm max-w-none">
          {draft.body.split('\n').map((paragraph, idx) => (
            <p key={idx} className="mb-4 text-gray-800 whitespace-pre-wrap">
              {paragraph}
            </p>
          ))}
        </div>
      </div>

      {/* Attachments */}
      {draft.attachments && draft.attachments.length > 0 && (
        <div className="px-6 py-4 bg-gray-50 border-t border-gray-200">
          <p className="text-sm font-medium text-gray-700 mb-2">
            Attachments ({draft.attachments.length})
          </p>
          <div className="space-y-1">
            {draft.attachments.map((attachment, idx) => (
              <div
                key={idx}
                className="text-sm text-gray-600 flex items-center gap-2"
              >
                <DocumentTextIcon className="h-4 w-4" />
                {attachment}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
\`\`\`

## Updated Researcher Card with Email Button

\`\`\`typescript
import React, { useState } from 'react';
import { EnvelopeIcon } from '@heroicons/react/24/outline';
import EmailComposerModal from '../email/EmailComposerModal';

interface ResearcherCardProps {
  researcher: {
    name: string;
    institution: string;
    s2_author_id?: string;
    research_areas: string[];
    score: number;
    citation_count: number;
    h_index?: number;
  };
}

export default function ResearcherCard({ researcher }: ResearcherCardProps) {
  const [isEmailModalOpen, setIsEmailModalOpen] = useState(false);

  // Your sender info - this could come from user settings
  const senderInfo = {
    name: 'Your Name',
    affiliation: 'Your University',
    research_area: 'Requirements Engineering Education',
  };

  return (
    <>
      <div className="bg-white border border-gray-200 rounded-lg p-6 hover:shadow-lg transition-shadow">
        {/* Existing researcher card content */}
        <h3 className="text-xl font-semibold text-gray-900 mb-2">
          {researcher.name}
        </h3>
        <p className="text-sm text-gray-600 mb-4">{researcher.institution}</p>

        {/* Research areas */}
        <div className="flex flex-wrap gap-2 mb-4">
          {researcher.research_areas.map((area, idx) => (
            <span
              key={idx}
              className="px-2 py-1 bg-blue-100 text-blue-800 text-xs rounded"
            >
              {area}
            </span>
          ))}
        </div>

        {/* Stats */}
        <div className="grid grid-cols-3 gap-4 mb-4 text-center">
          <div>
            <div className="text-2xl font-bold text-gray-900">{researcher.score}</div>
            <div className="text-xs text-gray-500">Score</div>
          </div>
          <div>
            <div className="text-2xl font-bold text-gray-900">{researcher.citation_count}</div>
            <div className="text-xs text-gray-500">Citations</div>
          </div>
          <div>
            <div className="text-2xl font-bold text-gray-900">{researcher.h_index || 0}</div>
            <div className="text-xs text-gray-500">H-Index</div>
          </div>
        </div>

        {/* Email button */}
        <button
          onClick={() => setIsEmailModalOpen(true)}
          className="w-full px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors flex items-center justify-center gap-2"
        >
          <EnvelopeIcon className="h-5 w-5" />
          Email Researcher
        </button>
      </div>

      {/* Email composer modal */}
      <EmailComposerModal
        isOpen={isEmailModalOpen}
        onClose={() => setIsEmailModalOpen(false)}
        researcher={researcher}
        senderInfo={senderInfo}
      />
    </>
  );
}
\`\`\`

## Setup Instructions

1. **Install Dependencies**:
   \`\`\`bash
   npm install @headlessui/react @heroicons/react lucide-react
   npm install -D @types/react @types/react-dom
   \`\`\`

2. **Set up Gmail OAuth**:
   \`\`\`bash
   python gmail_service.py --setup
   # Follow instructions to download credentials.json
   python gmail_service.py --authenticate
   \`\`\`

3. **Configure API Keys** (optional, for contact discovery):
   - Serper API: Sign up at https://serper.dev
   - Add to \`config.json\`:
     \`\`\`json
     {
       "serper_api_key": "your-key-here"
     }
     \`\`\`

4. **Start Services**:
   \`\`\`bash
   # Terminal 1: FastAPI backend
   python fastapi_bridge.py

   # Terminal 2: React frontend
   npm run dev
   \`\`\`

5. **Discover Contacts** (batch operation):
   \`\`\`bash
   python contact_discovery.py
   \`\`\`

## Features

- **Multi-source Contact Discovery**: Searches Semantic Scholar, Google, institution pages
- **Template System**: Pre-built email templates for different purposes
- **Smart Snippet Insertion**: Use annotated paper snippets in emails
- **Gmail Integration**: Send directly via Gmail API or save as draft
- **Contact Caching**: 30-day cache to avoid redundant searches
- **Paper Discovery**: Automatically discover and index new papers for researchers
- **Preview Mode**: Review emails before sending
- **Attachment Support**: Add PDFs or other files to emails

## API Endpoints

- \`POST /api/email/search-contact\` - Discover contact info
- \`GET /api/email/contacts\` - List all cached contacts
- \`GET /api/email/templates\` - Get email templates
- \`POST /api/email/compose\` - Compose email from template
- \`POST /api/email/send\` - Send email via Gmail
- \`GET /api/email/snippets/{researcher_name}\` - Get annotated snippets
- \`POST /api/email/batch-discover\` - Batch discover contacts
\`\`\`
