# VANTIQ — Dictionnaire de données

Ce dictionnaire définit les champs de provenance et les indicateurs visibles dans les trois états financiers FILTISAC CI 2022–2024. Les règles de calcul associées sont décrites dans la [méthodologie financière](financial-methodology.md).

## 1. Convention d’enregistrement

Le jeu recommandé est une table de faits longue : chaque observation garde son état, son exercice, son libellé source, son unité et sa provenance. `amount_reported` correspond au nombre tel qu’affiché après lecture du signe ; `raw_value` conserve la forme originale. Une valeur comparative publiée dans le PDF 2024 est une observation dont `fiscal_year` vaut 2023 et dont le document source reste le PDF 2024.

La devise publiée est le franc CFA de l’UEMOA (**XOF**). `scale_to_xof` vaut `1000` pour les rubriques exprimées en milliers de FCFA et `1` pour les FCFA. Ne pas convertir ni agréger avant d’avoir fixé les unités, la période et le périmètre.

## 2. Champs de provenance et de contrôle

| Champ | Type recommandé | Définition / règle |
|---|---|---|
| `entity_id` | chaîne | Identifiant stable ; valeur initiale `FILTISAC_CI`. |
| `entity_name` | chaîne | Nom affiché par la société dans le document : FILTISAC S.A. |
| `fiscal_year` | entier | Exercice de la valeur (2022, 2023 ou 2024), pas l’année de création du PDF. |
| `period_end` | date | Date de clôture, visible comme 31/12/AAAA ; stocker au format ISO `AAAA-MM-JJ`. |
| `statement` | enum/chaîne | `annual_revenue`, `balance_sheet`, `income_statement`, `cash_flow`, `earnings_appropriation`, `share_premium_distribution` ou `distribution_summary`. |
| `metric_code` | chaîne | Code stable d’indicateur, choisi dans la section 3. Ne pas coder le libellé complet comme identifiant. |
| `reported_label` | chaîne | Libellé français exact, accents et casse inclus autant que possible. |
| `amount_reported` | décimal nullable | Nombre imprimé avec son signe interprété et séparateurs retirés. Pas de conversion d’unité. Garder le montant en décimal même si les valeurs vues sont entières. |
| `currency_code` | chaîne | `XOF` pour les montants FCFA. |
| `scale_to_xof` | entier | `1000` pour les milliers de FCFA ; `1` pour FCFA. Le FCFA normalisé s’obtient par multiplication. |
| `unit_label` | chaîne | Unité explicitement indiquée ou hypothèse annotée : `kFCFA`, `FCFA`, `FCFA/action`, `%` ou `FCFA (hypothèse à confirmer)`. |
| `period_role` | enum | `current` pour la colonne de l’exercice présenté ; `comparative` pour l’exercice antérieur affiché dans le même PDF. |
| `source_document_id` | chaîne | Nom de fichier exact ou identifiant documentaire permanent. |
| `page_number` | entier | Numéro de page PDF, ici `1`. |
| `section` | chaîne | Titre ou numéro de section imprimé. |
| `raw_value` | chaîne nullable | Cellule originale transcrite, p. ex. `- 10 527 540`, `—`, `-` ou vide. Sert à l’audit de normalisation. |
| `extraction_method` | enum | `pdf_text+manual_visual`, `ocr+manual_visual` ou `manual_visual`. Le premier indique une extraction texte relue visuellement ; le second, un OCR utilisé comme aide puis vérifié sur l’image. |
| `verification_status` | enum | `reviewed`, `needs_review` ou `unverified`. À utiliser au niveau de l’observation. |
| `missing_status` | enum nullable | `reported`, `dash`, `blank`, `not_present`, `illegible`. N’utiliser `reported` que si un montant a bien été lu. |
| `quality_note` | chaîne nullable | Écart de rapprochement, ambiguïté de libellé, différence de précision ou décision de mappage documentée. |

## 3. Indicateurs financiers

Les codes ci-dessous décrivent les postes présents dans le corpus. Pour plusieurs états, un même indicateur (ex. résultat net) apparaît à plusieurs endroits ; conserver une ligne par emplacement et différencier via `statement` et `reported_label`.

### Chiffre d’affaires annuel

| Code | Libellés source / définition | Unité source |
|---|---|---|
| `revenue` | Chiffre d’affaires annuel de la section 1 ou de la ligne chiffre d’affaires du compte de résultat. Les deux emplacements peuvent différer d’une unité. | kFCFA |
| `revenue_change` | Variation absolue du chiffre d’affaires sur un an. | kFCFA |
| `revenue_change_pct` | Variation publiée en pourcentage. Stocker comme pourcentage numérique, p. ex. `-20`, ou choisir et documenter une convention décimale unique. | % |

