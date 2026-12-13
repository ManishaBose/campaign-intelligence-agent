# Interpreter gold evaluation

Cases: 82  status: {'complete': 81, 'degraded': 1}  cache=on

- rule-atom recall: 47/59 = 0.797
- rule-atom precision: 48/63 = 0.762
- essential recall: 29/35 = 0.829
- hallucinated scored atoms (unmatched predictions): 15
- correction rounds used: 21  salvage-dropped cases: 1  arbitrated cases: 22  cases with unresolved notes: 59
- LLM calls: 237  prompt tokens: 0  completion tokens: 0  tokens per parse: 0  cache hits: 237

| kind | gold | recalled | predicted | correct |
|---|---|---|---|---|
| conditional_test | 5 | 5 | 5 | 5 |
| contribution_terms | 16 | 10 | 12 | 10 |
| exclude_candidates | 1 | 1 | 6 | 1 |
| group_cap | 5 | 5 | 8 | 5 |
| min_confirmed_outcomes | 5 | 5 | 5 | 5 |
| reference_delivery | 5 | 5 | 7 | 5 |
| reservation_alternatives | 6 | 6 | 10 | 7 |
| secondary_constraint | 2 | 2 | 2 | 2 |
| stress_test | 7 | 3 | 3 | 3 |
| test_design | 7 | 5 | 5 | 5 |

## Differences
- case_03 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures"}] extra=[] notes=[]
- case_25 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 1}] extra=[] notes=[]
- case_28 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 1}] extra=[] notes=[]
- case_636 [complete] missed=[{"kind": "test_design", "media_per_arm_usd": 25}] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_637 [complete] missed=[{"kind": "test_design", "media_per_arm_usd": 25}] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_291 [complete] missed=[{"kind": "contribution_terms", "ad": "ad_127", "value": 5.2}, {"kind": "contribution_terms", "ad": "ad_128", "value": 7.55}] extra=[{"kind": "contribution_terms"}] notes=['1 disagreement(s) arbitrated']
- case_346 [complete] missed=[{"kind": "contribution_terms", "ad": "ad_92", "value": 17.8}, {"kind": "contribution_terms", "ad": "ad_93", "value": 27.85}] extra=[{"kind": "contribution_terms"}] notes=['1 disagreement(s) arbitrated']
- case_518 [complete] missed=[{"kind": "contribution_terms", "ad": "ad_127", "value": 8.15}, {"kind": "contribution_terms", "ad": "ad_128", "value": 6.1}] extra=[] notes=[]
- case_642 [complete] missed=[{"kind": "stress_test", "stress_mode": "worst_case_unresolved"}] extra=[] notes=[]
- case_01 [complete] missed=[] extra=[{"kind": "group_cap", "ad_ids": ["ad_12"], "cap_versions": {"": 55.0}}] notes=['1 disagreement(s) arbitrated']
- case_11 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "delivery_169"}] notes=[]
- case_15 [complete] missed=[] extra=[{"kind": "exclude_candidates", "markets": ["area a"]}] notes=['1 disagreement(s) arbitrated']
- case_16 [complete] missed=[] extra=[{"kind": "group_cap", "ad_ids": ["ad_69"], "cap_versions": {"": 30.0}}] notes=['1 disagreement(s) arbitrated']
- case_18 [complete] missed=[] extra=[{"kind": "exclude_candidates", "markets": ["greater london", "west midlands"]}] notes=[]
- case_19 [complete] missed=[] extra=[{"kind": "exclude_candidates", "markets": ["chicago"]}] notes=[]
- case_23 [complete] missed=[] extra=[{"kind": "exclude_candidates", "markets": ["los angeles"]}, {"kind": "reference_delivery", "delivery_id": "delivery_370"}] notes=[]
- case_26 [complete] missed=[] extra=[{"kind": "group_cap", "ad_ids": ["ad_120"], "cap_versions": {"": 25.0}}] notes=['2 disagreement(s) arbitrated']
- case_35 [degraded] missed=[] extra=[{"kind": "exclude_candidates", "ad_ids": ["ad_75"], "scope_ids": []}] notes=['ungrounded rules were dropped after the correction round', '2 disagreement(s) arbitrated']
- case_457 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['2 disagreement(s) arbitrated']
