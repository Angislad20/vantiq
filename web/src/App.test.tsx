import { fireEvent, render, screen, waitFor } from "@solidjs/testing-library";
import App from "./App";

const mockHealth = {
  status: "ready",
  service: "vantiq",
  generation_provider: "deterministic",
  generation_model: "vantiq-deterministic-synthesis-v1",
  supported_providers: ["fake", "deterministic", "ollama", "openai", "anthropic"],
};

const mockCompanies = [
  {
    entity_id: "FILTISAC_CI",
    name: "FILTISAC CI",
    fiscal_years: [2022, 2023, 2024],
  },
];

const mockMetrics2024 = [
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
    source_observation_ids: ["OBS-0243", "OBS-0225"],
    source_documents: ["2024.pdf"],
  },
  {
    entity_id: "FILTISAC_CI",
    fiscal_year: 2024,
    category: "profitability",
    metric_code: "net_margin",
    label: "Marge nette",
    value: "65.10",
    unit: "%",
    formula: "(net_income / revenue_statement) * 100",
    quality_status: "conditional",
    quality_notes: "Dominance HAO en FY2024.",
    source_observation_ids: ["OBS-0263", "OBS-0225"],
    source_documents: ["2024.pdf"],
  },
];

const mockDueDiligence = {
  entity_id: "FILTISAC_CI",
  entity_name: "FILTISAC CI",
  fiscal_years: [2022, 2023, 2024],
  investment_readiness_status: "investigation_required",
  readiness_summary:
    "Revue complémentaire requise avant décision d'investissement : 1 point(s) d'investigation.",
  quality_summary: {
    reliable: 30,
    conditional: 104,
    unavailable: 50,
    excluded: 8,
    total: 192,
  },
  improvements: [],
  deteriorations: [
    {
      finding_type: "deterioration",
      fiscal_years: [2023, 2024],
      metric_codes: ["ebitda_margin"],
      observation_ids: ["OBS-0243"],
      title: "Dégradation des marges opérationnelles en 2024",
      explanation: "La marge EBE recule fortement en 2024.",
    },
  ],
  trend_breaks: [],
  accounting_cash_divergences: [],
  unusual_movements: [],
  further_investigations: [
    {
      finding_type: "further_investigation",
      fiscal_years: [2024],
      metric_codes: ["net_margin"],
      observation_ids: ["OBS-0263"],
      title: "Résultat HAO dominant en 2024",
      explanation: "Le résultat HAO dépasse le résultat d'exploitation.",
    },
  ],
};

const mockAnswer = {
  request_id: "REQ-42",
  original_question: "Quel était le chiffre d'affaires en 2024 ?",
  question_language: "fr",
  response_language: "fr",
  status: "rendered",
  answerability_status: "fully_answerable",
  answer: "Les états financiers publiés en 2024 indiquent 30 694 517 kFCFA. [1]",
  validation_status: "valid",
  semantic_review_required: false,
  citations: [
    {
      citation_id: "CIT-1",
      marker: "[1]",
      evidence_id: "OBS-0225",
      evidence_kind: "published_fact",
      document_name: "etats_financiers_2024.pdf",
      document_id: "DOC-2024",
      page_number: 1,
      fiscal_year: 2024,
      section: "Compte de résultat",
      language: "fr",
      extraction_method: "native_text",
      display_text: "etats_financiers_2024.pdf, 2024, p. 1",
      limited_metadata: false,
    },
  ],
  evidence: [
    {
      citation_id: "CIT-1",
      excerpt: "Chiffre d'affaires 2024 : 30 694 517 kFCFA",
      epistemic_status: "confirmed",
      verification_status: "verified",
      reliability_level: "high",
    },
  ],
  warnings: [],
  error_codes: [],
};

function setupFetchMock() {
  globalThis.fetch = jest.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    const okJson = (payload: unknown) =>
      ({
        ok: true,
        status: 200,
        json: async () => payload,
      }) as Response;

    if (url.endsWith("/api/v1/health")) return okJson(mockHealth);
    if (url.endsWith("/api/v1/companies")) return okJson(mockCompanies);
    if (url.includes("/due-diligence")) return okJson(mockDueDiligence);
    if (url.includes("/metrics")) return okJson(mockMetrics2024);
    if (url.endsWith("/api/v1/questions")) return okJson(mockAnswer);
    return { ok: false, status: 404, json: async () => ({}) } as Response;
  });
}

describe("VANTIQ Analyst Workbench App", () => {
  beforeEach(() => {
    setupFetchMock();
  });

  afterEach(() => {
    jest.resetAllMocks();
  });

  test("renders executive due diligence synthesis and investigation alerts", async () => {
    render(() => <App />);

    await waitFor(() => {
      expect(screen.getByText("Investigation requise avant décision")).toBeInTheDocument();
    });
    expect(screen.getByText("Résultat HAO dominant en 2024")).toBeInTheDocument();
    expect(screen.getByText("Dégradation des marges opérationnelles en 2024")).toBeInTheDocument();
    expect(screen.getByText("Synthèse déterministe · gratuit")).toBeInTheDocument();
  });

  test("navigates to metrics comparison table and filters by quality", async () => {
    render(() => <App />);

    await waitFor(() => {
      expect(screen.getByText("Investigation requise avant décision")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Indicateurs & comparatif/i }));

    await waitFor(() => {
      expect(screen.getByText("Marge EBE")).toBeInTheDocument();
      expect(screen.getByText("Marge nette")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("Filtrer par statut de qualité"), {
      target: { value: "reliable" },
    });

    expect(screen.getByText("Marge EBE")).toBeInTheDocument();
    expect(screen.queryByText("Marge nette")).not.toBeInTheDocument();
  });

  test("submits a grounded financial question and displays answer with citations", async () => {
    render(() => <App />);

    await waitFor(() => {
      expect(screen.getByText("Investigation requise avant décision")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Assistant Q&A sourcé/i }));

    const textarea = screen.getByLabelText("Question financière");
    fireEvent.input(textarea, {
      target: { value: "Quel était le chiffre d'affaires en 2024 ?" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Analyser/i }));

    await waitFor(() => {
      expect(
        screen.getByText(
          /Les états financiers publiés en 2024 indiquent 30 694 517 kFCFA/i,
        ),
      ).toBeInTheDocument();
    });
    expect(
      screen.getByText(/Chiffre d'affaires 2024 : 30 694 517 kFCFA/i),
    ).toBeInTheDocument();
    expect(screen.getByText("etats_financiers_2024.pdf, 2024, p. 1")).toBeInTheDocument();
  });
});
