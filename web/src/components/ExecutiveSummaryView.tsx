import { For, Show } from "solid-js";
import type { DueDiligenceFinding, DueDiligenceReport, Metric } from "../api";
import {
  HEADLINE_METRIC_CODES,
  formatMetricValue,
  qualityLabel,
  qualityTone,
  readinessMeta,
} from "../format";

interface ExecutiveSummaryProps {
  report: DueDiligenceReport | null;
  metrics: Metric[];
  fiscalYear: number;
  onOpenQa: (presetQuestion: string) => void;
  onOpenMetrics: () => void;
}

export function ExecutiveSummaryView(props: ExecutiveSummaryProps) {
  const readiness = () =>
    readinessMeta(props.report?.investment_readiness_status ?? "standard_review");

  const headlineMetrics = () => {
    const byCode = new Map(props.metrics.map((m) => [m.metric_code, m]));
    return HEADLINE_METRIC_CODES.map((code) => byCode.get(code)).filter(
      (item): item is Metric => Boolean(item),
    );
  };

  const qualityPct = (count: number) => {
    const total = props.report?.quality_summary.total ?? 0;
    if (!total) return 0;
    return Math.round((count / total) * 100);
  };

  return (
    <div class="dd-stack">
      <Show when={props.report}>
        {(rep) => (
          <>
            <section
              class={`verdict-banner tone-${readiness().tone}`}
              aria-label="Synthèse de décision d'investissement"
            >
              <div class="verdict-main">
                <div class="verdict-eyebrow">
                  COMITÉ D’INVESTISSEMENT · STATUT DE DUE DILIGENCE
                </div>
                <div class="verdict-title-row">
                  <h2>{readiness().label}</h2>
                  <span class={`verdict-pill tone-${readiness().tone}`}>
                    {rep().fiscal_years.join(" · ")}
                  </span>
                </div>
                <p class="verdict-summary">{rep().readiness_summary}</p>
              </div>
              <div class="verdict-counters">
                <div class="counter-box danger">
                  <strong>{rep().further_investigations.length}</strong>
                  <span>Investigations</span>
                </div>
                <div class="counter-box caution">
                  <strong>{rep().accounting_cash_divergences.length}</strong>
                  <span>Divergences cash</span>
                </div>
                <div class="counter-box warn">
                  <strong>{rep().deteriorations.length}</strong>
                  <span>Dégradations</span>
                </div>
                <div class="counter-box ok">
                  <strong>{rep().improvements.length}</strong>
                  <span>Améliorations</span>
                </div>
              </div>
            </section>

            <section class="quality-strip" aria-label="Fiabilité des indicateurs">
              <div class="quality-strip-head">
                <div>
                  <strong>Couverture & fiabilité des états financiers</strong>
                  <span>
                    {rep().quality_summary.total} indicateurs calculés sur{" "}
                    {rep().fiscal_years.length} exercices
                  </span>
                </div>
                <button
                  type="button"
                  class="link-button"
                  onClick={() => props.onOpenMetrics()}
                >
                  Voir le tableau complet →
                </button>
              </div>
              <div class="quality-bar" role="img" aria-label="Répartition qualité">
                <span
                  class="q-seg ok"
                  style={{ width: `${qualityPct(rep().quality_summary.reliable)}%` }}
                  title={`Fiables : ${rep().quality_summary.reliable}`}
                />
                <span
                  class="q-seg caution"
                  style={{ width: `${qualityPct(rep().quality_summary.conditional)}%` }}
                  title={`Conditionnels : ${rep().quality_summary.conditional}`}
                />
                <span
                  class="q-seg muted"
                  style={{ width: `${qualityPct(rep().quality_summary.unavailable)}%` }}
                  title={`Indisponibles : ${rep().quality_summary.unavailable}`}
                />
                <span
                  class="q-seg danger"
                  style={{ width: `${qualityPct(rep().quality_summary.excluded)}%` }}
                  title={`Exclus : ${rep().quality_summary.excluded}`}
                />
              </div>
              <div class="quality-legend">
                <span>
                  <i class="dot ok" /> Fiables : {rep().quality_summary.reliable}
                </span>
                <span>
                  <i class="dot caution" /> Conditionnels :{" "}
                  {rep().quality_summary.conditional}
                </span>
                <span>
                  <i class="dot muted" /> Indisponibles :{" "}
                  {rep().quality_summary.unavailable}
                </span>
                <span>
                  <i class="dot danger" /> Exclus : {rep().quality_summary.excluded}
                </span>
              </div>
            </section>
          </>
        )}
      </Show>

      <Show when={headlineMetrics().length > 0}>
        <section class="section-block">
          <div class="section-heading">
            <div>
              <h2>Indicateurs clés — Exercice {props.fiscalYear}</h2>
              <span class="section-caption">
                Sélection due diligence (rentabilité, cash, solvabilité) · calculs déterministes Python
              </span>
            </div>
            <button
              type="button"
              class="link-button"
              onClick={() => props.onOpenMetrics()}
            >
              Tous les indicateurs ({props.metrics.length}) →
            </button>
          </div>
          <div class="kpi-grid">
            <For each={headlineMetrics()}>
              {(metric) => (
                <article class="kpi-card">
                  <div class="kpi-top">
                    <span class="kpi-code">
                      {metric.metric_code.replaceAll("_", " ")}
                    </span>
                    <span class={`quality-badge ${qualityTone(metric.quality_status)}`}>
                      {qualityLabel(metric.quality_status)}
                    </span>
                  </div>
                  <h3>{metric.label}</h3>
                  <div class="kpi-value">
                    {formatMetricValue(metric.value, metric.unit)}
                  </div>
                  <div class="kpi-foot">
                    <span>
                      {metric.source_observation_ids.length} obs. source
                    </span>
                    <Show when={metric.quality_notes}>
                      <span class="quality-note" title={metric.quality_notes}>
                        ⓘ Réserve
                      </span>
                    </Show>
                  </div>
                </article>
              )}
            </For>
          </div>
        </section>
      </Show>

      <Show when={props.report}>
        {(rep) => (
          <div class="findings-columns">
            <FindingGroup
              title="Points d’investigation prioritaires"
              subtitle="Éléments nécessitant vérification avant toute décision d’investissement"
              tone="danger"
              items={rep().further_investigations}
              onAsk={props.onOpenQa}
            />
            <FindingGroup
              title="Divergences résultat comptable / trésorerie"
              subtitle="Écarts entre performance comptable et génération de cash"
              tone="caution"
              items={rep().accounting_cash_divergences}
              onAsk={props.onOpenQa}
            />
            <FindingGroup
              title="Dégradations & ruptures de tendance"
              subtitle="Signaux baissiers et inflexions majeures entre exercices"
              tone="warn"
              items={[...rep().deteriorations, ...rep().trend_breaks]}
              onAsk={props.onOpenQa}
            />
            <FindingGroup
              title="Points forts & mouvements inhabituels"
              subtitle="Améliorations mesurées et variations atypiques à contextualiser"
              tone="ok"
              items={[...rep().improvements, ...rep().unusual_movements]}
              onAsk={props.onOpenQa}
            />
          </div>
        )}
      </Show>
    </div>
  );
}

