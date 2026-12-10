# VANTIQ — Phase 3.1 : Independent Financial & Accounting Review (FILTISAC CI)

**Scope:** Independent methodological and accounting audit of the Phase 3 Financial Analysis Engine (`financial_metrics.csv`, `financial_analysis_report.md`, and `financial_engine/`), cross-checked against the original FY2022–FY2024 financial statements, `DATA_VALIDATION_REPORT.md`, and `anomaly-investigation.md`.  
**Review Policy:** Zero modifications to existing Phase 1, Phase 2, or Phase 3 data or code; no silent corrections; strict separation between **accounting facts**, **calculated results**, **assumptions**, and **interpretations**.  
**Companion Approval Matrix:** `PHASE3_1_INDICATOR_APPROVAL.csv` (37 rows, one per indicator).

---

## 1. Approval Summary Across All 37 Indicators

| Methodology Status | Count | Indicators |
|---|---:|---|
| **Approved** | **7** | `operating_cash_flow`, `ebitda_change_xof`, `ebitda_growth`, `total_assets_change_xof`, `total_assets_growth`, `financial_debt_change_xof`, `financial_debt_growth` |
| **Approved with limitations** | **22** | `ebitda_margin`, `operating_margin`, `roe`, `net_cash`, `working_capital_bfr`, `shareholders_equity`, `financial_debt`, `net_financial_debt`, `gearing`, `financial_autonomy`, `debt_to_equity`, `gross_debt_to_equity`, `investing_cash_flow`, `financing_cash_flow`, `cash_conversion_ratio`, `revenue_change_xof`, `revenue_growth`, `operating_income_change_xof`, `operating_income_growth`, `net_income_change_xof`, `net_income_growth`, `net_financial_debt_change_xof` |
| **Methodology needs revision** | **6** | `net_margin`, `roa`, `dividend_payout_ratio`, `current_ratio`, `quick_ratio`, `free_cash_flow` |
| **Not suitable with current data** | **2** | `operating_working_capital_bfr`, `free_cash_flow_organic_capex` |
| **Total** | **37** | **148 indicator-year rows** (`31 reliable`, `87 conditional`, `24 unavailable`, `6 excluded`) |

---

## 2. Thematic Accounting & Methodology Audit

### 2.1 Profitability (`profitability.py`)

- **Accounting facts:** P&L lines (`revenue_statement`, `ebitda_ebe`, `operating_income`, `net_income_income_statement`) are published in `kFCFA` for FY2021 (comparative) and FY2022–FY2024 (primary). Balance sheet equity and total assets are published pre-allocation in `kFCFA`. In FY2024, `hao_result` is `18,862,687 kFCFA` (`OBS-0259`) vs `operating_income` of `-882,181 kFCFA` (`OBS-0249`) and `net_income_income_statement` of `18,595,275 kFCFA` (`OBS-0263`).
- **ROA & ROE average balance verification:** Both `roa` and `roe` properly compute simple averages of opening and closing balances (`(N-1 + N) / 2`) for FY2022–FY2024 and properly mark FY2021 as `unavailable` (no FY2020 closing balance sheet). `roe` uses pre-allocation balance-sheet equity consistently across all years (`share_capital + premiums_and_reserves + net_income_balance`) with zero double counting.
- **Material distortion of FY2024 ROA (`33.28%`) and Net Margin (`60.58%`) — Critical Finding:**
  - *Calculated audit decomposition (average assets FY2024 = `55,881,462,500 XOF`):*
    - Headline **ROA** (`net_income / avg_assets`) = **`+33.2763%`** (marked `reliable` in Phase 3)
    - **Operating ROA** (`operating_income / avg_assets`) = **`-1.5787%`** (down from `+3.0343%` in FY2023)
    - **EBITDA / Avg Assets** = **`+0.8470%`** (down from `+5.6275%` in FY2023)
    - **Ordinary Activities ROA** (`RAO / avg_assets`) = **`+7.7673%`** (driven by `+5.22 Md XOF` financial result)
    - **HAO / Avg Assets** = **`+33.7548%`** (the HAO line alone exceeds total headline ROA!)
  - *Assessment:* Phase 3 applied an HAO-dominance conditional rule to `cash_conversion_ratio` (`|hao_result| > |operating_income|`), but **failed to apply the same rule to `net_margin`, `roa`, and `roe`**, leaving FY2024 `net_margin` (`60.58%`) and `roa` (`33.28%`) classified as **`reliable`**. In due diligence, presenting a `33.28%` ROA as `reliable` when Operating ROA is `-1.58%` is materially misleading.
  - *Recommendation:* Introduce **`operating_roa`** (`operating_income / average_total_assets`) and **`ordinary_roa`** (`ordinary_activities_result / average_total_assets`), and propagate the HAO-dominance `conditional` flag to `net_margin`, `roa`, and `roe`.
