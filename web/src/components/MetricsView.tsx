import { For, Show, createMemo, createSignal } from "solid-js";
import type { Metric } from "../api";
import { downloadMetricsExcelCsv } from "../exportExcel";
import {
  CATEGORY_ORDER,
  categoryLabel,
  cleanBusinessText,
  formatDelta,
  formatMetricValue,
  groupMetricsByCategory,
  humanizeDocumentName,
  humanizeFormula,
  qualityLabel,
  qualityTone,
} from "../format";
import { IconArrowRight, IconClose, IconDownload } from "./Icons";

interface MetricsViewProps {
  companyName: string;
  entityId: string;
  metrics: Metric[];
  allMetrics: Metric[];
  fiscalYear: number;
  fiscalYears: number[];
  onOpenQa: (presetQuestion: string) => void;
}

interface MetricRow {
  metric_code: string;
  label: string;
  category: string;
  unit: string;
  formula: string;
  byYear: Map<number, Metric>;
}

export function MetricsView(props: MetricsViewProps) {
  const [selectedCategory, setSelectedCategory] = createSignal<string>("all");
  const [qualityFilter, setQualityFilter] = createSignal<string>("all");
  const [showUnavailable, setShowUnavailable] = createSignal<boolean>(false);
  const [query, setQuery] = createSignal<string>("");
  const [inspectedCode, setInspectedCode] = createSignal<string | null>(null);

  const sortedYears = createMemo(() =>
    [...props.fiscalYears].sort((a, b) => a - b),
  );
  const categories = createMemo(() => groupMetricsByCategory(props.metrics));

  const allRows = createMemo<MetricRow[]>(() => {
    const source = props.allMetrics.length > 0 ? props.allMetrics : props.metrics;
    const byCode = new Map<string, MetricRow>();

    for (const item of source) {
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
    return [...byCode.values()];
  });

  const unavailableCount = createMemo(
    () =>
      allRows().filter((row) =>
        [...row.byYear.values()].every(
          (v) => v.quality_status === "unavailable" || v.quality_status === "excluded",
        ),
      ).length,
  );

  const visibleRows = createMemo<MetricRow[]>(() => {
    const q = query().trim().toLowerCase();
    return allRows().filter((row) => {
      if (selectedCategory() !== "all" && row.category !== selectedCategory()) {
        return false;
      }
      if (q && !row.label.toLowerCase().includes(q)) {
        return false;
      }
      const hasAnyCalculated = [...row.byYear.values()].some(
        (v) => v.quality_status === "reliable" || v.quality_status === "conditional",
      );
      if (!showUnavailable() && !hasAnyCalculated) {
        return false;
      }
      const latest = row.byYear.get(props.fiscalYear);
      if (qualityFilter() === "reliable") {
        return latest?.quality_status === "reliable";
      }
      if (qualityFilter() === "conditional") {
        return latest?.quality_status === "conditional";
      }
      return true;
    });
  });

  const groupedRows = createMemo(() => {
    const buckets = new Map<string, MetricRow[]>();
    for (const row of visibleRows()) {
      const cat = row.category || "other";
      const list = buckets.get(cat) ?? [];
      list.push(row);
      buckets.set(cat, list);
    }
    const keys = [
      ...CATEGORY_ORDER.filter((k) => buckets.has(k)),
      ...[...buckets.keys()].filter((k) => !CATEGORY_ORDER.includes(k)).sort(),
    ];
    return keys.map((key) => ({
      category: key,
      label: categoryLabel(key),
      rows: buckets.get(key) ?? [],
    }));
  });

  const inspectedRow = createMemo(() => {
    const code = inspectedCode();
    if (!code) return null;
    return allRows().find((r) => r.metric_code === code) ?? null;
  });

  const inspectedCurrent = createMemo(
    () => inspectedRow()?.byYear.get(props.fiscalYear) ?? null,
  );

  return (
    <div class="editorial-stack">
      <section class="editorial-section" aria-label="Tableau financier multi-exercices">
        <div class="section-head">
          <div>
            <h2 class="section-title">Ratios et agrégats financiers</h2>
            <p class="section-subtitle">
              Sélectionnez une ligne pour consulter sa méthode de calcul, ses réserves et les documents sources.
            </p>
          </div>
          <div class="table-controls">
            <input
              type="search"
              class="search-input"
              placeholder="Filtrer par libellé…"
              aria-label="Rechercher un indicateur"
              value={query()}
              onInput={(e) => setQuery(e.currentTarget.value)}
            />
            <select
              class="compact-select"
              aria-label="Filtrer par statut de qualité"
              value={qualityFilter()}
              onChange={(e) => setQualityFilter(e.currentTarget.value)}
            >
              <option value="all">Tous les statuts</option>
              <option value="reliable">Fiables uniquement</option>
              <option value="conditional">Sous réserve uniquement</option>
            </select>
            <button
              type="button"
              class="btn-secondary"
              onClick={() =>
                downloadMetricsExcelCsv(
                  props.companyName,
                  props.entityId,
                  props.allMetrics.length ? props.allMetrics : props.metrics,
                  props.fiscalYears,
                )
              }
            >
              <IconDownload />
              Exporter Excel (.csv)
            </button>
          </div>
        </div>

        <div class="filter-bar">
          <div class="tab-strip" role="tablist" aria-label="Filtrer par catégorie">
            <button
              type="button"
              role="tab"
              aria-selected={selectedCategory() === "all"}
              class="tab-pill"
              classList={{ active: selectedCategory() === "all" }}
              onClick={() => setSelectedCategory("all")}
            >
              Toutes les catégories
            </button>
            <For each={categories()}>
              {(group) => (
                <button
                  type="button"
                  role="tab"
                  aria-selected={selectedCategory() === group.category}
                  class="tab-pill"
                  classList={{ active: selectedCategory() === group.category }}
                  onClick={() => setSelectedCategory(group.category)}
                >
                  {group.label}
                </button>
              )}
            </For>
          </div>

          <Show when={unavailableCount() > 0}>
            <label class="toggle-check">
              <input
                type="checkbox"
                checked={showUnavailable()}
                onChange={(e) => setShowUnavailable(e.currentTarget.checked)}
              />
              <span>
                Afficher les indicateurs indisponibles ({unavailableCount()})
              </span>
            </label>
          </Show>
        </div>

        <div
          class="metrics-split"
          classList={{ "has-inspector": Boolean(inspectedRow()) }}
        >
          <div class="table-surface">
            <Show
              when={visibleRows().length > 0}
              fallback={
                <p class="empty-note padded-note">
                  Aucun indicateur ne correspond aux filtres sélectionnés.
                </p>
              }
            >
              <table class="fin-table">
                <thead>
                  <tr>
                    <th>Indicateur</th>
                    <For each={sortedYears()}>
                      {(year) => (
                        <th
                          class="num-col"
                          classList={{ "active-col": year === props.fiscalYear }}
                        >
                          {year}
                        </th>
                      )}
                    </For>
                    <th class="num-col">Var. N/N-1</th>
                    <th>Fiabilité</th>
                  </tr>
                </thead>
                <tbody>
                  <For each={groupedRows()}>
                    {(group) => (
                      <>
                        <tr class="category-row">
                          <td colSpan={sortedYears().length + 3}>{group.label}</td>
                        </tr>
                        <For each={group.rows}>
                          {(row) => {
                            const current = () => row.byYear.get(props.fiscalYear);
                            const previous = () =>
                              row.byYear.get(props.fiscalYear - 1);
                            const variation = () =>
                              current() && previous()
                                ? formatDelta(
                                    current()!.value,
                                    previous()!.value,
                                    current()!.unit,
                                  )
                                : { text: "—", sign: "flat" as const };
                            return (
                              <tr
                                class="fin-row"
                                classList={{
                                  selected: inspectedCode() === row.metric_code,
                                }}
                                onClick={() =>
                                  setInspectedCode((prev) =>
                                    prev === row.metric_code
                                      ? null
                                      : row.metric_code,
                                  )
                                }
                              >
                                <td class="fin-name">{row.label}</td>
                                <For each={sortedYears()}>
                                  {(year) => {
                                    const cell = () => row.byYear.get(year);
                                    const isUnavailable = () =>
                                      !cell() ||
                                      cell()?.quality_status === "unavailable" ||
                                      cell()?.quality_status === "excluded";
                                    return (
                                      <td
                                        class="num-col"
                                        classList={{
                                          "active-col": year === props.fiscalYear,
                                          "muted-num": isUnavailable(),
                                        }}
                                      >
                                        {cell()
                                          ? formatMetricValue(
                                              cell()!.value,
                                              cell()!.unit,
                                            )
                                          : "—"}
                                      </td>
                                    );
                                  }}
                                </For>
                                <td
                                  class="num-col delta-col"
                                  classList={{
                                    pos: variation().sign === "pos",
                                    neg: variation().sign === "neg",
                                  }}
                                >
                                  {variation().text}
                                </td>
                                <td>
                                  <Show
                                    when={current()}
                                    fallback={<span class="muted-num">—</span>}
                                  >
                                    {(item) => (
                                      <span
                                        class={`inline-quality ${qualityTone(item().quality_status)}`}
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
                      </>
                    )}
                  </For>
                </tbody>
              </table>
            </Show>
          </div>

          <Show when={inspectedRow()}>
            {(row) => (
              <aside class="inspector-drawer" aria-label="Détail de l'indicateur">
                <div class="inspector-head">
                  <div>
                    <div class="inspector-eyebrow">MÉTHODE ET PROVENANCE</div>
                    <h3>{row().label}</h3>
                  </div>
                  <button
                    type="button"
                    class="icon-btn"
                    aria-label="Fermer le panneau de détail"
                    onClick={() => setInspectedCode(null)}
                  >
                    <IconClose />
                  </button>
                </div>

                <div class="inspector-section">
                  <span class="inspector-label">Méthode de calcul</span>
                  <p class="formula-prose">{humanizeFormula(row().formula)}</p>
                </div>

                <Show when={inspectedCurrent()}>
                  {(curr) => (
                    <>
                      <div class="inspector-section">
                        <span class="inspector-label">
                          Exercice {props.fiscalYear}
                        </span>
                        <div class="inspector-val-row">
                          <strong>
                            {formatMetricValue(curr().value, curr().unit)}
                          </strong>
                          <span
                            class={`inline-quality ${qualityTone(curr().quality_status)}`}
                          >
                            {qualityLabel(curr().quality_status)}
                          </span>
                        </div>
                      </div>

                      <Show when={curr().quality_notes}>
                        <div class="inspector-section">
                          <span class="inspector-label">
                            Réserves méthodologiques
                          </span>
                          <p class="inspector-note">
                            {cleanBusinessText(curr().quality_notes)}
                          </p>
                        </div>
                      </Show>

                      <Show when={curr().source_documents.length > 0}>
                        <div class="inspector-section">
                          <span class="inspector-label">
                            Documents financiers sources
                          </span>
                          <ul class="doc-list">
                            <For each={curr().source_documents}>
                              {(doc) => <li>{humanizeDocumentName(doc)}</li>}
                            </For>
                          </ul>
                        </div>
                      </Show>
                    </>
                  )}
                </Show>

                <button
                  type="button"
                  class="btn-secondary full-width"
                  onClick={() =>
                    props.onOpenQa(
                      `Analyse l'évolution de l'indicateur ${row().label} sur l'exercice ${props.fiscalYear}.`,
                    )
                  }
                >
                  Vérifier dans les sources <IconArrowRight />
                </button>
              </aside>
            )}
          </Show>
        </div>
      </section>
    </div>
  );
}
