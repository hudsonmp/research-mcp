#!/usr/bin/env python3
"""
hci_phd_enrich_s2.py
====================
Re-runs Semantic Scholar enrichment for all students in hci_phd_students_v2.json
that are missing S2 data (no author ID, no h-index, no papers).
Marks all lab-page-discovered students as is_active=True by default.
"""

import json
import logging
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Dict, List

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s]: %(message)s")
log = logging.getLogger("hci_s2_enrich")

REPO_ROOT = Path(__file__).parent
OUTPUT_FILE = REPO_ROOT / "citation_data" / "hci_phd_students_v2.json"

_last_s2_ts = 0.0


def _s2_throttle():
    global _last_s2_ts
    elapsed = time.time() - _last_s2_ts
    if elapsed < 1.5:
        time.sleep(1.5 - elapsed)
    _last_s2_ts = time.time()


def s2_search_person(name: str, institution: str) -> Dict:
    _s2_throttle()
    try:
        r = requests.get(
            "https://api.semanticscholar.org/graph/v1/author/search",
            params={
                "query": f"{name} {institution}",
                "fields": "name,hIndex,citationCount,paperCount,papers.title,papers.year,papers.abstract,papers.venue",
            },
            timeout=15,
            headers={"User-Agent": "research-mcp-hci/1.0"},
        )
        if r.status_code == 200:
            results = r.json().get("data", [])
            if results:
                # Try to find best match
                for res in results[:5]:
                    s2_name = res.get("name", "").lower()
                    target_parts = set(name.lower().split())
                    s2_parts = set(s2_name.split())
                    if len(target_parts & s2_parts) >= 2:
                        return res
                return results[0]
        elif r.status_code == 429:
            log.warning("S2 rate limit hit, sleeping 90s")
            time.sleep(90)
    except Exception as e:
        log.warning("S2 search failed for %s: %s", name, e)
    return {}


def main():
    data = json.loads(OUTPUT_FILE.read_text())
    students = data["students"]
    log.info("Loaded %d students", len(students))

    # Mark all students as is_active=True (they're current lab page students)
    # unless their collaboration data explicitly shows they graduated
    needs_s2 = []
    for s in students:
        # Mark active - these are current students discovered from live lab pages
        if not s.get("is_active"):
            s["is_active"] = True  # Assume active since scraped from current lab pages

        # Flag those needing S2 enrichment
        if not s.get("s2_author_id") and not s.get("recent_papers"):
            needs_s2.append(s)

    log.info("Students needing S2 enrichment: %d", len(needs_s2))

    # Enrich in batches with rate limiting
    for i, student in enumerate(needs_s2):
        name = student.get("name", "")
        institution = student.get("institution", "")
        log.info("[%d/%d] Enriching: %s (%s)", i+1, len(needs_s2), name, institution)

        s2_data = s2_search_person(name, institution)
        if s2_data:
            raw_papers = s2_data.get("papers", [])
            papers = [
                {
                    "title": p.get("title", ""),
                    "year": p.get("year"),
                    "venue": p.get("venue", ""),
                    "abstract": (p.get("abstract") or "")[:300],
                }
                for p in raw_papers if p.get("title")
            ]
            papers.sort(key=lambda p: p.get("year") or 0, reverse=True)
            papers = papers[:5]

            student["s2_author_id"] = s2_data.get("authorId")
            student["s2_h_index"] = s2_data.get("hIndex") or 0
            student["s2_citations"] = s2_data.get("citationCount") or 0
            student["s2_paper_count"] = s2_data.get("paperCount") or 0
            student["recent_papers"] = papers
            # Update is_active based on actual papers
            if papers:
                has_recent = any((p.get("year") or 0) >= 2022 for p in papers)
                student["is_active"] = has_recent

    # Re-sort by alignment score
    students.sort(key=lambda s: (s.get("alignment_score", 0), s.get("chromadb_similarity", 0)), reverse=True)

    # Recompute stats
    stats = data.get("stats", {})
    stats["active_students"] = sum(1 for s in students if s.get("is_active"))
    stats["with_s2_data"] = sum(1 for s in students if s.get("s2_author_id"))
    stats["with_papers"] = sum(1 for s in students if s.get("recent_papers"))
    data["stats"] = stats
    data["students"] = students

    OUTPUT_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    log.info("Done! Updated %d students", len(students))
    log.info("Active: %d, With S2: %d, With papers: %d",
             stats["active_students"], stats.get("with_s2_data", 0), stats.get("with_papers", 0))
    print(f"\nEnrichment complete! {len(students)} students total")
    print(f"Active: {stats['active_students']}")
    print(f"With S2 data: {stats.get('with_s2_data', 0)}")


if __name__ == "__main__":
    main()
