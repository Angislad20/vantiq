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
    failure_stage: str = ""
    rejection_category: str = ""
    done_reason: str | None = None
    request_bytes: int | None = None
    system_prompt_bytes: int | None = None
    context_payload_bytes: int | None = None
    schema_bytes: int | None = None
    estimated_input_tokens: int | None = None
    input_token_budget: int | None = None
    output_token_reserve: int | None = None
    budget_estimate_method: str = ""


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
                failure_stage="answerability",
                rejection_category="deterministic_abstention",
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
                        "failure_stage": exc.failure_stage,
                        "rejection_category": exc.rejection_category,
                        "attempt_count": exc.attempt_count,
                        "response_count": exc.response_count,
                        "rejected_response_count": exc.rejected_response_count,
                        "input_tokens": exc.input_tokens,
                        "output_tokens": exc.output_tokens,
                        "done_reason": exc.done_reason,
                        "request_bytes": exc.request_bytes,
                        "system_prompt_bytes": exc.system_prompt_bytes,
                        "context_payload_bytes": exc.context_payload_bytes,
                        "schema_bytes": exc.schema_bytes,
                        "estimated_input_tokens": exc.estimated_input_tokens,
                        "input_token_budget": exc.input_token_budget,
                        "output_token_reserve": exc.output_token_reserve,
                        "budget_estimate_method": exc.budget_estimate_method,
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
                failure_stage=exc.failure_stage,
                rejection_category=exc.rejection_category,
                input_tokens=exc.input_tokens,
                output_tokens=exc.output_tokens,
                done_reason=exc.done_reason,
                request_bytes=exc.request_bytes,
                system_prompt_bytes=exc.system_prompt_bytes,
                context_payload_bytes=exc.context_payload_bytes,
                schema_bytes=exc.schema_bytes,
                estimated_input_tokens=exc.estimated_input_tokens,
                input_token_budget=exc.input_token_budget,
                output_token_reserve=exc.output_token_reserve,
                budget_estimate_method=exc.budget_estimate_method,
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
                validation_error, error_field, rejection_category = _safe_validation_diagnostic(
                    str(exc), context, response.draft
                )
                failure_stage = "generation_validation"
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
                    failure_stage="generation_validation",
                    rejection_category="accepted",
                    done_reason=response.done_reason,
                    request_bytes=response.request_bytes,
                    system_prompt_bytes=response.system_prompt_bytes,
                    context_payload_bytes=response.context_payload_bytes,
                    schema_bytes=response.schema_bytes,
                    estimated_input_tokens=response.estimated_input_tokens,
                    input_token_budget=response.input_token_budget,
                    output_token_reserve=response.output_token_reserve,
                    budget_estimate_method=response.budget_estimate_method,
                )

        if response.request_id != context.request_id or response.provider_id != provider.provider_id:
            rejection_category = "response_identity_mismatch"
            failure_stage = "response_contract"
        elif response.model_id != provider_config.model_id:
            rejection_category = "response_model_mismatch"
            failure_stage = "response_contract"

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
                    "failure_stage": failure_stage,
                    "rejection_category": rejection_category,
                    "attempt_count": response.attempt_count,
                    "response_count": response.response_count,
                    "rejected_response_count": response.rejected_response_count + 1,
                    "input_tokens": response.input_tokens,
                    "output_tokens": response.output_tokens,
                    "done_reason": response.done_reason,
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
            failure_stage=failure_stage,
            rejection_category=rejection_category,
            done_reason=response.done_reason,
            request_bytes=response.request_bytes,
            system_prompt_bytes=response.system_prompt_bytes,
            context_payload_bytes=response.context_payload_bytes,
            schema_bytes=response.schema_bytes,
            estimated_input_tokens=response.estimated_input_tokens,
            input_token_budget=response.input_token_budget,
            output_token_reserve=response.output_token_reserve,
            budget_estimate_method=response.budget_estimate_method,
        )

    @staticmethod
    def _abstention_message(context: FinancialContext) -> str:
        if context.response_language == "fr":
            return "Les documents disponibles ne permettent pas de répondre de manière suffisamment étayée."
        return "The available documents do not provide enough evidence to answer reliably."


