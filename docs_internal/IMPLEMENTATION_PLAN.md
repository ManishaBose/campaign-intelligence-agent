# IMPLEMENTATION PLAN

Companion to [ARCHITECTURE.md](./ARCHITECTURE.md). Read that first; this file assumes its terminology (CaseContext, RequirementSpec, EvaluatedEvidencePack, OptimizationProblem, canonical vs alternative solve, finding, execution status).

Working rules for every stage
- Do not hardcode sample answers. Samples (37) are for developing and calibrating checks only.
- No future evidence: all data access goes through the case-bound repository.
- Each stage ends with a **gate** (tests + evaluator checks) that must pass before the next stage starts.
- Append one `log.txt` entry per user turn (labels: User Prompt / Agent Response Summary / Actions / Context); keep UTF-8, LF, append-only. Keep `log.txt`, traces, `output.csv` and zips out of git.
- Never hand-edit `output.csv`. If a check fails, fix the solution and rerun.
- Python: use `python` (3.11, has OpenCV/Pillow), not `py` (3.8). Pin dependencies in `requirements.txt` (pydantic 2.x, openai 2.x, python-dotenv, pytest, opencv-python, pillow already present locally).

---

## Stage 0 — Foundations (already done / quick)
Done: repo read, `log.txt`, `.gitignore`, `code/.env.example`, `code/probe_models.py`, model probe, schema-discovery findings, architecture doc.
Remaining: `requirements.txt`, `code/README.md` skeleton, `config.py` (paths, model names, limits, price rates placeholder), package layout from ARCHITECTURE section 12, `pytest` set up.
Gate: `python -m pytest` runs (empty), `python code/main.py --help` runs.

## Stage 1 — Data layer and domain models
Build: `data/database.py`, `data/repository.py` (case-bound), `data/request_loader.py`, `models/request.py`, `models/evidence.py`.
Behaviour:
- `Repository(case_context)` exposes only visible rows (`reported_on <= as_of`) and applicable limits (`+ effective_on <= as_of`); campaign and ownership filtered; peer ads reachable only through a dedicated peer API.
- ID catalog builder (all IDs visible at the cutoff).
- Brief loader keyed by campaign ID found in the brief text; parse once, cache.
Tests: leakage tests (rows with `reported_on > as_of` never returned; future-effective limit visible-but-not-applicable); case isolation (no cross-case join; replicated deliveries stay in their own case); orphan/peer handling.
Gate: 100% of the 537 requests load; spot-check case_01/02/04 raw evidence against the manual solves already done (see ARCHITECTURE 2.3).

