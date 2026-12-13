# INTERVIEW PREP: one-hour study sheet

Rule from past feedback: **answer "how exactly" with ONE code-grounded sentence (formula + file) first, then add framing.**
Read order for the hour: §1 (5 min) → §2 (5) → §3 formulas (15) → §4 names (10) → §5 trade-offs (10) → §6 production (5) → §7 Q&A (10) → §8 weak spots (5).

---

## 1. The 60-second pitch (memorize verbatim)

"We recommend how to spend each client's remaining ad budget for 500 requests. It is a **constrained optimization**, not a ranking: optimize the client's primary metric (cost per fulfilled order, net value, or confirmed outcomes) subject to a secondary limit (e.g. return rate <= 8%), the remaining budget, spend caps and capacity, using **only evidence visible by `as_of`**.
Architecture: **deterministic Python owns every number and rule** (exact rational solver, metrics, eligibility, cutoffs); an **LLM only interprets free-text rules into a validated spec** and **writes judgement** (rationale, creative advice, comparison reasoning) through a bounded tool-calling loop. The model cannot change money: allocations always equal the canonical solve. An **independent evaluator** recomputes from raw SQLite without importing the production code and fault-injects six error types to prove it catches them."

Result numbers: **37/37 sample allocations identical to the published answers; 500 scored cases: 485 pass, 15 degraded, 0 fail; evaluator caught every injected fault with 0 false alarms; ~3.2 agent steps, ~12k tokens per case; ~129 pytest tests.**

## 2. Data flow (draw this on a whiteboard)

```
request row (as_of, budget, objective, secondary limit, question)
  -> data/ (case-bound, as_of-filtered raw evidence bundle)
  -> spec/ interpreter (LLM, gpt-4.1, temp 0, strict JSON schema, majority of 3 parses for essential rules)
       -> spec/validator (quote must occur in cited source; IDs resolve; typed params; 1 correction round; else fail closed)
       -> spec/compiler -> OptimizationProblem
  -> engine/ (snapshots -> metrics -> eligibility -> limits -> allocation)  => EvaluatedEvidencePack + canonical solve
  -> agent/ (native tool calling, 12 steps / 20 calls / 120k tokens / timeout; findings; finalize)
  -> output/assembler (builds all numbers deterministically) -> output/validator (hard checks) -> output.csv
  -> evaluation/ (independent recompute + checks + fault injection) -> evaluation.md
```
Fallback at every LLM step: deterministic plan (`engine/baseline.py`, `output/fallback.py`) so every case gets a valid row. Status values: `complete` / `degraded` / `failed` (failed = fund nothing, say why).

## 3. THE CORE FORMULAS (one sentence + file each)

1. **Cost per outcome** = spend / qualifying outcomes (`engine/metrics.py: cost_per_outcome`; `None` if outcomes null or 0, never a fake 0). *Clicks are not outcomes*: 500 clicks, 25 orders -> use 25.
2. **Secondary rate** = 100 x numerator / denominator, compared **exactly with `Fraction`** against the limit with the operator `<=` / `>=` (`engine/eligibility.py: meets_limit`). Returns **True / False / None**; `None` = not established (pending/unavailable) and is **not fundable**. (Avoids float errors such as 8.000000001 vs 8.)
3. **Multiple constraints**: pass only if **all** pass; any definite False fails; otherwise any None -> unestablished (`combine_constraints`).
4. **Pooling**: pooled cost = **total spend / total outcomes** over all deliveries of a (scope, ad), NOT the mean of per-delivery costs. Example: $100 for 20 outcomes ($5 each) plus $200 for 10 outcomes ($20 each) = $300 / 30 = **$10**, whereas averaging the two costs gives $12.50 (wrong). Always sum, then divide (`pool_candidate`). Pooled status uses the **worst-component rule**: pending > unavailable > partial_window > projected > confirmed (`combine_status`).
5. **Snapshot selection** (`engine/snapshots.py: select_outcome_snapshot`): among reports with `reported_on <= as_of` for (delivery, event), drop non-authoritative ones ("operational dashboard", "dashboard placeholder", "planning deck", "provisional") when an authoritative one exists, take the latest by (`reported_on`, `report_id`). Null count + `settles_on` -> **pending**; null and no date -> **unavailable**; "partial export / incomplete" -> **partial_window**. Null != 0: confirmed zero is numeric 0, pending is JSON null.
6. **Allocation objective** (`engine/allocation.py`): maximize sum(c_i x_i) s.t. budget, shared scope caps, group caps, per-(scope,ad) limits, capacity-derived caps. Coefficient c_i = outcomes per dollar (`cost_per_outcome` and `max_confirmed_outcomes`); for `net_value`: c_i = outcomes/$ x value per outcome - 1 (spend a dollar only if it returns more than it costs). Primary value for net_value = outcomes x value - spend (`metrics.primary_value`).
7. **Exact solver**: divisible spend is a small LP; with a handful of candidates we **enumerate the feasible polytope's vertices in rational arithmetic** (`_vertices`, `_solve_divisible`) and take the lexicographic best. **Tie-break order: (1) maximize objective, (2) spend less money, (3) fill candidates by priority = higher per-dollar coefficient, then `scope_id`, then `ad_id`.** Indivisible **reservation blocks** use subset enumeration with exclusion groups, budget and scope caps; ties by block_id tuple. Output has a **binding-constraint report** ("budget", "nonneg", caps).
8. **Experiment cost / time** (`engine/experiments.py`): cost = arms x media_per_arm + setup_fee + other_fees; `fits_budget` = cost <= (budget - allocated); `shortfall` = max(0, cost - available); ready date = start + delivery_days + review_days; `fits_deadline` only when a deadline is stated.
9. **Unallocated** = budget - sum(allocations) (`unallocated_budget`). Amounts floored to cents (`_floor_cents`) so we never exceed budget.
10. **Capacity -> spend cap**: remaining_capacity x cost_per_outcome (`limits.capacity_spend_cap`); capacity 0 closes the candidate (`capacity_closed`).

