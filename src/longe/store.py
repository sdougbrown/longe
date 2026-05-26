"""SQLite index for runs."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    config_hash TEXT NOT NULL,
    fixture_path TEXT NOT NULL,
    driver TEXT NOT NULL,
    prompt_sha TEXT NOT NULL,
    seed_sha TEXT NOT NULL,
    trial_idx INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'running',
    exit_code INTEGER,
    duration REAL,
    cost_usd REAL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    total_tokens INTEGER,
    cached_read_tokens INTEGER,
    sampling TEXT,
    scores TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_runs_config_hash ON runs(config_hash);
CREATE INDEX IF NOT EXISTS idx_runs_fixture ON runs(fixture_path);
"""


class Store:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or Path.home() / ".longe" / "index.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def insert_run(
        self,
        run_id: str,
        config_hash: str,
        fixture_path: str,
        driver: str,
        prompt_sha: str,
        seed_sha: str,
        trial_idx: int = 0,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO runs (run_id, config_hash, fixture_path, driver, prompt_sha, seed_sha, trial_idx, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'running')
            """,
            (run_id, config_hash, fixture_path, driver, prompt_sha, seed_sha, trial_idx),
        )
        self._conn.commit()

    def finish_run(
        self,
        run_id: str,
        exit_code: int,
        duration: float,
        cost_usd: float | None,
        input_tokens: int | None,
        output_tokens: int | None,
        total_tokens: int | None,
        cached_read_tokens: int | None,
        sampling: dict[str, Any] | None,
        scores: dict[str, Any] | None,
        status: str = "done",
    ) -> None:
        self._conn.execute(
            """
            UPDATE runs
            SET status = ?,
                exit_code = ?,
                duration = ?,
                cost_usd = ?,
                input_tokens = ?,
                output_tokens = ?,
                total_tokens = ?,
                cached_read_tokens = ?,
                sampling = ?,
                scores = ?,
                updated_at = datetime('now')
            WHERE run_id = ?
            """,
            (
                status,
                exit_code,
                duration,
                cost_usd,
                input_tokens,
                output_tokens,
                total_tokens,
                cached_read_tokens,
                json.dumps(sampling) if sampling else None,
                json.dumps(scores) if scores else None,
                run_id,
            ),
        )
        self._conn.commit()

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        cur = self._conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,))
        row = cur.fetchone()
        if row is None:
            return None
        return dict(row)

    def list_runs(self, config_hash: str | None = None, fixture: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM runs"
        params: list[Any] = []
        conds: list[str] = []
        if config_hash:
            conds.append("config_hash = ?")
            params.append(config_hash)
        if fixture:
            conds.append("fixture_path = ?")
            params.append(fixture)
        if conds:
            sql += " WHERE " + " AND ".join(conds)
        sql += " ORDER BY created_at DESC"
        cur = self._conn.execute(sql, params)
        return [dict(row) for row in cur.fetchall()]
