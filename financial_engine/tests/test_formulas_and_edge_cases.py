"""Tests unitaires des formules, divisions par zéro, valeurs manquantes et signes négatifs."""

from __future__ import annotations

from decimal import Decimal

from financial_engine.cash_flow import compute_cash_flow_metrics
from financial_engine.data_quality import CONDITIONAL, EXCLUDED, RELIABLE, UNAVAILABLE
from financial_engine.growth import compute_growth_metrics
from financial_engine.liquidity import compute_liquidity_metrics
from financial_engine.profitability import compute_profitability_metrics
from financial_engine.solvency import compute_solvency_metrics
from financial_engine.tests.helpers import build_dataset, make_obs_row


def _by_code(records):
    return {r.metric_code: r for r in records}


def _standard_two_year_fixture() -> list[dict[str, str]]:
    """Jeu synthétique exact sur 2 exercices (2023 et 2024) aux résultats connus."""
    rows: list[dict[str, str]] = []
    idx = 1

    def add(**kwargs) -> None:
        nonlocal idx
        rows.append(make_obs_row(f"T-{idx:03d}", **kwargs))
        idx += 1

    # FY 2023 : Actif = 1 000 k, Capitaux propres = 400 k (200 + 150 + 50)
    add(fiscal_year=2023, statement="income_statement", metric_code="revenue_statement", amount_reported="2000")
    add(fiscal_year=2023, statement="income_statement", metric_code="ebitda_ebe", amount_reported="300")
    add(fiscal_year=2023, statement="income_statement", metric_code="operating_income", amount_reported="200")
    add(fiscal_year=2023, statement="income_statement", metric_code="ordinary_activities_result", amount_reported="180")
    add(fiscal_year=2023, statement="income_statement", metric_code="hao_result", amount_reported="0")
    add(fiscal_year=2023, statement="income_statement", metric_code="net_income_income_statement", amount_reported="50")
    add(fiscal_year=2023, statement="balance_sheet", metric_code="total_assets", amount_reported="1000")
    add(fiscal_year=2023, statement="balance_sheet", metric_code="total_liabilities_and_equity", amount_reported="1000")
    add(fiscal_year=2023, statement="balance_sheet", metric_code="share_capital", amount_reported="200")
    add(fiscal_year=2023, statement="balance_sheet", metric_code="premiums_and_reserves", amount_reported="150")
    add(fiscal_year=2023, statement="balance_sheet", metric_code="net_income_balance", amount_reported="50")
    add(fiscal_year=2023, statement="balance_sheet", metric_code="financial_debt", amount_reported="300")
    add(fiscal_year=2023, statement="balance_sheet", metric_code="operating_liabilities", amount_reported="200")
    add(fiscal_year=2023, statement="balance_sheet", metric_code="cash_liabilities", amount_reported="100")
    add(fiscal_year=2023, statement="balance_sheet", metric_code="inventory", amount_reported="250")
    add(fiscal_year=2023, statement="balance_sheet", metric_code="receivables_and_similar", amount_reported="350")
    add(fiscal_year=2023, statement="balance_sheet", metric_code="cash_assets", amount_reported="40")

    # FY 2024 : CA = 2 500 k (+25%), EBE = 500 k (20%), EBIT = 250 k (10%), RAO = 240 k, RN = 150 k (6%)
    # Actif = 1 400 k (moyenne = 1 200 k => ROA = 150/1200 = 12,5 %, operating_roa = 250/1200 = 20,8333 %)
    # CP = 600 k (200 + 250 + 150 ; moyenne = 500 k => ROE = 150/500 = 30 %)
    add(fiscal_year=2024, statement="income_statement", metric_code="revenue_statement", amount_reported="2500")
    add(fiscal_year=2024, statement="income_statement", metric_code="ebitda_ebe", amount_reported="500")
    add(fiscal_year=2024, statement="income_statement", metric_code="operating_income", amount_reported="250")
    add(fiscal_year=2024, statement="income_statement", metric_code="ordinary_activities_result", amount_reported="240")
    add(fiscal_year=2024, statement="income_statement", metric_code="hao_result", amount_reported="10")
    add(
        fiscal_year=2024, statement="income_statement", metric_code="net_income_income_statement", amount_reported="150"
    )
    add(fiscal_year=2024, statement="balance_sheet", metric_code="total_assets", amount_reported="1400")
    add(fiscal_year=2024, statement="balance_sheet", metric_code="total_liabilities_and_equity", amount_reported="1400")
    add(fiscal_year=2024, statement="balance_sheet", metric_code="share_capital", amount_reported="200")
    add(fiscal_year=2024, statement="balance_sheet", metric_code="premiums_and_reserves", amount_reported="250")
    add(fiscal_year=2024, statement="balance_sheet", metric_code="net_income_balance", amount_reported="150")
    add(fiscal_year=2024, statement="balance_sheet", metric_code="financial_debt", amount_reported="240")
    add(fiscal_year=2024, statement="balance_sheet", metric_code="operating_liabilities", amount_reported="460")
    add(fiscal_year=2024, statement="balance_sheet", metric_code="cash_liabilities", amount_reported="100")
    add(fiscal_year=2024, statement="balance_sheet", metric_code="inventory", amount_reported="280")
    add(fiscal_year=2024, statement="balance_sheet", metric_code="receivables_and_similar", amount_reported="420")
    add(fiscal_year=2024, statement="balance_sheet", metric_code="cash_assets", amount_reported="140")
    add(fiscal_year=2024, statement="cash_flow", metric_code="operating_cash_flow", amount_reported="180")
    add(fiscal_year=2024, statement="cash_flow", metric_code="investing_cash_flow", amount_reported="-60")
    add(fiscal_year=2024, statement="cash_flow", metric_code="financing_cash_flow", amount_reported="-80")
    add(fiscal_year=2024, statement="earnings_appropriation", metric_code="dividend_proposed", amount_reported="-75")

    return rows


