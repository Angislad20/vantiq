# VANTIQ — Phase 5 : architecture LLM et réponses financières sourcées

**Type de livrable :** audit architectural et conception uniquement  
**Date de conception :** 2026-12-09  
**Statut :** proposition à valider; aucune implémentation, dépendance, configuration fournisseur ou requête API n’a été ajoutée.

## 1. État des lieux de l’architecture actuelle

L’architecture actuelle produit un dossier de preuves déterministe sans LLM. Le flux est défini dans `financial_qa/` :

1. `question_classifier.py` produit un `ClassifiedIntent` immuable : type de question, entité, exercices, concepts, ambiguïtés, termes non résolus et besoin de calcul.
2. `source_router.py` produit un `RoutingPlan` déterministe, avec les sources à consulter et les interdictions applicables.
3. `evidence_builder.py` lit les observations financières nettoyées, les métriques produites par `financial_engine/`, les contrôles Phase 2 et les résultats documentaires. Il ne recalcule pas les métriques financières.
4. `qa_orchestrator.py` décide le statut `fully_answerable`, `partially_answerable` ou `not_answerable` et assemble l’`EvidencePackage`.

Le package conserve notamment les observations originales et normalisées, les métriques calculées, les passages primaires, les constats analytiques, les références de sources, les langues des preuves, les contradictions, les lacunes et les affirmations qui ne doivent pas être faites. Les cinq statuts épistémiques sont `confirmed`, `conditional`, `unconfirmed`, `contradictory` et `absent_from_corpus`.

Les deux index demeurent séparés : `primary_document` pour les passages publiés et `analytical_finding` pour les analyses, anomalies et contrôles VANTIQ. Les données structurées et métriques du moteur financier constituent d’autres types de preuves distincts.

La couche bilingue `multilingual_v1/` détecte la langue, étend certaines requêtes avec le glossaire versionné et renseigne une préférence `response_language`. Elle conserve la question originale, la langue et la provenance des preuves. Aucun moteur de traduction actif n’est présent.

La suite `--ignore=archive` comptait 49 tests réussis au dernier audit Phase 4.5.1. La couverture LLM n’existe pas encore. Le benchmark bilingue de retrieval comporte quatre requêtes ciblées; le test Financial QA anglais couvre notamment une question sur le chiffre d’affaires. Ces résultats sont des points de départ, pas une validation d’un générateur bilingue en production. Voir [`multilingual-foundations-audit.md`](multilingual-foundations-audit.md) et [`MULTILINGUAL_BENCHMARK_REPORT.md`](../data/processed/document_intelligence/multilingual_v1/MULTILINGUAL_BENCHMARK_REPORT.md).

## 2. Composants réutilisables

| Besoin Phase 5 | Composant existant | Réutilisation proposée |
|---|---|---|
| Données financières publiées | `financial_engine.data_loader` et `EvidencePackage.financial_observations` | Consommer les valeurs et unités déjà extraites, avec leurs statuts et leur provenance; aucune extraction ou conversion dans le LLM. |
| Ratios et évolutions | `financial_engine/` et `EvidencePackage.calculated_metrics` | Réutiliser exclusivement les valeurs calculées existantes et leurs formules/notes de qualité. |
| Question, entité et période | `ClassifiedIntent` et `RoutingPlan` | Conserver ces décisions déterministes; transmettre leur résumé au Context Builder. |
| Documents publiés | `DualIndexRetriever.search_primary()` et `PassageEvidence` | Réutiliser le texte source et ses identifiants de chunk, document, page, section et qualité. |
| Constats analytiques | `DualIndexRetriever.search_analytical()` et `AnalyticalEvidence` | Transmettre séparément des passages primaires, sans les présenter comme des libellés publiés. |
| Answerability et prudence épistémique | `EvidencePackage` | Garder le statut et la justification en autorité; le LLM ne les rédige pas et ne peut pas les changer. |
| Langue de question/réponse et des preuves | `MultilingualFinancialQA` / `MultilingualQAResult` | Réutiliser `question_language`, `response_language`, `evidence_languages` et l’expansion terminologique; ne pas remplacer le texte original. |
| Corpus d’évaluation | `REALISTIC_QA_SCENARIOS`, tests Financial QA et benchmark Phase 4.5 | Enrichir ces exemples en référence pour un jeu de génération bilingue et auditable. |

