"""Opt-in Anthropic Messages API provider for controlled financial drafts."""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from financial_generation.contracts import ProviderRequest, ProviderResponse
from financial_generation.provider import ProviderCallError
from financial_generation.provider_payload import (
    GENERATION_DRAFT_SCHEMA,
    DraftParseError,
    parse_generation_draft,
    serialize_financial_context,
)

_API_URL = "https://api.anthropic.com/v1/messages"
_ANTHROPIC_VERSION = "2023-06-01"
_PROVIDER_ID = "anthropic"
_TOOL_NAME = "emit_generation_draft"
_MAX_RESPONSE_BYTES = 2_000_000
_MAX_REQUEST_BYTES = 1_000_000
_ESTIMATED_BYTES_PER_TOKEN = 4

Transport = Callable[[str, bytes, str, str, float], bytes]


@dataclass(frozen=True)
class AnthropicSettings:
    api_key: str = field(repr=False, compare=False)
    timeout_seconds: float = 60.0
    max_output_tokens: int = 1024
    anthropic_version: str = _ANTHROPIC_VERSION

    def __post_init__(self) -> None:
        if not isinstance(self.api_key, str) or not self.api_key.strip():
            raise ValueError("ANTHROPIC_API_KEY est requis lorsque le fournisseur Anthropic est sélectionné.")
        if not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds doit être un nombre fini et positif.")
        if not isinstance(self.max_output_tokens, int) or not 1 <= self.max_output_tokens <= 16_384:
            raise ValueError("max_output_tokens doit être compris entre 1 et 16384.")
        if not isinstance(self.anthropic_version, str) or not self.anthropic_version.strip():
            raise ValueError("anthropic_version doit être une chaîne non vide.")


