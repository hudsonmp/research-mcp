"""
Batch PDF Annotation Script
Processes all papers in the Papers directory and generates AI annotations.
Run this script to pre-generate all annotation caches.
"""

import os
import sys
import json
import time
from pathlib import Path

# Add research-mcp to path
sys.path.insert(0, str(Path(__file__).parent))

from annotation_generator import generate_annotations, PAPERS_DIR, CACHE_DIR, CATEGORY_COLORS


def find_all_pdfs(papers_dir: Path) -> list:
    """Find all PDF files recursively."""
    pdfs = []
    for pdf_path in sorted(papers_dir.rglob("*.pdf")):
        # Skip very deep nesting (more than 2 levels deep)
        rel = pdf_path.relative_to(papers_dir)
        if len(rel.parts) <= 3:
            pdfs.append(pdf_path)
    return pdfs


def main():
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    # Find all PDFs
    pdfs = find_all_pdfs(PAPERS_DIR)
    print(f"Found {len(pdfs)} PDF files")

    # Stats
    success = 0
    skipped = 0
    errors = 0
    total_annotations = 0

    for i, pdf_path in enumerate(pdfs):
        filename = pdf_path.name
        cache_file = CACHE_DIR / f"{filename}.json"

        print(f"\n[{i+1}/{len(pdfs)}] Processing: {filename}")

        # Check if already cached with valid annotations
        if cache_file.exists():
            try:
                with open(cache_file, 'r') as f:
                    cached = json.load(f)
                n = cached.get("total_annotations", len(cached.get("annotations", [])))
                has_error = "error" in cached
                # Skip only if we have real annotations (not empty/errored cache)
                if n > 0 and not has_error:
                    print(f"  Already cached ({n} annotations), skipping")
                    total_annotations += n
                    skipped += 1
                    continue
                else:
                    # Cache is empty or errored - delete and regenerate
                    print(f"  Cache empty/errored ({cached.get('error', 'no annotations')}), regenerating...")
                    cache_file.unlink(missing_ok=True)
            except Exception as e:
                print(f"  Cache read error: {e}, will regenerate")
                cache_file.unlink(missing_ok=True)

        try:
            result = generate_annotations(str(pdf_path))

            if "error" in result and result["error"] in ("no text", "file_not_found"):
                print(f"  Error: {result['error']}")
                errors += 1
            else:
                # Save to cache
                with open(cache_file, 'w', encoding='utf-8') as f:
                    json.dump(result, f, indent=2, ensure_ascii=False)

                n = result.get("total_annotations", len(result.get("annotations", [])))
                total_annotations += n
                print(f"  Saved {n} annotations")
                success += 1

            # Small delay to respect API rate limits
            time.sleep(1)

        except KeyboardInterrupt:
            print("\n\nInterrupted by user")
            break
        except Exception as e:
            print(f"  Unexpected error: {e}")
            errors += 1
            # Save error marker so we don't retry
            with open(cache_file, 'w') as f:
                json.dump({
                    "filename": filename,
                    "title": filename,
                    "annotations": [],
                    "error": str(e)
                }, f)

    print(f"\n{'='*60}")
    print(f"Batch annotation complete!")
    print(f"  Processed: {success}")
    print(f"  Skipped (cached): {skipped}")
    print(f"  Errors: {errors}")
    print(f"  Total annotations generated: {total_annotations}")
    print(f"  Cache directory: {CACHE_DIR}")

    # Print summary of cache
    print(f"\nCache summary:")
    cached_files = list(CACHE_DIR.glob("*.json"))
    print(f"  {len(cached_files)} files cached")

    # Show category breakdown
    all_cats = {cat: 0 for cat in CATEGORY_COLORS}
    for cache_file in cached_files:
        try:
            with open(cache_file) as f:
                data = json.load(f)
            for ann in data.get("annotations", []):
                cat = ann.get("category", "RELEVANCE")
                if cat in all_cats:
                    all_cats[cat] += 1
        except Exception:
            pass

    print("\nAnnotation breakdown by category:")
    for cat, count in sorted(all_cats.items(), key=lambda x: -x[1]):
        print(f"  {cat}: {count}")


if __name__ == "__main__":
    main()
