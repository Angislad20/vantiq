import { For, Show, createMemo, createSignal } from "solid-js";
import type { Metric } from "../api";
import { formatMetricValue } from "../format";

interface SeriesSpec {
  code: string;
  label: string;
  color: string;
  dashed?: boolean;
}

type ChartMode = "operating" | "net" | "balance";

const SERIES_BY_MODE: Record<ChartMode, SeriesSpec[]> = {
  operating: [
    { code: "ebitda_margin", label: "Marge EBE", color: "#1b4332" },
    { code: "operating_margin", label: "Marge opérationnelle", color: "#b08944" },
  ],
  net: [
    { code: "net_margin", label: "Marge nette (incluant HAO)", color: "#b08944" },
    {
      code: "operating_margin",
      label: "Marge opérationnelle",
      color: "#1b4332",
      dashed: true,
    },
  ],
  balance: [
    { code: "net_cash", label: "Trésorerie nette", color: "#1b4332" },
    { code: "net_financial_debt", label: "Dette financière nette", color: "#9b2c2c" },
    {
      code: "operating_cash_flow",
      label: "Flux d’exploitation",
      color: "#b08944",
      dashed: true,
    },
  ],
};

interface FinancialChartProps {
  allMetrics: Metric[];
  fiscalYears: number[];
}