### Bilan

Tous les postes de bilan sont en kFCFA.

| Code | Libellé source | Définition |
|---|---|---|
| `intangible_assets` | Immobilisations incorporelles | Valeur portée à l’actif. |
| `tangible_assets` | Immobilisations corporelles | Valeur portée à l’actif. |
| `financial_assets` | Immobilisations financières | Valeur portée à l’actif. |
| `inventory` | Stocks | Stocks comptabilisés à la clôture. |
| `receivables_and_similar` | Créances et emplois assimilés | Agrégat publié ; détail non fourni. |
| `cash_assets` | Trésorerie Actif | Trésorerie du côté actif. |
| `total_assets` | TOTAL ACTIF | Total publié de l’actif. |
| `share_capital` | Capital social | Capital présenté au passif. |
| `premiums_and_reserves` | Primes et réserves | Agrégat publié au passif ; détail disponible en partie dans les rubriques 2024 en FCFA. |
| `net_income_balance` | Résultat net de l’exercice | Résultat net présenté dans le bloc passif. Le code distinct permet de préserver l’écart éventuel avec le compte de résultat. |
| `financial_debt` | Dettes financières | Agrégat de dette financière publié. |
| `operating_liabilities` | Dettes d’exploitation | Agrégat publié ; détail non fourni. |
| `cash_liabilities` | Trésorerie passif | Trésorerie/passif de trésorerie présenté au passif. |
| `total_liabilities_and_equity` | TOTAL PASSIF | Total publié du passif. |

### Compte de résultat

Tous les postes de cette section sont en kFCFA. Préserver le signe affiché ; les postes de charges restent des observations de charges, même lorsque leur montant source est positif.

| Code | Libellés source / définition |
|---|---|
| `purchases_merchandise` | Achats de marchandises. |
| `purchases_materials_and_other` | Achats de matières & autres achats. |
| `inventory_change_expense` | Variation de stock, présentée du côté des charges en 2022 et 2023. |
| `inventory_change_income` | Variation de stock, présentée du côté des produits en 2022 et 2023. Conserver séparément de la ligne côté charges jusqu’à validation de la correspondance et du signe. |
| `stored_production` | Production stockée, libellé côté produits en 2024 ; garder distinct du code précédent jusqu’à validation de la correspondance comptable et du signe. |
| `transport_expense` | Transports. |
| `external_services` | Services extérieurs. |
| `taxes_and_duties` | Impôts et taxes d’exploitation. Distinguer de `income_tax`. |
| `other_expenses` | Autres charges. |
| `expense_total` | TOTAL dans le bloc des charges. |
| `revenue_statement` | Chiffre d’affaires inscrit dans le bloc produits du compte de résultat. Distinguer de la section chiffre d’affaires annuel pour conserver les écarts. |
| `operating_subsidies` | Subvention d’exploitation. Les cellules vues sont vides ; ne pas assimiler à un zéro. |
| `capitalized_production` | Production immobilisée. |
| `other_income` | Autres produits. |
| `charge_transfers` | Transferts de charges. |
| `income_total` | TOTAL dans le bloc des produits. |
| `value_added` | Valeur ajoutée. |
| `personnel_expense` | Charges de personnel. |
| `ebitda_ebe` | Excédent brut d’exploitation (EBE). Conserver le libellé et la valeur publiée. |
| `depreciation_and_provisions` | Dotations aux amortissements et provisions. |
| `provision_reversals` | Reprises de provisions. |
| `operating_income` | Résultat d’exploitation. |
| `financial_expenses` | Charges financières. |
| `financial_income` | Produits financiers. |
| `financial_result` | Résultat financier. |
| `ordinary_activities_result` | Résultat des activités ordinaires. |
| `hao_result` | Résultat HAO (libellé du document ; HAO désigne généralement le hors activités ordinaires, à rattacher au référentiel confirmé). |
| `income_tax` | Impôt sur le résultat. Les valeurs apparaissent avec un signe négatif dans les états. |
| `net_income_income_statement` | Résultat Net au compte de résultat. Garder distinct du résultat net au bilan. |

### Tableau de flux de trésorerie

Tous les postes sont en kFCFA. Le signe négatif représente une sortie ou un solde négatif comme imprimé.

