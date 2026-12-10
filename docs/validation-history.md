# VANTIQ — Historique des Validations, Audits et Anomalies

Ce document synthétise l'ensemble des contrôles comptables, investigations visuelles, audits méthodologiques et vérifications documentaires conduits de la Phase 1 à la Phase 4.1.2. Aucune anomalie source n'a été corrigée silencieusement.

## 1. Registre des anomalies sources Phase 1 (`A001`–`A012`)

Les 374 observations extraites des 3 PDF FILTISAC CI (`data/processed/phase1/filtisac_financial_data.csv`) s'accompagnent de 12 anomalies consignées dans `data/processed/phase1/extraction_anomalies.csv`. Le tableau ci-dessous reprend fidèlement ce registre (corrigé en Phase 4.3 : la version 4.1.2 de cette section contenait des descriptions erronées pour `A001`–`A005`, `A007` et `A012`).

| ID | Exercice | Type (registre) | Valeurs sources publiées | Écart | Sévérité / statut | Contrôles Phase 2 liés |
| --- | --- | --- | --- | --- | --- | --- |
| `A001` | 2023 | Écart inter-états (chiffre d'affaires) | Section 1 : `38 214 973` ; compte de résultat : `38 214 972` kFCFA (écart reproduit dans le comparatif du PDF 2024) | 1 kFCFA | medium / open | `XS-REV-FY2023-D2023`, `XS-REV-FY2023-D2024` (minor) |
| `A002` | 2023 | Écart inter-états (résultat net) | Bilan : `3 075 972` ; compte de résultat : `3 075 971` kFCFA (reproduit dans le comparatif 2024) | 1 kFCFA | medium / open | `XS-NI-FY2023-D2023`, `XS-NI-FY2023-D2024` (minor) |
| `A003` | 2022 | Inter-documents et arithmétique (RAO) | PDF 2022 : `779 803` ; comparatif PDF 2023 : `779 804` ; recalcul `-203 064 + 982 869 = 779 805` kFCFA | 2 kFCFA vs source ; 1 kFCFA vs comparatif | medium / open | `IS-RAO-FY2022-D2022` (**blocking**), `IS-RAO-FY2022-D2023`, `IS-NET-FY2022-D2023`, `XD-ordinary_activities_result-FY2022-D2022vD2023` (minor) |
| `A004` | 2024 | Arithmétique (RAO) | Publié : `4 340 485` ; recalcul `-882 181 + 5 222 667 = 4 340 486` kFCFA | 1 kFCFA | low / open | `IS-RAO-FY2024-D2024` (minor) |
| `A005` | 2022 | Rapprochement trésorerie bilan / flux | Flux : `-13 249 654` ; bilan : `275 025 − 13 524 680 = -13 249 655` kFCFA | 1 kFCFA | low / open | `CASH-BS-CF-FY2022-D2022`, `CASH-BS-CF-FY2022-D2023` (minor) |
| `A006` | 2023 | Inter-documents et rapprochement trésorerie | Clôture flux PDF 2023 : `-10 527 540` ; bilan 2023 : `-10 527 542` ; comparatif PDF 2024 : `-10 527 542` kFCFA | 2 kFCFA | medium / open | 4 contrôles **blocking** (voir § 3.1, `ISSUE-CASH-2023`) |
| `A007` | 2024 | Rapprochement trésorerie bilan / flux | Flux : `18 831 391` ; bilan : `21 384 793 − 2 553 403 = 18 831 390` kFCFA | 1 kFCFA | low / open | `CASH-BS-CF-FY2024-D2024` (minor) |
| `A008` | 2022 | Unité non confirmée (affectation) | Tableau titré uniquement « MONTANTS » ; `Report à nouveau` = `- 1 160 695` | — | medium / provisional | Voir § 3.3 (`ISSUE-UNIT-APPROP-22-23`) |
| `A009` | 2023 | Unité non confirmée (affectation) | Tableau titré uniquement « MONTANTS » ; `- 1 007 211` et `2 045 042` | — | medium / provisional | Voir § 3.3 (`ISSUE-UNIT-APPROP-22-23`) |
| `A010` | 2024 | Incohérence de libellé source | Section 6 : « prime d'émission » ; section 7 : « prime de mission » | Libellé seul | low / open | — (libellé source conservé tel quel) |
| `A011` | 2023 | Risque scan / OCR | PDF 2023 = une page raster sans couche texte | — | medium / reviewed | Valeurs numériques Phase 1 transcrites avec revue visuelle ; OCR utilisé comme aide de navigation |
| `A012` | 2024 | Précision et unité (affectation) | Compte de résultat : `18 595 275` kFCFA ; affectation : `18 595 275 179` FCFA | 0,179 kFCFA après conversion | low / open | Comparaison uniquement après conversion explicite ; aucun montant ajusté |

> Les contrôles `minor_difference` `IS-RAO-FY2021-D2022`, `IS-NET-FY2021-D2022` et `AP-EQ-BS-FY2024-D2024` ne sont rattachés à aucune anomalie du registre Phase 1. Le signe de `Nouv. Emprunts` 2024 (`SIGN-new_borrowings-FY2024-D2024`, minor) relève de l'investigation Phase 2.1 `ISSUE-SIGN-DEBT-2024` et **non** d'une anomalie `A0xx`.

## 2. Validation comptable déterministe (Phase 2)

Le script `scripts/validate_financial_data.py` exécute **308 contrôles comptables déterministes** et vérifie automatiquement l'alignement à 100 % entre `docs/data-dictionary.md` et les CSV Phase 1 :
- **Réussis (`pass`) :** 229
- **Réussis sous réserve (`pass_conditional`) :** 23
- **Écarts mineurs (`minor_difference`) :** 16
- **Anomalies bloquantes (`blocking_failure`) :** 5 (`IS-RAO-FY2022-D2022` lié à `A003` ; `CASH-BS-CF-FY2023-D2023`, `CF-CLOSE-FY2023-D2024`, `XD-net_cash_closing-FY2023-D2023vD2024`, `CF-OPEN-XD-FY2024-D2024` liés à `A006`)
- **Non exécutables faute de données (`not_executable`) :** 35 (ex. comparatifs 2021 sans PDF 2021, 2024 sans PDF 2025, affectations 2022–2023 isolées)

Sorties reproductibles : `data/processed/validation/filtisac_financial_data_clean.csv`, `financial_validation_checks.csv`, `DATA_VALIDATION_REPORT.md`.

## 3. Investigations ciblées (Phase 2.1 — Archives `archive/phase2_1/`)

### 3.1 Trésorerie 2023 — `ISSUE-CASH-2023` (`A006`)
La vérification visuelle à 300 dpi a **exclu une erreur d'extraction** et confirmé une **différence de publication inter-documents** ainsi qu'une **incohérence arithmétique non résolue à la source** :
- **PDF 2023, TFT :** ouverture `-13 249 654` (`OBS-0291`) + variation `2 722 114` (`OBS-0313`) = clôture publiée **`-10 527 540` kFCFA** (`OBS-0315`) ; le TFT 2023 s'équilibre en interne.
- **PDF 2023, bilan :** Trésorerie actif `3 329` (`OBS-0051`) − Trésorerie passif `10 530 871` (`OBS-0065`) = **`-10 527 542` kFCFA**.
- **PDF 2024 :** clôture comparative 2023 (`OBS-0342`) et ouverture 2024 (`OBS-0317`) = **`-10 527 542` kFCFA**, alors que l'ouverture et la variation comparatives 2023 du même PDF donnent `-10 527 540` (rupture d'équilibre interne de `+2 kFCFA`).
- L'ouverture 2023 reprend la clôture des flux 2022, déjà en écart de 1 kFCFA avec le bilan 2022 (`A005`). Sans états détaillés ni notes annexes, l'origine de l'écart ne peut pas être déterminée ; **aucun arbitrage n'est effectué**.
- **Impact :** écart de **2 kFCFA** (`2 000 XOF`), soit environ `0,000014 %` de la dette financière nette 2023. Les 4 contrôles bloquants et 3 contrôles réussis concernés sont regroupés sous `ISSUE-CASH-2023` ; les ratios 2023 touchés sont classés `conditional`.

