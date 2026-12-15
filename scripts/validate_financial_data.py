#!/usr/bin/env python3
"""Validation déterministe des données financières FILTISAC CI.

Construit une couche de données normalisée et exécute des contrôles comptables
déterministes à partir de l'extraction.

Entrées:
 data/processed/phase1/filtisac_financial_data.csv
 data/processed/phase1/extraction_anomalies.csv

Sorties:
 data/processed/validation/filtisac_financial_data_clean.csv
 data/processed/validation/financial_validation_checks.csv
 data/processed/validation/DATA_VALIDATION_REPORT.md

Usage:
.venv/bin/python scripts/validate_financial_data.py [--root CHEMIN]

Principes:
 * amount_reported et raw_value ne sont jamais modifiés (vérifié par assertion);
 * aucun tiret ni cellule vide n'est converti en zéro;
 * tous les calculs utilisent decimal.Decimal (arithmétique exacte);
 * aucune anomalie n'est arbitrée: chaque écart est consigné tel quel.
"""

from __future__ import annotations

import argparse
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pandas as pd

SOURCE_FILE = "data/processed/phase1/filtisac_financial_data.csv"
ANOMALY_FILE = "data/processed/phase1/extraction_anomalies.csv"
DICTIONARY_FILE = "docs/data-dictionary.md"
UNDERSTANDING_FILE = "archive/phase1/data-understanding.md"
QUALITY_REPORT_FILE = "archive/phase1/extraction-quality-report.md"
CLEAN_FILE = "data/processed/validation/filtisac_financial_data_clean.csv"
CHECKS_FILE = "data/processed/validation/financial_validation_checks.csv"
REPORT_FILE = "data/processed/validation/DATA_VALIDATION_REPORT.md"

CSV_ENCODING = "utf-8-sig"
CSV_LINE_TERMINATOR = "\r\n"

# Unités monétaires considérées comme confirmées : libellé -> échelle attendue.
CONFIRMED_MONETARY_UNITS = {"kFCFA": 1000, "FCFA": 1}
PER_SHARE_UNITS = {"FCFA/action": 1}
PERCENT_UNITS = {"%"}

HALF = Decimal("0.5")
DOC_YEAR_RE = re.compile(r"exercice_(\d{4})")

# Statuts de contrôle (codes CSV) et libellés français.
PASS = "pass"
PASS_COND = "pass_conditional"
MINOR = "minor_difference"
BLOCK = "blocking_failure"
NOT_EXEC = "not_executable"
STATUS_ORDER = [PASS, PASS_COND, MINOR, BLOCK, NOT_EXEC]
STATUS_FR = {
    PASS: "réussi",
    PASS_COND: "réussi sous réserve",
    MINOR: "écart mineur",
    BLOCK: "anomalie bloquante",
    NOT_EXEC: "non exécutable",
}
# Gravité utilisée pour qualifier une observation (plus grand = plus grave).
STATUS_RANK = {PASS: 0, PASS_COND: 1, NOT_EXEC: 2, MINOR: 3, BLOCK: 4}

REQ = {
    "R1": "R1 Total actif = Total passif",
    "R2": "R2 Sommes des postes du bilan",
    "R3": "R3 Sous-totaux du compte de résultat",
    "R4": "R4 Résultat d'exploitation + résultat financier = RAO",
    "R5": "R5 Trésorerie d'ouverture + variation = trésorerie de clôture",
    "R6": "R6 Trésorerie nette du bilan vs trésorerie de clôture des flux",
    "R7": "R7 Cohérence des comparatifs entre documents",
    "R8": "R8 Contrôles complémentaires (flux, rubriques croisées, affectation, signes)",
}

# Correspondance documentée pour la comparaison inter-documents uniquement :
# la ligne côté produits « Variation de stock » (2022/2023) et « Production
# stockée » (2024) occupent la même position dans le bloc produits.
COMPARISON_KEY_MAP = {("income_statement", "stored_production"): "inventory_change_income"}

CHECK_COLUMNS = [
    "check_id",
    "requirement",
    "check_family",
    "check_name",
    "formula",
    "fiscal_year",
    "document_fiscal_years",
    "source_document_ids",
    "observation_ids",
    "inputs_detail",
    "excluded_inputs",
    "comparison_unit",
    "lhs_value",
    "rhs_value",
    "difference",
    "abs_difference",
    "precision",
    "n_rounded_terms",
    "tolerance",
    "display_unit",
    "difference_display",
    "tolerance_display",
    "relative_difference_pct",
    "status",
    "result_category",
    "reason",
    "related_phase1_anomalies",
]

NEW_CLEAN_COLUMNS = [
    "observation_id",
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
]


# --------------------------------------------------------------------------- #
# Utilitaires de format
# --------------------------------------------------------------------------- #
def dec_to_str(value: Decimal | None) -> str:
    """Représentation décimale exacte, sans exposant ; vide si None."""
    if value is None:
        return ""
    if value == value.to_integral_value():
        return str(int(value))
    return format(value.normalize(), "f")


def fr_number(value: Decimal | int | None) -> str:
    """Format lisible français (espaces de milliers, virgule décimale)."""
    if value is None:
        return "—"
    value = Decimal(value)
    sign = "-" if value < 0 else ""
    value = abs(value)
    integer = int(value)
    frac = value - integer
    text = f"{integer:,}".replace(",", " ")
    if frac:
        text += "," + format(frac.normalize(), "f").split(".")[1]
    return sign + text


def unit_display(precision_xof: Decimal) -> tuple[str, Decimal]:
    """Unité d'affichage d'un contrôle selon la précision la plus grossière."""
    if precision_xof >= 1000:
        return "kFCFA", Decimal(1000)
    if precision_xof >= 1:
        return "FCFA", Decimal(1)
    return "FCFA/action", Decimal(1)


def round_to(value: Decimal, precision: Decimal) -> Decimal:
    """Arrondi au multiple de `precision`, demi-unité éloignée de zéro (type tableur)."""
    return (value / precision).quantize(Decimal(1), rounding=ROUND_HALF_UP) * precision


# --------------------------------------------------------------------------- #
# Observations
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Obs:
    obs_id: str
    doc_year: int
    fiscal_year: int
    statement: str
    metric: str
    label: str
    value: Decimal | None
    missing_status: str
    unit_label: str
    value_nature: str
    unit_confirmed: bool
    scale: int | None
    precision_xof: Decimal | None
    source: str
    raw: str

    @property
    def xof(self) -> Decimal | None:
        if self.value is None or self.scale is None or not self.unit_confirmed:
            return None
        return self.value * self.scale

    def ref(self) -> str:
        return f"{self.metric} [D{self.doc_year}/FY{self.fiscal_year}/{self.obs_id}]"

    def shown(self) -> str:
        if self.value is None:
            return f"{self.missing_status} (non imputé)"
        return f"{fr_number(self.value)} {self.unit_label}"


@dataclass(frozen=True)
class Term:
    coef: int
    statement: str
    metrics: tuple[str, ...]
    doc: int
    fy: int
    optional: bool = False

    def describe(self) -> str:
        return f"{'/'.join(self.metrics)} [{self.statement}, D{self.doc}/FY{self.fy}]"


def term(coef: int, statement: str, metrics: str | tuple[str, ...], doc: int, fy: int, optional: bool = False) -> Term:
    if isinstance(metrics, str):
        metrics = (metrics,)
    return Term(coef, statement, metrics, doc, fy, optional)


def classify_row(row: pd.Series) -> dict:
    """Détermine la nature de la valeur, la confirmation d'unité et la normalisation."""
    unit = row["unit_label"]
    scale_txt = row["scale_to_xof"]
    currency = row["currency_code"]
    reported = row["missing_status"] == "reported" and row["amount_reported"] != ""
    value = Decimal(row["amount_reported"]) if reported else None

    out = {
        "value_nature": "",
        "unit_confirmed": "",
        "normalization_status": "",
        "amount_xof": "",
        "percentage_value": "",
        "per_share_xof": "",
        "rounding_precision_xof": "",
        "is_isolated": "false",
        "isolation_reason": "",
    }
    if unit in PERCENT_UNITS:
        out["value_nature"] = "percentage"
        out["unit_confirmed"] = "not_applicable"
        if value is None:
            out["normalization_status"] = "missing_not_imputed"
        else:
            out["normalization_status"] = "percentage_kept_separate"
            out["percentage_value"] = dec_to_str(value)
        return out

    if unit in PER_SHARE_UNITS:
        out["value_nature"] = "per_share_amount"
        ok = currency == "XOF" and scale_txt == str(PER_SHARE_UNITS[unit])
        out["unit_confirmed"] = "true" if ok else "false"
        if not ok:
            out.update(
                normalization_status="isolated_unit_unconfirmed",
                is_isolated="true",
                isolation_reason="Unité par action incohérente avec l'échelle ou la devise.",
            )
        elif value is None:
            out["normalization_status"] = "missing_not_imputed"
        else:
            out["normalization_status"] = "per_share_kept_separate"
            out["per_share_xof"] = dec_to_str(value * PER_SHARE_UNITS[unit])
            decimals = len(row["raw_value"].split(",")[1]) if "," in row["raw_value"] else 0
            out["rounding_precision_xof"] = dec_to_str(Decimal(1).scaleb(-decimals))
        return out

    out["value_nature"] = "monetary_amount"
    expected_scale = CONFIRMED_MONETARY_UNITS.get(unit)
    confirmed = expected_scale is not None and scale_txt == str(expected_scale) and currency == "XOF"
    out["unit_confirmed"] = "true" if confirmed else "false"
    if not confirmed:
        out["normalization_status"] = "isolated_unit_unconfirmed"
        out["is_isolated"] = "true"
        out["isolation_reason"] = (
            f"Unité non confirmée (« {unit} ») : en-tête « MONTANTS » sans unité imprimée ; "
            "hypothèse FCFA non validée (voir A008/A009). amount_xof non calculé."
        )
        return out
    out["rounding_precision_xof"] = str(expected_scale)
    if value is None:
        out["normalization_status"] = "missing_not_imputed"
        return out
    out["normalization_status"] = "normalized_xof"
    out["amount_xof"] = dec_to_str(value * expected_scale)
    return out


