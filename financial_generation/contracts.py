"""Immutable, provider-neutral contracts for controlled financial generation.

This module adapts the existing Financial QA vocabulary. It does not change
``EvidencePackage`` or build prompts/context from repository files.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Literal

from financial_qa.evidence_models import (
    ANSWERABILITY_FULL,
    ANSWERABILITY_NONE,
    ANSWERABILITY_PARTIAL,
    VALID_EPISTEMIC_STATUSES,
    VALID_QUESTION_TYPES,
)

CONTRACT_VERSION = "vantiq-financial-generation-1.0.0"

type ClaimType = Literal[
    "published_fact",
    "calculated_metric",
    "analytical_finding",
    "interpretation",
    "hypothesis",
    "limitation",
]
ALLOWED_CLAIM_TYPES: tuple[str, ...] = (
    "published_fact",
    "calculated_metric",
    "analytical_finding",
    "interpretation",
    "hypothesis",
    "limitation",
)

type LanguageCode = Literal["fr", "en", "mixed", "unknown"]
type ResponseLanguage = Literal["fr", "en"]
type AnswerabilityStatus = Literal[
    "fully_answerable",
    "partially_answerable",
    "not_answerable",
]
type EvidenceKind = Literal[
    "published_fact",
    "calculated_metric",
    "analytical_finding",
    "missing_information",
    "contradiction",
]
type FinancialValueKind = Literal["amount", "percentage", "per_share", "metric_value"]
type AllowedNumberKind = Literal["fiscal_year", "page_number", "count"]

_REFERENCE_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$")


def _require_text(name: str, value: str, *, allow_empty: bool = False) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{name} doit être une chaîne.")
    if not allow_empty and not value.strip():
        raise ValueError(f"{name} ne peut pas être vide.")


def _require_tuple(name: str, value: tuple[object, ...]) -> None:
    if not isinstance(value, tuple):
        raise TypeError(f"{name} doit être un tuple immuable.")


def _require_reference_id(name: str, value: str) -> None:
    _require_text(name, value)
    if not _REFERENCE_ID_RE.fullmatch(value):
        raise ValueError(f"{name} contient un format d'identifiant invalide.")


@dataclass(frozen=True)
class DocumentLanguage:
    """Langue connue au niveau du document; distincte de la langue d'une preuve."""

    document_id: str
    language: LanguageCode
    confidence: float | None = None
    human_review_required: bool = True

    def __post_init__(self) -> None:
        _require_text("document_id", self.document_id)
        if self.language not in ("fr", "en", "mixed", "unknown"):
            raise ValueError("language doit valoir fr, en, mixed ou unknown.")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("confidence doit être entre 0 et 1.")


@dataclass(frozen=True)
class EvidenceLanguage:
    """Langue d'un passage ou d'une observation de preuve."""

    evidence_id: str
    language: LanguageCode
    confidence: float | None = None
    human_review_required: bool = True

    def __post_init__(self) -> None:
        _require_reference_id("evidence_id", self.evidence_id)
        if self.language not in ("fr", "en", "mixed", "unknown"):
            raise ValueError("language doit valoir fr, en, mixed ou unknown.")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("confidence doit être entre 0 et 1.")


