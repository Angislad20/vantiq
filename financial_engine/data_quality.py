"""Qualification déterministe de la fiabilité et de la provenance des indicateurs."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from financial_engine.data_loader import Observation, SelectionResult

RELIABLE = "reliable"
CONDITIONAL = "conditional"
UNAVAILABLE = "unavailable"
EXCLUDED = "excluded"

VALID_QUALITY_STATUSES: tuple[str, ...] = (RELIABLE, CONDITIONAL, UNAVAILABLE, EXCLUDED)

RATIO_QUANTIZE = Decimal("0.0001")


def format_decimal(value: Decimal | None, unit: str) -> str:
    """Formate un `Decimal` sans notation scientifique selon l'unité de l'indicateur."""
    if value is None:
        return ""
    if unit == "XOF":
        if value == value.to_integral_value():
            return str(int(value))
        return format(value.normalize(), "f")
    quantized = value.quantize(RATIO_QUANTIZE, rounding=ROUND_HALF_UP)
    if quantized == quantized.to_integral_value():
        return str(int(quantized))
    return format(quantized.normalize(), "f")


@dataclass(frozen=True)
class MetricRecord:
    """Enregistrement complet et traçable d'un indicateur financier calculé."""

    entity_id: str
    category: str
    metric_code: str
    metric_label: str
    fiscal_year: int
    numeric_value: Decimal | None
    metric_value: str
    unit: str
    formula: str
    numerator_observation_ids: str
    denominator_observation_ids: str
    source_documents: str
    source_sections: str
    quality_status: str
    quality_notes: str

    def to_csv_row(self) -> dict[str, str]:
        return {
            "entity_id": self.entity_id,
            "category": self.category,
            "metric_code": self.metric_code,
            "metric_label": self.metric_label,
            "fiscal_year": str(self.fiscal_year),
            "metric_value": self.metric_value,
            "unit": self.unit,
            "formula": self.formula,
            "numerator_observation_ids": self.numerator_observation_ids,
            "denominator_observation_ids": self.denominator_observation_ids,
            "source_documents": self.source_documents,
            "source_sections": self.source_sections,
            "quality_status": self.quality_status,
            "quality_notes": self.quality_notes,
        }


def _collect_provenance(
    numerator_selections: list[SelectionResult],
    denominator_selections: list[SelectionResult],
) -> tuple[str, str, str, str]:
    num_obs = [s.observation for s in numerator_selections if s.observation is not None]
    den_obs = [s.observation for s in denominator_selections if s.observation is not None]
    all_obs: list[Observation] = []
    seen_ids: set[str] = set()
    for obs in num_obs + den_obs:
        if obs.observation_id not in seen_ids:
            seen_ids.add(obs.observation_id)
            all_obs.append(obs)

    num_ids = ";".join(dict.fromkeys(o.observation_id for o in num_obs))
    den_ids = ";".join(dict.fromkeys(o.observation_id for o in den_obs))
    docs = ";".join(sorted({o.source_document_id for o in all_obs}))
    sections = ";".join(
        dict.fromkeys(
            f"{o.observation_id}:D{o.document_fiscal_year}/FY{o.fiscal_year}/p{o.page_number}/{o.section}"
            for o in all_obs
        )
    )
    return num_ids, den_ids, docs, sections


