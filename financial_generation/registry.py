"""Instance-scoped provider registry; aucun provider n'est activé implicitement."""

from __future__ import annotations

from financial_generation.provider import BaseLLMProvider


class DuplicateProviderError(ValueError):
    """Raised when a provider ID is already registered."""


class UnknownProviderError(LookupError):
    """Raised when a requested provider ID is not registered."""


class ProviderRegistry:
    """Enregistre et sélectionne des providers par identifiant explicite."""

    def __init__(self) -> None:
        self._providers: dict[str, BaseLLMProvider] = {}

    def register(self, provider: BaseLLMProvider) -> None:
        provider_id = provider.provider_id
        if not isinstance(provider_id, str) or not provider_id.strip():
            raise ValueError("provider.provider_id doit être une chaîne non vide.")
        if provider_id in self._providers:
            raise DuplicateProviderError(f"Provider '{provider_id}' is already registered.")
        self._providers[provider_id] = provider

    def get(self, provider_id: str) -> BaseLLMProvider:
        try:
            return self._providers[provider_id]
        except KeyError as exc:
            raise UnknownProviderError(f"Provider '{provider_id}' is not registered.") from exc

    def provider_ids(self) -> tuple[str, ...]:
        """IDs enregistrés, dans leur ordre d'enregistrement."""
        return tuple(self._providers)
