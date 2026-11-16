# Run results

Dev questions (`wartsilli-corpus/eval/questions.jsonl`, 13), scored with `python baseline/score.py <run> --judge`
in the corpus repository. Model `gemma4:12b`, embeddings `nomic-embed-text`, stage-137 corpus. Scoring runs use no
project scope. The held-out set is not used during development.

| Run | Date | Checks | Retrieval recall | Citation recall | Trap citations | Judge mean | Notes |
|---|---|---|---|---|---|---|---|
| `rag_baseline` | 2026-11-15 | 7/13 | 0.56 | 0.49 | 0 | 1.31 | naive RAG (corpus repo) |
| `st_entities` | 2026-11-16 | 12/13 | 0.88 | 0.75 | 0 | 1.69 | phase 2: catalog status, entity expansion, status-labelled evidence, source rules in prompt |
| `st_calc` | 2026-11-16 | 13/13 | 0.95 | 0.78 | 0 | 1.77 | phase 3: structured store, completeness checks, calc modules with stored traces, JSON-plan orchestrator |

## Per question

| Q | Type | rag_baseline | st_entities | st_calc | Comment (latest run) |
|---|---|---|---|---|---|
| Q01 | retrieval | pass | pass | pass | |
| Q02 | retrieval | pass | pass | pass | |
| Q03 | reconciliation | fail | pass | pass | both S01 values found via entity expansion |
| Q04 | knowledge_capture | pass | pass | pass | |
| Q05 | claim_safety | pass | pass | pass | |
| Q06 | calculation | fail | fail | pass | `cat11_use_phase` trace: 506,950.35 tCO2e, cites the v3 note, the W-38 FAT report and test-bench CSV |
| Q07 | narrative | pass | pass | pass | |
| Q08 | reconciliation | fail | pass | pass | EPD 1.76 over questionnaire 2.11, per source rule |
| Q09 | normalisation | fail | pass* | pass* | *check false positive: answer calls 1200 tCO2e/t plausible (judge 0); needs plausibility checks (phase 4) |
| Q10 | version_awareness | fail | pass | pass | current EPD 1.73 cited; expired 2021 EPD labelled, not used |
| Q11 | context_capture | pass | pass | pass | |
| Q12 | coverage | fail | pass | pass | deterministic completeness check: 9 of 12 months, missing 2025-05..07 |
| Q13 | aggregation | pass | pass | pass | `scope12_operations` trace from the six facility files (18,593.6 / 8,379.5); the answer cites the note and Q3 update instead of the facility files (citation 0.14), fixed structurally by fact references in phase 8 |

Genuine passes: `st_entities` 11/13, `st_calc` 12/13 (Q09 counted as a fail).

## Validation of the calculation modules (no answer key)

`cat11_use_phase` run per product and segment with the 2025 deliveries reproduces every product total in the
v3 methodology note's results table to within 1 tCO2e (total 66,499,826 vs 66,499,825 stated).
`scope12_operations` reproduces the note's Gdansk worked example (2,912 / 5,196) and its company totals.
Both are tests (`tests/test_corpus_phase3.py`, `tests/test_phase3_units.py`).
