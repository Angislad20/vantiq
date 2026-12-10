"""Run the isolated four-cell Phase 5.4.5 Ollama reference experiment.

Only synthetic benchmark fixtures are sent to loopback Ollama. Prompts and raw
generations stay in memory; reports and resumable checkpoints contain only
scenario IDs, fixed diagnostic codes, counters, and durations.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_generation.contracts import ProviderConfig, ProviderRequest  # noqa: E402
from financial_generation.ollama_provider import OllamaProvider, OllamaSettings  # noqa: E402
from financial_generation.prompt_manager import PromptManager  # noqa: E402
from scripts.diagnose_ollama_references import (  # noqa: E402
    DEFAULT_BASE_URL,
    DEFAULT_MODEL_ID,
    _build_scenario_context,
    _model_is_installed_locally,
    classify_payload,
    load_target_scenarios,
    validate_loopback_base_url,
)

DEFAULT_REPORT = ROOT / "data/reports/reference-robustness-experiment.md"
DEFAULT_CHECKPOINT = Path("/tmp/vantiq_phase545_reference_factorial.json")
DEFAULT_TIMEOUT = 180.0
FIXED_NUM_CTX = 3072
FIXED_NUM_PREDICT = 256
FIXED_NUM_BATCH = 128
TEMPERATURE = 0.0
MAX_RESPONSE_BYTES = 2_000_000
CHECKPOINT_SCHEMA_VERSION = 1

VARIANTS = ("A", "B1", "B2", "B3")
EXPLICIT_PAYLOAD_FIELDS = (
    "authorized_evidence",
    "authorized_values",
    "metric_reference_ids",
    "missing_information_ids",
    "contradiction_ids",
)

STRICT_INSTRUCTION_FR = """Règles expérimentales de références :
- Utilise uniquement les IDs autorisés dans le champ correspondant.
- Si une allow-list est vide, retourne une liste vide pour le champ correspondant;
  pour le champ scalaire `metric_reference_id`, retourne `null`.
- N'invente, ne déduis, ne reconstruis et ne déplace jamais un ID d'un champ vers un autre.
- N'utilise jamais un ID de preuve dans `uncertainties`, sauf s'il figure explicitement dans `missing_information_ids`.
"""
STRICT_INSTRUCTION_EN = """Experimental reference rules:
- Use only IDs authorized for the corresponding field.
- If an allow-list is empty, return an empty array for the corresponding list field;
  for scalar `metric_reference_id`, return `null`.
