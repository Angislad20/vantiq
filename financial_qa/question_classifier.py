"""Classificateur déterministe des questions d'analyse financière (Phase 4.4 — zéro LLM).

Identifie de manière 100 % déterministe et traçable :
    - la catégorie (`question_type` parmi les 7 catégories canoniques) ;
    - l'entité ciblée (`FILTISAC_CI` ou entité hors périmètre) ;
    - les exercices demandés (explicites, plages `entre X et Y` / `depuis X`, hors périmètre) ;
    - les concepts et codes exacts (`Observation` / `MetricRecord`) ;
    - les ambiguïtés conceptuelles ou temporelles, sans arbitrage silencieux ;
    - les termes hors périmètre / non résolus (`unresolved_terms`).
"""

from __future__ import annotations

import re

from document_intelligence.retriever import strip_accents_lower
from financial_qa.evidence_models import (
    QTYPE_ANALYTICAL_FINDING,
    QTYPE_CROSS_SOURCE,
    QTYPE_DATA_AVAILABILITY,
    QTYPE_DOCUMENT_FACT,
    QTYPE_FINANCIAL_METRIC,
    QTYPE_FINANCIAL_RATIO,
    QTYPE_FINANCIAL_TREND,
    SRC_ANALYTICAL_FINDING,
    SRC_FINANCIAL_ENGINE,
    SRC_PRIMARY_DOCUMENT,
    SRC_VALIDATION_CHECKS,
    ClassifiedIntent,
    MetricConceptRef,
)

DEFAULT_CORPUS_ENTITY_ID = "FILTISAC_CI"
KNOWN_CORPUS_YEARS: tuple[int, ...] = (2021, 2022, 2023, 2024)

# Entités tierces connues pour détecter les questions hors périmètre d'émetteur
FOREIGN_ENTITIES: dict[str, str] = {
    "sonatel": "SONATEL",
    "orange": "ORANGE",
    "sgbci": "SGBCI",
    "sgci": "SGCI",
    "ecobank": "ECOBANK",
    "coris": "CORIS",
    "palmci": "PALMCI",
    "siph": "SIPH",
    "solibra": "SOLIBRA",
    "nestle": "NESTLE",
    "totalenergies": "TOTALENERGIES",
    "cie": "CIE",
    "sodeci": "SODECI",
    "air liquide": "AIR_LIQUIDE",
    "movis": "MOVIS",
    "sicable": "SICABLE",
    "unilever": "UNILEVER",
    "nsia": "NSIA",
}

