"""Load marketing request CSVs into validated MarketingRequest objects."""
from __future__ import annotations

import csv
from pathlib import Path

from models.request import MarketingRequest

_OPTIONAL = {"decision_deadline", "outcome_value_usd", "incentive_cost_usd"}


def load_requests(path: str | Path) -> list[MarketingRequest]:
    out: list[MarketingRequest] = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            clean = {k: (None if k in _OPTIONAL and v.strip() == "" else v) for k, v in row.items()}
            out.append(MarketingRequest.model_validate(clean))
    ids = [r.case_id for r in out]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case_id in requests file")
    return out
