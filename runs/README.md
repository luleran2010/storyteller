# Run results

Dev questions (`wartsilli-corpus/eval/questions.jsonl`, 13), scored with `python baseline/score.py <run> --judge`
in the corpus repository. Model `gemma4:12b`, embeddings `nomic-embed-text`, stage-137 corpus. Scoring runs use no
project scope. The held-out set is not used during development.

| Run | Date | Checks | Retrieval recall | Citation recall | Trap citations | Judge mean | Notes |
|---|---|---|---|---|---|---|---|
| `rag_baseline` | 2026-11-15 | 7/13 | 0.56 | 0.49 | 0 | 1.31 | naive RAG (corpus repo) |
| `st_entities` | 2026-11-16 | 12/13 | 0.88 | 0.75 | 0 | 1.69 | phase 2: catalog status, entity expansion, status-labelled evidence, source rules in prompt |

## Per question

| Q | Type | rag_baseline | st_entities | Comment on st_entities |
|---|---|---|---|---|
| Q01 | retrieval | pass | pass | |
| Q02 | retrieval | pass | pass | |
| Q03 | reconciliation | fail | pass | both S01 values found via entity expansion |
| Q04 | knowledge_capture | pass | pass | |
| Q05 | claim_safety | pass | pass | |
| Q06 | calculation | fail | fail | model correctly refuses to calculate (rule 2); needs calc modules (phase 3) |
| Q07 | narrative | pass | pass | |
| Q08 | reconciliation | fail | pass | EPD 1.76 over questionnaire 2.11, per source rule |
| Q09 | normalisation | fail | pass* | *check false positive: answer calls 1200 tCO2e/t plausible (judge 0); needs plausibility checks (phase 4) |
| Q10 | version_awareness | fail | pass | current EPD 1.73 cited; expired 2021 EPD labelled, not used |
| Q11 | context_capture | pass | pass | |
| Q12 | coverage | fail | pass | model listed the three missing months; not deterministic (missed two in an earlier run); completeness checks in phase 3 |
| Q13 | aggregation | pass | pass | figures quoted from the Q3 update; facility-file calculation comes in phase 3 |

Genuine passes for `st_entities`: 11/13 (Q09 counted as a fail).