# Catalogue canonique des concepts financiers (patterns ASCII normalisés sans accents)
CONCEPT_CATALOGUE: tuple[tuple[tuple[str, ...], MetricConceptRef], ...] = (
    (
        ("marge ebitda", "marge d'ebitda", "marge ebe", "marge d'ebe"),
        MetricConceptRef(
            concept_key="ebitda_margin",
            label_fr="Marge EBE / EBITDA",
            kind="calculated_metric",
            observation_codes=("ebitda_ebe", "revenue_statement"),
            calculated_codes=("ebitda_margin",),
            statements=("income_statement",),
        ),
    ),
    (
        ("marge operationnelle", "marge d'exploitation"),
        MetricConceptRef(
            concept_key="operating_margin",
            label_fr="Marge opérationnelle",
            kind="calculated_metric",
            observation_codes=("operating_income", "revenue_statement"),
            calculated_codes=("operating_margin",),
            statements=("income_statement",),
        ),
    ),
    (
        ("marge nette",),
        MetricConceptRef(
            concept_key="net_margin",
            label_fr="Marge nette",
            kind="calculated_metric",
            observation_codes=("net_income_income_statement", "revenue_statement", "hao_result"),
            calculated_codes=("net_margin",),
            statements=("income_statement",),
        ),
    ),
    (
        ("roa operationnel", "operating roa", "rentabilite economique operationnelle"),
        MetricConceptRef(
            concept_key="operating_roa",
            label_fr="ROA opérationnel",
            kind="calculated_metric",
            observation_codes=("operating_income", "total_assets"),
            calculated_codes=("operating_roa",),
            statements=("income_statement", "balance_sheet"),
        ),
    ),
    (
        ("roa ordinaire", "ordinary roa"),
        MetricConceptRef(
            concept_key="ordinary_roa",
            label_fr="ROA ordinaire",
            kind="calculated_metric",
            observation_codes=("ordinary_activities_result", "total_assets"),
            calculated_codes=("ordinary_roa",),
            statements=("income_statement", "balance_sheet"),
        ),
    ),
    (
        ("roa", "rendement des actifs", "return on assets"),
        MetricConceptRef(
            concept_key="roa",
            label_fr="ROA (rendement des actifs)",
            kind="calculated_metric",
            observation_codes=("net_income_income_statement", "total_assets", "hao_result"),
            calculated_codes=("roa", "operating_roa", "ordinary_roa"),
            statements=("income_statement", "balance_sheet"),
        ),
    ),
    (
        ("roe", "rendement des capitaux propres", "return on equity"),
        MetricConceptRef(
            concept_key="roe",
            label_fr="ROE (rendement des capitaux propres)",
            kind="calculated_metric",
            observation_codes=("net_income_income_statement", "share_capital", "hao_result"),
            calculated_codes=("roe",),
            statements=("income_statement", "balance_sheet"),
        ),
    ),
    (
        ("current ratio", "ratio de liquidite generale", "liquidite courante"),
        MetricConceptRef(
            concept_key="current_ratio",
            label_fr="Current ratio (et proxy SYSCOHADA)",
            kind="calculated_metric",
            observation_codes=("inventory", "receivables_and_similar", "cash_assets", "operating_liabilities"),
            calculated_codes=("current_ratio", "syscohada_short_term_liquidity_proxy"),
            statements=("balance_sheet",),
        ),
    ),
    (
        ("quick ratio", "ratio de liquidite reduite"),
        MetricConceptRef(
            concept_key="quick_ratio",
            label_fr="Quick ratio (et proxy SYSCOHADA)",
            kind="calculated_metric",
            observation_codes=("receivables_and_similar", "cash_assets", "operating_liabilities"),
            calculated_codes=("quick_ratio", "syscohada_quick_liquidity_proxy"),
            statements=("balance_sheet",),
        ),
    ),
    (
        ("gearing", "levier financier"),
        MetricConceptRef(
            concept_key="gearing",
            label_fr="Gearing",
            kind="calculated_metric",
            observation_codes=("financial_debt", "cash_liabilities", "cash_assets"),
            calculated_codes=("gearing", "net_financial_debt", "shareholders_equity"),
            statements=("balance_sheet",),
        ),
    ),
    (
        ("autonomie financiere",),
        MetricConceptRef(
            concept_key="financial_autonomy",
            label_fr="Autonomie financière",
            kind="calculated_metric",
            observation_codes=("total_assets", "share_capital"),
            calculated_codes=("financial_autonomy", "shareholders_equity"),
            statements=("balance_sheet",),
        ),
    ),
    (
        ("conversion ebe", "ebitda cash conversion", "conversion du resultat", "cash conversion"),
        MetricConceptRef(
            concept_key="cash_conversion",
            label_fr="Conversion du résultat / EBE en trésorerie",
            kind="calculated_metric",
            observation_codes=("operating_cash_flow", "ebitda_ebe", "operating_working_capital_change"),
            calculated_codes=("ebitda_cash_conversion", "cash_conversion_ratio"),
            statements=("cash_flow", "income_statement"),
        ),
    ),
    (
        ("free cash flow", "flux de tresorerie disponible", "fcf"),
        MetricConceptRef(
            concept_key="free_cash_flow",
            label_fr="Free cash flow organique vs flux avant financement",
            kind="calculated_metric",
            observation_codes=("operating_cash_flow", "investing_cash_flow"),
            calculated_codes=("free_cash_flow_organic_capex", "cash_flow_before_financing"),
            statements=("cash_flow",),
        ),
    ),
    (
        (
            "tresorerie apres la distribution",
            "tresorerie apres distribution",
            "situation de tresorerie apres",
            "pro forma",
            "apres distribution",
        ),
        MetricConceptRef(
            concept_key="post_distribution_pro_forma",
            label_fr="Situation pro forma post-distribution",
            kind="calculated_metric",
            observation_codes=("cash_assets", "cash_liabilities", "total_distribution", "dividend_proposed"),
            calculated_codes=(
                "net_cash",
                "proposed_total_distribution_xof",
                "pro_forma_net_cash_after_distribution",
                "pro_forma_post_distribution_equity",
            ),
            statements=("balance_sheet", "distribution_summary", "earnings_appropriation"),
        ),
    ),
    (
        ("taux de distribution", "distribution totale", "payout"),
        MetricConceptRef(
            concept_key="distribution_ratios",
            label_fr="Taux de distribution des dividendes et primes",
            kind="calculated_metric",
            observation_codes=("dividend_proposed", "appropriation_net_income", "total_distribution"),
            calculated_codes=("dividend_payout_ratio", "total_distribution_ratio", "proposed_total_distribution_xof"),
            statements=("earnings_appropriation", "distribution_summary"),
        ),
    ),
    (
        ("chiffre d'affaires", "chiffre daffaires", "ventes"),
        MetricConceptRef(
            concept_key="revenue",
            label_fr="Chiffre d'affaires",
            kind="observation",
            observation_codes=("revenue", "revenue_statement", "revenue_change", "revenue_change_pct"),
            calculated_codes=("revenue_growth", "revenue_change_xof"),
            statements=("annual_revenue", "income_statement"),
        ),
    ),
    (
        ("resultat net", "benefice net", "benefices"),
        MetricConceptRef(
            concept_key="net_income",
            label_fr="Résultat net",
            kind="observation",
            observation_codes=("net_income_income_statement", "net_income_balance"),
            calculated_codes=("net_income_growth", "net_income_change_xof", "net_margin"),
            statements=("income_statement", "balance_sheet"),
        ),
    ),
    (
        ("excedent brut d'exploitation", "ebitda", "ebe"),
        MetricConceptRef(
            concept_key="ebitda_ebe",
            label_fr="Excédent brut d'exploitation (EBE)",
            kind="observation",
            observation_codes=("ebitda_ebe",),
            calculated_codes=("ebitda_margin", "ebitda_growth", "ebitda_change_xof"),
            statements=("income_statement",),
        ),
    ),
    (
        ("resultat d'exploitation", "resultat operationnel", "performance operationnelle", "activite operationnelle"),
        MetricConceptRef(
            concept_key="operating_income",
            label_fr="Résultat d'exploitation / performance opérationnelle",
            kind="composite",
            observation_codes=(
                "operating_income",
                "ebitda_ebe",
                "revenue_statement",
                "cafg",
                "operating_cash_flow",
            ),
            calculated_codes=(
                "operating_margin",
                "operating_roa",
                "operating_income_growth",
                "operating_income_change_xof",
                "ebitda_margin",
                "ebitda_growth",
                "revenue_growth",
            ),
            statements=("income_statement", "cash_flow"),
        ),
    ),
    (
        ("resultat financier", "produits financiers", "charges financieres"),
        MetricConceptRef(
            concept_key="financial_result",
            label_fr="Résultat financier",
            kind="observation",
            observation_codes=("financial_result", "financial_income", "financial_expenses"),
            calculated_codes=(),
            statements=("income_statement",),
        ),
    ),
    (
        ("resultat des activites ordinaires", "rao"),
        MetricConceptRef(
            concept_key="ordinary_activities_result",
            label_fr="Résultat des activités ordinaires (RAO)",
            kind="observation",
            observation_codes=("ordinary_activities_result",),
            calculated_codes=("ordinary_roa",),
            statements=("income_statement",),
        ),
    ),
    (
        ("resultat hao", "hors activites ordinaires", "hao"),
        MetricConceptRef(
            concept_key="hao_result",
            label_fr="Résultat HAO",
            kind="observation",
            observation_codes=("hao_result",),
            calculated_codes=(),
            statements=("income_statement",),
        ),
    ),
    (
        ("impot sur le resultat", "impot"),
        MetricConceptRef(
            concept_key="income_tax",
            label_fr="Impôt sur le résultat",
            kind="observation",
            observation_codes=("income_tax",),
            calculated_codes=(),
            statements=("income_statement",),
        ),
    ),
    (
        ("nouveaux emprunts", "nouv. emprunts", "nouvel emprunt"),
        MetricConceptRef(
            concept_key="new_borrowings",
            label_fr="Nouveaux emprunts (TFT)",
            kind="observation",
            observation_codes=("new_borrowings", "borrowings_repayment", "foreign_capital_financing_flow"),
            calculated_codes=(),
            statements=("cash_flow",),
        ),
    ),
    (
        ("flux de tresorerie", "tableau de flux", "tft", "tresorerie"),
        MetricConceptRef(
            concept_key="net_cash",
            label_fr="Trésorerie nette et flux de trésorerie",
            kind="composite",
            observation_codes=(
                "net_cash_opening",
                "cash_change",
                "net_cash_closing",
                "cash_assets",
                "cash_liabilities",
                "operating_cash_flow",
            ),
            calculated_codes=("net_cash", "operating_cash_flow", "investing_cash_flow", "financing_cash_flow"),
            statements=("cash_flow", "balance_sheet"),
        ),
    ),
    (
        ("dette financiere nette", "endettement net"),
        MetricConceptRef(
            concept_key="net_financial_debt",
            label_fr="Dette financière nette",
            kind="calculated_metric",
            observation_codes=("financial_debt", "cash_liabilities", "cash_assets"),
            calculated_codes=("net_financial_debt", "gearing"),
            statements=("balance_sheet",),
        ),
    ),
    (
        ("dettes financieres", "dette financiere"),
        MetricConceptRef(
            concept_key="financial_debt",
            label_fr="Dettes financières",
            kind="observation",
            observation_codes=("financial_debt",),
            calculated_codes=("financial_debt", "financial_debt_growth", "debt_to_equity"),
            statements=("balance_sheet",),
        ),
    ),
    (
        ("affectation du resultat", "tableaux d'affectation", "tableau d'affectation", "affectation"),
        MetricConceptRef(
            concept_key="earnings_appropriation",
            label_fr="Tableau d'affectation du résultat",
            kind="observation",
            observation_codes=(
                "appropriation_net_income",
                "legal_reserve_allocation",
                "dividend_proposed",
                "retained_earnings_opening",
                "retained_earnings_closing",
            ),
            calculated_codes=("dividend_payout_ratio",),
            statements=("earnings_appropriation",),
        ),
    ),
    (
        ("prime d'emission", "prime de mission", "distributions", "dividende"),
        MetricConceptRef(
            concept_key="distributions_and_premium",
            label_fr="Distributions et prime d'émission",
            kind="observation",
            observation_codes=(
                "share_premium",
                "share_premium_distribution",
                "total_distribution",
                "gross_dividend_per_share",
                "dividend_proposed",
            ),
            calculated_codes=("total_distribution_ratio", "proposed_total_distribution_xof"),
            statements=("distribution_summary", "share_premium_distribution", "earnings_appropriation"),
        ),
    ),
    (
        ("capitaux propres", "fonds propres", "capital social"),
        MetricConceptRef(
            concept_key="shareholders_equity",
            label_fr="Capitaux propres / fonds propres",
            kind="calculated_metric",
            observation_codes=("share_capital", "premiums_and_reserves", "net_income_balance", "equity_total"),
            calculated_codes=("shareholders_equity", "pro_forma_post_distribution_equity", "financial_autonomy"),
            statements=("balance_sheet", "earnings_appropriation", "share_premium_distribution"),
        ),
    ),
    (
        ("bfr", "besoin en fonds de roulement"),
        MetricConceptRef(
            concept_key="working_capital_bfr",
            label_fr="Besoin en fonds de roulement (BFR)",
            kind="calculated_metric",
            observation_codes=("inventory", "receivables_and_similar", "operating_liabilities"),
            calculated_codes=("working_capital_bfr", "operating_working_capital_bfr"),
            statements=("balance_sheet",),
        ),
    ),
    (
        ("charges de personnel",),
        MetricConceptRef(
            concept_key="personnel_expense",
            label_fr="Charges de personnel",
            kind="observation",
            observation_codes=("personnel_expense",),
            calculated_codes=(),
            statements=("income_statement",),
        ),
    ),
    (
        ("immobilisations financieres",),
        MetricConceptRef(
            concept_key="financial_assets",
            label_fr="Immobilisations financières",
            kind="observation",
            observation_codes=("financial_assets",),
            calculated_codes=(),
            statements=("balance_sheet",),
        ),
    ),
    (
        ("total actif", "total passif", "total des actifs"),
        MetricConceptRef(
            concept_key="total_assets",
            label_fr="Total actif / passif",
            kind="observation",
            observation_codes=("total_assets", "total_liabilities_and_equity"),
            calculated_codes=("total_assets_growth", "total_assets_change_xof"),
            statements=("balance_sheet",),
        ),
    ),
)

