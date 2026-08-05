"""Run orchestration: working-dir lifecycle, capture, recorder emission."""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from longe.drivers.base import Driver, RunResult, config_hash, make_run_id
from longe.eval.gist import JudgeError
from longe.fixture import Fixture
from longe.recorder import CompositeRecorder, FilesystemRecorder, Recorder, RunEvent, SQLiteRecorder
from longe.store import Store


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _prompt_sha(path: Path) -> str:
    """Hash a prompt file, or a prompt directory of override files (tree hash)."""
    return _sha256_tree(path) if path.is_dir() else _sha256_file(path)


def _sha256_tree(dir_path: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(dir_path.rglob("*")):
        if p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()


def _emit_start(
    recorder: Recorder,
    run_id: str,
    config_hash: str,
    fixture: Fixture,
    prompt_sha: str,
    seed_sha: str,
    trial_idx: int = 0,
) -> None:
    recorder.record(
        RunEvent(
            event="run.start",
            run_id=run_id,
            payload={
                "config_hash": config_hash,
                "fixture_path": str(fixture.path),
                "driver": fixture.driver,
                "prompt_sha": prompt_sha,
                "seed_sha": seed_sha,
                "trial_idx": trial_idx,
            },
        )
    )


def _emit_finish(
    recorder: Recorder,
    run_id: str,
    result: RunResult,
    scores: dict[str, Any] | None,
    status: str = "done",
) -> None:
    recorder.record(
        RunEvent(
            event="run.finish",
            run_id=run_id,
            payload={
                "exit_code": result.exit_code,
                "duration": result.duration,
                "cost_usd": result.cost_usd,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "total_tokens": result.total_tokens,
                "cached_read_tokens": result.cached_read_tokens,
                "sampling": result.sampling,
                "scores": scores,
                "status": status,
            },
        )
    )


class Runner:
    def __init__(self, store: Store | None = None, cache_dir: Path | None = None) -> None:
        self.store = store or Store()
        self.cache_dir = cache_dir or Path.home() / ".longe" / "cache" / "runs"

    def run(
        self,
        fixture: Fixture,
        driver: Driver,
        prompt: str | Path,
        trial_idx: int = 0,
        no_cache: bool = False,
    ) -> RunResult:
        prompt_path = Path(prompt).resolve()
        prompt_sha = _prompt_sha(prompt_path)
        seed_dir = fixture.seed_dir
        seed_sha = _sha256_tree(seed_dir) if seed_dir and seed_dir.exists() else ""
        cfg_hash = config_hash(fixture.path, prompt_sha.encode(), driver.name, seed_sha.encode() if seed_sha else b"")
        run_id = make_run_id(cfg_hash)

        # Check cache
        cache_key_dir = self.cache_dir / cfg_hash / str(trial_idx)
        if not no_cache and cache_key_dir.exists():
            cached = self._load_cached(cache_key_dir)
            if cached is not None:
                return cached

        # Recorders
        runs_dir = fixture.path / "runs"
        fs_recorder = FilesystemRecorder(runs_dir)
        sqlite_recorder = SQLiteRecorder(self.store)
        recorder = CompositeRecorder([fs_recorder, sqlite_recorder])

        _emit_start(recorder, run_id, cfg_hash, fixture, prompt_sha, seed_sha, trial_idx)

        # Working dir lifecycle
        work_dir = Path(tempfile.mkdtemp(prefix=f"longe-{run_id}-"))
        try:
            fixture.materialise_work_dir(work_dir)

            # Snapshot before
            before = {p.relative_to(work_dir): p.stat().st_mtime for p in work_dir.rglob("*") if p.is_file()}

            result = driver.run(fixture, prompt_path, work_dir)

            # Snapshot after. Driver-returned artefacts are kept and win on
            # collision — drivers that run outside work_dir (e.g. prism in a
            # cached worktree) have no other channel for their outputs.
            artefacts: dict[Path, bytes] = {}
            for p in work_dir.rglob("*"):
                if p.is_file():
                    rel = p.relative_to(work_dir)
                    if rel not in before or p.stat().st_mtime != before[rel]:
                        artefacts[rel] = p.read_bytes()
            artefacts.update(result.artefacts)
            result = RunResult(
                stdout=result.stdout,
                stderr=result.stderr,
                exit_code=result.exit_code,
                duration=result.duration,
                artefacts=artefacts,
                cost_usd=result.cost_usd,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                total_tokens=result.total_tokens,
                cached_read_tokens=result.cached_read_tokens,
                sampling=result.sampling,
                driver_specific=result.driver_specific,
            )

            # Write artefacts into run dir. The recorder only sees the event; the
            # bytes are written here once. FilesystemRecorder appends to events.ndjson;
            # SQLiteRecorder ignores artefact events.
            run_dir = runs_dir / run_id
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "stdout.log").write_text(result.stdout or "")
            (run_dir / "stderr.log").write_text(result.stderr or "")
            for rel, data in artefacts.items():
                dest = run_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                recorder.record(
                    RunEvent(
                        event="artefact",
                        run_id=run_id,
                        payload={"path": str(rel), "size": len(data)},
                    )
                )

            # Write meta.json
            meta = {
                "run_id": run_id,
                "config_hash": cfg_hash,
                "trial_idx": trial_idx,
                "fixture": str(fixture.path),
                "driver": driver.name,
                "prompt_sha": prompt_sha,
                "seed_sha": seed_sha,
                "artefacts": [str(a) for a in artefacts],
            }
            (run_dir / "meta.json").write_text(json.dumps(meta, indent=2))

            # Cache
            self._write_cache(cache_key_dir, result, meta)

            # Evaluate
            try:
                scores = self._evaluate(fixture, result, run_dir)
            except JudgeError:
                # No `longe rescore` yet (Stage 2), so a failed judge must not
                # poison the cache: drop it so the next run re-invokes driver + judge.
                shutil.rmtree(cache_key_dir, ignore_errors=True)
                _emit_finish(recorder, run_id, result, None, status="judge_failed")
                raise
            status = "done" if result.exit_code == 0 else "failed"
            _emit_finish(recorder, run_id, result, scores, status)

            return result
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def _load_cached(self, cache_dir: Path) -> RunResult | None:
        result_path = cache_dir / "result.json"
        if not result_path.exists():
            return None
        data = json.loads(result_path.read_text())
        artefacts = {Path(k): v.encode("utf-8", errors="replace") for k, v in data.get("artefacts", {}).items()}
        return RunResult(
            stdout=data.get("stdout", ""),
            stderr=data.get("stderr", ""),
            exit_code=data.get("exit_code", 0),
            duration=data.get("duration", 0.0),
            artefacts=artefacts,
            cost_usd=data.get("cost_usd"),
            input_tokens=data.get("input_tokens"),
            output_tokens=data.get("output_tokens"),
            total_tokens=data.get("total_tokens"),
            cached_read_tokens=data.get("cached_read_tokens"),
            sampling=data.get("sampling"),
            driver_specific=data.get("driver_specific", {}),
        )

    def _write_cache(self, cache_dir: Path, result: RunResult, meta: dict[str, Any]) -> None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        data = {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.exit_code,
            "duration": result.duration,
            "artefacts": {str(k): v.decode("utf-8", errors="replace") for k, v in result.artefacts.items()},
            "cost_usd": result.cost_usd,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "total_tokens": result.total_tokens,
            "cached_read_tokens": result.cached_read_tokens,
            "sampling": result.sampling,
            "driver_specific": result.driver_specific,
            "meta": meta,
        }
        (cache_dir / "result.json").write_text(json.dumps(data, indent=2))

    def _evaluate(
        self, fixture: Fixture, result: RunResult, run_dir: Path
    ) -> dict[str, Any] | None:
        from longe.eval.manual import evaluate as manual_eval
        from longe.eval.none_ import evaluate as none_eval

        if fixture.evaluator == "none":
            return none_eval(fixture, result)
        if fixture.evaluator == "manual":
            return manual_eval(fixture, result)
        if fixture.evaluator == "gist":
            from longe.eval.gist import evaluate as gist_eval

            return gist_eval(fixture, result, run_dir=run_dir)
        return None
