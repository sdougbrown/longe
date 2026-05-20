"""CLI entry point."""
from __future__ import annotations

import sys
from pathlib import Path

import typer

from longe.drivers.avenor import AvenorDriver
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
    drv = AvenorDriver() if (driver == "auto" or driver == "avenor") else None
    if drv is None:
        typer.echo(f"Driver '{driver}' not available", err=True)
        raise typer.Exit(1)
    r = Runner()
    result = r.run(f, drv, f.prompt, no_cache=no_cache)
    typer.echo(f"Run finished: exit={result.exit_code}, duration={result.duration:.2f}s")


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
    scores = open_editor_for_scoring(run_id, None)
    if scores is not None:
        Store().finish_run(
            run_id=run_id,
            exit_code=row["exit_code"] or 0,
            duration=row["duration"] or 0.0,
            cost_usd=row.get("cost_usd"),
            prompt_tokens=row.get("prompt_tokens"),
            completion_tokens=row.get("completion_tokens"),
            sampling=row.get("sampling"),
            scores=scores,
            status=row["status"] or "manual",
        )
        typer.echo("Scores saved.")
    else:
        typer.echo("No scores saved.")


registry_app = typer.Typer(help="Manage fixture registries")


@registry_app.command("add")
def registry_add(
    namespace: str = typer.Argument(...),
    path: str = typer.Argument(...),
) -> None:
    add_registry(namespace, path)
    typer.echo(f"Added registry {namespace} -> {path}")


@registry_app.command("remove")
def registry_remove(namespace: str = typer.Argument(...)) -> None:
    remove_registry(namespace)
    typer.echo(f"Removed registry {namespace}")


@registry_app.command("list")
def registry_list() -> None:
    regs = list_registries()
    if not regs:
        typer.echo("No registries configured.")
        return
    for ns, p in regs.items():
        typer.echo(f"{ns}: {p}")


app.add_typer(registry_app, name="registry")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
