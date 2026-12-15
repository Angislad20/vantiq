"""Deterministic, source-grounded projection of Financial QA evidence.

This module reads only evidence carried by ``EvidencePackage``. It never loads
financial files, calculates metrics, adjudicates source conflicts or changes
the QA answerability verdict.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, replace

from financial_generation.contracts import (
    ANSWERABILITY_FULL,
    ANSWERABILITY_NONE,
    ANSWERABILITY_PARTIAL,
    AllowedNumericLiteral,
    DocumentLanguage,
    EvidenceLanguage,
    EvidenceReference,
    FinancialContext,
    FinancialValueReference,
)
from financial_qa.evidence_models import EvidencePackage
from multilingual_v1.financial_qa import MultilingualQAResult

type QAInput = EvidencePackage | MultilingualQAResult

_NUMERIC_SOURCE_RE = re.compile(r"(?<![\w-])[-+]?\d(?:[\d\s\u00a0\u202f.,]*\d)?%?(?![\w-])")
_SOURCE_ID_RE = re.compile(r"\b(?:OBS|METRIC|ANOM|CONTR|GAP|ISSUE|CHK)[-_A-Za-z0-9]+\b|\bA\d{3,}\b")
_OBSERVATION_ID_RE = re.compile(r"\bOBS-\d+\b")
_VALUE_PREFIX_RE = re.compile(
    r"^\s*(?P<number>[+-]?\s*\d[\d\s\u00a0\u202f.,]*\d|[+-]?\d)\s*(?P<unit>.*)$"
)


@dataclass(frozen=True)
class ContextBudget:
    """Early character cap for evidence selection, not the full LLM request budget.

    The provider separately estimates the serialized prompt, context, schema, and
    output reserve before sending a request. No model tokenizer is assumed here.
    """

    max_characters: int = 32_000
    max_characters_per_evidence: int = 4_000
    max_evidence_count: int = 48

    def __post_init__(self) -> None:
        if self.max_characters < 1 or self.max_characters_per_evidence < 1 or self.max_evidence_count < 1:
            raise ValueError("Les limites du context budget doivent être des entiers positifs.")


@dataclass(frozen=True)
class ContextBudgetReport:
    estimate_method: str
    max_characters: int
    estimated_characters: int
    source_evidence_count: int
    included_evidence_count: int
    selected_evidence_ids: tuple[str, ...]
    excluded_evidence_ids: tuple[str, ...]
    truncated_evidence_ids: tuple[str, ...]
    protected_evidence_ids: tuple[str, ...]
    mandatory_content_over_budget: bool
    budget_respected: bool
    coverage_warnings: tuple[str, ...]


@dataclass(frozen=True)
class ContextBuildResult:
    context: FinancialContext
    budget_report: ContextBudgetReport


@dataclass(frozen=True)
class _SourceBundle:
    package: EvidencePackage
    question: str
    question_language: str
    response_language: str
    evidence_languages: tuple[object, ...]


class ContextBuilder:
    """Build and budget an immutable ``FinancialContext`` from an allow-listed QA result."""

    def __init__(self, budget: ContextBudget | None = None) -> None:
        self.budget = budget or ContextBudget()

    def build(
        self,
        result: QAInput,
        *,
        response_language: str | None = None,
        allowed_evidence_ids: frozenset[str] | None = None,
    ) -> ContextBuildResult:
        source = self._unwrap(result, response_language)
        package = source.package
        if package.answerability_status not in (ANSWERABILITY_FULL, ANSWERABILITY_PARTIAL, ANSWERABILITY_NONE):
            raise ValueError(f"Statut d'answerability Financial QA inconnu: {package.answerability_status!r}.")

        package_evidence_ids = self._package_evidence_ids(package)
        if allowed_evidence_ids is not None:
            unknown_ids = set(allowed_evidence_ids) - package_evidence_ids
            if unknown_ids:
                raise ValueError(f"Allow-list contenant des preuves absentes du EvidencePackage: {sorted(unknown_ids)}")

        permitted = package_evidence_ids if allowed_evidence_ids is None else set(allowed_evidence_ids)
        critical_ids = {item.contradiction_id for item in package.contradictions} | {
            item.gap_id for item in package.missing_information
        }
        if not critical_ids.issubset(permitted):
            raise ValueError("L'allow-list ne peut exclure une contradiction ou une lacune du EvidencePackage.")

        language_by_evidence, language_confidence, review_by_evidence = self._language_maps(source.evidence_languages)
        document_profiles: dict[str, tuple[str, float | None, bool]] = {}
        evidence_references: list[EvidenceReference] = []
        value_references: list[FinancialValueReference] = []
        metric_reference_ids: list[str] = []
        requested_observation_codes = set(package.classified_intent.requested_observation_codes)
        requested_metric_codes = set(package.classified_intent.requested_calculated_codes)

        observations_by_id = {observation.evidence_id: observation for observation in package.financial_observations}
        for observation in package.financial_observations:
            evidence_id = observation.evidence_id
            if evidence_id not in permitted:
                continue
            language = self._language(language_by_evidence.get(evidence_id, "unknown"))
            document_ids = self._document_ids(observation.document)
            confidence = language_confidence.get(evidence_id)
            human_review = review_by_evidence.get(evidence_id, language == "unknown")
            self._record_document_languages(document_profiles, document_ids, language, confidence, human_review)
            value_ref = self._observation_value_reference(observation)
            source_text = f"{observation.reported_label}: "
            if value_ref is not None:
                value_references.append(value_ref)
                source_text += f"[[VALUE:{value_ref.value_ref}]]"
            elif observation.missing_status != "reported":
                source_text += f"valeur non chiffrée dans la source ({observation.missing_status}); aucun zéro imputé"
            elif observation.epistemic_status == "unconfirmed":
                source_text += "valeur numérique masquée car l'unité ou la normalisation n'est pas confirmée"
            else:
                source_text += "valeur source conservée dans la preuve QA mais non autorisée comme jeton numérique"
            if observation.unit_label:
                source_text += f"; unité source: {observation.unit_label}"
            if observation.reservations:
                source_text += "; réserves: " + " | ".join(observation.reservations)
            evidence_references.append(
                EvidenceReference(
                    evidence_id=evidence_id,
                    evidence_kind="published_fact",
                    source_text=source_text,
                    language=language,
                    epistemic_status=observation.epistemic_status,
                    document_id=document_ids[0] if len(document_ids) == 1 else "",
                    document_name=observation.document,
                    page_number=observation.page_number,
                    section=observation.section,
                    source_kind=observation.source_kind,
                    entity_id=observation.entity_id,
                    fiscal_year=observation.fiscal_year,
                    reliability_level=observation.reliability_level,
                    verification_status=observation.verification_status,
                    source_observation_ids=(evidence_id,),
                    period_role="primary" if observation.is_primary_source else "comparative",
                    reservations=observation.reservations,
                    unit_label=observation.unit_label,
                    currency=(value_ref.currency if value_ref else ""),
                    scale_to_xof=(value_ref.scale_to_xof if value_ref else None),
                    metric_code=observation.metric_code,
                    relevance_rank=0 if observation.metric_code in requested_observation_codes else 3,
                    source_document_ids=document_ids,
                )
            )

        for metric in package.calculated_metrics:
            evidence_id = metric.metric_evidence_id
            if evidence_id not in permitted:
                continue
            language = self._language(language_by_evidence.get(evidence_id, "unknown"))
            document_ids = self._document_ids(metric.document)
            confidence = language_confidence.get(evidence_id)
            human_review = review_by_evidence.get(evidence_id, language == "unknown")
            self._record_document_languages(document_profiles, document_ids, language, confidence, human_review)
            metric_reference_ids.append(evidence_id)
            value_ref = self._metric_value_reference(metric)
            source_text = (
                f"Indicateur calculé par Financial Engine — {metric.metric_label} ({metric.metric_code}); "
                f"valeur: [[VALUE:{value_ref.value_ref}]]" if value_ref else
                f"Indicateur Financial Engine — {metric.metric_label} ({metric.metric_code}); valeur non autorisée"
            )
            if metric.formula:
                source_text += f"; formule documentée: {metric.formula}"
            if metric.numerator_observation_ids or metric.denominator_observation_ids:
                source_text += "; observations d'entrée: " + ", ".join(
                    dict.fromkeys(metric.numerator_observation_ids + metric.denominator_observation_ids)
                )
            if metric.reservations:
                source_text += "; réserves: " + " | ".join(metric.reservations)
            if value_ref is not None:
                value_references.append(value_ref)
            evidence_references.append(
                EvidenceReference(
                    evidence_id=evidence_id,
                    evidence_kind="calculated_metric",
                    source_text=source_text,
                    language=language,
                    epistemic_status=metric.epistemic_status,
                    document_id=document_ids[0] if len(document_ids) == 1 else "",
                    document_name=metric.document,
                    page_number=metric.page_number,
                    section=metric.section,
                    source_kind=metric.source_kind,
                    entity_id=metric.entity_id,
                    fiscal_year=metric.fiscal_year,
                    reliability_level=metric.reliability_level,
                    verification_status=metric.verification_status,
                    source_observation_ids=tuple(
                        dict.fromkeys(metric.numerator_observation_ids + metric.denominator_observation_ids)
                    ),
                    source_metric_id=evidence_id,
                    reservations=metric.reservations,
                    unit_label=metric.unit,
                    currency=(value_ref.currency if value_ref else ""),
                    metric_code=metric.metric_code,
                    relevance_rank=1 if metric.metric_code in requested_metric_codes else 2,
                    source_document_ids=document_ids,
                )
            )

        for passage in package.retrieval_results.primary_passages:
            evidence_id = passage.passage_id
            if evidence_id not in permitted:
                continue
            language = self._language(language_by_evidence.get(evidence_id, "unknown"))
            document_ids = self._document_ids(passage.document)
            if passage.document_id and passage.document_id not in document_ids:
                document_ids = (*document_ids, passage.document_id)
            confidence = language_confidence.get(evidence_id)
            human_review = review_by_evidence.get(evidence_id, passage.needs_human_review or language == "unknown")
            self._record_document_languages(document_profiles, document_ids, language, confidence, human_review)
            evidence_references.append(
                EvidenceReference(
                    evidence_id=evidence_id,
                    evidence_kind="published_fact",
                    source_text=self._redact_unmapped_numbers(passage.excerpt),
                    language=language,
                    epistemic_status=passage.epistemic_status,
                    document_id=document_ids[0] if len(document_ids) == 1 else "",
                    document_name=passage.document,
                    page_number=passage.page_number,
                    section=passage.subsection or passage.section,
                    source_kind=passage.source_kind,
                    entity_id=passage.entity_id,
                    fiscal_year=passage.fiscal_year,
                    reliability_level=passage.reliability_level,
                    verification_status=passage.verification_status,
                    extraction_method=passage.extraction_method,
                    source_observation_ids=passage.linked_observation_ids,
                    reservations=passage.reservations,
                    relevance_rank=2 + max(0, passage.rank - 1),
                    source_document_ids=document_ids,
                )
            )

        for finding in package.analytical_findings:
            evidence_id = finding.finding_id
            if evidence_id not in permitted:
                continue
            language = self._language(language_by_evidence.get(evidence_id, "unknown"))
            document_ids = self._document_ids(finding.document)
            confidence = language_confidence.get(evidence_id)
            human_review = review_by_evidence.get(evidence_id, language == "unknown")
            self._record_document_languages(document_profiles, document_ids, language, confidence, human_review)
            summary = self._redact_unmapped_numbers(finding.summary)
            text = f"Constat analytique ({finding.finding_origin}) — {finding.title}: {summary}"
            if finding.reservations:
                text += "; réserves: " + " | ".join(finding.reservations)
            evidence_references.append(
                EvidenceReference(
                    evidence_id=evidence_id,
                    evidence_kind="analytical_finding",
                    source_text=text,
                    language=language,
                    epistemic_status=finding.epistemic_status,
                    document_id=document_ids[0] if len(document_ids) == 1 else "",
                    document_name=finding.document,
                    page_number=finding.page_number,
                    section=finding.section,
                    source_kind=finding.source_kind,
                    entity_id=finding.entity_id,
                    fiscal_year=finding.fiscal_year,
                    reliability_level=finding.reliability_level,
                    verification_status=finding.verification_status,
                    source_observation_ids=finding.related_observation_ids,
                    reservations=finding.reservations,
                    relevance_rank=4,
                    source_document_ids=document_ids,
                )
            )

        for contradiction in package.contradictions:
            evidence_id = contradiction.contradiction_id
            if evidence_id not in permitted:
                continue
            language = self._language(language_by_evidence.get(evidence_id, "unknown"))
            related_observation_ids = tuple(
                dict.fromkeys(_OBSERVATION_ID_RE.findall(contradiction.source_a + " " + contradiction.source_b))
            )
            related_documents = tuple(
                dict.fromkeys(
                    document_id
                    for observation_id in related_observation_ids
                    if observation_id in observations_by_id
                    for document_id in self._document_ids(observations_by_id[observation_id].document)
                )
            )
            self._record_document_languages(
                document_profiles,
                related_documents,
                language,
                language_confidence.get(evidence_id),
                review_by_evidence.get(evidence_id, True),
            )
            value_tokens: list[str] = []
            for suffix, display_value in (
                ("A", contradiction.value_a),
                ("B", contradiction.value_b),
                ("DIFF", contradiction.difference),
            ):
                parsed = self._parse_display_value(display_value)
                if parsed is None:
                    value_tokens.append("valeur non numérique ou non interprétable")
                    continue
                number, unit, currency, scale = parsed
                value_id = f"VAL-{evidence_id}-{suffix}"
                value_references.append(
                    FinancialValueReference(
                        value_ref=value_id,
                        evidence_id=evidence_id,
                        value_kind="amount",
                        exact_value=number,
                        unit=unit,
                        currency=currency,
                        original_value=display_value,
                        scale_to_xof=scale,
                        fiscal_year=contradiction.fiscal_year,
                        source_observation_ids=related_observation_ids,
                        epistemic_status=contradiction.epistemic_status,
                        value_origin="qa_contradiction_record",
                        condition_status=contradiction.resolution_status,
                    )
                )
                value_tokens.append(f"[[VALUE:{value_id}]] ({unit})")
            description = self._redact_unmapped_numbers(contradiction.description)
            source_text = (
                f"Contradiction non arbitrée ({contradiction.contradiction_type}); {description}; "
                f"source A: {self._redact_unmapped_numbers(contradiction.source_a)} = {value_tokens[0]}; "
                f"source B: {self._redact_unmapped_numbers(contradiction.source_b)} = {value_tokens[1]}; "
                f"écart déclaré: {value_tokens[2]}; résolution: {contradiction.resolution_status}"
            )
            evidence_references.append(
                EvidenceReference(
                    evidence_id=evidence_id,
                    evidence_kind="contradiction",
                    source_text=source_text,
                    language=language,
                    epistemic_status=contradiction.epistemic_status,
                    fiscal_year=contradiction.fiscal_year,
                    source_kind="qa_contradiction",
                    source_observation_ids=related_observation_ids,
                    reservations=(contradiction.resolution_status,),
                    relevance_rank=0,
                    source_document_ids=related_documents,
                )
            )

        for gap in package.missing_information:
            evidence_id = gap.gap_id
            if evidence_id not in permitted:
                continue
            language = self._language(language_by_evidence.get(evidence_id, "unknown"))
            evidence_references.append(
                EvidenceReference(
                    evidence_id=evidence_id,
                    evidence_kind="missing_information",
                    source_text=(
                        f"Information manquante ({gap.gap_category}): "
                        f"{self._redact_unmapped_numbers(gap.description)}; "
                        f"impact: {self._redact_unmapped_numbers(gap.impact_on_answer)}; "
                        f"source supplémentaire requise: {gap.required_additional_source}"
                    ),
                    language=language,
                    epistemic_status=gap.epistemic_status,
                    fiscal_year=gap.fiscal_year,
                    source_kind="qa_missing_information",
                    reservations=(gap.required_additional_source,) if gap.required_additional_source else (),
                    relevance_rank=0,
                )
            )

        self._validate_unique_evidence_ids(evidence_references)
        # Transmettre une valeur uniquement si sa preuve parente est autorisée.
        value_references = [value for value in value_references if value.evidence_id in permitted]
        allowed_years = self._allowed_years(package, evidence_references)
        allowed_pages = sorted({reference.page_number for reference in evidence_references if reference.page_number})
        context = FinancialContext(
            request_id=package.question_id,
            original_question=source.question,
            question_language=self._language(source.question_language),
            document_languages=self._document_language_records(document_profiles),
            evidence_languages=tuple(
                EvidenceLanguage(
                    reference.evidence_id,
                    reference.language,
                    language_confidence.get(reference.evidence_id),
                    review_by_evidence.get(reference.evidence_id, reference.language == "unknown"),
                )
                for reference in evidence_references
            ),
            response_language=source.response_language,  # type: ignore[arg-type]
            question_category=package.classified_intent.question_type,
            answerability_status=package.answerability_status,  # type: ignore[arg-type]
            evidence_references=tuple(evidence_references),
            metric_reference_ids=tuple(dict.fromkeys(metric_reference_ids)),
            value_references=tuple(value_references),
            allowed_nonfinancial_numbers=tuple(
                [AllowedNumericLiteral(str(year), "fiscal_year") for year in allowed_years]
                + [AllowedNumericLiteral(str(page), "page_number") for page in allowed_pages]
                + [AllowedNumericLiteral(str(count), "count") for _, count in sorted(package.epistemic_summary.items())]
            ),
            missing_information_ids=tuple(
                item.gap_id for item in package.missing_information if item.gap_id in permitted
            ),
            contradiction_ids=tuple(
                item.contradiction_id for item in package.contradictions if item.contradiction_id in permitted
            ),
            abstention_reason=(
                self._redact_unmapped_numbers(package.answerability_justification)
                if package.answerability_status == ANSWERABILITY_NONE
                else ""
            ),
            answerability_explanation=self._redact_unmapped_numbers(package.answerability_justification),
            non_asserted_claims=tuple(self._redact_unmapped_numbers(item) for item in package.non_asserted_claims),
            sensitivity_flags=tuple(package.sensitivity_flags),
            epistemic_summary=tuple(sorted(package.epistemic_summary.items())),
        )
        return self._apply_budget(context)

    @staticmethod
    def _unwrap(result: QAInput, response_language: str | None) -> _SourceBundle:
        if isinstance(result, MultilingualQAResult):
            package = result.evidence_package
            question = result.original_question
            question_language = result.question_language.language
            requested_response_language = response_language or result.response_language
            languages = result.evidence_languages
        elif isinstance(result, EvidencePackage):
            package = result
            question = result.original_question
            question_language = result.question_language
            requested_response_language = response_language or result.response_language or question_language
            languages = result.evidence_languages
        else:
            raise TypeError("ContextBuilder attend un EvidencePackage ou un MultilingualQAResult.")
        if requested_response_language not in ("fr", "en"):
            raise ValueError(
                "response_language doit être fourni en 'fr' ou 'en' quand le résultat QA ne le précise pas."
            )
        return _SourceBundle(package, question, question_language, requested_response_language, tuple(languages))

    @staticmethod
    def _package_evidence_ids(package: EvidencePackage) -> set[str]:
        ids = {
            *(item.evidence_id for item in package.financial_observations),
            *(item.metric_evidence_id for item in package.calculated_metrics),
            *(item.passage_id for item in package.retrieval_results.primary_passages),
            *(item.finding_id for item in package.analytical_findings),
            *(item.contradiction_id for item in package.contradictions),
            *(item.gap_id for item in package.missing_information),
        }
        return ids

    @staticmethod
    def _language_maps(records: tuple[object, ...]) -> tuple[dict[str, str], dict[str, float], dict[str, bool]]:
        languages: dict[str, str] = {}
        confidence: dict[str, float] = {}
        review: dict[str, bool] = {}
        for record in records:
            evidence_id = str(getattr(record, "evidence_id", ""))
            if not evidence_id:
                continue
            language = ContextBuilder._language(str(getattr(record, "language", "unknown")))
            existing = languages.get(evidence_id)
            languages[evidence_id] = language if existing in (None, language) else "mixed"
            raw_confidence = getattr(record, "confidence", None)
            if isinstance(raw_confidence, (int, float)):
                confidence[evidence_id] = min(confidence.get(evidence_id, 1.0), float(raw_confidence))
            review[evidence_id] = review.get(evidence_id, False) or bool(
                getattr(record, "human_review_required", True)
            )
        return languages, confidence, review

    @staticmethod
    def _language(value: str) -> str:
        return value if value in {"fr", "en", "mixed", "unknown"} else "unknown"

    @staticmethod
    def _document_ids(value: str) -> tuple[str, ...]:
        return tuple(dict.fromkeys(item.strip() for item in value.split(";") if item.strip()))

    @staticmethod
    def _record_document_languages(
        profiles: dict[str, tuple[str, float | None, bool]],
        document_ids: tuple[str, ...],
        language: str,
        confidence: float | None,
        human_review_required: bool,
    ) -> None:
        for document_id in document_ids:
            existing = profiles.get(document_id)
            if existing is None:
                profiles[document_id] = (language, confidence, human_review_required)
                continue
            old_language, old_confidence, old_review = existing
            if old_language == "unknown":
                merged_language = language
            elif language == "unknown" or old_language == language:
                merged_language = old_language
            else:
                merged_language = "mixed"
            confidence_values = [value for value in (old_confidence, confidence) if value is not None]
            profiles[document_id] = (
                merged_language,
                min(confidence_values) if confidence_values else None,
                old_review or human_review_required,
            )

    @staticmethod
    def _document_language_records(
        profiles: dict[str, tuple[str, float | None, bool]],
    ) -> tuple[DocumentLanguage, ...]:
        return tuple(
            DocumentLanguage(document_id, language, confidence, review)
            for document_id, (language, confidence, review) in sorted(profiles.items())
        )

    @staticmethod
    def _numeric_source(value: str) -> bool:
        stripped = value.strip()
        return bool(
            stripped
            and any(char.isdigit() for char in stripped)
            and re.fullmatch(r"[\s()+\-−\d.,'’\u00a0\u202f%]+", stripped)
        )

    @staticmethod
    def _currency_and_scale(unit: str) -> tuple[str, int | None]:
        compact = re.sub(r"\s+", "", unit).upper()
        if "FCFA" in compact or "XOF" in compact:
            if compact.startswith("K") or "KFCFA" in compact or "KXOF" in compact or "MILLIER" in compact:
                return "XOF", 1_000
            if compact.startswith("M") or "MILLION" in compact:
                return "XOF", 1_000_000
            return "XOF", 1
        for code in ("USD", "EUR", "GBP", "CAD", "CNY", "JPY"):
            if code in compact:
                return code, 1
        if "€" in unit:
            return "EUR", 1
        if "$" in unit:
            return "USD", 1
        return "", None

    def _observation_value_reference(self, observation: object) -> FinancialValueReference | None:
        missing_status = str(getattr(observation, "missing_status", ""))
        raw_value = str(getattr(observation, "raw_value", ""))
        if missing_status != "reported" or not self._numeric_source(raw_value):
            return None
        if observation.epistemic_status in {"unconfirmed", "absent_from_corpus"}:
            return None

        unit = str(getattr(observation, "unit_label", ""))
        if observation.percentage_value or unit.strip() == "%":
            kind = "percentage"
            unit = unit or "%"
            currency, scale = "", None
            normalized = observation.percentage_value
        elif observation.per_share_xof:
            kind = "per_share"
            currency, scale = self._currency_and_scale(unit)
            normalized = observation.per_share_xof
        elif observation.amount_xof or self._currency_and_scale(unit)[0]:
            kind = "amount"
            currency, scale = self._currency_and_scale(unit)
            normalized = observation.amount_xof
        else:
            return None

        if kind != "percentage" and (not currency or scale is None or not unit.strip()):
            return None
        return FinancialValueReference(
            value_ref=f"VAL-{observation.evidence_id}-{kind.upper()}",
            evidence_id=observation.evidence_id,
            value_kind=kind,  # type: ignore[arg-type]
            exact_value=raw_value,
            unit=unit,
            currency=currency,
            original_value=raw_value,
            normalized_value=normalized,
            scale_to_xof=scale if currency == "XOF" else None,
            fiscal_year=observation.fiscal_year,
            period_role="primary" if observation.is_primary_source else "comparative",
            source_observation_ids=(observation.evidence_id,),
            verification_status=observation.verification_status,
            epistemic_status=observation.epistemic_status,
            source_document=observation.document,
            page_number=observation.page_number,
            value_origin="published_observation",
            condition_status=(
                "confirmed" if observation.epistemic_status == "confirmed" else observation.epistemic_status
            ),
            metric_code=observation.metric_code,
        )

    def _metric_value_reference(self, metric: object) -> FinancialValueReference | None:
        exact_value = str(getattr(metric, "metric_value", ""))
        if not self._numeric_source(exact_value) or metric.epistemic_status in {"unconfirmed", "absent_from_corpus"}:
            return None
        unit = str(getattr(metric, "unit", ""))
        if unit.strip() == "%":
            value_kind = "percentage"
            currency, scale = "", None
        else:
            currency, scale = self._currency_and_scale(unit)
            value_kind = "amount" if currency else "metric_value"
        source_observation_ids = tuple(
            dict.fromkeys(metric.numerator_observation_ids + metric.denominator_observation_ids)
        )
        return FinancialValueReference(
            value_ref=f"VAL-{metric.metric_evidence_id}-METRIC",
            evidence_id=metric.metric_evidence_id,
            value_kind=value_kind,  # type: ignore[arg-type]
            exact_value=exact_value,
            unit=unit,
            currency=currency,
            original_value=exact_value,
            normalized_value=exact_value,
            scale_to_xof=scale if currency == "XOF" else None,
            fiscal_year=metric.fiscal_year,
            source_observation_ids=source_observation_ids,
            verification_status=metric.verification_status,
            epistemic_status=metric.epistemic_status,
            source_document=metric.document,
            page_number=metric.page_number,
            value_origin="financial_engine_metric",
            condition_status=("confirmed" if metric.epistemic_status == "confirmed" else metric.epistemic_status),
            metric_code=metric.metric_code,
        )

    @classmethod
    def _parse_display_value(cls, value: str) -> tuple[str, str, str, int | None] | None:
        prefix = value.split("(", 1)[0].strip()
        match = _VALUE_PREFIX_RE.match(prefix)
        if match is None:
            return None
        number = match.group("number").strip()
        unit = match.group("unit").strip()
        if not cls._numeric_source(number) or not unit:
            return None
        currency, scale = cls._currency_and_scale(unit)
        if not currency:
            return None
        return number, unit, currency, scale

    @staticmethod
    def _redact_unmapped_numbers(text: str) -> str:
        protected: list[str] = []

        def protect(match: re.Match[str]) -> str:
            protected.append(match.group(0))
            return f"\x00ID{len(protected) - 1}\x00"

        masked_ids = _SOURCE_ID_RE.sub(protect, text)
        masked_numbers = _NUMERIC_SOURCE_RE.sub("[source number withheld; use an authorized value token]", masked_ids)
        for index, value in enumerate(protected):
            masked_numbers = masked_numbers.replace(f"\x00ID{index}\x00", value)
        return masked_numbers

    @staticmethod
    def _validate_unique_evidence_ids(references: list[EvidenceReference]) -> None:
        ids = [item.evidence_id for item in references]
        if len(ids) != len(set(ids)):
            duplicates = sorted({item for item in ids if ids.count(item) > 1})
            raise ValueError(f"EvidencePackage contient des evidence_id dupliqués entre catégories: {duplicates}")

    @staticmethod
    def _allowed_years(package: EvidencePackage, references: list[EvidenceReference]) -> tuple[int, ...]:
        years = set(package.classified_intent.fiscal_years)
        years.update(reference.fiscal_year for reference in references if reference.fiscal_year is not None)
        for passage in package.retrieval_results.primary_passages:
            years.update(passage.covered_fiscal_years)
        for finding in package.analytical_findings:
            years.update(finding.covered_fiscal_years)
        return tuple(sorted(year for year in years if year > 0))

    def _apply_budget(self, context: FinancialContext) -> ContextBuildResult:
        budget = self.budget
        protected_ids = set(context.contradiction_ids) | set(context.missing_information_ids)
        def relevance(reference: EvidenceReference) -> tuple[int, int, int]:
            if reference.evidence_id in protected_ids:
                return (0, reference.relevance_rank or 0, 0)
            kind_rank = {
                "calculated_metric": 1,
                "published_fact": 2,
                "analytical_finding": 3,
                "missing_information": 0,
                "contradiction": 0,
            }.get(reference.evidence_kind, 4)
            return (kind_rank, reference.relevance_rank if reference.relevance_rank is not None else 9, 0)

        initial: list[EvidenceReference] = []
        truncated_ids: list[str] = []
        for reference in context.evidence_references:
            if (
                reference.evidence_id in protected_ids
                or len(reference.source_text) <= budget.max_characters_per_evidence
            ):
                initial.append(reference)
                continue
            clipped = reference.source_text[: budget.max_characters_per_evidence]
            clipped = clipped.rstrip() + " …[truncated by context budget]"
            initial.append(replace(reference, source_text=clipped))
            truncated_ids.append(reference.evidence_id)

        by_id = {reference.evidence_id: reference for reference in initial}
        ordered_ids = [
            reference.evidence_id for reference in sorted(initial, key=relevance)
        ]
        def coverage_metadata(
            selected_ids: list[str], mandatory_failure: bool = False
        ) -> tuple[tuple[str, ...], tuple[str, ...]]:
            kept = set(selected_ids)
            omitted = tuple(
                reference.evidence_id
                for reference in context.evidence_references
                if reference.evidence_id not in kept
            )
            warnings_for_coverage: list[str] = []
            if omitted:
                warnings_for_coverage.append(
                    f"{len(omitted)} preuves exclues; consultez le rapport de budget pour leurs identifiants."
                )
            if truncated_ids:
                warnings_for_coverage.append(
                    f"{len(truncated_ids)} textes source tronqués; identifiants consignés dans le rapport de budget."
                )
            if mandatory_failure:
                warnings_for_coverage.append(
                    "Les contradictions/lacunes obligatoires dépassent le budget; génération provider interdite."
                )
            return omitted, tuple(warnings_for_coverage)

        selected = [evidence_id for evidence_id in ordered_ids if evidence_id in protected_ids]
        omitted, warnings = coverage_metadata(selected)
        mandatory_context = self._project_context(context, selected, by_id, omitted[:12], warnings)
        mandatory_over_budget = (
            len(selected) > budget.max_evidence_count
            or self._estimate_characters(mandatory_context) > budget.max_characters
            or any(len(by_id[item].source_text) > budget.max_characters_per_evidence for item in selected)
        )
        if not mandatory_over_budget:
            for evidence_id in ordered_ids:
                if evidence_id in selected or len(selected) >= budget.max_evidence_count:
                    continue
                candidate = selected + [evidence_id]
                candidate_omitted, candidate_warnings = coverage_metadata(candidate)
                projected = self._project_context(
                    context, candidate, by_id, candidate_omitted[:12], candidate_warnings
                )
                if self._estimate_characters(projected) <= budget.max_characters:
                    selected.append(evidence_id)

        omitted, warnings = coverage_metadata(selected, mandatory_over_budget)
        projected = self._project_context(context, selected, by_id, omitted[:12], warnings)
        estimated = self._estimate_characters(projected)
        while estimated > budget.max_characters and not mandatory_over_budget:
            optional_selected = [item for item in selected if item not in protected_ids]
            if not optional_selected:
                break
            remove_id = optional_selected[-1]
            selected.remove(remove_id)
            omitted, warnings = coverage_metadata(selected, mandatory_over_budget)
            projected = self._project_context(context, selected, by_id, omitted[:12], warnings)
            estimated = self._estimate_characters(projected)
        respected = not mandatory_over_budget and estimated <= budget.max_characters
        if not respected and not mandatory_over_budget:
            warnings = (*warnings, "Le contexte reste au-dessus de la limite après sélection déterministe.")
            projected = replace(projected, coverage_warnings=warnings)
            estimated = self._estimate_characters(projected)
        report = ContextBudgetReport(
            estimate_method="serialized FinancialContext JSON character count; not a model-token estimate",
            max_characters=budget.max_characters,
            estimated_characters=estimated,
            source_evidence_count=len(context.evidence_references),
            included_evidence_count=len(projected.evidence_references),
            selected_evidence_ids=tuple(item.evidence_id for item in projected.evidence_references),
            excluded_evidence_ids=omitted,
            truncated_evidence_ids=tuple(truncated_ids),
            protected_evidence_ids=tuple(item for item in ordered_ids if item in protected_ids),
            mandatory_content_over_budget=mandatory_over_budget,
            budget_respected=respected,
            coverage_warnings=tuple(warnings),
        )
        return ContextBuildResult(projected, report)

    @staticmethod
    def _project_context(
        context: FinancialContext,
        evidence_ids: list[str],
        by_id: dict[str, EvidenceReference],
        excluded: tuple[str, ...],
        warnings: tuple[str, ...],
    ) -> FinancialContext:
        references = tuple(by_id[evidence_id] for evidence_id in evidence_ids)
        kept = set(evidence_ids)
        languages = tuple(item for item in context.evidence_languages if item.evidence_id in kept)
        used_document_ids = set()
        for reference in references:
            used_document_ids.update(reference.source_document_ids)
            if reference.document_id:
                used_document_ids.add(reference.document_id)
        documents = tuple(item for item in context.document_languages if item.document_id in used_document_ids)
        return replace(
            context,
            evidence_references=references,
            evidence_languages=languages,
            document_languages=documents,
            metric_reference_ids=tuple(item for item in context.metric_reference_ids if item in kept),
            value_references=tuple(item for item in context.value_references if item.evidence_id in kept),
            missing_information_ids=tuple(item for item in context.missing_information_ids if item in kept),
            contradiction_ids=tuple(item for item in context.contradiction_ids if item in kept),
            excluded_evidence_ids=excluded,
            coverage_warnings=warnings,
        )

    @staticmethod
    def _estimate_characters(context: FinancialContext) -> int:
        serialized = json.dumps(asdict(context), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return len(serialized)