- Never invent, infer, reconstruct, or move an ID from one field to another.
- Never use an evidence ID in `uncertainties` unless it is explicitly present in `missing_information_ids`.
"""

_SAFE_CODE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_:-]{0,95}$")
_STRUCTURAL_CODES = {
    "draft_required_field_missing",
    "draft_field_type_invalid",
    "reference_id_invalid",
    "claim_evidence_missing",
    "claim_type_invalid",
    "draft_structural_error",
}
_REFERENCE_CODE_PREFIXES = ("reference_id_invalid_",)
_REFERENCE_CODES = {
    "UNKNOWN_DRAFT_REFERENCE",
    "UNKNOWN_VALUE_REFERENCE",
    "VALUE_TOKEN_REFERENCE_MISMATCH",
    "UNAUTHORIZED_METRIC_REFERENCE",
    "METRIC_REFERENCE_WITHOUT_EVIDENCE",
}


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):  # noqa: ANN001
        return None


_LOCAL_OPENER = build_opener(ProxyHandler({}), _NoRedirectHandler())


@dataclass(frozen=True)
class TrialResult:
    scenario_id: str
    repetition: int
    variant: str
    status: str
    error_category: str
    http_status: int | None
    response_received: bool
    wall_duration_ms: float | None
    generation_duration_ms: float | None
    structural_valid: bool
    allowlist_accepted: bool
    context_validation_valid: bool
    output_validation_status: str
    unknown_by_field: dict[str, int]
    wrong_field_by_field: dict[str, int]
    malformed_by_field: dict[str, int]
    missing_value_references: int
    unauthorized_metric_references: int
    required_fields_missing: int
    field_types_incorrect: int
    structurally_invalid_claims: int
    reference_validation_codes: tuple[str, ...]
    business_validation_codes: tuple[str, ...]
    structural_validation_codes: tuple[str, ...]


def build_factorial_payload(
    provider: OllamaProvider,
    request: ProviderRequest,
    *,
    variant: str,
) -> dict[str, Any]:
    """Build one experimental cell while preserving the production A baseline."""
    if variant not in VARIANTS:
        raise ValueError("variant must be A, B1, B2, or B3")
    explicit_payload = variant in {"B1", "B3"}
    strict_prompt = variant in {"B2", "B3"}
    payload = provider._request_payload(request)
    messages = payload["messages"]

    if explicit_payload:
        user_message = messages[1]
        user_context = json.loads(user_message["content"])
        for field_name in EXPLICIT_PAYLOAD_FIELDS:
            user_context.setdefault(field_name, [])
        user_message["content"] = json.dumps(
            user_context,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

    if strict_prompt:
        system_message = messages[0]
        instruction = (
            STRICT_INSTRUCTION_FR
            if request.context.response_language == "fr"
            else STRICT_INSTRUCTION_EN
        )
        system_message["content"] = system_message["content"].rstrip() + "\n\n" + instruction.strip()
    return payload


def balanced_variant_order(scenario_index: int, repetition: int) -> tuple[str, ...]:
    """Return cyclically balanced positions for each factor cell."""
    shift = (scenario_index + repetition - 1) % len(VARIANTS)
    return VARIANTS[shift:] + VARIANTS[:shift]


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


def _safe_codes(codes: tuple[str, ...], *, structural: bool) -> tuple[str, ...]:
    selected = []
    for code in codes:
        if not isinstance(code, str) or _SAFE_CODE_RE.fullmatch(code) is None:
            continue
        is_structural = code in _STRUCTURAL_CODES
        if is_structural == structural:
            selected.append(code)
    return tuple(sorted(set(selected)))


def _reference_codes(codes: tuple[str, ...]) -> tuple[str, ...]:
    selected = []
    for code in codes:
        if not isinstance(code, str) or _SAFE_CODE_RE.fullmatch(code) is None:
            continue
        if code in _REFERENCE_CODES or code.startswith("reference_id_invalid_"):
            selected.append(code)
    return tuple(sorted(set(selected)))


def _business_codes(codes: tuple[str, ...]) -> tuple[str, ...]:
    selected = []
    for code in codes:
        if not isinstance(code, str) or _SAFE_CODE_RE.fullmatch(code) is None:
            continue
        is_structural = code in _STRUCTURAL_CODES
        is_reference = code in _REFERENCE_CODES
        if not is_structural and not is_reference and not code.startswith("reference_id_invalid_"):
            selected.append(code)
    return tuple(sorted(set(selected)))


def analyze_response(
    scenario: dict[str, Any],
    context,
    *,
    variant: str,
    repetition: int,
    http_status: int | None,
    body: bytes,
    wall_duration_ms: float,
    response_received: bool,
    transport_error: str,
    model_id: str,
) -> TrialResult:
    """Reduce a raw response in memory to safe diagnostics; retain no text or values."""
    if transport_error:
        return _error_result(
            scenario,
            variant,
            repetition,
            transport_error,
            http_status,
            wall_duration_ms,
            response_received,
        )
    if http_status is None or not 200 <= http_status < 300:
        return _error_result(
            scenario,
            variant,
            repetition,
            "http_error",
            http_status,
            wall_duration_ms,
            response_received,
        )
    if len(body) > MAX_RESPONSE_BYTES:
        return _error_result(scenario, variant, repetition, "response_too_large", http_status, wall_duration_ms, True)
    try:
        envelope = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _error_result(
            scenario,
            variant,
            repetition,
            "response_envelope_invalid",
            http_status,
            wall_duration_ms,
            True,
        )
    if not isinstance(envelope, dict):
        return _error_result(
            scenario,
            variant,
            repetition,
            "response_envelope_invalid",
            http_status,
            wall_duration_ms,
            True,
        )
    if envelope.get("done") is not True:
        return _error_result(
            scenario,
            variant,
            repetition,
            "generation_incomplete",
            http_status,
            wall_duration_ms,
            True,
        )
    if envelope.get("model") != model_id:
        return _error_result(
            scenario,
            variant,
            repetition,
            "model_identity_mismatch",
            http_status,
            wall_duration_ms,
            True,
        )
    message = envelope.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("content"), str):
        return _error_result(
            scenario,
            variant,
            repetition,
            "assistant_content_missing",
            http_status,
            wall_duration_ms,
            True,
        )
    try:
        generated_payload = json.loads(message["content"])
    except json.JSONDecodeError:
        return _error_result(scenario, variant, repetition, "draft_json_invalid", http_status, wall_duration_ms, True)

    classification = classify_payload(context, generated_payload)
    reference_error_count = (
        classification.malformed_count
        + classification.unknown_count
        + classification.wrong_field_count
        + classification.metric_not_authorized_count
        + classification.value_missing_count
    )
    eval_duration = envelope.get("eval_duration")
    generation_duration_ms = (
        eval_duration / 1_000_000
        if isinstance(eval_duration, int) and not isinstance(eval_duration, bool) and eval_duration > 0
        else None
    )
    unknown_by_field = {
        field: counts.get("id_not_in_allowlist", 0)
        for field, counts in classification.errors_by_field.items()
        if counts.get("id_not_in_allowlist", 0)
    }
    wrong_field_by_field = {
        field: counts.get("id_valid_wrong_field", 0)
        for field, counts in classification.errors_by_field.items()
        if counts.get("id_valid_wrong_field", 0)
    }
    malformed_by_field = {
        field: counts.get("id_malformed", 0)
        for field, counts in classification.errors_by_field.items()
        if counts.get("id_malformed", 0)
    }
    validation_codes = classification.validation_error_codes
    return TrialResult(
        scenario_id=scenario["id"],
        repetition=repetition,
        variant=variant,
        status="ANALYZED",
        error_category="",
        http_status=http_status,
        response_received=True,
        wall_duration_ms=wall_duration_ms,
        generation_duration_ms=generation_duration_ms,
        structural_valid=classification.structural_valid,
        allowlist_accepted=classification.structural_valid and reference_error_count == 0,
        context_validation_valid=classification.context_valid,
        output_validation_status=classification.output_status,
        unknown_by_field=unknown_by_field,
        wrong_field_by_field=wrong_field_by_field,
        malformed_by_field=malformed_by_field,
        missing_value_references=classification.value_missing_count,
        unauthorized_metric_references=classification.metric_not_authorized_count,
        required_fields_missing=classification.required_missing_count,
        field_types_incorrect=classification.type_incorrect_count,
        structurally_invalid_claims=classification.invalid_claim_count,
        reference_validation_codes=_reference_codes(validation_codes),
        business_validation_codes=_business_codes(validation_codes),
        structural_validation_codes=_safe_codes(validation_codes, structural=True),
    )


def _error_result(
    scenario: dict[str, Any],
    variant: str,
    repetition: int,
    category: str,
    http_status: int | None,
    duration_ms: float,
    response_received: bool,
) -> TrialResult:
    return TrialResult(
        scenario_id=scenario["id"],
        repetition=repetition,
        variant=variant,
        status="ERROR",
        error_category=category,
        http_status=http_status,
        response_received=response_received,
        wall_duration_ms=duration_ms,
        generation_duration_ms=None,
        structural_valid=False,
        allowlist_accepted=False,
        context_validation_valid=False,
        output_validation_status="NOT_RUN",
        unknown_by_field={},
        wrong_field_by_field={},
        malformed_by_field={},
        missing_value_references=0,
        unauthorized_metric_references=0,
        required_fields_missing=0,
        field_types_incorrect=0,
        structurally_invalid_claims=0,
        reference_validation_codes=(),
        business_validation_codes=(),
        structural_validation_codes=(),
    )


def _checkpoint_meta(model_id: str, timeout: float) -> dict[str, Any]:
    return {
        "schema_version": CHECKPOINT_SCHEMA_VERSION,
        "model_id": model_id,
        "temperature": TEMPERATURE,
        "num_ctx": FIXED_NUM_CTX,
        "num_predict": FIXED_NUM_PREDICT,
        "num_batch": FIXED_NUM_BATCH,
        "timeout": timeout,
        "variants": list(VARIANTS),
    }


def _write_checkpoint(path: Path, meta: dict[str, Any], results: list[TrialResult]) -> None:
    safe_rows = [asdict(result) for result in results]
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps({"meta": meta, "results": safe_rows}, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _load_checkpoint(path: Path, meta: dict[str, Any]) -> list[TrialResult]:
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("meta") != meta or not isinstance(payload.get("results"), list):
            raise ValueError("checkpoint metadata differs from the requested experiment")
        results = []
        for raw_row in payload["results"]:
            if not isinstance(raw_row, dict):
                raise ValueError("checkpoint row is not an object")
            row = dict(raw_row)
            row["business_validation_codes"] = tuple(row.get("business_validation_codes", ()))
            row["reference_validation_codes"] = tuple(row.get("reference_validation_codes", ()))
            row["structural_validation_codes"] = tuple(row.get("structural_validation_codes", ()))
            results.append(TrialResult(**row))
        return results
    except (OSError, TypeError, json.JSONDecodeError, KeyError, AttributeError) as exc:
        raise ValueError("checkpoint is invalid; remove it before restarting") from exc


def _request_for_context(context, model_id: str, timeout: float) -> ProviderRequest:
    prompt = PromptManager().for_context(context)
    return ProviderRequest(
        request_id=context.request_id,
        system_instructions=prompt.system_instructions,
        context=context,
        config=ProviderConfig(
            provider_id="ollama",
            model_id=model_id,
            temperature=TEMPERATURE,
            max_output_tokens=FIXED_NUM_PREDICT,
            timeout_seconds=timeout,
            max_retries=0,
        ),
    )


def run_experiment(
    *,
    base_url: str,
    model_id: str,
    timeout: float,
    report_path: Path,
    checkpoint_path: Path = DEFAULT_CHECKPOINT,
) -> list[TrialResult]:
    safe_base_url = validate_loopback_base_url(base_url)
    if model_id != DEFAULT_MODEL_ID:
        raise ValueError(f"This experiment is limited to {DEFAULT_MODEL_ID}.")
    if not _model_is_installed_locally(safe_base_url, model_id, timeout):
        raise RuntimeError("The requested local model is not installed; no download was attempted.")

    settings = OllamaSettings(
        base_url=safe_base_url,
        num_ctx=FIXED_NUM_CTX,
        num_predict=FIXED_NUM_PREDICT,
        num_batch=FIXED_NUM_BATCH,
    )
    provider = OllamaProvider(settings)
    scenarios = load_target_scenarios()
    built_contexts = {scenario["id"]: _build_scenario_context(scenario) for scenario in scenarios}
    if any(not built.budget_report.budget_respected for built in built_contexts.values()):
        raise RuntimeError("A synthetic context exceeds its budget; no model calls were sent.")

    requests: dict[str, ProviderRequest] = {}
    max_input_bytes = (settings.num_ctx - settings.num_predict) * 3
    for scenario in scenarios:
        context = built_contexts[scenario["id"]].context
        request = _request_for_context(context, model_id, timeout)
        requests[scenario["id"]] = request
        for variant in VARIANTS:
            payload = build_factorial_payload(provider, request, variant=variant)
            size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            if size > max_input_bytes:
                raise RuntimeError("A factorial payload exceeds the shared context guard; no model calls were sent.")

    meta = _checkpoint_meta(model_id, timeout)
    results = _load_checkpoint(checkpoint_path, meta)
    completed = {(item.scenario_id, item.repetition, item.variant) for item in results}
    total_trials = len(scenarios) * 2 * len(VARIANTS)
    if len(completed) > total_trials:
        raise ValueError("checkpoint contains more trials than the requested design")

    for repetition in (1, 2):
        for scenario_index, scenario in enumerate(scenarios):
            context = built_contexts[scenario["id"]].context
            request = requests[scenario["id"]]
            order = balanced_variant_order(scenario_index, repetition)
            for variant in order:
                key = (scenario["id"], repetition, variant)
                if key in completed:
                    continue
                payload = build_factorial_payload(provider, request, variant=variant)
                status, body, duration, received, error = _post_local_chat(
                    safe_base_url,
                    payload,
                    timeout,
                )
                result = analyze_response(
                    scenario,
                    context,
                    variant=variant,
                    repetition=repetition,
                    http_status=status,
                    body=body,
                    wall_duration_ms=duration,
                    response_received=received,
                    transport_error=error,
                    model_id=model_id,
                )
                results.append(result)
                completed.add(key)
                _write_checkpoint(checkpoint_path, meta, results)
            print(
                f"Progression: {len(completed)}/{total_trials} essais; "
                f"scénario={scenario['id']}; répétition={repetition}; variantes={','.join(order)}",
                flush=True,
            )

    report = render_report(results, model_id=model_id, timeout=timeout)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")
    checkpoint_path.unlink(missing_ok=True)
    return results


def _sum_field(rows: list[TrialResult], attr: str) -> int:
    return sum(getattr(result, attr) for result in rows)


def _sum_mapping(rows: list[TrialResult], attr: str) -> dict[str, int]:
    result: dict[str, int] = {}
    for row in rows:
        for key, value in getattr(row, attr).items():
            result[key] = result.get(key, 0) + value
    return dict(sorted(result.items()))


def _code_counts(rows: list[TrialResult], attr: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        for code in getattr(row, attr):
            counts[code] = counts.get(code, 0) + 1
    return dict(sorted(counts.items()))


def summarize_variant(results: list[TrialResult], variant: str, repetition: int | None = None) -> dict[str, Any]:
    rows = [
        row for row in results
        if row.variant == variant and (repetition is None or row.repetition == repetition)
    ]
    generation = [
        row.generation_duration_ms for row in rows
        if row.generation_duration_ms is not None and row.generation_duration_ms > 0
    ]
    attempts = len(rows)
    return {
        "attempts": attempts,
        "responses_received": sum(row.response_received for row in rows),
        "structurally_valid": sum(row.structural_valid for row in rows),
        "allowlist_accepted": sum(row.allowlist_accepted for row in rows),
        "context_validation_valid": sum(row.context_validation_valid for row in rows),
        "allowlist_rate": sum(row.allowlist_accepted for row in rows) / attempts if attempts else None,
        "unknown_by_field": _sum_mapping(rows, "unknown_by_field"),
        "unknown_ids": sum(sum(row.unknown_by_field.values()) for row in rows),
        "wrong_field_by_field": _sum_mapping(rows, "wrong_field_by_field"),
        "wrong_field_ids": sum(sum(row.wrong_field_by_field.values()) for row in rows),
        "malformed_ids": sum(sum(row.malformed_by_field.values()) for row in rows),
        "missing_value_references": _sum_field(rows, "missing_value_references"),
        "unauthorized_metric_references": _sum_field(rows, "unauthorized_metric_references"),
        "required_fields_missing": _sum_field(rows, "required_fields_missing"),
        "field_types_incorrect": _sum_field(rows, "field_types_incorrect"),
        "invalid_claims": _sum_field(rows, "structurally_invalid_claims"),
        "business_validation_codes": _code_counts(rows, "business_validation_codes"),
        "reference_validation_codes": _code_counts(rows, "reference_validation_codes"),
        "structural_validation_codes": _code_counts(rows, "structural_validation_codes"),
        "business_rejections": sum(bool(row.business_validation_codes) for row in rows),
        "transport_or_parse_errors": _count_errors(rows),
        "mean_generation_ms": round(sum(generation) / len(generation), 2) if generation else None,
        "generation_duration_samples": len(generation),
    }


def _count_errors(rows: list[TrialResult]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        if row.error_category:
            counts[row.error_category] = counts.get(row.error_category, 0) + 1
    return dict(sorted(counts.items()))


def _scenario_variant_rows(
    results: list[TrialResult],
    scenario_ids: tuple[str, ...],
) -> dict[tuple[str, int, str], TrialResult]:
    return {(item.scenario_id, item.repetition, item.variant): item for item in results}


def _result_category_summary(result: TrialResult | None) -> str:
    if result is None:
        return "absent"
    if result.error_category:
        return result.error_category
    categories = []
    if sum(result.unknown_by_field.values()):
        categories.append(f"unknown={sum(result.unknown_by_field.values())}")
    if sum(result.wrong_field_by_field.values()):
        categories.append(f"wrong_field={sum(result.wrong_field_by_field.values())}")
    if result.missing_value_references:
        categories.append(f"value_ref_missing={result.missing_value_references}")
    if result.unauthorized_metric_references:
        categories.append(f"metric_ref_unauthorized={result.unauthorized_metric_references}")
    if result.required_fields_missing:
        categories.append(f"required_fields_missing={result.required_fields_missing}")
    if result.field_types_incorrect:
        categories.append(f"field_types_incorrect={result.field_types_incorrect}")
    if result.structurally_invalid_claims:
        categories.append(f"invalid_claims={result.structurally_invalid_claims}")
    if result.business_validation_codes:
        categories.append("business=" + ",".join(result.business_validation_codes))
    if result.reference_validation_codes:
        categories.append("reference=" + ",".join(result.reference_validation_codes))
    if result.structural_validation_codes:
        categories.append("structural=" + ",".join(result.structural_validation_codes))
    if result.allowlist_accepted:
        categories.append("accepted")
    return "; ".join(categories) if categories else "other_validation_rejection"


def _pct(numerator: int, denominator: int) -> str:
    return "—" if not denominator else f"{numerator / denominator:.1%}"


def render_report(results: list[TrialResult], *, model_id: str, timeout: float) -> str:
    scenarios = tuple(dict.fromkeys(item.scenario_id for item in results))
    aggregates = {variant: summarize_variant(results, variant) for variant in VARIANTS}
    per_repeat = {
        (variant, repetition): summarize_variant(results, variant, repetition)
        for variant in VARIANTS
        for repetition in (1, 2)
    }
    by_key = _scenario_variant_rows(results, scenarios)
    lines = [
        "# VANTIQ Phase 5.4.5 — isolation des effets et robustesse des références",
        "",
        f"Date UTC : `{datetime.now(UTC).isoformat(timespec='seconds')}`",
        f"Modèle local : `{model_id}`",
        f"Paramètres fixes : `temperature=0`, `num_ctx={FIXED_NUM_CTX}`, "
        f"`num_predict={FIXED_NUM_PREDICT}`, `num_batch={FIXED_NUM_BATCH}`, `timeout={timeout:.0f}s`",
        "Plan : 13 scénarios synthétiques × 4 variantes × 2 répétitions (104 tentatives prévues).",
        "Aucun prompt complet, texte généré, ID généré, montant ou extrait documentaire n'est conservé.",
        "",
        "## Plan factoriel",
        "",
        "| Variante | Allow-lists vides explicites | Consigne renforcée |",
        "|---|---|---|",
        "| A | non | non |",
        "| B1 | oui | non |",
        "| B2 | non | oui |",
        "| B3 | oui | oui |",
        "",
        "A réutilise exactement le payload et le prompt actuels. Le facteur de sérialisation ajoute seulement les clés "
        "d'autorisation absentes avec `[]`; le prompt ajoute la consigne FR/EN. Aucun changement de production, "
        "des règles d'autorisation, des validateurs ou du renderer.",
        "L'ordre des variantes suit des rotations cycliques sur les blocs scénario/répétition, équilibrant leurs "
        "positions. Les contextes A/B1/B2/B3 d'un bloc sont identiques hormis les facteurs correspondants.",
        "",
        "## Résultats agrégés par variante",
        "",
        "| Mesure | A | B1 | B2 | B3 |",
        "|---|---:|---:|---:|---:|",
    ]
    metric_rows = (
        ("attempts", "Tentatives"),
        ("responses_received", "Réponses reçues"),
        ("structurally_valid", "Drafts structurellement valides"),
        ("allowlist_accepted", "Drafts acceptés par les allow-lists"),
        ("allowlist_rate", "Taux d'acceptation des allow-lists"),
        ("unknown_ids", "IDs inconnus"),
        ("wrong_field_ids", "IDs autorisés dans le mauvais champ"),
        ("malformed_ids", "IDs mal formés"),
        ("missing_value_references", "Références de valeurs inexistantes"),
        ("unauthorized_metric_references", "Références métriques non autorisées"),
        ("business_rejections", "Essais avec erreurs de validation métier"),
        ("required_fields_missing", "Champs obligatoires manquants"),
        ("field_types_incorrect", "Types de champs incorrects"),
        ("invalid_claims", "Claims structurellement invalides"),
        ("mean_generation_ms", "Temps moyen de génération Ollama (`eval_duration`, ms)"),
        ("generation_duration_samples", "Mesures de génération positives"),
    )
    for key, label in metric_rows:
        cells = []
        for variant in VARIANTS:
            value = aggregates[variant][key]
            if key == "allowlist_rate":
                cells.append(_pct(aggregates[variant]["allowlist_accepted"], aggregates[variant]["attempts"]))
            else:
                cells.append("—" if value is None else str(value))
        lines.append(f"| {label} | " + " | ".join(cells) + " |")

    lines.extend(
        [
            "",
            "### Effets factoriels marginaux observés",
            "",
            "| Facteur comparé | Acceptations | Taux | Référence de comparaison |",
            "|---|---:|---:|---|",
        ]
    )
    serialization_yes = aggregates["B1"]["allowlist_accepted"] + aggregates["B3"]["allowlist_accepted"]
    serialization_no = aggregates["A"]["allowlist_accepted"] + aggregates["B2"]["allowlist_accepted"]
    prompt_yes = aggregates["B2"]["allowlist_accepted"] + aggregates["B3"]["allowlist_accepted"]
    prompt_no = aggregates["A"]["allowlist_accepted"] + aggregates["B1"]["allowlist_accepted"]
    lines.extend(
        [
            f"| Sérialisation explicite oui | {serialization_yes}/52 | {_pct(serialization_yes, 52)} | "
            f"non : {serialization_no}/52 ({_pct(serialization_no, 52)}) |",
            f"| Consigne renforcée oui | {prompt_yes}/52 | {_pct(prompt_yes, 52)} | "
            f"non : {prompt_no}/52 ({_pct(prompt_no, 52)}) |",
            "",
            "Ces contrastes marginaux regroupent les deux niveaux de l'autre facteur; ils décrivent ces essais et ne "
            "constituent pas une estimation statistique généralisable.",
            "",
            "## Comparaison entre répétitions",
            "",
            "| Variante | Répétition | Acceptations / 13 | IDs inconnus | Mauvais champ | Réf. valeur manquante | "
            "Temps génération moyen (ms) |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for variant in VARIANTS:
        for repetition in (1, 2):
            row = per_repeat[(variant, repetition)]
            lines.append(
                f"| {variant} | {repetition} | {row['allowlist_accepted']}/13 | {row['unknown_ids']} | "
                f"{row['wrong_field_ids']} | {row['missing_value_references']} | "
                f"{row['mean_generation_ms'] if row['mean_generation_ms'] is not None else '—'} |"
            )

    lines.extend(
        [
            "",
            "| Variante | Même résultat d'acceptation aux deux répétitions | Résultat différent entre répétitions |",
            "|---|---:|---:|",
        ]
    )
    for variant in VARIANTS:
        same = changed = 0
        for scenario_id in scenarios:
            first = by_key.get((scenario_id, 1, variant))
            second = by_key.get((scenario_id, 2, variant))
            if first is not None and second is not None:
                if first.allowlist_accepted == second.allowlist_accepted:
                    same += 1
                else:
                    changed += 1
        lines.append(f"| {variant} | {same}/13 | {changed}/13 |")

    lines.extend(
        [
            "",
            "## Taux de réussite par scénario et répétition",
            "",
            "`oui` signifie draft structurellement valide et sans référence hors allow-list, mal formée ou manquante.",
            "",
            "| Scénario | Variante | Rép. 1 | Rép. 2 | Total accepté |",
            "|---|---|---|---|---:|",
        ]
    )
    for scenario_id in scenarios:
        for variant in VARIANTS:
            first = by_key.get((scenario_id, 1, variant))
            second = by_key.get((scenario_id, 2, variant))
            first_cell = "—" if first is None else "oui" if first.allowlist_accepted else "non"
            second_cell = "—" if second is None else "oui" if second.allowlist_accepted else "non"
            accepted = int(bool(first and first.allowlist_accepted)) + int(bool(second and second.allowlist_accepted))
            lines.append(f"| `{scenario_id}` | {variant} | {first_cell} | {second_cell} | {accepted}/2 |")

    focus_scenarios = ("B10-POSITIVE-XOF", "B13-CONDITIONAL", "B14-UNIT-UNCERTAIN", "B18-LOW-OCR")
    lines.extend(
        [
            "",
            "## Investigation des quatre scénarios B3 encore rejetés en Phase 5.4.4",
            "",
            "Les diagnostics sont des compteurs et codes fixes issus des validateurs. Les IDs générés et les "
            "textes ne sont pas conservés. Les compteurs de catégories différentes peuvent se recouper.",
            "",
            "| Scénario | Rép. | Accepté | IDs inconnus (champ) | Mauvais champ (champ) | Réf. valeur manquante | "
            "Réf. métrique non autorisée | Erreurs de validation référence | Erreurs métier | Erreurs structurelles |",
            "|---|---:|---|---|---|---:|---:|---|---|---|",
        ]
    )
    for scenario_id in focus_scenarios:
        for repetition in (1, 2):
            result = by_key.get((scenario_id, repetition, "B3"))
            if result is None:
                lines.append(f"| `{scenario_id}` | {repetition} | — | — | — | — | — | — | — |")
                continue
            unknown = _format_field_counts(result.unknown_by_field)
            wrong = _format_field_counts(result.wrong_field_by_field)
            references = ", ".join(result.reference_validation_codes) or "aucune"
            business = ", ".join(result.business_validation_codes) or "aucune"
            structural = ", ".join(result.structural_validation_codes) or _structural_count_summary(result)
            lines.append(
                f"| `{scenario_id}` | {repetition} | {'oui' if result.allowlist_accepted else 'non'} | "
                f"{unknown} | {wrong} | {result.missing_value_references} | "
                f"{result.unauthorized_metric_references} | `{references}` | `{business}` | `{structural}` |"
            )

    lines.extend(
        [
            "",
            "### Codes de validation de références pour les variantes",
            "",
            "| Variante | Code fixe | Nombre d'essais concernés |",
            "|---|---|---:|",
        ]
    )
    any_reference_codes = False
    for variant in VARIANTS:
        for code, count in aggregates[variant]["reference_validation_codes"].items():
            any_reference_codes = True
            lines.append(f"| {variant} | `{code}` | {count} |")
    if not any_reference_codes:
        lines.append("| toutes | aucune | 0 |")

    lines.extend(
        [
            "",
            "### Codes de validation métier agrégés par variante",
            "",
            "| Variante | Code fixe | Nombre d'essais concernés |",
            "|---|---|---:|",
        ]
    )
    any_business_codes = False
    for variant in VARIANTS:
        for code, count in aggregates[variant]["business_validation_codes"].items():
            any_business_codes = True
            lines.append(f"| {variant} | `{code}` | {count} |")
    if not any_business_codes:
        lines.append("| toutes | aucune | 0 |")

    lines.extend(
        [
            "",
            "## Erreurs de requête et de réponse",
            "",
            "| Variante | Catégorie | Nombre |",
            "|---|---|---:|",
        ]
    )
    had_errors = False
    for variant in VARIANTS:
        for category, count in aggregates[variant]["transport_or_parse_errors"].items():
            had_errors = True
            lines.append(f"| {variant} | `{category}` | {count} |")
    if not had_errors:
        lines.append("| toutes | aucune | 0 |")

    lines.extend(
        [
            "",
            "## Interprétation et limites",
            "",
            "Les effets sont évalués contre les allow-lists existantes. Aucune référence n'a été normalisée, remplacée "
            "ou autorisée par l'expérience. Les erreurs métier sont rapportées séparément des identifiants "
            "inconnus, des références croisées et des problèmes structurels.",
            "Les temps utilisent uniquement les `eval_duration` positifs renvoyés par Ollama; valeurs absentes, nulles "
            "et réponses échouées sont exclues. Les latences mesurent le modèle local, pas juste le post-traitement "
            "VANTIQ.",
            "Les conclusions se limitent aux 13 fixtures synthétiques et deux répétitions de cette exécution locale. "
            "Aucun test de fidélité sémantique sur des documents réels. La variante B3 n'est pas activée "
            "en production.",
            "",
        ]
    )
    return "\n".join(lines)


def _format_field_counts(counts: dict[str, int]) -> str:
    if not counts:
        return "aucun"
    return ", ".join(f"`{field}`: {count}" for field, count in sorted(counts.items()))


def _structural_count_summary(result: TrialResult) -> str:
    parts = []
    if result.required_fields_missing:
        parts.append(f"champs_manquants={result.required_fields_missing}")
    if result.field_types_incorrect:
        parts.append(f"types_invalides={result.field_types_incorrect}")
    if result.structurally_invalid_claims:
        parts.append(f"claims_invalides={result.structurally_invalid_claims}")
    if sum(result.malformed_by_field.values()):
        parts.append(f"IDs_mal_formés={sum(result.malformed_by_field.values())}")
    return ", ".join(parts) or "aucune"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.environ.get("VANTIQ_OLLAMA_BASE_URL", DEFAULT_BASE_URL),
        help="URL loopback locale d'Ollama.",
    )
    parser.add_argument("--model", default=DEFAULT_MODEL_ID, help="Modèle local déjà installé; aucun pull.")
    parser.add_argument(
        "--timeout",
        type=float,
        default=float(os.environ.get("VANTIQ_OLLAMA_TIMEOUT", str(DEFAULT_TIMEOUT))),
        help="Timeout réseau local par requête.",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT, help="Rapport Markdown final.")
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=DEFAULT_CHECKPOINT,
        help="Checkpoint temporaire sans prompt ni contenu de génération; permet une reprise.",
    )
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout doit être fini et positif")
    try:
        results = run_experiment(
            base_url=args.base_url,
            model_id=args.model,
            timeout=args.timeout,
            report_path=args.output,
            checkpoint_path=args.checkpoint,
        )
    except (RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Rapport écrit : {args.output}")
    print(f"Essais complétés : {len(results)}/104")
    for variant in VARIANTS:
        summary = summarize_variant(results, variant)
        print(
            f"{variant}: allow-lists {summary['allowlist_accepted']}/26; "
            f"IDs inconnus {summary['unknown_ids']}; mauvais champ {summary['wrong_field_ids']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
