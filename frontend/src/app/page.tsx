"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  FileSpreadsheet,
  FileText,
  FolderPlus,
  Layers,
  LogOut,
  Play,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Trash2,
  Upload,
  UserCheck,
} from "lucide-react";
import {
  apiFetch,
  BOQItem,
  clearAuthSession,
  documentFileUrl,
  DocumentType,
  exportReportUrl,
  ExtractedFact,
  fetchAuthenticatedBlobUrl,
  fetchCurrentOfficer,
  Finding,
  getAuthToken,
  getStoredOfficer,
  HealthStatus,
  logoutOfficer,
  MAX_VERCEL_CHUNKED_BYTES,
  OfficerProfile,
  openAuthenticatedFile,
  pagePreviewUrl,
  Project,
  ProjectDocument,
  ReviewStatus,
  RulesManifest,
  Severity,
  uploadProjectDocument,
} from "@/lib/api";
import LandingPortal from "@/components/LandingPortal";
import {
  GovFooter,
  GovTopBar,
  HighwaySignboard,
  NhaiBrandLogo,
} from "@/components/PortalChrome";

type TabId = "dashboard" | "upload" | "facts" | "findings" | "export";

const SEVERITY_BADGE: Record<Severity, string> = {
  Critical: "bg-red-100 text-red-800 border-red-300",
  Major: "bg-amber-100 text-amber-800 border-amber-300",
  Minor: "bg-sky-100 text-sky-800 border-sky-300",
  Advisory: "bg-slate-100 text-slate-700 border-slate-300",
};

const DOC_TYPE_LABEL: Record<DocumentType, string> = {
  dpr_report: "DPR Report",
  technical_schedule: "Technical Schedule",
  gad_drawing: "GAD / Drawing",
  boq: "BOQ (Excel)",
  other: "Other",
};

function AuthPreviewImage({
  srcUrl,
  alt,
  className,
}: {
  srcUrl: string;
  alt: string;
  className?: string;
}) {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let activeUrl: string | null = null;
    setObjectUrl(null);
    setFailed(false);

    fetchAuthenticatedBlobUrl(srcUrl)
      .then((url) => {
        if (cancelled) {
          URL.revokeObjectURL(url);
          return;
        }
        activeUrl = url;
        setObjectUrl(url);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });

    return () => {
      cancelled = true;
      if (activeUrl) URL.revokeObjectURL(activeUrl);
    };
  }, [srcUrl]);

  if (failed) {
    return (
      <div className="w-full h-40 border border-slate-200 rounded bg-slate-100 flex items-center justify-center text-xs text-slate-500">
        Preview unavailable for this page
      </div>
    );
  }
  if (!objectUrl) {
    return (
      <div className="w-full h-40 border border-slate-200 rounded bg-slate-50 flex items-center justify-center text-xs text-slate-400">
        Loading highlighted PDF page...
      </div>
    );
  }
  return (
    /* eslint-disable-next-line @next/next/no-img-element */
    <img src={objectUrl} alt={alt} className={className} />
  );
}

