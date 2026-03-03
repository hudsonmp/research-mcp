#!/usr/bin/env python3
"""
Agent 2: Conference Proceedings Scraper + Collaborator Scorer
Processes known conference URLs, finds MIT/CMU/Stanford/UCSD authors,
scores them, and adds qualifying ones to verified_collaborators.json
"""

import json
import re
import sys
import time
import requests
from pathlib import Path
from datetime import datetime, timezone

# Add the research-mcp directory to the path
sys.path.insert(0, '/Users/hudsonmitchell-pullman/research-mcp')
from scoring_engine import score_researcher

# ── Constants ────────────────────────────────────────────────────────────────

OUTPUT_FILE = Path('/Users/hudsonmitchell-pullman/research-mcp/citation_data/verified_collaborators.json')
AGENT1_FILE = Path('/Users/hudsonmitchell-pullman/research-mcp/citation_data/conference_proceedings_urls.json')

TARGET_KEYWORDS = {
    'mit': 'MIT',
    'massachusetts institute of technology': 'MIT',
    'carnegie mellon': 'CMU',
    'cmu': 'CMU',
    'stanford': 'Stanford',
    'uc san diego': 'UCSD',
    'ucsd': 'UCSD',
    'university of california san diego': 'UCSD',
    'university of california, san diego': 'UCSD',
}

KNOWN_URLS = [
    # CHI
    {"venue": "CHI", "year": 2025, "url": "https://dl.acm.org/doi/proceedings/10.1145/3706598", "source": "ACM DL"},
    {"venue": "CHI", "year": 2024, "url": "https://dl.acm.org/doi/proceedings/10.1145/3613904", "source": "ACM DL"},
    {"venue": "CHI", "year": 2023, "url": "https://dl.acm.org/doi/proceedings/10.1145/3544548", "source": "ACM DL"},
    # SIGCSE
    {"venue": "SIGCSE", "year": 2025, "url": "https://dl.acm.org/doi/proceedings/10.1145/3641554", "source": "ACM DL"},
    {"venue": "SIGCSE", "year": 2024, "url": "https://dl.acm.org/doi/proceedings/10.1145/3626252", "source": "ACM DL"},
    {"venue": "SIGCSE", "year": 2023, "url": "https://dl.acm.org/doi/proceedings/10.1145/3545945", "source": "ACM DL"},
    # L@S
    {"venue": "L@S", "year": 2024, "url": "https://dl.acm.org/doi/proceedings/10.1145/3657604", "source": "ACM DL"},
    {"venue": "L@S", "year": 2023, "url": "https://dl.acm.org/doi/proceedings/10.1145/3573051", "source": "ACM DL"},
    # ICER
    {"venue": "ICER", "year": 2024, "url": "https://dl.acm.org/doi/proceedings/10.1145/3632620", "source": "ACM DL"},
    {"venue": "ICER", "year": 2023, "url": "https://dl.acm.org/doi/proceedings/10.1145/3568813", "source": "ACM DL"},
    # ITiCSE
    {"venue": "ITiCSE", "year": 2024, "url": "https://dl.acm.org/doi/proceedings/10.1145/3649217", "source": "ACM DL"},
    {"venue": "ITiCSE", "year": 2023, "url": "https://dl.acm.org/doi/proceedings/10.1145/3587102", "source": "ACM DL"},
    # AIED (Springer)
    {"venue": "AIED", "year": 2024, "url": "https://link.springer.com/book/9783031642975", "source": "Springer"},
    {"venue": "AIED", "year": 2023, "url": "https://link.springer.com/book/9783031364327", "source": "Springer"},
    # EDM
    {"venue": "EDM", "year": 2024, "url": "https://educationaldatamining.org/EDM2024/proceedings/", "source": "EDM"},
    {"venue": "EDM", "year": 2023, "url": "https://educationaldatamining.org/EDM2023/proceedings/", "source": "EDM"},
]

# ── Load / initialize DB ─────────────────────────────────────────────────────

def load_db():
    if OUTPUT_FILE.exists():
        return json.loads(OUTPUT_FILE.read_text())
    return {'collaborators': [], 'total': 0}