def test_known_values_all_families():
    ds = build_dataset(_standard_two_year_fixture())

    prof = _by_code(compute_profitability_metrics(ds, "TEST_CO", 2024))
    assert prof["ebitda_margin"].metric_value == "20"
    assert prof["ebitda_margin"].quality_status == RELIABLE
    assert prof["operating_margin"].metric_value == "10"
    assert prof["net_margin"].metric_value == "6"
    assert prof["roa"].metric_value == "12.5"
    assert prof["operating_roa"].metric_value == "20.8333"
    assert prof["ordinary_roa"].metric_value == "20"
    assert prof["roe"].metric_value == "30"
    assert prof["dividend_payout_ratio"].metric_value == "50"

    liq = _by_code(compute_liquidity_metrics(ds, "TEST_CO", 2024))
    # Proxies SYSCOHADA : (280+420+140)/(460+100) = 840/560 = 1.5 ; quick = 560/560 = 1
    assert liq["syscohada_short_term_liquidity_proxy"].metric_value == "1.5"
    assert liq["syscohada_short_term_liquidity_proxy"].quality_status == CONDITIONAL
    assert liq["syscohada_quick_liquidity_proxy"].metric_value == "1"
    # Ratios standard indisponibles sans échéance < 12 mois de dette financière
    assert liq["current_ratio"].quality_status == UNAVAILABLE
    assert liq["quick_ratio"].quality_status == UNAVAILABLE
    # Net cash = (140 - 100) * 1000 = 40 000 XOF
    assert liq["net_cash"].metric_value == "40000"
    assert liq["net_cash"].quality_status == RELIABLE
    # BFR global = (280 + 420 - 460) × 1 000 = 240 000 XOF.
    assert liq["working_capital_bfr"].metric_value == "240000"
    assert liq["operating_working_capital_bfr"].quality_status == UNAVAILABLE

    solv = _by_code(compute_solvency_metrics(ds, "TEST_CO", 2024))
    assert solv["shareholders_equity"].metric_value == "600000"
    assert solv["financial_debt"].metric_value == "240000"
    # Dette financière nette : 240 + 100 - 140 = 200 k, soit 200 000 XOF.
    # Les passifs de trésorerie ne sont comptés qu'une fois.
    assert solv["net_financial_debt"].metric_value == "200000"
    # Gearing = 200 / 600 = 0.3333
    assert solv["gearing"].metric_value == "0.3333"
    # Autonomy = 600 / 1400 * 100 = 42.8571 %
    assert solv["financial_autonomy"].metric_value == "42.8571"
    # Debt / Equity = 240 / 600 = 0.4
    assert solv["debt_to_equity"].metric_value == "0.4"
    # Gross Debt / Equity = (240 + 100) / 600 = 0.5667
    assert solv["gross_debt_to_equity"].metric_value == "0.5667"

    cf = _by_code(compute_cash_flow_metrics(ds, "TEST_CO", 2024))
    assert cf["operating_cash_flow"].metric_value == "180000"
    assert cf["investing_cash_flow"].metric_value == "-60000"
    assert cf["financing_cash_flow"].metric_value == "-80000"
    assert cf["cash_flow_before_financing"].metric_value == "120000"
    assert cf["cash_flow_before_financing"].quality_status == CONDITIONAL
    assert cf["free_cash_flow_organic_capex"].quality_status == UNAVAILABLE
    # Cash conversion = 180 / 150 = 1.2 ; EBITDA cash conversion = 180 / 500 = 0.36
    assert cf["cash_conversion_ratio"].metric_value == "1.2"
    assert cf["cash_conversion_ratio"].quality_status == RELIABLE
    assert cf["ebitda_cash_conversion"].metric_value == "0.36"
    assert cf["ebitda_cash_conversion"].quality_status == CONDITIONAL

    gr = _by_code(compute_growth_metrics(ds, "TEST_CO", 2024))
    assert gr["revenue_growth"].metric_value == "25"
    assert gr["revenue_change_xof"].metric_value == "500000"
    assert gr["ebitda_growth"].metric_value == "66.6667"
    assert gr["operating_income_growth"].metric_value == "25"
    assert gr["net_income_growth"].metric_value == "200"
    assert gr["total_assets_growth"].metric_value == "40"
    assert gr["financial_debt_growth"].metric_value == "-20"
    # Net debt 2023 = 300+100-40 = 360k ; 2024 = 200k => -160 000 XOF
    assert gr["net_financial_debt_change_xof"].metric_value == "-160000"


