"""Public request and response schemas for the HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class QuestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=2, max_length=2_000)
    response_language: Literal["fr", "en"] | None = None

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("question ne peut pas être vide.")
        return normalized


class CompanyResponse(BaseModel):
    entity_id: str
    name: str
    fiscal_years: list[int]


class MetricResponse(BaseModel):
    entity_id: str
    fiscal_year: int
    category: str = ""
    metric_code: str
    label: str
    value: str
    unit: str
    formula: str = ""
    quality_status: str
    quality_notes: str
    source_observation_ids: list[str]
    source_documents: list[str]


class QualitySummaryResponse(BaseModel):
    reliable: int
    conditional: int
    unavailable: int
    excluded: int
    total: int


class DueDiligenceFindingResponse(BaseModel):
    finding_type: str
    fiscal_years: list[int]
    metric_codes: list[str]
    observation_ids: list[str]
    title: str
    explanation: str


class DueDiligenceReportResponse(BaseModel):
    entity_id: str
    entity_name: str
    fiscal_years: list[int]
    investment_readiness_status: str
    readiness_summary: str
    quality_summary: QualitySummaryResponse
    improvements: list[DueDiligenceFindingResponse]
    deteriorations: list[DueDiligenceFindingResponse]
    trend_breaks: list[DueDiligenceFindingResponse]
    accounting_cash_divergences: list[DueDiligenceFindingResponse]
    unusual_movements: list[DueDiligenceFindingResponse]
    further_investigations: list[DueDiligenceFindingResponse]


class CitationResponse(BaseModel):
    citation_id: str
    marker: str
    evidence_id: str
    evidence_kind: str
    document_name: str
    document_id: str
    page_number: int | None
    fiscal_year: int | None
    section: str
    language: str
    extraction_method: str
    display_text: str
    limited_metadata: bool


class EvidenceResponse(BaseModel):
    citation_id: str
    excerpt: str
    epistemic_status: str
    verification_status: str
    reliability_level: str


class QuestionResponse(BaseModel):
    request_id: str
    original_question: str
    question_language: str
    response_language: str
    status: Literal["rendered", "abstained", "blocked"]
    answerability_status: str
    answer: str
    validation_status: str
    semantic_review_required: bool
    citations: list[CitationResponse]
    evidence: list[EvidenceResponse]
    warnings: list[str]
    error_codes: list[str]


class HealthResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    service: str = "vantiq"
    generation_provider: str | None = None
    generation_model: str | None = None
    supported_providers: list[str] = Field(default_factory=list)

