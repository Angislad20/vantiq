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

from financial_generation.contracts import ProviderRequest, ProviderResponse
from financial_generation.provider import ProviderCallError
from financial_generation.provider_payload import (
    GENERATION_DRAFT_SCHEMA as _GENERATION_DRAFT_SCHEMA,
)
from financial_generation.provider_payload import (
    DraftParseError as _DraftParseError,
)
from financial_generation.provider_payload import (
    parse_generation_draft as _parse_draft,
)
from financial_generation.provider_payload import (
    serialize_financial_context,
)

_MAX_RESPONSE_BYTES = 2_000_000
_PROVIDER_ID = "ollama"
_ESTIMATED_BYTES_PER_TOKEN = 4
_BUDGET_ESTIMATE_METHOD = "utf8_request_bytes_div_4"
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


@dataclass(frozen=True)
class RequestBudgetEstimate:
    """Safe size metadata; the estimate is heuristic and is not a tokenizer."""

    request_bytes: int
    system_prompt_bytes: int
    context_payload_bytes: int
    schema_bytes: int
    estimated_input_tokens: int
    input_token_budget: int
    output_token_reserve: int
    estimate_method: str = _BUDGET_ESTIMATE_METHOD

    @property
    def fits(self) -> bool:
        return self.estimated_input_tokens <= self.input_token_budget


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
        budget: RequestBudgetEstimate | None = None
        input_tokens: int | None = None
        output_tokens: int | None = None
        done_reason: str | None = None

        def fail(
            code: str,
            *,
            retryable: bool = False,
            field_name: str = "",
            failure_stage: str = "",
            rejection_category: str = "",
        ) -> ProviderCallError:
            default_stage, default_category = _failure_diagnostic(code)
            return ProviderCallError(
                self.provider_id,
                code,
                retryable=retryable,
                field_name=field_name,
                duration_ms=(time.perf_counter() - started) * 1000,
                attempt_count=attempts,
                response_count=responses,
                rejected_response_count=rejected,
                failure_stage=failure_stage or default_stage,
                rejection_category=rejection_category or default_category,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                done_reason=done_reason,
                request_bytes=budget.request_bytes if budget else None,
                system_prompt_bytes=budget.system_prompt_bytes if budget else None,
                context_payload_bytes=budget.context_payload_bytes if budget else None,
                schema_bytes=budget.schema_bytes if budget else None,
                estimated_input_tokens=budget.estimated_input_tokens if budget else None,
                input_token_budget=budget.input_token_budget if budget else None,
                output_token_reserve=budget.output_token_reserve if budget else None,
                budget_estimate_method=budget.estimate_method if budget else "",
            )

        payload = self._request_payload(request)
        max_output_tokens = min(request.config.max_output_tokens, self.settings.num_predict)
        budget = _estimate_request_budget(payload, self.settings, max_output_tokens)
        body = _serialize_request_payload(payload)
        if max_output_tokens >= self.settings.num_ctx:
            raise fail(
                "invalid_context_limits",
                failure_stage="request_budget",
                rejection_category="context_budget",
            )
        if not budget.fits:
            raise fail(
                "context_exceeds_configured_window",
                failure_stage="request_budget",
                rejection_category="context_budget",
            )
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
            raise fail(
                "response_json_invalid",
                failure_stage="response_envelope",
                rejection_category="invalid_response_json",
            ) from None
        if not isinstance(response_data, dict):
            rejected += 1
            raise fail("response_shape_invalid")
        input_tokens = _optional_nonnegative_int(response_data.get("prompt_eval_count"))
        output_tokens = _optional_nonnegative_int(response_data.get("eval_count"))
        done_reason = _optional_done_reason(response_data.get("done_reason"))
        if response_data.get("done") is not True:
            rejected += 1
            raise fail(
                "generation_incomplete",
                retryable=True,
                failure_stage="response_completion",
                rejection_category="truncated_response",
            )
        if done_reason in {"length", "max_tokens"}:
            rejected += 1
            raise fail(
                "generation_truncated",
                failure_stage="response_completion",
                rejection_category="truncated_response",
            )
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
            raise fail(
                exc.code,
                field_name=exc.field_name,
                failure_stage="draft_parse",
                rejection_category=_parse_rejection_category(exc.code),
            ) from None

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
                done_reason=done_reason,
                request_bytes=budget.request_bytes,
                system_prompt_bytes=budget.system_prompt_bytes,
                context_payload_bytes=budget.context_payload_bytes,
                schema_bytes=budget.schema_bytes,
                estimated_input_tokens=budget.estimated_input_tokens,
                input_token_budget=budget.input_token_budget,
                output_token_reserve=budget.output_token_reserve,
                budget_estimate_method=budget.estimate_method,
            )
        except (TypeError, ValueError):
            rejected += 1
            raise fail(
                "draft_field_type_invalid",
                field_name="provider_response",
                failure_stage="draft_contract",
                rejection_category="contract_invalid",
            ) from None

    def _request_payload(self, request: ProviderRequest) -> dict[str, object]:
        """Serialize only the authorized FinancialContext; never read project files."""
        return {
            "model": request.config.model_id,
            "messages": [
                {"role": "system", "content": request.system_instructions},
                {
                    "role": "user",
                    "content": json.dumps(
                        serialize_financial_context(request.context),
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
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


def _serialize_request_payload(payload: dict[str, object]) -> bytes:
    """Serialize the same complete body that is sent to Ollama."""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _estimate_request_budget(
    payload: dict[str, object], settings: OllamaSettings, output_token_reserve: int
) -> RequestBudgetEstimate:
    """Estimate the complete request conservatively without claiming exact tokenization.

    No compatible tokenizer is installed or declared by this project. An offline
    comparison of current synthetic request serialization with 13 recorded pilot
    input-token counts showed minimum ratios of 5.99 bytes/token for message content
    plus schema and 6.35 for the whole request. These are not exact paired measurements
    because the historical serializer differed. Dividing by four adds margin, but is
    still a heuristic, not a universal tokenizer guarantee. The request includes the
    system prompt, user context, JSON schema, model/options and JSON escaping overhead.
    """
    body = _serialize_request_payload(payload)
    messages = payload.get("messages")
    system_bytes = 0
    context_bytes = 0
    if isinstance(messages, list):
        if messages and isinstance(messages[0], dict) and isinstance(messages[0].get("content"), str):
            system_bytes = len(messages[0]["content"].encode("utf-8"))
        if len(messages) > 1 and isinstance(messages[1], dict) and isinstance(messages[1].get("content"), str):
            context_bytes = len(messages[1]["content"].encode("utf-8"))
    schema = payload.get("format")
    schema_bytes = len(_serialize_request_payload(schema).strip()) if isinstance(schema, dict) else 0
    estimate = math.ceil(len(body) / _ESTIMATED_BYTES_PER_TOKEN)
    return RequestBudgetEstimate(
        request_bytes=len(body),
        system_prompt_bytes=system_bytes,
        context_payload_bytes=context_bytes,
        schema_bytes=schema_bytes,
        estimated_input_tokens=estimate,
        input_token_budget=max(0, settings.num_ctx - output_token_reserve),
        output_token_reserve=output_token_reserve,
    )


def _optional_done_reason(value: object) -> str | None:
    """Retain only a bounded, safe Ollama completion reason."""
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    return normalized if re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", normalized) else None


def _failure_diagnostic(error_code: str) -> tuple[str, str]:
    """Map provider codes to safe, stable diagnostic categories."""
    if error_code in {"context_exceeds_configured_window", "invalid_context_limits"}:
        return "request_budget", "context_budget"
    if error_code in {"timeout", "service_unavailable"} or error_code.startswith("http_"):
        return "transport", "transport_error"
    if error_code in {"model_not_installed", "model_inventory_invalid"} or error_code.startswith("inventory_http_"):
        return "model_inventory", "model_unavailable"
    if error_code == "response_json_invalid":
        return "response_envelope", "invalid_response_json"
    if error_code == "response_shape_invalid":
        return "response_envelope", "invalid_response_shape"
    if error_code == "model_identity_mismatch":
        return "response_envelope", "response_model_mismatch"
    if error_code == "assistant_message_missing":
        return "response_envelope", "assistant_message_invalid"
    if error_code == "empty_response":
        return "response_envelope", "empty_generation"
    if error_code in {"generation_incomplete", "generation_truncated"}:
        return "response_completion", "truncated_response"
    if error_code == "draft_json_invalid":
        return "draft_parse", "invalid_draft_json"
    if error_code == "reference_id_invalid":
        return "draft_parse", "malformed_id"
    if error_code.startswith("draft_") or error_code.startswith("claim_") or error_code == "claim_type_invalid":
        return "draft_parse", "draft_schema"
    return "provider", "provider_error"


def _parse_rejection_category(error_code: str) -> str:
    """Classify parser rejections without preserving response content."""
    if error_code == "draft_json_invalid":
        return "invalid_draft_json"
    if error_code == "reference_id_invalid":
        return "malformed_id"
    return "draft_schema"


def _optional_nonnegative_int(value: object) -> int | None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        return None
    return value