def build_clean_layer(src: pd.DataFrame) -> pd.DataFrame:
    clean = src.copy()
    clean.insert(0, "observation_id", [f"OBS-{i + 1:04d}" for i in range(len(clean))])
    doc_years = clean["source_document_id"].str.extract(DOC_YEAR_RE)[0]
    if doc_years.isna().any():
        raise ValueError("Exercice du document source introuvable pour certaines lignes.")
    clean["document_fiscal_year"] = doc_years
    clean["is_primary_source"] = (clean["period_role"] == "current").map({True: "true", False: "false"})
    derived = pd.DataFrame([classify_row(r) for _, r in src.iterrows()], index=clean.index)
    return pd.concat([clean, derived], axis=1)


def index_observations(clean: pd.DataFrame) -> dict[tuple, Obs]:
    index: dict[tuple, Obs] = {}
    for _, r in clean.iterrows():
        value = Decimal(r["amount_reported"]) if r["amount_reported"] != "" else None
        if r["missing_status"] != "reported":
            value = None
        prec = r["rounding_precision_xof"]
        obs = Obs(
            obs_id=r["observation_id"],
            doc_year=int(r["document_fiscal_year"]),
            fiscal_year=int(r["fiscal_year"]),
            statement=r["statement"],
            metric=r["metric_code"],
            label=r["reported_label"],
            value=value,
            missing_status=r["missing_status"],
            unit_label=r["unit_label"],
            value_nature=r["value_nature"],
            unit_confirmed=r["unit_confirmed"] in ("true", "not_applicable"),
            scale=int(r["scale_to_xof"]) if r["scale_to_xof"] else None,
            precision_xof=Decimal(prec) if prec else None,
            source=r["source_document_id"],
            raw=r["raw_value"],
        )
        key = (obs.doc_year, obs.fiscal_year, obs.statement, obs.metric)
        if key in index:
            raise ValueError(f"Clé d'observation non unique : {key}")
        index[key] = obs
    return index


# --------------------------------------------------------------------------- #
# Moteur de contrôles
# --------------------------------------------------------------------------- #
class Validator:
    def __init__(self, obs_index: dict[tuple, Obs]):
        self.obs = obs_index
        self.records: list[dict] = []
        self.obs_checks: dict[str, list[tuple[str, str]]] = defaultdict(list)

    # -- accès ------------------------------------------------------------- #
    def get(self, doc: int, fy: int, statement: str, metric: str) -> Obs | None:
        return self.obs.get((doc, fy, statement, metric))

    def resolve(self, t: Term) -> Obs | None:
        found = [o for m in t.metrics if (o := self.get(t.doc, t.fy, t.statement, m))]
        if len(found) > 1:
            raise ValueError(f"Alternatives ambiguës pour {t.describe()}")
        return found[0] if found else None

    # -- enregistrement ---------------------------------------------------- #
    def add(
        self,
        *,
        cid: str,
        requirement: str,
        family: str,
        name: str,
        formula: str,
        fiscal_year: int | str,
        observations: list[Obs],
        status: str,
        reason: str,
        inputs_detail: str = "",
        excluded: list[Obs] | None = None,
        lhs: Decimal | None = None,
        rhs: Decimal | None = None,
        diff: Decimal | None = None,
        precision: Decimal | None = None,
        n_terms: int | None = None,
        tol: Decimal | None = None,
        anomaly_reference: str = "",
        comparison_unit: str = "",
        display: tuple[str, Decimal] | None = None,
    ) -> None:
        if any(r["check_id"] == cid for r in self.records):
            raise ValueError(f"check_id dupliqué : {cid}")
        excluded = excluded or []
        all_obs = list(dict.fromkeys(observations + excluded))
        if display is None and precision is not None:
            display = unit_display(precision)
        unit, divisor = display if display else ("", Decimal(1))
        rel = ""
        if diff is not None and diff != 0:
            base = max(abs(lhs or Decimal(0)), abs(rhs or Decimal(0)))
            if base:
                rel = dec_to_str((abs(diff) / base * 100).quantize(Decimal("0.000001")))
        elif diff is not None:
            rel = "0"
        self.records.append(
            {
                "check_id": cid,
                "requirement": REQ[requirement],
                "check_family": family,
                "check_name": name,
                "formula": formula,
                "fiscal_year": str(fiscal_year),
                "document_fiscal_years": ";".join(sorted({str(o.doc_year) for o in all_obs})),
                "source_document_ids": ";".join(sorted({o.source for o in all_obs})),
                "observation_ids": ";".join(o.obs_id for o in all_obs),
                "inputs_detail": inputs_detail or "; ".join(f"{o.ref()} = {o.shown()}" for o in all_obs),
                "excluded_inputs": "; ".join(f"{o.ref()} = {o.missing_status}" for o in excluded),
                "comparison_unit": comparison_unit if lhs is not None or rhs is not None else "",
                "lhs_value": dec_to_str(lhs),
                "rhs_value": dec_to_str(rhs),
                "difference": dec_to_str(diff),
                "abs_difference": dec_to_str(abs(diff)) if diff is not None else "",
                "precision": dec_to_str(precision),
                "n_rounded_terms": "" if n_terms is None else str(n_terms),
                "tolerance": dec_to_str(tol),
                "display_unit": unit,
                "difference_display": f"{fr_number(diff / divisor)} {unit}" if diff is not None else "",
                "tolerance_display": f"{fr_number(tol / divisor)} {unit}" if tol is not None else "",
                "relative_difference_pct": rel,
                "status": status,
                "result_category": STATUS_FR[status],
                "reason": " ".join(reason.split()),
                "related_phase1_anomalies": anomaly_reference,
            }
        )
        for o in all_obs:
            self.obs_checks[o.obs_id].append((cid, status))

    # -- contrôle d'égalité arithmétique ----------------------------------- #
    def equation(
        self,
        *,
        cid: str,
        requirement: str,
        family: str,
        name: str,
        formula: str,
        fiscal_year: int,
        lhs: list[Term],
        rhs: list[Term],
        anomaly_reference: str = "",
        note: str = "",
    ) -> str:
        """Contrôle Σ(lhs) = Σ(rhs) ; différence = Σ(lhs) − Σ(rhs).

        Tolérance = 0,5 × précision la plus grossière × nombre de termes publiés
        utilisés (chaque montant publié est arrondi indépendamment).
        """
        used: dict[str, list[tuple[int, Obs]]] = {"lhs": [], "rhs": []}
        excluded: list[Obs] = []
        absent: list[str] = []
        unconfirmed: list[Obs] = []
        for side, terms in (("lhs", lhs), ("rhs", rhs)):
            for t in terms:
                o = self.resolve(t)
                if o is None:
                    if not t.optional:
                        absent.append(t.describe())
                    continue
                if not o.unit_confirmed:
                    unconfirmed.append(o)
                if o.value is None:
                    excluded.append(o)
                    continue
                used[side].append((t.coef, o))
        used_obs = [o for side in used.values() for _, o in side]

        def detail() -> str:
            parts = []
            for side in ("lhs", "rhs"):
                for coef, o in used[side]:
                    sign = "+" if coef > 0 else "−"
                    parts.append(f"{side}:{sign}{o.ref()} = {o.shown()}")
            parts += [f"exclu:{o.ref()} = {o.shown()}" for o in excluded]
            return "; ".join(parts)

        common = dict(
            cid=cid,
            requirement=requirement,
            family=family,
            name=name,
            formula=formula,
            fiscal_year=fiscal_year,
            observations=used_obs,
            excluded=excluded,
            anomaly_reference=anomaly_reference,
        )
        if unconfirmed:
            self.add(
                **common,
                status=NOT_EXEC,
                inputs_detail=detail(),
                reason="Unité non confirmée pour : "
                + ", ".join(o.ref() for o in unconfirmed)
                + ". Aucun calcul effectué. "
                + note,
            )
            return NOT_EXEC
        if absent:
            self.add(
                **common,
                status=NOT_EXEC,
                inputs_detail=detail(),
                reason="Observation(s) absente(s) du jeu de données : " + ", ".join(absent) + ". " + note,
            )
            return NOT_EXEC
        if not used["lhs"] or not used["rhs"]:
            self.add(
                **common,
                status=NOT_EXEC,
                inputs_detail=detail(),
                reason="Aucun montant publié d'un côté de l'égalité (tiret/cellule vide non imputé à zéro). " + note,
            )
            return NOT_EXEC

        coarse = max(o.precision_xof for o in used_obs)

        def val(o: Obs) -> Decimal:
            x = o.xof
            return round_to(x, coarse) if o.precision_xof < coarse else x

        lhs_sum = sum((c * val(o) for c, o in used["lhs"]), Decimal(0))
        rhs_sum = sum((c * val(o) for c, o in used["rhs"]), Decimal(0))
        diff = lhs_sum - rhs_sum
        n_terms = len(used_obs)
        tol = HALF * coarse * n_terms
        mixed = len({o.precision_xof for o in used_obs}) > 1
        reasons = []
        if mixed:
            reasons.append(
                "Précisions mixtes : termes au FCFA arrondis au kFCFA (demi-unité éloignée de zéro) avant comparaison."
            )
        if diff == 0:
            status = PASS_COND if excluded else PASS
            if excluded:
                reasons.append(
                    "Égalité obtenue en excluant des cellules non chiffrées (tiret/vide), "
                    "qui ne sont PAS imputées à zéro : la concordance suppose qu'elles "
                    "soient nulles, ce qui reste à confirmer."
                )
            else:
                reasons.append("Égalité exacte à la précision publiée.")
        elif excluded:
            status = NOT_EXEC
            reasons.append(
                "Écart non attribuable : des composantes non chiffrées (tiret/vide) "
                "pourraient l'expliquer ; aucune imputation effectuée."
            )
        elif abs(diff) <= tol:
            status = MINOR
            reasons.append(
                "Écart non nul compatible avec les arrondis des montants publiés ; conservé sans correction."
            )
        else:
            status = BLOCK
            reasons.append(
                "Écart supérieur à la tolérance d'arrondi : incohérence de source "
                "non explicable par l'arrondi ; aucune valeur arbitrée."
            )
        if note:
            reasons.append(note)
        self.add(
            **common,
            status=status,
            inputs_detail=detail(),
            comparison_unit="XOF",
            lhs=lhs_sum,
            rhs=rhs_sum,
            diff=diff,
            precision=coarse,
            n_terms=n_terms,
            tol=tol,
            reason=" ".join(reasons),
        )
        return status


