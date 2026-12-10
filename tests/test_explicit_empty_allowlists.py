"""Offline tests for the isolated Phase 5.4.4 A/B experiment."""

from __future__ import annotations

import json

from financial_generation.contracts import ProviderConfig, ProviderRequest
from financial_generation.ollama_provider import OllamaProvider, OllamaSettings
from financial_generation.prompt_manager import PromptManager
from scripts.diagnose_ollama_references import load_target_scenarios
from scripts.experiment_explicit_empty_allowlists import (
    ALLOWLIST_PAYLOAD_FIELDS,
    EXPLICIT_ALLOWLISTS_INSTRUCTION_EN,
    EXPLICIT_ALLOWLISTS_INSTRUCTION_FR,
    VariantResult,
    _analyze_response,
    render_report,
    serialize_variant_payload,
    summarize_variant,
)


def _synthetic_request(scenario_prefix: str = "B01"):
    from scripts.diagnose_ollama_references import _build_scenario_context

    scenario = next(
        item
        for item in load_target_scenarios()
        if item["id"].startswith(f"{scenario_prefix}-")
    )
    context = _build_scenario_context(scenario).context
    prompt = PromptManager().for_context(context)
    return scenario, context, ProviderRequest(
        request_id=context.request_id,
        system_instructions=prompt.system_instructions,
        context=context,
        config=ProviderConfig(
            provider_id="ollama",
            model_id="qwen3:4b-instruct",
            temperature=0.0,
            max_output_tokens=256,
            timeout_seconds=1.0,
        ),
    )


def _user_payload(payload: dict[str, object]) -> dict[str, object]:
    messages = payload["messages"]
    assert isinstance(messages, list)
    return json.loads(messages[1]["content"])


def test_variant_a_is_current_and_variant_b_only_adds_empty_allowlists_and_rule() -> None:
    scenario, context, request = _synthetic_request()
    provider = OllamaProvider()

    current = serialize_variant_payload(provider, request, variant="A")
    experimental = serialize_variant_payload(provider, request, variant="B")
    current_user = _user_payload(current)
    experimental_user = _user_payload(experimental)

    assert current == provider._request_payload(request)
    for field_name in ALLOWLIST_PAYLOAD_FIELDS:
        if field_name in current_user:
            assert experimental_user[field_name] == current_user[field_name]
        else:
            assert experimental_user[field_name] == []
    assert set(experimental_user) - set(current_user) <= set(ALLOWLIST_PAYLOAD_FIELDS)
    assert experimental["model"] == current["model"] == "qwen3:4b-instruct"
    assert experimental["format"] == current["format"]
    assert experimental["options"] == current["options"]
    assert scenario["id"].startswith("B01-")
    assert context.original_question == current_user["question"] == experimental_user["question"]

    current_messages = current["messages"]
    experimental_messages = experimental["messages"]
    assert current_messages[0]["content"] in experimental_messages[0]["content"]
    assert EXPLICIT_ALLOWLISTS_INSTRUCTION_FR.strip() in experimental_messages[0]["content"]


def test_experimental_prompt_uses_english_rule_for_english_response() -> None:
    _, context, request = _synthetic_request("B08")
    assert context.response_language == "en"
    payload = serialize_variant_payload(OllamaProvider(), request, variant="B")
    messages = payload["messages"]
    assert EXPLICIT_ALLOWLISTS_INSTRUCTION_EN.strip() in messages[0]["content"]


def test_all_thirteen_contexts_fit_shared_experiment_window_for_both_variants() -> None:
    provider = OllamaProvider(OllamaSettings(num_ctx=3072, num_predict=256))
    for scenario in load_target_scenarios():
        from scripts.diagnose_ollama_references import _build_scenario_context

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
                max_output_tokens=256,
                timeout_seconds=1.0,
            ),
        )
        for variant in ("A", "B"):
            payload = serialize_variant_payload(provider, request, variant=variant)
            body_size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode())
            max_input_bytes = (provider.settings.num_ctx - provider.settings.num_predict) * 3
            assert body_size <= max_input_bytes


