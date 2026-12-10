# VANTIQ — Phase 4.5 : fondations documentaires français–anglais

## Statut

Phase 4.5 fournit des fondations bilingues sans LLM, chatbot, moteur de traduction actif, embeddings ni nouvelle dépendance Python. Les ajouts sont opt-in et rétrocompatibles. Le texte, les montants, les PDF et les identifiants source restent la référence.

## Architecture livrée

| Brique | Implémentation | Garantie |
|---|---|---|
| Détection de langue | `multilingual_v1/language_detection.py` | `fr`, `en`, `mixed`, `unknown`, confiance et revue humaine ; heuristique locale sans dépendance externe. |
| OCR | `document_intelligence/extractor.py`, `multilingual_v1/ocr.py` | Le mode historique reste `fra`. `ocr_lang="auto"` choisit par page, essaie séparément `fra` et `eng` pour les pages mixtes ou indéterminées, et conserve la langue demandée, réellement utilisée et détectée distinctement. |
| Métadonnées | `document_intelligence/models.py`, `chunk_models.py`, `retrieval_models.py` | Champs de langue optionnels au niveau document, page, chunk et passage ; filtres de langue facultatifs. Les identifiants de documents/chunks ne sont pas recalculés. |
| Sidecar | `multilingual_v1/build_language_metadata.py` | Ajoute des profils dérivés dans `data/processed/document_intelligence/multilingual_v1/language_metadata.jsonl` sans réécrire les JSONL historiques. |
| Terminologie | `multilingual_v1/financial_terminology.py` | Glossaire versionné ; les alias contextuels servent au retrieval et ne certifient pas une équivalence de poste comptable. Les concepts ambigus sont écartés de l’expansion automatique. |
| Traduction | `multilingual_v1/translation_models.py` | Modèle de traduction avec provenance, empreinte du texte original et contrôle de valeurs, signes, devises, unités, dates et références. Aucun moteur n’est configuré. |
| Retrieval | `multilingual_v1/retrieval.py` | Adaptateur autour du BM25 existant. Les recherches dans `primary_document` et `analytical_finding` demeurent séparées ; les passes dans chaque langue restent visibles séparément. |
| Financial QA | `multilingual_v1/financial_qa.py` | Accepte une préférence `response_language`, développe seulement les alias du glossaire et restitue la langue détectée des passages de preuve. Aucun verdict d’answerability n’est traduit ou recalculé. |

### Champs linguistiques

Les profils indiquent `detected_language`, `language_confidence`, la version du détecteur et `language_review_required`. Les métadonnées OCR restent distinctes : `ocr_requested_language`, `ocr_language` (langue réellement résolue par Tesseract), moteur, version, DPI et confiance OCR. « Modèle demandé » n’est donc jamais présenté comme « langue du document ».

Un contenu très court, composé de chiffres ou essentiellement tabulaire retourne `unknown` si les marqueurs linguistiques sont insuffisants. `mixed` demande une revue humaine. Ces heuristiques ne remplacent pas un classificateur appris ni une validation de production.

## OCR : disponibilité vérifiée

Environnement audité : Tesseract **5.3.4**. Les modèles `fra` et `eng` sont disponibles, mais dans deux répertoires `tessdata` différents. L’appel `fra+eng` ne peut pas les combiner avec la résolution actuelle et retourne explicitement `eng` avec un avertissement. VANTIQ n’annonce donc pas un OCR combiné ici.

Avec `ocr_lang="auto"`, une page clairement française ou anglaise utilise le modèle correspondant. Une page scannée sans texte exploitable ou mixte fait l’objet d’essais séparés ; le choix tient compte de la cohérence entre le texte détecté et le modèle réellement utilisé, ainsi que de la confiance OCR. Toute page OCR reste soumise à revue humaine pour les montants.

Essai réel en lecture seule sur le PDF FILTISAC 2023 scanné (page 1) avec `ocr_lang="auto"` : deux modèles ont été exécutés séparément ; la politique a retenu `fra`, Tesseract a réellement utilisé `fra`, et le texte extrait a été détecté `fr` (confiance de langue 0,98). La confiance moyenne OCR était 85,25 %, avec 50 mots sur 503 sous le seuil 65 %. La page reste marquée `needs_human_review=true`. Cela vérifie le chemin français sur un scan réel ; un scan financier anglais réel manque encore au corpus local.

