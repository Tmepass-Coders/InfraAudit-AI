"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  ArrowUpRight,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Eye,
  EyeOff,
  FileSpreadsheet,
  FileText,
  KeyRound,
  Lock,
  Ruler,
  ShieldCheck,
} from "lucide-react";
import {
  apiFetch,
  fetchCurrentOfficer,
  getAuthToken,
  HealthStatus,
  loginOfficer,
  OfficerProfile,
  registerOfficer,
  RulesManifest,
} from "@/lib/api";
import {
  GovFooter,
  GovTopBar,
  HighwaySignboard,
  NhaiBrandLogo,
} from "@/components/PortalChrome";

type AuthMode = "login" | "register";

const FAQ_ITEMS = [
  {
    q: "How does InfraAudit-AI check consistency across DPR documents?",
    a: "It extracts structure IDs, types, chainages, spans, and carriageway widths from digital DPR reports (PyMuPDF), technical schedule tables (pdfplumber), GAD drawings, and Excel BOQs (openpyxl), normalizes units (e.g., 7500 mm → 7.5 m; Km 12.450 → 12+450), and runs deterministic cross-document rules.",
  },
  {
    q: "Does InfraAudit-AI replace NHAI reviewing officers or auto-approve DPRs?",
    a: "No. It is strictly an engineering review assistant. Every discrepancy starts in pending_review status with exact document, page, or cell evidence so authorized NHAI officers can inspect, edit extracted parameters, and record signed decisions.",
  },
  {
    q: "Does the system require paid cloud APIs or upload confidential NHAI files externally?",
    a: "No. Everything executes 100% locally on existing hardware at zero additional API cost. Optional LLM extraction (Ollama qwen2.5:3b) and OCR run locally and only emit values verified against the source text.",
  },
  {
    q: "Why are some IRC / MoRTH rules marked as Not Evaluated?",
    a: "In line with engineering rigor, technical compliance rules (such as ADV-IRC-001) remain disabled until the exact IRC/MoRTH edition, clause number, and highway applicability conditions have been verified by a domain engineer.",
  },
];

interface LandingPortalProps {
  onAuthenticated?: (officer: OfficerProfile) => void;
}

