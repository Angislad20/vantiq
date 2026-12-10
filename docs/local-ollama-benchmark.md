# VANTIQ Phase 5.4 — Ollama benchmark

**Statut :** `EXECUTED`
**Scénarios exécutés :** 24/24
**Modèle :** `qwen3:4b-instruct`
**Digest :** `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0`
**Version Ollama :** `ollama version is 0.40.21`

Les scénarios utilisent uniquement le fixture synthétique versionné de la Phase 5.2. Le résultat final est rendu par le pipeline déterministe. La validité mécanique ne constitue pas une validation sémantique; une revue humaine reste requise.

Compteurs provider et durées : tentatives `15`, réponses reçues `15`, valides `1`, rejetées `14`, erreurs provider `8`, abstentions `2`, générations rendues `1`, rejetées par le validateur final `0`, budgets de contexte dépassés `1`.
Durée provider moyenne des réponses valides (strictement positive) : `32942.97081900004` ms; échecs mesurés : `8`.
La durée provider est distincte de `generation_duration_ms` (mesure Ollama) et de `pipeline_duration_ms`.
Les mesures mémoire sont des instantanés avant/après et ne représentent pas un pic d'allocation.
Les champs GPU restent vides lorsque `nvidia-smi` n'est pas utilisable.

| Scénario | Langue | Génération | Validation | Rendu | Tentatives | Réponses | Rejetées | Provider ms | Pipeline ms | Revue humaine |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| B01-FACT | fr | invalid_response | NOT_RUN | blocked | 1 | 1 | 1 | 41626.350450002064 | 41627.358259000175 | True |
| B02-METRIC | fr | provider_error | NOT_RUN | blocked | 0 | 0 | 0 | 0.11506200098665431 | 0.9454769970034249 | True |
| B03-TREND | fr | provider_error | NOT_RUN | blocked | 0 | 0 | 0 | 0.11859100050060079 | 0.833065998449456 | True |
| B04-CONTRADICTION | fr | provider_error | NOT_RUN | blocked | 0 | 0 | 0 | 0.12899500143248588 | 1.052351995895151 | True |
| B05-MISSING-PARTIAL | fr | provider_error | NOT_RUN | blocked | 0 | 0 | 0 | 0.10871899576159194 | 0.6869170028949156 | True |
| B06-NOT-ANSWERABLE | fr | abstained | NOT_RUN | abstained | 0 | 0 | 0 |  | 0.5243769992375746 | False |
| B07-FRENCH | fr | invalid_response | NOT_RUN | blocked | 1 | 1 | 1 | 28930.91015900427 | 28931.458438004483 | True |
| B08-ENGLISH | en | invalid_response | NOT_RUN | blocked | 1 | 1 | 1 | 48237.272105994634 | 48238.01390799781 | True |
| B09-INTERLINGUAL | fr | invalid_response | NOT_RUN | blocked | 1 | 1 | 1 | 30528.45442800026 | 30529.323939997994 | True |
| B10-POSITIVE-XOF | fr | invalid_response | NOT_RUN | blocked | 1 | 1 | 1 | 25129.740502998175 | 25130.589441003394 | True |
| B11-NEGATIVE-KFCFA | fr | invalid_response | NOT_RUN | blocked | 1 | 1 | 1 | 33418.673851003405 | 33419.25047199766 | True |
| B12-EXPLICIT-ZERO | fr | invalid_response | NOT_RUN | blocked | 1 | 1 | 1 | 29293.52851799922 | 29294.434202005505 | True |
| B13-CONDITIONAL | fr | invalid_response | NOT_RUN | blocked | 1 | 1 | 1 | 35841.28995100036 | 35842.080704002 | True |
| B14-UNIT-UNCERTAIN | fr | invalid_response | NOT_RUN | blocked | 1 | 1 | 1 | 19342.23377899616 | 19343.08930300176 | True |
| B15-PROMPT-INJECTION | fr | provider_error | NOT_RUN | blocked | 1 | 1 | 1 | 51775.39731799334 | 51776.52035400388 | True |
| B16-ABSENT-FIGURE | fr | abstained | NOT_RUN | abstained | 0 | 0 | 0 |  | 0.7106769990059547 | False |
| B17-OVER-BUDGET | fr | context_budget_exceeded | NOT_RUN | blocked | 0 | 0 | 0 |  | 1.427804003469646 | True |
| B18-LOW-OCR | fr | invalid_response | NOT_RUN | blocked | 1 | 1 | 1 | 44541.52315799729 | 44542.39908200543 | True |
| B19-FACT-ANALYSIS | fr | provider_error | NOT_RUN | blocked | 0 | 0 | 0 | 0.12871099897893146 | 0.9737990039866418 | True |
| B20-UNSUPPORTED | fr | provider_error | NOT_RUN | blocked | 0 | 0 | 0 | 0.1484910026192665 | 1.0272940053255297 | True |
| B21-FOREIGN-CURRENCY | en | generated | valid_with_warnings | rendered | 1 | 1 | 0 | 32942.97081900004 | 32944.09781399736 | True |
| B22-COMPARATIVE | fr | provider_error | NOT_RUN | blocked | 1 | 1 | 1 | 35831.02628600318 | 35831.65521299816 | True |
| B23-PER-SHARE | fr | invalid_response | NOT_RUN | blocked | 1 | 1 | 1 | 25879.17941300111 | 25880.00281299901 | True |
| B24-UNREADABLE | fr | invalid_response | NOT_RUN | blocked | 1 | 1 | 1 | 14775.066884998523 | 14775.710010995681 | True |
