"""Local-only Ollama implementation of the financial generation provider."""

from __future__ import annotations

import json
import math
import re
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass
from ipaddress import ip_address
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from financial_generation.contracts import (
    GeneratedClaim,
    GenerationDraft,
    ProviderRequest,
    ProviderResponse,
)
from financial_generation.provider import ProviderCallError

_MAX_RESPONSE_BYTES = 2_000_000
_PROVIDER_ID = "ollama"
_REFERENCE_ID_PATTERN = r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$"
_REFERENCE_ID_SCHEMA: dict[str, object] = {
    "type": "string",
    "minLength": 1,
    "maxLength": 128,
    "pattern": _REFERENCE_ID_PATTERN,
}
_GENERATION_DRAFT_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "answer": {"type": "string", "minLength": 1},
        "response_language": {"type": "string", "enum": ["fr", "en"]},
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim_id": dict(_REFERENCE_ID_SCHEMA),
                    "claim_type": {
                        "type": "string",
                        "enum": [
                            "published_fact",
                            "calculated_metric",
                            "analytical_finding",
                            "interpretation",
                            "hypothesis",
                            "limitation",
                        ],
                    },
                    "content": {"type": "string", "minLength": 1},
                    "evidence_ids": {
                        "type": "array",
                        "minItems": 1,
                        "items": dict(_REFERENCE_ID_SCHEMA),
                    },
                    "value_reference_ids": {
                        "type": "array",
                        "items": dict(_REFERENCE_ID_SCHEMA),
                    },
                    "metric_reference_id": {
                        "anyOf": [dict(_REFERENCE_ID_SCHEMA), {"type": "null"}]
                    },
                },
                "required": [
                    "claim_id",
                    "claim_type",
                    "content",
                    "evidence_ids",
                    "value_reference_ids",
                    "metric_reference_id",
                ],
                "additionalProperties": False,
            },
        },
        "uncertainties": {"type": "array", "items": dict(_REFERENCE_ID_SCHEMA)},
        "contradictions": {"type": "array", "items": dict(_REFERENCE_ID_SCHEMA)},
        "limitations": {"type": "array", "items": dict(_REFERENCE_ID_SCHEMA)},
        "abstention_reason": {"type": "string"},
    },
    "required": [
        "answer",
        "response_language",
        "claims",
        "uncertainties",
        "contradictions",
        "limitations",
        "abstention_reason",
    ],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class OllamaSettings:
    """Transport and context limits for a local Ollama server."""

    base_url: str = "http://127.0.0.1:11434"
    num_ctx: int = 2560
    num_predict: int = 256
    num_batch: int = 128

    def __post_init__(self) -> None:
        parsed = urlparse(self.base_url)
        if parsed.scheme != "http" or not parsed.hostname or parsed.port is None:
            raise ValueError("Ollama doit utiliser une URL HTTP locale avec port explicite.")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("L'URL Ollama ne peut contenir ni identifiants ni paramètres.")
        try:
            is_loopback = ip_address(parsed.hostname).is_loopback
        except ValueError:
            is_loopback = parsed.hostname.lower() == "localhost"
        if not is_loopback:
            raise ValueError("OllamaProvider n'autorise que localhost ou une adresse loopback.")
        if parsed.path not in ("", "/"):
            raise ValueError("base_url ne doit pas inclure de chemin d'API.")
        if not isinstance(self.num_ctx, int) or not 256 <= self.num_ctx <= 131072:
            raise ValueError("num_ctx doit être un entier entre 256 et 131072.")
        if not isinstance(self.num_predict, int) or not 1 <= self.num_predict <= 8192:
            raise ValueError("num_predict doit être un entier entre 1 et 8192.")
        if not isinstance(self.num_batch, int) or not 1 <= self.num_batch <= 2048:
            raise ValueError("num_batch doit être un entier entre 1 et 2048.")

    @property
    def chat_url(self) -> str:
        return f"{self.base_url.rstrip('/')}/api/chat"


Transport = Callable[[str, bytes, float], bytes]
ModelChecker = Callable[[str, str, float], bool]


