# Méthodologie financière

Ce document décrit les règles de calcul, les statuts de qualité et les limites analytiques implémentés dans `financial_engine/`.

## Provenance et référentiel

Les formules et règles de qualité ci-dessous sont documentées dans les modules Python de `financial_engine/`. Le moteur lit par défaut `data/processed/validation/filtisac_financial_data_clean.csv` et produit `data/processed/financial/financial_metrics.csv` ainsi que `data/processed/financial/financial_analysis_report.md`. La répartition des statuts et les chiffres de performance FILTISAC présentés plus bas sont repris d’analyses antérieures fondées sur ces données locales et sur les états financiers décrits dans [`validation-history.md`](validation-history.md). Ils n’ont pas été recalculés lors de cette mise à jour documentaire : ce sont des instantanés historiques, et les données nécessaires ne sont pas distribuées dans un clone Git propre.

Les états examinés indiquent que les comptes suivent les normes comptables en vigueur, mais ne nomment pas précisément le référentiel ni le caractère individuel ou consolidé des comptes ([profil documentaire](../archive/phase1/data-understanding.md)). Les mentions SYSCOHADA dans le code et ci-dessous désignent la nomenclature de travail et les formules de proxy utilisées par VANTIQ ; elles ne certifient pas la conformité des états de FILTISAC à ce référentiel. Les proxies concernés restent `conditional` et ne sont pas assimilés aux ratios standard.

## 1. Principes fondamentaux