class AnthropicProvider:
    """Send only the authorized FinancialContext to Anthropic and return a parsed draft.

    Uses Anthropic Messages API forced tool_choice to enforce ``GENERATION_DRAFT_SCHEMA``
    without external SDK dependencies.
    """

    def __init__(self, settings: AnthropicSettings, *, transport: Transport | None = None) -> None:
        self.settings = settings
        self._transport = transport or _post_json

    @property
    def provider_id(self) -> str:
        return _PROVIDER_ID

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        started = time.perf_counter()
        context_payload = serialize_financial_context(request.context)
        user_input = json.dumps(context_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        body_payload: dict[str, object] = {
            "model": request.config.model_id,
            "system": request.system_instructions,
            "max_tokens": min(request.config.max_output_tokens, self.settings.max_output_tokens),
            "temperature": request.config.temperature,
            "messages": [{"role": "user", "content": user_input}],
            "tools": [
                {
                    "name": _TOOL_NAME,
                    "description": "Emit the grounded financial generation draft following the strict schema.",
                    "input_schema": GENERATION_DRAFT_SCHEMA,
                }
            ],
            "tool_choice": {"type": "tool", "name": _TOOL_NAME},
        }
        body = json.dumps(body_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(body) > _MAX_REQUEST_BYTES:
            raise self._error(
                "request_too_large",
                started,
                stage="request_budget",
                category="request_size_limit",
                request_bytes=len(body),
            )

        system_bytes = len(request.system_instructions.encode("utf-8"))
        context_bytes = len(user_input.encode("utf-8"))
        schema_bytes = len(
            json.dumps(GENERATION_DRAFT_SCHEMA, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        request_bytes = len(body)
        estimated_tokens = math.ceil(request_bytes / _ESTIMATED_BYTES_PER_TOKEN)

        try:
            response_bytes = self._transport(
                _API_URL,
                body,
                self.settings.api_key,
                self.settings.anthropic_version,
                min(request.config.timeout_seconds, self.settings.timeout_seconds),
            )
        except _AnthropicTransportError as exc:
            raise self._error(
                exc.error_code,
                started,
                retryable=exc.retryable,
                stage="transport",
                category="transport_error",
                request_bytes=request_bytes,
                system_bytes=system_bytes,
                context_bytes=context_bytes,
                schema_bytes=schema_bytes,
                estimated_tokens=estimated_tokens,
            ) from None
        except TimeoutError:
            raise self._error(
                "timeout",
                started,
                retryable=True,
                stage="transport",
                category="transport_error",
                request_bytes=request_bytes,
                system_bytes=system_bytes,
                context_bytes=context_bytes,
                schema_bytes=schema_bytes,
                estimated_tokens=estimated_tokens,
            ) from None
        except (URLError, ConnectionError, OSError):
            raise self._error(
                "service_unavailable",
                started,
                retryable=True,
                stage="transport",
                category="transport_error",
                request_bytes=request_bytes,
                system_bytes=system_bytes,
                context_bytes=context_bytes,
                schema_bytes=schema_bytes,
                estimated_tokens=estimated_tokens,
            ) from None

        try:
            response_data = json.loads(response_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise self._error(
                "response_json_invalid",
                started,
                stage="response_envelope",
                category="invalid_response_json",
                response_count=1,
            ) from None
        if not isinstance(response_data, dict):
            raise self._error(
                "response_shape_invalid",
                started,
                stage="response_envelope",
                category="invalid_response_shape",
                response_count=1,
            )

        usage = response_data.get("usage")
        input_tokens = _optional_nonnegative_int(usage.get("input_tokens")) if isinstance(usage, dict) else None
        output_tokens = _optional_nonnegative_int(usage.get("output_tokens")) if isinstance(usage, dict) else None
        stop_reason = response_data.get("stop_reason")
        if stop_reason == "max_tokens":
            raise self._error(
                "generation_truncated",
                started,
                stage="response_completion",
                category="truncated_response",
                response_count=1,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                done_reason="max_tokens",
                request_bytes=request_bytes,
                system_bytes=system_bytes,
                context_bytes=context_bytes,
                schema_bytes=schema_bytes,
                estimated_tokens=estimated_tokens,
            )
        if stop_reason == "refusal":
            raise self._error(
                "model_refusal",
                started,
                stage="response_content",
                category="provider_refusal",
                response_count=1,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                done_reason="refusal",
                request_bytes=request_bytes,
                system_bytes=system_bytes,
                context_bytes=context_bytes,
                schema_bytes=schema_bytes,
                estimated_tokens=estimated_tokens,
            )

        output_text = _extract_draft_json(response_data.get("content"))
        if not output_text:
            raise self._error(
                "empty_response",
                started,
                stage="response_content",
                category="empty_generation",
                response_count=1,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                request_bytes=request_bytes,
                system_bytes=system_bytes,
                context_bytes=context_bytes,
                schema_bytes=schema_bytes,
                estimated_tokens=estimated_tokens,
            )

        try:
            draft = parse_generation_draft(output_text)
        except DraftParseError as exc:
            raise self._error(
                exc.code,
                started,
                stage="draft_parse",
                category=_parse_rejection_category(exc.code),
                field_name=exc.field_name,
                response_count=1,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                request_bytes=request_bytes,
                system_bytes=system_bytes,
                context_bytes=context_bytes,
                schema_bytes=schema_bytes,
                estimated_tokens=estimated_tokens,
            ) from None

        duration_ms = (time.perf_counter() - started) * 1000
        return ProviderResponse(
            request_id=request.request_id,
            provider_id=self.provider_id,
            model_id=request.config.model_id,
            draft=draft,
            duration_ms=duration_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            attempt_count=1,
            response_count=1,
            rejected_response_count=0,
            done_reason=stop_reason if isinstance(stop_reason, str) and stop_reason else "end_turn",
            request_bytes=request_bytes,
            system_prompt_bytes=system_bytes,
            context_payload_bytes=context_bytes,
            schema_bytes=schema_bytes,
            estimated_input_tokens=estimated_tokens,
            budget_estimate_method="utf8_request_bytes_div_4",
        )

    def _error(
        self,
        error_code: str,
        started: float,
        *,
        retryable: bool = False,
        stage: str,
        category: str,
        field_name: str = "",
        response_count: int = 0,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        done_reason: str | None = None,
        request_bytes: int | None = None,
        system_bytes: int | None = None,
        context_bytes: int | None = None,
        schema_bytes: int | None = None,
        estimated_tokens: int | None = None,
    ) -> ProviderCallError:
        return ProviderCallError(
            self.provider_id,
            error_code,
            retryable=retryable,
            field_name=field_name,
            duration_ms=(time.perf_counter() - started) * 1000,
            attempt_count=1,
            response_count=response_count,
            rejected_response_count=response_count,
            failure_stage=stage,
            rejection_category=category,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            done_reason=done_reason,
            request_bytes=request_bytes,
            system_prompt_bytes=system_bytes,
            context_payload_bytes=context_bytes,
            schema_bytes=schema_bytes,
            estimated_input_tokens=estimated_tokens,
            budget_estimate_method="utf8_request_bytes_div_4" if estimated_tokens is not None else "",
        )


class _AnthropicTransportError(RuntimeError):
    def __init__(self, error_code: str, *, retryable: bool = False) -> None:
        self.error_code = error_code
        self.retryable = retryable
        super().__init__(error_code)


def _post_json(url: str, body: bytes, api_key: str, version: str, timeout_seconds: float) -> bytes:
    http_request = Request(
        url,
        data=body,
        headers={
            "x-api-key": api_key,
            "anthropic-version": version,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(http_request, timeout=timeout_seconds) as response:
            data = response.read(_MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise _AnthropicTransportError("auth_failed") from None
        if exc.code == 429:
            raise _AnthropicTransportError("rate_limited", retryable=True) from None
        if exc.code in (400, 404, 422):
            raise _AnthropicTransportError("invalid_request") from None
        if 500 <= exc.code < 600:
            raise _AnthropicTransportError("server_error", retryable=True) from None
        raise _AnthropicTransportError("http_error") from None
    except TimeoutError:
        raise TimeoutError from None
    except URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise TimeoutError from None
        raise
    if len(data) > _MAX_RESPONSE_BYTES:
        raise _AnthropicTransportError("response_too_large")
    return data


def _extract_draft_json(content: object) -> str:
    if not isinstance(content, list):
        return ""
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "tool_use" and block.get("name") == _TOOL_NAME:
            tool_input = block.get("input")
            if isinstance(tool_input, dict):
                return json.dumps(tool_input, ensure_ascii=False)
    text_parts = [
        block["text"]
        for block in content
        if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str)
    ]
    return "".join(text_parts).strip()


def _optional_nonnegative_int(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def _parse_rejection_category(code: str) -> str:
    if code == "draft_json_invalid":
        return "invalid_json"
    if code.startswith("draft_"):
        return "schema_violation"
    return "draft_parse_error"