# --------------------------------------------------------------------------- #
# Définition des contrôles
# --------------------------------------------------------------------------- #
BS = "balance_sheet"
IS = "income_statement"
CF = "cash_flow"
AR = "annual_revenue"
EA = "earnings_appropriation"
SP = "share_premium_distribution"
DS = "distribution_summary"

BS_ASSETS = [
    "intangible_assets",
    "tangible_assets",
    "financial_assets",
    "inventory",
    "receivables_and_similar",
    "cash_assets",
]
BS_LIABS = [
    "share_capital",
    "premiums_and_reserves",
    "net_income_balance",
    "financial_debt",
    "operating_liabilities",
    "cash_liabilities",
]
IS_EXPENSES = [
    "purchases_merchandise",
    "purchases_materials_and_other",
    "inventory_change_expense",
    "transport_expense",
    "external_services",
    "taxes_and_duties",
    "other_expenses",
]
IS_INCOME = [
    "revenue_statement",
    ("inventory_change_income", "stored_production"),
    "capitalized_production",
    "operating_subsidies",
    "other_income",
    "charge_transfers",
]

ANOMALY_CHECK_MAP = {
    ("XS-REV", 2023): "A001",
    ("XS-NI", 2023): "A002",
    ("IS-RAO", 2022): "A003",
    ("IS-RAO", 2024): "A004",
    ("CASH-BS-CF", 2022): "A005",
    ("CASH-BS-CF", 2023): "A006",
    ("CF-CLOSE", 2023): "A006",
    ("CF-OPEN-XD", 2024): "A006",
    ("CASH-BS-CF", 2024): "A007",
    ("XD-ordinary_activities_result", 2022): "A003",
    ("XD-net_cash_closing", 2023): "A006",
    ("XD-net_cash_opening", 2024): "A006",
    ("AP-NI-IS", 2024): "A012",
}


def columns_available(v: Validator) -> list[tuple[int, int]]:
    """Colonnes (document, exercice) présentes dans le jeu."""
    return sorted({(o.doc_year, o.fiscal_year) for o in v.obs.values() if o.statement in (BS, IS, CF)})


def run_statement_checks(v: Validator) -> None:
    for doc, fy in columns_available(v):
        sfx = f"FY{fy}-D{doc}"

        def p1(family: str, _fy: int = fy, _doc: int = doc) -> str:
            ref = ANOMALY_CHECK_MAP.get((family, _fy), "")
            if family == "IS-NET" and _fy == 2022 and _doc == 2023:
                ref = "A003"
            return ref

        # ---- Bilan -------------------------------------------------------- #
        v.equation(
            cid=f"BS-BAL-{sfx}",
            requirement="R1",
            family="BS-BAL",
            name="Total actif = Total passif",
            formula="total_assets = total_liabilities_and_equity",
            fiscal_year=fy,
            lhs=[term(1, BS, "total_assets", doc, fy)],
            rhs=[term(1, BS, "total_liabilities_and_equity", doc, fy)],
        )
        v.equation(
            cid=f"BS-ASSETS-{sfx}",
            requirement="R2",
            family="BS-ASSETS",
            name="Somme des postes d'actif = TOTAL ACTIF",
            formula=" + ".join(BS_ASSETS) + " = total_assets",
            fiscal_year=fy,
            lhs=[term(1, BS, m, doc, fy) for m in BS_ASSETS],
            rhs=[term(1, BS, "total_assets", doc, fy)],
        )
        v.equation(
            cid=f"BS-LIABS-{sfx}",
            requirement="R2",
            family="BS-LIABS",
            name="Somme des postes de passif = TOTAL PASSIF",
            formula=" + ".join(BS_LIABS) + " = total_liabilities_and_equity",
            fiscal_year=fy,
            lhs=[term(1, BS, m, doc, fy) for m in BS_LIABS],
            rhs=[term(1, BS, "total_liabilities_and_equity", doc, fy)],
        )

        # ---- Compte de résultat ------------------------------------------ #
        v.equation(
            cid=f"IS-EXP-{sfx}",
            requirement="R3",
            family="IS-EXP",
            name="Somme des charges = TOTAL charges",
            formula=" + ".join(IS_EXPENSES) + " = expense_total",
            fiscal_year=fy,
            lhs=[term(1, IS, m, doc, fy) for m in IS_EXPENSES],
            rhs=[term(1, IS, "expense_total", doc, fy)],
        )
        v.equation(
            cid=f"IS-INC-{sfx}",
            requirement="R3",
            family="IS-INC",
            name="Somme des produits = TOTAL produits",
            formula="revenue_statement + (inventory_change_income | stored_production) + "
            "capitalized_production + operating_subsidies + other_income + "
            "charge_transfers = income_total",
            fiscal_year=fy,
            lhs=[term(1, IS, m, doc, fy) for m in IS_INCOME],
            rhs=[term(1, IS, "income_total", doc, fy)],
            note="Correspondance documentée : « Production stockée » (2024) occupe la "
            "ligne « Variation de stock » côté produits (2022/2023).",
        )
        v.equation(
            cid=f"IS-VA-{sfx}",
            requirement="R3",
            family="IS-VA",
            name="Valeur ajoutée = Total produits − Total charges",
            formula="income_total − expense_total = value_added",
            fiscal_year=fy,
            lhs=[term(1, IS, "income_total", doc, fy), term(-1, IS, "expense_total", doc, fy)],
            rhs=[term(1, IS, "value_added", doc, fy)],
            note="Structure du tableau publié (bloc charges / bloc produits).",
        )
        v.equation(
            cid=f"IS-EBE-{sfx}",
            requirement="R3",
            family="IS-EBE",
            name="EBE = Valeur ajoutée − Charges de personnel",
            formula="value_added − personnel_expense = ebitda_ebe",
            fiscal_year=fy,
            lhs=[term(1, IS, "value_added", doc, fy), term(-1, IS, "personnel_expense", doc, fy)],
            rhs=[term(1, IS, "ebitda_ebe", doc, fy)],
        )
        v.equation(
            cid=f"IS-OP-{sfx}",
            requirement="R3",
            family="IS-OP",
            name="Résultat d'exploitation = EBE − Dotations + Reprises",
            formula="ebitda_ebe − depreciation_and_provisions + provision_reversals = operating_income",
            fiscal_year=fy,
            lhs=[
                term(1, IS, "ebitda_ebe", doc, fy),
                term(-1, IS, "depreciation_and_provisions", doc, fy),
                term(1, IS, "provision_reversals", doc, fy),
            ],
            rhs=[term(1, IS, "operating_income", doc, fy)],
        )
        v.equation(
            cid=f"IS-FIN-{sfx}",
            requirement="R3",
            family="IS-FIN",
            name="Résultat financier = Produits financiers − Charges financières",
            formula="financial_income − financial_expenses = financial_result",
            fiscal_year=fy,
            lhs=[term(1, IS, "financial_income", doc, fy), term(-1, IS, "financial_expenses", doc, fy)],
            rhs=[term(1, IS, "financial_result", doc, fy)],
        )
        v.equation(
            cid=f"IS-RAO-{sfx}",
            requirement="R4",
            family="IS-RAO",
            name="Résultat d'exploitation + résultat financier = RAO",
            formula="operating_income + financial_result = ordinary_activities_result",
            fiscal_year=fy,
            lhs=[term(1, IS, "operating_income", doc, fy), term(1, IS, "financial_result", doc, fy)],
            rhs=[term(1, IS, "ordinary_activities_result", doc, fy)],
            anomaly_reference=p1("IS-RAO"),
        )
        v.equation(
            cid=f"IS-NET-{sfx}",
            requirement="R3",
            family="IS-NET",
            name="Résultat net = RAO + Résultat HAO + Impôt (signé)",
            formula="ordinary_activities_result + hao_result + income_tax = net_income_income_statement",
            fiscal_year=fy,
            lhs=[
                term(1, IS, "ordinary_activities_result", doc, fy),
                term(1, IS, "hao_result", doc, fy),
                term(1, IS, "income_tax", doc, fy),
            ],
            rhs=[term(1, IS, "net_income_income_statement", doc, fy)],
            anomaly_reference=p1("IS-NET"),
            note="L'impôt est imprimé avec un signe négatif ; il est additionné tel que publié.",
        )

        # ---- Flux de trésorerie ------------------------------------------ #
        v.equation(
            cid=f"CF-OPS-{sfx}",
            requirement="R8",
            family="CF-OPS",
            name="Flux opérationnel = CAFG + Variation du BF opérationnel",
            formula="cafg + operating_working_capital_change = operating_cash_flow",
            fiscal_year=fy,
            lhs=[term(1, CF, "cafg", doc, fy), term(1, CF, "operating_working_capital_change", doc, fy)],
            rhs=[term(1, CF, "operating_cash_flow", doc, fy)],
        )
        v.equation(
            cid=f"CF-EQ-{sfx}",
            requirement="R8",
            family="CF-EQ",
            name="Flux de financement par capitaux propres = Dividendes versés",
            formula="dividends_paid = equity_financing_cash_flow",
            fiscal_year=fy,
            lhs=[term(1, CF, "dividends_paid", doc, fy)],
            rhs=[term(1, CF, "equity_financing_cash_flow", doc, fy)],
        )
        v.equation(
            cid=f"CF-DEBT-{sfx}",
            requirement="R8",
            family="CF-DEBT",
            name="Financement par capitaux étrangers = Nouveaux emprunts + Remboursements",
            formula="new_borrowings + borrowings_repayment = foreign_capital_financing_flow",
            fiscal_year=fy,
            lhs=[term(1, CF, "new_borrowings", doc, fy), term(1, CF, "borrowings_repayment", doc, fy)],
            rhs=[term(1, CF, "foreign_capital_financing_flow", doc, fy)],
        )
        v.equation(
            cid=f"CF-FIN-{sfx}",
            requirement="R8",
            family="CF-FIN",
            name="Flux de financement = Capitaux propres + Capitaux étrangers",
            formula="equity_financing_cash_flow + foreign_capital_financing_flow = financing_cash_flow",
            fiscal_year=fy,
            lhs=[
                term(1, CF, "equity_financing_cash_flow", doc, fy),
                term(1, CF, "foreign_capital_financing_flow", doc, fy),
            ],
            rhs=[term(1, CF, "financing_cash_flow", doc, fy)],
        )
        v.equation(
            cid=f"CF-CHG-{sfx}",
            requirement="R8",
            family="CF-CHG",
            name="Variation de trésorerie = Flux opérationnel + investissement + financement",
            formula="operating_cash_flow + investing_cash_flow + financing_cash_flow = cash_change",
            fiscal_year=fy,
            lhs=[
                term(1, CF, "operating_cash_flow", doc, fy),
                term(1, CF, "investing_cash_flow", doc, fy),
                term(1, CF, "financing_cash_flow", doc, fy),
            ],
            rhs=[term(1, CF, "cash_change", doc, fy)],
        )
        v.equation(
            cid=f"CF-CLOSE-{sfx}",
            requirement="R5",
            family="CF-CLOSE",
            name="Trésorerie d'ouverture + variation = trésorerie de clôture",
            formula="net_cash_opening + cash_change = net_cash_closing",
            fiscal_year=fy,
            lhs=[term(1, CF, "net_cash_opening", doc, fy), term(1, CF, "cash_change", doc, fy)],
            rhs=[term(1, CF, "net_cash_closing", doc, fy)],
            anomaly_reference=p1("CF-CLOSE"),
        )
        if (doc, fy - 1) in columns_available(v):
            v.equation(
                cid=f"CF-OPEN-{sfx}",
                requirement="R5",
                family="CF-OPEN",
                name="Trésorerie d'ouverture N = trésorerie de clôture N−1 (même document)",
                formula="net_cash_opening[N] = net_cash_closing[N−1]",
                fiscal_year=fy,
                lhs=[term(1, CF, "net_cash_opening", doc, fy)],
                rhs=[term(1, CF, "net_cash_closing", doc, fy - 1)],
            )

        # ---- Bilan vs flux ------------------------------------------------ #
        v.equation(
            cid=f"CASH-BS-CF-{sfx}",
            requirement="R6",
            family="CASH-BS-CF",
            name="Trésorerie nette du bilan = trésorerie de clôture des flux",
            formula="cash_assets − cash_liabilities = net_cash_closing",
            fiscal_year=fy,
            lhs=[term(1, BS, "cash_assets", doc, fy), term(-1, BS, "cash_liabilities", doc, fy)],
            rhs=[term(1, CF, "net_cash_closing", doc, fy)],
            anomaly_reference=p1("CASH-BS-CF"),
        )

        # ---- Rubriques croisées ------------------------------------------ #
        v.equation(
            cid=f"XS-NI-{sfx}",
            requirement="R8",
            family="XS-NI",
            name="Résultat net au bilan = résultat net au compte de résultat",
            formula="net_income_balance = net_income_income_statement",
            fiscal_year=fy,
            lhs=[term(1, BS, "net_income_balance", doc, fy)],
            rhs=[term(1, IS, "net_income_income_statement", doc, fy)],
            anomaly_reference=p1("XS-NI"),
        )
        v.equation(
            cid=f"XS-REV-{sfx}",
            requirement="R8",
            family="XS-REV",
            name="Chiffre d'affaires annuel = chiffre d'affaires du compte de résultat",
            formula="revenue[annual_revenue] = revenue_statement[income_statement]",
            fiscal_year=fy,
            lhs=[term(1, AR, "revenue", doc, fy)],
            rhs=[term(1, IS, "revenue_statement", doc, fy)],
            anomaly_reference=p1("XS-REV"),
        )


