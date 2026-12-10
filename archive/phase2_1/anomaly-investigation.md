# VANTIQ — Phase 2.1 : Investigation ciblée des anomalies financières (FILTISAC CI)

**Périmètre :** vérification visuelle des trois PDF originaux de `data/raw/filtisac/` (rendus à 300 dpi + extraction de texte pour les PDF 2022 et 2024) et calculs arithmétiques déterministes sur les observations existantes.  
**Principe strict :** aucun fichier de données existant n'a été modifié ; aucune valeur n'a été corrigée ni arbitrée sans preuve documentaire.  
**Jeu d'observations ciblées :** `phase2_1_targeted_observations.csv` (85 observations extraites sans altération de `filtisac_financial_data_clean.csv`).

---

## 1. Investigation de la trésorerie 2023 (`A006` — `ISSUE-CASH-2023`)

### 1.1 Vérification visuelle des montants publiés

Tous les montants ci-dessous ont été relus directement sur les rendus 300 dpi des PDF originaux (page 1 de chaque document ; en-tête général `ETATS FINANCIERS AU 31/12/2023 (en milliers de F.CFA)` et `ETATS FINANCIERS AU 31/12/2024 (en milliers de F.CFA)`).

| Poste vérifié | Document source | Page | Section | Colonne | Valeur exacte publiée | Unité | `observation_id` |
|---|---|---:|---|---|---:|---|---|
| Trésorerie nette d'ouverture 2023 | `20240513_-_etats_financiers_-_exercice_2023_-_filtisac_ci.pdf` | 1 | `4- TABLEAU DE FLUX DE TRESORERIE` | Exercice 2023 | `- 13 249 654` | kFCFA | `OBS-0291` |
| Variation de trésorerie 2023 | `20240513_-_etats_financiers_-_exercice_2023_-_filtisac_ci.pdf` | 1 | `4- TABLEAU DE FLUX DE TRESORERIE` | Exercice 2023 | `2 722 114` | kFCFA | `OBS-0313` |
| Trésorerie nette de clôture 2023 (flux) | `20240513_-_etats_financiers_-_exercice_2023_-_filtisac_ci.pdf` | 1 | `4- TABLEAU DE FLUX DE TRESORERIE` | Exercice 2023 | `- 10 527 540` | kFCFA | `OBS-0315` |
| Trésorerie Actif 2023 (bilan) | `20240513_-_etats_financiers_-_exercice_2023_-_filtisac_ci.pdf` | 1 | `2- BILAN` | Exercice 2023 | `3 329` | kFCFA | `OBS-0051` |
| Trésorerie passif 2023 (bilan) | `20240513_-_etats_financiers_-_exercice_2023_-_filtisac_ci.pdf` | 1 | `2- BILAN` | Exercice 2023 | `10 530 871` | kFCFA | `OBS-0065` |
| Trésorerie nette 2023 calculée au bilan (`Actif − Passif`) | PDF 2023 & PDF 2024 (`OBS-0051`/`OBS-0065` et `OBS-0080`/`OBS-0094`) | 1 | `2- BILAN` | Exercice 2023 | **`- 10 527 542`** (calculé : `3 329 − 10 530 871`) | kFCFA | `OBS-0051`, `OBS-0065`, `OBS-0080`, `OBS-0094` |
| Trésorerie nette d'ouverture 2023 (comparatif) | `20250523_-_etats_financiers_-_exercice_2024_-_filtisac_ci.pdf` | 1 | `4- TABLEAU DE FLUX DE TRESORERIE` | Exercice 2023 | `- 13 249 654` | kFCFA | `OBS-0318` |
| Variation de trésorerie 2023 (comparatif) | `20250523_-_etats_financiers_-_exercice_2024_-_filtisac_ci.pdf` | 1 | `4- TABLEAU DE FLUX DE TRESORERIE` | Exercice 2023 | `2 722 114` | kFCFA | `OBS-0340` |
| Valeur comparative de clôture 2023 (flux) | `20250523_-_etats_financiers_-_exercice_2024_-_filtisac_ci.pdf` | 1 | `4- TABLEAU DE FLUX DE TRESORERIE` | Exercice 2023 | `- 10 527 542` | kFCFA | `OBS-0342` |
| Trésorerie d'ouverture 2024 | `20250523_-_etats_financiers_-_exercice_2024_-_filtisac_ci.pdf` | 1 | `4- TABLEAU DE FLUX DE TRESORERIE` | Exercice 2024 | `- 10 527 542` | kFCFA | `OBS-0317` |

