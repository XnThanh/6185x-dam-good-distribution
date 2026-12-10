"""Read workflow files (TOML).

Top-level keys set the shared settings; every key in [sweep] is a list, and each combination
of those lists becomes one workflow. Example (workflows/sweep.toml):

    runs = 50
    percent_raise = 15
    percent_cut = 15
    day_activity = 5
    start_mix = { below = 15, at = 60, above = 25 }

    [sweep]
    graduates = [1100, 1600, 2100, 2600, 3100, 3600, 4000]

Any setting may go in [sweep], e.g. `percent_raise = [5, 15, 30]` alongside `graduates`.
`runs` is how many runs each workflow should have in total; it is not part of the workflow
itself. Running a file only adds the runs a workflow is missing, so a workflow that appears in
several files is never run twice, and an interrupted run picks up where it stopped.
"""
from __future__ import annotations

import itertools
import tomllib
from dataclasses import fields
from pathlib import Path

from tickets.simulation.engine import Workflow, WorkflowError

DEFAULT_RUNS = 50
_SETTINGS = {f.name for f in fields(Workflow)}
_REPLACED = {   # settings from earlier versions, and what replaced them
    "activity": "percent_raise + percent_cut",
    "percent_increase": "percent_raise (% of graduates who raise)",
    "percent_decrease": "percent_cut (% of graduates who lower)",
}


def _flatten(table: dict, where: str) -> dict:
    """Turn start_mix = {below, at, above} into start_below/start_at/start_above."""
    out = dict(table)
    mix = out.pop("start_mix", None)
    if mix is not None:
        if not isinstance(mix, dict) or set(mix) - {"below", "at", "above"}:
            raise WorkflowError(f"{where}: start_mix must be {{ below = .., at = .., above = .. }}")
        for k, v in mix.items():
            out[f"start_{k}"] = v
    for old in set(out) & set(_REPLACED):
        raise WorkflowError(f"{where}: {old} was replaced by {_REPLACED[old]} (sim-1.2)")
    unknown = set(out) - _SETTINGS
    if unknown:
        raise WorkflowError(f"{where}: unknown setting(s) {sorted(unknown)}; "
                            f"known: {sorted(_SETTINGS | {'start_mix', 'runs'})}")
    return out


def parse(text: str, source: str = "workflow file") -> tuple[list[Workflow], int]:
    """Return (workflows, runs per workflow). Every workflow is validated."""
    data = tomllib.loads(text)
    runs = data.pop("runs", DEFAULT_RUNS)
    if not (isinstance(runs, int) and runs >= 1):
        raise WorkflowError(f"{source}: runs must be a whole number of at least 1")
    sweep = data.pop("sweep", {})
    if not isinstance(sweep, dict):
        raise WorkflowError(f"{source}: [sweep] must be a table")
    base = _flatten(data, source)

    # Each combination is flattened on its own, so start_mix can be swept too
    # (start_mix = [{ below = 15, at = 60, above = 25 }, { below = 30, at = 40, above = 30 }]).
    sweep_lists = {}
    for key, values in sweep.items():
        if not isinstance(values, list) or not values:
            raise WorkflowError(f"{source}: [sweep] {key} must be a non-empty list")
        sweep_lists[key] = values

    workflows = []
    keys = list(sweep_lists)
    for combo in itertools.product(*(sweep_lists[k] for k in keys)) if keys else [()]:
        settings = dict(base)
        settings.update(_flatten(dict(zip(keys, combo)), f"{source} [sweep]"))
        if "graduates" not in settings:
            raise WorkflowError(f"{source}: graduates must be set (at the top or in [sweep])")
        wf = Workflow(**settings)
        wf.validate()
        workflows.append(wf)
    return workflows, runs


def load(path: str | Path) -> tuple[list[Workflow], int]:
    path = Path(path)
    return parse(path.read_text(), str(path))
