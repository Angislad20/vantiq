"""Configure the default provider or select a provider registered by the application."""

from __future__ import annotations

import math
import os
from collections.abc import Callable, Mapping

from financial_generation.anthropic_provider import AnthropicProvider, AnthropicSettings
from financial_generation.contracts import CONTRACT_VERSION, ProviderConfig
from financial_generation.deterministic_provider import DeterministicProvider
from financial_generation.fake_provider import FakeProvider
from financial_generation.ollama_provider import OllamaProvider, OllamaSettings
from financial_generation.openai_provider import OpenAIProvider, OpenAISettings
from financial_generation.provider import BaseLLMProvider
from financial_generation.registry import ProviderRegistry, UnknownProviderError

ProviderBuilder = Callable[[ProviderRegistry, Mapping[str, str]], ProviderConfig]


def _configure_fake(registry: ProviderRegistry, values: Mapping[str, str]) -> ProviderConfig:
    del values
    try:
        provider = registry.get("fake")
    except UnknownProviderError:
        provider = FakeProvider()
        registry.register(provider)
    if not isinstance(provider, FakeProvider):
        raise ValueError("L'identifiant 'fake' doit désigner FakeProvider.")
    return ProviderConfig(
        provider_id="fake",
        model_id="fake-deterministic-v1",
        contract_version=CONTRACT_VERSION,
    )


def _configure_deterministic(registry: ProviderRegistry, values: Mapping[str, str]) -> ProviderConfig:
    model_id = values.get("VANTIQ_DETERMINISTIC_MODEL", "vantiq-deterministic-synthesis-v1").strip()
    if not model_id:
        model_id = "vantiq-deterministic-synthesis-v1"
    try:
        provider = registry.get("deterministic")
    except UnknownProviderError:
        provider = DeterministicProvider(model_id=model_id)
        registry.register(provider)
    if not isinstance(provider, DeterministicProvider):
        raise ValueError("L'identifiant 'deterministic' doit désigner DeterministicProvider.")
    return ProviderConfig(
        provider_id="deterministic",
        model_id=model_id,
        temperature=0.0,
        max_output_tokens=1024,
        timeout_seconds=10.0,
        max_retries=0,
        contract_version=CONTRACT_VERSION,
    )


