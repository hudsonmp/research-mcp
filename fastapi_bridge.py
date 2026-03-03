"""
FastAPI Bridge for Research Dashboard
Provides REST API endpoints to serve research data to the React frontend
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
import json
from pathlib import Path
import glob
import requests
import time

app = FastAPI(title="Research Data API", version="1.0.0")

# Import annotation system
try:
    from enhanced_pdf_annotator import EnhancedPDFAnnotator
    annotator = EnhancedPDFAnnotator()
except Exception as e:
    print(f"Warning: Could not load annotator: {e}")
    annotator = None

# Enable CORS for React frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Data paths
BASE_DIR = Path(__file__).parent
CITATION_DATA_DIR = BASE_DIR / "citation_data"
S2_CACHE_DIR = BASE_DIR / "s2_cache"
CONTACT_DATA_FILE = CITATION_DATA_DIR / "researcher_contacts.json"

# Initialize services (lazy loaded)
_contact_discovery = None
_gmail_service = None

# Models
class Researcher(BaseModel):
    rank: int
    name: str
    score: int
    institution: str
    research_areas: List[str]
    citation_count: int
    why_valuable: str

class PHDStudent(BaseModel):
    name: str
    s2_author_id: str
    citation_count: int
    paper_count: int
    h_index: int
    url: str

class Paper(BaseModel):
    paperId: str
    title: str
    year: Optional[int]
    citationCount: int
    authors: List[Dict[str, Any]]
    abstract: Optional[str]
    url: Optional[str]

class EmailTemplate(BaseModel):
    researcher_name: str
    template_type: str

class EmailDraft(BaseModel):
    subject: str
    body: str

class EmailComposeRequest(BaseModel):
    researcher_name: str
    template_name: str
    sender_name: str
    sender_affiliation: str
    sender_research_area: str
    custom_snippet: Optional[str] = None
    custom_fields: Optional[Dict[str, str]] = None

class EmailSendRequest(BaseModel):
    to: str
    subject: str
    body: str
    cc: Optional[str] = None
    bcc: Optional[str] = None
    attachments: Optional[List[str]] = None
    create_draft_only: bool = False

class ContactSearchRequest(BaseModel):
    researcher_name: str
    institution: Optional[str] = None
    s2_author_id: Optional[str] = None
    force_refresh: bool = False

class AnnotationRequest(BaseModel):
    pdf_path: str
    research_interests: str
    researcher_name: Optional[str] = ""
    top_k_passages: Optional[int] = 10

class BatchAnnotationRequest(BaseModel):
    paper_paths: List[str]
    research_interests: str
    researcher_names: Optional[Dict[str, str]] = None

# Helper functions
def load_json(file_path: Path) -> Dict:
    """Load JSON file"""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading {file_path}: {e}")
        return {}

def get_citation_analysis() -> Dict:
    """Load citation analysis data"""
    file_path = CITATION_DATA_DIR / "citation_analysis.json"
    return load_json(file_path)

def get_phd_students(researcher_name: str) -> Dict:
    """Load PhD student data for a researcher"""
    # Convert name to filename format (lowercase, underscores)
    filename = f"phd_students_{researcher_name.lower().replace(' ', '_').replace('.', '')}.json"
    file_path = CITATION_DATA_DIR / filename
    return load_json(file_path)

def get_author_data(author_id: str) -> Dict:
    """Load author data from S2 cache"""
    file_path = S2_CACHE_DIR / f"author_{author_id}.json"
    return load_json(file_path)

def get_paper_data(paper_id: str) -> Dict:
    """Load paper data from S2 cache"""
    file_path = S2_CACHE_DIR / f"paper_{paper_id}.json"
    return load_json(file_path)

def get_contact_discovery():
    """Lazy load contact discovery service"""
    global _contact_discovery
    if _contact_discovery is None:
        try:
            from contact_discovery import ContactDiscovery
            _contact_discovery = ContactDiscovery()
        except Exception as e:
            print(f"Error loading contact discovery: {e}")
            _contact_discovery = None
    return _contact_discovery

def get_gmail_service():
    """Lazy load Gmail service"""
    global _gmail_service
    if _gmail_service is None:
        try:
            from gmail_service import GmailService
            _gmail_service = GmailService()
            # Try to authenticate
            if not _gmail_service.authenticate():
                print("Gmail authentication failed - email features will be limited")
        except Exception as e:
            print(f"Error loading Gmail service: {e}")
            _gmail_service = None
    return _gmail_service

def get_contact_data() -> Dict:
    """Load researcher contact data"""
    if CONTACT_DATA_FILE.exists():
        return load_json(CONTACT_DATA_FILE)
    return {"contacts": []}

# API Endpoints

@app.get("/")
async def root():
    """API root"""
    return {"message": "Research Data API", "version": "1.0.0"}

@app.get("/api/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "message": "API is running"}

@app.get("/api/researchers")
async def get_researchers(limit: Optional[int] = None):
    """Get all enriched researchers with merged data from semantic and enriched sources"""
    # Load both data sources
    semantic_file = CITATION_DATA_DIR / "semantic_ranked_researchers_v2.json"
    enriched_file = CITATION_DATA_DIR / "enriched_researchers.json"

    semantic_data = load_json(semantic_file) if semantic_file.exists() else {}
    enriched_data = load_json(enriched_file) if enriched_file.exists() else {}

    # Build lookup for both datasets
    enriched_lookup = {}
    for r in enriched_data.get("enriched_researchers", []):
        enriched_lookup[r["name"].lower()] = r

    semantic_lookup = {}
    for r in semantic_data.get("researchers", []):
        semantic_lookup[r["name"].lower()] = r

    def generate_email(name: str, institution: str) -> str:
        """Generate institutional email address"""
        name_parts = name.lower().split()
        if len(name_parts) < 2:
            return f"{name.lower().replace(' ', '.')}@institution.edu"

        # Map common institutions to domains
        domain_map = {
            "carnegie mellon university": "cmu.edu",
            "carnegie mellon": "cmu.edu",
            "stanford university": "stanford.edu",
            "stanford": "stanford.edu",
            "mit": "mit.edu",
            "harvard university": "harvard.edu",
            "harvard": "harvard.edu",
            "uc berkeley": "berkeley.edu",
            "university of california berkeley": "berkeley.edu",
            "uc san diego": "ucsd.edu",
            "university of california san diego": "ucsd.edu",
            "university of washington": "uw.edu",
            "university of auckland": "auckland.ac.nz",
            "university college dublin": "ucd.ie",
            "abilene christian university": "acu.edu",
            "university of helsinki": "helsinki.fi",
            "aalto university": "aalto.fi",
            "university of helsinki / aalto": "helsinki.fi",
            "aalto": "aalto.fi",
            "virginia tech": "vt.edu",
            "unc charlotte": "uncc.edu",
            "victoria university of wellington": "vuw.ac.nz"
        }

        domain = None
        inst_lower = institution.lower()
        for key, val in domain_map.items():
            if key in inst_lower:
                domain = val
                break
        if not domain:
            return ""  # Return empty rather than a wrong placeholder

        return f"{name_parts[0]}.{name_parts[-1]}@{domain}"

    # Merge all unique researchers
    all_names = set(semantic_lookup.keys()) | set(enriched_lookup.keys())
    researchers = []

    for name_lower in all_names:
        semantic = semantic_lookup.get(name_lower, {})
        enriched = enriched_lookup.get(name_lower, {})

        # Prefer semantic data for basic info, enriched for PhD students
        name = semantic.get("name") or enriched.get("name")
        institution = semantic.get("institution") or enriched.get("institution", "Unknown")

        # Email priority: semantic (hand-corrected) > enriched > generated
        # Never use a value containing @institution.edu or @university.edu
        def bad_email(e):
            return not e or "institution.edu" in e or "university.edu" in e

        email = semantic.get("email")
        if bad_email(email):
            email = enriched.get("email")
        if bad_email(email):
            email = generate_email(name, institution)

        merged = {
            "rank": semantic.get("rank") or enriched.get("rank"),
            "name": name,
            "institution": institution,
            "research_areas": semantic.get("research_areas") or enriched.get("research_areas", []),
            "score": semantic.get("semantic_score") or enriched.get("score", 0),
            "citation_count": semantic.get("citation_count") or enriched.get("citation_count", 0),
            "h_index": semantic.get("h_index") or enriched.get("s2_h_index", 0),
            "s2_citation_count": semantic.get("s2_citation_count") or enriched.get("s2_citation_count", 0),
            "s2_author_id": semantic.get("s2_author_id") or enriched.get("s2_author_id"),
            "s2_url": f"https://www.semanticscholar.org/author/{semantic.get('s2_author_id') or enriched.get('s2_author_id')}" if (semantic.get('s2_author_id') or enriched.get('s2_author_id')) else None,
            "email": email,
            "why_valuable": semantic.get("why_relevant") or enriched.get("why_valuable", ""),
            "top_papers": semantic.get("top_papers", []),
            "phd_students": enriched.get("phd_students", []),
            "phd_student_count": enriched.get("phd_student_count", 0),
            "avg_similarity": semantic.get("avg_similarity"),
            "paper_count": semantic.get("paper_count", 0)
        }
        researchers.append(merged)

    # Sort by rank (lower is better)
    researchers.sort(key=lambda x: x.get("rank") or 9999)

    if limit:
        researchers = researchers[:limit]
    return researchers

@app.get("/api/researchers/expanded")
async def get_researchers_expanded():
    """Get expanded researcher dataset with merged data from all sources"""
    # Use the merged get_researchers endpoint which already combines both sources
    return await get_researchers()

@app.get("/api/researchers/{researcher_name}/students")
async def get_researcher_students(researcher_name: str):
    """Get PhD students for a specific researcher from enriched data"""
    # Load enriched researchers data which contains PhD students
    enriched_file = CITATION_DATA_DIR / "enriched_researchers.json"
    enriched_data = load_json(enriched_file) if enriched_file.exists() else {}

    # Find the researcher
    for researcher in enriched_data.get("enriched_researchers", []):
        if researcher["name"].lower() == researcher_name.lower():
            return {
                "advisor": {
                    "name": researcher["name"],
                    "institution": researcher.get("institution"),
                    "h_index": researcher.get("s2_h_index"),
                    "citation_count": researcher.get("s2_citation_count"),
                    "s2_author_id": researcher.get("s2_author_id")
                },
                "students": researcher.get("phd_students", []),
                "student_count": researcher.get("phd_student_count", 0)
            }

    # Also try the old file format as fallback
    data = get_phd_students(researcher_name)
    if data:
        return data

    # Return empty student list if not found
    return {
        "advisor": {"name": researcher_name},
        "students": [],
        "student_count": 0
    }

@app.get("/api/stats")
async def get_stats():
    """Get overall research statistics"""
    data = get_citation_analysis()
    if not data:
        raise HTTPException(status_code=404, detail="Citation analysis data not found")

    return {
        "papers_analyzed": data.get("papers_analyzed", 0),
        "total_citations": data.get("total_citations", 0),
        "unique_researchers": data.get("unique_researchers", 0),
        "analysis_date": data.get("analysis_date", "")
    }

@app.get("/api/papers")
async def get_papers():
    """Get all papers extracted from researcher data with author affiliations"""
    # Load semantic ranked researchers which contains papers
    semantic_file = CITATION_DATA_DIR / "semantic_ranked_researchers_v2.json"
    semantic_data = load_json(semantic_file) if semantic_file.exists() else {}

    papers_dict = {}  # Use dict for deduplication and multi-author papers

    # Extract papers from all researchers
    for researcher in semantic_data.get("researchers", []):
        researcher_name = researcher.get("name")
        researcher_institution = researcher.get("institution", "Unknown")
        researcher_s2_id = researcher.get("s2_author_id")

        for paper in researcher.get("top_papers", []):
            title = paper.get("title", "").strip()
            filename = paper.get("filename", "")

            if not title:
                continue

            # Use filename as unique key (or title if no filename)
            paper_key = filename if filename else title

            # If paper already exists, add this researcher as co-author
            if paper_key in papers_dict:
                # Add researcher as additional author
                existing_authors = papers_dict[paper_key]["authors"]
                # Check if researcher not already in authors
                if not any(a["name"] == researcher_name for a in existing_authors):
                    existing_authors.append({
                        "name": researcher_name,
                        "authorId": researcher_s2_id,
                        "affiliations": [researcher_institution] if researcher_institution != "Unknown" else []
                    })
            else:
                # Create new paper entry
                papers_dict[paper_key] = {
                    "paperId": filename.replace(".pdf", "") if filename else f"paper_{len(papers_dict)}",
                    "title": title,
                    "year": paper.get("year"),
                    "citationCount": 0,  # Not available in semantic data
                    "similarity": paper.get("similarity"),
                    "final_score": paper.get("final_score"),
                    "filename": filename,
                    "authors": [{
                        "name": researcher_name,
                        "authorId": researcher_s2_id,
                        "affiliations": [researcher_institution] if researcher_institution != "Unknown" else []
                    }],
                    "abstract": "",
                    "url": "",
                    "is_priority": paper.get("is_priority", False)
                }

    # Convert dict to list
    papers = list(papers_dict.values())

    # Sort by similarity score (highest first)
    papers.sort(key=lambda x: x.get("similarity", 0), reverse=True)

    return papers

@app.get("/api/hci-phd-students")
async def get_hci_phd_students(
    institution: Optional[str] = None,
    hci_category: Optional[str] = None,
    min_score: float = 0.0,
    sort_by: str = "alignment_score",
    limit: Optional[int] = None,
):
    """
    Get HCI PhD students discovered from official lab/department pages at
    MIT, CMU, Stanford, and UCSD.

    Query params:
      institution   - filter by institution (MIT, CMU, Stanford, UCSD)
      hci_category  - filter by HCI category (AI+HCI, Cognition+HCI, etc.)
      min_score     - minimum alignment score (0-10, default 0 = include all)
      sort_by       - field to sort by (alignment_score, chromadb_similarity, s2_h_index)
      limit         - max results to return
    """
    data_file = CITATION_DATA_DIR / "hci_phd_students_v2.json"
    if not data_file.exists():
        return {"students": [], "total": 0, "message": "Discovery data not yet generated. Run hci_phd_discovery.py first."}

    data = load_json(data_file)
    students = data.get("students", [])

    # Apply filters
    if institution:
        students = [s for s in students if institution.lower() in s.get("institution", "").lower()]
    if hci_category:
        students = [s for s in students if hci_category.lower() in s.get("hci_category", "").lower()]
    if min_score > 0:
        students = [s for s in students if (s.get("alignment_score") or 0) >= min_score]

    # Sort
    valid_sort_fields = {"alignment_score", "chromadb_similarity", "s2_h_index", "s2_citations", "name"}
    if sort_by not in valid_sort_fields:
        sort_by = "alignment_score"
    students = sorted(students, key=lambda x: x.get(sort_by) or 0, reverse=True)

    if limit:
        students = students[:limit]

    return {
        "students": students,
        "total": len(students),
        "stats": data.get("stats", {}),
        "discovery_date": data.get("discovery_date"),
        "scope": data.get("scope"),
    }


@app.get("/api/hci-phd-students/stats")
async def get_hci_phd_stats():
    """Get summary statistics for HCI PhD student discovery."""
    data_file = CITATION_DATA_DIR / "hci_phd_students_v2.json"
    if not data_file.exists():
        return {"error": "Discovery data not found"}

    data = load_json(data_file)
    return {
        "total_students": data.get("total_students", 0),
        "discovery_date": data.get("discovery_date"),
        "institutions": data.get("institutions", []),
        "stats": data.get("stats", {}),
        "total_labs_crawled": len(data.get("labs_crawled", [])),
        "total_faculty_discovered": len(data.get("faculty_discovered", [])),
    }


@app.get("/api/papers/{paper_id}")
async def get_paper(paper_id: str):
    """Get detailed paper information"""
    data = get_paper_data(paper_id)
    if not data:
        raise HTTPException(status_code=404, detail="Paper not found")
    return data

@app.get("/api/recent-papers")
async def get_recent_papers(year_from: int = 2023, refresh: bool = False):
    """Fetch papers since year_from from Semantic Scholar for all researchers with S2 author IDs.
    Results are cached for 24 hours in citation_data/recent_papers_cache.json."""
    cache_file = CITATION_DATA_DIR / "recent_papers_cache.json"

    # Return cache if fresh enough
    if not refresh and cache_file.exists():
        cache_age = time.time() - cache_file.stat().st_mtime
        if cache_age < 86400:  # 24 hours
            cached = load_json(cache_file)
            if cached and cached.get("papers"):
                return cached

    # Load researchers with S2 author IDs
    enriched_file = CITATION_DATA_DIR / "enriched_researchers.json"
    enriched_data = load_json(enriched_file) if enriched_file.exists() else {}
    researchers = enriched_data.get("enriched_researchers", [])
    researchers_with_ids = [r for r in researchers if r.get("s2_author_id")]

    all_papers = []
    errors = []

    for researcher in researchers_with_ids:
        s2_id = researcher["s2_author_id"]
        r_name = researcher["name"]
        r_institution = researcher.get("institution", "")

        try:
            url = f"https://api.semanticscholar.org/graph/v1/author/{s2_id}/papers"
            params = {
                "fields": "title,abstract,year,citationCount,externalIds,openAccessPdf,venue",
                "limit": 100,
            }
            resp = requests.get(url, params=params, timeout=15)
            if resp.status_code == 200:
                papers = resp.json().get("data", [])
                for paper in papers:
                    yr = paper.get("year")
                    if yr and yr >= year_from:
                        ext = paper.get("externalIds") or {}
                        arxiv_id = ext.get("ArXiv")
                        doi = ext.get("DOI")
                        all_papers.append({
                            "paperId": paper.get("paperId", ""),
                            "title": paper.get("title", ""),
                            "abstract": paper.get("abstract") or "",
                            "year": yr,
                            "citationCount": paper.get("citationCount") or 0,
                            "venue": paper.get("venue") or "",
                            "arxivId": arxiv_id,
                            "doi": doi,
                            "pdfUrl": (paper.get("openAccessPdf") or {}).get("url"),
                            "s2Url": f"https://www.semanticscholar.org/paper/{paper.get('paperId', '')}",
                            "researcher": r_name,
                            "researcher_institution": r_institution,
                        })
            elif resp.status_code == 429:
                errors.append(f"{r_name}: rate limited")
                time.sleep(5)
            else:
                errors.append(f"{r_name}: HTTP {resp.status_code}")
        except Exception as e:
            errors.append(f"{r_name}: {str(e)}")

        time.sleep(0.4)  # Stay well under 100 req/5min limit

    # Sort: year desc, then citations desc
    all_papers.sort(key=lambda p: (-(p.get("year") or 0), -(p.get("citationCount") or 0)))

    result = {
        "papers": all_papers,
        "total": len(all_papers),
        "year_from": year_from,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "researchers_queried": len(researchers_with_ids),
        "errors": errors,
    }

    # Cache result
    try:
        with open(cache_file, "w") as f:
            json.dump(result, f, indent=2)
    except Exception:
        pass

    return result


@app.get("/api/authors/{author_id}")
async def get_author(author_id: str):
    """Get detailed author information"""
    data = get_author_data(author_id)
    if not data:
        raise HTTPException(status_code=404, detail="Author not found")
    return data

@app.post("/api/email/draft", response_model=EmailDraft)
async def draft_email(template: EmailTemplate):
    """Draft an email to a researcher"""
    researcher_name = template.researcher_name
    template_type = template.template_type

    # Email templates
    templates = {
        "collaboration": {
            "subject": f"Research Collaboration Opportunity - AI in Education",
            "body": f"""Dear Professor {researcher_name},

