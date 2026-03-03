#!/usr/bin/env python3
"""
Generate interactive visualizations from citation analysis data.
"""

import json
from pathlib import Path
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots

def load_citation_data():
    """Load citation analysis JSON."""
    data_file = Path("citation_data/citation_analysis.json")
    with open(data_file) as f:
        return json.load(f)

def create_researcher_bar_chart(data):
    """Create bar chart of top researchers by citation count."""
    researchers = data['top_researchers']

    fig = go.Figure()

    # Sort by citation count
    sorted_researchers = sorted(researchers, key=lambda x: x['citation_count'], reverse=True)

    names = [r['name'] for r in sorted_researchers[:15]]
    citations = [r['citation_count'] for r in sorted_researchers[:15]]
    scores = [r['score'] for r in sorted_researchers[:15]]
    institutions = [r['institution'] for r in sorted_researchers[:15]]

    # Color by relevance score
    colors = [f'rgb({255-s*25}, {100+s*15}, {s*25})' for s in scores]

    fig.add_trace(go.Bar(
        y=names[::-1],  # Reverse for top-to-bottom
        x=citations[::-1],
        orientation='h',
        marker=dict(color=colors[::-1]),
        text=[f"{c} citations<br>Score: {s}/10" for c, s in zip(citations[::-1], scores[::-1])],
        textposition='auto',
        hovertemplate='<b>%{y}</b><br>' +
                      '%{customdata}<br>' +
                      'Citations: %{x}<br>' +
                      '<extra></extra>',
        customdata=institutions[::-1]
    ))

    fig.update_layout(
        title=dict(
            text='Top Researchers by Citation Count in Your Corpus',
            font=dict(size=20)
        ),
        xaxis_title='Citations in Your Papers',
        yaxis_title='',
        height=600,
        template='plotly_white',
        margin=dict(l=200, r=50, t=80, b=50)
    )

    return fig

def create_relevance_scatter(data):
    """Create scatter plot of citation count vs relevance score."""
    researchers = data['top_researchers']

    fig = go.Figure()

    names = [r['name'] for r in researchers]
    citations = [r['citation_count'] for r in researchers]
    scores = [r['score'] for r in researchers]
    institutions = [r['institution'] for r in researchers]

    # Size based on citation count
    sizes = [max(10, c * 2) for c in citations]

    fig.add_trace(go.Scatter(
        x=citations,
        y=scores,
        mode='markers+text',
        marker=dict(
            size=sizes,
            color=scores,
            colorscale='Viridis',
            showscale=True,
            colorbar=dict(title="Relevance<br>Score"),
            line=dict(width=1, color='white')
        ),
        text=names,
        textposition='top center',
        textfont=dict(size=9),
        hovertemplate='<b>%{text}</b><br>' +
                      '%{customdata}<br>' +
                      'Citations: %{x}<br>' +
                      'Relevance: %{y}/10<br>' +
                      '<extra></extra>',
        customdata=institutions
    ))

    fig.update_layout(
        title=dict(
            text='Researcher Relevance vs Citation Frequency',
            font=dict(size=20)
        ),
        xaxis_title='Citations in Your Corpus',
        yaxis_title='Relevance Score (1-10)',
        height=600,
        template='plotly_white',
        yaxis=dict(range=[5, 11]),
        showlegend=False
    )

    return fig

def create_institution_sunburst(data):
    """Create sunburst chart of researchers by institution."""
    researchers = data['top_researchers']

    # Group by institution
    institution_groups = {}
    for r in researchers:
        inst = r['institution']
        if inst not in institution_groups:
            institution_groups[inst] = []
        institution_groups[inst].append(r)

    # Build hierarchical data
    labels = ['All Researchers']
    parents = ['']
    values = [len(researchers)]
    colors_list = [0]

    for inst, researchers_list in institution_groups.items():
        labels.append(inst)
        parents.append('All Researchers')
        values.append(len(researchers_list))
        colors_list.append(sum(r['score'] for r in researchers_list) / len(researchers_list))

        for r in researchers_list:
            labels.append(f"{r['name']} ({r['score']}/10)")
            parents.append(inst)
            values.append(r['citation_count'])
            colors_list.append(r['score'])

    fig = go.Figure(go.Sunburst(
        labels=labels,
        parents=parents,
        values=values,
        marker=dict(
            colors=colors_list,
            colorscale='RdYlGn',
            cmid=7,
            colorbar=dict(title="Relevance<br>Score")
        ),
        branchvalues="total",
        hovertemplate='<b>%{label}</b><br>%{value}<br><extra></extra>'
    ))

    fig.update_layout(
        title=dict(
            text='Researchers by Institution',
            font=dict(size=20)
        ),
        height=700,
        template='plotly_white'
    )

    return fig

