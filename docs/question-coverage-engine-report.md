# VANTIQ Phase 5.4.11 — rapport du moteur QuestionCoverage

Date : 2026-12-10  
Statut : `VALIDATED_WITH_LIMITATIONS`  
Périmètre : moteur déterministe isolé, évalué sur le jeu de référence synthétique 5.4.10.

## 1. Résumé

Un premier moteur QuestionCoverage déterministe a été ajouté dans `financial_qa/`. Il reconnaît un petit ensemble de patrons explicites, produit des exigences immuables, puis relie les exigences aux preuves seulement lorsque les métadonnées typées et la portée le permettent.

Le moteur n’est appelé ni par Financial QA ni par le pipeline de génération. Il ne produit pas de `PartialAbstentionAuthorization`. Il ne lit pas les annotations de référence pour prendre ses décisions et n’utilise ni LLM, ni Ollama, ni réseau.

Résultats contre les 20 scénarios :

- Issues exactes : **15/20 (75 %)**.
- Décompositions exactes : **19/20 (95 %)**.
- Exigences produites : **24/24**.
- Faux positifs `abstention_authorized` : **0**.
- Les deux abstentions strictement annotées sont reconnues : **2/2**.
- Les cinq scénarios attendus `undetermined` le restent.

Les cinq écarts d’issue sont des faux négatifs de réponse partielle : des concepts de métrique et des liens d’observation présents dans les annotations ne sont pas représentés comme codes typés dans leurs inventaires. Le moteur ne les déduit donc pas des identifiants ni de la seule période.

## 2. Architecture créée

### Contrats internes

`financial_qa/contracts_question_coverage.py` définit des dataclasses gelées et typées pour :

- `StructuredQuestion` : question, langue, entité, exercices et résultat optionnel du classificateur existant ;
- `CoverageEvidence` et `CoverageEvidencePackage` : vue de métadonnées sans montant ni texte documentaire ;
- `QuestionRequirement` : exigence, statut de support, références, règle de support ;
- `QuestionCoverage` : empreinte de question, version de règles, exigences, issue et codes de raison.

Les vocabulaires sont fermés. Les IDs, doublons, empreintes, statuts et invariants des trois issues sont contrôlés à la construction. Une décomposition autre que `complete` ne peut pas autoriser une abstention.

### Moteur isolé

`financial_qa/question_coverage.py` contient `QuestionCoverageEngine`, versionné `qcr-rules-1.0.0`, ainsi qu’un adaptateur non destructif des objets `EvidencePackage` existants vers une vue réduite des métadonnées.

Les règles de correspondance vérifient la période, l’entité, la famille de preuve, les statuts épistémiques et, lorsque disponible, le code de métrique ou la référence typée exacte. Les candidats restent séparés des preuves qui soutiennent effectivement une exigence. Les lacunes explicites demandées peuvent être des éléments de réponse ; une lacune ne bloque une exigence que par une référence exacte. Une contradiction peut soutenir une question sur une divergence, mais n’établit pas sa cause.

Le moteur ne copie pas les montants, valeurs brutes, extraits ou textes libres. Il ne calcule aucune métrique.

## 3. Évaluation sur les 20 scénarios

| Mesure | Résultat |
|---|---:|
| Issues exactes | 15/20 |
| Décompositions exactes | 19/20 |
| Nombre d’exigences produit / attendu | 24/24 |
| Types d’exigence exacts | 18/24 |
| Statuts de support exacts | 17/24 |
| Liens de support acceptés : précision | 13/13 (100 %) |
| Liens de support acceptés : rappel | 13/21 (61,9 %) |
| Références bloquantes : précision et rappel | 4/4 (100 %) |
| Références candidates : précision / rappel | 6/13 (46,2 %) / 6/7 (85,7 %) |
| Faux positifs d’abstention | 0 |
| Faux négatifs d’abstention | 0 |

La précision de 100 % des liens de support signifie qu’aucune référence de support produite ne manque dans l’oracle. Le rappel plus faible montre que le moteur laisse volontairement plusieurs liens attendus non établis. Les IDs candidats ne sont jamais promus en IDs de support. Leur précision est plus faible : ils sont des pistes de revue, pas des associations validées.

### Répartition des issues

| Issue | Référence | Moteur | Exactitude de classe |
|---|---:|---:|---:|
| `partial_response_preferred` | 13 | 8 | 8/13 |
| `abstention_authorized` | 2 | 2 | 2/2 |
| `undetermined` | 5 | 10 | 5/5 |

Le moteur n’émet aucune abstention sur la seule base de `partially_answerable`. Les deux autorisations requièrent une décomposition complète et des références de blocage typées exactement liées à l’exigence. Les contextes `not_answerable` restent sur le chemin système et ne deviennent pas des autorisations d’abstention partielle.

### Scénarios

Les issues exactes sont obtenues pour B04, B05, B10, B13, B14, B18, QC-AMBIGUOUS, QC-ELLIPTICAL, QC-UNKNOWN-CONCEPT, QC-EXPLICIT-GAP, QC-CONTRADICTION, QC-CONDITIONAL, QC-OCR-REVIEW et les deux scénarios d’abstention.

Les cinq écarts sont :

- `QC-SINGLE-METRIC-FR-001` ;
- `QC-MULTI-METRIC-FR-002` ;
- `QC-COMPARISON-FR-003` ;
- `QC-CAUSAL-FR-004` ;
- `QC-SINGLE-METRIC-EN-012`.

