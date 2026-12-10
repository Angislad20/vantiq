"""Compare current Ollama context serialization with explicit empty allow-lists.

This is an opt-in local experiment. It uses only VANTIQ's synthetic benchmark
fixtures, writes only aggregate/reference diagnostics, and never stores prompt
or generation text.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_generation.contracts import ProviderConfig, ProviderRequest  # noqa: E402
from financial_generation.ollama_provider import (  # noqa: E402
    OllamaProvider,
    OllamaSettings,
)
from financial_generation.prompt_manager import PromptManager  # noqa: E402
from scripts.diagnose_ollama_references import (  # noqa: E402
    DEFAULT_BASE_URL,
    DEFAULT_MODEL_ID,
    REFERENCE_FIELDS,
    _build_scenario_context,
    _model_is_installed_locally,
    classify_payload,
    load_target_scenarios,
    validate_loopback_base_url,
)

DEFAULT_REPORT = ROOT / "data/reports/explicit-allowlist-experiment.md"
DEFAULT_TIMEOUT = 180.0
DEFAULT_NUM_CTX = 3072
MAX_RESPONSE_BYTES = 2_000_000
ALLOWLIST_PAYLOAD_FIELDS = (
    "authorized_evidence",
    "authorized_values",
    "metric_reference_ids",
    "missing_information_ids",
    "contradiction_ids",
)

EXPLICIT_ALLOWLISTS_INSTRUCTION_FR = """Règles additionnelles de références pour cette expérience :
- Utilise uniquement les IDs autorisés dans le champ correspondant.
- Si une allow-list est vide, retourne une liste vide pour le champ correspondant;
  pour le champ scalaire `metric_reference_id`, retourne `null`.
- N'invente, ne déduis, ne reconstruis et ne déplace jamais un ID d'un champ vers un autre.
- N'utilise jamais un ID de preuve dans `uncertainties`, sauf s'il figure explicitement dans `missing_information_ids`.
"""
EXPLICIT_ALLOWLISTS_INSTRUCTION_EN = """Additional reference rules for this experiment:
- Use only IDs authorized for the corresponding field.
- If an allow-list is empty, return an empty array for the corresponding list field;
  for scalar `metric_reference_id`, return `null`.
