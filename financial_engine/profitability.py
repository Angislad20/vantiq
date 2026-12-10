"""Ratios de rentabilité et politique de distribution (Phase 3.2 — corrections méthodologiques).

Corrections intégrées suite à la revue indépendante Phase 3.1 :
    - Ajout de `operating_roa` (EBIT / actif total moyen × 100) et `ordinary_roa`
      (RAO / actif total moyen × 100).
    - Extension de la règle de dominance HAO (`abs(hao_result) > abs(operating_income)`)
      à `net_margin`, `roa` et `roe` : aucun de ces indicateurs n'est classé `reliable`
      lorsque le résultat HAO domine le résultat d'exploitation.
    - Pour `dividend_payout_ratio`, priorité à `appropriation_net_income` (en FCFA exact)
      lorsqu'il est publié dans le même tableau que `dividend_proposed`, afin d'éviter le
      mélange kFCFA / FCFA.
    - Ajout de `total_distribution_ratio` et distinction explicite des montants proposés
      (dividendes sur résultat, distribution de prime d'émission, total distribué) sans
      jamais inférer que la distribution proposée a été effectivement versée.
"""

from __future__ import annotations

from decimal import Decimal

from financial_engine.data_loader import FinancialDataset, SelectionResult
from financial_engine.data_quality import (
    MetricRecord,
    compute_linear_metric,
    compute_ratio_metric,
)

CATEGORY = "profitability"
HUNDRED = Decimal(100)
TWO = Decimal(2)

PROPOSED_NOT_PAID_NOTE = (
    "Distribution proposée dans le projet d'affectation / récapitulatif des distributions "
    "(ne préjuge pas du versement effectif ultérieur)."
)


def _hao_dominance_flag(
    hao: SelectionResult,
    op_inc: SelectionResult,
    net_inc: SelectionResult,
    metric_label: str,
) -> tuple[bool, str]:
    """Signal de prudence heuristique : `abs(hao_result) > abs(operating_income)`.

    Distingue explicitement la dominance relative par rapport à l'EBIT de la contribution
    signée du HAO au résultat net, sans présenter l'heuristique comme une preuve de causalité.
    """
    if not (hao.is_usable and op_inc.is_usable):
        return False, ""
    hao_v = hao.value_xof or Decimal(0)
    op_v = op_inc.value_xof or Decimal(0)
    if abs(hao_v) > abs(op_v) and abs(hao_v) > 0:
        assert hao.observation is not None and op_inc.observation is not None
        contrib_txt = ""
        if net_inc.is_usable and (net_inc.value_xof or Decimal(0)) != 0:
            ni_v = net_inc.value_xof or Decimal(1)
            pct = (hao_v / ni_v * HUNDRED).quantize(Decimal("0.01"))
            contrib_txt = f" Contribution signée HAO / Résultat net : {pct:+} % (sur {ni_v} XOF)."
        return True, (
            f"Signal de prudence HAO (heuristique non causale) : dominance relative |hao_result| "
            f"({hao_v} XOF, {hao.observation.observation_id}) > |operating_income| "
            f"({op_v} XOF, {op_inc.observation.observation_id}).{contrib_txt} "
            f"{metric_label} ne peut pas être classé `reliable` ; à lire conjointement avec "
            "`operating_margin` / `operating_roa`."
        )
    return False, ""


