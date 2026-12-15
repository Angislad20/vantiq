import { For, Show, createMemo, createSignal } from "solid-js";
import type { Metric } from "../api";
import {
  formatMetricValue,
  groupMetricsByCategory,
  qualityLabel,
  qualityTone,
} from "../format";

interface MetricsViewProps {
  metrics: Metric[];
  allMetrics: Metric[];
  fiscalYear: number;
  fiscalYears: number[];
}

export function MetricsView(props: MetricsViewProps) {
  const [selectedCategory, setSelectedCategory] = createSignal<string>("all");
  const [qualityFilter, setQualityFilter] = createSignal<string>("all");
  const [viewMode, setViewMode] = createSignal<"table" | "cards">("table");

  const categories = createMemo(() => groupMetricsByCategory(props.metrics));

  const filteredMetrics = createMemo(() => {
    return props.metrics.filter((m) => {
      if (selectedCategory() !== "all" && m.category !== selectedCategory()) {
        return false;
      }
      if (qualityFilter() === "reliable" && m.quality_status !== "reliable") {
        return false;
      }
      if (
        qualityFilter() === "conditional" &&
        m.quality_status !== "conditional"
      ) {
        return false;
      }
      if (
        qualityFilter() === "available" &&
        (m.quality_status === "unavailable" || m.quality_status === "excluded")
      ) {
        return false;
      }
      return true;
    });
  });

  const multiYearRows = createMemo(() => {
    const source = props.allMetrics.length > 0 ? props.allMetrics : props.metrics;
    const filtered = source.filter((m) => {
      if (selectedCategory() !== "all" && m.category !== selectedCategory()) {
        return false;
      }
      return true;
    });

    const byCode = new Map<
      string,
      {
        metric_code: string;
        label: string;
        category: string;
        unit: string;
        formula: string;
        byYear: Map<number, Metric>;
      }
    >();

    for (const item of filtered) {
      let row = byCode.get(item.metric_code);
      if (!row) {
        row = {
          metric_code: item.metric_code,
          label: item.label,
          category: item.category,
          unit: item.unit,
          formula: item.formula,
          byYear: new Map(),
        };
        byCode.set(item.metric_code, row);
      }
      row.byYear.set(item.fiscal_year, item);
    }

    return [...byCode.values()].filter((row) => {
      const latest = row.byYear.get(props.fiscalYear);
      if (qualityFilter() === "reliable") {
        return latest?.quality_status === "reliable";
      }
      if (qualityFilter() === "conditional") {
        return latest?.quality_status === "conditional";
      }
      if (qualityFilter() === "available") {
        return [...row.byYear.values()].some(
          (v) => v.quality_status === "reliable" || v.quality_status === "conditional",
        );
      }
      return true;
    });
  });

  return (
    <section class="metrics-workspace">
      <div class="toolbar-card">
        <div class="filter-pills" role="group" aria-label="Filtrer par catégorie">
          <button
            type="button"
            class="pill-btn"
            classList={{ active: selectedCategory() === "all" }}
            onClick={() => setSelectedCategory("all")}
          >
            Toutes ({props.metrics.length})
          </button>
          <For each={categories()}>
            {(group) => (
              <button
                type="button"
                class="pill-btn"
                classList={{ active: selectedCategory() === group.category }}
                onClick={() => setSelectedCategory(group.category)}
              >
                {group.label} ({group.items.length})
              </button>
            )}
          </For>
        </div>

        <div class="toolbar-right">
          <select
            class="compact-select"
            aria-label="Filtrer par statut de qualité"
            value={qualityFilter()}
            onChange={(e) => setQualityFilter(e.currentTarget.value)}
          >
            <option value="all">Tous les statuts</option>
            <option value="available">Calculés uniquement</option>
            <option value="reliable">Fiables uniquement</option>
            <option value="conditional">Conditionnels uniquement</option>
          </select>

          <div class="segmented" role="group" aria-label="Mode d'affichage">
            <button
              type="button"
              classList={{ active: viewMode() === "table" }}
              onClick={() => setViewMode("table")}
            >
              Comparatif
            </button>
            <button
              type="button"
              classList={{ active: viewMode() === "cards" }}
              onClick={() => setViewMode("cards")}
            >
              Cartes ({props.fiscalYear})
            </button>
          </div>
        </div>
      </div>

      <Show
        when={viewMode() === "table"}
        fallback={
          <Show
            when={filteredMetrics().length > 0}
            fallback={
              <div class="empty-metrics">
                Aucun indicateur ne correspond aux filtres sélectionnés.
              </div>
            }
          >
            <div class="metrics-grid">
              <For each={filteredMetrics()}>
                {(metric) => (
                  <article class="metric-card">
                    <div class="metric-card-top">
                      <span class="metric-code">
                        {metric.metric_code.replaceAll("_", " ")}
                      </span>
                      <span
                        class={`quality-badge ${qualityTone(metric.quality_status)}`}
                      >
                        {qualityLabel(metric.quality_status)}
                      </span>
                    </div>
                    <h3>{metric.label}</h3>
                    <div class="metric-value">
                      {formatMetricValue(metric.value, metric.unit)}
                    </div>
                    <Show when={metric.formula}>
                      <div class="metric-formula" title={metric.formula}>
                        <code>{metric.formula}</code>
                      </div>
                    </Show>
                    <div class="metric-footer">
                      <span>
                        {metric.source_observation_ids.length} observation
                        {metric.source_observation_ids.length === 1 ? "" : "s"}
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
          </Show>
        }
      >
        <div class="table-card">
          <div class="table-scroll">
            <table class="dd-table">
              <thead>
                <tr>
                  <th>Indicateur & formule</th>
                  <For each={props.fiscalYears}>
                    {(year) => (
                      <th
                        class="num-col"
                        classList={{ activeYear: year === props.fiscalYear }}
                      >
                        FY {year}
                      </th>
                    )}
                  </For>
                  <th>Statut ({props.fiscalYear})</th>
                </tr>
              </thead>
              <tbody>
                <For each={multiYearRows()}>
                  {(row) => {
                    const current = () => row.byYear.get(props.fiscalYear);
                    return (
                      <tr>
                        <td>
                          <div class="table-metric-title">{row.label}</div>
                          <div class="table-metric-sub">
                            <span>{row.metric_code}</span>
                            <Show when={row.formula}>
                              <code>{row.formula}</code>
                            </Show>
                          </div>
                        </td>
                        <For each={props.fiscalYears}>
                          {(year) => {
                            const cell = () => row.byYear.get(year);
                            return (
                              <td
                                class="num-col"
                                classList={{
                                  activeYear: year === props.fiscalYear,
                                  mutedCell:
                                    !cell() ||
                                    cell()?.quality_status === "unavailable" ||
                                    cell()?.quality_status === "excluded",
                                }}
                                title={cell()?.quality_notes || ""}
                              >
                                {cell()
                                  ? formatMetricValue(cell()!.value, cell()!.unit)
                                  : "—"}
                              </td>
                            );
                          }}
                        </For>
                        <td>
                          <Show when={current()} fallback="—">
                            {(item) => (
                              <span
                                class={`quality-badge ${qualityTone(item().quality_status)}`}
                                title={item().quality_notes}
                              >
                                {qualityLabel(item().quality_status)}
                              </span>
                            )}
                          </Show>
                        </td>
                      </tr>
                    );
                  }}
                </For>
              </tbody>
            </table>
          </div>
        </div>
      </Show>
    </section>
  );
}