def save_entry(db, author_name, institution, role, oa_author_id, author_stats, works, scoring, venue_name):
    existing_names = {c['name'].lower().strip() for c in db.get('collaborators', [])}
    if author_name.lower().strip() in existing_names:
        return False

    score = scoring.get('score', 0)
    if score < 5:
        return False

    papers_out = []
    for i, w in enumerate(works[:8]):
        src = ((w.get('primary_location') or {}).get('source') or {})
        oa_info = w.get('open_access') or {}
        papers_out.append({
            'title': w.get('title') or '',
            'abstract': (w.get('abstract') or '')[:500],
            'year': w.get('publication_year'),
            'citationCount': w.get('cited_by_count', 0),
            'venue': src.get('display_name') or '',
            'arxivId': None,
            'pdfUrl': oa_info.get('oa_url'),
            's2Url': None,
            'relevance_score': score if i == 0 else None,
            'relevance_reason': scoring.get('reason') if i == 0 else None,
        })

    db['collaborators'].append({
        'name': author_name,
        's2_author_id': oa_author_id,
        'institution': institution,
        'role': role,
        'advisor': None,
        'email': None,
        'website': None,
        'h_index': author_stats.get('h_index', 0),
        'citation_count': author_stats.get('cited_by_count', 0),
        'alignment_score': score,
        'alignment_reason': scoring.get('reason', ''),
        'why_collaborate': scoring.get('why_collaborate', ''),
        'research_areas': [],
        'venues_published': [venue_name],
        'verified': True,
        'top_papers': papers_out,
        'email_draft': None,
    })
    db['total'] = len(db['collaborators'])
    db['verified_at'] = datetime.now(timezone.utc).isoformat()
    OUTPUT_FILE.write_text(json.dumps(db, indent=2))
    return True

# ── OpenAlex lookup ──────────────────────────────────────────────────────────

def get_author_works(name, institution):
    try:
        resp = requests.get(
            'https://api.openalex.org/authors',
            params={
                'search': name,
                'per-page': 5,
                'select': 'id,display_name,affiliations,works_count,cited_by_count,summary_stats',
            },
            headers={'User-Agent': 'mailto:research@example.com'},
            timeout=15
        )
        if not resp.ok:
            print(f"  OpenAlex author search failed ({resp.status_code}) for {name}")
            return None, None, None, None

        results = resp.json().get('results', [])
        if not results:
            return None, None, None, None

        inst_kws = {
            'mit': 'MIT', 'massachusetts institute of technology': 'MIT',
            'carnegie mellon': 'CMU', 'cmu': 'CMU',
            'stanford': 'Stanford',
            'san diego': 'UCSD', 'ucsd': 'UCSD',
        }
        inst_target = institution.lower()

        best = None
        for r in results:
            r_name = r.get('display_name', '').lower()
            affs = [(a.get('institution') or {}).get('display_name', '').lower()
                    for a in (r.get('affiliations') or [])]
            inst_match = any(kw in aff for aff in affs for kw in inst_kws)
            name_last = name.split()[-1].lower()
            if name_last in r_name and inst_match:
                best = r
                break

        if not best:
            # Looser match: just last name
            for r in results:
                r_name = r.get('display_name', '').lower()
                if name.split()[-1].lower() in r_name:
                    best = r
                    break

        if not best:
            best = results[0]

        oa_id = best['id'].split('/')[-1]
        h_idx = (best.get('summary_stats') or {}).get('h_index', 0) or 0
        works_count = best.get('works_count', 0) or 0
        cited = best.get('cited_by_count', 0) or 0
        role = 'professor' if (h_idx >= 20 or works_count >= 80 or cited >= 3000) else 'phd_student'

        time.sleep(0.3)

        # Get recent works
        resp2 = requests.get(
            'https://api.openalex.org/works',
            params={
                'filter': f'author.id:{oa_id},publication_year:2022-',
                'select': 'id,title,abstract_inverted_index,publication_year,primary_location,cited_by_count,open_access',
                'per-page': 20,
                'sort': 'cited_by_count:desc',
            },
            headers={'User-Agent': 'mailto:research@example.com'},
            timeout=15
        )
        works = resp2.json().get('results', []) if resp2.ok else []

        # Decode abstracts
        for w in works:
            inv = w.pop('abstract_inverted_index', None)
            if inv:
                try:
                    pos_word = {pos: word for word, positions in inv.items() for pos in positions}
                    w['abstract'] = ' '.join(pos_word[i] for i in sorted(pos_word))
                except Exception:
                    w['abstract'] = ''
            else:
                w['abstract'] = ''

        return best['id'], role, {'h_index': h_idx, 'cited_by_count': cited, 'works_count': works_count}, works

    except Exception as e:
        print(f"  Exception in get_author_works for {name}: {e}")
        return None, None, None, None