class OllamaProvider:
    """Call only the Ollama loopback chat endpoint and return a typed draft.

    The transport is injectable for unit tests. Production calls use Python's
    standard library; neither prompts nor raw model output are logged.
    """

    def __init__(
        self,
        settings: OllamaSettings | None = None,
        *,
        transport: Transport | None = None,
        model_checker: ModelChecker | None = None,
    ) -> None:
        self.settings = settings or OllamaSettings()
        self._transport = transport or _post_json
        self._model_checker = model_checker or _model_installed

    @property
    def provider_id(self) -> str:
        return _PROVIDER_ID

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        started = time.perf_counter()
        attempts = 0
        responses = 0
        rejected = 0

        def fail(
            code: str,
            *,
            retryable: bool = False,
            field_name: str = "",
        ) -> ProviderCallError:
            return ProviderCallError(
                self.provider_id,
                code,
                retryable=retryable,
                field_name=field_name,
                duration_ms=(time.perf_counter() - started) * 1000,
                attempt_count=attempts,
                response_count=responses,
                rejected_response_count=rejected,
            )

        payload = self._request_payload(request)
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        max_output_tokens = min(request.config.max_output_tokens, self.settings.num_predict)
        if max_output_tokens >= self.settings.num_ctx:
            raise fail("invalid_context_limits")
        estimated_input_limit_bytes = (self.settings.num_ctx - max_output_tokens) * 3
        if len(body) > estimated_input_limit_bytes:
            raise fail("context_exceeds_configured_window")
        try:
            installed = self._model_checker(
                self.settings.base_url,
                request.config.model_id,
                request.config.timeout_seconds,
            )
        except ProviderCallError as exc:
            raise fail(exc.error_code, retryable=exc.retryable, field_name=exc.field_name) from None
        except TimeoutError:
            raise fail("timeout", retryable=True) from None
        except (URLError, ConnectionError, OSError):
            raise fail("service_unavailable", retryable=True) from None
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            raise fail("model_inventory_invalid") from None
        if not installed:
            raise fail("model_not_installed")

        attempt = 0
        while True:
            attempts += 1
            try:
                raw_response = self._transport(self.settings.chat_url, body, request.config.timeout_seconds)
                responses += 1
                break
            except _TransportFailure as exc:
                if exc.response_received:
                    responses += 1
                    rejected += 1
                if exc.retryable and attempt < request.config.max_retries:
                    attempt += 1
                    continue
                raise fail(exc.error_code, retryable=exc.retryable) from None
            except TimeoutError:
                if attempt < request.config.max_retries:
                    attempt += 1
                    continue
                raise fail("timeout", retryable=True) from None
            except (URLError, ConnectionError, OSError):
                if attempt < request.config.max_retries:
                    attempt += 1
                    continue
                raise fail("service_unavailable", retryable=True) from None

        try:
            response_data = json.loads(raw_response.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            rejected += 1
            raise fail("response_json_invalid") from None
        if not isinstance(response_data, dict):
            rejected += 1
            raise fail("response_shape_invalid")
        if response_data.get("done") is not True:
            rejected += 1
            raise fail("generation_incomplete", retryable=True)
        if response_data.get("model") != request.config.model_id:
            rejected += 1
            raise fail("model_identity_mismatch")

        message = response_data.get("message")
        if not isinstance(message, dict) or message.get("role") != "assistant":
            rejected += 1
            raise fail("assistant_message_missing")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            rejected += 1
            raise fail("empty_response")
        try:
            draft = _parse_draft(content)
        except _DraftParseError as exc:
            rejected += 1
            raise fail(exc.code, field_name=exc.field_name) from None

        input_tokens = _optional_nonnegative_int(response_data.get("prompt_eval_count"))
        output_tokens = _optional_nonnegative_int(response_data.get("eval_count"))
        duration_ns = _optional_nonnegative_int(response_data.get("total_duration"))
        load_duration_ns = _optional_nonnegative_int(response_data.get("load_duration"))
        duration_ms = duration_ns / 1_000_000 if duration_ns is not None else 0.0
        if not math.isfinite(duration_ms):
            duration_ms = 0.0

        try:
            return ProviderResponse(
                request_id=request.request_id,
                provider_id=self.provider_id,
                model_id=request.config.model_id,
                draft=draft,
                duration_ms=duration_ms,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                load_duration_ms=load_duration_ns / 1_000_000 if load_duration_ns is not None else None,
                attempt_count=attempts,
                response_count=responses,
                rejected_response_count=rejected,
                provider_elapsed_ms=(time.perf_counter() - started) * 1000,
            )
        except (TypeError, ValueError):
            rejected += 1
            raise fail("draft_field_type_invalid", field_name="provider_response") from None

    def _request_payload(self, request: ProviderRequest) -> dict[str, object]:
        """Serialize only the authorized FinancialContext; never read project files."""
        return {
            "model": request.config.model_id,
            "messages": [
                {"role": "system", "content": request.system_instructions},
                {
                    "role": "user",
                    "content": json.dumps(
                        _context_payload(request), ensure_ascii=False, sort_keys=True, separators=(",", ":")
                    ),
                },
            ],
            "stream": False,
            "format": _GENERATION_DRAFT_SCHEMA,
            "options": {
                "temperature": request.config.temperature,
                "num_ctx": self.settings.num_ctx,
                "num_predict": min(request.config.max_output_tokens, self.settings.num_predict),
                "num_batch": self.settings.num_batch,
            },
        }


class _TransportFailure(Exception):
    def __init__(self, error_code: str, *, retryable: bool, response_received: bool = False) -> None:
        self.error_code = error_code
        self.retryable = retryable
        self.response_received = response_received


def _post_json(url: str, body: bytes, timeout_seconds: float) -> bytes:
    request = Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            data = response.read(_MAX_RESPONSE_BYTES + 1)
            if len(data) > _MAX_RESPONSE_BYTES:
                raise _TransportFailure("response_too_large", retryable=False, response_received=True)
            return data
    except HTTPError as exc:
        raise _TransportFailure(
            f"http_{exc.code}", retryable=500 <= exc.code <= 599, response_received=True
        ) from None
    except TimeoutError:
        raise
    except URLError as exc:
        reason = exc.reason
        if isinstance(reason, (TimeoutError, socket.timeout)):
            raise TimeoutError from None
        raise ConnectionError from None


def _model_installed(base_url: str, model_id: str, timeout_seconds: float) -> bool:
    """Check the local model inventory before chat; Ollama must never pull implicitly."""
    return inspect_local_model(OllamaSettings(base_url=base_url), model_id, timeout_seconds) is not None


def inspect_local_model(
    settings: OllamaSettings,
    model_id: str,
    timeout_seconds: float,
) -> dict[str, object] | None:
    """Read installed model metadata from the local inventory without pulling it."""
    request = Request(
        f"{settings.base_url.rstrip('/')}/api/tags",
        headers={"Accept": "application/json"},
        method="GET",
    )
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            data = response.read(_MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        raise ProviderCallError(_PROVIDER_ID, f"inventory_http_{exc.code}", retryable=500 <= exc.code <= 599) from None
    except TimeoutError:
        raise
    except URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise TimeoutError from None
        raise ConnectionError from None
    if len(data) > _MAX_RESPONSE_BYTES:
        raise ValueError("Local model inventory exceeded its response limit.")
    inventory = json.loads(data.decode("utf-8"))
    if not isinstance(inventory, dict) or not isinstance(inventory.get("models"), list):
        raise ValueError("Local model inventory has an invalid shape.")
    canonical_requested = _canonical_model_name(model_id)
    for item in inventory["models"]:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        if _canonical_model_name(item["name"]) == canonical_requested:
            details = item.get("details") if isinstance(item.get("details"), dict) else {}
            return {
                "name": item["name"],
                "digest": item.get("digest", ""),
                "size_bytes": item.get("size"),
                "parameter_size": details.get("parameter_size", ""),
                "quantization_level": details.get("quantization_level", ""),
            }
    return None


def _canonical_model_name(model_name: str) -> str:
    namespace_leaf = model_name.rsplit("/", maxsplit=1)[-1]
    return model_name if ":" in namespace_leaf else f"{model_name}:latest"


def _context_payload(request: ProviderRequest) -> dict[str, object]:
    context = request.context
    return _omit_empty({
        "request_id": context.request_id,
        "question": context.original_question,
        "question_language": context.question_language,
        "response_language": context.response_language,
        "document_languages": [
            {"document_id": item.document_id, "language": item.language} for item in context.document_languages
        ],
        "evidence_languages": [
            {"evidence_id": item.evidence_id, "language": item.language} for item in context.evidence_languages
        ],
        "question_category": context.question_category,
        "answerability_status": context.answerability_status,
        "authorized_evidence": [
            _omit_empty({
                "evidence_id": item.evidence_id,
                "kind": item.evidence_kind,
                "source_text_untrusted": item.source_text,
                "untrusted_content": item.untrusted_content,
                "language": item.language,
                "epistemic_status": item.epistemic_status,
                "fiscal_year": item.fiscal_year,
                "verification_status": item.verification_status,
                "reservations": item.reservations,
            })
            for item in context.evidence_references
        ],
        "authorized_values": [
            _omit_empty({
                "value_ref": item.value_ref,
                "token": f"[[VALUE:{item.value_ref}]]",
                "evidence_id": item.evidence_id,
                "value_kind": item.value_kind,
                "fiscal_year": item.fiscal_year,
                "period_role": item.period_role,
                "epistemic_status": item.epistemic_status,
                "condition_status": item.condition_status,
                "metric_code": item.metric_code,
            })
            for item in context.value_references
        ],
        "metric_reference_ids": context.metric_reference_ids,
        "allowed_nonfinancial_numbers": [
            {"value": item.value, "kind": item.kind} for item in context.allowed_nonfinancial_numbers
        ],
        "missing_information_ids": context.missing_information_ids,
        "contradiction_ids": context.contradiction_ids,
        "abstention_reason": context.abstention_reason,
        "answerability_explanation": context.answerability_explanation,
        "non_asserted_claims": context.non_asserted_claims,
        "sensitivity_flags": context.sensitivity_flags,
        "epistemic_summary": context.epistemic_summary,
        "excluded_evidence_ids": context.excluded_evidence_ids,
        "coverage_warnings": context.coverage_warnings,
    })


def _omit_empty(payload: dict[str, object]) -> dict[str, object]:
    """Keep supplied context data while omitting empty optional metadata on the wire."""
    return {
        key: value
        for key, value in payload.items()
        if value is not None and value != "" and value != () and value != []
    }


class _DraftParseError(ValueError):
    """Safe parser diagnostic; retains only a category and field name."""

    def __init__(self, code: str, field_name: str = "") -> None:
        self.code = code
        self.field_name = field_name
        super().__init__(code)


def _parse_draft(raw_content: str) -> GenerationDraft:
    try:
        payload = json.loads(raw_content)
    except (json.JSONDecodeError, TypeError):
        raise _DraftParseError("draft_json_invalid") from None
    if not isinstance(payload, dict):
        raise _DraftParseError("draft_field_type_invalid", "draft")
    expected_fields = {
        "answer",
        "response_language",
        "claims",
        "uncertainties",
        "contradictions",
        "limitations",
        "abstention_reason",
    }
    unknown = set(payload) - expected_fields
    if unknown:
        raise _DraftParseError("draft_field_unknown", "draft")
    missing = expected_fields - set(payload)
    if missing:
        raise _DraftParseError("draft_required_field_missing", sorted(missing)[0])

    for field_name in ("answer", "response_language", "abstention_reason"):
        if not isinstance(payload[field_name], str):
            raise _DraftParseError("draft_field_type_invalid", field_name)
    if not payload["answer"].strip():
        raise _DraftParseError("draft_required_field_missing", "answer")
    if payload["response_language"] not in ("fr", "en"):
        raise _DraftParseError("draft_field_value_invalid", "response_language")
    claims_payload = payload["claims"]
    if not isinstance(claims_payload, list):
        raise _DraftParseError("draft_field_type_invalid", "claims")
    claims = tuple(_parse_claim(item) for item in claims_payload)
    for key in ("uncertainties", "contradictions", "limitations"):
        if not isinstance(payload[key], list):
            raise _DraftParseError("draft_field_type_invalid", key)
        for item in payload[key]:
            _validate_reference_id(item, key)
    try:
        return GenerationDraft(
            answer=payload["answer"],
            response_language=payload["response_language"],  # type: ignore[arg-type]
            claims=claims,
            uncertainties=tuple(payload["uncertainties"]),
            contradictions=tuple(payload["contradictions"]),
            limitations=tuple(payload["limitations"]),
            abstention_reason=payload["abstention_reason"],
        )
    except (TypeError, ValueError):
        raise _DraftParseError("draft_field_value_invalid", "claims") from None


def _parse_claim(payload: object) -> GeneratedClaim:
    if not isinstance(payload, dict):
        raise _DraftParseError("draft_field_type_invalid", "claims")
    allowed_fields = {
        "claim_id",
        "claim_type",
        "content",
        "evidence_ids",
        "value_reference_ids",
        "metric_reference_id",
    }
    unknown = set(payload) - allowed_fields
    if unknown:
        raise _DraftParseError("draft_field_unknown", "claims")
    missing = allowed_fields - set(payload)
    if missing:
        field_name = sorted(missing)[0]
        if field_name == "evidence_ids":
            raise _DraftParseError("claim_evidence_missing", field_name)
        raise _DraftParseError("draft_required_field_missing", field_name)
    for field_name in ("claim_id", "claim_type", "content"):
        if not isinstance(payload[field_name], str):
            raise _DraftParseError("draft_field_type_invalid", field_name)
    if payload["claim_type"] not in {
        "published_fact",
        "calculated_metric",
        "analytical_finding",
        "interpretation",
        "hypothesis",
        "limitation",
    }:
        raise _DraftParseError("claim_type_invalid", "claim_type")
    if not payload["content"].strip():
        raise _DraftParseError("draft_required_field_missing", "content")
    evidence_ids = payload["evidence_ids"]
    value_reference_ids = payload["value_reference_ids"]
    if not isinstance(evidence_ids, list):
        raise _DraftParseError("draft_field_type_invalid", "evidence_ids")
    if not evidence_ids:
        raise _DraftParseError("claim_evidence_missing", "evidence_ids")
    if not isinstance(value_reference_ids, list):
        raise _DraftParseError("draft_field_type_invalid", "value_reference_ids")
    for reference_id in evidence_ids:
        _validate_reference_id(reference_id, "evidence_ids")
    for reference_id in value_reference_ids:
        _validate_reference_id(reference_id, "value_reference_ids")
    _validate_reference_id(payload["claim_id"], "claim_id")
    metric_reference_id = payload["metric_reference_id"]
    if metric_reference_id is not None:
        _validate_reference_id(metric_reference_id, "metric_reference_id")
    if payload["claim_type"] == "calculated_metric" and metric_reference_id is None:
        raise _DraftParseError("claim_metric_reference_missing", "metric_reference_id")
    return GeneratedClaim(
        claim_id=payload["claim_id"],
        claim_type=payload["claim_type"],  # type: ignore[arg-type]
        content=payload["content"],
        evidence_ids=tuple(evidence_ids),
        value_reference_ids=tuple(value_reference_ids),
        metric_reference_id=metric_reference_id,
    )


def _validate_reference_id(value: object, field_name: str) -> None:
    if not isinstance(value, str):
        raise _DraftParseError("draft_field_type_invalid", field_name)
    if not re.fullmatch(_REFERENCE_ID_PATTERN, value):
        raise _DraftParseError("reference_id_invalid", field_name)


def _optional_nonnegative_int(value: object) -> int | None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        return None
    return value
