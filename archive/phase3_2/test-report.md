# VANTIQ — Phase 3.2 : Test & Verification Report

## 1. Commands Executed

```bash
.venv/bin/ruff format --check financial_engine_v3 financial_engine tests scripts
.venv/bin/ruff check financial_engine_v3 financial_engine tests scripts
.venv/bin/python -m financial_engine_v3
.venv/bin/pytest -v financial_engine_v3/tests financial_engine/tests tests
```

## 2. Test Results Summary

- **Total tests executed:** **18** (`6` new Phase 3.2 suites + `12` preserved Phase 3 suites)
- **Result:** **18 PASSED, 0 FAILED**
- **Linter & Formatter (`ruff`):** **0 lint errors**, **all files formatted**
- **Original Phase 1–3.1 File Preservation:** Verified byte-for-byte via `sha256sum`
- **Determinism:** Verified byte-for-byte identical CSV and Markdown outputs across consecutive runs of `financial_engine_v3`

## 3. Coverage Matrix (Phase 3.2 Suite — `financial_engine_v3/tests/test_methodology_corrections.py`)

| Test Case | Verified Behavior | Status |
|---|---|---|
| `test_hao_dominance_flags_net_margin_roa_and_roe_without_altering_values` | Confirms `abs(hao_result) > abs(operating_income)` forces `conditional` on `net_margin`, `roa`, and `roe` with explicit explanation while preserving exact numerical values; verifies `operating_roa` (`-5%`) and `ordinary_roa` (`+10%`). | PASSED |
| `test_cash_flow_before_financing_naming_and_ebitda_cash_conversion` | Confirms `free_cash_flow` is removed in favor of `cash_flow_before_financing` (never labeled Free Cash Flow), `free_cash_flow_organic_capex` remains `unavailable`, `ebitda_cash_conversion` computes `1.5x` for positive EBE with proxy note and is `excluded` for `EBE <= 0`. | PASSED |
| `test_liquidity_proxy_naming_and_standard_ratio_maturity_gate` | Confirms `syscohada_short_term_liquidity_proxy` and `syscohada_quick_liquidity_proxy` carry all three required caveats, standard `current_ratio` / `quick_ratio` remain `unavailable` without `short_term_financial_debt`, and compute accurately (`1.5x` / `1x`, `reliable`) once verified short-term financial debt is provided. | PASSED |
| `test_exact_fcfa_dividends_total_distribution_and_pro_forma_solvency` | Confirms `dividend_payout_ratio` selects exact-FCFA `appropriation_net_income`, computes `total_distribution_ratio` (`120%`), separates earnings vs share-premium vs total proposed distributions with non-payment caveat, and verifies `pro_forma_post_distribution_equity` and `pro_forma_net_cash_after_distribution` (`-300,000 XOF`) with explicit pro forma assumption. | PASSED |
| `test_missing_data_and_zero_denominators` | Confirms `ebitda_ebe = 0` yields `excluded` on `ebitda_cash_conversion` and `missing_status = dash` on `total_assets` yields `unavailable` on `operating_roa` (never imputed to zero). | PASSED |
| `test_filtisac_phase3_2_end_to_end_determinism_and_phase3_preservation` | Runs full pipeline twice on `filtisac_financial_data_clean.csv`, verifies byte-for-byte determinism, verifies SHA-256 preservation of `financial_metrics.csv` and `financial_analysis_report.md`, and checks exact FILTISAC FY2024 outputs (`roa` `33.2763%` `conditional`, `operating_roa` `-1.5787%`, `ordinary_roa` `7.7673%`, `dividend_payout_ratio` `100.1165%` using `OBS-0349`, `total_distribution_ratio` `151.7425%`, `cash_flow_before_financing` `32,065,820,000 XOF`, `ebitda_cash_conversion` `9.222x`, `pro_forma_post_distribution_equity` `15,237,219,786 XOF`, `pro_forma_net_cash_after_distribution` `-9,385,546,800 XOF`). | PASSED |

## 4. Phase 3.2 Indicator Quality Breakdown (`financial_metrics_phase3_2.csv`)

- **Total rows:** **192** (`48 indicators × 4 fiscal years`)
  - `reliable`: **30**
  - `conditional`: **104**
  - `unavailable`: **50**
  - `excluded`: **8**