def run_revenue_change_checks(v: Validator) -> None:
    for doc in sorted({o.doc_year for o in v.obs.values()}):
        fy = doc
        sfx = f"FY{fy}-D{doc}"
        v.equation(
            cid=f"XS-REVCHG-{sfx}",
            requirement="R8",
            family="XS-REVCHG",
            name="Variation du CA = CA N − CA N−1",
            formula="revenue[N] − revenue[N−1] = revenue_change[N]",
            fiscal_year=fy,
            lhs=[term(1, AR, "revenue", doc, fy), term(-1, AR, "revenue", doc, fy - 1)],
            rhs=[term(1, AR, "revenue_change", doc, fy)],
        )
        # Pourcentage : publié en entier ; on teste l'arrondi du pourcentage calculé.
        change = v.get(doc, fy, AR, "revenue_change")
        prev = v.get(doc, fy - 1, AR, "revenue")
        pct = v.get(doc, fy, AR, "revenue_change_pct")
        obs = [o for o in (change, prev, pct) if o]
        common = dict(
            cid=f"XS-REVPCT-{sfx}",
            requirement="R8",
            family="XS-REVPCT",
            name="Variation du CA en % = variation / CA N−1 × 100",
            formula="round(revenue_change[N] / revenue[N−1] × 100) = revenue_change_pct[N]",
            fiscal_year=fy,
            observations=obs,
        )
        if not (change and prev and pct) or None in (change.value, prev.value, pct.value):
            v.add(**common, status=NOT_EXEC, reason="Observation absente ou non chiffrée.")
            continue
        computed = change.value / prev.value * 100
        decimals = -pct.value.as_tuple().exponent if pct.value.as_tuple().exponent < 0 else 0
        precision = Decimal(1).scaleb(-decimals)
        rounded = round_to(computed, precision)
        diff = pct.value - computed
        if rounded == pct.value:
            status, reason = (
                PASS,
                (
                    f"Pourcentage calculé {computed.quantize(Decimal('0.0001'))} % ; "
                    f"arrondi à {dec_to_str(precision)} point : {dec_to_str(rounded)} %, "
                    "identique à la valeur publiée."
                ),
            )
        elif abs(diff) <= precision:
            status, reason = MINOR, "Écart d'arrondi d'un point au plus sur le pourcentage publié."
        else:
            status, reason = BLOCK, "Pourcentage publié incohérent avec les montants publiés."
        v.add(
            **common,
            status=status,
            reason=reason,
            comparison_unit="pct_points",
            lhs=pct.value,
            rhs=computed.quantize(Decimal("0.0001")),
            diff=diff.quantize(Decimal("0.0001")),
            precision=precision,
            n_terms=1,
            tol=precision * HALF,
            display=("point(s) de %", Decimal(1)),
        )