def test_division_by_zero_is_excluded():
    rows = [
        make_obs_row(
            "Z-1", fiscal_year=2024, statement="income_statement", metric_code="revenue_statement", amount_reported="0"
        ),
        make_obs_row(
            "Z-2", fiscal_year=2024, statement="income_statement", metric_code="ebitda_ebe", amount_reported="100"
        ),
        make_obs_row(
            "Z-3", fiscal_year=2024, statement="income_statement", metric_code="operating_income", amount_reported="50"
        ),
        make_obs_row(
            "Z-4",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="net_income_income_statement",
            amount_reported="0",
        ),
        make_obs_row(
            "Z-5", fiscal_year=2024, statement="cash_flow", metric_code="operating_cash_flow", amount_reported="100"
        ),
        make_obs_row(
            "Z-6", fiscal_year=2024, statement="balance_sheet", metric_code="operating_liabilities", amount_reported="0"
        ),
        make_obs_row(
            "Z-7", fiscal_year=2024, statement="balance_sheet", metric_code="cash_liabilities", amount_reported="0"
        ),
        make_obs_row("Z-8", fiscal_year=2024, statement="balance_sheet", metric_code="inventory", amount_reported="10"),
        make_obs_row(
            "Z-9",
            fiscal_year=2024,
            statement="balance_sheet",
            metric_code="receivables_and_similar",
            amount_reported="10",
        ),
        make_obs_row(
            "Z-10", fiscal_year=2024, statement="balance_sheet", metric_code="cash_assets", amount_reported="10"
        ),
    ]
    ds = build_dataset(rows)

    prof = _by_code(compute_profitability_metrics(ds, "TEST_CO", 2024))
    assert prof["ebitda_margin"].quality_status == EXCLUDED
    assert prof["ebitda_margin"].metric_value == ""
    assert "Division par zéro" in prof["ebitda_margin"].quality_notes

    liq = _by_code(compute_liquidity_metrics(ds, "TEST_CO", 2024))
    assert liq["syscohada_short_term_liquidity_proxy"].quality_status == EXCLUDED
    assert liq["syscohada_short_term_liquidity_proxy"].metric_value == ""

    cf = _by_code(compute_cash_flow_metrics(ds, "TEST_CO", 2024))
    assert cf["cash_conversion_ratio"].quality_status == EXCLUDED
    assert cf["cash_conversion_ratio"].metric_value == ""


