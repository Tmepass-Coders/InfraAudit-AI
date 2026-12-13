"use client";

import { useState } from "react";
import { ArrowDownLeft, ArrowDownRight, ShieldCheck } from "lucide-react";

export function GovTopBar() {
  const [fontScale, setFontScale] = useState<"sm" | "md" | "lg">("md");

  function applyScale(next: "sm" | "md" | "lg") {
    setFontScale(next);
    if (typeof document !== "undefined") {
      document.documentElement.style.fontSize =
        next === "sm" ? "14px" : next === "lg" ? "18px" : "16px";
    }
  }

  return (
    <div className="bg-[#0056b8] text-white px-4 sm:px-6 py-1.5 text-xs sm:text-sm">
      <div className="max-w-7xl mx-auto flex items-center justify-between">
        <div className="flex items-center gap-2">
          {/* Indian Tricolor Flag Icon */}
          <svg
            width="18"
            height="12"
            viewBox="0 0 18 12"
            aria-hidden="true"
            className="rounded-[1px] shrink-0 shadow-xs"
          >
            <rect width="18" height="4" y="0" fill="#FF9933" />
            <rect width="18" height="4" y="4" fill="#FFFFFF" />
            <rect width="18" height="4" y="8" fill="#138808" />
            <circle cx="9" cy="6" r="1.4" fill="#000080" />
          </svg>
          <span className="font-normal tracking-normal">
            Government of India
          </span>
        </div>

        <div
          className="flex items-center gap-1.5"
          aria-label="Text size controls"
        >
          <button
            type="button"
            onClick={() => applyScale("sm")}
            title="Decrease text size"
            className={`w-6 h-6 rounded flex items-center justify-center text-[11px] font-semibold border transition-colors ${
              fontScale === "sm"
                ? "bg-white text-[#0056b8] border-white"
                : "border-white/40 text-white hover:bg-white/15"
            }`}
          >
            A-
          </button>
          <button
            type="button"
            onClick={() => applyScale("md")}
            title="Default text size"
            className={`w-6 h-6 rounded flex items-center justify-center text-xs font-semibold border transition-colors ${
              fontScale === "md"
                ? "bg-white text-[#0056b8] border-white"
                : "border-white/40 text-white hover:bg-white/15"
            }`}
          >
            A
          </button>
          <button
            type="button"
            onClick={() => applyScale("lg")}
            title="Increase text size"
            className={`w-6 h-6 rounded flex items-center justify-center text-xs font-semibold border transition-colors ${
              fontScale === "lg"
                ? "bg-white text-[#0056b8] border-white"
                : "border-white/40 text-white hover:bg-white/15"
            }`}
          >
            A+
          </button>
        </div>
      </div>
    </div>
  );
}

export function NhaiBrandLogo() {
  return (
    <div className="flex items-center gap-2.5 select-none">
      {/* Highway Ribbon + Emblem Mark */}
      <svg
        width="44"
        height="38"
        viewBox="0 0 44 38"
        aria-hidden="true"
        className="shrink-0"
      >
        <path
          d="M4 33 C12 20, 18 12, 24 5 L30 5 C25 14, 19 22, 14 33 Z"
          fill="#0153ab"
        />
        <path
          d="M16 33 C21 22, 26 14, 31 5 L34 5 C30 14, 26 22, 22 33 Z"
          fill="#ffd100"
        />
        <path
          d="M24 33 C28 22, 32 14, 36 5 L41 5 C37 14, 34 22, 31 33 Z"
          fill="#007a52"
        />
      </svg>
      <div className="leading-none">
        <div className="text-[9px] sm:text-[10px] font-semibold tracking-[0.06em] text-[#4B4B4B] uppercase">
          National Highways Authority of India
        </div>
        <div className="text-lg sm:text-xl font-extrabold tracking-tight text-[#0153ab] mt-0.5">
          INFRAAUDIT-AI
        </div>
      </div>
    </div>
  );
}

export function HighwaySignboard({
  label,
  variant = "blue",
  direction = "right",
}: {
  label: string;
  variant?: "blue" | "green";
  direction?: "left" | "right";
}) {
  const bg = variant === "green" ? "bg-[#007a52]" : "bg-[#0153ab]";
  return (
    <div className="inline-flex flex-col items-center select-none">
      <div
        className={`${bg} text-white px-4 py-2 rounded-lg shadow-md border-2 border-white ring-2 ${
          variant === "green" ? "ring-[#007a52]" : "ring-[#0153ab]"
        } flex items-center gap-2.5`}
      >
        {direction === "right" && (
          <ArrowDownRight className="w-5 h-5 shrink-0 text-white" />
        )}
        <span className="text-sm sm:text-base font-bold tracking-tight whitespace-nowrap">
          {label}
        </span>
        {direction === "left" && (
          <ArrowDownLeft className="w-5 h-5 shrink-0 text-white" />
        )}
      </div>
      <div className="w-full flex justify-between px-5">
        <span className="w-1.5 h-3.5 bg-gradient-to-b from-slate-400 to-slate-500 border-x border-slate-600/30" />
        <span className="w-1.5 h-3.5 bg-gradient-to-b from-slate-400 to-slate-500 border-x border-slate-600/30" />
      </div>
    </div>
  );
}