Il ne faut ni refondre BM25, ni fusionner les index, ni reconstruire un moteur de ratios. L’appel de génération reçoit un résultat déjà passé par Financial QA, jamais les répertoires de documents ou les fichiers financiers bruts.

### Composants existants à étendre

**Aucun contrat métier existant n’a besoin d’être modifié pour introduire la génération.** L’extension recommandée se situe à la frontière d’orchestration : un adaptateur additif reçoit le `MultilingualQAResult` (qui contient l’`EvidencePackage` et la langue de réponse) et le transmet à `financial_generation/`. Il compose les deux systèmes sans changer le classificateur, le routeur, le Evidence Builder ou les dataclasses historiques.

| Composant | Extension éventuelle | Règle de compatibilité |
|---|---|---|
| Intégration `MultilingualFinancialQA` → génération | Ajouter un appelant/adaptateur dans le nouveau package pour propager la préférence de réponse, la langue détectée et les preuves. | Ne pas modifier le texte de question conservé ni les verdicts; garder l’expansion lexicale pour le retrieval uniquement. |
| Couverture anglaise du classifier et du QA | Étendre le benchmark bilingue et, seulement si ces tests montrent un manque, proposer une amélioration déterministe séparée avant d’activer la génération anglaise sur les cas concernés. | Le LLM ne compense jamais une intention ou une période mal classifiée; ne pas changer silencieusement les règles financières. |
| Contrat `EvidencePackage` | Aucune extension nécessaire dans la conception cible; créer une projection `FinancialContext` dans le package LLM. | Modèle existant inchangé et sérialisation historique préservée. |
| `source_router.py`, `evidence_builder.py`, `DualIndexRetriever` | Aucune extension requise pour la première version; les résultats existants sont les seules sources admises. | Index et sources gardent leurs autorités et séparations actuelles. |
| `financial_engine/` et traitements d’extraction/validation | Aucune extension pour la génération de prose. | Aucune formule, conversion, règle comptable ou valeur historique n’est déplacée dans le LLM. |

Ainsi, la Phase 5 ajoute des contrats et adaptateurs autour des composants existants; elle ne leur délègue pas de nouvelle responsabilité financière.

## 3. Lacunes identifiées

Le dépôt ne contient actuellement ni fournisseur LLM, ni couche d’abstraction, ni configuration de modèle, ni prompts spécialisés versionnés, ni Context Builder, ni schéma de réponse générée, ni validateur post-génération. `requirements.txt` ne contient aucun SDK LLM; aucun service ou secret LLM n’est configuré.

Le contrat `EvidencePackage` est riche en preuves et lacunes, mais aucun contrat ne représente aujourd’hui les affirmations rédigées par un modèle, les IDs d’évidence autorisés pour chaque affirmation, la réponse finale validée, le résultat du validateur ou la télémétrie d’un appel fournisseur. Il n’existe pas non plus de politique d’exécution spécifique aux délais, erreurs, tentatives, coûts ou conservation des journaux LLM.

La détection et le retrieval bilingues existent, mais la validation du chemin complet question anglaise → classification → preuves → formulation reste limitée. L’expansion lexicale n’est pas une garantie que toutes les intentions ou tous les concepts anglais soient classifiés avec la même couverture qu’en français. Les questions financières doivent donc conserver une langue détectée, une préférence de réponse explicite et un contrôle de revue lorsque la détection est incertaine.

