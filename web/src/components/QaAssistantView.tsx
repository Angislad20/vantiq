import { For, Show, createMemo } from "solid-js";
import type { Answer, Health } from "../api";
import {
  cleanBusinessText,
  epistemicLabel,
  evidenceKindLabel,
  extractionLabel,
  formatInlineAmounts,
  humanizeDocumentName,
  providerLabel,
  sanitizeEvidenceExcerpt,
  validationLabel,
  verificationLabel,
} from "../format";
import { IconArrowRight } from "./Icons";

const SUGGESTIONS = [
  "Quel était le chiffre d’affaires en 2024 ?",
  "Pourquoi le résultat net a-t-il augmenté en 2024 ?",
  "Quelle anomalie concerne la trésorerie 2023 ?",
  "Quelle est l’unité des tableaux d’affectation 2022 et 2023 ?",
];

interface QaAssistantProps {
  health: Health | null;
  question: string;
  onQuestionChange: (value: string) => void;
  responseLanguage: "auto" | "fr" | "en";
  onLanguageChange: (lang: "auto" | "fr" | "en") => void;
  loading: boolean;
  answer: Answer | null;
  history: Answer[];
  onSelectHistory: (item: Answer) => void;
  onSubmit: (event: SubmitEvent) => void;
}

interface ParsedAnswer {
  lead: string;
  details: Array<{ kind: string; text: string }>;
}

