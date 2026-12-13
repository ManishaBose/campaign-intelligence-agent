# Interpreter gold evaluation

Cases: 82  status: {'complete': 78, 'degraded': 4}  cache=off

- rule-atom recall: 57/59 = 0.966
- rule-atom precision: 59/68 = 0.868
- essential recall: 35/35 = 1.000
- hallucinated scored atoms (unmatched predictions): 9
- correction rounds used: 27  salvage-dropped cases: 4  arbitrated cases: 29  cases with unresolved notes: 66
- LLM calls: 261  prompt tokens: 750298  completion tokens: 138886  tokens per parse: 3407  cache hits: 0

| kind | gold | recalled | predicted | correct |
|---|---|---|---|---|
| conditional_test | 5 | 5 | 5 | 5 |
| contribution_terms | 16 | 16 | 17 | 16 |
| exclude_candidates | 1 | 1 | 3 | 3 |
| group_cap | 5 | 5 | 5 | 5 |
| min_confirmed_outcomes | 5 | 5 | 5 | 5 |
| reference_delivery | 5 | 5 | 7 | 5 |
| reservation_alternatives | 6 | 6 | 11 | 6 |
| secondary_constraint | 2 | 2 | 2 | 2 |
| stress_test | 7 | 6 | 7 | 6 |
| test_design | 7 | 6 | 6 | 6 |

## Differences
- case_27 [complete] missed=[] extra=[{"kind": "contribution_terms"}] notes=['majority vote of three parses', '2 disagreement(s) arbitrated']
- case_28 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 1}] extra=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": null}] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_637 [complete] missed=[{"kind": "test_design", "media_per_arm_usd": 25}] extra=[] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_36 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_44 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_158 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_296 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_291 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_14 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_16 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_18 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_285"}] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_22 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round', 'majority vote of three parses']
- case_24 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_389"}] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_26 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round', 'majority vote of three parses']