@dataclass(frozen=True)
class EvidenceReference:
    """Autorisation et provenance d'une preuve fournie au futur générateur.

    ``source_text`` est conservé comme donnée non fiable. Ce contrat ne transforme
    pas le texte et ne constitue pas une citation finale.
    """

    evidence_id: str
    evidence_kind: EvidenceKind
    source_text: str
    language: LanguageCode
    epistemic_status: str
    document_id: str = ""
    document_name: str = ""
    page_number: int | None = None
    section: str = ""
    untrusted_content: bool = True
    source_kind: str = ""
    entity_id: str = ""
    fiscal_year: int | None = None
    reliability_level: str = ""
    verification_status: str = ""
    extraction_method: str = ""
    extraction_confidence: float | None = None
    source_observation_ids: tuple[str, ...] = ()
    source_metric_id: str = ""
    period_role: str = ""
    reservations: tuple[str, ...] = ()
    unit_label: str = ""
    currency: str = ""
    scale_to_xof: int | None = None
    metric_code: str = ""
    relevance_rank: int | None = None
    source_document_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_reference_id("evidence_id", self.evidence_id)
        _require_text("source_text", self.source_text, allow_empty=True)
        _require_text("document_id", self.document_id, allow_empty=True)
        _require_text("document_name", self.document_name, allow_empty=True)
        _require_text("section", self.section, allow_empty=True)
        for field_name in (
            "source_kind",
            "entity_id",
            "reliability_level",
            "verification_status",
            "extraction_method",
            "source_metric_id",
            "period_role",
            "unit_label",
            "currency",
            "metric_code",
        ):
            _require_text(field_name, getattr(self, field_name), allow_empty=True)
        if self.evidence_kind not in (
            "published_fact",
            "calculated_metric",
            "analytical_finding",
            "missing_information",
            "contradiction",
        ):
            raise ValueError("evidence_kind non autorisé.")
        if self.language not in ("fr", "en", "mixed", "unknown"):
            raise ValueError("language doit valoir fr, en, mixed ou unknown.")
        if self.epistemic_status not in VALID_EPISTEMIC_STATUSES:
            raise ValueError("epistemic_status n'appartient pas au vocabulaire Financial QA.")
        if self.page_number is not None and (not isinstance(self.page_number, int) or self.page_number < 1):
            raise ValueError("page_number doit être un entier positif ou None.")
        if self.fiscal_year is not None and (not isinstance(self.fiscal_year, int) or self.fiscal_year < 1):
            raise ValueError("fiscal_year doit être un entier positif ou None.")
        if self.extraction_confidence is not None and not 0 <= self.extraction_confidence <= 1:
            raise ValueError("extraction_confidence doit être entre 0 et 1.")
        if self.scale_to_xof is not None and (not isinstance(self.scale_to_xof, int) or self.scale_to_xof < 1):
            raise ValueError("scale_to_xof doit être un entier positif ou None.")
        if self.relevance_rank is not None and (not isinstance(self.relevance_rank, int) or self.relevance_rank < 0):
            raise ValueError("relevance_rank doit être un entier positif ou None.")
        _require_tuple("source_observation_ids", self.source_observation_ids)
        _require_tuple("reservations", self.reservations)
        _require_tuple("source_document_ids", self.source_document_ids)
        for observation_id in self.source_observation_ids:
            _require_reference_id("source_observation_id", observation_id)
        for reservation in self.reservations:
            _require_text("reservation", reservation, allow_empty=True)
        for source_document_id in self.source_document_ids:
            _require_text("source_document_id", source_document_id)
        if self.untrusted_content is not True:
            raise ValueError("Le contenu source doit toujours être marqué non fiable.")


@dataclass(frozen=True)
class FinancialValueReference:
    """Valeur financière exacte autorisée, référencée par un jeton opaque."""

    value_ref: str
    evidence_id: str
    value_kind: FinancialValueKind
    exact_value: str
    unit: str = ""
    currency: str = ""
    original_value: str = ""
    normalized_value: str = ""
    scale_to_xof: int | None = None
    fiscal_year: int | None = None
    period_role: str = ""
    source_observation_ids: tuple[str, ...] = ()
    verification_status: str = ""
    epistemic_status: str = ""
    source_document: str = ""
    page_number: int | None = None
    value_origin: str = ""
    condition_status: str = ""
    metric_code: str = ""

    def __post_init__(self) -> None:
        _require_reference_id("value_ref", self.value_ref)
        _require_reference_id("evidence_id", self.evidence_id)
        _require_text("exact_value", self.exact_value)
        _require_text("unit", self.unit, allow_empty=True)
        _require_text("currency", self.currency, allow_empty=True)
        _require_text("original_value", self.original_value, allow_empty=True)
        for field_name in (
            "normalized_value",
            "period_role",
            "verification_status",
            "epistemic_status",
            "source_document",
            "value_origin",
            "condition_status",
            "metric_code",
        ):
            _require_text(field_name, getattr(self, field_name), allow_empty=True)
        if self.value_kind not in ("amount", "percentage", "per_share", "metric_value"):
            raise ValueError("value_kind non autorisé.")
        if self.scale_to_xof is not None and (not isinstance(self.scale_to_xof, int) or self.scale_to_xof < 1):
            raise ValueError("scale_to_xof doit être un entier positif ou None.")
        if self.fiscal_year is not None and (not isinstance(self.fiscal_year, int) or self.fiscal_year < 1):
            raise ValueError("fiscal_year doit être un entier positif ou None.")
        if self.page_number is not None and (not isinstance(self.page_number, int) or self.page_number < 1):
            raise ValueError("page_number doit être un entier positif ou None.")
        _require_tuple("source_observation_ids", self.source_observation_ids)
        for observation_id in self.source_observation_ids:
            _require_reference_id("source_observation_id", observation_id)


