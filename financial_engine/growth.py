"""Analyse des évolutions annuelles (Phase 3).

Pour les soldes susceptibles de changer de signe (résultat d'exploitation, résultat net),
le moteur calcule :
    1. la variation absolue en XOF (`*_change_xof`), toujours définie dès que N et N−1 existent ;
    2. le taux de croissance en % (`*_growth`), calculé uniquement si la base N−1 est
       strictement positive (`> 0`), et marqué `excluded` lorsque la base N−1 est `<= 0`
       afin d'éviter les pourcentages algébriquement trompeurs sur base négative.
"""

from __future__ import annotations

from decimal import Decimal

from financial_engine.data_loader import FinancialDataset, SelectionResult
from financial_engine.data_quality import MetricRecord, compute_linear_metric, compute_ratio_metric

CATEGORY = "growth"
HUNDRED = Decimal(100)


def _yoy_pair(
    dataset: FinancialDataset,
    *,
    entity_id: str,
    fiscal_year: int,
    statement: str,
    source_metric: str,
    growth_code: str,
    growth_label: str,
    change_code: str,
    change_label: str,
) -> list[MetricRecord]:
    curr: SelectionResult = dataset.select(entity_id, fiscal_year, statement, source_metric)
    prev: SelectionResult = dataset.select(entity_id, fiscal_year - 1, statement, source_metric)

    change_rec = compute_linear_metric(
        entity_id=entity_id,
        category=CATEGORY,
        metric_code=change_code,
        metric_label=change_label,
        fiscal_year=fiscal_year,
        unit="XOF",
        formula=f"{source_metric}[N] - {source_metric}[N-1]",
        selections=[curr, prev],
        value_fn=lambda: (curr.value_xof or Decimal(0)) - (prev.value_xof or Decimal(0)),
    )

    growth_rec = compute_ratio_metric(
        entity_id=entity_id,
        category=CATEGORY,
        metric_code=growth_code,
        metric_label=growth_label,
        fiscal_year=fiscal_year,
        unit="%",
        formula=f"(({source_metric}[N] - {source_metric}[N-1]) / {source_metric}[N-1]) * 100",
        numerator_selections=[curr, prev],
        denominator_selections=[prev],
        numerator_fn=lambda: (curr.value_xof or Decimal(0)) - (prev.value_xof or Decimal(0)),
        denominator_fn=lambda: prev.value_xof or Decimal(0),
        scale=HUNDRED,
        require_positive_denominator=True,
        non_positive_denominator_reason=(
            f"Base N-1 ({source_metric} FY{fiscal_year - 1}) négative ou nulle : taux de croissance en % "
            f"trompeur et exclu ; se référer à la variation absolue `{change_code}` en XOF."
        ),
    )
    return [change_rec, growth_rec]


def compute_growth_metrics(dataset: FinancialDataset, entity_id: str, fiscal_year: int) -> list[MetricRecord]:
    """Calcule les évolutions annuelles (N vs N−1) pour `(entity_id, fiscal_year)`."""
    results: list[MetricRecord] = []

    results.extend(
        _yoy_pair(
            dataset,
            entity_id=entity_id,
            fiscal_year=fiscal_year,
            statement="income_statement",
            source_metric="revenue_statement",
            growth_code="revenue_growth",
            growth_label="Croissance annuelle du chiffre d'affaires (%)",
            change_code="revenue_change_xof",
            change_label="Variation annuelle du chiffre d'affaires (XOF)",
        )
    )

    results.extend(
        _yoy_pair(
            dataset,
            entity_id=entity_id,
            fiscal_year=fiscal_year,
            statement="income_statement",
            source_metric="ebitda_ebe",
            growth_code="ebitda_growth",
            growth_label="Croissance annuelle de l'EBE (%)",
            change_code="ebitda_change_xof",
            change_label="Variation annuelle de l'EBE (XOF)",
        )
    )

    results.extend(
        _yoy_pair(
            dataset,
            entity_id=entity_id,
            fiscal_year=fiscal_year,
            statement="income_statement",
            source_metric="operating_income",
            growth_code="operating_income_growth",
            growth_label="Évolution relative du résultat d'exploitation (%)",
            change_code="operating_income_change_xof",
            change_label="Évolution absolue du résultat d'exploitation (XOF)",
        )
    )

    results.extend(
        _yoy_pair(
            dataset,
            entity_id=entity_id,
            fiscal_year=fiscal_year,
            statement="income_statement",
            source_metric="net_income_income_statement",
            growth_code="net_income_growth",
            growth_label="Évolution relative du résultat net (%)",
            change_code="net_income_change_xof",
            change_label="Évolution absolue du résultat net (XOF)",
        )
    )

    results.extend(
        _yoy_pair(
            dataset,
            entity_id=entity_id,
            fiscal_year=fiscal_year,
            statement="balance_sheet",
            source_metric="total_assets",
            growth_code="total_assets_growth",
            growth_label="Évolution relative du total actif (%)",
            change_code="total_assets_change_xof",
            change_label="Évolution absolue du total actif (XOF)",
        )
    )

    results.extend(
        _yoy_pair(
            dataset,
            entity_id=entity_id,
            fiscal_year=fiscal_year,
            statement="balance_sheet",
            source_metric="financial_debt",
            growth_code="financial_debt_growth",
            growth_label="Évolution relative de la dette financière (%)",
            change_code="financial_debt_change_xof",
            change_label="Évolution absolue de la dette financière (XOF)",
        )
    )

    # Évolution de la dette financière nette (variation absolue en XOF, car le solde peut devenir négatif).
    fd_c = dataset.select(entity_id, fiscal_year, "balance_sheet", "financial_debt")
    cl_c = dataset.select(entity_id, fiscal_year, "balance_sheet", "cash_liabilities")
    ca_c = dataset.select(entity_id, fiscal_year, "balance_sheet", "cash_assets")
    fd_p = dataset.select(entity_id, fiscal_year - 1, "balance_sheet", "financial_debt")
    cl_p = dataset.select(entity_id, fiscal_year - 1, "balance_sheet", "cash_liabilities")
    ca_p = dataset.select(entity_id, fiscal_year - 1, "balance_sheet", "cash_assets")

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="net_financial_debt_change_xof",
            metric_label="Évolution absolue de la dette financière nette (XOF)",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula=(
                "(financial_debt[N] + cash_liabilities[N] - cash_assets[N]) - "
                "(financial_debt[N-1] + cash_liabilities[N-1] - cash_assets[N-1])"
            ),
            selections=[fd_c, cl_c, ca_c, fd_p, cl_p, ca_p],
            value_fn=lambda: (
                ((fd_c.value_xof or Decimal(0)) + (cl_c.value_xof or Decimal(0)) - (ca_c.value_xof or Decimal(0)))
                - ((fd_p.value_xof or Decimal(0)) + (cl_p.value_xof or Decimal(0)) - (ca_p.value_xof or Decimal(0)))
            ),
        )
    )

    return results
