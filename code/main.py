"""Entry point: generates ../output.csv for the scored requests (then run `python evaluation/main.py`).

  python main.py [--workers 10] [--limit N] [--no-llm]

Delegates to the agent driver, which also writes evaluation/agent_scored.{json,md} and code/traces/scored/*.json.
"""
from __future__ import annotations

import sys

from tests import run_agent


def main(argv: list[str] | None = None) -> int:
    sys.argv = [sys.argv[0], "--scored", *(sys.argv[1:] if argv is None else argv)]
    run_agent.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
