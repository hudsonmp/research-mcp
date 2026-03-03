#!/usr/bin/env python3
"""
Interactive visualization tool for research citation networks.
"""
import json
import networkx as nx
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import plotly.express as px
from pathlib import Path
from collections import Counter, defaultdict
import anthropic
import os


class ResearchNetworkVisualizer:
    """Create interactive visualizations of research networks."""

    def __init__(self, citation_data_dir: str):
        self.data_dir = Path(citation_data_dir)
        self.citations_db = self.load_json('citations_db.json')
        self.author_papers = self.load_json('author_papers.json')
        self.author_affiliations = self.load_json('author_affiliations.json')
        self.graph = nx.DiGraph()

    def load_json(self, filename: str) -> dict:
        """Load JSON data file."""
        filepath = self.data_dir / filename
        if filepath.exists():
            with open(filepath, 'r') as f:
                return json.load(f)
        return {}

    def build_citation_graph(self):
        """Build a network graph from citation data."""
        print("Building citation network graph...")

        # Add nodes for papers and authors
        for paper, citations in self.citations_db.items():
            self.graph.add_node(paper, type='paper', label=paper[:30])

            for citation in citations:
                authors = citation.get('authors', [])
                title = citation.get('title', 'Unknown')
                year = citation.get('year', 'Unknown')
                tags = citation.get('relevance_tags', [])

                # Add cited paper node
                cited_id = f"{title[:50]}_{year}"
                self.graph.add_node(
                    cited_id,
                    type='cited_paper',
                    title=title,
                    year=year,
                    tags=tags,
                    label=title[:40]
                )

                # Add edge from source paper to cited paper
                self.graph.add_edge(paper, cited_id)

                # Add author nodes
                for author in authors:
                    if author not in self.graph:
                        affiliation = self.author_affiliations.get(author, 'Unknown')
                        paper_count = len(self.author_papers.get(author, []))
                        self.graph.add_node(
                            author,
                            type='author',
                            affiliation=affiliation,
                            paper_count=paper_count,
                            label=author
                        )

                    # Connect author to cited paper
                    self.graph.add_edge(author, cited_id, relation='authored')

        print(f"✓ Graph built: {self.graph.number_of_nodes()} nodes, {self.graph.number_of_edges()} edges")

    def create_network_visualization(self, output_file: str = 'research_network.html'):
        """Create interactive network visualization with Plotly."""

        # Use spring layout for positioning
        pos = nx.spring_layout(self.graph, k=0.5, iterations=50, seed=42)

        # Separate nodes by type
        author_nodes = [n for n, d in self.graph.nodes(data=True) if d.get('type') == 'author']
        paper_nodes = [n for n, d in self.graph.nodes(data=True) if d.get('type') == 'paper']
        cited_nodes = [n for n, d in self.graph.nodes(data=True) if d.get('type') == 'cited_paper']

        # Create edge traces
        edge_trace = go.Scatter(
            x=[], y=[],
            line=dict(width=0.5, color='#888'),
            hoverinfo='none',
            mode='lines'
        )

        for edge in self.graph.edges():
            x0, y0 = pos[edge[0]]
            x1, y1 = pos[edge[1]]
            edge_trace['x'] += (x0, x1, None)
            edge_trace['y'] += (y0, y1, None)

        # Create author node trace
        author_trace = go.Scatter(
            x=[pos[node][0] for node in author_nodes],
            y=[pos[node][1] for node in author_nodes],
            mode='markers+text',
            hoverinfo='text',
            marker=dict(
                size=[self.graph.nodes[node].get('paper_count', 1) * 3 + 10 for node in author_nodes],
                color='#FF6B6B',
                line=dict(width=2, color='white')
            ),
            text=[self.graph.nodes[node].get('label', '') for node in author_nodes],
            textposition='top center',
            hovertext=[
                f"{node}<br>Papers: {self.graph.nodes[node].get('paper_count', 0)}<br>"
                f"Affiliation: {self.graph.nodes[node].get('affiliation', 'Unknown')}"
                for node in author_nodes
            ],
            name='Authors'
        )

        # Create source paper node trace
        paper_trace = go.Scatter(
            x=[pos[node][0] for node in paper_nodes],
            y=[pos[node][1] for node in paper_nodes],
            mode='markers',
            hoverinfo='text',
            marker=dict(
                size=15,
                color='#4ECDC4',
                symbol='square',
                line=dict(width=2, color='white')
            ),
            hovertext=[f"Source: {node}" for node in paper_nodes],
            name='Source Papers'
        )

        # Create cited paper node trace
        cited_trace = go.Scatter(
            x=[pos[node][0] for node in cited_nodes],
            y=[pos[node][1] for node in cited_nodes],
            mode='markers',
            hoverinfo='text',
            marker=dict(
                size=8,
                color='#95E1D3',
                line=dict(width=1, color='white')
            ),
            hovertext=[
                f"{self.graph.nodes[node].get('title', 'Unknown')}<br>"
                f"Year: {self.graph.nodes[node].get('year', 'Unknown')}"
                for node in cited_nodes
            ],
            name='Cited Papers'
        )

        # Create figure
        fig = go.Figure(
            data=[edge_trace, cited_trace, paper_trace, author_trace],
            layout=go.Layout(
                title='Research Citation Network',
                showlegend=True,
                hovermode='closest',
                margin=dict(b=0, l=0, r=0, t=40),
                xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
                yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
                plot_bgcolor='#F7F7F7'
            )
        )

        output_path = self.data_dir / output_file
        fig.write_html(output_path)
        print(f"✓ Network visualization saved: {output_path}")

        return fig

    def create_author_analysis_dashboard(self, output_file: str = 'author_analysis.html'):
        """Create a dashboard analyzing authors and research areas."""

        # Count papers per author
        author_counts = [(author, len(papers)) for author, papers in self.author_papers.items()]
        author_counts.sort(key=lambda x: x[1], reverse=True)
        top_authors = author_counts[:30]

        # Count research tags
        tag_counter = Counter()
        for papers in self.author_papers.values():
            for paper in papers:
                tag_counter.update(paper.get('tags', []))

        # Create subplots
        fig = make_subplots(
            rows=2, cols=2,
            subplot_titles=(
                'Top 30 Authors by Citations',
                'Research Areas Distribution',
                'Papers by Year',
                'Institution Distribution'
            ),
            specs=[[{'type': 'bar'}, {'type': 'pie'}],
                   [{'type': 'histogram'}, {'type': 'bar'}]]
        )

        # 1. Top authors bar chart
        fig.add_trace(
            go.Bar(
                x=[a[0] for a in top_authors],
                y=[a[1] for a in top_authors],
                marker_color='#FF6B6B',
                name='Citations'
            ),
            row=1, col=1
        )

        # 2. Research areas pie chart
        fig.add_trace(
            go.Pie(
                labels=list(tag_counter.keys()),
                values=list(tag_counter.values()),
                name='Research Areas'
            ),
            row=1, col=2
        )

        # 3. Papers by year histogram
        years = []
        for papers in self.author_papers.values():
            for paper in papers:
                year = paper.get('year', '')
                if year and year.isdigit():
                    years.append(int(year))

        fig.add_trace(
            go.Histogram(
                x=years,
                marker_color='#4ECDC4',
                name='Papers'
            ),
            row=2, col=1
        )

        # 4. Institution distribution
        institution_counter = Counter(self.author_affiliations.values())
        top_institutions = institution_counter.most_common(15)

        fig.add_trace(
            go.Bar(
                x=[i[0] for i in top_institutions],
                y=[i[1] for i in top_institutions],
                marker_color='#95E1D3',
                name='Authors'
            ),
            row=2, col=2
        )

        # Update layout
        fig.update_layout(
            title_text="Research Network Analysis Dashboard",
            showlegend=False,
            height=800
        )

        fig.update_xaxes(tickangle=45, row=1, col=1)
        fig.update_xaxes(tickangle=45, row=2, col=2)

        output_path = self.data_dir / output_file
        fig.write_html(output_path)
        print(f"✓ Author analysis dashboard saved: {output_path}")

        return fig

    def create_topic_clusters_visualization(self, output_file: str = 'topic_clusters.html'):
        """Visualize research topic clusters."""

        # Build topic co-occurrence network
        topic_graph = nx.Graph()

        for papers in self.author_papers.values():
            for paper in papers:
                tags = paper.get('tags', [])
                # Add edges between co-occurring tags
                for i, tag1 in enumerate(tags):
                    for tag2 in tags[i+1:]:
                        if topic_graph.has_edge(tag1, tag2):
                            topic_graph[tag1][tag2]['weight'] += 1
                        else:
                            topic_graph.add_edge(tag1, tag2, weight=1)

        # Position nodes
        pos = nx.spring_layout(topic_graph, k=1, iterations=50)

        # Create edge trace
        edge_trace = go.Scatter(
            x=[], y=[],
            line=dict(width=0.5, color='#888'),
            hoverinfo='none',
            mode='lines'
        )

        for edge in topic_graph.edges(data=True):
            x0, y0 = pos[edge[0]]
            x1, y1 = pos[edge[1]]
            edge_trace['x'] += (x0, x1, None)
            edge_trace['y'] += (y0, y1, None)

        # Create node trace
        node_trace = go.Scatter(
            x=[pos[node][0] for node in topic_graph.nodes()],
            y=[pos[node][1] for node in topic_graph.nodes()],
            mode='markers+text',
            hoverinfo='text',
            marker=dict(
                size=[topic_graph.degree(node) * 5 + 20 for node in topic_graph.nodes()],
                color=[topic_graph.degree(node) for node in topic_graph.nodes()],
                colorscale='Viridis',
                line=dict(width=2, color='white')
            ),
            text=list(topic_graph.nodes()),
            textposition='top center',
            hovertext=[
                f"{node}<br>Connections: {topic_graph.degree(node)}"
                for node in topic_graph.nodes()
            ]
        )

        # Create figure
        fig = go.Figure(
            data=[edge_trace, node_trace],
            layout=go.Layout(
                title='Research Topic Clusters',
                showlegend=False,
                hovermode='closest',
                margin=dict(b=0, l=0, r=0, t=40),
                xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
                yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
                plot_bgcolor='#F7F7F7'
            )
        )

        output_path = self.data_dir / output_file
        fig.write_html(output_path)
        print(f"✓ Topic clusters visualization saved: {output_path}")

        return fig


def main():
    """Main execution."""
    citation_data_dir = "/Users/hudsonmitchell-pullman/research-mcp/citation_data"

    if not Path(citation_data_dir).exists():
        print(f"Error: Citation data directory not found: {citation_data_dir}")
        print("Run citation_miner.py first to generate citation data.")
        return

    print("\n" + "="*60)
    print("RESEARCH NETWORK VISUALIZER")
    print("="*60 + "\n")

    viz = ResearchNetworkVisualizer(citation_data_dir)

    # Build network graph
    viz.build_citation_graph()

    # Create visualizations
    print("\nGenerating visualizations...")
    viz.create_network_visualization()
    viz.create_author_analysis_dashboard()
    viz.create_topic_clusters_visualization()

    print("\n" + "="*60)
    print("Visualization complete!")
    print(f"Open the HTML files in: {citation_data_dir}/")
    print("="*60)


if __name__ == "__main__":
    main()