# Concepts polysémiques lorsqu'employés sans qualificatif
AMBIGUOUS_CONCEPT_GROUPS: tuple[tuple[re.Pattern[str], tuple[str, ...], str], ...] = (
    (
        re.compile(r"\b(?:la|quelle)\s+marge\b"),
        ("ebitda_margin", "operating_margin", "net_margin"),
        "Le terme « marge » sans qualificatif est ambigu : marge EBE/EBITDA, marge opérationnelle ou marge nette ?",
    ),
    (
        re.compile(r"\b(?:la|quelle)\s+dette\b|\bendettement\b(?!\s+net)"),
        ("financial_debt", "gross_financial_debt", "net_financial_debt", "operating_liabilities"),
        "Le terme « dette » / « endettement » peut désigner les dettes financières stables, "
        "la dette financière brute (avec trésorerie-passif) ou la dette financière nette.",
    ),
    (
        re.compile(r"\b(?:la|quelle)\s+rentabilite\b"),
        ("ebitda_margin", "operating_margin", "net_margin", "roa", "operating_roa", "roe"),
        (
            "Le terme « rentabilité » est ambigu : marge (EBE/opérationnelle/nette) "
            "ou rentabilité des capitaux (ROA, Operating ROA, ROE) ?"
        ),
    ),
    (
        re.compile(r"\b(?:le|quel)\s+ratio\s+de\s+liquidite\b|\bliquidite\b(?!\s+(?:generale|reduite|courante))"),
        ("syscohada_short_term_liquidity_proxy", "syscohada_quick_liquidity_proxy", "net_cash"),
        (
            "Le terme « liquidité » peut désigner le proxy de liquidité à court terme, "
            "le proxy réduit ou la trésorerie nette."
        ),
    ),
)

