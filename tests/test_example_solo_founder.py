"""Smoke test for examples/solo_founder/run.py — offline, no key needed."""
import importlib.util
from pathlib import Path

import pytest

_RUN = Path(__file__).resolve().parents[1] / "examples" / "solo_founder" / "run.py"


def _load():
    spec = importlib.util.spec_from_file_location("solo_founder_run", _RUN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_solo_founder_runs_and_all_tasks_succeed(tmp_path, monkeypatch, capsys):
    # Redirect the SQLite db to tmp_path so the test is isolated.
    monkeypatch.chdir(tmp_path)
    run = _load()
    rc = run.main(["--brain", "mock", "--rounds", "2"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "done=7" in out or "succeeded" in out
    # Ambient learning should have picked a closer
    assert "colony routes new outreach to:" in out
