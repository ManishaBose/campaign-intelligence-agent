# Interpreter gold evaluation

Cases: 82  status: {'complete': 80, 'degraded': 2}  cache=on

- rule-atom recall: 52/59 = 0.881
- rule-atom precision: 52/63 = 0.825
- essential recall: 35/35 = 1.000
- hallucinated scored atoms (unmatched predictions): 11
- correction rounds used: 28  salvage-dropped cases: 1  arbitrated cases: 12  cases with unresolved notes: 66
- LLM calls: 234  prompt tokens: 596044  completion tokens: 118523  tokens per parse: 3054  cache hits: 3

| kind | gold | recalled | predicted | correct |
|---|---|---|---|---|
| conditional_test | 5 | 5 | 5 | 5 |
| contribution_terms | 16 | 16 | 17 | 16 |
| exclude_candidates | 1 | 1 | 3 | 1 |
| group_cap | 5 | 5 | 5 | 5 |
| min_confirmed_outcomes | 5 | 5 | 5 | 5 |
| reference_delivery | 5 | 5 | 8 | 5 |
| reservation_alternatives | 6 | 6 | 9 | 6 |
| secondary_constraint | 2 | 2 | 2 | 2 |
| stress_test | 7 | 2 | 4 | 2 |
| test_design | 7 | 5 | 5 | 5 |

## Differences
- case_03 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures"}] extra=[] notes=[]
- case_25 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 1}] extra=[] notes=[]
- case_28 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 1}] extra=[] notes=[]
- case_636 [complete] missed=[{"kind": "test_design", "media_per_arm_usd": 25}] extra=[{"kind": "reservation_alternatives"}] notes=['2 disagreement(s) arbitrated']
- case_637 [complete] missed=[{"kind": "test_design", "media_per_arm_usd": 25}] extra=[] notes=['1 disagreement(s) arbitrated']
- case_429 [degraded] missed=[] extra=[] notes=["second parse invalid; essential rules not cross-checked: - [missing_params] r1 secondary_constraint requires ['metric', 'operator', 'limit_pct']"]
- case_642 [complete] missed=[{"kind": "stress_test", "stress_mode": "worst_case_unresolved"}] extra=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 2}] notes=[]
- case_643 [complete] missed=[{"kind": "stress_test", "stress_mode": "worst_case_unresolved"}] extra=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 2}] notes=[]
- case_01 [complete] missed=[] extra=[{"kind": "contribution_terms", "ad": "ad_12", "value": 55.0}] notes=['1 disagreement(s) arbitrated']
- case_14 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_19 [complete] missed=[] extra=[{"kind": "exclude_candidates", "markets": ["chicago"]}] notes=[]
- case_22 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_353"}] notes=[]
- case_23 [complete] missed=[] extra=[{"kind": "exclude_candidates", "markets": ["los angeles"]}] notes=[]
- case_26 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_30 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['1 disagreement(s) arbitrated']
- case_32 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_517"}] notes=[]
- case_550 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_529"}] notes=[]
