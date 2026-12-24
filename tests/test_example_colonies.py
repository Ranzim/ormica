"""Smoke tests for examples/colonies/run.py — offline, no key needed."""
import importlib.util
from pathlib import Path

import pytest

_RUN = Path(__file__).resolve().parents[1] / "examples" / "colonies" / "run.py"


def _load():
    spec = importlib.util.spec_from_file_location("colonies_run", _RUN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_all_five_colonies_run(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    run = _load()
    rc = run.main(["--brain", "mock"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "0 error(s)" in out
    for name in ("agency", "creator-studio", "ecommerce-store", "restaurant-group", "saas-startup"):
        assert name in out


def test_single_colony_flag(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    run = _load()
    rc = run.main(["--brain", "mock", "--colony", "agency"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "agency" in out
    assert "creator-studio" not in out


def test_unknown_colony_returns_error(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    run = _load()
    rc = run.main(["--colony", "nonexistent"])
    assert rc == 1
