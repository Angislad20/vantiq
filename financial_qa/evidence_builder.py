"""Assemblage déterministe des preuves, contradictions et lacunes (Phase 4.4).

Principes :
    - Ne recalcule aucun ratio : consomme `data/processed/financial/financial_metrics.csv`.
    - Consomme `filtisac_financial_data_clean.csv` via `FinancialDataset`, les 308 contrôles
      de `financial_validation_checks.csv` et `DualIndexRetriever` (double index séparé).
    - Préserve l'intégralité de la provenance et qualifie chaque preuve parmi les 5 statuts :
      `confirmed`, `conditional`, `unconfirmed`, `contradictory`, `absent_from_corpus`.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import pandas as pd

from document_intelligence.retrieval_models import (
    FLAG_OCR_HUMAN_REVIEW,
    FLAG_UNCONFIRMED_UNIT,
    RELIABILITY_ANALYTICAL_PROVISIONAL,
    RetrievalFilters,
)
from document_intelligence.retriever import (
    VARIANT_BM25_METADATA,
    DualIndexRetriever,
)
from financial_engine.analysis import EntityAnalysis, analyze_entity
from financial_engine.data_loader import FinancialDataset, Observation, load_clean_dataset
from financial_engine.data_quality import CONDITIONAL, EXCLUDED, RELIABLE, UNAVAILABLE, MetricRecord
from financial_qa.evidence_models import (
    EPISTEMIC_ABSENT,
    EPISTEMIC_CONDITIONAL,
    EPISTEMIC_CONFIRMED,
    EPISTEMIC_CONTRADICTORY,
    EPISTEMIC_UNCONFIRMED,
    QTYPE_ANALYTICAL_FINDING,
    QTYPE_CROSS_SOURCE,
    QTYPE_DATA_AVAILABILITY,
    QTYPE_DOCUMENT_FACT,
    SRC_ANALYTICAL_FINDING,
    SRC_PRIMARY_DOCUMENT,
    AnalyticalEvidence,
    ClassifiedIntent,
    ContradictionRecord,
    MetricEvidence,
    MissingInformationRecord,
    ObservationEvidence,
    PassageEvidence,
    RetrievalBundle,
    RoutingPlan,
    SourceReference,
)

CSV_ENCODING = "utf-8-sig"


@dataclass(frozen=True)
class ValidationCheckRow:
    """Ligne typée issue en lecture seule de `financial_validation_checks.csv`."""

    check_id: str
    check_family: str
    check_name: str
    fiscal_year: str
    source_document_ids: str
    observation_ids: str
    inputs_detail: str
    difference_display: str
    status: str
    reason: str
    related_phase1_anomalies: str


def _parse_metric_records_from_csv(metrics_csv_path: Path) -> list[MetricRecord]:
    """Charge `financial_metrics.csv` sans recalculer aucun indicateur."""
    df = pd.read_csv(metrics_csv_path, dtype=str, keep_default_na=False, encoding=CSV_ENCODING)
    records: list[MetricRecord] = []
    for row in df.to_dict(orient="records"):
        val_str = str(row["metric_value"]).strip()
        records.append(
            MetricRecord(
                entity_id=str(row["entity_id"]).strip(),
                category=str(row["category"]).strip(),
                metric_code=str(row["metric_code"]).strip(),
                metric_label=str(row["metric_label"]).strip(),
                fiscal_year=int(str(row["fiscal_year"]).strip()),
                numeric_value=Decimal(val_str) if val_str else None,
                metric_value=val_str,
                unit=str(row["unit"]).strip(),
                formula=str(row["formula"]).strip(),
                numerator_observation_ids=str(row["numerator_observation_ids"]).strip(),
                denominator_observation_ids=str(row["denominator_observation_ids"]).strip(),
                source_documents=str(row["source_documents"]).strip(),
                source_sections=str(row["source_sections"]).strip(),
                quality_status=str(row["quality_status"]).strip(),
                quality_notes=str(row["quality_notes"]).strip(),
            )
        )
    return records


def _load_validation_checks(checks_csv_path: Path) -> list[ValidationCheckRow]:
    df = pd.read_csv(checks_csv_path, dtype=str, keep_default_na=False, encoding=CSV_ENCODING)
    rows: list[ValidationCheckRow] = []
    for row in df.to_dict(orient="records"):
        rows.append(
            ValidationCheckRow(
                check_id=str(row["check_id"]).strip(),
                check_family=str(row["check_family"]).strip(),
                check_name=str(row["check_name"]).strip(),
                fiscal_year=str(row["fiscal_year"]).strip(),
                source_document_ids=str(row["source_document_ids"]).strip(),
                observation_ids=str(row["observation_ids"]).strip(),
                inputs_detail=str(row["inputs_detail"]).strip(),
                difference_display=str(row["difference_display"]).strip(),
                status=str(row["status"]).strip(),
                reason=str(row["reason"]).strip(),
                related_phase1_anomalies=str(row["related_phase1_anomalies"]).strip(),
            )
        )
    return rows


class EvidenceStore:
    """Dépôt en lecture seule de l'ensemble des sources validées de VANTIQ."""

    def __init__(
        self,
        *,
        workspace_root: Path,
        dataset: FinancialDataset,
        metrics: list[MetricRecord],
        analyses_by_entity: dict[str, EntityAnalysis],
        checks: list[ValidationCheckRow],
        retriever: DualIndexRetriever,
    ) -> None:
        self.workspace_root = workspace_root
        self.dataset = dataset
        self.metrics = list(metrics)
        self.metrics_by_key: dict[tuple[str, str, int], MetricRecord] = {
            (m.entity_id, m.metric_code, m.fiscal_year): m for m in metrics
        }
        self.analyses_by_entity = analyses_by_entity
        self.checks = list(checks)
        self.checks_by_id: dict[str, ValidationCheckRow] = {c.check_id: c for c in checks}
        self.retriever = retriever

    @classmethod
    def from_workspace(cls, workspace_root: Path) -> EvidenceStore:
        clean_csv = workspace_root / "data" / "processed" / "validation" / "filtisac_financial_data_clean.csv"
        metrics_csv = workspace_root / "data" / "processed" / "financial" / "financial_metrics.csv"
        checks_csv = workspace_root / "data" / "processed" / "validation" / "financial_validation_checks.csv"

        dataset = load_clean_dataset(clean_csv)
        metrics = _parse_metric_records_from_csv(metrics_csv)
        analyses = {eid: analyze_entity(dataset, eid, metrics) for eid in dataset.list_entities()}
        checks = _load_validation_checks(checks_csv)
        retriever = DualIndexRetriever.from_workspace(workspace_root)
        return cls(
            workspace_root=workspace_root,
            dataset=dataset,
            metrics=metrics,
            analyses_by_entity=analyses,
            checks=checks,
            retriever=retriever,
        )