@dataclass(frozen=True)
class AllowedNumericLiteral:
    """Nombre non financier explicitement autorisé, comme une année ou une page."""

    value: str
    kind: AllowedNumberKind

    def __post_init__(self) -> None:
        _require_text("value", self.value)
        if self.kind not in ("fiscal_year", "page_number", "count"):
            raise ValueError("Seules les années, pages et quantités non financières sont admises ici.")
        if not re.fullmatch(r"\d{1,9}", self.value):
            raise ValueError("AllowedNumericLiteral.value doit être un entier décimal simple.")


@dataclass(frozen=True)
class FinancialContext:
    """Contexte explicitement autorisé pour une requête de génération."""

    request_id: str
    original_question: str
    question_language: LanguageCode
    document_languages: tuple[DocumentLanguage, ...]
    evidence_languages: tuple[EvidenceLanguage, ...]
    response_language: ResponseLanguage
    question_category: str
    answerability_status: AnswerabilityStatus
    evidence_references: tuple[EvidenceReference, ...]
    metric_reference_ids: tuple[str, ...] = ()
    value_references: tuple[FinancialValueReference, ...] = ()
    allowed_nonfinancial_numbers: tuple[AllowedNumericLiteral, ...] = ()
    missing_information_ids: tuple[str, ...] = ()
    contradiction_ids: tuple[str, ...] = ()
    abstention_reason: str = ""
    answerability_explanation: str = ""
    non_asserted_claims: tuple[str, ...] = ()
    sensitivity_flags: tuple[str, ...] = ()
    epistemic_summary: tuple[tuple[str, int], ...] = ()
    excluded_evidence_ids: tuple[str, ...] = ()
    coverage_warnings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_text("request_id", self.request_id)
        _require_text("original_question", self.original_question)
        _require_text("question_category", self.question_category)
        _require_text("abstention_reason", self.abstention_reason, allow_empty=True)
        _require_text("answerability_explanation", self.answerability_explanation, allow_empty=True)
        if self.question_language not in ("fr", "en", "mixed", "unknown"):
            raise ValueError("question_language doit valoir fr, en, mixed ou unknown.")
        if self.response_language not in ("fr", "en"):
            raise ValueError("response_language doit valoir fr ou en.")
        if self.question_category not in VALID_QUESTION_TYPES:
            raise ValueError("question_category doit correspondre à un type Financial QA connu.")
        if self.answerability_status not in (
            ANSWERABILITY_FULL,
            ANSWERABILITY_PARTIAL,
            ANSWERABILITY_NONE,
        ):
            raise ValueError("answerability_status n'appartient pas au vocabulaire Financial QA.")

        tuple_fields = (
            "document_languages",
            "evidence_languages",
            "evidence_references",
            "metric_reference_ids",
            "value_references",
            "allowed_nonfinancial_numbers",
            "missing_information_ids",
            "contradiction_ids",
            "non_asserted_claims",
            "sensitivity_flags",
            "epistemic_summary",
            "excluded_evidence_ids",
            "coverage_warnings",
        )
        for field_name in tuple_fields:
            _require_tuple(field_name, getattr(self, field_name))
        for note in (*self.non_asserted_claims, *self.coverage_warnings):
            _require_text("context_note", note, allow_empty=True)
        for flag in self.sensitivity_flags:
            _require_text("sensitivity_flag", flag)
        summary_keys: set[str] = set()
        for key, count in self.epistemic_summary:
            _require_text("epistemic_summary key", key)
            if key in summary_keys or not isinstance(count, int) or count < 0:
                raise ValueError(
                    "epistemic_summary doit contenir des clés uniques et des comptes entiers non négatifs."
                )
            summary_keys.add(key)
        for evidence_id in self.excluded_evidence_ids:
            _require_reference_id("excluded_evidence_id", evidence_id)

        evidence_ids = [e.evidence_id for e in self.evidence_references]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("Les evidence_id doivent être uniques dans un FinancialContext.")
        evidence_by_id = {e.evidence_id: e for e in self.evidence_references}

        document_ids = [item.document_id for item in self.document_languages]
        if len(document_ids) != len(set(document_ids)):
            raise ValueError("Les document_id de document_languages doivent être uniques.")
        for evidence in self.evidence_references:
            linked_documents = set(evidence.source_document_ids)
            if evidence.document_id:
                linked_documents.add(evidence.document_id)
            if not linked_documents.issubset(document_ids):
                raise ValueError(
                    "La langue du document source doit être déclarée dans document_languages pour chaque lien."
                )

        evidence_language_by_id = {item.evidence_id: item.language for item in self.evidence_languages}
        if len(evidence_language_by_id) != len(self.evidence_languages):
            raise ValueError("Les langues de preuves doivent avoir des evidence_id uniques.")
        for evidence in self.evidence_references:
            if evidence_language_by_id.get(evidence.evidence_id) != evidence.language:
                raise ValueError("Chaque langue de preuve doit correspondre à sa référence EvidenceReference.")
        if set(evidence_language_by_id) != set(evidence_ids):
            raise ValueError("FinancialContext doit déclarer la langue de chaque preuve autorisée.")

        metric_ids = set(self.metric_reference_ids)
        if len(metric_ids) != len(self.metric_reference_ids):
            raise ValueError("metric_reference_ids ne peut contenir de doublons.")
        if not metric_ids.issubset(evidence_ids):
            raise ValueError("Chaque référence métrique doit pointer vers une preuve autorisée.")
        for metric_id in metric_ids:
            if evidence_by_id[metric_id].evidence_kind != "calculated_metric":
                raise ValueError("Une référence métrique doit viser une preuve calculated_metric.")

        value_ids = [item.value_ref for item in self.value_references]
        if len(value_ids) != len(set(value_ids)):
            raise ValueError("Les value_ref doivent être uniques dans un FinancialContext.")
        for item in self.value_references:
            if item.evidence_id not in evidence_by_id:
                raise ValueError("Chaque valeur autorisée doit pointer vers une preuve connue.")

        for refs_name in ("missing_information_ids", "contradiction_ids"):
            refs = getattr(self, refs_name)
            if len(refs) != len(set(refs)):
                raise ValueError(f"{refs_name} ne peut contenir de doublons.")
            if not set(refs).issubset(evidence_ids):
                raise ValueError(f"Tous les {refs_name} doivent pointer vers des preuves autorisées.")
            expected_kind = "missing_information" if refs_name == "missing_information_ids" else "contradiction"
            if any(evidence_by_id[reference_id].evidence_kind != expected_kind for reference_id in refs):
                raise ValueError(f"Les références de {refs_name} doivent avoir le type {expected_kind}.")

    @property
    def allowed_evidence_ids(self) -> frozenset[str]:
        """IDs de preuve explicitement transmis avec ce contexte."""
        return frozenset(e.evidence_id for e in self.evidence_references)

    @property
    def allowed_value_refs(self) -> frozenset[str]:
        return frozenset(value.value_ref for value in self.value_references)


