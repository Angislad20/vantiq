import { For, Show } from "solid-js";
import type { Answer, Health } from "../api";
import { providerLabel } from "../format";

const SUGGESTIONS = [
  "Quel était le chiffre d'affaires en 2024 ?",
  "Pourquoi le résultat net a-t-il augmenté en 2024 ?",
  "Quelle anomalie concerne la trésorerie 2023 ?",
  "Quelle est l'unité des tableaux d'affectation 2022 et 2023 ?",
];

interface QaAssistantProps {
  health: Health | null;
  question: string;
  onQuestionChange: (value: string) => void;
  responseLanguage: "auto" | "fr" | "en";
  onLanguageChange: (lang: "auto" | "fr" | "en") => void;
  loading: boolean;
  answer: Answer | null;
  onSubmit: (event: SubmitEvent) => void;
}

export function QaAssistantView(props: QaAssistantProps) {
  const evidenceByCitation = () =>
    new Map((props.answer?.evidence ?? []).map((item) => [item.citation_id, item]));

  const statusText = () => {
    const status = props.answer?.status;
    if (status === "rendered") return "Réponse contrôlée & sourcée";
    if (status === "abstained") return "Abstention documentée";
    return "Réponse bloquée par les garde-fous";
  };

  return (
    <div class="qa-stack">
      <Show when={props.health?.generation_provider === "fake"}>
        <div class="demo-notice">
          <span>i</span>
          <div>
            <strong>Mode test (FakeProvider) actif</strong>
            <p>
              Pour obtenir des réponses instantanées sans coût API ni ralentissement PC,
              démarrez l’API avec <code>VANTIQ_LLM_PROVIDER=deterministic</code>. Vous
              pouvez aussi basculer vers <code>ollama</code>, <code>openai</code> ou{" "}
              <code>anthropic</code> via une seule variable d’environnement.
            </p>
          </div>
        </div>
      </Show>

      <section class="question-section">
        <div class="section-heading question-heading">
          <div>
            <div class="eyebrow">INTERROGATION SOURCÉE DES ÉTATS FINANCIERS</div>
            <h2>Assistant Due Diligence</h2>
            <span class="section-caption">
              Chaque montant et citation est vérifié par le moteur déterministe avant affichage.
            </span>
          </div>
          <div class="qa-header-badges">
            <span class="provider-pill">
              {providerLabel(props.health?.generation_provider)}
            </span>
            <span class="grounded-pill">
              <span>✳</span> 100 % sourcé
            </span>
          </div>
        </div>

        <form class="question-form" onSubmit={(e) => props.onSubmit(e)}>
          <textarea
            value={props.question}
            onInput={(event) => props.onQuestionChange(event.currentTarget.value)}
            placeholder="Ex. Pourquoi le résultat net a-t-il augmenté en 2024 alors que la marge opérationnelle recule ?"
            rows="3"
            maxLength={2000}
            aria-label="Question financière"
            required
          />
          <div class="form-bottom">
            <div class="form-controls-left">
              <label class="lang-select">
                <span>Langue :</span>
                <select
                  aria-label="Langue de réponse"
                  value={props.responseLanguage}
                  onChange={(e) =>
                    props.onLanguageChange(
                      e.currentTarget.value as "auto" | "fr" | "en",
                    )
                  }
                >
                  <option value="auto">Auto (FR/EN)</option>
                  <option value="fr">Français</option>
                  <option value="en">English</option>
                </select>
              </label>
              <Show when={(props.health?.supported_providers ?? []).length > 0}>
                <span class="form-hint">
                  Providers supportés :{" "}
                  {(props.health?.supported_providers ?? []).join(" · ")}
                </span>
              </Show>
            </div>
            <div class="form-actions">
              <span class="char-count">{props.question.length}/2000</span>
              <button
                class="submit-button"
                type="submit"
                disabled={props.loading || !props.question.trim()}
              >
                <Show
                  when={props.loading}
                  fallback={
                    <>
                      Analyser <span>↗</span>
                    </>
                  }
                >
                  <span class="spinner light" /> Analyse…
                </Show>
              </button>
            </div>
          </div>
        </form>

        <div class="suggestions" aria-label="Exemples de questions due diligence">
          <For each={SUGGESTIONS}>
            {(suggestion) => (
              <button
                type="button"
                onClick={() => props.onQuestionChange(suggestion)}
              >
                {suggestion}
                <span>↗</span>
              </button>
            )}
          </For>
        </div>
      </section>

      <Show when={props.answer}>
        {(result) => (
          <section class="answer-panel" aria-live="polite">
            <div class="answer-header">
              <div>
                <div class="eyebrow">RÉSULTAT DE L’ANALYSE</div>
                <h2>{statusText()}</h2>
              </div>
              <span
                class="validation-badge"
                classList={{
                  blocked: result().status === "blocked",
                  abstained: result().status === "abstained",
                }}
              >
                <span />
                {result().validation_status}
              </span>
            </div>

            <div class="answer-body">
              <p class="answer-text">
                {result().answer.replaceAll("**", "") ||
                  "Les contrôles n’ont pas permis de produire une réponse exploitable."}
              </p>

              <Show when={result().semantic_review_required}>
                <div class="review-note">
                  <span>ⓘ</span> La fidélité sémantique de cette réponse doit être revue
                  par un analyste avant présentation en comité d’investissement.
                </div>
              </Show>

              <Show when={result().warnings.length > 0}>
                <div class="answer-warnings">
                  <strong>Réserves</strong>
                  <For each={result().warnings}>
                    {(warning) => <span>{warning.replaceAll("_", " ")}</span>}
                  </For>
                </div>
              </Show>

              <Show when={result().error_codes.length > 0}>
                <div class="answer-warnings">
                  <strong>Contrôles déclenchés</strong>
                  <For each={result().error_codes}>
                    {(code) => <span>{code.replaceAll("_", " ")}</span>}
                  </For>
                </div>
              </Show>
            </div>

            <Show when={result().citations.length > 0}>
              <div class="sources-block" id="sources">
                <div class="sources-heading">
                  <span class="source-heading-icon">⌕</span>
                  <div>
                    <strong>Sources et preuves vérifiées</strong>
                    <span>
                      {result().citations.length} référence
                      {result().citations.length === 1 ? "" : "s"} ·{" "}
                      {result().question_language.toUpperCase()} →{" "}
                      {result().response_language.toUpperCase()}
                    </span>
                  </div>
                </div>
                <div class="source-list">
                  <For each={result().citations}>
                    {(citation) => {
                      const evidence = () =>
                        evidenceByCitation().get(citation.citation_id);
                      return (
                        <article class="source-card">
                          <div class="source-marker">{citation.marker}</div>
                          <div class="source-content">
                            <div class="source-title">{citation.display_text}</div>
                            <div class="source-meta">
                              <span>
                                {citation.evidence_kind.replaceAll("_", " ")}
                              </span>
                              <span>{citation.language.toUpperCase()}</span>
                              <Show when={citation.extraction_method}>
                                <span>
                                  {citation.extraction_method.replaceAll("_", " ")}
                                </span>
                              </Show>
                            </div>
                            <Show when={evidence()}>
                              {(item) => <blockquote>{item().excerpt}</blockquote>}
                            </Show>
                            <div class="source-status">
                              Statut épistémique :{" "}
                              {evidence()?.epistemic_status ?? "non précisé"} ·{" "}
                              {evidence()?.verification_status ??
                                "vérification non précisée"}
                            </div>
                          </div>
                        </article>
                      );
                    }}
                  </For>
                </div>
              </div>
            </Show>
          </section>
        )}
      </Show>
    </div>
  );
}
