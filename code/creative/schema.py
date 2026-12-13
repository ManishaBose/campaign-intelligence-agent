"""Caption contract and the read-only store the agent's creative tool uses at runtime."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict

import config

PROMPT_VERSION = "cap_v1"
STORE_PATH = config.CODE_DIR / "creative" / "store" / "captions.json"

Tag = Literal["product", "person", "logo", "price_or_offer", "cta_text", "text_overlay", "store_or_location",
              "phone_or_app_ui", "food_or_drink", "packaging", "lifestyle_scene", "map_or_address", "other"]


class Caption(BaseModel):
    """What is visible, nothing inferred about performance. Strict-schema friendly (all fields required)."""

    model_config = ConfigDict(extra="forbid")
    summary: str
    on_screen_text: list[str]          # verbatim, in reading order
    element_tags: list[Tag]
    market_cues: list[str]             # visible country/city/currency/language/flag/store cues
    claims: list[str]                  # prices, discounts, guarantees, superlatives exactly as shown
    legibility: Literal["clear", "partial", "unreadable"]


def needs_escalation(c: Caption) -> list[str]:
    """Cheap automatic quality checks; any reason sends the asset to the stronger model."""
    why = []
    if len(c.summary.strip()) < 25:
        why.append("summary too short")
    if c.legibility != "clear":
        why.append(f"legibility {c.legibility}")
    if "text_overlay" in c.element_tags and not c.on_screen_text:
        why.append("text_overlay tag without transcribed text")
    if c.on_screen_text and not ({"text_overlay", "cta_text", "price_or_offer"} & set(c.element_tags)):
        why.append("text transcribed but no text tag")
    return why


def merge_captions(caps: list[Caption]) -> Caption:
    """Combine per-frame captions of one clip: ordered summaries, de-duplicated lists, weakest legibility."""
    def union(attr):
        return list(dict.fromkeys(x for c in caps for x in getattr(c, attr)))
    order = {"clear": 0, "partial": 1, "unreadable": 2}
    return Caption(summary=" Then: ".join(c.summary for c in caps), on_screen_text=union("on_screen_text"),
                   element_tags=union("element_tags"), market_cues=union("market_cues"), claims=union("claims"),
                   legibility=max((c.legibility for c in caps), key=order.get))


class CaptionStore:
    def __init__(self, data: dict):
        self.data = data

    @classmethod
    def load(cls, path: Path = STORE_PATH) -> Optional["CaptionStore"]:
        try:
            return cls(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return None

    def for_ad(self, ad_id: str, media_paths: list[str]) -> dict:
        """Captions for the assets of one ad; paths without a stored caption are reported as missing."""
        found, missing = [], []
        for p in media_paths:
            a = self.data["assets"].get(p)
            (found if a else missing).append(a or p)
        return {"assets": found, "missing": missing}