def create_dashboard(data):
    """Create comprehensive dashboard."""
    researchers = data['top_researchers']

    # Create subplots
    fig = make_subplots(
        rows=2, cols=2,
        subplot_titles=(
            'Top 10 Researchers',
            'Research Network Stats',
            'Relevance Distribution',
            'Citation Distribution'
        ),
        specs=[
            [{"type": "bar"}, {"type": "indicator"}],
            [{"type": "histogram"}, {"type": "histogram"}]
        ],
        vertical_spacing=0.15,
        horizontal_spacing=0.12
    )

    # Top 10 bar chart
    top10 = sorted(researchers, key=lambda x: x['citation_count'], reverse=True)[:10]
    fig.add_trace(
        go.Bar(
            y=[r['name'] for r in top10][::-1],
            x=[r['citation_count'] for r in top10][::-1],
            orientation='h',
            marker_color='rgb(100, 150, 200)',
            showlegend=False
        ),
        row=1, col=1
    )

    # Stats indicators
    fig.add_trace(
        go.Indicator(
            mode="number+delta",
            value=data['total_citations'],
            title={"text": "Total Citations"},
            delta={'reference': 2000, 'relative': False},
            number={'font': {'size': 40}}
        ),
        row=1, col=2
    )

    # Relevance score distribution
    scores = [r['score'] for r in researchers]
    fig.add_trace(
        go.Histogram(
            x=scores,
            nbinsx=5,
            marker_color='rgb(150, 100, 200)',
            showlegend=False
        ),
        row=2, col=1
    )

    # Citation count distribution
    citations = [r['citation_count'] for r in researchers]
    fig.add_trace(
        go.Histogram(
            x=citations,
            marker_color='rgb(200, 100, 150)',
            showlegend=False
        ),
        row=2, col=2
    )

    fig.update_xaxes(title_text="Citations", row=1, col=1)
    fig.update_xaxes(title_text="Relevance Score", row=2, col=1)
    fig.update_xaxes(title_text="Citation Count", row=2, col=2)

    fig.update_layout(
        title_text=f"Citation Network Analysis - {data['papers_analyzed']} Papers",
        height=800,
        showlegend=False,
        template='plotly_white'
    )

    return fig

def main():
    """Generate all visualizations."""
    print("=" * 60)
    print("CITATION NETWORK VISUALIZATIONS")
    print("=" * 60)
    print()

    # Load data
    print("Loading citation data...")
    data = load_citation_data()
    print(f"✓ Loaded data for {len(data['top_researchers'])} researchers")
    print(f"  - Papers analyzed: {data['papers_analyzed']}")
    print(f"  - Total citations: {data['total_citations']}")
    print()

    output_dir = Path("citation_data")
    output_dir.mkdir(exist_ok=True)

    # Generate visualizations
    print("Generating visualizations...")

    # 1. Researcher bar chart
    fig1 = create_researcher_bar_chart(data)
    file1 = output_dir / "researchers_bar_chart.html"
    fig1.write_html(file1)
    print(f"✓ Researcher bar chart: {file1}")

    # 2. Relevance scatter
    fig2 = create_relevance_scatter(data)
    file2 = output_dir / "relevance_scatter.html"
    fig2.write_html(file2)
    print(f"✓ Relevance scatter plot: {file2}")

    # 3. Institution sunburst
    fig3 = create_institution_sunburst(data)
    file3 = output_dir / "institution_sunburst.html"
    fig3.write_html(file3)
    print(f"✓ Institution sunburst: {file3}")

    # 4. Dashboard
    fig4 = create_dashboard(data)
    file4 = output_dir / "citation_dashboard.html"
    fig4.write_html(file4)
    print(f"✓ Interactive dashboard: {file4}")

    print()
    print("=" * 60)
    print("Visualization complete!")
    print(f"Open files in: {output_dir.absolute()}")
    print("=" * 60)

if __name__ == "__main__":
    main()
