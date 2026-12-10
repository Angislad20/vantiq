"""Couche déterministe d'analyse financière et génération du rapport Phase 3.2.

Intègre l'ensemble des corrections méthodologiques Phase 3.2 :
    - utilisation des libellés corrigés (`cash_flow_before_financing`,
      `syscohada_short_term_liquidity_proxy`, `syscohada_quick_liquidity_proxy`) ;
    - comparaison explicite `roa` vs `operating_roa` et `ordinary_roa` ;
    - section dédiée à l'analyse pro forma post-distribution (sans la présenter
      comme des états financiers ultérieurs réels).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from financial_engine.data_loader import FinancialDataset, SelectionResult
from financial_engine.data_quality import CONDITIONAL, EXCLUDED, RELIABLE, UNAVAILABLE, MetricRecord

HUNDRED = Decimal(100)
UNUSUAL_PCT_THRESHOLD = Decimal(100)
SEVERE_DROP_PCT_THRESHOLD = Decimal("-75")


def _fr_dec(val: Decimal | None, decimals: int = 2) -> str:
    if val is None:
        return "—"
    q = Decimal(1).scaleb(-decimals) if decimals > 0 else Decimal(1)
    rounded = val.quantize(q, rounding=ROUND_HALF_UP)
    sign = "-" if rounded < 0 else ""
    abs_v = abs(rounded)
    int_part = int(abs_v)
    frac_part = abs_v - int_part
    txt = f"{int_part:,}".replace(",", " ")
    if decimals > 0:
        frac_str = f"{frac_part:.{decimals}f}".split(".")[1]
        txt = f"{txt},{frac_str}"
    return f"{sign}{txt}"


def _fr_metric(rec: MetricRecord | None) -> str:
    if rec is None or rec.numeric_value is None:
        return f"— ({rec.quality_status if rec else 'absent'})"
    if rec.unit == "XOF":
        return f"{_fr_dec(rec.numeric_value, 0)} XOF"
    if rec.unit == "%":
        return f"{_fr_dec(rec.numeric_value, 2)} %"
    return f"{_fr_dec(rec.numeric_value, 4)}x"


def _obs_ids(*sels: SelectionResult) -> tuple[str, ...]:
    out: list[str] = []
    for s in sels:
        if s.observation is not None and s.observation.observation_id not in out:
            out.append(s.observation.observation_id)
    return tuple(out)


def _rec_obs_ids(*recs: MetricRecord | None) -> tuple[str, ...]:
    out: list[str] = []
    for r in recs:
        if r is None:
            continue
        for chunk in (r.numerator_observation_ids, r.denominator_observation_ids):
            for oid in chunk.split(";"):
                if oid and oid not in out:
                    out.append(oid)
    return tuple(out)


@dataclass(frozen=True)
class AnalysisFinding:
    """Constat analytique structuré et intégralement traçable."""

    finding_type: str
    entity_id: str
    fiscal_years: tuple[int, ...]
    metric_codes: tuple[str, ...]
    observation_ids: tuple[str, ...]
    title: str
    explanation: str


@dataclass(frozen=True)
class EntityAnalysis:
    """Résultat complet de l'analyse financière d'une entité (Phase 3.2)."""

    entity_id: str
    entity_name: str
    fiscal_years: tuple[int, ...]
    improvements: tuple[AnalysisFinding, ...]
    deteriorations: tuple[AnalysisFinding, ...]
    trend_breaks: tuple[AnalysisFinding, ...]
    accounting_cash_divergences: tuple[AnalysisFinding, ...]
    unusual_movements: tuple[AnalysisFinding, ...]
    further_investigations: tuple[AnalysisFinding, ...]


def analyze_entity(
    dataset: FinancialDataset,
    entity_id: str,
    metrics: list[MetricRecord],
) -> EntityAnalysis:
    """Produit les six familles de constats analytiques pour `entity_id`."""
    years = tuple(dataset.list_fiscal_years(entity_id))
    idx: dict[tuple[str, int], MetricRecord] = {
        (m.metric_code, m.fiscal_year): m for m in metrics if m.entity_id == entity_id
    }

    def mget(code: str, fy: int) -> MetricRecord | None:
        return idx.get((code, fy))

    improvements: list[AnalysisFinding] = []
    deteriorations: list[AnalysisFinding] = []
    trend_breaks: list[AnalysisFinding] = []
    divergences: list[AnalysisFinding] = []
    unusual: list[AnalysisFinding] = []
    investigations: list[AnalysisFinding] = []

    for i in range(1, len(years)):
        y_prev, y_curr = years[i - 1], years[i]

        rev_g = mget("revenue_growth", y_curr)
        rev_chg = mget("revenue_change_xof", y_curr)
        if rev_g and rev_g.numeric_value is not None and rev_chg and rev_chg.numeric_value is not None:
            if rev_g.numeric_value > 0:
                improvements.append(
                    AnalysisFinding(
                        finding_type="improvement",
                        entity_id=entity_id,
                        fiscal_years=(y_prev, y_curr),
                        metric_codes=("revenue_growth", "revenue_change_xof"),
                        observation_ids=_rec_obs_ids(rev_g),
                        title=f"Progression du chiffre d'affaires en {y_curr} ({_fr_metric(rev_g)})",
                        explanation=(
                            f"Le chiffre d'affaires augmente de {_fr_metric(rev_chg)} "
                            f"entre {y_prev} et {y_curr} ({_fr_metric(rev_g)})."
                        ),
                    )
                )
            elif rev_g.numeric_value < 0:
                deteriorations.append(
                    AnalysisFinding(
                        finding_type="deterioration",
                        entity_id=entity_id,
                        fiscal_years=(y_prev, y_curr),
                        metric_codes=("revenue_growth", "revenue_change_xof"),
                        observation_ids=_rec_obs_ids(rev_g),
                        title=f"Contraction du chiffre d'affaires en {y_curr} ({_fr_metric(rev_g)})",
                        explanation=(
                            f"Le chiffre d'affaires recule de {_fr_metric(rev_chg)} "
                            f"entre {y_prev} et {y_curr} ({_fr_metric(rev_g)})."
                        ),
                    )
                )

        ebe_p, ebe_c = mget("ebitda_margin", y_prev), mget("ebitda_margin", y_curr)
        op_p, op_c = mget("operating_margin", y_prev), mget("operating_margin", y_curr)
        op_chg = mget("operating_income_change_xof", y_curr)
        op_roa_c = mget("operating_roa", y_curr)
        if (
            ebe_p
            and ebe_c
            and ebe_p.numeric_value is not None
            and ebe_c.numeric_value is not None
            and op_p
            and op_c
            and op_p.numeric_value is not None
            and op_c.numeric_value is not None
        ):
            d_ebe = ebe_c.numeric_value - ebe_p.numeric_value
            d_op = op_c.numeric_value - op_p.numeric_value
            if d_ebe > 0 and d_op > 0:
                improvements.append(
                    AnalysisFinding(
                        finding_type="improvement",
                        entity_id=entity_id,
                        fiscal_years=(y_prev, y_curr),
                        metric_codes=("ebitda_margin", "operating_margin", "operating_roa"),
                        observation_ids=_rec_obs_ids(ebe_p, ebe_c, op_p, op_c, op_roa_c),
                        title=f"Redressement des marges opérationnelles en {y_curr}",
                        explanation=(
                            f"Marge EBE : {_fr_metric(ebe_p)} -> {_fr_metric(ebe_c)} ({_fr_dec(d_ebe, 2)} pts) ; "
                            f"marge opérationnelle : {_fr_metric(op_p)} -> {_fr_metric(op_c)} "
                            f"({_fr_dec(d_op, 2)} pts ; Operating ROA : {_fr_metric(op_roa_c)})."
                        ),
                    )
                )
            elif d_ebe < 0 and d_op < 0:
                deteriorations.append(
                    AnalysisFinding(
                        finding_type="deterioration",
                        entity_id=entity_id,
                        fiscal_years=(y_prev, y_curr),
                        metric_codes=("ebitda_margin", "operating_margin", "operating_roa"),
                        observation_ids=_rec_obs_ids(ebe_p, ebe_c, op_p, op_c, op_roa_c),
                        title=f"Dégradation des marges opérationnelles en {y_curr}",
                        explanation=(
                            f"Marge EBE : {_fr_metric(ebe_p)} -> {_fr_metric(ebe_c)} ({_fr_dec(d_ebe, 2)} pts) ; "
                            f"marge opérationnelle : {_fr_metric(op_p)} -> {_fr_metric(op_c)} "
                            f"({_fr_dec(d_op, 2)} pts ; Operating ROA : {_fr_metric(op_roa_c)} ; "
                            f"variation EBIT : {_fr_metric(op_chg)})."
                        ),
                    )
                )

        nm_p, nm_c = mget("net_margin", y_prev), mget("net_margin", y_curr)
        ni_chg = mget("net_income_change_xof", y_curr)
        op_sel = dataset.select(entity_id, y_curr, "income_statement", "operating_income")
        hao_sel = dataset.select(entity_id, y_curr, "income_statement", "hao_result")
        fin_sel = dataset.select(entity_id, y_curr, "income_statement", "financial_result")
        if nm_p and nm_c and nm_p.numeric_value is not None and nm_c.numeric_value is not None:
            if nm_c.numeric_value > nm_p.numeric_value:
                op_falling = op_chg is not None and op_chg.numeric_value is not None and op_chg.numeric_value < 0
                if op_falling:
                    improvements.append(
                        AnalysisFinding(
                            finding_type="improvement",
                            entity_id=entity_id,
                            fiscal_years=(y_prev, y_curr),
                            metric_codes=("net_margin", "roa", "operating_roa", "ordinary_roa", "roe"),
                            observation_ids=(
                                *_rec_obs_ids(nm_p, nm_c, mget("roa", y_curr), op_roa_c, mget("ordinary_roa", y_curr)),
                                *_obs_ids(op_sel, fin_sel, hao_sel),
                            ),
                            title=(
                                f"Hausse de la rentabilité nette comptable en {y_curr} portée hors exploitation "
                                "(sans amélioration opérationnelle)"
                            ),
                            explanation=(
                                f"Marge nette : {_fr_metric(nm_p)} -> {_fr_metric(nm_c)} "
                                f"(ROA {_fr_metric(mget('roa', y_curr))} vs Operating ROA {_fr_metric(op_roa_c)} "
                                f"et Ordinary ROA {_fr_metric(mget('ordinary_roa', y_curr))}, "
                                f"ROE {_fr_metric(mget('roe', y_curr))}). L'expansion provient arithmétiquement "
                                f"du résultat HAO ({_fr_dec(hao_sel.value_xof, 0)} XOF) et du résultat "
                                f"financier ({_fr_dec(fin_sel.value_xof, 0)} XOF), alors que l'EBIT recule "
                                f"({_fr_metric(op_chg)})."
                            ),
                        )
                    )
                else:
                    improvements.append(
                        AnalysisFinding(
                            finding_type="improvement",
                            entity_id=entity_id,
                            fiscal_years=(y_prev, y_curr),
                            metric_codes=("net_margin", "roa", "roe", "net_income_change_xof"),
                            observation_ids=_rec_obs_ids(nm_p, nm_c, mget("roa", y_curr), mget("roe", y_curr)),
                            title=f"Amélioration de la rentabilité nette en {y_curr}",
                            explanation=(
                                f"Marge nette : {_fr_metric(nm_p)} -> {_fr_metric(nm_c)} "
                                f"(ROA {_fr_metric(mget('roa', y_curr))}, ROE {_fr_metric(mget('roe', y_curr))}, "
                                f"variation résultat net : {_fr_metric(ni_chg)})."
                            ),
                        )
                    )

        nfd_p, nfd_c = mget("net_financial_debt", y_prev), mget("net_financial_debt", y_curr)
        aut_p, aut_c = mget("financial_autonomy", y_prev), mget("financial_autonomy", y_curr)
        fd_g = mget("financial_debt_growth", y_curr)
        if nfd_p and nfd_c and nfd_p.numeric_value is not None and nfd_c.numeric_value is not None:
            d_nfd = nfd_c.numeric_value - nfd_p.numeric_value
            if d_nfd < 0:
                improvements.append(
                    AnalysisFinding(
                        finding_type="improvement",
                        entity_id=entity_id,
                        fiscal_years=(y_prev, y_curr),
                        metric_codes=("net_financial_debt", "gearing", "financial_autonomy", "financial_debt_growth"),
                        observation_ids=_rec_obs_ids(nfd_p, nfd_c, aut_p, aut_c),
                        title=f"Désendettement financier net pré-distribution en {y_curr} ({_fr_dec(d_nfd, 0)} XOF)",
                        explanation=(
                            f"Dette financière nette : {_fr_metric(nfd_p)} -> {_fr_metric(nfd_c)} ; "
                            f"gearing : {_fr_metric(mget('gearing', y_prev))} -> "
                            f"{_fr_metric(mget('gearing', y_curr))} ; "
                            f"dette financière hors trésorerie : {_fr_metric(fd_g)} ; "
                            f"autonomie financière : {_fr_metric(aut_p)} -> {_fr_metric(aut_c)}."
                        ),
                    )
                )
            elif d_nfd > 0:
                deteriorations.append(
                    AnalysisFinding(
                        finding_type="deterioration",
                        entity_id=entity_id,
                        fiscal_years=(y_prev, y_curr),
                        metric_codes=("net_financial_debt", "gearing", "financial_autonomy"),
                        observation_ids=_rec_obs_ids(nfd_p, nfd_c, aut_p, aut_c),
                        title=f"Alourdissement de la dette financière nette en {y_curr} (+{_fr_dec(d_nfd, 0)} XOF)",
                        explanation=(
                            f"Dette financière nette : {_fr_metric(nfd_p)} -> {_fr_metric(nfd_c)} ; "
                            f"gearing : {_fr_metric(mget('gearing', y_prev))} -> {_fr_metric(mget('gearing', y_curr))}."
                        ),
                    )
                )

        lp_p = mget("syscohada_short_term_liquidity_proxy", y_prev)
        lp_c = mget("syscohada_short_term_liquidity_proxy", y_curr)
        qp_p = mget("syscohada_quick_liquidity_proxy", y_prev)
        qp_c = mget("syscohada_quick_liquidity_proxy", y_curr)
        if lp_p and lp_c and lp_p.numeric_value is not None and lp_c.numeric_value is not None:
            if lp_c.numeric_value > lp_p.numeric_value:
                improvements.append(
                    AnalysisFinding(
                        finding_type="improvement",
                        entity_id=entity_id,
                        fiscal_years=(y_prev, y_curr),
                        metric_codes=(
                            "syscohada_short_term_liquidity_proxy",
                            "syscohada_quick_liquidity_proxy",
                            "net_cash",
                        ),
                        observation_ids=_rec_obs_ids(lp_p, lp_c, qp_c),
                        title=f"Hausse des proxies de liquidité SYSCOHADA en {y_curr}",
                        explanation=(
                            f"Proxy court terme : {_fr_metric(lp_p)} -> {_fr_metric(lp_c)} ; "
                            f"proxy rapide : {_fr_metric(qp_p)} -> {_fr_metric(qp_c)} "
                            f"(hors échéances < 12 mois de financial_debt ; trésorerie nette : "
                            f"{_fr_metric(mget('net_cash', y_curr))})."
                        ),
                    )
                )

        cfo_p, cfo_c = mget("operating_cash_flow", y_prev), mget("operating_cash_flow", y_curr)
        if cfo_p and cfo_c and cfo_p.numeric_value is not None and cfo_c.numeric_value is not None:
            d_cfo = cfo_c.numeric_value - cfo_p.numeric_value
            if d_cfo < 0:
                cafg_c = dataset.select(entity_id, y_curr, "cash_flow", "cafg")
                cafg_p = dataset.select(entity_id, y_prev, "cash_flow", "cafg")
                deteriorations.append(
                    AnalysisFinding(
                        finding_type="deterioration",
                        entity_id=entity_id,
                        fiscal_years=(y_prev, y_curr),
                        metric_codes=("operating_cash_flow", "ebitda_cash_conversion"),
                        observation_ids=(*_rec_obs_ids(cfo_p, cfo_c), *_obs_ids(cafg_p, cafg_c)),
                        title=f"Recul du flux de trésorerie opérationnel en {y_curr} ({_fr_dec(d_cfo, 0)} XOF)",
                        explanation=(
                            f"Flux opérationnel : {_fr_metric(cfo_p)} -> {_fr_metric(cfo_c)} ; "
                            f"CAFG : {_fr_dec(cafg_p.value_xof, 0)} -> {_fr_dec(cafg_c.value_xof, 0)} XOF."
                        ),
                    )
                )
            elif d_cfo > 0:
                improvements.append(
                    AnalysisFinding(
                        finding_type="improvement",
                        entity_id=entity_id,
                        fiscal_years=(y_prev, y_curr),
                        metric_codes=("operating_cash_flow", "ebitda_cash_conversion"),
                        observation_ids=_rec_obs_ids(cfo_p, cfo_c),
                        title=f"Redressement du flux de trésorerie opérationnel en {y_curr} (+{_fr_dec(d_cfo, 0)} XOF)",
                        explanation=f"Flux opérationnel : {_fr_metric(cfo_p)} -> {_fr_metric(cfo_c)}.",
                    )
                )

    for i in range(2, len(years)):
        y0, y1, y2 = years[i - 2], years[i - 1], years[i]
        for code, label in (
            ("operating_margin", "Marge opérationnelle"),
            ("ebitda_margin", "Marge EBE"),
            ("operating_cash_flow", "Flux de trésorerie opérationnel"),
            ("investing_cash_flow", "Flux de trésorerie d'investissement"),
            ("net_cash", "Trésorerie nette bilancielle"),
        ):
            r0, r1, r2 = mget(code, y0), mget(code, y1), mget(code, y2)
            if not (r0 and r1 and r2) or None in (r0.numeric_value, r1.numeric_value, r2.numeric_value):
                continue
            v0, v1, v2 = r0.numeric_value, r1.numeric_value, r2.numeric_value
            assert v0 is not None and v1 is not None and v2 is not None
            d1, d2 = v1 - v0, v2 - v1
            sign_flip = (v1 > 0 and v2 < 0) or (v1 < 0 and v2 > 0)
            dir_flip = (d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)
            if sign_flip or dir_flip:
                kind = "basculement de signe" if sign_flip else "inversion de trajectoire"
                trend_breaks.append(
                    AnalysisFinding(
                        finding_type="trend_break",
                        entity_id=entity_id,
                        fiscal_years=(y0, y1, y2),
                        metric_codes=(code,),
                        observation_ids=_rec_obs_ids(r0, r1, r2),
                        title=f"Rupture de tendance ({kind}) sur {label} ({y0}–{y2})",
                        explanation=(
                            f"{label} : {_fr_metric(r0)} ({y0}) -> {_fr_metric(r1)} ({y1}) -> {_fr_metric(r2)} ({y2})."
                        ),
                    )
                )

    for fy in years:
        ni_sel = dataset.select(entity_id, fy, "income_statement", "net_income_income_statement")
        cfo_rec = mget("operating_cash_flow", fy)
        conv_rec = mget("cash_conversion_ratio", fy)
        ebe_conv = mget("ebitda_cash_conversion", fy)
        cafg_sel = dataset.select(entity_id, fy, "cash_flow", "cafg")
        wcc_sel = dataset.select(entity_id, fy, "cash_flow", "operating_working_capital_change")
        hao_sel = dataset.select(entity_id, fy, "income_statement", "hao_result")
        op_sel = dataset.select(entity_id, fy, "income_statement", "operating_income")
        nc_bs = mget("net_cash", fy)
        nc_cf = dataset.select(entity_id, fy, "cash_flow", "net_cash_closing")

        if ni_sel.is_usable and cfo_rec and cfo_rec.numeric_value is not None:
            ni_v = ni_sel.value_xof or Decimal(0)
            cfo_v = cfo_rec.numeric_value
            if ni_v > 0 and cfo_v < 0:
                divergences.append(
                    AnalysisFinding(
                        finding_type="divergence",
                        entity_id=entity_id,
                        fiscal_years=(fy,),
                        metric_codes=(
                            "net_margin",
                            "operating_cash_flow",
                            "cash_conversion_ratio",
                            "ebitda_cash_conversion",
                        ),
                        observation_ids=(*_obs_ids(ni_sel, cafg_sel, wcc_sel), *_rec_obs_ids(cfo_rec, ebe_conv)),
                        title=f"Résultat net positif mais flux opérationnel négatif en {fy}",
                        explanation=(
                            f"Résultat net : {_fr_dec(ni_v, 0)} XOF ; CAFG : {_fr_dec(cafg_sel.value_xof, 0)} XOF ; "
                            f"variation BF opérationnel : {_fr_dec(wcc_sel.value_xof, 0)} XOF -> CFO : "
                            f"{_fr_metric(cfo_rec)} (CFO/RN : {_fr_metric(conv_rec)} ; "
                            f"CFO/EBE : {_fr_metric(ebe_conv)})."
                        ),
                    )
                )
            elif (
                conv_rec
                and conv_rec.numeric_value is not None
                and conv_rec.numeric_value < Decimal("0.50")
                and ni_v > 0
            ):
                divergences.append(
                    AnalysisFinding(
                        finding_type="divergence",
                        entity_id=entity_id,
                        fiscal_years=(fy,),
                        metric_codes=("cash_conversion_ratio", "ebitda_cash_conversion", "operating_cash_flow"),
                        observation_ids=(
                            *_obs_ids(ni_sel, cafg_sel, wcc_sel, hao_sel, op_sel),
                            *_rec_obs_ids(cfo_rec, ebe_conv),
                        ),
                        title=(
                            f"Faible conversion du résultat net en flux opérationnel en {fy} ({_fr_metric(conv_rec)})"
                        ),
                        explanation=(
                            f"Résultat net : {_fr_dec(ni_v, 0)} XOF vs CFO : {_fr_metric(cfo_rec)} "
                            f"(CAFG : {_fr_dec(cafg_sel.value_xof, 0)} XOF ; BF opérationnel : "
                            f"{_fr_dec(wcc_sel.value_xof, 0)} XOF ; CFO/EBE : {_fr_metric(ebe_conv)}). "
                            f"HAO : {_fr_dec(hao_sel.value_xof, 0)} XOF vs EBIT : {_fr_dec(op_sel.value_xof, 0)} XOF."
                        ),
                    )
                )
            elif (
                conv_rec
                and conv_rec.numeric_value is not None
                and conv_rec.numeric_value > Decimal("1.50")
                and ni_v > 0
            ):
                divergences.append(
                    AnalysisFinding(
                        finding_type="divergence",
                        entity_id=entity_id,
                        fiscal_years=(fy,),
                        metric_codes=("cash_conversion_ratio", "ebitda_cash_conversion", "operating_cash_flow"),
                        observation_ids=(*_obs_ids(ni_sel, cafg_sel, wcc_sel), *_rec_obs_ids(cfo_rec, ebe_conv)),
                        title=f"Flux opérationnel supérieur à 1,5× le résultat net en {fy} ({_fr_metric(conv_rec)})",
                        explanation=(
                            f"CFO ({_fr_metric(cfo_rec)}) > résultat net ({_fr_dec(ni_v, 0)} XOF) ; "
                            f"CAFG : {_fr_dec(cafg_sel.value_xof, 0)} XOF ; CFO/EBE : {_fr_metric(ebe_conv)}."
                        ),
                    )
                )

        if nc_bs and nc_bs.numeric_value is not None and nc_cf.is_usable and nc_cf.value_xof is not None:
            gap = nc_bs.numeric_value - nc_cf.value_xof
            if gap != 0:
                divergences.append(
                    AnalysisFinding(
                        finding_type="divergence",
                        entity_id=entity_id,
                        fiscal_years=(fy,),
                        metric_codes=("net_cash",),
                        observation_ids=(*_rec_obs_ids(nc_bs), *_obs_ids(nc_cf)),
                        title=f"Écart de trésorerie nette bilan vs flux en {fy} ({_fr_dec(gap, 0)} XOF)",
                        explanation=(
                            f"Trésorerie nette bilancielle ({_fr_metric(nc_bs)}) vs clôture TFT "
                            f"({_fr_dec(nc_cf.value_xof, 0)} XOF) : écart {_fr_dec(gap, 0)} XOF."
                        ),
                    )
                )

    for fy in years:
        for g_code, g_label in (
            ("ebitda_growth", "Croissance de l'EBE"),
            ("operating_income_growth", "Évolution du résultat d'exploitation"),
            ("net_income_growth", "Évolution du résultat net"),
        ):
            rec = mget(g_code, fy)
            if rec and rec.numeric_value is not None:
                if abs(rec.numeric_value) >= UNUSUAL_PCT_THRESHOLD or rec.numeric_value <= SEVERE_DROP_PCT_THRESHOLD:
                    unusual.append(
                        AnalysisFinding(
                            finding_type="unusual",
                            entity_id=entity_id,
                            fiscal_years=(fy - 1, fy),
                            metric_codes=(g_code,),
                            observation_ids=_rec_obs_ids(rec),
                            title=f"Amplitude inhabituelle sur {g_label} en {fy} ({_fr_metric(rec)})",
                            explanation=f"Variation relative : {_fr_metric(rec)} (formule : `{rec.formula}`).",
                        )
                    )

        rev_sel = dataset.select(entity_id, fy, "income_statement", "revenue_statement")
        hao_sel = dataset.select(entity_id, fy, "income_statement", "hao_result")
        cfi_rec = mget("investing_cash_flow", fy)
        cfo_rec = mget("operating_cash_flow", fy)
        cfbf_rec = mget("cash_flow_before_financing", fy)
        if rev_sel.is_usable and hao_sel.is_usable and (rev_sel.value_xof or Decimal(0)) > 0:
            ratio_hao = abs(hao_sel.value_xof or Decimal(0)) / (rev_sel.value_xof or Decimal(1)) * HUNDRED
            if ratio_hao >= Decimal(50):
                unusual.append(
                    AnalysisFinding(
                        finding_type="unusual",
                        entity_id=entity_id,
                        fiscal_years=(fy,),
                        metric_codes=("net_margin", "roa", "operating_roa", "roe"),
                        observation_ids=_obs_ids(hao_sel, rev_sel),
                        title=f"Résultat HAO exceptionnel en {fy} ({_fr_dec(ratio_hao, 2)} % du chiffre d'affaires)",
                        explanation=(
                            f"HAO = {_fr_dec(hao_sel.value_xof, 0)} XOF pour un CA de "
                            f"{_fr_dec(rev_sel.value_xof, 0)} XOF ; ROA ({_fr_metric(mget('roa', fy))}) vs "
                            f"Operating ROA ({_fr_metric(mget('operating_roa', fy))})."
                        ),
                    )
                )

        if (
            cfi_rec
            and cfo_rec
            and cfi_rec.numeric_value is not None
            and cfo_rec.numeric_value is not None
            and cfi_rec.numeric_value > 0
            and cfi_rec.numeric_value > abs(cfo_rec.numeric_value)
        ):
            unusual.append(
                AnalysisFinding(
                    finding_type="unusual",
                    entity_id=entity_id,
                    fiscal_years=(fy,),
                    metric_codes=("investing_cash_flow", "cash_flow_before_financing"),
                    observation_ids=_rec_obs_ids(cfi_rec, cfbf_rec),
                    title=f"Encaissement net d'investissement majeur en {fy} ({_fr_metric(cfi_rec)})",
                    explanation=(
                        f"Le flux d'investissement ({_fr_metric(cfi_rec)}) porte le flux avant financement "
                        f"(`cash_flow_before_financing`) à {_fr_metric(cfbf_rec)} (non assimilable à un FCF organique)."
                    ),
                )
            )

        tot_dist_ratio = mget("total_distribution_ratio", fy)
        pf_cash = mget("pro_forma_net_cash_after_distribution", fy)
        if tot_dist_ratio and tot_dist_ratio.numeric_value is not None and tot_dist_ratio.numeric_value > HUNDRED:
            unusual.append(
                AnalysisFinding(
                    finding_type="unusual",
                    entity_id=entity_id,
                    fiscal_years=(fy,),
                    metric_codes=(
                        "dividend_payout_ratio",
                        "total_distribution_ratio",
                        "pro_forma_net_cash_after_distribution",
                    ),
                    observation_ids=_rec_obs_ids(mget("dividend_payout_ratio", fy), tot_dist_ratio, pf_cash),
                    title=(
                        f"Distribution totale proposée supérieure au résultat net en {fy} "
                        f"({_fr_metric(tot_dist_ratio)})"
                    ),
                    explanation=(
                        f"Taux de distribution sur résultat : {_fr_metric(mget('dividend_payout_ratio', fy))} ; "
                        f"distribution totale proposée (prime incluse) : {_fr_metric(tot_dist_ratio)}. "
                        f"Sous hypothèse pro forma d'un financement 100 % en cash, la trésorerie nette "
                        f"passerait à {_fr_metric(pf_cash)} (non réel)."
                    ),
                )
            )

    blocking_recs = [
        r
        for r in metrics
        if r.entity_id == entity_id
        and r.quality_status == CONDITIONAL
        and "Anomalie bloquante Phase 2" in r.quality_notes
    ]
    if blocking_recs:
        by_fy: dict[int, list[MetricRecord]] = {}
        for r in blocking_recs:
            by_fy.setdefault(r.fiscal_year, []).append(r)
        for fy, recs in sorted(by_fy.items()):
            noun = "indicateur" if len(recs) == 1 else "indicateurs"
            investigations.append(
                AnalysisFinding(
                    finding_type="investigation",
                    entity_id=entity_id,
                    fiscal_years=(fy,),
                    metric_codes=tuple(dict.fromkeys(r.metric_code for r in recs)),
                    observation_ids=_rec_obs_ids(*recs),
                    title=f"Indicateurs {fy} affectés par une anomalie bloquante Phase 2 ({len(recs)} {noun})",
                    explanation=(
                        f"Classés `conditional` (jamais `reliable`) : {', '.join(r.metric_code for r in recs)}."
                    ),
                )
            )

    unit_excl = [
        r
        for r in metrics
        if r.entity_id == entity_id and r.quality_status == EXCLUDED and "unité non confirmée" in r.quality_notes
    ]
    if unit_excl:
        investigations.append(
            AnalysisFinding(
                finding_type="investigation",
                entity_id=entity_id,
                fiscal_years=tuple(sorted({r.fiscal_year for r in unit_excl})),
                metric_codes=tuple(dict.fromkeys(r.metric_code for r in unit_excl)),
                observation_ids=_rec_obs_ids(*unit_excl),
                title="Exclusions liées aux unités non confirmées des affectations 2022–2023 (ISSUE-UNIT-APPROP-22-23)",
                explanation=(
                    "Les indicateurs mobilisant `dividend_proposed` en 2022–2023 restent exclus tant que "
                    "les PV d'AG ne confirment pas formellement l'unité."
                ),
            )
        )

    unavail_codes = ("current_ratio", "quick_ratio", "operating_working_capital_bfr", "free_cash_flow_organic_capex")
    unavail_struct = [
        r
        for r in metrics
        if r.entity_id == entity_id and r.quality_status == UNAVAILABLE and r.metric_code in unavail_codes
    ]
    if unavail_struct:
        investigations.append(
            AnalysisFinding(
                finding_type="investigation",
                entity_id=entity_id,
                fiscal_years=tuple(sorted({r.fiscal_year for r in unavail_struct})),
                metric_codes=unavail_codes,
                observation_ids=_rec_obs_ids(*unavail_struct),
                title=(
                    "Ratios standard indisponibles faute de notes annexes "
                    "(échéancier dettes < 12 mois, BFR exploitation, Capex)"
                ),
                explanation=(
                    "Les ratios standard `current_ratio`, `quick_ratio`, `operating_working_capital_bfr` et "
                    "`free_cash_flow_organic_capex` restent `unavailable` tant que les annexes ne publient pas "
                    "`short_term_financial_debt`, `trade_receivables`/`trade_payables` et `capital_expenditures`."
                ),
            )
        )

    return EntityAnalysis(
        entity_id=entity_id,
        entity_name=dataset.entity_name(entity_id),
        fiscal_years=years,
        improvements=tuple(improvements),
        deteriorations=tuple(deteriorations),
        trend_breaks=tuple(trend_breaks),
        accounting_cash_divergences=tuple(divergences),
        unusual_movements=tuple(unusual),
        further_investigations=tuple(investigations),
    )


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _md_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows:
        lines.append("| " + " | ".join(_md_escape(str(c)) for c in r) + " |")
    return "\n".join(lines)


def build_markdown_report(
    dataset: FinancialDataset,
    all_metrics: list[MetricRecord],
    analyses: list[EntityAnalysis],
) -> str:
    """Génère `financial_analysis_report_phase3_2.md` de manière 100 % déterministe."""
    counts = Counter(m.quality_status for m in all_metrics)
    lines: list[str] = [
        "# VANTIQ — Phase 3.2 : Rapport d'analyse financière (méthodologie corrigée)",
        "",
        "> Généré automatiquement par `financial_engine` à partir de `filtisac_financial_data_clean.csv`. "
        "Intègre les corrections méthodologiques approuvées en Phase 3.1 sans altérer les fichiers Phase 1–3.",
        "",
        "## 1. Bilan global de qualité des indicateurs (Phase 3.2)",
        "",
        f"- **Indicateurs évalués au total :** **{len(all_metrics)}**",
        "",
        _md_table(
            ["Statut de qualité", "Nombre", "Signification"],
            [
                [
                    f"`{RELIABLE}`",
                    str(counts.get(RELIABLE, 0)),
                    (
                        "Entrées primaires confirmées, revues, sans anomalie Phase 2, "
                        "sans distorsion HAO et sans réserve de périmètre."
                    ),
                ],
                [
                    f"`{CONDITIONAL}`",
                    str(counts.get(CONDITIONAL, 0)),
                    (
                        "Calculable mais assorti d'une réserve explicite (anomalie Phase 2, "
                        "distorsion HAO, comparatif 2021, proxy SYSCOHADA ou pro forma)."
                    ),
                ],
                [
                    f"`{UNAVAILABLE}`",
                    str(counts.get(UNAVAILABLE, 0)),
                    (
                        "Donnée absente (antériorité 2020, `short_term_financial_debt`, "
                        "Capex bruts, BFR exploitation strict, distributions 2021–2023)."
                    ),
                ],
                [
                    f"`{EXCLUDED}`",
                    str(counts.get(EXCLUDED, 0)),
                    "Exclu : unité non confirmée (`A008`/`A009`), division par zéro ou dénominateur ≤ 0.",
                ],
            ],
        ),
        "",
    ]

    for analysis in analyses:
        eid = analysis.entity_id
        years = list(analysis.fiscal_years)
        ent_metrics = [m for m in all_metrics if m.entity_id == eid]
        by_code_yr = {(m.metric_code, m.fiscal_year): m for m in ent_metrics}
        ordered_codes = list(dict.fromkeys(m.metric_code for m in ent_metrics))

        lines.append(f"## 2. Tableau de bord complet — {analysis.entity_name} (`{eid}`)")
        lines.append("")
        headers = ["Catégorie", "Code", "Indicateur", "Unité"] + [f"FY {y}" for y in years]
        rows: list[list[str]] = []
        for code in ordered_codes:
            sample = next(m for m in ent_metrics if m.metric_code == code)
            row = [sample.category, f"`{code}`", sample.metric_label, sample.unit]
            for y in years:
                rec = by_code_yr.get((code, y))
                if rec is None:
                    row.append("—")
                elif rec.numeric_value is None:
                    row.append(f"*[{rec.quality_status}]*")
                else:
                    tag = "" if rec.quality_status == RELIABLE else f" ({rec.quality_status[0].upper()})"
                    row.append(f"{_fr_metric(rec)}{tag}")
            rows.append(row)
        lines.append(_md_table(headers, rows))
        lines.append("")

        # Bloc dédié pro forma post-distribution pour chaque exercice disposant des données (ex. FY2024)
        pf_years = [
            y
            for y in years
            if (r := by_code_yr.get(("pro_forma_post_distribution_equity", y))) is not None
            and r.numeric_value is not None
        ]
        if pf_years:
            lines.append("## 2.1 Analyse pro forma post-distribution (hors états financiers réels ultérieurs)")
            lines.append("")
            lines.append(
                "> **Avertissement pro forma :** les montants ci-dessous reflètent les distributions **proposées** "
                "(non prouvées versées) et ne constituent pas des états financiers ultérieurs réels. "
                "La trésorerie nette pro forma repose sur l'**hypothèse explicite** d'un financement 100 % en "
                "trésorerie depuis le solde de clôture, sans flux intermédiaire ni nouveau financement."
            )
            lines.append("")
            pf_rows: list[list[str]] = []
            for y in pf_years:
                for code, lbl in (
                    ("shareholders_equity", "Capitaux propres pré-distribution (bilan)"),
                    ("proposed_earnings_dividend_xof", "Dividendes proposés sur résultat (section 5)"),
                    ("proposed_share_premium_distribution_xof", "Distribution partielle de prime proposée (section 7)"),
                    ("proposed_total_distribution_xof", "Distribution totale proposée (section 7)"),
                    ("pro_forma_post_distribution_equity", "Capitaux propres pro forma post-distribution (section 6)"),
                    ("net_cash", "Trésorerie nette pré-distribution (bilan)"),
                    (
                        "pro_forma_net_cash_after_distribution",
                        "Trésorerie nette pro forma après distribution (hypothèse 100 % cash)",
                    ),
                ):
                    rec = by_code_yr.get((code, y))
                    pf_rows.append(
                        [
                            f"FY {y}",
                            lbl,
                            _fr_metric(rec),
                            rec.quality_status if rec else "—",
                            rec.numerator_observation_ids if rec else "—",
                        ]
                    )
            lines.append(_md_table(["Exercice", "Élément", "Montant", "Statut", "Observations"], pf_rows))
            lines.append("")

        def render_findings(section_num: str, heading: str, items: tuple[AnalysisFinding, ...]) -> None:
            lines.append(f"## {section_num}. {heading}")
            lines.append("")
            if not items:
                lines.append("Aucun constat dans cette catégorie.")
                lines.append("")
                return
            for f in items:
                yrs_txt = "–".join(str(y) for y in f.fiscal_years)
                obs_txt = ", ".join(f"`{o}`" for o in f.observation_ids[:10])
                if len(f.observation_ids) > 10:
                    obs_txt += f" (+{len(f.observation_ids) - 10})"
                codes_txt = ", ".join(f"`{c}`" for c in f.metric_codes)
                lines.append(f"- **[{yrs_txt}] {f.title}**")
                lines.append(f"  - {f.explanation}")
                lines.append(f"  - *Indicateurs :* {codes_txt} | *Observations sources :* {obs_txt}")
            lines.append("")

        render_findings("3", "Améliorations constatées", analysis.improvements)
        render_findings("4", "Dégradations constatées", analysis.deteriorations)
        render_findings("5", "Ruptures de tendance", analysis.trend_breaks)
        render_findings(
            "6", "Divergences entre résultat comptable et flux de trésorerie", analysis.accounting_cash_divergences
        )
        render_findings("7", "Évolutions inhabituelles", analysis.unusual_movements)
        render_findings(
            "8", "Indicateurs nécessitant une investigation complémentaire", analysis.further_investigations
        )

    return "\n".join(lines)
