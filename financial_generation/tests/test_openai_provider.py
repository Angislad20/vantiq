"""Tests du provider OpenAI avec transport simulé, sans appel réseau."""

from __future__ import annotations

import json
from typing import Any

import pytest

from financial_generation.configuration import configure_provider_registry_from_env
from financial_generation.contracts import (
    DocumentLanguage,
    EvidenceLanguage,
    EvidenceReference,
    FinancialContext,
    ProviderConfig,
    ProviderRequest,
)
from financial_generation.openai_provider import OpenAIProvider, OpenAISettings
from financial_generation.provider import ProviderCallError
from financial_generation.provider_payload import GENERATION_DRAFT_SCHEMA
from financial_generation.registry import ProviderRegistry
from financial_qa.evidence_models import QTYPE_FINANCIAL_METRIC


def _request() -> ProviderRequest:
    evidence = EvidenceReference(
        evidence_id="EV-1",
        evidence_kind="published_fact",
        source_text="FILTISAC: chiffre source et [[VALUE:VALUE-1]]",
        language="fr",
        epistemic_status="confirmed",
        document_id="DOC-1",
        document_name="public-report.pdf",
        page_number=4,
    )
    from financial_generation.contracts import FinancialValueReference

    value = FinancialValueReference(
        value_ref="VALUE-1",
        evidence_id="EV-1",
        exact_value="1000",
        value_kind="amount",
        currency="XOF",
        unit="XOF",
        fiscal_year=2024,
        epistemic_status="confirmed",
        value_origin="published_observation",
    )
    context = FinancialContext(
        request_id="REQ-1",
        original_question="Quel chiffre est publié ?",
        question_language="fr",
        document_languages=(DocumentLanguage("DOC-1", "fr"),),
        evidence_languages=(EvidenceLanguage("EV-1", "fr"),),
        response_language="fr",
        question_category=QTYPE_FINANCIAL_METRIC,
        answerability_status="fully_answerable",
        evidence_references=(evidence,),
        value_references=(value,),
    )
    return ProviderRequest(
        request_id=context.request_id,
        system_instructions="Produire un brouillon JSON selon le contrat VANTIQ.",
        context=context,
        config=ProviderConfig(
            provider_id="openai",
            model_id="gpt-5.4-mini",
            max_output_tokens=256,
            timeout_seconds=3,
        ),
    )


def _draft_json(*, evidence_id: str = "EV-1", value_ref: str = "VALUE-1") -> str:
    return json.dumps(
        {
            "answer": "Le document publie une valeur.",
            "response_language": "fr",
            "claims": [
                {
                    "claim_id": "CLAIM-1",
                    "claim_type": "published_fact",
                    "content": "La valeur publiée est [[VALUE:VALUE-1]].",
                    "evidence_ids": [evidence_id],
                    "value_reference_ids": [value_ref],
                    "metric_reference_id": None,
                }
            ],
            "uncertainties": [],
            "contradictions": [],
            "limitations": [],
            "abstention_reason": "",
        }
    )


def _api_response(content: str, *, status: str = "completed") -> bytes:
    return json.dumps(
        {
            "id": "resp-synthetic",
            "status": status,
            "usage": {"input_tokens": 321, "output_tokens": 73},
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": content}],
                }
            ],
        }
    ).encode()


def test_openai_provider_sends_authorized_context_and_parses_structured_draft() -> None:
    request = _request()
    captured: dict[str, Any] = {}

    def transport(url: str, body: bytes, api_key: str, timeout: float) -> bytes:
        captured.update(url=url, body=json.loads(body), api_key=api_key, timeout=timeout)
        return _api_response(_draft_json())

    settings = OpenAISettings(api_key="sk-test-never-log", timeout_seconds=5)
    provider = OpenAIProvider(settings, transport=transport)
    response = provider.generate(request)

    assert response.provider_id == "openai"
    assert response.model_id == request.config.model_id
    assert response.draft.claims[0].evidence_ids == ("EV-1",)
    assert response.input_tokens == 321
    assert response.output_tokens == 73
    assert captured["url"] == "https://api.openai.com/v1/responses"
    assert captured["api_key"] == "sk-test-never-log"
    assert captured["body"]["store"] is False
    assert "tools" not in captured["body"]
    assert captured["body"]["text"]["format"]["schema"] == GENERATION_DRAFT_SCHEMA
    assert captured["body"]["instructions"] == request.system_instructions
    input_context = json.loads(captured["body"]["input"])
    assert input_context["authorized_evidence"][0]["evidence_id"] == "EV-1"
    assert input_context["authorized_values"][0]["value_ref"] == "VALUE-1"
    assert captured["api_key"] not in json.dumps(captured["body"])
    assert "pdf-bytes" not in captured["body"]["input"]
    assert "sk-test-never-log" not in repr(settings)


@pytest.mark.parametrize(
    ("response_bytes", "expected_code"),
    [
        (b"not json", "response_json_invalid"),
        (_api_response("not json"), "draft_json_invalid"),
        (_api_response(_draft_json(evidence_id="bad id")), "reference_id_invalid"),
        (_api_response("", status="incomplete"), "generation_incomplete"),
    ],
)
def test_openai_provider_rejects_malformed_or_incomplete_responses(
    response_bytes: bytes,
    expected_code: str,
) -> None:
    provider = OpenAIProvider(OpenAISettings(api_key="sk-test"), transport=lambda *_args: response_bytes)
    request = _request()
    with pytest.raises(ProviderCallError) as exc_info:
        provider.generate(request)
    assert exc_info.value.error_code == expected_code


def test_openai_provider_never_exposes_transport_details_or_key_in_errors() -> None:
    def broken_transport(*_args) -> bytes:
        raise ConnectionError("sk-super-secret and customer source data")

    provider = OpenAIProvider(OpenAISettings(api_key="sk-super-secret"), transport=broken_transport)
    with pytest.raises(ProviderCallError) as exc_info:
        provider.generate(_request())
    assert exc_info.value.error_code == "service_unavailable"
    assert "sk-super-secret" not in str(exc_info.value)
    assert "customer source data" not in str(exc_info.value)


def test_openai_configuration_is_explicit_and_fake_remains_default() -> None:
    registry = ProviderRegistry()
    default_config = configure_provider_registry_from_env(registry, environ={})
    assert default_config.provider_id == "fake"

    openai_registry = ProviderRegistry()
    config = configure_provider_registry_from_env(
        openai_registry,
        environ={"VANTIQ_LLM_PROVIDER": "openai", "OPENAI_API_KEY": "sk-test"},
    )
    assert config.provider_id == "openai"
    assert config.model_id == "gpt-5.4-mini"
    assert isinstance(openai_registry.get("openai"), OpenAIProvider)


def test_openai_provider_requires_key_only_when_explicitly_selected() -> None:
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        configure_provider_registry_from_env(ProviderRegistry(), environ={"VANTIQ_LLM_PROVIDER": "openai"})
