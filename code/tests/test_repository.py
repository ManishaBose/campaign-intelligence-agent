"""Stage 1 gate: loading, cutoff enforcement, ownership and case isolation."""
import sqlite3

import config
from data.repository import open_case


def test_all_requests_load(scored, samples):
    assert len(scored) == 500
    assert len(samples) == 37
    assert not {r.case_id for r in scored} & {r.case_id for r in samples}


def test_every_request_has_a_brief(all_requests, bundles):
    assert all(b.context.brief.campaign_id == b.context.campaign_id for b in bundles.values())
    assert len(bundles) == len(all_requests)


def test_no_visible_row_is_reported_after_cutoff(bundles):
    for b in bundles.values():
        as_of = b.context.as_of
        for rows in (b.outcome_reports, b.secondary_reports, b.limits, b.segments, b.ab_arms):
            assert all(r.reported_on <= as_of for r in rows), b.context.case_id
        assert all(d.delivery_date <= as_of for d in b.deliveries)


def test_future_rows_exist_in_raw_data_but_are_excluded(db, bundles, request_by_id):
    """The dataset deliberately contains post-cutoff rows; prove the repository hides them."""
    leaked_in_raw = 0
    for case_id, b in bundles.items():
        ids = [d.delivery_id for d in b.deliveries]
        if not ids:
            continue
        q = ",".join("?" * len(ids))
        future = db.query(
            f"SELECT report_id FROM outcome_reports.outcome_reports "
            f"WHERE delivery_id IN ({q}) AND reported_on > ?", (*ids, b.context.as_of),
        )
        leaked_in_raw += len(future)
        assert not {r["report_id"] for r in future} & b.catalog.outcome_report_ids
    assert leaked_in_raw > 0


def test_future_effective_limits_are_visible_but_not_applicable(bundles):
    flagged = [l for b in bundles.values() for l in b.limits if not l.is_effective]
    assert flagged, "expected limits that are published but not yet effective"
    for b in bundles.values():
        for l in b.limits:
            assert l.is_effective == (l.effective_on <= b.context.as_of)


def test_case_isolation_and_ownership(bundles):
    for b in bundles.values():
        assert all(s.case_id == b.context.case_id for s in b.scopes)
        scope_ids = {s.scope_id for s in b.scopes}
        assert all(d.scope_id in scope_ids for d in b.deliveries)
        assert all(a.ad_source == "campaign" and a.campaign_id == b.context.campaign_id for a in b.ads)
        ad_ids = {a.ad_id for a in b.ads}
        assert all(d.ad_id in ad_ids for d in b.deliveries)
        assert all(l.scope_id in scope_ids and l.ad_id in ad_ids for l in b.limits)
        d_ids = {d.delivery_id for d in b.deliveries}
        assert all(r.delivery_id in d_ids for r in b.outcome_reports)
        assert all(r.delivery_id in d_ids for r in b.ab_arms)


def test_replicated_deliveries_stay_in_their_own_case(bundles):
    owner: dict[str, str] = {}
    for case_id, b in bundles.items():
        for d in b.deliveries:
            assert owner.setdefault(d.delivery_id, case_id) == case_id


def test_peer_ads_only_via_peer_api(db, request_by_id):
    peers_seen = 0
    for r in request_by_id.values():
        repo = open_case(db, r)
        ads, deliveries, _ = repo.peer_evidence()
        peers_seen += len(ads)
        assert all(a.ad_source == "peer" and a.campaign_id == r.campaign_id for a in ads)
        assert all(d.delivery_date <= r.as_of for d in deliveries)
    assert peers_seen > 0


def test_catalog_covers_bundle(bundles):
    for b in bundles.values():
        c = b.catalog
        assert c.delivery_ids == {d.delivery_id for d in b.deliveries}
        assert c.limit_ids == {l.limit_id for l in b.limits}


def test_case_01_matches_manual_solve(bundles):
    """Raw evidence agrees with the by-hand case_01 reconstruction (limits $55 / capacity 12)."""
    b = bundles["case_01"]
    assert len(b.scopes) > 0 and len(b.deliveries) > 0
    amounts = {l.max_spend_usd for l in b.limits if l.is_effective}
    assert 55.0 in amounts
    assert any(l.remaining_capacity == 12 for l in b.limits)


def test_database_is_read_only(db):
    try:
        db.conn.execute("DELETE FROM ads.ads")
    except sqlite3.OperationalError:
        return
    raise AssertionError("database must be read-only")
