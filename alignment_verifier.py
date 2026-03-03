#!/usr/bin/env python3
"""
Alignment Verifier via Web Research

For each PhD student discovered, verifies alignment with user's research
by searching for their web profiles and calculating semantic similarity
between their research interests and user's notes.
"""

import json
import time
from pathlib import Path
from typing import List, Dict, Optional
from datetime import datetime
from sentence_transformers import SentenceTransformer
import chromadb
from chromadb.config import Settings


class AlignmentVerifier:
    """
    Verifies research alignment between PhD students and user's interests
    using web-sourced profile data and semantic similarity.
    """

    def __init__(
        self,
        notes_db_path: str = "/Users/hudsonmitchell-pullman/research-mcp/chroma_db_notes",
        model_name: str = "all-MiniLM-L6-v2"
    ):
        """
        Initialize alignment verifier.

        Args:
            notes_db_path: Path to notes ChromaDB
            model_name: Embedding model name
        """
        print("Initializing Alignment Verifier...")

        # Load embedding model
        self.embedding_model = SentenceTransformer(model_name)

        # Load notes database
        self.notes_client = chromadb.PersistentClient(
            path=notes_db_path,
            settings=Settings(anonymized_telemetry=False)
        )
        self.notes_collection = self.notes_client.get_collection("research_notes")

        # Cache user's research interests
        self._user_interests_embedding = None
        self._user_interests_text = None

        print("Initialization complete\n")

    def get_user_interests_embedding(self) -> List[float]:
        """
        Get aggregated embedding of user's research interests from notes.

        Returns:
            Embedding vector representing user's interests
        """
        if self._user_interests_embedding is not None:
            return self._user_interests_embedding

        # Get all notes
        notes_data = self.notes_collection.get()

        # Combine all note text
        all_text = " ".join(notes_data["documents"])
        self._user_interests_text = all_text

        # Generate embedding
        self._user_interests_embedding = self.embedding_model.encode(
            [all_text],
            show_progress_bar=False
        )[0].tolist()

        return self._user_interests_embedding

    def calculate_alignment_score(
        self,
        student_profile_text: str
    ) -> float:
        """
        Calculate alignment score between student's profile and user's interests.

        Args:
            student_profile_text: Student's research interests, bio, papers, etc.

        Returns:
            Alignment score (0-1, higher is better)
        """
        # Get user interests embedding
        user_embedding = self.get_user_interests_embedding()

        # Generate student profile embedding
        student_embedding = self.embedding_model.encode(
            [student_profile_text],
            show_progress_bar=False
        )[0]

        # Calculate cosine similarity
        from numpy import dot
        from numpy.linalg import norm

        similarity = dot(user_embedding, student_embedding) / (
            norm(user_embedding) * norm(student_embedding)
        )

        return float(similarity)

    def verify_student_alignment(
        self,
        student_name: str,
        student_profile: Dict
    ) -> Dict:
        """
        Verify alignment for a single PhD student.

        Args:
            student_name: Student's name
            student_profile: Student's S2 profile with papers

        Returns:
            Dict with alignment score and analysis
        """
        print(f"  Verifying: {student_name}")

        # Build profile text from available data
        profile_text_parts = []

        # Add bio/research interests if available
        if "research_interests" in student_profile:
            profile_text_parts.append(student_profile["research_interests"])

        # Add paper titles and abstracts
        papers = student_profile.get("papers", [])
        for paper in papers[:10]:  # Top 10 papers
            if "title" in paper:
                profile_text_parts.append(paper["title"])
            if "abstract" in paper and paper["abstract"]:
                profile_text_parts.append(paper["abstract"])

        # Combine profile text
        if not profile_text_parts:
            return {
                "student_name": student_name,
                "alignment_score": 0.0,
                "alignment_level": "unknown",
                "reason": "Insufficient profile data"
            }

        profile_text = " ".join(profile_text_parts)

        # Calculate alignment
        alignment_score = self.calculate_alignment_score(profile_text)

        # Determine alignment level
        if alignment_score >= 0.7:
            alignment_level = "high"
        elif alignment_score >= 0.5:
            alignment_level = "medium"
        elif alignment_score >= 0.3:
            alignment_level = "low"
        else:
            alignment_level = "minimal"

        result = {
            "student_name": student_name,
            "alignment_score": round(alignment_score, 3),
            "alignment_level": alignment_level,
            "papers_analyzed": len(papers[:10]),
            "profile_text_length": len(profile_text),
            "verified_at": datetime.now().isoformat()
        }

        print(f"    Alignment: {alignment_level} ({alignment_score:.3f})")

        return result

    def verify_students_batch(
        self,
        students_data: List[Dict],
        min_alignment: float = 0.5
    ) -> Dict:
        """
        Verify alignment for multiple students.

        Args:
            students_data: List of student profiles from PhD discovery
            min_alignment: Minimum alignment score to flag as high-alignment

        Returns:
            Dict with verification results
        """
        print("=" * 60)
        print("VERIFYING STUDENT ALIGNMENT")
        print("=" * 60)
        print(f"\nStudents to verify: {len(students_data)}")
        print(f"Minimum alignment threshold: {min_alignment}\n")

        verified_students = []
        high_alignment_students = []

        for student in students_data:
            student_name = student.get("name", "Unknown")

            # Verify alignment
            verification = self.verify_student_alignment(student_name, student)

            # Add original student data
            verified_student = {
                **student,
                **verification
            }

            verified_students.append(verified_student)

            # Flag high-alignment students
            if verification["alignment_score"] >= min_alignment:
                high_alignment_students.append(verified_student)

        # Sort by alignment score
        verified_students.sort(key=lambda x: x["alignment_score"], reverse=True)
        high_alignment_students.sort(key=lambda x: x["alignment_score"], reverse=True)

        result = {
            "total_students": len(students_data),
            "min_alignment_threshold": min_alignment,
            "high_alignment_count": len(high_alignment_students),
            "verified_students": verified_students,
            "high_alignment_students": high_alignment_students,
            "verified_at": datetime.now().isoformat()
        }

        # Print summary
        print(f"\n{'=' * 60}")
        print(f"VERIFICATION RESULTS")
        print(f"{'=' * 60}")
        print(f"Total students verified: {len(verified_students)}")
        print(f"High alignment (>= {min_alignment}): {len(high_alignment_students)}")
        print(f"\nTop 10 aligned students:\n")

        for i, student in enumerate(verified_students[:10], 1):
            print(f"{i}. {student['student_name']}")
            print(f"   Alignment: {student['alignment_level']} ({student['alignment_score']:.3f})")
            if "h_index" in student:
                print(f"   H-Index: {student['h_index']}")
            print()

        return result

    def save_results(self, results: Dict, output_path: str):
        """Save verification results to JSON."""
        with open(output_path, 'w') as f:
            json.dump(results, f, indent=2)
        print(f"\nResults saved to: {output_path}")


def main():
    """Run alignment verification."""
    # Load PhD students from previous step
    students_file = Path("/Users/hudsonmitchell-pullman/research-mcp/citation_data/phd_students_discovered.json")

    if not students_file.exists():
        print(f"Error: PhD students file not found at {students_file}")
        print("Please run PhD student discovery first.")
        return

    with open(students_file) as f:
        students_data = json.load(f)

    # Extract student list
    all_students = []
    for advisor_data in students_data.get("advisors", []):
        students = advisor_data.get("students", [])
        all_students.extend(students)

    print(f"Loaded {len(all_students)} PhD students")

    # Verify alignment
    verifier = AlignmentVerifier()
    results = verifier.verify_students_batch(
        all_students,
        min_alignment=0.5  # Threshold for "high alignment"
    )

    # Save results
    output_path = "/Users/hudsonmitchell-pullman/research-mcp/citation_data/verified_students.json"
    verifier.save_results(results, output_path)

    return results


if __name__ == "__main__":
    main()
