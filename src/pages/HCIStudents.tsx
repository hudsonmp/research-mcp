/**
 * HCIStudents.tsx
 * ================
 * Page component for browsing HCI PhD students discovered from official
 * lab and department pages at MIT, CMU, Stanford, and UCSD.
 *
 * Features:
 *   - Institution toggle tabs (All | MIT | CMU | Stanford | UCSD)
 *   - HCI category filter chips
 *   - Student cards with name, institution badge, advisor, alignment score,
 *     research areas, email button, and recent paper count
 *   - No minimum score filter — shows everyone
 *   - Sorted by alignment score descending by default
 */

import React, { useState, useEffect, useMemo } from 'react';

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface RecentPaper {
  title: string;
  year?: number;
  venue?: string;
  abstract?: string;
}

interface HCIStudent {
  name: string;
  institution: string;
  department: string;
  advisor?: string;
  advisor_lab_page?: string;
  year_in_program?: string;
  research_areas: string[];
  hci_category: string;
  alignment_score: number;
  alignment_reason?: string;
  chromadb_similarity: number;
  email?: string;
  website?: string;
  is_active?: boolean;
  recent_papers: RecentPaper[];
  s2_h_index?: number;
  s2_citations?: number;
  s2_paper_count?: number;
  discovery_method?: string;
}

interface DiscoveryStats {
  by_institution: Record<string, number>;
  by_hci_category: Record<string, number>;
  by_department: Record<string, number>;
  active_students: number;
  with_advisor: number;
  with_email: number;
  total_labs_crawled: number;
}

interface APIResponse {
  students: HCIStudent[];
  total: number;
  stats?: DiscoveryStats;
  discovery_date?: string;
  scope?: string;
}

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const INSTITUTIONS = ['All', 'MIT', 'CMU', 'Stanford', 'UCSD'] as const;
type Institution = (typeof INSTITUTIONS)[number];

const HCI_CATEGORIES = [
  'All',
  'AI+HCI',
  'Cognition+HCI',
  'Systems+HCI',
  'Education+HCI',
  'Methods+HCI',
  'Design+HCI',
  'Other',
] as const;
type HCICategory = (typeof HCI_CATEGORIES)[number];

const INSTITUTION_COLORS: Record<string, string> = {
  MIT: 'bg-red-100 text-red-800 border-red-200',
  CMU: 'bg-orange-100 text-orange-800 border-orange-200',
  Stanford: 'bg-red-100 text-red-700 border-red-300',
  UCSD: 'bg-blue-100 text-blue-800 border-blue-200',
};

const CATEGORY_COLORS: Record<string, string> = {
  'AI+HCI': 'bg-purple-100 text-purple-800',
  'Cognition+HCI': 'bg-blue-100 text-blue-800',
  'Systems+HCI': 'bg-green-100 text-green-800',
  'Education+HCI': 'bg-yellow-100 text-yellow-800',
  'Methods+HCI': 'bg-pink-100 text-pink-800',
  'Design+HCI': 'bg-indigo-100 text-indigo-800',
  Other: 'bg-gray-100 text-gray-700',
};

const API_BASE = 'http://localhost:8000';

// ---------------------------------------------------------------------------
// Utility components
// ---------------------------------------------------------------------------

function InstitutionBadge({ institution }: { institution: string }) {
  const colorClass = INSTITUTION_COLORS[institution] || 'bg-gray-100 text-gray-700';
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-semibold border ${colorClass}`}
    >
      {institution}
    </span>
  );
}

function CategoryBadge({ category }: { category: string }) {
  const colorClass = CATEGORY_COLORS[category] || 'bg-gray-100 text-gray-700';
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium ${colorClass}`}>
      {category}
    </span>
  );
}

