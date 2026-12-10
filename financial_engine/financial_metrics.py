"""Orchestration Phase 3.2 (`financial_engine`) avec fichiers de sortie versionnés."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

import pandas as pd

from financial_engine.analysis import EntityAnalysis, analyze_entity, build_markdown_report
from financial_engine.cash_flow import compute_cash_flow_metrics
from financial_engine.data_loader import CSV_ENCODING, FinancialDataset, load_clean_dataset
from financial_engine.data_quality import CONDITIONAL, EXCLUDED, RELIABLE, UNAVAILABLE, MetricRecord
from financial_engine.growth import compute_growth_metrics
from financial_engine.liquidity import compute_liquidity_metrics
from financial_engine.profitability import compute_profitability_metrics
from financial_engine.solvency import compute_solvency_metrics

CSV_LINE_TERMINATOR = "\r\n"

METRIC_COLUMNS: tuple[str, ...] = (
    "entity_id",
    "category",
    "metric_code",
    "metric_label",
    "fiscal_year",
    "metric_value",
    "unit",
    "formula",
    "numerator_observation_ids",
    "denominator_observation_ids",
    "source_documents",
    "source_sections",
    "quality_status",
    "quality_notes",
)


def compute_entity_metrics(dataset: FinancialDataset, entity_id: str) -> list[MetricRecord]:
    """Calcule l'ensemble des familles d'indicateurs Phase 3.2 pour une entité."""
    records: list[MetricRecord] = []
    for fy in dataset.list_fiscal_years(entity_id):
        records.extend(compute_profitability_metrics(dataset, entity_id, fy))
        records.extend(compute_liquidity_metrics(dataset, entity_id, fy))
        records.extend(compute_solvency_metrics(dataset, entity_id, fy))
        records.extend(compute_cash_flow_metrics(dataset, entity_id, fy))
        records.extend(compute_growth_metrics(dataset, entity_id, fy))
    return records


def compute_all_metrics(dataset: FinancialDataset) -> list[MetricRecord]:
    """Calcule de manière déterministe les indicateurs de toutes les entités du jeu."""
    all_records: list[MetricRecord] = []
    for entity_id in dataset.list_entities():
        all_records.extend(compute_entity_metrics(dataset, entity_id))
    return all_records


def metrics_to_dataframe(records: list[MetricRecord]) -> pd.DataFrame:
    rows = [r.to_csv_row() for r in records]
    return pd.DataFrame(rows, columns=list(METRIC_COLUMNS))


def run_pipeline(
    clean_csv_path: Path | str,
    metrics_csv_path: Path | str,
    report_md_path: Path | str,
) -> tuple[list[MetricRecord], list[EntityAnalysis]]:
    """Exécute le moteur Phase 3.2 et écrit les livrables versionnés."""
    dataset = load_clean_dataset(clean_csv_path)
    records = compute_all_metrics(dataset)
    analyses = [analyze_entity(dataset, eid, records) for eid in dataset.list_entities()]

    df_out = metrics_to_dataframe(records)
    Path(metrics_csv_path).parent.mkdir(parents=True, exist_ok=True)
    Path(report_md_path).parent.mkdir(parents=True, exist_ok=True)
    df_out.to_csv(metrics_csv_path, index=False, encoding=CSV_ENCODING, lineterminator=CSV_LINE_TERMINATOR)
    Path(report_md_path).write_text(build_markdown_report(dataset, records, analyses), encoding="utf-8")
    return records, analyses


def main() -> None:
    root_default = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="VANTIQ — Financial Analysis Engine (v3.2)")
    parser.add_argument(
        "--input",
        type=Path,
        default=root_default / "data" / "processed" / "validation" / "filtisac_financial_data_clean.csv",
        help="Chemin vers filtisac_financial_data_clean.csv",
    )
    parser.add_argument(
        "--output-csv",
        type=Path,
        default=root_default / "data" / "processed" / "financial" / "financial_metrics.csv",
        help="Chemin de sortie pour financial_metrics.csv",
    )
    parser.add_argument(
        "--output-report",
        type=Path,
        default=root_default / "data" / "processed" / "financial" / "financial_analysis_report.md",
        help="Chemin de sortie pour financial_analysis_report.md",
    )
    args = parser.parse_args()

    records, _ = run_pipeline(args.input, args.output_csv, args.output_report)
    counts = Counter(r.quality_status for r in records)
    print(f"Indicateurs Phase 3.2 générés : {len(records)}")
    for st in (RELIABLE, CONDITIONAL, UNAVAILABLE, EXCLUDED):
        print(f"  {st:<14} {counts.get(st, 0)}")
    print(f"Fichiers écrits : {args.output_csv.name}, {args.output_report.name}")


if __name__ == "__main__":
    main()