- **Dividend payout ratio (`dividend_payout_ratio`) — Revision Needed:**
  - Properly excludes FY2022 (`OBS-0345`) and FY2023 (`OBS-0348`) due to unconfirmed units (`A008`/`A009`).
  - However, in FY2024 it divides exact-FCFA `dividend_proposed` (`18,616,936,800 FCFA`, `OBS-0351`) by rounded kFCFA `net_income_income_statement` (`18,595,275,000 XOF`, `OBS-0263`) instead of exact-FCFA `appropriation_net_income` (`18,595,275,179 FCFA`, `OBS-0349`), creating avoidable mixed-precision noise (`A012`). It also omits the `9,600,000,000 FCFA` partial share premium distribution (`total_distribution = 28,216,936,800 FCFA = 151.74%` of net income).

### 2.2 Liquidity and Working Capital (`liquidity.py`)

- **Current Ratio & Quick Ratio — Methodology Needs Revision:**
  - *Assumption in Phase 3:* Short-term liabilities are approximated by `operating_liabilities + cash_liabilities` (marked `conditional`).
  - *Accounting critique:* Under SYSCOHADA synthetic statements, `financial_debt` (`5.12 Md` in 2022, `4.20 Md` in 2023, `3.53 Md XOF` in 2024) has **no maturity split** between `< 1 year` and `> 1 year`. Cash-flow repayments (`932 M` in 2022, `858 M` in 2023, `~662 M XOF` in 2024) demonstrate that a material portion of `financial_debt` matures within 12 months. Excluding current debt maturities **systematically overstates** both `current_ratio` and `quick_ratio`. Additionally, `receivables_and_similar` is an unsplit aggregate that may include non-operating or slow-moving items.
  - *Verdict:* Do **not** approve under standard `current_ratio` / `quick_ratio` labels without a debt maturity schedule; either relabel explicitly as `syscohada_short_term_liquidity_proxy` or withhold until maturity disclosures are obtained.
- **Net Cash (`net_cash`):** Exact SYSCOHADA definition (`cash_assets - cash_liabilities`), appropriately marked `conditional` across all years (comparative-only in 2021; `A005`/`A007` 1 kFCFA gaps in 2022/2024; `A006` 2 kFCFA blocking gap in 2023). **Approved with limitations.**
- **Balance-Sheet BFR (`working_capital_bfr`) vs Cash-Flow Working Capital Variation (`operating_working_capital_change`):**
  - *Accounting distinction:* `working_capital_bfr` (`inventory + receivables_and_similar - operating_liabilities`) is the **global balance-sheet BFR** satisfying the SYSCOHADA identity `FRNG - BFR_global = Trésorerie nette` (`20.42 Md` in 2021 → `23.98 Md` in 2022 → `24.27 Md` in 2023 → `20.11 Md XOF` in 2024).
  - *Empirical reconciliation against Cash Flow Statement (`operating_working_capital_change`):*
    - FY2022: `-(BFR_2022 - BFR_2021) = -3,552,869 kFCFA` vs TFT `operating_working_capital_change = -2,508,195 kFCFA` (gap: **`-1,044,674 kFCFA`**).
    - FY2023: `-(BFR_2023 - BFR_2022) = -291,772 kFCFA` vs TFT `-291,770 kFCFA` (gap: **`-2 kFCFA`**).
    - FY2024: `-(BFR_2024 - BFR_2023) = +4,160,563 kFCFA` vs TFT `+4,365,764 kFCFA` (gap: **`-205,201 kFCFA`**).
  - *Conclusion:* These gaps confirm that `receivables_and_similar` and `operating_liabilities` include non-operating / HAO / tax / investment working-capital items. Thus, `working_capital_bfr` is **Approved with limitations** (global balance-sheet BFR only), and `operating_working_capital_bfr` is rightly **Not suitable with current data** (`unavailable`).