| Code | Libellé source / définition |
|---|---|
| `net_cash_opening` | Trésorerie nette au 1er janvier. |
| `cafg` | Capacité d’autofinancement globale. Garder le sigle source ; la définition selon le référentiel devra être confirmée. |
| `operating_working_capital_change` | Variation du BF lié aux activités opérationnelles. BF est conservé tel que libellé et peut être développé en besoin en fonds de roulement après confirmation. |
| `operating_cash_flow` | Flux de trésorerie provenant des activités opérationnelles. |
| `investing_cash_flow` | Flux de trésorerie des activités d’investissement. |
| `dividends_paid` | Dividendes versés. |
| `equity_financing_cash_flow` | Flux de trésorerie provenant du financement par les capitaux propres. |
| `new_borrowings` | Nouveaux emprunts. |
| `borrowings_repayment` | Remboursement d’emprunts. |
| `foreign_capital_financing_flow` | Flux de trésorerie de financement par les capitaux étrangers, selon le libellé du document. |
| `financing_cash_flow` | Flux de trésorerie provenant des activités de financement. |
| `cash_change` | Variation de trésorerie. |
| `net_cash_closing` | Trésorerie nette au 31 décembre. |

### Affectation, prime et distributions

Les rubriques 2024 sont explicitement en FCFA (échelle 1). Les tableaux d’affectation 2022/2023 portent seulement l’en-tête « MONTANTS » ; l’unité n’y est pas répétée. À la demande de l’utilisateur, l’extraction pilote les traite provisoirement en FCFA (échelle 1), avec `unit_label=FCFA (hypothèse à confirmer)`, `verification_status=needs_review` et une note de provenance. Cette interprétation reste à confirmer sur une source plus complète ; si elle change, conserver `amount_reported` et modifier l’échelle ainsi que la note.

| Code | Libellés source / définition |
|---|---|
| `legal_reserve_allocation` | Réserve légale / dotation à la réserve légale. |
| `retained_earnings_opening` | Report à nouveau des exercices antérieurs, lorsque distingué. |
| `retained_earnings_closing` | Report à nouveau après affectation. |
| `dividend_proposed` | Dividendes ou dividendes bruts dans le projet d’affectation. Distinguer du flux de dividendes versés. |
| `appropriation_net_income` | Résultat de l’exercice repris dans le projet d’affectation. |
| `share_premium` | Prime d’émission avant distribution. |
| `share_premium_distribution` | Distribution partielle de la prime d’émission. |
| `share_premium_after_distribution` | Prime d’émission après distribution. |
| `equity_capital_after_allocation` | Capital dans la répartition des fonds propres après affectation. |
| `equity_share_premium_after_allocation` | Prime d’émission dans la répartition des fonds propres. |
| `equity_legal_reserve` | Réserve légale dans la répartition des fonds propres. |
| `equity_other_reserves` | Autres réserves dans la répartition des fonds propres. |
| `equity_free_reserves` | Réserves libres dans la répartition des fonds propres. |
| `equity_retained_earnings` | Report à nouveau dans la répartition des fonds propres. |
| `equity_total` | Fonds propres après affectation ou après distribution ; différencier via le libellé de section/contexte. |
| `result_allocation_distribution` | Distribution relative à l’affectation du résultat. |
| `premium_distribution` | Distribution partielle de prime d’émission (le libellé « prime de mission » apparaît dans le récapitulatif 2024, probablement une coquille ; conserver le libellé original et annoter). |
| `total_distribution` | Total distribution publié. |
| `gross_dividend_per_share` | Dividende brut unitaire, en FCFA par action ; son unité diffère d’un montant agrégé. |

## 4. Valeurs manquantes et signes

| Cas source | Représentation recommandée | Règle |
|---|---|---|
| Montant imprimé et lu | `missing_status=reported` et `amount_reported` numérique | Garder la chaîne en `raw_value`. |
| Tiret explicite (`-`, `—`) | `amount_reported=null`, `missing_status=dash` | Ne pas convertir en 0 avant confirmation de la convention du document. |
| Cellule vide sous un libellé | `amount_reported=null`, `missing_status=blank` | Distinguer de la ligne absente du document. |
| Indicateur non présent dans l’exercice / tableau | `missing_status=not_present` | Ne pas compléter par zéro. |
| Valeur illisible ou OCR ambigu | `missing_status=illegible`, `verification_status=needs_review` | Garder l’extrait OCR et demander une vérification visuelle. |
| Valeur négative | Nombre signé, p. ex. `-10527540` ; forme originale dans `raw_value` | Vérifier la position du tiret dans la cellule du tableau avant normalisation. |

## 5. Convention de période comparative

Une ligne doit porter l’exercice de la valeur, et non seulement l’exercice du PDF. Exemple : le PDF 2024 contient des valeurs 2024 et 2023. La ligne comparative 2023 a `fiscal_year=2023`, `period_role=comparative` et `source_document_id` correspondant au PDF 2024. L’observation de la publication 2023 correspondante conserve son document et `period_role=current`. Cette duplication est intentionnelle et permet les contrôles de cohérence entre publications.