@dataclass(frozen=True)
class GeneratedClaim:
    """Affirmation proposée; les valeurs financières utilisent des jetons contrôlés."""

    claim_id: str
    claim_type: ClaimType
    content: str
    evidence_ids: tuple[str, ...]
    value_reference_ids: tuple[str, ...] = ()
    metric_reference_id: str | None = None

    def __post_init__(self) -> None:
        _require_reference_id("claim_id", self.claim_id)
        _require_text("content", self.content)
        if self.claim_type not in ALLOWED_CLAIM_TYPES:
            raise ValueError("claim_type non autorisé.")
        _require_tuple("evidence_ids", self.evidence_ids)
        _require_tuple("value_reference_ids", self.value_reference_ids)
        if not self.evidence_ids:
            raise ValueError("Chaque affirmation doit référencer au moins une preuve.")
        for evidence_id in self.evidence_ids:
            _require_reference_id("evidence_id", evidence_id)
        for value_ref in self.value_reference_ids:
            _require_reference_id("value_reference_id", value_ref)
        if self.metric_reference_id is not None:
            _require_reference_id("metric_reference_id", self.metric_reference_id)
        if self.claim_type == "calculated_metric" and self.metric_reference_id is None:
            raise ValueError("Une claim calculated_metric doit référencer une métrique existante.")


@dataclass(frozen=True)
class GenerationDraft:
    """Brouillon structuré d'un fournisseur, sans citations finales."""

    answer: str
    response_language: ResponseLanguage
    claims: tuple[GeneratedClaim, ...]
    uncertainties: tuple[str, ...] = ()
    contradictions: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    abstention_reason: str = ""

    def __post_init__(self) -> None:
        _require_text("answer", self.answer, allow_empty=True)
        _require_text("abstention_reason", self.abstention_reason, allow_empty=True)
        if self.response_language not in ("fr", "en"):
            raise ValueError("response_language doit valoir fr ou en.")
        for field_name in ("claims", "uncertainties", "contradictions", "limitations"):
            _require_tuple(field_name, getattr(self, field_name))
        claim_ids = [claim.claim_id for claim in self.claims]
        if len(claim_ids) != len(set(claim_ids)):
            raise ValueError("Les claim_id doivent être uniques.")
        for field_name in ("uncertainties", "contradictions", "limitations"):
            for reference_id in getattr(self, field_name):
                _require_reference_id(f"{field_name} ID", reference_id)