### 2.3 Solvency (`solvency.py`)

- **Double-counting audit (Passed):**
  - Verified deterministically across all 4 years: `net_financial_debt == financial_debt - net_cash == financial_debt + cash_liabilities - cash_assets`. `cash_liabilities` (bank overdrafts / short-term bank credit) is counted **strictly once**.
  - Verified that `shareholders_equity` sums only the three balance-sheet equity lines (`share_capital + premiums_and_reserves + net_income_balance`) and never double-counts or mixes Section 5/6 post-allocation tables.
- **Impact of FY2023 cash anomaly (`A006` / `ISSUE-CASH-2023`) on Net Financial Debt & Gearing:**
  - Balance-sheet `net_financial_debt` (FY2023) = `14,729,246,000 XOF` vs Cash-flow closing basis = `14,729,244,000 XOF`.
  - Difference = **`+2,000 XOF` (`0.000014%`)**.
  - Impact on FY2023 `gearing` = **`0.0000` at 4 decimal places** (`0.5475x` under both bases).
  - *Verdict:* Phase 3 is **right** to keep FY2023 `net_financial_debt` and `gearing` as `conditional` (never `reliable`) until `A006` is resolved, while due diligence can treat the quantitative effect as immaterial.
- **FY2024 Pre-Distribution vs Post-Distribution Caveat (Important Limitation):**
  - FY2024 balance-sheet equity (`43.45 Md XOF`), `financial_autonomy` (`71.16%`), `net_financial_debt` (`-15.30 Md XOF`), and `gearing` (`-0.3521x`) are measured **before** the proposed `28.22 Md XOF` total distribution (`OBS-0373`), which reduces post-distribution equity by `-64.93%` to `15.24 Md XOF` (`OBS-0367`) and will consume the `18.83 Md XOF` net cash surplus upon payout.

### 2.4 Cash Flow (`cash_flow.py`)

- **Sign conventions:** Verified consistent across FY2021–FY2024 (inflows positive, outflows negative). The FY2024 sign anomaly on `new_borrowings` (`-661,845 kFCFA`, `ISSUE-SIGN-DEBT-2024`) is properly propagated as a `conditional` flag on FY2024 `financing_cash_flow`.
- **Free Cash Flow (`free_cash_flow`) — Methodology Needs Revision:**
  - Computing `operating_cash_flow + investing_cash_flow` yields **`+32.07 Md XOF`** in FY2024 solely because `investing_cash_flow` is **`+27.70 Md XOF`** (net inflows, likely asset/financial disposals). Labeling this `free_cash_flow` violates standard due-diligence practice, where Free Cash Flow means `CFO - Capex`.
  - *Recommendation:* Rename `free_cash_flow` to `cash_flow_before_financing` (or `net_cash_flow_after_investing`), and keep `free_cash_flow_organic_capex` as `Not suitable with current data` until gross Capex is disclosed.
- **Cash Conversion Ratio (`cash_conversion_ratio`):**
  - Properly excludes FY2021 (`net_income = -1.28 Md XOF < 0`), avoiding a misleading positive ratio (`-275 M / -1,276 M = +0.22x`).
  - Properly flags FY2022 (`-5.2824x`) and FY2024 (`0.2347x`) as `conditional` due to HAO dominance.
  - *Limitation:* When `net_income` contains massive HAO items (`18.86 Md XOF` in FY2024), `CFO / Net Income` compares an operating cash flow against a predominantly non-operating profit. Recommend adding `CFO / EBITDA` (`operating_cash_flow / ebitda_ebe`) as an operating cash-conversion companion.

### 2.5 Growth Indicators (`growth.py`)