Exemple d’appel Python :

```python
from pathlib import Path

from document_intelligence.extractor import extract_pdf_pages

extract_pdf_pages(
    Path("report.pdf"),
    document_id="DOC-EXAMPLE-FY2024-12345678",
    source_file="report.pdf",
    workspace_root=Path.cwd(),
    ocr_lang="auto",
)
```

## Terminologie et référentiels

La version initiale est `vantiq-financial-terms-1.0.0`. Chaque entrée porte un statut :

- `contextual` : expansion lexicale possible pour trouver une preuve ; aucune identité comptable n’est revendiquée.
- `ambiguous` : aucune expansion automatique. Exemple : `net debt` dépend notamment du périmètre de dette et de trésorerie défini par l’émetteur.
- Les référentiels reconnus sont des métadonnées de filtrage du glossaire, pas une preuve que le document suit un référentiel donné.

Le corpus FILTISAC est traité dans le cadre SYSCOHADA décrit par la méthodologie existante. Le benchmark anglophone utilise un état IFRS CRH. La similarité lexicale entre les deux n’autorise pas une conversion de concepts ni de montants.

## Corpus de benchmark authentique

Le petit corpus combine les documents financiers FILTISAC 2022–2024 présents dans `data/raw/filtisac/` et une transcription limitée d’un tableau original : **CRH plc IFRS Annual Report 2024**, `Consolidated Income Statement`, page PDF 43 (page imprimée 42). Le PDF est publié par l’émetteur et la page source est référencée dans [`data/reference/multilingual_v1/CORPUS_MANIFEST.md`](../data/reference/multilingual_v1/CORPUS_MANIFEST.md).

Le tableau transcrit conserve ses libellés, périodes et montants tels qu’affichés. Ce jeu n’est pas une traduction générée. Le PDF CRH complet n’est pas stocké localement : l’extrait valide le repérage et le retrieval lexical anglais, pas l’extraction native/OCR du PDF anglais.

## Évaluation et limites

Les tests `multilingual_v1/tests/test_multilingual_v1.py` couvrent :

- Détection FR, EN, mixte et contenu numérique indéterminé.
- Séparation langue détectée / langue OCR demandée / modèle réellement utilisé.
- Les quatre directions de retrieval FR→FR, FR→EN, EN→EN et EN→FR avec filtre de langue et provenance.
- Une requête anglaise passée à Financial QA, sans changer le texte original renvoyé.
- La non-expansion de `net debt` et la conservation de tokens financiers dans une traduction.
- La génération du sidecar à partir des pages/chunks historiques.

Le script `multilingual_v1/benchmark.py` génère `retrieval_benchmark_results.csv` et `MULTILINGUAL_BENCHMARK_REPORT.md`. Hit@5 est rapporté pour les quatre cas; ces exemples ciblés ne sont pas un taux de performance généralisable.

Pas encore évalués sur un corpus réel : OCR anglais d’un scan anglais, document source réellement bilingue, précision statistique du détecteur, benchmark plus large de synonymes et qualité d’une traduction. Le moteur de traduction reste délibérément inactif.

## Exécution

```bash
.venv/bin/python -m multilingual_v1.build_language_metadata
.venv/bin/python -m multilingual_v1.benchmark
.venv/bin/python -m pytest --ignore=archive -q
.venv/bin/ruff check document_intelligence financial_qa financial_engine multilingual_v1 scripts tests
```

Le dépôt contient des copies historiques de tests sous `archive/` ayant des noms de modules identiques aux tests actifs. L’exclusion de `archive/` évite l’erreur de collecte Pytest « import file mismatch » sans exclure les suites actives.

## Préservation et compatibilité

- Aucun PDF original, CSV financier ni JSONL historique n’est réécrit par les commandes Phase 4.5.
- Les nouveaux profils se stockent dans un sidecar et dans les sorties produites par une nouvelle ingestion.
- Les identifiants existants, les codes d’observations, l’ordre des preuves et les règles financières ne sont pas modifiés.
- Le chemin OCR historique garde `fra` par défaut ; le mode bilingue est choisi explicitement.
- Les index documentaires et analytiques ne sont jamais fusionnés.

