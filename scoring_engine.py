"""
Shared scoring engine for research collaborator alignment.

Uses Anthropic prompt caching to avoid re-sending the system context
(user's research interests + tracked paper corpus) on every call.
Cache TTL = 5 minutes (ephemeral); reuse within that window is free.
"""

import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Optional

import anthropic

# ── Paths ─────────────────────────────────────────────────────────────────────

MCP_DIR = Path(__file__).parent
CITATION_DATA = MCP_DIR / "citation_data"
RECENT_PAPERS_CACHE = CITATION_DATA / "recent_papers_cache.json"
SNIPPET_LIBRARY = MCP_DIR / "snippet_library.json"
GOOGLE_DOCS_NOTES = MCP_DIR / "google_docs_notes.json"

# ── Research interest description (broader: AI augmenting human learning) ─────

RESEARCH_INTERESTS_TEXT = """\
## User's Research Domain: AI Augmenting Human Learning & Intelligence

The user is a researcher broadly interested in how AI/LLMs can augment human
learning and intelligence — not narrowly CS education, but the full landscape
of AI-powered tools that make people smarter, more capable learners, or more
effective knowledge workers. Strong alignment areas:

### HIGH PRIORITY (score 8-10)
- **AI for education broadly**: LLMs as tutors, automated feedback systems,
  intelligent scaffolding, adaptive learning, personalized instruction at scale
- **HCI for learning environments**: interface design for educational AI tools,
  student-facing AI systems, learner dashboards, classroom/lab tools powered by AI
- **LLM context & retrieval for learning**: RAG systems applied to educational
  content, prompt engineering for tutoring, context-aware educational AI,
  personalized context optimization
- **Intelligent tutoring systems (ITS)**: any domain — math, science, coding,
  writing — as long as AI/ML is the core mechanism
- **Cognitive augmentation**: AI tools that extend human memory, reasoning, or
  problem-solving (not just for formal education, but also for professionals)
- **CS/software engineering education with AI**: automated grading, mutation
  testing, debugging assistants, requirements engineering education

### MEDIUM PRIORITY (score 6-7)
- **Learning analytics & educational data mining**: ML methods to understand
  learner behavior, predict outcomes, improve instructional design
- **Human-AI collaboration**: systems where humans and AI work together to
  accomplish knowledge-intensive tasks
- **Conversational AI for knowledge work**: chatbots, agents for research
  assistance, writing support, expert knowledge retrieval
- **AI for accessibility in education**: tools making learning more accessible
  via AI (captioning, summarization, adaptive interfaces)

### LOW PRIORITY (score 4-5)
- General HCI research without AI/learning focus
- General LLM/NLP research without education or cognitive augmentation angle
- Traditional (non-AI) educational research

### NOT RELEVANT (score 0-3)
- Pure CV/robotics/systems research
- Medical/biomedical AI without learning angle
- Social media / misinformation research
- Pure theoretical ML without applications to learning
"""

# ── Load user's tracked papers as context ─────────────────────────────────────

