#!/usr/bin/env python3
"""
Script to index all research papers into the vector database.
Run this once to populate the ChromaDB with all PDFs.
"""

from indexer import PaperIndexer
import sys


def main():
    """Run the indexing process."""
    print("="*60)
    print("RESEARCH PAPERS INDEXER")
    print("="*60)
    print()

    # Check if user wants to force reindex
    force = "--force" in sys.argv

    if force:
        print("WARNING: Force reindexing all papers (this may take a while)")
        response = input("Continue? (yes/no): ")
        if response.lower() != "yes":
            print("Aborted.")
            return

    # Create indexer and run
    indexer = PaperIndexer()

    print("\nStarting indexing process...")
    print("This may take 5-10 minutes for 94 papers.\n")

    try:
        stats = indexer.index_all(force=force)

        print("\n✓ Indexing completed successfully!")

    except Exception as e:
        print(f"\n✗ Error during indexing: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
