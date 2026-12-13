"""Independent recomputation from the raw SQLite files (ARCHITECTURE 10.1).

Deliberately does NOT import engine/, spec/, tools/ or agent/: it reads the dataset with its own SQL and applies the
written rules directly, so a shared bug would have to be a shared misreading, not shared code.
"""
from __future__ import annotations

import re
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Optional

DATASET = Path(__file__).resolve().parents[2] / "dataset"
_FILES = {"ads": "ads.sqlite", "scopes": "case_scopes.sqlite", "dr": "delivery_report.sqlite",
          "oc": "outcome_reports.sqlite", "sc": "secondary_reports.sqlite", "lim": "ad_limits.sqlite",
          "seg": "video_segment_metrics.sqlite", "ab": "ab_tests.sqlite"}


class Raw:
    """Read-only access plus the handful of recomputations the checks need."""

    def __init__(self, dataset: Path = DATASET):
        self.c = sqlite3.connect(":memory:", uri=True, check_same_thread=False)
        self.c.row_factory = sqlite3.Row
        for alias, f in _FILES.items():
            self.c.execute(f"ATTACH DATABASE ? AS {alias}", (f"{(Path(dataset) / f).resolve().as_uri()}?mode=ro",))
        self._ids: Optional[dict[str, tuple[str, Optional[str]]]] = None

    def q(self, sql: str, params: tuple = ()):
        return self.c.execute(sql, params).fetchall()

    # -- id universe: every citable raw id with the date it became visible -------------------------------------
    def id_dates(self) -> dict[str, Optional[str]]:
        if self._ids is None:
            ids: dict[str, Optional[str]] = {}
            for sql in (
                "SELECT report_id, reported_on FROM oc.outcome_reports",
                "SELECT report_id, reported_on FROM sc.secondary_reports",
                "SELECT limit_id, reported_on FROM lim.ad_limits",
                "SELECT segment_report_id, reported_on FROM seg.video_segment_metrics",
                "SELECT delivery_id, delivery_date FROM dr.delivery_report",
                "SELECT comparison_id, MAX(reported_on) FROM ab.ab_tests GROUP BY comparison_id",
                "SELECT ad_id, NULL FROM ads.ads",
                "SELECT scope_id, NULL FROM scopes.case_scopes",
            ):
                for r in self.c.execute(sql):
                    ids[r[0]] = r[1]
            self._ids = ids
        return self._ids

    # -- per-candidate recomputation ---------------------------------------------------------------------------
    def deliveries(self, scope_id: str, ad_id: str, as_of: str) -> list[str]:
        return [r[0] for r in self.q("SELECT delivery_id FROM dr.delivery_report WHERE scope_id=? AND ad_id=? "
                                     "AND delivery_date<=?", (scope_id, ad_id, as_of))]

    def spend(self, scope_id: str, ad_id: str, as_of: str) -> float:
        r = self.q("SELECT COALESCE(SUM(spend_usd),0) FROM dr.delivery_report WHERE scope_id=? AND ad_id=? "
                   "AND delivery_date<=?", (scope_id, ad_id, as_of))
        return float(r[0][0])

    def outcomes(self, scope_id: str, ad_id: str, event: str, as_of: str) -> tuple[Optional[int], str]:
        """Latest visible outcome-stage report per delivery. status: confirmed | pending | none."""
        total, pending, seen = 0, False, False
        for d in self.deliveries(scope_id, ad_id, as_of):
            rows = self.q("SELECT count FROM oc.outcome_reports WHERE delivery_id=? AND event=? AND stage='outcome' "
                          "AND reported_on<=? ORDER BY reported_on DESC LIMIT 1", (d, event, as_of))
            if not rows:
                continue
            seen = True
            if rows[0][0] is None:
                pending = True
            else:
                total += rows[0][0]
        if not seen:
            return None, "none"
        return (None, "pending") if pending else (total, "confirmed")

    def secondary(self, scope_id: str, ad_id: str, metric: str, as_of: str) -> tuple[Optional[float], str]:
        num = den = 0
        pending = seen = False
        for d in self.deliveries(scope_id, ad_id, as_of):
            rows = self.q("SELECT numerator, denominator FROM sc.secondary_reports WHERE delivery_id=? AND metric=? "
                          "AND reported_on<=? ORDER BY reported_on DESC LIMIT 1", (d, metric, as_of))
            if not rows:
                continue
            seen = True
            if rows[0][0] is None:
                pending = True
            else:
                num += rows[0][0]
                den += rows[0][1]
        if not seen:
            return None, "none"
        if pending or den == 0:
            return None, "pending"
        return 100.0 * num / den, "confirmed"

    def case_candidates(self, case_id: str, campaign_id: str, as_of: str) -> list[tuple[str, str]]:
        return [(r[0], r[1]) for r in self.q(
            "SELECT DISTINCT d.scope_id, d.ad_id FROM dr.delivery_report d JOIN scopes.case_scopes s "
            "ON s.scope_id=d.scope_id JOIN ads.ads a ON a.ad_id=d.ad_id WHERE s.case_id=? AND a.campaign_id=? "
            "AND a.ad_source='campaign' AND d.delivery_date<=?", (case_id, campaign_id, as_of))]

    def ad(self, ad_id: str):
        r = self.q("SELECT * FROM ads.ads WHERE ad_id=?", (ad_id,))
        return r[0] if r else None

    def scope(self, scope_id: str):
        r = self.q("SELECT * FROM scopes.case_scopes WHERE scope_id=?", (scope_id,))
        return r[0] if r else None

    def ad_limit_usd(self, scope_id: str, ad_id: str, as_of: str) -> tuple[Optional[float], Optional[int]]:
        """Latest limit row known and effective at the cutoff (max spend, remaining capacity)."""
        r = self.q("SELECT max_spend_usd, remaining_capacity FROM lim.ad_limits WHERE scope_id=? AND ad_id=? "
                   "AND reported_on<=? AND effective_on<=? ORDER BY effective_on DESC, reported_on DESC LIMIT 1",
                   (scope_id, ad_id, as_of, as_of))
        return (r[0][0], r[0][1]) if r else (None, None)

    def comparison(self, comparison_id: str):
        return self.q("SELECT * FROM ab.ab_tests WHERE comparison_id=?", (comparison_id,))

    def row_numbers(self, source_id: str) -> list[float]:
        """Every number stored in the raw row(s) behind an id, plus derived rates, for grounding checks."""
        out: list[float] = []
        for sql in ("SELECT * FROM oc.outcome_reports WHERE report_id=?",
                    "SELECT * FROM sc.secondary_reports WHERE report_id=?",
                    "SELECT * FROM lim.ad_limits WHERE limit_id=?",
                    "SELECT * FROM seg.video_segment_metrics WHERE segment_report_id=?",
                    "SELECT * FROM dr.delivery_report WHERE delivery_id=?"):
            for r in self.q(sql, (source_id,)):
                d = dict(r)
                out += [float(v) for v in d.values() if isinstance(v, (int, float))]
                for v in d.values():
                    if isinstance(v, str):
                        out += [float(x) for x in re.findall(r"\d+(?:\.\d+)?", v)]
                if d.get("numerator") is not None and d.get("denominator"):
                    out.append(100.0 * d["numerator"] / d["denominator"])
                if "playbacks_at_end" in d and d["playbacks_at_start"]:
                    out.append(100.0 * d["playbacks_at_end"] / d["playbacks_at_start"])
                    if d["cta_clicks"] is not None:
                        out.append(100.0 * d["cta_clicks"] / d["playbacks_at_start"])
                if d.get("spend_usd") is not None and d.get("clicks"):
                    out.append(d["spend_usd"] / d["clicks"])
        return out


def meets(rate: float, operator: str, limit: float) -> bool:
    return rate <= limit + 1e-9 if operator == "<=" else rate >= limit - 1e-9 if operator == ">=" else False
