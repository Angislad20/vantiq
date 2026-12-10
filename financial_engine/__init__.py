"""VANTIQ — Phase 3.2 : Financial Analysis Engine (v3 — Methodological Corrections)."""

from __future__ import annotations

from typing import Any

from financial_engine.analysis import AnalysisFinding, EntityAnalysis, analyze_entity, build_markdown_report
from financial_engine.data_loader import FinancialDataset, Observation, SelectionResult, load_clean_dataset
from financial_engine.data_quality import (
    CONDITIONAL,
    EXCLUDED,
    RELIABLE,
    UNAVAILABLE,
    MetricRecord,
    evaluate_inputs_quality,
)

__all__ = [
    "CONDITIONAL",
    "EXCLUDED",
    "METRIC_COLUMNS",
    "RELIABLE",
    "UNAVAILABLE",
    "AnalysisFinding",
    "EntityAnalysis",
    "FinancialDataset",
    "MetricRecord",
    "Observation",
    "SelectionResult",
    "analyze_entity",
    "build_markdown_report",
    "compute_all_metrics",
    "compute_entity_metrics",
    "evaluate_inputs_quality",
    "load_clean_dataset",
    "run_pipeline",
]


def __getattr__(name: str) -> Any:
    if name in {"METRIC_COLUMNS", "compute_all_metrics", "compute_entity_metrics", "run_pipeline"}:
        from financial_engine import financial_metrics

        return getattr(financial_metrics, name)
    raise AttributeError(f"module 'financial_engine' has no attribute {name!r}")
