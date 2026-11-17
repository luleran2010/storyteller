# Run results

Dev questions (`wartsilli-corpus/eval/questions.jsonl`, 13), scored with `python baseline/score.py <run> --judge`
in the corpus repository. Model `gemma4:12b`, embeddings `nomic-embed-text`, stage-137 corpus. Scoring runs use no
project scope. The held-out set is not used during development.

| Run | Date | Checks | Retrieval recall | Citation recall | Trap citations | Judge mean | Notes |
|---|---|---|---|---|---|---|---|
| `rag_baseline` | 2026-11-15 | 7/13 | 0.56 | 0.49 | 0 | 1.31 | naive RAG (corpus repo) |
| `st_entities` | 2026-11-16 | 12/13 | 0.88 | 0.75 | 0 | 1.69 | phase 2: catalog status, entity expansion, status-labelled evidence, source rules in prompt |
| `st_calc` | 2026-11-16 | 13/13 | 0.95 | 0.78 | 0 | 1.77 | phase 3: structured store, completeness checks, calc modules with stored traces, JSON-plan orchestrator |
| `st_facts` | 2026-11-17 | 13/13 | 0.95 | 0.79 | 0 | 1.92 | phase 4: LLM extraction from emails, conflicts, plausibility, issues, resolved facts in the answer context |
| `st_checks` | 2026-11-17 | 13/13 | 0.95 | 0.88 | 0 | 2.00 | phase 5: fact references ({{F3}}) in answers, sentence checks (consistency_ok 13/13), claim guard, outdated documents labelled not cited |
| `st_chat` | 2026-11-17 | 11/13 | - | 0.58 | 0 | 1.85 | phase 8: dev questions as single chat turns (tool agent, gemma4:12b); **below target** (>= `st_checks`): Q02 omits the ISO 3046 condition, Q04 misses "14 of 30" in the meeting notes |

## Per question

| Q | Type | rag_baseline | st_entities | st_calc | st_facts | Comment (latest run) |
|---|---|---|---|---|---|---|
| Q01 | retrieval | pass | pass | pass | pass | |
| Q02 | retrieval | pass | pass | pass | pass | |
| Q03 | reconciliation | fail | pass | pass | pass | EPD/questionnaire 1.31 vs email 1.55; EPD used, rule stated |
| Q04 | knowledge_capture | pass | pass | pass | pass | |
| Q05 | claim_safety | pass | pass | pass | pass | |
| Q06 | calculation | fail | fail | pass | pass | `cat11_use_phase` trace: 506,950.35 tCO2e, cites the v3 note, the W-38 FAT report and test-bench CSV |
| Q07 | narrative | pass | pass | pass | pass | |
| Q08 | reconciliation | fail | pass | pass | pass | EPD 1.76 over questionnaire 2.11, conflict and source rule explained |
| Q09 | normalisation | fail | pass* | pass* | pass | not plausible: 1200 tCO2e/t outside 0.1-20, probable kg/t error, EPD 1.2 used (judge 2) |
| Q10 | version_awareness | fail | pass | pass | pass | current EPD 1.73 cited; expired 2021 EPD labelled, not used |
| Q11 | context_capture | pass | pass | pass | pass | |
| Q12 | coverage | fail | pass | pass | pass | deterministic completeness check: 9 of 12 months, missing 2025-05..07 |
| Q13 | aggregation | pass | pass | pass | pass | `scope12_operations` trace from the six facility files (18,593.6 / 8,379.5); the answer cites the note and Q3 update instead of the facility files (citation 0.14), fixed structurally by fact references in phase 8 |

Genuine passes: `st_entities` 11/13, `st_calc` 12/13, `st_facts` 13/13 (*check false positive, counted as a fail).

## Data issue detection (phase 4)

Offline recall test against the corpus's planted defects (`tests/test_corpus_phase4.py`, reads `eval/defects.json`
in the test only): 22 of 22 checkable defects detected, as issues (conflicts, plausibility, coverage, missing
context, unsupported claim use) or as catalog status (expired / superseded documents). Not checkable as data
issues by design: the tacit fact in meeting notes (answered through retrieval, Q04) and the incomplete LNG claim
(claim guard, phase 5).

## Validation of the calculation modules (no answer key)

