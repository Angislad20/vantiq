"""Contrats immuables pour les liens typés entre preuves et concepts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from financial_qa.evidence_models import VALID_EPISTEMIC_STATUSES

RelationshipRole = Literal[
    "direct_observation",
    "calculated_result",
    "component_input",
    "proxy",
    "context_only",
    "unknown",
]
LinkStatus = Literal["confirmed", "candidate", "withheld", "unknown"]
EvidenceFamily = Literal["observation", "calculated_metric"]
RelationshipOrigin = Literal["financial_qa_concept_catalogue", "financial_engine_formula"]

_IDENTIFIER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$")
_RELATIONSHIP_ROLES = frozenset(
    {
        "direct_observation",
        "calculated_result",
        "component_input",
        "proxy",
        "context_only",
        "unknown",
    }
)
_LINK_STATUSES = frozenset({"confirmed", "candidate", "withheld", "unknown"})
_EVIDENCE_FAMILIES = frozenset({"observation", "calculated_metric"})
_RELATIONSHIP_ORIGINS = frozenset({"financial_qa_concept_catalogue", "financial_engine_formula"})


class EvidenceMappingContractError(ValueError):
    """Contrat de lien ou ensemble de liens invalide."""


def _validate_identifier(value: str, field_name: str) -> None:
    if not isinstance(value, str) or _IDENTIFIER_RE.fullmatch(value) is None:
        raise EvidenceMappingContractError(f"{field_name} doit respecter le format d'identifiant du projet.")


def _validate_year(value: int | None, field_name: str) -> None:
    if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
        raise EvidenceMappingContractError(f"{field_name} doit être une année positive ou None.")


@dataclass(frozen=True)
class EvidenceConceptLink:
    """Relation latérale auditée entre une preuve financière et un concept canonique."""

    link_id: str
    evidence_id: str
    concept_key: str
    relationship_role: RelationshipRole
    link_status: LinkStatus
    relationship_origin: RelationshipOrigin
    relationship_rule_id: str
    concept_catalogue_version: str
    relationship_version: str
    evidence_family: EvidenceFamily
    entity_id: str | None
    fiscal_year: int | None
    epistemic_status: str
    verification_status: str
    reliability_level: str
    is_primary_source: bool | None = None
    related_evidence_id: str | None = None
    related_fiscal_year: int | None = None

    def __post_init__(self) -> None:
        for name in (
            "link_id",
            "evidence_id",
            "concept_key",
            "relationship_rule_id",
            "concept_catalogue_version",
            "relationship_version",
        ):
            _validate_identifier(getattr(self, name), name)
        if self.related_evidence_id is not None:
            _validate_identifier(self.related_evidence_id, "related_evidence_id")
        if not isinstance(self.relationship_role, str) or self.relationship_role not in _RELATIONSHIP_ROLES:
            raise EvidenceMappingContractError("relationship_role inconnu.")
        if not isinstance(self.link_status, str) or self.link_status not in _LINK_STATUSES:
            raise EvidenceMappingContractError("link_status inconnu.")
        if not isinstance(self.evidence_family, str) or self.evidence_family not in _EVIDENCE_FAMILIES:
            raise EvidenceMappingContractError("evidence_family inconnu.")
        if not isinstance(self.relationship_origin, str) or self.relationship_origin not in _RELATIONSHIP_ORIGINS:
            raise EvidenceMappingContractError("relationship_origin inconnu.")
        if self.entity_id is not None and (
            not isinstance(self.entity_id, str)
            or (self.entity_id and _IDENTIFIER_RE.fullmatch(self.entity_id) is None)
        ):
            raise EvidenceMappingContractError("entity_id doit respecter le format d'identifiant du projet.")
        _validate_year(self.fiscal_year, "fiscal_year")
        _validate_year(self.related_fiscal_year, "related_fiscal_year")
        if not isinstance(self.epistemic_status, str) or not self.epistemic_status:
            raise EvidenceMappingContractError("epistemic_status ne peut pas être vide.")
        if self.epistemic_status not in VALID_EPISTEMIC_STATUSES:
            raise EvidenceMappingContractError("epistemic_status inconnu.")
        if not isinstance(self.verification_status, str) or not self.verification_status:
            raise EvidenceMappingContractError("verification_status ne peut pas être vide.")
        valid_verification = (
            {"reviewed", "needs_review"}
            if self.evidence_family == "observation"
            else {"reliable", "conditional", "unavailable", "excluded"}
        )
        if self.verification_status not in valid_verification:
            raise EvidenceMappingContractError("verification_status incompatible avec la famille de preuve.")
        if not isinstance(self.reliability_level, str) or not self.reliability_level:
            raise EvidenceMappingContractError("reliability_level ne peut pas être vide.")
        if self.is_primary_source is not None and not isinstance(self.is_primary_source, bool):
            raise EvidenceMappingContractError("is_primary_source doit être un booléen ou None.")
        if self.evidence_family == "observation" and self.is_primary_source is None:
            raise EvidenceMappingContractError("Une observation doit conserver son statut primaire/comparatif.")
        if self.evidence_family == "calculated_metric" and self.is_primary_source is not None:
            raise EvidenceMappingContractError("Une métrique calculée n'a pas de statut de source primaire.")
        if self.relationship_role == "calculated_result" and self.evidence_family != "calculated_metric":
            raise EvidenceMappingContractError("Un résultat calculé doit référencer une métrique calculée.")
        if self.relationship_role == "component_input" and self.evidence_family != "observation":
            raise EvidenceMappingContractError("Une entrée de formule doit référencer une observation.")
        if self.relationship_role == "component_input" and self.related_evidence_id is None:
            raise EvidenceMappingContractError("Un composant de formule doit référencer sa métrique parente.")
        if self.relationship_role != "component_input" and self.related_evidence_id is not None:
            raise EvidenceMappingContractError("Seul un composant de formule peut référencer une métrique parente.")
        if self.related_evidence_id is None and self.related_fiscal_year is not None:
            raise EvidenceMappingContractError("related_fiscal_year exige une métrique parente.")
        if self.relationship_role == "component_input" and self.relationship_origin != "financial_engine_formula":
            raise EvidenceMappingContractError("Un composant de formule doit provenir de la provenance du moteur.")
        if self.link_status == "confirmed":
            if self.epistemic_status != "confirmed" or not self.entity_id or self.fiscal_year is None:
                raise EvidenceMappingContractError("Un lien confirmé exige une preuve et une portée confirmées.")
            expected_status = "reviewed" if self.evidence_family == "observation" else "reliable"
            if self.verification_status != expected_status or self.reliability_level != expected_status:
                raise EvidenceMappingContractError("Un lien confirmé exige un statut de vérification fiable.")
            if self.evidence_family == "observation" and self.is_primary_source is not True:
                raise EvidenceMappingContractError("Une observation comparative ne peut pas porter un lien confirmé.")


def validate_link_collection(
    links: tuple[EvidenceConceptLink, ...],
    *,
    expected_catalogue_version: str,
    expected_relationship_version: str,
) -> tuple[EvidenceConceptLink, ...]:
    """Refuse les doublons et les versions incompatibles sans réordonner les liens."""
    if not isinstance(links, tuple):
        raise EvidenceMappingContractError("Les liens doivent être fournis dans un tuple immuable.")
    _validate_identifier(expected_catalogue_version, "expected_catalogue_version")
    _validate_identifier(expected_relationship_version, "expected_relationship_version")
    seen_ids: set[str] = set()
    seen_relations: set[tuple[str, str, str, str | None]] = set()
    for link in links:
        if not isinstance(link, EvidenceConceptLink):
            raise EvidenceMappingContractError("L'ensemble contient un objet qui n'est pas un EvidenceConceptLink.")
        if link.concept_catalogue_version != expected_catalogue_version:
            raise EvidenceMappingContractError("Version de catalogue incompatible.")
        if link.relationship_version != expected_relationship_version:
            raise EvidenceMappingContractError("Version de relation incompatible.")
        if link.link_id in seen_ids:
            raise EvidenceMappingContractError("link_id dupliqué.")
        relation_key = (link.evidence_id, link.concept_key, link.relationship_role, link.related_evidence_id)
        if relation_key in seen_relations:
            raise EvidenceMappingContractError("Relation preuve-concept dupliquée.")
        seen_ids.add(link.link_id)
        seen_relations.add(relation_key)
    return links
