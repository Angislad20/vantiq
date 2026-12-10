"""Deterministic in-process provider for tests; it never performs network I/O."""

from __future__ import annotations

from collections.abc import Mapping
from threading import Lock

from financial_generation.contracts import GenerationDraft, ProviderRequest, ProviderResponse
from financial_generation.provider import ProviderCallError


class FakeProvider:
    """Return preconfigured drafts or raise preconfigured sanitized errors.

    It retains only request IDs for call assertions. It does not retain the
    question, source excerpts, system instructions or generated draft in its log.
    """

    def __init__(
        self,
        *,
        provider_id: str = "fake",
        model_id: str = "fake-deterministic-v1",
        responses: Mapping[str, GenerationDraft] | None = None,
        default_response: GenerationDraft | None = None,
        errors: Mapping[str, str] | None = None,
    ) -> None:
        if not provider_id.strip() or not model_id.strip():
            raise ValueError("provider_id et model_id doivent être non vides.")
        self._provider_id = provider_id
        self._model_id = model_id
        self._responses = dict(responses or {})
        self._default_response = default_response
        self._errors = dict(errors or {})
        self._request_ids: list[str] = []
        self._lock = Lock()

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def call_count(self) -> int:
        with self._lock:
            return len(self._request_ids)

    @property
    def call_request_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._request_ids)

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        with self._lock:
            self._request_ids.append(request.request_id)

        error_code = self._errors.get(request.request_id)
        if error_code is not None:
            raise ProviderCallError(self.provider_id, error_code)

        draft = self._responses.get(request.request_id, self._default_response)
        if draft is None:
            raise ProviderCallError(self.provider_id, "fake_response_not_configured")
        if not isinstance(draft, GenerationDraft):
            raise ProviderCallError(self.provider_id, "fake_response_invalid_type")
        return ProviderResponse(
            request_id=request.request_id,
            provider_id=self.provider_id,
            model_id=self._model_id,
            draft=draft,
            duration_ms=0.0,
            input_tokens=0,
            output_tokens=0,
        )