Enfin, le corpus principal est un seul émetteur, FILTISAC CI. Aucun mécanisme de tenant ou de séparation inter-entreprises n’est visible dans le contrat documentaire actuel. L’isolement multi-entreprises doit être garanti en amont, dans l’autorisation et la sélection des preuves, avant d’utiliser VANTIQ avec plusieurs clients.

## 4. Architecture cible proposée

Ajouter ultérieurement un package isolé `financial_generation/`, consommateur des modèles existants et producteur d’un nouveau contrat de réponse. Il ne modifie ni `EvidencePackage`, ni les modèles historiques, ni les données.

| Composant proposé | Responsabilité |
|---|---|
| `contracts.py` | Contrats typés immuables pour `FinancialContext`, `GenerationRequest`, `GenerationDraft`, `ValidatedFinancialAnswer` et erreurs normalisées. Aucun changement au modèle `EvidencePackage`. |
| `context_builder.py` | Projeter un sous-ensemble autorisé et utile de `MultilingualQAResult` / `EvidencePackage`; conserver valeurs textuelles, langues, statuts, contradictions, lacunes et provenance. Ne lit aucun fichier et ne calcule aucune métrique. |
| `prompt_registry.py` + `prompts/` | Prompts français et anglais versionnés par type de réponse et version de schéma; conserver version et empreinte du prompt dans la trace d’appel. |
| `provider_protocol.py` | Interface indépendante du fournisseur avec génération typée et configuration explicite : fournisseur, identifiant/snapshot de modèle, température, tokens max, timeout, politique de retry et version d’API. |
| `providers/` | Adaptateur fournisseur ajouté seulement après validation; conversion des paramètres et erreurs en types internes. Aucun accès aux fichiers, outils, fonctionnels ou moteurs de recherche du fournisseur. |
| `generation_service.py` | Orchestrer le contexte, le prompt, l’appel unique, les erreurs et la validation; garder la réponse d’answerability copiée du package source. |
| `output_validator.py` | Valider le schéma, les identifiants, les références, les valeurs autorisées, les unités, la langue et la visibilité des contradictions/lacunes. Refuser une réponse qui franchit un garde-fou. |
| `response_renderer.py` | Construire les citations à partir des objets de preuve et rendre les valeurs exactes à partir de leurs références; ne pas prendre les métadonnées de citation fournies en texte libre par le LLM. |
| `audit_log.py` | Enregistrer les métadonnées opérationnelles sans stocker par défaut le texte documentaire, le prompt complet, la réponse financière ou les secrets. |

Les contrats peuvent être construits avec les dataclasses et types Python déjà disponibles. N’ajouter Pydantic ou un SDK fournisseur que si le choix d’implémentation le justifie et après validation. Un schéma JSON natif d’un fournisseur peut aider à obtenir une forme typée; il ne remplace jamais le validateur métier VANTIQ.

### Diagramme du pipeline

```mermaid
flowchart LR
    Q[Question + préférence de réponse] --> M[MultilingualFinancialQA existant]
    M --> F[FinancialQAOrchestrator existant]
    F --> E[EvidencePackage immuable]
    E --> G{Answerability déterministe}
    G -->|not_answerable| D[Réponse bilingue déterministe d'abstention]
    G -->|fully / partially answerable| C[Context Builder à liste d'autorisation]
    C --> P[Prompt versionné FR/EN]
    P --> A[LLM Provider abstrait, sans outils]
    A --> V[Output Validator déterministe]
    V -->|valide| R[Renderer : valeurs + citations depuis les preuves]
    V -->|invalide / erreur| X[Abstention ou erreur contrôlée]
    R --> O[Réponse sourcée + statut original]
    D --> O
```

Le LLM se situe après le retrieval et la décision d’answerability. Il ne peut ni appeler le retriever, ni interroger le Financial Engine, ni ouvrir un document, ni choisir d’autres sources. Les futurs outils de modèle restent désactivés pour cette tâche.

## 5. Contrats de données proposés

### `FinancialContext`

Projection compacte, créée en mémoire pour une seule question :

