"""
Comprehensive Test Suite for PDF Snippet System

Tests all components of the snippet extraction and email formatting system.
"""

import json
from pathlib import Path
from pdf_annotator import PDFAnnotator, PassageType


class SnippetSystemTester:
    """Test suite for the snippet system."""

    def __init__(self):
        self.annotator = PDFAnnotator()
        self.papers_dir = Path("/Users/hudsonmitchell-pullman/Desktop/Research/Papers")
        self.test_results = []

    def run_all_tests(self):
        """Run all tests."""
        print("=" * 80)
        print("TESTING PDF SNIPPET SYSTEM")
        print("=" * 80)

        self.test_passage_extraction()
        self.test_snippet_classification()
        self.test_email_formatting()
        self.test_library_storage()
        self.test_email_generation()
        self.test_annotated_pdf()

        self.print_summary()

    def test_passage_extraction(self):
        """Test 1: Extract key passages from sample papers."""
        print("\n" + "=" * 80)
        print("TEST 1: Passage Extraction")
        print("=" * 80)

        # Test with 3 different papers
        test_cases = [
            {
                "paper": "llms4re.pdf",
                "query": "requirements engineering with large language models",
                "expected_min": 3
            },
            {
                "paper": "clarifyGPT.pdf",
                "query": "natural language processing requirements clarification",
                "expected_min": 3
            },
            {
                "paper": "endUserSoftwareEngineering.pdf",
                "query": "end user programming software engineering",
                "expected_min": 3
            }
        ]

        for i, test in enumerate(test_cases):
            print(f"\nTest Case {i+1}: {test['paper']}")
            print(f"Query: {test['query']}")

            paper_path = self.papers_dir / test["paper"]

            if not paper_path.exists():
                print(f"  ❌ SKIPPED: Paper not found")
                continue

            try:
                snippets = self.annotator.extract_key_passages(
                    str(paper_path),
                    test["query"],
                    top_k=5
                )

                success = len(snippets) >= test["expected_min"]
                status = "✓ PASS" if success else "✗ FAIL"

                print(f"  {status}: Extracted {len(snippets)} passages (expected >= {test['expected_min']})")

                # Show top passage
                if snippets:
                    top = snippets[0]
                    print(f"  Top Passage (score: {top.relevance_score:.3f}):")
                    print(f"    Type: {top.type}")
                    print(f"    Page: {top.page}")
                    print(f"    Text: {top.text[:100]}...")

                self.test_results.append({
                    "test": "passage_extraction",
                    "paper": test["paper"],
                    "success": success,
                    "snippets_found": len(snippets)
                })

            except Exception as e:
                print(f"  ✗ ERROR: {str(e)}")
                self.test_results.append({
                    "test": "passage_extraction",
                    "paper": test["paper"],
                    "success": False,
                    "error": str(e)
                })

    def test_snippet_classification(self):
        """Test 2: Verify passage type classification."""
        print("\n" + "=" * 80)
        print("TEST 2: Passage Type Classification")
        print("=" * 80)

        test_texts = [
            {
                "text": "We found that the approach significantly improved accuracy by 25%.",
                "expected_type": PassageType.KEY_FINDING
            },
            {
                "text": "Our methodology involves three main steps: data collection, analysis, and validation.",
                "expected_type": PassageType.METHODOLOGY
            },
            {
                "text": "However, there is a lack of research on this specific topic.",
                "expected_type": PassageType.RESEARCH_GAP
            },
            {
                "text": "Future work will explore the application of this method to other domains.",
                "expected_type": PassageType.FUTURE_WORK
            }
        ]

        for i, test in enumerate(test_texts):
            print(f"\nTest Case {i+1}:")
            print(f"Text: {test['text'][:60]}...")

            classified_type = self.annotator._classify_passage_type(test["text"])
            success = classified_type == test["expected_type"]
            status = "✓ PASS" if success else "✗ FAIL"

            print(f"  {status}: Classified as '{classified_type}' (expected '{test['expected_type']}')")

            self.test_results.append({
                "test": "classification",
                "success": success,
                "expected": test["expected_type"],
                "actual": classified_type
            })

    def test_email_formatting(self):
        """Test 3: Email formatting for different contexts."""
        print("\n" + "=" * 80)
        print("TEST 3: Email Formatting")
        print("=" * 80)

        paper_path = self.papers_dir / "llms4re.pdf"

        if not paper_path.exists():
            print("  ❌ SKIPPED: Test paper not found")
            return

        contexts = [
            "initial outreach",
            "collaboration proposal",
            "paper discussion"
        ]

        for context in contexts:
            print(f"\nContext: {context}")

            try:
                snippets = self.annotator.extract_key_passages(
                    str(paper_path),
                    f"{context} requirements engineering LLM",
                    top_k=2
                )

                if snippets:
                    snippet = snippets[0]
                    print(f"  ✓ Generated email snippet:")
                    print(f"  Type: {snippet.type}")
                    print(f"  Preview:")
                    lines = snippet.email_formatted.split('\n')
                    for line in lines[:4]:
                        print(f"    {line}")

                    self.test_results.append({
                        "test": "email_formatting",
                        "context": context,
                        "success": True
                    })
                else:
                    print(f"  ✗ No snippets generated")
                    self.test_results.append({
                        "test": "email_formatting",
                        "context": context,
                        "success": False
                    })

            except Exception as e:
                print(f"  ✗ ERROR: {str(e)}")
                self.test_results.append({
                    "test": "email_formatting",
                    "context": context,
                    "success": False,
                    "error": str(e)
                })

    def test_library_storage(self):
        """Test 4: Snippet library storage and retrieval."""
        print("\n" + "=" * 80)
        print("TEST 4: Library Storage and Retrieval")
        print("=" * 80)

        paper_path = self.papers_dir / "llms4re.pdf"

        if not paper_path.exists():
            print("  ❌ SKIPPED: Test paper not found")
            return

        try:
            # Extract and save snippets
            query = "test query for library"
            snippets = self.annotator.extract_key_passages(
                str(paper_path),
                query,
                top_k=3
            )

            print(f"\n1. Saving {len(snippets)} snippets to library...")
            self.annotator.save_snippets_to_library(str(paper_path), snippets, query)
            print("  ✓ Snippets saved")

            # Retrieve snippets
            paper_id = paper_path.stem
            retrieved = self.annotator.get_snippets_from_library(paper_id, query)

            success = len(retrieved) == len(snippets)
            status = "✓ PASS" if success else "✗ FAIL"

            print(f"\n2. Retrieving snippets from library...")
            print(f"  {status}: Retrieved {len(retrieved)} snippets (saved {len(snippets)})")

            # Test retrieval without specific query
            all_snippets = self.annotator.get_snippets_from_library(paper_id)
            print(f"\n3. Retrieved all snippets for paper: {len(all_snippets)} total")

            self.test_results.append({
                "test": "library_storage",
                "success": success,
                "saved": len(snippets),
                "retrieved": len(retrieved)
            })

        except Exception as e:
            print(f"  ✗ ERROR: {str(e)}")
            self.test_results.append({
                "test": "library_storage",
                "success": False,
                "error": str(e)
            })

    def test_email_generation(self):
        """Test 5: Complete email snippet generation workflow."""
        print("\n" + "=" * 80)
        print("TEST 5: Complete Email Generation Workflow")
        print("=" * 80)

        paper_path = self.papers_dir / "llms4re.pdf"

        if not paper_path.exists():
            print("  ❌ SKIPPED: Test paper not found")
            return

        try:
            result = self.annotator.generate_email_snippets(
                pdf_path=str(paper_path),
                researcher_name="Dr. Jane Smith",
                email_context="initial outreach",
                user_research_topic="AI-assisted requirements engineering education",
                top_k=3
            )

            success = (
                len(result["snippets"]) == 3 and
                "researcher_name" in result and
                "email_context" in result
            )

            status = "✓ PASS" if success else "✗ FAIL"

            print(f"\n{status}: Generated email snippets")
            print(f"  Researcher: {result['researcher_name']}")
            print(f"  Context: {result['email_context']}")
            print(f"  Snippets: {len(result['snippets'])}")

            # Display first snippet
            if result["snippets"]:
                first = result["snippets"][0]
                print(f"\n  First snippet:")
                print(f"    Type: {first['type']}")
                print(f"    Score: {first['relevance_score']:.3f}")
                print(f"    Page: {first['page']}")

            self.test_results.append({
                "test": "email_generation",
                "success": success,
                "snippets_generated": len(result["snippets"])
            })

        except Exception as e:
            print(f"  ✗ ERROR: {str(e)}")
            self.test_results.append({
                "test": "email_generation",
                "success": False,
                "error": str(e)
            })

    def test_annotated_pdf(self):
        """Test 6: Annotated PDF generation."""
        print("\n" + "=" * 80)
        print("TEST 6: Annotated PDF Generation")
        print("=" * 80)

        paper_path = self.papers_dir / "llms4re.pdf"

        if not paper_path.exists():
            print("  ❌ SKIPPED: Test paper not found")
            return

        try:
            # Extract passages
            snippets = self.annotator.extract_key_passages(
                str(paper_path),
                "requirements engineering",
                top_k=3
            )

            # Create annotated PDF
            print(f"\nCreating annotated PDF with {len(snippets)} highlights...")
            annotated_path = self.annotator.highlight_passage_in_pdf(
                str(paper_path),
                snippets
            )

            success = Path(annotated_path).exists()
            status = "✓ PASS" if success else "✗ FAIL"

            print(f"  {status}: Annotated PDF created")
            if success:
                size_mb = Path(annotated_path).stat().st_size / (1024 * 1024)
                print(f"  Path: {annotated_path}")
                print(f"  Size: {size_mb:.2f} MB")

            self.test_results.append({
                "test": "annotated_pdf",
                "success": success,
                "output_path": annotated_path if success else None
            })

        except Exception as e:
            print(f"  ✗ ERROR: {str(e)}")
            self.test_results.append({
                "test": "annotated_pdf",
                "success": False,
                "error": str(e)
            })

    def print_summary(self):
        """Print test summary."""
        print("\n" + "=" * 80)
        print("TEST SUMMARY")
        print("=" * 80)

        total_tests = len(self.test_results)
        passed = sum(1 for r in self.test_results if r.get("success", False))
        failed = total_tests - passed

        print(f"\nTotal Tests: {total_tests}")
        print(f"Passed: {passed} ✓")
        print(f"Failed: {failed} ✗")
        print(f"Success Rate: {(passed/total_tests)*100:.1f}%")

        if failed > 0:
            print("\nFailed Tests:")
            for result in self.test_results:
                if not result.get("success", False):
                    print(f"  - {result['test']}: {result.get('error', 'Unknown error')}")

        # Save results to file
        results_path = "/Users/hudsonmitchell-pullman/research-mcp/test_results.json"
        with open(results_path, 'w') as f:
            json.dump(self.test_results, f, indent=2)

        print(f"\nDetailed results saved to: {results_path}")


def main():
    """Run all tests."""
    tester = SnippetSystemTester()
    tester.run_all_tests()


if __name__ == "__main__":
    main()
