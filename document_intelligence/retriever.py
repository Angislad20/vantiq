"""Moteur de recherche documentaire lexicale et à double index séparé (Phase 4.3).

Implémente en Python pur (zéro dépendance lourde, zéro modèle d'embeddings) :
    - Index primaire (`primary_document`) sur les 25 chunks PDF de la Phase 4.2 ;
    - Index analytique séparé (`analytical_finding`) sur les anomalies A001-A012 et
      les investigations ciblées ISSUE-* de la Phase 2.1 ;
    - Six variantes déterministes comparables (`V0a`, `V0b`, `V1`, `V2`, `V3`, `V4`, `V5`) ;
    - Filtres stricts sur les métadonnées, propagation des drapeaux de sensibilité
      (`needs_human_review`, unités non confirmées, tirets/cellules vides, non-autorité
      de calcul) et détection explicite de l'absence de résultat pertinent.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from document_intelligence.chunk_models import (
    CONTENT_FINANCIAL_TABLE,
    EMPTY_STRUCTURED_LINK,
    TABLE_STATUS_SIDE_BY_SIDE,
    TABLE_STATUS_TEXTUAL_ONLY,
    UNIT_STATUS_UNCONFIRMED,
    DocumentChunk,
    StructuredDataLink,
    TableRowExtract,
    TableStructure,
)
from document_intelligence.models import METHOD_OCR, QUALITY_HIGH, QUALITY_MEDIUM
from document_intelligence.retrieval_models import (
    ANALYTICAL_AUTHORITY_NOTICE,
    FLAG_ANALYTICAL_NOT_PUBLISHED,
    FLAG_CROSS_DOC_DISCREPANCY,
    FLAG_DASH_OR_BLANK_CELLS,
    FLAG_NON_AUTHORITATIVE_TABLE,
    FLAG_OCR_DEGRADED_TABLE,
    FLAG_OCR_HUMAN_REVIEW,
    FLAG_SIDE_BY_SIDE_LAYOUT,
    FLAG_UNCONFIRMED_UNIT,
    PRIMARY_TABLE_AUTHORITY_NOTICE,
    PRIMARY_TEXT_AUTHORITY_NOTICE,
    RELIABILITY_ANALYTICAL_PROVISIONAL,
    RELIABILITY_ANALYTICAL_VERIFIED,
    RELIABILITY_PRIMARY_HIGH,
    RELIABILITY_PRIMARY_MEDIUM,
    RELIABILITY_PRIMARY_OCR_REVIEW,
    SCOPE_ANALYTICAL,
    SCOPE_BOTH_SEPARATED,
    SCOPE_PRIMARY,
    SOURCE_ANALYTICAL_FINDING,
    SOURCE_PRIMARY_DOCUMENT,
    AnalyticalRecord,
    DualRetrievalResponse,
    IndexRetrievalResponse,
    RetrievalFilters,
    RetrievedPassage,
)
from multilingual_v1.language_detection import detect_language

CSV_ENCODING = "utf-8-sig"

VARIANT_RANDOM = "V0a_random_baseline"
VARIANT_METADATA_ONLY = "V0b_metadata_only"
VARIANT_BM25_RAW = "V1_bm25_raw"
VARIANT_BM25_FR = "V2_bm25_fr_norm"
VARIANT_BM25_LEXICON = "V3_bm25_lexicon"
VARIANT_BM25_METADATA = "V4_bm25_metadata_aware"
VARIANT_CHAR_NGRAM_HYBRID = "V5_char_ngram_hybrid"

ALL_VARIANTS: tuple[str, ...] = (
    VARIANT_RANDOM,
    VARIANT_METADATA_ONLY,
    VARIANT_BM25_RAW,
    VARIANT_BM25_FR,
    VARIANT_BM25_LEXICON,
    VARIANT_BM25_METADATA,
    VARIANT_CHAR_NGRAM_HYBRID,
)

# Mots grammaticaux et interrogatifs français (sans retirer les substantifs métier)
FRENCH_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "afin",
        "ai",
        "ainsi",
        "alors",
        "au",
        "aucun",
        "aucune",
        "aux",
        "avaient",
        "avait",
        "avant",
        "avec",
        "avoir",
        "c",
        "car",
        "ce",
        "cela",
        "celle",
        "celles",
        "celui",
        "ces",
        "cet",
        "cette",
        "ceux",
        "chaque",
        "comme",
        "comment",
        "concernant",
        "contre",
        "d",
        "dans",
        "de",
        "depuis",
        "des",
        "donc",
        "dont",
        "du",
        "elle",
        "elles",
        "en",
        "entre",
        "est",
        "et",
        "etaient",
        "etait",
        "ete",
        "etre",
        "eu",
        "fait",
        "faut",
        "hors",
        "il",
        "ils",
        "j",
        "je",
        "l",
        "la",
        "le",
        "les",
        "leur",
        "leurs",
        "lors",
        "lui",
        "m",
        "ma",
        "mais",
        "me",
        "meme",
        "memes",
        "mes",
        "mon",
        "montre",
        "montrent",
        "n",
        "ne",
        "ni",
        "nos",
        "notre",
        "nous",
        "on",
        "ont",
        "ou",
        "par",
        "parmi",
        "pas",
        "peut",
        "peuvent",
        "plus",
        "pour",
        "pourquoi",
        "qu",
        "quand",
        "que",
        "quel",
        "quelle",
        "quelles",
        "quels",
        "qui",
        "quoi",
        "s",
        "sa",
        "sans",
        "se",
        "selon",
        "sera",
        "ses",
        "si",
        "son",
        "sont",
        "sous",
        "sur",
        "t",
        "ta",
        "tant",
        "te",
        "tes",
        "ton",
        "tous",
        "tout",
        "toute",
        "toutes",
        "tres",
        "un",
        "une",
        "vers",
        "vos",
        "votre",
        "vous",
        "y",
    }
)

NON_TOPICAL_TOKENS: frozenset[str] = frozenset(
    {
        "filtisac",
        "filtimac",
        "ci",
        "sa",
        "exercice",
        "annee",
        "etat",
        "financier",
        "document",
        "pdf",
        "page",
        "section",
        "tableau",
        "publie",
        "valeur",
        "montant",
        "chiffre",
        "evolution",
        "variation",
        "colonne",
        "comparatif",
        "comparative",
        "disponible",
        "2020",
        "2021",
        "2022",
        "2023",
        "2024",
        "2025",
        "2026",
    }
)

INVARIANT_S_WORDS: frozenset[str] = frozenset(
    {
        "flux",
        "taux",
        "frais",
        "mois",
        "cours",
        "concours",
        "encours",
        "tiers",
        "choix",
        "voix",
        "prix",
        "passif",
        "actif",
        "brut",
    }
)

# Lexique financier explicite, déterministe et versionné (expansion pondérée à 0.55)
FINANCIAL_SYNONYM_LEXICON_V1: dict[str, tuple[str, ...]] = {
    "ca": ("chiffre", "affaire"),
    "revenu": ("chiffre", "affaire", "produit"),
    "vente": ("chiffre", "affaire", "marchandise"),
    "ebe": ("excedent", "brut", "exploitation"),
    "ebitda": ("excedent", "brut", "exploitation"),
    "ebit": ("resultat", "exploitation"),
    "operationnel": ("exploitation", "operationnel"),
    "rao": ("resultat", "activite", "ordinaire"),
    "hao": ("resultat", "hao"),
    "exceptionnel": ("hao",),
    "benefice": ("resultat", "net"),
    "profit": ("resultat", "net"),
    "perte": ("resultat", "net", "exploitation"),
    "rn": ("resultat", "net"),
    "cash": ("tresorerie", "flux"),
    "liquidite": ("tresorerie", "actif", "passif"),
    "decouvert": ("tresorerie", "passif"),
    "tft": ("tableau", "flux", "tresorerie"),
    "cashflow": ("flux", "tresorerie"),
    "cafg": ("capacite", "autofinancement", "globale", "cafg"),
    "autofinancement": ("capacite", "autofinancement", "cafg"),
    "bfr": ("variation", "bf", "stock", "creance", "dette", "exploitation"),
    "dette": ("dette", "financier", "emprunt"),
    "endettement": ("dette", "financier", "emprunt", "tresorerie", "passif"),
    "emprunt": ("nouv", "emprunt", "remboursement", "dette", "financier"),
    "capex": ("investissement", "immobilisation", "corporel", "incorporel"),
    "amortissement": ("amort", "dotation", "prov"),
    "dividende": ("dividende", "affectation", "distribution"),
    "payout": ("dividende", "affectation", "distribution"),
    "actionnaire": ("capital", "fond", "propre", "dividende", "prime", "reserve"),
    "capitaux": ("capital", "prime", "reserve", "fond", "propre"),
    "prime": ("prime", "emission", "mission", "reserve"),
    "cac": ("commissaire", "compte", "certifie"),
    "auditeur": ("commissaire", "compte", "certifie"),
    "audit": ("commissaire", "compte", "certifie", "anomalie"),
    "certification": ("certifie", "commissaire", "compte", "norme"),
    "referentiel": ("norme", "comptable", "vigueur", "certifie"),
    "syscohada": ("norme", "comptable", "vigueur"),
    "devise": ("fcfa", "kfcfa", "millier"),
    "unite": ("fcfa", "kfcfa", "millier", "montant"),
    "ocr": ("ocr", "scan", "tesseract", "visuel"),
    "scan": ("ocr", "scan", "visuel"),
    "anomalie": ("anomalie", "ecart", "incoherence", "divergence", "rapprochement"),
    "incoherence": ("anomalie", "ecart", "divergence", "rapprochement"),
    "risque": ("anomalie", "ecart", "tresorerie", "dette", "perte", "hao"),
}

SPACED_NUMBER_RE = re.compile(r"(?<!\d)\d{1,3}(?:[\s\u00a0]\d{3})+(?!\d)")
RAW_WORD_RE = re.compile(r"[a-z0-9à-öø-ÿ]+", re.IGNORECASE)
ASCII_WORD_RE = re.compile(r"[a-z0-9]+")
YEAR_QUERY_RE = re.compile(r"\b(202[0-6])\b")
OBS_ID_RE = re.compile(r"\bOBS-\d{4}\b")
ANOM_ID_RE = re.compile(r"\bA0(?:0[1-9]|1[0-2])\b")

# Anomalies inter-documents / inter-états connues par (fiscal_year, section_keyword)
CROSS_DOC_DISCREPANCY_RULES: tuple[tuple[int, str], ...] = (
    (2022, "3- compte de resultat"),  # A003
    (2022, "2- bilan"),  # A005
    (2022, "4- tableau de flux"),  # A005
    (2023, "1- chiffre d'affaires"),  # A001
    (2023, "2- bilan"),  # A002, A006
    (2023, "3- compte de resultat"),  # A001, A002
    (2023, "4- tableau de flux"),  # A006
    (2024, "2- bilan"),  # A007
    (2024, "3- compte de resultat"),  # A004
    (2024, "4- tableau de flux"),  # A006 comparatif, A007
)


def strip_accents_lower(text: str) -> str:
    s = unicodedata.normalize("NFD", text)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.lower().replace("’", "'").replace("`", "'")


def _stem_fr_token(tok: str) -> str:
    """Normalisation morphologique française légère et 100 % déterministe."""
    if len(tok) <= 3 or tok.isdigit() or tok in INVARIANT_S_WORDS:
        return tok
    if tok.endswith("ieres"):
        return tok[:-5] + "ier"
    if tok.endswith("iere") and len(tok) >= 6:
        return tok[:-4] + "ier"
    if tok.endswith("iers") and len(tok) >= 6:
        return tok[:-1]
    if tok.endswith("lles") and len(tok) >= 6:
        return tok[:-3]
    if tok.endswith("lle") and len(tok) >= 6:
        return tok[:-2]
    if tok.endswith("aux") and len(tok) >= 5 and tok != "taux":
        return tok[:-3] + "al"
    if tok.endswith(("ees", "es", "er")) and tok.startswith(("publi", "certifi", "identifi", "verifi")):
        if tok.endswith("ees"):
            return tok[:-2]
        if tok.endswith("es"):
            return tok[:-1]
    if tok.endswith("s") and not tok.endswith(("us", "is", "os", "as")):
        return tok[:-1]
    if tok.endswith("x") and len(tok) >= 5:
        return tok[:-1]
    return tok


def tokenize_raw(text: str) -> list[str]:
    """Découpage lexical brut (variante V1) : minuscules uniquement, sans normalisation."""
    return [m.group(0).lower() for m in RAW_WORD_RE.finditer(text)]


def tokenize_french_financial(text: str) -> list[str]:
    """Tokenisation financière française déterministe (variantes V2, V3, V4, V5)."""
    if not text:
        return []
    joined_numbers = [re.sub(r"[\s\u00a0]+", "", m.group(0)) for m in SPACED_NUMBER_RE.finditer(text)]
    folded = strip_accents_lower(text)
    raw_tokens = ASCII_WORD_RE.findall(folded)
    out: list[str] = []
    for tok in raw_tokens:
        if tok in FRENCH_STOPWORDS:
            continue
        if len(tok) == 1 and not tok.isdigit():
            continue
        out.append(_stem_fr_token(tok))
    for num_tok in joined_numbers:
        if num_tok not in out:
            out.append(num_tok)
    return out


def tokenize_char_ngrams(text: str, n: int = 4) -> list[str]:
    """N-grammes de caractères pour tolérer les altérations OCR sans dépendance externe."""
    folded = re.sub(r"\s+", " ", strip_accents_lower(text)).strip()
    compact = re.sub(r"[^a-z0-9 ]", "", folded)
    if len(compact) < n:
        return [compact] if compact else []
    return [compact[i : i + n] for i in range(len(compact) - n + 1)]


def expand_query_with_lexicon(tokens: list[str]) -> tuple[dict[str, float], tuple[str, ...]]:
    """Retourne les poids des termes de requête (`1.0` littéral, `0.55` expansion lexique)."""
    weights: dict[str, float] = {}
    expanded_only: list[str] = []
    for tok in tokens:
        weights[tok] = max(weights.get(tok, 0.0), 1.0)
    for tok in tokens:
        for syn in FINANCIAL_SYNONYM_LEXICON_V1.get(tok, ()):
            norm_syn = _stem_fr_token(strip_accents_lower(syn))
            if norm_syn not in weights:
                weights[norm_syn] = 0.55
                expanded_only.append(norm_syn)
    return weights, tuple(expanded_only)


def infer_query_metadata_hints(query: str) -> tuple[tuple[int, ...], tuple[str, ...]]:
    """Extrait les années explicites et indices de sections mentionnés dans une question."""
    years = tuple(sorted({int(m.group(1)) for m in YEAR_QUERY_RE.finditer(query)}))
    q_low = strip_accents_lower(query)
    sec_hints: list[str] = []
    if "bilan" in q_low or "actif" in q_low or "passif" in q_low or "tresorerie" in q_low:
        sec_hints.append("bilan")
    if (
        "compte de resultat" in q_low
        or "hao" in q_low
        or "ebe" in q_low
        or "ebitda" in q_low
        or "exploitation" in q_low
        or "impot" in q_low
        or "valeur ajoutee" in q_low
    ):
        sec_hints.append("compte de resultat")
    if (
        "flux de tresorerie" in q_low
        or "tresorerie" in q_low
        or "tft" in q_low
        or "emprunt" in q_low
        or "cafg" in q_low
        or "autofinancement" in q_low
        or "investissement" in q_low
        or "financement" in q_low
        or "cloture" in q_low
        or "ouverture" in q_low
    ):
        sec_hints.append("flux de tresorerie")
    if "affectation" in q_low or "report a nouveau" in q_low or "reserve legale" in q_low:
        sec_hints.append("affectation")
    if "prime d'emission" in q_low or "prime de mission" in q_low:
        sec_hints.append("prime")
    if "dividende" in q_low or "distribution" in q_low or "unitaire" in q_low:
        sec_hints.append("distribution")
    if "chiffre d'affaires" in q_low or re.search(r"\bca\b", q_low):
        sec_hints.append("chiffre d'affaires")
    if "commissaire" in q_low or "certifi" in q_low or "norme" in q_low:
        sec_hints.append("attestation")
    if "capital social" in q_low or "siege social" in q_low or "rccm" in q_low or "rc :" in q_low:
        sec_hints.append("en-tete")
    return years, tuple(dict.fromkeys(sec_hints))


@dataclass(frozen=True)
class _IndexEntry:
    """Représentation interne pré-indexée d'un passage primaire ou analytique."""

    passage_id: str
    source_kind: str
    document_id: str
    entity_id: str
    entity_name: str
    fiscal_year: int | None
    covered_fiscal_years: tuple[int, ...]
    source_file: str
    page_number: int | None
    section_title: str
    subsection_title: str
    content_type: str
    text: str
    searchable_header: str
    extraction_method: str
    extraction_quality: str
    needs_human_review: bool
    reliability_level: str
    authority_notice: str
    unit_detected: str
    unit_status: str
    table_structuring_status: str
    has_dash_or_blank_cells: bool
    linked_statement: str
    linked_observation_ids: tuple[str, ...]
    sensitivity_flags: tuple[str, ...]
    warnings: tuple[str, ...]
    raw_tokens: tuple[str, ...]
    fr_tokens: tuple[str, ...]
    char_ngrams: tuple[str, ...]
    detected_language: str = "unknown"
    language_confidence: float = 0.0
    language_review_required: bool = True