def run_comparative_checks(v: Validator) -> None:
    """R7 : un même indicateur/exercice publié dans plusieurs documents doit concorder."""
    groups: dict[tuple, list[Obs]] = defaultdict(list)
    for o in v.obs.values():
        key_metric = COMPARISON_KEY_MAP.get((o.statement, o.metric), o.metric)
        groups[(o.statement, key_metric, o.fiscal_year)].append(o)

    singles: dict[tuple, list[Obs]] = defaultdict(list)
    for (statement, metric, fy), items in sorted(groups.items(), key=lambda kv: (kv[0][2], kv[0][0], kv[0][1])):
        items = sorted(items, key=lambda o: o.doc_year)
        if len(items) == 1:
            singles[(fy, statement)].append(items[0])
            continue
        if len(items) != 2:
            raise ValueError(f"Groupe comparatif inattendu : {statement}/{metric}/{fy}")
        a, b = items  # a désigne le document le plus ancien, généralement celui de l'exercice.
        cid = f"XD-{metric}-FY{fy}-D{a.doc_year}vD{b.doc_year}"
        anomaly_reference = ANOMALY_CHECK_MAP.get((f"XD-{metric}", fy), "")
        mapping_note = ""
        if a.metric != b.metric:
            mapping_note = (
                f" Comparaison entre codes différents ({a.metric} / {b.metric}) selon "
                "la correspondance documentée de la ligne côté produits."
            )
        name = f"Concordance inter-documents : {statement}.{metric} FY{fy}"
        formula = f"{a.metric}[D{a.doc_year}] = {b.metric}[D{b.doc_year}]"
        if a.value is None or b.value is None:
            common = dict(
                cid=cid,
                requirement="R7",
                family="XD-COMPARATIVE",
                name=name,
                formula=formula,
                fiscal_year=fy,
                observations=[a, b],
                anomaly_reference=anomaly_reference,
            )
            if a.value is None and b.value is None:
                if a.missing_status == b.missing_status:
                    v.add(
                        **common,
                        status=PASS_COND,
                        reason=f"Même marqueur d'absence ({a.missing_status}) dans les deux documents ; "
                        "aucun montant à comparer, aucune imputation à zéro." + mapping_note,
                    )
                else:
                    v.add(
                        **common,
                        status=MINOR,
                        reason=f"Marqueurs d'absence différents ({a.missing_status} / {b.missing_status}) : "
                        "divergence de présentation conservée, non convertie en zéro." + mapping_note,
                    )
            else:
                v.add(
                    **common,
                    status=BLOCK,
                    reason="Montant publié dans un document mais non chiffré dans l'autre." + mapping_note,
                )
            continue
        v.equation(
            cid=cid,
            requirement="R7",
            family="XD-COMPARATIVE",
            name=name,
            formula=formula,
            fiscal_year=fy,
            lhs=[term(1, a.statement, a.metric, a.doc_year, fy)],
            rhs=[term(1, b.statement, b.metric, b.doc_year, fy)],
            anomaly_reference=anomaly_reference,
            note=mapping_note.strip(),
        )

        # Comparer l'ouverture de N à la clôture de N−1.
    for doc in sorted({o.doc_year for o in v.obs.values()}):
        fy = doc
        v.equation(
            cid=f"CF-OPEN-XD-FY{fy}-D{doc}",
            requirement="R7",
            family="CF-OPEN-XD",
            name="Trésorerie d'ouverture N (document N) = clôture N−1 (document N−1)",
            formula=f"net_cash_opening[D{doc}/FY{fy}] = net_cash_closing[D{doc - 1}/FY{fy - 1}]",
            fiscal_year=fy,
            lhs=[term(1, CF, "net_cash_opening", doc, fy)],
            rhs=[term(1, CF, "net_cash_closing", doc - 1, fy - 1)],
            anomaly_reference=ANOMALY_CHECK_MAP.get(("CF-OPEN-XD", fy), ""),
            note="La publication N−1 est la source primaire de la clôture N−1.",
        )

        # Repérer les observations sans équivalent dans l'autre document.
    for (fy, statement), items in sorted(singles.items()):
        v.add(
            cid=f"XD-SINGLE-FY{fy}-{statement}",
            requirement="R7",
            family="XD-SINGLE-SOURCE",
            name=f"Concordance inter-documents impossible : {statement} FY{fy}",
            formula="Aucune seconde publication de la même valeur dans le corpus",
            fiscal_year=fy,
            observations=items,
            status=NOT_EXEC,
            inputs_detail=f"{len(items)} observation(s) : " + ", ".join(o.metric for o in items),
            reason="Une seule source disponible (pas de PDF 2021, pas de PDF 2025, ou tableau sans "
            "comparatif) : la cohérence inter-documents ne peut pas être vérifiée et n'est pas "
            "considérée comme réussie.",
        )


def run_appropriation_checks(v: Validator) -> None:
    d = 2024
    # --- Tableaux 2024 en FCFA (unité imprimée) --------------------------- #
    v.equation(
        cid="AP-RAN-FY2024-D2024",
        requirement="R8",
        family="AP-RAN",
        name="Projet d'affectation 2024 : report à nouveau après affectation",
        formula="appropriation_net_income + retained_earnings_opening + dividend_proposed + "
        "legal_reserve_allocation = retained_earnings_closing",
        fiscal_year=d,
        lhs=[
            term(1, EA, "appropriation_net_income", d, d),
            term(1, EA, "retained_earnings_opening", d, d),
            term(1, EA, "dividend_proposed", d, d),
            term(1, EA, "legal_reserve_allocation", d, d),
        ],
        rhs=[term(1, EA, "retained_earnings_closing", d, d)],
        note="Dividendes bruts imprimés entre parenthèses (négatifs).",
    )
    eq_parts = [
        "equity_capital_after_allocation",
        "equity_share_premium_after_allocation",
        "equity_legal_reserve",
        "equity_other_reserves",
        "equity_free_reserves",
        "equity_retained_earnings",
    ]
    for st, tag, label in ((EA, "ALLOC", "après affectation"), (SP, "DIST", "après distribution de la prime")):
        v.equation(
            cid=f"AP-EQ-{tag}-FY2024-D2024",
            requirement="R8",
            family=f"AP-EQ-{tag}",
            name=f"Fonds propres {label} = somme des composantes",
            formula=" + ".join(eq_parts) + " = equity_total",
            fiscal_year=d,
            lhs=[term(1, st, m, d, d) for m in eq_parts],
            rhs=[term(1, st, "equity_total", d, d)],
        )
    v.equation(
        cid="AP-PREM-FY2024-D2024",
        requirement="R8",
        family="AP-PREM",
        name="Prime d'émission − distribution = prime après distribution",
        formula="share_premium + share_premium_distribution = share_premium_after_distribution",
        fiscal_year=d,
        lhs=[term(1, SP, "share_premium", d, d), term(1, SP, "share_premium_distribution", d, d)],
        rhs=[term(1, SP, "share_premium_after_distribution", d, d)],
    )
    v.equation(
        cid="AP-PREM-EQ-FY2024-D2024",
        requirement="R8",
        family="AP-PREM-EQ",
        name="Prime après distribution (section 6) = prime dans les fonds propres après distribution",
        formula="share_premium_after_distribution = equity_share_premium_after_allocation[SP]",
        fiscal_year=d,
        lhs=[term(1, SP, "share_premium_after_distribution", d, d)],
        rhs=[term(1, SP, "equity_share_premium_after_allocation", d, d)],
    )
    v.equation(
        cid="AP-PREM-ALLOC-FY2024-D2024",
        requirement="R8",
        family="AP-PREM-ALLOC",
        name="Prime avant distribution (section 6) = prime dans les fonds propres après affectation",
        formula="share_premium = equity_share_premium_after_allocation[EA]",
        fiscal_year=d,
        lhs=[term(1, SP, "share_premium", d, d)],
        rhs=[term(1, EA, "equity_share_premium_after_allocation", d, d)],
    )
    v.equation(
        cid="AP-EQ-BRIDGE-FY2024-D2024",
        requirement="R8",
        family="AP-EQ-BRIDGE",
        name="Fonds propres après affectation − distribution de prime = fonds propres après distribution",
        formula="equity_total[EA] + share_premium_distribution = equity_total[SP]",
        fiscal_year=d,
        lhs=[term(1, EA, "equity_total", d, d), term(1, SP, "share_premium_distribution", d, d)],
        rhs=[term(1, SP, "equity_total", d, d)],
    )
    for m in (
        "equity_capital_after_allocation",
        "equity_legal_reserve",
        "equity_other_reserves",
        "equity_free_reserves",
        "equity_retained_earnings",
    ):
        v.equation(
            cid=f"AP-STABLE-{m}-FY2024-D2024",
            requirement="R8",
            family="AP-STABLE",
            name=f"{m} inchangé par la distribution de prime",
            formula=f"{m}[EA] = {m}[SP]",
            fiscal_year=d,
            lhs=[term(1, EA, m, d, d)],
            rhs=[term(1, SP, m, d, d)],
        )
    v.equation(
        cid="AP-RAN-EQ-FY2024-D2024",
        requirement="R8",
        family="AP-RAN-EQ",
        name="Report à nouveau après affectation = report à nouveau des fonds propres",
        formula="retained_earnings_closing = equity_retained_earnings[EA]",
        fiscal_year=d,
        lhs=[term(1, EA, "retained_earnings_closing", d, d)],
        rhs=[term(1, EA, "equity_retained_earnings", d, d)],
    )
    v.equation(
        cid="DS-TOTAL-FY2024-D2024",
        requirement="R8",
        family="DS-TOTAL",
        name="Total distribution = distribution du résultat + distribution de prime",
        formula="result_allocation_distribution + premium_distribution = total_distribution",
        fiscal_year=d,
        lhs=[term(1, DS, "result_allocation_distribution", d, d), term(1, DS, "premium_distribution", d, d)],
        rhs=[term(1, DS, "total_distribution", d, d)],
    )
    v.equation(
        cid="DS-RESULT-FY2024-D2024",
        requirement="R8",
        family="DS-RESULT",
        name="Distribution du résultat (section 7) = dividendes bruts proposés (section 5)",
        formula="result_allocation_distribution + dividend_proposed = 0",
        fiscal_year=d,
        lhs=[term(1, DS, "result_allocation_distribution", d, d)],
        rhs=[term(-1, EA, "dividend_proposed", d, d)],
        note="Les dividendes proposés sont imprimés en négatif (parenthèses).",
    )
    v.equation(
        cid="DS-PREMIUM-FY2024-D2024",
        requirement="R8",
        family="DS-PREMIUM",
        name="Distribution de prime (section 7) = distribution de prime (section 6)",
        formula="premium_distribution + share_premium_distribution = 0",
        fiscal_year=d,
        lhs=[term(1, DS, "premium_distribution", d, d)],
        rhs=[term(-1, SP, "share_premium_distribution", d, d)],
        note="Libellé « prime de mission » conservé (A010).",
    )

    # --- Rapprochements FCFA ↔ kFCFA (précisions mixtes) -------------------- #
    v.equation(
        cid="AP-NI-IS-FY2024-D2024",
        requirement="R8",
        family="AP-NI-IS",
        name="Résultat de l'exercice (affectation, FCFA) = résultat net du compte de résultat (kFCFA)",
        formula="appropriation_net_income = net_income_income_statement",
        fiscal_year=d,
        lhs=[term(1, EA, "appropriation_net_income", d, d)],
        rhs=[term(1, IS, "net_income_income_statement", d, d)],
        anomaly_reference="A012",
    )
    v.equation(
        cid="AP-CAP-BS-FY2024-D2024",
        requirement="R8",
        family="AP-CAP-BS",
        name="Capital (fonds propres, FCFA) = capital social du bilan (kFCFA)",
        formula="equity_capital_after_allocation = share_capital",
        fiscal_year=d,
        lhs=[term(1, EA, "equity_capital_after_allocation", d, d)],
        rhs=[term(1, BS, "share_capital", d, d)],
    )
    v.equation(
        cid="AP-EQ-BS-FY2024-D2024",
        requirement="R8",
        family="AP-EQ-BS",
        name="Capitaux propres du bilan − distribution du résultat = fonds propres après affectation",
        formula="share_capital + premiums_and_reserves + net_income_balance = "
        "equity_total[EA] + result_allocation_distribution",
        fiscal_year=d,
        lhs=[term(1, BS, m, d, d) for m in ("share_capital", "premiums_and_reserves", "net_income_balance")],
        rhs=[term(1, EA, "equity_total", d, d), term(1, DS, "result_allocation_distribution", d, d)],
        note="Hypothèse : les capitaux propres du bilan 2024 sont présentés avant affectation.",
    )

    # --- Dividende par action ---------------------------------------------- #
    dps = v.get(d, d, DS, "gross_dividend_per_share")
    tot = v.get(d, d, DS, "total_distribution")
    v.add(
        cid="DS-DPS-FY2024-D2024",
        requirement="R8",
        family="DS-DPS",
        name="Dividende brut unitaire × nombre d'actions = total distribué",
        formula="gross_dividend_per_share × shares_outstanding = total_distribution",
        fiscal_year=d,
        observations=[o for o in (dps, tot) if o],
        status=NOT_EXEC,
        reason="Le nombre d'actions (ou la valeur nominale) n'est pas publié dans le corpus : "
        "contrôle non exécutable ; aucune donnée inventée. Montant par action conservé "
        "séparément (per_share_xof).",
    )

    # --- Tableaux d'affectation 2022/2023 : unité non confirmée ------------ #
    for fy, a_id in ((2022, "A008"), (2023, "A009")):
        rows = [o for o in v.obs.values() if o.statement == EA and o.fiscal_year == fy]
        v.add(
            cid=f"AP-ARITH-FY{fy}-D{fy}",
            requirement="R8",
            family="AP-UNIT-ISOLATED",
            name=f"Arithmétique du projet d'affectation {fy}",
            formula="(non défini : ni résultat de l'exercice ni report antérieur dans le tableau)",
            fiscal_year=fy,
            observations=rows,
            status=NOT_EXEC,
            anomaly_reference=a_id,
            reason="Unité non imprimée (en-tête « MONTANTS ») : tableau isolé, non normalisé. "
            "Le tableau ne publie pas non plus le résultat ni le report antérieur : "
            "aucune égalité vérifiable.",
        )
    v.equation(
        cid="AP-DIV-CF-FY2023-D2023vD2024",
        requirement="R8",
        family="AP-UNIT-ISOLATED",
        name="Dividendes proposés 2023 (affectation) = dividendes versés en 2024 (flux)",
        formula="dividend_proposed[D2023/FY2023] + dividends_paid[D2024/FY2024] = 0",
        fiscal_year=2023,
        lhs=[term(1, EA, "dividend_proposed", 2023, 2023)],
        rhs=[term(-1, CF, "dividends_paid", 2024, 2024)],
        anomaly_reference="A009",
        note=dividend_unit_evidence(v),
    )
    v.equation(
        cid="AP-DIV-CF-FY2022-D2022vD2023",
        requirement="R8",
        family="AP-UNIT-ISOLATED",
        name="Dividendes proposés 2022 (affectation) = dividendes versés en 2023 (flux)",
        formula="dividend_proposed[D2022/FY2022] + dividends_paid[D2023/FY2023] = 0",
        fiscal_year=2022,
        lhs=[term(1, EA, "dividend_proposed", 2022, 2022)],
        rhs=[term(-1, CF, "dividends_paid", 2023, 2023)],
        anomaly_reference="A008",
        note="Les deux cellules sont des tirets (affectation 2022 et flux 2023) : présentation "
        "cohérente, mais aucun montant comparable.",
    )
    v.equation(
        cid="AP-RAN-XD-FY2024-D2023vD2024",
        requirement="R8",
        family="AP-UNIT-ISOLATED",
        name="Report à nouveau après affectation 2023 vs report antérieur du projet 2024",
        formula="retained_earnings_closing[D2023/FY2023] = retained_earnings_opening[D2024/FY2024]",
        fiscal_year=2024,
        lhs=[term(1, EA, "retained_earnings_closing", 2023, 2023)],
        rhs=[term(1, EA, "retained_earnings_opening", 2024, 2024)],
        anomaly_reference="A009",
        note=ran_unit_evidence(v),
    )


