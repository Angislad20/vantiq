"""Offline tests for Phase 5.4.5's four-variant synthetic experiment."""

from __future__ import annotations

import json

from financial_generation.contracts import ProviderConfig, ProviderRequest
from financial_generation.ollama_provider import OllamaProvider, OllamaSettings
from financial_generation.prompt_manager import PromptManager
from scripts.diagnose_ollama_references import _build_scenario_context, load_target_scenarios
from scripts.experiment_reference_factorial import (
    EXPLICIT_PAYLOAD_FIELDS,
    FIXED_NUM_BATCH,
    FIXED_NUM_CTX,
    FIXED_NUM_PREDICT,
    STRICT_INSTRUCTION_EN,
    STRICT_INSTRUCTION_FR,
    VARIANTS,
    TrialResult,
    _business_codes,
    _load_checkpoint,
    _reference_codes,
    _safe_codes,
    _write_checkpoint,
    analyze_response,
    balanced_variant_order,
    build_factorial_payload,
    render_report,
)


def _request_for(scenario_prefix: str = "B01"):
    scenario = next(
        item
        for item in load_target_scenarios()
        if item["id"].startswith(f"{scenario_prefix}-")
    )
    context = _build_scenario_context(scenario).context
    prompt = PromptManager().for_context(context)
    request = ProviderRequest(
        request_id=context.request_id,
        system_instructions=prompt.system_instructions,
        context=context,
        config=ProviderConfig(
            provider_id="ollama",
            model_id="qwen3:4b-instruct",
            temperature=0.0,
            max_output_tokens=FIXED_NUM_PREDICT,
            timeout_seconds=1.0,
        ),
    )
    return scenario, context, request


def _user_json(payload: dict[str, object]) -> dict[str, object]:
    return json.loads(payload["messages"][1]["content"])


def test_factorial_variants_change_only_their_assigned_factor() -> None:
    _, context, request = _request_for()
    provider = OllamaProvider(
        OllamaSettings(
            num_ctx=FIXED_NUM_CTX,
            num_predict=FIXED_NUM_PREDICT,
            num_batch=FIXED_NUM_BATCH,
        )
    )
    payloads = {
        variant: build_factorial_payload(provider, request, variant=variant)
        for variant in VARIANTS
    }
    users = {variant: _user_json(payload) for variant, payload in payloads.items()}
    systems = {variant: payload["messages"][0]["content"] for variant, payload in payloads.items()}

    assert payloads["A"] == provider._request_payload(request)
    assert users["A"] == users["B2"]
    assert users["B1"] == users["B3"]
    assert systems["A"] == systems["B1"]
    assert systems["B2"] == systems["B3"]
    assert systems["A"] in systems["B2"]
    if context.response_language == "fr":
        assert STRICT_INSTRUCTION_FR.strip() in systems["B2"]
    else:
        assert STRICT_INSTRUCTION_EN.strip() in systems["B2"]

    for field_name in EXPLICIT_PAYLOAD_FIELDS:
        if field_name not in users["A"]:
            assert users["B1"][field_name] == []
    for payload in payloads.values():
        assert payload["model"] == "qwen3:4b-instruct"
        assert payload["options"]["temperature"] == 0.0
        assert payload["options"]["num_ctx"] == FIXED_NUM_CTX
        assert payload["options"]["num_predict"] == FIXED_NUM_PREDICT
        assert payload["options"]["num_batch"] == FIXED_NUM_BATCH


def test_all_synthetic_scenarios_fit_the_same_window_in_all_variants() -> None:
    provider = OllamaProvider(
        OllamaSettings(
            num_ctx=FIXED_NUM_CTX,
            num_predict=FIXED_NUM_PREDICT,
            num_batch=FIXED_NUM_BATCH,
        )
    )
    guard_bytes = (FIXED_NUM_CTX - FIXED_NUM_PREDICT) * 3
    assert len(load_target_scenarios()) == 13
    for scenario in load_target_scenarios():
        context = _build_scenario_context(scenario).context
        prompt = PromptManager().for_context(context)
        request = ProviderRequest(
            request_id=context.request_id,
            system_instructions=prompt.system_instructions,
            context=context,
            config=ProviderConfig(
                provider_id="ollama",
                model_id="qwen3:4b-instruct",
                temperature=0.0,
                max_output_tokens=FIXED_NUM_PREDICT,
                timeout_seconds=1.0,
            ),
        )
        for variant in VARIANTS:
            payload = build_factorial_payload(provider, request, variant=variant)
            size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode())
            assert size <= guard_bytes


def test_variant_order_is_balanced_and_each_cell_appears_once() -> None:
    orders = [
        balanced_variant_order(scenario_index, repetition)
        for repetition in (1, 2)
        for scenario_index in range(13)
    ]
    assert all(len(order) == 4 and set(order) == set(VARIANTS) for order in orders)
    first_counts = {variant: sum(order[0] == variant for order in orders) for variant in VARIANTS}
    assert set(first_counts.values()) == {6, 7}
    assert all(balanced_variant_order(index, 1) != balanced_variant_order(index, 2) for index in range(13))