def _load_research_context() -> str:
    """Build a representative sample of the user's tracked paper corpus."""
    lines = ["\n## User's Tracked Research Paper Corpus (representative sample)\n"]
    lines.append("These are papers from the researchers the user tracks — they "
                 "define the flavor of work they find relevant:\n")

    try:
        data = json.loads(RECENT_PAPERS_CACHE.read_text())
        papers = data.get("papers", [])
        # Only papers with abstracts, sorted by citation count
        with_abstract = [
            p for p in papers
            if p.get("abstract") and len(p.get("abstract", "")) > 80
        ]
        with_abstract.sort(key=lambda p: p.get("citationCount", 0), reverse=True)
        # Take top 40 most-cited to keep context manageable
        for p in with_abstract[:40]:
            researcher = p.get("researcher", "")
            title = p.get("title", "")
            year = p.get("year", "")
            venue = p.get("venue", "")
            abstract = (p.get("abstract") or "")[:250]
            lines.append(f"- **{title}** ({year}, {venue}) — tracked from {researcher}")
            lines.append(f"  {abstract}")
            lines.append("")
    except Exception as e:
        lines.append(f"[Could not load paper corpus: {e}]")

    # Also include user's own research notes
    try:
        notes_data = json.loads(GOOGLE_DOCS_NOTES.read_text())
        notes = notes_data.get("notes", [])
        if notes:
            lines.append("\n## User's Own Research Notes (from Google Docs)\n")
            for note in notes:
                lines.append(f"### {note.get('title', 'Note')}")
                lines.append((note.get("content", ""))[:500])
                lines.append("")
    except Exception:
        pass

    # Include user's own papers from snippet library
    try:
        snippets = json.loads(SNIPPET_LIBRARY.read_text())
        if snippets:
            lines.append("\n## User's Own Papers\n")
            for paper_key, paper_data in snippets.items():
                pdf_path = paper_data.get("pdf_path", paper_key)
                lines.append(f"- Paper: {pdf_path}")
    except Exception:
        pass

    return "\n".join(lines)


# ── Build the cacheable system prompt ────────────────────────────────────────

def build_system_prompt() -> str:
    research_context = _load_research_context()
    return f"""\
You are an expert research alignment scorer. Your job is to evaluate how well
a researcher's work aligns with a user's research interests.

{RESEARCH_INTERESTS_TEXT}

{research_context}

When scoring, pay close attention to paper abstracts — a paper titled
"LLMs for CS Education" is much more relevant than a general HCI paper
even if both are published at CHI. Favor depth of match over surface keywords.
"""


# ── API key resolution ────────────────────────────────────────────────────────

def _resolve_api_key() -> str:
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if key:
        return key

    # Search existing scripts
    try:
        result = subprocess.run(
            ["grep", "-r", "sk-ant", str(MCP_DIR), "--include=*.py",
             "--include=*.env", "--include=*.sh", "-h"],
            capture_output=True, text=True, timeout=5
        )
        for line in result.stdout.splitlines():
            m = re.search(r"sk-ant-[A-Za-z0-9\-_]+", line)
            if m:
                return m.group(0)
    except Exception:
        pass

    # Try .env
    env_path = MCP_DIR / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if "ANTHROPIC_API_KEY" in line:
                return line.split("=", 1)[1].strip().strip("\"'")

    # Try ~/.zshrc / ~/.zshenv
    for rc in [Path.home() / ".zshrc", Path.home() / ".zshenv", Path.home() / ".bash_profile"]:
        if rc.exists():
            for line in rc.read_text().splitlines():
                if "ANTHROPIC_API_KEY" in line:
                    m = re.search(r'sk-ant-[A-Za-z0-9\-_]+', line)
                    if m:
                        return m.group(0)

    raise RuntimeError("Could not find ANTHROPIC_API_KEY")


# ── Scorer class ──────────────────────────────────────────────────────────────

