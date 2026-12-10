"""Minimal metadata-only generation audit records and logger helper."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from financial_generation.contracts import CONTRACT_VERSION, FinancialContext


@dataclass(frozen=True)
class GenerationAuditRecord:
    request_id: str
    provider_id: str
    model_id: str
    status: str
    duration_ms: float
    contract_version: str
    response_language: str
    question_category: str
    answerability_status: str

    def to_dict(self) -> dict[str, str | float]:
        return {
            "request_id": self.request_id,
            "provider_id": self.provider_id,
            "model_id": self.model_id,
            "status": self.status,
            "duration_ms": self.duration_ms,
            "contract_version": self.contract_version,
            "response_language": self.response_language,
            "question_category": self.question_category,
            "answerability_status": self.answerability_status,
        }


def make_audit_record(
    context: FinancialContext,
    *,
    provider_id: str,
    model_id: str,
    status: str,
    duration_ms: float,
) -> GenerationAuditRecord:
    return GenerationAuditRecord(
        request_id=context.request_id,
        provider_id=provider_id,
        model_id=model_id,
        status=status,
        duration_ms=duration_ms,
        contract_version=CONTRACT_VERSION,
        response_language=context.response_language,
        question_category=context.question_category,
        answerability_status=context.answerability_status,
    )


def log_audit_record(logger: logging.Logger, record: GenerationAuditRecord) -> None:
    """Log only fixed technical fields; never serialize a context or draft."""
    logger.info("financial_generation_event", extra={"generation_event": record.to_dict()})