export function FinancialChart(props: FinancialChartProps) {
  const [mode, setMode] = createSignal<ChartMode>("operating");

  const years = createMemo(() => [...props.fiscalYears].sort((a, b) => a - b));
  const specs = createMemo(() => SERIES_BY_MODE[mode()]);
  const unit = createMemo(() => (mode() === "balance" ? "XOF" : "%"));

  const seriesData = createMemo(() => {
    const byKey = new Map<string, number>();
    for (const m of props.allMetrics) {
      const n = Number(m.value);
      if (m.value.trim() !== "" && Number.isFinite(n)) {
        byKey.set(`${m.metric_code}:${m.fiscal_year}`, n);
      }
    }
    return specs().map((spec) => ({
      ...spec,
      points: years().map((year) => ({
        year,
        value: byKey.get(`${spec.code}:${year}`) ?? null,
      })),
    }));
  });

  const bounds = createMemo(() => {
    const values: number[] = [];
    for (const s of seriesData()) {
      for (const pt of s.points) {
        if (pt.value !== null) values.push(pt.value);
      }
    }
    if (values.length === 0) return { min: 0, max: 1 };
    const rawMin = Math.min(0, ...values);
    const rawMax = Math.max(0, ...values);
    const span = rawMax - rawMin || 1;
    return {
      min: rawMin - span * 0.16,
      max: rawMax + span * 0.16,
    };
  });

  const W = 780;
  const H = 236;
  const PAD_L = 78;
  const PAD_R = 32;
  const PAD_T = 22;
  const PAD_B = 34;

  const xForIndex = (idx: number) => {
    const count = years().length;
    if (count <= 1) return PAD_L + (W - PAD_L - PAD_R) / 2;
    return PAD_L + (idx / (count - 1)) * (W - PAD_L - PAD_R);
  };

  const yForValue = (val: number) => {
    const { min, max } = bounds();
    const ratio = (val - min) / (max - min || 1);
    return H - PAD_B - ratio * (H - PAD_T - PAD_B);
  };

  const yTicks = createMemo(() => {
    const { min, max } = bounds();
    const step = (max - min) / 4;
    return [min, min + step, min + step * 2, min + step * 3, max];
  });

  const hasData = createMemo(() =>
    seriesData().some((s) => s.points.some((p) => p.value !== null)),
  );

  const chartTitle = () => {
    if (mode() === "operating") return "Rentabilité opérationnelle (EBE et résultat d’exploitation)";
    if (mode() === "net") return "Écart entre résultat net et performance opérationnelle";
    return "Structure financière et génération de trésorerie";
  };

  const chartSubtitle = () => {
    if (mode() === "operating") {
      return "Échelle dédiée aux marges récurrentes, hors effets exceptionnels.";
    }
    if (mode() === "net") {
      return "Met en évidence le décrochage entre la marge nette publiée et la marge d’exploitation.";
    }
    return "Comparaison de la trésorerie nette, de l’endettement financier net et du flux d’exploitation.";
  };

  return (
    <section class="editorial-section" aria-label="Trajectoire financière multi-exercices">
      <div class="section-head">
        <div>
          <h2 class="section-title">{chartTitle()}</h2>
          <p class="section-subtitle">{chartSubtitle()}</p>
        </div>
        <div class="segmented" role="group" aria-label="Vue graphique">
          <button
            type="button"
            classList={{ active: mode() === "operating" }}
            onClick={() => setMode("operating")}
          >
            Exploitation
          </button>
          <button
            type="button"
            classList={{ active: mode() === "net" }}
            onClick={() => setMode("net")}
          >
            Net vs EBIT
          </button>
          <button
            type="button"
            classList={{ active: mode() === "balance" }}
            onClick={() => setMode("balance")}
          >
            Cash & Dette
          </button>
        </div>
      </div>

      <Show
        when={hasData()}
        fallback={<p class="empty-note">Données insuffisantes pour tracer l’évolution.</p>}
      >
        <div class="chart-surface">
          <svg
            viewBox={`0 0 ${W} ${H}`}
            class="chart-svg"
            role="img"
            aria-label={chartTitle()}
          >
            <defs>
              <linearGradient id="vantiqAreaFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#1b4332" stop-opacity="0.11" />
                <stop offset="100%" stop-color="#1b4332" stop-opacity="0.0" />
              </linearGradient>
            </defs>
            <For each={yTicks()}>
              {(tick) => (
                <g>
                  <line
                    x1={PAD_L}
                    x2={W - PAD_R}
                    y1={yForValue(tick)}
                    y2={yForValue(tick)}
                    class="chart-grid"
                  />
                  <text
                    x={PAD_L - 10}
                    y={yForValue(tick) + 4}
                    text-anchor="end"
                    class="chart-axis-label"
                  >
                    {formatAxisTick(tick, unit())}
                  </text>
                </g>
              )}
            </For>

            <Show when={bounds().min < 0 && bounds().max > 0}>
              <line
                x1={PAD_L}
                x2={W - PAD_R}
                y1={yForValue(0)}
                y2={yForValue(0)}
                class="chart-zero"
              />
            </Show>

            <For each={years()}>
              {(year, idx) => (
                <text
                  x={xForIndex(idx())}
                  y={H - 10}
                  text-anchor="middle"
                  class="chart-axis-label"
                >
                  {year}
                </text>
              )}
            </For>

            <For each={seriesData()}>
              {(series, sIdx) => {
                const pathD = () => {
                  let d = "";
                  series.points.forEach((pt, idx) => {
                    if (pt.value === null) return;
                    const cmd = d === "" ? "M" : "L";
                    d += `${cmd}${xForIndex(idx).toFixed(1)},${yForValue(pt.value).toFixed(1)} `;
                  });
                  return d.trim();
                };
                const areaD = () => {
                  if (sIdx() !== 0) return "";
                  const valid = series.points
                    .map((pt, idx) => ({ idx, value: pt.value }))
                    .filter((p): p is { idx: number; value: number } => p.value !== null);
                  if (valid.length < 2) return "";
                  const baseline = yForValue(Math.max(bounds().min, Math.min(0, bounds().max)));
                  const line = valid
                    .map((p, i) => `${i === 0 ? "M" : "L"}${xForIndex(p.idx).toFixed(1)},${yForValue(p.value).toFixed(1)}`)
                    .join(" ");
                  const lastX = xForIndex(valid[valid.length - 1].idx).toFixed(1);
                  const firstX = xForIndex(valid[0].idx).toFixed(1);
                  return `${line} L${lastX},${baseline.toFixed(1)} L${firstX},${baseline.toFixed(1)} Z`;
                };
                return (
                  <g>
                    <Show when={areaD()}>
                      <path d={areaD()} fill="url(#vantiqAreaFill)" />
                    </Show>
                    <Show when={pathD()}>
                      <path
                        d={pathD()}
                        fill="none"
                        stroke={series.color}
                        stroke-width="2.25"
                        stroke-linecap="round"
                        stroke-linejoin="round"
                        stroke-dasharray={series.dashed ? "5 4" : undefined}
                      />
                    </Show>
                    <For each={series.points}>
                      {(pt, idx) => (
                        <Show when={pt.value !== null}>
                          <g>
                            <circle
                              cx={xForIndex(idx())}
                              cy={yForValue(pt.value!)}
                              r="3.8"
                              fill="#ffffff"
                              stroke={series.color}
                              stroke-width="2"
                            >
                              <title>
                                {`${series.label} (${pt.year}) : ${formatMetricValue(String(pt.value), unit())}`}
                              </title>
                            </circle>
                            <text
                              x={xForIndex(idx())}
                              y={yForValue(pt.value!) + (sIdx() === 0 ? -9 : 15)}
                              text-anchor="middle"
                              class="chart-point-label"
                              fill={series.color}
                            >
                              {formatPointLabel(pt.value!, unit())}
                            </text>
                          </g>
                        </Show>
                      )}
                    </For>
                  </g>
                );
              }}
            </For>
          </svg>

          <div class="chart-legend">
            <For each={seriesData()}>
              {(series) => (
                <span class="chart-legend-item">
                  <i
                    class="legend-line"
                    classList={{ dashed: Boolean(series.dashed) }}
                    style={{ "border-color": series.color }}
                  />
                  {series.label}
                </span>
              )}
            </For>
          </div>
        </div>
      </Show>
    </section>
  );
}

function formatAxisTick(value: number, unit: string): string {
  if (unit === "%") {
    return `${value.toLocaleString("fr-FR", {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    })} %`;
  }
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) {
    return `${(value / 1_000_000_000).toLocaleString("fr-FR", {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    })} Md`;
  }
  if (abs >= 1_000_000) {
    return `${(value / 1_000_000).toLocaleString("fr-FR", {
      maximumFractionDigits: 0,
    })} M`;
  }
  return value.toLocaleString("fr-FR", { maximumFractionDigits: 0 });
}

function formatPointLabel(value: number, unit: string): string {
  if (unit === "%") {
    return `${value.toLocaleString("fr-FR", {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    })} %`;
  }
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) {
    return `${(value / 1_000_000_000).toLocaleString("fr-FR", {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    })} Md`;
  }
  return `${(value / 1_000_000).toLocaleString("fr-FR", {
    maximumFractionDigits: 0,
  })} M`;
}
