"""Smoke test for examples/custom_industry/run.py — offline, no key needed."""
import importlib.util
from pathlib import Path

_RUN = Path(__file__).resolve().parents[1] / "examples" / "custom_industry" / "run.py"


def _load():
    spec = importlib.util.spec_from_file_location("custom_industry_run", _RUN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_custom_industry_runs_all_agents(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    run = _load()
    rc = run.main(["--brain", "mock", "--topic", "test topic"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "succeeded=3" in out
    assert "failed=0" in out
    assert "trace(s) persisted" in out


def test_custom_industry_tools_are_registered(tmp_path, monkeypatch):
    from ormica.brain import Tool
    monkeypatch.chdir(tmp_path)
    run = _load()
    # Both tools should be Tool instances with correct names
    assert isinstance(run.search_papers, Tool)
    assert isinstance(run.run_experiment, Tool)
    assert run.search_papers.name == "search_papers"
    assert run.run_experiment.name == "run_experiment"
