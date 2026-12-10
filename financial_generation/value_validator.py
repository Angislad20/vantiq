"""Mechanical validation of financial value references and tokens."""

from __future__ import annotations

import re
from dataclasses import dataclass

from financial_generation.contracts import FinancialContext, FinancialValueReference, GeneratedClaim

YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
VALUE_TOKEN_RE = re.compile(r"\[\[VALUE:([A-Za-z][A-Za-z0-9_.:-]{0,127})\]\]")
EXPLICIT_SIGN_RE = re.compile(r"(?P<sign>[+\-−])\s*$")
SIGN_WORD_RE = re.compile(r"(?i)\b(?:negative|negatif|négatif|négative|minus|moins|positive|positif|positive)\b")
UNIT_MENTION_RE = re.compile(
    r"(?i)(?<!\w)(?:milliers?\s+de\s+(?:francs?\s+)?CFA|millions?\s+de\s+(?:francs?\s+)?CFA|"
    r"thousands?\s+of\s+(?:XOF|FCFA)|millions?\s+of\s+(?:XOF|FCFA)|"
    r"(?:kFCFA|FCFA|XOF|USD|EUR|GBP|CAD|CHF|JPY|NGN|GHS|KES|MAD)"
    r"(?:\s*(?:/action|/share)|\s+per\s+share)?|"
    r"thousands?|millions?|milliers?|millions?|billions?|dollars?|euros?|francs?|pounds?|"
    r"%|‰|bps|basis\s+points)(?!\w)"
)


@dataclass(frozen=True)
class ValueValidationIssue:
    code: str
    message: str
    claim_id: str = ""
    evidence_ids: tuple[str, ...] = ()
    value_reference_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ValueValidationResult:
    issues: tuple[ValueValidationIssue, ...]
    warnings: tuple[ValueValidationIssue, ...]
    authorized_value_refs: tuple[str, ...]

    @property
    def valid(self) -> bool:
        return not self.issues