### 3.2 Nouveaux emprunts 2024 — `ISSUE-SIGN-DEBT-2024`
- **Source :** PDF 2024, page 1, section `4- TABLEAU DE FLUX DE TRESORERIE`, colonne `Exercice 2024` : libellé exact **`Nouv. Emprunts`**, montant **`- 661 845` kFCFA** (`OBS-0331`) ; la ligne `Remboursement d'emprunts` est **vide** en 2024 (`OBS-0333`), alors qu'en 2023 c'est `Nouv. Emprunts` qui est vide et `Remboursement d'emprunts` qui porte `- 858 487`.
- **Convention de signe :** encaissements positifs, décaissements négatifs (en 2021, `Nouv. Emprunts` = `+2 000 000`, `Remboursement d'emprunts` = `-936 111`).
- **Sous-totaux :** `- 661 845` est repris dans le flux de financement par capitaux étrangers (`OBS-0335`) puis, avec les dividendes versés (`- 2 045 042`), dans le flux de financement total **`- 2 706 887` kFCFA** (`OBS-0337`), intégré à la variation de trésorerie (`4 364 937 + 27 700 883 − 2 706 887 = 29 358 933`).
- **Conclusion Phase 2.1 :** signe **cohérent avec la convention de flux et les sous-totaux**, mais **incohérent avec le libellé** (probable décalage d'une ligne ou flux net d'emprunts). Au bilan, les dettes financières baissent de `-670 260` kFCFA (`4 201 704 → 3 531 444`). Montant et libellé conservés sans modification.