# Termes ou sujets notoirement hors du périmètre des 3 PDF synthétiques
OUT_OF_CORPUS_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\bcours\s+de\s+bourse\b|\bbrvm\b|\bper\b|\bcapitalisation\s+boursiere\b|\bflottant\b"),
        "données boursières (BRVM / cours / multiples)",
    ),
    (re.compile(r"\beffectif|\bsalarie|\bpyramide\s+des\s+ages|\busine"), "données RH / effectifs par site"),
    (re.compile(r"\blitige|\bprud[' ]?hom|\bdouan|\bcaution|\bhors\s+bilan"), "engagements hors bilan et litiges"),
    (
        re.compile(r"\bacheteur|\bcession\s+des\s+filiales|\bacte\s+de\s+cession|\bcontrepartie"),
        "détail juridique des contreparties / cessions",
    ),
    (
        re.compile(r"\bcapex\s+brut|\bcapex\s+organique|\binvestissements\s+industriels\s+bruts"),
        "Capex brut ventilé (hors cessions)",
    ),
    (re.compile(r"\bnombre\s+d[' ]?actions\b"), "nombre exact d'actions en circulation"),
    (
        re.compile(r"\bmature|\becheancier|\bech[eé]ance.*dette|< ?12\s*mois"),
        "échéancier des dettes financières (< 1 an / > 1 an)",
    ),
    (
        re.compile(r"\bclient|\bfournisseur\s+principal|\bcarnet\s+de\s+commandes|\bpart\s+de\s+marche"),
        "données commerciales / clients / parts de marché",
    ),
)

