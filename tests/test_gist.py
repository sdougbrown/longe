"""gist evaluator — fake local OpenAI-compatible server tests.

Spins up a real stdlib ``http.server`` in a thread so the judge transport
(urllib) is exercised end-to-end, including retry, validation, auth, and the
``runs/<id>/judge.json`` record.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import yaml

from longe import registry
from longe.drivers.base import RunResult
from longe.eval.gist import JudgeError, evaluate
from longe.fixture import Fixture, load_fixture
from longe.runner import Runner
from longe.store import Store

VALID_SCORES = '{"issues_spotted": 3, "overall_quality": 82, "blocking_only": true}'


def _chat_payload(content: str | dict, status: int = 200) -> tuple[int, dict]:
    if isinstance(content, dict):
        content = json.dumps(content)
    return (
        status,
        {
            "choices": [{"message": {"content": content}}],
            "usage": {"total_tokens": 120},
        },
    )


class FakeJudgeServer:
    """A canned OpenAI-compatible chat server. Responses are popped FIFO."""

    def __init__(self, responses: list[tuple[int, dict]]):
        srv = self
        self.responses = list(responses)
        self.requests: list[dict] = []
        self.lock = threading.Lock()

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                with srv.lock:
                    srv.requests.append(
                        {"path": self.path, "headers": dict(self.headers), "body": body}
                    )
                    if srv.responses:
                        status, payload = srv.responses.pop(0)
                    else:
                        status, payload = 500, {"error": "no canned response"}
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args) -> None:
                pass

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    @property
    def base_url(self) -> str:
        host, port = self._server.server_address
        return f"http://{host}:{port}/v1"

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def make_server():
    servers: list[FakeJudgeServer] = []

    def _make(responses=None):
        srv = FakeJudgeServer(responses or [_chat_payload(VALID_SCORES)])
        servers.append(srv)
        return srv

    yield _make
    for srv in servers:
        srv.stop()


def build_fixture(tmp_path: Path, judge: dict, *, name: str = "fixture") -> Fixture:
    """Fixture with a local code-review schema + judge prompt next to it."""
    fdir = tmp_path / name
    (fdir / "seed").mkdir(parents=True)
    (fdir / "prompt.json").write_text("{}")
    (fdir / "longe.yaml").write_text(
        yaml.safe_dump(
            {
                "driver": "fake",
                "prompt": "prompt.json",
                "evaluator": "gist",
                "score_schema": "schemas/schema.yaml",
                "expected": "./expected",
                "judge": judge,
            }
        )
    )
    (fdir / "schemas").mkdir()
    (fdir / "schemas" / "schema.yaml").write_text(
        """\
name: code-review
judge_prompt: judges/code-review.md
fields:
  issues_spotted:        { type: count }
  overall_quality:       { type: score, range: [0, 100] }
  blocking_only:         { type: bool }
  cost_usd:              { type: score, range: [0, 10] }