## Stage 2 — Engine (pure functions, no LLM)
Build in this order, each with unit tests:
1. `snapshots.py` — latest visible snapshot per (delivery, event); replace-vs-cumulative from `measurement_definition` text patterns; pending detection.
2. `metrics.py` — all formulas; pooling; statuses; null vs 0.
3. `eligibility.py` — scope eligibility, event match, secondary limit with operator and `meets_limit` true/false/null, peer exclusion, pending/unavailable handling.
4. `limits.py` — applicable-limit resolution, versions, capacity-zero closure.
5. `allocation.py` — `OptimizationProblem` model + exact enumeration solver; objectives `cost_per_outcome`, `net_value`, `max_confirmed_outcomes`; shared scope caps; group caps; reservation blocks with exclusion; deterministic tie-break; binding-constraint report.
6. `experiments.py` — cost, shortfall, timeline (day zero, full delivery days then full review days), `fits_budget`, `fits_deadline` only when a deadline is stated.
7. `ab_analysis.py` — arm/delivery structure, isolated variable, assignment-validity flags, pooled arm results.
Tests: property tests (allocation sums to budget; no limit violated; pooled cost = total spend / total outcomes; adding future rows never changes results); worked examples from the discussion (Ad A/B/C, the $100/$200 pooling example, the $25+$25+$10 experiment).
Regression (calibration, not hardcoding): with **hand-written** specs for samples 01, 02, 04, 03, 12, 14, 34, 636, the engine's allocations/metrics reproduce the worked answers. Record any sample whose reasoning is inconsistent (case_03 apparent metric/rationale mismatch) as a note.
Gate: all unit/property tests pass; sample regression reproduces at least the cases already solved manually (01, 02, 04) plus those hand-specified.
**Status: done.** 77 tests pass; default engine reproduces 37/37 sample allocations and 270/270 metrics. Carry-overs into Stage 3: per-ad contribution values from question text (16 net_value cases), multiple secondary constraints (10 cases), block compilation, min-confirmed semantics. See ARCHITECTURE 13.1.
## Stage 3 — Requirement specification (LLM, structured)
Build: `models/spec.py` (closed rule vocabulary from ARCHITECTURE 2.4), `spec/interpreter.py`, `spec/validator.py`, `spec/compiler.py`, `spec/templates_cache.py`, `agent/llm_client.py` (+ `usage.py`).
Behaviour:
- Interpreter prompt: question + brief + constraint texts + ID catalog → `RequirementSpec` via strict JSON schema; temperature 0; `gpt-4.1`.
- Validator: quoted span must occur in its cited source; all IDs resolve; no unmapped substantive sentence; typed parameters; unresolved → one correction round → fail closed.
- Compiler: spec + pack → `OptimizationProblem` (group caps, reservation formulas, contribution terms, min-outcome gating, incentive).
- Essential-rule self-consistency (two parses compared; arbitration on disagreement).
- Cache by normalized-text hash for limit/assignment/measurement templates.
Gold specs: hand-label RequirementSpec for the 37 samples and ~40 scored questions chosen to cover every rule kind (including the rare ones with no sample). Stored under `evaluation/gold/` and **never** read by the runtime.
Measure: rule-level precision/recall, unmapped-sentence rate, unresolved rate, tokens per parse, cache hit rate.
Gate: on gold specs, essential-rule recall at or above an agreed threshold (propose >= 95%); zero hallucinated rules (quote check); stable across two runs.
Settle here the OPEN items that depend on interpretation: minimum-confirmed gating, reference-delivery role, incentive handling, brief testing allowance vs request budget.
**Status: built; gate partially met.** 100 tests pass; 37/37 and 270/270 calibration unchanged. Gold: `evaluation/gold/specs.json` (35 no-rule cases + 47 labelled cases; `also_acceptable` lists readings added after re-reading); scorer `evaluation/score_interpreter.py`; reports in `evaluation/runs/`. Last two uncached runs: essential recall 34/35 (97%), overall recall 95-97%, precision 81-87% (unmatched predictions are mostly reservation_alternatives / reference_delivery over-reads that still pass the quote check), 10 of 82 cases differ between runs (gate "stable across two runs" NOT met: the gateway is not deterministic at temperature 0), 1-2 fail-closed cases. Settled: reference delivery = benchmark subject, never funded, never restricts evidence; min-confirmed = confirmed outcomes >= N inclusive, pending/unavailable count as unproven; incentive subtracted from per-outcome contribution; brief testing allowance is context only (request budget minus allocation funds the test). Second parser is gpt-4o (gpt-4.1-mini produced invalid specs ~60%). Carry-over: reduce run-to-run variance before Stage 6.
**Majority vote added:** when the primary (gpt-4.1) and second (gpt-4o) parses disagree on a voted kind (essential kinds plus reference_delivery, stress_test, test_design, conditional_test), an independent third gpt-4.1 parse breaks the tie per rule (2 of 3 wins); the LLM arbiter is only the fallback if the third parse is invalid. Where the first two agree, majority-of-three cannot change the outcome. Result over four uncached gold runs: essential recall 91-100%, 8-9 of 82 cases still differ between two runs. The remaining variance is both models agreeing on different readings across runs (sampling noise, gateway not deterministic at temperature 0), which voting among three cannot remove; the stability gate remains NOT met. Options: more samples (5), or accept variance and rely on fail-closed + validator.

## Stage 4 — Evidence pack, canonical solve, tool contracts
Build: `engine` glue to produce `EvaluatedEvidencePack` (per-candidate disposition + reason, metrics with statuses, applicable limits, evidence handles, peer benchmark comparability, A/B comparison summaries with validity flags, video-segment tables); `tools/*` adapters; `models/tool_results.py`; `models/actions.py`.
**Finalize tool interfaces here** (parameters, return types, errors, responsibilities) as a short table in this file or `ARCHITECTURE.md`, before wiring the agent. Candidate list: `get_candidate`, `inspect_delivery_evidence`, `get_comparison`, `get_video_segments`, `get_creative_facts`, `get_peer_benchmark`, `solve_scenario`, `estimate_experiment`, `submit_finding`, `finalize`.
Rules: no `as_of`/`case_id`/budget parameters; every output carries evidence handles; every error is a typed, machine-readable object; calls are idempotent.
Coverage check: finalization is refused until every candidate has a disposition.
Gate: for all 537 requests the pack builds and canonical solve completes without LLM agent involvement (deterministic baseline plan exists for every case whose spec validated); baseline plans pass the structural validator.