class FinancialValueValidator:
    """Check exact, unit, period and provenance metadata without recalculating values."""

    def validate_claim(self, context: FinancialContext, claim: GeneratedClaim) -> ValueValidationResult:
        values = {item.value_ref: item for item in context.value_references}
        evidence = {item.evidence_id: item for item in context.evidence_references}
        issues: list[ValueValidationIssue] = []
        warnings: list[ValueValidationIssue] = []
        linked_values: list[FinancialValueReference] = []

        for value_ref in claim.value_reference_ids:
            value = values.get(value_ref)
            if value is None:
                issues.append(
                    self._issue(
                        "UNKNOWN_VALUE_REFERENCE",
                        "La référence de valeur n'est pas autorisée.",
                        claim,
                        value_ref=value_ref,
                    )
                )
                continue
            linked_values.append(value)
            proof = evidence.get(value.evidence_id)
            if proof is None or value.evidence_id not in claim.evidence_ids:
                issues.append(
                    self._issue(
                        "VALUE_EVIDENCE_MISMATCH",
                        "La valeur n'est pas reliée à une preuve de la claim.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
                continue
            if not value.exact_value.strip():
                issues.append(
                    self._issue(
                        "EMPTY_EXACT_VALUE",
                        "La valeur exacte autorisée est vide.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            if value.value_origin not in {"published_observation", "financial_engine_metric"}:
                issues.append(
                    self._issue(
                        "VALUE_PROVENANCE_MISSING",
                        "L'origine de la valeur n'est pas vérifiable.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            if value.value_origin == "published_observation":
                if not value.source_observation_ids or value.evidence_id not in value.source_observation_ids:
                    issues.append(
                        self._issue(
                            "OBSERVATION_PROVENANCE_MISSING",
                            "La valeur publiée n'est pas reliée à son observation source.",
                            claim,
                            evidence_id=value.evidence_id,
                            value_ref=value_ref,
                        )
                    )
                if value.original_value and value.original_value != value.exact_value:
                    issues.append(
                        self._issue(
                            "PUBLISHED_VALUE_CHANGED",
                            "La valeur exacte diffère de la valeur publiée conservée.",
                            claim,
                            evidence_id=value.evidence_id,
                            value_ref=value_ref,
                        )
                    )
                if proof.evidence_kind != "published_fact" or proof.source_kind != "structured_observation":
                    issues.append(
                        self._issue(
                            "PUBLISHED_VALUE_SOURCE_MISMATCH",
                            "La valeur publiée ne pointe pas vers une observation financière primaire.",
                            claim,
                            evidence_id=value.evidence_id,
                            value_ref=value_ref,
                        )
                    )
            elif value.value_origin == "financial_engine_metric":
                if value.original_value and value.original_value != value.exact_value:
                    issues.append(
                        self._issue(
                            "METRIC_VALUE_CHANGED",
                            "La valeur de métrique diffère de la valeur exacte fournie par le moteur.",
                            claim,
                            evidence_id=value.evidence_id,
                            value_ref=value_ref,
                        )
                    )
                if proof.evidence_kind != "calculated_metric" or value.evidence_id not in context.metric_reference_ids:
                    issues.append(
                        self._issue(
                            "METRIC_VALUE_SOURCE_MISMATCH",
                            "La valeur calculée ne pointe pas vers une métrique autorisée.",
                            claim,
                            evidence_id=value.evidence_id,
                            value_ref=value_ref,
                        )
                    )
                if not value.source_observation_ids:
                    issues.append(
                        self._issue(
                            "METRIC_INPUT_PROVENANCE_MISSING",
                            "La métrique ne déclare aucune observation source.",
                            claim,
                            evidence_id=value.evidence_id,
                            value_ref=value_ref,
                        )
                    )
                else:
                    for source_id in value.source_observation_ids:
                        source = evidence.get(source_id)
                        if source is None:
                            issues.append(
                                self._issue(
                                    "METRIC_INPUT_NOT_IN_CONTEXT",
                                    "Une observation source est référencée par la métrique mais absente "
                                    "du contexte autorisé.",
                                    claim,
                                    evidence_id=source_id,
                                    value_ref=value_ref,
                                )
                            )
                        elif source.evidence_kind != "published_fact" or source.source_kind != "structured_observation":
                            issues.append(
                                self._issue(
                                    "METRIC_INPUT_SOURCE_MISMATCH",
                                    "Une entrée de métrique ne pointe pas vers une observation publiée.",
                                    claim,
                                    evidence_id=source_id,
                                    value_ref=value_ref,
                                )
                            )
            if value.value_kind in {"amount", "per_share"} and (not value.unit or not value.currency):
                issues.append(
                    self._issue(
                        "MONETARY_UNIT_MISSING",
                        "L'unité ou la devise du montant n'est pas confirmée.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            if value.value_kind == "percentage" and not value.unit:
                issues.append(
                    self._issue(
                        "PERCENT_UNIT_MISSING",
                        "L'unité du pourcentage n'est pas précisée.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            issues.extend(self._check_token_presentation(claim, value))
            if value.epistemic_status and value.epistemic_status != proof.epistemic_status:
                issues.append(
                    self._issue(
                        "VALUE_EPISTEMIC_STATUS_MISMATCH",
                        "Le statut de la valeur diffère du statut de sa preuve.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            if (
                value.verification_status
                and proof.verification_status
                and value.verification_status != proof.verification_status
            ):
                issues.append(
                    self._issue(
                        "VALUE_VERIFICATION_STATUS_MISMATCH",
                        "Le statut de vérification de la valeur diffère de celui de sa preuve.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            if value.unit and proof.unit_label and value.unit != proof.unit_label:
                issues.append(
                    self._issue(
                        "VALUE_UNIT_PROVENANCE_MISMATCH",
                        "L'unité de la valeur diffère de l'unité déclarée par sa preuve.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            if value.currency and proof.currency and value.currency != proof.currency:
                issues.append(
                    self._issue(
                        "VALUE_CURRENCY_PROVENANCE_MISMATCH",
                        "La devise de la valeur diffère de celle de sa preuve.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            if (
                value.scale_to_xof is not None
                and proof.scale_to_xof is not None
                and value.scale_to_xof != proof.scale_to_xof
            ):
                issues.append(
                    self._issue(
                        "VALUE_SCALE_PROVENANCE_MISMATCH",
                        "Le facteur d'échelle de la valeur diffère de celui de sa preuve.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            if value.source_document and proof.document_name and value.source_document != proof.document_name:
                issues.append(
                    self._issue(
                        "VALUE_DOCUMENT_PROVENANCE_MISMATCH",
                        "Le document de la valeur diffère du document de sa preuve.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            if (
                value.page_number is not None
                and proof.page_number is not None
                and value.page_number != proof.page_number
            ):
                issues.append(
                    self._issue(
                        "VALUE_PAGE_PROVENANCE_MISMATCH",
                        "La page de la valeur diffère de celle de sa preuve.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            if (
                value.fiscal_year is not None
                and proof.fiscal_year is not None
                and value.fiscal_year != proof.fiscal_year
            ):
                issues.append(
                    self._issue(
                        "VALUE_PERIOD_PROVENANCE_MISMATCH",
                        "L'exercice de la valeur diffère de celui de sa preuve.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            if value.period_role and proof.period_role and value.period_role != proof.period_role:
                issues.append(
                    self._issue(
                        "VALUE_PERIOD_ROLE_MISMATCH",
                        "Le rôle de période de la valeur diffère de celui de sa preuve.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            if value.period_role == "comparative" and value.fiscal_year is None:
                warnings.append(
                    self._issue(
                        "COMPARATIVE_PERIOD_UNSPECIFIED",
                        "La valeur comparative n'a pas d'exercice source explicite.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )
            effective_status = value.epistemic_status or proof.epistemic_status
            if effective_status != "confirmed" and claim.claim_type not in {"hypothesis", "limitation"}:
                issues.append(
                    self._issue(
                        "NONCONFIRMED_VALUE_AS_FACT",
                        "Une valeur conditionnelle ou non confirmée ne peut soutenir un fait confirmé.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value_ref,
                    )
                )

        linked_evidence = [evidence[item] for item in claim.evidence_ids if item in evidence]
        evidence_years = {str(item.fiscal_year) for item in linked_evidence if item.fiscal_year is not None}
        evidence_years.update(str(item.fiscal_year) for item in linked_values if item.fiscal_year is not None)
        mentioned_years = set(YEAR_RE.findall(claim.content))
        if evidence_years and mentioned_years - evidence_years:
            issues.append(
                self._issue(
                    "CLAIM_PERIOD_MISMATCH",
                    "L'exercice mentionné ne correspond pas aux périodes des preuves liées.",
                    claim,
                    value_refs=claim.value_reference_ids,
                )
            )
        elif mentioned_years and not evidence_years:
            warnings.append(
                self._issue(
                    "CLAIM_PERIOD_UNVERIFIED",
                    "L'exercice mentionné ne peut pas être rapproché d'une période source.",
                    claim,
                    value_refs=claim.value_reference_ids,
                )
            )

        return ValueValidationResult(
            issues=tuple(issues),
            warnings=tuple(warnings),
            authorized_value_refs=tuple(item.value_ref for item in linked_values),
        )

    @staticmethod
    def display_value(value: FinancialValueReference) -> str:
        """Render the exact source string, adding only its recorded unit/currency."""
        exact = value.exact_value
        unit = value.unit.strip()
        if unit and exact.casefold().endswith(unit.casefold()):
            return exact
        if not unit:
            unit = value.currency.strip()
        if not unit:
            return exact
        separator = "" if unit in {"%", "‰"} else " "
        return f"{exact}{separator}{unit}"

    @staticmethod
    def _check_token_presentation(
        claim: GeneratedClaim,
        value: FinancialValueReference,
    ) -> list[ValueValidationIssue]:
        issues: list[ValueValidationIssue] = []
        for match in VALUE_TOKEN_RE.finditer(claim.content):
            if match.group(1) != value.value_ref:
                continue
            preceding = claim.content[max(0, match.start() - 4) : match.start()]
            sign_match = EXPLICIT_SIGN_RE.search(preceding)
            exact = value.exact_value.strip()
            source_sign = (
                "-"
                if exact.startswith(("-", "−")) or (exact.startswith("(") and exact.endswith(")"))
                else "+"
                if exact.startswith("+")
                else ""
            )
            if sign_match:
                issues.append(
                    FinancialValueValidator._issue(
                        "VALUE_SIGN_CHANGED",
                        "Un signe ne peut pas être ajouté autour du token; le rendu reprend déjà "
                        "le signe source exact.",
                        claim,
                        evidence_id=value.evidence_id,
                        value_ref=value.value_ref,
                    )
                )
            nearby_before = claim.content[max(0, match.start() - 30) : match.start()]
            nearby_after = claim.content[match.end() : min(len(claim.content), match.end() + 30)]
            nearby_sign_words = SIGN_WORD_RE.findall(nearby_before + " " + nearby_after)
            if nearby_sign_words:
                words = {word.casefold() for word in nearby_sign_words}
                says_negative = bool(words & {"negative", "negatif", "négatif", "négative", "minus", "moins"})
                says_positive = bool(words & {"positive", "positif"})
                if (says_negative and source_sign != "-") or (says_positive and source_sign == "-"):
                    issues.append(
                        FinancialValueValidator._issue(
                            "VALUE_SIGN_WORD_CHANGED",
                            "La description textuelle du signe diffère du signe exact de la valeur source.",
                            claim,
                            evidence_id=value.evidence_id,
                            value_ref=value.value_ref,
                        )
                    )
            nearby = claim.content[max(0, match.start() - 28) : min(len(claim.content), match.end() + 28)]
            nearby = nearby.replace(match.group(0), " ")
            if value.fiscal_year is not None:
                local_years = set(YEAR_RE.findall(nearby))
                if local_years and str(value.fiscal_year) not in local_years:
                    issues.append(
                        FinancialValueValidator._issue(
                            "VALUE_PERIOD_MISMATCH",
                            "L'exercice placé près du token ne correspond pas à l'exercice de la valeur source.",
                            claim,
                            evidence_id=value.evidence_id,
                            value_ref=value.value_ref,
                        )
                    )
            expected_unit = (value.unit or value.currency).strip().casefold()
            for unit_match in UNIT_MENTION_RE.finditer(nearby):
                stated_unit = re.sub(r"\s+", " ", unit_match.group(0).strip().casefold())
                normalized_expected = re.sub(r"\s+", " ", expected_unit)
                if stated_unit != normalized_expected:
                    issues.append(
                        FinancialValueValidator._issue(
                            "VALUE_UNIT_OR_CURRENCY_CHANGED",
                            "Une devise ou une unité écrite par le draft diffère de l'étiquette source autorisée.",
                            claim,
                            evidence_id=value.evidence_id,
                            value_ref=value.value_ref,
                        )
                    )
                    break
        return issues

    @staticmethod
    def _issue(
        code: str,
        message: str,
        claim: GeneratedClaim,
        *,
        evidence_id: str = "",
        value_ref: str = "",
        value_refs: tuple[str, ...] = (),
    ) -> ValueValidationIssue:
        evidence_ids = (evidence_id,) if evidence_id else claim.evidence_ids
        refs = value_refs or ((value_ref,) if value_ref else claim.value_reference_ids)
        return ValueValidationIssue(code, message, claim.claim_id, evidence_ids, refs)