# ── Institution detection from text ─────────────────────────────────────────

def detect_institution(text):
    """Detect target institution from affiliation text."""
    t = text.lower()
    for kw, inst in TARGET_KEYWORDS.items():
        if kw in t:
            return inst
    return None

# ── Parse author+affiliation lines from scraped text ────────────────────────

def parse_authors_from_text(text, venue, year):
    """
    Parse lines that look like:
      Author Name, Author2 Name — Institution
      Author Name (MIT), Author2 Name (CMU)
      Author Name [Massachusetts Institute of Technology]
    Returns list of {name, institution, venue, year}
    """
    candidates = []
    lines = text.split('\n')

    # Regex patterns for common affiliation formats
    # Pattern 1: "Author Name, Another Author - Institution Name"
    # Pattern 2: "Author Name (MIT)"
    # Pattern 3: Tabular with institution in parens or after comma

    for line in lines:
        line = line.strip()
        if not line or len(line) < 5:
            continue

        # Check if line contains institution keywords
        inst = detect_institution(line)
        if not inst:
            continue

        # Try to extract author names from this line
        # Remove URLs, DOIs, etc.
        clean = re.sub(r'https?://\S+', '', line)
        clean = re.sub(r'doi:\S+', '', clean)
        clean = re.sub(r'\b10\.\d{4}/\S+', '', clean)

        # Extract names (assume "Firstname Lastname" patterns before affiliation markers)
        # Split on common delimiters: |, —, -, comma+institution
        parts = re.split(r'\s*[—\|]\s*|\s*[-]\s*(?=[A-Z])', clean)
        if len(parts) >= 2:
            # First part likely contains author names
            author_part = parts[0]
        else:
            author_part = clean

        # Extract individual names: "FirstName LastName" (2-3 words starting with capital)
        name_pattern = r'\b([A-Z][a-z]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-z]+(?:-[A-Z][a-z]+)?)\b'
        names = re.findall(name_pattern, author_part)

        for name in names:
            name = name.strip()
            # Filter out common non-name words
            skip_words = {'Table', 'Figure', 'Section', 'Abstract', 'Introduction',
                         'Related', 'Design', 'System', 'Model', 'Method', 'Data',
                         'User', 'Large', 'Language', 'Learning', 'Deep', 'Neural',
                         'Machine', 'Artificial', 'Natural', 'Human', 'Computer',
                         'Intelligent', 'Educational', 'Student', 'Teacher'}
            if any(w in name for w in skip_words):
                continue
            if len(name.split()) < 2:
                continue
            candidates.append({
                'name': name,
                'institution': inst,
                'venue': venue,
                'year': year,
            })

    return candidates


def parse_structured_authors(text, venue, year):
    """
    More structured parsing: look for patterns like:
    "Name1, Name2, Name3 (Affiliation)"
    or ACM DL table format
    """
    candidates = []

    # ACM DL sometimes shows: "Author1 Name, Author2 Name\nInstitution, Country"
    # Look for lines with multiple comma-separated names followed by institution
    # Also look for explicit institution mentions near names

    # Strategy: find all institution mentions and get surrounding context
    for kw, inst in TARGET_KEYWORDS.items():
        # Find all occurrences of this keyword
        pattern = re.compile(r'.{0,200}' + re.escape(kw) + r'.{0,200}', re.IGNORECASE)
        for match in pattern.finditer(text):
            context = match.group(0)
            # Extract names from context
            name_pattern = r'\b([A-Z][a-z]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-z]+(?:-[A-Z][a-z]+)?)\b'
            names = re.findall(name_pattern, context)
            skip_words = {'Table', 'Figure', 'Section', 'Abstract', 'Introduction',
                         'Related', 'Design', 'System', 'Model', 'Method', 'Data',
                         'User', 'Large', 'Language', 'Learning', 'Deep', 'Neural',
                         'Machine', 'Artificial', 'Natural', 'Human', 'Computer',
                         'Intelligent', 'Educational', 'Student', 'Teacher',
                         'United States', 'New York', 'San Francisco', 'Los Angeles',
                         'Massachusetts', 'California', 'Carnegie Mellon', 'Institute',
                         'Technology', 'University', 'Department', 'School', 'College',
                         'Sciences', 'Engineering', 'Computer Science', 'Information'}
            for name in names:
                name = name.strip()
                if any(w in name for w in skip_words):
                    continue
                if len(name.split()) < 2:
                    continue
                # Avoid duplicating
                existing = [c['name'] for c in candidates]
                if name not in existing:
                    candidates.append({
                        'name': name,
                        'institution': inst,
                        'venue': venue,
                        'year': year,
                    })

    return candidates


