# FILTISAC — rapport qualité de l’extraction pilote

## Périmètre et méthode

Extraction des états financiers FILTISAC CI 2022, 2023 et 2024 depuis les trois PDF de `data/raw/filtisac/`. Le fichier de données suit une ligne par valeur publiée et conserve les doublons entre états, périodes comparatives, unités et provenance. Les colonnes comparatives du PDF 2022 incluent aussi l’exercice 2021 ; ces observations sont identifiées comme comparatives et ne disposent pas d’un PDF annuel 2021 dans le corpus.

- PDF 2022 et 2024 : extraction texte mise en page, puis vérification visuelle.
- PDF 2023 : OCR utilisé pour repérer les zones, puis transcription des chiffres à partir de l’image rendue et vérification visuelle. Aucun chiffre OCR ambigu n’a été repris sans examen.
- Le signe négatif de la variation du BF opérationnel 2023 (−291 770 kFCFA) a été vérifié sur un rendu à 300 dpi ; il concorde avec le comparatif du PDF 2024.
- Les montants publiés ne sont pas corrigés ni convertis dans `amount_reported`. `scale_to_xof` vaut 1 000 pour kFCFA et 1 pour FCFA. Pour les tableaux d’affectation 2022/2023, l’utilisateur estime l’unité FCFA ; cette hypothèse est codée à l’échelle 1 et reste `needs_review`.
- Les tirets et cellules vides restent distincts (`dash` et `blank`).

## Couverture générée

- Observations totales : **374**.
- Valeurs numériques : **351** ; cellules représentées comme tiret : **10** ; cellules vides conservées : **13**.
- Observations `needs_review` : **32** ; elles concernent surtout des écarts de rapprochement et les unités des tableaux d’affectation 2022/2023.
- Anomalies consignées : **12**.

| PDF source | Nombre d’observations |
|---|---:|
| `20230511_-_etats_financiers_exercice_2022_-_filtisac_ci.pdf` | 117 |
| `20240513_-_etats_financiers_-_exercice_2023_-_filtisac_ci.pdf` | 117 |
| `20250523_-_etats_financiers_-_exercice_2024_-_filtisac_ci.pdf` | 140 |

| Exercice de la valeur | Nombre d’observations |
|---:|---:|
| 2021 | 56 |
| 2022 | 117 |
| 2023 | 117 |
| 2024 | 84 |

## Contrôles de structure

- Les 20 colonnes du CSV sont renseignées selon le dictionnaire, y compris l’unité, la méthode d’extraction, la vérification et la provenance.
- Tous les codes d’indicateur et états du CSV sont définis dans `data-dictionary.md` ; les trois PDF référencés existent dans le corpus.
- Les échelles sont cohérentes : 1 000 pour kFCFA, 1 pour FCFA et FCFA/action ; l’échelle reste vide pour les pourcentages. Les six lignes d’affectation 2022/2023 sont codées provisoirement en FCFA selon l’hypothèse utilisateur et marquées `needs_review`.
- Les totaux actif et passif concordent, et les postes détaillés se somment aux totaux, dans les six colonnes de bilan publiées (exercices 2021 à 2024, y compris les comparatifs).

## Limites et revue requise

Les écarts identifiés sont détaillés ligne par ligne dans `extraction_anomalies.csv`. Les principaux portent sur le chiffre d’affaires et le résultat net 2023, le résultat des activités ordinaires 2022/2024 et les rapprochements de trésorerie entre bilan, flux et comparatifs. Ils sont conservés tels que publiés.

Les unités des tableaux d’affectation 2022 et 2023 ne sont pas répétées près des montants. L’utilisateur estime qu’il s’agit de FCFA ; cette hypothèse est consignée dans `unit_label`, appliquée avec `scale_to_xof=1` et marquée `needs_review`. Le libellé « prime de mission » dans le récapitulatif 2024 est conservé dans le CSV et signalé comme incohérence de libellé.

Pour un usage en due diligence ou pour calculer des ratios, il reste à faire valider les anomalies ouvertes et à confirmer le référentiel comptable auprès des états complets ou des commissaires aux comptes. Le PDF 2023 et les divergences inter-documents nécessitent une revue analyste avant gel du dataset.

## Fichiers livrés

- `filtisac_financial_data.csv` — observations financières au format long.
- `extraction_anomalies.csv` — registre séparé des écarts, incertitudes d’unité et risques de source.
