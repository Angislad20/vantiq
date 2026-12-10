"""Tests unitaires sur les unités, années comparatives, exclusions qualité et anomalies bloquantes."""

from __future__ import annotations

from financial_engine.data_loader import NATURE_MONETARY, NATURE_PER_SHARE, NATURE_PERCENTAGE
from financial_engine.data_quality import CONDITIONAL, EXCLUDED, RELIABLE
from financial_engine.profitability import compute_profitability_metrics
from financial_engine.tests.helpers import build_dataset, make_obs_row


def _by_code(records):
    return {r.metric_code: r for r in records}


def test_unconfirmed_unit_observations_are_excluded():
    rows = [
        make_obs_row(
            "U-1",
            fiscal_year=2023,
            statement="income_statement",
            metric_code="net_income_income_statement",
            amount_reported="3000",
        ),
        make_obs_row(
            "U-2",
            fiscal_year=2023,
            statement="earnings_appropriation",
            metric_code="dividend_proposed",
            amount_reported="2000",
            scale_to_xof="1",
            unit_label="FCFA (hypothèse à confirmer)",
            unit_confirmed="false",
            normalization_status="isolated_unit_unconfirmed",
            amount_xof="",
            is_isolated="true",
            isolation_reason="Unité non confirmée.",
            verification_status="needs_review",
        ),
    ]
    ds = build_dataset(rows)
    prof = _by_code(compute_profitability_metrics(ds, "TEST_CO", 2023))
    rec = prof["dividend_payout_ratio"]
    assert rec.quality_status == EXCLUDED
    assert rec.metric_value == ""
    assert "unité non confirmée" in rec.quality_notes


def test_never_mix_percentages_or_per_share_with_monetary():
    rows = [
        make_obs_row(
            "P-1",
            fiscal_year=2024,
            statement="annual_revenue",
            metric_code="revenue_change_pct",
            amount_reported="-20",
            unit_label="%",
            value_nature="percentage",
            unit_confirmed="not_applicable",
            normalization_status="percentage_kept_separate",
            amount_xof="",
            percentage_value="-20",
            rounding_precision_xof="",
        ),
        make_obs_row(
            "P-2",
            fiscal_year=2024,
            statement="distribution_summary",
            metric_code="gross_dividend_per_share",
            amount_reported="2000.67",
            scale_to_xof="1",
            unit_label="FCFA/action",
            value_nature="per_share_amount",
            unit_confirmed="true",
            normalization_status="per_share_kept_separate",
            amount_xof="",
            per_share_xof="2000.67",
            rounding_precision_xof="0.01",
        ),
        # Observation corrompue où un pourcentage aurait reçu le code d'un poste monétaire
        make_obs_row(
            "P-3",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="ebitda_ebe",
            amount_reported="15",
            unit_label="%",
            value_nature="percentage",
            unit_confirmed="not_applicable",
            normalization_status="percentage_kept_separate",
            amount_xof="",
            percentage_value="15",
            rounding_precision_xof="",
        ),
        make_obs_row(
            "P-4",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="revenue_statement",
            amount_reported="1000",
        ),
    ]
    ds = build_dataset(rows)

    # Sélection dans sa vraie nature : OK
    assert ds.select("TEST_CO", 2024, "annual_revenue", "revenue_change_pct", NATURE_PERCENTAGE).is_usable
    assert ds.select("TEST_CO", 2024, "distribution_summary", "gross_dividend_per_share", NATURE_PER_SHARE).is_usable

    # Sélection croisée en monétaire : rejetée !
    bad_pct = ds.select("TEST_CO", 2024, "annual_revenue", "revenue_change_pct", NATURE_MONETARY)
    bad_ps = ds.select("TEST_CO", 2024, "distribution_summary", "gross_dividend_per_share", NATURE_MONETARY)
    assert bad_pct.status == "nature_mismatch"
    assert bad_ps.status == "nature_mismatch"

    # Ratio utilisant P-3 dans un slot monétaire -> EXCLUDED
    prof = _by_code(compute_profitability_metrics(ds, "TEST_CO", 2024))
    assert prof["ebitda_margin"].quality_status == EXCLUDED
    assert prof["ebitda_margin"].metric_value == ""


