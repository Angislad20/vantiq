import { For, Show, createMemo } from "solid-js";
import type { DueDiligenceReport, Metric } from "../api";
import {
  cleanBusinessText,
  formatDelta,
  formatMetricValue,
  qualityLabel,
  qualityTone,
  readinessMeta,
} from "../format";
import { FinancialChart } from "./FinancialChart";
import { IconArrowRight, IconDownload } from "./Icons";

const SUMMARY_METRIC_CODES = [
  "ebitda_margin",
  "operating_margin",
  "net_cash",
  "gearing",
];

interface ExecutiveSummaryProps {
  report: DueDiligenceReport | null;
  metrics: Metric[];
  allMetrics: Metric[];
  fiscalYear: number;
  fiscalYears: number[];
  onOpenQa: (presetQuestion: string) => void;
  onOpenMetrics: () => void;
  onOpenFindings: () => void;
}

export function ExecutiveSummaryView(props: ExecutiveSummaryProps) {
  const readiness = () =>
    readinessMeta(props.report?.investment_readiness_status ?? "standard_review");

  const summaryKpis = createMemo(() => {
    const byKey = new Map<string, Metric>();
    for (const m of props.allMetrics.length ? props.allMetrics : props.metrics) {
      byKey.set(`${m.metric_code}:${m.fiscal_year}`, m);
    }
    const prevYear = props.fiscalYear - 1;
    return SUMMARY_METRIC_CODES.map((code) => {
      const current = byKey.get(`${code}:${props.fiscalYear}`);
      const previous = byKey.get(`${code}:${prevYear}`);
      if (!current) return null;
      const delta = previous
        ? formatDelta(current.value, previous.value, current.unit)
        : { text: "", sign: "flat" as const };
      return {
        current,
        deltaText: delta.text && delta.text !== "—" ? `${delta.text} vs ${prevYear}` : "",
        deltaSign: delta.sign,
      };
    }).filter(
      (
        item,
      ): item is { current: Metric; deltaText: string; deltaSign: "pos" | "neg" | "flat" } =>
        item !== null,
    );
  });

  const priorityFindings = createMemo(() => {
    const rep = props.report;
    if (!rep) return [];
    return [
      ...rep.further_investigations.map((item) => ({
        ...item,
        categoryLabel: "Investigation prioritaire",
        tone: "danger" as const,
      })),
      ...rep.accounting_cash_divergences.map((item) => ({
        ...item,
        categoryLabel: "Divergence résultat / trésorerie",
        tone: "caution" as const,
      })),
    ].slice(0, 3);
  });

  return (
    <div class="editorial-stack">
      <Show when={props.report}>
        {(rep) => (
          <section class="editorial-lead" aria-label="Position de synthèse">
            <div class="lead-row">
              <div class="lead-status">
                <span class={`status-badge tone-${readiness().tone}`}>
                  <i class="status-dot-inline" />
                  {readiness().label}
                </span>
                <span class="meta-muted">
                  {rep().quality_summary.reliable} indicateurs fiables ·{" "}
                  {rep().quality_summary.conditional} sous réserve
                </span>
              </div>
              <button
                type="button"
                class="btn-secondary no-print"
                onClick={() => window.print()}
              >
                <IconDownload />
                Imprimer / PDF
              </button>
            </div>
            <p class="lead-text">{cleanBusinessText(rep().readiness_summary)}</p>
          </section>
        )}
      </Show>

      <Show when={summaryKpis().length > 0}>
        <section
          class="kpi-strip"
          aria-label={`Indicateurs clés ${props.fiscalYear}`}
        >
          <For each={summaryKpis()}>
            {({ current, deltaText, deltaSign }) => (
              <div class="kpi-cell">
                <div class="kpi-cell-head">
                  <span class="kpi-label">{current.label}</span>
                  <Show when={current.quality_status !== "reliable"}>
                    <span class={`inline-quality ${qualityTone(current.quality_status)}`}>
                      {qualityLabel(current.quality_status)}
                    </span>
                  </Show>
                </div>
                <div class="kpi-number">
                  {formatMetricValue(current.value, current.unit)}
                </div>
                <div class="kpi-sub">
                  <span>Exercice {props.fiscalYear}</span>
                  <Show when={deltaText}>
                    <span
                      class="kpi-delta"
                      classList={{
                        pos: deltaSign === "pos",
                        neg: deltaSign === "neg",
                      }}
                    >
                      {deltaText}
                    </span>
                  </Show>
                </div>
              </div>
            )}
          </For>
        </section>
      </Show>

      <FinancialChart
        allMetrics={props.allMetrics.length ? props.allMetrics : props.metrics}
        fiscalYears={props.fiscalYears}
      />

      <Show when={props.report}>
        <section class="editorial-section" aria-label="Points d'attention prioritaires">
          <div class="section-head">
            <div>
              <h2 class="section-title">Points d’attention prioritaires</h2>
              <p class="section-subtitle">
                Trois éléments majeurs à examiner avant décision d’investissement.
              </p>
            </div>
            <div class="section-links">
              <button type="button" class="btn-ghost" onClick={() => props.onOpenMetrics()}>
                États & Ratios <IconArrowRight />
              </button>
              <button type="button" class="btn-ghost" onClick={() => props.onOpenFindings()}>
                Voir tout le registre <IconArrowRight />
              </button>
            </div>
          </div>

          <Show
            when={priorityFindings().length > 0}
            fallback={
              <p class="empty-note">
                Aucun point d’investigation prioritaire relevé sur les exercices disponibles.
              </p>
            }
          >
            <ul class="editorial-list">
              <For each={priorityFindings()}>
                {(item) => (
                  <li class="editorial-row">
                    <div class="editorial-row-main">
                      <div class="editorial-row-top">
                        <span class={`tag-minimal tone-${item.tone}`}>
                          {item.categoryLabel}
                        </span>
                        <span class="row-years">
                          {item.fiscal_years.join(" – ")}
                        </span>
                      </div>
                      <h3 class="row-title">{cleanBusinessText(item.title)}</h3>
                      <p class="row-desc">{cleanBusinessText(item.explanation)}</p>
                    </div>
                    <div class="editorial-row-side">
                      <button
                        type="button"
                        class="btn-link"
                        onClick={() =>
                          props.onOpenQa(`Explique ce constat : ${item.title}`)
                        }
                      >
                        Approfondir <IconArrowRight />
                      </button>
                    </div>
                  </li>
                )}
              </For>
            </ul>
          </Show>
        </section>
      </Show>
    </div>
  );
}
