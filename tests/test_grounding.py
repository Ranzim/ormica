"""Tests for the grounding framework — verify against real oracles."""
import os

import pytest

from ormica import Agent
from ormica.arbor import Tree
from ormica.brain import MockBrain
from ormica.cortex import (
    CheckResult,
    Constitution,
    Rule,
    VerificationFailed,
    grounded,
    judge_oracle,
    sandbox_oracle,
    strip_fence,
)

posix = pytest.mark.skipif(os.name != "posix", reason="sandbox oracle needs POSIX")


# --- CheckResult flows into the verify feedback -------------------------------


def test_check_result_reason_becomes_violation_reason():
    rule = Rule(
        name="r", description="d", stage="verify",
        check=lambda ctx: CheckResult(False, "printed 41, expected 42", score=0.0),
    )
    v = rule.evaluate({"response": None})
    assert v is not None
    assert v.reason == "printed 41, expected 42"
    assert v.context["score"] == 0.0


def test_check_result_ok_passes():
    rule = Rule(name="r", description="d", check=lambda ctx: CheckResult(True))
    assert rule.evaluate({}) is None


def test_bool_check_still_works():
    assert Rule(name="r", description="d", check=lambda ctx: True).evaluate({}) is None
    assert Rule(name="r", description="d", check=lambda ctx: False).evaluate({}) is not None


# --- sandbox oracle -----------------------------------------------------------


@posix
def test_sandbox_oracle_expected_match():
    oracle = sandbox_oracle(expected="42")
    from types import SimpleNamespace
    ctx = {"response": SimpleNamespace(content="print(6 * 7)")}
    assert grounded(oracle).check(ctx).ok is True
    bad = {"response": SimpleNamespace(content="print(6 * 8)")}
    res = grounded(oracle).check(bad)
    assert res.ok is False and "expected '42'" in res.reason


@posix
def test_sandbox_oracle_reports_errors():
    oracle = sandbox_oracle(expected="1")
    res = oracle("raise ValueError('boom')", {})
    assert res.ok is False and "errored" in res.reason


@posix
def test_sandbox_oracle_checker_and_fences():
    # checker predicate + markdown-fenced code extraction
    oracle = sandbox_oracle(checker=lambda out: int(out) > 100)
    res = oracle("```python\nprint(500)\n```", {})
    assert res.ok is True


# --- judge oracle -------------------------------------------------------------


def test_judge_oracle_pass_and_fail():
    good = judge_oracle(MockBrain(replies=["PASS"]), "must be polite")
    assert good("hello!", {}).ok is True
    bad = judge_oracle(MockBrain(replies=["FAIL: rude tone"]), "must be polite")
    r = bad("go away", {})
    assert r.ok is False and r.reason == "rude tone"


# --- end-to-end: grounding drives verify retry --------------------------------


@posix
def test_grounding_drives_verify_retry():
    # first answer prints the wrong number, second is corrected.
    con = Constitution([grounded(sandbox_oracle(expected="42"))])
    tree = Tree("HQ")
    node = tree.spawn(tree.root, "analyst")
    brain = MockBrain(replies=["print(41)", "print(42)"])
    agent = Agent(node, brain, constitution=con)
    resp = agent.act("compute 6*7 in python that prints the number")
    assert resp.content == "print(42)"
    # the retry prompt carried the oracle's reason
    assert any("expected '42'" in m.content for m in brain.calls[-1])


@posix
def test_grounding_gives_up_when_never_correct():
    con = Constitution([grounded(sandbox_oracle(expected="42"))])
    tree = Tree("HQ")
    node = tree.spawn(tree.root, "analyst")
    agent = Agent(node, MockBrain(reply_fn=lambda m: "print(0)"), constitution=con)
    with pytest.raises(VerificationFailed):
        agent.act("compute", max_verify_attempts=2)


# --- strip_fence utility -------------------------------------------------------


def test_strip_fence_removes_typed_fence():
    assert strip_fence("```json\n{}\n```") == "{}"


def test_strip_fence_removes_untyped_fence():
    assert strip_fence("```\nhello\n```") == "hello"


def test_strip_fence_passthrough_when_no_fence():
    assert strip_fence('{"key": "value"}') == '{"key": "value"}'


def test_strip_fence_handles_multiline_body():
    text = "```python\nprint(1)\nprint(2)\n```"
    assert strip_fence(text) == "print(1)\nprint(2)"


# --- grounded() bare-bool oracle returns helpful message ----------------------


def test_grounded_bare_false_includes_rule_name_in_reason():
    """An oracle returning bare False must surface the rule name, not just 'check returned False'."""
    oracle = lambda text, ctx: False  # noqa: E731 — intentional bare bool
    rule = grounded(oracle, name="score_check")
    v = rule.evaluate({"response": type("R", (), {"content": "..."})()})
    assert v is not None
    assert "score_check" in v.reason


def test_grounded_bare_true_passes():
    oracle = lambda text, ctx: True  # noqa: E731
    rule = grounded(oracle, name="always_ok")
    assert rule.evaluate({"response": type("R", (), {"content": "ok"})()}) is None


def test_grounded_check_result_oracle_passes_through():
    oracle = lambda text, ctx: CheckResult(False, "score field is missing")  # noqa: E731
    rule = grounded(oracle, name="json_check")
    v = rule.evaluate({"response": type("R", (), {"content": "{}"})()})
    assert v is not None
    assert "score field is missing" in v.reason


# --- artifact_oracle strips code fences before parsing ----------------------


def test_artifact_oracle_accepts_fenced_json():
    """LLMs often wrap JSON in ```json ... ```. artifact_oracle should accept it."""
    from ormica.artifact import ArtifactType
    from ormica.cortex import artifact_oracle

    Schema = ArtifactType("schema", {"name": str, "score": int})
    oracle = artifact_oracle(Schema)

    plain = oracle('{"name": "Acme", "score": 87}', {})
    assert plain.ok is True

    fenced = oracle('```json\n{"name": "Acme", "score": 87}\n```', {})
    assert fenced.ok is True, fenced.reason


def test_artifact_oracle_reports_missing_field():
    """Error messages should name the missing field so the LLM knows what to fix."""
    from ormica.artifact import ArtifactType
    from ormica.cortex import artifact_oracle

    Schema = ArtifactType("schema", {"name": str, "score": int})
    oracle = artifact_oracle(Schema)

    res = oracle('{"name": "Acme"}', {})
    assert res.ok is False
    assert "score" in res.reason
