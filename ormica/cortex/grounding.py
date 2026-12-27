"""Grounding — verify an agent's answer against a real oracle.

The ``verify`` stage checks a response and retries on failure. *Grounding* is
verification against **ground truth from the world**, not the model's say-so:
run the code and check the output, run the test suite, ask a judge model, query
a source. An oracle returns a :class:`~ormica.cortex.CheckResult` (pass/fail +
reason + optional score); the reason is fed back to the model on retry.

    from ormica.cortex import Constitution, grounded, sandbox_oracle

    con = Constitution([grounded(sandbox_oracle(expected="42"))])
    agent.act("Return Python that prints 6*7.")   # accepted only if it prints 42

An *oracle* is any ``callable(answer_text, context) -> CheckResult | bool``.
Two batteries ship here (:func:`sandbox_oracle`, :func:`judge_oracle`); write
your own for simulators, linters, DB checks, etc.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Optional

from .rule import CheckResult, Rule

Oracle = Callable[[str, dict], Any]  # returns CheckResult | bool


def strip_fence(text: str) -> str:
    """Strip a Markdown code fence from *text*, returning only the inner content.

    Handles both typed (```json) and untyped (```) fences. When no fence is
    present the text is returned as-is. Use this in custom oracles that expect
    plain JSON or code — LLMs frequently wrap their output in a code block even
    when not asked to.

        def my_oracle(text: str, ctx: dict) -> CheckResult:
            data = json.loads(strip_fence(text))
            ...
    """
    m = re.search(r"```(?:[a-zA-Z0-9_]+)?\s*(.+?)```", text, re.DOTALL)
    return (m.group(1) if m else text).strip()


# Keep the private name as an alias so sandbox_oracle's `extract=` default
# still works if someone stored a reference to the old private helper.
_extract_code = strip_fence


def grounded(
    oracle: Oracle,
    *,
    name: str = "grounded",
    description: str = "",
    severity: str = "hard",
    stage: str = "verify",
) -> Rule:
    """Turn an oracle into a (verify-stage) :class:`~ormica.cortex.Rule`."""

    def check(ctx: dict):
        text = getattr(ctx.get("response"), "content", "") or ""
        result = oracle(text, ctx)
        # Convert a bare bool to CheckResult so the retry feedback is useful.
        # A plain False gives the LLM "check returned False" with no context;
        # at minimum, surfacing the rule name helps the model know what failed.
        if result is True:
            return CheckResult(True)
        if result is False:
            return CheckResult(False, f"grounded check {name!r} failed")
        return result  # already a CheckResult

    return Rule(
        name=name,
        description=description or f"grounded check: {name}",
        check=check,
        stage=stage,
        severity=severity,
    )


def sandbox_oracle(
    *,
    expected: Optional[Any] = None,
    checker: Optional[Callable[[str], bool]] = None,
    sandbox: Any = None,
    extract: Optional[Callable[[str], str]] = None,
) -> Oracle:
    """Oracle: run the answer's Python in the sandbox and verify its output.

    - ``expected`` — the exact stdout the code must print.
    - ``checker`` — a predicate over stdout, for non-exact checks.
    - neither — just require the code to run cleanly (exit 0, no timeout).

    Reports *what actually happened* (error, timeout, or wrong value) so the
    model can fix it on retry.
    """
    from ormica.sandbox import Sandbox

    box = sandbox or Sandbox()
    ext = extract or _extract_code

    def oracle(text: str, ctx: dict) -> CheckResult:
        res = box.run_python(ext(text))
        if res.timed_out:
            return CheckResult(False, "the code timed out in the sandbox")
        if res.returncode != 0:
            return CheckResult(False, f"the code errored: {res.stderr.strip()[:200]}")
        out = res.stdout.strip()
        if checker is not None:
            ok = bool(checker(out))
            return CheckResult(ok, "" if ok else f"output {out!r} was rejected")
        if expected is not None:
            ok = out == str(expected)
            return CheckResult(ok, "" if ok else f"printed {out!r}, expected {str(expected)!r}")
        return CheckResult(True)

    return oracle


def artifact_oracle(artifact_type: Any) -> Oracle:
    """Oracle: the answer must parse into a valid artifact of ``artifact_type``.

    Grounds *shape*, not just content — the model must emit structured output
    matching the declared :class:`~ormica.artifact.ArtifactType`. On failure the
    validator's problem list becomes the retry feedback, so the model is told
    exactly which fields are missing or mistyped and tries again.

        from ormica.artifact import ArtifactType
        from ormica.cortex import Constitution, grounded, artifact_oracle

        Plan = ArtifactType("plan", {"steps": list, "owner": str})
        con = Constitution([grounded(artifact_oracle(Plan))])
    """
    from ormica.artifact import ArtifactError

    def oracle(text: str, ctx: dict) -> CheckResult:
        try:
            artifact_type.parse(strip_fence(text))
        except ArtifactError as exc:
            return CheckResult(False, str(exc))
        return CheckResult(True)

    return oracle


def judge_oracle(brain: Any, rubric: str, *, pass_token: str = "PASS") -> Oracle:
    """Oracle: an LLM grades the answer against ``rubric`` (LLM-as-judge).

    The judge is asked to reply ``PASS`` or ``FAIL: <reason>``; the reason
    (if any) becomes the retry feedback. Use a capable model as the judge.
    """

    def oracle(text: str, ctx: dict) -> CheckResult:
        prompt = (
            f"Grade the ANSWER against the RUBRIC. Reply exactly '{pass_token}' if it "
            f"fully satisfies the rubric, otherwise 'FAIL: <one-line reason>'.\n\n"
            f"RUBRIC: {rubric}\n\nANSWER:\n{text}"
        )
        verdict = brain.think(prompt).content.strip()
        if verdict.upper().startswith(pass_token):
            return CheckResult(True)
        return CheckResult(False, verdict.removeprefix("FAIL:").strip() or "rejected by judge")

    return oracle
