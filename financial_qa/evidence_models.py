"""Modèles immuables pour l'ancrage des preuves et l'orchestration Q&A (Phase 4.4).

Sépare strictement les sources primaires (`primary_document`), les données
financières structurées (`financial_engine`) et les conclusions analytiques
(`analytical_finding`), tout en qualifiant chaque preuve selon cinq statuts
épistémiques (`confirmed`, `conditional`, `unconfirmed`, `contradictory`,
`absent_from_corpus`).
"""

from __future__ import annotations

from dataclasses import dataclass

# Sept catégories de questions.
QTYPE_FINANCIAL_METRIC = "financial_metric"
QTYPE_FINANCIAL_RATIO = "financial_ratio"
QTYPE_FINANCIAL_TREND = "financial_trend"
QTYPE_DOCUMENT_FACT = "document_fact"
QTYPE_ANALYTICAL_FINDING = "analytical_finding"
QTYPE_CROSS_SOURCE = "cross_source_analysis"
QTYPE_DATA_AVAILABILITY = "data_availability"

VALID_QUESTION_TYPES: tuple[str, ...] = (
    QTYPE_FINANCIAL_METRIC,
    QTYPE_FINANCIAL_RATIO,
    QTYPE_FINANCIAL_TREND,
    QTYPE_DOCUMENT_FACT,
    QTYPE_ANALYTICAL_FINDING,
    QTYPE_CROSS_SOURCE,
    QTYPE_DATA_AVAILABILITY,
)

# Cinq statuts épistémiques.
EPISTEMIC_CONFIRMED = "confirmed"
EPISTEMIC_CONDITIONAL = "conditional"
EPISTEMIC_UNCONFIRMED = "unconfirmed"
EPISTEMIC_CONTRADICTORY = "contradictory"
EPISTEMIC_ABSENT = "absent_from_corpus"

VALID_EPISTEMIC_STATUSES: tuple[str, ...] = (
    EPISTEMIC_CONFIRMED,
    EPISTEMIC_CONDITIONAL,
    EPISTEMIC_UNCONFIRMED,
    EPISTEMIC_CONTRADICTORY,
    EPISTEMIC_ABSENT,
)

# Trois verdicts de capacité de réponse.
ANSWERABILITY_FULL = "fully_answerable"
ANSWERABILITY_PARTIAL = "partially_answerable"
ANSWERABILITY_NONE = "not_answerable"

# Identifiants canoniques des sources routables
SRC_FINANCIAL_ENGINE = "financial_engine"
SRC_PRIMARY_DOCUMENT = "primary_document"
SRC_ANALYTICAL_FINDING = "analytical_finding"
SRC_VALIDATION_CHECKS = "validation_checks"


@dataclass(frozen=True)
class MetricConceptRef:
    """Référence canonique d'un concept financier vers les schémas Phase 2 / Phase 3.2."""

    concept_key: str
    label_fr: str
    kind: str  # Types de métrique : "observation", "calculated_metric" ou "composite".
    observation_codes: tuple[str, ...]
    calculated_codes: tuple[str, ...]
    statements: tuple[str, ...] = ()


@dataclass(frozen=True)
class ClassifiedIntent:
    """Résultat déterministe de la classification d'une question d'analyste."""

    question_type: str
    entity: str
    entity_status: str  # Résolution d’entité : "resolved", "assumed_single_entity_corpus" ou "out_of_corpus".
    fiscal_years: tuple[int, ...]
    out_of_scope_years: tuple[int, ...]
    requested_metrics: tuple[str, ...]
    requested_observation_codes: tuple[str, ...]
    requested_calculated_codes: tuple[str, ...]
    required_sources: tuple[str, ...]
    requires_calculation: bool
    requires_cross_source_analysis: bool
    classification_confidence: float
    unresolved_terms: tuple[str, ...]
    is_ambiguous: bool
    ambiguity_reasons: tuple[str, ...]
    is_causal_question: bool
    is_evaluative_claim: bool
    evaluative_claim_polarity: str  # Sens d’évolution : "improvement", "deterioration" ou chaîne vide.

    def to_dict(self) -> dict[str, object]:
        return {
            "question_type": self.question_type,
            "entity": self.entity,
            "entity_status": self.entity_status,
            "fiscal_years": list(self.fiscal_years),
            "out_of_scope_years": list(self.out_of_scope_years),
            "requested_metrics": list(self.requested_metrics),
            "requested_observation_codes": list(self.requested_observation_codes),
            "requested_calculated_codes": list(self.requested_calculated_codes),
            "required_sources": list(self.required_sources),
            "requires_calculation": self.requires_calculation,
            "requires_cross_source_analysis": self.requires_cross_source_analysis,
            "classification_confidence": self.classification_confidence,
            "unresolved_terms": list(self.unresolved_terms),
            "is_ambiguous": self.is_ambiguous,
            "ambiguity_reasons": list(self.ambiguity_reasons),
            "is_causal_question": self.is_causal_question,
            "is_evaluative_claim": self.is_evaluative_claim,
            "evaluative_claim_polarity": self.evaluative_claim_polarity,
        }