def test_invalid_variant_is_rejected() -> None:
    _, _, request = _synthetic_request()
    try:
        serialize_variant_payload(OllamaProvider(), request, variant="C")
    except ValueError as exc:
        assert str(exc) == "variant must be A or B"
    else:
        raise AssertionError("unknown variant should be rejected")


def test_response_analysis_and_report_keep_only_aggregate_diagnostics() -> None:
    scenario, context, _ = _synthetic_request()
    private_synthetic_text = "PRIVATE_SYNTHETIC_OUTPUT_987654321 FCFA"
    synthetic_output = {
        "answer": private_synthetic_text,
        "response_language": context.response_language,
        "claims": [
            {
                "claim_id": "CLAIM-TEST-544",
                "claim_type": "interpretation",
                "content": private_synthetic_text,
                "evidence_ids": [next(iter(context.allowed_evidence_ids))],
                "value_reference_ids": [],
                "metric_reference_id": None,
            }
        ],
        "uncertainties": ["UNKNOWN-SYNTHETIC-544"],
        "contradictions": [],
        "limitations": [],
        "abstention_reason": "",
    }
    envelope = {
        "model": "qwen3:4b-instruct",
        "done": True,
        "total_duration": 1_000_000,
        "eval_duration": 500_000,
        "message": {"content": json.dumps(synthetic_output)},
    }
    result = _analyze_response(
        scenario,
        context,
        variant="A",
        repetition=1,
        http_status=200,
        body=json.dumps(envelope).encode(),
        duration_ms=2.5,
        response_received=True,
        transport_error="",
        model_id="qwen3:4b-instruct",
    )
    assert result.response_received
    assert result.structural_valid
    assert result.unknown_by_field["uncertainties"] == 1
    assert result.ollama_total_duration_ms == 1.0
    assert result.ollama_generation_duration_ms == 0.5

    report = render_report([result], model_id="qwen3:4b-instruct", repetitions=1)
    assert private_synthetic_text not in report
    assert "987654321" not in report
    assert "UNKNOWN-SYNTHETIC-544" not in report
    assert "IDs inconnus" in report


def test_summary_does_not_treat_missing_or_zero_latency_as_successful_sample() -> None:
    rows = [
        VariantResult(
            scenario_id="B01-FACT",
            repetition=1,
            variant="A",
            status="ANALYZED",
            error_category="",
            http_status=200,
            response_received=True,
            duration_ms=0.0,
            ollama_total_duration_ms=0.0,
            ollama_generation_duration_ms=0.0,
            structural_valid=True,
            allowlist_valid=True,
            context_validation_valid=True,
            unknown_by_field={},
            wrong_field_by_field={},
            malformed_by_field={},
            value_reference_missing=0,
            metric_reference_not_authorized=0,
            required_field_missing=0,
            field_type_incorrect=0,
            structurally_invalid_claims=0,
        ),
        VariantResult(
            scenario_id="B07-FRENCH",
            repetition=1,
            variant="A",
            status="ERROR",
            error_category="transport_error",
            http_status=None,
            response_received=False,
            duration_ms=10.0,
            ollama_total_duration_ms=None,
            ollama_generation_duration_ms=None,
            structural_valid=False,
            allowlist_valid=False,
            context_validation_valid=False,
            unknown_by_field={},
            wrong_field_by_field={},
            malformed_by_field={},
            value_reference_missing=0,
            metric_reference_not_authorized=0,
            required_field_missing=0,
            field_type_incorrect=0,
            structurally_invalid_claims=0,
        ),
    ]
    summary = summarize_variant(rows, "A")
    assert summary["attempted_scenarios"] == 2
    assert summary["responses_received"] == 1
    assert summary["successful_http_latency_samples"] == 0
    assert summary["mean_http_wall_ms"] is None
    assert summary["ollama_total_duration_samples"] == 0
    assert summary["ollama_generation_duration_samples"] == 0
    assert summary["error_categories"] == {"transport_error": 1}

