"""Locate ad media, read video frames and downscale images. Offline preparation only; no network, no LLM.

An ad's `media_path` may hold several newline-separated image paths (a carousel), so assets are split paths, not rows.
Segment boundaries come only from the *ranges* in `video_segment_metrics` (structural timing, never counts).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2

import config
from data.database import Database

MAX_SIDE = 768
JPEG_QUALITY = 85
UNIFORM_SAMPLES = 6


@dataclass(frozen=True)
class Asset:
    rel_path: str          # as stored in the dataset, e.g. media/amazon/x.mp4
    kind: str              # "image" | "video"
    ad_ids: tuple[str, ...]
    file_hash: str
    segments: tuple[tuple[int, int], ...] = ()   # (start_ms, end_ms) ranges, videos only

    @property
    def path(self) -> Path:
        return config.DATASET_DIR / self.rel_path


def split_media_paths(media_path: Optional[str]) -> list[str]:
    return [p.strip() for p in (media_path or "").splitlines() if p.strip()]


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:20]


def discover_assets(db: Database) -> tuple[list[Asset], list[str]]:
    """All media referenced by ads, plus a list of problems (unresolved paths, ads with no media)."""
    ads = db.query("SELECT ad_id, media_path FROM ads.ads ORDER BY ad_id")
    seg_rows = db.query(
        """SELECT DISTINCT d.ad_id, v.segment_start_ms, v.segment_end_ms
           FROM video_segment_metrics.video_segment_metrics v
           JOIN delivery_report.delivery_report d ON d.delivery_id = v.delivery_id""")
    ad_segments: dict[str, set[tuple[int, int]]] = {}
    for r in seg_rows:
        ad_segments.setdefault(r["ad_id"], set()).add((r["segment_start_ms"], r["segment_end_ms"]))
    by_path: dict[str, set[str]] = {}
    problems: list[str] = []
    for r in ads:
        paths = split_media_paths(r["media_path"])
        if not paths:
            problems.append(f"{r['ad_id']}: no media (text-only ad)")
        for p in paths:
            by_path.setdefault(p, set()).add(r["ad_id"])
    assets: list[Asset] = []
    for rel in sorted(by_path):
        path = config.DATASET_DIR / rel
        if not path.is_file():
            problems.append(f"{rel}: file does not exist")
            continue
        kind = "video" if path.suffix.lower() == ".mp4" else "image"
        segs = sorted({s for a in by_path[rel] for s in ad_segments.get(a, ())}) if kind == "video" else []
        assets.append(Asset(rel_path=rel, kind=kind, ad_ids=tuple(sorted(by_path[rel])), file_hash=file_hash(path),
                            segments=tuple(segs)))
    return assets, problems


def _encode(img) -> bytes:
    h, w = img.shape[:2]
    scale = MAX_SIDE / max(h, w)
    if scale < 1:
        img = cv2.resize(img, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if not ok:
        raise ValueError("jpeg encode failed")
    return buf.tobytes()


def load_image(path: Path) -> bytes:
    img = cv2.imread(str(path))
    if img is None:
        raise ValueError(f"cannot read image {path}")
    return _encode(img)


def video_duration_ms(path: Path) -> int:
    cap = cv2.VideoCapture(str(path))
    try:
        fps, n = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
        return int(n / fps * 1000) if fps and n else 0
    finally:
        cap.release()


def frame_at(path: Path, t_ms: int) -> bytes:
    cap = cv2.VideoCapture(str(path))
    try:
        dur = video_duration_ms(path)
        t = max(0, min(t_ms, max(dur - 1, 0)))
        cap.set(cv2.CAP_PROP_POS_MSEC, t)
        ok, img = cap.read()
        if not ok:
            raise ValueError(f"cannot read frame at {t_ms}ms from {path}")
        return _encode(img)
    finally:
        cap.release()


def uniform_times(duration_ms: int, n: int = UNIFORM_SAMPLES) -> list[int]:
    if duration_ms <= 0:
        return [0]
    return [int(duration_ms * (i + 0.5) / n) for i in range(n)]


def segment_times(start_ms: int, end_ms: int) -> list[int]:
    """Start, middle and just-before-end of a range: what is visible from the beginning to the end of it."""
    return sorted({start_ms, (start_ms + end_ms) // 2, max(start_ms, end_ms - 100)})
