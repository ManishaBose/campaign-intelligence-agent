"""Offline vision captioning for every ad asset: per image, per video overall, per video segment.

Usage (from code/):  python -m creative.caption_pipeline [--workers 8] [--limit N] [--model gpt-4.1-mini]
Captions are cached by (file hash, range, model, prompt version), so reruns cost nothing and a changed file
re-captions itself. The consolidated output is creative/store/captions.json (read-only at runtime).
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import config
from agent.cache import DiskCache, stable_hash
from agent.llm_client import LLMClient, LLMError, strict_schema
from agent.usage import UsageTracker
from creative import extract_media as em
from creative.schema import PROMPT_VERSION, STORE_PATH, Caption, merge_captions, needs_escalation
from data.database import Database

SYSTEM = (
    "You describe advertising creatives for a marketing analyst. Report only what is visible in the frames. "
    "Transcribe on-screen text verbatim in reading order; if text is cut off or blurry, say so via legibility, "
    "do not guess. List claims (prices, discounts, guarantees, superlatives) exactly as shown, and market cues "
    "(country, city, currency symbol, language, flags, store names) that are visible. Never judge or predict "
    "performance and never invent text, brands or products that are not visible."
)


def _content(prompt: str, frames: list[bytes]) -> list[dict]:
    parts: list[dict] = [{"type": "text", "text": prompt}]
    for f in frames:
        url = "data:image/jpeg;base64," + base64.b64encode(f).decode()
        parts.append({"type": "image_url", "image_url": {"url": url, "detail": "high"}})
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": parts}]


class CaptionPipeline:
    def __init__(self, client: LLMClient, cache: DiskCache, *, model: str, strong_model: str):
        self.client, self.cache, self.model, self.strong = client, cache, model, strong_model
        self.schema = strict_schema(Caption)

    def _ask(self, prompt: str, frames: list[bytes], model: str, purpose: str) -> Caption:
        res = self.client.complete_json(messages=_content(prompt, frames), schema_name="caption", schema=self.schema,
                                        model=model, purpose=purpose, use_cache=False, max_tokens=1200)
        return Caption.model_validate(res.parsed)

    def _get_or_make(self, model: str, file_hash: str, scope: str, prompt: str, frames: list[bytes], purpose: str) -> dict:
        key = stable_hash(file_hash, scope, model, PROMPT_VERSION)
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        try:
            cap = self._ask(prompt, frames, model, purpose)
            out = {"model": model, "caption": cap.model_dump(),
                   "escalation_reasons": needs_escalation(cap) if model == self.model else []}
        except (LLMError, ValueError) as exc:
            if model == self.strong:
                raise
            out = {"model": model, "caption": None, "escalation_reasons": [f"error: {str(exc)[:120]}"]}
        self.cache.put(key, out)
        return out

    def caption(self, file_hash: str, scope: str, prompt: str, frames: list[bytes], purpose: str) -> dict:
        """Cheap model first, strong model if quality checks fail; a content-filter block falls back to single frames."""
        try:
            first = self._get_or_make(self.model, file_hash, scope, prompt, frames, purpose)
            if first["caption"] is not None and not first["escalation_reasons"]:
                return first
            second = self._get_or_make(self.strong, file_hash, scope, prompt, frames, purpose)
            return {**second, "escalated": True, "escalation_reasons": first["escalation_reasons"]}
        except LLMError as exc:
            return self._frame_by_frame(file_hash, scope, prompt, frames, purpose, str(exc)[:160])

    def _frame_by_frame(self, file_hash, scope, prompt, frames, purpose, reason) -> dict:
        """The gateway's safety filter can reject a frame set; caption the frames that pass and merge them."""
        caps: list[Caption] = []
        if len(frames) > 1:
            for i, f in enumerate(frames):
                try:
                    r = self._get_or_make(self.model, file_hash, f"{scope}#frame{i}", prompt, [f], purpose)
                except LLMError:
                    continue
                if r["caption"] is not None:
                    caps.append(Caption.model_validate(r["caption"]))
        if caps:
            return {"model": self.model, "caption": merge_captions(caps).model_dump(), "escalated": False,
                    "escalation_reasons": [],
                    "filter_note": f"frame set blocked ({reason}); merged from {len(caps)}/{len(frames)} single frames"}
        return {"model": None, "caption": None, "escalated": False, "escalation_reasons": [],
                "filter_note": f"blocked by the provider's content filter: {reason}"}
    def run_asset(self, a: em.Asset) -> dict:
        base = {"rel_path": a.rel_path, "kind": a.kind, "ad_ids": list(a.ad_ids), "file_hash": a.file_hash}
        if a.kind == "image":
            r = self.caption(a.file_hash, "image", "Describe this ad image.", [em.load_image(a.path)], "caption_image")
            return {**base, "caption": r["caption"], "model": r["model"], "escalated": bool(r.get("escalated")),
                    "filter_note": r.get("filter_note")}
        dur = em.video_duration_ms(a.path)
        times = em.uniform_times(dur)
        overall = self.caption(
            a.file_hash, "overall",
            f"These are {len(times)} frames sampled evenly across a {dur / 1000:.1f}s video ad, in time order. "
            "Describe the video as a whole: what happens and what text appears.",
            [em.frame_at(a.path, t) for t in times], "caption_video")
        segs = []
        for s, e in a.segments:
            ts = em.segment_times(s, e)
            r = self.caption(
                a.file_hash, f"seg:{s}-{e}",
                f"These are {len(ts)} frames from {s / 1000:.1f}s to {e / 1000:.1f}s of a video ad, in time order "
                f"(at {', '.join(f'{t / 1000:.1f}s' for t in ts)}). Describe what is visible in that time range only.",
                [em.frame_at(a.path, t) for t in ts], "caption_segment")
            segs.append({"start_ms": s, "end_ms": e, "caption": r["caption"], "model": r["model"],
                         "escalated": bool(r.get("escalated")), "filter_note": r.get("filter_note")})
        return {**base, "duration_ms": dur, "overall": {"caption": overall["caption"], "model": overall["model"],
                                                         "escalated": bool(overall.get("escalated")),
                                                         "filter_note": overall.get("filter_note")},
                "segments": segs}


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--model", default=config.SETTINGS.models.vision_model)
    ap.add_argument("--strong-model", default=config.SETTINGS.models.reasoning_model)
    args = ap.parse_args(argv)
    assets, problems = em.discover_assets(Database())
    unresolved = [p for p in problems if "does not exist" in p]
    if unresolved:
        print("UNRESOLVED:", unresolved)
        return 1
    if args.limit:
        assets = assets[: args.limit]
    tracker = UsageTracker(run_id="creative_captions")
    pipe = CaptionPipeline(LLMClient(tracker), DiskCache(config.CACHE_DIR, "captions"), model=args.model,
                           strong_model=args.strong_model)
    with ThreadPoolExecutor(args.workers) as ex:
        results = list(ex.map(pipe.run_asset, assets))
    missing = [r["rel_path"] for r in results if (r["kind"] == "image" and r["caption"] is None)
               or (r["kind"] == "video" and (r["overall"]["caption"] is None or any(s["caption"] is None for s in r["segments"])))]
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STORE_PATH.write_text(json.dumps({"prompt_version": PROMPT_VERSION, "assets": {r["rel_path"]: r for r in results},
                                      "text_only_ads": [p.split(":")[0] for p in problems if "text-only" in p]},
                                     indent=1, ensure_ascii=False), encoding="utf-8")
    esc = sum(r.get("escalated", False) for r in results) + sum(
        s["escalated"] for r in results for s in r.get("segments", []))
    print(f"assets {len(results)} escalated-captions {esc} missing {len(missing)}")
    print({k: (v.calls, v.prompt_tokens, v.completion_tokens) for k, v in tracker.summarize().items()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
