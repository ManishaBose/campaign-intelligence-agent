# Campaign allocation agent

Recommends how to spend each client's remaining advertising budget (500 scored requests). A bounded
tool-calling LLM agent investigates and judges; deterministic Python owns facts, metrics, cutoffs,
limits and the optimizer. Design notes are kept outside this archive.

## Setup
```
cd code
python -m pip install -r requirements.txt
copy .env.example .env   # then fill OPENAI_API_KEY and OPENAI_ENDPOINT
python probe_models.py   # optional: verify gateway deployments
```

## Run
```
python main.py                       # writes ../output.csv
python main.py --case case_01        # subset
python -m pytest                     # tests
```

## Reproduce output.csv
```
cd code
python main.py --workers 10        # writes ../output.csv, evaluation/agent_scored.json, traces/scored/
python evaluation/main.py          # independent evaluator -> evaluation/evaluation.md (+ fault-injection meta-evaluation)
```
`dataset/` (supplied inputs) must sit at the repository root; `.env` holds the gateway key and endpoint.

## How it works
- Deterministic engine (`engine/`) computes snapshots, metrics, eligibility, limits and an exact allocation solver.
- An LLM interpreter turns each request into a validated rule spec (majority vote of three parses; quotes must appear in the source text).
- The decision agent (`agent/`) calls typed tools, records findings and writes rationale; allocations and numbers always come from the canonical solve, never from the model.
- Completed A/B comparisons are read through `get_comparison` (arms, isolated variable, assignment validity); proposed tests are costed and timed by the experiment estimator.
- `evaluation/` recomputes from the raw SQLite files with its own code (no engine imports), checks each row (cutoff, budget, limits, secondary gate, citations, grounding) and gives pass/degraded/fail per case. `evaluation/meta.py` injects six fault types and verifies all are caught.

## Cost and nondeterminism
See `evaluation/usage_report.md`. The gateway is non-deterministic; responses are cached under `.cache/`, so reruns reproduce the submitted file.