def _qualify_observation_epistemic(obs: Observation, all_same_key: list[Observation]) -> tuple[str, list[str]]:
    res: list[str] = []
    if obs.unit_confirmed == "false" or obs.is_isolated:
        res.append(obs.isolation_reason or f"Unité non confirmée ({obs.unit_label}).")
        return EPISTEMIC_UNCONFIRMED, res

    if obs.missing_status != "reported":
        res.append(f"Cellule non chiffrée ({obs.missing_status}) : jamais remplacée par zéro.")
        return EPISTEMIC_CONDITIONAL, res

    # Contradiction avec une autre publication du même poste/exercice
    if obs.amount_xof is not None:
        for other in all_same_key:
            if (
                other.observation_id != obs.observation_id
                and other.amount_xof is not None
                and other.amount_xof != obs.amount_xof
            ):
                res.append(
                    f"Divergence inter-documents avec {other.observation_id} (D{other.document_fiscal_year} : "
                    f"{other.amount_reported} {other.unit_label})."
                )
                return EPISTEMIC_CONTRADICTORY, res

    if obs.worst_check_status == "blocking_failure":
        res.append(f"Contrôle bloquant Phase 2 : {', '.join(obs.flagged_check_ids)}.")
        return EPISTEMIC_CONTRADICTORY, res

    if obs.worst_check_status == "minor_difference":
        res.append(f"Écart mineur Phase 2 : {', '.join(obs.substantive_flagged_checks)}.")
        return EPISTEMIC_CONDITIONAL, res

    if not obs.is_primary_source:
        res.append(
            f"Colonne comparative du document {obs.document_fiscal_year} (pas de PDF primaire {obs.fiscal_year})."
        )
        return EPISTEMIC_CONDITIONAL, res

    if obs.verification_status == "needs_review":
        res.append("Document PDF 2023 scanné (revue visuelle Phase 1, OCR requiert vérification).")
        return EPISTEMIC_CONDITIONAL, res

    return EPISTEMIC_CONFIRMED, res


def _to_observation_evidence(obs: Observation, same_key_obs: list[Observation]) -> ObservationEvidence:
    ep_status, reservations = _qualify_observation_epistemic(obs, same_key_obs)
    if obs.quality_note and obs.quality_note not in reservations:
        reservations.append(obs.quality_note)

    rel_level = (
        "isolated_unconfirmed"
        if (obs.is_isolated or obs.unit_confirmed == "false")
        else ("blocking_flagged" if obs.worst_check_status == "blocking_failure" else obs.verification_status)
    )
    return ObservationEvidence(
        evidence_id=obs.observation_id,
        source_kind="structured_observation",
        entity_id=obs.entity_id,
        fiscal_year=obs.fiscal_year,
        statement=obs.statement,
        metric_code=obs.metric_code,
        reported_label=obs.reported_label,
        raw_value=obs.raw_value,
        amount_xof=str(obs.amount_xof) if obs.amount_xof is not None else "",
        percentage_value=str(obs.percentage_value) if obs.percentage_value is not None else "",
        per_share_xof=str(obs.per_share_xof) if obs.per_share_xof is not None else "",
        unit_label=obs.unit_label,
        missing_status=obs.missing_status,
        is_primary_source=obs.is_primary_source,
        document=obs.source_document_id,
        page_number=obs.page_number,
        section=obs.section,
        reliability_level=rel_level,
        verification_status=obs.verification_status,
        epistemic_status=ep_status,
        flagged_check_ids=obs.substantive_flagged_checks,
        reservations=tuple(dict.fromkeys(reservations)),
    )


def _metric_epistemic_status(m: MetricRecord) -> str:
    if m.quality_status == RELIABLE:
        return EPISTEMIC_CONFIRMED
    if m.quality_status == CONDITIONAL:
        if "bloquant" in m.quality_notes.lower() or "cash-bs-cf-fy2023" in m.quality_notes.lower():
            return EPISTEMIC_CONDITIONAL
        return EPISTEMIC_CONDITIONAL
    if m.quality_status == EXCLUDED:
        if "unité non confirmée" in m.quality_notes.lower():
            return EPISTEMIC_UNCONFIRMED
        return EPISTEMIC_CONDITIONAL
    return EPISTEMIC_ABSENT


def _to_metric_evidence(m: MetricRecord) -> MetricEvidence:
    num_ids = tuple(x for x in m.numerator_observation_ids.split(";") if x)
    den_ids = tuple(x for x in m.denominator_observation_ids.split(";") if x)
    ep_status = _metric_epistemic_status(m)
    res = (m.quality_notes,) if m.quality_notes else ()
    return MetricEvidence(
        metric_evidence_id=f"METRIC-{m.metric_code}-FY{m.fiscal_year}",
        source_kind="financial_engine_metric",
        entity_id=m.entity_id,
        category=m.category,
        metric_code=m.metric_code,
        metric_label=m.metric_label,
        fiscal_year=m.fiscal_year,
        metric_value=m.metric_value,
        unit=m.unit,
        formula=m.formula,
        numerator_observation_ids=num_ids,
        denominator_observation_ids=den_ids,
        document=m.source_documents,
        page_number=1 if m.source_documents else None,
        section=m.source_sections,
        reliability_level=m.quality_status,
        verification_status=m.quality_status,
        epistemic_status=ep_status,
        reservations=res,
    )


def _target_observation_codes(intent: ClassifiedIntent, plan: RoutingPlan) -> tuple[str, ...]:
    codes = list(intent.requested_observation_codes)
    if intent.question_type == QTYPE_CROSS_SOURCE:
        if intent.is_causal_question and "net_income" in intent.requested_metrics:
            for c in (
                "revenue_statement",
                "ebitda_ebe",
                "operating_income",
                "financial_income",
                "financial_expenses",
                "financial_result",
                "ordinary_activities_result",
                "hao_result",
                "income_tax",
                "net_income_income_statement",
                "operating_cash_flow",
                "investing_cash_flow",
                "financial_assets",
            ):
                if c not in codes:
                    codes.append(c)
        if intent.is_evaluative_claim:
            for c in (
                "revenue",
                "revenue_statement",
                "ebitda_ebe",
                "operating_income",
                "cafg",
                "operating_working_capital_change",
                "operating_cash_flow",
                "hao_result",
                "net_income_income_statement",
            ):
                if c not in codes:
                    codes.append(c)
        if "post_distribution_pro_forma" in intent.requested_metrics:
            for c in (
                "cash_assets",
                "cash_liabilities",
                "net_cash_closing",
                "dividend_proposed",
                "share_premium_distribution",
                "total_distribution",
                "equity_total",
            ):
                if c not in codes:
                    codes.append(c)
    if plan.question_type == QTYPE_ANALYTICAL_FINDING and not codes:
        for c in ("net_cash_closing", "new_borrowings", "ordinary_activities_result", "dividend_proposed"):
            if c not in codes:
                codes.append(c)
    return tuple(dict.fromkeys(codes))


