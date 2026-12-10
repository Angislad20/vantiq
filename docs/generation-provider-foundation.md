# VANTIQ — Phase 5.1 : fondation de génération et providers

**Date :** 2026-12-09  
**Statut : `VALIDATED_WITH_LIMITATIONS`**  
**Périmètre :** contrats, abstraction provider, registre, FakeProvider déterministe, validation mécanique et abstention sans provider. Aucun provider réel, SDK, appel réseau ou dépense.

## 1. Résumé

Le package isolé `financial_generation/` ajoute des contrats immuables liés aux vocabularies QA existants, un protocole fournisseur extensible, un registre explicite, un FakeProvider local et un orchestrateur minimal. Les modules QA, Financial Engine, retrieval et multilingue existants n’ont pas été modifiés.

Le flux préserve le statut d’answerability fourni. `not_answerable` retourne un message déterministe en français ou en anglais et les IDs des lacunes, sans consulter le registre et sans invoquer de provider. Les deux statuts répondables peuvent passer par le provider configuré; la réponse est contrôlée mécaniquement avant d’être exposée.

## 2. Audit préalable et contrats réutilisés

L’inspection a confirmé les interfaces suivantes :

- `FinancialQAOrchestrator.process_question()` retourne un `EvidencePackage` et décide déjà `fully_answerable`, `partially_answerable` ou `not_answerable`.
- `EvidencePackage` regroupe intention, plan de routage, observations, métriques, passages, constats, langues, contradictions, lacunes et références sources.
- Les identifiants et statuts sont déjà définis dans `financial_qa/evidence_models.py`; le package de génération les importe au lieu de créer des vocabulaires concurrents.
- `DualIndexRetriever` et `EvidenceBuilder` distinguent les passages `primary_document` des constats `analytical_finding`; ils restent inchangés.
- Le Financial Engine produit les métriques déterministes consommées par Financial QA; la couche génération n’importe ni ne recalcule de formule.
- `MultilingualQAResult` distingue la langue de la question, la langue de réponse et les langues des preuves. Le nouveau `FinancialContext` distingue aussi les langues des documents.
- `requirements.txt` ne contient pas de SDK LLM. Aucun changement de dépendance n’a été fait.

Le test de compatibilité construit un contexte à partir des valeurs et catégories d’un `EvidencePackage` réel, sans changer son contrat ni ses données. Il n’y a pas encore de Context Builder complet : la sélection et la projection des preuves vers le contexte de génération restent à la Phase 5.2.

## 3. Fichiers créés

### Package `financial_generation/`

| Fichier | Responsabilité |
|---|---|
| `__init__.py` | Exports publics ciblés des contrats et composants Phase 5.1. |
| `contracts.py` | `FinancialContext`, `EvidenceReference`, `EvidenceLanguage`, `DocumentLanguage`, `FinancialValueReference`, `AllowedNumericLiteral`, `GeneratedClaim`, `GenerationDraft`, `ProviderConfig`, `ProviderRequest` et `ProviderResponse`. |
| `provider.py` | Protocole structural `BaseLLMProvider` et exception `ProviderCallError` normalisée. |
| `registry.py` | Registre d’instance, enregistrement, résolution et erreurs explicites pour IDs dupliqués/inconnus. Aucun provider implicite. |
| `fake_provider.py` | Brouillons préconfigurés par ID de requête, réponses répétables, simulation d’erreurs et compteur d’appels sans stockage des prompts ou extraits entrants. |
| `validation.py` | Contrôles mécaniques d’IDs, de métriques, de langues, de statuts, de références de valeurs et de nombres libres. |
| `orchestrator.py` | Dispatcher minimal, conservation du statut QA, abstention sans provider et rejet des réponses dont l’identité, le modèle ou le brouillon sont invalides. |
| `audit.py` | Enregistrement et logging des seules métadonnées techniques prévues. |
| `tests/__init__.py`, `tests/test_generation_foundation.py` | Tests des contrats, du FakeProvider, du registre, de la validation, de l’abstention, de la compatibilité QA, de l’isolation des instructions et de la confidentialité des logs. |

### Documentation

- `docs/generation-provider-foundation.md` — ce rapport.

Aucun fichier Python existant, README, PDF, CSV, JSONL, sortie financière ou rapport historique n’a été modifié par cette implémentation.

## 4. Contrats et responsabilités

### Contexte et langues