- Never invent, infer, reconstruct, or move an ID from one field to another.
- Never use an evidence ID in `uncertainties` unless it is explicitly present in `missing_information_ids`.
"""


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):  # noqa: ANN001
        return None


_LOCAL_OPENER = build_opener(ProxyHandler({}), _NoRedirectHandler())


@dataclass(frozen=True)
class VariantResult:
    scenario_id: str
    repetition: int
    variant: str
    status: str
    error_category: str
    http_status: int | None
    response_received: bool
    duration_ms: float | None
    ollama_total_duration_ms: float | None
    ollama_generation_duration_ms: float | None
    structural_valid: bool
    allowlist_valid: bool
    context_validation_valid: bool
    unknown_by_field: dict[str, int]
    wrong_field_by_field: dict[str, int]
    malformed_by_field: dict[str, int]
    value_reference_missing: int
    metric_reference_not_authorized: int
    required_field_missing: int
    field_type_incorrect: int
    structurally_invalid_claims: int


def serialize_variant_payload(
    provider: OllamaProvider,
    request: ProviderRequest,
    *,
    variant: str,
) -> dict[str, Any]:
    """Build A from production serialization or B with empty ID lists retained."""
    payload = provider._request_payload(request)
    if variant == "A":
        return payload
    if variant != "B":
        raise ValueError("variant must be A or B")

    messages = payload["messages"]
    system_message = messages[0]
    user_message = messages[1]
    system_text = system_message["content"]
    instruction = (
        EXPLICIT_ALLOWLISTS_INSTRUCTION_FR
        if request.context.response_language == "fr"
        else EXPLICIT_ALLOWLISTS_INSTRUCTION_EN
    )
    system_message["content"] = system_text.rstrip() + "\n\n" + instruction.strip()

    user_context = json.loads(user_message["content"])
    for field_name in ALLOWLIST_PAYLOAD_FIELDS:
        user_context.setdefault(field_name, [])
    user_message["content"] = json.dumps(
        user_context,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return payload


def _post_local_chat(
    base_url: str,
    payload: dict[str, Any],
    timeout: float,
) -> tuple[int | None, bytes, float, bool, str]:
    request = Request(
        f"{base_url}/api/chat",
        data=json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    started = time.perf_counter()
    try:
        with _LOCAL_OPENER.open(request, timeout=timeout) as response:
            status = int(response.status)
            body = response.read(MAX_RESPONSE_BYTES + 1)
            return status, body, (time.perf_counter() - started) * 1000, True, ""
    except HTTPError as exc:
        status = int(exc.code)
        exc.close()
        return status, b"", (time.perf_counter() - started) * 1000, True, "http_error"
    except (TimeoutError, URLError, ConnectionError, OSError):
        return None, b"", (time.perf_counter() - started) * 1000, False, "transport_error"


def _analyze_response(
    scenario: dict[str, Any],
    context,
    *,
    variant: str,
    repetition: int,
    http_status: int | None,
    body: bytes,
    duration_ms: float,
    response_received: bool,
    transport_error: str,
    model_id: str,
) -> VariantResult:
    if transport_error:
        return _error_result(
            scenario,
            variant,
            repetition,
            transport_error,
            http_status,
            duration_ms,
            response_received,
        )
    if http_status is None or not 200 <= http_status < 300:
        return _error_result(
            scenario,
            variant,
            repetition,
            "http_error",
            http_status,
            duration_ms,
            response_received,
        )
    if len(body) > MAX_RESPONSE_BYTES:
        return _error_result(
            scenario,
            variant,
            repetition,
            "response_too_large",
            http_status,
            duration_ms,
            True,
        )
    try:
        envelope = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _error_result(scenario, variant, repetition, "response_envelope_invalid", http_status, duration_ms, True)
    if not isinstance(envelope, dict):
        return _error_result(scenario, variant, repetition, "response_envelope_invalid", http_status, duration_ms, True)
    if envelope.get("done") is not True:
        return _error_result(scenario, variant, repetition, "generation_incomplete", http_status, duration_ms, True)
    if envelope.get("model") != model_id:
        return _error_result(scenario, variant, repetition, "model_identity_mismatch", http_status, duration_ms, True)
    message = envelope.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("content"), str):
        return _error_result(scenario, variant, repetition, "assistant_content_missing", http_status, duration_ms, True)
    try:
        generated_payload = json.loads(message["content"])
    except json.JSONDecodeError:
        return _error_result(scenario, variant, repetition, "draft_json_invalid", http_status, duration_ms, True)

    classification = classify_payload(context, generated_payload)
    allowlist_valid = (
        classification.structural_valid
        and classification.malformed_count == 0
        and classification.unknown_count == 0
        and classification.wrong_field_count == 0
        and classification.metric_not_authorized_count == 0
        and classification.value_missing_count == 0
    )
    total_duration = envelope.get("total_duration")
    eval_duration = envelope.get("eval_duration")
    generation_ms = (
        eval_duration / 1_000_000
        if isinstance(eval_duration, int) and not isinstance(eval_duration, bool) and eval_duration > 0
        else None
    )
    unknown_by_field = {
        field_name: counts.get("id_not_in_allowlist", 0)
        for field_name, counts in classification.errors_by_field.items()
        if counts.get("id_not_in_allowlist", 0)
    }
    wrong_field_by_field = {
        field_name: counts.get("id_valid_wrong_field", 0)
        for field_name, counts in classification.errors_by_field.items()
        if counts.get("id_valid_wrong_field", 0)
    }
    malformed_by_field = {
        field_name: counts.get("id_malformed", 0)
        for field_name, counts in classification.errors_by_field.items()
        if counts.get("id_malformed", 0)
    }
    return VariantResult(
        scenario_id=scenario["id"],
        repetition=repetition,
        variant=variant,
        status="ANALYZED",
        error_category="",
        http_status=http_status,
        response_received=True,
        duration_ms=duration_ms,
        ollama_total_duration_ms=(
            total_duration / 1_000_000
            if isinstance(total_duration, int) and not isinstance(total_duration, bool) and total_duration > 0
            else None
        ),
        ollama_generation_duration_ms=generation_ms,
        structural_valid=classification.structural_valid,
        allowlist_valid=allowlist_valid,
        context_validation_valid=classification.context_valid,
        unknown_by_field=unknown_by_field,
        wrong_field_by_field=wrong_field_by_field,
        malformed_by_field=malformed_by_field,
        value_reference_missing=classification.value_missing_count,
        metric_reference_not_authorized=classification.metric_not_authorized_count,
        required_field_missing=classification.required_missing_count,
        field_type_incorrect=classification.type_incorrect_count,
        structurally_invalid_claims=classification.invalid_claim_count,
    )


def _error_result(
    scenario: dict[str, Any],
    variant: str,
    repetition: int,
    category: str,
    http_status: int | None,
    duration_ms: float,
    response_received: bool,
) -> VariantResult:
    return VariantResult(
        scenario_id=scenario["id"],
        repetition=repetition,
        variant=variant,
        status="ERROR",
        error_category=category,
        http_status=http_status,
        response_received=response_received,
        duration_ms=duration_ms,
        ollama_total_duration_ms=None,
        ollama_generation_duration_ms=None,
        structural_valid=False,
        allowlist_valid=False,
        context_validation_valid=False,
        unknown_by_field={},
        wrong_field_by_field={},
        malformed_by_field={},
        value_reference_missing=0,
        metric_reference_not_authorized=0,
        required_field_missing=0,
        field_type_incorrect=0,
        structurally_invalid_claims=0,
    )


def run_experiment(
    *,
    base_url: str,
    model_id: str,
    timeout: float,
    num_ctx: int,
    report_path: Path,
    repetitions: int = 1,
) -> list[VariantResult]:
    safe_base_url = validate_loopback_base_url(base_url)
    if model_id != DEFAULT_MODEL_ID:
        raise ValueError(f"This experiment is limited to the installed local model {DEFAULT_MODEL_ID}.")
    if not _model_is_installed_locally(safe_base_url, model_id, timeout):
        raise RuntimeError("Le modèle demandé n'est pas installé localement; aucun téléchargement n'a été effectué.")

    settings = OllamaSettings(base_url=safe_base_url, num_ctx=num_ctx)
    provider = OllamaProvider(settings)
    prompt_manager = PromptManager()
    scenarios = load_target_scenarios()
    built_contexts = {
        scenario["id"]: _build_scenario_context(scenario)
        for scenario in scenarios
    }
    if any(not built.budget_report.budget_respected for built in built_contexts.values()):
        raise RuntimeError("Au moins un contexte synthétique dépasse le budget; aucun benchmark n'a été envoyé.")

    results: list[VariantResult] = []
    for repetition in range(1, repetitions + 1):
        for scenario_index, scenario in enumerate(scenarios):
            built = built_contexts[scenario["id"]]
            context = built.context
            prompt = prompt_manager.for_context(context)
            config = ProviderConfig(
                provider_id="ollama",
                model_id=model_id,
                temperature=0.0,
                max_output_tokens=settings.num_predict,
                timeout_seconds=timeout,
                max_retries=0,
            )
            request = ProviderRequest(
                request_id=context.request_id,
                system_instructions=prompt.system_instructions,
                context=context,
                config=config,
            )
            variant_order = ("A", "B") if scenario_index % 2 == 0 else ("B", "A")
            for variant in variant_order:
                payload = serialize_variant_payload(provider, request, variant=variant)
                body_size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
                max_input_bytes = (settings.num_ctx - settings.num_predict) * 3
                if settings.num_predict >= settings.num_ctx or body_size > max_input_bytes:
                    results.append(
                        _error_result(
                            scenario,
                            variant,
                            repetition,
                            "context_exceeds_configured_window",
                            None,
                            0.0,
                            False,
                        )
                    )
                    continue
                status, response_body, duration_ms, received, error = _post_local_chat(
                    safe_base_url,
                    payload,
                    timeout,
                )
                results.append(
                    _analyze_response(
                        scenario,
                        context,
                        variant=variant,
                        repetition=repetition,
                        http_status=status,
                        body=response_body,
                        duration_ms=duration_ms,
                        response_received=received,
                        transport_error=error,
                        model_id=model_id,
                    )
                )

    report = render_report(
        results,
        model_id=model_id,
        repetitions=repetitions,
        num_ctx=settings.num_ctx,
        num_predict=settings.num_predict,
        num_batch=settings.num_batch,
        timeout=timeout,
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")
    return results


def summarize_variant(results: list[VariantResult], variant: str) -> dict[str, Any]:
    rows = [result for result in results if result.variant == variant]
    successful_http = [
        result.duration_ms
        for result in rows
        if result.http_status is not None
        and 200 <= result.http_status < 300
        and result.response_received
        and result.duration_ms is not None
        and result.duration_ms > 0
    ]
    ollama_total_durations = [
        result.ollama_total_duration_ms
        for result in rows
        if result.ollama_total_duration_ms is not None and result.ollama_total_duration_ms > 0
    ]
    ollama_generation_durations = [
        result.ollama_generation_duration_ms
        for result in rows
        if result.ollama_generation_duration_ms is not None and result.ollama_generation_duration_ms > 0
    ]
    unknown_by_field: dict[str, int] = {}
    wrong_by_field: dict[str, int] = {}
    malformed_by_field: dict[str, int] = {}
    for result in rows:
        for field_name, count in result.unknown_by_field.items():
            unknown_by_field[field_name] = unknown_by_field.get(field_name, 0) + count
        for field_name, count in result.wrong_field_by_field.items():
            wrong_by_field[field_name] = wrong_by_field.get(field_name, 0) + count
        for field_name, count in result.malformed_by_field.items():
            malformed_by_field[field_name] = malformed_by_field.get(field_name, 0) + count
    attempted = len(rows)
    return {
        "attempted_scenarios": attempted,
        "responses_received": sum(result.response_received for result in rows),
        "structurally_valid_drafts": sum(result.structural_valid for result in rows),
        "allowlist_accepted_drafts": sum(result.allowlist_valid for result in rows),
        "context_validation_accepted_drafts": sum(result.context_validation_valid for result in rows),
        "unknown_ids_by_field": dict(sorted(unknown_by_field.items())),
        "unknown_ids_total": sum(unknown_by_field.values()),
        "wrong_field_ids_by_field": dict(sorted(wrong_by_field.items())),
        "wrong_field_ids_total": sum(wrong_by_field.values()),
        "malformed_ids_by_field": dict(sorted(malformed_by_field.items())),
        "malformed_ids_total": sum(malformed_by_field.values()),
        "missing_value_references": sum(result.value_reference_missing for result in rows),
        "unauthorized_metric_references": sum(result.metric_reference_not_authorized for result in rows),
        "required_fields_missing": sum(result.required_field_missing for result in rows),
        "field_types_incorrect": sum(result.field_type_incorrect for result in rows),
        "structurally_invalid_claims": sum(result.structurally_invalid_claims for result in rows),
        "allowlist_success_rate": sum(result.allowlist_valid for result in rows) / attempted if attempted else None,
        "mean_http_wall_ms": round(sum(successful_http) / len(successful_http), 2) if successful_http else None,
        "mean_ollama_total_duration_ms": (
            round(sum(ollama_total_durations) / len(ollama_total_durations), 2)
            if ollama_total_durations
            else None
        ),
        "mean_ollama_generation_duration_ms": (
            round(sum(ollama_generation_durations) / len(ollama_generation_durations), 2)
            if ollama_generation_durations
            else None
        ),
        "successful_http_latency_samples": len(successful_http),
        "ollama_total_duration_samples": len(ollama_total_durations),
        "ollama_generation_duration_samples": len(ollama_generation_durations),
        "error_categories": _count_errors(rows),
    }


def _count_errors(rows: list[VariantResult]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for result in rows:
        if result.error_category:
            counts[result.error_category] = counts.get(result.error_category, 0) + 1
    return dict(sorted(counts.items()))


def render_report(
    results: list[VariantResult],
    *,
    model_id: str,
    repetitions: int,
    num_ctx: int = DEFAULT_NUM_CTX,
    num_predict: int = 256,
    num_batch: int = 128,
    timeout: float = DEFAULT_TIMEOUT,
) -> str:
    summaries = {variant: summarize_variant(results, variant) for variant in ("A", "B")}
    scenario_ids = tuple(dict.fromkeys(result.scenario_id for result in results))
    lines = [
        "# VANTIQ Phase 5.4.4 — sérialisation explicite des allow-lists vides",
        "",
        f"Date UTC : `{datetime.now(UTC).isoformat(timespec='seconds')}`",
        f"Modèle local : `{model_id}`",
        f"Paramètres partagés : `temperature=0`, `num_ctx={num_ctx}`, `num_predict={num_predict}`, "
        f"`num_batch={num_batch}`, `timeout={timeout:.0f}s`",
        f"Répétitions configurées : `{repetitions}`",
        f"Scénarios synthétiques ciblés : `{len(scenario_ids)}` ({', '.join(scenario_ids)})",
        "Aucun prompt complet, texte de génération, extrait documentaire ni montant n'est conservé.",
        "",
        "## Variantes",
        "",
        "- **A — actuelle :** sérialisation `_context_payload()` existante et prompt versionné inchangé.",
        "- **B — expérimentale :** même contexte, avec champs d'allow-list vides explicitement transmis "
        "(`authorized_evidence`, `authorized_values`, `metric_reference_ids`, `missing_information_ids`, "
        "`contradiction_ids`) et instruction bilingue additionnelle ciblant les IDs. Aucun composant de production "
        "n'est modifié.",
        "",
        "Les deux requêtes sont appariées scénario par scénario, avec le même modèle, le même schéma JSON, "
        "`temperature=0`, `num_ctx`, `num_predict`, `num_batch` et timeout. L'ordre A/B alterne selon le scénario "
        "pour équilibrer lequel est appelé en premier. B change simultanément "
        "la sérialisation des allow-lists vides et l'instruction ciblée; l'effet de ces deux changements n'est donc "
        "pas isolé séparément.",
        "",
        "## Comparaison agrégée réellement exécutée",
        "",
        "| Mesure | A — actuelle | B — allow-lists explicites |",
        "|---|---:|---:|",
    ]
    metric_labels = (
        ("attempted_scenarios", "Scénarios/appels tentés"),
        ("responses_received", "Réponses reçues"),
        ("structurally_valid_drafts", "Drafts structurellement valides"),
        ("allowlist_accepted_drafts", "Drafts acceptés par les allow-lists"),
        ("unknown_ids_total", "IDs inconnus"),
        ("wrong_field_ids_total", "IDs connus dans le mauvais champ"),
        ("malformed_ids_total", "IDs mal formés"),
        ("missing_value_references", "Références de valeurs inexistantes"),
        ("unauthorized_metric_references", "Références métriques non autorisées"),
        ("required_fields_missing", "Champs obligatoires manquants"),
        ("field_types_incorrect", "Types de champs incorrects"),
        ("structurally_invalid_claims", "Claims structurellement invalides"),
        ("allowlist_success_rate", "Taux d'acceptation allow-list"),
        ("mean_http_wall_ms", "Durée HTTP murale moyenne (ms)"),
        ("mean_ollama_generation_duration_ms", "Durée de génération Ollama moyenne (`eval_duration`, ms)"),
        ("mean_ollama_total_duration_ms", "Durée totale Ollama moyenne (`total_duration`, ms)"),
    )
    for key, label in metric_labels:
        a_value = summaries["A"][key]
        b_value = summaries["B"][key]
        if key == "allowlist_success_rate":
            a_value = _format_rate(a_value)
            b_value = _format_rate(b_value)
        lines.append(
            f"| {label} | {a_value if a_value is not None else '—'} | "
            f"{b_value if b_value is not None else '—'} |"
        )

    lines.extend(
        [
            "",
            "### Erreurs de requête et de réponse",
            "",
            "| Variante | Catégorie | Nombre |",
            "|---|---|---:|",
        ]
    )
    for variant in ("A", "B"):
        for category, count in summaries[variant]["error_categories"].items():
            lines.append(f"| {variant} | `{category}` | {count} |")
    if not any(summaries[variant]["error_categories"] for variant in ("A", "B")):
        lines.extend(["| A | aucune | 0 |", "| B | aucune | 0 |"])

    lines.extend(
        [
            "",
            "### Erreurs par champ",
            "",
            "| Variante | Champ | IDs inconnus | Mauvais champ | Mal formés |",
            "|---|---|---:|---:|---:|",
        ]
    )
    for variant in ("A", "B"):
        unknown = summaries[variant]["unknown_ids_by_field"]
        wrong = summaries[variant]["wrong_field_ids_by_field"]
        malformed = summaries[variant]["malformed_ids_by_field"]
        fields = sorted(set(unknown) | set(wrong) | set(malformed) | set(REFERENCE_FIELDS))
        for field_name in fields:
            lines.append(
                f"| {variant} | `{field_name}` | {unknown.get(field_name, 0)} | "
                f"{wrong.get(field_name, 0)} | {malformed.get(field_name, 0)} |"
            )

    lines.extend(
        [
            "",
            "## Résultat apparié par scénario",
            "",
            "| Scénario | Rép. | A statut | A structure | A allow-list | A IDs inconnus | "
            "B statut | B structure | B allow-list | B IDs inconnus |",
            "|---|---:|---|---|---|---:|---|---|---|---:|",
        ]
    )
    by_key = {(item.scenario_id, item.repetition, item.variant): item for item in results}
    for repetition in range(1, repetitions + 1):
        for scenario_id in scenario_ids:
            a = by_key.get((scenario_id, repetition, "A"))
            b = by_key.get((scenario_id, repetition, "B"))
            lines.append(
                f"| `{scenario_id}` | {repetition} | {_status(a)} | {_yes_no(a.structural_valid) if a else '—'} | "
                f"{_yes_no(a.allowlist_valid) if a else '—'} | {_unknown_total(a)} | {_status(b)} | "
                f"{_yes_no(b.structural_valid) if b else '—'} | {_yes_no(b.allowlist_valid) if b else '—'} | "
                f"{_unknown_total(b)} |"
            )

    lines.extend(
        [
            "",
            "## Interprétation",
            "",
            "Les taux affichés décrivent uniquement ces scénarios synthétiques, ces répétitions et cette exécution "
            "locale. Ils ne constituent pas une estimation statistiquement représentative de la fiabilité générale "
            "de Qwen.",
            "",
            "Une différence A/B peut être rapportée comme observation de cet essai apparié. Elle ne permet pas "
            "d'attribuer séparément l'effet à la sérialisation vide ou à l'instruction additionnelle, car B combine "
            "les deux. Une amélioration générale ne doit pas être conclue si les erreurs ne baissent pas de façon "
            "cohérente à travers les scénarios et répétitions.",
            "",
            "Les durées murales comprennent l'appel HTTP local et l'inférence. `eval_duration` mesure le temps de "
            "génération renvoyé par Ollama; `total_duration` couvre la durée Ollama totale. Les valeurs absentes, "
            "nulles ou négatives sont exclues des moyennes, de même que les réponses HTTP en erreur.",
            "",
            "Aucun ID n'a été normalisé, remplacé ou autorisé automatiquement. Le script n'utilise pas les validateurs "
            "pour assouplir les décisions : il mesure leur résultat avec les règles existantes.",
            "",
            "## Limites et conclusion",
            "",
            "Le test ne valide pas la justesse sémantique des claims, la qualité financière, ni la fidélité à des "
            "documents réels. Les fixtures sont synthétiques uniquement. Aucun résultat simulé n'est mélangé aux "
            "résultats réels; les tests simulés sont vérifiés séparément dans la suite hors ligne.",
            "",
            "La variante B reste expérimentale. Ce rapport ne modifie et ne recommande pas l'activation automatique "
            "de B dans le comportement de production.",
            "",
        ]
    )
    return "\n".join(lines)


def _format_rate(value: object) -> str:
    return "—" if not isinstance(value, (int, float)) else f"{value:.1%}"


def _yes_no(value: bool) -> str:
    return "oui" if value else "non"


def _status(result: VariantResult | None) -> str:
    if result is None:
        return "—"
    if result.error_category:
        return f"{result.status}:{result.error_category}"
    return result.status


def _unknown_total(result: VariantResult | None) -> int | str:
    return sum(result.unknown_by_field.values()) if result is not None else "—"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.environ.get("VANTIQ_OLLAMA_BASE_URL", DEFAULT_BASE_URL),
        help="URL loopback du serveur Ollama.",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL_ID,
        help="Modèle local déjà installé; aucun téléchargement n'est effectué.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=float(os.environ.get("VANTIQ_OLLAMA_TIMEOUT", str(DEFAULT_TIMEOUT))),
        help="Timeout par requête locale, en secondes.",
    )
    parser.add_argument(
        "--num-ctx",
        type=int,
        default=int(os.environ.get("VANTIQ_OLLAMA_NUM_CTX", str(DEFAULT_NUM_CTX))),
        help="Fenêtre de contexte partagée entre A et B (défaut: 3072).",
    )
    parser.add_argument(
        "--repetitions",
        type=int,
        default=1,
        help="Nombre de répétitions appariées (chaque scénario A puis B).",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT, help="Rapport Markdown comparatif.")
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout doit être fini et positif")
    if not 1 <= args.repetitions <= 5:
        parser.error("--repetitions doit être compris entre 1 et 5")
    try:
        results = run_experiment(
            base_url=args.base_url,
            model_id=args.model,
            timeout=args.timeout,
            num_ctx=args.num_ctx,
            report_path=args.output,
            repetitions=args.repetitions,
        )
    except (RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    a = summarize_variant(results, "A")
    b = summarize_variant(results, "B")
    print(f"Rapport écrit : {args.output}")
    print(f"Scénarios appariés : {a['attempted_scenarios']} A / {b['attempted_scenarios']} B")
    print(
        "Drafts acceptés par les allow-lists : "
        f"A {a['allowlist_accepted_drafts']} / B {b['allowlist_accepted_drafts']}"
    )
    print(f"IDs inconnus : A {a['unknown_ids_total']} / B {b['unknown_ids_total']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