def test_comparative_years_selection_and_divergence_note():
    rows = [
    # L'exercice 2021 apparaît uniquement comme comparatif dans le document 2022.
        make_obs_row(
            "C-1",
            fiscal_year=2021,
            doc_year=2022,
            period_role="comparative",
            is_primary_source="false",
            statement="income_statement",
            metric_code="revenue_statement",
            amount_reported="1000",
        ),
        make_obs_row(
            "C-2",
            fiscal_year=2021,
            doc_year=2022,
            period_role="comparative",
            is_primary_source="false",
            statement="income_statement",
            metric_code="ebitda_ebe",
            amount_reported="100",
        ),
        # FY 2022 : présent à la fois en primaire (D2022 = 200) et en comparatif (D2023 = 202, divergent !)
        make_obs_row(
            "C-3",
            fiscal_year=2022,
            doc_year=2022,
            period_role="current",
            is_primary_source="true",
            statement="income_statement",
            metric_code="revenue_statement",
            amount_reported="2000",
        ),
        make_obs_row(
            "C-4",
            fiscal_year=2022,
            doc_year=2023,
            period_role="comparative",
            is_primary_source="false",
            statement="income_statement",
            metric_code="ebitda_ebe",
            amount_reported="202",
        ),
        make_obs_row(
            "C-5",
            fiscal_year=2022,
            doc_year=2022,
            period_role="current",
            is_primary_source="true",
            statement="income_statement",
            metric_code="ebitda_ebe",
            amount_reported="200",
        ),
    ]
    ds = build_dataset(rows)

    # Le comparatif 2021 est utilisé comme solution de repli et reste conditionnel.
    p21 = _by_code(compute_profitability_metrics(ds, "TEST_CO", 2021))
    assert p21["ebitda_margin"].metric_value == "10"
    assert p21["ebitda_margin"].quality_status == CONDITIONAL
    assert "colonne comparative" in p21["ebitda_margin"].quality_notes

    # 2022 sélectionne la source primaire C-5 (200 / 2000 = 10 %) malgré l'ordre inverse,
    # ET signale la divergence avec le comparatif C-4 (202) -> conditional !
    p22 = _by_code(compute_profitability_metrics(ds, "TEST_CO", 2022))
    assert p22["ebitda_margin"].metric_value == "10"
    assert p22["ebitda_margin"].numerator_observation_ids == "C-5"
    assert p22["ebitda_margin"].quality_status == CONDITIONAL
    assert "Divergence inter-documents" in p22["ebitda_margin"].quality_notes


def test_blocking_anomaly_never_marked_reliable():
    rows = [
        make_obs_row(
            "B-1",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="revenue_statement",
            amount_reported="1000",
        ),
        make_obs_row(
            "B-2", fiscal_year=2024, statement="income_statement", metric_code="ebitda_ebe", amount_reported="100"
        ),
        make_obs_row(
            "B-3",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="operating_income",
            amount_reported="80",
            worst_check_status="blocking_failure",
            flagged_check_ids="IS-RAO-FY2024-D2024",
        ),
    ]
    ds = build_dataset(rows)
    prof = _by_code(compute_profitability_metrics(ds, "TEST_CO", 2024))

    assert prof["ebitda_margin"].quality_status == RELIABLE
    # operating_margin utilise B-3 touché par blocking_failure -> JAMAIS reliable !
    assert prof["operating_margin"].quality_status == CONDITIONAL
    assert prof["operating_margin"].metric_value == "8"
    assert "Anomalie bloquante Phase 2" in prof["operating_margin"].quality_notes
    assert "IS-RAO-FY2024-D2024" in prof["operating_margin"].quality_notes
