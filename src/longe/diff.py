"""Compare two runs: generic artefact/stat deltas plus a findings diff.

The findings diff understands any artefact named ``review.json`` whose payload
carries ``findings`` / ``rejected_findings`` arrays of objects with at least
``agent``, ``file``, and ``title`` (Prism's ``--output json`` shape). Runs from
other drivers still get the generic comparison.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REVIEW_ARTEFACT = "review.json"


@dataclass(frozen=True)
class RunSnapshot:
    """What diff needs from one run: index row + on-disk run dir."""

    run_id: str
    row: dict[str, Any]
    run_dir: Path

    @property
    def review(self) -> dict[str, Any] | None:
        path = self.run_dir / REVIEW_ARTEFACT
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            return None


def load_snapshot(run_id: str, row: dict[str, Any]) -> RunSnapshot:
    run_dir = Path(row["fixture_path"]) / "runs" / run_id
    return RunSnapshot(run_id=run_id, row=row, run_dir=run_dir)


def _finding_key(f: dict[str, Any]) -> tuple[str, str, str]:
    return (str(f.get("agent")), str(f.get("file")), str(f.get("title")))


def _finding_line(f: dict[str, Any]) -> str:
    return (
        f"[{f.get('severity')}/{f.get('confidence')}] {f.get('agent')} "
        f"{f.get('file')}:{f.get('line')} — {f.get('title')}"
    )


def _diff_finding_set(
    label: str, a: list[dict[str, Any]], b: list[dict[str, Any]]
) -> list[str]:
    a_by_key = {_finding_key(f): f for f in a}
    b_by_key = {_finding_key(f): f for f in b}
    lines: list[str] = [f"{label}: {len(a)} -> {len(b)}"]
    for key in sorted(b_by_key.keys() - a_by_key.keys()):
        lines.append(f"  + {_finding_line(b_by_key[key])}")
    for key in sorted(a_by_key.keys() - b_by_key.keys()):
        lines.append(f"  - {_finding_line(a_by_key[key])}")
    for key in sorted(a_by_key.keys() & b_by_key.keys()):
        fa, fb = a_by_key[key], b_by_key[key]
        changed = [
            f"{field}: {fa.get(field)} -> {fb.get(field)}"
            for field in ("severity", "confidence")
            if fa.get(field) != fb.get(field)
        ]
        if changed:
            lines.append(f"  ~ {_finding_line(fb)} ({'; '.join(changed)})")
    return lines


def _stat_lines(a: RunSnapshot, b: RunSnapshot) -> list[str]:
    lines: list[str] = []
    for field in ("exit_code", "duration", "total_tokens", "cost_usd"):
        va, vb = a.row.get(field), b.row.get(field)
        if va is not None or vb is not None:
            lines.append(f"  {field}: {va} -> {vb}")
    return lines


def render_diff(a: RunSnapshot, b: RunSnapshot) -> str:
    """Human-readable comparison of run *a* (baseline) vs run *b* (candidate)."""
    lines = [f"baseline:  {a.run_id}", f"candidate: {b.run_id}", ""]
    lines.extend(_stat_lines(a, b))

    ra, rb = a.review, b.review
    if ra is not None and rb is not None:
        lines.append("")
        lines.extend(
            _diff_finding_set("kept findings", ra.get("findings") or [], rb.get("findings") or [])
        )
        lines.extend(
            _diff_finding_set(
                "rejected findings",
                ra.get("rejected_findings") or [],
                rb.get("rejected_findings") or [],
            )
        )
    else:
        lines.append("")
        lines.append("(no review.json on both runs — generic comparison only)")
        arts_a = {p.name for p in a.run_dir.glob("*")} if a.run_dir.exists() else set()
        arts_b = {p.name for p in b.run_dir.glob("*")} if b.run_dir.exists() else set()
        for name in sorted(arts_b - arts_a):
            lines.append(f"  + artefact {name}")
        for name in sorted(arts_a - arts_b):
            lines.append(f"  - artefact {name}")
    return "\n".join(lines)
