# Interpreter gold evaluation

Cases: 82  status: {'complete': 76, 'degraded': 5, 'failed': 1}  cache=off

- rule-atom recall: 56/59 = 0.949
- rule-atom precision: 59/73 = 0.808
- essential recall: 34/35 = 0.971
- hallucinated scored atoms (unmatched predictions): 14
- correction rounds used: 30  salvage-dropped cases: 5  arbitrated cases: 13  cases with unresolved notes: 63
- LLM calls: 232  prompt tokens: 635395  completion tokens: 119035  tokens per parse: 3252  cache hits: 0

| kind | gold | recalled | predicted | correct |
|---|---|---|---|---|
| conditional_test | 5 | 5 | 6 | 5 |
| contribution_terms | 16 | 16 | 18 | 16 |
| exclude_candidates | 1 | 1 | 4 | 3 |
| group_cap | 5 | 5 | 5 | 5 |
| min_confirmed_outcomes | 5 | 5 | 5 | 5 |
| reference_delivery | 5 | 5 | 9 | 5 |
| reservation_alternatives | 6 | 6 | 12 | 7 |
| secondary_constraint | 2 | 1 | 1 | 1 |
| stress_test | 7 | 6 | 7 | 6 |
| test_design | 7 | 6 | 6 | 6 |

## Differences
- case_27 [complete] missed=[] extra=[{"kind": "contribution_terms"}] notes=[]
- case_28 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 1}] extra=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": null}] notes=[]
- case_636 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['1 disagreement(s) arbitrated']
- case_637 [complete] missed=[{"kind": "test_design", "media_per_arm_usd": 25}] extra=[{"kind": "reservation_alternatives"}] notes=['1 disagreement(s) arbitrated']
- case_36 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_44 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_296 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_82 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_332 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_2416"}, {"kind": "reference_delivery", "delivery_id": "delivery_2417"}] notes=[]
- case_401 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_2428"}] notes=[]
- case_382 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_429 [failed] missed=[{"kind": "secondary_constraint", "operator": "<=", "limit_pct": 0}] extra=[] notes=['primary parse invalid after one correction round']
- case_16 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_26 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_30 [degraded] missed=[] extra=[{"kind": "conditional_test", "ad_ids": []}, {"kind": "contribution_terms"}] notes=['ungrounded rules were dropped after the correction round', '1 disagreement(s) arbitrated']
- case_258 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_1548"}] notes=[]
- case_457 [complete] missed=[] extra=[{"kind": "exclude_candidates", "markets": ["nashik"]}] notes=['1 disagreement(s) arbitrated']
