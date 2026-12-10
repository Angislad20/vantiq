"""Ratios de solvabilité, d'endettement et analyse pro forma post-distribution (Phase 3.2).

Ajouts Phase 3.2 :
    - `pro_forma_post_distribution_equity` : capitaux propres après affectation du résultat
      et distribution de la prime d'émission (publiés en section 6 pour FY2024), clairement
      identifiés comme pro forma (et non comme des états financiers ultérieurs réels).
    - `pro_forma_net_cash_after_distribution` : `(cash_assets - cash_liabilities) - total_distribution`,
      calculé sous l'hypothèse explicite et documentée que la distribution totale proposée est
      entièrement financée en trésorerie (sans génération de trésorerie intermédiaire ni nouveau
      financement), clairement distingué de la trésorerie réelle ultérieure.
"""

from __future__ import annotations

from decimal import Decimal

from financial_engine.data_loader import FinancialDataset
from financial_engine.data_quality import MetricRecord, compute_linear_metric, compute_ratio_metric

CATEGORY = "solvency"
HUNDRED = Decimal(100)

PRO_FORMA_EQUITY_NOTE = (
    "PRO FORMA POST-DISTRIBUTION (non représentatif d'états financiers ultérieurs réels) : "
    "fonds propres publiés après affectation du résultat et distribution partielle de la prime "
    "d'émission, sous réserve de l'approbation en assemblée générale."
)

PRO_FORMA_CASH_NOTE = (
    "HYPOTHÈSE PRO FORMA EXPLICITE (non représentative d'états financiers ultérieurs réels) : "
    "suppose que la totalité de la distribution proposée (total_distribution) est intégralement "
    "financée par la trésorerie nette de clôture (cash_assets - cash_liabilities), sans flux de "
    "trésorerie intermédiaire ni recours à un financement externe."
)


