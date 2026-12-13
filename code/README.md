# Campaign allocation agent

Recommends how to spend each client's remaining advertising budget (500 scored requests). A bounded
tool-calling LLM agent investigates and judges; deterministic Python owns facts, metrics, cutoffs,
limits and the optimizer. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and
[docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md).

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

## Status
Stage 0 (foundations) and Stage 1 (case-bound data layer) are implemented. The decision pipeline,
evaluator and reports are in progress; see the implementation plan.
