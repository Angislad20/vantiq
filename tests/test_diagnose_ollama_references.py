"""Offline unit tests for the isolated Ollama reference diagnostic."""

from __future__ import annotations

import json

import pytest

from financial_generation.benchmark import FIXTURE_PATH, _budget_for, build_synthetic_package
from financial_generation.context_builder import ContextBuilder
from scripts.diagnose_ollama_references import (
    DEFAULT_MODEL_ID,
    TrialDiagnostic,
    authorized_ids_by_field,
    classify_payload,
    load_target_scenarios,
    render_report,
    summarize,
    validate_loopback_base_url,
)


def _fixture_context(scenario_prefix: str = "B01"):
    scenario = next(
        item
        for item in json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))["scenarios"]
        if item["id"].startswith(f"{scenario_prefix}-")
    )
    return ContextBuilder(_budget_for(scenario)).build(
        build_synthetic_package(scenario),
        response_language=scenario["response_language"],
    ).context


def _valid_payload(context) -> dict[str, object]:
    evidence_id = context.evidence_references[0].evidence_id
    value_references = context.value_references
    value_ids = [item.value_ref for item in value_references if item.evidence_id == evidence_id]
    content = "Synthetic context evidence is available."
    if value_ids:
        content += f" [[VALUE:{value_ids[0]}]]"
    return {
        "answer": content,
        "response_language": context.response_language,
        "claims": [
            {
                "claim_id": "CLAIM-SYNTHETIC-TEST",
                "claim_type": "interpretation",
                "content": content,
                "evidence_ids": [evidence_id],
                "value_reference_ids": value_ids,
                "metric_reference_id": None,
            }
        ],
        "uncertainties": list(context.missing_information_ids),
        "contradictions": list(context.contradiction_ids),
        "limitations": [],
        "abstention_reason": "",
    }


def test_target_scenarios_are_the_requested_synthetic_cases() -> None:
    selected = load_target_scenarios()
    assert len(selected) == 13
    assert {item["id"].split("-", maxsplit=1)[0] for item in selected} == {
        "B01",
        "B07",
        "B08",
        "B09",
        "B10",
        "B11",
        "B12",
        "B13",
        "B14",
        "B18",
        "B21",
        "B23",
        "B24",
    }
    assert DEFAULT_MODEL_ID == "qwen3:4b-instruct"


def test_allow_lists_come_from_exact_financial_context_fields() -> None:
    context = _fixture_context("B01")
    allowlists = authorized_ids_by_field(context)
    assert allowlists["evidence_ids"] == context.allowed_evidence_ids
    assert allowlists["value_reference_ids"] == context.allowed_value_refs
    assert allowlists["metric_reference_id"] == frozenset(context.metric_reference_ids)
    assert allowlists["uncertainties"] == frozenset(context.missing_information_ids)
    assert allowlists["contradictions"] == frozenset(context.contradiction_ids)
    assert allowlists["limitations"] <= context.allowed_evidence_ids


def test_valid_fixture_context_ids_pass_structural_and_context_checks() -> None:
    context = _fixture_context("B01")
    result = classify_payload(context, _valid_payload(context))
    assert result.structural_valid
    assert result.context_valid
    assert result.malformed_count == 0
    assert result.unknown_count == 0
    assert result.wrong_field_count == 0
    assert result.allowed_reference_count >= 1


