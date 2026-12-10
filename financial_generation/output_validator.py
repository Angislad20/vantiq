"""Structured validation gate for provider drafts before deterministic rendering."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from financial_generation.contracts import FinancialContext, GeneratedClaim, GenerationDraft
from financial_generation.evidence_validator import EvidenceValidationIssue, EvidenceValidator
from financial_generation.validation import (
    VALUE_TOKEN_RE,
    GenerationValidationError,
    _validate_text_numbers,
)
from financial_generation.value_validator import FinancialValueValidator, ValueValidationIssue
from multilingual_v1.language_detection import detect_language

ValidationStatus = Literal["valid", "valid_with_warnings", "invalid", "blocked"]

_CITATION_TEXT_RE = re.compile(
    r"(?i)(?:https?://|www\.)|(?:\b(?:citation|source|document|documento)\s*[:#])|"
    r"(?:\b(?:page|p\.?|página|pagina)\s*\d+)|(?:\[[^\]]{1,100}\])|"
    r"(?:\.pdf\b|\baccording\s+to\b|\bd['’]après\b|\bselon\s+(?:le|la|les)\s+(?:rapport|document|état|annexe)\b|"
    r"\b(?:annual\s+report|rapport\s+annuel)\b)"
)
_HYPOTHESIS_CUE_RE = re.compile(r"(?i)\b(?:hypothesis|hypothèse|supposons|assume|might be|could be)\b")


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    claim_id: str = ""
    evidence_ids: tuple[str, ...] = ()
    value_reference_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class RejectedClaim:
    claim: GeneratedClaim
    reasons: tuple[ValidationIssue, ...]


@dataclass(frozen=True)
class OutputValidationResult:
    status: ValidationStatus
    answerability_status: str
    accepted_claims: tuple[GeneratedClaim, ...]
    rejected_claims: tuple[RejectedClaim, ...]
    errors: tuple[ValidationIssue, ...]
    warnings: tuple[ValidationIssue, ...]
    evidence_ids: tuple[str, ...]
    semantic_review_required: bool
    audit_metadata: tuple[tuple[str, str | int | bool], ...]
    uncertainty_ids: tuple[str, ...] = ()
    contradiction_ids: tuple[str, ...] = ()
    limitation_ids: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        return self.status in {"valid", "valid_with_warnings"}


class OutputValidator:
    """Validate schema, values, evidence and preserved answerability before output."""

    def __init__(
        self,
        *,
        evidence_validator: EvidenceValidator | None = None,
        value_validator: FinancialValueValidator | None = None,
    ) -> None:
        self.evidence_validator = evidence_validator or EvidenceValidator()
        self.value_validator = value_validator or FinancialValueValidator()

    def validate(self, context: FinancialContext, draft: GenerationDraft | None) -> OutputValidationResult:
        if context.answerability_status == "not_answerable":
            return self._global_block(
                context,
                draft,
                "DRAFT_FOR_NOT_ANSWERABLE",
                "Un contexte non répondable ne doit pas accepter de draft fournisseur.",
            )
        if draft is None:
            return self._global_block(context, None, "DRAFT_MISSING", "Aucun draft fournisseur n'est disponible.")

        global_errors: list[ValidationIssue] = []
        global_warnings: list[ValidationIssue] = []
        if draft.response_language != context.response_language:
            global_errors.append(
                ValidationIssue(
                    "RESPONSE_LANGUAGE_MISMATCH",
                    "La langue déclarée du draft ne correspond pas à la langue demandée.",
                )
            )
        response_profile = detect_language(
            "\n".join(claim.content for claim in draft.claims if isinstance(claim, GeneratedClaim))
        )
        if (
            response_profile.language in {"fr", "en"}
            and response_profile.confidence >= 0.78
            and response_profile.lexical_token_count >= 8
            and response_profile.language != context.response_language
        ):
            global_errors.append(
                ValidationIssue(
                    "CLAIM_TEXT_LANGUAGE_MISMATCH",
                    "La langue détectée dans les claims contredit la langue de réponse demandée.",
                )
            )
        elif (
            response_profile.language in {"unknown", "mixed"}
            or response_profile.human_review_required
            or response_profile.language in {"fr", "en"}
            and response_profile.language != context.response_language
        ):
            global_warnings.append(
                ValidationIssue(
                    "CLAIM_TEXT_LANGUAGE_REVIEW_REQUIRED",
                    "La langue du texte est trop courte, mixte ou peu certaine pour une validation automatique.",
                )
            )

        missing_critical = set(context.missing_information_ids) - set(draft.uncertainties) - set(draft.limitations)
        if missing_critical:
            global_errors.append(
                ValidationIssue(
                    "GAP_OMITTED",
                    "Le draft omet une ou plusieurs lacunes présentes dans le contexte.",
                    evidence_ids=tuple(sorted(missing_critical)),
                )
            )
        omitted_contradictions = set(context.contradiction_ids) - set(draft.contradictions)
        if omitted_contradictions:
            global_errors.append(
                ValidationIssue(
                    "CONTRADICTION_OMITTED",
                    "Le draft omet une ou plusieurs contradictions du contexte.",
                    evidence_ids=tuple(sorted(omitted_contradictions)),
                )
            )
        unknown_references = {
            *(set(draft.uncertainties) - set(context.missing_information_ids)),
            *(set(draft.contradictions) - set(context.contradiction_ids)),
            *(set(draft.limitations) - set(context.allowed_evidence_ids)),
        }
        if unknown_references:
            global_errors.append(
                ValidationIssue(
                    "UNKNOWN_DRAFT_REFERENCE",
                    "Le draft contient une référence de lacune, contradiction ou limitation absente du contexte.",
                    evidence_ids=tuple(sorted(unknown_references)),
                )
            )
        evidence_by_id = {item.evidence_id: item for item in context.evidence_references}
        invalid_limitations = {
            evidence_id
            for evidence_id in draft.limitations
            if evidence_id in evidence_by_id
            and not (
                evidence_by_id[evidence_id].evidence_kind in {"missing_information", "contradiction"}
                or evidence_by_id[evidence_id].epistemic_status != "confirmed"
                or bool(evidence_by_id[evidence_id].reservations)
            )
        }
        if invalid_limitations:
            global_errors.append(
                ValidationIssue(
                    "UNSUPPORTED_LIMITATION_REFERENCE",
                    "Une limitation déclarée ne correspond à aucune lacune, contradiction ou réserve réelle.",
                    evidence_ids=tuple(sorted(invalid_limitations)),
                )
            )

        all_refs = {
            value_ref
            for claim in draft.claims
            if isinstance(claim, GeneratedClaim)
            for value_ref in claim.value_reference_ids
        }
        try:
            _validate_text_numbers(draft.answer, context=context, referenced_value_ids=all_refs)
        except GenerationValidationError as exc:
            global_errors.append(ValidationIssue("UNAUTHORIZED_DRAFT_ANSWER_CONTENT", str(exc)))
        if self._contains_free_citation(draft.answer):
            global_errors.append(
                ValidationIssue(
                    "FREEFORM_CITATION_IN_ANSWER",
                    "Les citations libres du provider sont interdites; le renderer les construit depuis les preuves.",
                )
            )
        if not draft.claims:
            global_errors.append(ValidationIssue("NO_CLAIMS", "Le draft ne contient aucune claim rendable."))
        if (
            draft.answer.strip()
            and draft.claims
            and draft.answer.strip()
            != "\n".join(claim.content for claim in draft.claims if isinstance(claim, GeneratedClaim)).strip()
        ):
            global_warnings.append(
                ValidationIssue(
                    "PROVIDER_ANSWER_NOT_RENDERED",
                    "Le texte libre answer du provider est ignoré; la réponse finale est construite "
                    "à partir des claims contrôlées.",
                )
            )

        accepted: list[GeneratedClaim] = []
        rejected: list[RejectedClaim] = []
        warnings: list[ValidationIssue] = list(global_warnings)
        errors: list[ValidationIssue] = list(global_errors)

        for raw_claim in draft.claims:
            if not isinstance(raw_claim, GeneratedClaim):
                errors.append(
                    ValidationIssue("INVALID_CLAIM_SCHEMA", "Une entrée du draft n'est pas un GeneratedClaim.")
                )
                continue
            claim_errors: list[ValidationIssue] = []
            claim_warnings: list[ValidationIssue] = []
            if raw_claim.claim_type not in {
                "published_fact",
                "calculated_metric",
                "analytical_finding",
                "interpretation",
                "hypothesis",
                "limitation",
            }:
                claim_errors.append(
                    self._issue("CLAIM_TYPE_NOT_ALLOWED", "Le type de claim n'est pas autorisé.", raw_claim)
                )
            if raw_claim.metric_reference_id is not None:
                if raw_claim.metric_reference_id not in context.metric_reference_ids:
                    claim_errors.append(
                        self._issue(
                            "UNAUTHORIZED_METRIC_REFERENCE", "La référence de métrique n'est pas autorisée.", raw_claim
                        )
                    )
                if raw_claim.metric_reference_id not in raw_claim.evidence_ids:
                    claim_errors.append(
                        self._issue(
                            "METRIC_REFERENCE_NOT_LINKED",
                            "La métrique déclarée doit aussi être une preuve de la claim.",
                            raw_claim,
                        )
                    )
                if raw_claim.claim_type != "calculated_metric":
                    claim_errors.append(
                        self._issue(
                            "METRIC_REFERENCE_CLAIM_TYPE_MISMATCH",
                            "Seule une claim calculated_metric peut référencer une métrique comme résultat.",
                            raw_claim,
                        )
                    )
            if self._contains_free_citation(raw_claim.content):
                claim_errors.append(
                    self._issue(
                        "FREEFORM_CITATION_IN_CLAIM",
                        "La claim contient une citation libre; seule une référence construite "
                        "par le renderer est admise.",
                        raw_claim,
                    )
                )
            if raw_claim.claim_type in {
                "published_fact",
                "calculated_metric",
                "analytical_finding",
            } and _HYPOTHESIS_CUE_RE.search(raw_claim.content):
                claim_errors.append(
                    self._issue(
                        "HYPOTHESIS_MISLABELED_AS_FACT",
                        "Une formulation explicitement hypothétique ne peut être typée comme fait "
                        "ou métrique confirmée.",
                        raw_claim,
                    )
                )
            try:
                _validate_text_numbers(
                    raw_claim.content,
                    context=context,
                    referenced_value_ids=set(raw_claim.value_reference_ids),
                )
            except GenerationValidationError as exc:
                claim_errors.append(self._issue("UNAUTHORIZED_NUMERIC_OR_VALUE_TOKEN", str(exc), raw_claim))
            tokens = set(VALUE_TOKEN_RE.findall(raw_claim.content))
            if tokens != set(raw_claim.value_reference_ids):
                claim_errors.append(
                    self._issue(
                        "VALUE_TOKEN_REFERENCE_MISMATCH",
                        "Les jetons de valeurs ne correspondent pas aux références déclarées par la claim.",
                        raw_claim,
                    )
                )

            evidence_result = self.evidence_validator.validate_claim(context, raw_claim)
            value_result = self.value_validator.validate_claim(context, raw_claim)
            claim_errors.extend(self._from_evidence_issue(issue) for issue in evidence_result.issues)
            claim_warnings.extend(self._from_evidence_issue(issue, warning=True) for issue in evidence_result.warnings)
            claim_errors.extend(self._from_value_issue(issue) for issue in value_result.issues)
            claim_warnings.extend(self._from_value_issue(issue, warning=True) for issue in value_result.warnings)

            if claim_errors:
                rejected.append(RejectedClaim(raw_claim, tuple(claim_errors)))
                errors.extend(claim_errors)
            else:
                accepted.append(raw_claim)
                warnings.extend(claim_warnings)

        if context.coverage_warnings or context.excluded_evidence_ids:
            warnings.append(
                ValidationIssue(
                    "CONTEXT_COVERAGE_LIMITED",
                    "Le contexte signale des exclusions ou limites de couverture qui doivent rester visibles.",
                    evidence_ids=tuple(context.excluded_evidence_ids),
                )
            )
        if accepted:
            warnings.append(
                ValidationIssue(
                    "SEMANTIC_VALIDATION_NOT_PERFORMED",
                    "Les contrôles structurels ne démontrent pas l'implication sémantique; "
                    "une revue humaine est requise.",
                    evidence_ids=tuple(dict.fromkeys(e for claim in accepted for e in claim.evidence_ids)),
                )
            )

        if global_errors:
            status: ValidationStatus = "blocked"
            rejected.extend(RejectedClaim(claim, tuple(global_errors)) for claim in accepted)
            accepted = []
        elif accepted and (rejected or warnings):
            status = "valid_with_warnings"
        elif accepted:
            status = "valid"
        else:
            status = "invalid"

        if global_errors:
            errors = list(global_errors) + [issue for issue in errors if issue not in global_errors]
        evidence_ids = tuple(
            dict.fromkeys(
                evidence_id
                for claim in (*accepted, *(item.claim for item in rejected))
                for evidence_id in claim.evidence_ids
            )
        )
        return OutputValidationResult(
            status=status,
            answerability_status=context.answerability_status,
            accepted_claims=tuple(accepted),
            rejected_claims=tuple(rejected),
            errors=tuple(self._deduplicate(errors)),
            warnings=tuple(self._deduplicate(warnings)),
            evidence_ids=evidence_ids,
            semantic_review_required=True,
            audit_metadata=(
                ("request_id", context.request_id),
                ("claim_count", len(draft.claims)),
                ("accepted_claim_count", len(accepted)),
                ("rejected_claim_count", len(rejected)),
                ("answerability_status", context.answerability_status),
                ("response_language", context.response_language),
                ("semantic_validation", "not_performed"),
            ),
            uncertainty_ids=tuple(draft.uncertainties),
            contradiction_ids=tuple(draft.contradictions),
            limitation_ids=tuple(draft.limitations),
        )

    def _global_block(
        self,
        context: FinancialContext,
        draft: GenerationDraft | None,
        code: str,
        message: str,
    ) -> OutputValidationResult:
        issue = ValidationIssue(code, message)
        rejected = tuple(RejectedClaim(claim, (issue,)) for claim in draft.claims) if draft else ()
        return OutputValidationResult(
            status="blocked",
            answerability_status=context.answerability_status,
            accepted_claims=(),
            rejected_claims=rejected,
            errors=(issue,),
            warnings=(),
            evidence_ids=tuple(
                dict.fromkeys(evidence_id for item in rejected for evidence_id in item.claim.evidence_ids)
            ),
            semantic_review_required=True,
            audit_metadata=(
                ("request_id", context.request_id),
                ("claim_count", len(draft.claims) if draft else 0),
                ("accepted_claim_count", 0),
                ("rejected_claim_count", len(rejected)),
                ("answerability_status", context.answerability_status),
                ("response_language", context.response_language),
                ("semantic_validation", "not_performed"),
            ),
            uncertainty_ids=tuple(draft.uncertainties) if draft else (),
            contradiction_ids=tuple(draft.contradictions) if draft else (),
            limitation_ids=tuple(draft.limitations) if draft else (),
        )

    @staticmethod
    def _contains_free_citation(text: str) -> bool:
        without_tokens = VALUE_TOKEN_RE.sub("", text)
        return bool(_CITATION_TEXT_RE.search(without_tokens))

    @staticmethod
    def _issue(code: str, message: str, claim: GeneratedClaim) -> ValidationIssue:
        return ValidationIssue(
            code, message, claim.claim_id, tuple(claim.evidence_ids), tuple(claim.value_reference_ids)
        )

    @staticmethod
    def _from_evidence_issue(issue: EvidenceValidationIssue, *, warning: bool = False) -> ValidationIssue:
        return ValidationIssue(issue.code, issue.message, issue.claim_id, issue.evidence_ids)

    @staticmethod
    def _from_value_issue(issue: ValueValidationIssue, *, warning: bool = False) -> ValidationIssue:
        return ValidationIssue(issue.code, issue.message, issue.claim_id, issue.evidence_ids, issue.value_reference_ids)

    @staticmethod
    def _deduplicate(issues: list[ValidationIssue]) -> list[ValidationIssue]:
        found: set[tuple[object, ...]] = set()
        result: list[ValidationIssue] = []
        for issue in issues:
            key = (issue.code, issue.message, issue.claim_id, issue.evidence_ids, issue.value_reference_ids)
            if key not in found:
                found.add(key)
                result.append(issue)
        return result