def compute_solvency_metrics(dataset: FinancialDataset, entity_id: str, fiscal_year: int) -> list[MetricRecord]:
    """Calcule les indicateurs de solvabilité pré-distribution et pro forma post-distribution."""
    cap = dataset.select(entity_id, fiscal_year, "balance_sheet", "share_capital")
    res = dataset.select(entity_id, fiscal_year, "balance_sheet", "premiums_and_reserves")
    nib = dataset.select(entity_id, fiscal_year, "balance_sheet", "net_income_balance")
    fin_debt = dataset.select(entity_id, fiscal_year, "balance_sheet", "financial_debt")
    cash_l = dataset.select(entity_id, fiscal_year, "balance_sheet", "cash_liabilities")
    cash_a = dataset.select(entity_id, fiscal_year, "balance_sheet", "cash_assets")
    tot_passif = dataset.select(entity_id, fiscal_year, "balance_sheet", "total_liabilities_and_equity")

    post_dist_eq = dataset.select(entity_id, fiscal_year, "share_premium_distribution", "equity_total")
    tot_dist = dataset.select(entity_id, fiscal_year, "distribution_summary", "total_distribution")

    eq_sels = [cap, res, nib]

    def equity_val() -> Decimal:
        return (cap.value_xof or Decimal(0)) + (res.value_xof or Decimal(0)) + (nib.value_xof or Decimal(0))

    def net_debt_val() -> Decimal:
        return (fin_debt.value_xof or Decimal(0)) + (cash_l.value_xof or Decimal(0)) - (cash_a.value_xof or Decimal(0))

    results: list[MetricRecord] = []

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="shareholders_equity",
            metric_label="Capitaux propres bilanciels (avant affectation / pré-distribution)",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="share_capital + premiums_and_reserves + net_income_balance",
            selections=eq_sels,
            value_fn=equity_val,
        )
    )

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="financial_debt",
            metric_label="Dette financière (hors trésorerie passif)",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="financial_debt",
            selections=[fin_debt],
            value_fn=lambda: fin_debt.value_xof or Decimal(0),
        )
    )

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="net_financial_debt",
            metric_label=(
                "Dette financière nette pré-distribution (dettes financières + trésorerie passif − trésorerie actif)"
            ),
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="financial_debt + cash_liabilities - cash_assets",
            selections=[fin_debt, cash_l, cash_a],
            value_fn=net_debt_val,
        )
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="gearing",
            metric_label="Gearing pré-distribution (dette financière nette / capitaux propres)",
            fiscal_year=fiscal_year,
            unit="ratio",
            formula=(
                "(financial_debt + cash_liabilities - cash_assets) / "
                "(share_capital + premiums_and_reserves + net_income_balance)"
            ),
            numerator_selections=[fin_debt, cash_l, cash_a],
            denominator_selections=eq_sels,
            numerator_fn=net_debt_val,
            denominator_fn=equity_val,
            require_positive_denominator=True,
            non_positive_denominator_reason="Capitaux propres négatifs ou nuls : gearing non pertinent, calcul exclu.",
        )
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="financial_autonomy",
            metric_label="Autonomie financière pré-distribution (capitaux propres / total passif)",
            fiscal_year=fiscal_year,
            unit="%",
            formula=(
                "((share_capital + premiums_and_reserves + net_income_balance) / total_liabilities_and_equity) * 100"
            ),
            numerator_selections=eq_sels,
            denominator_selections=[tot_passif],
            numerator_fn=equity_val,
            denominator_fn=lambda: tot_passif.value_xof or Decimal(0),
            scale=HUNDRED,
            require_positive_denominator=True,
            non_positive_denominator_reason="Total passif négatif ou nul : autonomie financière non pertinente.",
        )
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="debt_to_equity",
            metric_label="Dette financière / capitaux propres (hors trésorerie passif)",
            fiscal_year=fiscal_year,
            unit="ratio",
            formula="financial_debt / (share_capital + premiums_and_reserves + net_income_balance)",
            numerator_selections=[fin_debt],
            denominator_selections=eq_sels,
            numerator_fn=lambda: fin_debt.value_xof or Decimal(0),
            denominator_fn=equity_val,
            require_positive_denominator=True,
            non_positive_denominator_reason="Capitaux propres négatifs ou nuls : ratio dette/fonds propres exclu.",
        )
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="gross_debt_to_equity",
            metric_label="Endettement financier brut (trésorerie passif incluse) / capitaux propres",
            fiscal_year=fiscal_year,
            unit="ratio",
            formula=(
                "(financial_debt + cash_liabilities) / (share_capital + premiums_and_reserves + net_income_balance)"
            ),
            numerator_selections=[fin_debt, cash_l],
            denominator_selections=eq_sels,
            numerator_fn=lambda: (fin_debt.value_xof or Decimal(0)) + (cash_l.value_xof or Decimal(0)),
            denominator_fn=equity_val,
            require_positive_denominator=True,
            non_positive_denominator_reason=(
                "Capitaux propres négatifs ou nuls : ratio endettement brut/fonds propres exclu."
            ),
        )
    )

    # Bloc dédié : solvabilité pro forma post-distribution (disponible en FY2024 pour FILTISAC CI)
    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="pro_forma_post_distribution_equity",
            metric_label="Capitaux propres pro forma après affectation et distribution de prime (XOF)",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="share_premium_distribution.equity_total",
            selections=[post_dist_eq],
            value_fn=lambda: post_dist_eq.value_xof or Decimal(0),
            methodological_note=PRO_FORMA_EQUITY_NOTE,
            force_conditional=True,
        )
    )

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="pro_forma_net_cash_after_distribution",
            metric_label="Trésorerie nette pro forma après distribution totale supposée financée 100 % en cash (XOF)",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="(cash_assets - cash_liabilities) - total_distribution",
            selections=[cash_a, cash_l, tot_dist],
            value_fn=lambda: (
                (cash_a.value_xof or Decimal(0)) - (cash_l.value_xof or Decimal(0)) - (tot_dist.value_xof or Decimal(0))
            ),
            methodological_note=PRO_FORMA_CASH_NOTE,
            force_conditional=True,
        )
    )

    return results
