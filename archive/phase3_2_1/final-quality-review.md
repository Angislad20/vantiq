# VANTIQ — Phase 3.2.1 : Revue qualité finale (`financial_engine_v3`)

**Périmètre :** audit ciblé final de `financial_engine_v3/` et de `financial_metrics_phase3_2.csv` sans reconstruction du moteur et sans modification des fichiers des phases précédentes (Phases 1 à 3.1 vérifiées octet par octet via `sha256sum`).  
**Tableau de réconciliation chiffré :** `PHASE3_2_1_RECONCILIATION_CHECKS.csv`.

---

## 1. Réconciliation exacte de l'écart de `586 XOF` sur les capitaux propres pro forma FY2024

### Constat initial
- Capitaux propres pré-distribution (bilan, `kFCFA`) : **`43 454 156 000 XOF`** (`OBS-0083` + `OBS-0085` + `OBS-0087`)
- Distribution totale proposée (section 7, `FCFA`) : **`28 216 936 800 XOF`** (`OBS-0373`)
- Capitaux propres théoriques (`bilan − distribution`) : **`15 237 219 200 XOF`**
- Capitaux propres pro forma publiés (section 6, `FCFA`) : **`15 237 219 786 XOF`** (`OBS-0367`)
- **Écart constaté : `-586 XOF`**

### Origine exacte identifiée à partir des observations sources (résiduel `0 XOF`)

L'écart de **`586 XOF`** est **intégralement expliqué au franc près** par les arrondis au millier de FCFA (`kFCFA`) des trois postes de capitaux propres du bilan (section 2) par rapport aux montants exacts en FCFA publiés dans les sections 5 et 6 du PDF 2024 (`data/raw/filtisac/20250523_-_etats_financiers_-_exercice_2024_-_filtisac_ci.pdf`, page 1) :

| Composante des capitaux propres pré-distribution FY2024 | Bilan en kFCFA (XOF) | Détail exact Section 5 en FCFA (XOF) | Écart (Bilan − Exact) | Observations sources |
|---|---:|---:|---:|---|
| Capital social | `8 814 838 000` | `8 814 837 500` | **`+500 XOF`** | `OBS-0083` vs `OBS-0354` |
| Primes, réserves & report à nouveau antérieur | `16 044 043 000` | `16 044 043 907`¹ | **`-907 XOF`** | `OBS-0085` vs `OBS-0355`, `OBS-0356`, `OBS-0357`, `OBS-0358`, `OBS-0352` |
| Résultat net de l'exercice | `18 595 275 000` | `18 595 275 179` | **`-179 XOF`** | `OBS-0087` vs `OBS-0349` (`A012`) |
| **Total capitaux propres pré-distribution** | **`43 454 156 000`** | **`43 454 156 586`** | **`-586 XOF`** | — |
| *(−) Distribution totale proposée* | `-28 216 936 800` | `-28 216 936 800` | `0 XOF` | `OBS-0373` |
| **Capitaux propres post-distribution** | **`15 237 219 200`** | **`15 237 219 786`** | **`-586 XOF`** | `OBS-0367` (publié : `15 237 219 786`) |

*¹ Somme exacte des composantes en FCFA avant affectation : Prime d'émission `13 195 301 270` (`OBS-0355`) + Réserve légale `1 762 967 500` (`OBS-0356`) + Autres réserves `688 894 272` (`OBS-0357`) + Réserves libres `373 163 362` (`OBS-0358`) + Report à nouveau antérieur `23 717 503` (`OBS-0352`) = `16 044 043 907 FCFA`. La troncature à `16 044 043 kFCFA` au bilan (`-907 XOF`) explique également l'écart mineur de `-1 kFCFA` constaté en Phase 2 sur `AP-EQ-BS-FY2024-D2024`.*

**Conclusion :** aucune erreur de calcul ni anomalie cachée ; le résiduel en FCFA exact est **`0 XOF`**. Aucune valeur source n'a été modifiée.

---

## 2. Vérification de la règle HAO (`abs(hao_result) > abs(operating_income)`)

Comportement vérifié sur l'ensemble des 4 exercices :

