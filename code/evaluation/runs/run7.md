# Interpreter gold evaluation

Cases: 82  status: {'complete': 75, 'degraded': 6, 'failed': 1}  cache=off

- rule-atom recall: 56/59 = 0.949
- rule-atom precision: 58/66 = 0.879
- essential recall: 34/35 = 0.971
- hallucinated scored atoms (unmatched predictions): 8
- correction rounds used: 24  salvage-dropped cases: 6  arbitrated cases: 13  cases with unresolved notes: 58
- LLM calls: 234  prompt tokens: 665598  completion tokens: 120049  tokens per parse: 3357  cache hits: 0

| kind | gold | recalled | predicted | correct |
|---|---|---|---|---|
| conditional_test | 5 | 5 | 5 | 5 |
| contribution_terms | 16 | 16 | 17 | 16 |
| exclude_candidates | 1 | 1 | 3 | 3 |
| group_cap | 5 | 5 | 5 | 5 |
| min_confirmed_outcomes | 5 | 5 | 5 | 5 |
| reference_delivery | 5 | 5 | 8 | 5 |
| reservation_alternatives | 6 | 6 | 10 | 6 |
| secondary_constraint | 2 | 1 | 1 | 1 |
| stress_test | 7 | 5 | 5 | 5 |
| test_design | 7 | 7 | 7 | 7 |

## Differences
- case_27 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 1}] extra=[] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_28 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 1}] extra=[] notes=[]
- case_36 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_44 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_158 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_296 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_82 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_401 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_2428"}] notes=[]
- case_382 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_429 [failed] missed=[{"kind": "secondary_constraint", "operator": "<=", "limit_pct": 0}] extra=[] notes=['primary parse invalid after one correction round']
- case_01 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_12 [complete] missed=[] extra=[{"kind": "contribution_terms"}] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_16 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_18 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_285"}] notes=[]
- case_26 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_31 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_501"}] notes=[]
- case_161 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
