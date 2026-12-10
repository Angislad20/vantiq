"""Chargement et sélection déterministe des observations normalisées (Phase 2).

Ce module lit exclusivement `filtisac_financial_data_clean.csv` (ou tout DataFrame
conforme à son schéma) sans jamais modifier les montants originaux ni imputer de zéro.
Il est conçu pour supporter plusieurs entreprises (`entity_id`) et plusieurs exercices.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd

CSV_ENCODING = "utf-8-sig"

REQUIRED_CLEAN_COLUMNS: tuple[str, ...] = (
    "observation_id",
    "entity_id",
    "entity_name",
    "fiscal_year",
    "period_end",
    "statement",
    "metric_code",
    "reported_label",
    "amount_reported",
    "currency_code",
    "scale_to_xof",
    "unit_label",
    "period_role",
    "source_document_id",
    "page_number",
    "section",
    "raw_value",
    "extraction_method",
    "verification_status",
    "missing_status",
    "quality_note",
    "document_fiscal_year",
    "is_primary_source",
    "value_nature",
    "unit_confirmed",
    "normalization_status",
    "amount_xof",
    "percentage_value",
    "per_share_xof",
    "rounding_precision_xof",
    "is_isolated",
    "isolation_reason",
    "n_checks",
    "worst_check_status",
    "flagged_check_ids",
)

NATURE_MONETARY = "monetary_amount"
NATURE_PERCENTAGE = "percentage"
NATURE_PER_SHARE = "per_share_amount"


def _parse_optional_decimal(raw: str, field_name: str, obs_id: str) -> Decimal | None:
    text = raw.strip()
    if text == "":
        return None
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"Valeur décimale invalide dans {field_name} pour {obs_id}: {raw!r}") from exc


@dataclass(frozen=True)
class Observation:
    """Observation immuable issue de la couche normalisée Phase 2."""

    observation_id: str
    entity_id: str
    entity_name: str
    fiscal_year: int
    period_end: str
    statement: str
    metric_code: str
    reported_label: str
    amount_reported: Decimal | None
    currency_code: str
    scale_to_xof: int | None
    unit_label: str
    period_role: str
    source_document_id: str
    page_number: int
    section: str
    raw_value: str
    extraction_method: str
    verification_status: str
    missing_status: str
    quality_note: str
    document_fiscal_year: int
    is_primary_source: bool
    value_nature: str
    unit_confirmed: str
    normalization_status: str
    amount_xof: Decimal | None
    percentage_value: Decimal | None
    per_share_xof: Decimal | None
    rounding_precision_xof: Decimal | None
    is_isolated: bool
    isolation_reason: str
    n_checks: int
    worst_check_status: str
    flagged_check_ids: tuple[str, ...]

    @property
    def is_unit_confirmed_monetary(self) -> bool:
        return (
            self.value_nature == NATURE_MONETARY
            and self.unit_confirmed == "true"
            and not self.is_isolated
            and self.normalization_status != "isolated_unit_unconfirmed"
        )

    @property
    def has_reported_monetary_value(self) -> bool:
        return self.is_unit_confirmed_monetary and self.missing_status == "reported" and self.amount_xof is not None

    @property
    def substantive_flagged_checks(self) -> tuple[str, ...]:
        """Contrôles Phase 2 signalés hors simples absences de 2e document (`XD-SINGLE-*`) ou de signe sur vide."""
        out: list[str] = []
        for cid in self.flagged_check_ids:
            if cid.startswith("XD-SINGLE-"):
                continue
            out.append(cid)
        return tuple(out)

    def provenance_tag(self) -> str:
        return (
            f"{self.observation_id}({self.source_document_id}#p{self.page_number}:{self.section}[FY{self.fiscal_year}])"
        )


@dataclass(frozen=True)
class SelectionResult:
    """Résultat traçable de la recherche d'un poste comptable pour `(entity_id, fiscal_year)`."""

    entity_id: str
    fiscal_year: int
    statement: str
    metric_code: str
    expected_nature: str
    observation: Observation | None
    comparative_observations: tuple[Observation, ...] = ()
    status: str = "ok"  # Statuts possibles : "ok", "absent", "missing_value", "unit_unconfirmed", "nature_mismatch".
    reason: str = ""

    @property
    def is_usable(self) -> bool:
        return self.status == "ok" and self.observation is not None

    @property
    def value_xof(self) -> Decimal | None:
        if not self.is_usable or self.observation is None:
            return None
        return self.observation.amount_xof

    @property
    def used_comparative_fallback(self) -> bool:
        return self.observation is not None and not self.observation.is_primary_source


