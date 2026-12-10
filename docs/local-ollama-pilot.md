# VANTIQ Phase 5.4 — provider Ollama local et pilote contrôlé

**Statut : `NOT_VALIDATED`**  
**Périmètre réalisé :** provider Ollama local, configuration explicite, tests simulés, runner de benchmark et intégration au pipeline contrôlé.  
**Limite de validation :** l'utilisateur confirme que le service Ollama fonctionne, mais aucun modèle n'a été sélectionné ou testé dans le pipeline depuis cette session.

## 1. Résumé

La Phase 5.4 ajoute `OllamaProvider` sans SDK ni dépendance nouvelle. `FakeProvider` reste le choix par défaut. Ollama ne peut être activé que par configuration explicite, et l'appel vérifie d'abord que le modèle figure déjà dans l'inventaire local `/api/tags`. Un modèle absent est refusé avant l'appel de génération; VANTIQ ne déclenche donc aucun téléchargement implicite.

Les réponses passent par l'orchestrateur Phase 5.1, l'`OutputValidator` Phase 5.3, le `CitationRenderer` et le `DeterministicRenderer`. La réponse brute Ollama n'est pas utilisée comme réponse finale. Le provider ne reçoit que les instructions et le `FinancialContext` du pipeline; il n'a pas d'outil, de recherche web ou d'accès aux fichiers du dépôt.

Les contrôles déterministes passent. Le test d'intégration Ollama est présent mais désactivé par défaut. La sandbox du dépôt ne peut pas joindre le daemon du poste; son fonctionnement est confirmé par les logs fournis par l'utilisateur. Aucun modèle n'a encore été lancé dans le benchmark, donc la Phase 5.4 ne peut pas être déclarée validée.

## 2. Audit de l'existant et environnement observé

Les contrats `ProviderRequest`, `ProviderConfig`, `ProviderResponse`, `GenerationDraft`, `FinancialContext` et `BaseLLMProvider` sont réutilisés. Le registre et l'orchestrateur restent le point de sélection et de contrôle. Le verrou de Phase 5.3 qui n'acceptait que FakeProvider est maintenant limité aux deux classes approuvées, `FakeProvider` et `OllamaProvider`.

Mesures d'environnement :

- L'utilisateur confirme qu'Ollama `0.40.21` fonctionne sous Linux et fournit les mesures de ses logs : NVIDIA GeForce RTX 3050 Laptop GPU, backend CUDA, compute capability `8.6`, VRAM totale `3.7 GiB` et libre au démarrage `3.6 GiB`. Le GPU Intel intégré est détecté mais désactivé.
- Dans l'espace d'exécution isolé du dépôt, le binaire `ollama` indique `0.40.21`, mais l'accès au socket du service et au pilote NVIDIA n'est pas disponible. Les mesures GPU ci-dessus sont donc attribuées aux logs fournis par l'utilisateur et ne sont pas reproduites par les tests de cette session.
- Le répertoire par défaut `~/.ollama` est absent dans l'espace d'exécution du dépôt; aucun modèle installé n'y a été confirmé. Cette vérification ne couvre pas le répertoire du poste Linux de l'utilisateur.
- `/proc/meminfo` rapporte environ 16,0 Gio de RAM et 4,6 Gio disponibles au moment de l'inspection locale du conteneur. Ce n'est pas une mesure faite pendant une génération sur l'ordinateur équipé de la RTX 3050.
- Aucun téléchargement, démarrage de service ou changement système n'a été effectué.

## 3. Architecture et flux

```mermaid
flowchart LR
    QA[Financial QA] --> CB[ContextBuilder et budget]
    CB --> PM[Prompt versionné FR/EN]
    PM --> SEL[Configuration explicite]
    SEL --> FP[FakeProvider par défaut]
    SEL --> OP[OllamaProvider local opt-in]
    OP --> TAGS[Inventaire local /api/tags]
    TAGS -->|modèle déjà installé| CHAT[/api/chat JSON Schema]
    TAGS -->|absent| STOP[Refus sans téléchargement]
    FP --> ORCH[GenerationOrchestrator]
    CHAT --> ORCH
    ORCH --> OV[OutputValidator et EvidenceValidator]
    OV --> CR[CitationRenderer]
    CR --> DR[DeterministicRenderer]
```

`not_answerable`, un budget de contexte dépassé ou l'absence de preuves utiles empêchent l'appel provider. Un contexte Ollama dépassant la fenêtre configurée est aussi refusé avant le réseau local. Le contrôle de taille est une estimation conservatrice en octets, pas un comptage exact de tokens. La limite effective de sortie est `min(max_output_tokens, VANTIQ_OLLAMA_NUM_PREDICT)`.

