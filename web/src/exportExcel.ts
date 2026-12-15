import type { Metric } from "./api";
import { categoryLabel, formatMetricValue, qualityLabel } from "./format";

export function buildMetricsExcelCsv(
  companyName: string,
  allMetrics: Metric[],
  fiscalYears: number[],
): string {
  const years = [...fiscalYears].sort((a, b) => a - b);
  const byCode = new Map<
    string,
    { label: string; category: string; unit: string; byYear: Map<number, Metric> }
  >();

  for (const m of allMetrics) {
    let row = byCode.get(m.metric_code);
    if (!row) {
      row = {
        label: m.label,
        category: categoryLabel(m.category),
        unit: m.unit,
        byYear: new Map(),
      };
      byCode.set(m.metric_code, row);
    }
    row.byYear.set(m.fiscal_year, m);
  }

  const escape = (val: string) => `"${val.replaceAll('"', '""')}"`;
  const header = [
    "Société",
    "Catégorie",
    "Indicateur",
    "Unité",
    ...years.map((y) => `Exercice ${y}`),
    "Fiabilité",
  ];

  const lines: string[] = [header.map(escape).join(";")];
  const latestYear = years[years.length - 1];

  for (const row of byCode.values()) {
    const hasCalculated = [...row.byYear.values()].some(
      (v) => v.quality_status === "reliable" || v.quality_status === "conditional",
    );
    if (!hasCalculated) continue;

    const latest = row.byYear.get(latestYear);
    const cols = [
      companyName,
      row.category,
      row.label,
      row.unit,
      ...years.map((y) => {
        const cell = row.byYear.get(y);
        return cell ? formatMetricValue(cell.value, cell.unit) : "—";
      }),
      latest ? qualityLabel(latest.quality_status) : "—",
    ];
    lines.push(cols.map(escape).join(";"));
  }

  return "\uFEFF" + lines.join("\r\n");
}

export function downloadMetricsExcelCsv(
  companyName: string,
  entityId: string,
  allMetrics: Metric[],
  fiscalYears: number[],
): void {
  const csv = buildMetricsExcelCsv(companyName, allMetrics, fiscalYears);
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `vantiq-etats-ratios-${entityId.toLowerCase()}.csv`;
  anchor.click();
  URL.revokeObjectURL(url);
}