class FinancialDataset:
    """Catalogue multi-entités et multi-exercices d'observations financières normalisées."""

    def __init__(self, observations: list[Observation]) -> None:
        self._observations: tuple[Observation, ...] = tuple(observations)
        self._by_id: dict[str, Observation] = {}
        grouped: dict[tuple[str, int, str, str], list[Observation]] = defaultdict(list)
        entities: dict[str, str] = {}
        years_by_entity: dict[str, set[int]] = defaultdict(set)

        for obs in self._observations:
            if obs.observation_id in self._by_id:
                raise ValueError(f"observation_id dupliqué : {obs.observation_id}")
            self._by_id[obs.observation_id] = obs
            entities[obs.entity_id] = obs.entity_name
            years_by_entity[obs.entity_id].add(obs.fiscal_year)
            grouped[(obs.entity_id, obs.fiscal_year, obs.statement, obs.metric_code)].append(obs)

        self._entities = dict(sorted(entities.items()))
        self._years_by_entity = {eid: tuple(sorted(yrs)) for eid, yrs in years_by_entity.items()}
        self._grouped: dict[tuple[str, int, str, str], tuple[Observation, ...]] = {
            key: tuple(sorted(items, key=lambda o: (not o.is_primary_source, o.document_fiscal_year, o.observation_id)))
            for key, items in grouped.items()
        }

    @property
    def observations(self) -> tuple[Observation, ...]:
        return self._observations

    def list_entities(self) -> list[str]:
        return list(self._entities.keys())

    def entity_name(self, entity_id: str) -> str:
        return self._entities[entity_id]

    def list_fiscal_years(self, entity_id: str) -> list[int]:
        return list(self._years_by_entity.get(entity_id, ()))

    def get_by_id(self, observation_id: str) -> Observation:
        return self._by_id[observation_id]

    def has_metric(self, entity_id: str, statement: str, metric_code: str) -> bool:
        return any(
            o.entity_id == entity_id and o.statement == statement and o.metric_code == metric_code
            for o in self._observations
        )

    def select(
        self,
        entity_id: str,
        fiscal_year: int,
        statement: str,
        metric_code: str,
        expected_nature: str = NATURE_MONETARY,
    ) -> SelectionResult:
        """Sélectionne l'observation canonique d'un poste sans jamais convertir ni imputer.

        Priorité :
            1. Source primaire (`is_primary_source=true`, c.-à-d. `period_role=current`).
            2. À défaut (ex. exercice comparatif 2021 sans PDF 2021), source comparative
               au `document_fiscal_year` le plus proche, explicitement tracée.
        """
        candidates = self._grouped.get((entity_id, fiscal_year, statement, metric_code), ())
        if not candidates:
            return SelectionResult(
                entity_id=entity_id,
                fiscal_year=fiscal_year,
                statement=statement,
                metric_code=metric_code,
                expected_nature=expected_nature,
                observation=None,
                status="absent",
                reason=f"Aucune observation pour {statement}.{metric_code} sur l'exercice {fiscal_year}.",
            )

        chosen = candidates[0]
        others = candidates[1:]

        if chosen.value_nature != expected_nature:
            return SelectionResult(
                entity_id=entity_id,
                fiscal_year=fiscal_year,
                statement=statement,
                metric_code=metric_code,
                expected_nature=expected_nature,
                observation=chosen,
                comparative_observations=others,
                status="nature_mismatch",
                reason=(
                    f"Nature incompatible pour {chosen.observation_id} ({statement}.{metric_code}) : "
                    f"{chosen.value_nature!r} au lieu de {expected_nature!r} (mélange d'unités interdit)."
                ),
            )

        if expected_nature == NATURE_MONETARY and (chosen.unit_confirmed != "true" or chosen.is_isolated):
            detail = (
                chosen.isolation_reason or f"unit_label={chosen.unit_label!r}, unit_confirmed={chosen.unit_confirmed!r}"
            )
            return SelectionResult(
                entity_id=entity_id,
                fiscal_year=fiscal_year,
                statement=statement,
                metric_code=metric_code,
                expected_nature=expected_nature,
                observation=chosen,
                comparative_observations=others,
                status="unit_unconfirmed",
                reason=f"Observation {chosen.observation_id} exclue (unité non confirmée) : {detail}",
            )

        if expected_nature == NATURE_PER_SHARE and (chosen.unit_confirmed != "true" or chosen.is_isolated):
            return SelectionResult(
                entity_id=entity_id,
                fiscal_year=fiscal_year,
                statement=statement,
                metric_code=metric_code,
                expected_nature=expected_nature,
                observation=chosen,
                comparative_observations=others,
                status="unit_unconfirmed",
                reason=f"Observation par action {chosen.observation_id} exclue (unité non confirmée).",
            )

        if chosen.missing_status != "reported":
            return SelectionResult(
                entity_id=entity_id,
                fiscal_year=fiscal_year,
                statement=statement,
                metric_code=metric_code,
                expected_nature=expected_nature,
                observation=chosen,
                comparative_observations=others,
                status="missing_value",
                reason=(
                    f"Observation {chosen.observation_id} ({statement}.{metric_code}, FY{fiscal_year}) "
                    f"non chiffrée (missing_status={chosen.missing_status!r}) : jamais remplacée par zéro."
                ),
            )

        target_value = (
            chosen.amount_xof
            if expected_nature == NATURE_MONETARY
            else chosen.percentage_value
            if expected_nature == NATURE_PERCENTAGE
            else chosen.per_share_xof
        )
        if target_value is None:
            return SelectionResult(
                entity_id=entity_id,
                fiscal_year=fiscal_year,
                statement=statement,
                metric_code=metric_code,
                expected_nature=expected_nature,
                observation=chosen,
                comparative_observations=others,
                status="missing_value",
                reason=(
                    f"Observation {chosen.observation_id} ({statement}.{metric_code}, FY{fiscal_year}) "
                    "dépourvue de valeur normalisée."
                ),
            )

        return SelectionResult(
            entity_id=entity_id,
            fiscal_year=fiscal_year,
            statement=statement,
            metric_code=metric_code,
            expected_nature=expected_nature,
            observation=chosen,
            comparative_observations=others,
            status="ok",
        )


