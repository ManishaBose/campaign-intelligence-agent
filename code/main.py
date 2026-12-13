"""Entry point: generates the allocation plan CSV for the scored requests."""
from __future__ import annotations

import argparse
import sys

import config


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Campaign allocation agent: reads marketing requests and writes output.csv."
    )
    p.add_argument("--requests", default=str(config.REQUESTS_CSV), help="Requests CSV to process.")
    p.add_argument("--output", default=str(config.OUTPUT_CSV), help="Output CSV path.")
    p.add_argument("--case", action="append", help="Restrict to these case_ids (repeatable).")
    p.add_argument("--limit", type=int, help="Process only the first N requests.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from data.request_loader import load_requests

    requests = load_requests(args.requests)
    if args.case:
        requests = [r for r in requests if r.case_id in set(args.case)]
    if args.limit:
        requests = requests[: args.limit]
    print(f"Loaded {len(requests)} requests from {args.requests}")
    print("Pipeline not implemented yet (Stage 0/1 only).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