def test_reference_validation_codes_are_not_misreported_as_structural_errors() -> None:
    codes = (
        "reference_id_invalid_value_reference_ids",
        "reference_id_invalid_uncertainties",
        "UNKNOWN_DRAFT_REFERENCE",
        "NO_CLAIMS",
        "draft_required_field_missing",
    )
    assert _reference_codes(codes) == (
        "UNKNOWN_DRAFT_REFERENCE",
        "reference_id_invalid_uncertainties",
        "reference_id_invalid_value_reference_ids",
    )
    assert _business_codes(codes) == ("NO_CLAIMS",)
    assert _safe_codes(codes, structural=True) == ("draft_required_field_missing",)


def test_response_reduction_and_report_never_keep_model_text_or_ids() -> None:
    scenario, context, _ = _request_for()
    private_text = "PRIVATE_SYNTHETIC_RESPONSE_908172635 FCFA"
    unknown_id = "UNKNOWN_PRIVATE_SYNTHETIC_908172635"
    model_draft = {
        "answer": private_text,
        "response_language": context.response_language,
        "claims": [
            {
                "claim_id": "CLAIM-SYNTHETIC-545",
                "claim_type": "interpretation",
                "content": private_text,
                "evidence_ids": [next(iter(context.allowed_evidence_ids))],
                "value_reference_ids": [],
                "metric_reference_id": None,
            }
        ],
        "uncertainties": [unknown_id],
        "contradictions": [],
        "limitations": [],
        "abstention_reason": "",
    }
    response = {
        "model": "qwen3:4b-instruct",
        "done": True,
        "eval_duration": 1_250_000,
        "message": {"content": json.dumps(model_draft)},
    }
    result = analyze_response(
        scenario,
        context,
        variant="A",
        repetition=1,
        http_status=200,
        body=json.dumps(response).encode(),
        wall_duration_ms=10.0,
        response_received=True,
        transport_error="",
        model_id="qwen3:4b-instruct",
    )
    assert result.unknown_by_field["uncertainties"] == 1
    assert result.generation_duration_ms == 1.25
    report = render_report([result], model_id="qwen3:4b-instruct", timeout=1.0)
    assert private_text not in report
    assert "908172635" not in report
    assert unknown_id not in report


def test_b3_focus_report_separates_reference_and_validation_reasons() -> None:
    row = TrialResult(
        scenario_id="B10-POSITIVE-XOF",
        repetition=1,
        variant="B3",
        status="ANALYZED",
        error_category="",
        http_status=200,
        response_received=True,
        wall_duration_ms=10.0,
        generation_duration_ms=5.0,
        structural_valid=True,
        allowlist_accepted=False,
        context_validation_valid=False,
        output_validation_status="invalid",
        unknown_by_field={"uncertainties": 1},
        wrong_field_by_field={},
        malformed_by_field={},
        missing_value_references=0,
        unauthorized_metric_references=0,
        required_fields_missing=0,
        field_types_incorrect=0,
        structurally_invalid_claims=0,
        reference_validation_codes=("UNKNOWN_DRAFT_REFERENCE",),
        business_validation_codes=(),
        structural_validation_codes=(),
    )
    report = render_report([row], model_id="qwen3:4b-instruct", timeout=1.0)
    assert "B10-POSITIVE-XOF" in report
    assert "`uncertainties`: 1" in report
    assert "`UNKNOWN_DRAFT_REFERENCE`" in report


def test_checkpoint_contains_only_sanitized_trial_diagnostics(tmp_path) -> None:
    private_text = "PRIVATE_MODEL_TEXT_123456789"
    result = TrialResult(
        scenario_id="B18-LOW-OCR",
        repetition=2,
        variant="B3",
        status="ANALYZED",
        error_category="",
        http_status=200,
        response_received=True,
        wall_duration_ms=10.0,
        generation_duration_ms=5.0,
        structural_valid=True,
        allowlist_accepted=False,
        context_validation_valid=False,
        output_validation_status="invalid",
        unknown_by_field={"uncertainties": 1},
        wrong_field_by_field={},
        malformed_by_field={},
        missing_value_references=0,
        unauthorized_metric_references=0,
        required_fields_missing=0,
        field_types_incorrect=0,
        structurally_invalid_claims=0,
        reference_validation_codes=("UNKNOWN_DRAFT_REFERENCE",),
        business_validation_codes=("NO_CLAIMS",),
        structural_validation_codes=(),
    )
    checkpoint = tmp_path / "checkpoint.json"
    meta = {"schema_version": 1, "model_id": "qwen3:4b-instruct"}
    _write_checkpoint(checkpoint, meta, [result])
    content = checkpoint.read_text(encoding="utf-8")
    assert private_text not in content
    assert "123456789" not in content
    assert _load_checkpoint(checkpoint, meta) == [result]

