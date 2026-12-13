export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE !== undefined
    ? process.env.NEXT_PUBLIC_API_BASE
    : process.env.NODE_ENV === "production"
    ? ""
    : "http://127.0.0.1:8000";

const TOKEN_KEY = "infraaudit_token";
const OFFICER_KEY = "infraaudit_officer";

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

export interface OfficerProfile {
  id: number;
  officer_id: string;
  full_name: string;
  designation: string;
  region: string;
  created_at: string;
}

export interface AuthResponse {
  token: string;
  officer: OfficerProfile;
}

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
  width_label?: string | null;
  cell_ref?: string | null;
  structure_count?: number | null;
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

export interface ReviewHistoryEntry {
  id: number;
  project_id: number;
  finding_id: number | null;
  finding_key: string;
  rule_id: string;
  severity: string;
  title: string;
  summary: string;
  review_status: ReviewStatus;
  officer_note: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  event_type: string;
  superseded_reason: string | null;
  recorded_at: string;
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
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
  review_history?: ReviewHistoryEntry[];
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
  ollama: {
    available: boolean;
    model: string;
    model_pulled?: boolean;
    reason?: string;
  };
  ocr: { available: boolean; tesseract_bin?: boolean; paddleocr?: boolean };
}

export function getAuthToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function getStoredOfficer(): OfficerProfile | null {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(OFFICER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as OfficerProfile;
  } catch {
    return null;
  }
}

export function setAuthSession(auth: AuthResponse): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(TOKEN_KEY, auth.token);
  window.localStorage.setItem(OFFICER_KEY, JSON.stringify(auth.officer));
}

export function clearAuthSession(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(OFFICER_KEY);
}

export async function apiFetch<T>(
  path: string,
  options?: RequestInit
): Promise<T> {
  const token = getAuthToken();
  const headers = new Headers(options?.headers);
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers,
  });
  if (res.status === 401) {
    clearAuthSession();
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = (await res.json()) as { detail?: string };
      if (data?.detail) message = data.detail;
    } catch {
      const text = await res.text();
      if (text) message = text;
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export async function loginOfficer(
  officer_id: string,
  password: string
): Promise<AuthResponse> {
  const auth = await apiFetch<AuthResponse>("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ officer_id, password }),
  });
  setAuthSession(auth);
  return auth;
}

export async function registerOfficer(payload: {
  officer_id: string;
  full_name: string;
  designation: string;
  region: string;
  password: string;
}): Promise<AuthResponse> {
  const auth = await apiFetch<AuthResponse>("/api/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  setAuthSession(auth);
  return auth;
}

export async function fetchCurrentOfficer(): Promise<OfficerProfile> {
  return apiFetch<OfficerProfile>("/api/auth/me");
}

export async function logoutOfficer(): Promise<void> {
  try {
    await apiFetch("/api/auth/logout", { method: "POST" });
  } finally {
    clearAuthSession();
  }
}

export function documentFileUrl(projectId: number, docId: number): string {
  return `${API_BASE}/api/projects/${projectId}/documents/${docId}/file`;
}

export function pagePreviewUrl(projectId: number, ev: EvidenceItem): string {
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
  const params = new URLSearchParams({ format });
  return `${API_BASE}/api/projects/${projectId}/export?${params.toString()}`;
}

export async function fetchAuthenticatedBlobUrl(url: string): Promise<string> {
  const token = getAuthToken();
  const headers = new Headers();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(url, { credentials: "include", headers });
  if (!res.ok) {
    throw new Error(`Failed to load authenticated resource (${res.status})`);
  }
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}

export async function openAuthenticatedFile(
  url: string,
  downloadFilename?: string
): Promise<void> {
  const blobUrl = await fetchAuthenticatedBlobUrl(url);
  if (downloadFilename) {
    const a = document.createElement("a");
    a.href = blobUrl;
    a.download = downloadFilename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(blobUrl), 30_000);
  } else {
    window.open(blobUrl, "_blank", "noopener,noreferrer");
    setTimeout(() => URL.revokeObjectURL(blobUrl), 60_000);
  }
}

export const DIRECT_UPLOAD_MAX_BYTES = 3.5 * 1024 * 1024;
export const CHUNK_SIZE_BYTES = 1 * 1024 * 1024;
export const MAX_VERCEL_CHUNKED_BYTES = 25 * 1024 * 1024;

export async function uploadProjectDocument(
  projectId: number,
  file: File,
  docType: DocumentType,
  revision?: string,
  onChunkProgress?: (
    chunkNum: number,
    totalChunks: number,
    attempt?: number
  ) => void
): Promise<ProjectDocument> {
  const cleanRev = revision?.trim() || "";
  if (file.size <= DIRECT_UPLOAD_MAX_BYTES) {
    const fd = new FormData();
    fd.append("doc_type", docType);
    if (cleanRev) fd.append("revision", cleanRev);
    fd.append("file", file);
    return apiFetch<ProjectDocument>(`/api/projects/${projectId}/documents`, {
      method: "POST",
      body: fd,
    });
  }

  const totalChunks = Math.ceil(file.size / CHUNK_SIZE_BYTES);
  const uploadId =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `up_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;

  const maxAttempts = 3;
  for (let i = 0; i < totalChunks; i++) {
    const start = i * CHUNK_SIZE_BYTES;
    const end = Math.min(file.size, start + CHUNK_SIZE_BYTES);
    const slice = file.slice(start, end);

    let lastErr: unknown = null;
    for (let attempt = 1; attempt <= maxAttempts; attempt++) {
      onChunkProgress?.(i + 1, totalChunks, attempt);
      const fd = new FormData();
      fd.append("upload_id", uploadId);
      fd.append("chunk_index", String(i));
      fd.append("total_chunks", String(totalChunks));
      fd.append("chunk", slice, `${file.name}.part${i}`);
      try {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 30_000);
        try {
          await apiFetch(`/api/projects/${projectId}/documents/chunks`, {
            method: "POST",
            body: fd,
            signal: controller.signal,
          });
        } finally {
          clearTimeout(timer);
        }
        lastErr = null;
        break;
      } catch (err) {
        lastErr = err;
        const msg = err instanceof Error ? err.message : "";
        // Do not retry auth or size errors
        if (msg.includes("401") || msg.includes("413") || msg.includes("Officer")) {
          throw err;
        }
        if (attempt < maxAttempts) {
          await new Promise((r) => setTimeout(r, 400 * attempt));
        }
      }
    }
    if (lastErr) {
      throw lastErr;
    }
  }

  return apiFetch<ProjectDocument>(
    `/api/projects/${projectId}/documents/complete`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        upload_id: uploadId,
        filename: file.name,
        doc_type: docType,
        revision: cleanRev || null,
        total_chunks: totalChunks,
      }),
    }
  );
}