### Candidate dispositions (`engine/eligibility.py: Disposition`) - know all 11
`eligible, not_client_ad (peer ads can never be funded), scope_ineligible, capacity_closed, primary_pending, primary_unavailable, primary_zero_outcomes, secondary_fails, secondary_pending, secondary_unavailable, below_min_confirmed`.
Finalization is **refused until every candidate has a disposition** (coverage check).

### Metric statuses (`snapshots.py`): `confirmed, pending, unavailable, partial_window, projected`.

## 4. Names you must say without hints

**Rule vocabulary** (`models/spec.py: RuleKind`, closed set of 13): `outcome_definition, reference_delivery, min_confirmed_outcomes, group_cap, contribution_terms, reservation_alternatives, secondary_constraint, exclude_candidates, stress_test, test_design, conditional_test, creative_edit_feasibility, distractor_claim`.
**Requested outputs** (`RequestedOutput`): `rollout_allocation, completed_comparison_review, propose_test, creative_recommendation, peer_benchmark, stress_test, metric_report, explain_only`.
**Tools (10):** `get_candidate, inspect_delivery_evidence, get_comparison, get_video_segments, get_creative_facts, get_peer_benchmark, solve_scenario, estimate_experiment, submit_finding, finalize`. Rules: **no `as_of`/`case_id`/budget parameters** (the model cannot widen the cutoff), every output carries evidence handles, errors are typed machine-readable objects, calls idempotent, duplicate calls rejected (`ErrorCode.DUPLICATE_CALL`).
**Agent limits** (`config.AgentLimits`): max_steps 12, max_tool_calls 20, max_tokens_per_case 120_000, request_timeout_s 90, max_retries 5.
**Output columns:** `case_id, allocations_json, unallocated_budget_usd, decision_metrics_json, creative_recommendations_json, comparisons_json, evidence_refs_json, rationale`.
**Output validator hard checks** (`output/validator.py`): column contract; allocation/metric/creative/comparison shapes; proposed comparison has `comparison_id: null` + `decision_rule`; analyzed has recorded id + finding; evidence refs have source_id + detail; non-empty rationale; requested outputs present (proposed test, completed-comparison review).
**Evaluator hard checks** (fail): schema, negative amount, budget_overrun, unallocated_sum, duplicate_allocation, unknown_candidate, peer_allocated, wrong_campaign, wrong_scope, ineligible_scope, scope_cap, ad_limit, capacity_closed, secondary_unestablished, secondary_bypass, secondary_claim, wrong_citation, future_evidence. **Soft** (degraded): metrics_missing, spend/outcome/secondary/varied mismatch, test_not_isolated, test_fixed_missing, test_rule_missing, creative_incomplete, duplicate_ref, ungrounded_numbers, no_rationale.
**Six injected faults** (`evaluation/meta.py`): future_snapshot, budget_overrun, wrong_citation, peer_allocation, secondary_check_bypass, wrong_unallocated_sum. Each caught in 100% of injections; 0 false alarms on 37 clean answers.
**A/B analysis** (`engine/ab_analysis.py`): assignment validity `clean / contaminated / unknown` from `assignment_method` text patterns; isolated variable from `changed_element` + `held_fixed`; "also changes / in addition to" = confound. The model may **never claim causality** unless design flags show one isolated variable and valid assignment.
**Grounding** (`output/grounding.py`): every number in rationale must appear in tool results (or be derivable); ungrounded sentences are **removed** and the case becomes `degraded`. Prohibition guard in `tools/toolbox.py` (`PROHIBITION`) stops a threshold remark from becoming an exclusion (case_25 bug).