`FinancialContext` porte l’ID de requête, la question originale, le type de question et le statut d’answerability. Il garde distincts :

- `question_language`;
- `document_languages`;
- la langue de chaque preuve (`evidence_languages` et `EvidenceReference.language`);
- `response_language` (`fr` ou `en`).

Il contient une liste explicite de preuves autorisées, de références métriques, de jetons de valeurs financières, de nombres non financiers autorisés, d’IDs de lacunes et d’IDs de contradictions. Les extraits sont obligatoirement marqués `untrusted_content=True`.

### Claims et valeurs

Les types autorisés sont `published_fact`, `calculated_metric`, `analytical_finding`, `interpretation`, `hypothesis` et `limitation`. Une claim exige un identifiant et au moins une preuve. Une claim `calculated_metric` doit désigner une métrique de la liste autorisée.

Les montants, pourcentages, valeurs par action et autres valeurs financières sont transmis par `FinancialValueReference`, avec ID de preuve, valeur exacte, unité/devise et, le cas échéant, valeur originale. La sortie doit utiliser des jetons `[[VALUE:<value_ref>]]`; les nombres libres non explicitement autorisés sont rejetés. Les années, pages et quantités non financières peuvent être déclarées séparément dans `AllowedNumericLiteral`, ce qui évite d’interdire naïvement tous les chiffres.

`GenerationDraft` ne comporte pas de champ de citation libre. Les IDs de preuves sont contrôlés contre le contexte; le renderer qui produira les citations finales et les métadonnées de page/document reste à implémenter plus tard.

## 5. Provider et FakeProvider

`BaseLLMProvider` est un `Protocol` Python indépendant du fournisseur. Le registre peut accepter ultérieurement une implémentation API, locale via Ollama ou autre, sans en intégrer aucune aujourd’hui.

`ProviderConfig` contient l’ID provider, l’ID modèle, la température, le nombre maximum de tokens sortants, le timeout, le nombre maximum de retries et la version du contrat. Aucun secret n’y figure. Le retry est fixé à zéro par défaut et le FakeProvider n’effectue aucun retry.

`ProviderRequest` conserve les instructions système dans un champ distinct du `FinancialContext`, où se trouvent les éléments documentaires non fiables. Cette séparation est un contrat de données : elle ne prétend pas encore neutraliser une prompt injection dans un appel réel. Aucun prompt spécialisé ni sérialiseur destiné à un API n’est inclus.

`FakeProvider` répond à partir d’un brouillon configuré ou lève une erreur technique simulée. Il n’importe aucune bibliothèque réseau, n’ouvre pas de socket et conserve seulement les IDs de requêtes dans son compteur d’appels. Le registre ne l’instancie pas automatiquement.

## 6. Validation, answerability et journalisation

La validation automatise uniquement les contrôles structurels :

- ID de preuve, métrique, valeur, lacune et contradiction autorisé;
- langue de sortie conforme à la préférence;
- statut QA conservé par l’orchestrateur, absent du brouillon généré;
- montant financier mentionné uniquement par un jeton autorisé, relié à une preuve référencée par la claim;
- années, pages et quantités admises uniquement lorsqu’elles sont présentes dans la liste de nombres non financiers;
- `published_fact` et `calculated_metric` ne peuvent être soutenus que par des preuves `confirmed`;
- aucune génération provider pour `not_answerable`;
- IDs de citation et métadonnées de source ne sont pas acceptés comme citations finales du modèle.

Ces contrôles ne prouvent pas qu’une paraphrase est sémantiquement impliquée par une preuve. La fidélité de l’interprétation nécessitera un benchmark et une revue analyste dans une phase ultérieure.

Le logger n’émet que l’ID de requête, provider, modèle, statut, durée, version de contrat, langue, catégorie et answerability. Il n’enregistre ni instructions, ni questions, ni réponses, ni passages, ni valeurs financières.

Pour `not_answerable`, l’orchestrateur renvoie un message fixe localisé en français ou anglais et les IDs des lacunes. Il n’ajoute pas de raison libre susceptible d’être dans une autre langue; la présentation détaillée des lacunes avec citations dépendra du renderer futur.

## 7. Tests

Tests ciblés exécutés :

```bash
.venv/bin/python -m pytest financial_generation/tests -q
# 34 passed

.venv/bin/ruff check financial_generation
# All checks passed
```