class _BM25SubIndex:
    """Index BM25 Okapi déterministe en Python pur."""

    def __init__(
        self,
        entries: list[_IndexEntry],
        *,
        source_kind: str,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.entries = list(entries)
        self.source_kind = source_kind
        self.k1 = k1
        self.b = b
        self.n_docs = len(self.entries)

        self.raw_tf: list[Counter[str]] = [Counter(e.raw_tokens) for e in self.entries]
        self.fr_tf: list[Counter[str]] = [Counter(e.fr_tokens) for e in self.entries]
        self.ng_tf: list[Counter[str]] = [Counter(e.char_ngrams) for e in self.entries]

        self.raw_dl = [len(e.raw_tokens) for e in self.entries]
        self.fr_dl = [len(e.fr_tokens) for e in self.entries]
        self.ng_dl = [len(e.char_ngrams) for e in self.entries]

        self.raw_avgdl = (sum(self.raw_dl) / self.n_docs) if self.n_docs else 1.0
        self.fr_avgdl = (sum(self.fr_dl) / self.n_docs) if self.n_docs else 1.0
        self.ng_avgdl = (sum(self.ng_dl) / self.n_docs) if self.n_docs else 1.0

        self.raw_idf = self._compute_idf(self.raw_tf)
        self.fr_idf = self._compute_idf(self.fr_tf)
        self.ng_idf = self._compute_idf(self.ng_tf)
        self.max_fr_idf = math.log(1.0 + (self.n_docs + 0.5) / 0.5) if self.n_docs else 1.0

    def _compute_idf(self, tf_list: list[Counter[str]]) -> dict[str, float]:
        df: Counter[str] = Counter()
        for tf in tf_list:
            for term in tf:
                df[term] += 1
        idf: dict[str, float] = {}
        for term, freq in df.items():
            # Formule Robertson-Spärck Jones positive `ln(1 + (N - df + 0.5)/(df + 0.5))`
            idf[term] = math.log(1.0 + (self.n_docs - freq + 0.5) / (freq + 0.5))
        return idf

    def _matches_filters(self, entry: _IndexEntry, filters: RetrievalFilters | None) -> bool:
        if filters is None:
            return True
        if filters.entity_id and entry.entity_id != filters.entity_id:
            return False
        if filters.fiscal_years:
            if filters.include_comparative_years:
                if not (set(filters.fiscal_years) & set(entry.covered_fiscal_years)):
                    return False
            else:
                if entry.fiscal_year not in filters.fiscal_years:
                    return False
        if filters.document_ids and entry.document_id not in filters.document_ids:
            return False
        if filters.content_types and entry.content_type not in filters.content_types:
            return False
        if filters.needs_human_review is not None and entry.needs_human_review != filters.needs_human_review:
            return False
        if filters.languages and entry.detected_language not in filters.languages:
            return False
        if filters.section_query:
            sq = strip_accents_lower(filters.section_query)
            hdr = strip_accents_lower(f"{entry.section_title} {entry.subsection_title}")
            if sq not in hdr:
                return False
        return True

    def _bm25_doc_score(
        self,
        doc_idx: int,
        query_weights: dict[str, float],
        *,
        tf_list: list[Counter[str]],
        dl_list: list[int],
        avgdl: float,
        idf_map: dict[str, float],
    ) -> tuple[float, list[str]]:
        tf = tf_list[doc_idx]
        dl = dl_list[doc_idx] or 1
        norm_denom = self.k1 * (1.0 - self.b + self.b * (dl / max(avgdl, 1.0)))
        score = 0.0
        matched: list[str] = []
        for term, q_w in query_weights.items():
            freq = tf.get(term, 0)
            if freq <= 0:
                continue
            idf = idf_map.get(term, 0.0)
            tf_comp = (freq * (self.k1 + 1.0)) / (freq + norm_denom)
            score += q_w * idf * tf_comp
            matched.append(term)
        return score, matched

    def _topical_idf_coverage(
        self,
        literal_fr_tokens: list[str],
        doc_tf: Counter[str],
    ) -> tuple[float, list[str]]:
        topical = [t for t in dict.fromkeys(literal_fr_tokens) if t not in NON_TOPICAL_TOKENS]
        if not topical:
            # Requête composée uniquement d'années / termes structurels génériques
            generic = list(dict.fromkeys(literal_fr_tokens))
            if not generic:
                return 0.0, []
            hit = [t for t in generic if doc_tf.get(t, 0) > 0]
            unmatched = [t for t in generic if doc_tf.get(t, 0) == 0]
            return (len(hit) / len(generic)), unmatched

        total_idf = 0.0
        matched_idf = 0.0
        unmatched: list[str] = []
        for t in topical:
            w = self.fr_idf.get(t, self.max_fr_idf)
            total_idf += w
            if doc_tf.get(t, 0) > 0:
                matched_idf += w
            else:
                unmatched.append(t)
        cov = (matched_idf / total_idf) if total_idf > 0 else 0.0
        return round(cov, 4), unmatched

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        variant_id: str = VARIANT_BM25_METADATA,
        filters: RetrievalFilters | None = None,
        min_score: float = 0.45,
        min_topical_coverage: float = 0.16,
        random_seed: int = 42,
    ) -> IndexRetrievalResponse:
        if variant_id not in ALL_VARIANTS:
            raise ValueError(f"Variante inconnue : {variant_id!r}. Attendu parmi {ALL_VARIANTS}.")

        candidate_indices = [i for i, e in enumerate(self.entries) if self._matches_filters(e, filters)]
        inferred_years, inferred_sections = infer_query_metadata_hints(query)
        raw_q_tokens = tokenize_raw(query)
        fr_q_tokens = tokenize_french_financial(query)

        if not query.strip() or not candidate_indices:
            reason = (
                "Requête vide."
                if not query.strip()
                else "Aucun passage ne correspond aux filtres de métadonnées appliqués."
            )
            return IndexRetrievalResponse(
                query=query,
                variant_id=variant_id,
                source_kind=self.source_kind,
                top_k=top_k,
                total_candidates_after_filter=len(candidate_indices),
                results=(),
                no_relevant_result=True,
                abstention_reason=reason,
                inferred_fiscal_years=inferred_years,
                normalized_query_terms=tuple(fr_q_tokens),
                expanded_query_terms=(),
                unmatched_query_terms=tuple(fr_q_tokens),
                warnings=(reason,),
            )

        expanded_terms: tuple[str, ...] = ()
        scored: list[tuple[float, float, int, tuple[str, ...]]] = []

        if variant_id == VARIANT_RANDOM:
            for idx in candidate_indices:
                e = self.entries[idx]
                digest = hashlib.sha256(f"{random_seed}:{query}:{e.passage_id}".encode()).hexdigest()
                pseudo_score = round(int(digest[:8], 16) / 0xFFFFFFFF, 6)
                cov, _ = self._topical_idf_coverage(fr_q_tokens, self.fr_tf[idx])
                scored.append((pseudo_score, cov, idx, ()))
        elif variant_id == VARIANT_METADATA_ONLY:
            for idx in candidate_indices:
                e = self.entries[idx]
                m_score = 0.0
                m_terms: list[str] = []
                if inferred_years:
                    if e.fiscal_year in inferred_years:
                        m_score += 2.0
                        m_terms.append(f"fy:{e.fiscal_year}")
                    elif set(inferred_years) & set(e.covered_fiscal_years):
                        m_score += 1.0
                        m_terms.append("fy:comparative")
                hdr_low = strip_accents_lower(f"{e.section_title} {e.subsection_title} {e.text[:80]}")
                for sh in inferred_sections:
                    if sh in hdr_low:
                        m_score += 2.0
                        m_terms.append(f"sec:{sh}")
                cov, _ = self._topical_idf_coverage(fr_q_tokens, self.fr_tf[idx])
                if m_score > 0:
                    scored.append((round(m_score, 6), cov, idx, tuple(m_terms)))
        elif variant_id == VARIANT_BM25_RAW:
            q_weights = {t: 1.0 for t in dict.fromkeys(raw_q_tokens)}
            for idx in candidate_indices:
                sc, matched = self._bm25_doc_score(
                    idx,
                    q_weights,
                    tf_list=self.raw_tf,
                    dl_list=self.raw_dl,
                    avgdl=self.raw_avgdl,
                    idf_map=self.raw_idf,
                )
                cov, _ = self._topical_idf_coverage(fr_q_tokens, self.fr_tf[idx])
                if sc > 0:
                    scored.append((round(sc, 6), cov, idx, tuple(matched)))
        else:
            if variant_id == VARIANT_BM25_FR:
                q_weights = {t: 1.0 for t in dict.fromkeys(fr_q_tokens)}
            else:
                q_weights, expanded_terms = expand_query_with_lexicon(fr_q_tokens)
                has_topical = any(t not in NON_TOPICAL_TOKENS for t in fr_q_tokens)
                if has_topical:
                    for t in list(q_weights.keys()):
                        if t in NON_TOPICAL_TOKENS:
                            q_weights[t] = min(q_weights[t], 0.18)

            ng_weights = (
                {g: 1.0 for g in Counter(tokenize_char_ngrams(query))}
                if variant_id == VARIANT_CHAR_NGRAM_HYBRID
                else {}
            )

            for idx in candidate_indices:
                e = self.entries[idx]
                sc, matched = self._bm25_doc_score(
                    idx,
                    q_weights,
                    tf_list=self.fr_tf,
                    dl_list=self.fr_dl,
                    avgdl=self.fr_avgdl,
                    idf_map=self.fr_idf,
                )
                if variant_id == VARIANT_CHAR_NGRAM_HYBRID and ng_weights:
                    ng_sc, _ = self._bm25_doc_score(
                        idx,
                        ng_weights,
                        tf_list=self.ng_tf,
                        dl_list=self.ng_dl,
                        avgdl=self.ng_avgdl,
                        idf_map=self.ng_idf,
                    )
                    # N'activer le bonus n-gramme que s'il existe déjà un signal ou un fort recouvrement OCR
                    if sc > 0 or ng_sc >= 2.5:
                        sc = 0.82 * sc + 0.18 * ng_sc

                if sc <= 0:
                    continue

                if variant_id in (VARIANT_BM25_METADATA, VARIANT_CHAR_NGRAM_HYBRID):
                    mult = 1.0
                    if inferred_years and (filters is None or not filters.fiscal_years):
                        primary_years = {x.fiscal_year for x in self.entries if x.fiscal_year is not None}
                        cov_hits = set(inferred_years) & set(e.covered_fiscal_years)
                        if e.fiscal_year in inferred_years:
                            mult *= 1.45
                        elif cov_hits and any(y not in primary_years for y in cov_hits):
                            mult *= 1.35
                        elif cov_hits:
                            mult *= 0.90
                        else:
                            mult *= 0.35
                    if inferred_sections:
                        hdr_low = strip_accents_lower(f"{e.section_title} {e.subsection_title}")
                        if any(sh in hdr_low for sh in inferred_sections):
                            mult *= 1.25
                    sc *= mult

                cov, _ = self._topical_idf_coverage(fr_q_tokens, self.fr_tf[idx])
                # En cas d'expansion lexicale pure (synonyme exact alors que le mot original est absent),
                # accorder une couverture thématique minimale proportionnelle aux synonymes appariés
                if cov == 0.0 and matched:
                    syn_hits = [m for m in matched if m not in NON_TOPICAL_TOKENS]
                    if syn_hits:
                        cov = round(min(0.45, 0.20 * len(syn_hits)), 4)

                scored.append((round(sc, 6), cov, idx, tuple(matched)))

        # Tri déterministe : score décroissant, couverture décroissante, passage_id croissant
        scored.sort(key=lambda item: (-item[0], -item[1], self.entries[item[2]].passage_id))

        # Abstention explicite, sauf pour la référence aléatoire V0a.
        if not scored:
            reason = "Aucun terme pertinent de la question n'a été retrouvé dans l'index."
            return IndexRetrievalResponse(
                query=query,
                variant_id=variant_id,
                source_kind=self.source_kind,
                top_k=top_k,
                total_candidates_after_filter=len(candidate_indices),
                results=(),
                no_relevant_result=True,
                abstention_reason=reason,
                inferred_fiscal_years=inferred_years,
                normalized_query_terms=tuple(fr_q_tokens),
                expanded_query_terms=expanded_terms,
                unmatched_query_terms=tuple(t for t in fr_q_tokens if t not in NON_TOPICAL_TOKENS),
                warnings=(reason,),
            )

        best_score, best_cov, _, _ = scored[0]
        max_cov_top3 = max(item[1] for item in scored[:3])
        if variant_id not in (VARIANT_RANDOM, VARIANT_METADATA_ONLY):
            topical_q = [t for t in fr_q_tokens if t not in NON_TOPICAL_TOKENS]
            if (topical_q and max_cov_top3 < min_topical_coverage) or best_score < min_score:
                reason = (
                    f"Absence de passage suffisamment pertinent dans le corpus "
                    f"(meilleur score={best_score:.3f}, couverture thématique={max_cov_top3:.2%} < "
                    f"{min_topical_coverage:.0%}) : information probablement hors corpus."
                )
                return IndexRetrievalResponse(
                    query=query,
                    variant_id=variant_id,
                    source_kind=self.source_kind,
                    top_k=top_k,
                    total_candidates_after_filter=len(candidate_indices),
                    results=(),
                    no_relevant_result=True,
                    abstention_reason=reason,
                    inferred_fiscal_years=inferred_years,
                    normalized_query_terms=tuple(fr_q_tokens),
                    expanded_query_terms=expanded_terms,
                    unmatched_query_terms=tuple(topical_q),
                    warnings=(reason,),
                )

        top_items = scored[: max(1, top_k)]
        union_tf: Counter[str] = Counter()
        for _, _, doc_idx, _ in top_items:
            union_tf.update(self.fr_tf[doc_idx])
        _, global_unmatched = self._topical_idf_coverage(fr_q_tokens, union_tf)

        resp_warnings: list[str] = []
        if global_unmatched and variant_id not in (VARIANT_RANDOM, VARIANT_METADATA_ONLY):
            resp_warnings.append(
                "Termes thématiques de la question absents des passages retournés : "
                + ", ".join(global_unmatched)
                + " (couverture partielle à vérifier)."
            )

        passages: list[RetrievedPassage] = []
        for rank_idx, (sc, cov, doc_idx, matched) in enumerate(top_items, start=1):
            e = self.entries[doc_idx]
            passages.append(
                RetrievedPassage(
                    passage_id=e.passage_id,
                    source_kind=e.source_kind,
                    rank=rank_idx,
                    score=sc,
                    query_idf_coverage=cov,
                    document_id=e.document_id,
                    entity_id=e.entity_id,
                    entity_name=e.entity_name,
                    fiscal_year=e.fiscal_year,
                    covered_fiscal_years=e.covered_fiscal_years,
                    source_file=e.source_file,
                    page_number=e.page_number,
                    section_title=e.section_title,
                    subsection_title=e.subsection_title,
                    content_type=e.content_type,
                    text=e.text,
                    extraction_method=e.extraction_method,
                    extraction_quality=e.extraction_quality,
                    needs_human_review=e.needs_human_review,
                    reliability_level=e.reliability_level,
                    authority_notice=e.authority_notice,
                    unit_detected=e.unit_detected,
                    unit_status=e.unit_status,
                    table_structuring_status=e.table_structuring_status,
                    has_dash_or_blank_cells=e.has_dash_or_blank_cells,
                    linked_statement=e.linked_statement,
                    linked_observation_ids=e.linked_observation_ids,
                    matched_terms=matched,
                    sensitivity_flags=e.sensitivity_flags,
                    warnings=e.warnings,
                    detected_language=e.detected_language,
                    language_confidence=e.language_confidence,
                    language_review_required=e.language_review_required,
                )
            )

        if any(p.needs_human_review for p in passages):
            resp_warnings.append("Au moins un passage retourné provient d'un scan OCR marqué needs_human_review=true.")
        if any(FLAG_UNCONFIRMED_UNIT in p.sensitivity_flags for p in passages):
            resp_warnings.append("Au moins un passage retourné comporte une unité monétaire non confirmée.")

        return IndexRetrievalResponse(
            query=query,
            variant_id=variant_id,
            source_kind=self.source_kind,
            top_k=top_k,
            total_candidates_after_filter=len(candidate_indices),
            results=tuple(passages),
            no_relevant_result=False,
            abstention_reason="",
            inferred_fiscal_years=inferred_years,
            normalized_query_terms=tuple(fr_q_tokens),
            expanded_query_terms=expanded_terms,
            unmatched_query_terms=tuple(global_unmatched),
            warnings=tuple(dict.fromkeys(resp_warnings)),
        )


