"""End-to-end financial question service with no HTTP or UI dependencies."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from financial_engine.analysis import EntityAnalysis, analyze_entity
from financial_engine.data_quality import CONDITIONAL, EXCLUDED, RELIABLE, UNAVAILABLE
from financial_generation.citation_renderer import RenderedCitation
from financial_generation.configuration import (
    configure_provider_registry_from_env,
    list_supported_providers,
)
from financial_generation.context_builder import ContextBuilder
from financial_generation.contracts import ProviderConfig
from financial_generation.deterministic_renderer import FinalFinancialAnswer
from financial_generation.pipeline import FinancialGenerationPipeline, FinancialGenerationResult
from financial_generation.prompt_manager import PromptManager
from financial_generation.registry import ProviderRegistry
from financial_generation.validation import VALUE_TOKEN_RE
from financial_generation.value_validator import FinancialValueValidator
from financial_qa.qa_orchestrator import FinancialQAOrchestrator
from multilingual_v1.financial_qa import MultilingualFinancialQA
from multilingual_v1.language_detection import detect_language


@dataclass(frozen=True)
class CompanySummary:
    entity_id: str
    name: str
    fiscal_years: tuple[int, ...]


@dataclass(frozen=True)
class FinancialMetricView:
    entity_id: str
    fiscal_year: int
    category: str
    metric_code: str
    label: str
    value: str
    unit: str
    formula: str
    quality_status: str
    quality_notes: str
    source_observation_ids: tuple[str, ...]
    source_documents: tuple[str, ...]


@dataclass(frozen=True)
class QualitySummaryView:
    reliable: int
    conditional: int
    unavailable: int
    excluded: int
    total: int


@dataclass(frozen=True)
class DueDiligenceFindingView:
    finding_type: str
    fiscal_years: tuple[int, ...]
    metric_codes: tuple[str, ...]
    observation_ids: tuple[str, ...]
    title: str
    explanation: str


@dataclass(frozen=True)
class DueDiligenceReportView:
    entity_id: str
    entity_name: str
    fiscal_years: tuple[int, ...]
    investment_readiness_status: str
    readiness_summary: str
    quality_summary: QualitySummaryView
    improvements: tuple[DueDiligenceFindingView, ...]
    deteriorations: tuple[DueDiligenceFindingView, ...]
    trend_breaks: tuple[DueDiligenceFindingView, ...]
    accounting_cash_divergences: tuple[DueDiligenceFindingView, ...]
    unusual_movements: tuple[DueDiligenceFindingView, ...]
    further_investigations: tuple[DueDiligenceFindingView, ...]


@dataclass(frozen=True)
class AnswerEvidence:
    citation: RenderedCitation
    excerpt: str
    epistemic_status: str
    verification_status: str
    reliability_level: str


@dataclass(frozen=True)
class AssistantAnswer:
    original_question: str
    question_language: str
    response_language: str
    result: FinancialGenerationResult
    final_answer: FinalFinancialAnswer
    evidence: tuple[AnswerEvidence, ...]


class UnknownEntityError(LookupError):
    """An entity is not available in the loaded financial dataset."""


class UnknownFiscalYearError(LookupError):
    """A fiscal year is not available for the requested entity."""


class FinancialAssistantService:
    """Connect multilingual Financial QA, generation, validation and rendering."""

    def __init__(
        self,
        *,
        qa: FinancialQAOrchestrator,
        multilingual_qa: MultilingualFinancialQA,
        generation: FinancialGenerationPipeline,
        provider_config: ProviderConfig,
    ) -> None:
        self.qa = qa
        self.multilingual_qa = multilingual_qa
        self.generation = generation
        self.provider_config = provider_config
        self._value_validator = FinancialValueValidator()

    def ask(self, question: str, *, response_language: str | None = None) -> AssistantAnswer:
        normalized_question = question.strip()
        if not normalized_question:
            raise ValueError("question ne peut pas être vide.")
        if len(normalized_question) > 2_000:
            raise ValueError("question dépasse la limite de 2000 caractères.")
        language_profile = detect_language(normalized_question)
        selected_language = response_language or (
            language_profile.language if language_profile.language in {"fr", "en"} else "fr"
        )
        if selected_language not in {"fr", "en"}:
            raise ValueError("response_language doit valoir 'fr' ou 'en'.")

        request_id = f"REQ-{uuid4().hex.upper()}"
        multilingual_result = self.multilingual_qa.process_question(
            normalized_question,
            response_language=selected_language,
            question_id=request_id,
        )
        result = self.generation.generate(
            multilingual_result,
            response_language=selected_language,
            provider_config=self.provider_config,
        )
        final_answer = result.final_answer
        if final_answer is None:
            raise RuntimeError("Le pipeline n'a pas produit de résultat final.")
        evidence = self._answer_evidence(result, final_answer.citations)
        return AssistantAnswer(
            original_question=normalized_question,
            question_language=language_profile.language,
            response_language=selected_language,
            result=result,
            final_answer=final_answer,
            evidence=evidence,
        )

    def companies(self) -> tuple[CompanySummary, ...]:
        dataset = self.qa.store.dataset
        return tuple(
            CompanySummary(
                entity_id=entity_id,
                name=dataset.entity_name(entity_id),
                fiscal_years=tuple(dataset.list_fiscal_years(entity_id)),
            )
            for entity_id in dataset.list_entities()
        )

    def supported_providers(self) -> tuple[str, ...]:
        return list_supported_providers()

    def metrics(
        self,
        entity_id: str,
        fiscal_year: int | None = None,
        *,
        all_years: bool = False,
    ) -> tuple[FinancialMetricView, ...]:
        dataset = self.qa.store.dataset
        if entity_id not in dataset.list_entities():
            raise UnknownEntityError(entity_id)
        available_years = dataset.list_fiscal_years(entity_id)
        if all_years:
            records = [record for record in self.qa.store.metrics if record.entity_id == entity_id]
        else:
            selected_year = fiscal_year if fiscal_year is not None else max(available_years, default=None)
            if selected_year not in available_years:
                raise UnknownFiscalYearError(str(selected_year))
            records = [
                record
                for record in self.qa.store.metrics
                if record.entity_id == entity_id and record.fiscal_year == selected_year
            ]
        return tuple(
            FinancialMetricView(
                entity_id=record.entity_id,
                fiscal_year=record.fiscal_year,
                category=record.category,
                metric_code=record.metric_code,
                label=record.metric_label,
                value=record.metric_value,
                unit=record.unit,
                formula=record.formula,
                quality_status=record.quality_status,
                quality_notes=record.quality_notes,
                source_observation_ids=tuple(
                    item
                    for item in (
                        record.numerator_observation_ids.split(";")
                        + record.denominator_observation_ids.split(";")
                    )
                    if item
                ),
                source_documents=tuple(item for item in record.source_documents.split(";") if item),
            )
            for record in sorted(records, key=lambda item: (item.fiscal_year, item.category, item.metric_code))
        )

    def due_diligence(self, entity_id: str) -> DueDiligenceReportView:
        dataset = self.qa.store.dataset
        if entity_id not in dataset.list_entities():
            raise UnknownEntityError(entity_id)
        entity_metrics = [record for record in self.qa.store.metrics if record.entity_id == entity_id]
        analysis: EntityAnalysis = analyze_entity(dataset, entity_id, entity_metrics)

        reliable = sum(1 for m in entity_metrics if m.quality_status == RELIABLE)
        conditional = sum(1 for m in entity_metrics if m.quality_status == CONDITIONAL)
        unavailable = sum(1 for m in entity_metrics if m.quality_status == UNAVAILABLE)
        excluded = sum(1 for m in entity_metrics if m.quality_status == EXCLUDED)
        quality_summary = QualitySummaryView(
            reliable=reliable,
            conditional=conditional,
            unavailable=unavailable,
            excluded=excluded,
            total=len(entity_metrics),
        )

        has_investigations = len(analysis.further_investigations) > 0
        has_divergences = len(analysis.accounting_cash_divergences) > 0
        has_deteriorations = len(analysis.deteriorations) > 0
        if has_investigations or has_divergences:
            readiness_status = "investigation_required"
            readiness_summary = (
                f"Revue complémentaire requise avant décision d'investissement : "
                f"{len(analysis.further_investigations)} point(s) d'investigation, "
                f"{len(analysis.accounting_cash_divergences)} divergence(s) résultat/trésorerie et "
                f"{len(analysis.deteriorations)} dégradation(s) relevée(s) sur les états financiers."
            )
        elif has_deteriorations or conditional > 0:
            readiness_status = "conditional_review"
            readiness_summary = (
                f"Analyse sous réserves : {len(analysis.deteriorations)} dégradation(s) et "
                f"{conditional} indicateur(s) conditionnel(s) à examiner avant décision."
            )
        else:
            readiness_status = "standard_review"
            readiness_summary = (
                "Aucun signal d'alerte bloquant détecté sur les indicateurs disponibles ; "
                "une revue humaine des annexes reste nécessaire."
            )

        def _convert(items: tuple) -> tuple[DueDiligenceFindingView, ...]:
            return tuple(
                DueDiligenceFindingView(
                    finding_type=item.finding_type,
                    fiscal_years=item.fiscal_years,
                    metric_codes=item.metric_codes,
                    observation_ids=item.observation_ids,
                    title=item.title,
                    explanation=item.explanation,
                )
                for item in items
            )

        return DueDiligenceReportView(
            entity_id=analysis.entity_id,
            entity_name=analysis.entity_name,
            fiscal_years=analysis.fiscal_years,
            investment_readiness_status=readiness_status,
            readiness_summary=readiness_summary,
            quality_summary=quality_summary,
            improvements=_convert(analysis.improvements),
            deteriorations=_convert(analysis.deteriorations),
            trend_breaks=_convert(analysis.trend_breaks),
            accounting_cash_divergences=_convert(analysis.accounting_cash_divergences),
            unusual_movements=_convert(analysis.unusual_movements),
            further_investigations=_convert(analysis.further_investigations),
        )

    def _answer_evidence(
        self,
        result: FinancialGenerationResult,
        citations: tuple[RenderedCitation, ...],
    ) -> tuple[AnswerEvidence, ...]:
        context = result.context_result.context
        evidence_by_id = {item.evidence_id: item for item in context.evidence_references}
        values_by_id = {item.value_ref: item for item in context.value_references}
        rendered: list[AnswerEvidence] = []
        for citation in citations:
            reference = evidence_by_id.get(citation.evidence_id)
            if reference is None:
                raise RuntimeError("Une citation rendue ne correspond pas au contexte autorisé.")

            def replace_value(match: re.Match[str]) -> str:
                value = values_by_id.get(match.group(1))
                if value is None:
                    raise RuntimeError("Une preuve cite une valeur absente du contexte autorisé.")
                return self._value_validator.display_value(value)

            excerpt = VALUE_TOKEN_RE.sub(replace_value, reference.source_text)
            rendered.append(
                AnswerEvidence(
                    citation=citation,
                    excerpt=excerpt[:2_000],
                    epistemic_status=reference.epistemic_status,
                    verification_status=reference.verification_status,
                    reliability_level=reference.reliability_level,
                )
            )
        return tuple(rendered)


def build_application_service(
    workspace_root: Path | None = None,
    *,
    environ: dict[str, str] | None = None,
) -> FinancialAssistantService:
    """Load local corpus once and construct the configured generation pipeline."""
    root = workspace_root or Path(
        os.environ.get("VANTIQ_WORKSPACE_ROOT", Path(__file__).resolve().parents[1])
    ).resolve()
    qa = FinancialQAOrchestrator.from_workspace(root)
    metadata_path = (
        root
        / "data"
        / "processed"
        / "document_intelligence"
        / "multilingual_v1"
        / "language_metadata.jsonl"
    )
    multilingual_qa = MultilingualFinancialQA(qa, language_metadata_path=metadata_path)
    registry = ProviderRegistry()
    provider_config = configure_provider_registry_from_env(registry, environ=environ)
    generation = FinancialGenerationPipeline(
        context_builder=ContextBuilder(),
        prompt_manager=PromptManager(),
        registry=registry,
    )
    return FinancialAssistantService(
        qa=qa,
        multilingual_qa=multilingual_qa,
        generation=generation,
        provider_config=provider_config,
    )
