import { For, Show, createMemo, createSignal } from "solid-js";
import type { DueDiligenceFinding, DueDiligenceReport } from "../api";
import { cleanBusinessText } from "../format";
import { IconArrowRight } from "./Icons";

type AuditSection = "all" | "investigations" | "risks" | "observations";

interface ClassifiedFinding extends DueDiligenceFinding {
  bucket: Exclude<AuditSection, "all">;
  label: string;
  tone: "danger" | "caution" | "neutral" | "ok";
}

interface FindingsViewProps {
  report: DueDiligenceReport | null;
  onOpenQa: (presetQuestion: string) => void;
}

export function FindingsView(props: FindingsViewProps) {
  const [activeBucket, setActiveBucket] = createSignal<AuditSection>("all");

  const items = createMemo<ClassifiedFinding[]>(() => {
    const rep = props.report;
    if (!rep) return [];
    return [
      ...rep.further_investigations.map((item) => ({
        ...item,
        bucket: "investigations" as const,
        label: "Investigation requise",
        tone: "danger" as const,
      })),
      ...rep.accounting_cash_divergences.map((item) => ({
        ...item,
        bucket: "risks" as const,
        label: "Divergence résultat / trésorerie",
        tone: "caution" as const,
      })),
      ...rep.deteriorations.map((item) => ({
        ...item,
        bucket: "risks" as const,
        label: "Dégradation financière",
        tone: "caution" as const,
      })),
      ...rep.trend_breaks.map((item) => ({
        ...item,
        bucket: "observations" as const,
        label: "Rupture de tendance",
        tone: "neutral" as const,
      })),
      ...rep.unusual_movements.map((item) => ({
        ...item,
        bucket: "observations" as const,
        label: "Variation atypique",
        tone: "neutral" as const,
      })),
      ...rep.improvements.map((item) => ({
        ...item,
        bucket: "observations" as const,
        label: "Point d’amélioration",
        tone: "ok" as const,
      })),
    ];
  });

  const visibleItems = createMemo(() => {
    if (activeBucket() === "all") return items();
    return items().filter((item) => item.bucket === activeBucket());
  });

  const counts = createMemo(() => {
    const all = items();
    return {
      all: all.length,
      investigations: all.filter((i) => i.bucket === "investigations").length,
      risks: all.filter((i) => i.bucket === "risks").length,
      observations: all.filter((i) => i.bucket === "observations").length,
    };
  });

  const pct = (value: number) => {
    const total = props.report?.quality_summary.total ?? 0;
    return total ? `${Math.round((value / total) * 100)}%` : "0%";
  };

  return (
    <div class="editorial-stack">
      <Show when={props.report}>
        {(rep) => (
          <>
            <section class="editorial-section" aria-label="Fiabilité des états financiers">
              <div class="section-head compact">
                <div>
                  <h2 class="section-title">Couverture et fiabilité des indicateurs</h2>
                  <p class="section-subtitle">
                    Synthèse des contrôles de qualité sur les exercices {rep().fiscal_years.join(" – ")}.
                  </p>
                </div>
              </div>
              <div class="integrity-bar" role="img" aria-label="Répartition de fiabilité">
                <span
                  class="bar-seg ok"
                  style={{ width: pct(rep().quality_summary.reliable) }}
                />
                <span
                  class="bar-seg caution"
                  style={{ width: pct(rep().quality_summary.conditional) }}
                />
                <span
                  class="bar-seg muted"
                  style={{ width: pct(rep().quality_summary.unavailable) }}
                />
                <span
                  class="bar-seg danger"
                  style={{ width: pct(rep().quality_summary.excluded) }}
                />
              </div>
              <div class="integrity-legend">
                <span>
                  <i class="dot ok" /> Fiables : <strong>{rep().quality_summary.reliable}</strong>
                </span>
                <span>
                  <i class="dot caution" /> Sous réserve :{" "}
                  <strong>{rep().quality_summary.conditional}</strong>
                </span>
                <span>
                  <i class="dot muted" /> Indisponibles :{" "}
                  <strong>{rep().quality_summary.unavailable}</strong>
                </span>
                <span>
                  <i class="dot danger" /> Exclus : <strong>{rep().quality_summary.excluded}</strong>
                </span>
              </div>
            </section>

            <section class="editorial-section" aria-label="Registre des risques et constats">
              <div class="section-head">
                <div>
                  <h2 class="section-title">Registre d’audit financier</h2>
                  <p class="section-subtitle">
                    Distinction entre investigations prioritaires, risques identifiés et constats d’évolution.
                  </p>
                </div>
              </div>

              <div class="tab-strip" role="tablist" aria-label="Nature des constats">
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeBucket() === "all"}
                  class="tab-pill"
                  classList={{ active: activeBucket() === "all" }}
                  onClick={() => setActiveBucket("all")}
                >
                  Ensemble <span class="tab-count">{counts().all}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeBucket() === "investigations"}
                  class="tab-pill"
                  classList={{ active: activeBucket() === "investigations" }}
                  onClick={() => setActiveBucket("investigations")}
                >
                  Investigations requises{" "}
                  <span class="tab-count">{counts().investigations}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeBucket() === "risks"}
                  class="tab-pill"
                  classList={{ active: activeBucket() === "risks" }}
                  onClick={() => setActiveBucket("risks")}
                >
                  Risques et divergences <span class="tab-count">{counts().risks}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeBucket() === "observations"}
                  class="tab-pill"
                  classList={{ active: activeBucket() === "observations" }}
                  onClick={() => setActiveBucket("observations")}
                >
                  Constats d’évolution{" "}
                  <span class="tab-count">{counts().observations}</span>
                </button>
              </div>

              <Show
                when={visibleItems().length > 0}
                fallback={
                  <p class="empty-note">Aucun élément dans cette catégorie.</p>
                }
              >
                <ul class="editorial-list">
                  <For each={visibleItems()}>
                    {(item) => (
                      <li class="editorial-row">
                        <div class="editorial-row-main">
                          <div class="editorial-row-top">
                            <span class={`tag-minimal tone-${item.tone}`}>
                              {item.label}
                            </span>
                            <span class="row-years">
                              {item.fiscal_years.join(" – ")}
                            </span>
                          </div>
                          <h3 class="row-title">{cleanBusinessText(item.title)}</h3>
                          <p class="row-desc">{cleanBusinessText(item.explanation)}</p>
                        </div>
                        <div class="editorial-row-side">
                          <button
                            type="button"
                            class="btn-link"
                            onClick={() =>
                              props.onOpenQa(`Explique ce constat : ${item.title}`)
                            }
                          >
                            Approfondir <IconArrowRight />
                          </button>
                        </div>
                      </li>
                    )}
                  </For>
                </ul>
              </Show>
            </section>
          </>
        )}
      </Show>
    </div>
  );
}