- **Source unique :** le moteur consomme exclusivement `data/processed/validation/filtisac_financial_data_clean.csv` et utilise la colonne normalisée `amount_xof` (en XOF entiers ou décimaux exacts selon l'unité confirmée).
- **Arithmétique exacte :** tous les calculs utilisent `decimal.Decimal` (`ROUND_HALF_UP` à 4 décimales pour l'affichage des ratios et pourcentages ; montants XOF conservés exacts).
- **Étanchéité des natures :** les montants monétaires (`monetary_amount`), les pourcentages (`percentage`) et les montants par action (`per_share_amount`) ne sont jamais mélangés.
- **Zéro imputation :** un tiret (`dash`) ou une cellule vide (`blank`) n'est jamais remplacé par `0`. Si un poste requis manque, l'indicateur est `unavailable`.
- **Unités non confirmées :** toute observation dont `unit_confirmed != "true"` ou `is_isolated == "true"` (notamment les affectations 2022 et 2023) est exclue (`excluded`).
- **Priorité documentaire :** pour un exercice `N`, la source primaire (`is_primary_source == "true"`) prime sur la colonne comparative d'un PDF ultérieur. L'usage d'une colonne comparative seule (ex. FY2021) ou la détection d'une divergence inter-documents dégrade le statut en `conditional`.
- **Propagation des anomalies :** toute observation touchée par une anomalie bloquante Phase 2 (`blocking_failure`) ou un écart mineur (`minor_difference`) ne peut jamais produire un indicateur `reliable`.

## 2. Statuts de qualité

| Statut | Signification | Conditions |
| --- | --- | --- |
| `reliable` | Fiable sans réserve majeure | Toutes les observations sont primaires, confirmées, sans anomalie bloquante ni signal méthodologique (ex. dominance HAO, proxy SYSCOHADA, pro forma). |
| `conditional` | Calculé sous réserve explicite | Données comparatives seules (FY2021), anomalie bloquante/mineure Phase 2 (`A003`, `A006`), signal de prudence HAO, proxy de liquidité SYSCOHADA, hypothèse pro forma ou montant proposé non encore payé. |
| `unavailable` | Non calculable faute de données | Poste comptable absent (ex. échéances `< 12 mois` de dette financière, Capex brut, exercice N-1 manquant pour moyennes/croissances FY2021). |
| `excluded` | Calcul méthodologiquement invalide | Division par zéro, base N-1 négative pour un taux de croissance %, résultat net négatif pour `cash_conversion_ratio`, capitaux propres négatifs pour `gearing`/`debt_to_equity`, ou unité non confirmée. |

Répartition de l’instantané historique sur FILTISAC CI (**48 indicateurs × 4 exercices = 192 lignes** ; non recalculée pour cette mise à jour) :
- `reliable` : **30**
- `conditional` : **104**
- `unavailable` : **50**
- `excluded` : **8**

## 3. Catalogue méthodologique des 5 familles d'indicateurs

### 3.1 Rentabilité (`profitability.py`)
- `ebitda_margin` = `ebitda_ebe / revenue_statement × 100`
- `operating_margin` = `operating_income / revenue_statement × 100`
- `net_margin` = `net_income_income_statement / revenue_statement × 100`
- `roa` = `net_income_income_statement / avg(total_assets[N-1], total_assets[N]) × 100`
- `operating_roa` = `operating_income / avg(total_assets[N-1], total_assets[N]) × 100` *(ajout Phase 3.2 : isole la rentabilité économique opérationnelle)*
- `ordinary_roa` = `ordinary_activities_result / avg(total_assets[N-1], total_assets[N]) × 100` *(ajout Phase 3.2 : intègre le résultat financier hors HAO)*
- `roe` = `net_income_income_statement / avg(shareholders_equity[N-1], shareholders_equity[N]) × 100`
- `dividend_payout_ratio` = `abs(dividend_proposed) / appropriation_net_income × 100` *(préfère `appropriation_net_income` en FCFA exacts lorsque disponible — ex. `OBS-0349` en FY2024 — afin d'éviter le mélange kFCFA/FCFA ; sinon repli sur `net_income_income_statement`)*
- `total_distribution_ratio` = `total_proposed_distribution / appropriation_net_income × 100` *(distingue dividendes sur bénéfice, remboursement de prime d'émission et distribution totale ; mentionne explicitement le caractère **proposé** et non payé)*

**Règle de prudence HAO (Phases 3.2 et 3.2.1) :**
Lorsque `abs(hao_result) > abs(operating_income)`, les indicateurs `net_margin`, `roa` et `roe` ne sont jamais classés `reliable` (dégradés en `conditional`). Conformément à la Phase 3.2.1, cette règle est documentée comme une **heuristique de prudence non causale** : la note de qualité distingue explicitement la dominance relative (`|HAO| > |EBIT|`) de la **contribution signée réelle** (`HAO / Résultat net`, ex. `-385,27 %` en FY2022 où le HAO est négatif, contre `+101,44 %` en FY2024 où le HAO explique la totalité du bénéfice net). Les montants publiés ne sont jamais modifiés.

### 3.2 Liquidité et BFR (`liquidity.py`)
- `syscohada_short_term_liquidity_proxy` = `(inventory + receivables_and_similar + cash_assets) / (operating_liabilities + cash_liabilities)` *(toujours `conditional`)*
- `syscohada_quick_liquidity_proxy` = `(receivables_and_similar + cash_assets) / (operating_liabilities + cash_liabilities)` *(toujours `conditional`)*
- `current_ratio` et `quick_ratio` : **maintenus `unavailable`** tant qu'une observation vérifiée de dette financière à moins d'un an (`short_term_financial_debt`) n'est pas disponible dans les états financiers. Les proxies SYSCOHADA mentionnent explicitement : (i) l'exclusion des échéances `< 12 mois` de dettes financières, (ii) l'absence de segmentation des créances par nature/liquidité, (iii) la non-équivalence avec les ratios standard.
- `net_cash` = `cash_assets - cash_liabilities` *(bilan ; FY2023 classé `conditional` par propagation de `A006`)*
- `working_capital_bfr` = `inventory + receivables_and_similar - operating_liabilities` *(BFR global bilan, distinct de la variation du BFR du TFT)*
- `operating_working_capital_bfr` : `unavailable` (faute de ventilation exploitation / hors exploitation au bilan).

### 3.3 Solvabilité et pro forma post-distribution (`solvency.py`)
- `shareholders_equity` = `share_capital + premiums_and_reserves + net_income_balance` *(avant affectation)*
- `financial_debt` = `financial_debt` *(dettes financières stables, hors trésorerie-passif)*
- `gross_financial_debt` = `financial_debt + cash_liabilities`
- `net_financial_debt` = `financial_debt + cash_liabilities - cash_assets` = `financial_debt - net_cash` *(garantit l'absence de double comptage de `cash_liabilities`)*
- `gearing` = `net_financial_debt / shareholders_equity` *(exclu si capitaux propres `<= 0`)*
- `debt_to_equity` = `financial_debt / shareholders_equity`
- `gross_debt_to_equity` = `gross_financial_debt / shareholders_equity`
- `financial_autonomy` = `shareholders_equity / total_assets × 100`
- **Bloc pro forma post-distribution FY2024 (ajout Phase 3.2, réconcilié en Phase 3.2.1) :**
  - `proposed_earnings_dividend` (`18 616 936 800 XOF`), `proposed_share_premium_distribution` (`9 600 000 000 XOF`), `proposed_total_distribution` (`28 216 936 800 XOF`)
  - `pro_forma_post_distribution_equity` = `15 237 219 786 XOF` *(publié dans la section affectation en FCFA exacts ; voir réconciliation des `586 XOF` d'arrondi bilan kFCFA dans [validation-history.md](validation-history.md))*
  - `pro_forma_net_cash_after_distribution` = `net_cash - proposed_total_distribution` = `-9 385 546 800 XOF` *(calculé uniquement sous l'hypothèse explicite d'un décaissement 100 % en trésorerie ; ne constitue pas des états financiers 2025 réels)*.

### 3.4 Flux de trésorerie (`cash_flow.py`)
- `operating_cash_flow`, `investing_cash_flow`, `financing_cash_flow` *(flux publiés du TFT)*
- `cash_flow_before_financing` = `operating_cash_flow + investing_cash_flow` *(renommé depuis `free_cash_flow` en Phase 3.2 car `investing_cash_flow` inclut des cessions d'actifs exceptionnelles)*
- `free_cash_flow_organic_capex` : `unavailable` tant que le Capex brut (acquisitions d'immobilisations) n'est pas isolé des produits de cession.
- `cash_conversion_ratio` = `operating_cash_flow / net_income_income_statement` *(exclu si RN `<= 0` ; `conditional` si HAO dominant)*
- `ebitda_cash_conversion` = `operating_cash_flow / ebitda_ebe` *(calculé uniquement si EBE `> 0`, toujours `conditional` en tant que proxy de conversion opérationnelle ; en FY2024, la valeur `9,222x` est assortie d'une réserve explicite citant `OBS-0321`, variation favorable du BFR TFT de `+4 365 764 000 XOF` soit `100,02 %` du CFO, ne démontrant pas une capacité récurrente de génération de trésorerie)*.

### 3.5 Croissance (`growth.py`)
- Pour chaque agrégat clé (`revenue`, `ebitda`, `operating_income`, `net_income`, `total_assets`, `financial_debt`, `net_financial_debt`), le moteur calcule systématiquement la **variation absolue en XOF** (`*_change_xof`) et, lorsque la base N-1 est strictement positive, le **taux de croissance en %** (`*_growth`).
- Lorsque la base N-1 est négative ou nulle (ex. EBIT 2021–2022, RN 2021), le taux en % est `excluded` mais la variation absolue en XOF est préservée.

## 4. Clé de lecture financière de l'exercice FY2024 (FILTISAC CI)

L'audit indépendant (Phase 3.1) et les corrections (Phases 3.2 / 3.2.1) imposent de distinguer strictement la performance récurrente de la performance exceptionnelle en FY2024 :
- **Activité et exploitation en net recul :** le chiffre d'affaires recule de `-19,68 %` (`38,21 Md` → `30,69 Md XOF`), l'EBE de `-84,06 %` (`2,97 Md` → `0,47 Md XOF`, marge `1,54 %`), et le résultat d'exploitation bascule en perte à `-882,2 M XOF` (`operating_roa = -1,58 %`).
- **Résultat financier positif (`+5,22 Md XOF`) :** porte le résultat des activités ordinaires à `+4,34 Md XOF` (`ordinary_roa = +7,77 %`).
- **Résultat net tiré par le HAO (`+18,86 Md XOF`) :** le résultat net atteint `18,60 Md XOF` (`+504,53 %`, `roa = 33,28 %` classé `conditional`), mais le HAO représente `+101,44 %` du résultat net. **La cause économique exacte du HAO et des flux d'investissement positifs (`+27,70 Md XOF`) ne figure pas dans les PDF synthétiques** et requiert les annexes comptables, le rapport de gestion 2024 et le rapport des commissaires aux comptes.
- **Distribution proposée supérieure au résultat net :** `28,22 Md XOF` (`151,74 %` du RN) dont `9,60 Md XOF` de prime d'émission, ramenant les capitaux propres pro forma de `43,45 Md` à `15,24 Md XOF`.