def _configure_ollama(registry: ProviderRegistry, values: Mapping[str, str]) -> ProviderConfig:
    model_id = values.get("VANTIQ_OLLAMA_MODEL", "").strip()
    if not model_id:
        raise ValueError("VANTIQ_OLLAMA_MODEL est requis lorsque Ollama est explicitement sélectionné.")
    settings = OllamaSettings(
        base_url=values.get("VANTIQ_OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        num_ctx=_env_int(values, "VANTIQ_OLLAMA_NUM_CTX", 2560),
        num_predict=_env_int(values, "VANTIQ_OLLAMA_NUM_PREDICT", 256),
        num_batch=_env_int(values, "VANTIQ_OLLAMA_NUM_BATCH", 128),
    )
    try:
        provider = registry.get("ollama")
    except UnknownProviderError:
        provider = OllamaProvider(settings)
        registry.register(provider)
    if not isinstance(provider, OllamaProvider):
        raise ValueError("L'identifiant 'ollama' doit désigner OllamaProvider.")
    if provider.settings != settings:
        raise ValueError("Le OllamaProvider déjà enregistré ne correspond pas aux paramètres d'environnement.")
    timeout = _env_float(values, "VANTIQ_OLLAMA_TIMEOUT", 60.0)
    temperature = _env_float(values, "VANTIQ_OLLAMA_TEMPERATURE", 0.0)
    return ProviderConfig(
        provider_id="ollama",
        model_id=model_id,
        temperature=temperature,
        max_output_tokens=settings.num_predict,
        timeout_seconds=timeout,
        max_retries=0,
        contract_version=CONTRACT_VERSION,
    )


def _configure_openai(registry: ProviderRegistry, values: Mapping[str, str]) -> ProviderConfig:
    api_key = values.get("OPENAI_API_KEY", "").strip()
    model_id = values.get("VANTIQ_OPENAI_MODEL", "gpt-5.4-mini").strip()
    settings = OpenAISettings(
        api_key=api_key,
        reasoning_effort=values.get("VANTIQ_OPENAI_REASONING_EFFORT", "low").strip().lower(),
        timeout_seconds=_env_float(values, "VANTIQ_OPENAI_TIMEOUT", 60.0),
        max_output_tokens=_env_int(values, "VANTIQ_OPENAI_MAX_OUTPUT_TOKENS", 768),
        output_verbosity=values.get("VANTIQ_OPENAI_OUTPUT_VERBOSITY", "low").strip().lower(),
    )
    try:
        provider = registry.get("openai")
    except UnknownProviderError:
        provider = OpenAIProvider(settings)
        registry.register(provider)
    if not isinstance(provider, OpenAIProvider):
        raise ValueError("L'identifiant 'openai' doit désigner OpenAIProvider.")
    if provider.settings != settings:
        raise ValueError("OpenAIProvider déjà enregistré avec une configuration différente.")
    return ProviderConfig(
        provider_id="openai",
        model_id=model_id,
        temperature=0.0,
        max_output_tokens=settings.max_output_tokens,
        timeout_seconds=settings.timeout_seconds,
        max_retries=0,
        contract_version=CONTRACT_VERSION,
    )


def _configure_anthropic(registry: ProviderRegistry, values: Mapping[str, str]) -> ProviderConfig:
    api_key = values.get("ANTHROPIC_API_KEY", "").strip()
    model_id = values.get("VANTIQ_ANTHROPIC_MODEL", "claude-sonnet-4-20250514").strip()
    if not model_id:
        raise ValueError("VANTIQ_ANTHROPIC_MODEL doit être non vide lorsque Anthropic est sélectionné.")
    settings = AnthropicSettings(
        api_key=api_key,
        timeout_seconds=_env_float(values, "VANTIQ_ANTHROPIC_TIMEOUT", 60.0),
        max_output_tokens=_env_int(values, "VANTIQ_ANTHROPIC_MAX_OUTPUT_TOKENS", 1024),
        anthropic_version=values.get("VANTIQ_ANTHROPIC_VERSION", "2023-06-01").strip() or "2023-06-01",
    )
    try:
        provider = registry.get("anthropic")
    except UnknownProviderError:
        provider = AnthropicProvider(settings)
        registry.register(provider)
    if not isinstance(provider, AnthropicProvider):
        raise ValueError("L'identifiant 'anthropic' doit désigner AnthropicProvider.")
    if provider.settings != settings:
        raise ValueError("AnthropicProvider déjà enregistré avec une configuration différente.")
    return ProviderConfig(
        provider_id="anthropic",
        model_id=model_id,
        temperature=0.0,
        max_output_tokens=settings.max_output_tokens,
        timeout_seconds=settings.timeout_seconds,
        max_retries=0,
        contract_version=CONTRACT_VERSION,
    )


_BUILTIN_BUILDERS: dict[str, ProviderBuilder] = {
    "fake": _configure_fake,
    "deterministic": _configure_deterministic,
    "ollama": _configure_ollama,
    "openai": _configure_openai,
    "anthropic": _configure_anthropic,
}


def list_supported_providers() -> tuple[str, ...]:
    """Return built-in provider identifiers selectable via VANTIQ_LLM_PROVIDER."""
    return tuple(_BUILTIN_BUILDERS)


def configure_provider_registry_from_env(
    registry: ProviderRegistry,
    *,
    environ: Mapping[str, str] | None = None,
) -> ProviderConfig:
    """Register or select a provider; FakeProvider remains the default.

    Built-in providers (``fake``, ``deterministic``, ``ollama``, ``openai``,
    ``anthropic``) are constructed lazily via ``_BUILTIN_BUILDERS`` only when
    explicitly selected. API keys stay in the environment and are never copied
    into ``ProviderConfig``. Custom providers can also be registered by the
    application and selected by identifier.
    """
    values = os.environ if environ is None else environ
    provider_id = values.get("VANTIQ_LLM_PROVIDER", "fake").strip().lower()
    builder = _BUILTIN_BUILDERS.get(provider_id)
    if builder is not None:
        return builder(registry, values)

    try:
        provider = registry.get(provider_id)
    except UnknownProviderError as exc:
        message = f"Le provider '{provider_id}' doit être enregistré par l'application avant sélection."
        raise ValueError(message) from exc
    if not isinstance(provider, BaseLLMProvider):
        raise TypeError(f"Le provider '{provider_id}' ne respecte pas BaseLLMProvider.")

    model_id = values.get("VANTIQ_LLM_MODEL", "").strip()
    if not model_id:
        raise ValueError("VANTIQ_LLM_MODEL est requis pour un provider enregistré par l'application.")
    return ProviderConfig(
        provider_id=provider_id,
        model_id=model_id,
        temperature=_env_float(values, "VANTIQ_LLM_TEMPERATURE", 0.0),
        max_output_tokens=_env_int(values, "VANTIQ_LLM_MAX_OUTPUT_TOKENS", 512),
        timeout_seconds=_env_float(values, "VANTIQ_LLM_TIMEOUT", 30.0),
        max_retries=_env_int(values, "VANTIQ_LLM_MAX_RETRIES", 0),
        contract_version=CONTRACT_VERSION,
    )


def _env_int(values: Mapping[str, str], name: str, default: int) -> int:
    raw = values.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"{name} doit être un entier.") from None


def _env_float(values: Mapping[str, str], name: str, default: float) -> float:
    raw = values.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{name} doit être un nombre.") from None
    if not math.isfinite(value):
        raise ValueError(f"{name} doit être fini.")
    return value