YEAR_ANY_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
YEAR_RANGE_RE = re.compile(r"\b(?:entre|de)\s+(202[0-6])\s+(?:et|a|-)\s+(202[0-6])\b")
SINCE_YEAR_RE = re.compile(r"\bdepuis\s+(202[0-6])\b")

CA_SHORT_RE = re.compile(r"\bca\b")
DATA_AVAIL_RE = re.compile(
    r"\bquelles?\s+informations?\s+manquent\b|\binformations?\s+manquantes?\b|\bdonnees?\s+manquantes?\b"
    r"|\bcompl[eé]tude\b|\bdue\s+diligence\s+compl[eè]te\b|\blacunes?\b"
)
ANOMALY_RE = re.compile(
    r"\banomalie|\bincoherence|\becart|\bdivergence|\bsigne\b|\bverifi(?:cation|er)\b|\bcoquille\b"
    r"|\bocr\b|\bscan\b|\berreur\b"
)
TREND_RE = re.compile(
    r"\bevolu(?:e|tion)\b|\bprogression\b|\btendance\b|\bcroissance\b|\bhausse\s+entre\b|\bbaisse\s+entre\b"
    r"|\bdepuis\s+202\d\b|\bentre\s+202\d\s+et\s+202\d\b"
)
CAUSAL_RE = re.compile(r"\bpourquoi\b|\bqu[' ]est-ce\s+qui\s+explique\b|\bcomment\s+expliquer\b|\ba\s+cause\s+de\b")
EVALUATIVE_RE = re.compile(
    r"\bpeut-?on\s+conclure\b|\bs[' ]est-?elle\s+amelioree\b|\bamelioree?\b|\bam[eé]lioration\b"
    r"|\bd[eé]gradation\b|\bd[eé]t[eé]rior[eé]e?\b"
)
PRO_FORMA_RE = re.compile(r"\bapres\s+la?\s*distribution\b|\bapres\s+affectation\b|\bpro\s+forma\b")
DOC_FACT_RE = re.compile(
    r"\bque\s+dit\s+le\s+rapport\b|\bdans\s+quel\s+(?:document|tableau|section)\b|\bou\s+(?:est|sont)\s+publie"
    r"|\bunite\b|\bsiege\s+social\b|\bnumero\s+rc\b|\bcertification\b|\bcommissaire|\breferentiel\b"
    r"|\bpresente(?:e|s)?\b"
)
RATIO_RE = re.compile(
    r"\bmarge\b|\broa\b|\broe\b|\bgearing\b|\bautonomie\b|\bratio\b|\btaux\s+de\s+distribution\b"
    r"|\bconversion\b|\bpayout\b|\bmultiple\b"
)


