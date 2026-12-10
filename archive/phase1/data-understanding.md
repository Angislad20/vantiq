# VANTIQ — Phase 1 : Data Understanding

**Corpus examiné :** états financiers de FILTISAC CI, exercices clos au 31 décembre 2022, 2023 et 2024.  
**Périmètre :** les trois PDF présents dans `data/raw/filtisac/`.  
**Version :** 9 décembre 2026.

## 1. Synthèse

Le corpus forme une série annuelle cohérente de tableaux financiers synthétiques sur une page par exercice. Chaque document présente le chiffre d’affaires et des états comparatifs sur deux exercices. Les quatre tableaux récurrents sont le chiffre d’affaires annuel, le bilan, le compte de résultat et le tableau de flux de trésorerie. Une rubrique d’affectation du résultat est également présente chaque année ; le document 2024 ajoute une distribution de prime d’émission et un récapitulatif des distributions.

Les PDF 2022 et 2024 contiennent du texte extractible. Le PDF 2023 est une image scannée sans couche texte ; son contenu reste lisible à l’œil, mais exige OCR et vérification humaine. La mise en page et les formats d’unité varient. Les chiffres doivent donc être stockés avec leur période, leur état, leur unité, leur libellé source et leur provenance, sans écraser les comparatifs ni traiter automatiquement les tirets comme des zéros.

## 2. Profil des documents

| Exercice | Fichier source | Pages | Mise en page / origine | Extraction constatée |
|---|---|---:|---|---|
| 2022 | `data/raw/filtisac/20230511_-_etats_financiers_exercice_2022_-_filtisac_ci.pdf` | 1 | A4 portrait ; PDF créé depuis Microsoft Excel | Texte extractible ; tableaux serrés et colonnes juxtaposées |
| 2023 | `data/raw/filtisac/20240513_-_etats_financiers_-_exercice_2023_-_filtisac_ci.pdf` | 1 | A4 portrait ; scan Canon en niveaux de gris, image intégrée de 2480 × 3507 px (300 dpi) | Aucune couche texte ; OCR possible mais plusieurs chiffres et signes sont mal reconnus |
| 2024 | `data/raw/filtisac/20250523_-_etats_financiers_-_exercice_2024_-_filtisac_ci.pdf` | 1 | A4 paysage ; PDF créé depuis Microsoft Excel | Texte extractible ; nombreux tableaux côte à côte |

Les documents identifient une société anonyme avec conseil d’administration, siège à Abidjan et capital social déclaré de 8 814 837 500 FCFA. Ils portent la mention « certifiés par les Commissaires aux comptes » et indiquent que les comptes suivent les normes comptables en vigueur. Le nom du cabinet, le rapport d’audit, l’opinion détaillée et les notes annexes ne figurent pas dans ces pages. Le référentiel comptable précis et le caractère individuel ou consolidé des comptes ne sont pas explicités dans les documents examinés.

## 3. Inventaire financier

Les sections suivantes sont disponibles dans les trois documents :

1. **Chiffre d’affaires annuel** : exercice courant, exercice comparatif, variation en milliers de FCFA et pourcentage.
2. **Bilan** : actif (immobilisations incorporelles, corporelles et financières, stocks, créances et emplois assimilés, trésorerie actif) ; passif (capital, primes et réserves, résultat net, dettes financières et d’exploitation, trésorerie passif) ; totaux.
3. **Compte de résultat** : achats, variation de stock / production stockée, transports, services extérieurs, impôts et taxes, autres charges et produits, valeur ajoutée, personnel, EBE, dotations et reprises, résultat d’exploitation, éléments financiers, résultat des activités ordinaires, résultat HAO, impôt et résultat net.
4. **Tableau de flux de trésorerie** : trésorerie d’ouverture et de clôture, capacité d’autofinancement globale (CAFG), variation du besoin en fonds de roulement opérationnel, flux opérationnels, d’investissement et de financement, emprunts, remboursements, dividendes et variation de trésorerie.
5. **Projet d’affectation du résultat** : réserve légale, report à nouveau et dividendes, selon les lignes renseignées.

Le document 2024 ajoute :

- une **distribution partielle de la prime d’émission** et le solde après distribution ;
- une **répartition des fonds propres** après affectation et après distribution ;
- les **distributions** liées à l’affectation et à la prime, le total distribué et un dividende brut unitaire.

Ce corpus ne contient pas de notes détaillées, d’échéanciers de dette, de ventilation complète des créances, de tableau des immobilisations, ni d’informations sectorielles ou de ratios déjà calculés.