## 5. Key design decisions and trade-offs (say "because ... at the cost of ...")

| Decision | Why | Cost / alternative |
|---|---|---|
| Python owns numbers; LLM judges | Money must be reproducible and auditable; LLMs hallucinate arithmetic | Less "agentic" freedom; narrative can't alter allocation |
| LLM -> closed-vocabulary **RequirementSpec**, not free code | Rules exist only in prose (caps, reservations, contribution). Closed schema + quote check = checkable, no hallucinated rules | Rare unseen rule kinds degrade to request-level limits |
| **Quote must occur in cited source** | Cheap, mechanical hallucination test | Paraphrase fails -> correction round |
| **Majority of 3 parses** for essential rules | Gateway non-deterministic even at temp 0; single parse flipped rules between runs | 3x interpreter tokens; Stage 3 stability gate still not fully met |
| Exact rational (`Fraction`) vertex enumeration | Deterministic ties, no float drift, provably optimal for small problems; brute-force property tests | Not scalable to hundreds of candidates (cases have a handful) -> would switch to LP/MILP solver |
| **Fail closed**: spec fails -> request-level limit only; failed -> fund nothing | A wrong spend recommendation harms the client more than an empty one | Lower recall on hard cases (15 degraded) |
| Tools take no `as_of` | Look-ahead bias is the central trap; can't be prompt-injected away | Tools are less general |
| Independent evaluator (no engine imports) | A grader that shares code shares bugs | Duplicate logic; evaluator uses simpler "latest visible report" so mismatches are only `degraded` |
| Fault injection ("test the tester") | Proves the evaluator can fail | Only six fault types |
| Cache LLM calls by hash | Cheap reruns, reproducible submission | Reruns without cache can differ slightly |
| gpt-4.1 / gpt-4.1-mini (gpt-5 not on gateway) | Probed available deployments | Vision captions are lower-trust; used only to justify tests/creative ideas |
| Deterministic baseline plan for every case | Agent can only *add* judgement, never lose a valid answer | Agent gain is mostly narrative/creative |

## 6. Production judgment: two user-harm scenarios (signal + fallback)

**Scenario A: Silent extraction failure.** The interpreter misses a group cap or secondary limit, so we over-fund a failing ad or breach a cap.
- *Measurable signal:* rule-level recall/precision on gold specs; unmapped-substantive-sentence rate; unresolved-spec rate; vote-disagreement rate across the 3 parses; share of cases with `degraded` interpreter status (currently 15/500 = 3%).
- *Fallback:* spec fails validation -> **request-level limit only** and status `degraded`; essential-rule disagreement -> arbitration; secondary check `None` -> **not fundable**; if still ungrounded -> `failed` row that funds nothing.

**Scenario B: Stale/pending evidence treated as confirmed (look-ahead or drift).** A pending or provisional snapshot gets used, or a snapshot after `as_of` leaks in, so budget flows to a bad ad.
- *Signal:* evaluator `future_evidence` and `secondary_unestablished` counts (must be 0), share of funded candidates with status != confirmed, the fault-injection catch rate (must stay 100%), drift in cost-per-outcome of funded ads vs. later settled results.
- *Fallback:* status taxonomy blocks funding on pending/unavailable; tools have no `as_of` parameter; re-run evaluator before every release; hold the plan and flag if any hard finding appears.

Also mention: token/cost per case and step-limit hits (monitor 12-step cap), duplicate-call rate, ungrounded-sentence removal rate, typed error codes logged per case, traces per case (`traces/scored/*.json`).

## 7. Likely questions and crisp answers