@dataclass(frozen=True)
class RoutingPlan:
    """Plan d'interrogation déterministe produit par le routeur de sources."""

    question_type: str
    consult_financial_observations: bool
    consult_financial_metrics: bool
    consult_financial_analysis: bool
    consult_validation_checks: bool
    consult_primary_documents: bool
    consult_analytical_findings: bool
    primary_top_k: int
    analytical_top_k: int
    target_fiscal_years: tuple[int, ...]
    include_comparative_years: bool
    primary_section_hints: tuple[str, ...]
    routing_rationale: tuple[str, ...]
    prohibitions: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "question_type": self.question_type,
            "consult_financial_observations": self.consult_financial_observations,
            "consult_financial_metrics": self.consult_financial_metrics,
            "consult_financial_analysis": self.consult_financial_analysis,
            "consult_validation_checks": self.consult_validation_checks,
            "consult_primary_documents": self.consult_primary_documents,
            "consult_analytical_findings": self.consult_analytical_findings,
            "primary_top_k": self.primary_top_k,
            "analytical_top_k": self.analytical_top_k,
            "target_fiscal_years": list(self.target_fiscal_years),
            "include_comparative_years": self.include_comparative_years,
            "primary_section_hints": list(self.primary_section_hints),
            "routing_rationale": list(self.routing_rationale),
            "prohibitions": list(self.prohibitions),
        }


@dataclass(frozen=True)
class SourceReference:
    """Référence de provenance normalisée et dédupliquée."""

    ref_id: str
    # Familles :
    # "primary_document", "structured_observation",
    # "financial_engine_metric", "analytical_finding".
    source_kind: str
    entity_id: str
    fiscal_year: int | None
    document: str
    page_number: int | None
    section: str
    reliability_level: str
    verification_status: str

    def to_dict(self) -> dict[str, object]:
        return {
            "ref_id": self.ref_id,
            "source_kind": self.source_kind,
            "entity_id": self.entity_id,
            "fiscal_year": self.fiscal_year,
            "document": self.document,
            "page_number": self.page_number,
            "section": self.section,
            "reliability_level": self.reliability_level,
            "verification_status": self.verification_status,
        }


@dataclass(frozen=True)
class EvidenceLanguageRecord:
    """Langue détectée d'une preuve, sans altérer son texte ou sa provenance."""

    evidence_id: str
    document: str
    page_number: int | None
    language: str
    confidence: float
    human_review_required: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "evidence_id": self.evidence_id,
            "document": self.document,
            "page_number": self.page_number,
            "language": self.language,
            "confidence": self.confidence,
            "human_review_required": self.human_review_required,
        }


@dataclass(frozen=True)
class ObservationEvidence:
    """Preuve issue de `filtisac_financial_data_clean.csv` avec provenance intégrale."""

    evidence_id: str
    source_kind: str
    entity_id: str
    fiscal_year: int
    statement: str
    metric_code: str
    reported_label: str
    raw_value: str
    amount_xof: str
    percentage_value: str
    per_share_xof: str
    unit_label: str
    missing_status: str
    is_primary_source: bool
    document: str
    page_number: int
    section: str
    reliability_level: str
    verification_status: str
    epistemic_status: str
    flagged_check_ids: tuple[str, ...]
    reservations: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "evidence_id": self.evidence_id,
            "source_kind": self.source_kind,
            "entity_id": self.entity_id,
            "fiscal_year": self.fiscal_year,
            "statement": self.statement,
            "metric_code": self.metric_code,
            "reported_label": self.reported_label,
            "raw_value": self.raw_value,
            "amount_xof": self.amount_xof,
            "percentage_value": self.percentage_value,
            "per_share_xof": self.per_share_xof,
            "unit_label": self.unit_label,
            "missing_status": self.missing_status,
            "is_primary_source": self.is_primary_source,
            "document": self.document,
            "page_number": self.page_number,
            "section": self.section,
            "reliability_level": self.reliability_level,
            "verification_status": self.verification_status,
            "epistemic_status": self.epistemic_status,
            "flagged_check_ids": list(self.flagged_check_ids),
            "reservations": list(self.reservations),
        }


