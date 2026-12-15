import {
  For,
  Show,
  createEffect,
  createSignal,
  onCleanup,
  onMount,
} from "solid-js";
import {
  api,
  apiDocsUrl,
  type Answer,
  type Company,
  type DueDiligenceReport,
  type Health,
  type Metric,
} from "./api";
import { ExecutiveSummaryView } from "./components/ExecutiveSummaryView";
import { MetricsView } from "./components/MetricsView";
import { QaAssistantView } from "./components/QaAssistantView";
import { providerLabel } from "./format";

type TabId = "overview" | "metrics" | "qa";

function App() {
  const [activeTab, setActiveTab] = createSignal<TabId>("overview");
  const [health, setHealth] = createSignal<Health | null>(null);
  const [companies, setCompanies] = createSignal<Company[]>([]);
  const [entityId, setEntityId] = createSignal("");
  const [fiscalYear, setFiscalYear] = createSignal(0);
  const [metrics, setMetrics] = createSignal<Metric[]>([]);
  const [allMetrics, setAllMetrics] = createSignal<Metric[]>([]);
  const [report, setReport] = createSignal<DueDiligenceReport | null>(null);
  const [question, setQuestion] = createSignal("");
  const [responseLanguage, setResponseLanguage] = createSignal<
    "auto" | "fr" | "en"
  >("auto");
  const [answer, setAnswer] = createSignal<Answer | null>(null);
  const [loading, setLoading] = createSignal(false);
  const [pageLoading, setPageLoading] = createSignal(true);
  const [error, setError] = createSignal("");

  const selectedCompany = () =>
    companies().find((item) => item.entity_id === entityId());
  const fiscalYears = () => selectedCompany()?.fiscal_years ?? [];

  onMount(async () => {
    const [healthResult, companyResult] = await Promise.allSettled([
      api.health(),
      api.companies(),
    ]);
    if (healthResult.status === "fulfilled") setHealth(healthResult.value);
    if (companyResult.status === "fulfilled") {
      setCompanies(companyResult.value);
      if (companyResult.value.length) {
        const first = companyResult.value[0];
        setEntityId(first.entity_id);
        setFiscalYear(Math.max(...first.fiscal_years));
      }
    } else {
      setError(errorMessage(companyResult.reason));
    }
    setPageLoading(false);
  });

  createEffect(() => {
    const company = entityId();
    if (!company) {
      setReport(null);
      setAllMetrics([]);
      return;
    }
    let current = true;
    onCleanup(() => {
      current = false;
    });
    Promise.allSettled([api.dueDiligence(company), api.allMetrics(company)]).then(
      ([ddResult, allMetricsResult]) => {
        if (!current) return;
        if (ddResult.status === "fulfilled") {
          setReport(ddResult.value);
        }
        if (allMetricsResult.status === "fulfilled") {
          setAllMetrics(allMetricsResult.value);
        }
      },
    );
  });

  createEffect(() => {
    const company = entityId();
    const year = fiscalYear();
    if (!company || !year) {
      setMetrics([]);
      return;
    }
    let current = true;
    onCleanup(() => {
      current = false;
    });
    api
      .metrics(company, year)
      .then((items) => {
        if (current) setMetrics(items);
      })
      .catch((cause: unknown) => {
        if (current) setError(errorMessage(cause));
      });
  });

  function selectCompany(value: string) {
    setEntityId(value);
    const company = companies().find((item) => item.entity_id === value);
    if (company?.fiscal_years.length) {
      setFiscalYear(Math.max(...company.fiscal_years));
    }
  }

  function openQaWithPreset(preset: string) {
    setQuestion(preset);
    setActiveTab("qa");
  }

  async function submitQuestion(event: SubmitEvent) {
    event.preventDefault();
    const text = question().trim();
    if (!text || loading()) return;
    setLoading(true);
    setError("");
    setAnswer(null);
    try {
      const currentLang = responseLanguage();
      const lang = currentLang === "auto" ? undefined : currentLang;
      setAnswer(await api.ask(text, lang));
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setLoading(false);
    }
  }

  const pageSubtitle = () => {
    if (activeTab() === "overview") {
      return "Synthèse de due diligence financière, signaux d’alerte et fiabilité des états financiers.";
    }
    if (activeTab() === "metrics") {
      return "Comparatif multi-exercices et détail des ratios financiers par catégorie.";
    }
    return "Interrogez les états financiers avec traçabilité complète des valeurs et des sources.";
  };

  return (
    <div class="app-shell">
      <aside class="sidebar">
        <a
          class="brand"
          href="#overview"
          aria-label="VANTIQ, accueil"
          onClick={(e) => {
            e.preventDefault();
            setActiveTab("overview");
          }}
        >
          <span class="brand-mark">V</span>
          <span class="brand-name">
            VANTIQ<span>.</span>
          </span>
        </a>

        <div class="workspace-label">DUE DILIGENCE FINANCIÈRE</div>
        <nav class="side-nav" aria-label="Navigation principale">
          <button
            type="button"
            class="nav-item"
            classList={{ active: activeTab() === "overview" }}
            onClick={() => setActiveTab("overview")}
          >
            <span class="nav-icon">◈</span>
            <span>Synthèse décisionnelle</span>
          </button>
          <button
            type="button"
            class="nav-item"
            classList={{ active: activeTab() === "metrics" }}
            onClick={() => setActiveTab("metrics")}
          >
            <span class="nav-icon">▦</span>
            <span>Indicateurs & comparatif</span>
          </button>
          <button
            type="button"
            class="nav-item"
            classList={{ active: activeTab() === "qa" }}
            onClick={() => setActiveTab("qa")}
          >
            <span class="nav-icon">⌕</span>
            <span>Assistant Q&A sourcé</span>
          </button>
        </nav>

        <div class="sidebar-spacer" />

        <div class="trust-card">
          <div class="trust-icon">✓</div>
          <div>
            <strong>Calculs déterministes</strong>
            <p>
              Les ratios sont calculés en Python (`Decimal`) ; aucun LLM ne modifie les
              montants publiés.
            </p>
          </div>
        </div>

        <div class="sidebar-footer">
          <span
            class="status-dot"
            classList={{ online: health()?.status === "ready" }}
          />
          <span>
            {health()?.status === "ready"
              ? "API opérationnelle"
              : "API indisponible"}
          </span>
          <span class="footer-version">v1.0</span>
        </div>
      </aside>

      <main class="main-content">
        <header class="topbar">
          <div class="breadcrumb">
            <span>VANTIQ</span>
            <span class="slash">/</span>
            <span>
              {activeTab() === "overview"
                ? "Synthèse décisionnelle"
                : activeTab() === "metrics"
                  ? "Indicateurs financiers"
                  : "Assistant Q&A"}
            </span>
          </div>
          <div class="topbar-right">
            <span
              class="provider-chip"
              title={
                health()?.generation_model
                  ? `Modèle : ${health()?.generation_model}`
                  : ""
              }
            >
              <span class="provider-dot" />
              {providerLabel(health()?.generation_provider)}
            </span>
            <a
              class="docs-link"
              href={apiDocsUrl}
              target="_blank"
              rel="noreferrer"
            >
              API Docs ↗
            </a>
          </div>
        </header>

        <div class="content-wrap">
          <section class="page-heading">
            <div>
              <div class="eyebrow">ANALYSE D’INVESTISSEMENT · ÉTATS FINANCIERS</div>
              <h1>{selectedCompany()?.name ?? "Analyse d’entreprise"}</h1>
              <p>{pageSubtitle()}</p>
            </div>
            <div class="data-status">
              <span
                class="status-dot"
                classList={{ online: health()?.status === "ready" }}
              />
              <span>
                {selectedCompany()
                  ? `${fiscalYears().length} exercices chargés`
                  : "En attente du corpus local"}
              </span>
            </div>
          </section>

          <Show when={error()}>
            <div class="alert" role="alert">
              <span class="alert-symbol">!</span>
              <span>{error()}</span>
              <button
                type="button"
                class="alert-close"
                onClick={() => setError("")}
                aria-label="Fermer"
              >
                ×
              </button>
            </div>
          </Show>

          <Show when={pageLoading()}>
            <div class="loading-state">
              <span class="spinner" /> Chargement du dossier financier…
            </div>
          </Show>

          <Show
            when={!pageLoading() && companies().length > 0}
            fallback={!pageLoading() ? <EmptyWorkspace /> : null}
          >
            <section class="filter-panel" aria-label="Périmètre d’analyse">
              <div class="filter-intro">
                <span class="filter-icon">◈</span>
                <div>
                  <strong>Périmètre d’analyse</strong>
                  <span>Sélectionnez la société cible et l’exercice de référence</span>
                </div>
              </div>
              <div class="filter-controls">
                <label class="select-field">
                  <span>SOCIÉTÉ CIBLE</span>
                  <select
                    value={entityId()}
                    onChange={(event) => selectCompany(event.currentTarget.value)}
                  >
                    <For each={companies()}>
                      {(company) => (
                        <option value={company.entity_id}>{company.name}</option>
                      )}
                    </For>
                  </select>
                </label>
                <label class="select-field year-field">
                  <span>EXERCICE</span>
                  <select
                    value={fiscalYear()}
                    onChange={(event) =>
                      setFiscalYear(Number(event.currentTarget.value))
                    }
                  >
                    <For each={fiscalYears()}>
                      {(year) => <option value={year}>{year}</option>}
                    </For>
                  </select>
                </label>
              </div>
            </section>

            <Show when={activeTab() === "overview"}>
              <ExecutiveSummaryView
                report={report()}
                metrics={metrics()}
                fiscalYear={fiscalYear()}
                onOpenQa={openQaWithPreset}
                onOpenMetrics={() => setActiveTab("metrics")}
              />
            </Show>

            <Show when={activeTab() === "metrics"}>
              <MetricsView
                metrics={metrics()}
                allMetrics={allMetrics()}
                fiscalYear={fiscalYear()}
                fiscalYears={fiscalYears()}
              />
            </Show>

            <Show when={activeTab() === "qa"}>
              <QaAssistantView
                health={health()}
                question={question()}
                onQuestionChange={setQuestion}
                responseLanguage={responseLanguage()}
                onLanguageChange={setResponseLanguage}
                loading={loading()}
                answer={answer()}
                onSubmit={submitQuestion}
              />
            </Show>
          </Show>

          <footer class="main-footer">
            <span>VANTIQ · Due Diligence Financière Sourcée</span>
            <span>
              Moteur Python déterministe · Providers LLM interchangeables (Deterministic / Ollama / OpenAI / Anthropic)
            </span>
          </footer>
        </div>
      </main>
    </div>
  );
}

function EmptyWorkspace() {
  return (
    <section class="empty-workspace">
      <div class="empty-icon">⌁</div>
      <div class="eyebrow">ENVIRONNEMENT LOCAL</div>
      <h2>Le corpus financier n’est pas chargé</h2>
      <p>
        VANTIQ nécessite les extractions validées sous <code>data/processed/</code>{" "}
        pour afficher les sociétés et exécuter l’analyse de due diligence.
      </p>
      <a href={apiDocsUrl} target="_blank" rel="noreferrer">
        Ouvrir la documentation de l’API <span>↗</span>
      </a>
    </section>
  );
}

function errorMessage(value: unknown): string {
  return value instanceof Error
    ? value.message
    : "Une erreur inattendue est survenue.";
}

export default App;