def dataframe_to_dataset(df: pd.DataFrame) -> FinancialDataset:
    """Convertit un DataFrame au schéma `filtisac_financial_data_clean.csv` en `FinancialDataset`."""
    missing_cols = [c for c in REQUIRED_CLEAN_COLUMNS if c not in df.columns]
    if missing_cols:
        raise ValueError(f"Colonnes manquantes dans le jeu de données normalisé : {missing_cols}")

    observations: list[Observation] = []
    for row in df.to_dict(orient="records"):
        oid = str(row["observation_id"]).strip()
        flagged_raw = str(row["flagged_check_ids"]).strip()
        flagged = tuple(c for c in flagged_raw.split(";") if c) if flagged_raw else ()
        scale_raw = str(row["scale_to_xof"]).strip()
        obs = Observation(
            observation_id=oid,
            entity_id=str(row["entity_id"]).strip(),
            entity_name=str(row["entity_name"]).strip(),
            fiscal_year=int(str(row["fiscal_year"]).strip()),
            period_end=str(row["period_end"]).strip(),
            statement=str(row["statement"]).strip(),
            metric_code=str(row["metric_code"]).strip(),
            reported_label=str(row["reported_label"]).strip(),
            amount_reported=_parse_optional_decimal(str(row["amount_reported"]), "amount_reported", oid),
            currency_code=str(row["currency_code"]).strip(),
            scale_to_xof=int(scale_raw) if scale_raw != "" else None,
            unit_label=str(row["unit_label"]).strip(),
            period_role=str(row["period_role"]).strip(),
            source_document_id=str(row["source_document_id"]).strip(),
            page_number=int(str(row["page_number"]).strip()),
            section=str(row["section"]).strip(),
            raw_value=str(row["raw_value"]),
            extraction_method=str(row["extraction_method"]).strip(),
            verification_status=str(row["verification_status"]).strip(),
            missing_status=str(row["missing_status"]).strip(),
            quality_note=str(row["quality_note"]).strip(),
            document_fiscal_year=int(str(row["document_fiscal_year"]).strip()),
            is_primary_source=str(row["is_primary_source"]).strip().lower() == "true",
            value_nature=str(row["value_nature"]).strip(),
            unit_confirmed=str(row["unit_confirmed"]).strip().lower(),
            normalization_status=str(row["normalization_status"]).strip(),
            amount_xof=_parse_optional_decimal(str(row["amount_xof"]), "amount_xof", oid),
            percentage_value=_parse_optional_decimal(str(row["percentage_value"]), "percentage_value", oid),
            per_share_xof=_parse_optional_decimal(str(row["per_share_xof"]), "per_share_xof", oid),
            rounding_precision_xof=_parse_optional_decimal(
                str(row["rounding_precision_xof"]), "rounding_precision_xof", oid
            ),
            is_isolated=str(row["is_isolated"]).strip().lower() == "true",
            isolation_reason=str(row["isolation_reason"]).strip(),
            n_checks=int(str(row["n_checks"]).strip() or "0"),
            worst_check_status=str(row["worst_check_status"]).strip(),
            flagged_check_ids=flagged,
        )
        observations.append(obs)

    return FinancialDataset(observations)


def load_clean_dataset(csv_path: Path | str) -> FinancialDataset:
    """Charge `filtisac_financial_data_clean.csv` en préservant toutes les chaînes exactes."""
    path = Path(csv_path)
    df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding=CSV_ENCODING)
    return dataframe_to_dataset(df)