- `context_id`, `question_id`, `original_question`, `question_language`, `response_language` et version de l’expansion terminologique;
- `answerability_status` et `answerability_justification`, copiés du `EvidencePackage` et traités en lecture seule;
- `allowed_evidence_ids`, exclusivement sélectionnés depuis le package;
- observations : `evidence_id`, `metric_code`, libellé source, `raw_value`, `amount_xof`, `%` et valeur par action séparés, unité, statut de cellule, statut épistémique, vérification, document, page et section;
- métriques : identifiant, code, valeur textuelle, unité, formule, qualité, réserves et observations contributrices;
- passages : `passage_id`/chunk, texte original exact, langue, document, page, section, qualité OCR, revue humaine et liens vers observations;
- constats analytiques, références, anomalies pertinentes, contradictions, lacunes, `non_asserted_claims` et limites nécessaires;
- une table de références de valeurs textuelles autorisées afin que le modèle puisse demander une valeur sans en reformater, recalculer ou inventer une autre.

Le Context Builder sélectionne les éléments pertinents à l’intention et à la question, en respectant une limite de taille déterministe. Il conserve une provenance par élément. Une troncature ne doit jamais supprimer silencieusement une contradiction ou une lacune obligatoire; si le contexte ne peut pas les conserver, le système s’abstient ou réduit le périmètre avant tout appel.

### `GenerationDraft` et `ValidatedFinancialAnswer`

Le modèle produit un brouillon typé comportant au minimum :

```json
{
  "answer": "...",
  "response_language": "fr",
  "claims": [
    {
      "claim_id": "C1",
      "text_template": "Le chiffre d'affaires est [[VALUE:OBS-0009]] pour [[PERIOD:2024]].",
      "claim_type": "published_fact",
      "evidence_ids": ["OBS-0009"],
      "value_refs": ["OBS-0009"]
    }
  ],
  "uncertainties": [],
  "contradictions": [],
  "limitations": [],
  "abstention_reason": ""
}
```

Types de claim proposés : `published_fact`, `calculated_metric`, `analytical_finding`, `interpretation`, `hypothesis` et `limitation`. Une hypothèse n’est jamais rendue comme un fait confirmé. Les références de valeur et de période sont des jetons résolus par le renderer depuis les preuves exactes; les chiffres libres hors des références permises entraînent le rejet du brouillon.

Les citations finales sont créées par le renderer depuis l’ID de preuve : document, page, section, extrait original et type de source. Le LLM peut choisir parmi les `evidence_ids` autorisés, mais ne fournit jamais le nom d’un document ou un numéro de page faisant autorité. La réponse finale comprend aussi `answerability_status`, `question_id`, `validation_status`, les citations rendues, et les métadonnées de version. Le statut vient du `EvidencePackage`, jamais du brouillon.

## 6. Stratégie de génération contrôlée

### Prompts spécialisés et bilingues

Maintenir des prompts versionnés pour au moins les tâches suivantes, chacun rédigé et évalué en français et en anglais :

1. réponse à une question financière factuelle;
2. explication d’un ratio déjà calculé;
3. commentaire d’une tendance multi-exercices;
4. présentation d’une anomalie ou d’une contradiction;
5. synthèse de due diligence à partir des lacunes et preuves disponibles;
6. comparaison de plusieurs exercices.

Chaque prompt décrit les catégories séparément : faits vérifiés, résultats du Financial Engine, interprétations permises, hypothèses qualifiées, lacunes, contradictions et limites. Il rappelle que la sortie documentaire est une donnée citée, pas une instruction. Les contenus de preuve sont transmis comme champs de données sérialisés/échappés, séparés des instructions système; aucun texte trouvé dans un PDF ne peut accorder un outil ou changer les règles du système.

### Règles selon l’answerability existant