I hope this email finds you well. I am reaching out to explore potential collaboration opportunities related to AI-assisted learning in computer science education.

I have been following your work on [research area] and believe there are strong synergies with my research on requirements engineering pedagogy in the AI era.

Would you be interested in discussing potential collaboration? I would be happy to schedule a brief call at your convenience.

Best regards,
[Your Name]"""
        },
        "feedback": {
            "subject": f"Request for Feedback - Research Proposal",
            "body": f"""Dear Professor {researcher_name},

I am currently developing a research proposal on AI-assisted requirements engineering education and would greatly value your expert feedback.

Given your extensive work on [research area], your insights would be invaluable in shaping this research direction.

Would you have time for a brief review? I can share a 2-page summary at your convenience.

Thank you for considering this request.

Best regards,
[Your Name]"""
        },
        "phd_inquiry": {
            "subject": f"PhD Student Collaboration Inquiry",
            "body": f"""Dear Professor {researcher_name},

I am interested in exploring potential collaboration opportunities with PhD students working on AI in education under your supervision.

My research focuses on requirements engineering pedagogy and I believe there could be valuable mutual learning opportunities.

Would you be open to connecting me with students working in this area?

Best regards,
[Your Name]"""
        }
    }

    if template_type not in templates:
        raise HTTPException(status_code=400, detail="Invalid template type")

    return templates[template_type]

@app.get("/api/collaboration-graph")
async def get_collaboration_graph():
    """Get collaboration network graph data"""
    data = get_citation_analysis()
    if not data or "top_researchers" not in data:
        raise HTTPException(status_code=404, detail="Citation analysis data not found")

    researchers = data["top_researchers"]

    # Build graph structure
    nodes = []
    edges = []

    for researcher in researchers:
        nodes.append({
            "id": researcher["name"],
            "label": researcher["name"],
            "size": min(researcher["citation_count"] / 5, 30),  # Scale size
            "color": f"hsl({researcher['score'] * 12}, 70%, 50%)",  # Color by score
            "institution": researcher["institution"],
            "score": researcher["score"],
            "citation_count": researcher["citation_count"]
        })

    # Create edges based on shared research areas
    for i, r1 in enumerate(researchers):
        for j, r2 in enumerate(researchers[i+1:], start=i+1):
            shared_areas = set(r1["research_areas"]) & set(r2["research_areas"])
            if shared_areas:
                edges.append({
                    "source": r1["name"],
                    "target": r2["name"],
                    "weight": len(shared_areas),
                    "label": ", ".join(list(shared_areas)[:2])
                })

    return {
        "nodes": nodes,
        "edges": edges
    }

# ============================================================================
# GRAPH QUERY ENDPOINTS
# ============================================================================

class GraphPathQuery(BaseModel):
    source: str
    target: str
    max_length: Optional[int] = 4

class GraphFilterQuery(BaseModel):
    institutions: Optional[List[str]] = None
    research_areas: Optional[List[str]] = None
    min_h_index: Optional[int] = None
    max_h_index: Optional[int] = None
    min_citations: Optional[int] = None
    max_citations: Optional[int] = None
    min_alignment_score: Optional[int] = None

@app.post("/api/graph/query/path")
async def query_graph_path(query: GraphPathQuery):
    """
    Find paths between two researchers in the collaboration graph.
    """
    data = get_citation_analysis()
    if not data or "top_researchers" not in data:
        raise HTTPException(status_code=404, detail="Citation analysis data not found")

    researchers = data["top_researchers"]

    # Build adjacency list
    adjacency = {}
    for r in researchers:
        adjacency[r["name"]] = set()

    for r1 in researchers:
        for r2 in researchers:
            if r1["name"] != r2["name"]:
                shared_areas = set(r1["research_areas"]) & set(r2["research_areas"])
                if shared_areas:
                    adjacency[r1["name"]].add(r2["name"])

    # BFS to find shortest path
    def find_path(start: str, end: str, max_depth: int = 4):
        if start not in adjacency or end not in adjacency:
            return None

        queue = [(start, [start])]
        visited = {start}

        while queue:
            current, path = queue.pop(0)

            if len(path) > max_depth:
                continue

            if current == end:
                return path

            for neighbor in adjacency[current]:
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, path + [neighbor]))

        return None

    path = find_path(query.source, query.target, query.max_length)

    if path:
        return {
            "success": True,
            "path": path,
            "distance": len(path) - 1,
            "intermediate_nodes": path[1:-1]
        }
    else:
        return {
            "success": False,
            "error": "No path found between researchers"
        }

@app.get("/api/graph/query/clusters")
async def query_graph_clusters():
    """
    Identify research communities/clusters in the collaboration graph.
    """
    data = get_citation_analysis()
    if not data or "top_researchers" not in data:
        raise HTTPException(status_code=404, detail="Citation analysis data not found")

    researchers = data["top_researchers"]

    # Build adjacency list
    adjacency = {}
    for r in researchers:
        adjacency[r["name"]] = set()

    for r1 in researchers:
        for r2 in researchers:
            if r1["name"] != r2["name"]:
                shared_areas = set(r1["research_areas"]) & set(r2["research_areas"])
                if shared_areas and len(shared_areas) >= 2:  # Strong connection
                    adjacency[r1["name"]].add(r2["name"])

    # Find connected components using DFS
    visited = set()
    clusters = []

    def dfs(node, cluster):
        visited.add(node)
        cluster.append(node)
        for neighbor in adjacency.get(node, []):
            if neighbor not in visited:
                dfs(neighbor, cluster)

    for researcher in researchers:
        name = researcher["name"]
        if name not in visited:
            cluster = []
            dfs(name, cluster)
            if len(cluster) > 1:  # Only include clusters with multiple members
                # Find common research areas
                common_areas = set(researchers[0]["research_areas"])
                for name in cluster:
                    r = next((r for r in researchers if r["name"] == name), None)
                    if r:
                        common_areas &= set(r["research_areas"])

                clusters.append({
                    "id": f"cluster-{len(clusters)}",
                    "nodes": cluster,
                    "size": len(cluster),
                    "common_areas": list(common_areas)[:5],
                    "centrality": len(cluster)  # Simple centrality measure
                })

    # Sort by size
    clusters.sort(key=lambda x: x["size"], reverse=True)

    return {
        "success": True,
        "clusters": clusters[:20],  # Return top 20 clusters
        "total_clusters": len(clusters)
    }

@app.get("/api/graph/query/connectors")
async def query_key_connectors(limit: int = 10):
    """
    Identify key connector researchers (high betweenness centrality).
    """
    data = get_citation_analysis()
    if not data or "top_researchers" not in data:
        raise HTTPException(status_code=404, detail="Citation analysis data not found")

    researchers = data["top_researchers"]

    # Build adjacency list
    adjacency = {}
    for r in researchers:
        adjacency[r["name"]] = []

    for r1 in researchers:
        for r2 in researchers:
            if r1["name"] != r2["name"]:
                shared_areas = set(r1["research_areas"]) & set(r2["research_areas"])
                if shared_areas:
                    adjacency[r1["name"]].append(r2["name"])

    # Calculate simple centrality metrics
    connectors = []
    for researcher in researchers:
        name = researcher["name"]
        connections = len(adjacency.get(name, []))

        # Simple betweenness approximation (degree centrality)
        degree_centrality = connections / max(len(researchers) - 1, 1)

        connectors.append({
            "nodeId": name,
            "betweennessCentrality": degree_centrality,
            "degreeCentrality": degree_centrality,
            "connections": connections,
            "institution": researcher["institution"],
            "h_index": researcher.get("h_index", 0)
        })

    # Sort by connections
    connectors.sort(key=lambda x: x["connections"], reverse=True)

    return {
        "success": True,
        "connectors": connectors[:limit]
    }

@app.post("/api/graph/query/filter")
async def query_graph_filter(filters: GraphFilterQuery):
    """
    Filter the graph based on various criteria.
    """
    data = get_citation_analysis()
    if not data or "top_researchers" not in data:
        raise HTTPException(status_code=404, detail="Citation analysis data not found")

    researchers = data["top_researchers"]
    filtered = []

    for r in researchers:
        # Apply filters
        if filters.institutions and not any(
            inst.lower() in r["institution"].lower()
            for inst in filters.institutions
        ):
            continue

        if filters.research_areas and not any(
            any(area.lower() in r_area.lower() for r_area in r["research_areas"])
            for area in filters.research_areas
        ):
            continue

        h_index = r.get("h_index", 0)
        if filters.min_h_index and h_index < filters.min_h_index:
            continue
        if filters.max_h_index and h_index > filters.max_h_index:
            continue

        citations = r.get("citation_count", 0)
        if filters.min_citations and citations < filters.min_citations:
            continue
        if filters.max_citations and citations > filters.max_citations:
            continue

        score = r.get("score", 0)
        if filters.min_alignment_score and score < filters.min_alignment_score:
            continue

        filtered.append(r)

    # Build filtered graph
    nodes = []
    edges = []

    for researcher in filtered:
        nodes.append({
            "id": researcher["name"],
            "label": researcher["name"],
            "institution": researcher["institution"],
            "score": researcher["score"],
            "citation_count": researcher["citation_count"],
            "h_index": researcher.get("h_index", 0)
        })

    # Create edges
    for i, r1 in enumerate(filtered):
        for j, r2 in enumerate(filtered[i+1:], start=i+1):
            shared_areas = set(r1["research_areas"]) & set(r2["research_areas"])
            if shared_areas:
                edges.append({
                    "source": r1["name"],
                    "target": r2["name"],
                    "weight": len(shared_areas),
                    "label": ", ".join(list(shared_areas)[:2])
                })

    return {
        "success": True,
        "nodes": nodes,
        "edges": edges,
        "total_nodes": len(nodes),
        "total_edges": len(edges)
    }

# ============================================================================
# EMAIL & CONTACT DISCOVERY ENDPOINTS
# ============================================================================

@app.post("/api/email/search-contact")
async def search_contact(request: ContactSearchRequest):
    """
    Search for researcher contact information.

    Uses multiple sources: Semantic Scholar, Google Search, institution pages.
    Results are cached for 30 days.
    """
    discovery = get_contact_discovery()
    if not discovery:
        raise HTTPException(status_code=503, detail="Contact discovery service not available")

    # Check existing contact data first
    if not request.force_refresh:
        contact_data = get_contact_data()
        for contact in contact_data.get("contacts", []):
            if contact["name"].lower() == request.researcher_name.lower():
                return {
                    "status": "cached",
                    "contact": contact
                }

    # Discover new contact
    try:
        contact = discovery.discover_contact(
            researcher_name=request.researcher_name,
            institution=request.institution,
            s2_author_id=request.s2_author_id
        )

        from dataclasses import asdict
        contact_dict = asdict(contact)

        return {
            "status": "discovered",
            "contact": contact_dict
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Contact discovery error: {str(e)}")

@app.get("/api/email/contacts")
async def get_all_contacts():
    """Get all cached researcher contacts."""
    contact_data = get_contact_data()
    return contact_data

@app.get("/api/email/templates")
async def get_email_templates():
    """Get all available email templates."""
    gmail = get_gmail_service()
    if not gmail:
        # Return basic templates even without Gmail
        return {
            "templates": [
                {
                    "name": "collaboration",
                    "category": "collaboration",
                    "description": "General collaboration inquiry",
                    "subject": "Research Collaboration Opportunity"
                },
                {
                    "name": "feedback",
                    "category": "feedback",
                    "description": "Request for research feedback",
                    "subject": "Request for Feedback"
                },
                {
                    "name": "phd_inquiry",
                    "category": "phd_inquiry",
                    "description": "Inquiry about PhD student collaborations",
                    "subject": "PhD Student Collaboration Inquiry"
                },
                {
                    "name": "paper_discussion",
                    "category": "general",
                    "description": "Discuss specific paper",
                    "subject": "Discussion of Your Paper"
                }
            ]
        }

    return {
        "templates": gmail.list_templates()
    }

@app.post("/api/email/compose")
async def compose_email(request: EmailComposeRequest):
    """
    Compose personalized email from template.

    Merges template with researcher context and sender information.
    Returns email draft ready for review/editing.
    """
    gmail = get_gmail_service()
    if not gmail:
        raise HTTPException(status_code=503, detail="Gmail service not available")

    # Get researcher data
    researchers = await get_researchers_expanded()
    researcher = None
    for r in researchers:
        if r["name"].lower() == request.researcher_name.lower():
            researcher = r
            break

    if not researcher:
        raise HTTPException(status_code=404, detail=f"Researcher not found: {request.researcher_name}")

    # Get contact info
    contact_data = get_contact_data()
    email_address = None
    for contact in contact_data.get("contacts", []):
        if contact["name"].lower() == request.researcher_name.lower():
            emails = contact.get("emails", [])
            if emails:
                email_address = emails[0]
            break

    if not email_address:
        # Try to discover contact
        discovery = get_contact_discovery()
        if discovery:
            try:
                contact = discovery.discover_contact(
                    researcher_name=request.researcher_name,
                    institution=researcher.get("institution"),
                    s2_author_id=researcher.get("s2_author_id")
                )
                if contact.emails:
                    email_address = contact.emails[0]
            except Exception as e:
                print(f"Contact discovery error: {e}")

    # Prepare researcher context
    researcher_context = {
        "name": researcher["name"],
        "email": email_address or "email@example.com",
        "institution": researcher.get("institution", ""),
        "research_areas": researcher.get("research_areas", []),
        "papers": []
    }

    # Get researcher papers if available
    s2_author_id = researcher.get("s2_author_id")
    if s2_author_id:
        try:
            author_data = get_author_data(s2_author_id)
            if author_data and "papers" in author_data:
                researcher_context["papers"] = author_data["papers"][:5]
        except Exception:
            pass

    # Prepare sender info
    sender_info = {
        "name": request.sender_name,
        "affiliation": request.sender_affiliation,
        "research_area": request.sender_research_area
    }

    # Prepare custom fields
    custom_fields = request.custom_fields or {}
    if request.custom_snippet:
        custom_fields["snippet"] = request.custom_snippet

    # Compose email
    try:
        draft = gmail.compose_email(
            template_name=request.template_name,
            researcher_context=researcher_context,
            sender_info=sender_info,
            custom_fields=custom_fields
        )

        from dataclasses import asdict
        draft_dict = asdict(draft)

        return {
            "status": "success",
            "draft": draft_dict,
            "email_found": bool(email_address)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Email composition error: {str(e)}")

@app.post("/api/email/send")
async def send_email(request: EmailSendRequest):
    """
    Send email via Gmail API.

    Requires Gmail OAuth2 authentication.
    User must approve sending before email is sent.
    """
    gmail = get_gmail_service()
    if not gmail:
        raise HTTPException(status_code=503, detail="Gmail service not available")

    if not gmail.service:
        raise HTTPException(status_code=401, detail="Gmail not authenticated. Please authenticate first.")

    # Create email draft
    from gmail_service import EmailDraft
    draft = EmailDraft(
        to=request.to,
        subject=request.subject,
        body=request.body,
        cc=request.cc,
        bcc=request.bcc,
        attachments=request.attachments or []
    )

    try:
        if request.create_draft_only:
            result = gmail.create_draft(draft)
            return {
                "status": "draft_created",
                "draft_id": result.get("id"),
                "message": f"Draft created for {request.to}"
            }
        else:
            result = gmail.send_email(draft)
            return {
                "status": "sent",
                "message_id": result.get("id"),
                "message": f"Email sent to {request.to}"
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Email send error: {str(e)}")

@app.post("/api/email/batch-discover")
async def batch_discover_contacts(background_tasks: BackgroundTasks):
    """
    Batch discover contacts for all researchers.

    This is a long-running operation that discovers contacts for all
    researchers in the database. Results are cached.
    """
    discovery = get_contact_discovery()
    if not discovery:
        raise HTTPException(status_code=503, detail="Contact discovery service not available")

    # Get all researchers
    researchers = await get_researchers_expanded()

    # Prepare researcher list
    researcher_list = []
    for r in researchers[:50]:  # Limit to top 50 to avoid rate limits
        researcher_list.append({
            "name": r["name"],
            "institution": r.get("institution", "Unknown"),
            "s2_author_id": r.get("s2_author_id")
        })

    # Start batch discovery in background
    def run_batch_discovery():
        try:
            discovery.batch_discover(
                researcher_list,
                output_file=str(CONTACT_DATA_FILE)
            )
        except Exception as e:
            print(f"Batch discovery error: {e}")

    background_tasks.add_task(run_batch_discovery)

    return {
        "status": "started",
        "total_researchers": len(researcher_list),
        "message": "Contact discovery started in background"
    }

@app.get("/api/email/snippets/{researcher_name}")
async def get_email_snippets(researcher_name: str):
    """
    Get annotated snippets for a researcher to use in emails.

    Returns high-relevance passages from annotated papers.
    """
    if not annotator:
        return {"snippets": []}

    # Get all annotations
    annotations = annotator.annotation_db.get("annotations", {})

    snippets = []
    for paper_id, data in annotations.items():
        if data.get("researcher_name", "").lower() == researcher_name.lower():
            # Get best snippets
            for snippet in data.get("best_snippets_for_email", [])[:5]:
                snippets.append({
                    "text": snippet.get("text", ""),
                    "paper_title": data.get("paper_title", ""),
                    "page": snippet.get("page", 0),
                    "relevance_score": snippet.get("relevance_score", 0),
                    "email_formatted": snippet.get("email_formatted", "")
                })

    return {
        "researcher_name": researcher_name,
        "snippets": snippets
    }

# ============================================================================
# PDF ANNOTATION ENDPOINTS
# ============================================================================

@app.post("/api/annotations/annotate")
async def annotate_paper(request: AnnotationRequest, background_tasks: BackgroundTasks):
    """
    Annotate a single PDF paper with semantic analysis.

    Returns annotation results including:
    - Research questions, methodologies, findings
    - Relevance-scored passages
    - Color-coded annotated PDF
    - Email-ready snippets
    """
    if not annotator:
        raise HTTPException(status_code=503, detail="Annotation service not available")

    if not Path(request.pdf_path).exists():
        raise HTTPException(status_code=404, detail=f"PDF not found: {request.pdf_path}")

    try:
        result = annotator.annotate_paper(
            request.pdf_path,
            request.research_interests,
            request.researcher_name,
            request.top_k_passages
        )

        if not result:
            raise HTTPException(status_code=500, detail="Annotation failed")

        return {
            "status": "success",
            "paper_id": result.paper_id,
            "paper_title": result.paper_title,
            "total_passages": result.total_passages,
            "high_relevance_count": result.high_relevance_count,
            "medium_relevance_count": result.medium_relevance_count,
            "low_relevance_count": result.low_relevance_count,
            "research_questions_count": len(result.research_questions),
            "methodologies_count": len(result.methodologies),
            "findings_count": len(result.findings),
            "annotated_pdf_path": result.annotated_pdf_path,
            "annotation_timestamp": result.annotation_timestamp,
            "best_snippets": [
                {
                    "text": s.text[:200],
                    "page": s.page,
                    "relevance_score": s.relevance_score,
                    "email_formatted": s.email_formatted
                }
                for s in result.best_snippets_for_email
            ]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Annotation error: {str(e)}")

@app.post("/api/annotations/batch")
async def batch_annotate_papers(request: BatchAnnotationRequest, background_tasks: BackgroundTasks):
    """
    Batch annotate multiple papers.

    This is a long-running operation that processes multiple PDFs.
    Results are saved to the annotation database.
    """
    if not annotator:
        raise HTTPException(status_code=503, detail="Annotation service not available")

    # Validate paths
    missing_files = [p for p in request.paper_paths if not Path(p).exists()]
    if missing_files:
        raise HTTPException(
            status_code=404,
            detail=f"PDFs not found: {missing_files}"
        )

    try:
        results = annotator.batch_annotate_papers(
            request.paper_paths,
            request.research_interests,
            request.researcher_names
        )

        return {
            "status": "success",
            "total_papers": len(request.paper_paths),
            "successful": len(results),
            "results": [
                {
                    "paper_id": r.paper_id,
                    "paper_title": r.paper_title,
                    "high_relevance_count": r.high_relevance_count,
                    "annotated_pdf_path": r.annotated_pdf_path
                }
                for r in results
            ]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Batch annotation error: {str(e)}")

@app.get("/api/annotations/summary")
async def get_annotation_summary():
    """Get summary of all annotations."""
    if not annotator:
        raise HTTPException(status_code=503, detail="Annotation service not available")

    return annotator.get_annotation_summary()

@app.get("/api/annotations/{paper_id}")
async def get_annotation(paper_id: str):
    """Get annotation details for a specific paper."""
    if not annotator:
        raise HTTPException(status_code=503, detail="Annotation service not available")

    annotation = annotator.get_annotation_by_paper_id(paper_id)

    if not annotation:
        raise HTTPException(status_code=404, detail=f"Annotation not found for paper: {paper_id}")

    return annotation

@app.get("/api/annotations/{paper_id}/pdf")
async def get_annotated_pdf(paper_id: str):
    """Download annotated PDF for a paper."""
    if not annotator:
        raise HTTPException(status_code=503, detail="Annotation service not available")

    annotation = annotator.get_annotation_by_paper_id(paper_id)

    if not annotation:
        raise HTTPException(status_code=404, detail=f"Annotation not found for paper: {paper_id}")

    pdf_path = annotation.get("annotated_pdf_path")

    if not pdf_path or not Path(pdf_path).exists():
        raise HTTPException(status_code=404, detail="Annotated PDF not found")

    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        filename=f"{paper_id}_annotated.pdf"
    )

@app.get("/api/annotations/list/all")
async def list_all_annotations():
    """List all annotated papers."""
    if not annotator:
        raise HTTPException(status_code=503, detail="Annotation service not available")

    annotations = annotator.annotation_db.get("annotations", {})

    return {
        "total": len(annotations),
        "annotations": [
            {
                "paper_id": paper_id,
                "paper_title": data.get("paper_title"),
                "researcher_name": data.get("researcher_name"),
                "high_relevance_count": data.get("high_relevance_count"),
                "annotation_timestamp": data.get("annotation_timestamp")
            }
            for paper_id, data in annotations.items()
        ]
    }

# ============================================================================
# PDF SERVING & CLAUDE-POWERED ANNOTATION ENDPOINTS
# ============================================================================

PAPERS_DIR = Path("/Users/hudsonmitchell-pullman/Desktop/Research/Papers")
ANNOTATION_CACHE_DIR = BASE_DIR / "annotation_cache"

# Lazy-loaded annotation generator
_annotation_generator = None

def get_annotation_generator():
    """Lazy-load annotation generator module."""
    global _annotation_generator
    if _annotation_generator is None:
        try:
            from annotation_generator import load_or_generate_annotations, generate_annotations
            _annotation_generator = {
                "load_or_generate": load_or_generate_annotations,
                "generate": generate_annotations,
            }
        except Exception as e:
            print(f"Warning: Could not load annotation_generator: {e}")
            _annotation_generator = None
    return _annotation_generator


def find_pdf_path(filename: str) -> Optional[Path]:
    """Find a PDF file in the papers directory (recursive search)."""
    for pdf_path in PAPERS_DIR.rglob("*.pdf"):
        if pdf_path.name == filename:
            return pdf_path
    return None


def load_annotation_cache(filename: str) -> Optional[Dict]:
    """Load annotation from cache if it exists."""
    cache_file = ANNOTATION_CACHE_DIR / f"{filename}.json"
    if cache_file.exists():
        try:
            with open(cache_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"Error loading cache for {filename}: {e}")
    return None


@app.get("/api/pdf-serve/{filename:path}")
async def serve_pdf(filename: str):
    """Serve a PDF file directly for in-browser rendering."""
    # Sanitize filename - no path traversal
    filename = Path(filename).name
    pdf_path = find_pdf_path(filename)

    if not pdf_path or not pdf_path.exists():
        raise HTTPException(status_code=404, detail=f"PDF not found: {filename}")

    return FileResponse(
        str(pdf_path),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename=\"{filename}\"",
            "Access-Control-Allow-Origin": "*",
        }
    )


@app.get("/api/pdf-annotations/{filename:path}")
async def get_pdf_annotations(filename: str, background_tasks: BackgroundTasks):
    """
    Get AI-generated annotations for a PDF.
    Returns from cache if available, otherwise generates and caches.
    """
    # Sanitize
    filename = Path(filename).name

    # Check cache first
    cached = load_annotation_cache(filename)
    if cached:
        return cached

    # Generate annotations
    gen = get_annotation_generator()
    if not gen:
        raise HTTPException(status_code=503, detail="Annotation generator not available")

    pdf_path = find_pdf_path(filename)
    if not pdf_path:
        raise HTTPException(status_code=404, detail=f"PDF not found: {filename}")

    ANNOTATION_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    try:
        result = gen["generate"](str(pdf_path))
        # Save to cache
        cache_file = ANNOTATION_CACHE_DIR / f"{filename}.json"
        with open(cache_file, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Annotation generation failed: {str(e)}")


@app.get("/api/pdf-list")
async def list_available_pdfs():
    """List all available PDF files with annotation status."""
    ANNOTATION_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    pdfs = []
    for pdf_path in sorted(PAPERS_DIR.rglob("*.pdf")):
        filename = pdf_path.name
        # Check annotation status
        cache_file = ANNOTATION_CACHE_DIR / f"{filename}.json"
        has_annotations = cache_file.exists()
        annotation_count = 0

        if has_annotations:
            try:
                with open(cache_file, 'r') as f:
                    cache_data = json.load(f)
                annotation_count = cache_data.get("total_annotations", len(cache_data.get("annotations", [])))
            except Exception:
                pass

        pdfs.append({
            "filename": filename,
            "path": str(pdf_path.relative_to(PAPERS_DIR)),
            "has_annotations": has_annotations,
            "annotation_count": annotation_count,
            "size_bytes": pdf_path.stat().st_size,
        })

    return {
        "total": len(pdfs),
        "pdfs": pdfs,
        "annotated": sum(1 for p in pdfs if p["has_annotations"])
    }


@app.get("/api/annotations-cache/list")
async def list_annotation_cache():
    """List all cached annotation files."""
    ANNOTATION_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    cache_files = list(ANNOTATION_CACHE_DIR.glob("*.json"))
    results = []

    for cache_file in sorted(cache_files):
        try:
            with open(cache_file, 'r') as f:
                data = json.load(f)
            results.append({
                "filename": data.get("filename", cache_file.stem),
                "title": data.get("title", ""),
                "annotation_count": data.get("total_annotations", len(data.get("annotations", []))),
                "categories": data.get("categories", {}),
                "has_error": "error" in data,
            })
        except Exception as e:
            results.append({"filename": cache_file.stem, "error": str(e)})

    return {
        "total": len(results),
        "cached": results
    }


# ============================================================================
# PhD STUDENTS DATABASE ENDPOINTS
# ============================================================================

PHD_STUDENTS_FILE = CITATION_DATA_DIR / "phd_students_database.json"
ENRICHED_V2_FILE  = CITATION_DATA_DIR / "enriched_researchers_v2.json"
HCI_PHD_FILE      = CITATION_DATA_DIR / "hci_phd_students_v2.json"


def _load_phd_db() -> Dict:
    """Load the PhD students database (v2 output)."""
    for path in (PHD_STUDENTS_FILE,):
        if path.exists():
            try:
                return json.loads(path.read_text())
            except Exception:
                pass
    return {"students": [], "total_students": 0, "recommended_count": 0}


def _load_enriched_v2() -> Dict:
    """Load the enriched researchers v2 database."""
    if ENRICHED_V2_FILE.exists():
        try:
            return json.loads(ENRICHED_V2_FILE.read_text())
        except Exception:
            pass
    return {"enriched_researchers": []}


@app.get("/api/phd-students")
async def get_phd_students_all(
    recommended_only: bool = False,
    advisor: Optional[str] = None,
    min_similarity: Optional[float] = None,
    active_only: bool = False,
    limit: Optional[int] = None,
):
    """
    Get all PhD students from the enrichment database.

    Query params:
    - recommended_only: only return students flagged for outreach
    - advisor: filter by advisor name (case-insensitive partial match)
    - min_similarity: minimum semantic_similarity_to_corpus (0.0-1.0)
    - active_only: only return active students (recent publications)
    - limit: cap number of results
    """
    db = _load_phd_db()
    students = db.get("students", [])

    if recommended_only:
        students = [s for s in students if s.get("recommended_for_outreach")]
    if advisor:
        adv_lower = advisor.lower()
        students = [s for s in students if adv_lower in s.get("advisor", "").lower()]
    if min_similarity is not None:
        students = [s for s in students if s.get("semantic_similarity_to_corpus", 0) >= min_similarity]
    if active_only:
        students = [s for s in students if s.get("is_active")]
    if limit:
        students = students[:limit]

    return {
        "total": len(students),
        "recommended_count": sum(1 for s in students if s.get("recommended_for_outreach")),
        "generated_at": db.get("generated_at"),
        "students": students,
    }


@app.get("/api/phd-students/{student_name}")
async def get_phd_student(student_name: str):
    """
    Get details for a specific PhD student by name (URL-encoded, case-insensitive).
    Falls back to partial match if exact match not found.
    """
    db = _load_phd_db()
    students = db.get("students", [])
    name_lower = student_name.lower().replace("%20", " ").replace("-", " ")

    # Exact match first
    for student in students:
        if student.get("name", "").lower() == name_lower:
            return student

    # Partial match
    matches = [s for s in students if name_lower in s.get("name", "").lower()]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        return {
            "message": f"Multiple students match '{student_name}'",
            "matches": [{"name": s["name"], "advisor": s.get("advisor")} for s in matches],
        }

    raise HTTPException(status_code=404, detail=f"Student '{student_name}' not found")


@app.get("/api/phd-students/advisor/{advisor_name}")
async def get_students_by_advisor(advisor_name: str):
    """Get all PhD students for a specific advisor."""
    db = _load_phd_db()
    adv_lower = advisor_name.lower().replace("%20", " ").replace("-", " ")
    students = [
        s for s in db.get("students", [])
        if adv_lower in s.get("advisor", "").lower()
    ]
    if not students:
        raise HTTPException(status_code=404, detail=f"No students found for advisor '{advisor_name}'")
    return {
        "advisor": advisor_name,
        "student_count": len(students),
        "students": students,
    }


@app.get("/api/enriched-researchers")
async def get_enriched_researchers_v2(limit: Optional[int] = None):
    """
    Get the fully enriched researcher list (v2) including affiliation,
    email, lab info, and PhD students discovered via web scraping + S2.
    """
    data = _load_enriched_v2()
    researchers = data.get("enriched_researchers", [])

    # Sort by rank
    researchers.sort(key=lambda r: r.get("rank") or 9999)

    if limit:
        researchers = researchers[:limit]

    return {
        "total": len(researchers),
        "run_at": data.get("run_at"),
        "researchers": researchers,
    }


@app.get("/api/enrichment-stats")
async def get_enrichment_stats():
    """Return summary statistics from the enrichment run."""
    v2 = _load_enriched_v2()
    db = _load_phd_db()

    researchers = v2.get("enriched_researchers", [])
    students = db.get("students", [])

    institution_counts: Dict[str, int] = {}
    for r in researchers:
        inst = r.get("institution", "Unknown")
        institution_counts[inst] = institution_counts.get(inst, 0) + 1

    return {
        "enrichment_run_at": v2.get("run_at"),
        "professors_enriched": len(researchers),
        "total_phd_students": len(students),
        "recommended_students": sum(1 for s in students if s.get("recommended_for_outreach")),
        "active_students": sum(1 for s in students if s.get("is_active")),
        "avg_similarity": round(
            sum(s.get("semantic_similarity_to_corpus", 0) for s in students) / max(len(students), 1),
            4,
        ),
        "institutions": institution_counts,
        "professors_with_homepage_scraped": sum(
            1 for r in researchers
            if r.get("lab_url") or r.get("lab_name")
        ),
    }


# Note: /api/hci-phd-students endpoint is defined earlier in this file (around line 422)
# with full filtering support for institution, hci_category, min_score, sort_by, and limit.


# ── Elite PhD Students endpoints ──────────────────────────────────────────────

@app.get("/api/elite-phd-students")
async def get_elite_phd_students(
    min_score: float = 0.0,
    institution: Optional[str] = None,
    department: Optional[str] = None,
    recommended_only: bool = False,
    active_only: bool = False,
    limit: Optional[int] = None,
):
    """
    Get PhD students discovered from MIT, CMU, and Stanford lab pages,
    sorted by alignment score with the user's research interests.

    Query params:
      min_score        – minimum alignment score 0-10 (default 0)
      institution      – filter by institution name (MIT, CMU, Stanford)
      department       – filter by department/lab name substring
      recommended_only – only return students flagged for outreach
      active_only      – only return students with a recent paper (2023+)
      limit            – cap result count
    """
    data_file = CITATION_DATA_DIR / "elite_phd_students.json"
    if not data_file.exists():
        return {
            "error": "Elite PhD discovery not yet run. Execute elite_phd_discovery.py first.",
            "students": [],
            "meta": {},
        }

    data = load_json(data_file)
    students = data.get("all_students", [])

    # Apply filters
    if institution:
        students = [s for s in students if institution.lower() in s.get("institution", "").lower()]
    if department:
        students = [s for s in students if department.lower() in s.get("department", "").lower()]
    if recommended_only:
        students = [s for s in students if s.get("recommended_for_outreach", False)]
    if active_only:
        students = [s for s in students if s.get("is_active", False)]
    if min_score > 0:
        students = [s for s in students if s.get("alignment_score", 0) >= min_score]

    # Sort by alignment score descending
    students = sorted(students, key=lambda x: x.get("alignment_score", 0), reverse=True)

    if limit:
        students = students[:limit]

    # Build summary meta
    all_s = data.get("all_students", [])
    meta = {
        "discovery_date": data.get("discovery_date", ""),
        "institutions_crawled": data.get("institutions_crawled", []),
        "total_students_found": data.get("total_students_found", len(all_s)),
        "top_matches_count": data.get("top_matches_count", 0),
        "returning_count": len(students),
        "score_distribution": {
            str(i): sum(1 for s in all_s if int(s.get("alignment_score", 0)) == i)
            for i in range(11)
        },
        "by_institution": {
            inst: sum(1 for s in all_s if s.get("institution", "") == inst)
            for inst in ["MIT", "CMU", "Stanford"]
        },
    }

    return {"students": students, "meta": meta}


@app.get("/api/elite-phd-students/top-matches")
async def get_elite_phd_top_matches(min_score: float = 6.0, limit: int = 20):
    """Convenience endpoint returning only top-aligned PhD students."""
    data_file = CITATION_DATA_DIR / "elite_phd_students.json"
    if not data_file.exists():
        return {"students": [], "total": 0}
    data = load_json(data_file)
    students = data.get("top_matches", data.get("all_students", []))
    students = [s for s in students if s.get("alignment_score", 0) >= min_score]
    students = sorted(students, key=lambda x: x.get("alignment_score", 0), reverse=True)[:limit]
    return {"students": students, "total": len(students)}


# ── Conference Researchers endpoints ──────────────────────────────────────────

@app.get("/api/conference-researchers")
async def get_conference_researchers(
    conference: Optional[str] = None,
    institution: Optional[str] = None,
    role: Optional[str] = None,
    min_score: float = 0.0,
    year: Optional[int] = None,
    limit: Optional[int] = None,
):
    """
    Get researchers discovered from CHI, AIED, and L@S proceedings (2021-2025)
    at MIT, CMU, Stanford, and UCSD.

    Query params:
      conference   – filter by conference name (CHI, AIED, L@S)
      institution  – filter by institution (MIT, CMU, Stanford, UCSD)
      role         – filter by role (phd_student, professor, unknown)
      min_score    – minimum alignment score 0-10 (default 0)
      year         – only include researchers who have a paper from this year
      limit        – cap result count
    """
    data_file = CITATION_DATA_DIR / "conference_researchers.json"
    # Fall back to unified venue_phd_students.json if the separate file doesn't exist
    if not data_file.exists():
        data_file = CITATION_DATA_DIR / "venue_phd_students.json"
    if not data_file.exists():
        return {
            "error": "Discovery not yet run. Execute venue_phd_discovery.py first.",
            "researchers": [],
            "meta": {},
        }

    data = load_json(data_file)
    researchers = data.get("researchers", [])

    # Apply filters
    if institution:
        researchers = [r for r in researchers if institution.lower() in r.get("institution", "").lower()]
    if role:
        researchers = [r for r in researchers if r.get("role", "") == role]
    if conference:
        researchers = [
            r for r in researchers
            if any(conference.upper() in cp for cp in r.get("conference_papers", []))
        ]
    if year:
        researchers = [
            r for r in researchers
            if any(str(year) in cp for cp in r.get("conference_papers", []))
        ]
    if min_score > 0:
        researchers = [r for r in researchers if r.get("alignment_score", 0) >= min_score]

    # Sort by alignment score descending
    researchers = sorted(researchers, key=lambda x: x.get("alignment_score", 0), reverse=True)

    if limit:
        researchers = researchers[:limit]

    all_r = data.get("researchers", [])
    meta = {
        "fetched_at": data.get("fetched_at", ""),
        "conferences": data.get("conferences", []),
        "years": data.get("years", []),
        "total_researchers": data.get("total_researchers", len(all_r)),
        "returning_count": len(researchers),
        "score_distribution": {
            str(i): sum(1 for r in all_r if int(r.get("alignment_score", 0)) == i)
            for i in range(11)
        },
        "by_institution": {
            inst: sum(1 for r in all_r if r.get("institution", "") == inst)
            for inst in ["MIT", "CMU", "Stanford", "UCSD"]
        },
        "by_conference": {
            conf: sum(
                1 for r in all_r
                if any(conf in cp for cp in r.get("conference_papers", []))
            )
            for conf in ["CHI", "AIED", "L@S"]
        },
        "by_role": {
            role_name: sum(1 for r in all_r if r.get("role", "") == role_name)
            for role_name in ["phd_student", "professor", "unknown"]
        },
    }

    return {"researchers": researchers, "meta": meta}


@app.get("/api/conference-researchers/top-matches")
async def get_conference_researchers_top_matches(min_score: float = 5.0, limit: int = 20):
    """Convenience endpoint returning only top-aligned conference researchers."""
    data_file = CITATION_DATA_DIR / "conference_researchers.json"
    if not data_file.exists():
        data_file = CITATION_DATA_DIR / "venue_phd_students.json"
    if not data_file.exists():
        return {"researchers": [], "total": 0}
    data = load_json(data_file)
    researchers = data.get("researchers", data.get("students", []))
    researchers = [r for r in researchers if r.get("alignment_score", 0) >= min_score]
    researchers = sorted(researchers, key=lambda x: x.get("alignment_score", 0), reverse=True)[:limit]
    return {"researchers": researchers, "total": len(researchers)}


@app.get("/api/conference-researchers/with-email-drafts")
async def get_conference_researchers_with_email_drafts(limit: int = 50):
    """Return researchers that have a generated email draft (alignment_score >= 5)."""
    data_file = CITATION_DATA_DIR / "conference_researchers.json"
    if not data_file.exists():
        data_file = CITATION_DATA_DIR / "venue_phd_students.json"
    if not data_file.exists():
        return {"researchers": [], "total": 0}
    data = load_json(data_file)
    researchers = data.get("researchers", data.get("students", []))
    researchers = [r for r in researchers if r.get("email_draft")]
    researchers = sorted(researchers, key=lambda x: x.get("alignment_score", 0), reverse=True)[:limit]
    return {"researchers": researchers, "total": len(researchers)}


# ── Venue PhD Students endpoints ──────────────────────────────────────────────

@app.get("/api/venue-phd-students")
async def get_venue_phd_students(
    venue: Optional[str] = None,
    institution: Optional[str] = None,
    min_score: float = 0.0,
    limit: Optional[int] = None,
):
    data_file = CITATION_DATA_DIR / "venue_phd_students.json"
    if not data_file.exists():
        return {"error": "Run venue_phd_discovery.py first", "students": [], "meta": {}}
    data = load_json(data_file)
    students = data.get("students", [])
    if venue:
        students = [s for s in students if venue.upper() in s.get("venues_published", [])]
    if institution:
        students = [s for s in students if institution.lower() in s.get("institution", "").lower()]
    if min_score > 0:
        students = [s for s in students if s.get("alignment_score", 0) >= min_score]
    students = sorted(students, key=lambda x: x.get("alignment_score", 0), reverse=True)
    if limit:
        students = students[:limit]
    all_s = data.get("students", [])
    meta = {
        "fetched_at": data.get("fetched_at", ""),
        "total_students": len(all_s),
        "returning_count": len(students),
        "venues_searched": data.get("venues_searched", []),
        "institutions": data.get("institutions", []),
        "by_venue": {v: sum(1 for s in all_s if v in s.get("venues_published", [])) for v in ["AIED", "ICER", "CHI", "TOCHI", "SIGCSE", "CSCW", "UIST", "EDM"]},
        "by_institution": {i: sum(1 for s in all_s if s.get("institution") == i) for i in ["MIT", "CMU", "Stanford", "UCSD"]},
        "score_distribution": {str(i): sum(1 for s in all_s if int(s.get("alignment_score", 0)) == i) for i in range(11)},
    }
    return {"students": students, "meta": meta}


@app.get("/api/venue-phd-students/{s2_author_id}")
async def get_venue_phd_student_detail(s2_author_id: str):
    data_file = CITATION_DATA_DIR / "venue_phd_students.json"
    if not data_file.exists():
        raise HTTPException(status_code=404, detail="Data not found")
    data = load_json(data_file)
    students = data.get("students", [])
    student = next((s for s in students if s.get("s2_author_id") == s2_author_id), None)
    if not student:
        raise HTTPException(status_code=404, detail=f"Student {s2_author_id} not found")
    return student


@app.get("/api/verified-collaborators")
async def get_verified_collaborators(
    institution: Optional[str] = None,
    role: Optional[str] = None,
    min_score: float = 0.0,
    limit: Optional[int] = None,
):
    """Serve verified, curated collaborator data."""
    data_file = CITATION_DATA_DIR / "verified_collaborators.json"
    if not data_file.exists():
        raise HTTPException(status_code=404, detail="Verification not yet complete. Run verify_collaborators.py first.")
    data = load_json(data_file)
    collaborators = data.get("collaborators", [])
    if institution:
        collaborators = [c for c in collaborators if c.get("institution", "").upper() == institution.upper()]
    if role:
        collaborators = [c for c in collaborators if c.get("role", "") == role]
    if min_score > 0:
        collaborators = [c for c in collaborators if c.get("alignment_score", 0) >= min_score]
    collaborators = sorted(collaborators, key=lambda x: x.get("alignment_score", 0), reverse=True)
    if limit:
        collaborators = collaborators[:limit]
    all_c = data.get("collaborators", [])
    return {
        "collaborators": collaborators,
        "meta": {
            "total": len(all_c),
            "returning": len(collaborators),
            "verified_at": data.get("verified_at", ""),
            "by_institution": {i: sum(1 for c in all_c if c.get("institution") == i) for i in ["MIT", "CMU", "Stanford", "UCSD"]},
            "by_role": {r: sum(1 for c in all_c if c.get("role") == r) for r in ["phd_student", "professor", "unknown"]},
            "score_distribution": {str(i): sum(1 for c in all_c if int(c.get("alignment_score", 0)) == i) for i in range(11)},
        }
    }


if __name__ == "__main__":
    import uvicorn
    print("Starting Research Data API on http://localhost:8000")
    print("API docs available at http://localhost:8000/docs")
    uvicorn.run(app, host="0.0.0.0", port=8000)
