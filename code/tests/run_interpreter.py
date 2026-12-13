"""Ad-hoc: run the interpreter on chosen cases against the real gateway and print the resulting specs."""
import json
import sys

sys.path.insert(0, ".")
import config
from agent.cache import DiskCache
from agent.llm_client import LLMClient
from agent.usage import UsageTracker
from data.database import Database
from data.repository import open_case
from data.request_loader import load_requests
from spec.interpreter import Interpreter

sec = sys.argv.pop(1) if sys.argv[1:2] and sys.argv[1].startswith("gpt") else None
ids = sys.argv[1:]
reqs = {r.case_id: r for r in load_requests(config.REQUESTS_CSV) + load_requests(config.SAMPLE_REQUESTS_CSV)}
db = Database()
tracker = UsageTracker(run_id="interp_adhoc")
client = LLMClient(tracker, cache=DiskCache(config.CACHE_DIR, "llm"))
interp = Interpreter(client, secondary_model=sec)
for cid in ids:
    r = reqs[cid]
    res = interp.interpret(open_case(db, r).build_raw_bundle())
    print("=" * 100)
    print(cid, res.status, "corrections", res.corrections_used, "parses", res.parses, res.notes, res.disagreements)
    print("Q:", r.question)
    if res.report and res.report.errors:
        print("ERRORS:", res.report.feedback())
    if res.spec:
        for rule in res.spec.rules:
            print(" ", rule.rule_id, rule.kind.value, json.dumps(rule.params.model_dump(mode="json", exclude_none=True, exclude_defaults=True)))
        print("  outputs", [o.value for o in res.spec.requested_outputs], "unresolved", res.spec.unresolved)
print({k: (v.calls, v.prompt_tokens, v.completion_tokens) for k, v in tracker.summarize().items()})

