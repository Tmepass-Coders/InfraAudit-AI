from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

DocumentType = Literal["dpr_report", "technical_schedule", "gad_drawing", "boq", "other"]
Severity = Literal["Critical", "Major", "Minor", "Advisory"]
ReviewStatus = Literal["pending_review", "accepted", "rejected", "needs_investigation"]


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    highway_code: str = Field(default="NH", max_length=60)
    description: str = Field(default="", max_length=1000)


class ProjectOut(BaseModel):
    id: int
    name: str
    highway_code: str
    description: str
    created_at: str
    document_count: int = 0
    finding_counts: dict[str, int] = Field(default_factory=dict)


class DocumentOut(BaseModel):
    id: int
    project_id: int
    filename: str
    doc_type: DocumentType
    revision: Optional[str] = None
    page_count: int = 0
    status: str
    parse_method: Optional[str] = None
    uploaded_at: str


class ChunkCompleteRequest(BaseModel):
    upload_id: str = Field(..., min_length=4, max_length=80)
    filename: str = Field(..., min_length=1, max_length=255)
    doc_type: DocumentType
    revision: Optional[str] = None
    total_chunks: int = Field(..., ge=1, le=64)


class BoundingBox(BaseModel):
    x0: float
    y0: float
    x1: float
    y1: float


class EvidenceRef(BaseModel):
    document_id: int
    document_name: str
    doc_type: DocumentType
    page_number: int
    section_or_table: Optional[str] = None
    cell_ref: Optional[str] = None
    revision: Optional[str] = None
    raw_value: Optional[str] = None
    normalized_value: Optional[str] = None
    snippet: str
    bbox: Optional[BoundingBox] = None


class ExtractedFactOut(BaseModel):
    id: int
    project_id: int
    document_id: int
    document_name: str
    doc_type: DocumentType
    page_number: int
    structure_id: Optional[str] = None
    structure_type: Optional[str] = None
    chainage_raw: Optional[str] = None
    chainage_m: Optional[float] = None
    span_raw: Optional[str] = None
    span_m: Optional[float] = None
    width_raw: Optional[str] = None
    width_m: Optional[float] = None
    width_label: Optional[str] = None
    cell_ref: Optional[str] = None
    structure_count: Optional[int] = None
    revision: Optional[str] = None
    confidence: float = 1.0
    uncertain: bool = False
    extraction_method: str = "deterministic"
    source_snippet: str
    bbox: Optional[dict[str, float]] = None
    officer_corrected: bool = False


class FactPatch(BaseModel):
    structure_id: Optional[str] = None
    structure_type: Optional[str] = None
    chainage_raw: Optional[str] = None
    span_raw: Optional[str] = None
    width_raw: Optional[str] = None
    revision: Optional[str] = None
    uncertain: Optional[bool] = None


class ReviewHistoryEntry(BaseModel):
    id: int
    project_id: int
    finding_id: Optional[int] = None
    finding_key: str
    rule_id: str
    severity: str
    title: str
    summary: str
    review_status: ReviewStatus
    officer_note: str = ""
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[str] = None
    event_type: str
    superseded_reason: Optional[str] = None
    recorded_at: str


class FindingOut(BaseModel):
    id: int
    project_id: int
    rule_id: str
    category: str
    severity: Severity
    title: str
    summary: str
    structure_key: Optional[str] = None
    chainage_display: Optional[str] = None
    suggested_action: str
    clause_ref: Optional[str] = None
    evidence: list[dict[str, Any]]
    review_status: ReviewStatus = "pending_review"
    officer_note: str = ""
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[str] = None
    created_at: str
    review_history: list[ReviewHistoryEntry] = Field(default_factory=list)


class OfficerOut(BaseModel):
    id: int
    officer_id: str
    full_name: str
    designation: str
    region: str
    created_at: str


class OfficerLoginRequest(BaseModel):
    officer_id: str = Field(..., min_length=2, max_length=60)
    password: str = Field(..., min_length=4, max_length=120)


class OfficerRegisterRequest(BaseModel):
    officer_id: str = Field(..., min_length=3, max_length=60)
    full_name: str = Field(..., min_length=2, max_length=120)
    designation: str = Field(default="Reviewing Officer", max_length=120)
    region: str = Field(default="NHAI Regional Office", max_length=120)
    password: str = Field(..., min_length=6, max_length=120)


class AuthResponse(BaseModel):
    token: str
    officer: OfficerOut


class FindingReviewPatch(BaseModel):
    review_status: ReviewStatus
    officer_note: str = ""


class BOQItemOut(BaseModel):
    id: int
    project_id: int
    document_id: int
    document_name: str
    sheet_name: str
    row_number: int
    item_code: Optional[str] = None
    description: str
    unit: Optional[str] = None
    quantity: Optional[float] = None
    rate: Optional[float] = None
    stated_amount: Optional[float] = None
    computed_amount: Optional[float] = None
    is_total_row: bool = False
    cell_ref: str
    arithmetic_mismatch: bool = False
    source_snippet: str
