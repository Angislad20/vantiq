const apiBase =
  (globalThis as { __VANTIQ_API_BASE__?: string }).__VANTIQ_API_BASE__ ?? "";

export const apiDocsUrl = `${apiBase || "http://127.0.0.1:8000"}/docs`;

export interface Health {
  status: "ready" | "not_ready";
  service: string;
  generation_provider: string | null;
  generation_model?: string | null;
  supported_providers?: string[];
}

export interface Company {
  entity_id: string;
  name: string;
  fiscal_years: number[];
}

export interface Metric {
  entity_id: string;
  fiscal_year: number;
  category: string;
  metric_code: string;
  label: string;
  value: string;
  unit: string;
  formula: string;
  quality_status: string;
  quality_notes: string;
  source_observation_ids: string[];
  source_documents: string[];
}

export interface QualitySummary {
  reliable: number;
  conditional: number;
  unavailable: number;
  excluded: number;
  total: number;
}

export interface DueDiligenceFinding {
  finding_type: string;
  fiscal_years: number[];
  metric_codes: string[];
  observation_ids: string[];
  title: string;
  explanation: string;
}

export interface DueDiligenceReport {
  entity_id: string;
  entity_name: string;
  fiscal_years: number[];
  investment_readiness_status:
    | "investigation_required"
    | "conditional_review"
    | "standard_review"
    | string;
  readiness_summary: string;
  quality_summary: QualitySummary;
  improvements: DueDiligenceFinding[];
  deteriorations: DueDiligenceFinding[];
  trend_breaks: DueDiligenceFinding[];
  accounting_cash_divergences: DueDiligenceFinding[];
  unusual_movements: DueDiligenceFinding[];
  further_investigations: DueDiligenceFinding[];
}

export interface Citation {
  citation_id: string;
  marker: string;
  evidence_id: string;
  evidence_kind: string;
  document_name: string;
  document_id: string;
  page_number: number | null;
  fiscal_year: number | null;
  section: string;
  language: string;
  extraction_method: string;
  display_text: string;
  limited_metadata: boolean;
}

export interface Evidence {
  citation_id: string;
  excerpt: string;
  epistemic_status: string;
  verification_status: string;
  reliability_level: string;
}

export interface Answer {
  request_id: string;
  original_question: string;
  question_language: string;
  response_language: string;
  status: "rendered" | "abstained" | "blocked";
  answerability_status: string;
  answer: string;
  validation_status: string;
  semantic_review_required: boolean;
  citations: Citation[];
  evidence: Evidence[];
  warnings: string[];
  error_codes: string[];
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiBase}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new Error("API inaccessible. Vérifiez que VANTIQ est démarré.");
  }

  if (!response.ok) {
    if (response.status === 503) {
      throw new Error(
        "Le service local n’est pas prêt. Vérifiez le corpus et la configuration du provider.",
      );
    }
    throw new Error(`La requête a échoué (HTTP ${response.status}).`);
  }
  return (await response.json()) as T;
}

export const api = {
  health: () => request<Health>("/api/v1/health"),
  companies: () => request<Company[]>("/api/v1/companies"),
  metrics: (entityId: string, fiscalYear: number) =>
    request<Metric[]>(
      `/api/v1/companies/${encodeURIComponent(entityId)}/metrics?fiscal_year=${fiscalYear}`,
    ),
  allMetrics: (entityId: string) =>
    request<Metric[]>(
      `/api/v1/companies/${encodeURIComponent(entityId)}/metrics?all_years=true`,
    ),
  dueDiligence: (entityId: string) =>
    request<DueDiligenceReport>(
      `/api/v1/companies/${encodeURIComponent(entityId)}/due-diligence`,
    ),
  ask: (question: string, responseLanguage?: "fr" | "en") =>
    request<Answer>("/api/v1/questions", {
      method: "POST",
      body: JSON.stringify(
        responseLanguage
          ? { question, response_language: responseLanguage }
          : { question },
      ),
    }),
};
