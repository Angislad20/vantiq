"""Tests exhaustifs des corrections méthodologiques (`financial_engine`)."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from pathlib import Path

import pytest

from financial_engine import (
    CONDITIONAL,
    EXCLUDED,
    RELIABLE,
    UNAVAILABLE,
    compute_all_metrics,
    load_clean_dataset,
    run_pipeline,
)
from financial_engine.cash_flow import compute_cash_flow_metrics
from financial_engine.liquidity import compute_liquidity_metrics
from financial_engine.profitability import compute_profitability_metrics
from financial_engine.solvency import compute_solvency_metrics
from financial_engine.tests.helpers import build_dataset, make_obs_row

ROOT = Path(__file__).resolve().parents[2]
CLEAN_CSV = ROOT / "data" / "processed" / "validation" / "filtisac_financial_data_clean.csv"
ARCHIVED_METRICS_CSV = ROOT / "archive" / "phase3_v1" / "financial_metrics.csv"
ARCHIVED_ANALYSIS_REPORT = ROOT / "archive" / "phase3_v1" / "financial_analysis_report.md"


def _by_code(records):
    return {r.metric_code: r for r in records}


def test_hao_dominance_flags_net_margin_roa_and_roe_without_altering_values():
    rows = [
        make_obs_row(
            "H-1", fiscal_year=2023, statement="balance_sheet", metric_code="total_assets", amount_reported="1000"
        ),
        make_obs_row(
            "H-2", fiscal_year=2024, statement="balance_sheet", metric_code="total_assets", amount_reported="1000"
        ),
        make_obs_row(
            "H-3", fiscal_year=2023, statement="balance_sheet", metric_code="share_capital", amount_reported="500"
        ),
        make_obs_row(
            "H-4", fiscal_year=2023, statement="balance_sheet", metric_code="premiums_and_reserves", amount_reported="0"
        ),
        make_obs_row(
            "H-5", fiscal_year=2023, statement="balance_sheet", metric_code="net_income_balance", amount_reported="0"
        ),
        make_obs_row(
            "H-6", fiscal_year=2024, statement="balance_sheet", metric_code="share_capital", amount_reported="500"
        ),
        make_obs_row(
            "H-7", fiscal_year=2024, statement="balance_sheet", metric_code="premiums_and_reserves", amount_reported="0"
        ),
        make_obs_row(
            "H-8", fiscal_year=2024, statement="balance_sheet", metric_code="net_income_balance", amount_reported="400"
        ),
        make_obs_row(
            "H-9",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="revenue_statement",
            amount_reported="1000",
        ),
        make_obs_row(
            "H-10",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="operating_income",
            amount_reported="-50",
        ),
        make_obs_row(
            "H-11",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="ordinary_activities_result",
            amount_reported="100",
        ),
        make_obs_row(
            "H-12", fiscal_year=2024, statement="income_statement", metric_code="hao_result", amount_reported="300"
        ),
        make_obs_row(
            "H-13",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="net_income_income_statement",
            amount_reported="400",
        ),
    ]
    ds = build_dataset(rows)
    prof = _by_code(compute_profitability_metrics(ds, "TEST_CO", 2024))

    # Valeurs inchangées mais JAMAIS `reliable` car |HAO| (300k) > |EBIT| (50k)
    assert prof["net_margin"].metric_value == "40"
    assert prof["net_margin"].quality_status == CONDITIONAL
    assert "Signal de prudence HAO" in prof["net_margin"].quality_notes
    assert "heuristique non causale" in prof["net_margin"].quality_notes
    assert "Contribution signée HAO / Résultat net : +75.00 %" in prof["net_margin"].quality_notes

    assert prof["roa"].metric_value == "40"
    assert prof["roa"].quality_status == CONDITIONAL
    assert "Signal de prudence HAO" in prof["roa"].quality_notes

    # Avg equity = (500 + 900) / 2 = 700 -> ROE = 400 / 700 * 100 = 57.1429 %
    assert prof["roe"].metric_value == "57.1429"
    assert prof["roe"].quality_status == CONDITIONAL
    assert "Signal de prudence HAO" in prof["roe"].quality_notes

    # Operating ROA et Ordinary ROA : -5 % et +10 % (fiables ici)
    assert prof["operating_roa"].metric_value == "-5"
    assert prof["operating_roa"].quality_status == RELIABLE
    assert prof["ordinary_roa"].metric_value == "10"
    assert prof["ordinary_roa"].quality_status == RELIABLE


def test_cash_flow_before_financing_naming_and_ebitda_cash_conversion():
    rows = [
        make_obs_row(
            "CF-1", fiscal_year=2024, statement="cash_flow", metric_code="operating_cash_flow", amount_reported="300"
        ),
        make_obs_row(
            "CF-2", fiscal_year=2024, statement="cash_flow", metric_code="investing_cash_flow", amount_reported="500"
        ),
        make_obs_row(
            "CF-3", fiscal_year=2024, statement="income_statement", metric_code="ebitda_ebe", amount_reported="200"
        ),
        # Exercice à EBE négatif pour tester l'exclusion
        make_obs_row(
            "CF-4", fiscal_year=2023, statement="cash_flow", metric_code="operating_cash_flow", amount_reported="-100"
        ),
        make_obs_row(
            "CF-5", fiscal_year=2023, statement="income_statement", metric_code="ebitda_ebe", amount_reported="-50"
        ),
    ]
    ds = build_dataset(rows)
    cf24 = _by_code(compute_cash_flow_metrics(ds, "TEST_CO", 2024))

    assert "free_cash_flow" not in cf24
    assert "cash_flow_before_financing" in cf24
    assert cf24["cash_flow_before_financing"].metric_value == "800000"
    assert "Free Cash Flow" not in cf24["cash_flow_before_financing"].metric_label
    assert cf24["free_cash_flow_organic_capex"].quality_status == UNAVAILABLE

    # CFO / EBE = 300 / 200 = 1.5
    assert cf24["ebitda_cash_conversion"].metric_value == "1.5"
    assert cf24["ebitda_cash_conversion"].quality_status == CONDITIONAL
    assert "Proxy opérationnel" in cf24["ebitda_cash_conversion"].quality_notes

    # EBE <= 0 -> excluded
    cf23 = _by_code(compute_cash_flow_metrics(ds, "TEST_CO", 2023))
    assert cf23["ebitda_cash_conversion"].quality_status == EXCLUDED
    assert cf23["ebitda_cash_conversion"].metric_value == ""


def test_liquidity_proxy_naming_and_standard_ratio_maturity_gate():
    base_rows = [
        make_obs_row(
            "L-1", fiscal_year=2024, statement="balance_sheet", metric_code="inventory", amount_reported="200"
        ),
        make_obs_row(
            "L-2",
            fiscal_year=2024,
            statement="balance_sheet",
            metric_code="receivables_and_similar",
            amount_reported="300",
        ),
        make_obs_row(
            "L-3", fiscal_year=2024, statement="balance_sheet", metric_code="cash_assets", amount_reported="100"
        ),
        make_obs_row(
            "L-4",
            fiscal_year=2024,
            statement="balance_sheet",
            metric_code="operating_liabilities",
            amount_reported="250",
        ),
        make_obs_row(
            "L-5", fiscal_year=2024, statement="balance_sheet", metric_code="cash_liabilities", amount_reported="50"
        ),
    ]
    # Sans short_term_financial_debt -> proxies calculés, standard current_ratio / quick_ratio unavailable
    ds_no_st = build_dataset(base_rows)
    liq_no_st = _by_code(compute_liquidity_metrics(ds_no_st, "TEST_CO", 2024))
    assert liq_no_st["syscohada_short_term_liquidity_proxy"].metric_value == "2"
    assert liq_no_st["syscohada_quick_liquidity_proxy"].metric_value == "1.3333"
    note = liq_no_st["syscohada_short_term_liquidity_proxy"].quality_notes
    assert "moins de 12 mois" in note
    assert "segmentées" in note
    assert "n'est pas équivalent" in note
    assert liq_no_st["current_ratio"].quality_status == UNAVAILABLE
    assert liq_no_st["quick_ratio"].quality_status == UNAVAILABLE

    # Avec short_term_financial_debt vérifié (= 100) -> standard current_ratio = 600 / 400 = 1.5, quick = 400 / 400 = 1
    with_st = [
        *base_rows,
        make_obs_row(
            "L-6",
            fiscal_year=2024,
            statement="balance_sheet",
            metric_code="short_term_financial_debt",
            amount_reported="100",
        ),
    ]
    ds_st = build_dataset(with_st)
    liq_st = _by_code(compute_liquidity_metrics(ds_st, "TEST_CO", 2024))
    assert liq_st["current_ratio"].metric_value == "1.5"
    assert liq_st["current_ratio"].quality_status == RELIABLE
    assert liq_st["quick_ratio"].metric_value == "1"
    assert liq_st["quick_ratio"].quality_status == RELIABLE


def test_exact_fcfa_dividends_total_distribution_and_pro_forma_solvency():
    rows = [
        make_obs_row(
            "D-1",
            fiscal_year=2024,
            statement="earnings_appropriation",
            metric_code="appropriation_net_income",
            amount_reported="1000000",
            scale_to_xof="1",
            unit_label="FCFA",
            rounding_precision_xof="1",
        ),
        make_obs_row(
            "D-2",
            fiscal_year=2024,
            statement="earnings_appropriation",
            metric_code="dividend_proposed",
            amount_reported="-800000",
            scale_to_xof="1",
            unit_label="FCFA",
            rounding_precision_xof="1",
        ),
        make_obs_row(
            "D-3",
            fiscal_year=2024,
            statement="distribution_summary",
            metric_code="premium_distribution",
            amount_reported="400000",
            scale_to_xof="1",
            unit_label="FCFA",
            rounding_precision_xof="1",
        ),
        make_obs_row(
            "D-4",
            fiscal_year=2024,
            statement="distribution_summary",
            metric_code="total_distribution",
            amount_reported="1200000",
            scale_to_xof="1",
            unit_label="FCFA",
            rounding_precision_xof="1",
        ),
        make_obs_row(
            "D-5",
            fiscal_year=2024,
            statement="share_premium_distribution",
            metric_code="equity_total",
            amount_reported="5000000",
            scale_to_xof="1",
            unit_label="FCFA",
            rounding_precision_xof="1",
        ),
        make_obs_row(
            "D-6", fiscal_year=2024, statement="balance_sheet", metric_code="cash_assets", amount_reported="1000"
        ),
        make_obs_row(
            "D-7", fiscal_year=2024, statement="balance_sheet", metric_code="cash_liabilities", amount_reported="100"
        ),
    ]
    ds = build_dataset(rows)
    prof = _by_code(compute_profitability_metrics(ds, "TEST_CO", 2024))
    assert prof["dividend_payout_ratio"].metric_value == "80"
    assert prof["dividend_payout_ratio"].denominator_observation_ids == "D-1"
    assert "ne préjuge pas du versement" in prof["dividend_payout_ratio"].quality_notes
    assert prof["total_distribution_ratio"].metric_value == "120"
    assert prof["proposed_earnings_dividend_xof"].metric_value == "800000"
    assert prof["proposed_share_premium_distribution_xof"].metric_value == "400000"
    assert prof["proposed_total_distribution_xof"].metric_value == "1200000"

    solv = _by_code(compute_solvency_metrics(ds, "TEST_CO", 2024))
    assert solv["pro_forma_post_distribution_equity"].metric_value == "5000000"
    assert solv["pro_forma_post_distribution_equity"].quality_status == CONDITIONAL
    assert "PRO FORMA" in solv["pro_forma_post_distribution_equity"].quality_notes
    # Net cash = (1000 - 100)*1000 = 900 000 ; - 1 200 000 = -300 000
    assert solv["pro_forma_net_cash_after_distribution"].metric_value == "-300000"
    assert solv["pro_forma_net_cash_after_distribution"].quality_status == CONDITIONAL
    assert "HYPOTHÈSE PRO FORMA" in solv["pro_forma_net_cash_after_distribution"].quality_notes


def test_missing_data_and_zero_denominators():
    rows = [
        make_obs_row(
            "E-1", fiscal_year=2024, statement="income_statement", metric_code="ebitda_ebe", amount_reported="0"
        ),
        make_obs_row(
            "E-2", fiscal_year=2024, statement="cash_flow", metric_code="operating_cash_flow", amount_reported="100"
        ),
        make_obs_row(
            "E-3",
            fiscal_year=2024,
            statement="balance_sheet",
            metric_code="total_assets",
            missing_status="dash",
            normalization_status="missing_not_imputed",
        ),
        make_obs_row(
            "E-4", fiscal_year=2024, statement="income_statement", metric_code="operating_income", amount_reported="50"
        ),
    ]
    ds = build_dataset(rows)
    cf = _by_code(compute_cash_flow_metrics(ds, "TEST_CO", 2024))
    assert cf["ebitda_cash_conversion"].quality_status == EXCLUDED
    assert cf["ebitda_cash_conversion"].metric_value == ""

    prof = _by_code(compute_profitability_metrics(ds, "TEST_CO", 2024))
    assert prof["operating_roa"].quality_status == UNAVAILABLE
    assert prof["operating_roa"].metric_value == ""


@pytest.mark.skipif(
    not (CLEAN_CSV.exists() and ARCHIVED_METRICS_CSV.exists() and ARCHIVED_ANALYSIS_REPORT.exists()),
    reason="Local FILTISAC corpus and archive not present in clean clone / CI.",
)
def test_filtisac_analysis_end_to_end_determinism_and_historical_preservation(tmp_path: Path):
    # Empreintes des livrables originaux avant exécution
    metrics_hash_before = hashlib.sha256(ARCHIVED_METRICS_CSV.read_bytes()).hexdigest()
    report_hash_before = hashlib.sha256(ARCHIVED_ANALYSIS_REPORT.read_bytes()).hexdigest()

    csv1, rep1 = tmp_path / "m1.csv", tmp_path / "r1.md"
    csv2, rep2 = tmp_path / "m2.csv", tmp_path / "r2.md"
    recs, _ = run_pipeline(CLEAN_CSV, csv1, rep1)
    run_pipeline(CLEAN_CSV, csv2, rep2)

    # Déterminisme strict
    assert csv1.read_bytes() == csv2.read_bytes()
    assert rep1.read_bytes() == rep2.read_bytes()

    # Préservation des fichiers originaux
    assert hashlib.sha256(ARCHIVED_METRICS_CSV.read_bytes()).hexdigest() == metrics_hash_before
    assert hashlib.sha256(ARCHIVED_ANALYSIS_REPORT.read_bytes()).hexdigest() == report_hash_before

    idx = {(r.metric_code, r.fiscal_year): r for r in recs}

    # Vérifications FILTISAC CI FY2024
    assert idx[("roa", 2024)].metric_value == "33.2763"
    assert idx[("roa", 2024)].quality_status == CONDITIONAL
    assert "Signal de prudence HAO" in idx[("roa", 2024)].quality_notes
    assert "+101.44 %" in idx[("roa", 2024)].quality_notes

    assert idx[("net_margin", 2024)].metric_value == "60.5817"
    assert idx[("net_margin", 2024)].quality_status == CONDITIONAL
    assert "Signal de prudence HAO" in idx[("net_margin", 2024)].quality_notes

    # FY2022 : HAO négatif (-591M) vs EBIT (-203M) -> signal de prudence + contribution signée négative
    assert "Signal de prudence HAO" in idx[("net_margin", 2022)].quality_notes
    assert "-385.27 %" in idx[("net_margin", 2022)].quality_notes

    assert idx[("operating_roa", 2024)].metric_value == "-1.5787"
    assert idx[("ordinary_roa", 2024)].metric_value == "7.7673"
    assert idx[("operating_roa", 2023)].metric_value == "3.0343"

    # Dividendes FY2024 en FCFA exact (OBS-0349) + distribution totale
    assert idx[("dividend_payout_ratio", 2024)].denominator_observation_ids == "OBS-0349"
    assert idx[("dividend_payout_ratio", 2024)].metric_value == "100.1165"
    assert idx[("total_distribution_ratio", 2024)].metric_value == "151.7425"
    assert idx[("dividend_payout_ratio", 2022)].quality_status == EXCLUDED
    assert idx[("dividend_payout_ratio", 2023)].quality_status == EXCLUDED

    # Cash flow naming & EBITDA cash conversion (+ réserve BFR FY2024)
    assert ("free_cash_flow", 2024) not in idx
    assert idx[("cash_flow_before_financing", 2024)].numeric_value == Decimal("32065820000")
    assert idx[("free_cash_flow_organic_capex", 2024)].quality_status == UNAVAILABLE
    # CFO 2024 (4 364 937) / EBE 2024 (473 316) = 9.2220x
    assert idx[("ebitda_cash_conversion", 2024)].metric_value == "9.222"
    assert "OBS-0321" in idx[("ebitda_cash_conversion", 2024)].quality_notes
    assert "4365764000" in idx[("ebitda_cash_conversion", 2024)].quality_notes
    assert "capacité récurrente" in idx[("ebitda_cash_conversion", 2024)].quality_notes

    # Des indicateurs de liquidité approximatifs existent, pas les ratios général et immédiat.
    assert idx[("syscohada_short_term_liquidity_proxy", 2024)].metric_value == "3.7663"
    assert idx[("current_ratio", 2024)].quality_status == UNAVAILABLE
    assert idx[("quick_ratio", 2024)].quality_status == UNAVAILABLE

    # Pro forma post-distribution FY2024
    assert idx[("pro_forma_post_distribution_equity", 2024)].numeric_value == Decimal("15237219786")
    # Net cash 2024 (18 831 390 000) - total_distribution (28 216 936 800) = -9 385 546 800
    assert idx[("pro_forma_net_cash_after_distribution", 2024)].numeric_value == Decimal("-9385546800")
    assert idx[("pro_forma_net_cash_after_distribution", 2024)].quality_status == CONDITIONAL

    # Vérifier le chargement direct
    ds = load_clean_dataset(CLEAN_CSV)
    assert len(compute_all_metrics(ds)) == len(recs)
