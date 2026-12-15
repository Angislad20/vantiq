"""FastAPI entry point for VANTIQ."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware

from financial_generation.configuration import list_supported_providers
from vantiq_api.schemas import (
    CitationResponse,
    CompanyResponse,
    DueDiligenceFindingResponse,
    DueDiligenceReportResponse,
    EvidenceResponse,
    HealthResponse,
    MetricResponse,
    QualitySummaryResponse,
    QuestionRequest,
    QuestionResponse,
)
from vantiq_app.service import (
    FinancialAssistantService,
    UnknownEntityError,
    UnknownFiscalYearError,
    build_application_service,
)

logger = logging.getLogger("vantiq_api")
ServiceFactory = Callable[[], FinancialAssistantService]


def create_app(
    *,
    service: FinancialAssistantService | None = None,
    service_factory: ServiceFactory = build_application_service,
) -> FastAPI:
    """Create the API with injectable services for deterministic tests."""

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if application.state.service is None:
            try:
                application.state.service = service_factory()
                application.state.startup_error = False
            except Exception as exc:
                application.state.startup_error = True
                logger.error(
                    "vantiq_service_initialization_failed",
                    extra={"error_category": type(exc).__name__},
                )
        yield

    application = FastAPI(
        title="VANTIQ Financial Intelligence API",
        version="1.0.0",
        description="Source-grounded financial question answering and deterministic analysis.",
        lifespan=lifespan,
    )
    application.state.service = service
    application.state.startup_error = False
    origins = [
        origin.strip()
        for origin in os.environ.get(
            "VANTIQ_ALLOWED_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    ]
    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @application.get("/api/v1/health", response_model=HealthResponse)
    def health(request: Request) -> HealthResponse:
        current_service = request.app.state.service
        supported = list(list_supported_providers())
        if current_service is None:
            return HealthResponse(status="not_ready", supported_providers=supported)
        return HealthResponse(
            status="ready",
            generation_provider=current_service.provider_config.provider_id,
            generation_model=getattr(current_service.provider_config, "model_id", None),
            supported_providers=supported,
        )

    @application.get("/api/v1/companies", response_model=list[CompanyResponse])
    def companies(request: Request) -> list[CompanyResponse]:
        current_service = _service(request)
        return [
            CompanyResponse(
                entity_id=item.entity_id,
                name=item.name,
                fiscal_years=list(item.fiscal_years),
            )
            for item in current_service.companies()
        ]

    @application.get("/api/v1/companies/{entity_id}/metrics", response_model=list[MetricResponse])
    def metrics(
        entity_id: str,
        request: Request,
        fiscal_year: int | None = Query(default=None, ge=1900, le=2200),
        all_years: bool = Query(default=False),
    ) -> list[MetricResponse]:
        current_service = _service(request)
        try:
            records = (
                current_service.metrics(entity_id, fiscal_year, all_years=True)
                if all_years
                else current_service.metrics(entity_id, fiscal_year)
            )
        except UnknownEntityError:
            raise HTTPException(status_code=404, detail="Entité absente du corpus.") from None
        except UnknownFiscalYearError:
            raise HTTPException(status_code=404, detail="Exercice absent pour cette entité.") from None
        return [
            MetricResponse(
                entity_id=item.entity_id,
                fiscal_year=item.fiscal_year,
                category=getattr(item, "category", ""),
                metric_code=item.metric_code,
                label=item.label,
                value=item.value,
                unit=item.unit,
                formula=getattr(item, "formula", ""),
                quality_status=item.quality_status,
                quality_notes=item.quality_notes,
                source_observation_ids=list(item.source_observation_ids),
                source_documents=list(item.source_documents),
            )
            for item in records
        ]

    @application.get(
        "/api/v1/companies/{entity_id}/due-diligence",
        response_model=DueDiligenceReportResponse,
    )
    def due_diligence(entity_id: str, request: Request) -> DueDiligenceReportResponse:
        current_service = _service(request)
        try:
            report = current_service.due_diligence(entity_id)
        except UnknownEntityError:
            raise HTTPException(status_code=404, detail="Entité absente du corpus.") from None

        def _serialize_findings(items) -> list[DueDiligenceFindingResponse]:
            return [
                DueDiligenceFindingResponse(
                    finding_type=item.finding_type,
                    fiscal_years=list(item.fiscal_years),
                    metric_codes=list(item.metric_codes),
                    observation_ids=list(item.observation_ids),
                    title=item.title,
                    explanation=item.explanation,
                )
                for item in items
            ]

        return DueDiligenceReportResponse(
            entity_id=report.entity_id,
            entity_name=report.entity_name,
            fiscal_years=list(report.fiscal_years),
            investment_readiness_status=report.investment_readiness_status,
            readiness_summary=report.readiness_summary,
            quality_summary=QualitySummaryResponse(
                reliable=report.quality_summary.reliable,
                conditional=report.quality_summary.conditional,
                unavailable=report.quality_summary.unavailable,
                excluded=report.quality_summary.excluded,
                total=report.quality_summary.total,
            ),
            improvements=_serialize_findings(report.improvements),
            deteriorations=_serialize_findings(report.deteriorations),
            trend_breaks=_serialize_findings(report.trend_breaks),
            accounting_cash_divergences=_serialize_findings(report.accounting_cash_divergences),
            unusual_movements=_serialize_findings(report.unusual_movements),
            further_investigations=_serialize_findings(report.further_investigations),
        )

    @application.post("/api/v1/questions", response_model=QuestionResponse)
    def ask(question: QuestionRequest, request: Request) -> QuestionResponse:
        current_service = _service(request)
        result = current_service.ask(question.question, response_language=question.response_language)
        final = result.final_answer
        citations = [
            CitationResponse(
                citation_id=item.citation_id,
                marker=item.marker,
                evidence_id=item.evidence_id,
                evidence_kind=item.evidence_kind,
                document_name=item.document_name,
                document_id=item.document_id,
                page_number=item.page_number,
                fiscal_year=item.fiscal_year,
                section=item.section,
                language=item.language,
                extraction_method=item.extraction_method,
                display_text=item.display_text,
                limited_metadata=item.limited_metadata,
            )
            for item in final.citations
        ]
        evidence = [
            EvidenceResponse(
                citation_id=item.citation.citation_id,
                excerpt=item.excerpt,
                epistemic_status=item.epistemic_status,
                verification_status=item.verification_status,
                reliability_level=item.reliability_level,
            )
            for item in result.evidence
        ]
        return QuestionResponse(
            request_id=final.request_id,
            original_question=result.original_question,
            question_language=result.question_language,
            response_language=result.response_language,
            status=final.status,
            answerability_status=final.answerability_status,
            answer=final.text,
            validation_status=final.validation_status,
            semantic_review_required=final.semantic_review_required,
            citations=citations,
            evidence=evidence,
            warnings=list(final.warnings),
            error_codes=list(final.error_codes),
        )

    return application


def _service(request: Request) -> FinancialAssistantService:
    service = request.app.state.service
    if service is None:
        raise HTTPException(
            status_code=503,
            detail="Le service local n'est pas prêt. Vérifiez le corpus et la configuration du provider.",
        )
    return service


app = create_app()
