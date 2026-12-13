# Interpreter gold evaluation

Cases: 82  status: {'complete': 78, 'failed': 1, 'degraded': 3}  cache=off

- rule-atom recall: 57/59 = 0.966
- rule-atom precision: 60/69 = 0.870
- essential recall: 34/35 = 0.971
- hallucinated scored atoms (unmatched predictions): 9
- correction rounds used: 22  salvage-dropped cases: 3  arbitrated cases: 12  cases with unresolved notes: 53
- LLM calls: 221  prompt tokens: 597926  completion tokens: 103847  tokens per parse: 3175  cache hits: 0

| kind | gold | recalled | predicted | correct |
|---|---|---|---|---|
| conditional_test | 5 | 5 | 5 | 5 |
| contribution_terms | 16 | 16 | 17 | 16 |
| exclude_candidates | 1 | 1 | 3 | 3 |
| group_cap | 5 | 5 | 5 | 5 |
| min_confirmed_outcomes | 5 | 5 | 5 | 5 |
| reference_delivery | 5 | 5 | 6 | 6 |
| reservation_alternatives | 6 | 6 | 13 | 6 |
| secondary_constraint | 2 | 1 | 1 | 1 |
| stress_test | 7 | 6 | 7 | 6 |
| test_design | 7 | 7 | 7 | 7 |

## Differences
- case_27 [complete] missed=[] extra=[{"kind": "contribution_terms"}] notes=['1 disagreement(s) arbitrated']
- case_28 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 1}] extra=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": null}] notes=[]
- case_636 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['1 disagreement(s) arbitrated']
- case_637 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['2 disagreement(s) arbitrated']
- case_36 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_44 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_158 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_296 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_429 [failed] missed=[{"kind": "secondary_constraint", "operator": "<=", "limit_pct": 0}] extra=[] notes=['primary parse invalid after one correction round']
- case_16 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_26 [degraded] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['ungrounded rules were dropped after the correction round', '1 disagreement(s) arbitrated']
- case_30 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round', '1 disagreement(s) arbitrated']
