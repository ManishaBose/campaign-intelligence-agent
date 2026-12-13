"""Single read-only SQLite connection with all dataset databases attached."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import config


class Database:
    """Attaches each dataset DB read-only under its own alias (cross-DB joins need ATTACH)."""

    def __init__(self, dataset_dir: str | Path = config.DATASET_DIR):
        self.conn = sqlite3.connect(":memory:", uri=True)
        self.conn.row_factory = sqlite3.Row
        for alias, fname in config.DB_FILES.items():
            path = Path(dataset_dir) / fname
            if not path.exists():
                raise FileNotFoundError(path)
            self.conn.execute(f"ATTACH DATABASE ? AS {alias}", (f"{path.resolve().as_uri()}?mode=ro",))

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def close(self) -> None:
        self.conn.close()
