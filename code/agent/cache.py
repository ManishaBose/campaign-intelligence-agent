"""Small, dependency-free on-disk JSON cache keyed by a stable content hash.

Used for LLM response caching (reproducible, cheaper reruns) and for the template caches. Writes are atomic so a
crashed run never leaves a corrupt entry; unreadable entries are treated as misses.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Optional


def stable_hash(*parts: Any) -> str:
    payload = json.dumps(parts, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_NUM = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?")
_ID = re.compile(r"\b(?:delivery|ad|scope|campaign|comparison|ad-limit|segment)[_-]\d+\b")
_WS = re.compile(r"\s+")


def normalize_template(text: str) -> str:
    """Mask identifiers and numbers so repeated boilerplate collapses to one template."""
    text = _ID.sub("ID", text or "")
    text = _NUM.sub("N", text)
    return _WS.sub(" ", text).strip().lower()


class DiskCache:
    def __init__(self, directory: Path, namespace: str):
        self.dir = Path(directory) / namespace
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _path(self, key: str) -> Path:
        return self.dir / f"{key}.json"

    def get(self, key: str) -> Optional[Any]:
        try:
            return json.loads(self._path(key).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def put(self, key: str, value: Any) -> None:
        tmp = self._path(key).with_suffix(f".{os.getpid()}.tmp")
        with self._lock:
            tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._path(key))