@dataclass(frozen=True)
class ProviderConfig:
    """Paramètres bornés d'un appel; aucun secret ou SDK n'est stocké ici."""

    provider_id: str
    model_id: str
    temperature: float = 0.0
    max_output_tokens: int = 512
    timeout_seconds: float = 30.0
    max_retries: int = 0
    contract_version: str = CONTRACT_VERSION

    def __post_init__(self) -> None:
        _require_text("provider_id", self.provider_id)
        _require_text("model_id", self.model_id)
        _require_text("contract_version", self.contract_version)
        if not isinstance(self.temperature, (int, float)) or not math.isfinite(self.temperature):
            raise ValueError("temperature doit être un nombre fini.")
        if not 0 <= self.temperature <= 2:
            raise ValueError("temperature doit être comprise entre 0 et 2.")
        if not isinstance(self.max_output_tokens, int) or self.max_output_tokens < 1:
            raise ValueError("max_output_tokens doit être un entier positif.")
        if not isinstance(self.timeout_seconds, (int, float)) or not math.isfinite(self.timeout_seconds):
            raise ValueError("timeout_seconds doit être un nombre fini.")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds doit être positif.")
        if not isinstance(self.max_retries, int) or not 0 <= self.max_retries <= 5:
            raise ValueError("max_retries doit être compris entre 0 et 5.")


@dataclass(frozen=True)
class ProviderRequest:
    """Entrée provider; instructions système et contexte documentaire restent séparés."""

    request_id: str
    system_instructions: str
    context: FinancialContext
    config: ProviderConfig

    def __post_init__(self) -> None:
        _require_text("request_id", self.request_id)
        _require_text("system_instructions", self.system_instructions)
        if self.request_id != self.context.request_id:
            raise ValueError("request_id doit correspondre au FinancialContext.")


@dataclass(frozen=True)
class ProviderResponse:
    """Réponse normalisée d'un provider; usage et durée sont facultatifs."""

    request_id: str
    provider_id: str
    model_id: str
    draft: GenerationDraft
    duration_ms: float = 0.0
    input_tokens: int | None = None
    output_tokens: int | None = None
    load_duration_ms: float | None = None
    attempt_count: int = 1
    response_count: int = 1
    rejected_response_count: int = 0
    provider_elapsed_ms: float | None = None
    done_reason: str | None = None
    request_bytes: int | None = None
    system_prompt_bytes: int | None = None
    context_payload_bytes: int | None = None
    schema_bytes: int | None = None
    estimated_input_tokens: int | None = None
    input_token_budget: int | None = None
    output_token_reserve: int | None = None
    budget_estimate_method: str = ""

    def __post_init__(self) -> None:
        _require_text("request_id", self.request_id)
        _require_text("provider_id", self.provider_id)
        _require_text("model_id", self.model_id)
        if not math.isfinite(self.duration_ms) or self.duration_ms < 0:
            raise ValueError("duration_ms doit être fini et positif ou nul.")
        for field_name in ("input_tokens", "output_tokens"):
            value = getattr(self, field_name)
            if value is not None and (not isinstance(value, int) or value < 0):
                raise ValueError(f"{field_name} doit être un entier positif ou None.")
        if self.load_duration_ms is not None and (
            not math.isfinite(self.load_duration_ms) or self.load_duration_ms < 0
        ):
            raise ValueError("load_duration_ms doit être fini et positif ou nul.")
        if min(self.attempt_count, self.response_count, self.rejected_response_count) < 0:
            raise ValueError("Les compteurs provider doivent être positifs ou nuls.")
        if self.response_count > self.attempt_count or self.rejected_response_count > self.response_count:
            raise ValueError("Les compteurs provider doivent être cohérents.")
        if self.provider_elapsed_ms is not None and (
            not math.isfinite(self.provider_elapsed_ms) or self.provider_elapsed_ms < 0
        ):
            raise ValueError("provider_elapsed_ms doit être fini et positif ou nul.")
        if self.done_reason is not None and not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", self.done_reason):
            raise ValueError("done_reason doit être une métadonnée courte et sûre.")
        for field_name in (
            "request_bytes",
            "system_prompt_bytes",
            "context_payload_bytes",
            "schema_bytes",
            "estimated_input_tokens",
            "input_token_budget",
            "output_token_reserve",
        ):
            value = getattr(self, field_name)
            if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
                raise ValueError(f"{field_name} doit être un entier positif ou None.")
        if self.budget_estimate_method and not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", self.budget_estimate_method):
            raise ValueError("budget_estimate_method doit être un identifiant technique court.")