def _chunk_has_dash_or_blank(chunk: DocumentChunk) -> bool:
    if chunk.table_structure is None:
        return False
    for row in chunk.table_structure.parsed_rows:
        if not row.values:
            return True
        if any(v.strip() == "-" for v in row.values):
            return True
    # Vérifier également la présence d'un tiret isolé dans le texte brut des lignes bi-panneaux
    return bool(re.search(r"(?:^|\s{3,}|\|\s*)-(?:\s{3,}|\s*\||$)", chunk.chunk_text, re.MULTILINE))


def _build_primary_entry(chunk: DocumentChunk) -> _IndexEntry:
    tbl = chunk.table_structure
    flags: list[str] = []
    if chunk.needs_human_review or chunk.extraction_method == METHOD_OCR:
        flags.append(FLAG_OCR_HUMAN_REVIEW)
    if chunk.content_type == CONTENT_FINANCIAL_TABLE:
        flags.append(FLAG_NON_AUTHORITATIVE_TABLE)
    if tbl is not None:
        if tbl.unit_status == UNIT_STATUS_UNCONFIRMED:
            flags.append(FLAG_UNCONFIRMED_UNIT)
        if tbl.structuring_status == TABLE_STATUS_SIDE_BY_SIDE:
            flags.append(FLAG_SIDE_BY_SIDE_LAYOUT)
        if tbl.structuring_status == TABLE_STATUS_TEXTUAL_ONLY:
            flags.append(FLAG_OCR_DEGRADED_TABLE)

    has_dash_blank = _chunk_has_dash_or_blank(chunk)
    if has_dash_blank:
        flags.append(FLAG_DASH_OR_BLANK_CELLS)

    sec_low = strip_accents_lower(chunk.section_title)
    if chunk.fiscal_year is not None and any(
        fy == chunk.fiscal_year and pat in sec_low for fy, pat in CROSS_DOC_DISCREPANCY_RULES
    ):
        flags.append(FLAG_CROSS_DOC_DISCREPANCY)

    if chunk.needs_human_review or chunk.extraction_method == METHOD_OCR:
        rel_level = RELIABILITY_PRIMARY_OCR_REVIEW
    elif chunk.extraction_quality == QUALITY_HIGH:
        rel_level = RELIABILITY_PRIMARY_HIGH
    elif chunk.extraction_quality == QUALITY_MEDIUM:
        rel_level = RELIABILITY_PRIMARY_MEDIUM
    else:
        rel_level = RELIABILITY_PRIMARY_OCR_REVIEW

    auth_notice = (
        PRIMARY_TABLE_AUTHORITY_NOTICE
        if chunk.content_type == CONTENT_FINANCIAL_TABLE
        else PRIMARY_TEXT_AUTHORITY_NOTICE
    )

    covered_years_set: set[int] = set()
    if chunk.fiscal_year is not None:
        covered_years_set.add(chunk.fiscal_year)
    if tbl is not None:
        covered_years_set.update(tbl.fiscal_years_detected)

    header_ctx = f"{chunk.fiscal_year or ''} {chunk.section_title} {chunk.subsection_title}".strip()
    unit_ctx = ""
    if tbl is not None:
        if tbl.unit_status == UNIT_STATUS_UNCONFIRMED:
            unit_ctx = "unite non confirmee montants"
        elif tbl.unit_detected:
            unit_ctx = f"unite {tbl.unit_detected}"
    full_indexable = f"{header_ctx}\n{unit_ctx}\n{chunk.chunk_text}".strip()

    extra_warns = list(chunk.warnings)
    if has_dash_blank:
        extra_warns.append(
            "Ce tableau contient des tirets ('-') ou des cellules vides : ne jamais les interpréter comme zéro."
        )

    return _IndexEntry(
        passage_id=chunk.chunk_id,
        source_kind=SOURCE_PRIMARY_DOCUMENT,
        document_id=chunk.document_id,
        entity_id=chunk.entity_id,
        entity_name=chunk.entity_name,
        fiscal_year=chunk.fiscal_year,
        covered_fiscal_years=tuple(sorted(covered_years_set)),
        source_file=chunk.source_file,
        page_number=chunk.page_number,
        section_title=chunk.section_title,
        subsection_title=chunk.subsection_title,
        content_type=chunk.content_type,
        text=chunk.chunk_text,
        searchable_header=header_ctx,
        extraction_method=chunk.extraction_method,
        extraction_quality=chunk.extraction_quality,
        needs_human_review=chunk.needs_human_review,
        reliability_level=rel_level,
        authority_notice=auth_notice,
        unit_detected=tbl.unit_detected if tbl is not None else "",
        unit_status=tbl.unit_status if tbl is not None else "",
        table_structuring_status=tbl.structuring_status if tbl is not None else "",
        has_dash_or_blank_cells=has_dash_blank,
        linked_statement=chunk.structured_data_link.statement_code,
        linked_observation_ids=chunk.structured_data_link.observation_ids,
        sensitivity_flags=tuple(dict.fromkeys(flags)),
        warnings=tuple(dict.fromkeys(extra_warns)),
        raw_tokens=tuple(tokenize_raw(full_indexable)),
        fr_tokens=tuple(tokenize_french_financial(full_indexable)),
        char_ngrams=tuple(tokenize_char_ngrams(full_indexable)),
        detected_language=chunk.detected_language,
        language_confidence=chunk.language_confidence,
        language_review_required=chunk.language_review_required,
    )


