"""Controlled provider orchestration with deterministic no-answer abstention."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal

from financial_generation.audit import GenerationAuditRecord, log_audit_record, make_audit_record
from financial_generation.contracts import (
    ANSWERABILITY_NONE,
    CONTRACT_VERSION,
    FinancialContext,
    GenerationDraft,
    ProviderConfig,
    ProviderRequest,
)
from financial_generation.provider import ProviderCallError
from financial_generation.registry import ProviderRegistry
from financial_generation.validation import GenerationValidationError, validate_generation_draft

OutcomeStatus = Literal["generated", "abstained", "provider_error", "invalid_response"]


@dataclass(frozen=True)
class GenerationOutcome:
    """Validated draft or controlled abstention, retaining upstream answerability."""

    status: OutcomeStatus
    answerability_status: str
    response_language: str
    draft: GenerationDraft | None
    abstention_message: str
    abstention_evidence_ids: tuple[str, ...]
    error_code: str
    audit_record: GenerationAuditRecord
    input_tokens: int | None = None
    output_tokens: int | None = None
    load_duration_ms: float | None = None
    provider_attempt_count: int = 0
    provider_response_count: int = 0
    rejected_response_count: int = 0
    provider_elapsed_ms: float | None = None
    generation_duration_ms: float | None = None
    error_field: str = ""


class GenerationOrchestrator:
    """Dispatch answerable contexts to a registered provider and validate its draft."""

    def __init__(self, registry: ProviderRegistry, *, logger: logging.Logger | None = None) -> None:
        self.registry = registry
        self.logger = logger or logging.getLogger("financial_generation")

    def generate(
        self,
        context: FinancialContext,
        *,
        provider_config: ProviderConfig | None = None,
        system_instructions: str = "",
    ) -> GenerationOutcome:
        if context.answerability_status == ANSWERABILITY_NONE:
            message = self._abstention_message(context)
            record = make_audit_record(
                context,
                provider_id="none",
                model_id="none",
                status="abstained",
                duration_ms=0.0,
            )
            log_audit_record(self.logger, record)
            return GenerationOutcome(
                status="abstained",
                answerability_status=context.answerability_status,
                response_language=context.response_language,
                draft=None,
                abstention_message=message,
                abstention_evidence_ids=context.missing_information_ids,
                error_code="",
                audit_record=record,
            )

        if provider_config is None:
            raise ValueError("provider_config est requis pour une demande answerable.")
        provider = self.registry.get(provider_config.provider_id)
        if provider.provider_id != provider_config.provider_id:
            raise ValueError("provider_id de la configuration et du provider diffèrent.")

        request = ProviderRequest(
            request_id=context.request_id,
            system_instructions=system_instructions,
            context=context,
            config=provider_config,
        )
        try:
            response = provider.generate(request)
        except ProviderCallError as exc:
            record = make_audit_record(
                context,
                provider_id=provider.provider_id,
                model_id=provider_config.model_id,
                status="provider_error",
                duration_ms=exc.duration_ms or 0.0,
            )
            log_audit_record(self.logger, record)
            self.logger.info(
                "financial_generation_diagnostic",
                extra={
                    "generation_diagnostic": {
                        "request_id": context.request_id,
                        "provider_id": provider.provider_id,
                        "error_code": exc.error_code,
                        "field_name": exc.field_name,
                        "attempt_count": exc.attempt_count,
                        "response_count": exc.response_count,
                        "rejected_response_count": exc.rejected_response_count,
                    }
                },
            )
            return GenerationOutcome(
                status="provider_error",
                answerability_status=context.answerability_status,
                response_language=context.response_language,
                draft=None,
                abstention_message="",
                abstention_evidence_ids=(),
                error_code=exc.error_code,
                audit_record=record,
                provider_attempt_count=exc.attempt_count,
                provider_response_count=exc.response_count,
                rejected_response_count=exc.rejected_response_count,
                provider_elapsed_ms=exc.duration_ms,
                error_field=exc.field_name,
            )

        error_field = ""
        if response.request_id != context.request_id or response.provider_id != provider.provider_id:
            validation_error = "provider_response_identity_mismatch"
            error_field = "provider_response"
        elif response.model_id != provider_config.model_id:
            validation_error = "provider_response_model_mismatch"
            error_field = "model_id"
        else:
            try:
                validate_generation_draft(context, response.draft)
            except GenerationValidationError as exc:
                validation_error, error_field = _safe_validation_diagnostic(str(exc))
            else:
                record = make_audit_record(
                    context,
                    provider_id=provider.provider_id,
                    model_id=response.model_id,
                    status="generated",
                    duration_ms=response.provider_elapsed_ms
                    if response.provider_elapsed_ms is not None
                    else response.duration_ms,
                )
                log_audit_record(self.logger, record)
                return GenerationOutcome(
                    status="generated",
                    answerability_status=context.answerability_status,
                    response_language=context.response_language,
                    draft=response.draft,
                    abstention_message="",
                    abstention_evidence_ids=(),
                    error_code="",
                    audit_record=record,
                    input_tokens=response.input_tokens,
                    output_tokens=response.output_tokens,
                    load_duration_ms=response.load_duration_ms,
                    provider_attempt_count=response.attempt_count,
                    provider_response_count=response.response_count,
                    rejected_response_count=response.rejected_response_count,
                    provider_elapsed_ms=response.provider_elapsed_ms,
                    generation_duration_ms=response.duration_ms if response.duration_ms > 0 else None,
                )

        record = make_audit_record(
            context,
            provider_id=provider.provider_id,
            model_id=provider_config.model_id,
            status="invalid_response",
            duration_ms=response.provider_elapsed_ms
            if response.provider_elapsed_ms is not None
            else response.duration_ms,
        )
        log_audit_record(self.logger, record)
        self.logger.info(
            "financial_generation_diagnostic",
            extra={
                "generation_diagnostic": {
                    "request_id": context.request_id,
                    "provider_id": provider.provider_id,
                    "error_code": validation_error,
                    "field_name": error_field,
                    "attempt_count": response.attempt_count,
                    "response_count": response.response_count,
                    "rejected_response_count": response.rejected_response_count + 1,
                }
            },
        )
        return GenerationOutcome(
            status="invalid_response",
            answerability_status=context.answerability_status,
            response_language=context.response_language,
            draft=None,
            abstention_message="",
            abstention_evidence_ids=(),
            error_code=validation_error,
            audit_record=record,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            load_duration_ms=response.load_duration_ms,
            provider_attempt_count=response.attempt_count,
            provider_response_count=response.response_count,
            rejected_response_count=response.rejected_response_count + 1,
            provider_elapsed_ms=response.provider_elapsed_ms,
            generation_duration_ms=response.duration_ms if response.duration_ms > 0 else None,
            error_field=error_field,
        )

    @staticmethod
    def _abstention_message(context: FinancialContext) -> str:
        if context.response_language == "fr":
            return "Les documents disponibles ne permettent pas de répondre de manière suffisamment étayée."
        return "The available documents do not provide enough evidence to answer reliably."


_SAFE_VALIDATION_DIAGNOSTICS: tuple[tuple[str, str, str], ...] = (
    ("Unknown evidence IDs:", "reference_id_invalid", "evidence_ids"),
    ("Unknown value references:", "reference_id_invalid", "value_reference_ids"),
    ("Unknown or unauthorized metric reference", "reference_id_invalid", "metric_reference_id"),
    ("Unknown uncertainties references:", "reference_id_invalid", "uncertainties"),
    ("Unknown contradictions references:", "reference_id_invalid", "contradictions"),
    ("Unknown limitations references:", "reference_id_invalid", "limitations"),
    ("calculated_metric claims require", "claim_metric_reference_missing", "metric_reference_id"),
    ("A provider draft must contain", "draft_required_field_missing", "answer"),
    ("Draft response language differs", "draft_field_type_invalid", "response_language"),
)


def _safe_validation_diagnostic(message: str) -> tuple[str, str]:
    """Map validation failures to safe categories without returning user content or IDs."""
    for prefix, code, field_name in _SAFE_VALIDATION_DIAGNOSTICS:
        if message.startswith(prefix):
            return code, field_name
    if "financial value reference" in message.lower() or "value token" in message.lower():
        return "reference_id_invalid", "value_reference_ids"
    return "draft_validation_failed", ""

def default_provider_config(provider_id: str = "fake") -> ProviderConfig:
    """Convenience config for deterministic tests; no real provider is selected."""
    return ProviderConfig(provider_id=provider_id, model_id="fake-deterministic-v1", contract_version=CONTRACT_VERSION)