def _extract_fiscal_years(q_norm: str) -> tuple[tuple[int, ...], tuple[int, ...]]:
    years: set[int] = set()
    out_of_scope: set[int] = set()

    for m in YEAR_RANGE_RE.finditer(q_norm):
        y1, y2 = int(m.group(1)), int(m.group(2))
        lo, hi = min(y1, y2), max(y1, y2)
        for y in range(lo, hi + 1):
            if y in KNOWN_CORPUS_YEARS:
                years.add(y)
            else:
                out_of_scope.add(y)

    if m_since := SINCE_YEAR_RE.search(q_norm):
        y0 = int(m_since.group(1))
        max_known = max(KNOWN_CORPUS_YEARS)
        for y in range(y0, max_known + 1):
            if y in KNOWN_CORPUS_YEARS:
                years.add(y)
            else:
                out_of_scope.add(y)

    for m in YEAR_ANY_RE.finditer(q_norm):
        y = int(m.group(1))
        if y in KNOWN_CORPUS_YEARS:
            years.add(y)
        elif 1990 <= y <= 2035 and y != 1965:  # exclure RC CI-ABJ-1965-B-4412
            out_of_scope.add(y)

    return tuple(sorted(years)), tuple(sorted(out_of_scope))


def _match_concepts(q_norm: str) -> list[MetricConceptRef]:
    matched: list[MetricConceptRef] = []
    seen_keys: set[str] = set()

    # Gestion spécifique du sigle 'ca' sans faux positif sur 'cas' ou 'cac'
    for patterns, ref in CONCEPT_CATALOGUE:
        for pat in patterns:
            if len(pat) <= 4:
                found = bool(re.search(rf"\b{re.escape(pat)}\b", q_norm))
            else:
                found = pat in q_norm
            if found and ref.concept_key not in seen_keys:
                matched.append(ref)
                seen_keys.add(ref.concept_key)
                break

    if CA_SHORT_RE.search(q_norm) and "revenue" not in seen_keys:
        for _, ref in CONCEPT_CATALOGUE:
            if ref.concept_key == "revenue":
                matched.append(ref)
                seen_keys.add("revenue")
                break

    return matched


