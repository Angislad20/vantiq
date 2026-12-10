"""Compare Ollama JSON mode with VANTIQ's GenerationDraft JSON Schema.

This isolated diagnostic sends only a fixed synthetic prompt to a loopback
Ollama endpoint. It never downloads a model and never records model output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from ipaddress import ip_address
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_generation.ollama_provider import _GENERATION_DRAFT_SCHEMA  # noqa: E402

DEFAULT_REPORT = ROOT / "data/reports/ollama-json-format-experiment.md"
MODEL_ID = "qwen3:4b-instruct"
REPETITIONS = 3
DEFAULT_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_TIMEOUT = 180.0
MAX_RESPONSE_BYTES = 2_000_000
ID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$")


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):  # noqa: ANN001
        return None


_LOCAL_OPENER = build_opener(ProxyHandler({}), _NoRedirectHandler())

SYSTEM_PROMPT = """Return exactly one JSON object implementing the GenerationDraft contract
described in the user message. Use only the synthetic fixture in the user message. Do not add
properties, markdown, citations,
numeric values, or explanations outside the JSON. This is a formatting diagnostic, not financial
analysis. Keep the supplied synthetic evidence identifier unchanged."""

USER_PROMPT = """Synthetic fixture (fictional and non-financial):
Question: What is the fictional category label?
The object has exactly these required top-level keys: answer, response_language, claims,
uncertainties, contradictions, limitations, abstention_reason. Each claim has exactly these required
keys: claim_id, claim_type, content, evidence_ids, value_reference_ids, metric_reference_id.
Allowed claim_type values: published_fact, calculated_metric, analytical_finding, interpretation,
hypothesis, limitation. ID fields use the pattern ^[A-Za-z][A-Za-z0-9_.:-]{0,127}$.
Authorized evidence IDs: [\"EVIDENCE-SYNTHETIC-A\"]
Authorized value reference IDs: []
Authorized metric reference IDs: []
Missing information IDs: []
Contradiction IDs: []

Return a GenerationDraft in English with one claim of type analytical_finding. Use claim ID
CLAIM-SYNTHETIC-A, evidence_ids [EVIDENCE-SYNTHETIC-A], empty value_reference_ids, and a null
metric_reference_id. Use the synthetic sentence \"The fictional category is amber.\" for both
answer and claim content. Set response_language to en. Set uncertainties, contradictions, and
limitations to empty arrays and abstention_reason to an empty string."""

PROMPT_MESSAGES: list[dict[str, str]] = [
    {"role": "system", "content": SYSTEM_PROMPT},
    {"role": "user", "content": USER_PROMPT},
]


@dataclass(frozen=True)
class TrialResult:
    mode: str
    repetition: int
    duration_ms: float
    http_status: int | None
    response_received: bool
    category: str
    error_code: str
    envelope_json_valid: bool | None
    assistant_json_valid: bool | None
    contract_valid: bool | None
    missing_required_count: int
    unexpected_field_count: int
    invalid_identifier_count: int


def _validate_loopback_base_url(base_url: str) -> str:
    parsed = urlparse(base_url)
    if parsed.scheme != "http" or not parsed.hostname or parsed.port is None:
        raise ValueError("base URL must be local HTTP with an explicit port")
    if parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ("", "/"):
        raise ValueError("base URL must not contain credentials, a path, a query, or a fragment")
    try:
        is_loopback = ip_address(parsed.hostname).is_loopback
    except ValueError:
        is_loopback = parsed.hostname.lower() == "localhost"
    if not is_loopback:
        raise ValueError("only localhost or a loopback IP address is allowed")
    return base_url.rstrip("/")


def _canonical_model_name(name: str) -> str:
    leaf = name.rsplit("/", maxsplit=1)[-1]
    return name if ":" in leaf else f"{name}:latest"


def _request_json(url: str, payload: dict[str, Any], timeout: float) -> tuple[int, bytes, float]:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    request = Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    started = time.perf_counter()
    try:
        with _LOCAL_OPENER.open(request, timeout=timeout) as response:
            status = int(response.status)
            response_body = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        # Ne pas lire, afficher ni conserver le corps, qui peut contenir du texte libre.
        status = int(exc.code)
        exc.close()
        return status, b"", (time.perf_counter() - started) * 1000
    except TimeoutError:
        return 0, b"", (time.perf_counter() - started) * 1000
    except (URLError, ConnectionError, OSError):
        return 0, b"", (time.perf_counter() - started) * 1000
    return status, response_body, (time.perf_counter() - started) * 1000


def _check_installed_model(base_url: str, timeout: float) -> tuple[bool, str, int | None]:
    request = Request(
        f"{base_url}/api/tags",
        headers={"Accept": "application/json"},
        method="GET",
    )
    try:
        with _LOCAL_OPENER.open(request, timeout=timeout) as response:
            status = int(response.status)
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        status = int(exc.code)
        exc.close()
        return False, "inventory_http_error", status
    except TimeoutError:
        return False, "inventory_timeout", None
    except (URLError, ConnectionError, OSError):
        return False, "inventory_unavailable", None
    if status < 200 or status >= 300:
        return False, "inventory_http_error", status
    if len(body) > MAX_RESPONSE_BYTES:
        return False, "inventory_response_too_large", status
    try:
        inventory = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False, "inventory_json_invalid", status
    if not isinstance(inventory, dict) or not isinstance(inventory.get("models"), list):
        return False, "inventory_shape_invalid", status
    installed_names = [
        item["name"]
        for item in inventory["models"]
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    ]
    target = _canonical_model_name(MODEL_ID)
    return any(_canonical_model_name(name) == target for name in installed_names), "ok", status


def _validate_generation_draft(value: object) -> tuple[bool, int, int, int]:
    """Check required schema shape and identifier syntax without echoing any values."""
    root_required = set(_GENERATION_DRAFT_SCHEMA["required"])
    root_properties = _GENERATION_DRAFT_SCHEMA["properties"]
    if not isinstance(value, dict) or not isinstance(root_properties, dict):
        return False, len(root_required), 0, 0

    missing_count = len(root_required - set(value))
    unexpected_count = len(set(value) - set(root_properties))
    invalid_ids = 0

    for field in ("answer", "abstention_reason"):
        if not isinstance(value.get(field), str) or (field == "answer" and not value[field].strip()):
            unexpected_count += 1
    response_language = value.get("response_language")
    if not isinstance(response_language, str) or response_language not in ("fr", "en"):
        unexpected_count += 1

    claims = value.get("claims")
    claim_schema = root_properties["claims"]["items"]
    claim_properties = claim_schema["properties"]
    claim_required = set(claim_schema["required"])
    if not isinstance(claims, list):
        unexpected_count += 1
        claims = []
    for array_field in ("uncertainties", "contradictions", "limitations"):
        references = value.get(array_field)
        if not isinstance(references, list):
            unexpected_count += 1
            continue
        invalid_ids += sum(
            not isinstance(reference, str) or ID_PATTERN.fullmatch(reference) is None
            for reference in references
        )
    claim_ids: list[str] = []
    for claim in claims:
        if not isinstance(claim, dict):
            unexpected_count += 1
            continue
        missing_count += len(claim_required - set(claim))
        unexpected_count += len(set(claim) - set(claim_properties))
        for field in ("claim_id", "evidence_ids", "value_reference_ids", "metric_reference_id"):
            field_value = claim.get(field)
            if field == "metric_reference_id" and field_value is None:
                continue
            if field in {"evidence_ids", "value_reference_ids"}:
                if not isinstance(field_value, list):
                    unexpected_count += 1
                    continue
                if field == "evidence_ids" and not field_value:
                    unexpected_count += 1
                identifiers = field_value
            else:
                identifiers = [field_value]
            for identifier in identifiers:
                if not isinstance(identifier, str) or ID_PATTERN.fullmatch(identifier) is None:
                    invalid_ids += 1
        if isinstance(claim.get("claim_id"), str):
            claim_ids.append(claim["claim_id"])
        if not isinstance(claim.get("claim_type"), str) or claim.get("claim_type") not in {
            "published_fact",
            "calculated_metric",
            "analytical_finding",
            "interpretation",
            "hypothesis",
            "limitation",
        }:
            unexpected_count += 1
        if not isinstance(claim.get("content"), str) or not claim.get("content", "").strip():
            unexpected_count += 1
        if claim.get("claim_type") == "calculated_metric" and claim.get("metric_reference_id") is None:
            unexpected_count += 1
        metric_reference_id = claim.get("metric_reference_id")
        evidence_ids = claim.get("evidence_ids")
        if metric_reference_id is not None and isinstance(evidence_ids, list):
            if metric_reference_id not in evidence_ids:
                unexpected_count += 1

    if len(claim_ids) != len(set(claim_ids)):
        unexpected_count += 1
    valid = missing_count == 0 and unexpected_count == 0 and invalid_ids == 0
    return valid, missing_count, unexpected_count, invalid_ids


def _run_trial(base_url: str, timeout: float, mode: str, repetition: int) -> TrialResult:
    format_value: str | dict[str, Any]
    format_value = "json" if mode == "json" else _GENERATION_DRAFT_SCHEMA
    payload = {
        "model": MODEL_ID,
        "messages": PROMPT_MESSAGES,
        "stream": False,
        "format": format_value,
        "options": {"temperature": 0, "num_ctx": 768, "num_predict": 192},
    }
    status, body, duration_ms = _request_json(f"{base_url}/api/chat", payload, timeout)
    if status == 0:
        return TrialResult(
            mode,
            repetition,
            duration_ms,
            None,
            False,
            "transport",
            "local_request_failed",
            None,
            None,
            None,
            0,
            0,
            0,
        )
    if status < 200 or status >= 300:
        candidate = mode == "schema" and status in {400, 422}
        category = "grammar_format_rejection_candidate" if candidate else "http"
        code = "schema_mode_rejected_candidate" if candidate else "http_error"
        return TrialResult(mode, repetition, duration_ms, status, True, category, code, None, None, None, 0, 0, 0)
    if len(body) > MAX_RESPONSE_BYTES:
        return TrialResult(
            mode,
            repetition,
            duration_ms,
            status,
            True,
            "response_envelope",
            "response_too_large",
            None,
            None,
            None,
            0,
            0,
            0,
        )
    try:
        envelope = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return TrialResult(
            mode,
            repetition,
            duration_ms,
            status,
            True,
            "response_envelope_json",
            "envelope_json_invalid",
            False,
            None,
            None,
            0,
            0,
            0,
        )
    if not isinstance(envelope, dict):
        return TrialResult(
            mode,
            repetition,
            duration_ms,
            status,
            True,
            "response_envelope",
            "envelope_shape_invalid",
            False,
            None,
            None,
            0,
            0,
            0,
        )
    message = envelope.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("content"), str):
        return TrialResult(
            mode,
            repetition,
            duration_ms,
            status,
            True,
            "response_envelope",
            "assistant_content_missing",
            True,
            None,
            None,
            0,
            0,
            0,
        )
    if envelope.get("done") is not True:
        return TrialResult(
            mode,
            repetition,
            duration_ms,
            status,
            True,
            "generation",
            "generation_incomplete",
            True,
            None,
            None,
            0,
            0,
            0,
        )

    assistant_content = message["content"]
    try:
        draft = json.loads(assistant_content)
    except json.JSONDecodeError:
        category = "grammar" if mode == "schema" else "assistant_json"
        error_code = "schema_grammar_output_invalid" if mode == "schema" else "assistant_json_invalid"
        return TrialResult(
            mode,
            repetition,
            duration_ms,
            status,
            True,
            category,
            error_code,
            True,
            False,
            False,
            0,
            0,
            0,
        )
    contract_valid, missing_count, unexpected_count, invalid_ids = _validate_generation_draft(draft)
    if not contract_valid:
        return TrialResult(
            mode,
            repetition,
            duration_ms,
            status,
            True,
            "contract",
            "generation_draft_contract_invalid",
            True,
            True,
            False,
            missing_count,
            unexpected_count,
            invalid_ids,
        )
    return TrialResult(mode, repetition, duration_ms, status, True, "ok", "", True, True, True, 0, 0, 0)


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _summarize(results: list[TrialResult]) -> dict[str, dict[str, int | float | None]]:
    summary: dict[str, dict[str, int | float | None]] = {}
    for mode in ("json", "schema"):
        rows = [item for item in results if item.mode == mode]
        durations = [item.duration_ms for item in rows if item.duration_ms > 0]
        summary[mode] = {
            "trials": len(rows),
            "responses_received": sum(item.response_received for item in rows),
            "http_errors": sum(item.http_status is not None and not 200 <= item.http_status < 300 for item in rows),
            "transport_errors": sum(item.category == "transport" for item in rows),
            "grammar_format_rejection_candidates": sum(
                item.category == "grammar_format_rejection_candidate" for item in rows
            ),
            "schema_grammar_errors": sum(item.category == "grammar" for item in rows),
            "envelope_errors": sum(item.category in {"response_envelope", "response_envelope_json"} for item in rows),
            "assistant_json_errors": sum(item.assistant_json_valid is False for item in rows),
            "contract_errors": sum(item.category == "contract" for item in rows),
            "contract_valid": sum(item.contract_valid is True for item in rows),
            "mean_duration_ms": _mean(durations),
            "min_duration_ms": round(min(durations), 2) if durations else None,
            "max_duration_ms": round(max(durations), 2) if durations else None,
        }
    return summary


def _report_markdown(
    results: list[TrialResult],
    *,
    prompt_hash: str,
    preflight_status: str,
) -> str:
    summary = _summarize(results)
    lines = [
        "# Diagnostic VANTIQ Phase 5.4.2 — format JSON Ollama",
        "",
        f"Date UTC : `{datetime.now(UTC).isoformat(timespec='seconds')}`",
        f"Modèle demandé : `{MODEL_ID}`",
        f"Pré-vérification modèle local : `{preflight_status}`",
        f"Empreinte SHA-256 des messages de prompt identiques : `{prompt_hash}`",
        "",
        "Le test utilise un prompt synthétique identique dans les six requêtes. Seul le champ `format` varie : "
        "`json` ou le schéma GenerationDraft importé de `ollama_provider.py`. Aucun texte généré ni corps "
        "HTTP n'est conservé dans ce rapport.",
        "",
        "## Résumé descriptif",
        "",
        "| Mode | Essais | Réponses HTTP | Erreurs transport | Erreurs HTTP | Rejets grammaire/format possibles | "
        "Erreurs grammaire schéma | JSON enveloppe invalide | JSON assistant invalide | "
        "Contrat invalide | Contrats valides | "
        "Durée moyenne (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mode in ("json", "schema"):
        row = summary[mode]
        lines.append(
            f"| {mode} | {row['trials']} | {row['responses_received']} | {row['transport_errors']} | "
            f"{row['http_errors']} | {row['grammar_format_rejection_candidates']} | "
            f"{row['schema_grammar_errors']} | {row['envelope_errors']} | "
            f"{row['assistant_json_errors']} | {row['contract_errors']} | "
            f"{row['contract_valid']} | "
            f"{row['mean_duration_ms']} |"
        )
    lines.extend(
        [
            "",
            "Trois essais par mode donnent uniquement des observations exploratoires. Ils ne suffisent pas pour "
            "conclure qu'un mode est supérieur ni pour estimer une performance statistique.",
            "",
            "Un rejet HTTP 400/422 en mode schéma est étiqueté `grammar/format possible`; le corps HTTP est "
            "volontairement ignoré, donc la cause exacte n'est pas confirmée. Un contenu assistant non analysable "
            "en mode schéma compte aussi comme erreur de grammaire de sortie; son indicateur JSON reste invalide. "
            "Un JSON assistant valide qui échoue aux champs, types ou IDs est classé comme erreur de contrat.",
            "",
            "## Détail des essais",
            "",
            "| Mode | Répétition | HTTP | Réponse reçue | JSON enveloppe | JSON assistant | Contrat | Catégorie | "
            "Code sûr | Durée ms | Champs requis manquants | Champs/type invalides | IDs invalides |",
            "|---|---:|---:|---|---|---|---|---|---|---:|---:|---:|---:|",
        ]
    )
    for item in results:
        lines.append(
            f"| {item.mode} | {item.repetition} | {item.http_status if item.http_status is not None else '—'} | "
            f"{'oui' if item.response_received else 'non'} | {_bool_label(item.envelope_json_valid)} | "
            f"{_bool_label(item.assistant_json_valid)} | {_bool_label(item.contract_valid)} | {item.category} | "
            f"{item.error_code or '—'} | {item.duration_ms:.2f} | {item.missing_required_count} | "
            f"{item.unexpected_field_count} | {item.invalid_identifier_count} |"
        )
    lines.extend(
        [
            "",
            "## Limites",
            "",
            "- Les essais n'évaluent ni la justesse sémantique, ni la qualité bilingue, ni la fidélité financière.",
            "- Les durées incluent le trajet local HTTP et la génération; aucun profil mémoire n'est collecté.",
            "- Le contrôle du contrat vérifie la structure et le format des IDs. Il ne vérifie pas leur autorisation "
            "dans un FinancialContext, car aucun contexte réel n'est transmis.",
            "- Les détails d'erreurs réseau, les corps de réponse et le texte brut du modèle ne sont ni affichés "
            "ni enregistrés.",
            "",
        ]
    )
    return "\n".join(lines)


def _bool_label(value: bool | None) -> str:
    return "—" if value is None else ("oui" if value else "non")


def run_diagnostic(*, base_url: str, timeout: float, report_path: Path) -> tuple[int, list[TrialResult]]:
    prompt_hash = hashlib.sha256(
        (SYSTEM_PROMPT + "\0" + USER_PROMPT).encode("utf-8")
    ).hexdigest()
    results: list[TrialResult] = []
    safe_base_url = _validate_loopback_base_url(base_url)
    installed, preflight_status, _preflight_http = _check_installed_model(safe_base_url, timeout)
    if installed:
        # Alterner le premier mode pour limiter l’effet d’ordre ; le prompt reste identique.
        order = (("json", "schema"), ("schema", "json"), ("json", "schema"))
        for repetition, modes in enumerate(order, start=1):
            for mode in modes:
                results.append(_run_trial(safe_base_url, timeout, mode, repetition))
    else:
        preflight_status = "model_not_installed" if preflight_status == "ok" else preflight_status

    report = _report_markdown(results, prompt_hash=prompt_hash, preflight_status=preflight_status)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")
    return (0 if installed else 2), results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.environ.get("VANTIQ_OLLAMA_BASE_URL", DEFAULT_BASE_URL),
        help="URL loopback du service Ollama (défaut: VANTIQ_OLLAMA_BASE_URL ou localhost).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=float(os.environ.get("VANTIQ_OLLAMA_TIMEOUT", str(DEFAULT_TIMEOUT))),
        help="Délai maximal par requête locale en secondes.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_REPORT,
        help="Chemin du rapport Markdown comparatif.",
    )
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout doit être fini et positif")
    try:
        exit_code, results = run_diagnostic(base_url=args.base_url, timeout=args.timeout, report_path=args.output)
    except ValueError as exc:
        parser.error(str(exc))
    print(f"Rapport écrit : {args.output}")
    print(f"Essais exécutés : {len(results)} / {2 * REPETITIONS}")
    if exit_code:
        print("Modèle local non confirmé; aucun appel de génération ni téléchargement effectué.")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