export default function LandingPortal({ onAuthenticated }: LandingPortalProps) {
  const router = useRouter();
  const [mode, setMode] = useState<AuthMode>("login");
  const [officerId, setOfficerId] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [designation, setDesignation] = useState("Reviewing Officer");
  const [region, setRegion] = useState("NHAI Regional Office");
  const [showPassword, setShowPassword] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [openFaq, setOpenFaq] = useState<number | null>(0);
  const [activeNav, setActiveNav] = useState<string>("home");
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [rules, setRules] = useState<RulesManifest | null>(null);

  useEffect(() => {
    if (!onAuthenticated) {
      const token = getAuthToken();
      if (token) {
        fetchCurrentOfficer()
          .then(() => router.replace("/"))
          .catch(() => {
            // Stay on landing page if token is expired or invalid
          });
      }
    }

    Promise.all([
      apiFetch<HealthStatus>("/api/health"),
      apiFetch<RulesManifest>("/api/rules"),
    ])
      .then(([h, r]) => {
        setHealth(h);
        setRules(r);
      })
      .catch(() => {
        // Backend may still be starting; login card handles errors cleanly
      });
  }, [onAuthenticated, router]);

  function scrollToSection(id: string) {
    setActiveNav(id);
    if (typeof document !== "undefined") {
      document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });
    }
  }

  function fillDemoCredentials() {
    setMode("login");
    setOfficerId("NHAI-OFF-001");
    setPassword("nhai-demo-2026");
    setErrorMsg(null);
    scrollToSection("login-card");
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const auth =
        mode === "login"
          ? await loginOfficer(officerId.trim(), password)
          : await registerOfficer({
              officer_id: officerId.trim(),
              full_name: fullName.trim(),
              designation: designation.trim(),
              region: region.trim(),
              password,
            });
      if (onAuthenticated) {
        onAuthenticated(auth.officer);
      } else {
        router.replace("/");
      }
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Authentication failed"
      );
    } finally {
      setSubmitting(false);
    }
  }

  const activeRuleCount = (rules?.rules || []).filter((r) => r.enabled).length;

  return (
    <div className="min-h-screen flex flex-col bg-[#EBEFF6]">
      {/* 3-Tier Sovereign NHAI Header */}
      <header className="sticky top-0 z-50 w-full bg-white shadow-xs">
        <GovTopBar />

        <div className="border-b border-[#a5a5ca]/20 px-4 sm:px-6 py-2.5 bg-white">
          <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-3">
            <NhaiBrandLogo />
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={fillDemoCredentials}
                className="border border-[#0056b8] text-[#0056b8] hover:bg-[#EBF4FF] text-xs sm:text-sm font-medium px-4 py-2 rounded-[8.7px] transition-colors"
              >
                Demo Credentials
              </button>
              <button
                type="button"
                onClick={() => scrollToSection("login-card")}
                className="bg-[#0056b8] hover:bg-[#0153ab] text-white text-xs sm:text-sm font-medium px-4 py-2 rounded-[8.7px] transition-colors"
              >
                Officer Sign In
              </button>
            </div>
          </div>
        </div>

        <nav className="bg-white px-4 sm:px-6 border-b border-slate-100">
          <div className="max-w-7xl mx-auto flex items-center justify-center gap-6 sm:gap-9 overflow-x-auto text-sm sm:text-base">
            {[
              { id: "home", label: "Home" },
              { id: "services", label: "Audit Services" },
              { id: "workflow", label: "Validation Workflow" },
              { id: "faqs", label: "Officer FAQs" },
            ].map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => scrollToSection(item.id)}
                className={`py-2.5 border-b-2 whitespace-nowrap transition-colors ${
                  activeNav === item.id
                    ? "border-[#0153ab] text-black font-medium"
                    : "border-transparent text-gray-700 hover:text-[#0153ab]"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
        </nav>
      </header>

      {/* Hero Section (White -> #ecf0f6 gradient) */}
      <section
        id="home"
        className="bg-gradient-to-b from-white via-[#f5f8fc] to-[#EBEFF6] px-4 sm:px-6 pt-10 pb-14"
      >
        <div className="max-w-7xl mx-auto space-y-10">
          <div className="text-center max-w-3xl mx-auto space-y-3">
            <p className="text-base sm:text-xl font-bold text-[#0153ab]">
              NHAI Innovation Hackathon 8.0 • Engineering Review Assistant
            </p>
            <h1 className="text-3xl sm:text-5xl font-bold tracking-tight text-black leading-tight">
              AI-Powered Highway DPR Validator
            </h1>
            <p className="text-sm sm:text-base text-[#4B4B4B] max-w-2xl mx-auto">
              Verify Detailed Project Reports, Technical Schedules, GAD
              drawings, and Bills of Quantities with traceable source evidence
              and accountable officer sign-off.
            </p>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
            {/* Left: Tilted Rajmargyatra-Style Highway Audit Card */}
            <div className="lg:col-span-6 flex flex-col items-center justify-center">
              <div className="relative w-full max-w-[445px]">
                {/* Blurred reflection shadow */}
                <div
                  aria-hidden="true"
                  className="absolute inset-x-6 -bottom-4 h-24 rounded-2xl bg-[#0153ab]/25 blur-xl"
                />

                {/* Tilted Cobalt Gradient Card */}
                <div className="relative rounded-[15px] bg-gradient-to-r from-[#0668D2] to-[#0153AB] text-white shadow-xl overflow-hidden transform -rotate-2 transition-transform hover:rotate-0 duration-300">
                  <div className="px-6 pt-5 pb-4 flex items-center justify-between">
                    <div>
                      <div className="text-[11px] uppercase tracking-[0.12em] text-blue-100 font-semibold">
                        NHAI Technical Appraisal
                      </div>
                      <div className="text-xl font-extrabold tracking-tight mt-0.5">
                        InfraAudit-AI
                      </div>
                    </div>
                    <span className="bg-white/15 border border-white/30 px-2.5 py-1 rounded-full text-xs font-semibold">
                      PoC v1.0
                    </span>
                  </div>

                  {/* Signature dark navy stripe */}
                  <div className="bg-[#13181e]/50 px-6 py-3 text-center text-xs sm:text-sm font-bold tracking-[0.08em] uppercase">
                    Cross-Document &amp; BOQ Consistency
                  </div>

                  <div className="px-6 py-5 grid grid-cols-3 gap-3">
                    <div>
                      <div className="text-[10px] uppercase tracking-wider text-blue-100">
                        Active Rules
                      </div>
                      <div className="text-xl sm:text-2xl font-bold mt-0.5">
                        {activeRuleCount || 10}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] uppercase tracking-wider text-blue-100">
                        Execution
                      </div>
                      <div className="text-xl sm:text-2xl font-bold mt-0.5">
                        Local
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] uppercase tracking-wider text-blue-100">
                        API Cost
                      </div>
                      <div className="text-xl sm:text-2xl font-bold mt-0.5">
                        ₹0
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
                <button
                  type="button"
                  onClick={() => scrollToSection("services")}
                  className="bg-[#0153ab] hover:bg-[#004796] text-white font-semibold text-sm px-7 py-2.5 rounded-[40px] shadow-sm transition-colors"
                >
                  Explore DPR Checks
                </button>
                <button
                  type="button"
                  onClick={fillDemoCredentials}
                  className="border border-[#0153ab] text-[#0153ab] hover:bg-[#EBF4FF] font-semibold text-sm px-6 py-2.5 rounded-[40px] transition-colors"
                >
                  Use Demo Officer
                </button>
              </div>
            </div>

            {/* Right: Officer Sign-In / Registration Card */}
            <div id="login-card" className="lg:col-span-6">
              <div className="bg-white rounded-[14px] border border-slate-200/80 shadow-md p-6 sm:p-8 max-w-lg mx-auto space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="text-[11px] font-semibold uppercase tracking-[0.09em] text-[#76777D]">
                      Authorized Appraisal Access
                    </div>
                    <h2 className="text-xl sm:text-2xl font-bold text-[#0153ab] mt-0.5">
                      {mode === "login"
                        ? "NHAI Officer Sign In"
                        : "Register Reviewing Officer"}
                    </h2>
                  </div>
                  <ShieldCheck className="w-7 h-7 text-[#007a52]" />
                </div>

                {/* Mode Switcher */}
                <div className="grid grid-cols-2 bg-[#EBEFF6] p-1 rounded-lg text-sm font-medium">
                  <button
                    type="button"
                    onClick={() => {
                      setMode("login");
                      setErrorMsg(null);
                    }}
                    className={`py-2 rounded-md transition-colors ${
                      mode === "login"
                        ? "bg-white text-[#0153ab] shadow-xs font-semibold"
                        : "text-[#4B4B4B] hover:text-black"
                    }`}
                  >
                    Officer Sign In
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setMode("register");
                      setErrorMsg(null);
                    }}
                    className={`py-2 rounded-md transition-colors ${
                      mode === "register"
                        ? "bg-white text-[#0153ab] shadow-xs font-semibold"
                        : "text-[#4B4B4B] hover:text-black"
                    }`}
                  >
                    Register Officer
                  </button>
                </div>

                {errorMsg && (
                  <div className="bg-red-50 border border-red-200 text-red-800 px-3.5 py-2.5 rounded-lg text-xs font-medium">
                    {errorMsg}
                  </div>
                )}

                <form onSubmit={handleSubmit} className="space-y-4">
                  {/* Tactile License-Plate Inspired Officer ID Field */}
                  <div>
                    <label
                      htmlFor="officer-id"
                      className="block text-xs font-semibold uppercase tracking-wide text-[#4B4B4B] mb-1.5"
                    >
                      Enter Officer ID
                    </label>
                    <div className="flex items-stretch rounded-lg bg-white nhai-vrn-ring overflow-hidden">
                      <div className="px-3 bg-[#EBF4FF] border-r border-[#0153AB]/30 flex items-center gap-1.5 text-[11px] font-bold text-[#0153ab] shrink-0">
                        <KeyRound className="w-3.5 h-3.5" />
                        NHAI
                      </div>
                      <input
                        id="officer-id"
                        type="text"
                        autoComplete="username"
                        required
                        placeholder="NHAI-OFF-001"
                        value={officerId}
                        onChange={(e) => setOfficerId(e.target.value)}
                        className="w-full px-3.5 py-2.5 text-sm font-medium text-[#333333] placeholder:text-[#9CA3AF] focus:outline-none"
                      />
                    </div>
                  </div>

                  {mode === "register" && (
                    <>
                      <div>
                        <label
                          htmlFor="full-name"
                          className="block text-xs font-semibold uppercase tracking-wide text-[#4B4B4B] mb-1"
                        >
                          Full Name
                        </label>
                        <input
                          id="full-name"
                          type="text"
                          required
                          placeholder="e.g., R. Verma"
                          value={fullName}
                          onChange={(e) => setFullName(e.target.value)}
                          className="w-full border border-slate-300 rounded-lg px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#0153ab]/30 focus:border-[#0153ab]"
                        />
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <div>
                          <label
                            htmlFor="designation"
                            className="block text-xs font-semibold uppercase tracking-wide text-[#4B4B4B] mb-1"
                          >
                            Designation
                          </label>
                          <input
                            id="designation"
                            type="text"
                            value={designation}
                            onChange={(e) => setDesignation(e.target.value)}
                            className="w-full border border-slate-300 rounded-lg px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#0153ab]/30 focus:border-[#0153ab]"
                          />
                        </div>
                        <div>
                          <label
                            htmlFor="region"
                            className="block text-xs font-semibold uppercase tracking-wide text-[#4B4B4B] mb-1"
                          >
                            Regional Office
                          </label>
                          <div className="relative">
                            <Building2 className="w-4 h-4 text-slate-400 absolute left-2.5 top-2.5" />
                            <input
                              id="region"
                              type="text"
                              value={region}
                              onChange={(e) => setRegion(e.target.value)}
                              className="w-full border border-slate-300 rounded-lg pl-8 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#0153ab]/30 focus:border-[#0153ab]"
                            />
                          </div>
                        </div>
                      </div>
                    </>
                  )}

                  <div>
                    <label
                      htmlFor="officer-password"
                      className="block text-xs font-semibold uppercase tracking-wide text-[#4B4B4B] mb-1.5"
                    >
                      Password
                    </label>
                    <div className="relative">
                      <Lock className="w-4 h-4 text-[#0153ab] absolute left-3 top-3" />
                      <input
                        id="officer-password"
                        type={showPassword ? "text" : "password"}
                        autoComplete={
                          mode === "login" ? "current-password" : "new-password"
                        }
                        required
                        minLength={mode === "register" ? 6 : 4}
                        placeholder={
                          mode === "login"
                            ? "Enter password"
                            : "Minimum 6 characters"
                        }
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        className="w-full border border-[#0153ab]/50 rounded-lg pl-9 pr-10 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-[#0153ab]/30 focus:border-[#0153ab]"
                      />
                      <button
                        type="button"
                        aria-label={
                          showPassword ? "Hide password" : "Show password"
                        }
                        onClick={() => setShowPassword((prev) => !prev)}
                        className="absolute right-3 top-2.5 text-slate-400 hover:text-[#0153ab]"
                      >
                        {showPassword ? (
                          <EyeOff className="w-4 h-4" />
                        ) : (
                          <Eye className="w-4 h-4" />
                        )}
                      </button>
                    </div>
                  </div>

                  <button
                    type="submit"
                    disabled={submitting}
                    className="w-full nhai-tactile-btn text-sm font-semibold py-2.5 rounded-lg transition-colors disabled:opacity-50"
                  >
                    {submitting
                      ? "Authenticating..."
                      : mode === "login"
                      ? "Sign In to Workbench"
                      : "Create Officer Account & Sign In"}
                  </button>
                </form>

                <div className="bg-[#EBF4FF] border border-[#CDE1FF] rounded-xl p-3 text-xs text-[#4B4B4B] flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-semibold text-[#0153ab]">
                      Demo Account:
                    </span>{" "}
                    <code className="font-mono font-semibold text-[#333333]">
                      NHAI-OFF-001
                    </code>{" "}
                    /{" "}
                    <code className="font-mono font-semibold text-[#333333]">
                      nhai-demo-2026
                    </code>
                  </div>
                  <button
                    type="button"
                    onClick={fillDemoCredentials}
                    className="text-[#0153ab] font-bold underline hover:text-[#004796]"
                  >
                    Fill Demo Credentials
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* DPR Audit Services — Asymmetric 3-Column Bento Grid (#EBEFF6) */}
      <section id="services" className="bg-[#EBEFF6] px-4 sm:px-6 py-12">
        <div className="max-w-7xl mx-auto">
          <div className="mb-2">
            <HighwaySignboard label="DPR Audit Services" variant="blue" />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {/* Row 1, Col 1: Core Cross-Document Check */}
            <div className="bg-white rounded-lg shadow-xs hover:shadow-md transition-shadow p-6 min-h-[230px] flex justify-between gap-3 relative">
              <div className="flex flex-col justify-between">
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-[0.09em] text-[#76777D]">
                    Core Consistency
                  </div>
                  <h3 className="text-2xl font-bold text-[#0153ab] mt-1">
                    Width &amp; Span Check
                  </h3>
                  <p className="text-sm text-gray-500 mt-2 leading-relaxed">
                    Cross-checks carriageway widths, spans, and chainages across
                    DPR, Schedule, and GAD.
                  </p>
                </div>
                <div className="flex items-center gap-2 pt-3">
                  <span className="w-8 h-8 rounded-full border border-slate-300 flex items-center justify-center text-[#0153ab]">
                    <Ruler className="w-4 h-4" />
                  </span>
                  <span className="w-8 h-8 rounded-full border border-slate-300 flex items-center justify-center text-[#0153ab]">
                    <FileText className="w-4 h-4" />
                  </span>
                  <span className="w-8 h-8 rounded-full border border-slate-300 flex items-center justify-center text-[#007a52]">
                    <CheckCircle2 className="w-4 h-4" />
                  </span>
                </div>
              </div>

              {/* Yellow Caution Diamond Highway Sign Motif */}
              <div className="hidden sm:flex flex-col items-center justify-center shrink-0">
                <div className="w-16 h-16 bg-[#ffd100] border-2 border-black rounded-md rotate-45 flex items-center justify-center shadow-xs">
                  <span className="-rotate-45 text-xs font-extrabold text-black">
                    CORE
                  </span>
                </div>
                <span className="w-1.5 h-10 bg-slate-300 mt-1" />
              </div>

              <ArrowUpRight className="w-4 h-4 text-[#0153ab] absolute bottom-4 right-4" />
            </div>

            {/* Row 1, Col 2-3: Side-by-Side Evidence Viewer */}
            <div className="md:col-span-2 bg-white rounded-lg shadow-xs hover:shadow-md transition-shadow p-6 min-h-[230px] flex justify-between gap-4 relative overflow-hidden">
              <div className="max-w-md flex flex-col justify-between z-10">
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-[0.09em] text-[#76777D]">
                    Traceable Verification
                  </div>
                  <h3 className="text-2xl font-bold text-[#0153ab] mt-1">
                    Side-by-Side Evidence Viewer
                  </h3>
                  <p className="text-sm text-gray-500 mt-2 leading-relaxed">
                    Opens source PDF pages side-by-side with highlighted
                    bounding boxes, raw vs. normalized values, and direct full
                    PDF page links.
                  </p>
                </div>
                <div className="text-xs font-semibold text-[#0153ab] pt-3">
                  Supports PyMuPDF bounding boxes &amp; GAD title blocks
                </div>
              </div>

              {/* Dark Asphalt Curved Highway Illustration Motif */}
              <svg
                viewBox="0 0 260 180"
                aria-hidden="true"
                className="hidden sm:block w-56 h-44 shrink-0 self-end -mb-6 -mr-2"
              >
                <path
                  d="M20 180 C60 110, 120 75, 230 10 L255 10 C180 75, 145 120, 130 180 Z"
                  fill="#2B2F36"
                />
                <path
                  d="M72 180 C105 112, 152 74, 240 10"
                  stroke="#FFD100"
                  strokeWidth="3"
                  strokeDasharray="10 8"
                  fill="none"
                />
              </svg>

              <ArrowUpRight className="w-4 h-4 text-[#0153ab] absolute bottom-4 right-4" />
            </div>

            {/* Row 2, Col 1-2: BOQ & Cost Audit */}
            <div className="md:col-span-2 bg-white rounded-lg shadow-xs hover:shadow-md transition-shadow p-6 min-h-[230px] flex justify-between gap-4 relative">
              <div className="max-w-md flex flex-col justify-between">
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-[0.09em] text-[#76777D]">
                    Estimate Scrutiny
                  </div>
                  <h3 className="text-2xl font-bold text-[#0153ab] mt-1">
                    BOQ Arithmetic &amp; Revision Audit
                  </h3>
                  <p className="text-sm text-gray-500 mt-2 leading-relaxed">
                    Verifies Quantity × Rate = Amount for every Excel BOQ line
                    item, checks sheet totals, and flags revision mismatches
                    across project files.
                  </p>
                </div>
                <div className="text-xs font-semibold text-[#007a52] pt-3">
                  Exact Excel cell references (e.g., BOQ_Structures!F3)
                </div>
              </div>

              <div className="hidden sm:flex items-center justify-center bg-[#EBF4FF] border border-[#CDE1FF] rounded-xl px-5 py-4 shrink-0 self-center">
                <div className="space-y-1.5 text-xs font-mono text-[#0153ab]">
                  <div className="flex items-center gap-2 font-bold">
                    <FileSpreadsheet className="w-4 h-4 text-[#007a52]" />
                    openpyxl Cell Audit
                  </div>
                  <div className="text-slate-600">Qty × Rate = Expected</div>
                  <div className="text-red-700 font-semibold">
                    Δ Flagged with Cell Ref
                  </div>
                </div>
              </div>

              <ArrowUpRight className="w-4 h-4 text-[#0153ab] absolute bottom-4 right-4" />
            </div>

            {/* Row 2, Col 3: Officer Sign-Off & Export */}
            <div className="bg-white rounded-lg shadow-xs hover:shadow-md transition-shadow p-6 min-h-[230px] flex justify-between gap-3 relative">
              <div className="flex flex-col justify-between">
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-[0.09em] text-[#76777D]">
                    Officer Accountability
                  </div>
                  <h3 className="text-2xl font-bold text-[#0153ab] mt-1">
                    Audit Export
                  </h3>
                  <p className="text-sm text-gray-500 mt-2 leading-relaxed">
                    Accept, reject, or mark findings for investigation and
                    export ReportLab PDF reports.
                  </p>
                </div>
                <div className="text-xs font-semibold text-[#0153ab] pt-3">
                  PDF &amp; JSON Bundles
                </div>
              </div>

              <div className="hidden sm:flex flex-col items-center justify-center shrink-0">
                <div className="w-14 h-14 bg-[#ffd100] border-2 border-black rounded-md rotate-45 flex items-center justify-center shadow-xs">
                  <ArrowRight className="-rotate-45 w-6 h-6 text-black stroke-[2.75]" />
                </div>
                <span className="w-1.5 h-10 bg-slate-300 mt-1" />
              </div>

              <ArrowUpRight className="w-4 h-4 text-[#0153ab] absolute bottom-4 right-4" />
            </div>
          </div>
        </div>
      </section>

      {/* Cool Slate-Blue Band (#CFDBEC): Validation Workflow & System Readiness */}
      <section id="workflow" className="bg-[#CFDBEC] px-4 sm:px-6 py-14">
        <div className="max-w-7xl mx-auto">
          <div className="flex justify-end mb-2">
            <HighwaySignboard
              label="Validation Workflow"
              variant="green"
              direction="left"
            />
          </div>

          <div className="bg-white rounded-[14px] shadow-sm p-6 sm:p-8 grid grid-cols-1 lg:grid-cols-2 gap-8 items-center">
            <div className="space-y-4">
              <h2 className="text-2xl sm:text-3xl font-bold text-[#0153ab]">
                Deterministic 6-Stage DPR Validation
              </h2>
              <p className="text-sm sm:text-base text-[#4B4B4B] leading-relaxed">
                Designed for NHAI appraisal workflows: deterministic parsing and
                unit normalization prevent AI hallucination while preserving
                complete source traceability.
              </p>

              <div className="grid grid-cols-2 gap-3 text-xs">
                <div className="bg-[#EBEFF6] rounded-lg p-3">
                  <div className="text-[#76777D] uppercase font-semibold">
                    Backend Status
                  </div>
                  <div className="text-sm font-bold text-[#007a52] mt-0.5">
                    {health ? health.status.toUpperCase() : "Checking..."}
                  </div>
                </div>
                <div className="bg-[#EBEFF6] rounded-lg p-3">
                  <div className="text-[#76777D] uppercase font-semibold">
                    Rule Catalog
                  </div>
                  <div className="text-sm font-bold text-[#0153ab] mt-0.5">
                    {rules ? `v${rules.version} (${activeRuleCount} active)` : "v1.0.0"}
                  </div>
                </div>
              </div>

              <div className="pt-2">
                <button
                  type="button"
                  onClick={() => scrollToSection("login-card")}
                  className="nhai-tactile-btn text-sm font-semibold px-6 py-2.5 rounded-lg"
                >
                  Sign In to Start Audit
                </button>
              </div>
            </div>

            <div className="bg-[#EBF4FF] border border-[#CDE1FF] rounded-xl p-5 sm:p-6">
              <ol className="space-y-3 text-sm">
                {[
                  "1. Upload & Classify — DPR Reports, Schedules, GADs, BOQs",
                  "2. Deterministic Parse — PyMuPDF, pdfplumber & openpyxl",
                  "3. Normalize Engineering Units — Chainages, mm/m, N×L spans",
                  "4. Cross-Validate Rules — CORE-001..007 & NEXT-001..003",
                  "5. Officer Evidence Review — Highlighted PNGs & cell refs",
                  "6. Export Audit Report — ReportLab PDF & JSON sign-off",
                ].map((step) => (
                  <li
                    key={step}
                    className="bg-white rounded-lg px-3.5 py-2.5 border border-[#CDE1FF] text-[#333333] font-medium flex items-center gap-2.5"
                  >
                    <CheckCircle2 className="w-4 h-4 text-[#007a52] shrink-0" />
                    <span>{step}</span>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        </div>
      </section>

      {/* FAQs Accordion Card (#EBEFF6) */}
      <section id="faqs" className="bg-[#EBEFF6] px-4 sm:px-6 pt-12 pb-4">
        <div className="max-w-7xl mx-auto">
          <div className="mb-2">
            <HighwaySignboard label="FAQs" variant="blue" />
          </div>

          <div className="bg-white rounded-xl shadow-md p-6 sm:p-8 flex flex-col lg:flex-row gap-8">
            <div className="lg:w-[35%] space-y-4">
              <h2 className="text-3xl sm:text-4xl font-bold text-[#0153ab] leading-tight">
                Have a question?
              </h2>
              <p className="text-sm text-gray-500 leading-relaxed">
                Key governance, extraction, and validation details for NHAI
                reviewing officers and hackathon evaluators.
              </p>
              <button
                type="button"
                onClick={fillDemoCredentials}
                className="inline-flex items-center gap-1.5 bg-[#0153ab] hover:bg-[#004796] text-white text-sm font-semibold px-5 py-2.5 rounded-[12px] transition-colors"
              >
                Try Demo Workbench
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>

            <div className="lg:w-[65%] divide-y divide-slate-200">
              {FAQ_ITEMS.map((item, idx) => {
                const isOpen = openFaq === idx;
                return (
                  <div key={item.q} className="py-3.5 first:pt-0 last:pb-0">
                    <button
                      type="button"
                      onClick={() => setOpenFaq(isOpen ? null : idx)}
                      className="w-full flex items-center justify-between gap-4 text-left py-1 text-base font-semibold text-[#333333] hover:text-[#0153ab]"
                    >
                      <span>{item.q}</span>
                      <ChevronDown
                        className={`w-5 h-5 shrink-0 text-[#0153ab] transition-transform ${
                          isOpen ? "rotate-180" : ""
                        }`}
                      />
                    </button>
                    {isOpen && (
                      <p className="text-sm text-gray-500 mt-2 leading-relaxed pr-6">
                        {item.a}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </section>

      <GovFooter onJumpSection={scrollToSection} />
    </div>
  );
}