export function GovFooter({
  onJumpSection,
}: {
  onJumpSection?: (target: string) => void;
}) {
  return (
    <footer className="mt-auto">
      {/* Pre-Footer Green Highway Gantry Banner */}
      <div className="bg-[#EBEFF6] pt-10 px-4 sm:px-6">
        <div className="max-w-5xl mx-auto flex flex-col items-center">
          <div className="w-full bg-[#007a52] text-white rounded-xl px-4 sm:px-8 py-4 border-2 border-white ring-2 ring-[#007a52] shadow-md flex items-center justify-between gap-4">
            <div className="hidden sm:flex items-center gap-1.5 bg-white text-[#007a52] text-[11px] font-bold px-2.5 py-1.5 rounded">
              NHAI
            </div>
            <p className="text-center text-sm sm:text-xl font-bold tracking-tight flex-1">
              InfraAudit-AI — Evidence-Backed Highway DPR Validation Assistant
            </p>
            <div className="hidden sm:flex items-center gap-1.5 bg-white text-[#0153ab] text-[11px] font-bold px-2.5 py-1.5 rounded">
              DPR 8.0
            </div>
          </div>
          <div className="w-full max-w-4xl flex justify-between px-12">
            <span className="w-2 h-5 bg-gradient-to-b from-slate-400 to-slate-500" />
            <span className="w-2 h-5 bg-gradient-to-b from-slate-400 to-slate-500" />
          </div>
        </div>
      </div>

      {/* Main White Footer */}
      <div className="bg-white border-t border-gray-100 px-4 sm:px-6 py-8">
        <div className="max-w-7xl mx-auto grid grid-cols-1 lg:grid-cols-12 gap-8 items-stretch">
          {/* Left Blue Highlight Card (Rajmargyatra promo card style) */}
          <div className="lg:col-span-4 bg-gradient-to-br from-[#0668D2] to-[#0153AB] text-white rounded-2xl p-6 flex flex-col justify-between shadow-sm">
            <div className="space-y-3">
              <div className="inline-flex items-center gap-1.5 bg-white/15 px-2.5 py-1 rounded text-[11px] font-semibold uppercase tracking-wider">
                <ShieldCheck className="w-3.5 h-3.5" />
                Zero-Cost Local Appraisal
              </div>
              <h3 className="text-lg font-bold leading-snug">
                Built for offline, repeatable NHAI DPR scrutiny.
              </h3>
              <p className="text-xs text-blue-100 leading-relaxed">
                Runs 100% locally with FastAPI, SQLite, PyMuPDF, pdfplumber,
                openpyxl, ReportLab, and optional Ollama inference.
              </p>
            </div>
            <div className="mt-5 pt-3 border-t border-white/20 flex items-center justify-between text-[11px] text-blue-100">
              <span>ADDITIONAL COST: INR 0</span>
              <span>RULES v1.0.0</span>
            </div>
          </div>

          {/* Right Links & Governance Info */}
          <div className="lg:col-span-8 flex flex-col justify-between gap-6">
            <div className="flex flex-wrap items-start justify-between gap-8">
              <div className="flex flex-wrap gap-12">
                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-[0.06em] text-[#0153ab] mb-3">
                    Quick Links
                  </h4>
                  <ul className="space-y-2 text-sm text-[#4B4B4B]">
                    <li>
                      <button
                        type="button"
                        onClick={() => onJumpSection?.("services")}
                        className="hover:text-[#0153ab] transition-colors"
                      >
                        DPR Audit Services
                      </button>
                    </li>
                    <li>
                      <button
                        type="button"
                        onClick={() => onJumpSection?.("workflow")}
                        className="hover:text-[#0153ab] transition-colors"
                      >
                        Validation Workflow
                      </button>
                    </li>
                    <li>
                      <button
                        type="button"
                        onClick={() => onJumpSection?.("faqs")}
                        className="hover:text-[#0153ab] transition-colors"
                      >
                        Officer FAQs
                      </button>
                    </li>
                  </ul>
                </div>
                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-[0.06em] text-[#0153ab] mb-3">
                    Validation Modules
                  </h4>
                  <ul className="space-y-2 text-sm text-[#4B4B4B]">
                    <li>Cross-Document Consistency (CORE)</li>
                    <li>BOQ Arithmetic &amp; Totals (NEXT)</li>
                    <li>Highlighted PDF Evidence Viewer</li>
                    <li>ReportLab Audit PDF Export</li>
                  </ul>
                </div>
              </div>

              <div className="hidden sm:block">
                <NhaiBrandLogo />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 pt-4 border-t border-slate-100 text-xs text-[#4B4B4B]">
              <div>
                <div className="font-semibold text-[#333333]">
                  National Highways Authority of India
                </div>
                <div>NHAI Innovation Hackathon 8.0 — Problem Statement</div>
                <div>G-5&amp;6 Sector 10, Dwarka, New Delhi 110075</div>
              </div>
              <div>
                <div className="font-semibold text-[#333333]">
                  Engineering Review Governance
                </div>
                <div>
                  Machine-generated observations remain advisory; final DPR
                  appraisal rests with NHAI officers.
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#888888]">
              <span>Local PoC • Privacy-Safe (Synthetic Fixtures Only)</span>
              <span>V1.0 © 2026 — InfraAudit-AI</span>
            </div>
          </div>
        </div>
      </div>
    </footer>
  );
}
