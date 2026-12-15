"""Tests d'intégration de bout en bout VANTIQ (moteur financier + ingestion documentaire)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pandas as pd

from financial_engine import (
    CONDITIONAL,
    EXCLUDED,
    RELIABLE,
    UNAVAILABLE,
    analyze_entity,
    compute_all_metrics,
    load_clean_dataset,
    run_pipeline,
)
from financial_engine.data_loader import dataframe_to_dataset
from financial_engine.tests.helpers import make_obs_row

ROOT = Path(__file__).resolve().parents[1]
CLEAN_CSV = ROOT / "data" / "processed" / "validation" / "filtisac_financial_data_clean.csv"
PUBLISHED_METRICS_CSV = ROOT / "data" / "processed" / "financial" / "financial_metrics.csv"
DOC_INVENTORY_CSV = ROOT / "data" / "processed" / "document_intelligence" / "DOCUMENT_INVENTORY.csv"
DOC_CHUNKS_JSONL = ROOT / "data" / "processed" / "document_intelligence" / "document_chunks.jsonl"
CHUNK_QUALITY_CSV = ROOT / "data" / "processed" / "document_intelligence" / "CHUNK_QUALITY_REPORT.csv"
RETRIEVAL_BENCHMARK_JSON = ROOT / "data" / "reference" / "retrieval" / "filtisac_retrieval_benchmark.json"
RETRIEVAL_RESULTS_CSV = ROOT / "data" / "processed" / "document_intelligence" / "retrieval_evaluation_results.csv"
QA_EVAL_CSV = ROOT / "data" / "processed" / "financial_qa" / "evidence_qa_evaluation.csv"
RAW_PDF_DIR = ROOT / "data" / "raw" / "filtisac"

REQUIRED_METRIC_COLUMNS = {
    "metric_code",
    "fiscal_year",
    "metric_value",
    "unit",
    "numerator_observation_ids",
    "denominator_observation_ids",
    "source_documents",
    "quality_status",
    "quality_notes",
    "formula",
}


def test_filtisac_known_values_and_quality_guards():
    ds = load_clean_dataset(CLEAN_CSV)
    assert ds.list_entities() == ["FILTISAC_CI"]
    assert ds.list_fiscal_years("FILTISAC_CI") == [2021, 2022, 2023, 2024]

    records = compute_all_metrics(ds)
    assert len(records) == 192
    idx = {(r.metric_code, r.fiscal_year): r for r in records}

    # 1. Rentabilité — valeurs exactes et règle HAO
    assert idx[("ebitda_margin", 2022)].metric_value == "2.546"
    assert idx[("ebitda_margin", 2022)].quality_status == RELIABLE
    assert idx[("ebitda_margin", 2024)].metric_value == "1.542"
    assert idx[("ebitda_margin", 2024)].quality_status == RELIABLE

    # Marge opérationnelle 2022 affectée par A003 (IS-RAO-FY2022-D2022 blocking_failure) -> conditional
    assert idx[("operating_margin", 2022)].metric_value == "-0.4466"
    assert idx[("operating_margin", 2022)].quality_status == CONDITIONAL
    assert "IS-RAO-FY2022-D2022" in idx[("operating_margin", 2022)].quality_notes

    # Marge nette & ROA 2024 : valeurs inchangées, mais conditional sous signal de prudence HAO
    assert idx[("net_margin", 2024)].metric_value == "60.5817"
    assert idx[("net_margin", 2024)].quality_status == CONDITIONAL
    assert idx[("roa", 2024)].metric_value == "33.2763"
    assert idx[("roa", 2024)].quality_status == CONDITIONAL
    assert idx[("operating_roa", 2024)].metric_value == "-1.5787"
    assert idx[("ordinary_roa", 2024)].metric_value == "7.7673"
    assert idx[("roa", 2021)].quality_status == UNAVAILABLE

    # 2. Exclusions d'unités non confirmées (affectations 2022 et 2023) & exact FCFA 2024
    assert idx[("dividend_payout_ratio", 2022)].quality_status == EXCLUDED
    assert idx[("dividend_payout_ratio", 2023)].quality_status == EXCLUDED
    assert idx[("dividend_payout_ratio", 2024)].metric_value == "100.1165"
    assert idx[("dividend_payout_ratio", 2024)].denominator_observation_ids == "OBS-0349"
    assert idx[("dividend_payout_ratio", 2024)].quality_status == CONDITIONAL
    assert idx[("total_distribution_ratio", 2024)].metric_value == "151.7425"

    # 3. Trésorerie nette 2023 affectée par A006 (CASH-BS-CF-FY2023-D2023 blocking_failure) -> conditional
    nc23 = idx[("net_cash", 2023)]
    assert nc23.numeric_value == Decimal("-10527542000")
    assert nc23.quality_status == CONDITIONAL
    assert "CASH-BS-CF-FY2023-D2023" in nc23.quality_notes

    # 4. Solvabilité — absence de double comptage de cash_liabilities
    assert idx[("net_financial_debt", 2024)].numeric_value == Decimal("-15299946000")
    assert idx[("shareholders_equity", 2024)].numeric_value == Decimal("43454156000")
    assert idx[("gearing", 2024)].metric_value == "-0.3521"
    assert idx[("financial_autonomy", 2024)].metric_value == "71.1643"

    # 5. Flux de trésorerie & conversion
    assert idx[("cash_conversion_ratio", 2021)].quality_status == EXCLUDED
    assert idx[("cash_conversion_ratio", 2022)].metric_value == "-5.2824"
    assert idx[("cash_conversion_ratio", 2024)].metric_value == "0.2347"
    assert idx[("cash_conversion_ratio", 2024)].quality_status == CONDITIONAL
    assert idx[("cash_flow_before_financing", 2024)].numeric_value == Decimal("32065820000")
    assert idx[("ebitda_cash_conversion", 2024)].metric_value == "9.222"

    # 6. Croissance — exclusions base négative vs variations XOF disponibles
    assert idx[("operating_income_growth", 2022)].quality_status == EXCLUDED
    assert idx[("operating_income_growth", 2023)].quality_status == EXCLUDED
    assert idx[("operating_income_growth", 2024)].metric_value == "-155.0881"
    assert idx[("operating_income_change_xof", 2024)].numeric_value == Decimal("-2483581000")
    assert idx[("net_income_growth", 2022)].quality_status == EXCLUDED
    assert idx[("net_income_growth", 2024)].metric_value == "504.5335"


def test_analysis_layer_covers_all_six_categories():
    ds = load_clean_dataset(CLEAN_CSV)
    records = compute_all_metrics(ds)
    analysis = analyze_entity(ds, "FILTISAC_CI", records)

    assert len(analysis.improvements) > 0
    assert len(analysis.deteriorations) > 0
    assert len(analysis.trend_breaks) > 0
    assert len(analysis.accounting_cash_divergences) > 0
    assert len(analysis.unusual_movements) > 0
    assert len(analysis.further_investigations) > 0

    imp_2024_titles = [f.title for f in analysis.improvements if f.fiscal_years == (2023, 2024)]
    assert any("sans amélioration opérationnelle" in t for t in imp_2024_titles)
    assert not any("Redressement des marges opérationnelles en 2024" in t for t in imp_2024_titles)


def test_pipeline_determinism_and_multi_entity_extensibility(tmp_path: Path):
    csv1 = tmp_path / "m1.csv"
    rep1 = tmp_path / "r1.md"
    csv2 = tmp_path / "m2.csv"
    rep2 = tmp_path / "r2.md"

    run_pipeline(CLEAN_CSV, csv1, rep1)
    run_pipeline(CLEAN_CSV, csv2, rep2)

    assert csv1.read_bytes() == csv2.read_bytes()
    assert rep1.read_bytes() == rep2.read_bytes()
    out_df = pd.read_csv(csv1, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    published_df = pd.read_csv(PUBLISHED_METRICS_CSV, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    # Les notes sont éditorialisées ; les colonnes structurées restent comparées strictement.
    assert out_df.drop(columns=["quality_notes"]).equals(published_df.drop(columns=["quality_notes"]))
    assert REQUIRED_METRIC_COLUMNS <= set(out_df.columns)

    # Vérifier l'extension à plusieurs entreprises.
    base_df = pd.read_csv(CLEAN_CSV, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    extra_rows = [
        make_obs_row(
            "EXT-1",
            entity_id="SONATEL_SN",
            entity_name="Sonatel S.A.",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="revenue_statement",
            amount_reported="5000",
        ),
        make_obs_row(
            "EXT-2",
            entity_id="SONATEL_SN",
            entity_name="Sonatel S.A.",
            fiscal_year=2024,
            statement="income_statement",
            metric_code="ebitda_ebe",
            amount_reported="2000",
        ),
    ]
    combined_df = pd.concat([base_df, pd.DataFrame(extra_rows)], ignore_index=True)
    multi_ds = dataframe_to_dataset(combined_df)
    assert multi_ds.list_entities() == ["FILTISAC_CI", "SONATEL_SN"]

    all_recs = compute_all_metrics(multi_ds)
    sonatel_ebe = next(r for r in all_recs if r.entity_id == "SONATEL_SN" and r.metric_code == "ebitda_margin")
    assert sonatel_ebe.metric_value == "40"
    assert sonatel_ebe.quality_status == RELIABLE


def test_no_double_counting_and_full_provenance_on_all_computed_metrics():
    ds = load_clean_dataset(CLEAN_CSV)
    records = compute_all_metrics(ds)
    idx = {(r.metric_code, r.fiscal_year): r for r in records}

    for fy in (2021, 2022, 2023, 2024):
        fd = idx[("financial_debt", fy)].numeric_value
        nc = idx[("net_cash", fy)].numeric_value
        nfd = idx[("net_financial_debt", fy)].numeric_value
        assert fd is not None and nc is not None and nfd is not None
        assert nfd == fd - nc

    for r in records:
        assert r.formula != ""
        if r.quality_status in (RELIABLE, CONDITIONAL):
            assert r.metric_value != ""
            assert r.numerator_observation_ids != ""
            assert r.source_documents != ""
            assert r.source_sections != ""
        else:
            assert r.metric_value == ""
            assert r.quality_notes != ""


def test_repository_canonical_paths_exist():
    assert RAW_PDF_DIR.is_dir()
    assert len(list(RAW_PDF_DIR.glob("*.pdf"))) == 3
    assert CLEAN_CSV.is_file()
    assert PUBLISHED_METRICS_CSV.is_file()
    assert DOC_INVENTORY_CSV.is_file()
    assert DOC_CHUNKS_JSONL.is_file()
    assert CHUNK_QUALITY_CSV.is_file()
    assert RETRIEVAL_BENCHMARK_JSON.is_file()
    assert RETRIEVAL_RESULTS_CSV.is_file()
    assert QA_EVAL_CSV.is_file()
