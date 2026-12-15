import {
  formatMetricValue,
  groupMetricsByCategory,
  providerLabel,
  qualityLabel,
  qualityTone,
  readinessMeta,
} from "./format";
import type { Metric } from "./api";

describe("format helpers", () => {
  test("formats XOF values in billions, millions and units without inventing zero", () => {
    expect(formatMetricValue("", "XOF")).toBe("—");
    expect(formatMetricValue("43454156000", "XOF")).toContain("Md XOF");
    expect(formatMetricValue("473316000", "XOF")).toContain("M XOF");
    expect(formatMetricValue("2000", "XOF")).toContain("XOF");
  });

  test("formats percentages and ratios cleanly", () => {
    expect(formatMetricValue("12.345", "%")).toContain("%");
    expect(formatMetricValue("1.456", "ratio")).toContain("x");
  });

  test("maps quality statuses and investment readiness labels", () => {
    expect(qualityLabel("reliable")).toBe("Fiable");
    expect(qualityLabel("conditional")).toBe("Conditionnel");
    expect(qualityTone("reliable")).toBe("ok");
    expect(qualityTone("conditional")).toBe("caution");
    expect(qualityTone("unavailable")).toBe("muted");

    expect(readinessMeta("investigation_required").tone).toBe("danger");
    expect(readinessMeta("conditional_review").tone).toBe("caution");
    expect(readinessMeta("standard_review").tone).toBe("ok");
  });

  test("formats all supported LLM provider labels", () => {
    expect(providerLabel("deterministic")).toContain("déterministe");
    expect(providerLabel("ollama")).toContain("Ollama");
    expect(providerLabel("openai")).toContain("OpenAI");
    expect(providerLabel("anthropic")).toContain("Anthropic");
    expect(providerLabel("fake")).toContain("Fake");
  });

  test("groups metrics in deterministic due diligence category order", () => {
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