def dividend_unit_evidence(v: Validator) -> str:
    prop = v.get(2023, 2023, EA, "dividend_proposed")
    paid = v.get(2024, 2024, CF, "dividends_paid")
    if not prop or not paid or prop.value is None or paid.value is None:
        return ""
    as_k = prop.value * 1000 + paid.xof
    as_f = prop.value + paid.xof
    return (
        f"Constat déterministe (sans arbitrage) : sous hypothèse kFCFA, dividendes proposés 2023 "
        f"+ dividendes versés 2024 = {fr_number(as_k)} FCFA ; sous hypothèse FCFA, écart = "
        f"{fr_number(as_f)} FCFA. L'égalité exacte des valeurs absolues sous hypothèse kFCFA "
        "est un indice à examiner contre l'hypothèse FCFA (A009) ; elle ne la tranche pas."
    )


def ran_unit_evidence(v: Validator) -> str:
    closing = v.get(2023, 2023, EA, "retained_earnings_closing")
    opening = v.get(2024, 2024, EA, "retained_earnings_opening")
    if not closing or not opening or closing.value is None or opening.value is None:
        return ""
    return (
        f"Pour information : sous hypothèse FCFA {fr_number(closing.value)} vs {fr_number(opening.xof)} FCFA ; "
        f"sous hypothèse kFCFA {fr_number(closing.value * 1000)} vs {fr_number(opening.xof)} FCFA. "
        "Aucune hypothèse ne concorde ; des mouvements intermédiaires non publiés peuvent exister."
    )


def run_sign_checks(v: Validator) -> None:
    rules = [
        (CF, "dividends_paid", -1, "Dividendes versés : sortie de trésorerie attendue (≤ 0)"),
        (CF, "borrowings_repayment", -1, "Remboursement d'emprunts : sortie attendue (≤ 0)"),
        (CF, "new_borrowings", 1, "Nouveaux emprunts : encaissement attendu (≥ 0)"),
        (IS, "income_tax", -1, "Impôt sur le résultat : présenté en négatif dans ces états (≤ 0)"),
    ]
    for doc, fy in columns_available(v):
        for st, metric, sign, label in rules:
            o = v.get(doc, fy, st, metric)
            if o is None:
                continue
            cid = f"SIGN-{metric}-FY{fy}-D{doc}"
            common = dict(
                cid=cid,
                requirement="R8",
                family="SIGN",
                name=label,
                formula=f"{metric} {'≤' if sign < 0 else '≥'} 0",
                fiscal_year=fy,
                observations=[o],
            )
            if o.value is None:
                v.add(
                    **common,
                    status=NOT_EXEC,
                    reason=f"Cellule non chiffrée ({o.missing_status}) : signe non vérifiable, non imputé.",
                )
            elif (o.value * sign) >= 0:
                v.add(**common, status=PASS, reason="Signe conforme à la convention de présentation.")
            else:
                v.add(
                    **common,
                    status=MINOR,
                    reason="Signe contraire à la convention attendue pour ce libellé : anomalie de "
                    "présentation ou de libellé à revoir sur la source ; valeur conservée.",
                )


