# VANTIQ — Phase 3.2 : Financial Methodology Corrections Documentation (`financial_engine_v3`)

## 1. Scope & Protection of Prior Phases

`financial_engine_v3/` is a self-contained versioned package implementing all methodological corrections approved in `independent-review.md`.

- All original Phase 1, Phase 2, Phase 2.1, Phase 3 (`financial_engine/`, `financial_metrics.csv`, `financial_analysis_report.md`, `tests/`), and Phase 3.1 files remain **strictly unmodified**.
- New versioned outputs:
  - `financial_metrics_phase3_2.csv` (**48 indicators × 4 fiscal years = 192 rows**)
  - `financial_analysis_report_phase3_2.md`

---

## 2. Summary of Methodological Changes (Phase 3 → Phase 3.2)

### 2.1 Profitability & HAO Dominance (`financial_engine_v3/profitability.py`)
- **Added `operating_roa`** (`%`): `(operating_income[N] / ((total_assets[N-1] + total_assets[N]) / 2)) * 100`
  - FILTISAC CI: `-0.37%` (FY2022) → `+3.03%` (FY2023) → **`-1.58%` (FY2024)** (`unavailable` in FY2021).
- **Added `ordinary_roa`** (`%`): `(ordinary_activities_result[N] / ((total_assets[N-1] + total_assets[N]) / 2)) * 100`
  - FILTISAC CI: `+1.44%` (FY2022) → `+6.51%` (FY2023) → **`+7.77%` (FY2024)**.
- **Extended HAO-dominance quality rule:** When `abs(hao_result) > abs(operating_income)` (with `hao_result != 0`), `net_margin`, `roa`, and `roe` are **never classified `reliable`** (`conditional` with explicit note naming `hao_result` and `operating_income` observation IDs). Underlying numerical values are unchanged (`net_margin` FY2024 remains `60.5817%`, `roa` FY2024 remains `33.2763%`, both now `conditional`).

### 2.2 Cash Flow Terminology & EBITDA Cash Conversion (`financial_engine_v3/cash_flow.py`)
- **Renamed `free_cash_flow` → `cash_flow_before_financing`** (`operating_cash_flow + investing_cash_flow`, formula unchanged, never called "Free Cash Flow").
- **Kept `free_cash_flow_organic_capex`** (`operating_cash_flow - abs(capital_expenditures)`) as `unavailable` until gross Capex is published.
- **Added `ebitda_cash_conversion`** (`ratio`): `operating_cash_flow / ebitda_ebe`, calculated only when `ebitda_ebe > 0` (`excluded` if `<= 0`), explicitly labeled as an **operating cash conversion proxy** (not a complete cash conversion cycle measure).
  - FILTISAC CI: `-0.4107x` (FY2021) → `-0.7004x` (FY2022) → `1.7311x` (FY2023) → `9.2220x` (FY2024, driven by `+4.37 Md XOF` WCR release vs `473.3 M XOF` EBE).

### 2.3 Liquidity Methodology & Maturity Gate (`financial_engine_v3/liquidity.py`)
- **Renamed proxies:**
  - `syscohada_short_term_liquidity_proxy` = `(inventory + receivables_and_similar + cash_assets) / (operating_liabilities + cash_liabilities)`
  - `syscohada_quick_liquidity_proxy` = `(receivables_and_similar + cash_assets) / (operating_liabilities + cash_liabilities)`
  - Every row explicitly documents: (1) `< 12 months` maturities of `financial_debt` are omitted; (2) `receivables_and_similar` is not segmented by operating nature or liquidity; (3) not equivalent to standard current/quick ratios.
- **Gated standard ratios:** `current_ratio` and `quick_ratio` now require a verified `balance_sheet.short_term_financial_debt` observation in the denominator and therefore remain **`unavailable`** for FILTISAC CI until a debt maturity schedule is supplied.

### 2.4 Dividend Distribution Methodology (`financial_engine_v3/profitability.py`)
- **Exact-FCFA numerator & denominator:** For FY2024, `dividend_payout_ratio` uses `earnings_appropriation.appropriation_net_income` (`OBS-0349`, `18,595,275,179 FCFA`) instead of rounded kFCFA `net_income_income_statement` (`OBS-0263`), avoiding mixed-precision rounding (`100.1165%`). FY2022–2023 remain **`excluded`** (unconfirmed appropriation units `A008`/`A009`).
- **Added `total_distribution_ratio`** (`%`): `(total_distribution / appropriation_net_income) * 100` (`151.7425%` in FY2024).
- **Explicit separation of proposed distributions** (without ever inferring actual payment):
  - `proposed_earnings_dividend_xof` (`18,616,936,800 XOF` in FY2024; `excluded` in FY2022–2023; `unavailable` in FY2021)
  - `proposed_share_premium_distribution_xof` (`9,600,000,000 XOF` in FY2024)
  - `proposed_total_distribution_xof` (`28,216,936,800 XOF` in FY2024)

### 2.5 Post-Distribution Pro Forma Solvency (`financial_engine_v3/solvency.py`)
- **Added `pro_forma_post_distribution_equity`** (`XOF`): `share_premium_distribution.equity_total` (`15,237,219,786 XOF` in FY2024, `conditional`, vs `43,454,156,000 XOF` pre-distribution equity).
- **Added `pro_forma_net_cash_after_distribution`** (`XOF`): `(cash_assets - cash_liabilities) - total_distribution` (`18,831,390,000 - 28,216,936,800 = -9,385,546,800 XOF` in FY2024, `conditional`), explicitly labeled **pro forma** under the stated assumption of **100% cash funding from closing net cash** with no interim cash generation or external financing, and explicitly **not** presented as actual subsequent financial statements.

---

## 3. Execution

```bash
.venv/bin/python -m financial_engine_v3
.venv/bin/pytest -v financial_engine_v3/tests financial_engine/tests tests
.venv/bin/ruff check financial_engine_v3 financial_engine tests scripts
.venv/bin/ruff format --check financial_engine_v3 financial_engine tests scripts
```