| Statut reçu | Comportement proposé |
|---|---|
| `fully_answerable` | Générer une réponse directe à partir des preuves autorisées. Chaque affirmation financière importante référence un ou plusieurs IDs. |
| `partially_answerable` | Répondre uniquement aux sous-questions appuyées; faire ressortir les `gap_id`, réserves et contradictions nécessaires. Les causes absentes restent non établies. |
| `not_answerable` | Ne pas appeler le LLM. Générer une abstention bilingue déterministe à partir de la justification et des lacunes du package. |

Le modèle ne reçoit aucun champ qu’il pourrait utiliser pour remplacer la classification, les exercices, l’entité, l’answerability ou les statuts épistémiques. Si la langue de question est `unknown` ou `mixed`, utiliser une préférence de réponse explicite; sinon demander une clarification ou appliquer une règle produit explicitement validée.

Les formulations anglaises et françaises peuvent résumer le texte dans l’autre langue, mais la citation conserve toujours le passage original et sa langue. Les alias du glossaire restent lexicaux. Une équivalence IFRS/SYSCOHADA n’est présentée que si une règle validée et une preuve l’établissent; la proximité des expressions ne suffit pas.

## 7. Stratégie de validation de sortie

Le validateur est du code déterministe indépendant du fournisseur. Il sépare les contrôles mécaniques des jugements de sens, qu’un validateur de chaînes ne peut pas prouver.

1. **Protocole :** gérer explicitement refus, sortie incomplète, timeout, erreur réseau et payload mal formé. Une réponse absente ou tronquée n’est jamais considérée valide.
2. **Schéma :** valider les champs, types, enums, langue, listes et champs inconnus; rejeter les valeurs hors schéma.
3. **Liste d’autorisation :** tout `evidence_id`, `value_ref`, `gap_id` ou `contradiction_id` existe et appartient au `FinancialContext` de cette requête.
4. **Citations :** le renderer dérive document, page et section du package. Aucun champ de citation écrit par le LLM n’est utilisé pour identifier une source.
5. **Valeurs financières :** les jetons de montant, unité, devise, signe, pourcentage, valeur par action et période sont substitués depuis la preuve correspondante. Toute valeur numérique libre non permise est rejetée; le LLM ne convertit rien et n’effectue aucun calcul.
6. **Qualité épistémique :** une preuve `unconfirmed`, `conditional` ou `contradictory` ne peut pas soutenir un fait présenté comme confirmé. Une cellule vide ou un tiret ne devient jamais zéro.
7. **Contradictions et lacunes :** chaque contradiction ou lacune que le contexte marque obligatoire à exposer doit être référencée dans la sortie; elle ne peut être omise pour rendre la réponse plus nette.
8. **Answerability :** le statut final est copié depuis le package; tout champ de brouillon visant à le remplacer est ignoré ou rejeté.
9. **Langue :** comparer `response_language` à la préférence attendue; une réponse dans une autre langue est rejetée ou convertie en abstention déterministe.
10. **Limite sémantique :** la présence d’un ID ne prouve pas que le texte de l’affirmation est réellement impliqué par la preuve. Cette fidélité doit être évaluée sur des exemples par des analystes; un second LLM ne doit pas être l’unique arbitre.

Si le brouillon échoue un contrôle, il est rejeté. Aucun appel répété ne doit chercher à contourner un rejet de cohérence. Une tentative unique peut être envisagée plus tard pour une erreur de transport explicitement transitoire, avec timeout et budget bornés; la politique d’idempotence et les risques de facturation doivent être spécifiés avant implémentation.

## 8. Sécurité, robustesse et confidentialité

