"""Controlled bridge from Financial QA evidence to an approved generation provider."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal

from financial_generation.citation_renderer import CitationRenderingError
from financial_generation.context_builder import ContextBuilder, ContextBuildResult, QAInput
from financial_generation.contracts import ANSWERABILITY_NONE, ProviderConfig
from financial_generation.deterministic_renderer import DeterministicRenderer, FinalFinancialAnswer
from financial_generation.orchestrator import GenerationOrchestrator, GenerationOutcome, default_provider_config
from financial_generation.output_validator import OutputValidationResult, OutputValidator
from financial_generation.prompt_manager import PromptManager, PromptTemplate
from financial_generation.provider import BaseLLMProvider
from financial_generation.registry import ProviderRegistry

PipelineStatus = Literal[
    "generated",
    "abstained",
    "provider_error",
    "invalid_response",
    "output_rejected",
    "context_budget_exceeded",
    "context_not_usable",
]


@dataclass(frozen=True)
class FinancialGenerationResult:
    status: PipelineStatus
    context_result: ContextBuildResult
    prompt: PromptTemplate
    generation_outcome: GenerationOutcome | None
    validation_result: OutputValidationResult | None = None
    final_answer: FinalFinancialAnswer | None = None


class FinancialGenerationPipeline:
    """Build a budgeted QA context and route it through the selected provider."""

    def __init__(
        self,
        *,
        context_builder: ContextBuilder,
        prompt_manager: PromptManager,
        registry: ProviderRegistry,
        orchestrator: GenerationOrchestrator | None = None,
        output_validator: OutputValidator | None = None,
        renderer: DeterministicRenderer | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.context_builder = context_builder
        self.prompt_manager = prompt_manager
        self.registry = registry
        self.orchestrator = orchestrator or GenerationOrchestrator(registry)
        self.output_validator = output_validator or OutputValidator()
        self.renderer = renderer or DeterministicRenderer()
        self.logger = logger or logging.getLogger("financial_generation")

    def generate(
        self,
        result: QAInput,
        *,
        response_language: str | None = None,
        allowed_evidence_ids: frozenset[str] | None = None,
        provider_config: ProviderConfig | None = None,
    ) -> FinancialGenerationResult:
        built = self.context_builder.build(
            result,
            response_language=response_language,
            allowed_evidence_ids=allowed_evidence_ids,
        )
        prompt = self.prompt_manager.for_context(built.context)
        if built.context.answerability_status == ANSWERABILITY_NONE:
            outcome = self.orchestrator.generate(built.context, system_instructions=prompt.system_instructions)
            try:
                final = self.renderer.render_abstention(
                    built.context,
                    message=outcome.abstention_message,
                    evidence_ids=outcome.abstention_evidence_ids,
                )
            except CitationRenderingError:
                final = self.renderer.blocked(built.context, error_code="ABSTENTION_CITATION_INVALID")
                self._log_output_event(built, prompt, outcome, "blocked", 0, 0, 1, 0)
                return FinancialGenerationResult("output_rejected", built, prompt, outcome, None, final)
            self._log_output_event(built, prompt, outcome, "abstained", 0, 0, 0, 0)
            return FinancialGenerationResult("abstained", built, prompt, outcome, None, final)
        if not built.context.evidence_references:
            final = self.renderer.blocked(built.context, error_code="CONTEXT_NOT_USABLE")
            return FinancialGenerationResult("context_not_usable", built, prompt, None, None, final)
        if not built.budget_report.budget_respected:
            final = self.renderer.blocked(built.context, error_code="CONTEXT_BUDGET_EXCEEDED")
            return FinancialGenerationResult("context_budget_exceeded", built, prompt, None, None, final)

        config = provider_config or default_provider_config()
        provider = self.registry.get(config.provider_id)
        if not isinstance(provider, BaseLLMProvider):
            raise TypeError("Le provider enregistré ne respecte pas BaseLLMProvider.")
        outcome = self.orchestrator.generate(
            built.context,
            provider_config=config,
            system_instructions=prompt.system_instructions,
        )
        if outcome.status != "generated" or outcome.draft is None:
            # Garder le diagnostic technique en interne ; retourner un statut générique.
            final = self.renderer.blocked(built.context, error_code="GENERATION_BLOCKED")
            self._log_output_event(built, prompt, outcome, outcome.status, 0, 0, 1, 0)
            return FinancialGenerationResult(outcome.status, built, prompt, outcome, None, final)  # type: ignore[arg-type]

        validation = self.output_validator.validate(built.context, outcome.draft)
        try:
            final = self.renderer.render(built.context, validation)
        except CitationRenderingError:
            final = self.renderer.blocked(
                built.context,
                validation=validation,
                error_code="CITATION_RENDERING_FAILED",
            )
        accepted_count = len(validation.accepted_claims) if final.status == "rendered" else 0
        rejected_count = len(validation.rejected_claims)
        self._log_output_event(
            built,
            prompt,
            outcome,
            final.status,
            accepted_count,
            rejected_count,
            len(validation.errors),
            len(validation.warnings),
        )
        pipeline_status: PipelineStatus = "generated" if final.status == "rendered" else "output_rejected"
        return FinancialGenerationResult(pipeline_status, built, prompt, outcome, validation, final)

    def _log_output_event(
        self,
        built: ContextBuildResult,
        prompt: PromptTemplate,
        outcome: GenerationOutcome,
        final_status: str,
        accepted_claims: int,
        rejected_claims: int,
        errors: int,
        warnings: int,
    ) -> None:
        """Log validation metadata only; never include prompts, claims or financial values."""
        audit = outcome.audit_record
        self.logger.info(
            "financial_generation_output_event",
            extra={
                "generation_output_event": {
                    "request_id": built.context.request_id,
                    "provider_id": audit.provider_id,
                    "status": final_status,
                    "accepted_claim_count": accepted_claims,
                    "rejected_claim_count": rejected_claims,
                    "error_count": errors,
                    "warning_count": warnings,
                    "response_language": built.context.response_language,
                    "prompt_version": prompt.version,
                    "contract_version": audit.contract_version,
                    "duration_ms": audit.duration_ms,
                    "error_code": outcome.error_code,
                    "error_field": outcome.error_field,
                    "failure_stage": outcome.failure_stage,
                    "rejection_category": outcome.rejection_category,
                    "done_reason": outcome.done_reason,
                    "input_tokens": outcome.input_tokens,
                    "output_tokens": outcome.output_tokens,
                    "final_status": final_status,
                }
            },
        )
