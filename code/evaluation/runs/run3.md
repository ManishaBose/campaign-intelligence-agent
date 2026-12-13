# Interpreter gold evaluation

Cases: 82  status: {'complete': 73, 'failed': 2, 'degraded': 7}  cache=on

- rule-atom recall: 53/59 = 0.898
- rule-atom precision: 58/64 = 0.906
- essential recall: 31/35 = 0.886
- hallucinated scored atoms (unmatched predictions): 6
- correction rounds used: 26  salvage-dropped cases: 7  arbitrated cases: 10  cases with unresolved notes: 63
- LLM calls: 227  prompt tokens: 614343  completion tokens: 116430  tokens per parse: 3219  cache hits: 7

| kind | gold | recalled | predicted | correct |
|---|---|---|---|---|
| conditional_test | 5 | 5 | 5 | 5 |
| contribution_terms | 16 | 14 | 14 | 14 |
| exclude_candidates | 1 | 1 | 3 | 3 |
| group_cap | 5 | 5 | 5 | 5 |
| min_confirmed_outcomes | 5 | 5 | 5 | 5 |
| reference_delivery | 5 | 5 | 7 | 6 |
| reservation_alternatives | 6 | 4 | 11 | 6 |
| secondary_constraint | 2 | 2 | 2 | 2 |
| stress_test | 7 | 6 | 6 | 6 |
| test_design | 7 | 6 | 6 | 6 |

## Differences
- case_28 [complete] missed=[{"kind": "stress_test", "stress_mode": "additional_failures", "stress_k": 1}] extra=[] notes=[]
- case_636 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['1 disagreement(s) arbitrated']
- case_637 [complete] missed=[{"kind": "test_design", "media_per_arm_usd": 25}] extra=[] notes=[]
- case_36 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=[]
- case_346 [failed] missed=[{"kind": "contribution_terms", "ad": "ad_92", "value": 17.8}, {"kind": "contribution_terms", "ad": "ad_93", "value": 27.85}, {"kind": "reservation_alternatives"}] extra=[] notes=['primary parse invalid after one correction round']
- case_197 [failed] missed=[{"kind": "reservation_alternatives"}] extra=[] notes=['arbitrated spec failed re-validation']
- case_332 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_382 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_429 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round', "second parse invalid; essential rules not cross-checked: - [missing_params] r2 secondary_constraint requires ['metric', 'operator', 'limit_pct']"]
- case_01 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_14 [complete] missed=[] extra=[{"kind": "reference_delivery", "delivery_id": "Pacific promo with the most confirmed two-channel publishes"}, {"kind": "reservation_alternatives"}] notes=[]
- case_16 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_26 [degraded] missed=[] extra=[] notes=['ungrounded rules were dropped after the correction round']
- case_30 [degraded] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['ungrounded rules were dropped after the correction round', '1 disagreement(s) arbitrated']
- case_457 [complete] missed=[] extra=[{"kind": "reservation_alternatives"}] notes=['2 disagreement(s) arbitrated']