# ── Main pipeline ────────────────────────────────────────────────────────────

def process_proceedings(proc_info, db, existing_names):
    """Process one proceedings URL. Returns list of newly added authors."""
    venue = proc_info['venue']
    year = proc_info['year']
    url = proc_info['url']
    source = proc_info['source']

    print(f"\nProcessing {venue} {year} ({source})...")
    print(f"  URL: {url}")

    # Use OpenAlex to get papers from this venue+year instead of scraping
    # This is more reliable than scraping ACM DL which has bot protection
    added = []

    # Query OpenAlex for papers from this venue in this year
    venue_query = venue.replace('@', ' ')
    if venue == 'CHI':
        venue_filter = 'CHI'
        venue_names = ['CHI', 'Conference on Human Factors in Computing Systems',
                      'Proceedings of the CHI Conference']
    elif venue == 'SIGCSE':
        venue_names = ['SIGCSE', 'Technical Symposium on Computer Science Education',
                      'ACM SIGCSE Technical Symposium']
    elif venue == 'L@S':
        venue_names = ['Learning @ Scale', 'L@S', 'ACM Conference on Learning at Scale']
    elif venue == 'ICER':
        venue_names = ['ICER', 'International Computing Education Research']
    elif venue == 'ITiCSE':
        venue_names = ['ITiCSE', 'Innovation and Technology in Computer Science Education']
    elif venue == 'AIED':
        venue_names = ['AIED', 'Artificial Intelligence in Education',
                      'International Conference on Artificial Intelligence in Education']
    elif venue == 'EDM':
        venue_names = ['EDM', 'Educational Data Mining',
                      'International Conference on Educational Data Mining']
    else:
        venue_names = [venue]

    # Search OpenAlex for papers from these venues
    target_insts = ['MIT', 'Carnegie Mellon', 'Stanford', 'UC San Diego']
    authors_found = set()

    for inst_name in target_insts:
        if inst_name == 'MIT':
            openalex_inst = 'I63966007'  # MIT OpenAlex ID
            inst_label = 'MIT'
        elif inst_name == 'Carnegie Mellon':
            openalex_inst = 'I74973139'  # CMU OpenAlex ID
            inst_label = 'CMU'
        elif inst_name == 'Stanford':
            openalex_inst = 'I97018004'  # Stanford OpenAlex ID
            inst_label = 'Stanford'
        elif inst_name == 'UC San Diego':
            openalex_inst = 'I36258959'  # UCSD OpenAlex ID
            inst_label = 'UCSD'

        try:
            # Search for papers from this institution in this venue/year
            print(f"  Querying OpenAlex for {inst_label} authors at {venue} {year}...")

            # Try each venue name variation
            papers_found = []
            for vname in venue_names[:2]:  # Try first 2 variations
                try:
                    resp = requests.get(
                        'https://api.openalex.org/works',
                        params={
                            'filter': f'institutions.id:{openalex_inst},publication_year:{year}',
                            'search': vname,
                            'per-page': 50,
                            'select': 'id,title,authorships,publication_year,primary_location,cited_by_count',
                        },
                        headers={'User-Agent': 'mailto:research@example.com'},
                        timeout=20
                    )
                    if resp.ok:
                        results = resp.json().get('results', [])
                        # Filter to only papers that seem to be from this venue
                        for r in results:
                            src = ((r.get('primary_location') or {}).get('source') or {})
                            src_name = (src.get('display_name') or '').lower()
                            # Check if source matches venue
                            venue_match = any(
                                kw.lower() in src_name
                                for kw in venue_names
                            )
                            # Also check title keywords for conference papers
                            title = (r.get('title') or '').lower()
                            if venue_match or any(vn.lower() in src_name for vn in venue_names):
                                papers_found.append(r)
                    time.sleep(0.3)
                except Exception as e:
                    print(f"    Error querying {vname}: {e}")
                    continue

            if papers_found:
                print(f"  Found {len(papers_found)} potential {venue} {year} papers from {inst_label}")

            # Extract unique authors from these papers
            for paper in papers_found:
                authorships = paper.get('authorships', [])
                for authorship in authorships:
                    author = authorship.get('author') or {}
                    author_name = author.get('display_name', '')
                    if not author_name:
                        continue

                    # Check if this author is from our target institution
                    author_insts = authorship.get('institutions', [])
                    is_target = False
                    for ai in author_insts:
                        ai_name = (ai.get('display_name') or '').lower()
                        if inst_name.lower().replace(' ', '') in ai_name.replace(' ', ''):
                            is_target = True
                            break
                        # Also check by ID
                        if ai.get('id', '').endswith(openalex_inst.lstrip('I')):
                            is_target = True
                            break

                    if is_target and author_name not in authors_found:
                        authors_found.add(author_name)
                        if author_name.lower().strip() not in existing_names:
                            print(f"  Found target author: {author_name} ({inst_label}) at {venue} {year}")

        except Exception as e:
            print(f"  Exception for {inst_label} at {venue} {year}: {e}")
            continue

    # Now process each found author
    print(f"\n  Total unique target-institution authors found for {venue} {year}: {len(authors_found)}")

    for i, author_name in enumerate(authors_found):
        if author_name.lower().strip() in existing_names:
            print(f"  Skipping {author_name} (already in DB)")
            continue

        # Detect institution
        inst_label = 'Unknown'
        # Re-query to find institution
        # Since we found them through institution search, we need to track it
        # For now, do a quick lookup
        try:
            resp = requests.get(
                'https://api.openalex.org/authors',
                params={
                    'search': author_name,
                    'per-page': 3,
                    'select': 'id,display_name,affiliations,works_count,cited_by_count,summary_stats',
                },
                headers={'User-Agent': 'mailto:research@example.com'},
                timeout=15
            )
            if resp.ok:
                results = resp.json().get('results', [])
                for r in results:
                    if author_name.split()[-1].lower() in r.get('display_name', '').lower():
                        affs = r.get('affiliations', [])
                        for aff in affs:
                            aff_name = (aff.get('institution') or {}).get('display_name', '').lower()
                            detected = detect_institution(aff_name)
                            if detected:
                                inst_label = detected
                                break
                        break
            time.sleep(0.2)
        except Exception:
            pass

        if inst_label == 'Unknown':
            # Default based on which institution search found them
            # This is approximate; skip if we can't confirm
            print(f"  Could not confirm institution for {author_name}, skipping")
            continue

        print(f"\n  Scoring {i+1}/{len(authors_found)}: {author_name} ({inst_label})...")

        try:
            oa_author_id, role, author_stats, works = get_author_works(author_name, inst_label)

            if not works:
                print(f"  No works found for {author_name}")
                continue

            scoring = score_researcher(
                name=author_name,
                institution=inst_label,
                role=role or 'phd_student',
                papers=works,
            )
            score = scoring.get('score', 0)
            decision = "INCLUDED" if score >= 5 else "EXCLUDED"
            print(f"  score={score} → {decision}")
            print(f"  Reason: {scoring.get('reason', '')[:100]}...")

            if score >= 5:
                db_current = load_db()
                existing_names_current = {c['name'].lower().strip() for c in db_current.get('collaborators', [])}

                if author_name.lower().strip() not in existing_names_current:
                    saved = save_entry(
                        db_current, author_name, inst_label, role or 'phd_student',
                        oa_author_id, author_stats, works, scoring, venue
                    )
                    if saved:
                        db_reloaded = load_db()
                        print(f"  Added {author_name} (score={score}, {inst_label}). DB total: {db_reloaded['total']}")
                        existing_names.add(author_name.lower().strip())
                        added.append(author_name)
                else:
                    print(f"  {author_name} already in DB (concurrent add)")

        except Exception as e:
            print(f"  Exception scoring {author_name}: {e}")
            continue

        time.sleep(0.5)  # Be respectful of APIs

    return added