def _target_calculated_codes(intent: ClassifiedIntent, plan: RoutingPlan) -> tuple[str, ...]:
    codes = list(intent.requested_calculated_codes)
    if intent.question_type == QTYPE_CROSS_SOURCE:
        if intent.is_causal_question and "net_income" in intent.requested_metrics:
            for c in (
                "revenue_growth",
                "ebitda_growth",
                "operating_income_growth",
                "operating_income_change_xof",
                "net_income_growth",
                "net_income_change_xof",
                "net_margin",
                "operating_margin",
                "roa",
                "operating_roa",
                "ordinary_roa",
            ):
                if c not in codes:
                    codes.append(c)
        if intent.is_evaluative_claim:
            for c in (
                "revenue_growth",
                "revenue_change_xof",
                "ebitda_growth",
                "ebitda_margin",
                "operating_margin",
                "operating_roa",
                "operating_income_growth",
                "ebitda_cash_conversion",
                "net_income_growth",
            ):
                if c not in codes:
                    codes.append(c)
    elif plan.question_type == QTYPE_DATA_AVAILABILITY:
        for c in (
            "current_ratio",
            "quick_ratio",
            "operating_working_capital_bfr",
            "free_cash_flow_organic_capex",
            "dividend_payout_ratio",
        ):
            if c not in codes:
                codes.append(c)
    return tuple(dict.fromkeys(codes))


def _detect_contradictions(
    *,
    intent: ClassifiedIntent,
    observations: list[ObservationEvidence],
    metrics: list[MetricEvidence],
    analytical: list[AnalyticalEvidence],
    dataset: FinancialDataset,
) -> list[ContradictionRecord]:
    contradictions: list[ContradictionRecord] = []
    seen_ids: set[str] = set()

    def add_c(rec: ContradictionRecord) -> None:
        if rec.contradiction_id not in seen_ids:
            seen_ids.add(rec.contradiction_id)
            contradictions.append(rec)

    obs_ids = {o.evidence_id for o in observations}
    obs_codes = {o.metric_code for o in observations}
    anal_ids = {a.finding_id for a in analytical}
    fys = set(intent.fiscal_years) or {o.fiscal_year for o in observations}

    # 1. A001 : Écart CA 2023 (section 1 vs compte de résultat)
    if (2023 in fys and ("revenue" in obs_codes or "revenue_statement" in obs_codes)) or "ANOM-A001" in anal_ids:
        add_c(
            ContradictionRecord(
                contradiction_id="CONTR-A001-REV-2023",
                contradiction_type="cross_statement_difference",
                fiscal_year=2023,
                description=(
                    "Écart de 1 kFCFA entre le chiffre d'affaires annuel (section 1) et le chiffre d'affaires "
                    "du compte de résultat en 2023, reproduit dans les comparatifs du PDF 2024."
                ),
                source_a="OBS-0005 (Section 1, PDF 2023 & OBS-0010 PDF 2024)",
                value_a="38 214 973 kFCFA",
                source_b="OBS-0169 (Section 3 Compte de résultat, PDF 2023 & OBS-0226 PDF 2024)",
                value_b="38 214 972 kFCFA",
                difference="1 kFCFA",
                epistemic_status=EPISTEMIC_CONTRADICTORY,
                resolution_status="unresolved_preserved",
            )
        )

    # 2. A002 : Écart résultat net 2023 (bilan vs compte de résultat)
    if (
        2023 in fys and ("net_income_balance" in obs_codes or "net_income_income_statement" in obs_codes)
    ) or "ANOM-A002" in anal_ids:
        add_c(
            ContradictionRecord(
                contradiction_id="CONTR-A002-NI-2023",
                contradiction_type="cross_statement_difference",
                fiscal_year=2023,
                description="Écart de 1 kFCFA sur le résultat net 2023 entre le bilan et le compte de résultat.",
                source_a="OBS-0059 (2- BILAN, PDF 2023 & OBS-0087 PDF 2024)",
                value_a="3 075 972 kFCFA",
                source_b="OBS-0207 (3- COMPTE DE RESULTAT, PDF 2023 & OBS-0264 PDF 2024)",
                value_b="3 075 971 kFCFA",
                difference="1 kFCFA",
                epistemic_status=EPISTEMIC_CONTRADICTORY,
                resolution_status="unresolved_preserved",
            )
        )

    # 3. A003 : RAO 2022 inter-documents et arithmétique
    if (2022 in fys and "ordinary_activities_result" in obs_codes) or "ANOM-A003" in anal_ids:
        add_c(
            ContradictionRecord(
                contradiction_id="CONTR-A003-RAO-2022",
                contradiction_type="cross_document_and_arithmetic",
                fiscal_year=2022,
                description=(
                    "Rupture inter-documents et arithmétique sur le RAO 2022 : publié à 779 803 kFCFA en 2022, "
                    "779 804 kFCFA en comparatif 2023, face à -203 064 + 982 869 = 779 805 kFCFA."
                ),
                source_a="OBS-0145 (3- COMPTE DE RESULTAT, PDF 2022)",
                value_a="779 803 kFCFA",
                source_b="OBS-0202 (comparatif PDF 2023) & recalcul EBIT + Résultat financier",
                value_b="779 804 kFCFA / 779 805 kFCFA",
                difference="2 kFCFA vs recalcul (bloquant `IS-RAO-FY2022-D2022`)",
                epistemic_status=EPISTEMIC_CONTRADICTORY,
                resolution_status="unresolved_preserved",
            )
        )

    # 4. A006 / ISSUE-CASH-2023 : Trésorerie 2023 (-10 527 540 vs -10 527 542)
    cash_touched = {"net_cash_closing", "net_cash_opening", "cash_assets", "cash_liabilities"} & obs_codes
    if (2023 in fys and cash_touched) or (
        intent.question_type == QTYPE_ANALYTICAL_FINDING
        and not obs_codes
        and ("ANOM-A006" in anal_ids or "ISSUE-CASH-2023" in anal_ids)
    ):
        add_c(
            ContradictionRecord(
                contradiction_id="CONTR-A006-CASH-2023",
                contradiction_type="cross_document_and_balance_cash_reconciliation",
                fiscal_year=2023,
                description=(
                    "Écart bloquant de 2 kFCFA (non dû à l'extraction, vérifié à 300 dpi) sur la trésorerie nette "
                    "de clôture 2023 entre le TFT primaire 2023, le bilan 2023 et le comparatif/ouverture 2024."
                ),
                source_a="OBS-0315 (4- TFT clôture 2023, PDF 2023)",
                value_a="-10 527 540 kFCFA",
                source_b=(
                    "OBS-0051/OBS-0065 (Bilan 2023) & OBS-0342/OBS-0317 (Comparatif 2023 & Ouverture 2024, PDF 2024)"
                ),
                value_b="-10 527 542 kFCFA",
                difference="2 kFCFA (4 contrôles bloquants regroupés sous `ISSUE-CASH-2023`)",
                epistemic_status=EPISTEMIC_CONTRADICTORY,
                resolution_status="unresolved_preserved",
            )
        )

    # 5. ISSUE-SIGN-DEBT-2024 : Nouv. Emprunts 2024 (-661 845)
    if (2024 in fys and "new_borrowings" in obs_codes) or (
        intent.question_type == QTYPE_ANALYTICAL_FINDING and not obs_codes and "ISSUE-SIGN-DEBT-2024" in anal_ids
    ):
        add_c(
            ContradictionRecord(
                contradiction_id="CONTR-ISSUE-SIGN-DEBT-2024",
                contradiction_type="label_vs_cash_flow_sign_inconsistency",
                fiscal_year=2024,
                description=(
                    "La ligne « Nouv. Emprunts » du TFT 2024 porte un montant négatif (-661 845 kFCFA) alors "
                    "que « Remboursement d'emprunts » est vide (blank) ; le signe est cohérent avec les sous-totaux "
                    "de décaissement mais opposé au libellé d'un nouvel emprunt."
                ),
                source_a="OBS-0331 (Libellé imprimé `Nouv. Emprunts`, PDF 2024 p.1)",
                value_a="-661 845 kFCFA (contrôle `SIGN-new_borrowings-FY2024-D2024`)",
                source_b=(
                    "OBS-0335/OBS-0337 (Sous-totaux financement) & "
                    "OBS-0089/OBS-0090 (Baisse dettes bilan -670 260 kFCFA)"
                ),
                value_b="Sortie nette de trésorerie cohérente avec le sous-total (-2 706 887 kFCFA)",
                difference="Incohérence libellé/signe non corrigée automatiquement",
                epistemic_status=EPISTEMIC_CONTRADICTORY,
                resolution_status="explained_arithmetically_unverified_cause",
            )
        )

    # 6. A010 : Libellé prime d'émission vs prime de mission
    if ("share_premium_distribution" in obs_codes or "ANOM-A010" in anal_ids) and 2024 in fys:
        add_c(
            ContradictionRecord(
                contradiction_id="CONTR-A010-LABEL-2024",
                contradiction_type="source_label_inconsistency",
                fiscal_year=2024,
                description=(
                    "Coquille typographique dans le PDF 2024 entre section 6 et section 7 (montants concordants)."
                ),
                source_a="Section 6 PDF 2024 (OBS-0369)",
                value_a="« Distribution partielle de la prime d'émission » (-9 600 000 000 FCFA)",
                source_b="Section 7 PDF 2024 (OBS-0372)",
                value_b="« Distribution partielle de la prime de mission » (9 600 000 000 FCFA)",
                difference="Libellé uniquement (écart de montant = 0 FCFA)",
                epistemic_status=EPISTEMIC_CONTRADICTORY,
                resolution_status="unresolved_preserved",
            )
        )

    # 7. A012 : Résultat net 2024 en kFCFA vs FCFA exacts
    if 2024 in fys and ("appropriation_net_income" in obs_codes or "ANOM-A012" in anal_ids) and "OBS-0349" in obs_ids:
        add_c(
            ContradictionRecord(
                contradiction_id="CONTR-A012-PRECISION-2024",
                contradiction_type="precision_and_unit_difference",
                fiscal_year=2024,
                description=(
                    "Écart d'arrondi de 179 FCFA entre les états en kFCFA et le projet d'affectation en FCFA exacts."
                ),
                source_a="OBS-0263 / OBS-0086 (Compte de résultat / Bilan 2024 en kFCFA)",
                value_a="18 595 275 kFCFA (18 595 275 000 XOF)",
                source_b="OBS-0349 (Section 5 Projet d'affectation 2024 en FCFA exacts)",
                value_b="18 595 275 179 FCFA",
                difference="179 FCFA (0,179 kFCFA)",
                epistemic_status=EPISTEMIC_CONDITIONAL,
                resolution_status="explained_arithmetically_unverified_cause",
            )
        )

    # 8. Contradiction entre prémisse d'une question évaluative et données observées (Q10)
    if intent.is_evaluative_claim and intent.evaluative_claim_polarity == "improvement":
        rev_g = next((m for m in metrics if m.metric_code == "revenue_growth" and m.fiscal_year == 2024), None)
        ebitda_g = next((m for m in metrics if m.metric_code == "ebitda_growth" and m.fiscal_year == 2024), None)
        ni_g = next((m for m in metrics if m.metric_code == "net_income_growth" and m.fiscal_year == 2024), None)
        ebit_24 = dataset.select("FILTISAC_CI", 2024, "income_statement", "operating_income").observation
        hao_24 = dataset.select("FILTISAC_CI", 2024, "income_statement", "hao_result").observation
        if rev_g and ebitda_g and ebit_24 and hao_24:
            add_c(
                ContradictionRecord(
                    contradiction_id="CONTR-EVAL-OP-PERF-2024",
                    contradiction_type="evaluative_claim_vs_operational_metrics",
                    fiscal_year=2024,
                    description=(
                        "L'hypothèse d'une amélioration opérationnelle en 2024 est contredite par l'ensemble des "
                        "indicateurs récurrents d'exploitation, la hausse du résultat net étant tirée par le HAO."
                    ),
                    source_a="Hypothèse contenue dans la question (et lecture naïve du Résultat net 2024)",
                    value_a=f"Résultat net +{ni_g.metric_value if ni_g else '504.53'} % (+15,52 Md XOF)",
                    source_b="Indicateurs opérationnels `financial_engine` + `OBS-0243`, `OBS-0249`, `OBS-0259`",
                    value_b=(
                        f"CA {rev_g.metric_value} %, EBE {ebitda_g.metric_value} %, "
                        f"EBIT {ebit_24.raw_value} kFCFA, HAO {hao_24.raw_value} kFCFA"
                    ),
                    difference=(
                        "Inversion totale entre dynamique opérationnelle (-155,09 % sur l'EBIT) et HAO (+18,86 Md XOF)"
                    ),
                    epistemic_status=EPISTEMIC_CONTRADICTORY,
                    resolution_status="refuted_by_data",
                )
            )

    return contradictions


