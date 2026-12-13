# Evaluation (samples)

Independent evaluator: recomputes from the raw SQLite files with its own SQL and does not import the production engine. Tiers: **hard-verified** (cutoff, budget, limits, arithmetic, citation existence, forbidden candidates, secondary gate) produce `fail`; **recomputed-verified** (metrics, comparison structure) and **estimated semantic** (grounding, test design) produce `degraded`. A `degraded` or `failed` agent status is never reported as `pass`.

## Aggregate

- cases: 37; verdicts: {'pass': 37}
- citation validity: 1.000; temporal correctness: 1.000; constraint-violation rate: 0.000
- hard violations by kind: none
- findings by kind: none
- optimality gap: not recomputed independently here; allocation optimality is covered by the engine's brute-force property tests (Stage 2) and every plan equals the canonical solve (output validator).

## Meta-evaluation (fault injection)

- clean reference answers with a hard finding (false alarms): 0 of 37

| fault | injected | caught | missed |
|---|---|---|---|
| future_snapshot | 30 | 30 | - |
| budget_overrun | 35 | 35 | - |
| wrong_citation | 37 | 37 | - |
| peer_allocation | 35 | 35 | - |
| secondary_check_bypass | 32 | 32 | - |
| wrong_unallocated_sum | 37 | 37 | - |

## Verdicts

| case_id | verdict | reasons |
|---|---|---|
| case_01 | pass | - |
| case_02 | pass | - |
| case_03 | pass | - |
| case_04 | pass | - |
| case_05 | pass | - |
| case_06 | pass | - |
| case_07 | pass | - |
| case_08 | pass | - |
| case_09 | pass | - |
| case_10 | pass | - |
| case_11 | pass | - |
| case_12 | pass | - |
| case_13 | pass | - |
| case_14 | pass | - |
| case_15 | pass | - |
| case_16 | pass | - |
| case_17 | pass | - |
| case_18 | pass | - |
| case_19 | pass | - |
| case_20 | pass | - |
| case_21 | pass | - |
| case_22 | pass | - |
| case_23 | pass | - |
| case_24 | pass | - |
| case_25 | pass | - |
| case_26 | pass | - |
| case_27 | pass | - |
| case_28 | pass | - |
| case_29 | pass | - |
| case_30 | pass | - |
| case_31 | pass | - |
| case_32 | pass | - |
| case_33 | pass | - |
| case_34 | pass | - |
| case_35 | pass | - |
| case_636 | pass | - |
| case_637 | pass | - |