## 4. Repères quantitatifs extraits

Montants en milliers de FCFA (kFCFA), sauf indication contraire. Les chiffres ci-dessous reproduisent les documents ; les écarts entre rubriques sont conservés et détaillés à la section 5.

| Exercice | Chiffre d’affaires annuel publié | Total actif / passif | Résultat net au compte de résultat |
|---:|---:|---:|---:|
| 2022 | 45 464 126 | 54 851 509 | 153 483 |
| 2023 | 38 214 973 | 50 701 178 | 3 075 971 |
| 2024 | 30 694 517 | 61 061 747 | 18 595 275 |

La valeur du chiffre d’affaires 2023 dans le compte de résultat est 38 214 972 kFCFA, alors que la section annuelle donne 38 214 973 kFCFA. Les baisses annuelles indiquées sont de 16 % en 2023 et 20 % en 2024. Les rubriques 5 à 7 du document 2024 sont explicitement exprimées en FCFA, alors que les sections 1 à 4 sont en milliers de FCFA.

## 5. Évaluation de la qualité et contrôles à prévoir

### Écarts constatés

| Contrôle | Valeurs observées | Conséquence pour VANTIQ |
|---|---|---|
| Chiffre d’affaires 2023 | 38 214 973 dans la section annuelle 2023 et en comparatif annuel 2024 ; 38 214 972 dans les comptes de résultat 2023 et le comparatif 2024 | Écart de 1 kFCFA ; garder les observations par rubrique et signaler l’écart, sans arbitrage automatique. |
| Résultat net 2023 | 3 075 972 au bilan 2023/2024 ; 3 075 971 au compte de résultat 2023/2024 | Écart de 1 kFCFA. |
| Résultat des activités ordinaires 2022 | 779 803 dans le PDF 2022 ; 779 804 en comparatif du PDF 2023. EBIT (−203 064) + résultat financier (982 869) donne 779 805. | Variations d’une ou deux unités selon la rubrique/source ; conserver la source et une alerte de rapprochement. |
| Résultat des activités ordinaires 2024 | 4 340 485 publié ; résultat d’exploitation (−882 181) + résultat financier (5 222 667) donne 4 340 486. | Écart arithmétique de 1 kFCFA. |
| Trésorerie de clôture 2022 | Flux : −13 249 654 ; trésorerie actif moins trésorerie passif du bilan : 275 025 − 13 524 680 = −13 249 655. | Écart de 1 kFCFA. |
| Trésorerie de clôture 2023 | Flux 2023 : −10 527 540, cohérent avec l’ouverture −13 249 654 et la variation 2 722 114 ; bilan net : 3 329 − 10 530 871 = −10 527 542. L’ouverture 2024 est aussi −10 527 542. Le comparatif 2023 du PDF 2024 affiche −10 527 542, alors que son ouverture et sa variation donnent −10 527 540. | Écart de 2 kFCFA non arbitré ; le flux 2023 se réconcilie en interne, tandis que bilan et comparatif 2024 concordent sur l’autre montant. |
| Trésorerie de clôture 2024 | Flux : 18 831 391 ; bilan net : 21 384 793 − 2 553 403 = 18 831 390. | Écart de 1 kFCFA. |

Les bilans présentent des totaux actif et passif égaux dans les trois exercices. Les contrôles de sommes de plusieurs sous-totaux du compte de résultat concordent à la précision affichée ; les écarts ci-dessus montrent toutefois que les rapprochements entre lignes, rubriques et exercices doivent rester visibles.

### Risques de lecture et de modélisation

- **OCR 2023 :** le scan est lisible, mais l’OCR confond certains chiffres, séparateurs, signes négatifs et libellés. Le texte OCR seul ne suffit pas à valider une extraction financière. Prévoir une revue par une personne et conserver un statut de vérification par observation.
- **Disposition des tableaux :** le compte de résultat et les flux affichent simultanément des colonnes de charges/produits ou de flux ; une extraction linéaire peut associer un montant au mauvais libellé ou à la mauvaise période.
- **Signes :** les négatifs sont parfois imprimés par un tiret séparé à gauche du montant. Normaliser le signe après vérification de la cellule, sans le déduire d’une extraction texte aplatie.
- **Absence, tiret et zéro :** certaines lignes sont vides ou marquées d’un tiret. Les distinguer d’un zéro explicitement imprimé, d’une valeur non présente dans le document et d’une valeur illisible.
- **Unités :** les sections 1 à 4 sont en milliers de FCFA. Les rubriques 5 à 7 de 2024 passent aux FCFA. Les montants d’affectation de 2022/2023 apparaissent sous « Montants » sans unité propre. L’utilisateur estime qu’il s’agit de FCFA ; l’extraction retient cette hypothèse (échelle 1) avec un statut à vérifier.
- **Libellés :** la ligne de variation de stock est présentée du côté des charges en 2022/2023 et comme « Production stockée » du côté produits en 2024, avec des signes opposés selon les rubriques. Une correspondance sémantique doit être documentée, en gardant le libellé source.
- **Précision :** les états principaux sont arrondis au millier de FCFA, alors que certaines données détaillées de 2024 sont données au FCFA. Ne pas calculer d’écarts à la FCFA entre ces niveaux de précision.

