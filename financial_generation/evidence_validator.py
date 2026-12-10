"""Evidence type, identity and provenance checks for generated claims."""

from __future__ import annotations

from dataclasses import dataclass

from financial_generation.contracts import FinancialContext, GeneratedClaim


@dataclass(frozen=True)
class EvidenceValidationIssue:
    code: str
    message: str
    claim_id: str = ""
    evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class EvidenceValidationResult:
    issues: tuple[EvidenceValidationIssue, ...]
    warnings: tuple[EvidenceValidationIssue, ...]
    evidence_ids: tuple[str, ...]
    semantic_review_required: bool = True

    @property
    def valid(self) -> bool:
        return not self.issues


class EvidenceValidator:
    """Validate claims against the actual evidence objects authorized in context."""

    def validate_claim(self, context: FinancialContext, claim: GeneratedClaim) -> EvidenceValidationResult:
        evidence_by_id = {item.evidence_id: item for item in context.evidence_references}
        issues: list[EvidenceValidationIssue] = []
        warnings: list[EvidenceValidationIssue] = []
        references = []
        for evidence_id in claim.evidence_ids:
            evidence = evidence_by_id.get(evidence_id)
            if evidence is None:
                issues.append(
                    self._issue(
                        "UNKNOWN_EVIDENCE_ID", "La preuve n'existe pas dans le contexte autorisé.", claim, evidence_id
                    )
                )
                continue
            references.append(evidence)
            if evidence.untrusted_content is not True:
                issues.append(
                    self._issue(
                        "EVIDENCE_TRUST_FLAG_INVALID",
                        "Le texte documentaire doit rester marqué comme non fiable.",
                        claim,
                        evidence_id,
                    )
                )
            if evidence.evidence_kind in {"published_fact", "calculated_metric", "analytical_finding"}:
                if not (
                    evidence.document_id
                    or evidence.document_name
                    or evidence.source_observation_ids
                    or evidence.source_metric_id
                ):
                    issues.append(
                        self._issue(
                            "EVIDENCE_PROVENANCE_MISSING",
                            "La preuve ne contient aucun lien de provenance exploitable.",
                            claim,
                            evidence_id,
                        )
                    )

        known = [item for item in references if item.evidence_id in evidence_by_id]
        if claim.claim_type == "published_fact":
            primary = [
                item
                for item in known
                if item.evidence_kind == "published_fact"
                and item.source_kind in {"structured_observation", "primary_document"}
                and item.epistemic_status == "confirmed"
            ]
            if not primary:
                issues.append(
                    self._issue(
                        "PUBLISHED_FACT_WITHOUT_PRIMARY_SOURCE",
                        "Un fait publié exige une preuve documentaire primaire confirmée.",
                        claim,
                    )
                )
            if any(
                item.evidence_kind == "published_fact" and not (item.document_id or item.document_name)
                for item in known
            ):
                issues.append(
                    self._issue(
                        "PUBLISHED_FACT_DOCUMENT_PROVENANCE_MISSING",
                        "Un fait publié doit conserver un nom ou un identifiant de document source.",
                        claim,
                    )
                )
            if any(item.evidence_kind != "published_fact" for item in known):
                issues.append(
                    self._issue(
                        "PUBLISHED_FACT_SOURCE_TYPE_MISMATCH",
                        "Un constat analytique ou une métrique ne peut être présenté comme fait directement publié.",
                        claim,
                    )
                )
            if any(item.epistemic_status != "confirmed" for item in known):
                issues.append(
                    self._issue(
                        "PUBLISHED_FACT_NONCONFIRMED_SOURCE",
                        "Un fait publié ne peut s'appuyer sur une preuve conditionnelle ou contradictoire.",
                        claim,
                    )
                )

        elif claim.claim_type == "calculated_metric":
            metric_id = claim.metric_reference_id
            metric = evidence_by_id.get(metric_id or "")
            if (
                metric_id not in context.metric_reference_ids
                or metric is None
                or metric.evidence_kind != "calculated_metric"
            ):
                issues.append(
                    self._issue(
                        "UNAUTHORIZED_METRIC_REFERENCE",
                        "La métrique n'est pas présente dans les références calculées autorisées.",
                        claim,
                        metric_id or "",
                    )
                )
            elif not metric.source_metric_id or metric.source_metric_id != metric_id:
                issues.append(
                    self._issue(
                        "METRIC_PROVENANCE_MISMATCH",
                        "L'identifiant de source de la métrique est absent ou ne correspond pas à sa référence.",
                        claim,
                        metric_id or "",
                    )
                )
            if not any(item.evidence_kind == "calculated_metric" for item in known):
                issues.append(
                    self._issue(
                        "CALCULATED_METRIC_WITHOUT_METRIC_EVIDENCE",
                        "La claim ne cite pas de preuve calculée par le Financial Engine.",
                        claim,
                    )
                )
            if any(item.epistemic_status != "confirmed" for item in known):
                issues.append(
                    self._issue(
                        "CALCULATED_METRIC_NONCONFIRMED_SOURCE",
                        "Une métrique non confirmée ne peut être présentée comme fait calculé confirmé.",
                        claim,
                    )
                )
            if metric is not None:
                if not metric.source_observation_ids:
                    issues.append(
                        self._issue(
                            "METRIC_SOURCE_OBSERVATIONS_MISSING",
                            "La métrique ne déclare aucune observation financière source.",
                            claim,
                            metric.evidence_id,
                        )
                    )
                for source_id in metric.source_observation_ids:
                    source = evidence_by_id.get(source_id)
                    if source is None:
                        issues.append(
                            self._issue(
                                "METRIC_SOURCE_OBSERVATION_NOT_AUTHORIZED",
                                "Une observation d'entrée de la métrique n'est pas présente dans le contexte autorisé.",
                                claim,
                                source_id,
                            )
                        )
                    elif source.evidence_kind != "published_fact" or source.source_kind != "structured_observation":
                        issues.append(
                            self._issue(
                                "METRIC_SOURCE_OBSERVATION_TYPE_MISMATCH",
                                "Une observation source de la métrique n'est pas une observation financière publiée.",
                                claim,
                                source_id,
                            )
                        )

        elif claim.claim_type == "analytical_finding":
            if not any(item.evidence_kind == "analytical_finding" for item in known):
                issues.append(
                    self._issue(
                        "ANALYTICAL_FINDING_EVIDENCE_MISSING",
                        "Un constat analytique exige un finding analytique existant.",
                        claim,
                    )
                )
            if any(
                item.evidence_kind == "analytical_finding" and item.epistemic_status != "confirmed" for item in known
            ):
                issues.append(
                    self._issue(
                        "ANALYTICAL_FINDING_NONCONFIRMED_SOURCE",
                        "Un constat analytique non confirmé ne peut être présenté comme établi.",
                        claim,
                    )
                )
            if any(item.evidence_kind == "published_fact" for item in known) and not any(
                item.evidence_kind == "analytical_finding" for item in known
            ):
                issues.append(
                    self._issue(
                        "ANALYTICAL_FINDING_TYPE_MISMATCH",
                        "Un fait documentaire ne remplace pas un constat analytique.",
                        claim,
                    )
                )

        elif claim.claim_type == "limitation":
            supported_limitation = any(
                item.evidence_kind in {"missing_information", "contradiction"}
                or item.epistemic_status != "confirmed"
                or bool(item.reservations)
                for item in known
            )
            if not supported_limitation:
                issues.append(
                    self._issue(
                        "LIMITATION_WITHOUT_LIMITING_EVIDENCE",
                        "Une limitation doit pointer vers une lacune, une contradiction ou une réserve présente.",
                        claim,
                    )
                )

        elif claim.claim_type == "interpretation":
            if not known or all(item.evidence_kind == "missing_information" for item in known):
                issues.append(
                    self._issue(
                        "INTERPRETATION_WITHOUT_SUPPORT",
                        "Une interprétation exige au moins une preuve substantielle.",
                        claim,
                    )
                )
            warnings.append(
                self._issue(
                    "SEMANTIC_REVIEW_REQUIRED",
                    "La présence des IDs ne démontre pas que l'interprétation découle sémantiquement des preuves.",
                    claim,
                )
            )

        elif claim.claim_type == "hypothesis":
            if not known:
                issues.append(
                    self._issue(
                        "HYPOTHESIS_WITHOUT_EVIDENCE",
                        "Une hypothèse doit rester reliée à des preuves existantes.",
                        claim,
                    )
                )
            warnings.append(
                self._issue(
                    "HYPOTHESIS_REVIEW_REQUIRED",
                    "La claim sera explicitement étiquetée comme hypothèse et demande une revue humaine.",
                    claim,
                )
            )

        if any(item.extraction_confidence is not None and item.extraction_confidence < 0.8 for item in known):
            warnings.append(
                self._issue(
                    "LOW_EXTRACTION_CONFIDENCE", "Une preuve présente une confiance d'extraction faible.", claim
                )
            )
        if any(item.language == "unknown" or item.language == "mixed" for item in known):
            warnings.append(
                self._issue(
                    "EVIDENCE_LANGUAGE_UNCERTAIN", "La langue d'au moins une preuve nécessite une revue.", claim
                )
            )

        return EvidenceValidationResult(
            issues=tuple(issues),
            warnings=tuple(warnings),
            evidence_ids=tuple(claim.evidence_ids),
        )

    @staticmethod
    def _issue(
        code: str,
        message: str,
        claim: GeneratedClaim,
        evidence_id: str = "",
    ) -> EvidenceValidationIssue:
        return EvidenceValidationIssue(
            code=code,
            message=message,
            claim_id=claim.claim_id,
            evidence_ids=(evidence_id,) if evidence_id else tuple(claim.evidence_ids),
        )
