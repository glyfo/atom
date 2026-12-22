"""Every production of every Factory, Line by Line and Stage by Stage: what is done, what is running and what waits for a person. It only reads."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from factory_adapters.produce import Workbench

FINISHED = ("done", "failed")


def rows_of(bench: Workbench) -> list[dict[str, object]]:
    """One row for each Stage of each Line of one production."""
    production, _gate, _artifacts, records = bench._open()
    factory = bench.setup()["factory"]
    working = bench.is_working()
    rows = []
    for state in production.advance_free(bench.id):
        snapshot = production.snapshots[state.line]
        reached = False  # the first Stage that is not accepted is where the Run is
        for stage_id in snapshot.line.stages:
            attempts = records.attempts(state.run, stage_id) if state.run else []
            outcome = attempts[-1].get("outcome") if attempts else None
            if outcome == "accepted":
                status = "done"
            elif state.status == "waiting" and state.waiting_at == stage_id:
                status = "waiting"
            elif state.status == "failed" and not reached:  # a person who rejects stops the Run at the Stage that asked
                status = "failed"
            elif state.status == "running" and not reached:
                status = "running" if working else "stopped"
            elif state.status == "done":
                status = "not-run"  # the Line finished without it: the definitions of today have a Stage that the production did not have
            else:
                status = "pending"
            reached = reached or status not in ("done", "not-run")
            rows.append({"factory": factory, "production": bench.id, "line": state.line, "stage": stage_id, "executor": snapshot.stages[stage_id].executor, "status": status})
    return rows


def board(root: Path, everything: bool = False, bench_of: Callable[[Path, str], Workbench] = Workbench, usual_root: Path | None = None) -> dict[str, object]:
    """The productions under `root` that are not finished (or all of them), and what each one waits for. A production that cannot be read is named, never hidden.
    A command names `root` unless it is `usual_root`, where the commands look by themselves."""
    rows: list[dict[str, object]] = []
    unreadable: list[dict[str, str]] = []
    failed: list[dict[str, object]] = []
    for folder in sorted(root.iterdir()) if root.is_dir() else []:
        if not (folder / "production.json").is_file():
            continue
        try:
            mine = rows_of(bench_of(root, folder.name))
        except Exception as error:  # noqa: BLE001 - one production that cannot be read does not hide the others
            unreadable.append({"production": folder.name, "why": f"{type(error).__name__}: {error}"[:200]})
            continue
        stopped = [row for row in mine if row["status"] == "failed"]
        if stopped and not any(row["status"] in ("waiting", "running") for row in mine):
            failed.append(stopped[0])  # said by itself: a production that failed is never left out
        elif not all(row["status"] in ("done", "not-run") for row in mine):
            rows += mine
            continue
        if everything:
            rows += mine
    waiting = [{**row, "command": f"atom factory decide {row['production']} --factory {row['factory']} --line {row['line']} --stage {row['stage']} --role editor"
                                  + ("" if root == usual_root else f" --productions-dir {root}")} for row in rows if row["status"] == "waiting"]
    return {"rows": rows, "waiting": waiting, "failed": failed, "unreadable": unreadable}


def as_text(found: dict[str, object]) -> str:
    rows = found["rows"]
    heads = ("factory", "production", "line", "stage", "status")
    widths = {name: max([len(name), *(len(str(row[name])) for row in rows)]) for name in heads}  # type: ignore[union-attr,index]
    lines = ["  ".join(name.upper().ljust(widths[name]) for name in heads)]
    lines += ["  ".join(str(row[name]).ljust(widths[name]) for name in heads) for row in rows]  # type: ignore[union-attr,index]
    if not rows:
        lines = ["No production is waiting or running."]
    if found["waiting"]:
        lines += ["", "Waiting for a person:"] + ["  " + str(row["command"]) for row in found["waiting"]]  # type: ignore[union-attr,index]
    if found["failed"]:
        lines += ["", f"Failed ({len(found['failed'])}):"] + [f"  {row['factory']}  {row['production']}  {row['line']}  {row['stage']}" for row in found["failed"]]  # type: ignore[union-attr,arg-type,index]
    if found["unreadable"]:
        lines += ["", f"{len(found['unreadable'])} production(s) could not be read (--json says why)."]  # type: ignore[arg-type]
    return "\n".join(lines)