def evaluate_inputs_quality(
    numerator_selections: list[SelectionResult],
    denominator_selections: list[SelectionResult],
    *,
    methodological_note: str = "",
    force_conditional: bool = False,
) -> tuple[str, list[str]]:
    """Qualifie les entrées d'un indicateur avant ou après calcul arithmétique.

    Ordre de priorité :
        1. `excluded` : unité non confirmée / isolée ou mélange de natures d'unités.
        2. `unavailable` : observation absente ou cellule vide/tiret non imputée.
        3. `conditional` : anomalie bloquante Phase 2 (jamais `reliable`), écart mineur,
           statut `needs_review`, source comparative seule, précisions mixtes ou
           condition méthodologique explicite.
        4. `reliable` : toutes les observations sont primaires, confirmées, revues et sans écart.
    """
    all_selections = numerator_selections + denominator_selections
    exclusion_reasons: list[str] = []
    unavailable_reasons: list[str] = []

    for sel in all_selections:
        if sel.status in ("unit_unconfirmed", "nature_mismatch"):
            exclusion_reasons.append(sel.reason)
        elif sel.status in ("absent", "missing_value"):
            unavailable_reasons.append(sel.reason)

    if exclusion_reasons:
        return EXCLUDED, exclusion_reasons
    if unavailable_reasons:
        return UNAVAILABLE, unavailable_reasons

    notes: list[str] = []
    is_conditional = force_conditional

    seen_obs: set[str] = set()
    precisions: set[Decimal] = set()

    for sel in all_selections:
        obs = sel.observation
        assert obs is not None
        if obs.observation_id in seen_obs:
            continue
        seen_obs.add(obs.observation_id)

        if obs.rounding_precision_xof is not None:
            precisions.add(obs.rounding_precision_xof)

        if sel.used_comparative_fallback:
            is_conditional = True
            notes.append(
                f"{obs.observation_id} ({obs.statement}.{obs.metric_code}, FY{obs.fiscal_year}) "
                f"provient uniquement de la colonne comparative du document {obs.document_fiscal_year}."
            )

        # Divergence éventuelle avec une publication comparative du même poste/exercice.
        for comp in sel.comparative_observations:
            if (
                comp.has_reported_monetary_value
                and obs.has_reported_monetary_value
                and comp.amount_xof != obs.amount_xof
            ):
                is_conditional = True
                diff = (obs.amount_xof or Decimal(0)) - (comp.amount_xof or Decimal(0))
                notes.append(
                    f"Divergence inter-documents sur {obs.statement}.{obs.metric_code} FY{obs.fiscal_year} : "
                    f"{obs.observation_id} (D{obs.document_fiscal_year}) = {obs.amount_xof} XOF vs "
                    f"{comp.observation_id} (D{comp.document_fiscal_year}) = {comp.amount_xof} XOF "
                    f"(écart {diff:+} XOF)."
                )

        if obs.worst_check_status == "blocking_failure":
            is_conditional = True
            checks_txt = ", ".join(obs.substantive_flagged_checks) or "blocking_failure"
            notes.append(
                f"Anomalie bloquante Phase 2 sur {obs.observation_id} ({obs.statement}.{obs.metric_code}, "
                f"FY{obs.fiscal_year}) [{checks_txt}] : indicateur non fiable sans justification, "
                "maintenu à titre conditionnel sans arbitrage."
            )
        elif obs.worst_check_status == "minor_difference":
            is_conditional = True
            checks_txt = ", ".join(obs.substantive_flagged_checks) or "minor_difference"
            notes.append(
                f"Écart mineur Phase 2 sur {obs.observation_id} ({obs.statement}.{obs.metric_code}, "
                f"FY{obs.fiscal_year}) [{checks_txt}]."
            )
        elif obs.verification_status == "needs_review":
            is_conditional = True
            notes.append(
                f"Observation {obs.observation_id} ({obs.statement}.{obs.metric_code}, FY{obs.fiscal_year}) "
                "marquée needs_review."
            )

    if len(precisions) > 1:
        is_conditional = True
        ordered = ", ".join(f"{int(p) if p == p.to_integral_value() else p} XOF" for p in sorted(precisions))
        notes.append(f"Précisions d'arrondi mixtes entre composantes ({ordered}).")

    if methodological_note:
        if force_conditional:
            is_conditional = True
        notes.append(methodological_note)

    return (CONDITIONAL if is_conditional else RELIABLE), notes


def make_metric_record(
    *,
    entity_id: str,
    category: str,
    metric_code: str,
    metric_label: str,
    fiscal_year: int,
    unit: str,
    formula: str,
    numerator_selections: list[SelectionResult],
    denominator_selections: list[SelectionResult],
    value: Decimal | None,
    quality_status: str,
    notes: list[str],
) -> MetricRecord:
    """Construit un `MetricRecord` normalisé et vérifie la cohérence valeur/statut."""
    if quality_status not in VALID_QUALITY_STATUSES:
        raise ValueError(f"quality_status invalide : {quality_status!r}")
    if quality_status in (UNAVAILABLE, EXCLUDED) and value is not None:
        raise ValueError(f"Un indicateur {quality_status} ne doit pas exposer de valeur numérique ({metric_code}).")
    if quality_status in (RELIABLE, CONDITIONAL) and value is None:
        raise ValueError(f"Un indicateur {quality_status} doit avoir une valeur numérique ({metric_code}).")

    num_ids, den_ids, docs, sections = _collect_provenance(numerator_selections, denominator_selections)
    dedup_notes = list(dict.fromkeys(n.strip() for n in notes if n and n.strip()))
    return MetricRecord(
        entity_id=entity_id,
        category=category,
        metric_code=metric_code,
        metric_label=metric_label,
        fiscal_year=fiscal_year,
        numeric_value=value,
        metric_value=format_decimal(value, unit),
        unit=unit,
        formula=formula,
        numerator_observation_ids=num_ids,
        denominator_observation_ids=den_ids,
        source_documents=docs,
        source_sections=sections,
        quality_status=quality_status,
        quality_notes=" ".join(dedup_notes),
    )


