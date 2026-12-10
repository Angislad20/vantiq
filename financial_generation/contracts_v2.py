"""Additive typed contracts for structured abstention (Generation V2).

The provider can propose claims or a structured abstention. Only VANTIQ creates
the final ``answer``/``partial``/``abstain``/``rejected`` decision. V1 contracts
remain defined in :mod:`financial_generation.contracts` and are not modified.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from financial_generation.contracts import (
    ANSWERABILITY_FULL,
    ANSWERABILITY_NONE,
    ANSWERABILITY_PARTIAL,
    GeneratedClaim,
    ResponseLanguage,
)

CONTRACT_VERSION_V2 = "vantiq-financial-generation-2.0.0"
_REFERENCE_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$")

type ProposalKindV2 = Literal["claims", "abstain"]
type AbstentionBasisCode = Literal[
    "missing_information",
    "unresolved_contradiction",
    "evidence_not_confirmed",
    "evidence_requires_review",
]
type DecisionStatus = Literal["answer", "partial", "abstain", "rejected"]
type AnswerabilityStatus = Literal["fully_answerable", "partially_answerable", "not_answerable"]
type DecisionRejectionCode = Literal[
    "proposal_structure_invalid",
    "proposal_contract_version_invalid",
    "proposal_language_mismatch",
    "reference_authorization_failed",
    "claims_validation_failed",
    "no_claims_accepted",
    "abstention_not_authorized",
    "answerability_mismatch",
    "provider_error",
    "provider_timeout",
    "provider_unavailable",
    "context_not_usable",
    "context_budget_exceeded",
]

_REJECTION_CODES: frozenset[str] = frozenset(
    {
        "proposal_structure_invalid",
        "proposal_contract_version_invalid",
        "proposal_language_mismatch",
        "reference_authorization_failed",
        "claims_validation_failed",
        "no_claims_accepted",
        "abstention_not_authorized",
        "answerability_mismatch",
        "provider_error",
        "provider_timeout",
        "provider_unavailable",
        "context_not_usable",
        "context_budget_exceeded",
    }
)


def _require_reference_id(field_name: str, reference_id: object) -> None:
    if not isinstance(reference_id, str) or not _REFERENCE_ID_RE.fullmatch(reference_id):
        raise ValueError(f"{field_name} contient un identifiant invalide.")


def _require_text(field_name: str, value: object) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} doit être une chaîne non vide.")


def _require_reference_tuple(field_name: str, values: tuple[str, ...]) -> None:
    if not isinstance(values, tuple):
        raise TypeError(f"{field_name} doit être un tuple immuable.")
    if len(values) != len(set(values)):
        raise ValueError(f"{field_name} ne peut contenir de doublons.")
    for value in values:
        _require_reference_id(field_name, value)


def _validate_shared_fields(
    *,
    response_language: str,
    claims: tuple[GeneratedClaim, ...],
    uncertainties: tuple[str, ...],
    contradictions: tuple[str, ...],
    limitations: tuple[str, ...],
    contract_version: str,
) -> None:
    if response_language not in ("fr", "en"):
        raise ValueError("response_language doit valoir fr ou en.")
    if contract_version != CONTRACT_VERSION_V2:
        raise ValueError("contract_version V2 non pris en charge.")
    if not isinstance(claims, tuple) or any(not isinstance(claim, GeneratedClaim) for claim in claims):
        raise TypeError("claims doit être un tuple de GeneratedClaim.")
    claim_ids = [claim.claim_id for claim in claims]
    if len(claim_ids) != len(set(claim_ids)):
        raise ValueError("Les claim_id doivent être uniques.")
    _require_reference_tuple("uncertainties", uncertainties)
    _require_reference_tuple("contradictions", contradictions)
    _require_reference_tuple("limitations", limitations)


@dataclass(frozen=True)
class AbstentionBasis:
    """Closed reason code linked to exact IDs from one context allow-list."""

    code: AbstentionBasisCode
    reference_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.code not in (
            "missing_information",
            "unresolved_contradiction",
            "evidence_not_confirmed",
            "evidence_requires_review",
        ):
            raise ValueError("Code de base d'abstention non autorisé.")
        if not isinstance(self.reference_ids, tuple) or not self.reference_ids:
            raise ValueError("reference_ids doit être un tuple non vide.")
        _require_reference_tuple("reference_ids", self.reference_ids)


@dataclass(frozen=True)
class ClaimsProposalV2:
    """Provider proposal containing one or more claims and no abstention basis."""

    response_language: ResponseLanguage
    claims: tuple[GeneratedClaim, ...]
    uncertainties: tuple[str, ...] = ()
    contradictions: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    abstention_basis: tuple[AbstentionBasis, ...] = ()
    proposal_kind: Literal["claims"] = "claims"
    contract_version: str = CONTRACT_VERSION_V2

    def __post_init__(self) -> None:
        if self.proposal_kind != "claims":
            raise ValueError("proposal_kind doit valoir claims pour ClaimsProposalV2.")
        _validate_shared_fields(
            response_language=self.response_language,
            claims=self.claims,
            uncertainties=self.uncertainties,
            contradictions=self.contradictions,
            limitations=self.limitations,
            contract_version=self.contract_version,
        )
        if not self.claims:
            raise ValueError("Une proposition claims doit contenir au moins une claim.")
        if not isinstance(self.abstention_basis, tuple) or self.abstention_basis:
            raise ValueError("Une proposition claims ne peut pas contenir d'abstention_basis.")


@dataclass(frozen=True)
class AbstentionProposalV2:
    """Provider proposal to abstain; no claim or free-form abstention text."""

    response_language: ResponseLanguage
    abstention_basis: tuple[AbstentionBasis, ...]
    claims: tuple[GeneratedClaim, ...] = ()
    uncertainties: tuple[str, ...] = ()
    contradictions: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    proposal_kind: Literal["abstain"] = "abstain"
    contract_version: str = CONTRACT_VERSION_V2

    def __post_init__(self) -> None:
        if self.proposal_kind != "abstain":
            raise ValueError("proposal_kind doit valoir abstain pour AbstentionProposalV2.")
        _validate_shared_fields(
            response_language=self.response_language,
            claims=self.claims,
            uncertainties=self.uncertainties,
            contradictions=self.contradictions,
            limitations=self.limitations,
            contract_version=self.contract_version,
        )
        if self.claims:
            raise ValueError("Une proposition abstain doit avoir claims vide.")
        if not isinstance(self.abstention_basis, tuple) or not self.abstention_basis:
            raise ValueError("Une proposition abstain doit inclure au moins une base.")
        if any(not isinstance(basis, AbstentionBasis) for basis in self.abstention_basis):
            raise TypeError("abstention_basis doit contenir des AbstentionBasis.")
        keys = [
            (basis.code, reference_id)
            for basis in self.abstention_basis
            for reference_id in basis.reference_ids
        ]
        if len(keys) != len(set(keys)):
            raise ValueError("abstention_basis ne peut contenir de doublons.")


type ProviderProposalV2 = ClaimsProposalV2 | AbstentionProposalV2


@dataclass(frozen=True)
class PartialAbstentionAuthorization:
    """Request-scoped authorization supplied by a trusted upstream decision.

    The resolver does not mint this permission from ``partially_answerable``.
    Its basis must exactly match the provider's proposal and pass context checks.
    """

    request_id: str
    basis: tuple[AbstentionBasis, ...]

    def __post_init__(self) -> None:
        _require_text("request_id", self.request_id)
        if not isinstance(self.basis, tuple) or not self.basis:
            raise ValueError("Une autorisation partielle exige une base non vide.")
        if any(not isinstance(item, AbstentionBasis) for item in self.basis):
            raise TypeError("basis doit contenir des AbstentionBasis.")
        keys = [(item.code, reference_id) for item in self.basis for reference_id in item.reference_ids]
        if len(keys) != len(set(keys)):
            raise ValueError("Une autorisation partielle ne peut pas répéter une référence de base.")


@dataclass(frozen=True)
class GenerationDecision:
    """VANTIQ-owned terminal decision after proposal validation."""

    request_id: str
    status: DecisionStatus
    answerability_status: AnswerabilityStatus
    response_language: ResponseLanguage
    accepted_claims: tuple[GeneratedClaim, ...] = ()
    abstention_basis: tuple[AbstentionBasis, ...] = ()
    rejection_codes: tuple[DecisionRejectionCode, ...] = ()

    def __post_init__(self) -> None:
        _require_text("request_id", self.request_id)
        if self.status not in ("answer", "partial", "abstain", "rejected"):
            raise ValueError("status de décision non autorisé.")
        if self.answerability_status not in (ANSWERABILITY_FULL, ANSWERABILITY_PARTIAL, ANSWERABILITY_NONE):
            raise ValueError("answerability_status non autorisé.")
        if self.response_language not in ("fr", "en"):
            raise ValueError("response_language doit valoir fr ou en.")
        if not isinstance(self.accepted_claims, tuple) or any(
            not isinstance(claim, GeneratedClaim) for claim in self.accepted_claims
        ):
            raise TypeError("accepted_claims doit être un tuple de GeneratedClaim.")
        if not isinstance(self.abstention_basis, tuple) or any(
            not isinstance(basis, AbstentionBasis) for basis in self.abstention_basis
        ):
            raise TypeError("abstention_basis doit contenir des AbstentionBasis.")
        if not isinstance(self.rejection_codes, tuple):
            raise TypeError("rejection_codes doit être un tuple immuable.")
        if len(self.rejection_codes) != len(set(self.rejection_codes)):
            raise ValueError("rejection_codes ne peut contenir de doublons.")
        if any(code not in _REJECTION_CODES for code in self.rejection_codes):
            raise ValueError("rejection_codes contient un code non autorisé.")

        if self.status == "answer":
            if self.answerability_status != ANSWERABILITY_FULL or not self.accepted_claims:
                raise ValueError("answer exige un contexte fully_answerable et des claims acceptées.")
            if self.abstention_basis or self.rejection_codes:
                raise ValueError("answer ne peut contenir de base d'abstention ou de code de rejet.")
        elif self.status == "partial":
            if self.answerability_status == ANSWERABILITY_NONE or not self.accepted_claims:
                raise ValueError("partial exige un contexte répondable et au moins une claim acceptée.")
            if self.abstention_basis:
                raise ValueError("partial ne peut contenir une base d'abstention.")
        elif self.status == "abstain":
            if self.answerability_status == ANSWERABILITY_FULL:
                raise ValueError("Une abstention V2 n'est pas permise sur un contexte fully_answerable.")
            if self.accepted_claims or self.rejection_codes:
                raise ValueError("abstain ne peut contenir de claim ou de code de rejet.")
            if self.answerability_status == ANSWERABILITY_PARTIAL and not self.abstention_basis:
                raise ValueError("Une abstention partielle exige une base autorisée.")
        elif self.status == "rejected":
            if self.accepted_claims or self.abstention_basis or not self.rejection_codes:
                raise ValueError("rejected exige des codes de rejet et aucun contenu rendable.")

