"""Smoke test for examples/supply_chain/run.py — offline, no key needed."""
import importlib.util
from pathlib import Path

_RUN = Path(__file__).resolve().parents[1] / "examples" / "supply_chain" / "run.py"


def _load():
    spec = importlib.util.spec_from_file_location("supply_chain_run", _RUN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_supply_chain_full_order_succeeds(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    run = _load()
    rc = run.main(["--brain", "mock", "--order", "TEST-001"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "succeeded=4" in out
    assert "failed=0" in out


def test_supply_chain_flaky_still_succeeds(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    run = _load()
    rc = run.main(["--brain", "mock", "--flaky", "--order", "TEST-002"])
    # With MockBrain healing always succeeds; flaky flag just seeds memory.
    assert rc == 0
