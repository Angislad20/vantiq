import {
  cleanBusinessText,
  formatDelta,
  formatInlineAmounts,
  formatMetricValue,
  groupMetricsByCategory,
  humanizeDocumentName,
  humanizeFormula,
  providerLabel,
  qualityLabel,
  qualityTone,
  readinessMeta,
  validationLabel,
} from "./format";
import type { Metric } from "./api";

describe("format helpers", () => {
  test("formats XOF values in French billions, millions and units without inventing zero", () => {
    expect(formatMetricValue("", "XOF")).toBe("—");
    expect(formatMetricValue("43454156000", "XOF")).toContain("Md XOF");
    expect(formatMetricValue("473316000", "XOF")).toContain("M XOF");
    expect(formatMetricValue("2000", "XOF")).toContain("XOF");
  });

  test("formats French deltas with commas and units", () => {
    const pts = formatDelta("1.54", "8.20", "%");
    expect(pts.sign).toBe("neg");
    expect(pts.text).toContain("pts");
    expect(pts.text).toContain(",");

    const xof = formatDelta("5000000000", "3000000000", "XOF");
    expect(xof.sign).toBe("pos");
    expect(xof.text).toContain("Md");
  });

  test("removes technical labels, snake_case formulas and raw status codes", () => {
    expect(qualityLabel("reliable")).toBe("Fiable");
    expect(qualityLabel("conditional")).toBe("Sous réserve");
    expect(qualityTone("conditional")).toBe("caution");
    expect(validationLabel("valid_with_warnings")).toBe("Contrôlé avec réserves");
    expect(providerLabel("deterministic")).toBe("Vérification sourcée");
    expect(providerLabel("deterministic")).not.toContain("gratuit");

    expect(humanizeFormula("(ebitda_ebe / revenue_statement) * 100")).toBe(
      "(EBE / Chiffre d’affaires) × 100",
    );
    expect(cleanBusinessText("Constat `OBS-0243` vérifié.")).toBe("Constat vérifié.");
    expect(
      cleanBusinessText(
        "Classés conditional (jamais reliable): syscohada_short_term_liquidity_proxy, net_cash, gross_debt_to_equity, net_financial_debt_change_xof (ISSUE-UNIT-APPROP-22-23).",
      ),
    ).toBe(
      "Classés sous réserve (jamais fiable): liquidité à court terme (SYSCOHADA), trésorerie nette, endettement financier brut sur capitaux propres, variation de la dette financière nette.",
    );
    expect(
      cleanBusinessText(
        "Les ratios standard current_ratio, quick_ratio, operating_working_capital_bfr et free_cash_flow_organic_capex restent unavailable.",
      ),
    ).toBe(
      "Les ratios standard ratio de liquidité générale, ratio de liquidité réduite, BFR d’exploitation et flux de trésorerie disponible après investissements restent indisponible.",
    );
    expect(formatInlineAmounts("Trésorerie de -10527542000 XOF")).toContain("Md XOF");
    expect(
      humanizeDocumentName(
        "data/raw/filtisac/20250523_-_etats_financiers_-_exercice_2024_-_filtisac_ci.pdf",
      ),
    ).toBe("États financiers — Exercice 2024");
  });

  test("maps readiness statuses and groups categories cleanly", () => {
    expect(readinessMeta("investigation_required").tone).toBe("danger");
    expect(readinessMeta("conditional_review").tone).toBe("caution");
    expect(readinessMeta("standard_review").tone).toBe("ok");

    const sample = (category: string, metric_code: string): Metric => ({
      entity_id: "FILTISAC_CI",
      fiscal_year: 2024,
      category,
      metric_code,
      label: metric_code,
      value: "10",
      unit: "%",
      formula: "x",
      quality_status: "reliable",
      quality_notes: "",
      source_observation_ids: ["OBS-1"],
      source_documents: ["doc.pdf"],
    });

    const groups = groupMetricsByCategory([
      sample("growth", "revenue_growth"),
      sample("profitability", "ebitda_margin"),
      sample("solvency", "gearing"),
    ]);
    expect(groups.map((g) => g.category)).toEqual([
      "profitability",
      "solvency",
      "growth",
    ]);
  });
});