function AlignmentBar({ score }: { score: number }) {
  // score is 1-10
  const pct = Math.round((score / 10) * 100);
  const color =
    score >= 8 ? 'bg-green-500' : score >= 6 ? 'bg-blue-500' : score >= 4 ? 'bg-yellow-500' : 'bg-gray-400';
  return (
    <div className="flex items-center gap-2">
      <div className="flex-1 bg-gray-200 rounded-full h-2">
        <div
          className={`${color} h-2 rounded-full transition-all`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="text-xs font-semibold text-gray-600 w-6 text-right">{score}</span>
    </div>
  );
}

function StudentCard({ student }: { student: HCIStudent }) {
  const [expanded, setExpanded] = useState(false);

  const paperCount = student.recent_papers?.length || 0;
  const hasEmail = Boolean(student.email);
  const hasWebsite = Boolean(student.website);

  return (
    <div className="bg-white border border-gray-200 rounded-lg shadow-sm hover:shadow-md transition-shadow p-4">
      {/* Header */}
      <div className="flex items-start justify-between gap-2 mb-2">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <h3 className="font-semibold text-gray-900 text-sm truncate">{student.name}</h3>
            {student.is_active && (
              <span className="inline-flex items-center px-1.5 py-0.5 rounded text-xs bg-green-50 text-green-700 border border-green-200">
                Active
              </span>
            )}
          </div>
          <div className="flex items-center gap-1.5 mt-1 flex-wrap">
            <InstitutionBadge institution={student.institution} />
            <span className="text-xs text-gray-500">{student.department}</span>
          </div>
        </div>
        <div className="shrink-0">
          <CategoryBadge category={student.hci_category} />
        </div>
      </div>

      {/* Advisor */}
      {student.advisor && (
        <p className="text-xs text-gray-600 mb-2">
          <span className="font-medium">Advisor:</span>{' '}
          {student.advisor_lab_page ? (
            <a
              href={student.advisor_lab_page}
              target="_blank"
              rel="noopener noreferrer"
              className="text-blue-600 hover:underline"
            >
              {student.advisor}
            </a>
          ) : (
            student.advisor
          )}
          {student.year_in_program && (
            <span className="text-gray-400 ml-1">· {student.year_in_program}</span>
          )}
        </p>
      )}

      {/* Alignment score bar */}
      <div className="mb-2">
        <div className="flex items-center justify-between mb-0.5">
          <span className="text-xs text-gray-500 font-medium">Alignment</span>
          {student.chromadb_similarity > 0 && (
            <span className="text-xs text-gray-400">
              sim: {student.chromadb_similarity.toFixed(2)}
            </span>
          )}
        </div>
        <AlignmentBar score={student.alignment_score} />
        {student.alignment_reason && (
          <p className="text-xs text-gray-500 mt-0.5 italic">{student.alignment_reason}</p>
        )}
      </div>

      {/* Research areas */}
      {student.research_areas && student.research_areas.length > 0 && (
        <div className="flex flex-wrap gap-1 mb-2">
          {student.research_areas.slice(0, 4).map((area, i) => (
            <span key={i} className="px-1.5 py-0.5 bg-gray-50 border border-gray-200 rounded text-xs text-gray-600">
              {area}
            </span>
          ))}
          {student.research_areas.length > 4 && (
            <span className="px-1.5 py-0.5 text-xs text-gray-400">+{student.research_areas.length - 4}</span>
          )}
        </div>
      )}

      {/* Stats row */}
      <div className="flex items-center gap-3 text-xs text-gray-500 mb-2">
        {student.s2_h_index !== undefined && student.s2_h_index > 0 && (
          <span>h-index: <strong>{student.s2_h_index}</strong></span>
        )}
        {student.s2_citations !== undefined && student.s2_citations > 0 && (
          <span>{student.s2_citations.toLocaleString()} citations</span>
        )}
        {paperCount > 0 && (
          <span>{paperCount} recent paper{paperCount !== 1 ? 's' : ''}</span>
        )}
      </div>

      {/* Action buttons */}
      <div className="flex items-center gap-2 flex-wrap">
        {hasEmail && (
          <a
            href={`mailto:${student.email}`}
            className="inline-flex items-center gap-1 px-2 py-1 text-xs bg-blue-50 hover:bg-blue-100 text-blue-700 border border-blue-200 rounded transition-colors"
          >
            <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z" />
            </svg>
            Email
          </a>
        )}
        {hasWebsite && (
          <a
            href={student.website}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 px-2 py-1 text-xs bg-gray-50 hover:bg-gray-100 text-gray-600 border border-gray-200 rounded transition-colors"
          >
            <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
            </svg>
            Website
          </a>
        )}
        {paperCount > 0 && (
          <button
            onClick={() => setExpanded(!expanded)}
            className="inline-flex items-center gap-1 px-2 py-1 text-xs bg-gray-50 hover:bg-gray-100 text-gray-600 border border-gray-200 rounded transition-colors"
          >
            {expanded ? 'Hide' : 'Show'} papers
          </button>
        )}
      </div>

      {/* Expanded papers */}
      {expanded && paperCount > 0 && (
        <div className="mt-3 space-y-2 border-t border-gray-100 pt-2">
          {student.recent_papers.map((paper, i) => (
            <div key={i} className="text-xs">
              <p className="font-medium text-gray-800 leading-snug">{paper.title}</p>
              <p className="text-gray-400">
                {paper.year && <span>{paper.year}</span>}
                {paper.venue && <span> · {paper.venue}</span>}
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Stats panel
// ---------------------------------------------------------------------------

function StatsPanel({ stats, total }: { stats?: DiscoveryStats; total: number }) {
  if (!stats) return null;

  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
      <div className="bg-white rounded-lg border border-gray-200 p-3 text-center">
        <div className="text-2xl font-bold text-gray-900">{total}</div>
        <div className="text-xs text-gray-500">Total Students</div>
      </div>
      <div className="bg-white rounded-lg border border-gray-200 p-3 text-center">
        <div className="text-2xl font-bold text-green-600">{stats.active_students || 0}</div>
        <div className="text-xs text-gray-500">Active (2022+)</div>
      </div>
      <div className="bg-white rounded-lg border border-gray-200 p-3 text-center">
        <div className="text-2xl font-bold text-blue-600">{stats.with_advisor || 0}</div>
        <div className="text-xs text-gray-500">With Advisor ID</div>
      </div>
      <div className="bg-white rounded-lg border border-gray-200 p-3 text-center">
        <div className="text-2xl font-bold text-purple-600">{stats.total_labs_crawled || 0}</div>
        <div className="text-xs text-gray-500">Labs Crawled</div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main page component
// ---------------------------------------------------------------------------

export default function HCIStudents() {
  const [students, setStudents] = useState<HCIStudent[]>([]);
  const [stats, setStats] = useState<DiscoveryStats | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [discoveryDate, setDiscoveryDate] = useState<string>('');

  // Filters
  const [selectedInstitution, setSelectedInstitution] = useState<Institution>('All');
  const [selectedCategory, setSelectedCategory] = useState<HCICategory>('All');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState<'alignment_score' | 'chromadb_similarity' | 's2_h_index'>('alignment_score');

  // Fetch all students on mount (no min_score filter — show everyone)
  useEffect(() => {
    const fetchStudents = async () => {
      setLoading(true);
      setError(null);
      try {
        const resp = await fetch(`${API_BASE}/api/hci-phd-students?sort_by=${sortBy}`);
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const data: APIResponse = await resp.json();
        setStudents(data.students || []);
        setStats(data.stats);
        setDiscoveryDate(data.discovery_date || '');
      } catch (err: any) {
        console.error('Failed to fetch HCI students:', err);
        setError(err.message || 'Failed to fetch data');
      } finally {
        setLoading(false);
      }
    };
    fetchStudents();
  }, [sortBy]);

  // Client-side filtering
  const filteredStudents = useMemo(() => {
    let result = students;

    if (selectedInstitution !== 'All') {
      result = result.filter(s => s.institution === selectedInstitution);
    }
    if (selectedCategory !== 'All') {
      result = result.filter(s => s.hci_category === selectedCategory);
    }
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      result = result.filter(s =>
        s.name.toLowerCase().includes(q) ||
        (s.advisor || '').toLowerCase().includes(q) ||
        s.research_areas.some(a => a.toLowerCase().includes(q)) ||
        s.department.toLowerCase().includes(q)
      );
    }

    return result;
  }, [students, selectedInstitution, selectedCategory, searchQuery]);

  return (
    <div className="min-h-screen bg-gray-50">
      {/* Page header */}
      <div className="bg-white border-b border-gray-200 px-6 py-4">
        <div className="max-w-7xl mx-auto">
          <div className="flex items-start justify-between">
            <div>
              <h1 className="text-xl font-bold text-gray-900">HCI PhD Students</h1>
              <p className="text-sm text-gray-500 mt-0.5">
                Discovered from official lab pages at MIT, CMU, Stanford, and UCSD
                {discoveryDate && (
                  <span className="ml-1">· Updated {discoveryDate}</span>
                )}
              </p>
            </div>
            <div className="text-sm text-gray-500">
              Showing <strong>{filteredStudents.length}</strong> of{' '}
              <strong>{students.length}</strong> students
            </div>
          </div>
        </div>
      </div>

      <div className="max-w-7xl mx-auto px-6 py-6">
        {/* Stats */}
        <StatsPanel stats={stats} total={students.length} />

        {/* Institution tabs */}
        <div className="flex gap-1 mb-4 bg-white border border-gray-200 rounded-lg p-1 w-fit">
          {INSTITUTIONS.map(inst => (
            <button
              key={inst}
              onClick={() => setSelectedInstitution(inst)}
              className={`px-3 py-1.5 rounded text-sm font-medium transition-colors ${
                selectedInstitution === inst
                  ? 'bg-gray-900 text-white'
                  : 'text-gray-600 hover:text-gray-900 hover:bg-gray-100'
              }`}
            >
              {inst}
              {inst !== 'All' && stats?.by_institution[inst] && (
                <span className="ml-1 text-xs opacity-70">({stats.by_institution[inst]})</span>
              )}
              {inst === 'All' && (
                <span className="ml-1 text-xs opacity-70">({students.length})</span>
              )}
            </button>
          ))}
        </div>

        {/* Category filter chips */}
        <div className="flex flex-wrap gap-2 mb-4">
          {HCI_CATEGORIES.map(cat => (
            <button
              key={cat}
              onClick={() => setSelectedCategory(cat)}
              className={`px-3 py-1 rounded-full text-xs font-medium transition-colors border ${
                selectedCategory === cat
                  ? 'bg-gray-900 text-white border-gray-900'
                  : 'bg-white text-gray-600 border-gray-200 hover:border-gray-400 hover:text-gray-900'
              }`}
            >
              {cat}
              {cat !== 'All' && stats?.by_hci_category[cat] && (
                <span className="ml-1 opacity-60">({stats.by_hci_category[cat]})</span>
              )}
            </button>
          ))}
        </div>

        {/* Search + sort controls */}
        <div className="flex gap-3 mb-6">
          <div className="flex-1 relative">
            <svg
              className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
            </svg>
            <input
              type="text"
              placeholder="Search by name, advisor, research area..."
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-4 py-2 text-sm border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            />
          </div>
          <select
            value={sortBy}
            onChange={e => setSortBy(e.target.value as typeof sortBy)}
            className="px-3 py-2 text-sm border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
          >
            <option value="alignment_score">Sort: Alignment Score</option>
            <option value="chromadb_similarity">Sort: Corpus Similarity</option>
            <option value="s2_h_index">Sort: H-Index</option>
          </select>
        </div>

        {/* Content */}
        {loading && (
          <div className="flex items-center justify-center py-16">
            <div className="text-center">
              <div className="w-8 h-8 border-2 border-gray-200 border-t-blue-500 rounded-full animate-spin mx-auto mb-3" />
              <p className="text-sm text-gray-500">Loading HCI PhD students...</p>
            </div>
          </div>
        )}

        {error && (
          <div className="bg-red-50 border border-red-200 rounded-lg p-4 text-center">
            <p className="text-sm text-red-700 font-medium">Failed to load data</p>
            <p className="text-xs text-red-500 mt-1">{error}</p>
            <p className="text-xs text-gray-500 mt-2">
              Make sure the FastAPI server is running: <code className="bg-gray-100 px-1 rounded">uvicorn fastapi_bridge:app --reload</code>
            </p>
          </div>
        )}

        {!loading && !error && filteredStudents.length === 0 && (
          <div className="text-center py-16 text-gray-500">
            <p className="text-lg font-medium">No students found</p>
            <p className="text-sm mt-1">Try adjusting your filters or search query</p>
          </div>
        )}

        {!loading && !error && filteredStudents.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {filteredStudents.map((student, i) => (
              <StudentCard key={`${student.name}-${i}`} student={student} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