Le transport utilise `urllib` de la bibliothèque standard, un POST non-streaming vers `/api/chat`, un schéma JSON pour le contrat `GenerationDraft`, et uniquement le serveur loopback (`localhost`, `127.0.0.1` ou `::1`). La documentation Ollama décrit le paramètre `format` pour les sorties structurées et fournit les compteurs d'usage et durées lus par VANTIQ ([API Ollama](https://github.com/ollama/ollama/blob/main/docs/api.md)).

La sérialisation vers le modèle est une projection compacte de `FinancialContext` : les valeurs financières sont transmises sous forme de tokens autorisés, sans leurs montants exacts, devise ou unité. Les libellés de preuve restent marqués non fiables. Les noms de documents et numéros de page sont conservés dans le contexte interne mais omis du message au modèle, car le Citation Renderer les produit à partir des preuves validées.

Les erreurs réseau, HTTP, timeout, absence de modèle, réponse vide, JSON mal formé, modèle retourné différent et réponse incomplète sont convertis en codes techniques sans inclure les prompts ni contenus documentaires dans les messages d'erreur.

## 4. Configuration et commandes

La sélection est faite par `configure_provider_registry_from_env`. Sans variable, seul FakeProvider est enregistré et la configuration sélectionne `fake`.

```bash
export VANTIQ_LLM_PROVIDER=fake
```

Pour activer Ollama, le développeur choisit explicitement un modèle déjà installé :

```bash
export VANTIQ_LLM_PROVIDER=ollama
export VANTIQ_OLLAMA_MODEL=qwen3:4b
export VANTIQ_OLLAMA_BASE_URL=http://127.0.0.1:11434
export VANTIQ_OLLAMA_TIMEOUT=60
export VANTIQ_OLLAMA_TEMPERATURE=0
export VANTIQ_OLLAMA_NUM_CTX=2560
export VANTIQ_OLLAMA_NUM_PREDICT=256
export VANTIQ_OLLAMA_NUM_BATCH=128
```

Le modèle doit déjà apparaître dans l'inventaire local. Aucun `pull` n'est lancé par VANTIQ. Un appel applicatif obtient la configuration par `configure_provider_registry_from_env(registry)` puis la passe explicitement à `FinancialGenerationPipeline.generate(..., provider_config=config)`.

Tests simulés et régression :

```bash
.venv/bin/python -m pytest --ignore=archive -q
.venv/bin/ruff check document_intelligence financial_qa financial_engine multilingual_v1 scripts tests financial_generation
```

Le test de service réel est opt-in et utilise un modèle déjà installé :

```bash
VANTIQ_RUN_OLLAMA_INTEGRATION=1 VANTIQ_LLM_PROVIDER=ollama \
VANTIQ_OLLAMA_MODEL=qwen3:4b .venv/bin/python -m pytest \
  financial_generation/tests/test_ollama_provider.py -k optional_local_ollama_integration -q
```

Le benchmark de 24 cas synthétiques s'exécute avec :

```bash
VANTIQ_LLM_PROVIDER=ollama VANTIQ_OLLAMA_MODEL=qwen3:4b \
  .venv/bin/python -m financial_generation.benchmark_ollama
```

`--plan-only` écrit un registre des scénarios `NOT_RUN` sans contacter Ollama. Les réponses du modèle ne sont jamais écrites dans les résultats du benchmark; seuls les statuts, compteurs, durées, erreurs et mesures système sont consignés.

## 5. Mesures et benchmark

Le fixture de la Phase 5.2 contient 24 scénarios synthétiques couvrant faits, métriques, tendance, contradictions, lacunes, abstention, français, anglais, recherche interlingue, montants négatifs, zéro explicite, valeurs conditionnelles, unités incertaines, prompt injection, OCR faible et interprétation non soutenue.

Le runner enregistre modèle, digest, version du binaire, statuts de génération/validation/rendu, erreur, latence Ollama, durée de chargement lorsqu'elle est fournie, compteurs de tokens lorsqu'ils sont disponibles, instantanés mémoire GPU/RAM avant/après et RSS des processus Ollama visibles. Ces relevés mémoire sont des instantanés et **ne représentent pas un pic**. Les réponses rendues demandent une revue sémantique humaine.