def classify_question(question: str) -> ClassifiedIntent:
    """Classifie de façon déterministe une question d'analyste sans LLM."""
    q_norm = strip_accents_lower(question).strip()
    if not q_norm:
        return ClassifiedIntent(
            question_type=QTYPE_DATA_AVAILABILITY,
            entity=DEFAULT_CORPUS_ENTITY_ID,
            entity_status="assumed_single_entity_corpus",
            fiscal_years=(),
            out_of_scope_years=(),
            requested_metrics=(),
            requested_observation_codes=(),
            requested_calculated_codes=(),
            required_sources=(SRC_VALIDATION_CHECKS,),
            requires_calculation=False,
            requires_cross_source_analysis=False,
            classification_confidence=0.0,
            unresolved_terms=("question_vide",),
            is_ambiguous=True,
            ambiguity_reasons=("Question vide : impossible d'identifier une demande analytique.",),
            is_causal_question=False,
            is_evaluative_claim=False,
            evaluative_claim_polarity="",
        )

    # 1. Entité
    entity = DEFAULT_CORPUS_ENTITY_ID
    entity_status = "resolved" if "filtisac" in q_norm else "assumed_single_entity_corpus"
    for kw, foreign_id in FOREIGN_ENTITIES.items():
        if re.search(rf"\b{re.escape(kw)}\b", q_norm):
            entity = foreign_id
            entity_status = "out_of_corpus"
            break

    # 2. Exercices
    fiscal_years, out_of_scope_years = _extract_fiscal_years(q_norm)

    # 3. Concepts & termes hors corpus
    concepts = _match_concepts(q_norm)
    unresolved: list[str] = []
    for pat, label in OUT_OF_CORPUS_PATTERNS:
        if pat.search(q_norm):
            unresolved.append(label)

    # 4. Signaux sémantiques déterministes
    is_data_avail = bool(DATA_AVAIL_RE.search(q_norm))
    is_anomaly = bool(ANOMALY_RE.search(q_norm))
    is_causal = bool(CAUSAL_RE.search(q_norm))
    is_evaluative = bool(EVALUATIVE_RE.search(q_norm))
    is_pro_forma = bool(PRO_FORMA_RE.search(q_norm))
    is_trend = bool(TREND_RE.search(q_norm)) or len(fiscal_years) >= 3
    is_doc_fact = bool(DOC_FACT_RE.search(q_norm))
    is_ratio = bool(RATIO_RE.search(q_norm))

    eval_polarity = ""
    if is_evaluative:
        if "ameliore" in q_norm or "amelioration" in q_norm:
            eval_polarity = "improvement"
        elif "degrad" in q_norm or "deterior" in q_norm:
            eval_polarity = "deterioration"

    obs_codes = tuple(dict.fromkeys(c for ref in concepts for c in ref.observation_codes))
    calc_codes = tuple(dict.fromkeys(c for ref in concepts for c in ref.calculated_codes))
    req_metrics = tuple(dict.fromkeys([ref.concept_key for ref in concepts]))

    # 5. Ambiguïtés conceptuelles préalables au routage (permettent aussi de détecter les requêtes financières vagues)
    ambiguity_reasons: list[str] = []
    candidate_calc = list(calc_codes)
    ambiguous_metric_hint = ""
    for pat, amb_codes, msg in AMBIGUOUS_CONCEPT_GROUPS:
        if pat.search(q_norm) and not any(
            ref.concept_key
            in ("ebitda_margin", "operating_margin", "net_margin", "net_financial_debt", "financial_debt")
            for ref in concepts
        ):
            ambiguity_reasons.append(msg)
            for ac in amb_codes:
                if ac not in candidate_calc:
                    candidate_calc.append(ac)
            if "marge" in msg or "rentabilite" in msg or "liquidite" in msg:
                ambiguous_metric_hint = QTYPE_FINANCIAL_RATIO
            elif not ambiguous_metric_hint:
                ambiguous_metric_hint = QTYPE_FINANCIAL_METRIC
    calc_codes = tuple(candidate_calc)

    # 6. Décision du `question_type` (ordre de priorité explicite et non ambigu)
    has_operational_perf_mix = "operating_income" in req_metrics or ("net_income" in req_metrics and is_causal)
    if is_data_avail:
        q_type = QTYPE_DATA_AVAILABILITY
    elif is_evaluative or is_pro_forma or (is_causal and not is_anomaly and has_operational_perf_mix):
        q_type = QTYPE_CROSS_SOURCE
    elif is_anomaly and (not is_doc_fact or "signe" in q_norm or "anomalie" in q_norm or "incoherence" in q_norm):
        q_type = QTYPE_ANALYTICAL_FINDING
    elif is_trend:
        q_type = QTYPE_FINANCIAL_TREND
    elif is_doc_fact and not is_ratio:
        q_type = QTYPE_DOCUMENT_FACT
    elif (
        is_ratio
        or any(ref.kind == "calculated_metric" for ref in concepts)
        or ambiguous_metric_hint == QTYPE_FINANCIAL_RATIO
    ):
        q_type = QTYPE_FINANCIAL_RATIO
    elif concepts or ambiguous_metric_hint == QTYPE_FINANCIAL_METRIC:
        q_type = QTYPE_FINANCIAL_METRIC
    elif is_causal:
        q_type = QTYPE_CROSS_SOURCE
    else:
        q_type = QTYPE_DOCUMENT_FACT

    if (
        q_type in (QTYPE_FINANCIAL_METRIC, QTYPE_FINANCIAL_RATIO)
        and not fiscal_years
        and not out_of_scope_years
        and not unresolved
    ):
        ambiguity_reasons.append(
            "Aucun exercice (2021–2024) n'est précisé dans la question : "
            "les données multi-exercices doivent être présentées séparément sans choisir arbitrairement une année."
        )

    is_ambiguous = bool(ambiguity_reasons)

    # 7. Besoin de calcul et sources requises
    requires_calc = (
        q_type in (QTYPE_FINANCIAL_RATIO, QTYPE_FINANCIAL_TREND)
        or bool(calc_codes)
        and (q_type == QTYPE_CROSS_SOURCE or is_ratio or is_pro_forma or is_trend)
    )
    requires_cross = q_type in (QTYPE_CROSS_SOURCE, QTYPE_ANALYTICAL_FINDING) or (
        q_type == QTYPE_DOCUMENT_FACT and ("unite" in q_norm or "affectation" in q_norm)
    )

    sources: list[str] = []
    if q_type in (QTYPE_FINANCIAL_METRIC, QTYPE_FINANCIAL_RATIO, QTYPE_FINANCIAL_TREND, QTYPE_CROSS_SOURCE):
        sources.append(SRC_FINANCIAL_ENGINE)
        sources.append(SRC_PRIMARY_DOCUMENT)
    elif q_type == QTYPE_DOCUMENT_FACT:
        sources.append(SRC_PRIMARY_DOCUMENT)
        if obs_codes or calc_codes:
            sources.append(SRC_FINANCIAL_ENGINE)
    elif q_type == QTYPE_ANALYTICAL_FINDING:
        sources.extend([SRC_ANALYTICAL_FINDING, SRC_VALIDATION_CHECKS, SRC_PRIMARY_DOCUMENT, SRC_FINANCIAL_ENGINE])
    elif q_type == QTYPE_DATA_AVAILABILITY:
        sources.extend([SRC_FINANCIAL_ENGINE, SRC_VALIDATION_CHECKS, SRC_ANALYTICAL_FINDING])

    if requires_cross or is_anomaly or "unite" in q_norm or "affectation" in q_norm:
        if SRC_ANALYTICAL_FINDING not in sources:
            sources.append(SRC_ANALYTICAL_FINDING)
        if SRC_VALIDATION_CHECKS not in sources:
            sources.append(SRC_VALIDATION_CHECKS)

    # 8. Confiance de classification déterministe
    conf = 0.92
    if entity_status == "out_of_corpus" or out_of_scope_years:
        conf -= 0.15
    if unresolved:
        conf -= 0.25
    if is_ambiguous:
        conf -= 0.25
    if not concepts and q_type not in (QTYPE_DATA_AVAILABILITY, QTYPE_ANALYTICAL_FINDING):
        conf -= 0.20
    conf = round(max(0.10, min(0.98, conf)), 2)

    return ClassifiedIntent(
        question_type=q_type,
        entity=entity,
        entity_status=entity_status,
        fiscal_years=fiscal_years,
        out_of_scope_years=out_of_scope_years,
        requested_metrics=req_metrics,
        requested_observation_codes=obs_codes,
        requested_calculated_codes=calc_codes,
        required_sources=tuple(dict.fromkeys(sources)),
        requires_calculation=requires_calc,
        requires_cross_source_analysis=requires_cross,
        classification_confidence=conf,
        unresolved_terms=tuple(dict.fromkeys(unresolved)),
        is_ambiguous=is_ambiguous,
        ambiguity_reasons=tuple(ambiguity_reasons),
        is_causal_question=is_causal,
        is_evaluative_claim=is_evaluative,
        evaluative_claim_polarity=eval_polarity,
    )
