# Usage report

Run that generated the submitted `output.csv`: `python main.py --workers 10` (500 scored requests, 500 traces under `traces/scored/`).

## Model calls and tokens (first, uncached run, from `UsageTracker`)

| model | calls | input tokens | output tokens |
|---|---|---|---|
| gpt-4.1 (interpreter majority-vote parses + decision agent) | 2,246 | 5,765,807 | 223,445 |
| gpt-4o | 702 | not recorded (gateway returned no usage) | not recorded |
| total | 2,948 | 5,765,807 (gpt-4.1 only) | 223,445 (gpt-4.1 only) |

Agent-level view (from `evaluation/agent_scored.json`): mean 3.2 steps, 3.2 tool calls, about 11,979 tokens and 5.2 s per case.

## Cost

Gateway price rates are not available to us, so no dollar cost is claimed. Dollar cost = tokens x the gateway's per-token rates (configurable through env vars in `config.py`). The evaluator makes no model calls.

## Reproducibility notes

- All model responses are cached on disk (`.cache/llm`), so re-running reports 0 tokens because every call is a cache hit; the figures above are from the original uncached run.
- The gateway is non-deterministic even at temperature 0; the interpreter uses a majority vote of three parses for essential rule kinds to reduce, not remove, that variance. A rerun without a cache can differ in the degraded cases.
- Earlier development stages (interpreter scoring, creative captioning with gpt-4.1-mini/gpt-4.1) are not part of this run and their token usage was not persisted.