export default function HomePage() {
  const [officer, setOfficer] = useState<OfficerProfile | null>(null);
  const [authReady, setAuthReady] = useState(false);

  const [projects, setProjects] = useState<Project[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<number | null>(null);
  const [documents, setDocuments] = useState<ProjectDocument[]>([]);
  const [facts, setFacts] = useState<ExtractedFact[]>([]);
  const [boqItems, setBoqItems] = useState<BOQItem[]>([]);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [selectedFinding, setSelectedFinding] = useState<Finding | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [rulesManifest, setRulesManifest] = useState<RulesManifest | null>(null);
  const [activeTab, setActiveTab] = useState<TabId>("dashboard");

  const [newProjName, setNewProjName] = useState("");
  const [newProjHighway, setNewProjHighway] = useState("NH-48");
  const [uploadType, setUploadType] = useState<DocumentType>("dpr_report");
  const [uploadRevision, setUploadRevision] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);

  const [severityFilter, setSeverityFilter] = useState<string>("ALL");
  const [categoryFilter, setCategoryFilter] = useState<string>("ALL");
  const [reviewFilter, setReviewFilter] = useState<string>("ALL");
  const [structureFilter, setStructureFilter] = useState<string>("");
  const [uncertainOnly, setUncertainOnly] = useState(false);

  const [officerNoteDraft, setOfficerNoteDraft] = useState("");
  const [editingFact, setEditingFact] = useState<ExtractedFact | null>(null);
  const [editStructureId, setEditStructureId] = useState("");
  const [editStructureType, setEditStructureType] = useState("");
  const [editWidth, setEditWidth] = useState("");
  const [editSpan, setEditSpan] = useState("");
  const [editChainage, setEditChainage] = useState("");

  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadSystemMeta = useCallback(async () => {
    try {
      const [h, r] = await Promise.all([
        apiFetch<HealthStatus>("/api/health"),
        apiFetch<RulesManifest>("/api/rules"),
      ]);
      setHealth(h);
      setRulesManifest(r);
    } catch {
      // Handled by loadProjects error message
    }
  }, []);

  const loadProjects = useCallback(async () => {
    try {
      const list = await apiFetch<Project[]>("/api/projects");
      setProjects(list);
      setActiveProjectId((prev) => {
        if (prev !== null && list.some((p) => p.id === prev)) return prev;
        return list.length > 0 ? list[0].id : null;
      });
    } catch (e) {
      setErrorMsg(
        e instanceof Error
          ? e.message
          : "Unable to load projects from the validation service."
      );
    }
  }, []);

  const loadProjectDetails = useCallback(async (pid: number) => {
    try {
      const [docs, fcts, boq, fnds] = await Promise.all([
        apiFetch<ProjectDocument[]>(`/api/projects/${pid}/documents`),
        apiFetch<ExtractedFact[]>(`/api/projects/${pid}/facts`),
        apiFetch<BOQItem[]>(`/api/projects/${pid}/boq`),
        apiFetch<Finding[]>(`/api/projects/${pid}/findings`),
      ]);
      setDocuments(docs);
      setFacts(fcts);
      setBoqItems(boq);
      setFindings(fnds);
      setSelectedFinding((prev) => {
        if (!fnds.length) return null;
        if (prev) {
          const match = fnds.find((f) => f.id === prev.id);
          if (match) return match;
        }
        return fnds[0];
      });
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Failed loading project");
    }
  }, []);

  useEffect(() => {
    const tok = getAuthToken();
    if (!tok) {
      return;
    }
    const stored = getStoredOfficer();
    if (stored) {
      setOfficer(stored);
      setAuthReady(true);
    }
    fetchCurrentOfficer()
      .then((profile) => {
        setOfficer(profile);
        setAuthReady(true);
        loadSystemMeta();
        loadProjects();
      })
      .catch(() => {
        clearAuthSession();
        setOfficer(null);
        setAuthReady(false);
      });
  }, [loadSystemMeta, loadProjects]);

  useEffect(() => {
    setDocuments([]);
    setFacts([]);
    setBoqItems([]);
    setFindings([]);
    setSelectedFinding(null);
    if (authReady && activeProjectId !== null) {
      loadProjectDetails(activeProjectId);
    }
  }, [authReady, activeProjectId, loadProjectDetails]);

  useEffect(() => {
    setOfficerNoteDraft(selectedFinding?.officer_note ?? "");
  }, [selectedFinding]);

  const activeProject = projects.find((p) => p.id === activeProjectId) || null;

  async function handleCreateProject(e: React.FormEvent) {
    e.preventDefault();
    if (!newProjName.trim()) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const created = await apiFetch<Project>("/api/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: newProjName.trim(),
          highway_code: newProjHighway.trim() || "NH",
          description: "NHAI DPR validation workspace",
        }),
      });
      setNewProjName("");
      await loadProjects();
      setActiveProjectId(created.id);
      setActiveTab("upload");
      setStatusMsg(`Created project "${created.name}".`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Create failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleLoadDemo() {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiFetch<{
        project_id: number;
        documents_processed: number;
        facts_extracted: number;
        findings_generated: number;
      }>("/api/demo/load", { method: "POST" });
      await loadProjects();
      setActiveProjectId(res.project_id);
      await loadProjectDetails(res.project_id);
      setActiveTab("findings");
      setStatusMsg(
        `Loaded synthetic demo: ${res.documents_processed} docs, ${res.facts_extracted} facts, ${res.findings_generated} findings.`
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load demo");
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteProject() {
    if (!activeProjectId) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      await apiFetch(`/api/projects/${activeProjectId}`, { method: "DELETE" });
      await loadProjects();
      setStatusMsg("Deleted project.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteDocument(docId: number) {
    if (!activeProjectId) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      await apiFetch(`/api/projects/${activeProjectId}/documents/${docId}`, {
        method: "DELETE",
      });
      await loadProjectDetails(activeProjectId);
      await loadProjects();
      setStatusMsg("Removed document.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!activeProjectId || !uploadFile) return;
    const isHostedVercel =
      typeof window !== "undefined" &&
      window.location.hostname !== "localhost" &&
      window.location.hostname !== "127.0.0.1";
    if (isHostedVercel && uploadFile.size > MAX_VERCEL_CHUNKED_BYTES) {
      const sizeMb = (uploadFile.size / (1024 * 1024)).toFixed(1);
      setErrorMsg(
        `File "${uploadFile.name}" (${sizeMb} MB) exceeds the 25 MB hosted Vercel limit. Run locally via ./scripts/run_dev.sh for multi-hundred-MB NHAI CAD/alignment drawings.`
      );
      return;
    }
    setBusy(true);
    setErrorMsg(null);
    const uploadedName = uploadFile.name;
    try {
      await uploadProjectDocument(
        activeProjectId,
        uploadFile,
        uploadType,
        uploadRevision,
        (chunkNum, totalChunks, attempt) => {
          const retryNote = attempt && attempt > 1 ? ` (retry ${attempt - 1})` : "";
          setStatusMsg(
            `Uploading ${uploadedName}: chunk ${chunkNum}/${totalChunks} (1 MB parts)${retryNote}...`
          );
        }
      );
      setUploadFile(null);
      setUploadRevision("");
      await loadProjectDetails(activeProjectId);
      await loadProjects();
      setStatusMsg(`Uploaded ${uploadedName}.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleProcess() {
    if (!activeProjectId) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await apiFetch<{
        documents_processed: number;
        facts_extracted: number;
        findings_generated: number;
      }>(`/api/projects/${activeProjectId}/process`, { method: "POST" });
      await loadProjectDetails(activeProjectId);
      await loadProjects();
      setActiveTab("findings");
      setStatusMsg(
        `Processed ${res.documents_processed} documents: ${res.facts_extracted} facts extracted, ${res.findings_generated} findings generated.`
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Processing failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleReviewFinding(status: ReviewStatus) {
    if (!selectedFinding || !activeProjectId) return;
    setBusy(true);
    try {
      const updated = await apiFetch<Finding>(
        `/api/findings/${selectedFinding.id}/review`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            review_status: status,
            officer_note: officerNoteDraft,
          }),
        }
      );
      setFindings((prev) =>
        prev.map((f) => (f.id === updated.id ? updated : f))
      );
      setSelectedFinding(updated);
      setStatusMsg(`Updated finding #${updated.id} → ${status}.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Review failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveFactCorrection(e: React.FormEvent) {
    e.preventDefault();
    if (!editingFact || !activeProjectId) return;
    setBusy(true);
    try {
      await apiFetch(`/api/facts/${editingFact.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          structure_id: editStructureId || null,
          structure_type: editStructureType || null,
          chainage_raw: editChainage || null,
          span_raw: editSpan || null,
          width_raw: editWidth || null,
          uncertain: false,
        }),
      });
      await apiFetch(`/api/projects/${activeProjectId}/revalidate`, {
        method: "POST",
      });
      setEditingFact(null);
      await loadProjectDetails(activeProjectId);
      await loadProjects();
      setStatusMsg("Saved officer correction and re-ran validation.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Fact update failed");
    } finally {
      setBusy(false);
    }
  }

  const categories = Array.from(new Set(findings.map((f) => f.category)));
  const filteredFindings = findings.filter((f) => {
    if (severityFilter !== "ALL" && f.severity !== severityFilter) return false;
    if (categoryFilter !== "ALL" && f.category !== categoryFilter) return false;
    if (reviewFilter !== "ALL" && f.review_status !== reviewFilter) return false;
    if (
      structureFilter.trim() &&
      !`${f.structure_key ?? ""} ${f.chainage_display ?? ""} ${f.title}`
        .toLowerCase()
        .includes(structureFilter.trim().toLowerCase())
    ) {
      return false;
    }
    return true;
  });

  const visibleFacts = uncertainOnly ? facts.filter((f) => f.uncertain) : facts;
  const reviewedCount = findings.filter(
    (f) => f.review_status !== "pending_review"
  ).length;

  async function handleSignOut() {
    await logoutOfficer();
    setOfficer(null);
    setAuthReady(false);
    setProjects([]);
    setActiveProjectId(null);
  }

  if (!authReady) {
    return (
      <LandingPortal
        onAuthenticated={(profile) => {
          setOfficer(profile);
          setAuthReady(true);
          loadSystemMeta();
          loadProjects();
        }}
      />
    );
  }

  return (
    <div className="min-h-screen flex flex-col bg-[#EBEFF6]">
      {/* 3-Tier Sovereign NHAI Header */}
      <header className="sticky top-0 z-40 w-full bg-white shadow-xs">
        <GovTopBar />

        <div className="border-b border-[#a5a5ca]/20 px-4 sm:px-6 py-2.5 bg-white">
          <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-3">
            <NhaiBrandLogo />

            <div className="flex flex-wrap items-center gap-2.5">
              {projects.length > 0 && (
                <select
                  id="active-project-select"
                  aria-label="Active DPR Project"
                  className="bg-white border border-[#0056b8]/50 text-[#333333] rounded-[8.7px] px-3 py-1.5 text-xs sm:text-sm font-medium focus:outline-none focus:ring-2 focus:ring-[#0153ab]/30"
                  value={activeProjectId ?? ""}
                  onChange={(e) => setActiveProjectId(Number(e.target.value))}
                >
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.highway_code} — {p.name}
                    </option>
                  ))}
                </select>
              )}
              <button
                onClick={handleLoadDemo}
                disabled={busy}
                className="inline-flex items-center gap-1.5 border border-[#0056b8] text-[#0056b8] hover:bg-[#EBF4FF] text-xs sm:text-sm font-medium px-3.5 py-1.5 rounded-[8.7px] disabled:opacity-50 transition-colors"
              >
                <Sparkles className="w-4 h-4" />
                Load Synthetic Demo
              </button>
              {activeProjectId && (
                <button
                  type="button"
                  onClick={() =>
                    openAuthenticatedFile(
                      exportReportUrl(activeProjectId, "pdf"),
                      `audit_report_project_${activeProjectId}.pdf`
                    ).catch((err) =>
                      setErrorMsg(
                        err instanceof Error ? err.message : "Export failed"
                      )
                    )
                  }
                  className="inline-flex items-center gap-1.5 bg-[#0056b8] hover:bg-[#0153ab] text-white text-xs sm:text-sm font-medium px-3.5 py-1.5 rounded-[8.7px] transition-colors"
                >
                  <Download className="w-4 h-4" />
                  Export PDF
                </button>
              )}
              {officer && (
                <div className="flex items-center gap-2 pl-2 border-l border-slate-200">
                  <div className="hidden md:flex items-center gap-1.5 bg-[#EBF4FF] border border-[#CDE1FF] rounded-[8.7px] px-2.5 py-1.5 text-xs">
                    <UserCheck className="w-3.5 h-3.5 text-[#007a52]" />
                    <span className="font-semibold text-[#0153ab]">
                      {officer.full_name}
                    </span>
                    <span className="text-[#4B4B4B]">
                      ({officer.officer_id})
                    </span>
                  </div>
                  <button
                    onClick={handleSignOut}
                    title="Sign out"
                    className="inline-flex items-center gap-1 border border-slate-300 hover:bg-slate-100 text-[#333333] text-xs font-medium px-2.5 py-1.5 rounded-[8.7px]"
                  >
                    <LogOut className="w-3.5 h-3.5" />
                    Sign Out
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Centered Navigation Tabs */}
        <nav className="bg-white border-b border-slate-100 px-4 sm:px-6">
          <div className="max-w-7xl mx-auto flex items-center justify-center flex-wrap gap-6 sm:gap-8 text-sm sm:text-base">
            {[
              { id: "dashboard", label: "Project Dashboard" },
              { id: "upload", label: `Upload & Classify (${documents.length})` },
              {
                id: "facts",
                label: `Extraction & BOQ (${facts.length + boqItems.length})`,
              },
              {
                id: "findings",
                label: `Validation & Evidence (${findings.length})`,
              },
              { id: "export", label: "Export & Rules" },
            ].map((t) => (
              <button
                key={t.id}
                onClick={() => setActiveTab(t.id as TabId)}
                className={`py-2.5 border-b-2 transition-colors ${
                  activeTab === t.id
                    ? "border-[#0153ab] text-black font-medium"
                    : "border-transparent text-gray-700 hover:text-[#0153ab]"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
        </nav>
      </header>

      {/* Alerts */}
      <div className="max-w-7xl w-full mx-auto px-6 pt-4 space-y-2">
        {errorMsg && (
          <div className="bg-red-50 border border-red-200 text-red-800 px-4 py-2.5 rounded text-sm flex justify-between">
            <span>{errorMsg}</span>
            <button
              onClick={() => setErrorMsg(null)}
              className="underline text-xs"
            >
              Dismiss
            </button>
          </div>
        )}
        {statusMsg && (
          <div className="bg-emerald-50 border border-emerald-200 text-emerald-900 px-4 py-2.5 rounded text-sm flex justify-between">
            <span>{statusMsg}</span>
            <button
              onClick={() => setStatusMsg(null)}
              className="underline text-xs"
            >
              Dismiss
            </button>
          </div>
        )}
      </div>

      {/* Main Content */}
      <main className="max-w-7xl w-full mx-auto p-6 flex-1">
        {/* 1. DASHBOARD */}
        {activeTab === "dashboard" && (
          <div className="space-y-4">
            <HighwaySignboard label="Project Overview" variant="blue" />
            {health && (
              <div className="bg-white rounded-[14px] border border-slate-200 px-4 py-3 text-xs text-[#4B4B4B] flex flex-wrap items-center justify-between gap-3 shadow-xs">
                <div className="flex flex-wrap items-center gap-4">
                  <span>
                    <strong className="text-[#0153ab]">Backend:</strong>{" "}
                    {health.status.toUpperCase()}
                  </span>
                  <span>
                    <strong className="text-[#0153ab]">Rules:</strong> v
                    {health.rules_version}
                  </span>
                  <span>
                    <strong className="text-[#0153ab]">Local LLM:</strong>{" "}
                    {health.ollama.available
                      ? `Ollama (${health.ollama.model})`
                      : "Deterministic-only (Ollama offline)"}
                  </span>
                  <span>
                    <strong className="text-[#0153ab]">OCR:</strong>{" "}
                    {health.ocr.available ? "Ready" : "Digital PDF mode"}
                  </span>
                </div>
                <span className="text-[#007a52] font-semibold">
                  Local execution • INR 0 API cost
                </span>
              </div>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              <div className="bg-white rounded-[14px] border border-slate-200 p-5 shadow-sm">
                <h2 className="font-bold text-[#0153ab] flex items-center gap-2 mb-4">
                  <FolderPlus className="w-4 h-4" /> Create DPR Project
                </h2>
                <form onSubmit={handleCreateProject} className="space-y-3">
                  <div>
                    <label
                      htmlFor="new-project-name"
                      className="block text-xs font-semibold text-[#4B4B4B] mb-1"
                    >
                      Project Name
                    </label>
                    <input
                      id="new-project-name"
                      type="text"
                      required
                      placeholder="e.g., NH-48 Four-Laning Package II"
                      value={newProjName}
                      onChange={(e) => setNewProjName(e.target.value)}
                      className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="new-project-highway"
                      className="block text-xs font-semibold text-[#4B4B4B] mb-1"
                    >
                      Highway / Corridor
                    </label>
                    <input
                      id="new-project-highway"
                      type="text"
                      value={newProjHighway}
                      onChange={(e) => setNewProjHighway(e.target.value)}
                      className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
                    />
                  </div>
                  <button
                    disabled={busy}
                    className="w-full nhai-tactile-btn text-sm font-semibold py-2.5 rounded-lg disabled:opacity-50"
                  >
                    Create Project
                  </button>
                </form>
              </div>

              <div className="lg:col-span-2 bg-white rounded-[14px] border border-slate-200 p-5 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
                  <h2 className="font-bold text-[#0153ab]">
                    {activeProject
                      ? `${activeProject.highway_code}: ${activeProject.name}`
                      : "Select, create, or load the synthetic demo project"}
                  </h2>
                  {activeProject && (
                    <div className="flex items-center gap-2">
                      <button
                        onClick={handleProcess}
                        disabled={busy || documents.length === 0}
                        className="inline-flex items-center gap-1.5 bg-[#007a52] hover:bg-[#006342] text-white text-sm font-medium px-3.5 py-1.5 rounded-lg disabled:opacity-40"
                      >
                        <Play className="w-4 h-4" />
                        Run Extraction &amp; Validation
                      </button>
                      <button
                        onClick={handleDeleteProject}
                        disabled={busy}
                        title="Delete project"
                        className="inline-flex items-center gap-1 border border-red-200 text-red-700 hover:bg-red-50 text-xs px-2.5 py-1.5 rounded"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  )}
                </div>

                {activeProject ? (
                  <div className="space-y-4">
                    <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
                      <div className="bg-slate-50 border border-slate-200 rounded p-3">
                        <div className="text-xs text-slate-500">Documents</div>
                        <div className="text-2xl font-bold text-slate-900">
                          {documents.length}
                        </div>
                      </div>
                      {(
                        ["Critical", "Major", "Minor", "Advisory"] as Severity[]
                      ).map((sev) => (
                        <div
                          key={sev}
                          className="bg-slate-50 border border-slate-200 rounded p-3"
                        >
                          <div className="text-xs text-slate-500">{sev}</div>
                          <div className="text-2xl font-bold text-slate-900">
                            {activeProject.finding_counts[sev] || 0}
                          </div>
                        </div>
                      ))}
                    </div>

                    {findings.length > 0 && (
                      <div className="bg-slate-50 border border-slate-200 rounded p-3 flex items-center justify-between text-xs">
                        <span>
                          <strong>Officer Review Progress:</strong>{" "}
                          {reviewedCount} of {findings.length} findings reviewed
                        </span>
                        <button
                          onClick={() => setActiveTab("findings")}
                          className="text-[#0F2942] font-semibold underline"
                        >
                          Open Evidence & Review →
                        </button>
                      </div>
                    )}

                    <div>
                      <h3 className="text-sm font-semibold text-slate-700 mb-2">
                        Uploaded Documents
                      </h3>
                      {documents.length === 0 ? (
                        <p className="text-sm text-slate-500">
                          No documents uploaded yet. Go to Upload & Classify to
                          add DPR reports, technical schedules, GAD drawings,
                          and BOQs, or click Load Synthetic Demo above.
                        </p>
                      ) : (
                        <ul className="divide-y divide-slate-100 border border-slate-200 rounded">
                          {documents.map((d) => (
                            <li
                              key={d.id}
                              className="px-3 py-2 flex items-center justify-between text-sm"
                            >
                              <div className="flex items-center gap-2 flex-wrap">
                                {d.doc_type === "boq" ? (
                                  <FileSpreadsheet className="w-4 h-4 text-emerald-600" />
                                ) : (
                                  <FileText className="w-4 h-4 text-sky-700" />
                                )}
                                <span className="font-medium">
                                  {d.filename}
                                </span>
                                <span className="text-xs bg-slate-100 px-2 py-0.5 rounded">
                                  {DOC_TYPE_LABEL[d.doc_type]}
                                </span>
                                {d.revision && (
                                  <span className="text-xs bg-indigo-50 text-indigo-700 px-2 py-0.5 rounded">
                                    Rev {d.revision}
                                  </span>
                                )}
                              </div>
                              <span className="text-xs text-slate-500">
                                {d.status} ({d.page_count}p)
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>
                ) : (
                  <p className="text-sm text-slate-500">
                    Create a project on the left or click{" "}
                    <strong>Load Synthetic Demo</strong> in the top bar.
                  </p>
                )}
              </div>
            </div>
          </div>
        )}

        {/* 2. UPLOAD & CLASSIFY */}
        {activeTab === "upload" && (
          <div className="space-y-4">
            <HighwaySignboard label="Upload & Classify" variant="blue" />
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <div className="bg-white rounded-[14px] border border-slate-200 p-5 shadow-sm">
                <h2 className="font-bold text-[#0153ab] flex items-center gap-2 mb-4">
                  <Upload className="w-4 h-4" /> Upload &amp; Classify Project File
                </h2>
                {!activeProjectId ? (
                  <p className="text-sm text-slate-500">
                    Create or select a project first.
                  </p>
                ) : (
                  <form onSubmit={handleUpload} className="space-y-4">
                    <div>
                      <label
                        htmlFor="upload-doc-type"
                        className="block text-xs font-semibold text-[#4B4B4B] mb-1"
                      >
                        Document Type
                      </label>
                      <select
                        id="upload-doc-type"
                        value={uploadType}
                        onChange={(e) =>
                          setUploadType(e.target.value as DocumentType)
                        }
                        className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
                      >
                        <option value="dpr_report">DPR Report (PDF)</option>
                        <option value="technical_schedule">
                          Technical Schedule (PDF)
                        </option>
                        <option value="gad_drawing">GAD / Drawing (PDF)</option>
                        <option value="boq">Bill of Quantities (XLSX)</option>
                      </select>
                    </div>
                    <div>
                      <label
                        htmlFor="upload-revision"
                        className="block text-xs font-semibold text-[#4B4B4B] mb-1"
                      >
                        Revision Tag (optional, e.g. R1, R2)
                      </label>
                      <input
                        id="upload-revision"
                        type="text"
                        placeholder="R1"
                        value={uploadRevision}
                        onChange={(e) => setUploadRevision(e.target.value)}
                        className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="upload-file-input"
                        className="block text-xs font-semibold text-[#4B4B4B] mb-1"
                      >
                        Select File
                      </label>
                      <input
                        id="upload-file-input"
                        type="file"
                        required
                        accept=".pdf,.xlsx,.xlsm"
                        onChange={(e) =>
                          setUploadFile(e.target.files?.[0] ?? null)
                        }
                        className="w-full text-sm border border-slate-300 rounded-lg p-2"
                      />
                      <p className="text-[11px] text-slate-500 mt-1">
                        PDF, XLSX, or XLSM. Files over 3.5 MB automatically
                        upload in 2 MB chunks (up to 25 MB on hosted Vercel);
                        use{" "}
                        <code className="bg-slate-100 px-1 rounded">
                          ./scripts/run_dev.sh
                        </code>{" "}
                        locally for 200+ MB CAD drawings.
                      </p>
                    </div>
                    <button
                      disabled={busy || !uploadFile}
                      className="w-full nhai-tactile-btn text-sm font-semibold py-2.5 rounded-lg disabled:opacity-50"
                    >
                      Upload Document
                    </button>
                  </form>
                )}
              </div>

              <div className="bg-white rounded-[14px] border border-slate-200 p-5 shadow-sm">
                <div className="flex items-center justify-between mb-4">
                  <h2 className="font-bold text-[#0153ab] flex items-center gap-2">
                    <Layers className="w-4 h-4" /> Project Document Queue
                  </h2>
                  <button
                    onClick={handleProcess}
                    disabled={busy || documents.length === 0}
                    className="inline-flex items-center gap-1.5 bg-[#007a52] hover:bg-[#006342] text-white text-sm font-medium px-3.5 py-1.5 rounded-lg disabled:opacity-40"
                  >
                    <Play className="w-4 h-4" />
                    Process All
                  </button>
                </div>
              <ul className="divide-y divide-slate-100">
                {documents.map((d) => (
                  <li
                    key={d.id}
                    className="py-2.5 text-sm flex justify-between items-center gap-2"
                  >
                    <div>
                      <div className="font-medium">{d.filename}</div>
                      <div className="text-xs text-slate-500 flex flex-wrap items-center gap-1.5">
                        <span>
                          {DOC_TYPE_LABEL[d.doc_type]} •{" "}
                          {d.revision ? `Rev ${d.revision}` : "No rev"} •{" "}
                          {d.parse_method || "pending"}
                        </span>
                        {d.parse_method?.includes("ocr_candidates=") && (
                          <span className="inline-flex items-center px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 border border-amber-300 text-[10px] font-semibold">
                            Raster / OCR needed
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <span
                        className={`text-xs font-medium px-2 py-0.5 rounded ${
                          d.status === "failed"
                            ? "bg-red-100 text-red-800 border border-red-300"
                            : d.status === "unsupported_format"
                            ? "bg-amber-100 text-amber-800 border border-amber-300"
                            : "text-slate-700"
                        }`}
                      >
                        {d.status}
                      </span>
                      <button
                        onClick={() => handleDeleteDocument(d.id)}
                        disabled={busy}
                        title="Remove document"
                        className="text-slate-400 hover:text-red-600"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          </div>
          </div>
        )}

        {/* 3. EXTRACTION REVIEW + BOQ INSPECTOR */}
        {activeTab === "facts" && (
          <div className="space-y-4">
            <HighwaySignboard label="Extracted Parameters & BOQ" variant="blue" />
            <div className="bg-white rounded-[14px] border border-slate-200 p-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
                <div>
                  <h2 className="font-bold text-[#0153ab]">
                    Extracted Structure Parameters
                  </h2>
                  <p className="text-xs text-slate-500">
                    Inspect normalized chainages, spans, and widths. Correct any
                    uncertain extraction and re-run validation.
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <label className="inline-flex items-center gap-1.5 text-xs text-slate-700">
                    <input
                      type="checkbox"
                      checked={uncertainOnly}
                      onChange={(e) => setUncertainOnly(e.target.checked)}
                    />
                    Uncertain only
                  </label>
                  <button
                    onClick={handleProcess}
                    disabled={busy || !activeProjectId}
                    className="inline-flex items-center gap-1.5 border border-slate-300 px-3 py-1.5 rounded text-sm hover:bg-slate-50"
                  >
                    <RefreshCw className="w-4 h-4" /> Re-extract All
                  </button>
                </div>
              </div>

              {editingFact && (
                <form
                  onSubmit={handleSaveFactCorrection}
                  className="mb-4 p-4 bg-amber-50 border border-amber-200 rounded grid grid-cols-1 sm:grid-cols-6 gap-3 items-end"
                >
                  <div>
                    <label className="block text-xs font-medium text-slate-700 mb-1">
                      Structure ID
                    </label>
                    <input
                      value={editStructureId}
                      onChange={(e) => setEditStructureId(e.target.value)}
                      className="w-full border border-slate-300 rounded px-2 py-1.5 text-sm bg-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-700 mb-1">
                      Structure Type
                    </label>
                    <input
                      value={editStructureType}
                      onChange={(e) => setEditStructureType(e.target.value)}
                      className="w-full border border-slate-300 rounded px-2 py-1.5 text-sm bg-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-700 mb-1">
                      Chainage
                    </label>
                    <input
                      value={editChainage}
                      onChange={(e) => setEditChainage(e.target.value)}
                      className="w-full border border-slate-300 rounded px-2 py-1.5 text-sm bg-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-700 mb-1">
                      Span (e.g. 20 m)
                    </label>
                    <input
                      value={editSpan}
                      onChange={(e) => setEditSpan(e.target.value)}
                      className="w-full border border-slate-300 rounded px-2 py-1.5 text-sm bg-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-700 mb-1">
                      Width (e.g. 7.5 m)
                    </label>
                    <input
                      value={editWidth}
                      onChange={(e) => setEditWidth(e.target.value)}
                      className="w-full border border-slate-300 rounded px-2 py-1.5 text-sm bg-white"
                    />
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="submit"
                      className="bg-[#0F2942] text-white text-xs px-3 py-2 rounded"
                    >
                      Save & Revalidate
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditingFact(null)}
                      className="border border-slate-300 bg-white text-xs px-2.5 py-2 rounded"
                    >
                      Cancel
                    </button>
                  </div>
                </form>
              )}

              <div className="overflow-x-auto">
                <table className="w-full text-sm text-left border-collapse">
                  <thead>
                    <tr className="border-b border-slate-200 text-xs text-slate-500 uppercase">
                      <th className="py-2 pr-3">Document</th>
                      <th className="py-2 pr-3">ID / Type</th>
                      <th className="py-2 pr-3">Chainage</th>
                      <th className="py-2 pr-3">Span / count</th>
                      <th className="py-2 pr-3">Width</th>
                      <th className="py-2 pr-3">Method</th>
                      <th className="py-2">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {visibleFacts.map((f) => (
                      <tr
                        key={f.id}
                        className={f.uncertain ? "bg-amber-50/40" : ""}
                      >
                        <td className="py-2 pr-3">
                          <div className="font-medium">{f.document_name}</div>
                          <div className="text-xs text-slate-500">
                            {f.cell_ref || `p.${f.page_number}`}
                          </div>
                        </td>
                        <td className="py-2 pr-3">
                          <span className="font-medium">
                            {f.structure_id || "-"}
                          </span>{" "}
                          <span className="text-xs text-slate-600">
                            ({f.structure_type || "unknown"})
                          </span>
                        </td>
                        <td className="py-2 pr-3">{f.chainage_raw || "-"}</td>
                        <td className="py-2 pr-3">
                          {f.structure_count != null
                            ? `${f.structure_count} reported`
                            : f.span_m !== null ? `${f.span_m} m` : "-"}
                        </td>
                        <td className="py-2 pr-3">
                          {f.width_m !== null ? `${f.width_m} m` : "-"}
                          {f.width_label && <div className="text-xs text-slate-500">{f.width_label}</div>}
                        </td>
                        <td className="py-2 pr-3 text-xs text-slate-600">
                          {f.extraction_method}
                          {f.officer_corrected && (
                            <span className="ml-1 text-emerald-700 font-medium">
                              (edited)
                            </span>
                          )}
                        </td>
                        <td className="py-2">
                          {f.structure_count == null && <button
                            onClick={() => {
                              setEditingFact(f);
                              setEditStructureId(f.structure_id || "");
                              setEditStructureType(f.structure_type || "");
                              setEditChainage(f.chainage_raw || "");
                              setEditSpan(f.span_raw || "");
                              setEditWidth(f.width_raw || "");
                            }}
                            className="text-xs text-[#0F2942] underline"
                          >
                            Edit
                          </button>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {boqItems.length > 0 && (
              <div className="bg-white rounded-lg border border-slate-200 p-5 shadow-sm">
                <h2 className="font-semibold text-[#0F2942] mb-3">
                  Parsed Excel BOQ Line Items ({boqItems.length})
                </h2>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm text-left border-collapse">
                    <thead>
                      <tr className="border-b border-slate-200 text-xs text-slate-500 uppercase">
                        <th className="py-2 pr-3">Cell</th>
                        <th className="py-2 pr-3">Code</th>
                        <th className="py-2 pr-3">Description</th>
                        <th className="py-2 pr-3">Qty</th>
                        <th className="py-2 pr-3">Rate</th>
                        <th className="py-2 pr-3">Stated</th>
                        <th className="py-2">Expected</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {boqItems.map((b) => (
                        <tr
                          key={b.id}
                          className={
                            b.arithmetic_mismatch
                              ? "bg-red-50/70"
                              : b.is_total_row
                              ? "bg-slate-50 font-semibold"
                              : ""
                          }
                        >
                          <td className="py-2 pr-3 text-xs font-mono">
                            {b.cell_ref}
                          </td>
                          <td className="py-2 pr-3">{b.item_code || "-"}</td>
                          <td className="py-2 pr-3">{b.description}</td>
                          <td className="py-2 pr-3">
                            {b.quantity !== null
                              ? `${b.quantity} ${b.unit || ""}`
                              : "-"}
                          </td>
                          <td className="py-2 pr-3">
                            {b.rate !== null ? b.rate.toLocaleString() : "-"}
                          </td>
                          <td className="py-2 pr-3">
                            {b.stated_amount !== null
                              ? b.stated_amount.toLocaleString()
                              : "-"}
                          </td>
                          <td className="py-2">
                            {b.computed_amount !== null
                              ? b.computed_amount.toLocaleString()
                              : "-"}
                            {b.arithmetic_mismatch && (
                              <span className="ml-2 text-xs text-red-700 font-semibold">
                                Mismatch
                              </span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}

        {/* 4. VALIDATION RESULTS + SIDE-BY-SIDE EVIDENCE + OFFICER REVIEW */}
        {activeTab === "findings" && (
          <div className="space-y-4">
            <div className="flex justify-end">
              <HighwaySignboard
                label="Validation & Evidence"
                variant="green"
                direction="left"
              />
            </div>
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
              {/* Findings List */}
              <div className="lg:col-span-5 bg-white rounded-[14px] border border-slate-200 p-4 shadow-sm space-y-3">
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <h2 className="font-bold text-[#0153ab] flex items-center gap-2">
                      <ShieldAlert className="w-4 h-4" /> Discrepancies (
                      {filteredFindings.length})
                    </h2>
                    <select
                      id="severity-filter"
                      aria-label="Filter by severity"
                      value={severityFilter}
                      onChange={(e) => setSeverityFilter(e.target.value)}
                      className="border border-slate-300 rounded px-2 py-1 text-xs"
                    >
                      <option value="ALL">All Severities</option>
                      <option value="Critical">Critical</option>
                      <option value="Major">Major</option>
                      <option value="Minor">Minor</option>
                      <option value="Advisory">Advisory</option>
                    </select>
                  </div>
                  <div className="grid grid-cols-3 gap-2">
                    <select
                      id="category-filter"
                      aria-label="Filter by category"
                      value={categoryFilter}
                      onChange={(e) => setCategoryFilter(e.target.value)}
                      className="border border-slate-300 rounded px-2 py-1 text-xs"
                    >
                      <option value="ALL">All Categories</option>
                      {categories.map((cat) => (
                        <option key={cat} value={cat}>
                          {cat}
                        </option>
                      ))}
                    </select>
                    <select
                      id="review-status-filter"
                      aria-label="Filter by review status"
                      value={reviewFilter}
                      onChange={(e) => setReviewFilter(e.target.value)}
                      className="border border-slate-300 rounded px-2 py-1 text-xs"
                    >
                      <option value="ALL">All Statuses</option>
                      <option value="pending_review">Pending</option>
                      <option value="accepted">Accepted</option>
                      <option value="needs_investigation">Investigate</option>
                      <option value="rejected">Rejected</option>
                    </select>
                    <input
                      id="structure-filter"
                      aria-label="Filter by structure or chainage"
                      type="text"
                      placeholder="Structure / km..."
                      value={structureFilter}
                      onChange={(e) => setStructureFilter(e.target.value)}
                      className="border border-slate-300 rounded px-2 py-1 text-xs"
                    />
                  </div>
                </div>

              <div className="space-y-2 max-h-[680px] overflow-y-auto pr-1">
                {filteredFindings.length === 0 ? (
                  <p className="text-sm text-slate-500 py-4">
                    No findings match this filter.
                  </p>
                ) : (
                  filteredFindings.map((f) => (
                    <button
                      key={f.id}
                      onClick={() => setSelectedFinding(f)}
                      className={`w-full text-left border rounded-md p-3 transition-colors ${
                        selectedFinding?.id === f.id
                          ? "border-[#0F2942] bg-slate-50"
                          : "border-slate-200 hover:bg-slate-50"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 mb-1">
                        <span
                          className={`text-xs font-semibold px-2 py-0.5 rounded border ${
                            SEVERITY_BADGE[f.severity]
                          }`}
                        >
                          {f.severity}
                        </span>
                        <span className="text-[11px] text-slate-500">
                          {f.rule_id} • {f.review_status.replace("_", " ")}
                        </span>
                      </div>
                      <div className="text-sm font-semibold text-slate-900">
                        {f.title}
                      </div>
                      <div className="text-xs text-slate-600 line-clamp-2 mt-1">
                        {f.summary}
                      </div>
                    </button>
                  ))
                )}
              </div>
            </div>

            {/* Evidence Viewer & Officer Review */}
            <div className="lg:col-span-7 bg-white rounded-lg border border-slate-200 p-5 shadow-sm">
              {!selectedFinding || selectedFinding.project_id !== activeProjectId ? (
                <p className="text-sm text-slate-500">
                  Select a finding on the left to inspect its source evidence
                  and record an officer decision.
                </p>
              ) : (
                <div className="space-y-5">
                  <div>
                    <div className="flex items-center gap-2 mb-1">
                      <span
                        className={`text-xs font-semibold px-2 py-0.5 rounded border ${
                          SEVERITY_BADGE[selectedFinding.severity]
                        }`}
                      >
                        {selectedFinding.severity}
                      </span>
                      <span className="text-xs text-slate-500">
                        {selectedFinding.category} ({selectedFinding.rule_id})
                      </span>
                    </div>
                    <h3 className="text-lg font-bold text-[#0F2942]">
                      {selectedFinding.title}
                    </h3>
                    <p className="text-sm text-slate-700 mt-1">
                      {selectedFinding.summary}
                    </p>
                    <p className="text-xs text-slate-600 mt-2 bg-slate-50 border border-slate-200 rounded p-2.5">
                      <strong>Suggested action:</strong>{" "}
                      {selectedFinding.suggested_action}
                    </p>
                  </div>

                  {/* Side-by-Side Evidence Cards */}
                  <div>
                    <h4 className="text-sm font-semibold text-[#0F2942] mb-2">
                      Traceable Source Evidence (Side-by-Side)
                    </h4>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      {selectedFinding.evidence.map((ev, idx) => {
                        const isPdf = ev.document_name
                          .toLowerCase()
                          .endsWith(".pdf");
                        return (
                          <div
                            key={idx}
                            className="border border-slate-200 rounded p-3 bg-slate-50 flex flex-col gap-2"
                          >
                            <div className="flex items-center justify-between text-xs gap-1">
                              <span className="font-semibold text-slate-800">
                                {ev.document_name}{isPdf && ` (p.${ev.page_number})`}
                              </span>
                              <div className="flex items-center gap-1">
                                {ev.revision && (
                                  <span className="bg-indigo-100 text-indigo-800 px-1.5 py-0.5 rounded">
                                    {ev.revision}
                                  </span>
                                )}
                                {ev.cell_ref && (
                                  <span className="bg-emerald-100 text-emerald-800 px-1.5 py-0.5 rounded">
                                    {ev.cell_ref}
                                  </span>
                                )}
                              </div>
                            </div>
                            {(ev.raw_value || ev.normalized_value) && (
                              <div className="text-xs text-slate-700">
                                Raw: <code>{ev.raw_value || "-"}</code> →
                                Normalized:{" "}
                                <strong>{ev.normalized_value || "-"}</strong>
                              </div>
                            )}
                            <div className="text-xs bg-white border border-slate-200 rounded p-2 text-slate-700 font-mono whitespace-pre-wrap">
                              {ev.snippet}
                            </div>
                            {isPdf && activeProjectId && (
                              <div className="space-y-1.5">
                                <AuthPreviewImage
                                  alt={`${ev.document_name} page ${ev.page_number} highlighted evidence`}
                                  srcUrl={pagePreviewUrl(activeProjectId, ev)}
                                  className="w-full max-h-72 object-contain border border-slate-300 rounded bg-white"
                                />
                                <button
                                  type="button"
                                  onClick={() =>
                                    openAuthenticatedFile(
                                      documentFileUrl(
                                        activeProjectId,
                                        ev.document_id
                                      )
                                    ).catch((err) =>
                                      setErrorMsg(
                                        err instanceof Error
                                          ? err.message
                                          : "Unable to open PDF"
                                      )
                                    )
                                  }
                                  className="inline-flex items-center gap-1 text-xs text-[#0F2942] underline"
                                >
                                  <ExternalLink className="w-3 h-3" /> Open full
                                  PDF (p.{ev.page_number})
                                </button>
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  {/* Officer Review */}
                  <div className="border-t border-slate-200 pt-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h4 className="text-sm font-semibold text-[#0F2942]">
                        Officer Decision (Status:{" "}
                        {selectedFinding.review_status.replace("_", " ")})
                      </h4>
                      {(selectedFinding.reviewed_by ||
                        selectedFinding.reviewed_at) && (
                        <span className="text-xs text-slate-500">
                          {selectedFinding.reviewed_by
                            ? `${selectedFinding.reviewed_by} • `
                            : ""}
                          {selectedFinding.reviewed_at
                            ? new Date(
                                selectedFinding.reviewed_at
                              ).toLocaleString()
                            : ""}
                        </span>
                      )}
                    </div>
                    <textarea
                      id="officer-review-note"
                      aria-label="Officer review note"
                      rows={2}
                      placeholder="Add officer observation / verification note..."
                      value={officerNoteDraft}
                      onChange={(e) => setOfficerNoteDraft(e.target.value)}
                      className="w-full border border-slate-300 rounded-lg p-2.5 text-sm"
                    />
                    <div className="flex flex-wrap gap-2">
                      <button
                        disabled={busy}
                        onClick={() => handleReviewFinding("accepted")}
                        className="inline-flex items-center gap-1.5 bg-[#007a52] hover:bg-[#006342] text-white text-xs font-semibold px-3.5 py-2 rounded-lg"
                      >
                        <CheckCircle2 className="w-4 h-4" /> Accept Finding
                      </button>
                      <button
                        disabled={busy}
                        onClick={() =>
                          handleReviewFinding("needs_investigation")
                        }
                        className="inline-flex items-center gap-1.5 bg-amber-600 hover:bg-amber-500 text-white text-xs font-semibold px-3.5 py-2 rounded-lg"
                      >
                        <AlertTriangle className="w-4 h-4" /> Needs
                        Investigation
                      </button>
                      <button
                        disabled={busy}
                        onClick={() => handleReviewFinding("rejected")}
                        className="inline-flex items-center gap-1.5 bg-slate-600 hover:bg-slate-500 text-white text-xs font-semibold px-3.5 py-2 rounded-lg"
                      >
                        Reject / False Positive
                      </button>
                    </div>
                    {(selectedFinding.review_history?.length ?? 0) > 0 && (
                      <div className="mt-3 pt-3 border-t border-slate-200 space-y-1.5">
                        <div className="text-xs font-semibold text-[#0F2942]">
                          Audit Review History (
                          {selectedFinding.review_history!.length})
                        </div>
                        <div className="space-y-1 max-h-40 overflow-y-auto">
                          {selectedFinding.review_history!.map((h) => (
                            <div
                              key={h.id}
                              className="text-[11px] bg-slate-50 border border-slate-200 rounded px-2.5 py-1.5 text-slate-700"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-1 font-medium">
                                <span>
                                  {h.event_type === "superseded_by_revalidation"
                                    ? "Prior review archived on revalidation"
                                    : h.event_type === "resolved_on_revalidation"
                                    ? "Resolved on revalidation"
                                    : "Officer decision"}
                                  :{" "}
                                  <strong className="uppercase">
                                    {h.review_status.replace("_", " ")}
                                  </strong>
                                </span>
                                <span className="text-slate-500">
                                  {h.reviewed_by || "Officer"} •{" "}
                                  {new Date(
                                    h.reviewed_at || h.recorded_at
                                  ).toLocaleString()}
                                </span>
                              </div>
                              {h.officer_note && (
                                <div className="text-slate-600 mt-0.5">
                                  Note: {h.officer_note}
                                </div>
                              )}
                              {h.superseded_reason && (
                                <div className="text-amber-700 mt-0.5">
                                  {h.superseded_reason}
                                </div>
                              )}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
          </div>
        )}

        {/* 5. EXPORT & RULES */}
        {activeTab === "export" && (
          <div className="space-y-4">
            <HighwaySignboard label="Audit Export & Rules" variant="blue" />
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
              <div className="lg:col-span-5 bg-white rounded-[14px] border border-slate-200 p-5 shadow-sm space-y-4">
                <h2 className="font-bold text-[#0153ab]">
                  Audit Report Export
                </h2>
              {!activeProject ? (
                <p className="text-sm text-slate-500">
                  Select a project to export its audit report.
                </p>
              ) : (
                <>
                  <div className="text-sm text-slate-700 space-y-1 bg-slate-50 border border-slate-200 rounded p-3">
                    <div>
                      <strong>Project:</strong> {activeProject.name} (
                      {activeProject.highway_code})
                    </div>
                    <div>
                      <strong>Documents:</strong> {documents.length}
                    </div>
                    <div>
                      <strong>Findings:</strong> {findings.length} (
                      {reviewedCount} reviewed,{" "}
                      {findings.length - reviewedCount} pending)
                    </div>
                  </div>
                  <p className="text-xs text-slate-600">
                    The exported ReportLab PDF includes project metadata,
                    severity breakdown, all findings with source document/page
                    or cell citations, extracted snippets, suggested actions,
                    and officer review notes.
                  </p>
                  <div className="flex flex-wrap gap-3">
                    <button
                      type="button"
                      onClick={() =>
                        openAuthenticatedFile(
                          exportReportUrl(activeProject.id, "pdf"),
                          `audit_report_project_${activeProject.id}.pdf`
                        ).catch((err) =>
                          setErrorMsg(
                            err instanceof Error ? err.message : "Export failed"
                          )
                        )
                      }
                      className="inline-flex items-center gap-2 bg-emerald-700 hover:bg-emerald-600 text-white text-sm font-medium px-4 py-2 rounded"
                    >
                      <Download className="w-4 h-4" /> Download Audit Report PDF
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        openAuthenticatedFile(
                          exportReportUrl(activeProject.id, "json"),
                          `audit_report_project_${activeProject.id}.json`
                        ).catch((err) =>
                          setErrorMsg(
                            err instanceof Error ? err.message : "Export failed"
                          )
                        )
                      }
                      className="inline-flex items-center gap-2 border border-slate-300 hover:bg-slate-50 text-slate-800 text-sm font-medium px-4 py-2 rounded"
                    >
                      Download JSON Bundle
                    </button>
                  </div>
                </>
              )}
            </div>

            <div className="lg:col-span-7 bg-white rounded-[14px] border border-slate-200 p-5 shadow-sm">
              <h2 className="font-bold text-[#0153ab] mb-1">
                Versioned Validation &amp; Compliance Rules (
                {rulesManifest ? `v${rulesManifest.version}` : "..."})
              </h2>
              <p className="text-xs text-slate-500 mb-4">
                IRC/MoRTH compliance rules remain explicitly disabled until
                source edition, clause number, and applicability are verified.
              </p>
              <div className="space-y-2">
                {(rulesManifest?.rules || []).map((r) => (
                  <div
                    key={r.rule_id}
                    className="border border-slate-200 rounded p-3 flex items-start justify-between gap-3 text-sm"
                  >
                    <div>
                      <div className="font-semibold text-slate-900">
                        {r.rule_id} — {r.name}
                      </div>
                      <div className="text-xs text-slate-500">
                        Tier: {r.tier}
                        {r.applicability ? ` • ${r.applicability}` : ""}
                      </div>
                    </div>
                    <span
                      className={`text-xs font-medium px-2 py-0.5 rounded shrink-0 ${
                        r.enabled
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {r.enabled ? "Active" : "Not Evaluated"}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
          </div>
        )}
      </main>
      <GovFooter />
    </div>
  );
}