# --------------------------------------------------------------------------- #
# Rapport
# --------------------------------------------------------------------------- #
def md_escape(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def md_table(headers: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(md_escape(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def build_report(clean: pd.DataFrame, checks: pd.DataFrame, anomalies: pd.DataFrame, doc_checks: list[str]) -> str:
    n_obs = len(clean)
    status_counts = Counter(checks["status"])
    norm_counts = Counter(clean["normalization_status"])
    L: list[str] = []
    L.append("# Validation des données financières FILTISAC CI")
    L.append("")
    L.append(
        "> Rapport généré automatiquement par `scripts/validate_financial_data.py`. "
        "Ne pas éditer à la main : relancer le script."
    )
    L.append("")
    L.append("## 1. Synthèse")
    L.append("")
    L.append(
        f"- Observations traitées : **{n_obs}** ; valeurs `amount_reported` et `raw_value` "
        "inchangées (vérifié par assertion à chaque exécution)."
    )
    L.append(
        f"- Contrôles définis : **{len(checks)}** (dont {status_counts.get(NOT_EXEC, 0)} non "
        "exécutables, jamais comptés comme réussis)."
    )
    for note in doc_checks:
        L.append(f"- Cohérence documentaire : {note}")
    L.append("")
    L.append(
        md_table(
            ["Résultat", "Code", "Nombre"], [[STATUS_FR[s], f"`{s}`", status_counts.get(s, 0)] for s in STATUS_ORDER]
        )
    )
    L.append("")
    L.append("Par exigence :")
    L.append("")
    req_rows = []
    for req in REQ.values():
        sub = checks[checks["requirement"] == req]
        c = Counter(sub["status"])
        req_rows.append([req] + [c.get(s, 0) for s in STATUS_ORDER] + [len(sub)])
    L.append(md_table(["Exigence"] + [STATUS_FR[s] for s in STATUS_ORDER] + ["Total"], req_rows))
    L.append("")

    L.append("## 2. Couche normalisée (`filtisac_financial_data_clean.csv`)")
    L.append("")
    L.append(
        "Toutes les colonnes sont reprises à l'identique, dans le même ordre; "
        "les colonnes suivantes sont ajoutées :"
    )
    L.append("")
    L.append(
        md_table(
            ["Colonne", "Règle"],
            [
                ["observation_id", "Identifiant stable `OBS-NNNN` selon l'ordre des lignes du CSV."],
                ["document_fiscal_year", "Exercice du PDF source (extrait du nom de fichier)."],
                [
                    "is_primary_source",
                    (
                        "`true` si `period_role=current` (publication de l'exercice) ; "
                        "information de provenance, pas un arbitrage."
                    ),
                ],
                ["value_nature", "`monetary_amount`, `percentage` ou `per_share_amount`."],
                [
                    "unit_confirmed",
                    (
                        "`true` si unité ∈ {kFCFA, FCFA, FCFA/action} avec échelle cohérente "
                        "(1000 / 1 / 1) et devise XOF ; `false` sinon ; `not_applicable` pour les %."
                    ),
                ],
                [
                    "normalization_status",
                    (
                        "`normalized_xof`, `missing_not_imputed`, `isolated_unit_unconfirmed`, "
                        "`percentage_kept_separate`, `per_share_kept_separate`."
                    ),
                ],
                [
                    "amount_xof",
                    (
                        "`amount_reported × scale_to_xof`, uniquement si montant monétaire chiffré "
                        "et unité confirmée ; vide sinon."
                    ),
                ],
                ["percentage_value", "Pourcentage en points (ex. `-16` = −16 %), jamais converti en montant."],
                ["per_share_xof", "Montant par action en FCFA, conservé séparément des montants agrégés."],
                [
                    "rounding_precision_xof",
                    "Précision d'affichage de la source en FCFA (1000 pour kFCFA, 1 pour FCFA, 0.01 pour FCFA/action).",
                ],
                ["is_isolated / isolation_reason", "Observations écartées de la normalisation (unité non confirmée)."],
                [
                    "n_checks / worst_check_status / flagged_check_ids",
                    (
                        "Traçabilité vers `financial_validation_checks.csv` : nombre de contrôles, "
                        "statut le plus grave, contrôles non réussis."
                    ),
                ],
            ],
        )
    )
    L.append("")
    L.append(
        md_table(["normalization_status", "Observations"], [[f"`{k}`", v] for k, v in sorted(norm_counts.items())])
    )
    L.append("")
    miss = clean[clean["missing_status"] != "reported"]
    L.append(
        f"Les {len(miss)} cellules non chiffrées ({Counter(miss['missing_status'])['dash']} tirets, "
        f"{Counter(miss['missing_status'])['blank']} cellules vides) gardent `amount_xof` vide : "
        "aucune n'est convertie en zéro."
    )
    L.append("")
    L.append("### Observations isolées (unité non confirmée)")
    L.append("")
    iso = clean[clean["is_isolated"] == "true"]
    L.append(
        md_table(
            ["observation_id", "Exercice", "Libellé", "raw_value", "unit_label", "missing_status"],
            [
                [
                    r.observation_id,
                    r.fiscal_year,
                    r.reported_label,
                    r.raw_value or "(vide)",
                    r.unit_label,
                    r.missing_status,
                ]
                for r in iso.itertuples()
            ],
        )
    )
    L.append("")
    L.append(
        "Ces lignes des projets d'affectation 2022 et 2023 conservent `scale_to_xof=1` tel que livré "
        "pour ces observations, mais cette échelle n'est **pas utilisée** : `amount_xof` reste vide et tout "
        "contrôle qui les mobilise est classé non exécutable."
    )
    L.append("")

    L.append("## 3. Politique de tolérance et de classement")
    L.append("")
    L.append(
        "- **Précision** : les sections 1 à 4 sont arrondies au millier de FCFA (précision 1 000 FCFA) ; "
        "les sections 5 à 7 de 2024 sont au FCFA (précision 1 FCFA)."
    )
    L.append(
        "- **Tolérance d'arrondi** d'un contrôle = 0,5 × précision la plus grossière × nombre de montants "
        "publiés utilisés (chaque montant publié est arrondi indépendamment). Exemples : égalité simple "
        "en kFCFA → 1 kFCFA ; A + B = C → 1,5 kFCFA ; somme de 6 postes = total → 3,5 kFCFA ; "
        "égalité au FCFA → 1 FCFA."
    )
    L.append(
        "- **Précisions mixtes** (FCFA vs kFCFA) : chaque terme au FCFA est d'abord arrondi au kFCFA "
        "(demi-unité éloignée de zéro), puis le contrôle est évalué en kFCFA."
    )
    L.append(
        "- **Pourcentages** publiés en entiers : réussi si le pourcentage calculé, arrondi à l'entier, "
        "égale la valeur publiée."
    )
    L.append("")
    L.append(
        md_table(
            ["Statut", "Règle"],
            [
                ["réussi (`pass`)", "Écart exactement nul à la précision publiée, toutes composantes chiffrées."],
                [
                    "réussi sous réserve (`pass_conditional`)",
                    (
                        "Écart nul en excluant des tirets/cellules vides, non imputés ; la concordance suppose "
                        "leur nullité, à confirmer. Pour les comparatifs : marqueurs d'absence identiques."
                    ),
                ],
                [
                    "écart mineur (`minor_difference`)",
                    (
                        "0 < |écart| ≤ tolérance d'arrondi ; ou divergence de présentation "
                        "(marqueur tiret/vide, signe contraire au libellé)."
                    ),
                ],
                [
                    "anomalie bloquante (`blocking_failure`)",
                    (
                        "|écart| > tolérance d'arrondi : non explicable par l'arrondi. Bloque la validation "
                        "automatique des observations concernées ; ne préjuge pas du caractère significatif "
                        "(voir `relative_difference_pct`)."
                    ),
                ],
                [
                    "non exécutable (`not_executable`)",
                    (
                        "Donnée absente, non chiffrée sur un côté entier, unité non confirmée, ou écart "
                        "possiblement expliqué par une cellule non chiffrée. Jamais compté comme réussi."
                    ),
                ],
            ],
        )
    )
    L.append("")

    def anomaly_rows(status: str) -> list[list]:
        sub = checks[checks["status"] == status]
        return [
            [
                r.check_id,
                r.check_name,
                r.fiscal_year,
                r.document_fiscal_years,
                r.difference_display or "—",
                r.tolerance_display or "—",
                r.related_phase1_anomalies or "—",
            ]
            for r in sub.itertuples()
        ]

    hdr = ["Contrôle", "Description", "FY", "Doc(s)", "Écart", "Tolérance", "Anomalies associées"]
    L.append("## 4. Anomalies bloquantes")
    L.append("")
    L.append(md_table(hdr, anomaly_rows(BLOCK)) if status_counts.get(BLOCK) else "Aucune.")
    L.append("")
    L.append("## 5. Écarts mineurs")
    L.append("")
    L.append(md_table(hdr, anomaly_rows(MINOR)) if status_counts.get(MINOR) else "Aucun.")
    L.append("")
    L.append("## 6. Contrôles réussis sous réserve")
    L.append("")
    sub = checks[checks["status"] == PASS_COND]
    L.append(
        md_table(
            ["Contrôle", "Description", "FY", "Doc(s)", "Cellules exclues / motif"],
            [
                [r.check_id, r.check_name, r.fiscal_year, r.document_fiscal_years, r.excluded_inputs or r.reason]
                for r in sub.itertuples()
            ],
        )
        if len(sub)
        else "Aucun."
    )
    L.append("")
    L.append("## 7. Contrôles non exécutables")
    L.append("")
    sub = checks[checks["status"] == NOT_EXEC]
    L.append(
        md_table(
            ["Contrôle", "Description", "FY", "Motif", "Anomalies associées"],
            [
                [r.check_id, r.check_name, r.fiscal_year, r.reason, r.related_phase1_anomalies or "—"]
                for r in sub.itertuples()
            ],
        )
        if len(sub)
        else "Aucun."
    )
    L.append("")

    L.append("## 8. Rapprochement avec le registre (`extraction_anomalies.csv`)")
    L.append("")
    p1_rows = []
    for a in anomalies.itertuples():
        linked = checks[checks["related_phase1_anomalies"].str.split(";").apply(lambda xs, i=a.anomaly_id: i in xs)]
        summary = (
            ", ".join(f"{r.check_id} → {STATUS_FR[r.status]}" for r in linked.itertuples())
            or "Aucun contrôle numérique (anomalie de libellé ou de processus)."
        )
        p1_rows.append([a.anomaly_id, a.fiscal_year, a.anomaly_type, a.status, summary])
    L.append(md_table(["ID", "FY", "Type", "Statut", "Contrôles"], p1_rows))
    L.append("")
    L.append(
        "Aucune anomalie n'est clôturée par ce traitement : les contrôles déterministes en mesurent l'effet "
        "et les rendent traçables, sans arbitrage."
    )
    L.append("")

    L.append("## 9. Nouveaux constats issus des contrôles")
    L.append("")
    div = checks[checks["check_id"] == "AP-DIV-CF-FY2023-D2023vD2024"]
    if len(div) and "Constat déterministe" in div.iloc[0]["reason"]:
        evidence = "Constat déterministe" + div.iloc[0]["reason"].split("Constat déterministe", 1)[1]
        L.append(
            f"- **Unité des affectations 2022/2023 (A008/A009)** : {evidence} Les tableaux restent "
            "isolés tant que l'unité n'est pas confirmée sur une source documentaire."
        )
    new = checks[
        (checks["related_phase1_anomalies"] == "")
        & checks["status"].isin([MINOR, BLOCK])
        & (checks["check_family"] != "SIGN")
    ]
    for r in new.itertuples():
        L.append(
            f"- **Absent du registre d'anomalies** `{r.check_id}` ({STATUS_FR[r.status]}, écart "
            f"{r.difference_display or 'n/a'}) : {r.inputs_detail}."
        )
    for r in checks[(checks["check_family"] == "SIGN") & (checks["status"] == MINOR)].itertuples():
        L.append(f"- **Signe** `{r.check_id}` : {r.inputs_detail}. {r.reason}")
    L.append(
        "- **Libellé A010** (« prime de mission ») : les montants des sections 6 et 7 concordent "
        "(DS-PREMIUM), le libellé source reste conservé."
    )
    L.append("")

    L.append("## 10. Hypothèses")
    L.append("")
    for h in [
        "Les unités kFCFA et FCFA imprimées dans les documents sont confirmées ; seules les lignes "
        "`FCFA (hypothèse à confirmer)` sont isolées.",
        "Valeur ajoutée = Total produits − Total charges, conformément à la structure du tableau publié "
        "(constatée sur les six colonnes).",
        "Résultat net = RAO + résultat HAO + impôt, l'impôt étant imprimé en négatif.",
        "« Production stockée » (2024) est rapprochée de la ligne « Variation de stock » côté produits "
        "(2022/2023) pour la somme des produits et la comparaison inter-documents ; les codes source "
        "restent distincts dans les données.",
        "Les capitaux propres du bilan 2024 sont présentés avant affectation (contrôle AP-EQ-BS).",
        "La publication de l'exercice N est la source primaire de N (indicateur `is_primary_source`) ; "
        "les comparatifs servent de contrôle croisé. Aucune valeur n'est remplacée.",
        "Un tiret et une cellule vide restent des absences de montant ; ils ne sont jamais imputés à zéro. "
        "Lorsqu'ils sont exclus d'une somme, le résultat est au mieux « réussi sous réserve ».",
    ]:
        L.append(f"- {h}")
    L.append("")
    L.append("## 11. Limites")
    L.append("")
    for lim in [
        "Les tolérances couvrent uniquement l'arrondi d'affichage ; aucun seuil de matérialité "
        "économique n'est appliqué au classement (l'écart relatif est fourni pour information).",
        "Pas de PDF 2021 ni 2025 : les comparatifs 2021 et les valeurs 2024 ne peuvent pas être "
        "recoupés entre documents (contrôles `XD-SINGLE-SOURCE`).",
        "Les états sont synthétiques (pas d'annexes) : variation des stocks bilan vs compte de résultat, "
        "tableau des immobilisations, dettes et composition de « Primes et réserves » ne sont pas "
        "contrôlables.",
        "Le nombre d'actions n'est pas publié : le dividende par action n'est pas rapprochable du total.",
        "Le référentiel comptable et le caractère individuel/consolidé ne sont pas explicités dans les PDF.",
        "Le PDF 2023 est un scan: ses montants reposent sur la revue visuelle de (A011).",
    ]:
        L.append(f"- {lim}")
    L.append("")
    L.append("## 12. Reproduction")
    L.append("")
    L.append("```bash")
    L.append("python3 -m venv .venv && .venv/bin/pip install -r requirements.txt")
    L.append(".venv/bin/python scripts/validate_financial_data.py")
    L.append("```")
    L.append("")
    L.append(
        "Le script est déterministe (arithmétique `Decimal`, ordre de tri fixe, aucun horodatage) : "
        "deux exécutions sur les mêmes entrées produisent des fichiers identiques."
    )
    L.append("")
    return "\n".join(L)


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #
def read_csv_str(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding=CSV_ENCODING)


def verify_source_documentation(root: Path, src: pd.DataFrame, anomalies: pd.DataFrame) -> list[str]:
    """Vérifie la cohérence entre le script, les CSV et la documentation."""
    dict_text = (root / DICTIONARY_FILE).read_text(encoding="utf-8")
    sec2 = dict_text.split("## 2. Champs de provenance et de contrôle")[1].split("## 3.")[0]
    sec3 = dict_text.split("## 3. Indicateurs financiers")[1].split("## 4.")[0]
    dict_cols = re.findall(r"^\|\s*`([a-z0-9_]+)`\s*\|", sec2, re.M)
    dict_metrics = set(re.findall(r"^\|\s*`([a-z0-9_]+)`\s*\|", sec3, re.M))

    assert dict_cols == list(src.columns), f"Colonnes divergentes entre {DICTIONARY_FILE} et {SOURCE_FILE}."
    csv_metrics = set(src["metric_code"])
    assert csv_metrics == dict_metrics, (
        f"Codes indicateurs divergents : CSV-Dict={csv_metrics - dict_metrics}, Dict-CSV={dict_metrics - csv_metrics}"
    )
    script_metrics = set(BS_ASSETS + BS_LIABS + IS_EXPENSES) | {
        m for item in IS_INCOME for m in (item if isinstance(item, tuple) else (item,))
    }
    assert script_metrics <= dict_metrics, f"Codes du script absents du dictionnaire : {script_metrics - dict_metrics}"

    assert (root / UNDERSTANDING_FILE).is_file(), f"{UNDERSTANDING_FILE} introuvable."
    q_text = (root / QUALITY_REPORT_FILE).read_text(encoding="utf-8")
    obs_m = re.search(r"Observations totales\s*:\s*\*\*(\d+)\*\*", q_text)
    anom_m = re.search(r"Anomalies consignées\s*:\s*\*\*(\d+)\*\*", q_text)
    assert obs_m and int(obs_m.group(1)) == len(src), f"Effectif d'observations divergent avec {QUALITY_REPORT_FILE}."
    assert anom_m and int(anom_m.group(1)) == len(anomalies), (
        f"Nombre d'anomalies divergent avec {QUALITY_REPORT_FILE}."
    )
    return [
        (
            f"`{DICTIONARY_FILE}` vérifié ({len(dict_cols)} colonnes et "
            f"{len(dict_metrics)} `metric_code` alignés à 100 % avec `{SOURCE_FILE}`)."
        ),
        (
            f"`{UNDERSTANDING_FILE}` et `{QUALITY_REPORT_FILE}` vérifiés "
            f"({len(src)} observations, {len(anomalies)} anomalies)."
        ),
    ]


def main(root: Path) -> None:
    src = read_csv_str(root / SOURCE_FILE)
    anomalies = read_csv_str(root / ANOMALY_FILE)
    doc_checks = verify_source_documentation(root, src, anomalies)

    clean = build_clean_layer(src)
    validator = Validator(index_observations(clean))
    run_statement_checks(validator)
    run_revenue_change_checks(validator)
    run_comparative_checks(validator)
    run_appropriation_checks(validator)
    run_sign_checks(validator)

    checks = pd.DataFrame(validator.records, columns=CHECK_COLUMNS)

    # Traçabilité observation -> contrôles.
    n_checks, worst, flagged = [], [], []
    for oid in clean["observation_id"]:
        items = validator.obs_checks.get(oid, [])
        n_checks.append(str(len(items)))
        worst.append(max((s for _, s in items), key=STATUS_RANK.get) if items else "")
        flagged.append(";".join(c for c, s in items if s != PASS))
    clean["n_checks"], clean["worst_check_status"], clean["flagged_check_ids"] = n_checks, worst, flagged
    clean = clean[["observation_id"] + list(src.columns) + [c for c in NEW_CLEAN_COLUMNS if c != "observation_id"]]

    # Garde-fous d'intégrité.
    assert clean[list(src.columns)].equals(src), "Les colonnes ont été modifiées."
    assert (clean.loc[clean["missing_status"] != "reported", "amount_xof"] == "").all(), (
        "Une cellule non chiffrée a reçu un montant."
    )
    assert (clean.loc[clean["is_isolated"] == "true", "amount_xof"] == "").all(), (
        "Une observation isolée a été normalisée."
    )
    assert (clean.loc[clean["value_nature"] != "monetary_amount", "amount_xof"] == "").all(), (
        "Un pourcentage ou montant par action a été traité comme montant agrégé."
    )
    assert checks["check_id"].is_unique

    (root / CLEAN_FILE).parent.mkdir(parents=True, exist_ok=True)
    clean.to_csv(root / CLEAN_FILE, index=False, encoding=CSV_ENCODING, lineterminator=CSV_LINE_TERMINATOR)
    checks.to_csv(root / CHECKS_FILE, index=False, encoding=CSV_ENCODING, lineterminator=CSV_LINE_TERMINATOR)
    (root / REPORT_FILE).write_text(build_report(clean, checks, anomalies, doc_checks), encoding="utf-8")

    counts = Counter(checks["status"])
    print(f"Observations : {len(clean)} | Contrôles : {len(checks)}")
    for s in STATUS_ORDER:
        print(f"  {STATUS_FR[s]:<22} {counts.get(s, 0)}")
    print(f"Fichiers écrits : {CLEAN_FILE}, {CHECKS_FILE}, {REPORT_FILE}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Racine du projet contenant les CSV.",
    )
    main(parser.parse_args().root)