function FindingGroup(props: {
  title: string;
  subtitle: string;
  tone: "danger" | "caution" | "warn" | "ok";
  items: DueDiligenceFinding[];
  onAsk: (q: string) => void;
}) {
  return (
    <section class={`finding-panel tone-${props.tone}`}>
      <div class="finding-panel-head">
        <div>
          <h3>{props.title}</h3>
          <span>{props.subtitle}</span>
        </div>
        <span class="count-pill">{props.items.length}</span>
      </div>
      <Show
        when={props.items.length > 0}
        fallback={<p class="empty-inline">Aucun constat dans cette catégorie.</p>}
      >
        <div class="finding-list">
          <For each={props.items.slice(0, 6)}>
            {(item) => (
              <article class="finding-card">
                <div class="finding-head">
                  <strong>{item.title}</strong>
                  <span class="finding-years">
                    {item.fiscal_years.join(" → ")}
                  </span>
                </div>
                <p>{item.explanation}</p>
                <div class="finding-meta">
                  <div class="obs-tags">
                    <For each={item.observation_ids.slice(0, 4)}>
                      {(obs) => <span>{obs}</span>}
                    </For>
                    <Show when={item.observation_ids.length > 4}>
                      <span>+{item.observation_ids.length - 4}</span>
                    </Show>
                  </div>
                  <button
                    type="button"
                    class="ask-inline"
                    onClick={() =>
                      props.onAsk(`Explique ce constat : ${item.title}`)
                    }
                  >
                    Interroger ↗
                  </button>
                </div>
              </article>
            )}
          </For>
        </div>
      </Show>
    </section>
  );
}
