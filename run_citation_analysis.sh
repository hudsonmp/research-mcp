#!/bin/bash
# Run citation mining and visualization pipeline

echo "======================================"
echo "RESEARCH CITATION ANALYSIS PIPELINE"
echo "======================================"
echo ""

# Check for API key
if [ -z "$ANTHROPIC_API_KEY" ]; then
    echo "Error: ANTHROPIC_API_KEY not set"
    echo "Set it with: export ANTHROPIC_API_KEY=your_key_here"
    exit 1
fi

# Activate virtual environment
source venv/bin/activate

# Install dependencies
echo "Installing dependencies..."
pip install -q -r requirements.txt

echo ""
echo "======================================"
echo "STEP 1: Mine Citations from Papers"
echo "======================================"
python citation_miner.py

echo ""
echo "======================================"
echo "STEP 2: Generate Visualizations"
echo "======================================"
python research_visualizer.py

echo ""
echo "======================================"
echo "Analysis Complete!"
echo "======================================"
echo ""
echo "Results:"
echo "  - Citation data: citation_data/"
echo "  - Researcher analysis: citation_data/researcher_analysis.json"
echo "  - Network visualization: citation_data/research_network.html"
echo "  - Author dashboard: citation_data/author_analysis.html"
echo "  - Topic clusters: citation_data/topic_clusters.html"
echo ""
echo "Open the HTML files in your browser to explore the visualizations."