def wait_for_agent1(max_wait=180, interval=15):
    """Wait for Agent 1's file, up to max_wait seconds."""
    waited = 0
    while waited < max_wait:
        if AGENT1_FILE.exists():
            print(f"Agent 1's file found after {waited}s!")
            return True
        print(f"Waiting for Agent 1... ({waited}s/{max_wait}s)")
        time.sleep(interval)
        waited += interval
    return False


def main():
    print("="*60)
    print("Agent 2: Conference Proceedings Scraper")
    print("="*60)

    # Load existing DB
    db = load_db()
    existing_names = {c['name'].lower().strip() for c in db.get('collaborators', [])}
    print(f"Existing DB: {db.get('total', 0)} collaborators")
    print(f"Existing names: {sorted(existing_names)[:5]}...")

    # Start with hardcoded known URLs immediately
    urls_to_process = list(KNOWN_URLS)

    # Check if Agent 1's file already exists
    if AGENT1_FILE.exists():
        try:
            agent1_data = json.loads(AGENT1_FILE.read_text())
            agent1_urls = agent1_data if isinstance(agent1_data, list) else agent1_data.get('urls', [])
            print(f"Agent 1 found {len(agent1_urls)} URLs")
            # Merge, deduplicating by url
            known_url_set = {u['url'] for u in urls_to_process}
            for u in agent1_urls:
                if u.get('url') not in known_url_set:
                    urls_to_process.append(u)
                    known_url_set.add(u['url'])
        except Exception as e:
            print(f"Could not load Agent 1's file: {e}")
    else:
        print("Agent 1's file not found yet — proceeding with hardcoded URLs")
        # Don't wait — process immediately and check for Agent 1 periodically

    print(f"\nProcessing {len(urls_to_process)} conference URLs total")

    # Statistics
    stats = {
        'venues_processed': [],
        'papers_found': {},
        'authors_found': 0,
        'authors_added': 0,
        'failed_urls': [],
    }

    total_added = []

    for proc_info in urls_to_process:
        venue = proc_info['venue']
        year = proc_info['year']
        key = f"{venue} {year}"

        print(f"\n{'='*50}")
        print(f"Processing: {key}")
        print(f"{'='*50}")

        try:
            # Reload existing names before each venue (in case concurrent additions)
            db = load_db()
            existing_names = {c['name'].lower().strip() for c in db.get('collaborators', [])}

            added = process_proceedings(proc_info, db, existing_names)
            total_added.extend(added)
            stats['venues_processed'].append(key)
            stats['authors_added'] += len(added)

        except Exception as e:
            print(f"FAILED processing {key}: {e}")
            stats['failed_urls'].append({'url': proc_info['url'], 'error': str(e)})
            continue

        # Check if Agent 1's file appeared (merge new URLs)
        if not AGENT1_FILE.exists() is False and AGENT1_FILE.exists():
            try:
                agent1_data = json.loads(AGENT1_FILE.read_text())
                agent1_urls = agent1_data if isinstance(agent1_data, list) else agent1_data.get('urls', [])
                processed_urls = {u['url'] for u in urls_to_process}
                new_count = 0
                for u in agent1_urls:
                    if u.get('url') not in processed_urls:
                        urls_to_process.append(u)
                        processed_urls.add(u['url'])
                        new_count += 1
                if new_count:
                    print(f"\nMerged {new_count} new URLs from Agent 1")
            except Exception:
                pass

    # Final report
    final_db = load_db()
    print("\n" + "="*60)
    print("FINAL REPORT")
    print("="*60)
    print(f"Venues processed: {len(stats['venues_processed'])}")
    print(f"  " + ", ".join(stats['venues_processed']))
    print(f"Total authors added this run: {stats['authors_added']}")
    print(f"Final DB total: {final_db.get('total', 0)}")

    # Breakdown by institution
    inst_counts = {}
    for c in final_db.get('collaborators', []):
        inst = c.get('institution', 'Unknown')
        inst_counts[inst] = inst_counts.get(inst, 0) + 1
    print(f"\nBy institution:")
    for inst, count in sorted(inst_counts.items(), key=lambda x: -x[1]):
        print(f"  {inst}: {count}")

    if stats['failed_urls']:
        print(f"\nFailed URLs ({len(stats['failed_urls'])}):")
        for f in stats['failed_urls']:
            print(f"  {f['url']}: {f['error'][:80]}")

    if total_added:
        print(f"\nNewly added collaborators:")
        for name in total_added:
            print(f"  - {name}")

    return final_db


if __name__ == '__main__':
    main()
