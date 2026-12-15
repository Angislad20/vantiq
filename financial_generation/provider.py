"""Provider protocol and safe, vendor-neutral provider errors."""

from __future__ import annotations

import math
import re
from typing import Protocol, runtime_checkable

from financial_generation.contracts import ProviderRequest, ProviderResponse


class ProviderCallError(RuntimeError):
    """Erreur normalisée; le message ne doit pas embarquer de prompt ou de contenu source."""

    def __init__(
        self,
        provider_id: str,
        error_code: str,
        *,
        retryable: bool = False,
        field_name: str = "",
        duration_ms: float | None = None,
        attempt_count: int = 1,
        response_count: int = 0,
        rejected_response_count: int = 0,
        failure_stage: str = "",
        rejection_category: str = "",
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        done_reason: str | None = None,
        request_bytes: int | None = None,
        system_prompt_bytes: int | None = None,
        context_payload_bytes: int | None = None,
        schema_bytes: int | None = None,
        estimated_input_tokens: int | None = None,
        input_token_budget: int | None = None,
        output_token_reserve: int | None = None,
        budget_estimate_method: str = "",
    ) -> None:
        if not provider_id or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,63}", provider_id):
            raise ValueError("provider_id invalide pour une erreur normalisée.")
        if not error_code or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", error_code):
            raise ValueError("error_code doit être un code technique court.")
        if field_name and not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", field_name):
            raise ValueError("field_name doit être un nom de champ technique court.")
        for name, value in (("failure_stage", failure_stage), ("rejection_category", rejection_category)):
            if value and not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", value):
                raise ValueError(f"{name} doit être un code technique court.")
        if done_reason is not None and not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", done_reason):
            raise ValueError("done_reason doit être une métadonnée courte et sûre.")
        if duration_ms is not None and (duration_ms < 0 or not math.isfinite(duration_ms)):
            raise ValueError("duration_ms doit être fini et positif ou nul.")
        if min(attempt_count, response_count, rejected_response_count) < 0:
            raise ValueError("Les compteurs de provider doivent être positifs ou nuls.")
        if rejected_response_count > response_count or response_count > attempt_count:
            raise ValueError("Les compteurs de réponse doivent être cohérents avec les tentatives.")
        for name, value in (
            ("input_tokens", input_tokens),
            ("output_tokens", output_tokens),
            ("request_bytes", request_bytes),
            ("system_prompt_bytes", system_prompt_bytes),
            ("context_payload_bytes", context_payload_bytes),
            ("schema_bytes", schema_bytes),
            ("estimated_input_tokens", estimated_input_tokens),
            ("input_token_budget", input_token_budget),
            ("output_token_reserve", output_token_reserve),
        ):
            if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
                raise ValueError(f"{name} doit être un entier positif ou None.")
        if budget_estimate_method and not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", budget_estimate_method):
            raise ValueError("budget_estimate_method doit être un identifiant technique court.")
        self.provider_id = provider_id
        self.error_code = error_code
        self.retryable = retryable
        self.field_name = field_name
        self.duration_ms = duration_ms
        self.attempt_count = attempt_count
        self.response_count = response_count
        self.rejected_response_count = rejected_response_count
        self.failure_stage = failure_stage
        self.rejection_category = rejection_category
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.done_reason = done_reason
        self.request_bytes = request_bytes
        self.system_prompt_bytes = system_prompt_bytes
        self.context_payload_bytes = context_payload_bytes
        self.schema_bytes = schema_bytes
        self.estimated_input_tokens = estimated_input_tokens
        self.input_token_budget = input_token_budget
        self.output_token_reserve = output_token_reserve
        self.budget_estimate_method = budget_estimate_method
        super().__init__(f"Provider '{provider_id}' failed ({error_code}).")


@runtime_checkable
class BaseLLMProvider(Protocol):
    """Interface qu'implémenteront FakeProvider, puis des providers réseau ou locaux."""

    @property
    def provider_id(self) -> str: ...

    def generate(self, request: ProviderRequest) -> ProviderResponse: ...