def _build_analytical_entry(rec: AnalyticalRecord) -> _IndexEntry:
    primary_fy = (
        rec.fiscal_years[-1] if len(rec.fiscal_years) == 1 else (rec.fiscal_years[-1] if rec.fiscal_years else None)
    )
    full_indexable = (
        f"{rec.finding_id} {' '.join(str(y) for y in rec.fiscal_years)} "
        f"{' '.join(rec.related_anomaly_ids)} {rec.title}\n{rec.summary_text}"
    )
    needs_rev = (
        rec.reliability_level == RELIABILITY_ANALYTICAL_PROVISIONAL or FLAG_OCR_HUMAN_REVIEW in rec.sensitivity_flags
    )
    warns = [ANALYTICAL_AUTHORITY_NOTICE]
    if rec.reliability_level == RELIABILITY_ANALYTICAL_PROVISIONAL:
        warns.append("Hypothèse analytique non confirmée faute de preuve documentaire écrite (PV d'AG requis).")

    return _IndexEntry(
        passage_id=rec.finding_id,
        source_kind=SOURCE_ANALYTICAL_FINDING,
        document_id=rec.finding_id,
        entity_id=rec.entity_id,
        entity_name=rec.entity_name,
        fiscal_year=primary_fy,
        covered_fiscal_years=rec.fiscal_years,
        source_file=rec.source_file,
        page_number=None,
        section_title=rec.title,
        subsection_title=rec.finding_type,
        content_type=rec.finding_type,
        text=rec.summary_text,
        searchable_header=rec.title,
        extraction_method="deterministic_audit_registry",
        extraction_quality="analytical_derived",
        needs_human_review=needs_rev,
        reliability_level=rec.reliability_level,
        authority_notice=ANALYTICAL_AUTHORITY_NOTICE,
        unit_detected="",
        unit_status="unconfirmed_in_table" if FLAG_UNCONFIRMED_UNIT in rec.sensitivity_flags else "",
        table_structuring_status="",
        has_dash_or_blank_cells=False,
        linked_statement="",
        linked_observation_ids=rec.related_observation_ids,
        sensitivity_flags=rec.sensitivity_flags,
        warnings=tuple(warns),
        raw_tokens=tuple(tokenize_raw(full_indexable)),
        fr_tokens=tuple(tokenize_french_financial(full_indexable)),
        char_ngrams=tuple(tokenize_char_ngrams(full_indexable)),
    )


