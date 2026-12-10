"""Fabrique déterministe d'observations synthétiques pour les tests Phase 3.2."""

from __future__ import annotations

import pandas as pd

from financial_engine.data_loader import REQUIRED_CLEAN_COLUMNS, FinancialDataset, dataframe_to_dataset


def make_obs_row(
    obs_id: str,
    *,
    entity_id: str = "TEST_CO",
    entity_name: str = "Test Corp S.A.",
    fiscal_year: int = 2024,
    doc_year: int | None = None,
    statement: str = "income_statement",
    metric_code: str = "revenue_statement",
    amount_reported: str = "100000",
    scale_to_xof: str = "1000",
    unit_label: str = "kFCFA",
    period_role: str = "current",
    is_primary_source: str = "true",
    value_nature: str = "monetary_amount",
    unit_confirmed: str = "true",
    normalization_status: str = "normalized_xof",
    amount_xof: str | None = None,
    percentage_value: str = "",
    per_share_xof: str = "",
    rounding_precision_xof: str = "1000",
    is_isolated: str = "false",
    isolation_reason: str = "",
    missing_status: str = "reported",
    verification_status: str = "reviewed",
    worst_check_status: str = "pass",
    flagged_check_ids: str = "",
    section: str = "3- COMPTE DE RESULTAT",
) -> dict[str, str]:
    d_yr = doc_year if doc_year is not None else fiscal_year
    if amount_xof is None:
        if (
            missing_status == "reported"
            and value_nature == "monetary_amount"
            and unit_confirmed == "true"
            and is_isolated == "false"
            and amount_reported != ""
            and scale_to_xof != ""
        ):
            amount_xof = str(int(amount_reported) * int(scale_to_xof))
        else:
            amount_xof = ""
    return {
        "observation_id": obs_id,
        "entity_id": entity_id,
        "entity_name": entity_name,
        "fiscal_year": str(fiscal_year),
        "period_end": f"{fiscal_year}-12-31",
        "statement": statement,
        "metric_code": metric_code,
        "reported_label": metric_code,
        "amount_reported": amount_reported if missing_status == "reported" else "",
        "currency_code": "XOF" if value_nature != "percentage" else "",
        "scale_to_xof": scale_to_xof if value_nature != "percentage" else "",
        "unit_label": unit_label,
        "period_role": period_role,
        "source_document_id": f"doc_{d_yr}.pdf",
        "page_number": "1",
        "section": section,
        "raw_value": amount_reported if missing_status == "reported" else ("-" if missing_status == "dash" else ""),
        "extraction_method": "pdf_text+manual_visual",
        "verification_status": verification_status,
        "missing_status": missing_status,
        "quality_note": "",
        "document_fiscal_year": str(d_yr),
        "is_primary_source": is_primary_source,
        "value_nature": value_nature,
        "unit_confirmed": unit_confirmed,
        "normalization_status": normalization_status,
        "amount_xof": amount_xof,
        "percentage_value": percentage_value,
        "per_share_xof": per_share_xof,
        "rounding_precision_xof": rounding_precision_xof,
        "is_isolated": is_isolated,
        "isolation_reason": isolation_reason,
        "n_checks": "1",
        "worst_check_status": worst_check_status,
        "flagged_check_ids": flagged_check_ids,
    }


def build_dataset(rows: list[dict[str, str]]) -> FinancialDataset:
    df = pd.DataFrame(rows, columns=list(REQUIRED_CLEAN_COLUMNS))
    return dataframe_to_dataset(df)