### 3.3 Unités des tableaux d'affectation 2022 et 2023 — `ISSUE-UNIT-APPROP-22-23` (`A008`, `A009`)
- **Preuve documentaire :** aucune unité locale n'est imprimée dans la section 5 des PDF 2022 et 2023 (en-tête `MONTANTS` seul) ; l'en-tête général de ces PDF indique `(en milliers de F.CFA)` ; en 2024, les sections 5 à 7 portent explicitement `(FCFA)`.
- **Hypothèse du registre Phase 1 :** `A008`/`A009` consignent une **hypothèse provisoire FCFA (échelle 1) formulée par l'utilisateur**, statut `provisional`, à confirmer.
- **Indices arithmétiques Phase 2.1 (contraires à cette hypothèse, en faveur du kFCFA) :** (1) dividendes 2023 proposés `2 045 042` = dividendes versés dans le TFT 2024 `- 2 045 042` kFCFA (écart nul) ; (2) taux de distribution 2023 de `66,48 %` en kFCFA contre `0,0665 %` en FCFA ; (3) enchaînement report à nouveau 2022 → 2023 : `-1 160 695 + 153 483 = -1 007 212` vs `-1 007 211` publié ; (4) enchaînement 2023 → 2024 : `-1 007 211 + 3 075 971 − 2 045 042 = 23 718` kFCFA **calculé**, vs `23 717 503` FCFA publié en 2024 (écart de `497 FCFA`).
- **Décision :** **unité non tranchée** jusqu'à confirmation sur une source primaire complète (procès-verbaux d'AG ou états détaillés). Les 6 observations `OBS-0343` à `OBS-0348` restent isolées (`amount_xof` vide) et exclues du moteur financier.

### 3.4 Pont arithmétique du résultat net 2024 — `ISSUE-NI-BRIDGE-2024`
Entre FY2023 (`3 075 971` kFCFA) et FY2024 (`18 595 275` kFCFA), la hausse de **`+15 519 304` kFCFA** (`+504,53 %`) se décompose exactement en :
- Variation du résultat HAO : **`+18 852 687` kFCFA** (`+121,48 %` de la variation totale)
- Variation du résultat financier : **`+3 390 057` kFCFA** (`+21,84 %`)
- Variation du résultat d'exploitation : **`-2 483 581` kFCFA** (`-16,00 %`)
- Variation de l'impôt : **`-4 239 858` kFCFA** (`-27,32 %`)
- Écart d'arrondi RAO 2024 (`A004`) : `-1` kFCFA

Les indicateurs opérationnels reculent (CA `-19,68 %`, EBE `-84,06 %`, résultat d'exploitation négatif). La nature de l'opération HAO n'est pas documentée dans le corpus.

## 4. Revue financière indépendante et corrections (Phases 3.1, 3.2 et 3.2.1)

- **Phase 3.1 :** audit indépendant des 37 indicateurs v1 ; identification des limites sur ROA/ROE pollués par le HAO, libellé `free_cash_flow`, proxies de liquidité SYSCOHADA sans dettes financières `< 12 mois`, mélange kFCFA/FCFA sur les dividendes 2024, et absence de vue pro forma post-distribution.
- **Phase 3.2 :** implémentation des 48 indicateurs (192 lignes) dans `financial_engine/`, avec les corrections méthodologiques validées.
- **Phase 3.2.1 :**
  1. **Réconciliation exacte des `586 XOF` sur les capitaux propres pro forma FY2024 :** l'écart apparent entre le bilan kFCFA pré-distribution (`43 454 156 000 XOF`) moins la distribution proposée (`28 216 936 800 XOF`) = `15 237 219 200 XOF` et les capitaux propres pro forma publiés en FCFA exacts (`15 237 219 786 XOF`) est intégralement expliqué par les **arrondis au millier de FCFA du bilan** (`+500 XOF` sur le capital, `-907 XOF` sur les primes et réserves, `-179 XOF` sur le résultat net = **`-586 XOF`**, résidu final **`0 XOF`** en FCFA exacts).
  2. **Règle HAO :** reformulée comme heuristique de prudence non causale avec affichage systématique de la contribution signée `HAO / RN`.
  3. **Conversion EBE / CFO (`9,222x` en FY2024) :** réserve renforcée citant `OBS-0321` (`+4 365 764 000 XOF` de variation favorable du BFR TFT, soit `100,02 %` du CFO).

## 5. Audit et correction documentaire (Phases 4.1 et 4.1.1)

- **Couverture réelle :** vérification directe via PyMuPDF confirmant `1 / 1` page réelle (`100 %`) sur chacun des 3 PDF FILTISAC CI.
- **OCR français (`fra`) :** remplacement de `eng` par `fra` (Tesseract 5.3.4) faisant progresser la confiance moyenne sur le scan 2023 de `81,45 %` à `85,25 %` et réduisant les mots `< 65 %` de `14,83 %` à `9,94 %`.
- **Séparation `raw_text` / `normalized_text`** et distinction stricte `duplicate_file` vs `duplicate_page`.

## 6. Rationalisation du dépôt (Phase 4.1.2)

- Audit exhaustif de 78 fichiers ; l’inventaire détaillé reste dans l’archive de travail et n’est pas distribué. La phase a promu `financial_engine_v3/` en `financial_engine/`, conservé la v1 localement, rangé les données sous `data/processed/` et comparé les empreintes avant/après réorganisation. Le rapport historique complet est conservé localement avec les autres éléments de travail.