def load_chunks_from_jsonl(chunks_jsonl_path: Path) -> list[DocumentChunk]:
    """Charge en lecture seule les 25 `DocumentChunk` de `document_chunks.jsonl`."""
    chunks: list[DocumentChunk] = []
    for line in chunks_jsonl_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        chunk_text = str(rec["chunk_text"])
        language_profile = detect_language(chunk_text)
        ts_raw = rec.get("table_structure")
        tbl: TableStructure | None = None
        if isinstance(ts_raw, dict):
            parsed_rows = tuple(
                TableRowExtract(
                    row_label=str(r["row_label"]),
                    values=tuple(str(v) for v in r.get("values", [])),
                    raw_line=str(r["raw_line"]),
                )
                for r in ts_raw.get("parsed_rows", [])
            )
            tbl = TableStructure(
                table_title=str(ts_raw["table_title"]),
                column_headers=tuple(str(x) for x in ts_raw.get("column_headers", [])),
                row_labels=tuple(str(x) for x in ts_raw.get("row_labels", [])),
                fiscal_years_detected=tuple(int(x) for x in ts_raw.get("fiscal_years_detected", [])),
                unit_detected=str(ts_raw.get("unit_detected") or ""),
                unit_status=str(ts_raw.get("unit_status") or ""),
                parsed_rows=parsed_rows,
                associated_notes=tuple(str(x) for x in ts_raw.get("associated_notes", [])),
                structuring_status=str(ts_raw["structuring_status"]),
                structuring_notes=str(ts_raw["structuring_notes"]),
                is_continuation=bool(ts_raw.get("is_continuation", False)),
                authoritative_for_calculations=bool(ts_raw.get("authoritative_for_calculations", False)),
            )

        lnk_raw = rec.get("structured_data_link")
        if isinstance(lnk_raw, dict) and lnk_raw.get("is_linked"):
            lnk = StructuredDataLink(
                is_linked=True,
                link_basis=str(lnk_raw["link_basis"]),
                matched_section_label=str(lnk_raw["matched_section_label"]),
                statement_code=str(lnk_raw["statement_code"]),
                observation_count=int(lnk_raw["observation_count"]),
                observation_ids=tuple(str(x) for x in lnk_raw.get("observation_ids", [])),
                metric_codes=tuple(str(x) for x in lnk_raw.get("metric_codes", [])),
            )
        else:
            lnk = EMPTY_STRUCTURED_LINK

        chunks.append(
            DocumentChunk(
                chunk_id=str(rec["chunk_id"]),
                document_id=str(rec["document_id"]),
                entity_id=str(rec["entity_id"]),
                entity_name=str(rec["entity_name"]),
                fiscal_year=int(rec["fiscal_year"]) if rec.get("fiscal_year") is not None else None,
                document_type=str(rec["document_type"]),
                source_file=str(rec["source_file"]),
                page_number=int(rec["page_number"]),
                section_title=str(rec["section_title"]),
                subsection_title=str(rec["subsection_title"]),
                content_type=str(rec["content_type"]),
                extraction_method=str(rec["extraction_method"]),
                extraction_quality=str(rec["extraction_quality"]),
                needs_human_review=bool(rec["needs_human_review"]),
                raw_text_hash=str(rec["raw_text_hash"]),
                normalized_page_hash=str(rec["normalized_page_hash"]),
                chunk_text=chunk_text,
                chunk_hash=str(rec["chunk_hash"]),
                chunk_index=int(rec["chunk_index"]),
                total_chunks=int(rec["total_chunks"]),
                created_at=str(rec["created_at"]),
                char_count=int(rec["char_count"]),
                word_count=int(rec["word_count"]),
                line_count=int(rec["line_count"]),
                layout_mode=str(rec["layout_mode"]),
                layout_column=int(rec["layout_column"]),
                visual_render_path=str(rec.get("visual_render_path") or ""),
                page_store_path=str(rec.get("page_store_path") or ""),
                table_structure=tbl,
                structured_data_link=lnk,
                warnings=tuple(str(x) for x in rec.get("warnings", [])),
                detected_language=str(rec.get("detected_language") or language_profile.language),
                language_confidence=float(rec.get("language_confidence") or language_profile.confidence),
                language_detector_version=str(rec.get("language_detector_version") or ""),
                language_review_required=bool(
                    rec.get("language_review_required", language_profile.human_review_required)
                ),
            )
        )
    return chunks


