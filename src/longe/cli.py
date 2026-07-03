"""CLI entry point."""
from __future__ import annotations

import sys
from pathlib import Path

import typer

from longe.drivers.discovery import available_drivers, resolve_driver
from longe.fixture import load_fixture
from longe.registry import add_registry, list_registries, remove_registry, resolve
from longe.runner import Runner
from longe.store import Store

app = typer.Typer(name="longe", help="Prompt iteration harness")


@app.command()
def run(
    fixture: str = typer.Argument(..., help="Fixture path or namespace/name"),
    prompt: str | None = typer.Option(None, "--prompt", help="Override prompt path"),
    driver: str = typer.Option("auto", "--driver", help="Driver name (avenor|prism)"),
    no_cache: bool = typer.Option(False, "--no-cache", help="Bypass output cache"),
) -> None:
    """Run one pass against a fixture."""
    fixture_path = resolve(fixture)
    f = load_fixture(fixture_path)
    if prompt:
        f.prompt = Path(prompt).resolve()
    driver_name = f.driver if driver == "auto" else driver
    try:
        drv = resolve_driver(driver_name)
    except LookupError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None
    r = Runner()
    result = r.run(f, drv, f.prompt, no_cache=no_cache)
    typer.echo(f"Run finished: exit={result.exit_code}, duration={result.duration:.2f}s")


@app.command()
def diff(
    baseline: str = typer.Argument(..., help="Baseline run ID"),
    candidate: str = typer.Argument(..., help="Candidate run ID"),
) -> None:
    """Compare two runs: stats, and a findings diff when both have review.json."""
    from longe.diff import load_snapshot, render_diff

    store = Store()
    snaps = []
    for run_id in (baseline, candidate):
        row = store.get_run(run_id)
        if row is None:
            typer.echo(f"Run {run_id} not found.", err=True)
            raise typer.Exit(1)
        snaps.append(load_snapshot(run_id, row))
    typer.echo(render_diff(snaps[0], snaps[1]))


drivers_app = typer.Typer(help="Inspect available drivers")


@drivers_app.command("list")
def drivers_list() -> None:
    for name, origin in sorted(available_drivers().items()):
        typer.echo(f"{name}: {origin}")


app.add_typer(drivers_app, name="drivers")


@app.command()
def line(run_id: str | None = typer.Argument(None, help="Run ID to inspect")) -> None:
    """Show run trace (prompt, outputs, scores, events)."""
    store = Store()
    if run_id is None:
        rows = store.list_runs()
        if not rows:
            typer.echo("No runs found.")
            return
        for row in rows[:10]:
            typer.echo(f"{row['run_id']}  {row['status']}  {row['fixture_path']}")
        return
    row = store.get_run(run_id)
    if row is None:
        typer.echo(f"Run {run_id} not found.", err=True)
        raise typer.Exit(1)
    for k, v in row.items():
        typer.echo(f"{k}: {v}")


@app.command()
def score(run_id: str = typer.Argument(..., help="Run ID to score manually")) -> None:
    """Backfill scores for a manual-evaluator run."""
    from longe.eval.manual import open_editor_for_scoring
    row = Store().get_run(run_id)
    if row is None:
        typer.echo(f"Run {run_id} not found.", err=True)
        raise typer.Exit(1)
    schema_path: Path | None = None
    fixture_path = Path(row["fixture_path"])
    if fixture_path.exists():
        f = load_fixture(fixture_path)
        if f.score_schema:
            # Schema refs may be either "<namespace>/<name>" (resolved via the
            # schemas registry) or a path relative to the fixture dir.
            schema_path = resolve(f.score_schema, kind="schemas")
            if not schema_path.exists():
                rel = (fixture_path / f.score_schema).resolve()
                if rel.exists():
                    schema_path = rel
    scores = open_editor_for_scoring(run_id, schema_path)
    if scores is not None:
        Store().finish_run(
            run_id=run_id,
            exit_code=row["exit_code"] or 0,
            duration=row["duration"] or 0.0,
            cost_usd=row.get("cost_usd"),
            input_tokens=row.get("input_tokens"),
            output_tokens=row.get("output_tokens"),
            total_tokens=row.get("total_tokens"),
            cached_read_tokens=row.get("cached_read_tokens"),
            sampling=row.get("sampling"),
            scores=scores,
            status=row["status"] or "manual",
        )
        typer.echo("Scores saved.")
    else:
        typer.echo("No scores saved.")


registry_app = typer.Typer(help="Manage fixture + schema registries")


@registry_app.command("add")
def registry_add(
    kind: str = typer.Argument(..., help="fixtures or schemas"),
    namespace: str = typer.Argument(...),
    path: str = typer.Argument(...),
) -> None:
    add_registry(kind, namespace, path)  # type: ignore[arg-type]
    typer.echo(f"Added {kind} registry {namespace} -> {path}")


@registry_app.command("remove")
def registry_remove(
    kind: str = typer.Argument(..., help="fixtures or schemas"),
    namespace: str = typer.Argument(...),
) -> None:
    remove_registry(kind, namespace)  # type: ignore[arg-type]
    typer.echo(f"Removed {kind} registry {namespace}")


@registry_app.command("list")
def registry_list(
    kind: str | None = typer.Argument(None, help="fixtures or schemas; omit for both"),
) -> None:
    regs = list_registries(kind)  # type: ignore[arg-type]
    if not any(regs.values()):
        typer.echo("No registries configured.")
        return
    for k, table in regs.items():
        if not table:
            continue
        typer.echo(f"[{k}]")
        for ns, p in table.items():
            typer.echo(f"  {ns}: {p}")


app.add_typer(registry_app, name="registry")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
