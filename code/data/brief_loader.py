"""Campaign brief loader: parsed once per campaign and cached (one brief -> many requests)."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import config
from models.request import BriefSection, CampaignBrief

_ID_RE = re.compile(r"\*\*Campaign ID\*\*\s*`(campaign_\d+)`")


def parse_brief(text: str) -> CampaignBrief:
    m = _ID_RE.search(text)
    if not m:
        raise ValueError("brief has no Campaign ID")
    title = text.lstrip().splitlines()[0].lstrip("# ").strip()
    sections = []
    for part in re.split(r"^## ", text, flags=re.M)[1:]:
        heading, _, body = part.partition("\n")
        sections.append(BriefSection(heading=heading.strip(), body=body.strip()))
    return CampaignBrief(campaign_id=m.group(1), title=title, sections=tuple(sections), raw_text=text)


@lru_cache(maxsize=None)
def _briefs_by_campaign(briefs_dir: str) -> dict[str, CampaignBrief]:
    briefs: dict[str, CampaignBrief] = {}
    for path in sorted(Path(briefs_dir).glob("*.md")):
        brief = parse_brief(path.read_text(encoding="utf-8"))
        if brief.campaign_id in briefs:
            raise ValueError(f"duplicate brief for {brief.campaign_id}")
        briefs[brief.campaign_id] = brief
    return briefs


def get_brief(campaign_id: str, briefs_dir: str | Path = config.BRIEFS_DIR) -> CampaignBrief:
    try:
        return _briefs_by_campaign(str(briefs_dir))[campaign_id]
    except KeyError:
        raise KeyError(f"no campaign brief for {campaign_id}") from None