- **Negative prior-year bases:** Handled with institutional rigor — `operating_income_growth` (FY2022, FY2023) and `net_income_growth` (FY2022) are properly **`excluded`** whenever `V[N-1] <= 0`, while exact absolute changes (`operating_income_change_xof`, `net_income_change_xof`) are preserved in `XOF`.
- **Zero denominators & missing periods:** Verified by unit tests (`excluded` on zero denominator; `unavailable` for all FY2021 YoY metrics due to missing FY2020).
- **Comparative-only observations:** All FY2022 YoY indicators (using FY2021 comparative base) are accurately downgraded to `conditional`.
- **Small-base & HAO caveat:** FY2023 `net_income_growth` (`+1,904.11%` off a tiny `153.5 M XOF` FY2022 base) and FY2024 `net_income_growth` (`+504.53%`, HAO-driven) are arithmetically valid but must never be read as recurring earnings growth.

---

## 3. Complete Indicator-by-Indicator Review (All 37 Indicators)

| # | Indicator (`metric_code`) | Formula Reviewed | Accounting Definition | Key `observation_id`s (FY21 / FY22 / FY23 / FY24) | Obs / Scope / Sign / Unit / Period Check | Quality Status Justified? | DD Suitable? | Review Verdict |
|---:|---|---|---|---|---|---|---|---|
| 1 | `ebitda_margin` | `(ebitda_ebe / revenue_statement) * 100` | Operating cash margin before D&A (EBE / P&L revenue) | `OBS-0132/0114`; `OBS-0131/0113`; `OBS-0187/0169`; `OBS-0243/0225` | All valid; internal P&L consistency; A001 (1 kFCFA) flagged in FY23 | Yes (`C/R/C/R`) | Yes | **Approved with limitations** |
| 2 | `operating_margin` | `(operating_income / revenue_statement) * 100` | Operating profit margin (EBIT / P&L revenue) | `OBS-0138/0114`; `OBS-0137/0113`; `OBS-0193/0169`; `OBS-0249/0225` | All valid; negative signs correct; A003 blocking flagged in FY22 | Yes (`C/C/C/C`) | Yes | **Approved with limitations** |
| 3 | `net_margin` | `(net_income_income_statement / revenue_statement) * 100` | Bottom-line profit margin | `OBS-0152/0114`; `OBS-0151/0113`; `OBS-0207/0169`; `OBS-0263/0225` | Formula valid; **FY24 distorted by HAO (101.4% of NI)** | **No** — FY24 marked `reliable` despite HAO distortion | Caution in FY24 | **Methodology needs revision** |
| 4 | `roa` | `(net_income_income_statement[N] / avg(total_assets)) * 100` | Return on average total assets | FY21 `U`; `OBS-0151/(0026,0025)`; `OBS-0207/(0025,0053)`; `OBS-0263/(0053,0081)` | Average assets verified; **FY24 (33.28%) distorted by HAO (33.75% of avg assets) vs OpROA -1.58%** | **No** — FY24 marked `reliable` despite HAO distortion | Needs OpROA companion | **Methodology needs revision** |
| 5 | `roe` | `(net_income_income_statement[N] / avg(equity)) * 100` | Return on average pre-allocation equity | FY21 `U`; FY22–24 P&L NI / 6 BS equity obs | Average equity verified; no double counting; FY24 pre-distribution equity | Yes (`U/C/C/C`), add HAO & post-dist note | With caveats | **Approved with limitations** |
| 6 | `dividend_payout_ratio` | `(abs(dividend_proposed) / net_income_income_statement) * 100` | Proposed earnings dividend / net income | FY21 `U`; `OBS-0345/0151` (`E`); `OBS-0348/0207` (`E`); `OBS-0351/0263` (`C`) | FY22–23 rightly excluded; **FY24 mixes FCFA & kFCFA instead of `OBS-0349` and omits 9.6 Md premium payout** | Partially | Needs revision | **Methodology needs revision** |
| 7 | `current_ratio` | `(inv + rec + cash_a) / (op_l + cash_l)` | Short-term assets / short-term liabilities | `OBS-0020..0038` (FY21) to `OBS-0075..0093` (FY24) | **Denominator omits `<1 yr` portion of `financial_debt`**; overstates liquidity | Conditional, but label misleading | Not as standard CR | **Methodology needs revision** |
| 8 | `quick_ratio` | `(rec + cash_a) / (op_l + cash_l)` | Liquid short-term assets / short-term liabilities | `OBS-0022..0038` (FY21) to `OBS-0077..0093` (FY24) | **Same denominator omission** + unsplit `receivables_and_similar` | Conditional, but label misleading | Not as standard QR | **Methodology needs revision** |
| 9 | `net_cash` | `cash_assets - cash_liabilities` | SYSCOHADA balance-sheet net cash | `OBS-0024/0038`; `0023/0037`; `0051/0065`; `0079/0093` | Exact; no double counting; A005/A006/A007 preserved | Yes (`C/C/C/C`) | Yes (with A006 note) | **Approved with limitations** |
| 10 | `working_capital_bfr` | `inventory + receivables_and_similar - operating_liabilities` | SYSCOHADA global balance-sheet BFR | `OBS-0020/0022/0036` to `OBS-0075/0077/0091` | Valid global BFR; differs from TFT operating WCR change (includes HAO/other) | Yes (`C/C/C/C`) | Yes, as global BFR | **Approved with limitations** |
| 11 | `operating_working_capital_bfr` | `inventory + trade_receivables - trade_payables` | Strict operating BFR (ex-HAO) | `trade_receivables` & `trade_payables` absent | Properly left `unavailable` across all years | Yes (`U/U/U/U`) | No (missing data) | **Not suitable with current data** |
| 12 | `shareholders_equity` | `share_capital + premiums_and_reserves + net_income_balance` | Pre-allocation balance-sheet equity | `OBS-0028..0032` to `OBS-0083..0087` | Exact; zero double counting; FY24 pre-distribution (`43.45 Md` vs `15.24 Md` post) | Yes (`C/R/C/C`) | Yes (with FY24 note) | **Approved with limitations** |
| 13 | `financial_debt` | `financial_debt` | Published financial debt (ex bank overdrafts) | `OBS-0034`; `OBS-0033`; `OBS-0061`; `OBS-0089` | Exact; no double counting; excludes `cash_liabilities` & lacks maturity split | Yes (`C/R/R/R`) | Pair with NFD | **Approved with limitations** |
| 14 | `net_financial_debt` | `financial_debt + cash_liabilities - cash_assets` | Total net financial debt (incl. overdrafts once) | `OBS-0034/0038/0024` to `OBS-0089/0093/0079` | Exact; verified zero double counting; A006 impact = `0.000014%` | Yes (`C/C/C/C`) | Yes (pre-div FY24) | **Approved with limitations** |
| 15 | `gearing` | `net_financial_debt / shareholders_equity` | Net financial debt to equity | Same as `net_financial_debt` / `shareholders_equity` | Exact; positive-equity guard; FY23 A006 impact = `0.0000` | Yes (`C/C/C/C`) | Yes (pre-div FY24) | **Approved with limitations** |
| 16 | `financial_autonomy` | `(shareholders_equity / total_liabilities_and_equity) * 100` | Equity share of total balance sheet | `OBS-0028..0032/0040` to `OBS-0083..0087/0095` | Exact; FY24 (`71.16%`) is pre-distribution | Yes (`C/R/C/C`) | Yes (pre-div FY24) | **Approved with limitations** |
| 17 | `debt_to_equity` | `financial_debt / shareholders_equity` | Structural financial debt / equity (ex overdrafts) | `OBS-0034/0028..0032` to `OBS-0089/0083..0087` | Exact; excludes large bank overdrafts in FY21–23 | Yes (`C/R/C/C`) | Pair with gross D/E | **Approved with limitations** |
| 18 | `gross_debt_to_equity` | `(financial_debt + cash_liabilities) / shareholders_equity` | Total bank + financial debt / equity | `OBS-0034,0038/0028..0032` to `OBS-0089,0093/0083..0087` | Exact; no double counting; captures overdraft reliance | Yes (`C/C/C/C`) | Yes | **Approved with limitations** |
| 19 | `operating_cash_flow` | `operating_cash_flow` | Published operating cash flow (CFO) | `OBS-0272`; `OBS-0271`; `OBS-0297`; `OBS-0323` | Exact; reconciles to `CAFG + WCR change` across all years | Yes (`C/R/R/R`) | Yes | **Approved** |
| 20 | `investing_cash_flow` | `investing_cash_flow` | Published net investing cash flow (CFI) | `OBS-0274`; `OBS-0273`; `OBS-0299`; `OBS-0325` | Exact; nets Capex and disposals (critical in FY24 `+27.70 Md`) | Yes (`C/R/R/R`) | With net-flow note | **Approved with limitations** |
| 21 | `financing_cash_flow` | `financing_cash_flow` | Published financing cash flow (CFF) | `OBS-0286`; `OBS-0285`; `OBS-0311`; `OBS-0337` | Exact; FY24 flagged `conditional` for negative `new_borrowings` (`OBS-0331`) | Yes (`C/R/R/C`) | Yes (with FY24 note) | **Approved with limitations** |
| 22 | `free_cash_flow` | `operating_cash_flow + investing_cash_flow` | Cash flow available before financing | `OBS-0272/0274` to `OBS-0323/0325` | **Misleading FCF label** in FY24 (`+32.07 Md` includes `+27.70 Md` investing inflows) | Conditional, but mislabeled | Rename metric | **Methodology needs revision** |
| 23 | `free_cash_flow_organic_capex` | `operating_cash_flow - abs(capital_expenditures)` | Organic FCF (CFO − gross Capex) | `capital_expenditures` absent | Properly left `unavailable` across all years | Yes (`U/U/U/U`) | No (missing Capex) | **Not suitable with current data** |
| 24 | `cash_conversion_ratio` | `operating_cash_flow / net_income_income_statement` | Earnings-to-operating-cash conversion | `OBS-0272/0152` (`E`); `0271/0151`; `0297/0207`; `0323/0263` | FY21 rightly excluded (`NI < 0`); FY22 & FY24 rightly conditional (`HAO > EBIT`) | Yes (`E/C/C/C`) | Pair with CFO/EBITDA | **Approved with limitations** |
| 25 | `revenue_change_xof` | `revenue_statement[N] - revenue_statement[N-1]` | Absolute YoY P&L revenue change | FY21 `U`; `0113-0114`; `0169-0113`; `0225-0169` | Exact; A001 (1 kFCFA) flagged in FY23/24 | Yes (`U/C/C/C`) | Yes | **Approved with limitations** |
| 26 | `revenue_growth` | `((rev[N] - rev[N-1]) / rev[N-1]) * 100` | YoY P&L revenue growth (%) | Same as `revenue_change_xof` | Exact; matches published rounded % (`+10%`, `-16%`, `-20%`) | Yes (`U/C/C/C`) | Yes | **Approved with limitations** |
| 27 | `ebitda_change_xof` | `ebitda_ebe[N] - ebitda_ebe[N-1]` | Absolute YoY EBE change | FY21 `U`; `0131-0132`; `0187-0131`; `0243-0187` | Exact; clean provenance | Yes (`U/C/R/R`) | Yes | **Approved** |
| 28 | `ebitda_growth` | `((ebe[N] - ebe[N-1]) / ebe[N-1]) * 100` | YoY EBE growth (%) | Same as `ebitda_change_xof` | Exact; positive bases; captures `+156.6%` / `-84.1%` swing | Yes (`U/C/R/R`) | Yes | **Approved** |
| 29 | `operating_income_change_xof` | `operating_income[N] - operating_income[N-1]` | Absolute YoY EBIT change | FY21 `U`; `0137-0138`; `0193-0137`; `0249-0193` | Exact; preserves sign-flip evolution; A003/A004 flagged | Yes (`U/C/C/C`) | Yes | **Approved with limitations** |
| 30 | `operating_income_growth` | `((ebit[N] - ebit[N-1]) / ebit[N-1]) * 100` | YoY EBIT growth (%) when `N-1 > 0` | FY21 `U`; FY22 `E`; FY23 `E`; `0249-0193/0193` | Correctly excludes negative bases (FY22, FY23); FY24 `-155.09%` valid | Yes (`U/E/E/C`) | Pair with XOF change | **Approved with limitations** |
| 31 | `net_income_change_xof` | `net_income[N] - net_income[N-1]` | Absolute YoY net income change | FY21 `U`; `0151-0152`; `0207-0151`; `0263-0207` | Exact; A002 (1 kFCFA) flagged in FY23/24 | Yes (`U/C/C/C`) | Yes (with HAO bridge) | **Approved with limitations** |
| 32 | `net_income_growth` | `((ni[N] - ni[N-1]) / ni[N-1]) * 100` | YoY net income growth (%) when `N-1 > 0` | FY21 `U`; FY22 `E`; `0207-0151/0151`; `0263-0207/0207` | Correctly excludes negative FY21 base; FY23 small base (`+1904%`), FY24 HAO-driven | Yes (`U/E/C/C`) | Non-recurring caveat | **Approved with limitations** |
| 33 | `total_assets_change_xof` | `total_assets[N] - total_assets[N-1]` | Absolute YoY total assets change | FY21 `U`; `0025-0026`; `0053-0025`; `0081-0053` | Exact; clean provenance | Yes (`U/C/R/R`) | Yes | **Approved** |
| 34 | `total_assets_growth` | `((assets[N] - assets[N-1]) / assets[N-1]) * 100` | YoY total assets growth (%) | Same as `total_assets_change_xof` | Exact; FY24 (`+20.43%`) reflects pre-dividend cash buildup | Yes (`U/C/R/R`) | Yes | **Approved** |
| 35 | `financial_debt_change_xof` | `financial_debt[N] - financial_debt[N-1]` | Absolute YoY financial debt change | FY21 `U`; `0033-0034`; `0061-0033`; `0089-0061` | Exact; excludes overdrafts (`cash_liabilities`) | Yes (`U/C/R/R`) | Pair with NFD change | **Approved** |
| 36 | `financial_debt_growth` | `((fd[N] - fd[N-1]) / fd[N-1]) * 100` | YoY financial debt growth (%) | Same as `financial_debt_change_xof` | Exact; positive bases | Yes (`U/C/R/R`) | Yes | **Approved** |
| 37 | `net_financial_debt_change_xof` | `nfd[N] - nfd[N-1]` | Absolute YoY net financial debt change | FY21 `U`; FY22–24 6 BS obs | Exact; avoids negative-base `%` issues; A005/A006/A007 flagged | Yes (`U/C/C/C`) | Yes (pre-div FY24) | **Approved with limitations** |

