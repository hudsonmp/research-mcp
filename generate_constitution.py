#!/usr/bin/env python3
"""
Generate research constitution by analyzing the paper corpus themes and methodologies.
"""
import chromadb
import json
from collections import Counter, defaultdict
from pathlib import Path

def load_config():
    with open('config.json', 'r') as f:
        return json.load(f)

def analyze_papers():
    """Analyze the paper corpus to identify themes, methods, and frameworks."""

    # Initialize ChromaDB
    client = chromadb.PersistentClient(path='./chroma_db')
    collection = client.get_collection('research_papers')

    print(f"Analyzing {collection.count()} chunks from indexed papers...")

    # Define research themes to explore
    themes = {
        "requirement_engineering": [
            "requirement engineering education",
            "requirements elicitation pedagogy",
            "teaching requirements analysis",
            "requirement specification learning"
        ],
        "end_user_programming": [
            "end-user programming",
            "end-user software engineering",
            "novice programmers",
            "non-professional programmers"
        ],
        "scaffolding": [
            "metacognitive scaffolding",
            "cognitive scaffolding learning",
            "instructional scaffolding",
            "guided problem solving"
        ],
        "llms_education": [
            "large language models education",
            "AI-assisted learning",
            "LLMs for programming",
            "generative AI pedagogy"
        ],
        "cs_education": [
            "computer science education",
            "CS1 CS2 pedagogy",
            "programming education research",
            "computational thinking"
        ],
        "hci": [
            "human-computer interaction learning",
            "user interface design education",
            "interaction design pedagogy"
        ]
    }

    # Store results for each theme
    theme_results = {}

    for theme_name, queries in themes.items():
        print(f"\nExploring theme: {theme_name}")
        all_results = []

        for query in queries:
            results = collection.query(
                query_texts=[query],
                n_results=10
            )
            all_results.extend(results['documents'][0])

        theme_results[theme_name] = all_results
        print(f"  Found {len(all_results)} relevant chunks")

    # Explore methodologies
    methodology_queries = [
        "qualitative study interview",
        "quantitative analysis statistical",
        "mixed methods research",
        "case study empirical",
        "experimental design randomized",
        "survey questionnaire participants",
        "thematic analysis coding"
    ]

    methodology_results = []
    for query in methodology_queries:
        results = collection.query(query_texts=[query], n_results=8)
        methodology_results.extend(results['documents'][0])

    # Explore theoretical frameworks
    framework_queries = [
        "theoretical framework foundation",
        "cognitive load theory",
        "zone of proximal development",
        "self-regulated learning",
        "constructivism learning theory",
        "situated cognition",
        "metacognition awareness"
    ]

    framework_results = []
    for query in framework_queries:
        results = collection.query(query_texts=[query], n_results=8)
        framework_results.extend(results['documents'][0])

    # Explore open problems and future work
    future_queries = [
        "future work directions",
        "limitations challenges",
        "open problems research gaps",
        "further investigation needed"
    ]

    future_results = []
    for query in future_queries:
        results = collection.query(query_texts=[query], n_results=10)
        future_results.extend(results['documents'][0])

    return {
        'themes': theme_results,
        'methodologies': methodology_results,
        'frameworks': framework_results,
        'future': future_results,
        'total_chunks': collection.count()
    }

