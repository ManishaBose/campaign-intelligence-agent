# Interpreter gold evaluation

Cases: 82  status: {'complete': 78, 'degraded': 4}  cache=off

- rule-atom recall: 57/59 = 0.966
- rule-atom precision: 61/69 = 0.884
- essential recall: 35/35 = 1.000
- hallucinated scored atoms (unmatched predictions): 8
- correction rounds used: 24  salvage-dropped cases: 3  arbitrated cases: 13  cases with unresolved notes: 60
- LLM calls: 230  prompt tokens: 653492  completion tokens: 120997  tokens per parse: 3367  cache hits: 0

| kind | gold | recalled | predicted | correct |
|---|---|---|---|---|
| conditional_test | 5 | 5 | 5 | 5 |
| contribution_terms | 16 | 16 | 17 | 16 |
| exclude_candidates | 1 | 1 | 3 | 3 |
| group_cap | 5 | 5 | 5 | 5 |
| min_confirmed_outcomes | 5 | 5 | 5 | 5 |
| reference_delivery | 5 | 5 | 9 | 6 |
| reservation_alternatives | 6 | 6 | 10 | 6 |
| secondary_constraint | 2 | 2 | 3 | 3 |
| stress_test | 7 | 6 | 6 | 6 |
| test_design | 7 | 6 | 6 | 6 |

## Differences
- case_28 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 1}] extra=[] notes=[]
- case_637 [complete] missed=[{"kind": "test_design", "media_per_arm_usd": 25}] extra=[] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_36 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['majority vote of three parses', '2 disagreement(s) arbitrated']
- case_44 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_158 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_296 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_332 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_2416"}] notes=[]
- case_429 [degraded] missed=[] extra=[] notes=["second parse invalid; essential rules not cross-checked: - [missing_params] r2 secondary_constraint requires ['metric', 'operator', 'limit_pct']"]
- case_12 [complete] missed=[] extra=[{"kind": "contribution_terms"}] notes=['majority vote of three parses', '1 disagreement(s) arbitrated']
- case_16 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_18 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_285"}, {"kind": "reference_delivery", "delivery_id": "delivery_286"}] notes=[]
- case_26 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_33 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
