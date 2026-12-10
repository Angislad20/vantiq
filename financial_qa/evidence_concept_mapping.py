"""Catalogue versionné et liens shadow entre preuves et concepts financiers."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import TypeVar

from financial_qa.contracts_evidence_mapping import (
    EvidenceConceptLink,
    EvidenceFamily,
    EvidenceMappingContractError,
    LinkStatus,
    RelationshipOrigin,
    RelationshipRole,
    validate_link_collection,
)
from financial_qa.evidence_models import EvidencePackage, MetricEvidence, ObservationEvidence
from financial_qa.question_classifier import CONCEPT_CATALOGUE, MetricConceptRef

RELATIONSHIP_VERSION = "evidence-concept-link-v1"


class ConceptCatalogueError(ValueError):
    """Erreur de version ou de contenu du catalogue conceptuel."""


class UnknownConceptKeyError(ConceptCatalogueError):
    """Clé conceptuelle absente du catalogue canonique."""


class EvidenceConceptMappingError(ValueError):
    """Entrée EvidencePackage invalide pour la création du sidecar."""


@dataclass(frozen=True)
class ConceptCatalogueEntry:
    """Entrée de lecture du catalogue existant, alias compris."""

    patterns: tuple[str, ...]
    reference: MetricConceptRef


@dataclass(frozen=True)
class ConceptCodeMembership:
    """Appartenance explicite d'un code à un concept et à une famille de preuve."""

    concept_key: str
    code: str
    evidence_family: EvidenceFamily
    declared_role: RelationshipRole | None


