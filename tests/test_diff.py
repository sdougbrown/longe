"""Findings diff between two runs."""
from __future__ import annotations

import json
from pathlib import Path

from longe.diff import RunSnapshot, render_diff


def _snapshot(tmp_path: Path, run_id: str, review: dict | None) -> RunSnapshot:
    fixture_dir = tmp_path / "fixture"
    run_dir = fixture_dir / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    if review is not None:
        (run_dir / "review.json").write_text(json.dumps(review))
    row = {"fixture_path": str(fixture_dir), "exit_code": 0, "duration": 1.0}
    return RunSnapshot(run_id=run_id, row=row, run_dir=run_dir)


def _finding(agent: str, title: str, severity: str = "medium") -> dict:
    return {
        "agent": agent,
        "file": "src/a.ts",
        "line": 10,
        "title": title,
        "severity": severity,
        "confidence": "high",
    }


def test_diff_reports_added_removed_and_changed_findings(tmp_path: Path) -> None:
    a = _snapshot(
        tmp_path,
        "run-a",
        {"findings": [_finding("pathologist", "old"), _finding("conformist", "same")]},
    )
    b = _snapshot(
        tmp_path,
        "run-b",
        {
            "findings": [
                _finding("conformist", "same", severity="high"),
                _finding("sentinel", "new"),
            ]
        },
    )
    out = render_diff(a, b)
    assert "kept findings: 2 -> 2" in out
    assert "+ [medium/high] sentinel" in out and "new" in out
    assert "- [medium/high] pathologist" in out
    assert "severity: medium -> high" in out


def test_diff_without_review_json_falls_back_to_generic(tmp_path: Path) -> None:
    a = _snapshot(tmp_path, "run-a", None)
    b = _snapshot(tmp_path, "run-b", None)
    (b.run_dir / "extra.txt").write_text("x")
    out = render_diff(a, b)
    assert "generic comparison only" in out
    assert "+ artefact extra.txt" in out
