"""Analyse des flux de trésorerie (Phase 3.2 — corrections méthodologiques).

Corrections intégrées suite à la revue indépendante Phase 3.1 :
    - Renommage de `free_cash_flow` (`operating_cash_flow + investing_cash_flow`) en
      `cash_flow_before_financing` (sans jamais le qualifier de Free Cash Flow).
    - Maintien de `free_cash_flow_organic_capex` en `unavailable` tant que les Capex
      bruts ne sont pas publiés séparément.
    - Ajout de `ebitda_cash_conversion = operating_cash_flow / ebitda_ebe` (calculé
      uniquement lorsque `ebitda_ebe > 0`), qualifié explicitement de proxy opérationnel
      de conversion en trésorerie et non de cycle complet de conversion de trésorerie.
"""

from __future__ import annotations

from decimal import Decimal

from financial_engine.data_loader import FinancialDataset
from financial_engine.data_quality import MetricRecord, compute_linear_metric, compute_ratio_metric

CATEGORY = "cash_flow"

CF_BEFORE_FINANCING_NOTE = (
    "Flux de trésorerie avant financement = operating_cash_flow + investing_cash_flow "
    "(ne constitue pas un Free Cash Flow organique : investing_cash_flow agrège acquisitions "
    "d'immobilisations, cessions d'actifs et flux financiers d'investissement)."
)

EBITDA_CASH_CONV_NOTE = (
    "Proxy opérationnel de conversion en trésorerie (CFO / EBE), distinct d'une mesure "
    "complète du cycle de conversion de trésorerie (Cash Conversion Cycle)."
)