Résultat actuel : **0/24 scénarios exécutés**, aucune latence, consommation GPU ou qualité sémantique mesurée. L'utilisateur confirme qu'Ollama est opérationnel et a fourni les mesures GPU; aucune génération modèle n'a cependant été effectuée ni aucun modèle déjà installé confirmé depuis cette sandbox. Le CSV et le JSON consignent les 24 lignes comme `NOT_RUN`; ils ne contiennent pas de mesures simulées.

## 6. Tests et qualité

- Suite active : **145 réussis, 0 échoué, 1 ignoré**; le test ignoré est l'intégration réelle, désactivée sauf opt-in explicite.
- Ruff sur les packages et tests des phases actifs : **All checks passed**.
- Les tests Ollama simulés vérifient schéma du POST, séparation instructions/contenu non fiable, modèle installé avant génération, absence d'appel si le modèle manque, endpoint loopback, contexte trop volumineux, erreurs HTTP/timeout/connexion, réponses JSON et contrat invalides, sélection de provider explicite, passage par les validateurs et abstention sans Ollama.
- Test d'intégration avec un vrai daemon/modèle : **non exécuté**.
- Dépendances ajoutées : **aucune**. Le package utilise la bibliothèque standard.
- Appel de génération réellement effectué : **aucun**. Une vérification locale du client Ollama a échoué à se connecter au daemon; aucun accès externe ni téléchargement n'a été effectué. Le code autorise uniquement une connexion HTTP à loopback lorsque l'utilisateur active Ollama.

Le décompte Phase 5.3 signalé dans l'audit indépendant a été clarifié : la suite active indiquée dans le rapport était de 132, et la phrase qui disait que 131 tests étaient comptés hors archive contenait une coquille. La phrase a été corrigée à 132. La suite actuelle ajoute les tests Phase 5.4 et compte séparément un test d'intégration ignoré.

## 7. Intégrité des données

Empreintes SHA-256 établies avant les tests et comparées après : **30/30 fichiers existants de `data/raw` et `data/processed` identiques**, aucune différence, aucun fichier manquant. Deux nouveaux artefacts Phase 5.4 ont été ajoutés dans `data/processed/financial_generation/phase5_4/` :

- `phase5_4_benchmark_results.csv` — 24 scénarios marqués `NOT_RUN`.
- `phase5_4_benchmark_summary.json` — synthèse `NOT_RUN`, sans mesures inventées.

Les PDF, jeux financiers, chunks et sorties des phases précédentes n'ont pas été modifiés.

## 8. Choix de modèle et limites matérielles

Pour le premier téléchargement soumis à accord, le candidat est `qwen3:4b`. La fiche officielle Ollama indique un artefact d'environ 2,5 Go, 4,02 milliards de paramètres et la quantification Q4_K_M ([fiche Qwen3:4b](https://ollama.com/library/qwen3:4b)). L'équipe Qwen annonce la prise en charge de 119 langues et dialectes, dont français et anglais ([présentation Qwen3](https://qwenlm.github.io/blog/qwen3/)).

Les logs utilisateur confirment 3.6 GiB disponibles avant chargement. `qwen3:4b` reste le premier candidat à valider, avec un risque de partage CPU/GPU : l'artefact de 2,5 Go n'inclut pas le cache KV, les buffers de calcul et le runtime CUDA. Le profil de départ est `num_ctx=2560`, `num_predict=256`, `num_batch=128`, température `0`. Ollama conserve le choix d'offload; VANTIQ ne force pas le nombre de couches sur GPU. L'estimation pré-envoi borne le contexte, sans prétendre compter exactement les tokens. Si le modèle ne tient pas dans la VRAM ou est trop lent, le repli envisagé est `qwen3:1.7b`, après retour sur les mesures et accord humain distinct avant téléchargement.

Le profil est une configuration de départ, pas une affirmation que le modèle tiendra entièrement en VRAM. Il sera ajusté après mesure du chargement, de l'offload, du pic VRAM/RAM et de la qualité du modèle sur le benchmark. Aucun modèle n'a été téléchargé dans cette mise à jour.

## 9. Verdict et étape restante

**`NOT_VALIDATED`** — l'implémentation, les tests déterministes et le lint passent, mais les exigences de Phase 5.4 disent de ne pas valider sans un test réel d'Ollama. Aucun modèle local n'a été vérifié et aucune réponse réelle n'a été benchmarkée.

Le daemon Ollama opérationnel est confirmé par l'utilisateur. Il reste à sélectionner et faire valider le téléchargement d'un seul modèle si aucun candidat n'est déjà installé, puis à exécuter le pilote dans un environnement qui accède au daemon et au GPU. Aucun téléchargement n'a été fait. La Phase 5.5 n'a pas commencé.