class MetricConceptCatalogue:
    """Vue consultable et versionnée du catalogue du classificateur existant."""

    def __init__(
        self,
        entries: tuple[tuple[tuple[str, ...], MetricConceptRef], ...] = CONCEPT_CATALOGUE,
    ) -> None:
        by_key: dict[str, ConceptCatalogueEntry] = {}
        memberships: dict[tuple[str, str], list[ConceptCodeMembership]] = {}
        version_payload: list[dict[str, object]] = []

        for patterns, reference in entries:
            if re.fullmatch(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$", reference.concept_key) is None:
                raise ConceptCatalogueError("concept_key invalide dans le catalogue.")
            if reference.concept_key in by_key:
                raise ConceptCatalogueError(f"concept_key dupliquée dans le catalogue : {reference.concept_key}.")
            if any(not pattern for pattern in patterns):
                raise ConceptCatalogueError("Le catalogue contient un alias vide.")
            all_codes = (*reference.observation_codes, *reference.calculated_codes)
            if any(re.fullmatch(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$", code) is None for code in all_codes):
                raise ConceptCatalogueError("Le catalogue contient un code invalide.")
            entry = ConceptCatalogueEntry(tuple(patterns), reference)
            by_key[reference.concept_key] = entry
            version_payload.append(
                {
                    "patterns": list(entry.patterns),
                    "concept_key": reference.concept_key,
                    "label_fr": reference.label_fr,
                    "kind": reference.kind,
                    "observation_codes": list(reference.observation_codes),
                    "calculated_codes": list(reference.calculated_codes),
                    "statements": list(reference.statements),
                }
            )
            for code in dict.fromkeys(reference.observation_codes):
                memberships.setdefault(("observation", code), []).append(
                    ConceptCodeMembership(reference.concept_key, code, "observation", None)
                )
            for code in dict.fromkeys(reference.calculated_codes):
                memberships.setdefault(("calculated_metric", code), []).append(
                    ConceptCodeMembership(reference.concept_key, code, "calculated_metric", None)
                )

        if not by_key:
            raise ConceptCatalogueError("Le catalogue conceptuel ne peut pas être vide.")

        encoded = json.dumps(version_payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("utf-8")
        self._version = f"sha256:{hashlib.sha256(encoded).hexdigest()}"
        self._by_key = MappingProxyType(by_key)
        self._memberships = MappingProxyType({key: tuple(value) for key, value in memberships.items()})

    @property
    def version(self) -> str:
        """Empreinte du contenu et de l'ordre du catalogue canonique."""
        return self._version

    @property
    def concepts(self) -> tuple[ConceptCatalogueEntry, ...]:
        """Entrées immuables dans l'ordre employé par le classificateur."""
        return tuple(self._by_key.values())

    def get(self, concept_key: str) -> MetricConceptRef:
        """Retourne la référence existante ou refuse une clé inconnue."""
        try:
            return self._by_key[concept_key].reference
        except KeyError as exc:
            raise UnknownConceptKeyError(f"Concept absent du catalogue : {concept_key}.") from exc

    def entry(self, concept_key: str) -> ConceptCatalogueEntry:
        """Retourne la référence et les alias du catalogue sans les recopier."""
        try:
            return self._by_key[concept_key]
        except KeyError as exc:
            raise UnknownConceptKeyError(f"Concept absent du catalogue : {concept_key}.") from exc

    def concepts_for_code(
        self,
        code: str,
        *,
        evidence_family: EvidenceFamily,
    ) -> tuple[ConceptCodeMembership, ...]:
        """Recherche un code exact ; le rôle reste non défini par le catalogue actuel."""
        if evidence_family not in ("observation", "calculated_metric"):
            raise ConceptCatalogueError("Famille de preuve inconnue.")
        return self._memberships.get((evidence_family, code), ())


@dataclass(frozen=True)
class EvidenceConceptMappingIssue:
    """Diagnostic sans montant ni texte documentaire."""

    reason_code: str
    evidence_id: str | None = None
    concept_key: str | None = None

    def __post_init__(self) -> None:
        for value, field_name in (
            (self.reason_code, "reason_code"),
            (self.evidence_id, "evidence_id"),
            (self.concept_key, "concept_key"),
        ):
            if value is not None and re.fullmatch(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$", value) is None:
                raise EvidenceConceptMappingError(f"{field_name} invalide.")


@dataclass(frozen=True)
class EvidenceConceptMappingResult:
    """Résultat déterministe latéral ; aucune décision QA n'est modifiée."""

    request_id: str
    concept_catalogue_version: str
    relationship_version: str
    requested_entity_id: str
    entity_resolution_status: str
    requested_fiscal_years: tuple[int, ...]
    requested_concept_keys: tuple[str, ...]
    source_evidence_families: tuple[tuple[str, EvidenceFamily], ...]
    links: tuple[EvidenceConceptLink, ...]
    issues: tuple[EvidenceConceptMappingIssue, ...]

    @property
    def source_evidence_ids(self) -> tuple[str, ...]:
        """Source IDs déclarés avec leur famille, dans l'ordre du sidecar."""
        return tuple(evidence_id for evidence_id, _ in self.source_evidence_families)

    def __post_init__(self) -> None:
        tuple_fields = (
            self.requested_fiscal_years,
            self.requested_concept_keys,
            self.source_evidence_families,
            self.links,
            self.issues,
        )
        if any(not isinstance(value, tuple) for value in tuple_fields):
            raise EvidenceConceptMappingError("Les collections du résultat doivent être des tuples immuables.")
        if re.fullmatch(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$", self.request_id) is None:
            raise EvidenceConceptMappingError("request_id invalide.")
        if self.requested_entity_id and re.fullmatch(
            r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$", self.requested_entity_id
        ) is None:
            raise EvidenceConceptMappingError("requested_entity_id invalide.")
        if self.entity_resolution_status not in {"resolved", "assumed_single_entity_corpus", "out_of_corpus"}:
            raise EvidenceConceptMappingError("entity_resolution_status inconnu.")
        if any(isinstance(year, bool) or not isinstance(year, int) or year < 1 for year in self.requested_fiscal_years):
            raise EvidenceConceptMappingError("requested_fiscal_years doit contenir des années positives.")
        if len(self.requested_fiscal_years) != len(set(self.requested_fiscal_years)):
            raise EvidenceConceptMappingError("requested_fiscal_years contient des doublons.")
        for value in self.requested_concept_keys:
            if re.fullmatch(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$", value) is None:
                raise EvidenceConceptMappingError("Identifiant de concept ou de preuve invalide.")
        if len(self.requested_concept_keys) != len(set(self.requested_concept_keys)):
            raise EvidenceConceptMappingError("requested_concept_keys contient des doublons.")
        source_families: dict[str, EvidenceFamily] = {}
        for source in self.source_evidence_families:
            if not isinstance(source, tuple) or len(source) != 2:
                raise EvidenceConceptMappingError("Chaque source doit associer un identifiant et une famille.")
            evidence_id, family = source
            if re.fullmatch(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$", evidence_id) is None:
                raise EvidenceConceptMappingError("Identifiant de preuve invalide.")
            if family not in ("observation", "calculated_metric"):
                raise EvidenceConceptMappingError("Famille de source invalide.")
            if evidence_id in source_families:
                raise EvidenceConceptMappingError("source_evidence_families contient des doublons.")
            source_families[evidence_id] = family
        try:
            validate_link_collection(
                self.links,
                expected_catalogue_version=self.concept_catalogue_version,
                expected_relationship_version=self.relationship_version,
            )
        except EvidenceMappingContractError as exc:
            raise EvidenceConceptMappingError(str(exc)) from exc
        requested_concepts = set(self.requested_concept_keys)
        for link in self.links:
            if link.evidence_id not in source_families:
                raise EvidenceConceptMappingError("Un lien référence une preuve absente de la source déclarée.")
            if source_families[link.evidence_id] != link.evidence_family:
                raise EvidenceConceptMappingError("La famille du lien diffère de celle de sa preuve source.")
            if link.concept_key not in requested_concepts:
                raise EvidenceConceptMappingError("Un lien référence un concept non demandé dans ce paquet.")
            if link.related_evidence_id is not None:
                if source_families.get(link.related_evidence_id) != "calculated_metric":
                    raise EvidenceConceptMappingError("La métrique parente est absente ou de mauvaise famille.")
                if not any(
                    parent.evidence_id == link.related_evidence_id
                    and parent.concept_key == link.concept_key
                    and parent.relationship_role == "calculated_result"
                    for parent in self.links
                ):
                    raise EvidenceConceptMappingError("Le lien de composant n'a pas de résultat calculé parent.")


_EvidenceRecord = TypeVar("_EvidenceRecord", ObservationEvidence, MetricEvidence)


_OBSERVATION_CONFIRMING_STATUSES = frozenset({"reviewed"})
_METRIC_CONFIRMING_STATUSES = frozenset({"reliable"})
_UNSAFE_SOURCE_MARKERS = frozenset(
    {
        "conditional",
        "excluded",
        "isolated_unconfirmed",
        "needs_human_review",
        "needs_review",
        "unavailable",
        "unconfirmed",
        "unknown",
    }
)


class EvidenceConceptMapper:
    """Crée des liens shadow à partir des codes et références structurés exacts."""

    def __init__(
        self,
        catalogue: MetricConceptCatalogue | None = None,
        *,
        relationship_version: str = RELATIONSHIP_VERSION,
    ) -> None:
        self.catalogue = catalogue or MetricConceptCatalogue()
        if re.fullmatch(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$", relationship_version) is None:
            raise EvidenceConceptMappingError("relationship_version invalide.")
        self.relationship_version = relationship_version

    def build(self, package: EvidencePackage) -> EvidenceConceptMappingResult:
        requested_keys = tuple(dict.fromkeys(package.classified_intent.requested_metrics))
        concepts = tuple(self.catalogue.get(key) for key in requested_keys)
        observations = tuple(package.financial_observations)
        metrics = tuple(package.calculated_metrics)
        observation_by_id = self._unique_evidence_index(observations, "evidence_id")
        metric_by_id = self._unique_evidence_index(metrics, "metric_evidence_id")
        self._reject_cross_family_id_collisions(observation_by_id, metric_by_id)

        if not requested_keys:
            issue = EvidenceConceptMappingIssue("no_requested_concepts")
            return EvidenceConceptMappingResult(
                request_id=package.question_id,
                concept_catalogue_version=self.catalogue.version,
                relationship_version=self.relationship_version,
                requested_entity_id=package.classified_intent.entity,
                entity_resolution_status=package.classified_intent.entity_status,
                requested_fiscal_years=package.classified_intent.fiscal_years,
                requested_concept_keys=(),
                source_evidence_families=tuple(
                    sorted(
                        [*((evidence_id, "observation") for evidence_id in observation_by_id),
                         *((evidence_id, "calculated_metric") for evidence_id in metric_by_id)]
                    )
                ),
                links=(),
                issues=(issue,),
            )

        links: list[EvidenceConceptLink] = []
        issues: list[EvidenceConceptMappingIssue] = []
        component_relations: set[tuple[str, str]] = set()
        metric_links_by_relation: dict[tuple[str, str], EvidenceConceptLink] = {}
        excluded_evidence_ids: set[str] = set()
        requested_entity = package.classified_intent.entity
        target_entity_known = self._known_entity(requested_entity)
        request_entity_resolved = target_entity_known and package.classified_intent.entity_status == "resolved"

        for metric in sorted(metrics, key=lambda item: (item.metric_evidence_id, item.metric_code)):
            if target_entity_known and self._known_entity(metric.entity_id) and metric.entity_id != requested_entity:
                issues.append(
                    EvidenceConceptMappingIssue("evidence_entity_mismatch", evidence_id=metric.metric_evidence_id)
                )
                excluded_evidence_ids.add(metric.metric_evidence_id)
                continue
            matching_concepts = tuple(
                concept
                for concept in concepts
                if metric.metric_code in concept.calculated_codes
            )
            if not matching_concepts:
                continue
            global_memberships = self.catalogue.concepts_for_code(
                metric.metric_code,
                evidence_family="calculated_metric",
            )
            for concept in matching_concepts:
                concept_key = concept.concept_key
                is_ambiguous_code = len(global_memberships) != 1
                link = self._make_link(
                    evidence_id=metric.metric_evidence_id,
                    concept=concept,
                    relationship_role="calculated_result",
                    link_status=self._status_for_metric(
                        metric,
                        ambiguous=is_ambiguous_code,
                        request_entity_resolved=request_entity_resolved,
                    ),
                    relationship_origin="financial_qa_concept_catalogue",
                    relationship_rule_id="calculated_code_membership_v1",
                    evidence_family="calculated_metric",
                    entity_id=metric.entity_id,
                    fiscal_year=metric.fiscal_year,
                    epistemic_status=metric.epistemic_status,
                    verification_status=metric.verification_status,
                    reliability_level=metric.reliability_level,
                    is_primary_source=None,
                )
                links.append(link)
                metric_links_by_relation[(metric.metric_evidence_id, concept_key)] = link

        for metric in sorted(metrics, key=lambda item: (item.metric_evidence_id, item.metric_code)):
            if metric.metric_evidence_id in excluded_evidence_ids:
                continue
            for concept in concepts:
                parent_link = metric_links_by_relation.get((metric.metric_evidence_id, concept.concept_key))
                if parent_link is None:
                    continue
                input_ids = tuple(dict.fromkeys(metric.numerator_observation_ids + metric.denominator_observation_ids))
                if not input_ids:
                    continue
                for observation_id in input_ids:
                    observation = observation_by_id.get(observation_id)
                    if observation is None:
                        issues.append(
                            EvidenceConceptMappingIssue(
                                "formula_source_not_in_package",
                                evidence_id=observation_id if self._is_identifier(observation_id) else None,
                                concept_key=concept.concept_key,
                            )
                        )
                        continue
                    if observation.metric_code not in concept.observation_codes:
                        issues.append(
                            EvidenceConceptMappingIssue(
                                "formula_source_code_not_in_concept",
                                evidence_id=observation.evidence_id,
                                concept_key=concept.concept_key,
                            )
                        )
                        continue
                    if self._known_entity(observation.entity_id) and self._known_entity(metric.entity_id):
                        if observation.entity_id != metric.entity_id:
                            issues.append(
                                EvidenceConceptMappingIssue(
                                    "formula_source_entity_mismatch",
                                    evidence_id=observation.evidence_id,
                                    concept_key=concept.concept_key,
                                )
                            )
                            continue
                    if target_entity_known and self._known_entity(observation.entity_id):
                        if observation.entity_id != requested_entity:
                            issues.append(
                                EvidenceConceptMappingIssue(
                                    "evidence_entity_mismatch",
                                    evidence_id=observation.evidence_id,
                                    concept_key=concept.concept_key,
                                )
                            )
                            excluded_evidence_ids.add(observation.evidence_id)
                            continue
                    component_relations.add((observation.evidence_id, concept.concept_key))
                    links.append(
                        self._make_link(
                            evidence_id=observation.evidence_id,
                            concept=concept,
                            relationship_role="component_input",
                            link_status=self._component_status(observation, metric, parent_link),
                            relationship_origin="financial_engine_formula",
                            relationship_rule_id="metric_formula_input_ids_v1",
                            evidence_family="observation",
                            entity_id=observation.entity_id,
                            fiscal_year=observation.fiscal_year,
                            epistemic_status=observation.epistemic_status,
                            verification_status=observation.verification_status,
                            reliability_level=observation.reliability_level,
                            is_primary_source=observation.is_primary_source,
                            related_evidence_id=metric.metric_evidence_id,
                            related_fiscal_year=metric.fiscal_year,
                        )
                    )

        for observation in sorted(observations, key=lambda item: (item.evidence_id, item.metric_code)):
            if observation.evidence_id in excluded_evidence_ids:
                continue
            if target_entity_known and self._known_entity(observation.entity_id):
                if observation.entity_id != requested_entity:
                    issues.append(
                        EvidenceConceptMappingIssue("evidence_entity_mismatch", evidence_id=observation.evidence_id)
                    )
                    excluded_evidence_ids.add(observation.evidence_id)
                    continue
            matching_concepts = tuple(
                concept
                for concept in concepts
                if observation.metric_code in concept.observation_codes
            )
            for concept in matching_concepts:
                if (observation.evidence_id, concept.concept_key) in component_relations:
                    continue
                links.append(
                    self._make_link(
                        evidence_id=observation.evidence_id,
                        concept=concept,
                        relationship_role="unknown",
                        link_status=self._status_for_observation(
                            observation,
                            ambiguous_role=True,
                            request_entity_resolved=request_entity_resolved,
                        ),
                        relationship_origin="financial_qa_concept_catalogue",
                        relationship_rule_id="observation_code_membership_v1",
                        evidence_family="observation",
                        entity_id=observation.entity_id,
                        fiscal_year=observation.fiscal_year,
                        epistemic_status=observation.epistemic_status,
                        verification_status=observation.verification_status,
                        reliability_level=observation.reliability_level,
                        is_primary_source=observation.is_primary_source,
                    )
                )

        for observation in observations:
            if observation.evidence_id in excluded_evidence_ids:
                continue
            if not any(observation.metric_code in concept.observation_codes for concept in concepts):
                issues.append(
                    EvidenceConceptMappingIssue(
                        "no_exact_catalogue_code_match",
                        evidence_id=observation.evidence_id,
                    )
                )
        for metric in metrics:
            if metric.metric_evidence_id in excluded_evidence_ids:
                continue
            if not any(metric.metric_code in concept.calculated_codes for concept in concepts):
                issues.append(
                    EvidenceConceptMappingIssue(
                        "no_exact_catalogue_code_match",
                        evidence_id=metric.metric_evidence_id,
                    )
                )
        for evidence in package.retrieval_results.primary_passages + package.retrieval_results.analytical_passages:
            issues.append(
                EvidenceConceptMappingIssue(
                    "unsupported_evidence_family",
                    evidence_id=evidence.passage_id if hasattr(evidence, "passage_id") else evidence.finding_id,
                )
            )
        for evidence in package.analytical_findings:
            issues.append(
                EvidenceConceptMappingIssue("unsupported_evidence_family", evidence_id=evidence.finding_id)
            )

        for concept in concepts:
            if not any(link.concept_key == concept.concept_key for link in links):
                issues.append(
                    EvidenceConceptMappingIssue(
                        "concept_has_no_exact_evidence_match",
                        concept_key=concept.concept_key,
                    )
                )

        ordered_links = tuple(sorted(links, key=lambda item: item.link_id))
        ordered_issues = tuple(
            sorted(
                set(issues),
                key=lambda item: (item.reason_code, item.evidence_id or "", item.concept_key or ""),
            )
        )
        return EvidenceConceptMappingResult(
            request_id=package.question_id,
            concept_catalogue_version=self.catalogue.version,
            relationship_version=self.relationship_version,
            requested_entity_id=package.classified_intent.entity,
            entity_resolution_status=package.classified_intent.entity_status,
            requested_fiscal_years=package.classified_intent.fiscal_years,
            requested_concept_keys=requested_keys,
            source_evidence_families=tuple(
                sorted(
                    [*((evidence_id, "observation") for evidence_id in observation_by_id),
                     *((evidence_id, "calculated_metric") for evidence_id in metric_by_id)]
                )
            ),
            links=ordered_links,
            issues=ordered_issues,
        )

    def _make_link(
        self,
        *,
        evidence_id: str,
        concept: MetricConceptRef,
        relationship_role: RelationshipRole,
        link_status: LinkStatus,
        relationship_origin: RelationshipOrigin,
        relationship_rule_id: str,
        evidence_family: EvidenceFamily,
        entity_id: str | None,
        fiscal_year: int | None,
        epistemic_status: str,
        verification_status: str,
        reliability_level: str,
        is_primary_source: bool | None,
        related_evidence_id: str | None = None,
        related_fiscal_year: int | None = None,
    ) -> EvidenceConceptLink:
        identity = "\x1f".join(
            (
                evidence_id,
                concept.concept_key,
                relationship_role,
                relationship_rule_id,
                related_evidence_id or "",
                self.catalogue.version,
                self.relationship_version,
            )
        )
        link_id = f"ECL-{hashlib.sha256(identity.encode('utf-8')).hexdigest()[:24]}"
        return EvidenceConceptLink(
            link_id=link_id,
            evidence_id=evidence_id,
            concept_key=concept.concept_key,
            relationship_role=relationship_role,
            link_status=link_status,
            relationship_origin=relationship_origin,
            relationship_rule_id=relationship_rule_id,
            concept_catalogue_version=self.catalogue.version,
            relationship_version=self.relationship_version,
            evidence_family=evidence_family,
            entity_id=entity_id,
            fiscal_year=fiscal_year,
            epistemic_status=epistemic_status,
            verification_status=verification_status,
            reliability_level=reliability_level,
            is_primary_source=is_primary_source,
            related_evidence_id=related_evidence_id,
            related_fiscal_year=related_fiscal_year,
        )

    @staticmethod
    def _is_identifier(value: str) -> bool:
        return re.fullmatch(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$", value) is not None

    @staticmethod
    def _known_entity(entity_id: str | None) -> bool:
        return bool(entity_id and entity_id.lower() != "unknown")

    @classmethod
    def _source_has_confirmed_scope(cls, evidence: ObservationEvidence | MetricEvidence) -> bool:
        if not cls._known_entity(evidence.entity_id) or not evidence.fiscal_year:
            return False
        if evidence.epistemic_status != "confirmed":
            return False
        statuses = (
            _OBSERVATION_CONFIRMING_STATUSES
            if isinstance(evidence, ObservationEvidence)
            else _METRIC_CONFIRMING_STATUSES
        )
        if evidence.verification_status not in statuses:
            return False
        if evidence.reliability_level.lower() in _UNSAFE_SOURCE_MARKERS:
            return False
        if isinstance(evidence, ObservationEvidence) and not evidence.is_primary_source:
            return False
        return True

    @classmethod
    def _status_for_observation(
        cls,
        evidence: ObservationEvidence,
        *,
        ambiguous_role: bool,
        request_entity_resolved: bool,
    ) -> LinkStatus:
        if not cls._source_has_confirmed_scope(evidence):
            return "withheld"
        return "candidate" if ambiguous_role or not request_entity_resolved else "confirmed"

    @classmethod
    def _status_for_metric(
        cls,
        evidence: MetricEvidence,
        *,
        ambiguous: bool,
        request_entity_resolved: bool,
    ) -> LinkStatus:
        if not cls._source_has_confirmed_scope(evidence):
            return "withheld"
        return "candidate" if ambiguous or not request_entity_resolved else "confirmed"

    @classmethod
    def _component_status(
        cls,
        observation: ObservationEvidence,
        metric: MetricEvidence,
        parent_link: EvidenceConceptLink,
    ) -> LinkStatus:
        if (
            not cls._source_has_confirmed_scope(observation)
            or not cls._source_has_confirmed_scope(metric)
            or parent_link.link_status == "withheld"
        ):
            return "withheld"
        if parent_link.link_status != "confirmed":
            return "candidate"
        return "confirmed"

    @staticmethod
    def _unique_evidence_index(
        records: tuple[_EvidenceRecord, ...], id_field: str
    ) -> dict[str, _EvidenceRecord]:
        index: dict[str, _EvidenceRecord] = {}
        for record in records:
            evidence_id = getattr(record, id_field)
            if not isinstance(evidence_id, str) or re.fullmatch(
                r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$", evidence_id
            ) is None:
                raise EvidenceConceptMappingError(f"Identifiant de preuve invalide dans {id_field}.")
            if evidence_id in index:
                raise EvidenceConceptMappingError("Identifiant de preuve dupliqué dans EvidencePackage.")
            index[evidence_id] = record
        return index

    @staticmethod
    def _reject_cross_family_id_collisions(
        observation_index: dict[str, ObservationEvidence],
        metric_index: dict[str, MetricEvidence],
    ) -> None:
        if set(observation_index).intersection(metric_index):
            raise EvidenceConceptMappingError("Un identifiant de preuve est partagé entre deux familles.")


def build_evidence_concept_links(
    package: EvidencePackage,
    *,
    catalogue: MetricConceptCatalogue | None = None,
) -> EvidenceConceptMappingResult:
    """Raccourci sans état pour produire le sidecar de correspondances."""
    return EvidenceConceptMapper(catalogue).build(package)