def _detect_missing_information(
    *,
    intent: ClassifiedIntent,
    metrics: list[MetricEvidence],
    observations: list[ObservationEvidence],
    analytical: list[AnalyticalEvidence],
    checks: list[ValidationCheckRow],
) -> list[MissingInformationRecord]:
    gaps: list[MissingInformationRecord] = []
    seen: set[str] = set()

    def add_gap(g: MissingInformationRecord) -> None:
        if g.gap_id not in seen:
            seen.add(g.gap_id)
            gaps.append(g)

    # 1. Entité hors corpus
    if intent.entity_status == "out_of_corpus":
        add_gap(
            MissingInformationRecord(
                gap_id=f"GAP-ENTITY-{intent.entity}",
                gap_category="out_of_corpus_entity",
                fiscal_year=None,
                description=f"L'entité '{intent.entity}' n'existe pas dans le corpus VANTIQ (uniquement FILTISAC_CI).",
                impact_on_answer="Impossible de fournir la moindre donnée chiffrée ou documentaire pour cette société.",
                required_additional_source=f"États financiers et ingestion documentaire de {intent.entity}.",
                epistemic_status=EPISTEMIC_ABSENT,
            )
        )

    # 2. Exercices hors périmètre
    if intent.out_of_scope_years:
        yrs_txt = ", ".join(str(y) for y in intent.out_of_scope_years)
        add_gap(
            MissingInformationRecord(
                gap_id=f"GAP-YEARS-{'-'.join(str(y) for y in intent.out_of_scope_years)}",
                gap_category="out_of_corpus_fiscal_year",
                fiscal_year=intent.out_of_scope_years[0],
                description=(
                    f"Les exercices {yrs_txt} sont hors périmètre du corpus FILTISAC CI "
                    "(exercices 2021–2024 uniquement)."
                ),
                impact_on_answer="Aucune donnée réelle disponible pour ces exercices.",
                required_additional_source=f"Publications financières officielles FILTISAC CI pour {yrs_txt}.",
                epistemic_status=EPISTEMIC_ABSENT,
            )
        )

    # 3. Termes explicitement hors corpus (cours BRVM, effectifs, litiges, etc.)
    for term in intent.unresolved_terms:
        clean_slug = "".join(ch if ch.isalnum() else "_" for ch in term.upper()).strip("_")[:28]
        add_gap(
            MissingInformationRecord(
                gap_id=f"GAP-TOPIC-{clean_slug}",
                gap_category="out_of_corpus_topic",
                fiscal_year=intent.fiscal_years[0] if len(intent.fiscal_years) == 1 else None,
                description=f"Sujet absent des états financiers synthétiques FILTISAC CI : {term}.",
                impact_on_answer="Information non récupérable dans le corpus documentaire ni dans `financial_engine/`.",
                required_additional_source=f"Source externe ou annexe dédiée ({term}).",
                epistemic_status=EPISTEMIC_ABSENT,
            )
        )

    # 4. Indicateurs `unavailable` ou `excluded` demandés
    for m in metrics:
        if m.verification_status in (UNAVAILABLE, EXCLUDED):
            add_gap(
                MissingInformationRecord(
                    gap_id=f"GAP-METRIC-{m.metric_code}-FY{m.fiscal_year}",
                    gap_category="metric_unavailable_or_excluded",
                    fiscal_year=m.fiscal_year,
                    description=(
                        f"Indicateur `{m.metric_code}` (FY{m.fiscal_year}) {m.verification_status} : "
                        f"{'; '.join(m.reservations)}"
                    ),
                    impact_on_answer="Le ratio officiel ne peut pas être calculé sans inventer de données manquantes.",
                    required_additional_source=(
                        "Annexes comptables détaillées (échéancier dettes <12m, Capex brut ou PV d'AG)."
                    ),
                    epistemic_status=EPISTEMIC_UNCONFIRMED
                    if m.epistemic_status == EPISTEMIC_UNCONFIRMED
                    else EPISTEMIC_ABSENT,
                )
            )

    # 5. Unités non confirmées sur tableaux d'affectation 2022/2023
    if (
        any(o.epistemic_status == EPISTEMIC_UNCONFIRMED for o in observations)
        or "earnings_appropriation" in intent.requested_metrics
    ):
        add_gap(
            MissingInformationRecord(
                gap_id="GAP-UNIT-APPROPRIATION-2022-2023",
                gap_category="unconfirmed_unit_pv_ag_missing",
                fiscal_year=2023,
                description=(
                    "L'unité monétaire des tableaux d'affectation 2022 et 2023 (en-tête « MONTANTS » seul) "
                    "n'est pas confirmée par écrit dans les PDF. Quatre indices arithmétiques convergent vers kFCFA "
                    "contre l'hypothèse provisoire FCFA de Phase 1 (A008/A009), sans preuve formelle."
                ),
                impact_on_answer="Empêche toute normalisation XOF automatique des 6 lignes d'affectation 2022–2023.",
                required_additional_source=(
                    "Procès-verbaux des assemblées générales 2023 et 2024 approuvant les comptes 2022 et 2023."
                ),
                epistemic_status=EPISTEMIC_UNCONFIRMED,
            )
        )

    # 6. Cause économique du HAO 2024 absente lors des questions causales
    obs_codes = {o.metric_code for o in observations}
    if intent.is_causal_question and ("hao_result" in obs_codes or "net_income_income_statement" in obs_codes):
        add_gap(
            MissingInformationRecord(
                gap_id="GAP-ECONOMIC-CAUSE-HAO-2024",
                gap_category="missing_notes_to_financial_statements",
                fiscal_year=2024,
                description=(
                    "La nature économique précise du Résultat HAO 2024 (+18 862 687 kFCFA), du flux "
                    "d'investissement positif (+27 700 883 kFCFA) et des produits financiers (+6 169 664 kFCFA) "
                    "n'est pas publiée dans les états synthétiques d'une page."
                ),
                impact_on_answer=(
                    "Permet une explication arithmétique exacte (pont comptable), mais interdit toute affirmation "
                    "sur la cause opérationnelle ou transactionnelle sous-jacente."
                ),
                required_additional_source=(
                    "Notes annexes aux états financiers 2024, rapport de gestion du conseil d'administration "
                    "et rapport des CAC."
                ),
                epistemic_status=EPISTEMIC_ABSENT,
            )
        )

    # 7. Simulation pro forma post-distribution 2024 sans états 2025 ni PV d'AG
    if "post_distribution_pro_forma" in intent.requested_metrics:
        add_gap(
            MissingInformationRecord(
                gap_id="GAP-PRO-FORMA-POST-DIST-2024",
                gap_category="pro_forma_post_closing_not_actual",
                fiscal_year=2024,
                description=(
                    "La trésorerie nette après distribution (-9 385 546 800 XOF) est un calcul pro forma sous "
                    "hypothèse explicite d'un décaissement intégral de 28 216 936 800 XOF en trésorerie ; "
                    "ni l'approbation en AG, ni le paiement effectif, ni les états financiers 2025 ne sont disponibles."
                ),
                impact_on_answer=(
                    "La réponse doit strictement qualifier la valeur comme pro forma conditionnelle "
                    "et non comme solde réel 2025."
                ),
                required_additional_source="Procès-verbal d'AG 2025 et états financiers/TFT de l'exercice 2025.",
                epistemic_status=EPISTEMIC_ABSENT,
            )
        )

    # 8. Bruit OCR destructeur sur Charges de personnel 2023
    if "personnel_expense" in obs_codes and 2023 in ({o.fiscal_year for o in observations} | set(intent.fiscal_years)):
        add_gap(
            MissingInformationRecord(
                gap_id="GAP-OCR-PERSONNEL-2023",
                gap_category="ocr_label_destruction_2023_scan",
                fiscal_year=2023,
                description=(
                    "Dans le scan OCR 2023, le libellé 'Charges de personnel' est détruit ('srrr 9077 s750068 —--') : "
                    "la valeur 5 507 792 kFCFA est confirmée par la colonne comparative 2023 du PDF 2024 "
                    "et la revue visuelle Phase 1 (OBS-0185)."
                ),
                impact_on_answer="Exige une mention explicite du recours au comparatif 2024 / revue visuelle Phase 1.",
                required_additional_source="Contrôle visuel humain sur le rendu 300 dpi du scan 2023 (déjà archivé).",
                epistemic_status=EPISTEMIC_ABSENT,
            )
        )

    # 9. Inventaire exhaustif pour `data_availability` (Question 8)
    if intent.question_type == QTYPE_DATA_AVAILABILITY:
        n_not_exec = sum(1 for c in checks if c.status == "not_executable")
        add_gap(
            MissingInformationRecord(
                gap_id="GAP-DD-NOTES-ANNEXES",
                gap_category="missing_notes_to_financial_statements",
                fiscal_year=None,
                description=(
                    "Absence totale de notes annexes pour les trois exercices 2022–2024 "
                    "(détail HAO, immobilisations, dettes, créances, clients, engagements hors bilan)."
                ),
                impact_on_answer=(
                    "Empêche l'analyse causale du HAO 2024 (+18,86 Md XOF), la segmentation du BFR "
                    "et le calcul des ratios standards de liquidité."
                ),
                required_additional_source=(
                    "États financiers complets avec notes annexes certifiées (2022, 2023, 2024)."
                ),
                epistemic_status=EPISTEMIC_ABSENT,
            )
        )
        add_gap(
            MissingInformationRecord(
                gap_id="GAP-DD-CAPEX-AND-DEBT-MATURITY",
                gap_category="missing_accounting_granularity",
                fiscal_year=2024,
                description=(
                    f"Postes non publiés dans les états synthétiques "
                    f"({n_not_exec} contrôles Phase 2 non exécutables) : "
                    "échéances de dettes financières < 12 mois (`current_ratio`/`quick_ratio`), "
                    "Capex brut organique (`free_cash_flow_organic_capex`), "
                    "nombre exact d'actions (`DS-DPS`), ventilation BFR exploitation vs hors exploitation."
                ),
                impact_on_answer="Impose l'usage de proxies conditionnels documentés au lieu des ratios standard.",
                required_additional_source=(
                    "Tableau des échéances des dettes, tableau des immobilisations/cessions et registre des titres."
                ),
                epistemic_status=EPISTEMIC_ABSENT,
            )
        )
        add_gap(
            MissingInformationRecord(
                gap_id="GAP-DD-BOUNDARY-YEARS",
                gap_category="missing_adjacent_fiscal_years",
                fiscal_year=None,
                description=(
                    "Absence des PDF primaires 2021 et 2025 (15 contrôles `XD-SINGLE-SOURCE` "
                    "non exécutables ; 2021 connu uniquement via comparatifs 2022)."
                ),
                impact_on_answer=(
                    "Empêche le recoupement inter-documents des chiffres 2024 "
                    "et l'appréciation du décaissement réel des dividendes 2024."
                ),
                required_additional_source="États financiers 2021 et 2025 + procès-verbaux d'AG.",
                epistemic_status=EPISTEMIC_ABSENT,
            )
        )
        add_gap(
            MissingInformationRecord(
                gap_id="GAP-DD-GOVERNANCE-AND-FRAMEWORK",
                gap_category="missing_legal_and_audit_reports",
                fiscal_year=None,
                description=(
                    "Absence des rapports complets des Commissaires aux comptes, des PV d'assemblée générale "
                    "(confirmant l'unité 2022–2023 et le vote des distributions 2024), et mention non explicite "
                    "du référentiel (« normes comptables en vigueur ») ni du périmètre (social vs consolidé)."
                ),
                impact_on_answer=(
                    "Maintient l'isolement des tableaux d'affectation 2022–2023 "
                    "et le statut conditionnel des distributions."
                ),
                required_additional_source="Rapports généraux et spéciaux des CAC et PV d'AG 2022–2025.",
                epistemic_status=EPISTEMIC_ABSENT,
            )
        )

    return gaps