Suite complète active hors archive et lint du dépôt exécutés :

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_ADDOPTS='-p no:cacheprovider' \
  .venv/bin/python -m pytest --ignore=archive -q
# 83 passed in 27.22s

.venv/bin/ruff check document_intelligence financial_qa financial_engine \
  multilingual_v1 scripts tests financial_generation
# All checks passed
```

Les 83 tests correspondent aux 49 tests historiques et 34 nouveaux tests de génération. La suite n’a rapporté ni échec ni test ignoré; `archive/` est exclu comme dans la commande de non-régression. Les tests ajoutés couvrent notamment l’immuabilité, les types de claims, la sélection provider, les réponses et erreurs simulées, l’abstention FR/EN sans appel, les deux statuts répondables, les langues distinctes, la séparation instructions/preuves, les tentatives d’injection, les valeurs protégées, les IDs non autorisés, la journalisation sans contenu sensible, la compatibilité `EvidencePackage` et le FakeProvider avec les sockets bloqués.

## 8. Dépendances, sécurité et confidentialité

- **Dépendance ajoutée : aucune.** `requirements.txt` est inchangé.
- **SDK LLM : aucun.** Aucun module OpenAI, Anthropic ou Ollama n’a été ajouté.
- **Réseau et coûts :** aucun appel réseau ni API payante; aucun abonnement ni secret configuré.
- **Données :** aucun document ou jeu financier privé ajouté; aucun fichier historique modifié.
- **Journalisation :** les tests vérifient que texte sentinelle de prompt/preuve n’apparaît ni dans le log ni dans l’événement structuré.
- **Prompt injection :** le contrat distingue instructions et preuve non fiable; le FakeProvider ne traite pas l’extrait comme des instructions. Une résistance d’un vrai modèle n’est pas testée à cette phase.

## 9. Limites et écarts

1. `FinancialContext` est un contrat, pas encore le Context Builder qui sélectionnera et réduira les preuves d’un `EvidencePackage` réel.
2. Il n’y a ni gestionnaire de prompts, ni traduction, ni renderer de citations, ni réponse utilisateur finale formatée.
3. La validation prouve la cohérence des références et valeurs au niveau structurel, pas le lien sémantique d’une interprétation avec son passage.
4. Les tests construisent les valeurs de contexte explicitement; aucun builder ne rapproche encore `FinancialValueReference.exact_value` des champs autoritatifs d’une `ObservationEvidence` ou d’un `MetricEvidence`. Cette association devra être exclusivement faite et testée par le Context Builder Phase 5.2.
5. Le FakeProvider ne mesure ni qualité, ni latence, ni coût d’un modèle réel.
6. L’orchestrateur ne tente pas de retry; `max_retries` est un champ contractuel futur avec valeur par défaut zéro.
7. L’isolation multi-entreprises et les garanties de confidentialité d’un fournisseur externe ne sont pas implémentées; aucun appel externe n’est possible via le package livré.
8. Aucun changement au classifier ou aux règles métier n’a été fait. Les limites de couverture anglaise Phase 4.5 demeurent.

Pas d’écart bloquant à la spécification de Phase 5.1. Le périmètre a volontairement laissé le Context Builder complet, les prompts, les citations finales et les providers réels aux phases ultérieures.

## 10. Recommandation pour la Phase 5.2

Construire le Context Builder depuis `MultilingualQAResult` et `EvidencePackage`, sans modifier leurs contrats. Il devra appliquer une liste d’autorisation de preuves, conserver les statuts/source/langue, projeter valeurs chiffrées en jetons, préserver les contradictions/lacunes et imposer un budget de taille déterministe.

Ensuite, définir les prompts versionnés FR/EN sur une petite fixture synthétique/publique et établir le jeu de référence. Garder le provider limité au FakeProvider pendant l’implémentation du builder et du renderer; aucune API réelle ne devrait être branchée avant validation indépendante des contrôles de sortie et des exigences de confidentialité.

## Verdict

**`VALIDATED_WITH_LIMITATIONS`** — les contrats, le registre, l’abstention et le FakeProvider sont couverts par 34 tests; les 49 tests existants passent aussi, et Ruff passe sur les packages concernés. La fondation est utilisable sans service externe. La qualité sémantique, l’efficacité anti-injection avec un vrai modèle, les prompts, le Context Builder et les citations finales ne sont pas encore validés, conformément au périmètre de Phase 5.1.