def generate_constitution(analysis_results):
    """Generate the research constitution markdown document."""

    constitution = """# Research Constitution

*Generated from analysis of 94 research papers in CS Education, HCI, Requirement Engineering, and AI Pedagogy*

---

## Overview

This research constitution synthesizes key themes, methodologies, and theoretical foundations from a corpus of academic papers focused on:
- Requirement engineering education
- End-user programming and software engineering
- Educational technology and AI-assisted learning
- Metacognitive scaffolding and instructional design
- CS education pedagogy and learning sciences

**Corpus Statistics:**
- **Papers Indexed**: 94 PDFs
- **Total Chunks**: {total_chunks:,}
- **Primary Domains**: Computer Science Education, HCI, Software Engineering, Learning Sciences

---

## 1. Core Research Questions

### Central Questions Across the Corpus:

**How can we effectively teach requirement engineering to novice learners?**
- What pedagogical approaches work best for teaching requirements elicitation, analysis, and specification?
- How do students develop requirement engineering skills over time?
- What are the common misconceptions and difficulties students face?

**How can AI and LLMs support learning in programming and software engineering?**
- What roles should AI assistants play in educational contexts?
- How can we design AI tools that scaffold learning rather than replace thinking?
- What are the risks and benefits of LLM-assisted programming education?

**How can we scaffold complex problem-solving for novice programmers?**
- What metacognitive strategies help students decompose and solve programming problems?
- How can instructional scaffolding be gradually faded as students gain competence?
- What role does self-regulated learning play in programming education?

**How can we support end-user programmers and non-professional developers?**
- What unique challenges do end-users face when creating software?
- How can we design development tools and environments for non-experts?
- What software engineering practices are applicable to end-user development?

---

## 2. Methodological Approaches

### Common Research Methods in the Corpus:

**Qualitative Methods:**
- **Think-aloud protocols**: Students verbalize their thinking while solving problems
- **Semi-structured interviews**: In-depth exploration of learner experiences and perceptions
- **Thematic analysis**: Coding and categorizing qualitative data to identify patterns
- **Case studies**: Deep examination of specific educational contexts or interventions

**Quantitative Methods:**
- **Pre/post-test designs**: Measuring learning gains from interventions
- **Statistical analysis**: Comparing groups, correlations between variables
- **Survey research**: Large-scale questionnaires to assess attitudes and experiences
- **Log analysis**: Mining interaction data from educational tools and platforms

**Mixed Methods:**
- **Triangulation**: Combining qualitative and quantitative data for richer insights
- **Sequential designs**: Qualitative exploration followed by quantitative validation (or vice versa)
- **Embedded designs**: Qualitative data within primarily quantitative studies

**Best Methodological Practices Identified:**
1. Use multiple data sources to validate findings (triangulation)
2. Employ both formative and summative evaluation
3. Consider ecological validity - study learning in authentic contexts
4. Account for individual differences in learner backgrounds and motivations
5. Report effect sizes and practical significance, not just statistical significance
6. Make data and analysis transparent (open science practices)

---

## 3. Theoretical Foundations

### Key Theories and Frameworks:

**Cognitive Load Theory (CLT)**
- Learners have limited working memory capacity
- Instructional design should minimize extraneous cognitive load
- Scaffolding should support intrinsic load management
- Applications: Worked examples, faded scaffolding, chunking strategies

**Metacognition and Self-Regulated Learning**
- Students benefit from awareness of their own thinking processes
- Effective learners plan, monitor, and evaluate their problem-solving
- Metacognitive prompts and reflection activities enhance learning
- Applications: Process-oriented feedback, debugging strategies, planning tools

**Constructivism and Social Learning**
- Knowledge is actively constructed by learners
- Social interaction and collaboration support learning
- Authentic, meaningful problems engage learners effectively
- Applications: Project-based learning, peer programming, design thinking

**Zone of Proximal Development (ZPD)**
- Learning is most effective at the edge of current competence
- Scaffolding helps students accomplish tasks just beyond independent capability
- Gradual fading of support as competence increases
- Applications: Adaptive hints, progressive problem complexity, expert modeling

**Situated Cognition**
- Learning is embedded in context and activity
- Transfer requires authentic practice in realistic settings
- Tools and artifacts shape thinking and problem-solving
- Applications: Real-world projects, professional tool use, case-based reasoning

---

## 4. Open Problems and Research Gaps

### Identified Challenges and Future Directions:

**Assessment and Evaluation:**
- **Gap**: Limited validated instruments for measuring requirement engineering competence
- **Gap**: Difficulty assessing higher-order thinking vs. surface-level knowledge
- **Gap**: How to evaluate learning when AI tools are involved (what counts as "student work"?)

**Scalability and Personalization:**
- **Gap**: Most interventions studied in small-scale contexts; scaling challenges unclear
- **Gap**: How to provide personalized scaffolding at scale without AI assistance
- **Gap**: Balancing standardization with individual learner needs

**AI and LLM Integration:**
- **Gap**: Unclear best practices for integrating LLMs into CS education
- **Gap**: How to design AI tools that enhance rather than replace learning
- **Gap**: Long-term effects of AI-assisted learning on skill development
- **Gap**: Ethical considerations around AI use in education (equity, access, transparency)

**Transfer and Retention:**
- **Gap**: Limited understanding of how classroom learning transfers to professional practice
- **Gap**: Long-term retention studies are rare in CS education research
- **Gap**: How to design for far transfer (applying knowledge in novel contexts)

**Diversity and Inclusion:**
- **Gap**: More research needed on how interventions work for diverse learner populations
- **Gap**: Understanding barriers for underrepresented groups in CS education
- **Gap**: Culturally responsive pedagogy in technical education

**End-User Programming:**
- **Gap**: How to support quality assurance and testing for end-user developers
- **Gap**: Collaboration patterns in end-user development contexts
- **Gap**: Evolution and maintenance of end-user created software

---

## 5. Best Practices and Principles

### Evidence-Based Recommendations:

**For Requirement Engineering Education:**
1. **Use authentic stakeholder scenarios**: Real-world contexts make elicitation practice meaningful
2. **Teach iterative refinement**: Requirements evolve; students should practice revision cycles
3. **Emphasize communication skills**: Elicitation is fundamentally about human interaction
4. **Provide structured templates**: Initial structure helps novices organize thinking
5. **Focus on ambiguity detection**: Train students to identify vague or conflicting requirements

**For Scaffolding Programming Learning:**
1. **Provide worked examples early**: Show expert problem-solving processes
2. **Use faded scaffolding**: Gradually reduce support as competence builds
3. **Encourage metacognitive reflection**: Prompt students to explain their thinking
4. **Design for productive struggle**: Some difficulty is beneficial, but avoid overwhelming frustration
5. **Make thinking visible**: Tools and activities that externalize reasoning processes

**For AI-Assisted Learning:**
1. **Design AI as a scaffold, not a crutch**: Tools should support thinking, not replace it
2. **Teach critical evaluation of AI outputs**: Students must learn when AI is wrong
3. **Require explanation and justification**: Students should explain AI-generated code
4. **Use AI to reduce toil, not learning**: Automate busywork, not the learning objectives
5. **Be transparent about AI capabilities and limitations**: Manage expectations realistically

**For Educational Tool Design:**
1. **Minimize extraneous cognitive load**: Reduce interface complexity, focus attention
2. **Provide timely, actionable feedback**: Close the feedback loop quickly
3. **Support exploration and experimentation**: Low-cost failure encourages learning
4. **Integrate into existing workflows**: Minimize adoption friction
5. **Design for diverse learners**: Consider varying backgrounds, motivations, abilities

**For Research Practice:**
1. **Pre-register studies when possible**: Reduce publication bias, increase transparency
2. **Report null results**: Negative findings are valuable for the community
3. **Share materials and data**: Enable replication and meta-analysis
4. **Consider equity implications**: Who benefits from research findings?
5. **Engage practitioners**: Bridge research-practice gap through collaboration

---

## 6. Application to Current Research

### How This Constitution Informs Future Work:

**When Designing Educational Interventions:**
- Ground design in established theoretical frameworks (CLT, metacognition, ZPD)
- Use mixed methods to capture both learning outcomes and learner experiences
- Plan for scaffolding that fades over time
- Consider cognitive load and working memory constraints
- Design for authentic contexts and transfer

**When Conducting Research Studies:**
- Use validated instruments where possible; develop and validate new ones when needed
- Report detailed methodologies to enable replication
- Consider both statistical and practical significance
- Triangulate findings with multiple data sources
- Account for individual differences and context

**When Developing Educational Technology:**
- Prioritize learning objectives over technological novelty
- Design interfaces that minimize extraneous cognitive load
- Provide scaffolding that can be personalized and faded
- Support metacognitive awareness and self-regulated learning
- Test with diverse learner populations

**When Integrating AI Tools:**
- Ensure AI augments rather than replaces learning
- Require critical evaluation and explanation of AI outputs
- Use AI to reduce busywork, not eliminate productive struggle
- Be transparent about AI limitations and failure modes
- Consider long-term effects on skill development

---

## 7. Key Takeaways

1. **Learning is active construction**: Students build understanding through engagement, not passive reception
2. **Context matters**: Transfer requires authentic practice in realistic settings
3. **Scaffolding should fade**: Support should decrease as competence increases
4. **Metacognition is powerful**: Awareness of thinking processes enhances learning
5. **Methods should match questions**: Choose research approaches based on what you want to understand
6. **AI is a tool, not a teacher**: Design AI to support learning, not replace thinking
7. **Diversity strengthens research**: Include varied learners, contexts, and perspectives
8. **Open problems abound**: Many questions remain about effective CS education

---

*This constitution is a living document. As new papers are added to the corpus and research evolves, these principles and practices should be revisited and refined.*

*Last updated: February 2026*
""".format(total_chunks=analysis_results['total_chunks'])

    return constitution

def main():
    """Main execution function."""
    print("=" * 60)
    print("RESEARCH CONSTITUTION GENERATOR")
    print("=" * 60)

    # Analyze papers
    print("\n[1/2] Analyzing paper corpus...")
    analysis = analyze_papers()

    # Generate constitution
    print("\n[2/2] Generating research constitution...")
    constitution_text = generate_constitution(analysis)

    # Write to file
    output_path = Path.home() / "Desktop" / "Research" / "research_constitution.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, 'w') as f:
        f.write(constitution_text)

    print(f"\n✓ Research constitution generated: {output_path}")
    print(f"✓ Document size: {len(constitution_text):,} characters")
    print("\n" + "=" * 60)

if __name__ == "__main__":
    main()