**Status: DONE (gate met).** Built `models/pack.py`, `models/tool_results.py`, `models/actions.py`, `engine/pack.py` (`build_pack`, restrictions, `citable_handles`), `engine/peers.py` (comparability: goal, audience+country, measurement window, settled), `engine/baseline.py` (spec-less fallback via an empty spec, `structural_check`), `tools/toolbox.py` (`CaseToolbox`), `data/repository.py::peer_bundle`, `tests/test_stage4.py` (13 tests), `tests/run_baselines.py`. Tool table is in ARCHITECTURE §6.3. Gate run (`python tests/run_baselines.py`, report `evaluation/baseline_report.md`, per-case `evaluation/baseline_cases.json`): 537/537 packs built, canonical solves complete, 0 crashes, 0 structurally invalid; 534 spec-based, 3 degraded (interpreter failed → spec-less baseline). Notes: (1) under `net_value`, candidates with no contribution value are now excluded with a note instead of crashing the solver; (2) only 6 of 812 peer groups are comparable (peers mostly differ in goal/audience; consistent with peers being distractors); (3) four baselines fund nothing: case_34 (budget 0), case_470 (both reservation blocks appear not worth buying), case_13 (no eligible candidates), case_429 (degraded). Peer IDs are citable as benchmark context only. Interpretation cost for the 537 run: 3.63M prompt / 0.61M completion tokens (partly cached).

## Stage 5 — Creative pipeline (offline, cached)
Build: `creative/extract_media.py` (frames at the segment boundaries present in `video_segment_metrics` plus uniform samples; image downscale), `creative/caption_pipeline.py` (vision captions with on-screen text and element tags; per video segment and per image), cache keyed by file hash.
Model: `gpt-4.1-mini` first; escalate selected assets to `gpt-4.1` if quality checks fail.
Checks: sample 15–20 captions against the actual assets by eye (the same technique used for the Starbucks 3–4 s phone shot); verify every media path referenced by `ads` resolves (88/88).
Gate: captions exist for all referenced media; spot-check accuracy recorded in the risk register.

**Status: DONE (gate met).** Built `creative/extract_media.py`, `creative/schema.py` (`Caption`, `needs_escalation`, `merge_captions`, `CaptionStore`), `creative/caption_pipeline.py`, wired `get_creative_facts` to the store (`caption_status`: no_media / not_available / partial / complete), `tests/test_creative.py`. Findings: (1) `ads.media_path` can hold several newline-separated paths (carousels); after splitting, 88/88 files resolve (60 jpg, 28 mp4); 8 campaign ads have no media (text-only). (2) 215 captions in `creative/store/captions.json` (images, per-video overall from 6 uniform frames, per-segment from 3 frames over the 127 distinct segment ranges); about 35 escalated from gpt-4.1-mini to gpt-4.1 by the quality checks. (3) The gateway content filter rejects some frame sets (hersheys, jbl, red-bull); the pipeline falls back to single frames, merges the ones that pass and records `filter_note` (no caption is null). (4) Spot-check of 18 captions by eye: 15 accurate, 2 partial, 1 wrong object; see ARCHITECTURE section 13.2. Usage for the captioning run was not persisted in full (a crashed first run); estimate it for the usage report.

## Stage 6 — Decision agent
Build: `agent/orchestrator.py`, `agent/state.py`, `agent/tool_registry.py`, prompts under `agent/prompts/`.
Behaviour: native tool calling; limits (steps, calls, tokens, time, duplicate detection); structured error feedback; findings protocol; alternative scenarios; `finalize` carries only judgement content (rationale, creative, comparison reasoning) and the canonical solver handle; numbers come from tools.
Plan assembly: `output/assembler.py` builds `allocations_json`, `unallocated_budget_usd`, `decision_metrics_json`, `evidence_refs_json` deterministically; combines the agent's `creative_recommendations_json` and `comparisons_json` (completed comparisons use recorded IDs; proposed tests use `comparison_id: null`, `decision_rule`, cost and timing fields when the request gives prices/deadline).
Output validator: all checks in ARCHITECTURE 6.8.
Failure statuses: `complete` / `degraded` / `failed` per ARCHITECTURE section 8.
Gate: on the 37 samples the agent produces valid plans; hard-verified checks pass; allocations match the canonical optimum; narrative claims are grounded.

