/**
 * Annotated PDF Viewer Component
 *
 * React component for viewing and managing annotated research papers.
 * Displays:
 * - List of annotated papers with relevance scores
 * - Research questions, methodologies, and findings extracted
 * - Email-ready snippets
 * - Download links for annotated PDFs
 */

import React, { useState, useEffect } from 'react';
import {
  Card,
  CardHeader,
  CardContent,
  CardDescription,
  CardTitle
} from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Download, FileText, Lightbulb, FlaskConical, Target } from 'lucide-react';

interface Annotation {
  paper_id: string;
  paper_title: string;
  researcher_name: string;
  total_passages: number;
  high_relevance_count: number;
  medium_relevance_count: number;
  low_relevance_count: number;
  research_questions_count: number;
  methodologies_count: number;
  findings_count: number;
  annotated_pdf_path: string;
  annotation_timestamp: string;
  best_snippets_count: number;
}

interface AnnotationSummary {
  total_annotated_papers: number;
  total_passages_extracted: number;
  total_high_relevance_passages: number;
  last_updated: string;
  batch_runs: number;
}

const AnnotatedPDFViewer: React.FC = () => {
  const [annotations, setAnnotations] = useState<Annotation[]>([]);
  const [summary, setSummary] = useState<AnnotationSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [selectedPaper, setSelectedPaper] = useState<string | null>(null);

  const API_BASE = 'http://localhost:8000/api';

  useEffect(() => {
    fetchAnnotations();
    fetchSummary();
  }, []);

  const fetchAnnotations = async () => {
    try {
      const response = await fetch(`${API_BASE}/annotations/list/all`);
      const data = await response.json();
      setAnnotations(data.annotations || []);
    } catch (error) {
      console.error('Error fetching annotations:', error);
    } finally {
      setLoading(false);
    }
  };

  const fetchSummary = async () => {
    try {
      const response = await fetch(`${API_BASE}/annotations/summary`);
      const data = await response.json();
      setSummary(data);
    } catch (error) {
      console.error('Error fetching summary:', error);
    }
  };

  const downloadAnnotatedPDF = async (paperId: string) => {
    try {
      const response = await fetch(`${API_BASE}/annotations/${paperId}/pdf`);
      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${paperId}_annotated.pdf`;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      document.body.removeChild(a);
    } catch (error) {
      console.error('Error downloading PDF:', error);
    }
  };

  const getRelevanceColor = (count: number): string => {
    if (count >= 5) return 'bg-green-100 text-green-800 border-green-300';
    if (count >= 2) return 'bg-yellow-100 text-yellow-800 border-yellow-300';
    return 'bg-gray-100 text-gray-800 border-gray-300';
  };

  if (loading) {
    return (
      <div className="flex justify-center items-center h-64">
        <div className="text-lg">Loading annotations...</div>
      </div>
    );
  }

  return (
    <div className="container mx-auto p-6 space-y-6">
      {/* Summary Cards */}
      {summary && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Total Papers</CardDescription>
              <CardTitle className="text-3xl">{summary.total_annotated_papers}</CardTitle>
            </CardHeader>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Total Passages</CardDescription>
              <CardTitle className="text-3xl">{summary.total_passages_extracted}</CardTitle>
            </CardHeader>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription>High Relevance</CardDescription>
              <CardTitle className="text-3xl text-green-600">
                {summary.total_high_relevance_passages}
              </CardTitle>
            </CardHeader>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Batch Runs</CardDescription>
              <CardTitle className="text-3xl">{summary.batch_runs}</CardTitle>
            </CardHeader>
          </Card>
        </div>
      )}

      {/* Main Content */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <FileText className="w-6 h-6" />
            Annotated Research Papers
          </CardTitle>
          <CardDescription>
            Papers annotated with semantic analysis and relevance scoring
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-4">
            {annotations.length === 0 ? (
              <div className="text-center py-12 text-gray-500">
                No annotated papers yet. Use the annotation API to process papers.
              </div>
            ) : (
              annotations
                .sort((a, b) => b.high_relevance_count - a.high_relevance_count)
                .map((annotation) => (
                  <Card
                    key={annotation.paper_id}
                    className="hover:shadow-lg transition-shadow cursor-pointer"
                    onClick={() => setSelectedPaper(
                      selectedPaper === annotation.paper_id ? null : annotation.paper_id
                    )}
                  >
                    <CardHeader>
                      <div className="flex justify-between items-start">
                        <div className="flex-1">
                          <CardTitle className="text-lg mb-2">
                            {annotation.paper_title}
                          </CardTitle>
                          {annotation.researcher_name && (
                            <CardDescription>
                              by {annotation.researcher_name}
                            </CardDescription>
                          )}
                        </div>

                        <Button
                          variant="outline"
                          size="sm"
                          onClick={(e) => {
                            e.stopPropagation();
                            downloadAnnotatedPDF(annotation.paper_id);
                          }}
                        >
                          <Download className="w-4 h-4 mr-2" />
                          PDF
                        </Button>
                      </div>
                    </CardHeader>

                    <CardContent>
                      {/* Relevance Badges */}
                      <div className="flex gap-2 mb-4 flex-wrap">
                        <Badge
                          variant="outline"
                          className={getRelevanceColor(annotation.high_relevance_count)}
                        >
                          {annotation.high_relevance_count} High Relevance
                        </Badge>
                        <Badge variant="outline" className="border-blue-300">
                          {annotation.medium_relevance_count} Medium
                        </Badge>
                        <Badge variant="outline" className="border-gray-300">
                          {annotation.low_relevance_count} Low
                        </Badge>
                      </div>

                      {/* Research Elements */}
                      <div className="grid grid-cols-3 gap-4 mb-4">
                        <div className="flex items-center gap-2 text-sm">
                          <Target className="w-4 h-4 text-orange-500" />
                          <span>{annotation.research_questions_count} Questions</span>
                        </div>
                        <div className="flex items-center gap-2 text-sm">
                          <FlaskConical className="w-4 h-4 text-blue-500" />
                          <span>{annotation.methodologies_count} Methods</span>
                        </div>
                        <div className="flex items-center gap-2 text-sm">
                          <Lightbulb className="w-4 h-4 text-green-500" />
                          <span>{annotation.findings_count} Findings</span>
                        </div>
                      </div>

                      {/* Expanded Details */}
                      {selectedPaper === annotation.paper_id && (
                        <div className="mt-4 pt-4 border-t">
                          <Tabs defaultValue="snippets">
                            <TabsList className="grid w-full grid-cols-2">
                              <TabsTrigger value="snippets">
                                Email Snippets ({annotation.best_snippets_count})
                              </TabsTrigger>
                              <TabsTrigger value="details">Details</TabsTrigger>
                            </TabsList>

                            <TabsContent value="snippets" className="space-y-3">
                              <p className="text-sm text-gray-600">
                                Ready-to-use snippets for email outreach
                              </p>
                              {/* In real implementation, fetch detailed snippets from API */}
                              <div className="text-sm text-gray-500 italic">
                                Use API endpoint /api/annotations/{annotation.paper_id}
                                to fetch detailed snippets
                              </div>
                            </TabsContent>

                            <TabsContent value="details">
                              <dl className="grid grid-cols-2 gap-3 text-sm">
                                <div>
                                  <dt className="font-semibold text-gray-600">Total Passages</dt>
                                  <dd>{annotation.total_passages}</dd>
                                </div>
                                <div>
                                  <dt className="font-semibold text-gray-600">Annotated</dt>
                                  <dd>{new Date(annotation.annotation_timestamp).toLocaleDateString()}</dd>
                                </div>
                                <div className="col-span-2">
                                  <dt className="font-semibold text-gray-600">PDF Path</dt>
                                  <dd className="text-xs text-gray-500 truncate">
                                    {annotation.annotated_pdf_path}
                                  </dd>
                                </div>
                              </dl>
                            </TabsContent>
                          </Tabs>
                        </div>
                      )}
                    </CardContent>
                  </Card>
                ))
            )}
          </div>
        </CardContent>
      </Card>

      {/* Color Legend */}
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Annotation Color Legend</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-3 text-sm">
            <div className="flex items-center gap-2">
              <div className="w-4 h-4 rounded" style={{ backgroundColor: 'rgb(255, 235, 59)' }} />
              <span>High Relevance (Gold)</span>
            </div>
            <div className="flex items-center gap-2">
              <div className="w-4 h-4 rounded" style={{ backgroundColor: 'rgb(173, 216, 230)' }} />
              <span>Medium Relevance (Light Blue)</span>
            </div>
            <div className="flex items-center gap-2">
              <div className="w-4 h-4 rounded" style={{ backgroundColor: 'rgb(255, 165, 0)' }} />
              <span>Research Questions (Orange)</span>
            </div>
            <div className="flex items-center gap-2">
              <div className="w-4 h-4 rounded" style={{ backgroundColor: 'rgb(0, 191, 255)' }} />
              <span>Methodologies (Cyan)</span>
            </div>
            <div className="flex items-center gap-2">
              <div className="w-4 h-4 rounded" style={{ backgroundColor: 'rgb(144, 238, 144)' }} />
              <span>Key Findings (Light Green)</span>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
};

export default AnnotatedPDFViewer;