export function QaAssistantView(props: QaAssistantProps) {
  const evidenceByCitation = () =>
    new Map(
      (props.answer?.evidence ?? []).map((item) => [item.citation_id, item]),
    );

  const parsedAnswer = createMemo<ParsedAnswer>(() => {
    const raw = props.answer?.answer ?? "";
    if (!raw.trim()) {
      return {
        lead: "Les contrôles n’ont pas permis de produire une réponse exploitable pour cette question.",
        details: [],
      };
    }

    // Strip raw trailing "Références\n[1] data/raw/..." block appended by the backend renderer
    const withoutRefsBlock = raw.replace(/\n{1,2}Références\s*\n[\s\S]*$/i, "").replace(
      /\n{1,2}References\s*\n[\s\S]*$/i,
      "",
    );

    const blocks = withoutRefsBlock
      .split(/\n{2,}/)
      .map((b) => formatInlineAmounts(cleanBusinessText(b.replaceAll("**", ""))))
      .filter(Boolean);

    const parsed = blocks
      .map((block) => {
        const match = block.match(
          /^(Fait publié|Métrique calculée|Constat analytique|Limite ou réserve|Information manquante|Limite de couverture|Published fact|Calculated metric|Analytical finding|Limitation)\.\s*(.+)$/i,
        );
        if (match) {
          return { kind: match[1], text: match[2] };
        }
        return { kind: "", text: block };
      })
      .filter(
        (item) =>
          !/^Un passage publié.*est disponible dans les états financiers primaires/i.test(
            item.text,
          ),
      );

    if (parsed.length === 0) {
      return {
        lead: formatInlineAmounts(cleanBusinessText(withoutRefsBlock)),
        details: [],
      };
    }

    return {
      lead: parsed[0].text,
      details: parsed.slice(1),
    };
  });

  const statusHeading = () => {
    const status = props.answer?.status;
    if (status === "rendered") return "Réponse synthétique vérifiée";
    if (status === "abstained") return "Abstention motivée";
    return "Réponse non validée";
  };

  return (
    <div class="editorial-stack">
      <Show when={props.health?.generation_provider === "fake"}>
        <div class="notice-bar">
          La synthèse rédactionnelle n’est pas activée sur cet environnement. Les tableaux
          financiers et constats d’audit restent pleinement consultables.
        </div>
      </Show>

      <section class="editorial-section" aria-label="Interrogation du dossier financier">
        <div class="section-head">
          <div>
            <h2 class="section-title">Interroger les états financiers</h2>
            <p class="section-subtitle">
              Les montants et citations sont vérifiés directement sur les documents validés du dossier.
            </p>
          </div>
          <span class="meta-muted">
            {providerLabel(props.health?.generation_provider)}
          </span>
        </div>

        <form class="qa-form" onSubmit={(e) => props.onSubmit(e)}>
          <textarea
            value={props.question}
            onInput={(event) => props.onQuestionChange(event.currentTarget.value)}
            placeholder="Posez une question précise sur un chiffre, une variation, une anomalie ou une preuve documentaire…"
            rows="3"
            maxLength={2000}
            aria-label="Question financière"
            required
          />
          <div class="qa-form-bar">
            <div class="qa-form-left">
              <label class="lang-field">
                <span>Langue</span>
                <select
                  aria-label="Langue de réponse"
                  value={props.responseLanguage}
                  onChange={(e) =>
                    props.onLanguageChange(
                      e.currentTarget.value as "auto" | "fr" | "en",
                    )
                  }
                >
                  <option value="auto">Automatique (FR / EN)</option>
                  <option value="fr">Français</option>
                  <option value="en">Anglais</option>
                </select>
              </label>
              <span class="char-counter">{props.question.length}/2000</span>
            </div>

            <button
              class="btn-primary"
              type="submit"
              disabled={props.loading || !props.question.trim()}
            >
              <Show
                when={props.loading}
                fallback={
                  <>
                    Vérifier <IconArrowRight />
                  </>
                }
              >
                <span class="spinner light" /> Recherche…
              </Show>
            </button>
          </div>
        </form>

        <div class="prompt-presets" aria-label="Questions de due diligence">
          <For each={SUGGESTIONS}>
            {(suggestion) => (
              <button
                type="button"
                class="preset-link"
                onClick={() => props.onQuestionChange(suggestion)}
              >
                {suggestion}
              </button>
            )}
          </For>
        </div>
      </section>

      <Show when={props.history.length > 1}>
        <section class="editorial-section compact-section" aria-label="Historique de session">
          <div class="history-head">
            <span class="inspector-label">
              Questions précédentes ({props.history.length})
            </span>
          </div>
          <div class="history-list">
            <For each={props.history}>
              {(item) => (
                <button
                  type="button"
                  class="history-item"
                  classList={{ active: props.answer?.request_id === item.request_id }}
                  onClick={() => props.onSelectHistory(item)}
                >
                  <span class="history-q">{item.original_question}</span>
                  <span class="history-meta">{item.citations.length} réf.</span>
                </button>
              )}
            </For>
          </div>
        </section>
      </Show>

      <Show when={props.answer}>
        {(result) => (
          <section class="editorial-section answer-block" aria-live="polite">
            <div class="section-head">
              <div>
                <h2 class="section-title">{statusHeading()}</h2>
                <p class="section-subtitle">{result().original_question}</p>
              </div>
              <span
                class="status-badge"
                classList={{
                  "tone-ok": result().status === "rendered",
                  "tone-caution": result().status === "abstained",
                  "tone-danger": result().status === "blocked",
                }}
              >
                <i class="status-dot-inline" />
                {validationLabel(result().validation_status)}
              </span>
            </div>

            <p class="answer-lead">{parsedAnswer().lead}</p>

            <Show when={parsedAnswer().details.length > 0}>
              <div class="answer-details">
                <h3 class="sub-heading">Éléments financiers et réserves</h3>
                <ul class="answer-detail-list">
                  <For each={parsedAnswer().details}>
                    {(item) => (
                      <li>
                        <Show when={item.kind}>
                          <span class="detail-kind">{item.kind} — </span>
                        </Show>
                        <span>{item.text}</span>
                      </li>
                    )}
                  </For>
                </ul>
              </div>
            </Show>

            <Show
              when={
                result().semantic_review_required &&
                result().citations.length > 0
              }
            >
              <p class="caution-inline">
                Vérification recommandée : confirmez l’interprétation financière à partir des
                sources ci-dessous avant reprise en comité.
              </p>
            </Show>

            <Show when={result().status === "blocked"}>
              <p class="caution-inline">
                Le moteur rédactionnel actif n’a pas pu valider une réponse dans ses limites de
                contrôle (fenêtre de contexte ou conformité des citations). Consultez l’onglet
                « Risques & Audit » ou utilisez un modèle à fenêtre de contexte plus large.
              </p>
            </Show>

            <Show when={result().citations.length > 0}>
              <div class="evidence-section" id="sources">
                <div class="evidence-header">
                  <h3 class="sub-heading">Sources et citations</h3>
                  <span class="meta-muted">
                    {result().citations.length} référence
                    {result().citations.length === 1 ? "" : "s"}
                  </span>
                </div>
                <ol class="evidence-list">
                  <For each={result().citations}>
                    {(citation) => {
                      const evidence = () =>
                        evidenceByCitation().get(citation.citation_id);
                      const ext = () => extractionLabel(citation.extraction_method);
                      return (
                        <li class="evidence-row">
                          <span class="evidence-marker">{citation.marker}</span>
                          <div class="evidence-body">
                            <div class="evidence-title-row">
                              <span class="evidence-title">
                                {humanizeDocumentName(citation.document_name)}
                                {citation.page_number
                                  ? ` · p. ${citation.page_number}`
                                  : ""}
                                {citation.section ? ` · ${citation.section}` : ""}
                              </span>
                              <span class="evidence-kind">
                                {evidenceKindLabel(citation.evidence_kind)}
                              </span>
                            </div>
                            <Show when={evidence()}>
                              {(item) => (
                                <blockquote class="evidence-quote">
                                  {sanitizeEvidenceExcerpt(item().excerpt)}
                                </blockquote>
                              )}
                            </Show>
                            <div class="evidence-foot">
                              <span>{epistemicLabel(evidence()?.epistemic_status)}</span>
                              <span>·</span>
                              <span>
                                {verificationLabel(evidence()?.verification_status)}
                              </span>
                              <Show when={ext()}>
                                <span>·</span>
                                <span>{ext()}</span>
                              </Show>
                            </div>
                          </div>
                        </li>
                      );
                    }}
                  </For>
                </ol>
              </div>
            </Show>
          </section>
        )}
      </Show>
    </div>
  );
}