class AlignmentScorer:
    """
    Scores researcher alignment using Claude with prompt caching.

    The system prompt (research interests + tracked papers) is identical
    for every call and gets cached after the first call — subsequent calls
    within 5 minutes pay only for the per-candidate input tokens.
    """

    def __init__(self, model: str = "claude-haiku-4-5-20251001"):
        api_key = _resolve_api_key()
        os.environ["ANTHROPIC_API_KEY"] = api_key
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model
        self._system_prompt = build_system_prompt()
        self._cache_hits = 0
        self._cache_misses = 0

    def score(
        self,
        name: str,
        institution: str,
        role: str,
        papers: list[dict],
        retry: int = 2,
    ) -> dict:
        """
        Score alignment for one researcher.

        Returns:
            {
                "score": int (0-10),
                "reason": str,
                "why_collaborate": str,
                "top_paper_title": str,
            }
        """
        if not papers:
            return {
                "score": 0,
                "reason": "No papers available to evaluate.",
                "why_collaborate": "",
                "top_paper_title": "",
            }

        paper_lines = []
        for p in papers[:10]:
            title = p.get("title", "")
            year = p.get("year", "")
            venue = p.get("venue", "") or p.get("externalIds", {})
            abstract = (p.get("abstract") or "")[:300]
            paper_lines.append(
                f"• {title} ({year}) [{venue}]\n  {abstract}"
            )

        user_content = (
            f"Score the research alignment of **{name}** ({role.replace('_', ' ')} "
            f"at {institution}).\n\n"
            f"Their recent papers:\n" + "\n\n".join(paper_lines) +
            "\n\nRespond with JSON only:\n"
            '{"score": <0-10>, "reason": "<2-3 sentences explaining alignment>", '
            '"why_collaborate": "<1 sentence on what collaboration would look like>", '
            '"top_paper_title": "<title of their most relevant paper>"}'
        )

        for attempt in range(retry + 1):
            try:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=400,
                    # ── Prompt caching: mark system prompt as cacheable ──────
                    system=[
                        {
                            "type": "text",
                            "text": self._system_prompt,
                            "cache_control": {"type": "ephemeral"},
                        }
                    ],
                    messages=[{"role": "user", "content": user_content}],
                )

                # Track cache usage
                usage = response.usage
                if hasattr(usage, "cache_read_input_tokens") and usage.cache_read_input_tokens > 0:
                    self._cache_hits += 1
                else:
                    self._cache_misses += 1

                text = response.content[0].text.strip()
                # Strip markdown code fences if present
                text = re.sub(r"^```(?:json)?\s*", "", text)
                text = re.sub(r"\s*```$", "", text)
                result = json.loads(text)
                # Clamp score to 0-10
                result["score"] = max(0, min(10, int(result.get("score", 0))))
                return result

            except json.JSONDecodeError:
                if attempt < retry:
                    time.sleep(1)
                    continue
                return {
                    "score": 0,
                    "reason": "Scoring parse error.",
                    "why_collaborate": "",
                    "top_paper_title": "",
                }
            except Exception as e:
                if attempt < retry:
                    time.sleep(2)
                    continue
                return {
                    "score": 0,
                    "reason": f"Scoring error: {e}",
                    "why_collaborate": "",
                    "top_paper_title": "",
                }

    def cache_stats(self) -> str:
        total = self._cache_hits + self._cache_misses
        if total == 0:
            return "No calls made yet"
        pct = round(100 * self._cache_hits / total)
        return (
            f"Cache hits: {self._cache_hits}/{total} ({pct}%) — "
            f"saved ~{self._cache_hits} × system-prompt tokens"
        )


# ── Convenience function ──────────────────────────────────────────────────────

_scorer: Optional[AlignmentScorer] = None


def get_scorer(model: str = "claude-haiku-4-5-20251001") -> AlignmentScorer:
    """Return a shared scorer instance (singleton per process)."""
    global _scorer
    if _scorer is None:
        _scorer = AlignmentScorer(model=model)
    return _scorer


def score_researcher(
    name: str,
    institution: str,
    role: str,
    papers: list[dict],
) -> dict:
    """Convenience wrapper — uses shared cached scorer."""
    return get_scorer().score(name, institution, role, papers)


if __name__ == "__main__":
    # Quick test
    print("Building system prompt...")
    scorer = AlignmentScorer()
    prompt_len = len(scorer._system_prompt)
    print(f"System prompt: {prompt_len:,} chars ({prompt_len // 4:,} est. tokens)")

    print("\nTest scoring a researcher...")
    result = scorer.score(
        name="Test Researcher",
        institution="MIT",
        role="phd_student",
        papers=[
            {
                "title": "LLMs for Automated Programming Feedback in CS Courses",
                "year": 2024,
                "venue": "SIGCSE",
                "abstract": "We present a system using large language models to provide "
                            "automated, personalized feedback on student code submissions "
                            "in introductory CS courses.",
            }
        ],
    )
    print(f"Score: {result['score']}/10")
    print(f"Reason: {result['reason']}")
    print(f"\n{scorer.cache_stats()}")
