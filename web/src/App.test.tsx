import { fireEvent, render, screen, waitFor } from "@solidjs/testing-library";
import App from "./App";

const mockHealth = {
  status: "ready",
  service: "vantiq",
  generation_provider: "deterministic",
  generation_model: "vantiq-deterministic-synthesis-v1",
  supported_providers: ["fake", "deterministic", "openai", "anthropic"],
};

const mockCompanies = [
  {
    entity_id: "FILTISAC_CI",
    name: "FILTISAC CI",
    fiscal_years: [2022, 2023, 2024],
  },
];

const mockMetrics = [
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
    source_observation_ids: ["OBS-0187", "OBS-0169"],
    source_documents: [
      "data/raw/filtisac/20240513_-_etats_financiers_-_exercice_2023_-_filtisac_ci.pdf",
    ],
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
    source_observation_ids: ["OBS-0243", "OBS-0225"],
    source_documents: [
      "data/raw/filtisac/20250523_-_etats_financiers_-_exercice_2024_-_filtisac_ci.pdf",
    ],
  },
  {
    entity_id: "FILTISAC_CI",
    fiscal_year: 2024,
    category: "profitability",
    metric_code: "net_margin",
    label: "Marge nette",
    value: "65.10",
    unit: "%",
    formula: "(net_income_income_statement / revenue_statement) * 100",
    quality_status: "conditional",
    quality_notes: "Dominance HAO en FY2024.",
    source_observation_ids: ["OBS-0263", "OBS-0225"],
    source_documents: [
      "data/raw/filtisac/20250523_-_etats_financiers_-_exercice_2024_-_filtisac_ci.pdf",
    ],
  },
  {
    entity_id: "FILTISAC_CI",
    fiscal_year: 2024,
    category: "liquidity",
    metric_code: "current_ratio",
    label: "Current ratio standard",
    value: "",
    unit: "ratio",
    formula: "",
    quality_status: "unavailable",
    quality_notes: "Part < 12 mois non publiée.",
    source_observation_ids: [],
    source_documents: [],
  },
];

const mockDueDiligence = {
  entity_id: "FILTISAC_CI",
  entity_name: "FILTISAC CI",
  fiscal_years: [2022, 2023, 2024],
  investment_readiness_status: "investigation_required",
  readiness_summary:
    "Revue complémentaire requise avant décision d'investissement : 1 point d'investigation.",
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
  answer:
    "**Fait publié.** Chiffre d'affaires en 2024 : 30 694 517 kFCFA. [1]\n\n**Limite ou réserve.** Trésorerie de -10527542000 XOF à vérifier. [1]\n\nRéférences\n[1] data/raw/filtisac/20250523_-_etats_financiers_-_exercice_2024_-_filtisac_ci.pdf, 2024, p. 1",
  validation_status: "valid_with_warnings",
  semantic_review_required: false,
  citations: [
    {
      citation_id: "CIT-1",
      marker: "[1]",
      evidence_id: "OBS-0225",
      evidence_kind: "published_fact",
      document_name: "20250523_-_etats_financiers_-_exercice_2024_-_filtisac_ci.pdf",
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
    if (url.includes("all_years=true")) return okJson(mockMetrics);
    if (url.includes("/metrics")) {
      return okJson(mockMetrics.filter((m) => m.fiscal_year === 2024));
    }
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

  test("renders clean editorial executive summary without technical labels", async () => {
    render(() => <App />);

    await waitFor(() => {
      expect(
        screen.getByText("Investigation requise avant décision"),
      ).toBeInTheDocument();
    });
    expect(screen.getByText("Résultat HAO dominant en 2024")).toBeInTheDocument();
    expect(
      screen.getByText("Rentabilité opérationnelle (EBE et résultat d’exploitation)"),
    ).toBeInTheDocument();
    expect(screen.getByText("Données synchronisées")).toBeInTheDocument();
    expect(screen.queryByText(/API prête/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/gratuit/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/OBS-0263/)).not.toBeInTheDocument();
  });

  test("hides unavailable metrics by default, groups by category, and humanizes formula in inspector", async () => {
    render(() => <App />);

    await waitFor(() => {
      expect(
        screen.getByText("Investigation requise avant décision"),
      ).toBeInTheDocument();
    });

    fireEvent.click(
      screen.getAllByRole("button", { name: /États & Ratios/i })[0],
    );

    await waitFor(() => {
      expect(screen.getByText("Marge EBE")).toBeInTheDocument();
      expect(screen.getByText("Marge nette")).toBeInTheDocument();
    });

    // Unavailable hidden by default and no raw snake_case code shown
    expect(screen.queryByText("Current ratio standard")).not.toBeInTheDocument();
    expect(screen.queryByText("ebitda_margin")).not.toBeInTheDocument();

    // Reveal unavailable metrics via toggle
    fireEvent.click(screen.getByLabelText(/Afficher les indicateurs indisponibles/i));
    expect(screen.getByText("Current ratio standard")).toBeInTheDocument();

    // Open provenance inspector with humanized French formula & document name
    fireEvent.click(screen.getByText("Marge nette"));
    expect(
      screen.getByText("(Résultat net / Chiffre d’affaires) × 100"),
    ).toBeInTheDocument();
    expect(screen.getByText("États financiers — Exercice 2024")).toBeInTheDocument();
  });

  test("renders real source documents in Documents view", async () => {
    render(() => <App />);

    await waitFor(() => {
      expect(
        screen.getByText("Investigation requise avant décision"),
      ).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Documents$/i }));

    await waitFor(() => {
      expect(screen.getByText("Documents sources analysés")).toBeInTheDocument();
    });
    expect(screen.getByText("États financiers — Exercice 2024")).toBeInTheDocument();
    expect(screen.getByText("États financiers — Exercice 2023")).toBeInTheDocument();
  });

  test("renders structured Assistant response without raw validation codes or unformatted XOF", async () => {
    render(() => <App />);

    await waitFor(() => {
      expect(
        screen.getByText("Investigation requise avant décision"),
      ).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Recherche & Sources$/i }));

    const textarea = screen.getByLabelText("Question financière");
    fireEvent.input(textarea, {
      target: { value: "Quel était le chiffre d'affaires en 2024 ?" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Vérifier/i }));

    await waitFor(() => {
      expect(screen.getByText("Contrôlé avec réserves")).toBeInTheDocument();
    });
    expect(screen.queryByText("valid_with_warnings")).not.toBeInTheDocument();
    expect(screen.queryByText(/data\/raw/i)).not.toBeInTheDocument();
    expect(screen.queryByText("-10527542000 XOF")).not.toBeInTheDocument();
    expect(screen.getByText(/Md XOF/i)).toBeInTheDocument();
    expect(screen.getByText("Donnée publiée")).toBeInTheDocument();
  });
});
