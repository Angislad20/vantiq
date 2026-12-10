# VANTIQ — Phase 4.5.1 : audit complémentaire ciblé

**Date de l’audit :** 2026-12-09  
**Périmètre :** reproductibilité des sorties multilingues, couverture des tests, intégrité historique et résilience OCR.  
**Mode opératoire :** lecture seule pour le code et les données. Les générations ont été redirigées vers `/tmp/vantiq_phase451/`. Le seul fichier créé dans le dépôt pour cet audit est ce rapport.

## 1. Résumé exécutif

| Axe | Statut | Résultat principal |
|---|---|---|
| Reproductibilité | `PASS_WITH_LIMITATIONS` | Métadonnées et résultats CSV identiques sur deux exécutions. Le rapport Markdown ne diffère que par son horodatage UTC. |
| Tests | `PASS_WITH_LIMITATIONS` | 49 tests collectés et exécutés, 49 réussis, 0 échec, 0 ignoré. Les phases 1 et 2 n’ont pas de tests dédiés couvrant directement leurs traitements. |
| Intégrité historique | `PASS_WITH_LIMITATIONS` | 22 fichiers comparés à un manifeste antérieur : 22 identiques, 0 différence. 64 autres fichiers du périmètre n’ont pas de référence d’empreinte antérieure. |
| Résilience OCR | `PASS_WITH_LIMITATIONS` | Le fallback réel `fra+eng` vers `eng` est explicite et signalé. Plusieurs configurations de modèles ont été testées au niveau du résolveur; les configurations d’installation absente ou partielle ne sont pas toutes validées de bout en bout avec de vrais modèles. |

**Verdict final : `VALIDATED_WITH_LIMITATIONS`**

La Phase 4.5 peut être clôturée comme phase de fondations bilingues, avec les limites consignées ci-dessous. Une intégration expérimentale et contrôlée d’un LLM peut commencer. Les résultats de cette phase ne justifient pas, à eux seuls, une mise en production sans benchmark anglais plus large, vérification des preuves et garde-fous déterministes.

## 2. Reproductibilité des sorties

### Méthode

Les empreintes SHA-256 des sorties existantes ont été relevées avant les essais. Les commandes de génération ont ensuite été exécutées deux fois avec les sorties redirigées vers deux sous-répertoires temporaires, sans écraser les fichiers du dépôt :

```bash
.venv/bin/python -m multilingual_v1.build_language_metadata \
  --workspace . \
  --output /tmp/vantiq_phase451/run_a/language_metadata.jsonl

.venv/bin/python -m multilingual_v1.benchmark \
  --workspace . \
  --output-dir /tmp/vantiq_phase451/run_a
```

Les mêmes commandes ont été répétées avec `run_b`. Les trois sorties existantes ont été re-hachées à la fin et correspondent toujours à leurs empreintes initiales.

### Comparaison

| Sortie | SHA-256 existant | Runs A/B | Éléments comparés | Résultat |
|---|---|---|---|---|
| `language_metadata.jsonl` | `a47b61c7d454da8cc26a3b5e059bd63c5f44c908e9332db92fbe8763e5621f2f` | Octets identiques; empreinte identique à l’existant | 31 profils : 3 documents, 3 pages, 25 chunks; ordre, identifiants, langues, confidences et métadonnées | `PASS` |
| `retrieval_benchmark_results.csv` | `d3c8459fd542fb797267ce2078cbeedbe43de1ab606a12e779ed78c40501ef54` | Octets identiques; empreinte identique à l’existant | Ordre des 4 cas, langues, entités, documents retournés et résultats Hit@5 | `PASS` |
| `MULTILINGUAL_BENCHMARK_REPORT.md` | `cf00648f0d7d948850165793c6153a8910ec4013a69bbf1c12aabefd653ef55f` | Non identiques octet par octet | Après normalisation de la seule ligne `Exécution UTC`, le contenu restant est identique | `PASS_WITH_LIMITATIONS` |

Les empreintes des rapports Markdown produits en A et B sont respectivement `a4394c48f72d78f7772650e4771cfa99a5f5b8da6543f32bd12fc1aaffedcdcc` et `bbac5ff000f93bd0e65efe0fbfb3963cb909a14ce80811333f4bf62b2e88da9b`. La différence est expliquée par l’horodatage d’exécution; elle ne touche pas aux résultats décrits.