_REFERENCE_FIELDS = {
    "evidence_ids": "reference_unknown",
    "value_reference_ids": "reference_unknown",
    "metric_reference_id": "reference_unknown",
    "uncertainties": "reference_unknown",
    "contradictions": "reference_unknown",
    "limitations": "reference_unknown",
}
_REFERENCE_FIELD_PREFIXES = {
    "Unknown evidence IDs:": "evidence_ids",
    "Unknown value references:": "value_reference_ids",
    "Unknown or unauthorized metric reference": "metric_reference_id",
    "Unknown uncertainties references:": "uncertainties",
    "Unknown contradictions references:": "contradictions",
    "Unknown limitations references:": "limitations",
}
def _safe_validation_diagnostic(
    message: str,
    context: FinancialContext,
    draft: GenerationDraft,
) -> tuple[str, str, str]:
    """Return a safe code, field, and category; never return an identifier or source text."""
    for prefix, field_name in _REFERENCE_FIELD_PREFIXES.items():
        if message.startswith(prefix):
            candidate_ids = _invalid_draft_reference_ids(field_name, context, draft)
            category = (
                "reference_wrong_field"
                if _contains_wrong_family_reference(field_name, candidate_ids, context)
                else _REFERENCE_FIELDS[field_name]
            )
            return "reference_id_invalid", field_name, category

    lower_message = message.lower()
    if "metric reference must also be present" in lower_message:
        return "reference_id_invalid", "metric_reference_id", "reference_wrong_field"
    if "malformed financial value token" in lower_message:
        return "reference_id_invalid", "value_reference_ids", "malformed_id"
    if "financial value reference" in lower_message:
        return "reference_id_invalid", "value_reference_ids", "reference_unknown"
    if "not backed by an evidence id" in lower_message:
        return "reference_id_invalid", "value_reference_ids", "reference_wrong_field"
    if "claim value tokens must match" in lower_message:
        return "reference_id_invalid", "value_reference_ids", "reference_wrong_field"
    if "value token" in lower_message:
        category = "reference_wrong_field" if "not declared by a claim" in lower_message else "reference_unknown"
        return "reference_id_invalid", "value_reference_ids", category
    if "unreferenced numeric literal" in lower_message:
        return "draft_validation_failed", "content", "unauthorized_number"
    if "non-confirmed financial value" in lower_message or "cannot be presented as confirmed" in lower_message:
        return "draft_validation_failed", "claim_type", "business_rule_violation"
    if "claim type is not allowed" in lower_message:
        return "claim_type_invalid", "claim_type", "draft_schema"
    if "calculated_metric claims require" in lower_message:
        return "claim_metric_reference_missing", "metric_reference_id", "draft_schema"
    if "response language differs" in lower_message:
        return "draft_field_type_invalid", "response_language", "draft_schema"
    if "provider draft must contain" in lower_message or "needs claims or" in lower_message:
        return "draft_required_field_missing", "answer", "draft_schema"
    return "draft_validation_failed", "", "business_rule_violation"


def _invalid_draft_reference_ids(field_name: str, context: FinancialContext, draft: GenerationDraft) -> set[str]:
    if field_name == "evidence_ids":
        supplied = {item for claim in draft.claims for item in claim.evidence_ids}
        return supplied - set(context.allowed_evidence_ids)
    if field_name == "value_reference_ids":
        supplied = {item for claim in draft.claims for item in claim.value_reference_ids}
        return supplied - set(context.allowed_value_refs)
    if field_name == "metric_reference_id":
        supplied = {
            claim.metric_reference_id for claim in draft.claims if claim.metric_reference_id is not None
        }
        return supplied - set(context.metric_reference_ids)
    if field_name == "uncertainties":
        return set(draft.uncertainties) - set(context.missing_information_ids)
    if field_name == "contradictions":
        return set(draft.contradictions) - set(context.contradiction_ids)
    if field_name == "limitations":
        return set(draft.limitations) - set(context.allowed_evidence_ids)
    return set()


def _contains_wrong_family_reference(
    field_name: str, candidate_ids: set[str], context: FinancialContext
) -> bool:
    other_families: dict[str, set[str]] = {
        "evidence_ids": set(context.allowed_value_refs)
        | set(context.metric_reference_ids)
        | set(context.missing_information_ids)
        | set(context.contradiction_ids),
        "value_reference_ids": set(context.allowed_evidence_ids)
        | set(context.metric_reference_ids)
        | set(context.missing_information_ids)
        | set(context.contradiction_ids),
        "metric_reference_id": set(context.allowed_evidence_ids)
        | set(context.allowed_value_refs)
        | set(context.missing_information_ids)
        | set(context.contradiction_ids),
        "uncertainties": set(context.allowed_evidence_ids)
        | set(context.contradiction_ids)
        | set(context.metric_reference_ids)
        | set(context.allowed_value_refs),
        "contradictions": set(context.allowed_evidence_ids)
        | set(context.missing_information_ids)
        | set(context.metric_reference_ids)
        | set(context.allowed_value_refs),
        "limitations": set(context.allowed_value_refs) | set(context.metric_reference_ids),
    }
    known_elsewhere = other_families.get(field_name, set())
    # A value also present in the target allow-list is valid there, even if it has another role.
    target_allowed = {
        "evidence_ids": set(context.allowed_evidence_ids),
        "value_reference_ids": set(context.allowed_value_refs),
        "metric_reference_id": set(context.metric_reference_ids),
        "uncertainties": set(context.missing_information_ids),
        "contradictions": set(context.contradiction_ids),
        "limitations": set(context.allowed_evidence_ids),
    }.get(field_name, set())
    return any(item in known_elsewhere and item not in target_allowed for item in candidate_ids)

def default_provider_config(provider_id: str = "fake") -> ProviderConfig:
    """Convenience config for deterministic tests; no real provider is selected."""
    return ProviderConfig(provider_id=provider_id, model_id="fake-deterministic-v1", contract_version=CONTRACT_VERSION)
