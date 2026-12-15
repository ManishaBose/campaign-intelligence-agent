# Campaign Intelligence Agent

An LLM agent with deterministic guardrails that decides **where to spend each client's remaining ad budget**: which ads to fund, in which markets and audiences, how much, whether the evidence supports it, and what to test next. Built for the [HackerRank Orchestrate December 2026](./problem_statement.md) challenge, "Are the Campaigns Working?" (500 scored requests across 30 clients).

## The problem in one minute

An ad that gets 500 clicks but 25 fulfilled orders is not a success if the client pays for fulfilled orders. Each client has a **primary metric** to optimize (cost per fulfilled order, net value, or confirmed outcomes) and a **secondary metric** to protect (for example, return rate at or below 8%). Choosing the cheapest ad is wrong if it breaks the limit, so this is a **constrained optimization**, not a ranking. Every decision must use only evidence reported on or before the request's `as_of` date, avoiding look-ahead bias.

## Design: the model judges, Python owns the numbers

```
request -> as_of-filtered evidence -> LLM interpreter -> validator -> compiler
        -> deterministic engine (metrics, eligibility, limits, exact solver) -> canonical allocation
        -> bounded tool-calling agent (judgement only) -> assembler -> validator -> output.csv
        -> independent evaluator (separate recompute + fault injection) -> evaluation.md
```

- **Closed-vocabulary interpretation.** Rules that exist only in free text (shared caps, reservation blocks, contribution terms) are parsed by an LLM into a typed `RequirementSpec`. Each rule must quote a span that actually occurs in its source, IDs must resolve, and essential rules use a majority vote of three parses. Failure falls back to the request-level limits.
- **Exact allocation.** The solver enumerates feasible vertices in rational arithmetic (`Fraction`), with a deterministic tie-break: objective, then less spend, then priority order. No floats, no model arithmetic.
- **Evidence statuses.** Metrics are `confirmed`, `pending`, `unavailable`, `partial_window` or `projected`. A pooled value takes the worst status among its parts, and an unestablished secondary check is never fundable.
- **Bounded agent.** Native tool calling with step, call, token and time limits and duplicate detection. Tools take no `as_of`, `case_id` or budget parameters, so the model cannot widen the cutoff or change the money.
- **Grounded narrative.** Numbers in the rationale must come from tool results; ungrounded sentences are removed and the case is marked `degraded`.
- **Independent evaluator.** `code/evaluation/` recomputes from the raw SQLite files without importing the production engine, and fault-injects six error types (future snapshot, budget overrun, wrong citation, peer allocation, secondary-check bypass, wrong unallocated sum).

## Results

| Measure | Result |
|---|---|
| Sample plans (37 published) | Allocations identical in 37/37; 0 hard validation errors |
| Scored cases (500) | 485 pass, 15 degraded, 0 fail |
| Evaluator fault injection | All six fault types caught; 0 false alarms on clean answers |
| Cost per case | About 3.2 agent steps and 12k tokens |

Limitations, stated plainly: the gateway is non-deterministic even at temperature 0, so the interpreter's stability target was not fully met; narrative columns (creative recommendations, evidence wording) match the reference less closely than the money columns; grounding checks numbers, not qualitative claims; and the evaluator does not recompute the optimality gap independently.

## Quick start

```bash
cd code
python -m pip install -r requirements.txt
cp .env.example .env            # set OPENAI_API_KEY and OPENAI_ENDPOINT (any OpenAI-compatible gateway)
python main.py --workers 10     # writes ../output.csv and per-case traces
python evaluation/main.py       # independent evaluation -> code/evaluation/evaluation.md
python -m pytest -q             # unit, property and agent tests
```

The challenge dataset must be present under `dataset/`. See [code/README.md](./code/README.md) for reproducibility and cost notes.

## Repository map

| Path | Contents |
|---|---|
| `code/engine/` | Pure-function business logic: snapshots, metrics, eligibility, limits, exact solver, experiments, A/B analysis |
| `code/spec/` | LLM interpreter, validator, compiler, template cache |
| `code/agent/`, `code/tools/` | Orchestrator, tool registry, typed tool adapters |
| `code/output/` | Plan assembler, output validator, grounding, deterministic fallback |
| `code/creative/` | Vision captioning for ad images and video segments |
| `code/evaluation/` | Independent evaluator, fault-injection meta-tests, reports |

## Documentation

- [Challenge problem statement](./problem_statement.md)
- Per-component detail is in the module docstrings under `code/`.

## Credits

Challenge and dataset: HackerRank Orchestrate (December 2026). The dataset belongs to the challenge organizers.