@dataclass(frozen=True)
class MetricEvidence:
    """Preuve issue directement de `financial_engine` (`financial_metrics.csv`), sans recalcul."""

    metric_evidence_id: str
    source_kind: str
    entity_id: str
    category: str
    metric_code: str
    metric_label: str
    fiscal_year: int
    metric_value: str
    unit: str
    formula: str
    numerator_observation_ids: tuple[str, ...]
    denominator_observation_ids: tuple[str, ...]
    document: str
    page_number: int | None
    section: str
    reliability_level: str
    verification_status: str
    epistemic_status: str
    reservations: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "metric_evidence_id": self.metric_evidence_id,
            "source_kind": self.source_kind,
            "entity_id": self.entity_id,
            "category": self.category,
            "metric_code": self.metric_code,
            "metric_label": self.metric_label,
            "fiscal_year": self.fiscal_year,
            "metric_value": self.metric_value,
            "unit": self.unit,
            "formula": self.formula,
            "numerator_observation_ids": list(self.numerator_observation_ids),
            "denominator_observation_ids": list(self.denominator_observation_ids),
            "document": self.document,
            "page_number": self.page_number,
            "section": self.section,
            "reliability_level": self.reliability_level,
            "verification_status": self.verification_status,
            "epistemic_status": self.epistemic_status,
            "reservations": list(self.reservations),
        }


@dataclass(frozen=True)
class PassageEvidence:
    """Preuve documentaire issue exclusivement de l'index `primary_document`."""

    passage_id: str
    source_kind: str
    rank: int
    score: float
    entity_id: str
    fiscal_year: int | None
    covered_fiscal_years: tuple[int, ...]
    document: str
    document_id: str
    page_number: int | None
    section: str
    subsection: str
    content_type: str
    excerpt: str
    extraction_method: str
    needs_human_review: bool
    reliability_level: str
    verification_status: str
    epistemic_status: str
    linked_observation_ids: tuple[str, ...]
    sensitivity_flags: tuple[str, ...]
    reservations: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "passage_id": self.passage_id,
            "source_kind": self.source_kind,
            "rank": self.rank,
            "score": self.score,
            "entity_id": self.entity_id,
            "fiscal_year": self.fiscal_year,
            "covered_fiscal_years": list(self.covered_fiscal_years),
            "document": self.document,
            "document_id": self.document_id,
            "page_number": self.page_number,
            "section": self.section,
            "subsection": self.subsection,
            "content_type": self.content_type,
            "excerpt": self.excerpt,
            "extraction_method": self.extraction_method,
            "needs_human_review": self.needs_human_review,
            "reliability_level": self.reliability_level,
            "verification_status": self.verification_status,
            "epistemic_status": self.epistemic_status,
            "linked_observation_ids": list(self.linked_observation_ids),
            "sensitivity_flags": list(self.sensitivity_flags),
            "reservations": list(self.reservations),
        }


@dataclass(frozen=True)
class AnalyticalEvidence:
    """Constat analytique issu de `analytical_finding`, `validation_checks` ou `EntityAnalysis`."""

    finding_id: str
    source_kind: str  # toujours "analytical_finding"
    # Origines : "phase1_anomaly", "phase2_validation_check",
    # "phase2_1_investigation", "financial_engine_analysis".
    finding_origin: (
        str
    )
    entity_id: str
    fiscal_year: int | None
    covered_fiscal_years: tuple[int, ...]
    title: str
    summary: str
    document: str
    page_number: int | None
    section: str
    reliability_level: str
    verification_status: str
    epistemic_status: str
    related_observation_ids: tuple[str, ...]
    related_anomaly_ids: tuple[str, ...]
    sensitivity_flags: tuple[str, ...]
    reservations: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "finding_id": self.finding_id,
            "source_kind": self.source_kind,
            "finding_origin": self.finding_origin,
            "entity_id": self.entity_id,
            "fiscal_year": self.fiscal_year,
            "covered_fiscal_years": list(self.covered_fiscal_years),
            "title": self.title,
            "summary": self.summary,
            "document": self.document,
            "page_number": self.page_number,
            "section": self.section,
            "reliability_level": self.reliability_level,
            "verification_status": self.verification_status,
            "epistemic_status": self.epistemic_status,
            "related_observation_ids": list(self.related_observation_ids),
            "related_anomaly_ids": list(self.related_anomaly_ids),
            "sensitivity_flags": list(self.sensitivity_flags),
            "reservations": list(self.reservations),
        }


