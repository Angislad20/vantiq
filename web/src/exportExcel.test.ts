import { buildMetricsExcelCsv } from "./exportExcel";
import type { Metric } from "./api";

test("exports Excel-compatible French CSV with UTF-8 BOM and semicolon separator", () => {
  const metrics: Metric[] = [
    {
      entity_id: "FILTISAC_CI",
      fiscal_year: 2023,
      category: "profitability",
      metric_code: "ebitda_margin",
      label: "Marge EBE",
      value: "8.20",
      unit: "%",
      formula: "(ebitda_ebe / revenue_statement) * 100",
      quality_status: "reliable",
      quality_notes: "",
      source_observation_ids: ["OBS-1"],
      source_documents: ["2023.pdf"],
    },
    {
      entity_id: "FILTISAC_CI",
      fiscal_year: 2024,
      category: "profitability",
      metric_code: "ebitda_margin",
      label: "Marge EBE",
      value: "1.54",
      unit: "%",
      formula: "(ebitda_ebe / revenue_statement) * 100",
      quality_status: "reliable",
      quality_notes: "",
      source_observation_ids: ["OBS-2"],
      source_documents: ["2024.pdf"],
    },
  ];

  const csv = buildMetricsExcelCsv("FILTISAC CI", metrics, [2023, 2024]);
  expect(csv.startsWith("\uFEFF")).toBe(true);
  expect(csv).toContain('"Société";"Catégorie";"Indicateur";"Unité";"Exercice 2023";"Exercice 2024";"Fiabilité"');
  expect(csv).toContain("Marge EBE");
  expect(csv).toContain("Fiable");
});