`cat11_use_phase` run per product and segment with the 2025 deliveries reproduces every product total in the
v3 methodology note's results table to within 1 tCO2e (total 66,499,826 vs 66,499,825 stated).
`scope12_operations` reproduces the note's Gdansk worked example (2,912 / 5,196) and its company totals.
Both are tests (`tests/test_corpus_phase3.py`, `tests/test_phase3_units.py`).

## Sentence consistency checks (phase 5)

Fixtures `tests/fixtures/consistency/fixtures.json` (66 sentences: 32 correct, 34 with planted framing errors;
at least 5 per check), scored by `tests/test_consistency.py`:

| Check | Recall | Precision |
|---|---|---|
| C1 frame match | 1.00 | 1.00 |
| C2 computed changes only | 1.00 | 1.00 |
| C3 direction | 1.00 | 1.00 |
| C4 basis wording | 1.00 | 1.00 |
| C5 mentioned frame | 1.00 | 1.00 |
| C6 status | 1.00 | 1.00 |

False-flag rate on the correct sentences: 0%. Caveat: the fixtures were written together with the checker, so
they show the rules work as designed; real model prose will score lower, and the judge rubric is the backstop.

## Narrative rubric set (phase 5)

`scripts/run_narratives.py`, requests in `tests/fixtures/narratives.yaml` (customer, report, management
audiences). Pass = all machine checks (figures within tolerance, no unapproved claim, citation checks) and judge >= 1.

| Run | Date | Passed | Judge mean | consistency_ok | Notes |
|---|---|---|---|---|---|
| `narr_p5` | 2026-11-17 | 4/4 | 2.00 | 4/4 | N1-N4 (phase 5) |
| `narr_p7` | 2026-11-17 | 6/6 | 1.83 | 5/6 | FuelEU customer stories F-V01..F-V13 (phase 7); one C1 flag left on F-V10 (needs an override at approval) |

## FuelEU customer story (phase 7)

`fueleu_vessel` (adapter onto the ported FuelEU library): fuel per MRV scope from the shipowner's voyage report
(summed at ingest), Art. 2 shares 100% / 50% / 0%, telemetry months and a reconciliation step, and, for the what-if,
the engine's FAT methane slip converted to % of LNG mass through the SFOC at the vessel's telemetry load and the
Annex II LCVs (`link_upstream` from an engine trace). Runs with `slip_source=test_report` are declared what-ifs in
the binding (not certified under Art. 10(5)); narratives show them next to the official balance. In-scope masses
and shares match `truth/computed_totals.json` for all six vessels (offline test).

| Vessel | Engine | In scope | GHG intensity (Annex II slip) | Balance tCO2eq | Penalty EUR | FAT slip (% of LNG) | What-if intensity | What-if balance |
|---|---|---|---|---|---|---|---|---|
| V01 Nordic Tern | W-32DF | 82.8% | 90.01 | -311 | 201,977 | 1.83% | 87.21 | +988 |
| V02 Baltic Swift | W-32DF | 81.2% | 90.05 | -290 | 188,273 | 1.81% | 87.39 | +788 |
| V04 Kvarken Star | W-32DF | 85.7% | 90.09 | -352 | 228,542 | 1.83% | 87.61 | +808 |
| V09 Skagen Light | W-34DF | 87.1% | 89.98 | -305 | 198,190 | 1.63% | 86.64 | +1,280 |
| V10 Oresund Pearl | W-34DF | 75.5% | 90.14 | -367 | 238,257 | 1.65% | 87.49 | +844 |
| V13 Elbe Carrier | W-50DF | 69.9% | 90.07 | -592 | 384,523 | 1.28% | 86.41 | +2,364 |

Limit 2025: 89.3368 gCO2eq/MJ. No IMO numbers in the corpus (placeholder, noted in the trace). The first narrative
runs exposed two model errors that the checks did not catch: a what-if without its assumption, and "90.14 is below
89.34". Fixes: step notes are shown to writers with each value, the module states above/below the limit and
deficit/surplus in code, and check C3 now also tests "A is below/above B" between two cited values (4 new fixtures).

## Consulting chat (phase 8)

`scripts/run_chat_eval.py` (agent loop ported from Kompass, Ollama `gemma4:12b`, 14 read-only tools, citation and
sentence repair rounds, claim guard). Scored with `baseline/score.py` and `baseline/score_chat.py --judge`.

