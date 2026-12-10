# VANTIQ — Résumé d’audit du dataset FILTISAC

**Objet :** fiche légère à transmettre à GPT pour reprendre le fil de VANTIQ sans joindre les 374 lignes du CSV.
**Corpus :** états financiers FILTISAC S.A. 2022, 2023 et 2024 ; les comparatifs disponibles incluent aussi 2021.
**Livrables complets dans le projet :** filtisac_financial_data.csv, extraction-quality-report.md, extraction_anomalies.csv, data-understanding.md et data-dictionary.md.

## Dataset en bref

- 374 lignes d’observation et 20 colonnes.
- 351 montants numériques ; 13 cellules vides et 10 tirets explicitement publiés.
- 342 observations revues ; 32 observations à revoir.
- Les valeurs comparatives restent des observations séparées rattachées au PDF qui les publie.

## Les 20 colonnes

| Colonne | Définition |
|---|---|
| entity_id | Identifiant stable de l’entité. |
| entity_name | Nom de l’entité affiché par le document. |
| fiscal_year | Exercice auquel la valeur se rapporte. |
| period_end | Date de clôture de l’exercice. |
| statement | État ou section financière normalisée. |
| metric_code | Code canonique de l’indicateur. |
| reported_label | Libellé français de la source. |
| amount_reported | Montant transcrit avec son signe, sans conversion d’échelle. |
| currency_code | Code de devise XOF pour les montants monétaires. |
| scale_to_xof | Multiplicateur vers XOF : 1 000 pour kFCFA, 1 pour FCFA. |
| unit_label | Unité publiée ou hypothèse explicite. |
| period_role | Valeur current ou comparative dans le PDF source. |
| source_document_id | Chemin relatif du PDF source. |
| page_number | Numéro de page. |
| section | Titre/numéro de section du document. |
| raw_value | Présentation source avant normalisation. |
| extraction_method | Extraction texte ou OCR, avec revue visuelle. |
| verification_status | Statut reviewed ou needs_review. |
| missing_status | reported, blank ou dash pour distinguer les absences. |
| quality_note | Note d’anomalie, d’unité ou de vérification. |

## Observations par exercice et état

| Exercice de la valeur | Chiffre d’affaires annuel | Bilan | Compte de résultat | Flux de trésorerie | Affectation | Prime / fonds propres | Distributions | Total |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2021 | 1 | 14 | 28 | 13 | 0 | 0 | 0 | 56 |
| 2022 | 4 | 28 | 56 | 26 | 3 | 0 | 0 | 117 |
| 2023 | 4 | 28 | 56 | 26 | 3 | 0 | 0 | 117 |
| 2024 | 3 | 14 | 28 | 13 | 12 | 10 | 4 | 84 |
| **Total** | **12** | **84** | **168** | **78** | **18** | **10** | **4** | **374** |

Les 56 observations de 2021 sont uniquement des comparatifs dans le PDF 2022 ; aucun PDF autonome 2021 n’est dans le corpus.

## Exemples représentatifs

