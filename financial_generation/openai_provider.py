"""Opt-in OpenAI Responses API provider for controlled financial drafts."""

from __future__ import annotations

import json
import math
import socket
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

_API_URL = "https://api.openai.com/v1/responses"
_PROVIDER_ID = "openai"
_MAX_RESPONSE_BYTES = 2_000_000
_MAX_REQUEST_BYTES = 1_000_000
_ESTIMATED_BYTES_PER_TOKEN = 4

Transport = Callable[[str, bytes, str, float], bytes]


@dataclass(frozen=True)
class OpenAISettings:
    api_key: str = field(repr=False, compare=False)
    reasoning_effort: str = "low"
    timeout_seconds: float = 60.0
    max_output_tokens: int = 768
    output_verbosity: str = "low"

    def __post_init__(self) -> None:
        if not isinstance(self.api_key, str) or not self.api_key.strip():
            raise ValueError("OPENAI_API_KEY est requis lorsque le fournisseur OpenAI est sélectionné.")
        if self.reasoning_effort not in {"none", "low", "medium", "high", "xhigh"}:
            raise ValueError("reasoning_effort OpenAI n'appartient pas au vocabulaire autorisé.")
        if self.output_verbosity not in {"low", "medium", "high"}:
            raise ValueError("output_verbosity OpenAI n'appartient pas au vocabulaire autorisé.")
        if not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds doit être un nombre fini et positif.")
        if not isinstance(self.max_output_tokens, int) or not 1 <= self.max_output_tokens <= 16_384:
            raise ValueError("max_output_tokens doit être compris entre 1 et 16384.")


class OpenAIProvider:
    """Send only the authorized FinancialContext and return a parsed draft.

    The Responses API is called only when this provider is selected explicitly.
    The request disables server-side response storage and contains no tools.
    """

    def __init__(self, settings: OpenAISettings, *, transport: Transport | None = None) -> None:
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
            "instructions": request.system_instructions,
            "input": user_input,
            "reasoning": {"effort": self.settings.reasoning_effort},
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "generation_draft",
                    "strict": True,
                    "schema": GENERATION_DRAFT_SCHEMA,
                },
                "verbosity": self.settings.output_verbosity,
            },
            "max_output_tokens": min(request.config.max_output_tokens, self.settings.max_output_tokens),
            "store": False,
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
                min(request.config.timeout_seconds, self.settings.timeout_seconds),
            )
        except _OpenAITransportError as exc:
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
        response_status = response_data.get("status")
        if response_status != "completed":
            incomplete = response_data.get("incomplete_details")
            reason = incomplete.get("reason") if isinstance(incomplete, dict) else ""
            reason = reason if isinstance(reason, str) and reason in {"max_output_tokens", "content_filter"} else ""
            error_code = "generation_truncated" if reason == "max_output_tokens" else "generation_incomplete"
            raise self._error(
                error_code,
                started,
                stage="response_completion",
                category="truncated_response" if error_code == "generation_truncated" else "incomplete_response",
                response_count=1,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                done_reason=reason or None,
                request_bytes=request_bytes,
                system_bytes=system_bytes,
                context_bytes=context_bytes,
                schema_bytes=schema_bytes,
                estimated_tokens=estimated_tokens,
            )

        output_text, refusal = _extract_output_text(response_data.get("output"))
        if refusal:
            raise self._error(
                "model_refusal",
                started,
                stage="response_content",
                category="provider_refusal",
                response_count=1,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                request_bytes=request_bytes,
                system_bytes=system_bytes,
                context_bytes=context_bytes,
                schema_bytes=schema_bytes,
                estimated_tokens=estimated_tokens,
            )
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
            provider_elapsed_ms=duration_ms,
            done_reason="completed",
            request_bytes=request_bytes,
            system_prompt_bytes=system_bytes,
            context_payload_bytes=context_bytes,
            schema_bytes=schema_bytes,
            estimated_input_tokens=estimated_tokens,
            budget_estimate_method="utf8_request_bytes_div_4_estimate",
        )

    def _error(
        self,
        code: str,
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
            code,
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
            budget_estimate_method="utf8_request_bytes_div_4_estimate" if request_bytes is not None else "",
        )


class _OpenAITransportError(Exception):
    def __init__(self, error_code: str, *, retryable: bool) -> None:
        self.error_code = error_code
        self.retryable = retryable
        super().__init__(error_code)


def _post_json(url: str, body: bytes, api_key: str, timeout_seconds: float) -> bytes:
    request = Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            data = response.read(_MAX_RESPONSE_BYTES + 1)
            if len(data) > _MAX_RESPONSE_BYTES:
                raise _OpenAITransportError("response_too_large", retryable=False)
            return data
    except HTTPError as exc:
        if exc.code in {401, 403}:
            code = "authentication_failed"
        elif exc.code == 429:
            code = "rate_limited"
        else:
            code = "provider_http_error"
        raise _OpenAITransportError(code, retryable=exc.code == 429 or exc.code >= 500) from None
    except TimeoutError:
        raise
    except URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise TimeoutError from None
        raise ConnectionError from None


def _extract_output_text(output: object) -> tuple[str, bool]:
    if not isinstance(output, list):
        return "", False
    text_parts: list[str] = []
    refusal_found = False
    for item in output:
        if not isinstance(item, dict) or item.get("type") != "message" or item.get("role") != "assistant":
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "refusal":
                refusal_found = True
            elif part.get("type") == "output_text" and isinstance(part.get("text"), str):
                text_parts.append(part["text"])
    return "".join(text_parts).strip(), refusal_found


def _optional_nonnegative_int(value: object) -> int | None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        return None
    return value


def _parse_rejection_category(error_code: str) -> str:
    if error_code == "draft_json_invalid":
        return "invalid_draft_json"
    if error_code == "reference_id_invalid":
        return "malformed_id"
    return "draft_schema"
