"""Stage 5: media parsing, quality checks, escalation and caching (no network)."""
from __future__ import annotations

from agent.cache import DiskCache
from agent.llm_client import LLMResult
from creative.caption_pipeline import CaptionPipeline
from creative.extract_media import segment_times, split_media_paths, uniform_times
from creative.schema import Caption, CaptionStore, needs_escalation

GOOD = dict(summary="A woman holds a phone showing the grocery app with a price banner.",
            on_screen_text=["Low prices"], element_tags=["person", "text_overlay"], market_cues=[], claims=[],
            legibility="clear")


def test_carousel_paths_split_on_newlines():
    assert split_media_paths("media/a/x-01.jpg\nmedia/a/x-02.jpg\n") == ["media/a/x-01.jpg", "media/a/x-02.jpg"]
    assert split_media_paths("") == [] and split_media_paths(None) == []


def test_frame_times():
    assert segment_times(0, 3000) == [0, 1500, 2900]
    assert segment_times(5, 50) == [5, 27]
    assert len(uniform_times(10000)) == 6 and uniform_times(0) == [0]


def test_quality_checks_flag_weak_captions():
    assert needs_escalation(Caption(**GOOD)) == []
    assert needs_escalation(Caption(**{**GOOD, "legibility": "partial"}))
    assert needs_escalation(Caption(**{**GOOD, "on_screen_text": []}))  # overlay tag but no text
    assert needs_escalation(Caption(**{**GOOD, "element_tags": ["person"]}))  # text but no text tag


class FakeClient:
    def __init__(self, by_model):
        self.by_model, self.calls = by_model, []

    def complete_json(self, *, model, **kw):
        self.calls.append(model)
        return LLMResult(self.by_model[model], "", model, False, 0, 0)


def test_escalates_then_caches(tmp_path):
    weak = {**GOOD, "legibility": "partial"}
    client = FakeClient({"mini": weak, "big": GOOD})
    pipe = CaptionPipeline(client, DiskCache(tmp_path, "c"), model="mini", strong_model="big")
    r = pipe.caption("h1", "image", "p", [b"x"], "t")
    assert r["escalated"] and r["model"] == "big" and r["caption"]["legibility"] == "clear"
    assert client.calls == ["mini", "big"]
    pipe.caption("h1", "image", "p", [b"x"], "t")
    assert client.calls == ["mini", "big"]          # served from cache
    pipe.caption("h2", "image", "p", [b"x"], "t")   # a different file hash is a miss
    assert len(client.calls) == 4


def test_good_caption_stays_on_cheap_model(tmp_path):
    client = FakeClient({"mini": GOOD, "big": GOOD})
    r = CaptionPipeline(client, DiskCache(tmp_path, "c"), model="mini", strong_model="big").caption("h", "s", "p", [b"x"], "t")
    assert client.calls == ["mini"] and not r.get("escalated")


def test_store_reports_missing_assets():
    s = CaptionStore({"assets": {"media/a.jpg": {"rel_path": "media/a.jpg"}}})
    got = s.for_ad("ad_1", ["media/a.jpg", "media/b.jpg"])
    assert len(got["assets"]) == 1 and got["missing"] == ["media/b.jpg"]