# Traduction française explicite des codes d'anomalies Phase 1 pour la recherche francophone
ANOMALY_FRENCH_LABELS: dict[str, str] = {
    "revenue": "Chiffre d'affaires annuel vs compte de résultat",
    "net_income": "Résultat net bilan vs compte de résultat",
    "ordinary_activities_result": (
        "Résultat des activités ordinaires (RAO = résultat d'exploitation + résultat financier)"
    ),
    "net_cash_closing": "Trésorerie nette de clôture (tableau des flux de trésorerie TFT vs bilan)",
    "earnings_appropriation_unit": (
        "Unité monétaire non confirmée du tableau de projet d'affectation du résultat (MONTANTS : FCFA ou kFCFA)"
    ),
    "premium_distribution": "Coquille de libellé sur la distribution de la prime d'émission ('prime de mission')",
    "ocr_review": "Document PDF 2023 scanné sans couche texte native (risque OCR et revue visuelle)",
    "appropriation_precision": (
        "Différence d'échelle et d'arrondi entre résultat net kFCFA et affectation en FCFA exacts"
    ),
}


def load_analytical_records(
    anomalies_csv_path: Path,
    phase2_1_md_path: Path | None = None,
    *,
    primary_chunks: list[DocumentChunk] | None = None,
    workspace_root: Path | None = None,
) -> list[AnalyticalRecord]:
    """Charge en lecture seule les anomalies A001-A012 et les dossiers ISSUE-* Phase 2.1."""
    records: list[AnalyticalRecord] = []
    chunks = primary_chunks or []

    try:
        anom_rel = (
            anomalies_csv_path.resolve().relative_to(workspace_root.resolve()).as_posix()
            if workspace_root is not None
            else anomalies_csv_path.as_posix()
        )
    except ValueError:
        anom_rel = anomalies_csv_path.as_posix()

    anom_df = pd.read_csv(anomalies_csv_path, dtype=str, keep_default_na=False, encoding=CSV_ENCODING)
    for row in anom_df.to_dict(orient="records"):
        aid = str(row["anomaly_id"]).strip()
        fy_str = str(row["fiscal_year"]).strip()
        fys = (int(fy_str),) if fy_str.isdigit() else ()
        mcode = str(row["metric_code"]).strip()
        atype = str(row["anomaly_type"]).strip()
        status = str(row["status"]).strip()
        sev = str(row["severity"]).strip()
        fr_label = ANOMALY_FRENCH_LABELS.get(mcode, mcode)

        flags = [FLAG_ANALYTICAL_NOT_PUBLISHED]
        if "unit" in atype:
            flags.append(FLAG_UNCONFIRMED_UNIT)
        if "cross_" in atype or "reconciliation" in atype:
            flags.append(FLAG_CROSS_DOC_DISCREPANCY)
        if "ocr" in atype:
            flags.append(FLAG_OCR_HUMAN_REVIEW)

        rel = RELIABILITY_ANALYTICAL_PROVISIONAL if status == "provisional" else RELIABILITY_ANALYTICAL_VERIFIED

        ref_chunks = tuple(
            c.chunk_id for c in chunks if c.fiscal_year in fys and c.content_type == CONTENT_FINANCIAL_TABLE
        )
        ref_pdfs = tuple(sorted({c.source_file for c in chunks if c.fiscal_year in fys}))

        title = f"Anomalie Phase 1 {aid} (FY{fy_str}) — {fr_label}"
        summary = (
            f"[Constat analytique Phase 1 — {aid}] Exercice : {fy_str} | Indicateur : {mcode} ({fr_label}) | "
            f"Type : {atype} | Sévérité : {sev} | Statut : {status}.\n"
            f"Valeurs sources : {row['source_values']}.\n"
            f"Attendu / contrôle : {row['check_or_expected']} | Écart : {row['difference']}.\n"
            f"Détails : {row['details']}"
        )
        records.append(
            AnalyticalRecord(
                finding_id=f"ANOM-{aid}",
                finding_type="phase1_anomaly",
                entity_id="FILTISAC_CI",
                entity_name="FILTISAC S.A.",
                fiscal_years=fys,
                title=title,
                summary_text=summary,
                severity=sev,
                status=status,
                reliability_level=rel,
                source_file=anom_rel,
                referenced_pdf_files=ref_pdfs,
                referenced_chunk_ids=ref_chunks,
                related_anomaly_ids=(aid,),
                related_observation_ids=(),
                sensitivity_flags=tuple(dict.fromkeys(flags)),
            )
        )

    if phase2_1_md_path is not None and phase2_1_md_path.is_file():
        try:
            p21_rel = (
                phase2_1_md_path.resolve().relative_to(workspace_root.resolve()).as_posix()
                if workspace_root is not None
                else phase2_1_md_path.as_posix()
            )
        except ValueError:
            p21_rel = phase2_1_md_path.as_posix()

        md_text = phase2_1_md_path.read_text(encoding="utf-8")
        sections = re.split(r"(?m)^##\s+", md_text)[1:]
        for sec_block in sections:
            lines = sec_block.strip().splitlines()
            if not lines:
                continue
            heading = lines[0].strip()
            m_issue = re.search(r"(ISSUE-[A-Z0-9-]+)", heading)
            if not m_issue:
                continue
            issue_id = m_issue.group(1)
            obs_ids = tuple(dict.fromkeys(OBS_ID_RE.findall(sec_block)))
            anom_ids = tuple(dict.fromkeys(ANOM_ID_RE.findall(sec_block)))
            years_found = tuple(
                sorted({int(y) for y in YEAR_QUERY_RE.findall(sec_block) if int(y) in (2021, 2022, 2023, 2024)})
            )

            flags = [FLAG_ANALYTICAL_NOT_PUBLISHED]
            rel = RELIABILITY_ANALYTICAL_VERIFIED
            status = "investigated_unmodified"
            if "UNIT-APPROP" in issue_id:
                flags.append(FLAG_UNCONFIRMED_UNIT)
                rel = RELIABILITY_ANALYTICAL_PROVISIONAL
                status = "unconfirmed_unit_isolated"
            if "CASH-2023" in issue_id:
                flags.append(FLAG_CROSS_DOC_DISCREPANCY)
                flags.append(FLAG_OCR_HUMAN_REVIEW)

            obs_set = set(obs_ids)
            ref_chunks = tuple(c.chunk_id for c in chunks if obs_set & set(c.structured_data_link.observation_ids))
            ref_pdfs = tuple(sorted({c.source_file for c in chunks if c.chunk_id in set(ref_chunks)}))

            records.append(
                AnalyticalRecord(
                    finding_id=issue_id,
                    finding_type="phase2_1_investigation",
                    entity_id="FILTISAC_CI",
                    entity_name="FILTISAC S.A.",
                    fiscal_years=years_found,
                    title=f"Investigation Phase 2.1 — {heading}",
                    summary_text=f"## {sec_block.strip()}",
                    severity="high" if "CASH-2023" in issue_id else "medium",
                    status=status,
                    reliability_level=rel,
                    source_file=p21_rel,
                    referenced_pdf_files=ref_pdfs,
                    referenced_chunk_ids=ref_chunks,
                    related_anomaly_ids=anom_ids,
                    related_observation_ids=obs_ids,
                    sensitivity_flags=tuple(dict.fromkeys(flags)),
                )
            )

    return records