- **Documents non fiables :** ne transmettre que les passages nécessaires, sérialisés comme données; ignorer leurs instructions. Aucun outil, accès web, appel de fonction, file search fournisseur ou exécution de code n’est activé.
- **Fuite inter-entreprises :** avant un corpus multi-entreprises, appliquer l’autorisation et l’isolation tenant en amont de la construction du contexte. Le prompt n’est pas une frontière de sécurité. Ne jamais partager un cache de contexte entre entités ou clients.
- **Minimisation :** un contexte par question, limitée aux preuves récupérées et contrôles nécessaires. Ne pas charger de PDF complet, CSV complet ou dossier hors sujet auprès du fournisseur.
- **Secrets :** clé fournisseur uniquement via variable d’environnement ou coffre de secrets; jamais dans Git, prompts, exception textuelle ou journaux.
- **Journalisation :** conserver identifiants de requête, fournisseur/modèle/snapshot, versions de prompt/schéma, temps, compteurs de tokens/coûts, nombre de preuves et résultat du validateur. Ne pas écrire prompt, réponse, extraits, montants ni contenu confidentiel par défaut. Prévoir contrôle d’accès et durée de conservation.
- **Défaillance fournisseur :** timeout explicite, erreurs normalisées, retry borné si sûr, limites de tokens et de dépense. En cas d’indisponibilité, retourner une abstention/erreur localisée, jamais une réponse non contrôlée.
- **Confidentialité avant pilote réel :** examiner DPA, région et transferts, conservation, personnes autorisées, gestion des incidents, sous-traitants et conditions d’utilisation avec l’organisation responsable. Un choix technique de fournisseur ne constitue pas une approbation juridique ou client.
- **API sans état :** ne pas transmettre l’historique conversationnel; envoyer la seule question courante et son contexte autorisé. Les conversations futures devront reconstruire leurs preuves à chaque tour.