@dataclass(frozen=True)
class ContradictionRecord:
    """Contradiction ou divergence détectée entre sources, jamais corrigée silencieusement."""

    contradiction_id: str
    contradiction_type: str
    fiscal_year: int | None
    description: str
    source_a: str
    value_a: str
    source_b: str
    value_b: str
    difference: str
    epistemic_status: str
    # Résolutions : "unresolved_preserved",
    # "explained_arithmetically_unverified_cause", "refuted_by_data".
    resolution_status: str

    def to_dict(self) -> dict[str, object]:
        return {
            "contradiction_id": self.contradiction_id,
            "contradiction_type": self.contradiction_type,
            "fiscal_year": self.fiscal_year,
            "description": self.description,
            "source_a": self.source_a,
            "value_a": self.value_a,
            "source_b": self.source_b,
            "value_b": self.value_b,
            "difference": self.difference,
            "epistemic_status": self.epistemic_status,
            "resolution_status": self.resolution_status,
        }


@dataclass(frozen=True)
class MissingInformationRecord:
    """Lacune documentaire ou donnée absente du corpus identifiée explicitement."""

    gap_id: str
    gap_category: str
    fiscal_year: int | None
    description: str
    impact_on_answer: str
    required_additional_source: str
    epistemic_status: str  # Statuts possibles : "absent_from_corpus" ou "unconfirmed".

    def to_dict(self) -> dict[str, object]:
        return {
            "gap_id": self.gap_id,
            "gap_category": self.gap_category,
            "fiscal_year": self.fiscal_year,
            "description": self.description,
            "impact_on_answer": self.impact_on_answer,
            "required_additional_source": self.required_additional_source,
            "epistemic_status": self.epistemic_status,
        }


@dataclass(frozen=True)
class RetrievalBundle:
    """Résultats de recherche documentaire conservant la séparation des deux index."""

    primary_query_executed: bool
    primary_no_relevant_result: bool
    primary_abstention_reason: str
    primary_passages: tuple[PassageEvidence, ...]
    analytical_query_executed: bool
    analytical_no_relevant_result: bool
    analytical_abstention_reason: str
    analytical_passages: tuple[AnalyticalEvidence, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "primary_query_executed": self.primary_query_executed,
            "primary_no_relevant_result": self.primary_no_relevant_result,
            "primary_abstention_reason": self.primary_abstention_reason,
            "primary_passages": [p.to_dict() for p in self.primary_passages],
            "analytical_query_executed": self.analytical_query_executed,
            "analytical_no_relevant_result": self.analytical_no_relevant_result,
            "analytical_abstention_reason": self.analytical_abstention_reason,
            "analytical_passages": [a.to_dict() for a in self.analytical_passages],
        }


@dataclass(frozen=True)
class EvidencePackage:
    """Dossier complet de preuves vérifiables produit par la Phase 4.4 (zéro LLM)."""

    question_id: str
    original_question: str
    classified_intent: ClassifiedIntent
    routing_plan: RoutingPlan
    retrieval_results: RetrievalBundle
    financial_observations: tuple[ObservationEvidence, ...]
    calculated_metrics: tuple[MetricEvidence, ...]
    analytical_findings: tuple[AnalyticalEvidence, ...]
    source_references: tuple[SourceReference, ...]
    sensitivity_flags: tuple[str, ...]
    contradictions: tuple[ContradictionRecord, ...]
    missing_information: tuple[MissingInformationRecord, ...]
    answerability_status: str
    answerability_justification: str
    epistemic_summary: dict[str, int]
    non_asserted_claims: tuple[str, ...]
    question_language: str = "unknown"
    question_language_confidence: float = 0.0
    response_language: str = ""
    evidence_languages: tuple[EvidenceLanguageRecord, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "question_id": self.question_id,
            "original_question": self.original_question,
            "classified_intent": self.classified_intent.to_dict(),
            "routing_plan": self.routing_plan.to_dict(),
            "retrieval_results": self.retrieval_results.to_dict(),
            "financial_observations": [o.to_dict() for o in self.financial_observations],
            "calculated_metrics": [m.to_dict() for m in self.calculated_metrics],
            "analytical_findings": [f.to_dict() for f in self.analytical_findings],
            "source_references": [s.to_dict() for s in self.source_references],
            "sensitivity_flags": list(self.sensitivity_flags),
            "contradictions": [c.to_dict() for c in self.contradictions],
            "missing_information": [g.to_dict() for g in self.missing_information],
            "answerability_status": self.answerability_status,
            "answerability_justification": self.answerability_justification,
            "epistemic_summary": dict(self.epistemic_summary),
            "non_asserted_claims": list(self.non_asserted_claims),
            "question_language": self.question_language,
            "question_language_confidence": self.question_language_confidence,
            "response_language": self.response_language,
            "evidence_languages": [language.to_dict() for language in self.evidence_languages],
        }