def test_classifies_malformed_unknown_and_wrong_namespace_ids_by_field() -> None:
    context = _fixture_context("B01")
    payload = _valid_payload(context)
    claim = payload["claims"][0]
    value_id = context.value_references[0].value_ref
    evidence_id = context.evidence_references[0].evidence_id
    claim["evidence_ids"] = [evidence_id, value_id, "malformed id", "UNKNOWN-EVIDENCE-77"]
    claim["value_reference_ids"] = ["UNKNOWN-VALUE-55"]
    claim["metric_reference_id"] = evidence_id

    result = classify_payload(context, payload)
    assert result.malformed_count == 1
    assert result.unknown_count == 2
    assert result.wrong_field_count == 2
    assert result.metric_not_authorized_count == 1
    assert result.value_missing_count == 1
    assert result.errors_by_field["evidence_ids"]["id_malformed"] == 1
    assert result.errors_by_field["evidence_ids"]["id_valid_wrong_field"] == 1
    assert result.errors_by_field["value_reference_ids"]["value_reference_missing"] == 1
    assert result.errors_by_field["metric_reference_id"]["metric_reference_not_authorized"] == 1
    assert "UNKNOWN-EVIDENCE-77" not in json.dumps(result.unknown_examples_by_field)


def test_classifies_missing_fields_wrong_types_and_structurally_invalid_claims() -> None:
    context = _fixture_context("B01")
    missing = _valid_payload(context)
    missing.pop("uncertainties")
    result_missing = classify_payload(context, missing)
    assert result_missing.required_missing_count >= 1
    assert result_missing.errors_by_field["uncertainties"]["draft_required_field_missing"] >= 1
    assert not result_missing.structural_valid

    wrong_type = _valid_payload(context)
    wrong_type["contradictions"] = "CONTR-SYNTHETIC"
    result_type = classify_payload(context, wrong_type)
    assert result_type.type_incorrect_count >= 1
    assert result_type.errors_by_field["contradictions"]["draft_field_type_invalid"] >= 1

    no_evidence = _valid_payload(context)
    no_evidence["claims"][0]["evidence_ids"] = []
    result_claim = classify_payload(context, no_evidence)
    assert result_claim.invalid_claim_count >= 1
    assert result_claim.errors_by_field["evidence_ids"]["claim_evidence_missing"] >= 1


def test_report_omits_raw_content_and_unknown_ids() -> None:
    context = _fixture_context("B01")
    payload = _valid_payload(context)
    private_content = "PRIVATE_SYNTHETIC_FINANCIAL_TEXT_987654321 FCFA"
    unknown_id = "UNKNOWN-PRIVATE-987654321"
    payload["answer"] = private_content
    payload["claims"][0]["content"] = private_content
    payload["claims"][0]["evidence_ids"].append(unknown_id)
    classification = classify_payload(context, payload)
    result = TrialDiagnostic(
        scenario_id="B01-FACT",
        answerability_status=context.answerability_status,
        status="ANALYZED",
        draft_structurally_valid=classification.structural_valid,
        context_validation_valid=classification.context_valid,
        allowed_ids_by_field={
            name: tuple(sorted(items)) for name, items in authorized_ids_by_field(context).items()
        },
        allowed_reference_count=classification.allowed_reference_count,
        malformed_id_count=classification.malformed_count,
        unknown_id_count=classification.unknown_count,
        wrong_field_count=classification.wrong_field_count,
        error_counts_by_field=classification.errors_by_field,
        authorized_examples_by_field=classification.authorized_examples_by_field,
        unknown_examples_by_field=classification.unknown_examples_by_field,
    )
    report = render_report([result], model_id=DEFAULT_MODEL_ID, preflight_status="installed")
    assert private_content not in report
    assert "987654321" not in report
    assert unknown_id not in report
    assert "UNKNOWN_ID_01" in report


def test_url_validation_rejects_non_loopback() -> None:
    assert validate_loopback_base_url("http://127.0.0.1:11434") == "http://127.0.0.1:11434"
    with pytest.raises(ValueError):
        validate_loopback_base_url("http://example.com:11434")


def test_scenario_attempt_count_includes_transport_failure_without_response() -> None:
    result = TrialDiagnostic(
        scenario_id="B01-FACT",
        answerability_status="fully_answerable",
        status="TRANSPORT_ERROR",
        error_category="transport_error",
        response_received=False,
    )
    summary = summarize([result])
    assert summary["scenarios_executed"] == 1
    assert summary["responses_received"] == 0
