import { For, Show, createMemo } from "solid-js";
import type { Metric } from "../api";
import { humanizeDocumentName } from "../format";
import { IconArrowRight } from "./Icons";

interface DocumentsViewProps {
  companyName: string;
  allMetrics: Metric[];
  onOpenQa: (presetQuestion: string) => void;
}

interface DocumentRow {
  path: string;
  title: string;
  years: number[];
  metricCount: number;
  reliableCount: number;
  conditionalCount: number;
}

export function DocumentsView(props: DocumentsViewProps) {
  const documents = createMemo<DocumentRow[]>(() => {
    const map = new Map<
      string,
      {
        years: Set<number>;
        metrics: Set<string>;
        reliable: number;
        conditional: number;
      }
    >();

    for (const m of props.allMetrics) {
      for (const doc of m.source_documents) {
        if (!doc) continue;
        let entry = map.get(doc);
        if (!entry) {
          entry = {
            years: new Set(),
            metrics: new Set(),
            reliable: 0,
            conditional: 0,
          };
          map.set(doc, entry);
        }
        entry.years.add(m.fiscal_year);
        entry.metrics.add(`${m.metric_code}:${m.fiscal_year}`);
        if (m.quality_status === "reliable") entry.reliable += 1;
        if (m.quality_status === "conditional") entry.conditional += 1;
      }
    }

    return [...map.entries()]
      .map(([path, info]) => ({
        path,
        title: humanizeDocumentName(path),
        years: [...info.years].sort((a, b) => a - b),
        metricCount: info.metrics.size,
        reliableCount: info.reliable,
        conditionalCount: info.conditional,
      }))
      .sort((a, b) => b.title.localeCompare(a.title));
  });

  return (
    <div class="editorial-stack">
      <section class="editorial-section" aria-label="Documents financiers du dossier">
        <div class="section-head">
          <div>
            <h2 class="section-title">Documents sources analysés</h2>
            <p class="section-subtitle">
              États financiers officiels référencés dans le dossier {props.companyName}.
              L’importation de nouveaux fichiers s’effectue par le traitement documentaire en amont.
            </p>
          </div>
        </div>

        <Show
          when={documents().length > 0}
          fallback={
            <p class="empty-note">
              Aucun document source référencé pour ce dossier.
            </p>
          }
        >
          <div class="table-surface">
            <table class="fin-table">
              <thead>
                <tr>
                  <th>Document financier</th>
                  <th>Exercices couverts</th>
                  <th class="num-col">Indicateurs alimentés</th>
                  <th>Couverture qualité</th>
                  <th class="num-col">Action</th>
                </tr>
              </thead>
              <tbody>
                <For each={documents()}>
                  {(doc) => (
                    <tr>
                      <td class="fin-name">{doc.title}</td>
                      <td>{doc.years.join(", ")}</td>
                      <td class="num-col">{doc.metricCount}</td>
                      <td>
                        <span class="meta-muted">
                          {doc.reliableCount} fiables · {doc.conditionalCount} sous réserve
                        </span>
                      </td>
                      <td class="num-col">
                        <button
                          type="button"
                          class="btn-link"
                          onClick={() =>
                            props.onOpenQa(
                              `Quels sont les faits majeurs et anomalies relevés sur ${doc.title} ?`,
                            )
                          }
                        >
                          Interroger <IconArrowRight />
                        </button>
                      </td>
                    </tr>
                  )}
                </For>
              </tbody>
            </table>
          </div>
        </Show>
      </section>
    </div>
  );
}
