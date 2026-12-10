"""Ratios et soldes de liquidité (Phase 3.2 — corrections méthodologiques).

Corrections intégrées suite à la revue indépendante Phase 3.1 :
    - Les approximations sur états synthétiques SYSCOHADA (sans ventilation d'échéance
      < 12 mois de `financial_debt`) ne sont plus présentées comme `current_ratio` /
      `quick_ratio` standard, mais renommées :
        * `syscohada_short_term_liquidity_proxy`
        * `syscohada_quick_liquidity_proxy`
      avec avertissement explicite sur les trois limites méthodologiques.
    - Les ratios standard `current_ratio` et `quick_ratio` ne sont calculés que si une
      observation vérifiée `balance_sheet.short_term_financial_debt` est disponible ;
      à défaut, ils demeurent `unavailable`.
"""

from __future__ import annotations

from decimal import Decimal

from financial_engine.data_loader import FinancialDataset
from financial_engine.data_quality import MetricRecord, compute_linear_metric, compute_ratio_metric

CATEGORY = "liquidity"

SYSCOHADA_PROXY_NOTE = (
    "Proxy de liquidité SYSCOHADA synthétique : (1) les échéances à moins de 12 mois des "
    "dettes financières (financial_debt) ne sont pas incluses au dénominateur ; (2) les créances "
    "(receivables_and_similar) ne sont pas entièrement segmentées par nature opérationnelle ni par "
    "liquidité ; (3) cet indicateur n'est pas équivalent à un Current Ratio / Quick Ratio standard."
)

GLOBAL_BFR_NOTE = (
    "BFR bilanciel global (SYSCOHADA synthétique) : receivables_and_similar et "
    "operating_liabilities agrègent les composantes d'exploitation et HAO éventuelles ; "
    "distinct de la variation du BF opérationnel du tableau des flux de trésorerie."
)


