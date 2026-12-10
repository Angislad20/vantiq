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
    ) -> None:
        if not provider_id or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,63}", provider_id):
            raise ValueError("provider_id invalide pour une erreur normalisée.")
        if not error_code or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", error_code):
            raise ValueError("error_code doit être un code technique court.")
        if field_name and not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", field_name):
            raise ValueError("field_name doit être un nom de champ technique court.")
        if duration_ms is not None and (duration_ms < 0 or not math.isfinite(duration_ms)):
            raise ValueError("duration_ms doit être fini et positif ou nul.")
        if min(attempt_count, response_count, rejected_response_count) < 0:
            raise ValueError("Les compteurs de provider doivent être positifs ou nuls.")
        if rejected_response_count > response_count or response_count > attempt_count:
            raise ValueError("Les compteurs de réponse doivent être cohérents avec les tentatives.")
        self.provider_id = provider_id
        self.error_code = error_code
        self.retryable = retryable
        self.field_name = field_name
        self.duration_ms = duration_ms
        self.attempt_count = attempt_count
        self.response_count = response_count
        self.rejected_response_count = rejected_response_count
        super().__init__(f"Provider '{provider_id}' failed ({error_code}).")


@runtime_checkable
class BaseLLMProvider(Protocol):
    """Interface qu'implémenteront FakeProvider, puis des providers réseau ou locaux."""

    @property
    def provider_id(self) -> str: ...

    def generate(self, request: ProviderRequest) -> ProviderResponse: ...
