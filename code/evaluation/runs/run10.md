# Interpreter gold evaluation

Cases: 82  status: {'complete': 77, 'degraded': 4, 'failed': 1}  cache=off

- rule-atom recall: 53/59 = 0.898
- rule-atom precision: 55/66 = 0.833
- essential recall: 32/35 = 0.914
- hallucinated scored atoms (unmatched predictions): 11
- correction rounds used: 30  salvage-dropped cases: 4  arbitrated cases: 28  cases with unresolved notes: 64
- LLM calls: 255  prompt tokens: 731617  completion tokens: 137728  tokens per parse: 3409  cache hits: 0

| kind | gold | recalled | predicted | correct |
|---|---|---|---|---|
| conditional_test | 5 | 5 | 6 | 5 |
| contribution_terms | 16 | 14 | 16 | 14 |
| exclude_candidates | 1 | 1 | 3 | 3 |
| group_cap | 5 | 5 | 5 | 5 |
| min_confirmed_outcomes | 5 | 5 | 5 | 5 |
| reference_delivery | 5 | 5 | 8 | 5 |
| reservation_alternatives | 6 | 6 | 10 | 6 |
| secondary_constraint | 2 | 1 | 1 | 1 |
| stress_test | 7 | 5 | 6 | 5 |
| test_design | 7 | 6 | 6 | 6 |

## Differences
- case_03 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures"}] extra=[] notes=[]
- case_27 [complete] missed=[] extra=[{"kind": "contribution_terms"}] notes=['majority vote of three parses', '2 disagreement(s) arbitrated']
- case_28 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 1}] extra=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": null}] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_637 [complete] missed=[{"kind": "test_design", "media_per_arm_usd": 25}] extra=[] notes=['majority vote of three parses', '3 disagreement(s) arbitrated']
- case_36 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_44 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_158 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_296 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_291 [complete] missed=[{"kind": "contribution_terms", "ad": "ad_127", "value": 5.2}, {"kind": "contribution_terms", "ad": "ad_128", "value": 7.55}] extra=[] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_332 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_2416"}] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_382 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_429 [failed] missed=[{"kind": "secondary_constraint", "operator": "<=", "limit_pct": 0}] extra=[] notes=['primary parse invalid after one correction round']
- case_16 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_18 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_285"}, {"kind": "reference_delivery", "delivery_id": "delivery_286"}] notes=['majority vote of three parses', '2 disagreement(s) arbitrated']
- case_26 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_30 [degraded] missed=[] extra=[{"kind": "conditional_test", "ad_ids": []}, {"kind": "contribution_terms"}] notes=['ungrounded rules were dropped after the correction round', 'majority vote of three parses']