Leurs annotations associent des observations ou métriques à des concepts, mais les inventaires n’exposent pas les codes conceptuels nécessaires au moteur. Celui-ci les garde candidats ou non évalués. Pour QC-COMPARISON, le classificateur V1 marque aussi « marge » comme ambigu ; le moteur conserve cette ambiguïté au lieu de la lever à partir de la formulation seule. Pour QC-CAUSAL, la lacune causale exacte est reconnue, mais l’indicateur de variation n’est pas relié par code à l’exigence de comparaison ; il n’existe donc pas de contenu sûr démontré par le moteur pour répondre partiellement.

B14 reste `undetermined` : une observation non confirmée est candidate, sans lacune typée liée. B18 reste `undetermined` : l’observation est à revoir, mais l’inventaire ne démontre pas l’origine OCR nécessaire pour établir la provenance demandée. B13 est répondu avec réserve ; son statut conditionnel ne devient pas un bloqueur.

## 4. Tests adversariaux et limites de couverture

`tests/test_question_coverage.py` couvre les 20 scénarios ainsi que :

- unicité des IDs, références hors paquet et incompatibilité de `request_id` ;
- exigences exactes par entité, période et concept ;
- non-promotion d’une observation sans code métrique ;
- séparation des candidats et des supports ;
- conservation des contradictions et des lacunes typées ;
- preuve conditionnelle utilisée uniquement pour répondre à une question sur son statut ;
- contexte global partiel insuffisant, à lui seul, pour autoriser l’abstention ;
- chemin `not_answerable` distinct ;
- empreinte différente après modification de la question ;
- conversion d’un objet `EvidencePackage` synthétique existant sans copie de ses valeurs financières.

Le dataset de référence est chargé comme oracle de test. L’adaptateur des annotations vers les entrées du moteur ne transmet pas les champs `eligibility`, `support_status`, `allowed_use` ou `annotation_rule` au moteur. Seules la question, le statut QA global et les métadonnées d’inventaire lui sont fournies.

## 5. Limites et risques

- Les règles de décomposition couvrent seulement des formulations ciblées ; une expression non reconnue reste `undetermined`.
- Les concepts manquants dans les métadonnées empêchent de répondre à plusieurs cas que l’oracle sait annoter. Il faut ajouter ces relations aux objets d’entrée en amont avant d’élargir les correspondances.
- La comparaison d’exercices exige des codes conceptuels et métriques explicites ; une période commune n’établit pas l’identité du concept.
- Les candidats ont une précision mesurée de 46,2 %. Ils ne peuvent pas servir de preuve ni autoriser une abstention. Leur usage futur nécessiterait une définition métier plus stricte.
- Les deux abstentions réussies utilisent les références synthétiques de l’inventaire, dont les clés de requirement sont explicites. L’`EvidencePackage` Financial QA actuel ne fournit pas systématiquement ces liens typed requirement. L’adaptateur réel ne les invente pas.
- Le dataset est petit, synthétique et comprend seulement deux questions anglaises ; les mesures n’établissent pas une performance générale.
- La validation sémantique d’une correspondance au-delà des métadonnées n’est pas faite.

Ces limites justifient de ne pas intégrer le moteur au pipeline Financial QA ni au résolveur V2 dans cette phase.

## 6. Fichiers et non-régression

Fichiers créés :

- `financial_qa/contracts_question_coverage.py`
- `financial_qa/question_coverage.py`
- `tests/test_question_coverage.py`
- `docs/question-coverage-engine-report.md`

Aucun fichier de production préexistant, contrat V1/V2, prompt, validateur, calcul financier, PDF, CSV ou jeu de données historique n’a été modifié. L’intégration à Financial QA et la création de `PartialAbstentionAuthorization` restent hors périmètre.

Comparaisons SHA-256 effectuées avec les manifestes de la Phase 5.4.10 : **41/41 modules Python/prompts préexistants identiques** et **32/32 fichiers historiques `data/raw/` et `data/processed/` identiques**.

## 7. Vérifications exécutées

- Tests ciblés : **20 réussis**.
- Suite complète hors `archive/` : **250 réussis, 1 ignoré**.
- Ruff sur tout le dépôt : **réussi**.
- Compilation Python des trois fichiers Python créés : **réussie**.
- Intégrité historique : **73/73 empreintes conformes** (41 modules/prompts + 32 données historiques).
- Ollama, réseau et services externes : **non utilisés**.

Commandes principales :

```bash
.venv/bin/python -m pytest -q tests/test_question_coverage.py
.venv/bin/python -m pytest --ignore=archive -q
.venv/bin/ruff check .
.venv/bin/python -m compileall -q financial_qa/contracts_question_coverage.py financial_qa/question_coverage.py tests/test_question_coverage.py
sha256sum -c /tmp/vantiq_phase5410_prod_before.sha256
sha256sum -c /tmp/vantiq_phase5410_data_before.sha256
```

## 8. Verdict

`VALIDATED_WITH_LIMITATIONS` pour le prototype isolé et le comportement testé. Le résultat respecte la priorité de sûreté : **zéro faux positif d’abstention**, deux abstentions autorisées correctement reconnues et les cas non démontrés restent indéterminés.

Avant toute intégration, les données d’entrée Financial QA devront représenter les concepts, périodes, lacunes et relations d’exigence sous forme typée. Le moteur devra ensuite être réévalué sans modifier l’oracle 5.4.10. Cette phase ne crée aucune autorisation de production et n’intègre rien au pipeline.
