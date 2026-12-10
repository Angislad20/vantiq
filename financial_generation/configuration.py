"""Explicit environment configuration for FakeProvider and local Ollama."""

from __future__ import annotations

import math
import os
from collections.abc import Mapping

from financial_generation.contracts import CONTRACT_VERSION, ProviderConfig
from financial_generation.fake_provider import FakeProvider
from financial_generation.ollama_provider import OllamaProvider, OllamaSettings
from financial_generation.registry import ProviderRegistry, UnknownProviderError


def configure_provider_registry_from_env(
    registry: ProviderRegistry,
    *,
    environ: Mapping[str, str] | None = None,
) -> ProviderConfig:
    """Register/select the configured provider; FakeProvider is the default.

    Ollama is created only when ``VANTIQ_LLM_PROVIDER=ollama`` is explicitly
    set. A model name must also be supplied; this function never downloads or
    probes a model.
    """
    values = os.environ if environ is None else environ
    provider_id = values.get("VANTIQ_LLM_PROVIDER", "fake").strip().lower()
    if provider_id == "fake":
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

    if provider_id != "ollama":
        raise ValueError("VANTIQ_LLM_PROVIDER doit valoir 'fake' ou 'ollama'.")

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