def build_evidence_bundle(
    store: EvidenceStore,
    question: str,
    intent: ClassifiedIntent,
    plan: RoutingPlan,
) -> tuple[
    RetrievalBundle,
    list[ObservationEvidence],
    list[MetricEvidence],
    list[AnalyticalEvidence],
    list[SourceReference],
    list[ContradictionRecord],
    list[MissingInformationRecord],
    tuple[str, ...],
]:
    """Assemble toutes les preuves vérifiées selon `RoutingPlan` sans recalcul ni perte de provenance."""
    entity_id = intent.entity if intent.entity_status != "out_of_corpus" else "FILTISAC_CI"
    obs_list: list[ObservationEvidence] = []
    metric_list: list[MetricEvidence] = []
    analytical_list: list[AnalyticalEvidence] = []
    seen_obs: set[str] = set()
    seen_metrics: set[str] = set()
    seen_anal: set[str] = set()

    # 1. Observations financières structurées (`filtisac_financial_data_clean.csv`)
    explicit_yrs = set(intent.fiscal_years)
    if plan.consult_financial_observations:
        obs_codes = _target_observation_codes(intent, plan)
        for fy in plan.target_fiscal_years:
            for obs in store.dataset.observations:
                if obs.entity_id == entity_id and obs.fiscal_year == fy and obs.metric_code in obs_codes:
                    if explicit_yrs and fy not in explicit_yrs and obs.is_isolated:
                        continue
                    same_key = [
                        o
                        for o in store.dataset.observations
                        if o.entity_id == entity_id
                        and o.fiscal_year == fy
                        and o.statement == obs.statement
                        and o.metric_code == obs.metric_code
                    ]
        # Privilégier la source primaire et conserver toute divergence comparative.
                    if not obs.is_primary_source:
                        has_primary = any(x.is_primary_source for x in same_key)
                        primary_val = next((x.amount_xof for x in same_key if x.is_primary_source), None)
                        if has_primary and obs.amount_xof == primary_val:
                            continue
                    if obs.observation_id not in seen_obs:
                        seen_obs.add(obs.observation_id)
                        obs_list.append(_to_observation_evidence(obs, same_key))

    # 2. Indicateurs calculés de `financial_engine` (`financial_metrics.csv`, ZERO recalcul)
    if plan.consult_financial_metrics:
        calc_codes = _target_calculated_codes(intent, plan)
        explicit_yrs = set(intent.fiscal_years)
        for fy in plan.target_fiscal_years:
            for mc in calc_codes:
                rec = store.metrics_by_key.get((entity_id, mc, fy))
                if rec is None:
                    continue
                # Ne pas polluer un exercice cible explicite (ex. 2024) avec des lignes `unavailable`
                # d'un exercice comparatif N-1 (ex. pro forma 2023 qui n'existe que pour 2024)
                if explicit_yrs and fy not in explicit_yrs and rec.quality_status in (UNAVAILABLE, EXCLUDED):
                    continue
                ev = _to_metric_evidence(rec)
                if ev.metric_evidence_id not in seen_metrics:
                    seen_metrics.add(ev.metric_evidence_id)
                    metric_list.append(ev)

    # 3. Récupération documentaire séparée (`primary_document` vs `analytical_finding`)
    prim_passages: list[PassageEvidence] = []
    anal_passages: list[AnalyticalEvidence] = []
    prim_executed = False
    prim_no_res = False
    prim_abs_reason = ""
    anal_executed = False
    anal_no_res = False
    anal_abs_reason = ""

    filters = RetrievalFilters(
        entity_id=entity_id,
        fiscal_years=intent.fiscal_years if intent.fiscal_years else (),
        include_comparative_years=True,
    )

    if plan.consult_primary_documents:
        prim_executed = True
        prim_query = question
        if intent.question_type == QTYPE_ANALYTICAL_FINDING:
        # Retirer les termes d'audit absents des PDF pour viser le passage source pertinent.
            prim_query = (
                " ".join(
                    tok
                    for tok in question.split()
                    if tok.lower().strip("?.,;:'\"")
                    not in {
                        "anomalie",
                        "anomalies",
                        "verification",
                        "verifie",
                        "incoherence",
                        "ecart",
                        "ecarts",
                        "signe",
                    }
                )
                or question
            )
        prim_resp = store.retriever.search_primary(
            prim_query,
            top_k=plan.primary_top_k,
            variant_id=VARIANT_BM25_METADATA,
            filters=filters if intent.fiscal_years else None,
        )
        prim_no_res = prim_resp.no_relevant_result
        prim_abs_reason = prim_resp.abstention_reason
        for p in prim_resp.results:
            ep_st = EPISTEMIC_CONDITIONAL
            res_notes = list(p.warnings)
            if FLAG_UNCONFIRMED_UNIT in p.sensitivity_flags:
                ep_st = EPISTEMIC_UNCONFIRMED
            elif not p.needs_human_review and p.extraction_quality == "high":
                ep_st = EPISTEMIC_CONFIRMED
            prim_passages.append(
                PassageEvidence(
                    passage_id=p.passage_id,
                    source_kind=SRC_PRIMARY_DOCUMENT,
                    rank=p.rank,
                    score=p.score,
                    entity_id=p.entity_id,
                    fiscal_year=p.fiscal_year,
                    covered_fiscal_years=p.covered_fiscal_years,
                    document=p.source_file,
                    document_id=p.document_id,
                    page_number=p.page_number,
                    section=p.section_title,
                    subsection=p.subsection_title,
                    content_type=p.content_type,
                    excerpt=p.text,
                    extraction_method=p.extraction_method,
                    needs_human_review=p.needs_human_review,
                    reliability_level=p.reliability_level,
                    verification_status="needs_human_review" if p.needs_human_review else "extracted_verified",
                    epistemic_status=ep_st,
                    linked_observation_ids=p.linked_observation_ids,
                    sensitivity_flags=p.sensitivity_flags,
                    reservations=tuple(dict.fromkeys([p.authority_notice] + res_notes)),
                )
            )

    if plan.consult_analytical_findings:
        obs_id_set = {o.evidence_id for o in obs_list}
        flagged_anom_set = {
            aid
            for o in obs_list
            for cid in o.flagged_check_ids
            if (chk := store.checks_by_id.get(cid)) is not None and chk.related_phase1_anomalies
            for aid in chk.related_phase1_anomalies.split(";")
            if aid
        }
        has_unconfirmed_obs = any(o.epistemic_status == EPISTEMIC_UNCONFIRMED for o in obs_list)
        has_conditional_or_flagged = bool(flagged_anom_set) or any(
            m.verification_status in (CONDITIONAL, UNAVAILABLE, EXCLUDED) for m in metric_list
        )
        should_query_analytical = (
            intent.question_type
            in (
                QTYPE_ANALYTICAL_FINDING,
                QTYPE_DATA_AVAILABILITY,
                QTYPE_CROSS_SOURCE,
            )
            or (intent.question_type == QTYPE_DOCUMENT_FACT and intent.requires_cross_source_analysis)
            or has_conditional_or_flagged
        )

        if should_query_analytical:
            anal_executed = True
            anal_resp = store.retriever.search_analytical(
                question,
                top_k=plan.analytical_top_k,
                variant_id=VARIANT_BM25_METADATA,
                filters=RetrievalFilters(
                    entity_id=entity_id,
                    fiscal_years=intent.fiscal_years,
                    include_comparative_years=True,
                )
                if intent.fiscal_years
                else None,
            )
            anal_no_res = anal_resp.no_relevant_result
            anal_abs_reason = anal_resp.abstention_reason
            for a in anal_resp.results:
                # Éviter de polluer des questions sans lien par des anomalies d'autres rubriques
                if intent.question_type in (QTYPE_ANALYTICAL_FINDING, QTYPE_DATA_AVAILABILITY):
                    keep_hit = True
                elif intent.question_type == QTYPE_CROSS_SOURCE:
                    if (
                        FLAG_UNCONFIRMED_UNIT in a.sensitivity_flags
                        and not has_unconfirmed_obs
                        and "earnings_appropriation" not in intent.requested_metrics
                    ):
                        keep_hit = False
                    else:
                        keep_hit = bool(obs_id_set & set(a.linked_observation_ids)) or a.rank == 1
                else:
                    anom_code = a.passage_id.replace("ANOM-", "")
                    keep_hit = (
                        bool(obs_id_set & set(a.linked_observation_ids))
                        or (a.passage_id.startswith("ANOM-") and anom_code in flagged_anom_set)
                        or (
                            "earnings_appropriation" in intent.requested_metrics
                            and FLAG_UNCONFIRMED_UNIT in a.sensitivity_flags
                        )
                    )
                if not keep_hit:
                    continue

                ep_st = (
                    EPISTEMIC_UNCONFIRMED
                    if a.reliability_level == RELIABILITY_ANALYTICAL_PROVISIONAL
                    else EPISTEMIC_CONFIRMED
                )
                origin = "phase1_anomaly" if a.passage_id.startswith("ANOM-") else "phase2_1_investigation"
                ev = AnalyticalEvidence(
                    finding_id=a.passage_id,
                    source_kind=SRC_ANALYTICAL_FINDING,
                    finding_origin=origin,
                    entity_id=a.entity_id,
                    fiscal_year=a.fiscal_year,
                    covered_fiscal_years=a.covered_fiscal_years,
                    title=a.section_title,
                    summary=a.text,
                    document=a.source_file,
                    page_number=a.page_number,
                    section=a.section_title,
                    reliability_level=a.reliability_level,
                    verification_status=a.reliability_level,
                    epistemic_status=ep_st,
                    related_observation_ids=a.linked_observation_ids,
                    related_anomaly_ids=(a.passage_id.replace("ANOM-", ""),)
                    if a.passage_id.startswith("ANOM-")
                    else (),
                    sensitivity_flags=a.sensitivity_flags,
                    reservations=a.warnings,
                )
                anal_passages.append(ev)
                if ev.finding_id not in seen_anal:
                    seen_anal.add(ev.finding_id)
                    analytical_list.append(ev)

    # 4. Constats `EntityAnalysis` (`financial_engine/analysis.py`) et contrôles Phase 2 liés
    if plan.consult_financial_analysis and entity_id in store.analyses_by_entity:
        ent_an = store.analyses_by_entity[entity_id]
        target_set = set(plan.target_fiscal_years)
        candidate_findings = (
            ent_an.improvements
            + ent_an.deteriorations
            + ent_an.trend_breaks
            + ent_an.accounting_cash_divergences
            + ent_an.unusual_movements
            + ent_an.further_investigations
        )
        for idx, af in enumerate(candidate_findings, start=1):
            if target_set and not (target_set & set(af.fiscal_years)):
                continue
            fid = f"FIN-ANALYSIS-{idx:03d}"
            if fid in seen_anal:
                continue
            seen_anal.add(fid)
            analytical_list.append(
                AnalyticalEvidence(
                    finding_id=fid,
                    source_kind=SRC_ANALYTICAL_FINDING,
                    finding_origin="financial_engine_analysis",
                    entity_id=af.entity_id,
                    fiscal_year=af.fiscal_years[-1] if af.fiscal_years else None,
                    covered_fiscal_years=af.fiscal_years,
                    title=af.title,
                    summary=af.explanation,
                    document="data/processed/financial/financial_analysis_report.md",
                    page_number=None,
                    section=af.finding_type,
                    reliability_level="verified_analytical_finding",
                    verification_status="deterministic_financial_engine",
                    epistemic_status=EPISTEMIC_CONFIRMED,
                    related_observation_ids=af.observation_ids,
                    related_anomaly_ids=(),
                    sensitivity_flags=("analytical_conclusion_not_published_fact",),
                    reservations=("Constat généré par `financial_engine.analyze_entity()`.",),
                )
            )

    if plan.consult_validation_checks:
        flagged_check_ids = {cid for o in obs_list for cid in o.flagged_check_ids}
        if plan.question_type == QTYPE_DATA_AVAILABILITY:
            flagged_check_ids.update(
                c.check_id for c in store.checks if c.status in ("blocking_failure", "not_executable")
            )
        for cid in sorted(flagged_check_ids):
            chk = store.checks_by_id.get(cid)
            if chk is None or chk.status == "pass":
                continue
            if cid in seen_anal:
                continue
            seen_anal.add(cid)
            ep_st = (
                EPISTEMIC_CONTRADICTORY
                if chk.status == "blocking_failure"
                else (EPISTEMIC_UNCONFIRMED if chk.check_family == "AP-UNIT-ISOLATED" else EPISTEMIC_CONDITIONAL)
            )
            chk_fys = (int(chk.fiscal_year),) if chk.fiscal_year.isdigit() else ()
            analytical_list.append(
                AnalyticalEvidence(
                    finding_id=chk.check_id,
                    source_kind=SRC_ANALYTICAL_FINDING,
                    finding_origin="phase2_validation_check",
                    entity_id=entity_id,
                    fiscal_year=chk_fys[0] if chk_fys else None,
                    covered_fiscal_years=chk_fys,
                    title=f"Contrôle Phase 2 {chk.check_id} ({chk.status})",
                    summary=f"{chk.inputs_detail} | Écart : {chk.difference_display or 'n/a'} | {chk.reason}",
                    document="data/processed/validation/financial_validation_checks.csv",
                    page_number=None,
                    section=chk.check_family,
                    reliability_level="verified_analytical_finding",
                    verification_status=chk.status,
                    epistemic_status=ep_st,
                    related_observation_ids=tuple(x for x in chk.observation_ids.split(";") if x),
                    related_anomaly_ids=tuple(x for x in chk.related_phase1_anomalies.split(";") if x),
                    sensitivity_flags=("analytical_conclusion_not_published_fact",),
                    reservations=(chk.reason,) if chk.reason else (),
                )
            )

    # 5. Contradictions et lacunes
    contradictions = _detect_contradictions(
        intent=intent,
        observations=obs_list,
        metrics=metric_list,
        analytical=analytical_list,
        dataset=store.dataset,
    )
    missing_info = _detect_missing_information(
        intent=intent,
        metrics=metric_list,
        observations=obs_list,
        analytical=analytical_list,
        checks=store.checks,
    )

    # 6. Consolidation des `source_references` et `sensitivity_flags` sans perte de provenance
    refs: list[SourceReference] = []
    seen_refs: set[tuple[str, str]] = set()
    all_flags: list[str] = []

    for o in obs_list:
        key = (o.source_kind, o.evidence_id)
        if key not in seen_refs:
            seen_refs.add(key)
            refs.append(
                SourceReference(
                    ref_id=o.evidence_id,
                    source_kind=o.source_kind,
                    entity_id=o.entity_id,
                    fiscal_year=o.fiscal_year,
                    document=o.document,
                    page_number=o.page_number,
                    section=o.section,
                    reliability_level=o.reliability_level,
                    verification_status=o.verification_status,
                )
            )
        if o.verification_status == "needs_review":
            all_flags.append(FLAG_OCR_HUMAN_REVIEW)
        if o.epistemic_status == EPISTEMIC_UNCONFIRMED:
            all_flags.append(FLAG_UNCONFIRMED_UNIT)

    for m in metric_list:
        key = (m.source_kind, m.metric_evidence_id)
        if key not in seen_refs:
            seen_refs.add(key)
            refs.append(
                SourceReference(
                    ref_id=m.metric_evidence_id,
                    source_kind=m.source_kind,
                    entity_id=m.entity_id,
                    fiscal_year=m.fiscal_year,
                    document=m.document,
                    page_number=m.page_number,
                    section=m.section,
                    reliability_level=m.reliability_level,
                    verification_status=m.verification_status,
                )
            )

    for p in prim_passages:
        key = (p.source_kind, p.passage_id)
        if key not in seen_refs:
            seen_refs.add(key)
            refs.append(
                SourceReference(
                    ref_id=p.passage_id,
                    source_kind=p.source_kind,
                    entity_id=p.entity_id,
                    fiscal_year=p.fiscal_year,
                    document=p.document,
                    page_number=p.page_number,
                    section=p.subsection or p.section,
                    reliability_level=p.reliability_level,
                    verification_status=p.verification_status,
                )
            )
        all_flags.extend(p.sensitivity_flags)

    for a in analytical_list:
        key = (a.source_kind, a.finding_id)
        if key not in seen_refs:
            seen_refs.add(key)
            refs.append(
                SourceReference(
                    ref_id=a.finding_id,
                    source_kind=a.source_kind,
                    entity_id=a.entity_id,
                    fiscal_year=a.fiscal_year,
                    document=a.document,
                    page_number=a.page_number,
                    section=a.section,
                    reliability_level=a.reliability_level,
                    verification_status=a.verification_status,
                )
            )
        all_flags.extend(a.sensitivity_flags)

    if contradictions:
        all_flags.append("contradictions_detected_preserved")
    if missing_info:
        all_flags.append("missing_information_detected")
    if intent.is_ambiguous:
        all_flags.append("ambiguous_question_detected")

    retrieval_bundle = RetrievalBundle(
        primary_query_executed=prim_executed,
        primary_no_relevant_result=prim_no_res,
        primary_abstention_reason=prim_abs_reason,
        primary_passages=tuple(prim_passages),
        analytical_query_executed=anal_executed,
        analytical_no_relevant_result=anal_no_res,
        analytical_abstention_reason=anal_abs_reason,
        analytical_passages=tuple(anal_passages),
    )

    return (
        retrieval_bundle,
        obs_list,
        metric_list,
        analytical_list,
        refs,
        contradictions,
        missing_info,
        tuple(dict.fromkeys(all_flags)),
    )