### 1.2 Diagnostic sur l'origine de l'écart de 2 kFCFA

- **Erreur d'extraction : exclue.** La lecture visuelle à 300 dpi confirme sans ambiguïté le chiffre final `0` dans le PDF 2023 (`- 10 527 540`) et le chiffre final `2` dans le PDF 2024 (`- 10 527 542`), tant en clôture comparative 2023 qu'en ouverture 2024. Les montants extraits en Phase 1 sont fidèles aux documents originaux.
- **Différence de publication inter-documents : confirmée.** Entre la publication 2023 et le comparatif 2023 repris dans le PDF 2024, la ligne `Trésorerie nette au 31 décembre` passe de `- 10 527 540 kFCFA` à `- 10 527 542 kFCFA` (soit `-2 kFCFA`), sans qu'aucune note explicative ne figure sur la page.
- **Incohérence comptable / arithmétique non résolue à la source : confirmée.**
  - Dans le **PDF 2023**, le tableau de flux est cohérent en interne (`-13 249 654 + 2 722 114 = -10 527 540`), mais diverge de `2 kFCFA` de la trésorerie nette du bilan (`3 329 − 10 530 871 = -10 527 542`).
  - Dans le **PDF 2024**, la clôture comparative 2023 (`-10 527 542`) est alignée sur le bilan 2023 et sur l'ouverture 2024 (`-10 527 542`), mais rompt l'équilibre interne de la colonne 2023 du tableau de flux (`-13 249 654 + 2 722 114 = -10 527 540 ≠ -10 527 542`, écart de `+2 kFCFA`, supérieur à la tolérance d'arrondi de `1,5 kFCFA`).
  - À noter que l'ouverture 2023 (`-13 249 654`) reprend la clôture des flux 2022 qui présentait déjà un écart de `1 kFCFA` avec le bilan 2022 (`-13 249 655`, anomalie `A005`). Sans les états détaillés au franc CFA ni les notes annexes, il est impossible de déterminer si l'écart de `2 kFCFA` provient d'un cumul d'arrondis sur des sous-postes ou d'une reprise directe du solde bilanciel dans le comparatif 2024 sans ajustement de la variation. **Aucun arbitrage automatique n'est effectué.**

### 1.3 Regroupement des contrôles sous l'identifiant commun `ISSUE-CASH-2023`

Les contrôles individuels de `financial_validation_checks.csv` sont tous conservés sans suppression et rattachés au problème unique **`ISSUE-CASH-2023`** (lien Phase 1 : `A006`) :

| `issue_group_id` | `check_id` | Statut Phase 2 | Écart | Tolérance | Rôle dans le diagnostic |
|---|---|---|---:|---:|---|
| `ISSUE-CASH-2023` | `CASH-BS-CF-FY2023-D2023` | `blocking_failure` | `-2 kFCFA` | `1,5 kFCFA` | Divergence bilan (`-10 527 542`) vs flux (`-10 527 540`) dans le PDF 2023. |
| `ISSUE-CASH-2023` | `CF-CLOSE-FY2023-D2024` | `blocking_failure` | `+2 kFCFA` | `1,5 kFCFA` | Rupture d'équilibre interne du comparatif 2023 dans le PDF 2024 (`-10 527 540` calculé vs `-10 527 542` publié). |
| `ISSUE-CASH-2023` | `XD-net_cash_closing-FY2023-D2023vD2024` | `blocking_failure` | `+2 kFCFA` | `1 kFCFA` | Divergence inter-documents de la clôture 2023 (PDF 2023 vs PDF 2024). |
| `ISSUE-CASH-2023` | `CF-OPEN-XD-FY2024-D2024` | `blocking_failure` | `-2 kFCFA` | `1 kFCFA` | Ouverture 2024 (`-10 527 542`) vs clôture primaire 2023 du PDF 2023 (`-10 527 540`). |
| `ISSUE-CASH-2023` | `CF-CLOSE-FY2023-D2023` | `pass` | `0 kFCFA` | `1,5 kFCFA` | Confirme que le TFT 2023 s'équilibre en interne dans le PDF 2023. |
| `ISSUE-CASH-2023` | `CASH-BS-CF-FY2023-D2024` | `pass` | `0 kFCFA` | `1,5 kFCFA` | Confirme que le comparatif 2023 du PDF 2024 concorde avec le bilan 2023. |
| `ISSUE-CASH-2023` | `CF-OPEN-FY2024-D2024` | `pass` | `0 kFCFA` | `1 kFCFA` | Confirme la continuité clôture 2023 → ouverture 2024 au sein du PDF 2024. |

---

## 2. Investigation des nouveaux emprunts 2024 (`ISSUE-SIGN-DEBT-2024`)

### 2.1 Vérification exacte dans le PDF 2024

- **Document :** `data/raw/filtisac/20250523_-_etats_financiers_-_exercice_2024_-_filtisac_ci.pdf`, page 1, section `4- TABLEAU DE FLUX DE TRESORERIE` (partie droite, colonne `Exercice 2024`).
- **Libellé exact imprimé :** **`Nouv. Emprunts`**.
- **Montant exact imprimé :** **`- 661 845`** kFCFA (`OBS-0331`).
- **Ligne immédiatement inférieure :** **`Remboursement d'emprunts`** — cellule **vide** (`OBS-0333`, `blank`) en 2024, alors qu'en colonne `Exercice 2023` la ligne `Nouv. Emprunts` est vide (`OBS-0332`) et `Remboursement d'emprunts` porte `- 858 487` (`OBS-0334`).

### 2.2 Cohérence du signe négatif avec la convention du tableau

- **Convention de signe du tableau de flux :** dans les trois PDF (2022, 2023, 2024), les encaissements sont positifs et les décaissements négatifs. En particulier, sur la colonne `Exercice 2021` du PDF 2022 (seul exercice où les deux lignes sont renseignées simultanément), `Nouv. Emprunts` est **positif** (`+2 000 000 kFCFA`, `OBS-0280`) et `Remboursement d'emprunts` est **négatif** (`-936 111 kFCFA`, `OBS-0282`).
- **Cohérence arithmétique dans les sous-totaux 2024 : oui.** Le montant `- 661 845 kFCFA` est repris tel quel en `Flux de Tréso. provenant du financement par les capitaux étrangers` (`- 661 845`, `OBS-0335`), s'additionne aux `Dividendes versés` (`- 2 045 042`, `OBS-0327`) pour former `Flux de Tréso. provenant des activités de financement` (`- 2 706 887`, `OBS-0337`), qui s'intègre avec son signe négatif dans `VARIATION DE TRESORERIE` (`4 364 937 + 27 700 883 − 2 706 887 = 29 358 933`). Il s'agit donc bien d'une **sortie nette de trésorerie**.
- **Éclairage bilanciel (sans arbitrage) :** au bilan du PDF 2024 (page 1, `2- BILAN`), `Dettes financières` passe de `4 201 704 kFCFA` en 2023 (`OBS-0090`) à `3 531 444 kFCFA` en 2024 (`OBS-0089`), soit une baisse de **`-670 260 kFCFA`**, cohérente en sens et en ordre de grandeur avec une sortie nette liée aux emprunts (l'écart de `8 415 kFCFA` n'est pas explicable sans tableau de variation de la dette en annexe).
- **Conclusion :** le signe négatif est **cohérent avec la convention de flux** (décaissement) et les sous-totaux du tableau, mais **incohérent avec le libellé** `Nouv. Emprunts`. Cela suggère une probable saisie sur la ligne du dessus (décalage d'une ligne par rapport à `Remboursement d'emprunts`, restée vide) ou une présentation en flux net d'emprunts. **Le montant (`-661 845`) et le libellé source sont conservés strictement sans modification.**

---

## 3. Investigation des unités des tableaux d'affectation 2022 et 2023 (`A008` / `A009` — `ISSUE-UNIT-APPROP-22-23`)

### 3.1 Observations examinées

- **PDF 2022** (page 1, section `5- PROJET D'AFFECTATION DU RESULTAT`, en-tête de colonne : `MONTANTS`) : `Réserve légale` = vide (`OBS-0343`), `Report à nouveau` = `- 1 160 695` (`OBS-0344`), `Dividendes` = `-` (`OBS-0345`).
- **PDF 2023** (page 1, section `5- PROJET D'AFFECTATION DU RESULTAT`, en-tête de colonne : `MONTANTS`) : `Réserve légale` = vide (`OBS-0346`), `Report à nouveau` = `- 1 007 211` (`OBS-0347`), `Dividendes` = `2 045 042` (`OBS-0348`).
- **PDF 2024** (page 1, section `5- Projet d'affectation du résultat`, en-tête de colonne : **`(FCFA)`**) : `Résultat de l'exercice` = `18 595 275 179` (`OBS-0349`), `Dividendes bruts` = `(18 616 936 800)` (`OBS-0351`), `Report à nouveau des exercices antérieurs` = `23 717 503` (`OBS-0352`), `Report à nouveau` = `2 055 882` (`OBS-0353`).

### 3.2 Distinction stricte entre preuve documentaire, indices arithmétiques et hypothèse non confirmée

| Niveau de preuve | Éléments constatés | Portée |
|---|---|---|
| **Preuve documentaire** | 1. L'en-tête général des PDF 2022 et 2023 (page 1) indique `ETATS FINANCIERS AU 31/12/AAAA (en milliers de F.CFA)`.<br>2. La section 5 des PDF 2022 et 2023 affiche uniquement `MONTANTS` sans mention d'unité locale.<br>3. Dans le PDF 2024 (page 1), bien que l'en-tête général reste `(en milliers de F.CFA)`, les sections 5, 6 et 7 affichent explicitement **`(FCFA)`** au-dessus des montants. | **Aucune preuve documentaire directe** ne confirme formellement l'unité (FCFA ou kFCFA) de la section 5 en 2022 et 2023. Le contraste avec 2024 montre toutefois que l'émetteur mentionne explicitement `(FCFA)` lorsqu'il change d'unité en 2024. |
| **Indices arithmétiques** (déterministes) | 1. **Dividendes 2023 vs Dividendes versés 2024 :** `OBS-0348` (`2 045 042`, affectation 2023) vs `OBS-0327` (`- 2 045 042 kFCFA`, flux de trésorerie 2024) → **concordance exacte (`écart = 0`) sous hypothèse kFCFA**, contre un écart de `-2 042 996 958 FCFA` (rapport 1:1 000) sous hypothèse FCFA.<br>2. **Taux de distribution 2023 :** `2 045 042 / 3 075 971 = 66,48 %` du résultat net 2023 (`OBS-0207`) sous hypothèse kFCFA, contre `0,0665 %` sous hypothèse FCFA.<br>3. **Enchaînement du Report à nouveau 2022 → 2023 (sous hypothèse kFCFA) :** `RAN 2022 (-1 160 695) + Résultat net 2022 (+153 483, OBS-0151) = -1 007 212 kFCFA`, face à `RAN 2023 (-1 007 211, OBS-0347)` → **écart de `-1 kFCFA`** (compatible avec l'arrondi au millier).<br>4. **Enchaînement du Report à nouveau 2023 → 2024 (sous hypothèse kFCFA) :** `RAN 2023 (-1 007 211) + Résultat net 2023 (+3 075 971, OBS-0207) − Dividendes 2023 (2 045 042, OBS-0348) = +23 718 kFCFA` (= `23 718 000 FCFA`), face au `Report à nouveau des exercices antérieurs` du projet 2024 en FCFA (`23 717 503 FCFA`, `OBS-0352`) → **écart de `+497 FCFA` (`0,497 kFCFA`)**, soit exactement dans l'arrondi au millier de FCFA (avec le résultat net bilan `OBS-0059` = `3 075 972`, écart de `+1 497 FCFA`). | Quatre indices arithmétiques indépendants convergent **très fortement en faveur de l'unité `kFCFA`** pour les tableaux d'affectation 2022 et 2023. *(Constat sémantique additionnel : cet enchaînement suggère aussi que la ligne `Report à nouveau` en 2022 et 2023 correspond au report antérieur avant affectation, et non après affectation — point à vérifier sur les procès-verbaux d'AG.)* |
| **Hypothèse non confirmée** | L'hypothèse provisoire `FCFA (échelle 1)` retenue en Phase 1 (`A008` / `A009`) **n'est pas confirmée** et est contredite par l'ensemble des recoupements arithmétiques ci-dessus. Réciproquement, l'unité `kFCFA` reste fondée sur des indices arithmétiques et l'en-tête global, sans confirmation écrite locale. | **L'unité n'est pas tranchée automatiquement.** Les 6 observations (`OBS-0343` à `OBS-0348`) restent isolées (`amount_xof` vide) jusqu'à confirmation sur une source primaire complète (procès-verbaux d'assemblée générale ou états financiers détaillés). |

---

## 4. Analyse de la variation du résultat net 2024 (`ISSUE-NI-BRIDGE-2024`)

### 4.1 Tableau comparatif 2022–2024 (sources primaires, en kFCFA)

Valeurs issues des documents primaires de chaque exercice (`D2022/FY2022`, `D2023/FY2023`, `D2024/FY2024`, page 1 de chaque PDF). Les écarts de 1 kFCFA déjà recensés en Phase 1 (`A001` sur le CA 2023, `A002` sur le résultat net 2023, `A003`/`A004` sur le RAO) sont signalés en note sans arbitrage.

| Indicateur | 2022 (kFCFA) | 2023 (kFCFA) | 2024 (kFCFA) | Variation 2023 → 2024 (kFCFA) | Variation 2023 → 2024 (%) | `observation_id` (2022 / 2023 / 2024) |
|---|---:|---:|---:|---:|---:|---|
| Chiffre d'affaires (section 1 — annuel) | `45 464 126` | `38 214 973`¹ | `30 694 517` | `-7 520 456` | `-19,68 %` | `OBS-0001` / `OBS-0005` / `OBS-0009` |
| Chiffre d'affaires (compte de résultat) | `45 464 126` | `38 214 972`¹ | `30 694 517` | `-7 520 455` | `-19,68 %` | `OBS-0113` / `OBS-0169` / `OBS-0225` |
| Excédent brut d'exploitation (EBE) | `1 157 524` | `2 969 988` | `473 316` | `-2 496 672` | `-84,06 %` | `OBS-0131` / `OBS-0187` / `OBS-0243` |
| Résultat d'exploitation | `-203 064` | `1 601 400` | `-882 181` | `-2 483 581` | `-155,09 %` | `OBS-0137` / `OBS-0193` / `OBS-0249` |
| Résultat financier | `982 869` | `1 832 610` | `5 222 667` | `+3 390 057` | `+184,99 %` | `OBS-0143` / `OBS-0199` / `OBS-0255` |
| Résultat des activités ordinaires (RAO) | `779 803`² | `3 434 010` | `4 340 485`³ | `+906 475` | `+26,40 %` | `OBS-0145` / `OBS-0201` / `OBS-0257` |
| Résultat HAO | `-591 320` | `10 000` | `18 862 687` | `+18 852 687` | `+188 526,87 %` | `OBS-0147` / `OBS-0203` / `OBS-0259` |
| Impôt sur le résultat (signé) | `-35 000` | `-368 039` | `-4 607 897` | `-4 239 858` | `-1 152,01 %` | `OBS-0149` / `OBS-0205` / `OBS-0261` |
| Résultat net (compte de résultat) | `153 483` | `3 075 971`⁴ | `18 595 275` | `+15 519 304` | `+504,53 %` | `OBS-0151` / `OBS-0207` / `OBS-0263` |
| Flux de trésorerie d'exploitation (opérationnel) | `-810 754` | `5 141 341` | `4 364 937` | `-776 404` | `-15,10 %` | `OBS-0271` / `OBS-0297` / `OBS-0323` |

*Notes : ¹ `A001` (écart de 1 kFCFA entre CA section 1 et CA compte de résultat en 2023). ² `A003` (RAO 2022 = `779 803` dans PDF 2022 vs `779 804` en comparatif PDF 2023). ³ `A004` (`-882 181 + 5 222 667 = 4 340 486` vs `4 340 485` publié). ⁴ `A002` (résultat net bilan 2023 = `3 075 972`, `OBS-0059`, vs `3 075 971` au compte de résultat).*

### 4.2 Décomposition arithmétique de la variation du résultat net 2023 → 2024

Entre 2023 et 2024, le résultat net au compte de résultat augmente de **`+15 519 304 kFCFA`** (de `3 075 971` à `18 595 275 kFCFA`, soit `+504,53 %`). Sa décomposition exacte est :

| Composante de la variation (2023 → 2024) | Impact (kFCFA) | Part de la variation nette (`+15 519 304`) | Lecture arithmétique |
|---|---:|---:|---|
| Variation du résultat d'exploitation | `-2 483 581` | `-16,00 %` | Passe de `+1 601 400` à `-882 181` (contraction de l'EBE de `-2 496 672` sur un CA en baisse de `-7 520 455`). |
| Variation du résultat financier | `+3 390 057` | `+21,84 %` | Produits financiers en hausse (`3 537 950 → 6 169 664`, `+2 631 714`, `OBS-0197`/`OBS-0253`) et charges financières en baisse (`1 705 340 → 946 997`, `-758 343`, `OBS-0195`/`OBS-0251`). |
| Écart d'arrondi RAO 2024 (`A004`) | `-1` | `0,00 %` | `-2 483 581 + 3 390 057 = +906 476` vs variation publiée du RAO `+906 475`. |
| **Sous-total : variation du RAO** | **`+906 475`** | **`+5,84 %`** | La hausse du RAO s'explique entièrement par le résultat financier, qui compense la dégradation de l'exploitation. |
| **Variation du résultat HAO** | **`+18 852 687`** | **`+121,48 %`** | **Facteur principal** : le HAO passe de `10 000` (`OBS-0203`) à `18 862 687 kFCFA` (`OBS-0259`). |
| Variation de l'impôt sur le résultat | `-4 239 858` | `-27,32 %` | La charge d'impôt passe de `-368 039` (`OBS-0205`) à `-4 607 897 kFCFA` (`OBS-0261`). |
| **Total : variation du résultat net (CR)** | **`+15 519 304`** | **`100,00 %`** | `+906 475 + 18 852 687 − 4 239 858 = +15 519 304` (exact). |

### 4.3 Lecture prudente (sans conclusion non étayée sur la performance opérationnelle)

- **La hausse du résultat net 2024 ne traduit pas une amélioration de la performance opérationnelle :** au contraire, tous les indicateurs opérationnels reculent entre 2023 et 2024 — chiffre d'affaires `-19,68 %`, EBE `-84,06 %` (`2 969 988 → 473 316`), résultat d'exploitation devenu négatif (`+1 601 400 → -882 181`), flux de trésorerie d'exploitation `-15,10 %` (`5 141 341 → 4 364 937`).
- **Structure du flux de trésorerie d'exploitation 2024 :** la `CAFG` passe de `+5 433 111` (`OBS-0293`) à `-827 kFCFA` (`OBS-0319`) ; le flux opérationnel reste positif (`+4 364 937 kFCFA`, `OBS-0323`) uniquement grâce à une variation favorable du besoin en fonds de roulement opérationnel de `+4 365 764 kFCFA` (`OBS-0321`).
- **Éléments concomitants observés au bilan et dans les flux (sans interprétation spéculative) :** en 2024, le `Résultat HAO` (`+18 862 687 kFCFA`) coïncide avec un flux d'investissement fortement positif (`+27 700 883 kFCFA`, `OBS-0325`, contre `-1 560 740` en 2023) et une diminution des `Immobilisations financières` au bilan (`11 099 137 → 1 437 244 kFCFA`, soit `-9 661 893 kFCFA`, `OBS-0045`/`OBS-0073`). En l'absence de notes annexes, la nature exacte de l'opération HAO et des produits financiers n'est **pas documentée dans le corpus** et ne doit pas être inventée.
