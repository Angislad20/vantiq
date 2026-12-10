"""Glossaire financier FR/EN conservateur et versionné (récupération, pas conversion comptable)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from multilingual_v1 import TERMINOLOGY_VERSION


@dataclass(frozen=True)
class FinancialTerm:
    concept_key: str
    labels_fr: tuple[str, ...]
    labels_en: tuple[str, ...]
    mapping_status: str  # Statuts : "lexical_only", "contextual" ou "ambiguous".
    frameworks: tuple[str, ...] = ()
    note: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "concept_key": self.concept_key,
            "labels_fr": list(self.labels_fr),
            "labels_en": list(self.labels_en),
            "mapping_status": self.mapping_status,
            "frameworks": list(self.frameworks),
            "note": self.note,
            "version": TERMINOLOGY_VERSION,
        }


TERMS: tuple[FinancialTerm, ...] = (
    FinancialTerm(
        "revenue",
        ("chiffre d'affaires", "chiffre affaires", "ventes"),
        ("revenue", "sales"),
        "contextual",
        ("IFRS", "SYSCOHADA", "US_GAAP"),
        "Sales/revenue may differ by presentation and scope; retrieval alias only.",
    ),
    FinancialTerm(
        "ebitda_ebe",
        ("excédent brut d'exploitation", "ebe"),
        ("ebitda", "earnings before interest taxes depreciation and amortization"),
        "contextual",
        ("IFRS", "SYSCOHADA", "US_GAAP"),
        "EBE and EBITDA are not assumed identical without a reconciliation.",
    ),
    FinancialTerm(
        "operating_income",
        ("résultat d'exploitation", "résultat opérationnel"),
        ("operating profit", "operating income"),
        "contextual",
        ("IFRS", "SYSCOHADA", "US_GAAP"),
        "Operating subtotals vary by framework and issuer presentation.",
    ),
    FinancialTerm(
        "net_income",
        ("résultat net", "bénéfice net", "résultat de l'exercice"),
        ("net income", "net profit", "profit for the financial year"),
        "contextual",
        ("IFRS", "SYSCOHADA", "US_GAAP"),
        "Attribution, discontinued operations and period presentation must be checked.",
    ),
    FinancialTerm(
        "current_assets",
        ("actif courant", "actifs courants"),
        ("current assets",),
        "contextual",
        ("IFRS", "US_GAAP"),
        "Classification and liquidity presentation may be framework-specific.",
    ),
    FinancialTerm(
        "current_liabilities",
        ("passif courant", "passifs courants", "dettes à court terme"),
        ("current liabilities",),
        "contextual",
        ("IFRS", "US_GAAP"),
        "Classification may be framework-specific; SYSCOHADA labels are not inferred.",
    ),
    FinancialTerm(
        "operating_cash_flow",
        ("flux de trésorerie liés aux activités opérationnelles", "flux de trésorerie d'exploitation"),
        ("cash flows from operating activities", "operating cash flow"),
        "contextual",
        ("IFRS", "SYSCOHADA", "US_GAAP"),
        "Cash-flow classification policy can differ.",
    ),
    FinancialTerm(
        "equity",
        ("capitaux propres", "fonds propres"),
        ("equity", "shareholders' equity", "stockholders' equity"),
        "contextual",
        ("IFRS", "SYSCOHADA", "US_GAAP"),
        "Ownership and non-controlling-interest scope must be checked.",
    ),
    FinancialTerm(
        "net_financial_debt",
        ("dette financière nette", "endettement financier net"),
        ("net financial debt", "net debt"),
        "ambiguous",
        ("IFRS", "SYSCOHADA", "US_GAAP"),
        "Issuer definitions and cash/debt scope vary; no automatic mapping.",
    ),
    FinancialTerm(
        "gross_profit",
        ("marge brute", "résultat brut"),
        ("gross profit",),
        "ambiguous",
        ("IFRS", "US_GAAP"),
        "Not interchangeable with a gross margin percentage.",
    ),
)


def normalize_term(text: str) -> str:
    value = unicodedata.normalize("NFD", text.lower())
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def match_financial_terms(text: str) -> tuple[FinancialTerm, ...]:
    normalized = f" {normalize_term(text)} "
    matches = []
    for term in TERMS:
        aliases = (*term.labels_fr, *term.labels_en)
        if any(f" {normalize_term(alias)} " in normalized for alias in aliases):
            matches.append(term)
    return tuple(matches)


@dataclass(frozen=True)
class QueryExpansion:
    original_query: str
    expanded_query: str
    source_language: str
    target_language: str
    terminology_version: str
    concept_keys: tuple[str, ...]
    added_terms: tuple[str, ...]
    withheld_ambiguous_concepts: tuple[str, ...]
    warnings: tuple[str, ...]


def expand_query(
    query: str,
    *,
    source_language: str,
    target_language: str,
    framework: str | None = None,
) -> QueryExpansion:
    """Ajoute des alias uniquement pour le retrieval et expose chaque choix conservateur."""
    if source_language not in {"fr", "en"} or target_language not in {"fr", "en"}:
        return QueryExpansion(
            query,
            query,
            source_language,
            target_language,
            TERMINOLOGY_VERSION,
            (),
            (),
            (),
            ("Expansion ignorée : langue non prise en charge ou incertaine.",),
        )
    if source_language == target_language:
        return QueryExpansion(query, query, source_language, target_language, TERMINOLOGY_VERSION, (), (), (), ())
    added: list[str] = []
    keys: list[str] = []
    withheld: list[str] = []
    warnings: list[str] = []
    for term in match_financial_terms(query):
        keys.append(term.concept_key)
        if term.mapping_status == "ambiguous":
            withheld.append(term.concept_key)
            warnings.append(f"Rapprochement suspendu pour {term.concept_key} : {term.note}")
            continue
        if term.frameworks and framework and framework not in term.frameworks:
            withheld.append(term.concept_key)
            warnings.append(f"Rapprochement suspendu pour {term.concept_key} hors référentiel {framework}.")
            continue
        aliases = term.labels_en if target_language == "en" else term.labels_fr
        added.extend(a for a in aliases[:2] if normalize_term(a) not in normalize_term(query))
        if term.mapping_status == "contextual":
            warnings.append(
                f"Alias de recherche contextuel pour {term.concept_key}; "
                "aucune équivalence comptable n'est affirmée."
            )
    unique_added = tuple(dict.fromkeys(added))
    expanded = query if not unique_added else f"{query} {' '.join(unique_added)}"
    return QueryExpansion(
        query,
        expanded,
        source_language,
        target_language,
        TERMINOLOGY_VERSION,
        tuple(dict.fromkeys(keys)),
        unique_added,
        tuple(dict.fromkeys(withheld)),
        tuple(dict.fromkeys(warnings)),
    )