def test_missing_dash_and_blank_are_never_imputed_to_zero():
    rows = [
        make_obs_row(
            "M-1",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="revenue_statement",
            amount_reported="1000",
        ),
        make_obs_row(
            "M-2",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="ebitda_ebe",
            missing_status="dash",
            normalization_status="missing_not_imputed",
        ),
        make_obs_row(
            "M-3",
            fiscal_year=2024,
            statement="balance_sheet",
            metric_code="cash_assets",
            missing_status="blank",
            normalization_status="missing_not_imputed",
        ),
        make_obs_row(
            "M-4", fiscal_year=2024, statement="balance_sheet", metric_code="cash_liabilities", amount_reported="500"
        ),
    ]
    ds = build_dataset(rows)

    prof = _by_code(compute_profitability_metrics(ds, "TEST_CO", 2024))
    assert prof["ebitda_margin"].quality_status == UNAVAILABLE
    assert prof["ebitda_margin"].metric_value == ""
    assert prof["ebitda_margin"].numeric_value is None

    liq = _by_code(compute_liquidity_metrics(ds, "TEST_CO", 2024))
    assert liq["net_cash"].quality_status == UNAVAILABLE
    assert liq["net_cash"].metric_value == ""


def test_negative_results_and_negative_equity_handling():
    rows = [
        make_obs_row(
            "N-1",
            fiscal_year=2023,
            statement="income_statement",
            metric_code="revenue_statement",
            amount_reported="1000",
        ),
        make_obs_row(
            "N-2",
            fiscal_year=2023,
            statement="income_statement",
            metric_code="operating_income",
            amount_reported="-200",
        ),
        make_obs_row(
            "N-3",
            fiscal_year=2023,
            statement="income_statement",
            metric_code="net_income_income_statement",
            amount_reported="-300",
        ),
        make_obs_row(
            "N-4",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="revenue_statement",
            amount_reported="1000",
        ),
        make_obs_row(
            "N-5", fiscal_year=2024, statement="income_statement", metric_code="operating_income", amount_reported="-50"
        ),
        make_obs_row(
            "N-6",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="net_income_income_statement",
            amount_reported="-100",
        ),
        make_obs_row(
            "N-7", fiscal_year=2024, statement="cash_flow", metric_code="operating_cash_flow", amount_reported="-80"
        ),
        # Capitaux propres négatifs en 2024 : 100 + 50 - 400 = -250
        make_obs_row(
            "N-8", fiscal_year=2024, statement="balance_sheet", metric_code="share_capital", amount_reported="100"
        ),
        make_obs_row(
            "N-9",
            fiscal_year=2024,
            statement="balance_sheet",
            metric_code="premiums_and_reserves",
            amount_reported="50",
        ),
        make_obs_row(
            "N-10",
            fiscal_year=2024,
            statement="balance_sheet",
            metric_code="net_income_balance",
            amount_reported="-400",
        ),
        make_obs_row(
            "N-11", fiscal_year=2024, statement="balance_sheet", metric_code="financial_debt", amount_reported="500"
        ),
        make_obs_row(
            "N-12", fiscal_year=2024, statement="balance_sheet", metric_code="cash_liabilities", amount_reported="100"
        ),
        make_obs_row(
            "N-13", fiscal_year=2024, statement="balance_sheet", metric_code="cash_assets", amount_reported="50"
        ),
    ]
    ds = build_dataset(rows)

    prof = _by_code(compute_profitability_metrics(ds, "TEST_CO", 2024))
    assert prof["operating_margin"].metric_value == "-5"
    assert prof["operating_margin"].numeric_value == Decimal("-5")
    assert prof["net_margin"].metric_value == "-10"

    cf = _by_code(compute_cash_flow_metrics(ds, "TEST_CO", 2024))
    assert cf["cash_conversion_ratio"].quality_status == EXCLUDED
    assert cf["cash_conversion_ratio"].metric_value == ""

    gr = _by_code(compute_growth_metrics(ds, "TEST_CO", 2024))
    assert gr["operating_income_change_xof"].metric_value == "150000"
    assert gr["operating_income_change_xof"].quality_status == RELIABLE
    assert gr["operating_income_growth"].quality_status == EXCLUDED
    assert gr["operating_income_growth"].metric_value == ""

    solv = _by_code(compute_solvency_metrics(ds, "TEST_CO", 2024))
    assert solv["shareholders_equity"].metric_value == "-250000"
    assert solv["gearing"].quality_status == EXCLUDED
    assert solv["debt_to_equity"].quality_status == EXCLUDED
