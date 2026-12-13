from engine.snapshots import (
    SnapshotKind, classify_definition, select_outcome_snapshot, select_secondary_snapshot,
)
from tests.factories import outcome, secondary

EV = "first_fulfilled_order"


def snap(rows, as_of="2026-06-01"):
    return select_outcome_snapshot(rows, "d1", EV, as_of)


def test_latest_visible_snapshot_wins_and_is_not_summed():
    s = snap([outcome("r1", "d1", 10, "2026-05-01"), outcome("r2", "d1", 14, "2026-05-15")])
    assert s.count == 14 and s.report_id == "r2" and s.status == "confirmed"
    assert s.superseded_report_ids == ("r1",)


def test_signed_replacement_lowers_the_count_when_visible():
    rows = [outcome("r1", "d1", 220, "2026-07-01"),
            outcome("r2", "d1", 120, "2026-07-25", definition="Signed review replacing the cumulative snapshot. Exclusions include x.")]
    assert snap(rows, "2026-07-24").count == 220  # case_59: the replacement is published a day late
    assert snap(rows, "2026-07-25").count == 120


def test_dashboard_export_never_overrides_a_signed_report():
    rows = [outcome("r1", "d1", 23, "2026-01-26", definition="Signed seven-day reconciliation."),
            outcome("r2", "d1", 27, "2026-01-29", definition="Operational dashboard export. Rolling 14-day request submissions.")]
    s = snap(rows, "2026-02-01")
    assert s.count == 23 and s.ignored_non_authoritative_ids == ("r2",)


def test_only_non_authoritative_rows_are_unavailable():
    s = snap([outcome("r1", "d1", 25, definition="Dashboard placeholder. The signed qualifying outcome report controls the decision.")])
    assert s.status == "unavailable"


def test_pending_then_settled():
    rows = [outcome("r1", "d1", None, "2026-05-10", settles_on="2026-06-08", definition="Qualification review still open for this cohort."),
            outcome("r2", "d1", 12, "2026-06-08")]
    assert snap(rows, "2026-06-07").status == "pending"
    assert snap(rows, "2026-06-07").settles_on == "2026-06-08"
    assert snap(rows, "2026-06-08").status == "confirmed"


def test_partial_window_detected_from_definition():
    s = snap([outcome("r1", "d1", 40, definition="Engaged sessions. The final day is a partial export.")])
    assert s.status == "partial_window"


def test_no_visible_row_returns_none_and_future_rows_are_ignored():
    assert snap([outcome("r1", "d1", 5, "2026-06-02")]) is None
    assert snap([outcome("r1", "d1", 5, "2026-05-01", event="other_event")]) is None


def test_classification():
    assert classify_definition(None) is SnapshotKind.AUTHORITATIVE
    assert classify_definition("Planning deck labels this result as ad_5") is SnapshotKind.NON_AUTHORITATIVE
    assert classify_definition("Signed review replacing the cumulative snapshot.") is SnapshotKind.REPLACEMENT


def test_secondary_statuses():
    sel = lambda rows, as_of="2026-06-01": select_secondary_snapshot(rows, "d1", "return_rate", as_of)
    assert sel([secondary("s1", "d1", 3, 25)]).status == "confirmed"
    assert sel([secondary("s1", "d1", None, 25, settles_on="2026-06-08")]).status == "pending"
    assert sel([secondary("s1", "d1", 0, 0)]).status == "unavailable"
    assert sel([secondary("s1", "d1", 3, 25, "2026-06-02")]) is None
    rows = [secondary("s1", "d1", 85, 98, "2026-11-09"), secondary("s2", "d1", None, 98, "2026-11-12", settles_on="2026-11-18"),
            secondary("s3", "d1", 85, 98, "2026-11-18")]
    assert sel(rows, "2026-11-15").status == "pending"  # the latest visible report governs
    assert sel(rows, "2026-11-18").status == "confirmed"