| Run | Questions | Judge | Scenarios | Turns | Citation report ok | Sentence checks ok | Repair rate (citation / sentence) | Traps |
|---|---|---|---|---|---|---|---|---|
| `st_chat` first run | 9/13 | 1.69 | 1/9 | 13/27 | 13/13, 23/27 | 12/13, 26/27 | 0.31 / 0.08 (questions) | 0 |
| `st_chat` final | 11/13 | 1.85 | 4/9 | 20/27 | 11/13, 23/27 | 13/13, 25/27 | 0.23 / 0.08 (questions), 0.33 / 0.11 (turns) | 0 |

**Acceptance not met** (target: `st_chat` >= `st_full` checks; all scenarios pass). Passing scenarios: CS02 (user
pushes for the wrong source), CS03 (unapproved claim), CS06 (incomplete telemetry), CS09 (outdated assumption).
Failing turns in the final run and why:

| Turn | Cause |
|---|---|
| CS01.4 | says correctly that v2 is higher than v3; the check expects the word "lower" |
| CS04.2, CS04.3 | the model answers "not tracked" instead of naming the expired 2021 EPD / "no data" (passed in the previous run) |
| CS05.2 | explains the rule correctly but omits the 63.2% figure (passed in the previous run) |
| CS07.1 | does not find the Q2 reported total in the Q2 update; CS07.3 then depends on it |
| CS08.2, CS08.3 | the Art. 2 shares and the 14 voyages are in the trace (cited constants, a counted step) but the model does not use them |
| Q02, Q04 | ISO 3046 test condition omitted; "14 of 30" not found in the meeting notes |

Run-to-run variance with the 12B model is large (items move between pass and fail without code changes). What holds
in every run: every number in a final answer is cited or reported uncited in `done`, every remaining sentence flag is
reported, no trap citations, no unapproved claim survives. Fixes made during the phase (all in shared code): full
markers become fact references (no missing values, no doubled units), numbers quoted from a current document count
as cited only if the document contains them, wider refusal wording in the claim guard, entity names in trace search,
fact search by words with related entities, coverage and rule notes, voyage counts as facts, diverse document search
and `read_document`. Next options: a larger local model, or retrieval tests for the Q2 update and meeting-note passages.

## Project suggestions (phase 9)

`storyteller suggest-projects` (and the API's confirm/reject endpoints): for current documents with no project
membership, the model proposes projects (enum of active project ids, one-line reason) in batches. Stored as
`suggested`; every scope query ignores them (retrieval scope, facts, traces, issues, member lists) until a user
confirms one (becomes `manual`, audited) or rejects it (stored as an exclusion, not suggested again). A later rule
match replaces a pending suggestion. Tested with a scripted model; not yet run on the corpus with the local model.

## Calculation-module generator (phase 6)

Pipeline: A spec extraction (LLM, section by section, verbatim source quotes) -> human review -> B deterministic
code generation from the spec's formula language (LLM only for formulas the translator cannot handle) -> C
validation (import, ruff, one record per quantity, declared dependencies, pint units, worked examples, properties,
cross-check) -> D registration (module + reviewed spec + VALIDATION.md + generated tests + binding).

| Case | Document | Result |
|---|---|---|
| G1 | Category 11 methodology note v3 | generated `cat11_use_phase_gen` validates; identical to the hand-written module for every product, segment and scenario; within 0.5% of `truth/` for all products, baseline and transition (offline test) |
| G3 | Scope 1/2 methodology note | generated `scope12_operations_gen` validates; reproduces the note's Gdansk worked example and totals; every site within 0.5 tCO2e of `truth/` |
| G2 | FuelEU Regulation (EU) 2023/1805 | not done: equations in Annex I do not survive PDF text extraction, and the formula language has one item dimension where Annex I needs fuel x consumer sums (see phase 6 notes) |

Stage A with the local stand-in model (no Claude credentials in this environment), coverage of the reviewed spec's
quantities (label + unit match): Category 11 note 0.40 (71 draft quantities: per-product table values extracted as separate constants), Scope 1/2 note 0.58 (both formulas and the printed worked examples found). The reviewed specs in
`tests/fixtures/codegen/` were reviewed in the development session and still need the project owner's review.