**Status: DONE (gate met on the samples).** Built `agent/state.py` (limits, duplicate detection, trace), `agent/tool_registry.py` (10 tool schemas, typed errors for bad arguments), `agent/prompts/system.md`, `agent/orchestrator.py` (`Agent`, `run_case`, `build_overview`, correction loop, deterministic fallback), `agent/llm_client.py::complete_tools`, `output/{assembler,validator,grounding,fallback}.py`, `tests/test_stage6.py` (10 tests, scripted fake model), `tests/run_agent.py` (gate driver; report `evaluation/agent_samples.md`, summary `evaluation/agent_samples.json`, traces `code/traces/samples/`). Gate run: 37 plans, 0 hard validation errors, allocations equal `sample_output.csv` in 37/37, 33 complete / 4 degraded (all four because the interpreter itself returned `degraded`), mean 4.0 steps and about 20.7k tokens per case. Design points: the agent receives a compact overview of every candidate so most cases need 2-4 calls; `finalize` is checked for structure, number grounding (every number must appear in the overview or a tool result), the full ARCHITECTURE 6.8 validator and requested outputs, with at most two typed correction rounds, after which ungrounded sentences are removed and the case becomes `degraded`; limits or LLM errors fall back to a deterministic finalize (same numbers, template prose). Findings from the gate: (1) in case_25 the agent turned a question remark ("exactly at the floor is a rejection") into an exclusion and zeroed a funded ad; fixed by prompt wording plus a deterministic prohibition-keyword guard on `submit_finding`. (2) The agent passed report ids to `inspect_delivery_evidence`; the overview now lists delivery ids per candidate. (3) The agent put proposed tests only in `test_recommendation`; the validator now tells it to add a `comparisons` entry. (4) case_34: the interpreter flagged a completed-comparison review although no recorded comparison exists, so the requirement is only enforced when the pack has comparisons. Known gaps: case_34 gets a creative recommendation but no proposed comparison note (the sample answer has one; not enforced because the request did not ask for a test explicitly); narrative grounding is numeric only, claims about creative content are not machine-verified; Stage 6 token cost is recorded per run in `evaluation/agent_samples.md` via the usage tracker.

## Stage 7 — Evaluator (independent) and meta-evaluation
Build `evaluation/` (separate from `engine/`): `recompute/` (own SQL, metrics, eligibility, solver), `checks/` (evidence, reasoning, decision, grounding), `evaluator.py`, `main.py`, and `meta/` fault-injection tests.
Outputs: `evaluation/evaluation.md` with one verdict per scored `case_id` (pass / degraded / fail + reasons), and the aggregate metrics listed in ARCHITECTURE section 10.
Gate: fault injection catches all injected faults (future snapshot, budget overrun, wrong citation, peer allocation, secondary-check bypass, wrong unallocated sum); evaluator disagrees with the agent only for explainable reasons.
Do this stage **in parallel** with Stages 4–6 as each decision component lands (design evaluation alongside the agent).

## Stage 8 — Experiments and tuning (cost-controlled)
Run configurations A–D (ARCHITECTURE 10.10) on the 37 samples plus a fixed ~50-case scored subset. Compare full-pass/degraded/failed rate, constraint violations, optimality gap, citation correctness, tool calls, tokens, latency, cache hits. Choose the final configuration and record the reasoning in `evaluation/` and README.
Fix the issues found; update gold specs only for evaluation purposes.

## Stage 9 — Full run, export, reports
1. Full 500-case run with the chosen configuration (checkpointed, resumable, bounded concurrency). Re-run failed/degraded cases.
2. Export step refuses to write until every scored case has a terminal record; irrecoverable cases get the conservative generated row; validator confirms header, UTF-8, LF, compact JSON, one row per scored case, `case_id` coverage.
3. Run the evaluator over all 500 → `evaluation/evaluation.md`.
4. Generate `evaluation/usage_report.md` from the usage records of **this** final full run: providers and models, call counts, input/output tokens, totals, averages per request (n = requests in the run), estimated total and per-request cost (needs the gateway price rates from the participant), per-model breakdown.
5. Export traces per `agent_trace_instructions.md`.

## Stage 10 — Packaging and submission
- `code.zip`: solution, `README.md` (setup, run, design summary, assumptions incl. interpretations of unsampled rules), `requirements.txt`, scored agent traces, `evaluation/evaluation.md`, `evaluation/usage_report.md`. No secrets (`.env`, keys) in any file.
- `chat_transcript.zip`: `log.txt` and `agent-trace.zip` (see `SUBMISSION.md`, `agent_trace_instructions.md`).
- `output.csv` generated by the run, not edited.
- Upload manually on the HackerRank challenge page, or via Orchestrate MCP if the participant prefers; verify upload slots, formats and deadlines from the live challenge page before submitting.

---

## Cross-cutting checklists

**Per-feature definition of done:** typed models; unit tests (including a leakage test where relevant); evaluator check or meta-test; trace/usage instrumentation; README note for any assumption.

**Risk-closing tasks (tracked in ARCHITECTURE section 13):** minimum-confirmed semantics (Stage 3); reference-delivery role (Stage 3); incentive costs (Stage 3/2); group-cap versioning (Stage 2); replace-vs-cumulative (Stage 2); `partial_window`/`projected` sources (Stage 2/3); brief testing allowance (Stage 3); deadline arithmetic (Stage 2); caption accuracy (Stage 5); parser accuracy (Stage 3); objective semantics for spend splits (Stage 2 with gold); price rates (participant).

**Order of work and parallelism:** 1 → 2 → (3 and 5 in parallel) → 4 → 6 → 8 → 9 → 10, with 7 growing alongside 4–6.

**Definition of "ready to run on 500":** every stage gate passed; ablation chosen; no known invariant violations on the subset; budget for tokens estimated from the subset; resumability verified by interrupting and resuming a run.
