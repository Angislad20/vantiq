"""Isolated immutable contracts for the QuestionCoverage prototype.

These contracts do not alter Financial QA V1 or the generation contracts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from financial_qa.evidence_models import ClassifiedIntent

DecompositionStatus = Literal["complete", "incomplete", "ambiguous", "unsupported"]
RequirementSupportStatus = Literal[
    "supported",
    "supported_with_reservation",
    "contradictory",
    "blocked_by_gap",
    "unsupported",
    "ambiguous",
    "not_assessed",
]
CoverageEligibility = Literal["partial_response_preferred", "abstention_authorized", "undetermined"]
ResponseCoverage = Literal["complete", "complete_with_reservation", "partial", "none", "not_assessable"]
EvidenceFamily = Literal[
    "primary_observation",
    "calculated_metric",
    "primary_passage",
    "analytical_finding",
    "missing_information",
    "contradiction",
]

REFERENCE_ID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$")
FINGERPRINT_PATTERN = re.compile(r"^[a-f0-9]{64}$")


def _validate_id(name: str, value: str) -> None:
    if not isinstance(value, str) or not REFERENCE_ID_PATTERN.fullmatch(value):
        raise ValueError(f"{name} must be a valid reference identifier.")


def _validate_ids(name: str, values: tuple[str, ...]) -> None:
    if not isinstance(values, tuple):
        raise TypeError(f"{name} must be an immutable tuple.")
    if len(values) != len(set(values)):
        raise ValueError(f"{name} cannot contain duplicate identifiers.")
    for value in values:
        _validate_id(name, value)


@dataclass(frozen=True, slots=True)
class StructuredQuestion:
    """Request input. The intent is optional and remains the existing V1 classifier output."""

    request_id: str
    text: str
    language: Literal["fr", "en", "mixed", "unknown"] = "unknown"
    entity_id: str | None = None
    fiscal_years: tuple[int, ...] = ()
    classified_intent: ClassifiedIntent | None = None

    def __post_init__(self) -> None:
        _validate_id("request_id", self.request_id)
        if not isinstance(self.text, str) or not self.text.strip():
            raise ValueError("text must be a non-empty question.")
        if self.language not in ("fr", "en", "mixed", "unknown"):
            raise ValueError("language is outside the supported vocabulary.")
        if self.entity_id is not None:
            _validate_id("entity_id", self.entity_id)
        if not isinstance(self.fiscal_years, tuple):
            raise TypeError("fiscal_years must be an immutable tuple.")
        if len(self.fiscal_years) != len(set(self.fiscal_years)):
            raise ValueError("fiscal_years cannot contain duplicates.")
        if any(type(year) is not int or not 1900 <= year <= 2100 for year in self.fiscal_years):
            raise ValueError("fiscal_years contains an invalid year.")
        if self.classified_intent is not None and not isinstance(self.classified_intent, ClassifiedIntent):
            raise TypeError("classified_intent must use the existing ClassifiedIntent contract.")


@dataclass(frozen=True, slots=True)
class CoverageEvidence:
    """Evidence metadata used by coverage rules; it deliberately carries no financial value or raw text."""

    evidence_id: str
    family: EvidenceFamily
    entity_id: str | None
    fiscal_years: tuple[int, ...]
    source_type: str | None
    epistemic_status: str
    verification_status: str
    concept_key: str | None = None
    metric_code: str | None = None
    linked_requirement_key: str | None = None
    extraction_method: str | None = None
    unit_status: str | None = None
    authorized_financial_value: bool | None = None
    related_evidence_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _validate_id("evidence_id", self.evidence_id)
        if self.family not in (
            "primary_observation",
            "calculated_metric",
            "primary_passage",
            "analytical_finding",
            "missing_information",
            "contradiction",
        ):
            raise ValueError("family is outside the supported vocabulary.")
        if self.entity_id is not None:
            _validate_id("entity_id", self.entity_id)
        if not isinstance(self.fiscal_years, tuple):
            raise TypeError("fiscal_years must be an immutable tuple.")
        if len(self.fiscal_years) != len(set(self.fiscal_years)):
            raise ValueError("fiscal_years cannot contain duplicates.")
        if any(type(year) is not int or not 1900 <= year <= 2100 for year in self.fiscal_years):
            raise ValueError("fiscal_years contains an invalid year.")
        for field_name in ("epistemic_status", "verification_status"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field_name} must be non-empty.")
        for field_name in ("concept_key", "metric_code", "linked_requirement_key"):
            value = getattr(self, field_name)
            if value is not None:
                _validate_id(field_name, value)
        _validate_ids("related_evidence_ids", self.related_evidence_ids)
        if self.authorized_financial_value is not None and type(self.authorized_financial_value) is not bool:
            raise ValueError("authorized_financial_value must be boolean or absent.")


@dataclass(frozen=True, slots=True)
class CoverageEvidencePackage:
    """Non-sensitive evidence view; adapters may build it from a synthetic EvidencePackage."""

    request_id: str
    entity_id: str | None
    answerability_status: Literal["fully_answerable", "partially_answerable", "not_answerable"]
    evidence: tuple[CoverageEvidence, ...]

    def __post_init__(self) -> None:
        _validate_id("request_id", self.request_id)
        if self.entity_id is not None:
            _validate_id("entity_id", self.entity_id)
        if self.answerability_status not in ("fully_answerable", "partially_answerable", "not_answerable"):
            raise ValueError("answerability_status is outside the Financial QA vocabulary.")
        if not isinstance(self.evidence, tuple):
            raise TypeError("evidence must be an immutable tuple.")
        if any(not isinstance(item, CoverageEvidence) for item in self.evidence):
            raise TypeError("evidence must contain only CoverageEvidence items.")
        ids = [item.evidence_id for item in self.evidence]
        if len(ids) != len(set(ids)):
            raise ValueError("evidence IDs in one package must be unique.")
        evidence_ids = set(ids)
        for item in self.evidence:
            missing_related = set(item.related_evidence_ids) - evidence_ids
            if missing_related:
                raise ValueError("related_evidence_ids contains an ID outside this package.")


@dataclass(frozen=True, slots=True)
class QuestionRequirement:
    """One deterministic atom of a request and its evidence assessment."""

    requirement_key: str
    requirement_kind: str
    concept_key: str | None
    entity_id: str | None
    fiscal_years: tuple[int, ...]
    source_type: str | None
    required: bool
    support_status: RequirementSupportStatus
    supporting_evidence_ids: tuple[str, ...]
    candidate_evidence_ids: tuple[str, ...]
    blocking_reference_ids: tuple[str, ...]
    support_rule_id: str

    def __post_init__(self) -> None:
        _validate_id("requirement_key", self.requirement_key)
        _validate_id("requirement_kind", self.requirement_kind)
        if self.concept_key is not None:
            _validate_id("concept_key", self.concept_key)
        if self.entity_id is not None:
            _validate_id("entity_id", self.entity_id)
        if not isinstance(self.fiscal_years, tuple):
            raise TypeError("fiscal_years must be an immutable tuple.")
        if len(self.fiscal_years) != len(set(self.fiscal_years)):
            raise ValueError("fiscal_years cannot contain duplicates.")
        if any(type(year) is not int or not 1900 <= year <= 2100 for year in self.fiscal_years):
            raise ValueError("fiscal_years contains an invalid year.")
        if self.support_status not in (
            "supported",
            "supported_with_reservation",
            "contradictory",
            "blocked_by_gap",
            "unsupported",
            "ambiguous",
            "not_assessed",
        ):
            raise ValueError("support_status is outside the supported vocabulary.")
        if type(self.required) is not bool:
            raise TypeError("required must be boolean.")
        for name in ("supporting_evidence_ids", "candidate_evidence_ids", "blocking_reference_ids"):
            _validate_ids(name, getattr(self, name))
        _validate_id("support_rule_id", self.support_rule_id)
        if not self.support_rule_id.startswith("QCR-"):
            raise ValueError("support_rule_id must name a QuestionCoverage rule.")


@dataclass(frozen=True, slots=True)
class QuestionCoverage:
    """Deterministic coverage result, separate from global Financial QA answerability."""

    request_id: str
    question_fingerprint: str
    decomposition_rule_set_version: str
    decomposition_status: DecompositionStatus
    requirements: tuple[QuestionRequirement, ...]
    eligibility: CoverageEligibility
    response_coverage: ResponseCoverage
    reason_codes: tuple[str, ...]
    human_review_required: bool

    def __post_init__(self) -> None:
        _validate_id("request_id", self.request_id)
        if not FINGERPRINT_PATTERN.fullmatch(self.question_fingerprint):
            raise ValueError("question_fingerprint must be a lowercase SHA-256 digest.")
        _validate_id("decomposition_rule_set_version", self.decomposition_rule_set_version)
        if self.decomposition_status not in ("complete", "incomplete", "ambiguous", "unsupported"):
            raise ValueError("decomposition_status is outside the supported vocabulary.")
        if self.eligibility not in (
            "partial_response_preferred",
            "abstention_authorized",
            "undetermined",
        ):
            raise ValueError("eligibility is outside the supported vocabulary.")
        if self.response_coverage not in (
            "complete",
            "complete_with_reservation",
            "partial",
            "none",
            "not_assessable",
        ):
            raise ValueError("response_coverage is outside the supported vocabulary.")
        if not isinstance(self.requirements, tuple) or any(
            not isinstance(item, QuestionRequirement) for item in self.requirements
        ):
            raise TypeError("requirements must be an immutable tuple of QuestionRequirement.")
        keys = [item.requirement_key for item in self.requirements]
        if len(keys) != len(set(keys)):
            raise ValueError("requirement keys must be unique.")
        if not isinstance(self.reason_codes, tuple):
            raise TypeError("reason_codes must be an immutable tuple.")
        if not self.reason_codes:
            raise ValueError("at least one reason code is required.")
        for code in self.reason_codes:
            _validate_id("reason_code", code)
            if not code.startswith("QCR-"):
                raise ValueError("reason codes must use the QCR- namespace.")
        if type(self.human_review_required) is not bool:
            raise TypeError("human_review_required must be boolean.")
        if self.decomposition_status != "complete" and (
            self.eligibility != "undetermined" or self.response_coverage != "not_assessable"
        ):
            raise ValueError("An incomplete, ambiguous, or unsupported decomposition must be undetermined.")
        required = [item for item in self.requirements if item.required]
        if self.eligibility == "partial_response_preferred" and not any(
            item.support_status in {"supported", "supported_with_reservation"} for item in required
        ):
            raise ValueError("partial_response_preferred requires at least one safe requirement.")
        if self.eligibility == "partial_response_preferred" and self.response_coverage not in (
            "complete",
            "complete_with_reservation",
            "partial",
        ):
            raise ValueError("partial_response_preferred requires assessable safe coverage.")
        if self.eligibility == "abstention_authorized":
            if not required or self.response_coverage != "none":
                raise ValueError("abstention_authorized requires mandatory requirements and no safe coverage.")
            if any(
                item.support_status != "blocked_by_gap" or not item.blocking_reference_ids
                for item in required
            ):
                raise ValueError("Every mandatory requirement must be blocked by a typed reference.")
            if any(
                item.support_status in {"supported", "supported_with_reservation"}
                for item in required
            ):
                raise ValueError("A safe requirement prevents abstention authorization.")
        if self.eligibility == "undetermined" and self.response_coverage != "not_assessable":
            raise ValueError("undetermined requires response_coverage=not_assessable.")
