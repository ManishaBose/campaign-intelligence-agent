# Interpreter gold evaluation

Cases: 82  status: {'complete': 75, 'degraded': 5, 'failed': 2}  cache=on

- rule-atom recall: 53/59 = 0.898
- rule-atom precision: 56/64 = 0.875
- essential recall: 31/35 = 0.886
- hallucinated scored atoms (unmatched predictions): 8
- correction rounds used: 29  salvage-dropped cases: 5  arbitrated cases: 9  cases with unresolved notes: 63
- LLM calls: 227  prompt tokens: 625752  completion tokens: 114178  tokens per parse: 3260  cache hits: 8

| kind | gold | recalled | predicted | correct |
|---|---|---|---|---|
| conditional_test | 5 | 5 | 5 | 5 |
| contribution_terms | 16 | 14 | 14 | 14 |
| exclude_candidates | 1 | 1 | 3 | 3 |
| group_cap | 5 | 5 | 5 | 5 |
| min_confirmed_outcomes | 5 | 5 | 5 | 5 |
| reference_delivery | 5 | 5 | 9 | 6 |
| reservation_alternatives | 6 | 5 | 9 | 5 |
| secondary_constraint | 2 | 1 | 1 | 1 |
| stress_test | 7 | 6 | 7 | 6 |
| test_design | 7 | 6 | 6 | 6 |

## Differences
- case_28 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 1}] extra=[] notes=[]
- case_636 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['1 disagreement(s) arbitrated']
- case_637 [degraded] missed=[{"kind": "test_design", "media_per_arm_usd": 25}] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_36 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_44 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_59 [failed] missed=[{"kind": "contribution_terms", "ad": "ad_101", "value": 9.2}, {"kind": "contribution_terms", "ad": "ad_102", "value": 6.3}, {"kind": "reservation_alternatives"}] extra=[] notes=['primary parse invalid after one correction round']
- case_197 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_332 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_2416"}] notes=[]
- case_382 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_429 [failed] missed=[{"kind": "secondary_constraint", "operator": "<=", "limit_pct": 0}] extra=[] notes=['primary parse invalid after one correction round']
- case_16 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_18 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_285"}, {"kind": "reference_delivery", "delivery_id": "delivery_286"}] notes=[]
- case_19 [complete] missed=[] extra=[{"kind": "stress_test", "stress_mode": "worst_case_unresolved", "stress_k": null}] notes=[]
- case_26 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_30 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['1 disagreement(s) arbitrated']
