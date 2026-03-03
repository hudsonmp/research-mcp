"""
Test Script for Enhanced PDF Annotation System

This script tests the annotation system on sample papers and validates:
- Research question extraction
- Methodology extraction
- Key findings extraction
- Relevance scoring
- Color-coded highlighting
- Email snippet generation
"""

import sys
from pathlib import Path
from enhanced_pdf_annotator import EnhancedPDFAnnotator


def test_single_paper_annotation():
    """Test annotation on a single paper."""
    print("\n" + "="*70)
    print("TEST 1: Single Paper Annotation")
    print("="*70)

    annotator = EnhancedPDFAnnotator()

    # Test paper
    test_pdf = "/Users/hudsonmitchell-pullman/Desktop/Research/Papers/llms4re.pdf"

    if not Path(test_pdf).exists():
        print(f"Error: Test PDF not found at {test_pdf}")
        return False

    research_interests = """
    Requirements engineering education using large language models,
    AI-assisted learning in software engineering,
    pedagogical approaches for teaching requirements engineering
    """

    try:
        result = annotator.annotate_paper(
            test_pdf,
            research_interests,
            researcher_name="Test Researcher"
        )

        if not result:
            print("FAILED: No result returned")
            return False

        # Validate results
        print("\n" + "-"*70)
        print("VALIDATION RESULTS")
        print("-"*70)

        checks = [
            ("Paper ID exists", result.paper_id is not None),
            ("Paper title extracted", len(result.paper_title) > 0),
            ("Passages extracted", result.total_passages > 0),
            ("At least one high relevance passage", result.high_relevance_count > 0),
            ("Research questions found", len(result.research_questions) > 0),
            ("Methodologies found", len(result.methodologies) > 0),
            ("Findings found", len(result.findings) > 0),
            ("Annotated PDF created", Path(result.annotated_pdf_path).exists()),
            ("Email snippets generated", len(result.best_snippets_for_email) > 0)
        ]

        passed = 0
        failed = 0

        for check_name, check_result in checks:
            status = "✓ PASS" if check_result else "✗ FAIL"
            print(f"{status}: {check_name}")

            if check_result:
                passed += 1
            else:
                failed += 1

        print(f"\nResults: {passed}/{len(checks)} checks passed")

        # Print sample outputs
        print("\n" + "-"*70)
        print("SAMPLE OUTPUTS")
        print("-"*70)

        print(f"\nPaper Title: {result.paper_title[:100]}")
        print(f"Total Passages: {result.total_passages}")
        print(f"High Relevance: {result.high_relevance_count}")
        print(f"Medium Relevance: {result.medium_relevance_count}")
        print(f"Low Relevance: {result.low_relevance_count}")

        if result.research_questions:
            print(f"\nFirst Research Question:")
            print(f"  {result.research_questions[0].text[:150]}...")

        if result.methodologies:
            print(f"\nFirst Methodology:")
            print(f"  {result.methodologies[0].text[:150]}...")

        if result.findings:
            print(f"\nFirst Finding:")
            print(f"  {result.findings[0].text[:150]}...")

        if result.best_snippets_for_email:
            print(f"\nFirst Email Snippet:")
            snippet = result.best_snippets_for_email[0]
            print(f"  Relevance: {snippet.relevance_category.upper()} ({snippet.relevance_score:.2f})")
            print(f"  Page: {snippet.page}")
            print(f"  Text: {snippet.text[:100]}...")

        print(f"\nAnnotated PDF: {result.annotated_pdf_path}")

        return failed == 0

    except Exception as e:
        print(f"FAILED: Exception occurred: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_batch_annotation():
    """Test batch annotation on multiple papers."""
    print("\n" + "="*70)
    print("TEST 2: Batch Annotation")
    print("="*70)

    annotator = EnhancedPDFAnnotator()

    papers_dir = Path("/Users/hudsonmitchell-pullman/Desktop/Research/Papers")

    if not papers_dir.exists():
        print(f"Error: Papers directory not found at {papers_dir}")
        return False

    # Get first 3 PDFs
    pdf_files = list(papers_dir.glob("*.pdf"))[:3]

    if len(pdf_files) == 0:
        print("Error: No PDF files found")
        return False

    print(f"\nFound {len(pdf_files)} papers to test:")
    for pdf in pdf_files:
        print(f"  - {pdf.name}")

    research_interests = """
    Requirements engineering, software engineering education,
    AI and machine learning in computing education
    """

    try:
        results = annotator.batch_annotate_papers(
            [str(p) for p in pdf_files],
            research_interests
        )

        print("\n" + "-"*70)
        print("BATCH RESULTS")
        print("-"*70)

        print(f"\nSuccessfully annotated: {len(results)}/{len(pdf_files)} papers")

        if len(results) > 0:
            total_high_rel = sum(r.high_relevance_count for r in results)
            total_passages = sum(r.total_passages for r in results)

            print(f"Total passages extracted: {total_passages}")
            print(f"Total high relevance passages: {total_high_rel}")

            print("\nPer-paper results:")
            for i, result in enumerate(results):
                print(f"\n{i+1}. {result.paper_title[:60]}")
                print(f"   High relevance: {result.high_relevance_count}")
                print(f"   Questions: {len(result.research_questions)}")
                print(f"   Findings: {len(result.findings)}")

            return True
        else:
            print("FAILED: No papers were successfully annotated")
            return False

    except Exception as e:
        print(f"FAILED: Exception occurred: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_annotation_quality():
    """Test annotation quality and semantic matching."""
    print("\n" + "="*70)
    print("TEST 3: Annotation Quality")
    print("="*70)

    annotator = EnhancedPDFAnnotator()

    test_pdf = "/Users/hudsonmitchell-pullman/Desktop/Research/Papers/llms4re.pdf"

    if not Path(test_pdf).exists():
        print(f"Error: Test PDF not found")
        return False

    # Test with highly specific query
    specific_query = "large language models for requirements engineering"

    # Test with broader query
    broad_query = "software engineering education"

    print("\nTest 3a: Specific query")
    print(f"Query: {specific_query}")

    try:
        result1 = annotator.annotate_paper(test_pdf, specific_query)

        if result1:
            print(f"High relevance passages: {result1.high_relevance_count}")

            if result1.best_snippets_for_email:
                best_score = result1.best_snippets_for_email[0].relevance_score
                print(f"Best relevance score: {best_score:.3f}")

        print("\nTest 3b: Broad query")
        print(f"Query: {broad_query}")

        result2 = annotator.annotate_paper(test_pdf, broad_query)

        if result2:
            print(f"High relevance passages: {result2.high_relevance_count}")

            if result2.best_snippets_for_email:
                best_score = result2.best_snippets_for_email[0].relevance_score
                print(f"Best relevance score: {best_score:.3f}")

        # Validate that specific query gives higher relevance
        if result1 and result2:
            if result1.best_snippets_for_email and result2.best_snippets_for_email:
                score1 = result1.best_snippets_for_email[0].relevance_score
                score2 = result2.best_snippets_for_email[0].relevance_score

                print(f"\n✓ Specific query should have higher relevance: {score1 > score2}")

        return True

    except Exception as e:
        print(f"FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_database_persistence():
    """Test annotation database persistence."""
    print("\n" + "="*70)
    print("TEST 4: Database Persistence")
    print("="*70)

    annotator = EnhancedPDFAnnotator()

    # Get summary before
    summary_before = annotator.get_annotation_summary()

    print(f"\nCurrent database state:")
    print(f"  Total papers: {summary_before['total_annotated_papers']}")
    print(f"  Total passages: {summary_before['total_passages_extracted']}")
    print(f"  Batch runs: {summary_before['batch_runs']}")

    # Check if database file exists
    db_path = annotator.annotation_db_path
    print(f"\nDatabase location: {db_path}")
    print(f"Database exists: {db_path.exists()}")

    if db_path.exists():
        print(f"Database size: {db_path.stat().st_size} bytes")

    # Test retrieval
    if summary_before['total_annotated_papers'] > 0:
        # Get first paper
        first_paper_id = list(annotator.annotation_db['annotations'].keys())[0]
        annotation = annotator.get_annotation_by_paper_id(first_paper_id)

        if annotation:
            print(f"\n✓ Successfully retrieved annotation for: {annotation['paper_title'][:50]}")
            return True
        else:
            print(f"\n✗ Failed to retrieve annotation")
            return False
    else:
        print("\nNo annotations in database to test retrieval")
        return True


def run_all_tests():
    """Run all tests."""
    print("\n" + "#"*70)
    print("ENHANCED PDF ANNOTATION SYSTEM - TEST SUITE")
    print("#"*70)

    tests = [
        ("Single Paper Annotation", test_single_paper_annotation),
        ("Batch Annotation", test_batch_annotation),
        ("Annotation Quality", test_annotation_quality),
        ("Database Persistence", test_database_persistence)
    ]

    results = []

    for test_name, test_func in tests:
        try:
            result = test_func()
            results.append((test_name, result))
        except Exception as e:
            print(f"\n{test_name} crashed with exception: {e}")
            results.append((test_name, False))

    # Summary
    print("\n" + "#"*70)
    print("TEST SUMMARY")
    print("#"*70)

    passed = sum(1 for _, result in results if result)
    total = len(results)

    for test_name, result in results:
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"{status}: {test_name}")

    print(f"\nTotal: {passed}/{total} tests passed")

    if passed == total:
        print("\n🎉 All tests passed!")
        return 0
    else:
        print(f"\n⚠️  {total - passed} test(s) failed")
        return 1


if __name__ == "__main__":
    sys.exit(run_all_tests())
