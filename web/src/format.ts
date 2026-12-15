import type { Metric } from "./api";

export const CATEGORY_LABELS: Record<string, string> = {
  profitability: "Rentabilité et distributions",
  cash_flow: "Flux de trésorerie",
  solvency: "Solvabilité et endettement",
  liquidity: "Liquidité et besoin en fonds de roulement",
  growth: "Croissance et variations annuelles",
};

export const CATEGORY_ORDER = [
  "profitability",
  "cash_flow",
  "solvency",
  "liquidity",
  "growth",
];

const FORMULA_TERM_MAP: Array<[RegExp, string]> = [
  [/\bnet_income_income_statement\b/g, "Résultat net"],
  [/\bnet_income_balance\b/g, "Résultat net (bilan)"],
  [/\bordinary_activities_result\b/g, "Résultat des activités ordinaires"],
  [/\boperating_income\b/g, "Résultat d’exploitation"],
  [/\bebitda_ebe\b/g, "EBE"],
  [/\brevenue_statement\b/g, "Chiffre d’affaires"],
  [/\boperating_cash_flow\b/g, "Flux de trésorerie d’exploitation"],
  [/\binvesting_cash_flow\b/g, "Flux d’investissement"],
  [/\bfinancing_cash_flow\b/g, "Flux de financement"],
  [/\btotal_assets\b/g, "Total actif"],
  [/\btotal_liabilities_and_equity\b/g, "Total passif"],
  [/\bshare_capital\b/g, "Capital social"],
  [/\bpremiums_and_reserves\b/g, "Primes et réserves"],
  [/\bfinancial_debt\b/g, "Dettes financières"],
  [/\bshort_term_financial_debt\b/g, "Dettes financières < 12 mois"],
  [/\bcash_assets\b/g, "Trésorerie actif"],
  [/\bcash_liabilities\b/g, "Trésorerie passif"],
  [/\binventory\b/g, "Stocks"],
  [/\breceivables_and_similar\b/g, "Créances et emplois assimilés"],
  [/\boperating_liabilities\b/g, "Passif circulant"],
  [/\btrade_receivables\b/g, "Créances clients"],
  [/\btrade_payables\b/g, "Dettes fournisseurs"],
  [/\bdividend_proposed\b/g, "Dividendes proposés"],
  [/\bpremium_distribution\b/g, "Distribution de prime d’émission"],
  [/\btotal_distribution\b/g, "Distribution totale proposée"],
  [/\bappropriation_net_income\b/g, "Résultat net à affecter"],
  [/\bshare_premium_distribution\.equity_total\b/g, "Capitaux propres après distribution"],
  [/\babs\(/g, "|"],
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

export function formatDelta(
  currentValue: string,
  previousValue: string,
  unit: string,
): { text: string; sign: "pos" | "neg" | "flat" } {
  const curr = Number(currentValue);
  const prev = Number(previousValue);
  if (
    !currentValue.trim() ||
    !previousValue.trim() ||
    !Number.isFinite(curr) ||
    !Number.isFinite(prev)
  ) {
    return { text: "—", sign: "flat" };
  }
  const diff = curr - prev;
  if (Math.abs(diff) < 1e-9) return { text: "0,0", sign: "flat" };
  const sign = diff > 0 ? "pos" : "neg";
  const prefix = diff > 0 ? "+" : "";

  if (unit === "%") {
    const formatted = diff.toLocaleString("fr-FR", {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    });
    return { text: `${prefix}${formatted} pts`, sign };
  }

  if (unit === "ratio") {
    const formatted = diff.toLocaleString("fr-FR", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
    return { text: `${prefix}${formatted}x`, sign };
  }

  if (unit === "XOF") {
    const abs = Math.abs(diff);
    if (abs >= 1_000_000_000) {
      const formatted = (diff / 1_000_000_000).toLocaleString("fr-FR", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });
      return { text: `${prefix}${formatted} Md`, sign };
    }
    if (abs >= 1_000_000) {
      const formatted = (diff / 1_000_000).toLocaleString("fr-FR", {
        minimumFractionDigits: 1,
        maximumFractionDigits: 1,
      });
      return { text: `${prefix}${formatted} M`, sign };
    }
    return {
      text: `${prefix}${diff.toLocaleString("fr-FR", { maximumFractionDigits: 0 })}`,
      sign,
    };
  }

  return {
    text: `${prefix}${diff.toLocaleString("fr-FR", { maximumFractionDigits: 2 })}`,
    sign,
  };
}

export function humanizeFormula(rawFormula: string): string {
  if (!rawFormula.trim()) return "Valeur directement publiée aux états financiers";
  let text = rawFormula.trim();
  for (const [pattern, replacement] of FORMULA_TERM_MAP) {
    text = text.replace(pattern, replacement);
  }
  return text.replaceAll("*", "×").replaceAll("_", " ");
}

const TECHNICAL_TEXT_MAP: Array<[RegExp, string]> = [
  // Strip internal table/module prefixes and internal issue/check/phase codes
  [/\b(?:income_statement|balance_sheet|cash_flow|earnings_appropriation|distribution_summary|share_premium_distribution)\./g, ""],
  [/\(\s*ISSUE-[A-Z0-9-]+\s*\)/g, ""],
  [/\bISSUE-[A-Z0-9-]+\b/g, ""],
  [/\[[A-Z]{2,4}-[A-Z0-9-]+\]/g, ""],
  [/\b(?:BS|IS|CF)-[A-Z0-9-]+\b/g, ""],
  [/\bPhase\s+\d+(?:\.\d+)*\b/gi, ""],

  // Complete metric & accounting field snake_case -> French banking vocabulary (longest first)
  [/\bsyscohada_short_term_liquidity_proxy\b/g, "liquidité à court terme (SYSCOHADA)"],
  [/\bsyscohada_quick_liquidity_proxy\b/g, "liquidité réduite (SYSCOHADA)"],
  [/\bfree_cash_flow_organic_capex\b/g, "flux de trésorerie disponible après investissements"],
  [/\boperating_working_capital_bfr\b/g, "BFR d’exploitation"],
  [/\bnet_financial_debt_change_xof\b/g, "variation de la dette financière nette"],
  [/\boperating_income_change_xof\b/g, "variation du résultat d’exploitation"],
  [/\bnet_income_change_xof\b/g, "variation du résultat net"],
  [/\brevenue_change_xof\b/g, "variation du chiffre d’affaires"],
  [/\bcash_flow_before_financing\b/g, "flux de trésorerie avant financement"],
  [/\bgross_debt_to_equity\b/g, "endettement financier brut sur capitaux propres"],
  [/\bshort_term_financial_debt\b/g, "dettes financières à moins d’un an"],
  [/\bnet_income_income_statement\b/g, "résultat net"],
  [/\bordinary_activities_result\b/g, "résultat des activités ordinaires"],
  [/\btotal_liabilities_and_equity\b/g, "total passif"],
  [/\bappropriation_net_income\b/g, "résultat net à affecter"],
  [/\bebitda_cash_conversion\b/g, "conversion de l’EBE en trésorerie"],
  [/\bfinancial_debt_growth\b/g, "évolution de la dette financière"],
  [/\breceivables_and_similar\b/g, "créances et emplois assimilés"],
  [/\boperating_liabilities\b/g, "passif circulant"],
  [/\bcapital_expenditures\b/g, "investissements (Capex)"],
  [/\bpremiums_and_reserves\b/g, "primes et réserves"],
  [/\bpremium_distribution\b/g, "distribution de prime d’émission"],
  [/\boperating_cash_flow\b/g, "flux de trésorerie d’exploitation"],
  [/\binvesting_cash_flow\b/g, "flux d’investissement"],
  [/\bfinancing_cash_flow\b/g, "flux de financement"],
  [/\bnet_financial_debt\b/g, "dette financière nette"],
  [/\bnet_income_balance\b/g, "résultat net au bilan"],
  [/\btotal_distribution\b/g, "distribution totale proposée"],
  [/\bdividend_proposed\b/g, "dividendes proposés"],
  [/\brevenue_statement\b/g, "chiffre d’affaires"],
  [/\boperating_income\b/g, "résultat d’exploitation"],
  [/\boperating_margin\b/g, "marge opérationnelle"],
  [/\btrade_receivables\b/g, "créances clients"],
  [/\bcash_liabilities\b/g, "trésorerie passif"],
  [/\bfinancial_debt\b/g, "dettes financières"],
  [/\bnew_borrowings\b/g, "nouveaux emprunts"],
  [/\boperating_roa\b/g, "rentabilité opérationnelle des actifs"],
  [/\btrade_payables\b/g, "dettes fournisseurs"],
  [/\bcurrent_ratio\b/g, "ratio de liquidité générale"],
  [/\bebitda_margin\b/g, "marge d’EBE"],
  [/\bordinary_roa\b/g, "rentabilité des activités ordinaires"],
  [/\bshare_capital\b/g, "capital social"],
  [/\btotal_assets\b/g, "total actif"],
  [/\bequity_total\b/g, "capitaux propres"],
  [/\bcash_assets\b/g, "trésorerie actif"],
  [/\bquick_ratio\b/g, "ratio de liquidité réduite"],
  [/\bneeds_review\b/g, "à vérifier"],
  [/\bebitda_ebe\b/g, "EBE"],
  [/\bhao_result\b/g, "résultat hors activités ordinaires (HAO)"],
  [/\bnet_margin\b/g, "marge nette"],
  [/\bamount_xof\b/g, "montant en XOF"],
  [/\binventory\b/g, "stocks"],
  [/\bnet_cash\b/g, "trésorerie nette"],

  // Raw English status words inside French prose
  [/\bconditional\b/g, "sous réserve"],
  [/\breliable\b/g, "fiable"],
  [/\bunavailable\b/g, "indisponible"],
  [/\bexcluded\b/g, "exclu"],
  [/\bFY(20\d{2})\b/g, "$1"],
];

export function cleanBusinessText(raw: string): string {
  let text = raw.replaceAll("`", "");
  text = text.replace(/\bOBS-\d+\b/g, "");
  for (const [pattern, replacement] of TECHNICAL_TEXT_MAP) {
    text = text.replace(pattern, replacement);
  }
  // Remove redundant parenthetical duplicates like "dettes financières (dettes financières)"
  text = text.replace(/([\p{L}’' -]{4,})\s*\(\s*\1\s*\)/giu, "$1");
  text = text.replace(/\(\s*,\s*/g, "(").replace(/\(\s*\)/g, "");
  text = text.replace(/\s{2,}/g, " ");
  text = text.replace(/\s+([,.;:])/g, "$1");
  return text.trim();
}

export function formatInlineAmounts(raw: string): string {
  return raw.replace(/(-?\d{6,})(?:\s*)(XOF)\b/g, (_match, numStr: string) =>
    formatMetricValue(numStr, "XOF"),
  );
}

export function humanizeDocumentName(path: string): string {
  const base = path.split("/").pop() ?? path;
  if (/financial_validation_checks/i.test(base)) {
    return "Contrôle de cohérence comptable";
  }
  if (/extraction_anomalies/i.test(base)) {
    return "Registre des anomalies comptables";
  }
  if (/financial_metrics/i.test(base)) {
    return "Tableau des indicateurs financiers";
  }
  const yearMatch = base.match(/exercice[_-]?(\d{4})/i) ?? base.match(/(20\d{2})/);
  if (/etats[_-]?financiers/i.test(base) && yearMatch) {
    return `États financiers — Exercice ${yearMatch[1]}`;
  }
  return base
    .replace(/\.(pdf|csv|md|jsonl)$/i, "")
    .replaceAll("_", " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function sanitizeEvidenceExcerpt(raw: string): string {
  let text = raw.trim();
  if (!text) return "";

  if (text.includes("[source number withheld") || /lhs:|rhs:|phase2_validation_check/i.test(text)) {
    const reserveMatch = text.match(/réserves?\s*:\s*(.+)$/i);
    if (reserveMatch && reserveMatch[1].trim()) {
      text = reserveMatch[1].trim();
    } else {
      const parts = text.split("|").map((p) => p.trim()).filter(Boolean);
      const cleanPart = parts.find(
        (p) => !p.includes("[source number withheld") && !/lhs:|rhs:/i.test(p),
      );
      text = cleanPart ?? "Contrôle de cohérence comptable sous réserve (voir détail d’audit).";
    }
  }

  text = text.replace(/;\s*unité source\s*:[^;]+/gi, "");
  text = text.replace(/\[source number withheld[^\]]*\]/gi, "");
  return formatInlineAmounts(cleanBusinessText(text));
}

export function qualityLabel(status: string): string {
  const map: Record<string, string> = {
    reliable: "Fiable",
    confirmed: "Confirmé",
    verified: "Vérifié",
    valid: "Validé",
    conditional: "Sous réserve",
    warning: "À surveiller",
    review: "À revoir",
    excluded: "Exclu",
    unavailable: "Indisponible",
  };
  return map[status.toLowerCase()] ?? "À vérifier";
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
  if (!provider) return "Synchronisation";
  if (provider === "deterministic") return "Vérification sourcée";
  if (provider === "fake") return "Mode validation";
  if (provider === "openai") return "Synthèse OpenAI";
  if (provider === "anthropic") return "Synthèse Anthropic";
  return "Vérification sourcée";
}

export function validationLabel(status: string): string {
  const map: Record<string, string> = {
    valid: "Contrôlé",
    valid_with_warnings: "Contrôlé avec réserves",
    blocked: "Non validé",
    invalid: "Non validé",
    not_applicable: "Abstention",
    not_run: "Non exécuté",
  };
  return map[status.toLowerCase()] ?? "Contrôlé";
}

export function evidenceKindLabel(kind: string): string {
  const map: Record<string, string> = {
    published_fact: "Donnée publiée",
    calculated_metric: "Indicateur calculé",
    analytical_finding: "Constat d’audit",
    missing_information: "Information manquante",
    contradiction: "Écart relevé",
  };
  return map[kind.toLowerCase()] ?? "Source documentaire";
}

export function epistemicLabel(status: string | undefined): string {
  if (!status) return "Non précisé";
  const map: Record<string, string> = {
    confirmed: "Confirmé",
    conditional: "Sous réserve",
    unconfirmed: "Non confirmé",
    contradictory: "Divergent",
    absent: "Absent du dossier",
  };
  return map[status.toLowerCase()] ?? "À vérifier";
}

export function verificationLabel(status: string | undefined): string {
  if (!status) return "Vérification standard";
  const map: Record<string, string> = {
    verified: "Vérifié",
    partially_verified: "Partiellement vérifié",
    unverified: "À vérifier",
    needs_human_review: "Revue analyste requise",
  };
  return map[status.toLowerCase()] ?? "Vérifié";
}

export function extractionLabel(method: string | undefined): string {
  if (!method) return "";
  const map: Record<string, string> = {
    native_text: "Texte natif",
    text_layer: "Texte natif",
    pymupdf: "Texte natif",
    ocr: "Lecture OCR",
    tesseract_ocr: "Lecture OCR",
  };
  return map[method.toLowerCase()] ?? "";
}

export function categoryLabel(category: string): string {
  return CATEGORY_LABELS[category] ?? "Autres indicateurs";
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
