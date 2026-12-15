import {
  For,
  Show,
  createEffect,
  createMemo,
  createSignal,
  onCleanup,
  onMount,
} from "solid-js";
import {
  api,
  type Answer,
  type Company,
  type DueDiligenceReport,
  type Health,
  type Metric,
} from "./api";
import { DocumentsView } from "./components/DocumentsView";
import { ExecutiveSummaryView } from "./components/ExecutiveSummaryView";
import { FindingsView } from "./components/FindingsView";
import {
  IconAlert,
  IconDocument,
  IconOverview,
  IconSearch,
  IconTable,
} from "./components/Icons";
import { MetricsView } from "./components/MetricsView";
import { QaAssistantView } from "./components/QaAssistantView";
import { providerLabel } from "./format";

type TabId = "overview" | "metrics" | "findings" | "documents" | "qa";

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
  const [history, setHistory] = createSignal<Answer[]>([]);
  const [loading, setLoading] = createSignal(false);
  const [pageLoading, setPageLoading] = createSignal(true);
  const [error, setError] = createSignal("");

  const selectedCompany = () =>
    companies().find((item) => item.entity_id === entityId());
  const fiscalYears = () => selectedCompany()?.fiscal_years ?? [];

  const investigationCount = createMemo(
    () => report()?.further_investigations.length ?? 0,
  );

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
        if (ddResult.status === "fulfilled") setReport(ddResult.value);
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
    try {
      const currentLang = responseLanguage();
      const lang = currentLang === "auto" ? undefined : currentLang;
      const result = await api.ask(text, lang);
      setAnswer(result);
      setHistory((prev) => [
        result,
        ...prev.filter((item) => item.request_id !== result.request_id),
      ]);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setLoading(false);
    }
  }

  const sectionMeta = () => {
    if (activeTab() === "overview") {
      return {
        label: "Synthèse",
        subtitle:
          "Lecture exécutive de la performance financière, de la structure bilancielle et des points prioritaires.",
      };
    }
    if (activeTab() === "metrics") {
      return {
        label: "États & Ratios",
        subtitle:
          "Indicateurs multi-exercices regroupés par nature financière avec variations annuelles et provenance.",
      };
    }
    if (activeTab() === "findings") {
      return {
        label: "Risques & Audit",
        subtitle:
          "Couverture de fiabilité et registre structuré des investigations, risques et constats d’évolution.",
      };
    }
    if (activeTab() === "documents") {
      return {
        label: "Documents",
        subtitle:
          "États financiers officiels rattachés au dossier et couverture des indicateurs associés.",
      };
    }
    return {
      label: "Recherche & Sources",
      subtitle:
        "Interrogation directe du dossier financier avec contrôle systématique des montants et citations.",
    };
  };

  return (
    <div class="shell">
      <aside class="sidebar">
        <div class="sidebar-top">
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
            <div>
              <span class="brand-name">VANTIQ</span>
              <span class="brand-sub">Due Diligence Financière</span>
            </div>
          </a>

          <Show when={companies().length > 0}>
            <div class="dossier-selector" aria-label="Dossier actif">
              <label class="side-field">
                <span>Dossier</span>
                <select
                  aria-label="Société cible"
                  value={entityId()}
                  onChange={(e) => selectCompany(e.currentTarget.value)}
                >
                  <For each={companies()}>
                    {(company) => (
                      <option value={company.entity_id}>{company.name}</option>
                    )}
                  </For>
                </select>
              </label>

              <label class="side-field">
                <span>Exercice de référence</span>
                <select
                  aria-label="Exercice de référence"
                  value={fiscalYear()}
                  onChange={(e) => setFiscalYear(Number(e.currentTarget.value))}
                >
                  <For each={fiscalYears()}>
                    {(year) => <option value={year}>{year}</option>}
                  </For>
                </select>
              </label>
            </div>
          </Show>

          <nav class="nav" aria-label="Navigation principale">
            <button
              type="button"
              class="nav-link"
              classList={{ active: activeTab() === "overview" }}
              onClick={() => setActiveTab("overview")}
            >
              <IconOverview />
              <span>Synthèse</span>
            </button>
            <button
              type="button"
              class="nav-link"
              classList={{ active: activeTab() === "metrics" }}
              onClick={() => setActiveTab("metrics")}
            >
              <IconTable />
              <span>États & Ratios</span>
            </button>
            <button
              type="button"
              class="nav-link"
              classList={{ active: activeTab() === "findings" }}
              onClick={() => setActiveTab("findings")}
            >
              <IconAlert />
              <span>Risques & Audit</span>
              <Show when={investigationCount() > 0}>
                <span class="nav-count">{investigationCount()}</span>
              </Show>
            </button>
            <button
              type="button"
              class="nav-link"
              classList={{ active: activeTab() === "documents" }}
              onClick={() => setActiveTab("documents")}
            >
              <IconDocument />
              <span>Documents</span>
            </button>
            <button
              type="button"
              class="nav-link"
              classList={{ active: activeTab() === "qa" }}
              onClick={() => setActiveTab("qa")}
            >
              <IconSearch />
              <span>Recherche & Sources</span>
            </button>
          </nav>
        </div>

        <div class="sidebar-bottom">
          <div class="sys-row">
            <span
              class="sys-dot"
              classList={{ online: health()?.status === "ready" }}
            />
            <span>
              {health()?.status === "ready"
                ? "Données synchronisées"
                : "Service hors ligne"}
            </span>
          </div>
          <div class="sys-provider">
            {providerLabel(health()?.generation_provider)}
          </div>
        </div>
      </aside>

      <main class="workspace">
        <div class="workspace-inner">
          <header class="page-header">
            <div class="crumb">
              <span>{selectedCompany()?.name ?? "Dossier financier"}</span>
              <Show when={fiscalYear() > 0}>
                <span>/</span>
                <span>Exercice {fiscalYear()}</span>
              </Show>
              <span>/</span>
              <strong>{sectionMeta().label}</strong>
            </div>
            <h1>{sectionMeta().label}</h1>
            <p class="page-subtitle">{sectionMeta().subtitle}</p>
          </header>

          <Show when={error()}>
            <div class="error-bar" role="alert">
              <span>{error()}</span>
              <button
                type="button"
                class="btn-link"
                onClick={() => setError("")}
                aria-label="Fermer"
              >
                Fermer
              </button>
            </div>
          </Show>

          <Show when={pageLoading()}>
            <div class="loading-box">
              <span class="spinner" /> Chargement du dossier financier…
            </div>
          </Show>

          <Show
            when={!pageLoading() && companies().length > 0}
            fallback={!pageLoading() ? <EmptyWorkspace /> : null}
          >
            <Show when={activeTab() === "overview"}>
              <ExecutiveSummaryView
                report={report()}
                metrics={metrics()}
                allMetrics={allMetrics()}
                fiscalYear={fiscalYear()}
                fiscalYears={fiscalYears()}
                onOpenQa={openQaWithPreset}
                onOpenMetrics={() => setActiveTab("metrics")}
                onOpenFindings={() => setActiveTab("findings")}
              />
            </Show>

            <Show when={activeTab() === "metrics"}>
              <MetricsView
                companyName={selectedCompany()?.name ?? "Dossier"}
                entityId={entityId()}
                metrics={metrics()}
                allMetrics={allMetrics()}
                fiscalYear={fiscalYear()}
                fiscalYears={fiscalYears()}
                onOpenQa={openQaWithPreset}
              />
            </Show>

            <Show when={activeTab() === "findings"}>
              <FindingsView report={report()} onOpenQa={openQaWithPreset} />
            </Show>

            <Show when={activeTab() === "documents"}>
              <DocumentsView
                companyName={selectedCompany()?.name ?? "Dossier"}
                allMetrics={allMetrics().length ? allMetrics() : metrics()}
                onOpenQa={openQaWithPreset}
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
                history={history()}
                onSelectHistory={setAnswer}
                onSubmit={submitQuestion}
              />
            </Show>
          </Show>
        </div>
      </main>
    </div>
  );
}

function EmptyWorkspace() {
  return (
    <section class="empty-panel">
      <h2>Aucun dossier financier disponible</h2>
      <p class="section-subtitle">
        Aucun jeu d’états financiers validés n’est chargé sur cet environnement.
      </p>
    </section>
  );
}

function errorMessage(value: unknown): string {
  return value instanceof Error
    ? value.message
    : "Une erreur inattendue est survenue.";
}

export default App;