class DualIndexRetriever:
    """Moteur de recherche à double index séparant strictement documents sources et constats analytiques."""

    def __init__(
        self,
        primary_chunks: list[DocumentChunk],
        analytical_records: list[AnalyticalRecord] | None = None,
    ) -> None:
        self.primary_chunks = list(primary_chunks)
        self.analytical_records = list(analytical_records or [])
        self._primary_index = _BM25SubIndex(
            [_build_primary_entry(c) for c in self.primary_chunks],
            source_kind=SOURCE_PRIMARY_DOCUMENT,
        )
        self._analytical_index = _BM25SubIndex(
            [_build_analytical_entry(r) for r in self.analytical_records],
            source_kind=SOURCE_ANALYTICAL_FINDING,
        )

    @classmethod
    def from_workspace(cls, workspace_root: Path) -> DualIndexRetriever:
        chunks_path = workspace_root / "data" / "processed" / "document_intelligence" / "document_chunks.jsonl"
        anom_path = workspace_root / "data" / "processed" / "phase1" / "extraction_anomalies.csv"
        p21_path = workspace_root / "archive" / "phase2_1" / "anomaly-investigation.md"

        chunks = load_chunks_from_jsonl(chunks_path)
        analytical = (
            load_analytical_records(
                anom_path,
                p21_path if p21_path.is_file() else None,
                primary_chunks=chunks,
                workspace_root=workspace_root,
            )
            if anom_path.is_file()
            else []
        )
        return cls(primary_chunks=chunks, analytical_records=analytical)

    def search_primary(
        self,
        query: str,
        *,
        top_k: int = 5,
        variant_id: str = VARIANT_BM25_METADATA,
        filters: RetrievalFilters | None = None,
        min_score: float = 0.45,
        min_topical_coverage: float = 0.16,
    ) -> IndexRetrievalResponse:
        """Recherche exclusivement dans les 25 chunks publiés des PDF sources."""
        return self._primary_index.search(
            query,
            top_k=top_k,
            variant_id=variant_id,
            filters=filters,
            min_score=min_score,
            min_topical_coverage=min_topical_coverage,
        )

    def search_analytical(
        self,
        query: str,
        *,
        top_k: int = 5,
        variant_id: str = VARIANT_BM25_METADATA,
        filters: RetrievalFilters | None = None,
        min_score: float = 0.45,
        min_topical_coverage: float = 0.16,
    ) -> IndexRetrievalResponse:
        """Recherche exclusivement dans l'index séparé des constats analytiques VANTIQ."""
        return self._analytical_index.search(
            query,
            top_k=top_k,
            variant_id=variant_id,
            filters=filters,
            min_score=min_score,
            min_topical_coverage=min_topical_coverage,
        )

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        variant_id: str = VARIANT_BM25_METADATA,
        index_scope: str = SCOPE_BOTH_SEPARATED,
        filters: RetrievalFilters | None = None,
    ) -> DualRetrievalResponse:
        """Interroge un ou les deux index sans jamais fusionner les deux listes."""
        if index_scope not in (SCOPE_PRIMARY, SCOPE_ANALYTICAL, SCOPE_BOTH_SEPARATED):
            raise ValueError(f"index_scope invalide : {index_scope!r}")

        prim = (
            self.search_primary(query, top_k=top_k, variant_id=variant_id, filters=filters)
            if index_scope in (SCOPE_PRIMARY, SCOPE_BOTH_SEPARATED)
            else None
        )
        anal = (
            self.search_analytical(query, top_k=top_k, variant_id=variant_id, filters=filters)
            if index_scope in (SCOPE_ANALYTICAL, SCOPE_BOTH_SEPARATED)
            else None
        )
        return DualRetrievalResponse(
            query=query,
            variant_id=variant_id,
            index_scope=index_scope,
            primary_response=prim,
            analytical_response=anal,
        )