"""
    )
    (fdir / "schemas" / "judges").mkdir()
    (fdir / "schemas" / "judges" / "code-review.md").write_text(
        "You are a strict code-review scoring judge. Judge hard."
    )
    (fdir / "expected").mkdir()
    (fdir / "expected" / "ground_truth.txt").write_text(
        "planted defect: auth bypass in login()"
    )
    return load_fixture(fdir)


def sample_result(**overrides) -> RunResult:
    base: dict = {
        "stdout": "review complete\n2 findings",
        "stderr": "warning: token budget low",
        "exit_code": 0,
        "duration": 2.0,
        "artefacts": {Path("review.json"): b'{"findings": [{"title": "auth bypass"}]}'},
        "cost_usd": 0.05,
    }
    base.update(overrides)
    return RunResult(**base)


def test_evaluate_happy_path(tmp_path, make_server) -> None:
    server = make_server()
    fixture = build_fixture(
        tmp_path, {"backend": "local", "base_url": server.base_url, "model": "m1"}
    )
    run_dir = tmp_path / "runs" / "r1"

    scores = evaluate(fixture, sample_result(), run_dir=run_dir)

    assert scores == {
        "issues_spotted": 3,
        "overall_quality": 82,
        "blocking_only": True,
        "cost_usd": 0.05,
    }
    record = json.loads((run_dir / "judge.json").read_text())
    assert record["outcome"] == "success"
    assert len(record["attempts"]) == 1
    assert record["attempts"][0]["valid"] is True

    req = server.requests[0]
    assert req["path"] == "/v1/chat/completions"
    assert req["body"]["model"] == "m1"
    assert req["body"]["messages"][0]["role"] == "user"
    prompt = req["body"]["messages"][0]["content"]
    # judge sees the per-schema rubric, the driver output, artefacts, and expected material
    assert "strict code-review scoring judge" in prompt
    assert "Driver stdout" in prompt and "Driver stderr" in prompt
    assert (
        "review.json" in prompt and '"findings": [{"title": "auth bypass"}]' in prompt
    )
    assert "ground_truth.txt" in prompt and "auth bypass in login()" in prompt
    assert '"issues_spotted"' in prompt and '"range": [0.0, 100.0]' in prompt
    # cost_usd is measured by longe, not judged — not sent to the model
    assert '"cost_usd"' not in prompt


def test_retries_once_on_parse_failure(tmp_path, make_server) -> None:
    server = make_server(
        [_chat_payload("not json at all"), _chat_payload(VALID_SCORES)]
    )
    fixture = build_fixture(
        tmp_path, {"backend": "local", "base_url": server.base_url, "model": "m1"}
    )

    scores = evaluate(fixture, sample_result(), run_dir=tmp_path / "runs" / "r1")

    assert scores["overall_quality"] == 82
    assert len(server.requests) == 2
    record = json.loads((tmp_path / "runs" / "r1" / "judge.json").read_text())
    assert len(record["attempts"]) == 2
    assert record["attempts"][0]["valid"] is False
    assert "not a JSON object" in record["attempts"][0]["validation_errors"][0]
    # second attempt carries the corrective note
    assert (
        "previous response failed"
        in server.requests[1]["body"]["messages"][0]["content"]
    )


def test_retries_once_on_validation_failure(tmp_path, make_server) -> None:
    bad = '{"issues_spotted": 3, "overall_quality": "high", "blocking_only": true}'
    server = make_server([_chat_payload(bad), _chat_payload(VALID_SCORES)])
    fixture = build_fixture(
        tmp_path, {"backend": "local", "base_url": server.base_url, "model": "m1"}
    )

    scores = evaluate(fixture, sample_result(), run_dir=tmp_path / "runs" / "r1")

    assert scores["overall_quality"] == 82
    record = json.loads((tmp_path / "runs" / "r1" / "judge.json").read_text())
    assert len(record["attempts"]) == 2
    assert any(
        "expected a numeric score" in e
        for e in record["attempts"][0]["validation_errors"]
    )
    assert "overall_quality" in server.requests[1]["body"]["messages"][0]["content"]


def test_rejects_non_local_backends(tmp_path) -> None:
    fixture = build_fixture(
        tmp_path,
        {"backend": "opencode", "base_url": "http://x/v1", "model": "m"},
        name="f-opencode",
    )
    with pytest.raises(JudgeError, match="opencode"):
        evaluate(fixture, sample_result(), run_dir=tmp_path / "runs-opencode" / "r1")
    fixture2 = build_fixture(
        tmp_path,
        {"backend": "litellm", "base_url": "http://x/v1", "model": "m"},
        name="f-litellm",
    )
    with pytest.raises(JudgeError, match="litellm"):
        evaluate(fixture2, sample_result(), run_dir=tmp_path / "runs-litellm" / "r1")


def test_missing_judge_block_is_an_error(tmp_path) -> None:
    fixture = build_fixture(tmp_path, {})
    with pytest.raises(JudgeError, match="judge: block"):
        evaluate(fixture, sample_result(), run_dir=tmp_path / "runs" / "r1")


def test_schema_resolves_through_registry(tmp_path, make_server, monkeypatch) -> None:
    schema_root = tmp_path / "schemas"
    (schema_root / "judges").mkdir(parents=True)
    (schema_root / "code-review.yaml").write_text(
        "name: code-review\njudge_prompt: judges/code-review.md\nfields:\n  overall_quality: { type: score, range: [0, 100] }\n"
    )
    (schema_root / "judges" / "code-review.md").write_text("registry-schema rubric")
    monkeypatch.setattr(
        registry,
        "_load",
        lambda: {"fixtures": {}, "schemas": {"rereview": str(schema_root)}},
    )
    server = make_server([_chat_payload('{"overall_quality": 88}')])

    fdir = tmp_path / "fixture"
    (fdir).mkdir()
    (fdir / "prompt.json").write_text("{}")
    (fdir / "longe.yaml").write_text(
        yaml.safe_dump(
            {
                "driver": "fake",
                "prompt": "prompt.json",
                "evaluator": "gist",
                "score_schema": "rereview/code-review",
                "judge": {
                    "backend": "local",
                    "base_url": server.base_url,
                    "model": "m1",
                },
            }
        )
    )
    fixture = load_fixture(fdir)

    scores = evaluate(
        fixture, sample_result(cost_usd=None), run_dir=tmp_path / "runs" / "r1"
    )

    assert scores["overall_quality"] == 88
    record = json.loads((tmp_path / "runs" / "r1" / "judge.json").read_text())
    assert record["schema"] == str((schema_root / "code-review.yaml").resolve())
    assert (
        "registry-schema rubric" in server.requests[0]["body"]["messages"][0]["content"]
    )


def test_api_key_sent_but_never_recorded(tmp_path, make_server) -> None:
    server = make_server()
    fixture = build_fixture(
        tmp_path,
        {
            "backend": "local",
            "base_url": server.base_url,
            "model": "m1",
            "api_key": "sekrit",
        },
    )
    run_dir = tmp_path / "runs" / "r1"

    evaluate(fixture, sample_result(), run_dir=run_dir)

    assert server.requests[0]["headers"].get("Authorization") == "Bearer sekrit"
    raw = (run_dir / "judge.json").read_text()
    assert "sekrit" not in raw
    assert "Bearer" not in raw


def test_two_failures_raise_and_record_both_attempts(tmp_path, make_server) -> None:
    server = make_server([_chat_payload("nope"), _chat_payload("also no")])
    fixture = build_fixture(
        tmp_path, {"backend": "local", "base_url": server.base_url, "model": "m1"}
    )
    run_dir = tmp_path / "runs" / "r1"

    with pytest.raises(JudgeError, match="judge failed after 2 attempt"):
        evaluate(fixture, sample_result(), run_dir=run_dir)

    record = json.loads((run_dir / "judge.json").read_text())
    assert record["outcome"] == "failed"
    assert len(record["attempts"]) == 2
    assert record["scores"] is None
    assert len(server.requests) == 2


class _GistFakeDriver:
    """End-to-end driver for the Runner integration test."""

    name = "fake-gist"
    calls = 0

    def run(self, fixture, prompt, work_dir: Path) -> RunResult:
        type(self).calls += 1
        return sample_result()


def test_runner_integration_gist(tmp_path, make_server) -> None:
    server = make_server()
    fixture = build_fixture(
        tmp_path, {"backend": "local", "base_url": server.base_url, "model": "m1"}
    )
    runner = Runner(
        store=Store(db_path=tmp_path / "index.db"), cache_dir=tmp_path / "cache"
    )

    result = runner.run(fixture, _GistFakeDriver(), fixture.prompt, no_cache=True)

    assert result.exit_code == 0
    run_dir = fixture.path / "runs"
    judge_files = [p for p in run_dir.rglob("judge.json") if p.is_file()]
    assert len(judge_files) == 1
    record = json.loads(judge_files[0].read_text())
    assert record["outcome"] == "success"

    row = Store(db_path=tmp_path / "index.db").list_runs()[0]
    assert row["status"] == "done"
    scores = json.loads(row["scores"])
    assert scores["overall_quality"] == 82
    assert scores["cost_usd"] == 0.05
    assert row["cost_usd"] == 0.05


def test_runner_judge_failure_marks_row_and_clears_cache(tmp_path, make_server) -> None:
    server = make_server([_chat_payload("nope"), _chat_payload("nope too")])
    fixture = build_fixture(
        tmp_path, {"backend": "local", "base_url": server.base_url, "model": "m1"}
    )
    runner = Runner(
        store=Store(db_path=tmp_path / "index.db"), cache_dir=tmp_path / "cache"
    )
    before = _GistFakeDriver.calls

    with pytest.raises(JudgeError):
        runner.run(fixture, _GistFakeDriver(), fixture.prompt, no_cache=True)

    row = Store(db_path=tmp_path / "index.db").list_runs()[0]
    assert row["status"] == "judge_failed"
    # the poisoned cache dir was dropped so a subsequent run re-invokes the driver
    assert not list((tmp_path / "cache").rglob("result.json"))
    with pytest.raises(JudgeError):
        runner.run(fixture, _GistFakeDriver(), fixture.prompt)
    assert _GistFakeDriver.calls == before + 2
