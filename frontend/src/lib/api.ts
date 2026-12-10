export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000";

export type DocumentType =
  | "dpr_report"
  | "technical_schedule"
  | "gad_drawing"
  | "boq"
  | "other";

export type Severity = "Critical" | "Major" | "Minor" | "Advisory";
export type ReviewStatus =
  | "pending_review"
  | "accepted"
  | "rejected"
  | "needs_investigation";

export interface Project {
  id: number;
  name: string;
  highway_code: string;
  description: string;
  created_at: string;
  document_count: number;
  finding_counts: Record<string, number>;
}

export interface ProjectDocument {
  id: number;
  project_id: number;
  filename: string;
  doc_type: DocumentType;
  revision: string | null;
  page_count: number;
  status: string;
  parse_method: string | null;
  uploaded_at: string;
}

export interface ExtractedFact {
  id: number;
  project_id: number;
  document_id: number;
  document_name: string;
  doc_type: DocumentType;
  page_number: number;
  structure_id: string | null;
  structure_type: string | null;
  chainage_raw: string | null;
  chainage_m: number | null;
  span_raw: string | null;
  span_m: number | null;
  width_raw: string | null;
  width_m: number | null;
  revision: string | null;
  confidence: number;
  uncertain: boolean;
  extraction_method: string;
  source_snippet: string;
  officer_corrected: boolean;
}

export interface EvidenceItem {
  document_id: number;
  document_name: string;
  doc_type: DocumentType;
  page_number: number;
  cell_ref?: string;
  revision?: string;
  raw_value?: string;
  normalized_value?: string;
  snippet: string;
}

export interface Finding {
  id: number;
  project_id: number;
  rule_id: string;
  category: string;
  severity: Severity;
  title: string;
  summary: string;
  structure_key: string | null;
  chainage_display: string | null;
  suggested_action: string;
  clause_ref: string | null;
  evidence: EvidenceItem[];
  review_status: ReviewStatus;
  officer_note: string;
  reviewed_at: string | null;
  created_at: string;
}

export async function apiFetch<T>(
  path: string,
  options?: RequestInit
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, options);
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(detail || `Request failed: ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export function documentFileUrl(projectId: number, docId: number): string {
  return `${API_BASE}/api/projects/${projectId}/documents/${docId}/file`;
}

export function exportReportUrl(
  projectId: number,
  format: "pdf" | "json" = "pdf"
): string {
  return `${API_BASE}/api/projects/${projectId}/export?format=${format}`;
}