def compute_liquidity_metrics(dataset: FinancialDataset, entity_id: str, fiscal_year: int) -> list[MetricRecord]:
    """Calcule les proxies de liquidité SYSCOHADA et les ratios standard lorsqu'ils sont supportés."""
    inv = dataset.select(entity_id, fiscal_year, "balance_sheet", "inventory")
    rec = dataset.select(entity_id, fiscal_year, "balance_sheet", "receivables_and_similar")
    cash_a = dataset.select(entity_id, fiscal_year, "balance_sheet", "cash_assets")
    op_l = dataset.select(entity_id, fiscal_year, "balance_sheet", "operating_liabilities")
    cash_l = dataset.select(entity_id, fiscal_year, "balance_sheet", "cash_liabilities")

    # Observation requise pour les ratios standard (absente des bilans synthétiques FILTISAC).
    st_debt = dataset.select(entity_id, fiscal_year, "balance_sheet", "short_term_financial_debt")

    # Postes détaillés d'exploitation pure (absents des bilans synthétiques FILTISAC).
    trade_rec = dataset.select(entity_id, fiscal_year, "balance_sheet", "trade_receivables")
    trade_pay = dataset.select(entity_id, fiscal_year, "balance_sheet", "trade_payables")

    results: list[MetricRecord] = []

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="syscohada_short_term_liquidity_proxy",
            metric_label="Proxy de liquidité à court terme SYSCOHADA (hors part < 12 mois des dettes financières)",
            fiscal_year=fiscal_year,
            unit="ratio",
            formula="(inventory + receivables_and_similar + cash_assets) / (operating_liabilities + cash_liabilities)",
            numerator_selections=[inv, rec, cash_a],
            denominator_selections=[op_l, cash_l],
            numerator_fn=lambda: (
                (inv.value_xof or Decimal(0)) + (rec.value_xof or Decimal(0)) + (cash_a.value_xof or Decimal(0))
            ),
            denominator_fn=lambda: (op_l.value_xof or Decimal(0)) + (cash_l.value_xof or Decimal(0)),
            require_positive_denominator=True,
            non_positive_denominator_reason="Passif circulant + trésorerie passif négatif ou nul : proxy exclu.",
            methodological_note=SYSCOHADA_PROXY_NOTE,
            force_conditional=True,
        )
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="syscohada_quick_liquidity_proxy",
            metric_label="Proxy de liquidité réduite SYSCOHADA (hors stocks et part < 12 mois des dettes financières)",
            fiscal_year=fiscal_year,
            unit="ratio",
            formula="(receivables_and_similar + cash_assets) / (operating_liabilities + cash_liabilities)",
            numerator_selections=[rec, cash_a],
            denominator_selections=[op_l, cash_l],
            numerator_fn=lambda: (rec.value_xof or Decimal(0)) + (cash_a.value_xof or Decimal(0)),
            denominator_fn=lambda: (op_l.value_xof or Decimal(0)) + (cash_l.value_xof or Decimal(0)),
            require_positive_denominator=True,
            non_positive_denominator_reason="Passif circulant + trésorerie passif négatif ou nul : proxy exclu.",
            methodological_note=SYSCOHADA_PROXY_NOTE,
            force_conditional=True,
        )
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="current_ratio",
            metric_label="Current ratio standard (incluant la part à moins de 12 mois des dettes financières)",
            fiscal_year=fiscal_year,
            unit="ratio",
            formula=(
                "(inventory + receivables_and_similar + cash_assets) / "
                "(operating_liabilities + cash_liabilities + short_term_financial_debt)"
            ),
            numerator_selections=[inv, rec, cash_a],
            denominator_selections=[op_l, cash_l, st_debt],
            numerator_fn=lambda: (
                (inv.value_xof or Decimal(0)) + (rec.value_xof or Decimal(0)) + (cash_a.value_xof or Decimal(0))
            ),
            denominator_fn=lambda: (
                (op_l.value_xof or Decimal(0)) + (cash_l.value_xof or Decimal(0)) + (st_debt.value_xof or Decimal(0))
            ),
            require_positive_denominator=True,
            non_positive_denominator_reason="Passif courant négatif ou nul : current ratio standard exclu.",
        )
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="quick_ratio",
            metric_label="Quick ratio standard (incluant la part à moins de 12 mois des dettes financières)",
            fiscal_year=fiscal_year,
            unit="ratio",
            formula=(
                "(receivables_and_similar + cash_assets) / "
                "(operating_liabilities + cash_liabilities + short_term_financial_debt)"
            ),
            numerator_selections=[rec, cash_a],
            denominator_selections=[op_l, cash_l, st_debt],
            numerator_fn=lambda: (rec.value_xof or Decimal(0)) + (cash_a.value_xof or Decimal(0)),
            denominator_fn=lambda: (
                (op_l.value_xof or Decimal(0)) + (cash_l.value_xof or Decimal(0)) + (st_debt.value_xof or Decimal(0))
            ),
            require_positive_denominator=True,
            non_positive_denominator_reason="Passif courant négatif ou nul : quick ratio standard exclu.",
        )
    )

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="net_cash",
            metric_label="Trésorerie nette bilancielle",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="cash_assets - cash_liabilities",
            selections=[cash_a, cash_l],
            value_fn=lambda: (cash_a.value_xof or Decimal(0)) - (cash_l.value_xof or Decimal(0)),
        )
    )

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="working_capital_bfr",
            metric_label="Besoin en fonds de roulement bilanciel global (BFR)",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="inventory + receivables_and_similar - operating_liabilities",
            selections=[inv, rec, op_l],
            value_fn=lambda: (
                (inv.value_xof or Decimal(0)) + (rec.value_xof or Decimal(0)) - (op_l.value_xof or Decimal(0))
            ),
            methodological_note=GLOBAL_BFR_NOTE,
            force_conditional=True,
        )
    )

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="operating_working_capital_bfr",
            metric_label="BFR d'exploitation strict (hors HAO et emplois assimilés)",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="inventory + trade_receivables - trade_payables",
            selections=[inv, trade_rec, trade_pay],
            value_fn=lambda: (
                (inv.value_xof or Decimal(0))
                + (trade_rec.value_xof or Decimal(0))
                - (trade_pay.value_xof or Decimal(0))
            ),
        )
    )

    return results