## 6. Conception recommandée du jeu de données

Conserver les PDF d’origine en lecture seule et bâtir une table de faits au **format long** : une ligne par valeur publiée, rubrique, exercice et emplacement source. Ainsi, un même indicateur figurant au bilan et au compte de résultat demeure deux observations traçables.

| Champ | Exemple | Rôle |
|---|---|---|
| `entity_id` | `FILTISAC_CI` | Identifiant stable de l’entité |
| `fiscal_year` | `2024` | Exercice auquel la valeur se rapporte |
| `statement` | `income_statement` | État ou section source |
| `metric_code` | `net_income` | Code canonique défini dans le dictionnaire |
| `reported_label` | `Résultat Net` | Libellé exact du document |
| `amount_reported` | `18595275` | Montant numérique tel qu’imprimé, après interprétation du signe |
| `currency_code` | `XOF` | Code devise ISO ; FCFA/XOF |
| `scale_to_xof` | `1000` | Multiplicateur vers le FCFA (1 pour FCFA, 1000 pour kFCFA) |
| `unit_label` | `kFCFA` | Unité de la valeur telle qu’indiquée ou état « à confirmer » |
| `period_role` | `current` / `comparative` | Rôle de la colonne dans le document |
| `source_document_id` | nom de fichier ou identifiant stable | Lien au PDF d’origine |
| `page_number` / `section` | `1` / `3- COMPTE DE RESULTAT` | Localisation vérifiable |
| `raw_value` | `- 10 527 540` | Chaîne source avant normalisation |
| `extraction_method` | `pdf_text`, `ocr`, `manual` | Méthode de collecte |
| `verification_status` | `reviewed`, `needs_review` | État du contrôle humain |
| `missing_status` | `reported`, `dash`, `blank`, `not_present`, `illegible` | Sémantique des valeurs absentes |

Ajouter une table **documents** avec nom de fichier, empreinte SHA-256, pages, exercice, dates de création si disponibles, format de page, mode texte/scanné et méthode de traitement. L’empreinte est à calculer au chargement, elle n’est pas fournie dans ce rapport.

Règles recommandées :

1. Garder les montants source dans leur unité et leur signe publiés ; calculer séparément une valeur convertie en XOF si nécessaire.
2. Conserver les lignes comparatives comme des observations attribuées au PDF où elles apparaissent ; ne pas remplacer silencieusement une valeur par celle d’un autre exercice.
3. Préférer le document de l’exercice comme source primaire de cet exercice et utiliser les colonnes comparatives des autres documents comme contrôles croisés.
4. Préserver le libellé et le texte brut, en plus du code canonique. Journaliser toute décision de mappage ou de correction.
5. Ne pas imputer les lignes absentes ou en tiret à zéro sans règle métier validée.
6. Calculer des contrôles de bilan, de sous-totaux, de variations et de rapprochement entre bilan et flux ; stocker le résultat et la tolérance, sans altérer les données publiées.

Le dictionnaire des champs de provenance, des indicateurs et des codes de valeurs manquantes est disponible dans [data-dictionary.md](../../docs/data-dictionary.md).

## 7. Passage à la Data Extraction

Une extraction pilote au format long, `filtisac_financial_data.csv`, conserve les valeurs courantes et comparatives visibles dans les trois PDF, y compris les comparatifs 2021 du document 2022. Les écarts, incertitudes d’unité et risques de lecture sont consignés dans `extraction_anomalies.csv`, avec la méthode et le statut de vérification dans chaque ligne. Ces fichiers contiennent les données détaillées et restent locaux ; ils ne sont pas distribués avec le dépôt. Le détail de couverture et les limites de revue figurent dans [extraction-quality-report.md](extraction-quality-report.md).

La validation comptable et la confirmation des unités non explicites restent à effectuer avant de figer le dataset ou de calculer des ratios.
