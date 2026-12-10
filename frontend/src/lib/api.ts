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
  bbox?: { x0: number; y0: number; x1: number; y1: number } | null;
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

export interface BOQItem {
  id: number;
  project_id: number;
  document_id: number;
  document_name: string;
  sheet_name: string;
  row_number: number;
  item_code: string | null;
  description: string;
  unit: string | null;
  quantity: number | null;
  rate: number | null;
  stated_amount: number | null;
  computed_amount: number | null;
  is_total_row: boolean;
  cell_ref: string;
  arithmetic_mismatch: boolean;
  source_snippet: string;
}

export interface RuleDefinition {
  rule_id: string;
  tier: string;
  name: string;
  enabled: boolean;
  clause_verified?: boolean;
  source?: string;
  applicability?: string;
}

export interface RulesManifest {
  version: string;
  description?: string;
  rules: RuleDefinition[];
}

export interface HealthStatus {
  status: string;
  rules_version: string;
  ollama: { available: boolean; model: string; model_pulled?: boolean; reason?: string };
  ocr: { available: boolean; tesseract_bin?: boolean; paddleocr?: boolean };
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

export function pagePreviewUrl(
  projectId: number,
  ev: EvidenceItem
): string {
  const params = new URLSearchParams();
  if (ev.bbox) {
    params.set("x0", String(ev.bbox.x0));
    params.set("y0", String(ev.bbox.y0));
    params.set("x1", String(ev.bbox.x1));
    params.set("y1", String(ev.bbox.y1));
  } else if (ev.snippet) {
    params.set("q", ev.snippet.slice(0, 80));
  }
  const qs = params.toString();
  return `${API_BASE}/api/projects/${projectId}/documents/${ev.document_id}/pages/${ev.page_number}/preview${qs ? `?${qs}` : ""}`;
}

export function exportReportUrl(
  projectId: number,
  format: "pdf" | "json" = "pdf"
): string {
  return `${API_BASE}/api/projects/${projectId}/export?format=${format}`;
}
