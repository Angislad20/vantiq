"""Optional Ollama pilot benchmark over the versioned synthetic test set."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from typing import Any

from financial_generation.benchmark import FIXTURE_PATH, _budget_for, build_synthetic_package
from financial_generation.configuration import configure_provider_registry_from_env
from financial_generation.context_builder import ContextBuilder
from financial_generation.ollama_provider import OllamaSettings, inspect_local_model
from financial_generation.orchestrator import GenerationOutcome
from financial_generation.pipeline import FinancialGenerationPipeline
from financial_generation.prompt_manager import PromptManager
from financial_generation.registry import ProviderRegistry

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = ROOT / "data/processed/financial_generation/ollama"
DEFAULT_REPORT = ROOT / "data/reports/ollama-benchmark.md"
CSV_FIELDS = (
    "scenario_id",
    "language",
    "category",
    "model",
    "model_digest",
    "ollama_version",
    "generation_status",
    "validation_status",
    "final_status",
    "error_code",
    "provider_attempt_count",
    "provider_response_count",
    "valid_response_count",
    "rejected_response_count",
    "provider_error_count",
    "abstention_count",
    "rendered_generation_count",
    "output_rejected_generation_count",
    "context_budget_error_count",
    "provider_elapsed_ms",
    "generation_duration_ms",
    "pipeline_duration_ms",
    "load_duration_ms",
    "input_tokens",
    "output_tokens",
    "gpu_memory_used_before_mb",
    "gpu_memory_used_after_mb",
    "gpu_memory_total_mb",
    "system_ram_available_before_mb",
    "system_ram_available_after_mb",
    "ollama_rss_after_mb",
    "semantic_review_required",
    "csv_schema_version",
    "failure_stage",
    "rejection_category",
    "error_field",
    "done_reason",
    "request_bytes",
    "system_prompt_bytes",
    "context_payload_bytes",
    "schema_bytes",
    "estimated_input_tokens",
    "input_token_budget",
    "output_token_reserve",
    "budget_estimate_method",
)


def run_ollama_benchmark(
    *,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    report_path: Path = DEFAULT_REPORT,
) -> dict[str, Any]:
    """Run all synthetic cases only with an explicitly selected installed model."""
    registry = ProviderRegistry()
    provider_config = configure_provider_registry_from_env(registry)
    if provider_config.provider_id != "ollama":
        raise RuntimeError("Sélectionner explicitement Ollama avec VANTIQ_LLM_PROVIDER=ollama.")
    settings = OllamaSettings(
        base_url=_env("VANTIQ_OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        num_ctx=_env_int("VANTIQ_OLLAMA_NUM_CTX", 2560),
        num_predict=_env_int("VANTIQ_OLLAMA_NUM_PREDICT", 256),
        num_batch=_env_int("VANTIQ_OLLAMA_NUM_BATCH", 128),
    )
    model_metadata = inspect_local_model(settings, provider_config.model_id, provider_config.timeout_seconds)
    if model_metadata is None:
        raise RuntimeError("Le modèle n'est pas installé localement; aucun téléchargement n'a été effectué.")
    ollama_version = _ollama_cli_version()
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    rows: list[dict[str, object]] = []
    for scenario in fixture["scenarios"]:
        package = build_synthetic_package(scenario)
        builder = ContextBuilder(_budget_for(scenario))
        pipeline = FinancialGenerationPipeline(
            context_builder=builder,
            prompt_manager=PromptManager(),
            registry=registry,
        )
        hardware_before = sample_hardware()
        pipeline_started = time.perf_counter()
        result = pipeline.generate(
            package,
            response_language=scenario["response_language"],
            provider_config=provider_config,
        )
        pipeline_duration_ms = (time.perf_counter() - pipeline_started) * 1000
        hardware_after = sample_hardware()
        outcome = result.generation_outcome
        validation = result.validation_result
        final = result.final_answer
        rows.append(
            {
                "scenario_id": scenario["id"],
                "language": scenario["response_language"],
                "category": scenario["kind"],
                "model": model_metadata.get("name", provider_config.model_id),
                "model_digest": model_metadata.get("digest", ""),
                "ollama_version": ollama_version,
                "generation_status": outcome.status if outcome else result.status,
                "validation_status": validation.status if validation else "NOT_RUN",
                "final_status": final.status if final else "NOT_RENDERED",
                "error_code": (
                    outcome.error_code if outcome and outcome.error_code else
                    (final.error_codes[0] if final and final.error_codes else "")
                ),
                "provider_attempt_count": outcome.provider_attempt_count if outcome else 0,
                "provider_response_count": outcome.provider_response_count if outcome else 0,
                "valid_response_count": int(outcome.status == "generated") if outcome else 0,
                "rejected_response_count": outcome.rejected_response_count if outcome else 0,
                "provider_error_count": int(outcome.status == "provider_error") if outcome else 0,
                "abstention_count": int(result.status == "abstained"),
                "rendered_generation_count": int(
                    bool(outcome and outcome.status == "generated" and final and final.status == "rendered")
                ),
                "output_rejected_generation_count": int(result.status == "output_rejected"),
                "context_budget_error_count": int(result.status == "context_budget_exceeded"),
                "provider_elapsed_ms": (
                    outcome.provider_elapsed_ms if outcome and outcome.provider_elapsed_ms is not None else ""
                ),
                "generation_duration_ms": (
                    outcome.generation_duration_ms
                    if outcome and outcome.generation_duration_ms is not None
                    else ""
                ),
                "pipeline_duration_ms": pipeline_duration_ms,
                "load_duration_ms": (
                    outcome.load_duration_ms if outcome and outcome.load_duration_ms is not None else ""
                ),
                "input_tokens": outcome.input_tokens if outcome and outcome.input_tokens is not None else "",
                "output_tokens": outcome.output_tokens if outcome and outcome.output_tokens is not None else "",
                "gpu_memory_used_before_mb": hardware_before["gpu_memory_used_mb"],
                "gpu_memory_used_after_mb": hardware_after["gpu_memory_used_mb"],
                "gpu_memory_total_mb": hardware_after["gpu_memory_total_mb"],
                "system_ram_available_before_mb": hardware_before["system_ram_available_mb"],
                "system_ram_available_after_mb": hardware_after["system_ram_available_mb"],
                "ollama_rss_after_mb": hardware_after["ollama_rss_mb"],
                "semantic_review_required": final.semantic_review_required if final else "",
                "csv_schema_version": 2,
                "failure_stage": _benchmark_failure_stage(result.status, outcome),
                "rejection_category": _benchmark_rejection_category(result.status, outcome),
                "error_field": outcome.error_field if outcome else "",
                "done_reason": outcome.done_reason if outcome and outcome.done_reason else "",
                "request_bytes": outcome.request_bytes if outcome and outcome.request_bytes is not None else "",
                "system_prompt_bytes": (
                    outcome.system_prompt_bytes
                    if outcome and outcome.system_prompt_bytes is not None else ""
                ),
                "context_payload_bytes": (
                    outcome.context_payload_bytes
                    if outcome and outcome.context_payload_bytes is not None else ""
                ),
                "schema_bytes": outcome.schema_bytes if outcome and outcome.schema_bytes is not None else "",
                "estimated_input_tokens": (
                    outcome.estimated_input_tokens
                    if outcome and outcome.estimated_input_tokens is not None else ""
                ),
                "input_token_budget": (
                    outcome.input_token_budget if outcome and outcome.input_token_budget is not None else ""
                ),
                "output_token_reserve": (
                    outcome.output_token_reserve
                    if outcome and outcome.output_token_reserve is not None else ""
                ),
                "budget_estimate_method": outcome.budget_estimate_method if outcome else "",
            }
        )
    summary = _summarize(rows, model_metadata, ollama_version)
    _write_results(output_dir, rows, summary)
    _write_report(report_path, rows, summary)
    return summary


def write_not_run_manifest(*, output_dir: Path = DEFAULT_OUTPUT_DIR) -> dict[str, Any]:
    """Write an honest scenario ledger when no model run was possible."""
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    rows = [
        {
            "scenario_id": scenario["id"],
            "language": scenario["response_language"],
            "category": scenario["kind"],
            "model": "",
            "model_digest": "",
            "ollama_version": "0.40.21 (operational per user logs; no model run yet)",
            "generation_status": "NOT_RUN",
            "validation_status": "NOT_RUN",
            "final_status": "NOT_RUN",
            "error_code": "LOCAL_MODEL_NOT_VERIFIED",
            "provider_attempt_count": 0,
            "provider_response_count": 0,
            "valid_response_count": 0,
            "rejected_response_count": 0,
            "provider_error_count": 0,
            "abstention_count": 0,
            "rendered_generation_count": 0,
            "output_rejected_generation_count": 0,
            "context_budget_error_count": 0,
            "provider_elapsed_ms": "",
            "generation_duration_ms": "",
            "pipeline_duration_ms": "",
            "load_duration_ms": "",
            "input_tokens": "",
            "output_tokens": "",
            "gpu_memory_used_before_mb": "",
            "gpu_memory_used_after_mb": "",
            "gpu_memory_total_mb": "",
            "system_ram_available_before_mb": "",
            "system_ram_available_after_mb": "",
            "ollama_rss_after_mb": "",
            "semantic_review_required": "",
            "csv_schema_version": 2,
            "failure_stage": "not_run",
            "rejection_category": "not_run",
            "error_field": "",
            "done_reason": "",
            "request_bytes": "",
            "system_prompt_bytes": "",
            "context_payload_bytes": "",
            "schema_bytes": "",
            "estimated_input_tokens": "",
            "input_token_budget": "",
            "output_token_reserve": "",
            "budget_estimate_method": "",
        }
        for scenario in fixture["scenarios"]
    ]
    summary = {
        "status": "NOT_RUN",
        "csv_schema_version": 2,
        "reason": "No selected model was executed; waiting for model approval and a runnable local endpoint.",
        "scenario_count": len(rows),
        "executed_count": 0,
        "generated_count": 0,
        "model": None,
        "metrics": None,
        "failure_stage_counts": {"not_run": len(rows)},
        "rejection_category_counts": {"not_run": len(rows)},
    }
    _write_results(output_dir, rows, summary)
    return summary


def sample_hardware() -> dict[str, int | None]:
    """Return observable memory snapshots; unavailable counters remain null."""
    return {
        "gpu_memory_used_mb": _nvidia_memory("used"),
        "gpu_memory_total_mb": _nvidia_memory("total"),
        "system_ram_available_mb": _ram_available_mb(),
        "ollama_rss_mb": _ollama_rss_mb(),
    }


def _nvidia_memory(kind: str) -> int | None:
    binary = shutil.which("nvidia-smi")
    if binary is None:
        return None
    field = "memory.used" if kind == "used" else "memory.total"
    try:
        result = subprocess.run(
            [binary, f"--query-gpu={field}", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if result.returncode != 0:
            return None
        values = [int(line.strip()) for line in result.stdout.splitlines() if line.strip().isdigit()]
        return sum(values) if values else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def _ram_available_mb() -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def _ollama_rss_mb() -> int | None:
    total_kb = 0
    found = False
    try:
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                command = (entry / "comm").read_text(encoding="ascii").strip()
                if command not in {"ollama", "ollama_llama_server"}:
                    continue
                for line in (entry / "status").read_text(encoding="ascii").splitlines():
                    if line.startswith("VmRSS:"):
                        total_kb += int(line.split()[1])
                        found = True
                        break
            except (OSError, ValueError, IndexError):
                continue
    except OSError:
        return None
    return total_kb // 1024 if found else None


def _summarize(
    rows: list[dict[str, object]],
    model_metadata: dict[str, object],
    ollama_version: str,
) -> dict[str, Any]:
    def positive_elapsed(row: dict[str, object]) -> float | None:
        raw_value = row.get("provider_elapsed_ms")
        try:
            value = float(raw_value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None
        return value if value > 0 else None

    successful_latencies = [
        latency
        for row in rows
        if row.get("valid_response_count") == 1
        if (latency := positive_elapsed(row)) is not None
    ]
    failed_latencies = [
        latency
        for row in rows
        if row.get("provider_error_count") == 1
        if (latency := positive_elapsed(row)) is not None
    ]
    return {
        "status": "EXECUTED",
        "csv_schema_version": 2,
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "scenario_count": len(rows),
        "executed_count": sum(row["generation_status"] != "NOT_RUN" for row in rows),
        "generated_count": sum(row["generation_status"] == "generated" for row in rows),
        "rendered_count": sum(row["final_status"] == "rendered" for row in rows),
        "provider_error_count": sum(row["generation_status"] == "provider_error" for row in rows),
        "provider_attempt_count": sum(int(row.get("provider_attempt_count", 0) or 0) for row in rows),
        "provider_response_count": sum(int(row.get("provider_response_count", 0) or 0) for row in rows),
        "valid_response_count": sum(int(row.get("valid_response_count", 0) or 0) for row in rows),
        "rejected_response_count": sum(int(row.get("rejected_response_count", 0) or 0) for row in rows),
        "abstention_count": sum(int(row.get("abstention_count", 0) or 0) for row in rows),
        "rendered_generation_count": sum(int(row.get("rendered_generation_count", 0) or 0) for row in rows),
        "output_rejected_generation_count": sum(
            int(row.get("output_rejected_generation_count", 0) or 0) for row in rows
        ),
        "context_budget_error_count": sum(int(row.get("context_budget_error_count", 0) or 0) for row in rows),
        "context_window_error_count": sum(
            row.get("error_code") == "context_exceeds_configured_window" for row in rows
        ),
        "failure_stage_counts": _count_nonempty(rows, "failure_stage"),
        "rejection_category_counts": _count_nonempty(rows, "rejection_category"),
        "model": model_metadata,
        "ollama_version": ollama_version,
        "metrics": {
            "mean_successful_provider_elapsed_ms": mean(successful_latencies) if successful_latencies else None,
            "max_successful_provider_elapsed_ms": max(successful_latencies) if successful_latencies else None,
            "successful_provider_calls_with_positive_latency": len(successful_latencies),
            "mean_failed_provider_elapsed_ms": mean(failed_latencies) if failed_latencies else None,
            "failed_provider_calls_with_positive_latency": len(failed_latencies),
            "semantic_quality": "REQUIRES_HUMAN_REVIEW",
            "duration_definitions": {
                "provider_elapsed_ms": "wall time in provider, including local inventory check and response parsing",
                "generation_duration_ms": "Ollama-reported total_duration for a received generation response",
                "pipeline_duration_ms": "wall time around FinancialGenerationPipeline.generate",
            },
            "memory_measurement": "before/after snapshots; not peak allocation",
        },
    }


def _write_results(output_dir: Path, rows: list[dict[str, object]], summary: dict[str, Any]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "ollama_benchmark_results.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    (output_dir / "ollama_benchmark_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _count_nonempty(rows: list[dict[str, object]], field_name: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        value = row.get(field_name)
        if isinstance(value, str) and value:
            counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def _benchmark_failure_stage(status: str, outcome: GenerationOutcome | None) -> str:
    if status == "context_budget_exceeded":
        return "context_budget"
    if status == "context_not_usable":
        return "context_build"
    if status == "output_rejected":
        return "output_validation"
    return outcome.failure_stage if outcome else ""


def _benchmark_rejection_category(status: str, outcome: GenerationOutcome | None) -> str:
    if status == "context_budget_exceeded":
        return "context_budget"
    if status == "context_not_usable":
        return "context_unusable"
    if status == "output_rejected":
        return "output_validation"
    return outcome.rejection_category if outcome else ""


def _write_report(path: Path, rows: list[dict[str, object]], summary: dict[str, Any]) -> None:
    mean_elapsed = summary["metrics"]["mean_successful_provider_elapsed_ms"]
    lines = [
        "# VANTIQ local Ollama benchmark",
        "",
        f"**Statut :** `{summary['status']}`",
        f"**Scénarios exécutés :** {summary['executed_count']}/{summary['scenario_count']}",
        f"**Modèle :** `{summary['model'].get('name', '')}`",
        f"**Digest :** `{summary['model'].get('digest', '')}`",
        f"**Version Ollama :** `{summary['ollama_version']}`",
        "",
        "Les scénarios utilisent uniquement les fixtures synthétiques versionnées du dépôt. "
        "Le résultat final est rendu par le pipeline déterministe. La validité mécanique ne constitue "
        "pas une validation sémantique; une revue humaine reste requise.",
        "CSV schema version 2 ajoute les champs d'étape et de catégorie d'échec, de champ concerné, "
        "de `done_reason`, de tailles UTF-8 de requête et de composants, et d'estimation d'entrée. "
        "Les anciennes colonnes sont conservées; une valeur vide signifie que la mesure n'était pas disponible.",
        "",
        "Compteurs provider et durées : "
        f"tentatives `{summary['provider_attempt_count']}`, réponses reçues `{summary['provider_response_count']}`, "
        f"valides `{summary['valid_response_count']}`, rejetées `{summary['rejected_response_count']}`, "
        f"erreurs provider `{summary['provider_error_count']}`, abstentions `{summary['abstention_count']}`, "
        f"générations rendues `{summary['rendered_generation_count']}`, rejetées par le validateur final "
        f"`{summary['output_rejected_generation_count']}`, budgets de contexte dépassés "
        f"`{summary['context_budget_error_count']}`.",
        f"Durée provider moyenne des réponses valides (strictement positive) : `{mean_elapsed}` ms; "
        f"échecs mesurés : `{summary['metrics']['failed_provider_calls_with_positive_latency']}`.",
        "La durée provider est distincte de `generation_duration_ms` (mesure Ollama) et de `pipeline_duration_ms`.",
        "Les mesures mémoire sont des instantanés avant/après et ne représentent pas un pic d'allocation.",
        "Les champs GPU restent vides lorsque `nvidia-smi` n'est pas utilisable.",
        "",
        "| Scénario | Langue | Génération | Validation | Rendu | Tentatives | Réponses | Rejetées | "
        "Provider ms | Pipeline ms | Revue humaine |",
        "|---|---|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    lines.extend(
        f"| {row['scenario_id']} | {row['language']} | {row['generation_status']} | "
        f"{row['validation_status']} | {row['final_status']} | {row['provider_attempt_count']} | "
        f"{row['provider_response_count']} | {row['rejected_response_count']} | "
        f"{row['provider_elapsed_ms']} | {row['pipeline_duration_ms']} | "
        f"{row['semantic_review_required']} |"
        for row in rows
    )
    lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def _ollama_cli_version() -> str:
    binary = shutil.which("ollama")
    if binary is None:
        return "unknown"
    try:
        result = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    for line in (result.stdout + result.stderr).splitlines():
        if "version" in line.lower() and len(line) < 120:
            return line.strip()
    return "unknown"


def _env(name: str, default: str) -> str:
    import os

    return os.environ.get(name, default)


def _env_int(name: str, default: int) -> int:
    import os

    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        raise ValueError(f"{name} doit être un entier.") from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--plan-only",
        action="store_true",
        help="écrire les scénarios marqués NOT_RUN sans service local",
    )
    args = parser.parse_args()
    if args.plan_only:
        print(json.dumps(write_not_run_manifest(), ensure_ascii=False, indent=2))
        return
    print(json.dumps(run_ollama_benchmark(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