def compute_ratio_metric(
    *,
    entity_id: str,
    category: str,
    metric_code: str,
    metric_label: str,
    fiscal_year: int,
    unit: str,
    formula: str,
    numerator_selections: list[SelectionResult],
    denominator_selections: list[SelectionResult],
    numerator_fn,
    denominator_fn,
    scale: Decimal = Decimal(1),
    require_positive_denominator: bool = False,
    non_positive_denominator_reason: str = "",
    methodological_note: str = "",
    force_conditional: bool = False,
) -> MetricRecord:
    """Évalue un ratio déterministe `Decimal` après validation complète des entrées."""
    status, notes = evaluate_inputs_quality(
        numerator_selections,
        denominator_selections,
        methodological_note=methodological_note,
        force_conditional=force_conditional,
    )
    if status in (UNAVAILABLE, EXCLUDED):
        return make_metric_record(
            entity_id=entity_id,
            category=category,
            metric_code=metric_code,
            metric_label=metric_label,
            fiscal_year=fiscal_year,
            unit=unit,
            formula=formula,
            numerator_selections=numerator_selections,
            denominator_selections=denominator_selections,
            value=None,
            quality_status=status,
            notes=notes,
        )

    num_val: Decimal = numerator_fn()
    den_val: Decimal = denominator_fn()

    if den_val == 0:
        return make_metric_record(
            entity_id=entity_id,
            category=category,
            metric_code=metric_code,
            metric_label=metric_label,
            fiscal_year=fiscal_year,
            unit=unit,
            formula=formula,
            numerator_selections=numerator_selections,
            denominator_selections=denominator_selections,
            value=None,
            quality_status=EXCLUDED,
            notes=[f"Division par zéro exclue : dénominateur nul ({den_val}).", *notes],
        )

    if require_positive_denominator and den_val < 0:
        reason = non_positive_denominator_reason or (
            f"Dénominateur négatif ({den_val} XOF) : ratio économiquement non pertinent, calcul exclu."
        )
        return make_metric_record(
            entity_id=entity_id,
            category=category,
            metric_code=metric_code,
            metric_label=metric_label,
            fiscal_year=fiscal_year,
            unit=unit,
            formula=formula,
            numerator_selections=numerator_selections,
            denominator_selections=denominator_selections,
            value=None,
            quality_status=EXCLUDED,
            notes=[reason, *notes],
        )

    result = (num_val / den_val) * scale
    return make_metric_record(
        entity_id=entity_id,
        category=category,
        metric_code=metric_code,
        metric_label=metric_label,
        fiscal_year=fiscal_year,
        unit=unit,
        formula=formula,
        numerator_selections=numerator_selections,
        denominator_selections=denominator_selections,
        value=result,
        quality_status=status,
        notes=notes,
    )


def compute_linear_metric(
    *,
    entity_id: str,
    category: str,
    metric_code: str,
    metric_label: str,
    fiscal_year: int,
    unit: str,
    formula: str,
    selections: list[SelectionResult],
    value_fn,
    methodological_note: str = "",
    force_conditional: bool = False,
) -> MetricRecord:
    """Évalue un agrégat ou solde additif/soustractif en `Decimal` (sans dénominateur)."""
    status, notes = evaluate_inputs_quality(
        selections,
        [],
        methodological_note=methodological_note,
        force_conditional=force_conditional,
    )
    if status in (UNAVAILABLE, EXCLUDED):
        return make_metric_record(
            entity_id=entity_id,
            category=category,
            metric_code=metric_code,
            metric_label=metric_label,
            fiscal_year=fiscal_year,
            unit=unit,
            formula=formula,
            numerator_selections=selections,
            denominator_selections=[],
            value=None,
            quality_status=status,
            notes=notes,
        )

    return make_metric_record(
        entity_id=entity_id,
        category=category,
        metric_code=metric_code,
        metric_label=metric_label,
        fiscal_year=fiscal_year,
        unit=unit,
        formula=formula,
        numerator_selections=selections,
        denominator_selections=[],
        value=value_fn(),
        quality_status=status,
        notes=notes,
    )