*Legend for quality statuses across FY2021/FY2022/FY2023/FY2024: `R` = `reliable`, `C` = `conditional`, `U` = `unavailable`, `E` = `excluded`.*

---

## 4. Prioritized Methodological Recommendations (For Future Implementation)

1. **Introduce Operating & Ordinary Return Metrics (High Priority):** Add `operating_roa` (`operating_income / avg_total_assets`) and `ordinary_roa` (`ordinary_activities_result / avg_total_assets`), and propagate the HAO-dominance `conditional` trigger (`|hao_result| > |operating_income|`) to `net_margin`, `roa`, and `roe` so distorted headline profitability is never marked `reliable`.
2. **Rename `free_cash_flow` to `cash_flow_before_financing` (High Priority):** Reserve the label `free_cash_flow` exclusively for `CFO - Capex` (`free_cash_flow_organic_capex`) to prevent mistaking FY2024 asset/financial disposal proceeds (`+27.70 Md XOF`) for recurring free cash flow.
3. **Relabel or Gate `current_ratio` and `quick_ratio` (High Priority):** Either relabel them as `syscohada_short_term_liquidity_proxy` / `syscohada_quick_liquidity_proxy` with mandatory omission warning on `< 1 year` `financial_debt`, or require a debt maturity breakdown before approving standard `current_ratio` / `quick_ratio`.
4. **Revise `dividend_payout_ratio` & Add `total_distribution_ratio` (Medium Priority):** Use same-precision `appropriation_net_income` (`OBS-0349`, FCFA) when available in the same section, and add `total_distribution_ratio` (`total_distribution / appropriation_net_income`) to capture share-premium distributions (`28.22 Md XOF` = `151.74%` in FY2024).
5. **Add Operating Cash Conversion Companion (Medium Priority):** Introduce `ebitda_cash_conversion` (`operating_cash_flow / ebitda_ebe`, when `ebitda_ebe > 0`) alongside `cash_conversion_ratio` (`CFO / Net Income`) to isolate operating cash conversion from HAO noise.
6. **Add Post-Distribution Pro Forma Solvency View (Medium Priority):** When post-distribution equity (`share_premium_distribution.equity_total` or `earnings_appropriation.equity_total`) and `total_distribution` are published (as in FY2024), compute a dedicated pro forma post-distribution equity / net-debt note rather than relying solely on transient pre-distribution closing ratios.