Le CSV de benchmark ne publie pas les scores BM25 ni les rangs détaillés. Pour vérifier leur stabilité, la recherche a aussi été relancée deux fois en mémoire sur les mêmes données : les 23 résultats comparés (cas, index, identifiant de passage, rang, score, couverture de requête, termes correspondants et langue détectée) sont identiques. Cette comparaison confirme le déterminisme de ces exécutions, mais ces scores ne sont pas audités à partir du CSV livré puisqu’ils n’y figurent pas.

**Verdict de reproductibilité : `PASS_WITH_LIMITATIONS`.** Les données et résultats structurés sont déterministes sur ces entrées; le rapport doit être comparé après neutralisation de son horodatage si une comparaison byte-à-byte est exigée.

## 3. Couverture des tests par phase

La commande demandée a été exécutée avec le cache Pytest et l’écriture des fichiers bytecode désactivés afin de ne pas modifier le dépôt :

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_ADDOPTS='-p no:cacheprovider' \
  .venv/bin/python -m pytest --ignore=archive -q
```

**Résultat : 49 passés, 0 échoué, 0 ignoré, en 13,72 s.** La collecte préalable a recensé 49 tests. Aucune collision de collecte n’a été observée dans le périmètre exécuté. L’archive était exclue, conformément à la commande; ce résultat ne qualifie pas une collecte qui inclurait l’archive.

| Phase | Tests présents dans le périmètre | Tests exécutés | Résultat |
|---|---:|---:|---|
| Phases 1–2 — extraction, nettoyage et validation des données | 0 test dédié direct | 0 dédié; couverture indirecte par des tests de pipeline et de corpus | `PASS_WITH_LIMITATIONS` |
| Phase 3 — moteur financier | 14 dans `financial_engine/tests/`; assertions supplémentaires dans le pipeline | 14 directs; assertions de pipeline exécutées également | `PASS` |
| Phase 4.1 — ingestion et extraction documentaire | 7 dans `document_intelligence/tests/test_document_intelligence.py` | 7 | `PASS` |
| Phase 4.2 — chunking | 5 dans `document_intelligence/tests/test_chunking.py` | 5 | `PASS` |
| Phase 4.3 — retrieval | 7 dans `document_intelligence/tests/test_retrieval.py` | 7 | `PASS` |
| Phase 4.4 — Evidence & Financial QA | 4 dans `financial_qa/tests/test_financial_qa.py` | 4 | `PASS` |
| Phase 4.5 — fondations multilingues | 7 dans `multilingual_v1/tests/test_multilingual_v1.py` | 7 | `PASS_WITH_LIMITATIONS` |
| Tests de pipeline et de chemins canoniques | 5 dans `tests/test_vantiq_pipeline.py` | 5 | `PASS` |
| **Total Pytest unique** | **49** | **49** | **49 réussis** |

Les catégories de la table ne sont pas toutes exclusives : les tests de pipeline vérifient des données et composants utilisés par plusieurs phases. Ils ne remplacent pas des tests dédiés aux scripts d’extraction ou de validation des phases 1 et 2. Parmi les contrôles indirects, le pipeline vérifie des valeurs FILTISAC connues et le test de bout en bout du corpus vérifie la provenance et les 374 observations; ces assertions ne constituent pas une couverture complète des traitements historiques.

La suite de documentation comprend un test OCR réel sur le scan FILTISAC 2023. La suite multilingue comprend des tests de détection, terminologie, métadonnées, traduction traçable, retrieval et intégrité; elle ne valide pas l’OCR d’un scan anglais authentique.

## 4. Intégrité historique étendue

### Périmètre et référence

L’inventaire historique a été constitué à partir des fichiers présents dans `data/raw/`, `data/processed/` (hors sorties nouvelles de Phase 4.5/4.5.1), `docs/` (hors documentation nouvelle de Phase 4.5), `archive/`, `data/reference/retrieval/` et du rapport racine de nettoyage Phase 4.1/4.2. Il représente **86 fichiers attendus** dans ce périmètre.

Aucun manifeste SHA-256 permanent couvrant cet inventaire complet n’a été trouvé dans le dépôt. Le seul manifeste de contenu est `data/reference/multilingual_v1/CORPUS_MANIFEST.md` et ne fournit pas de baseline d’empreintes pour les livrables historiques. Une liste antérieure temporaire, `/tmp/vantiq_phase45_protected_sha256_before.txt`, contient les empreintes de 22 fichiers protégés avant la Phase 4.5. Les empreintes actuelles ont été comparées directement à ces valeurs.

### Résultats

| Mesure | Résultat |
|---|---:|
| Fichiers attendus dans l’inventaire historique défini | 86 |
| Fichiers comparés à une empreinte antérieure | 22 |
| Fichiers identiques | 22 |
| Différences constatées | 0 |
| Fichiers sans baseline permettant de confirmer l’absence de changement | 64 |

Les 22 comparaisons identiques couvrent les trois PDF FILTISAC originaux, les principaux CSV financiers et de validation, les données de pages et chunks, les sorties du moteur financier et les livrables Phase 4.4 présents dans la liste d’empreintes antérieure. Toutes les lignes de `sha256sum -c` correspondantes ont retourné `OK`.

Les fichiers de données ainsi comparés contiennent notamment : 374 lignes dans le CSV financier brut; 374 observations avec identifiants uniques dans le CSV nettoyé; 308 contrôles avec identifiants uniques; 25 chunks avec identifiants uniques associés à 3 documents; et 3 pages extraites associées à 3 documents. Les octets des fichiers contenant ces identifiants ont été comparés à la baseline et sont identiques. Cela confirme leur stabilité pour ces fichiers, mais pas pour les fichiers sans baseline.

Les **64 fichiers restants sont `NOT_VERIFIED`**, et non réputés identiques : une image de revue visuelle, 8 documents dans `docs/`, 53 éléments de `archive/`, un fichier de référence de retrieval et un rapport de nettoyage racine. L’absence d’empreinte antérieure empêche d’attribuer une éventuelle différence à cet audit ou de prouver une conservation historique.

**Verdict d’intégrité historique : `PASS_WITH_LIMITATIONS`.** Aucune différence n’a été trouvée parmi les fichiers vérifiables; la conservation de l’ensemble du corpus historique n’est pas démontrable sans baseline complète.

## 5. Résilience OCR

### Environnement et vérifications réelles

L’environnement dispose de Tesseract 5.3.4. Les modèles résolus sont `eng` dans `/usr/share/tesseract-ocr/5/tessdata` et `fra` dans `/usr/share/tesseract-ocr/4.00/tessdata`. Ils ne sont pas co-résolus dans un même répertoire par l’installation actuelle.

Sur le scan réel FILTISAC 2023, `ocr_lang="auto"` a essayé deux candidats et retenu `fra`. La langue détectée est `fr` (confiance 0,98); la confiance OCR moyenne est 85,25 %, avec 50 mots de confiance inférieure à 65 sur 503. La revue humaine reste demandée.

Sur le même scan, la demande explicite `fra+eng` a utilisé `eng` comme fallback, a détecté le texte comme français et a produit une confiance OCR moyenne de 81,45 %. Un avertissement explicite signale que le modèle `fra` est introuvable pour cette combinaison. La revue humaine est demandée. Cela confirme que langue demandée, modèle réellement utilisé et langue détectée sont conservés séparément.

### Matrice des scénarios

| Scénario | Vérification effectuée | Comportement observé | Statut |
|---|---|---|---|
| 1. `fra` disponible, `eng` indisponible | Résolveur testé avec répertoires de modèles simulés | Une demande `fra` résout `fra`; une demande `eng` sans modèle résout une langue OCR vide et émet un avertissement de modèle manquant. Le moteur Tesseract n’a pas été exécuté avec une installation réelle ne contenant que `fra`. | `PASS_WITH_LIMITATIONS` |
| 2. `eng` disponible, `fra` indisponible | Résolveur testé avec répertoires de modèles simulés | `eng` est utilisé pour une demande anglaise; une demande française retombe explicitement sur `eng` avec avertissement. Le moteur n’a pas été exécuté avec une installation réelle ne contenant que `eng`. | `PASS_WITH_LIMITATIONS` |
| 3. Modèles dans des répertoires distincts | Chemins réels inspectés; OCR français, anglais et combinaison examinés | `fra` et `eng` se résolvent séparément; la combinaison n’est pas possible avec ces chemins et tombe sur `eng` avec avertissement explicite. | `PASS_WITH_LIMITATIONS` |
| 4. Aucun modèle disponible | Branche du résolveur et extraction avec résolution simulée sans modèle | Langue effectivement utilisée vide, résultat `empty_unreadable`, revue humaine et avertissements explicites. Pas de test avec une machine réellement dépourvue de tout modèle. | `PASS_WITH_LIMITATIONS` |
| 5. Demande `fra+eng` impossible | OCR réel du scan FILTISAC 2023 | Fallback observé vers `eng`, avertissement explicite, langue détectée `fr`, revue humaine demandée. | `PASS` |
| 6. `ocr_lang="auto"` avec page de langue inconnue | Politique de sélection testée avec sortie OCR simulée | Les candidats `fra` et `eng` sont essayés; la langue détectée reste `unknown` et les drapeaux de revue humaine et d’incertitude sont activés. Une vraie page scannée de langue inconnue n’a pas été utilisée. | `PASS_WITH_LIMITATIONS` |

Les scénarios 1 à 4 testent les branches de résolution et les avertissements, mais des fichiers de modèle simulés ne démontrent pas le fonctionnement de bout en bout de Tesseract avec des installations réelles incomplètes ou absentes. Pour ces environnements réels, le statut demeure **`NOT_VERIFIED`**. Le scénario 6 valide le comportement de contrôle avec OCR simulé; une reconnaissance réelle sur une page inconnue reste **`NOT_VERIFIED`**.

## 6. Anomalies et limitations

1. **Horodatage du rapport :** la date d’exécution est volatile et empêche une égalité binaire entre les rapports générés successivement. Le contenu hors horodatage est identique.
2. **Scores non présents dans le CSV :** les rangs et scores BM25 ont été comparés lors de deux exécutions en mémoire, mais ne sont pas exportés dans `retrieval_benchmark_results.csv`.
3. **Tests Phase 1–2 :** aucun test dédié ne relance ou ne valide directement l’ensemble des opérations d’extraction, de nettoyage et de validation. La couverture constatée est indirecte.
4. **Baseline historique partielle :** 64 des 86 fichiers du périmètre ne disposent pas d’une empreinte antérieure exploitable. Leur état est `NOT_VERIFIED`.
5. **OCR sur installations partielles :** les branches de fallback sont testées, mais l’exécution réelle de Tesseract avec chacun des ensembles incomplets de modèles n’a pas été prouvée.
6. **Corpus anglais et benchmark :** le benchmark de retrieval comporte quatre requêtes ciblées (4/4 Hit@5, dont 2 interlingues). L’extrait anglais authentique CRH est référencé avec sa page et son URL, mais le PDF complet n’est pas local. Ce résultat valide ces exemples lexicaux; il ne mesure ni la qualité OCR anglaise ni une performance de production généralisable.
7. **Document mixte :** la capacité de traiter un document réellement mixte français-anglais n’est pas démontrée par les quatre cas du benchmark.

## 7. Verdict final

**Verdict : `VALIDATED_WITH_LIMITATIONS`**

- **Peut-on clôturer la Phase 4.5 ?** Oui, comme phase de fondations bilingues et avec les limitations de ce rapport inscrites au suivi. La reproductibilité des données structurées, les 49 tests et les essais OCR apportent des preuves utiles; la baseline historique et les validations linguistiques ne sont toutefois pas exhaustives.
- **Les fondations sont-elles assez fiables pour commencer l’intégration d’un LLM ?** Oui, pour une intégration contrôlée et expérimentale, avec réponses limitées aux preuves récupérées, citations vers les sources et revue des cas incertains. Ce verdict n’autorise pas une mise en production fondée sur le seul benchmark actuel.
- **Quels risques surveiller en Phase 5 ?** Étendre le corpus anglais avec des documents PDF complets et authentiques; tester scans anglais et documents mixtes; évaluer la détection et le retrieval avec un benchmark plus vaste et représentatif; préserver la langue et la page des preuves; surveiller les installations Tesseract partielles; établir une baseline SHA-256 versionnée couvrant tous les livrables historiques; vérifier l’absence de dérive sur les sorties à chaque changement.
- **Quelles fonctionnalités doivent rester déterministes ?** L’extraction et la conservation des valeurs financières, les unités/devises/signes/dates, les conversions et formules, les contrôles comptables, les ratios, les identifiants et la provenance, les règles de rapprochement terminologique validées, ainsi que les décisions de disponibilité et de qualité des preuves. Le LLM peut aider à formuler une explication sourcée; il ne doit pas inventer ou corriger une donnée, changer un verdict d’answerability, ni arbitrer une équivalence comptable ambiguë.

La traduction demeure une couche d’assistance reliée au texte source. Les documents originaux et les données financières historiques restent les références de VANTIQ.