| Exercice | `operating_income` (XOF) | `hao_result` (XOF) | `financial_result` (XOF) | `net_income` (XOF) | `|HAO| > |EBIT|` | `|HAO| / |EBIT|` | Contribution signée `HAO / RN` | Lecture analytique |
|---|---:|---:|---:|---:|---|---:|---:|---|
| **FY2021** | `-1 048 575 000` | `-429 334 000` | `+215 573 000` | `-1 276 336 000` | `False` | `0,41x` | `+33,64 %` (de la perte) | Non déclenché (perte d'exploitation dominante). |
| **FY2022** | `-203 064 000` | `-591 320 000` | `+982 869 000` | `+153 483 000` | **`True`** | `2,91x` | **`-385,27 %`** | HAO **négatif** qui *réduit* le résultat net (le RN reste positif grâce au résultat financier `+982,9 M`). |
| **FY2023** | `+1 601 400 000` | `+10 000 000` | `+1 832 610 000` | `+3 075 971 000` | `False` | `0,01x` | `+0,33 %` | Non déclenché (HAO négligeable). |
| **FY2024** | `-882 181 000` | `+18 862 687 000` | `+5 222 667 000` | `+18 595 275 000` | **`True`** | `21,38x` | **`+101,44 %`** | HAO **positif massif** dépassant l'intégralité du résultat net. |

### Décision et ajustement ciblé appliqué
La règle est **conservée comme signal de prudence heuristique**, car elle détecte efficacement les deux exercices où le HAO domine le résultat d'exploitation (`FY2022` et `FY2024`). Pour éviter toute ambiguïté entre FY2022 (HAO négatif) et FY2024 (HAO positif), la note de `financial_engine_v3/profitability.py` (`_hao_dominance_flag`) a été précisée afin de :
- qualifier explicitement la règle de **« Signal de prudence HAO (heuristique non causale) »** ;
- afficher la **contribution signée `HAO / Résultat net`** (`-385,27 %` en FY2022 vs `+101,44 %` en FY2024) en plus de la dominance relative `|HAO| > |EBIT|`.

---

## 3. Audit de `ebitda_cash_conversion` (`CFO / EBE`)

| Exercice | `operating_cash_flow` (XOF) | `ebitda_ebe` (XOF) | `cafg` (XOF) | `operating_working_capital_change` (XOF) | `CFO / EBE` | Part `WCC / CFO` |
|---|---:|---:|---:|---:|---:|---:|
| FY2021 | `-275 455 000` | `670 716 000` | `491 674 000` | `-767 129 000` | `-0,4107x` | `+278,50 %` |
| FY2022 | `-810 754 000` | `1 157 524 000` | `1 697 441 000` | `-2 508 195 000` | `-0,7004x` | `+309,37 %` |
| FY2023 | `+5 141 341 000` | `2 969 988 000` | `5 433 111 000` | `-291 770 000` | `1,7311x` | `-5,67 %` |
| **FY2024** | **`+4 364 937 000`** (`OBS-0323`) | **`473 316 000`** (`OBS-0243`) | **`-827 000`** (`OBS-0319`) | **`+4 365 764 000`** (`OBS-0321`) | **`9,2220x`** | **`+100,02 %`** |

**Ajustement ciblé appliqué :** dans `financial_engine_v3/cash_flow.py`, lorsque `|operating_working_capital_change| >= 50 % × |operating_cash_flow|`, une **réserve BFR explicite** cite directement les observations `operating_working_capital_change` (`OBS-0321`, `+4 365 764 000 XOF`) et `cafg` (`OBS-0319`, `-827 000 XOF`) et précise que le ratio est fortement influencé par la variation du BFR et **ne démontre pas une capacité récurrente de génération de trésorerie**.

---

## 4. Contrôles de cohérence finaux sur les 192 lignes de `financial_metrics_phase3_2.csv`

| Contrôle vérifié | Résultat |
|---|---|
| Effectif total | **192 lignes** = **48 indicateurs** × **4 exercices** (`2021`, `2022`, `2023`, `2024`). |
| Répartition des statuts | `30 reliable`, `104 conditional`, `50 unavailable`, `8 excluded` (tous les `unavailable`/`excluded` ont `metric_value` vide ; tous les `reliable`/`conditional` ont une valeur `Decimal` non vide). |
| Formules, unités & provenance | 100 % des lignes renseignent `formula`, `unit`, `quality_status`, `quality_notes` ; 100 % des lignes chiffrées tracent `numerator_observation_ids`, `source_documents` et `source_sections`. |
| Absence de mélange `FCFA` / `kFCFA` non signalé | Un seul indicateur sur 192 combine `kFCFA` et `FCFA` : `pro_forma_net_cash_after_distribution` (FY2024), qui est explicitement classé `conditional` avec la mention `Précisions d'arrondi mixtes entre composantes (1 XOF, 1000 XOF)`. `dividend_payout_ratio` FY2024 utilise bien `OBS-0349` en FCFA exact (`0` mélange). |
| Absence d'imputation à zéro | Vérifié : aucune cellule `dash` ou `blank` n'est convertie en `0`. |
| Distinction proposé vs payé | Vérifié : les 5 indicateurs de distribution (`dividend_payout_ratio`, `total_distribution_ratio`, `proposed_*_xof`) et les 2 indicateurs pro forma mentionnent explicitement qu'il s'agit de distributions proposées / hypothèses pro forma, jamais inférées comme versées. |
| Préservation des phases précédentes | Vérifié octet par octet (`sha256sum`) sur les 13 livrables des Phases 1, 2, 2.1, 3 et 3.1. |