def compute_cash_flow_metrics(dataset: FinancialDataset, entity_id: str, fiscal_year: int) -> list[MetricRecord]:
    """Calcule les indicateurs de flux de trésorerie pour `(entity_id, fiscal_year)`."""
    cfo = dataset.select(entity_id, fiscal_year, "cash_flow", "operating_cash_flow")
    cfi = dataset.select(entity_id, fiscal_year, "cash_flow", "investing_cash_flow")
    cff = dataset.select(entity_id, fiscal_year, "cash_flow", "financing_cash_flow")
    capex = dataset.select(entity_id, fiscal_year, "cash_flow", "capital_expenditures")
    ebe = dataset.select(entity_id, fiscal_year, "income_statement", "ebitda_ebe")
    cafg = dataset.select(entity_id, fiscal_year, "cash_flow", "cafg")
    wcc = dataset.select(entity_id, fiscal_year, "cash_flow", "operating_working_capital_change")
    net_inc = dataset.select(entity_id, fiscal_year, "income_statement", "net_income_income_statement")
    hao = dataset.select(entity_id, fiscal_year, "income_statement", "hao_result")
    op_inc = dataset.select(entity_id, fiscal_year, "income_statement", "operating_income")
    new_borr = dataset.select(entity_id, fiscal_year, "cash_flow", "new_borrowings")

    results: list[MetricRecord] = []

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="operating_cash_flow",
            metric_label="Flux de trésorerie opérationnel",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="operating_cash_flow",
            selections=[cfo],
            value_fn=lambda: cfo.value_xof or Decimal(0),
        )
    )

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="investing_cash_flow",
            metric_label="Flux de trésorerie d'investissement",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="investing_cash_flow",
            selections=[cfi],
            value_fn=lambda: cfi.value_xof or Decimal(0),
        )
    )

    cff_note = ""
    cff_cond = False
    if new_borr.is_usable and (new_borr.value_xof or Decimal(0)) < 0:
        cff_cond = True
        assert new_borr.observation is not None
        cff_note = (
            f"Sous-poste new_borrowings ({new_borr.observation.observation_id}) publié avec un signe "
            f"négatif ({new_borr.value_xof} XOF, ISSUE-SIGN-DEBT-2024) ; le sous-total financing_cash_flow "
            "est arithmétiquement cohérent avec la variation de trésorerie mais le libellé reste à confirmer."
        )

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="financing_cash_flow",
            metric_label="Flux de trésorerie de financement",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="financing_cash_flow",
            selections=[cff],
            value_fn=lambda: cff.value_xof or Decimal(0),
            methodological_note=cff_note,
            force_conditional=cff_cond,
        )
    )

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="cash_flow_before_financing",
            metric_label="Flux de trésorerie avant financement (CFO + CFI)",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="operating_cash_flow + investing_cash_flow",
            selections=[cfo, cfi],
            value_fn=lambda: (cfo.value_xof or Decimal(0)) + (cfi.value_xof or Decimal(0)),
            methodological_note=CF_BEFORE_FINANCING_NOTE,
            force_conditional=True,
        )
    )

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="free_cash_flow_organic_capex",
            metric_label="Free cash flow organique (CFO − Capex bruts)",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="operating_cash_flow - abs(capital_expenditures)",
            selections=[cfo, capex],
            value_fn=lambda: (cfo.value_xof or Decimal(0)) - abs(capex.value_xof or Decimal(0)),
        )
    )

    conv_note = ""
    conv_cond = False
    if hao.is_usable and op_inc.is_usable:
        hao_v = abs(hao.value_xof or Decimal(0))
        op_v = abs(op_inc.value_xof or Decimal(0))
        if hao_v > op_v and hao_v > 0:
            conv_cond = True
            conv_note = (
                f"Résultat net dominé par un résultat HAO ({hao.value_xof} XOF) supérieur en valeur absolue "
                f"au résultat d'exploitation ({op_inc.value_xof} XOF) : la conversion CFO / Résultat net "
                "reflète un décalage de périmètre entre résultat HAO et flux opérationnel."
            )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="cash_conversion_ratio",
            metric_label="Conversion du résultat net en trésorerie opérationnelle (CFO / Résultat net)",
            fiscal_year=fiscal_year,
            unit="ratio",
            formula="operating_cash_flow / net_income_income_statement",
            numerator_selections=[cfo],
            denominator_selections=[net_inc],
            numerator_fn=lambda: cfo.value_xof or Decimal(0),
            denominator_fn=lambda: net_inc.value_xof or Decimal(0),
            require_positive_denominator=True,
            non_positive_denominator_reason=(
                "Résultat net négatif ou nul : conversion du résultat en trésorerie non pertinente, calcul exclu."
            ),
            methodological_note=conv_note,
            force_conditional=conv_cond,
        )
    )

    ebe_conv_note = EBITDA_CASH_CONV_NOTE
    if cfo.is_usable and wcc.is_usable:
        cfo_v = cfo.value_xof or Decimal(0)
        wcc_v = wcc.value_xof or Decimal(0)
        if cfo_v != 0 and abs(wcc_v) >= abs(cfo_v) * Decimal("0.5"):
            assert wcc.observation is not None
            cafg_part = (
                f" (CAFG : {cafg.value_xof} XOF, {cafg.observation.observation_id})"
                if cafg.is_usable and cafg.observation is not None
                else ""
            )
            ebe_conv_note = (
                f"{EBITDA_CASH_CONV_NOTE} Réserve BFR : ratio fortement influencé par la variation du BF "
                f"opérationnel du TFT ({wcc_v} XOF, {wcc.observation.observation_id}){cafg_part} et ne "
                "démontre pas une capacité récurrente de génération de trésorerie."
            )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="ebitda_cash_conversion",
            metric_label="Proxy opérationnel de conversion de l'EBE en trésorerie (CFO / EBE)",
            fiscal_year=fiscal_year,
            unit="ratio",
            formula="operating_cash_flow / ebitda_ebe",
            numerator_selections=[cfo],
            denominator_selections=[ebe],
            numerator_fn=lambda: cfo.value_xof or Decimal(0),
            denominator_fn=lambda: ebe.value_xof or Decimal(0),
            require_positive_denominator=True,
            non_positive_denominator_reason=("EBE négatif ou nul : ratio CFO / EBE non pertinent, calcul exclu."),
            methodological_note=ebe_conv_note,
            force_conditional=True,
        )
    )

    return results
