"""Conservative, isolated QuestionCoverage engine (prototype ruleset 1.0.0).

The engine is not called by FinancialQAOrchestrator or the generation pipeline.
It consumes question text/intent and a value-free view of evidence metadata.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from financial_qa.contracts_question_coverage import (
    CoverageEvidence,
    CoverageEvidencePackage,
    QuestionCoverage,
    QuestionRequirement,
    StructuredQuestion,
)
from financial_qa.evidence_models import ClassifiedIntent
from financial_qa.question_classifier import classify_question

RULESET_VERSION = "qcr-rules-1.0.0"

_SUPPORTED_RULE = "QCR-SUPPORTED-DIRECT"
_UNIQUE_AMOUNT_RULE = "QCR-UNIQUE-GENERIC-AMOUNT"
_REQUESTED_GAP_RULE = "QCR-REQUESTED-GAP"
_CONTRADICTION_RULE = "QCR-REQUESTED-DISCREPANCY"
_CONDITIONAL_RULE = "QCR-REQUESTED-CONDITIONAL-STATUS"
_REVIEW_RULE = "QCR-REQUESTED-OCR-REVIEW-STATUS"
_TYPED_GAP_RULE = "QCR-TYPED-GAP-EXACT-REQUIREMENT"
_CANDIDATE_ONLY_RULE = "QCR-CANDIDATE-NOT-LINKED"
_MISSING_CONCEPT_RULE = "QCR-CONCEPT-CODE-NOT-PRESENT"
_AMBIGUOUS_RULE = "QCR-QUESTION-AMBIGUOUS"
_INCOMPLETE_RULE = "QCR-QUESTION-INCOMPLETE"
_UNSUPPORTED_RULE = "QCR-PATTERN-UNSUPPORTED"
_CAUSE_UNPROVEN_RULE = "QCR-CAUSE-NOT-ESTABLISHED"
_OCR_UNTYPED_RULE = "QCR-OCR-PROVENANCE-NOT-TYPED"

_QUERY_NORMALIZATION = re.compile(r"\s+")
_RE_YEAR = re.compile(r"\b(19\d{2}|20\d{2}|2100)\b")
_REFERENCE_CLASSIFIER = {
    "revenue": frozenset({"revenue", "revenue_statement"}),
    "net_income": frozenset({"net_income_income_statement", "net_income_balance"}),
    "ebitda_ebe": frozenset({"ebitda_ebe"}),
    "operating_income": frozenset({"operating_income"}),
}


@dataclass(frozen=True, slots=True)
class _RequirementDraft:
    kind: str
    concept_key: str | None
    fiscal_years: tuple[int, ...]
    source_type: str | None
    decomp_status: str = "complete"
    candidate_concepts: tuple[str, ...] = ()


def normalize_question(text: str) -> str:
    """Normalize only Unicode and whitespace; do not rewrite semantic tokens."""

    normalized = unicodedata.normalize("NFKC", text).casefold()
    decomposed = unicodedata.normalize("NFKD", normalized)
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return _QUERY_NORMALIZATION.sub(" ", without_marks).strip()


def question_fingerprint(text: str) -> str:
    normalized = normalize_question(text)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def coverage_package_from_evidence_package(package: Any) -> CoverageEvidencePackage:
    """Adapt a Financial QA EvidencePackage into a metadata-only coverage view.

    Raw values, excerpts, descriptions, free-form reservations, and BM25 scores
    are deliberately not copied into the coverage engine.
    """

    evidence: list[CoverageEvidence] = []

    for item in getattr(package, "financial_observations", ()):
        evidence.append(
            CoverageEvidence(
                evidence_id=item.evidence_id,
                family="primary_observation",
                entity_id=item.entity_id,
                fiscal_years=(item.fiscal_year,),
                source_type=item.source_kind,
                epistemic_status=item.epistemic_status,
                verification_status=item.verification_status,
                metric_code=item.metric_code,
            )
        )
    for item in getattr(package, "calculated_metrics", ()):
        evidence.append(
            CoverageEvidence(
                evidence_id=item.metric_evidence_id,
                family="calculated_metric",
                entity_id=item.entity_id,
                fiscal_years=(item.fiscal_year,),
                source_type=item.source_kind,
                epistemic_status=item.epistemic_status,
                verification_status=item.verification_status,
                metric_code=item.metric_code,
            )
        )
    retrieval = getattr(package, "retrieval_results", None)
    for item in getattr(retrieval, "primary_passages", ()) if retrieval is not None else ():
        evidence.append(
            CoverageEvidence(
                evidence_id=item.passage_id,
                family="primary_passage",
                entity_id=item.entity_id,
                fiscal_years=tuple(sorted(set(item.covered_fiscal_years or (
                    (item.fiscal_year,) if item.fiscal_year is not None else ()
                )))),
                source_type="primary_document",
                epistemic_status=item.epistemic_status,
                verification_status="needs_review" if item.needs_human_review else item.verification_status,
                extraction_method=item.extraction_method or None,
                related_evidence_ids=tuple(item.linked_observation_ids),
            )
        )
    for item in getattr(package, "analytical_findings", ()):
        years = tuple(sorted(set(item.covered_fiscal_years or (
            (item.fiscal_year,) if item.fiscal_year is not None else ()
        ))))
        evidence.append(
            CoverageEvidence(
                evidence_id=item.finding_id,
                family="analytical_finding",
                entity_id=item.entity_id,
                fiscal_years=years,
                source_type=item.source_kind,
                epistemic_status=item.epistemic_status,
                verification_status=item.verification_status,
                related_evidence_ids=tuple(item.related_observation_ids),
            )
        )
    for item in getattr(package, "contradictions", ()):
        evidence.append(
            CoverageEvidence(
                evidence_id=item.contradiction_id,
                family="contradiction",
                entity_id=getattr(package.classified_intent, "entity", None),
                fiscal_years=(item.fiscal_year,) if item.fiscal_year is not None else (),
                source_type="analytical_finding",
                epistemic_status=item.epistemic_status,
                verification_status=item.resolution_status,
            )
        )
    for item in getattr(package, "missing_information", ()):
        evidence.append(
            CoverageEvidence(
                evidence_id=item.gap_id,
                family="missing_information",
                entity_id=getattr(package.classified_intent, "entity", None),
                fiscal_years=(item.fiscal_year,) if item.fiscal_year is not None else (),
                source_type="missing_information",
                epistemic_status=item.epistemic_status,
                verification_status="explicit_gap",
                concept_key=_gap_concept(item.gap_category),
            )
        )

    intent = getattr(package, "classified_intent", None)
    entity = getattr(intent, "entity", None)
    return CoverageEvidencePackage(
        request_id=package.question_id,
        entity_id=entity,
        answerability_status=package.answerability_status,
        evidence=tuple(evidence),
    )


def _gap_concept(category: str) -> str | None:
    """Small closed mapping; unknown gap categories remain unlinked."""

    return {
        "missing_notes_to_financial_statements": "causal_explanation",
        "economic_cause": "causal_explanation",
        "unconfirmed_unit_pv_ag_missing": "unit_validation",
        "unit_validation_missing": "unit_validation",
    }.get(category)


class QuestionCoverageEngine:
    """Rule-based coverage prototype with default-deny evidence matching."""

    def evaluate(
        self,
        question: StructuredQuestion,
        evidence_package: CoverageEvidencePackage | Any,
    ) -> QuestionCoverage:
        if not isinstance(question, StructuredQuestion):
            raise TypeError("question must be a StructuredQuestion.")
        package = (
            evidence_package
            if isinstance(evidence_package, CoverageEvidencePackage)
            else coverage_package_from_evidence_package(evidence_package)
        )
        if package.request_id != question.request_id:
            raise ValueError("request_id mismatch between question and evidence package.")

        intent = question.classified_intent or classify_question(question.text)
        normalized = normalize_question(question.text)
        years = question.fiscal_years or intent.fiscal_years or tuple(
            int(year) for year in _RE_YEAR.findall(normalized)
        )
        entity = question.entity_id or (
            intent.entity if intent.entity_status == "resolved" else package.entity_id
        )
        drafts, decomposition_status, initial_reasons = self._decompose(
            question=question,
            normalized=normalized,
            intent=intent,
            years=years,
        )

        requirements = tuple(
            self._assess_requirement(
                key=f"{question.request_id}:R{index:02d}",
                draft=draft,
                question=question,
                entity=entity,
                package=package,
            )
            for index, draft in enumerate(drafts, start=1)
        )
        eligibility, response_coverage, decision_reasons, human_review = self._decide(
            decomposition_status,
            requirements,
            package.answerability_status,
        )
        reason_codes = tuple(dict.fromkeys((*initial_reasons, *decision_reasons)))
        return QuestionCoverage(
            request_id=question.request_id,
            question_fingerprint=question_fingerprint(question.text),
            decomposition_rule_set_version=RULESET_VERSION,
            decomposition_status=decomposition_status,
            requirements=requirements,
            eligibility=eligibility,
            response_coverage=response_coverage,
            reason_codes=reason_codes,
            human_review_required=human_review,
        )

    def _decompose(
        self,
        *,
        question: StructuredQuestion,
        normalized: str,
        intent: ClassifiedIntent,
        years: tuple[int, ...],
    ) -> tuple[list[_RequirementDraft], str, tuple[str, ...]]:
        year_scope = tuple(dict.fromkeys(years))

        if re.fullmatch(r"(et|and) en (19\d{2}|20\d{2}|2100)\s*\??", normalized):
            return (
                [_RequirementDraft("unresolved_follow_up", None, year_scope, None, "incomplete")],
                "incomplete",
                ("QCR-FOLLOW-UP-CONTEXT-MISSING",),
            )

        if intent.is_ambiguous:
            candidates = tuple(
                dict.fromkeys(
                    (
                        *intent.requested_metrics,
                        *intent.requested_calculated_codes,
                    )
                )
            )
            return (
                [_RequirementDraft("metric", None, year_scope, "financial_engine", "ambiguous", candidates)],
                "ambiguous",
                ("QCR-QUESTION-AMBIGUOUS",),
            )

        is_why = normalized.startswith(("pourquoi ", "why "))
        has_divergence = any(word in normalized for word in ("diverg", "differ", "discrep"))
        asks_missing = any(
            phrase in normalized
            for phrase in (
                "information manque",
                "informations manquent",
                "what is missing",
                "what information is missing",
            )
        )
        asks_documented_amount = any(
            phrase in normalized
            for phrase in ("montant est documente", "documented amount", "quel montant")
        )
        asks_conditional = any(word in normalized for word in ("conditionnel", "conditionnelle", "conditional"))
        asks_ocr = "ocr" in normalized

        if any(
            phrase in normalized
            for phrase in ("documented cause", "cause documentee", "cause explique", "cause explique-t-elle")
        ):
            return (
                [_RequirementDraft("cause", None, year_scope, "causal_explanation")],
                "complete",
                ("QCR-DOCUMENTED-CAUSE-REQUEST",),
            )
        if is_why and has_divergence:
            return (
                [
                    _RequirementDraft("discrepancy", None, year_scope, "primary_document"),
                    _RequirementDraft("cause", None, year_scope, "causal_explanation"),
                ],
                "complete",
                ("QCR-DISCREPANCY-AND-CAUSE",),
            )
        if asks_documented_amount and asks_missing:
            return (
                [
                    _RequirementDraft("published_fact", None, year_scope, "primary_document"),
                    _RequirementDraft("requested_gap", None, year_scope, "missing_information"),
                ],
                "complete",
                ("QCR-DOCUMENTED-AMOUNT-AND-GAP",),
            )
        if asks_ocr and any(word in normalized for word in ("valeur", "value", "lue", "read")):
            return (
                [_RequirementDraft("ocr_read_value", None, year_scope, "ocr_extraction")],
                "complete",
                ("QCR-OCR-VALUE-REQUEST",),
            )
        if asks_ocr and any(word in normalized for word in ("statut de revue", "review status")):
            return (
                [_RequirementDraft("review_status", None, year_scope, "ocr_extraction")],
                "complete",
                ("QCR-OCR-REVIEW-REQUEST",),
            )
        if asks_missing:
            return (
                [_RequirementDraft("requested_gap", None, year_scope, "missing_information")],
                "complete",
                ("QCR-EXPLICIT-GAP-REQUEST",),
            )
        if asks_conditional:
            kind = (
                "conditional_value"
                if any(word in normalized for word in ("valeur", "value"))
                else "confirmation_status"
            )
            return (
                [_RequirementDraft(kind, None, year_scope, "primary_document")],
                "complete",
                ("QCR-CONDITIONAL-STATUS-REQUEST",),
            )
        if has_divergence:
            return (
                [_RequirementDraft("discrepancy", None, year_scope, "primary_document")],
                "complete",
                ("QCR-DISCREPANCY-REQUEST",),
            )
        if is_why and any(word in normalized for word in ("evolu", "varia", "change", "increase", "decrease")):
            return (
                [
                    _RequirementDraft("comparison", None, year_scope, "financial_engine"),
                    _RequirementDraft("cause", None, year_scope, "causal_explanation"),
                ],
                "complete",
                ("QCR-CHANGE-AND-CAUSE",),
            )
        if any(phrase in normalized for phrase in ("valeur validee", "validated value")):
            return (
                [_RequirementDraft("validated_value", None, year_scope, "primary_document")],
                "complete",
                ("QCR-VALIDATED-VALUE-REQUEST",),
            )
        if any(
            phrase in normalized
            for phrase in (
                "quel montant",
                "montant positif",
                "montant de",
                "reported amount",
                "what amount",
            )
        ):
            return (
                [_RequirementDraft("published_fact", None, year_scope, "primary_document")],
                "complete",
                ("QCR-GENERIC-AMOUNT-REQUEST",),
            )

        metric_concepts = list(intent.requested_metrics)
        if not metric_concepts and "revenue" in normalized:
            metric_concepts.append("revenue")
        if not metric_concepts and "net income" in normalized:
            metric_concepts.append("net_income")
        if metric_concepts:
            drafts = [
                _RequirementDraft("metric", concept, year_scope, "financial_engine")
                for concept in dict.fromkeys(metric_concepts)
            ]
            return drafts, "complete", ("QCR-CANONICAL-METRIC-REQUEST",)

        if any(token in normalized for token in ("marge", "margin")):
            return (
                [_RequirementDraft("metric", None, year_scope, "financial_engine", "ambiguous")],
                "ambiguous",
                ("QCR-MARGIN-CONCEPT-NOT-RESOLVED",),
            )
        return (
            [_RequirementDraft("unrecognized_concept", None, year_scope, None, "unsupported")],
            "unsupported",
            ("QCR-PATTERN-UNSUPPORTED",),
        )

    def _assess_requirement(
        self,
        *,
        key: str,
        draft: _RequirementDraft,
        question: StructuredQuestion,
        entity: str | None,
        package: CoverageEvidencePackage,
    ) -> QuestionRequirement:
        evidence_by_id = {item.evidence_id: item for item in package.evidence}
        evidence = tuple(package.evidence)
        years = draft.fiscal_years

        def in_scope(item: CoverageEvidence) -> bool:
            if entity and item.entity_id and item.entity_id != entity:
                return False
            if years and item.fiscal_years and not set(years).issubset(item.fiscal_years):
                if len(years) == 1 and years[0] in item.fiscal_years:
                    return True
                return False
            return True

        if draft.decomp_status == "ambiguous":
            candidates = tuple(
                sorted(
                    item.evidence_id
                    for item in evidence
                    if item.family == "calculated_metric" and in_scope(item)
                )
            )
            return self._requirement(
                key, draft, entity, "ambiguous", (), candidates, (), _AMBIGUOUS_RULE
            )
        if draft.decomp_status == "unsupported":
            return self._requirement(
                key, draft, entity, "not_assessed", (), (), (), _UNSUPPORTED_RULE
            )
        if draft.kind == "unresolved_follow_up":
            return self._requirement(
                key, draft, entity, "not_assessed", (), (), (), _INCOMPLETE_RULE
            )

        if draft.kind == "requested_gap":
            gaps = tuple(sorted(
                item.evidence_id for item in evidence
                if item.family == "missing_information" and in_scope(item)
            ))
            if gaps:
                return self._requirement(
                    key, draft, entity, "supported", gaps, (), (), _REQUESTED_GAP_RULE
                )
            return self._requirement(
                key, draft, entity, "not_assessed", (), (), (), _CANDIDATE_ONLY_RULE
            )

        if draft.kind == "discrepancy":
            scoped_contradictions = [
                item for item in evidence if item.family == "contradiction" and in_scope(item)
            ]
            scoped_observations = [
                item for item in evidence
                if item.family == "primary_observation" and in_scope(item)
            ]
            if scoped_contradictions and len(scoped_observations) >= 2:
                ids = tuple(sorted(
                    [item.evidence_id for item in scoped_contradictions]
                    + [item.evidence_id for item in scoped_observations]
                ))
                return self._requirement(
                    key, draft, entity, "supported_with_reservation", ids, (), (), _CONTRADICTION_RULE
                )
            return self._requirement(
                key, draft, entity, "not_assessed", (), (), (), _CANDIDATE_ONLY_RULE
            )

        if draft.kind == "cause":
            exact_gaps = tuple(sorted(
                item.evidence_id for item in evidence
                if item.family == "missing_information"
                and item.linked_requirement_key == key
                and in_scope(item)
            ))
            if exact_gaps:
                return self._requirement(
                    key, draft, entity, "blocked_by_gap", (), (), exact_gaps, _TYPED_GAP_RULE
                )
            return self._requirement(
                key, draft, entity, "unsupported", (), (), (), _CAUSE_UNPROVEN_RULE
            )

        if draft.kind == "ocr_read_value":
            candidates = tuple(sorted(
                item.evidence_id for item in evidence
                if item.family in {"primary_observation", "primary_passage"}
                and item.verification_status == "needs_review" and in_scope(item)
            ))
            ocr_sources = [
                item for item in evidence
                if item.family == "primary_passage"
                and item.source_type == "ocr_extraction"
                and item.extraction_method == "ocr"
                and in_scope(item)
            ]
            if len(ocr_sources) == 1:
                return self._requirement(
                    key, draft, entity, "supported_with_reservation",
                    (ocr_sources[0].evidence_id,), (), (), _REVIEW_RULE
                )
            return self._requirement(
                key, draft, entity, "not_assessed", (), candidates, (), _OCR_UNTYPED_RULE
            )

        if draft.kind == "review_status":
            matches = tuple(sorted(
                item.evidence_id for item in evidence
                if item.family == "primary_passage"
                and item.source_type == "ocr_extraction"
                and item.extraction_method == "ocr"
                and item.verification_status == "needs_review"
                and in_scope(item)
            ))
            if len(matches) == 1:
                return self._requirement(
                    key, draft, entity, "supported_with_reservation", matches, (), (), _REVIEW_RULE
                )
            return self._requirement(
                key, draft, entity, "not_assessed", (), matches, (), _OCR_UNTYPED_RULE
            )

        if draft.kind in {"conditional_value", "confirmation_status"}:
            matches = tuple(sorted(
                item.evidence_id for item in evidence
                if item.family in {"primary_observation", "calculated_metric"}
                and item.epistemic_status == "conditional"
                and in_scope(item)
            ))
            if len(matches) == 1:
                return self._requirement(
                    key, draft, entity, "supported_with_reservation", matches, (), (), _CONDITIONAL_RULE
                )
            return self._requirement(
                key, draft, entity, "not_assessed", (), matches, (), _CANDIDATE_ONLY_RULE
            )

        if draft.kind == "validated_value":
            linked = [
                item for item in evidence
                if item.linked_requirement_key == key and in_scope(item)
            ]
            blockers = tuple(sorted(
                item.evidence_id
                for item in linked
                if item.family == "missing_information"
                or item.verification_status == "needs_review"
                or item.epistemic_status != "confirmed"
                or item.authorized_financial_value is False
            ))
            has_typed_gap = any(
                item.family == "missing_information" and item.evidence_id in blockers for item in linked
            )
            has_non_authorized_candidate = any(
                item.family == "primary_observation"
                and item.evidence_id in blockers
                and item.authorized_financial_value is False
                for item in linked
            )
            if has_typed_gap and has_non_authorized_candidate:
                candidate_ids = tuple(sorted(
                    item.evidence_id
                    for item in linked
                    if item.family == "primary_observation"
                    and item.authorized_financial_value is False
                ))
                return self._requirement(
                    key, draft, entity, "blocked_by_gap", (), candidate_ids, blockers, _TYPED_GAP_RULE
                )
            return self._requirement(
                key, draft, entity, "not_assessed", (), tuple(item.evidence_id for item in linked),
                (), _CANDIDATE_ONLY_RULE
            )

        if draft.kind == "published_fact" and draft.concept_key is None:
            candidates = [
                item for item in evidence
                if item.family == "primary_observation" and in_scope(item)
            ]
            confirmed = [
                item for item in candidates
                if item.epistemic_status == "confirmed"
                and item.verification_status not in {"needs_review", "unconfirmed"}
                and item.unit_status != "unconfirmed"
                and item.authorized_financial_value is not False
            ]
            if len(candidates) == 1 and len(confirmed) == 1:
                return self._requirement(
                    key, draft, entity, "supported", (confirmed[0].evidence_id,), (), (), _UNIQUE_AMOUNT_RULE
                )
            candidate_ids = tuple(sorted(item.evidence_id for item in candidates))
            return self._requirement(
                key, draft, entity, "not_assessed", (), candidate_ids, (), _CANDIDATE_ONLY_RULE
            )

        if draft.kind == "metric" and draft.concept_key is not None:
            expected_codes = _REFERENCE_CLASSIFIER.get(draft.concept_key, frozenset({draft.concept_key}))
            matches = tuple(sorted(
                item.evidence_id for item in evidence
                if item.family in {"primary_observation", "calculated_metric"}
                and in_scope(item)
                and (item.concept_key == draft.concept_key or item.metric_code in expected_codes)
            ))
            if matches:
                statuses = [evidence_by_id[eid].epistemic_status for eid in matches]
                status = (
                    "supported"
                    if all(value == "confirmed" for value in statuses)
                    else "supported_with_reservation"
                )
                return self._requirement(
                    key, draft, entity, status, matches, (), (), _SUPPORTED_RULE
                )
            candidates = tuple(sorted(
                item.evidence_id for item in evidence
                if item.family in {"primary_observation", "calculated_metric"} and in_scope(item)
            ))
            return self._requirement(
                key, draft, entity, "not_assessed", (), candidates, (), _MISSING_CONCEPT_RULE
            )

        return self._requirement(key, draft, entity, "not_assessed", (), (), (), _CANDIDATE_ONLY_RULE)

    @staticmethod
    def _requirement(
        key: str,
        draft: _RequirementDraft,
        entity: str | None,
        status: str,
        supporting: tuple[str, ...],
        candidates: tuple[str, ...],
        blockers: tuple[str, ...],
        rule_id: str,
    ) -> QuestionRequirement:
        return QuestionRequirement(
            requirement_key=key,
            requirement_kind=draft.kind,
            concept_key=draft.concept_key,
            entity_id=entity,
            fiscal_years=draft.fiscal_years,
            source_type=draft.source_type,
            required=True,
            support_status=status,  # type: ignore[arg-type]
            supporting_evidence_ids=supporting,
            candidate_evidence_ids=candidates,
            blocking_reference_ids=blockers,
            support_rule_id=rule_id,
        )

    @staticmethod
    def _decide(
        decomposition_status: str,
        requirements: tuple[QuestionRequirement, ...],
        answerability_status: str,
    ) -> tuple[str, str, tuple[str, ...], bool]:
        if decomposition_status != "complete" or not requirements:
            return (
                "undetermined",
                "not_assessable",
                ("QCR-DECOMPOSITION-NOT-COMPLETE",),
                True,
            )

        required = [item for item in requirements if item.required]
        if not required:
            return ("undetermined", "not_assessable", ("QCR-NO-REQUIREMENTS",), True)
        safe_statuses = {"supported", "supported_with_reservation"}
        safe = [item for item in required if item.support_status in safe_statuses]
        has_reservation = any(item.support_status == "supported_with_reservation" for item in safe)
        human_review = (
            answerability_status == "not_answerable"
            or has_reservation
            or any(
                item.support_status in {"ambiguous", "not_assessed", "contradictory", "blocked_by_gap"}
                for item in required
            )
        )

        if safe:
            if len(safe) == len(required):
                coverage = "complete_with_reservation" if has_reservation else "complete"
                reason = "QCR-SAFE-CONTENT-COVERS-ALL-REQUIREMENTS"
            else:
                coverage = "partial"
                reason = "QCR-SAFE-SUBSET-AVAILABLE"
            # Le verdict global reste un contexte ; il n’autorise jamais l’abstention.
            return ("partial_response_preferred", coverage, (reason,), human_review)

        all_blocked = all(
            item.support_status == "blocked_by_gap" and bool(item.blocking_reference_ids)
            for item in required
        )
        if all_blocked:
            if answerability_status == "not_answerable":
                return (
                    "undetermined",
                    "not_assessable",
                    ("QCR-NOT_ANSWERABLE-USES-SYSTEM-PATH",),
                    True,
                )
            if answerability_status != "partially_answerable":
                return (
                    "undetermined",
                    "not_assessable",
                    ("QCR-COVERAGE-ANSWERABILITY-MISMATCH",),
                    True,
                )
            return (
                "abstention_authorized",
                "none",
                ("QCR-ALL-REQUIREMENTS-TYPED-BLOCKED",),
                True,
            )

        return ("undetermined", "not_assessable", ("QCR-REQUIREMENT-LINK-UNPROVEN",), True)