1. **Why not let the LLM allocate?** Reproducibility, auditability, arithmetic reliability; the evaluator checks allocation = canonical solve.
2. **What is the real "intelligence" then?** Reading messy rules (interpreter), deciding which evidence to inspect, exposing confounds in A/B tests, proposing costed tests and creative changes, and writing grounded rationale.
3. **How do you prevent look-ahead bias?** `data/` bundle filtered by `as_of` at load, tools have no cutoff parameter, evaluator `future_evidence` check + injected `future_snapshot` fault.
4. **Why `Fraction`?** Exact tie-breaks and limit comparisons (8.0 vs 8.0000001).
5. **How do you handle pending/zero?** Null != 0. `pending` (has `settles_on`) / `unavailable` -> not fundable; confirmed 0 -> `primary_zero_outcomes`.
6. **What if the interpreter is wrong?** Quote check, ID resolution, typed params, 1 correction, majority vote, fail closed.
7. **How do you evaluate the evaluator?** Fault injection, 0 false alarms on clean answers, evaluator imports nothing from the engine.
8. **How do you know it generalizes beyond 37 samples?** Honestly: allocations tuned on samples (calibration, not hardcoding: hand-written specs, no case-ID logic); unseen-case risk is interpreter misreads; estimate ~90-95% allocation correctness on scored; the evaluator cannot verify intent, only constraints.
9. **Peer ads?** `ad_source = peer` are **benchmarks only**, never fundable (`not_client_ad`).
10. **A/B tests?** Completed comparisons reported with recorded `comparison_id`; proposed tests have `comparison_id: null`, a `decision_rule`, cost/timing from the estimator.
11. **Cost/latency?** ~3.2 steps, ~12k tokens, ~5s per case; 5.77M gpt-4.1 input tokens in the full run; prices unknown (gateway), so tokens reported.
12. **Biggest risk?** Interpreter coverage of rare rule kinds; non-determinism; narrative columns (creative recs undersupplied vs. reference, evidence-ref recall ~87%).
13. **What would you do with another week?** Larger gold-spec set, stability gate for the interpreter, verbatim claim-level grounding (not just numeric), independent optimality check via LP solver, creative recommendations tuned, drift monitoring.
14. **Why was `net_value` coefficient `-1`?** Marginal dollar returns `outcomes/$ x value`; it's worth spending only if that exceeds 1.
15. **Why 3 parses and not 5?** Odd number, cost; majority was enough to remove observed flips; trade-off documented.

## 8. Be honest about these (interviewers probe them; admitting beats being caught)

- Stage 3 stability gate (stable across two runs) **not met**: gateway non-determinism.
- 15/500 cases degraded (interpreter degraded, step limit case_627, ungrounded sentences removed); **case_470 unverified**.
- Grounding is **numeric only**; qualitative claims are only prompt-constrained.
- Optimality gap not recomputed independently in the evaluator; relies on engine brute-force property tests + plan = canonical solve.
- Usage report: tokens from the first uncached run; no dollar cost (rates unknown); Stage 5 caption usage not persisted.
- Creative recommendations and evidence-ref wording differ from the reference (creative presence matched 32/37).
- `55` vs `55.0`: numeric equality in JSON, not a defect.
- Keyword guard on findings may block a legitimate finding.
- Calibration note: sample case_03 had an apparent metric/rationale inconsistency (recorded as a note, not coded around).
- Model access: gpt-5 not available on the gateway; gpt-4.1 family used.

## 9. "Walk the tests out loud" (5 minutes, do this before the interview)

`tests/` covers: Ad A/B/C constrained choice (cheapest fails the limit, B wins); pooling ($ spend / outcomes); snapshot replace-vs-cumulative and pending detection; `meets_limit` true/false/None incl. both operators; multi-constraint all-must-pass (37 sample results unchanged); allocation property tests (sums to budget, no limit violated, adding future rows never changes results, brute-force agreement); experiment $25+$25+$10 cost/shortfall/timeline; A/B validity flags; interpreter quote-check/validator; tool errors and duplicate calls; scripted fake-model agent tests (10); evaluator + fault injection. Run `python -m pytest -q` once to see it green (~129 tests).

## 10. One-liners to drill (say each in under 10 seconds)

- Primary metric optimizes; secondary metric **gates**.
- Cost per outcome = pooled spend / pooled qualifying outcomes.
- Secondary: exact `Fraction` rate vs limit; True/False/None; None is not fundable.
- Snapshot: latest authoritative row with `reported_on <= as_of`.
- Solver: exact vertex enumeration; tie-break objective, then less spend, then coefficient, scope_id, ad_id.
- LLM never touches money; assembler builds numbers; validator and evaluator check them.
- Fail closed: degrade, don't guess.
- Evaluator is independent and fault-injected.