| Exercice | État | Indicateur | Valeur publiée | Unité | Source / rôle | Vérification |
|---:|---|---|---:|---|---|---|
| 2022 | Chiffre d’affaires annuel | revenue — Chiffre d'affaires | 45 464 126 | kFCFA (×1 000 XOF) | PDF 20230511, current | reviewed |
| 2023 | Chiffre d’affaires annuel | revenue — Chiffre d'affaires | 38 214 973 | kFCFA (×1 000 XOF) | PDF 20240513, current | needs_review |
| 2024 | Bilan | total_assets — TOTAL ACTIF | 61 061 747 | kFCFA (×1 000 XOF) | PDF 20250523, current | reviewed |
| 2023 | Bilan | net_income_balance — Résultat net de l'exercice | 3 075 972 | kFCFA (×1 000 XOF) | PDF 20240513, current | needs_review |
| 2024 | Compte de résultat | ebitda_ebe — Excédent brut d'exploitation | 473 316 | kFCFA (×1 000 XOF) | PDF 20250523, current | reviewed |
| 2024 | Compte de résultat | net_income_income_statement — Résultat Net | 18 595 275 | kFCFA (×1 000 XOF) | PDF 20250523, current | reviewed |
| 2024 | Flux de trésorerie | operating_cash_flow — Flux de trésorerie provenant des activités opérationnelles | 4 364 937 | kFCFA (×1 000 XOF) | PDF 20250523, current | reviewed |
| 2023 | Flux de trésorerie | operating_working_capital_change — Variation du BF lié aux activités opérationnelles | −291 770 | kFCFA (×1 000 XOF) | PDF 20240513, current | reviewed |
| 2023 | Flux de trésorerie | net_cash_closing — Trésorerie nette au 31 décembre | −10 527 540 | kFCFA (×1 000 XOF) | PDF 20240513, current | needs_review |
| 2023 | Affectation du résultat | retained_earnings_closing — Report à nouveau | −1 007 211 | FCFA (hypothèse à confirmer) (×1 XOF) | PDF 20240513, current | needs_review |
| 2024 | Affectation du résultat | appropriation_net_income — Résultat de l'exercice | 18 595 275 179 | FCFA (×1 XOF) | PDF 20250523, current | reviewed |
| 2024 | Prime d’émission / fonds propres après distribution | share_premium_after_distribution — Prime d'émission après distribution | 3 595 301 270 | FCFA (×1 XOF) | PDF 20250523, current | reviewed |
| 2024 | Récapitulatif des distributions | total_distribution — Total distribution | 28 216 936 800 | FCFA (×1 XOF) | PDF 20250523, current | reviewed |
| 2024 | Récapitulatif des distributions | gross_dividend_per_share — Dividende brut unitaire | 2000,67 | FCFA/action (×1 XOF) | PDF 20250523, current | reviewed |

## Valeurs manquantes et répétitions

- Valeurs manquantes : 13 cellules vides et 10 tirets. Les tirets ne sont pas convertis en zéro.
- Doublons exacts au sein d’un même PDF, état, période et section : 0.
- Observations répétées pour un même indicateur, état et exercice dans plusieurs PDF comparatifs : 111 groupes (222 lignes conservées). Ces répétitions sont attendues et utiles au contrôle croisé.
- Groupes répétés présentant une différence de valeur ou de marqueur d’absence : 3. Deux sont des écarts numériques et un distingue un tiret d’une cellule vide : résultat des activités ordinaires 2022 (779 803/779 804 kFCFA), trésorerie de clôture 2023 (−10 527 540/−10 527 542 kFCFA) et nouveaux emprunts 2022 (tiret/vide).

## Anomalies et contrôles

- Registre : 12 entrées — 9 ouvertes, 2 provisoires et 1 note de traitement revue.
- Unités des tableaux d’affectation 2022/2023 : l’utilisateur estime les montants en FCFA. L’extraction applique provisoirement l’échelle 1, avec needs_review ; l’unité n’est pas imprimée dans les tableaux.
- Chiffre d’affaires et résultat net 2023 : écarts de 1 kFCFA entre rubriques annuelles/bilan et compte de résultat.
- Trésorerie 2023 : le flux du PDF 2023 est confirmé à −10 527 540 et s’équilibre avec l’ouverture et la variation ; bilan et ouverture 2024 indiquent −10 527 542. Le comparatif 2024 affiche −10 527 542, alors que son ouverture + variation donne −10 527 540. Écart de 2 kFCFA conservé, sans correction arbitraire.
- Variation du BF opérationnel 2023 : signe négatif (−291 770 kFCFA) vérifié sur le scan à 300 dpi ; il concorde avec le comparatif du PDF 2024.
- Résultat des activités ordinaires : écart entre valeur publiée et calcul arithmétique en 2022, puis écart arithmétique de 1 kFCFA en 2024.
- Contrôle bilan : totaux actif/passif égaux et sommes des postes rapprochées dans les six colonnes de bilan.
- PDF 2023 : scan sans texte intégré ; les chiffres ont été contrôlés visuellement, l’OCR ayant servi d’aide au repérage.

## Comment poursuivre

Le CSV complet reste dans le projet. Pour analyser une valeur, utiliser son exercice, son état, son libellé, sa source et son statut de vérification ; conserver les divergences visibles jusqu’à validation. Les définitions de codes et de champs sont dans data-dictionary.md.
