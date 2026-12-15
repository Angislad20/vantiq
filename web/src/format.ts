import type { Metric } from "./api";

export const CATEGORY_LABELS: Record<string, string> = {
  profitability: "Rentabilité & distributions",
  liquidity: "Liquidité & BFR",
  solvency: "Solvabilité & endettement",
  cash_flow: "Flux de trésorerie",
  growth: "Croissance & variations",
};

export const CATEGORY_ORDER = [
  "profitability",
  "cash_flow",
  "solvency",
  "liquidity",
  "growth",
];

export const HEADLINE_METRIC_CODES = [
  "ebitda_margin",
  "operating_margin",
  "net_margin",
  "operating_roa",
  "roe",
  "net_cash",
  "net_financial_debt",
  "gearing",
  "operating_cash_flow",
  "revenue_growth",
];

export function formatMetricValue(value: string, unit: string): string {
  const trimmed = value.trim();
  if (!trimmed) return "—";
  const numeric = Number(trimmed);
  if (!Number.isFinite(numeric)) return trimmed;

  if (unit === "XOF") {
    const abs = Math.abs(numeric);
    if (abs >= 1_000_000_000) {
      const bn = (numeric / 1_000_000_000).toLocaleString("fr-FR", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });
      return `${bn} Md XOF`;
    }
    if (abs >= 1_000_000) {
      const mn = (numeric / 1_000_000).toLocaleString("fr-FR", {
        minimumFractionDigits: 1,
        maximumFractionDigits: 1,
      });
      return `${mn} M XOF`;
    }
    return `${numeric.toLocaleString("fr-FR", { maximumFractionDigits: 0 })} XOF`;
  }

  if (unit === "%") {
    return `${numeric.toLocaleString("fr-FR", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })} %`;
  }

  if (unit === "ratio") {
    return `${numeric.toLocaleString("fr-FR", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })}x`;
  }

  return `${numeric.toLocaleString("fr-FR", { maximumFractionDigits: 2 })} ${unit}`.trim();
}

export function qualityLabel(status: string): string {
  const map: Record<string, string> = {
    reliable: "Fiable",
    confirmed: "Confirmé",
    verified: "Vérifié",
    valid: "Validé",
    conditional: "Conditionnel",
    warning: "À surveiller",
    review: "À revoir",
    excluded: "Exclu",
    unavailable: "Indisponible",
  };
  return map[status.toLowerCase()] ?? status.replaceAll("_", " ");
}

export function qualityTone(status: string): "ok" | "caution" | "muted" {
  if (/warning|review|candidate|conditional/i.test(status)) return "caution";
  if (/excluded|unavailable/i.test(status)) return "muted";
  return "ok";
}

export function readinessMeta(status: string): {
  label: string;
  tone: "danger" | "caution" | "ok";
} {
  if (status === "investigation_required") {
    return { label: "Investigation requise avant décision", tone: "danger" };
  }
  if (status === "conditional_review") {
    return { label: "Revue sous réserves", tone: "caution" };
  }
  return { label: "Revue standard", tone: "ok" };
}

export function providerLabel(provider: string | null | undefined): string {
  if (!provider) return "Connexion…";
  if (provider === "deterministic") return "Synthèse déterministe · gratuit";
  if (provider === "fake") return "Mode test (Fake)";
  if (provider === "ollama") return "Ollama · local";
  if (provider === "openai") return "OpenAI · API";
  if (provider === "anthropic") return "Anthropic · API";
  return provider;
}

export function categoryLabel(category: string): string {
  return CATEGORY_LABELS[category] ?? (category || "Autres indicateurs");
}

export function groupMetricsByCategory(metrics: Metric[]): Array<{
  category: string;
  label: string;
  items: Metric[];
}> {
  const buckets = new Map<string, Metric[]>();
  for (const metric of metrics) {
    const key = metric.category || "other";
    const list = buckets.get(key) ?? [];
    list.push(metric);
    buckets.set(key, list);
  }
  const orderedKeys = [
    ...CATEGORY_ORDER.filter((k) => buckets.has(k)),
    ...[...buckets.keys()].filter((k) => !CATEGORY_ORDER.includes(k)).sort(),
  ];
  return orderedKeys.map((category) => ({
    category,
    label: categoryLabel(category),
    items: buckets.get(category) ?? [],
  }));
}