def compute_profitability_metrics(dataset: FinancialDataset, entity_id: str, fiscal_year: int) -> list[MetricRecord]:
    """Calcule les indicateurs de rentabilité et de distribution pour `(entity_id, fiscal_year)`."""
    rev = dataset.select(entity_id, fiscal_year, "income_statement", "revenue_statement")
    ebe = dataset.select(entity_id, fiscal_year, "income_statement", "ebitda_ebe")
    op_inc = dataset.select(entity_id, fiscal_year, "income_statement", "operating_income")
    rao = dataset.select(entity_id, fiscal_year, "income_statement", "ordinary_activities_result")
    hao = dataset.select(entity_id, fiscal_year, "income_statement", "hao_result")
    net_inc = dataset.select(entity_id, fiscal_year, "income_statement", "net_income_income_statement")

    assets_curr = dataset.select(entity_id, fiscal_year, "balance_sheet", "total_assets")
    assets_prev = dataset.select(entity_id, fiscal_year - 1, "balance_sheet", "total_assets")

    cap_curr = dataset.select(entity_id, fiscal_year, "balance_sheet", "share_capital")
    res_curr = dataset.select(entity_id, fiscal_year, "balance_sheet", "premiums_and_reserves")
    nib_curr = dataset.select(entity_id, fiscal_year, "balance_sheet", "net_income_balance")

    cap_prev = dataset.select(entity_id, fiscal_year - 1, "balance_sheet", "share_capital")
    res_prev = dataset.select(entity_id, fiscal_year - 1, "balance_sheet", "premiums_and_reserves")
    nib_prev = dataset.select(entity_id, fiscal_year - 1, "balance_sheet", "net_income_balance")

    div_prop = dataset.select(entity_id, fiscal_year, "earnings_appropriation", "dividend_proposed")
    approp_ni = dataset.select(entity_id, fiscal_year, "earnings_appropriation", "appropriation_net_income")
    prem_dist = dataset.select(entity_id, fiscal_year, "distribution_summary", "premium_distribution")
    tot_dist = dataset.select(entity_id, fiscal_year, "distribution_summary", "total_distribution")

    hao_dom_nm, hao_note_nm = _hao_dominance_flag(hao, op_inc, net_inc, "La marge nette")
    hao_dom_roa, hao_note_roa = _hao_dominance_flag(hao, op_inc, net_inc, "Le ROA")
    hao_dom_roe, hao_note_roe = _hao_dominance_flag(hao, op_inc, net_inc, "Le ROE")

    def avg_assets() -> Decimal:
        return ((assets_prev.value_xof or Decimal(0)) + (assets_curr.value_xof or Decimal(0))) / TWO

    results: list[MetricRecord] = []

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="ebitda_margin",
            metric_label="Marge EBE",
            fiscal_year=fiscal_year,
            unit="%",
            formula="(ebitda_ebe / revenue_statement) * 100",
            numerator_selections=[ebe],
            denominator_selections=[rev],
            numerator_fn=lambda: ebe.value_xof or Decimal(0),
            denominator_fn=lambda: rev.value_xof or Decimal(0),
            scale=HUNDRED,
            require_positive_denominator=True,
            non_positive_denominator_reason="Chiffre d'affaires négatif ou nul : marge EBE non pertinente.",
        )
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="operating_margin",
            metric_label="Marge opérationnelle",
            fiscal_year=fiscal_year,
            unit="%",
            formula="(operating_income / revenue_statement) * 100",
            numerator_selections=[op_inc],
            denominator_selections=[rev],
            numerator_fn=lambda: op_inc.value_xof or Decimal(0),
            denominator_fn=lambda: rev.value_xof or Decimal(0),
            scale=HUNDRED,
            require_positive_denominator=True,
            non_positive_denominator_reason="Chiffre d'affaires négatif ou nul : marge opérationnelle non pertinente.",
        )
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="net_margin",
            metric_label="Marge nette",
            fiscal_year=fiscal_year,
            unit="%",
            formula="(net_income_income_statement / revenue_statement) * 100",
            numerator_selections=[net_inc],
            denominator_selections=[rev],
            numerator_fn=lambda: net_inc.value_xof or Decimal(0),
            denominator_fn=lambda: rev.value_xof or Decimal(0),
            scale=HUNDRED,
            require_positive_denominator=True,
            non_positive_denominator_reason="Chiffre d'affaires négatif ou nul : marge nette non pertinente.",
            methodological_note=hao_note_nm,
            force_conditional=hao_dom_nm,
        )
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="roa",
            metric_label="Rentabilité économique (ROA sur actif total moyen)",
            fiscal_year=fiscal_year,
            unit="%",
            formula="(net_income_income_statement[N] / ((total_assets[N-1] + total_assets[N]) / 2)) * 100",
            numerator_selections=[net_inc],
            denominator_selections=[assets_prev, assets_curr],
            numerator_fn=lambda: net_inc.value_xof or Decimal(0),
            denominator_fn=avg_assets,
            scale=HUNDRED,
            require_positive_denominator=True,
            non_positive_denominator_reason="Actif total moyen négatif ou nul : ROA non pertinent.",
            methodological_note=hao_note_roa,
            force_conditional=hao_dom_roa,
        )
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="operating_roa",
            metric_label="Rentabilité opérationnelle des actifs (Operating ROA sur actif moyen)",
            fiscal_year=fiscal_year,
            unit="%",
            formula="(operating_income[N] / ((total_assets[N-1] + total_assets[N]) / 2)) * 100",
            numerator_selections=[op_inc],
            denominator_selections=[assets_prev, assets_curr],
            numerator_fn=lambda: op_inc.value_xof or Decimal(0),
            denominator_fn=avg_assets,
            scale=HUNDRED,
            require_positive_denominator=True,
            non_positive_denominator_reason="Actif total moyen négatif ou nul : Operating ROA non pertinent.",
        )
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="ordinary_roa",
            metric_label="Rentabilité des activités ordinaires sur actif moyen (Ordinary ROA)",
            fiscal_year=fiscal_year,
            unit="%",
            formula="(ordinary_activities_result[N] / ((total_assets[N-1] + total_assets[N]) / 2)) * 100",
            numerator_selections=[rao],
            denominator_selections=[assets_prev, assets_curr],
            numerator_fn=lambda: rao.value_xof or Decimal(0),
            denominator_fn=avg_assets,
            scale=HUNDRED,
            require_positive_denominator=True,
            non_positive_denominator_reason="Actif total moyen négatif ou nul : Ordinary ROA non pertinent.",
        )
    )

    eq_den_selections = [cap_prev, res_prev, nib_prev, cap_curr, res_curr, nib_curr]
    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="roe",
            metric_label="Rentabilité des capitaux propres (ROE sur capitaux propres moyens)",
            fiscal_year=fiscal_year,
            unit="%",
            formula=(
                "(net_income_income_statement[N] / (((share_capital[N-1] + premiums_and_reserves[N-1] + "
                "net_income_balance[N-1]) + (share_capital[N] + premiums_and_reserves[N] + "
                "net_income_balance[N])) / 2)) * 100"
            ),
            numerator_selections=[net_inc],
            denominator_selections=eq_den_selections,
            numerator_fn=lambda: net_inc.value_xof or Decimal(0),
            denominator_fn=lambda: (
                (
                    (
                        (cap_prev.value_xof or Decimal(0))
                        + (res_prev.value_xof or Decimal(0))
                        + (nib_prev.value_xof or Decimal(0))
                    )
                    + (
                        (cap_curr.value_xof or Decimal(0))
                        + (res_curr.value_xof or Decimal(0))
                        + (nib_curr.value_xof or Decimal(0))
                    )
                )
                / TWO
            ),
            scale=HUNDRED,
            require_positive_denominator=True,
            non_positive_denominator_reason=(
                "Capitaux propres moyens négatifs ou nuls : ROE non pertinent, calcul exclu."
            ),
            methodological_note=hao_note_roe,
            force_conditional=hao_dom_roe,
        )
    )

    # Politique de distribution : préférer `appropriation_net_income` (en FCFA exact)
    # lorsqu'il est disponible afin d'éviter le mélange kFCFA / FCFA.
    use_exact_approp_ni = approp_ni.is_usable
    payout_den = approp_ni if use_exact_approp_ni else net_inc
    payout_formula = (
        "(abs(dividend_proposed) / appropriation_net_income) * 100"
        if use_exact_approp_ni
        else "(abs(dividend_proposed) / net_income_income_statement) * 100"
    )
    payout_note = (
        "Calcul homogène en FCFA exact (dividend_proposed / appropriation_net_income, sans mélange kFCFA/FCFA). "
        + PROPOSED_NOT_PAID_NOTE
        if use_exact_approp_ni
        else PROPOSED_NOT_PAID_NOTE
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="dividend_payout_ratio",
            metric_label="Taux de distribution sur résultat (dividendes proposés / résultat net)",
            fiscal_year=fiscal_year,
            unit="%",
            formula=payout_formula,
            numerator_selections=[div_prop],
            denominator_selections=[payout_den],
            numerator_fn=lambda: abs(div_prop.value_xof or Decimal(0)),
            denominator_fn=lambda: payout_den.value_xof or Decimal(0),
            scale=HUNDRED,
            require_positive_denominator=True,
            non_positive_denominator_reason=(
                "Résultat net négatif ou nul : taux de distribution non pertinent, calcul exclu."
            ),
            methodological_note=payout_note,
            force_conditional=True,
        )
    )

    results.append(
        compute_ratio_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="total_distribution_ratio",
            metric_label="Taux de distribution totale proposée (résultat + prime d'émission / résultat d'affectation)",
            fiscal_year=fiscal_year,
            unit="%",
            formula="(total_distribution / appropriation_net_income) * 100",
            numerator_selections=[tot_dist],
            denominator_selections=[approp_ni],
            numerator_fn=lambda: tot_dist.value_xof or Decimal(0),
            denominator_fn=lambda: approp_ni.value_xof or Decimal(0),
            scale=HUNDRED,
            require_positive_denominator=True,
            non_positive_denominator_reason=(
                "Résultat d'affectation négatif ou nul : taux de distribution totale non pertinent, calcul exclu."
            ),
            methodological_note=(
                "Inclut les dividendes sur résultat et la distribution partielle de prime d'émission en FCFA exact. "
                + PROPOSED_NOT_PAID_NOTE
            ),
            force_conditional=True,
        )
    )

    # Distinction explicite des trois montants de distribution proposés (sans inférer un paiement effectif)
    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="proposed_earnings_dividend_xof",
            metric_label="Dividendes proposés sur résultat (XOF)",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="abs(dividend_proposed)",
            selections=[div_prop],
            value_fn=lambda: abs(div_prop.value_xof or Decimal(0)),
            methodological_note=PROPOSED_NOT_PAID_NOTE,
            force_conditional=True,
        )
    )

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="proposed_share_premium_distribution_xof",
            metric_label="Distribution partielle de prime d'émission proposée (XOF)",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="premium_distribution",
            selections=[prem_dist],
            value_fn=lambda: prem_dist.value_xof or Decimal(0),
            methodological_note=PROPOSED_NOT_PAID_NOTE,
            force_conditional=True,
        )
    )

    results.append(
        compute_linear_metric(
            entity_id=entity_id,
            category=CATEGORY,
            metric_code="proposed_total_distribution_xof",
            metric_label="Distribution totale proposée (résultat + prime d'émission, XOF)",
            fiscal_year=fiscal_year,
            unit="XOF",
            formula="total_distribution",
            selections=[tot_dist],
            value_fn=lambda: tot_dist.value_xof or Decimal(0),
            methodological_note=PROPOSED_NOT_PAID_NOTE,
            force_conditional=True,
        )
    )

    return results