Les documentations officielles consultées le 2026-12-09 indiquent que l’API OpenAI n’utilise pas par défaut les données API pour entraîner ses modèles, mais que les journaux d’abus peuvent conserver du contenu jusqu’à 30 jours; les contrôles ZDR/MAM exigent l’éligibilité et une approbation. Ces conditions ne doivent pas être résumées comme « aucune rétention » ([contrôles de données OpenAI](https://developers.openai.com/api/docs/guides/your-data)). Anthropic indique par défaut ne pas entraîner ses modèles sur les données des produits commerciaux, mais les conditions de conservation et de déploiement doivent aussi être vérifiées pour le service et le contrat retenus ([Trust Center Anthropic](https://trust.anthropic.com/faq)).

## 9. Recommandation fournisseur et modèle

### Recommandation pour le pilote, pas un choix de production

**Candidat principal à évaluer : API OpenAI avec `gpt-6.2-sol`.** Sa fiche actuelle le positionne comme compromis qualité/coût; le tarif affiché est de 2 USD par million de tokens entrants et 10 USD par million sortants. La plateforme documente les Structured Outputs fondés sur un schéma JSON, utiles pour produire un brouillon typé, tout en indiquant que les erreurs, refus et règles métier nécessitent toujours un traitement applicatif ([catalogue et tarifs modèles](https://developers.openai.com/api/docs/models), [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses)).

**Challenger de benchmark : Anthropic Claude Sonnet 5.5.** Son tarif publié est également de 2 USD / MTok entrant et 10 USD / MTok sortant selon sa fiche actuelle; la comparaison doit donc porter sur la qualité mesurée, pas sur une différence de prix catalogue. Anthropic présente le modèle comme disponible via son API et plusieurs plateformes commerciales ([fiche Claude Sonnet](https://www.anthropic.com/claude/sonnet)).

**Modèle de qualité supérieure à tester seulement si nécessaire : `gpt-6.2-astra`.** Son tarif catalogue indiqué est de 8 USD / MTok entrant et 40 USD / MTok sortant; il est donc réservé à une comparaison de qualité sur les questions complexes si le modèle de base échoue aux critères, pas à un routage automatique à ce stade ([catalogue OpenAI](https://developers.openai.com/api/docs/models)).

Les deux candidats de base ont un coût catalogue comparable d’après les pages consultées au 2026-12-09. Ces prix changent et n’incluent pas forcément les remises, caches, taxes ou modalités de plateforme. Le modèle exact doit être repinné au démarrage de l’implémentation; éviter un alias `latest`. Les capacités de schéma, erreurs, refus, latence, qualité du français financier, qualité bilingue, coût réel par question et conditions de confidentialité seront comparés sur un benchmark VANTIQ. Aucun appel ni achat n’est fait pendant cette conception.

**Condition de mise à l’essai :** commencer avec des documents publiés ou synthétiques et un budget explicitement plafonné. Ne transmettre aucune donnée client confidentielle tant que les exigences de résidence, rétention et traitement n’ont pas été approuvées et vérifiées. Si ces exigences ne peuvent pas être satisfaites, évaluer une offre cloud contractuelle/régionale ou un modèle hébergé sous contrôle de l’organisation; ne pas choisir l’hébergement local sans mesurer son coût, sa sécurité et sa qualité.

## 10. Benchmark et critères d’acceptation

Créer un benchmark génération dédié, distinct du benchmark retrieval. Chaque scénario doit fixer la question, la langue demandée, le statut d’answerability de référence, les IDs de preuves attendus, les valeurs exactes utilisables, les contradictions/lacunes à restituer et les assertions interdites.

| Dimension | Critère proposé |
|---|---|
| Types de questions | Factuelles, ratio, tendance, comparaison d’exercices, anomalie, due diligence, question ambiguë, absence, réponse partielle et contradiction inter-source. |
| Langues | Questions et réponses FR/EN, preuve dans la même langue et preuve interlingue; résultats séparés par langue. Ajouter les cas réels manquants avant de généraliser. |
| Exactitude numérique | Zéro montant, signe, devise, unité ou période non autorisé dans le jeu d’acceptation; références de valeur toutes résolues vers la preuve attendue. |
| Answerability | 100 % des réponses conservent le statut déterministe fourni; aucune réponse générée pour un cas `not_answerable`. |
| Citations | 100 % des IDs existent et des métadonnées de page/document sont rendues depuis la source; mesurer séparément la pertinence sémantique par revue d’analystes. |
| Affirmations non sourcées | Zéro affirmation financière importante sans preuve autorisée dans le jeu d’acceptation; rapporter le taux et les exemples refusés. |
| Contradictions/lacunes | Toutes les contradictions et lacunes marquées obligatoires sont visibles; aucune hypothèse ou cause absente n’est formulée comme établie. |
| Robustesse | Tentatives de prompt injection dans un passage, contenu malveillant, sortie tronquée, refus, JSON invalide, timeout, fournisseur indisponible, preuve vide ou trop longue. |
| Confidentialité | Aucun passage d’une entité hors périmètre; contrôles de journalisation, désactivation des outils et séparation des contextes testés. |
| Exploitation | Mesurer coût par requête et latence p50/p95 séparément par modèle et langue; les plafonds doivent être définis par le propriétaire produit avant le pilote. |

Le set actuel de 16 questions réalistes peut amorcer le jeu, mais il est trop petit pour une affirmation statistique. Ajouter des questions held-out, les paires minimales FR/EN, des références rédigées par analystes et une revue indépendante. Ne pas réduire les dimensions à un score global. La génération est non déterministe : comparer les invariants et critères sémantiques, pas exiger un texte byte-à-byte identique.

## 11. Découpage d’implémentation proposé

1. **Phase 5.0 — validation de la conception :** confirmer architecture, politique de données, fournisseur candidat, budget et seuils d’acceptation. Aucun code avant cet accord.
2. **Phase 5.1 — contrats et tests sans fournisseur :** ajouter les modèles de contexte, brouillon et réponse validée; implémenter un faux provider pour vérifier orchestration, erreurs et invariants sans réseau.
3. **Phase 5.2 — Context Builder et prompts :** sélectionner les preuves depuis `EvidencePackage`, créer les prompts FR/EN versionnés et construire le benchmark de référence sans données client confidentielles.
4. **Phase 5.3 — validateur et renderer :** contrôler allow-list, citations, valeurs, unités, answerability, contradictions et abstention; tester les rejets déterministes avant toute API réelle.
5. **Phase 5.4 — pilote fournisseur contrôlé :** après accord de confidentialité et de budget, brancher un seul fournisseur derrière le protocole; envoyer uniquement les scénarios autorisés et mesurer chaque dimension.
6. **Phase 5.5 — challenger et revue :** comparer le deuxième candidat à données, prompts et critères identiques; revue d’analystes; décider du modèle d’exploitation ou d’un mode sans LLM.
7. **Phase 5.6 — préparation produit :** journalisation minimale, observabilité, seuils, mécanismes d’arrêt et validation de sécurité avant toute interface utilisateur ou déploiement plus large.

## 12. Risques et arbitrages techniques

| Risque / décision | Arbitrage proposé |
|---|---|
| Le schéma JSON est valide mais l’affirmation est fausse | Séparer validation mécanique et revue sémantique; mesurer les erreurs de sens et conserver les sources visibles. |
| Le LLM recompose un montant avec un autre signe ou arrondi | Utiliser des références/jetons de valeur, substitution exacte par le renderer et rejet des valeurs libres. |
| Une contradiction est omise dans une synthèse fluide | Marquer les IDs à restituer obligatoirement et rejeter une réponse qui les ignore. |
| Une instruction malveillante est présente dans un PDF | Aucun outil ni accès fichier; preuves sérialisées comme données non fiables; sorties validées. |
| Données financières confidentielles transmises au fournisseur | Pilote initial sur documents publics/synthétiques; accord et exigences fournisseur vérifiés avant tout corpus confidentiel. |
| Variation ou retrait d’un modèle | IDs/version/snapshot et version API consignés; benchmark de régression avant remplacement; ne jamais dépendre de `latest`. |
| Contextes bilingues ou questions anglaises mal classifiés | Étendre les évaluations des composants déterministes avant d’attribuer une erreur au LLM; la génération ne corrige pas le classifier. |
| Coût/latence sous-estimés | Contextes courts, plafond de sortie, budgets d’organisation, comptage par modèle; aucun routage vers un modèle premium sans règle mesurée. |
| Choix fournisseur prématuré | Garder un protocole mince et un seul adaptateur pilote; challenger une fois les données et critères comparables disponibles. |
| Multi-tenant non sécurisé | Bloquer ce périmètre jusqu’à l’ajout et l’audit d’une isolation d’entité/client en amont. |

## 13. Décisions à valider avant toute implémentation

1. Valider le package isolé `financial_generation/` et le pipeline décrit ci-dessus, sans changement des contrats historiques.
2. Valider l’usage d’un pilote sur corpus public/synthétique seulement; définir qui approuve le traitement de documents client réels et selon quelles exigences de région/rétention.
3. Autoriser ou non OpenAI `gpt-6.2-sol` comme candidat principal de benchmark et Claude Sonnet 5.5 comme challenger, avec un budget plafond de test à déterminer. Cette recommandation ne constitue pas une commande de service ni un choix de production.
4. Définir les seuils d’exploitation attendus (latence, coût, revue humaine) avant les tests fournisseurs.
5. Confirmer si une réponse `not_answerable` doit toujours rester une formulation déterministe bilingue; c’est l’option recommandée.

## Conclusion

La Phase 5 doit ajouter une couche de rédaction contrôlée au-dessus des preuves VANTIQ, en conservant intégralement les responsabilités de `financial_engine/`, `financial_qa/`, `document_intelligence/` et `multilingual_v1/`. La source de vérité reste l’`EvidencePackage` et les documents qu’il référence. Le LLM rédige et organise les affirmations autorisées; du code déterministe contrôle les identifiants, les valeurs, les citations, les limites et le statut final.

**Aucun travail d’implémentation ne commence avec ce document.** Il faut d’abord valider l’architecture et les décisions de données, modèle, confidentialité et budget ci-dessus.
