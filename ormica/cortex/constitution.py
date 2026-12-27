"""Constitution — the colony's ruleset."""
from __future__ import annotations

from typing import Iterable, Optional

from .rule import Rule, RuleViolation, Violation, _VALID_STAGES


class Constitution:
    """A collection of :class:`Rule` objects evaluated as a unit.

    Add rules at construction or via :meth:`add`. Call :meth:`check`
    with a context dict to get back a list of :class:`Violation`. If any
    hard rule failed, :meth:`enforce` raises :class:`RuleViolation`.
    """

    def __init__(self, rules: Optional[Iterable[Rule]] = None) -> None:
        self._rules: list[Rule] = list(rules) if rules else []

    @property
    def rules(self) -> list[Rule]:
        return list(self._rules)

    def add(self, rule: Rule) -> None:
        self._rules.append(rule)

    def for_stage(self, stage: str) -> list[Rule]:
        if stage not in _VALID_STAGES:
            raise ValueError(
                f"Unknown stage {stage!r}. Valid stages: {sorted(_VALID_STAGES)}"
            )
        return [r for r in self._rules if r.stage == stage]

    def check(self, context: dict, *, stage: str = "pre") -> list[Violation]:
        """Run every rule matching ``stage`` and return all violations."""
        out: list[Violation] = []
        for rule in self.for_stage(stage):
            v = rule.evaluate(context)
            if v is not None:
                out.append(v)
        return out

    def enforce(self, context: dict, *, stage: str = "pre") -> list[Violation]:
        """Check and raise :class:`RuleViolation` if any hard rule failed.

        Returns the soft-rule violations (which the caller can log / emit).
        Soft violations that co-occur with a hard failure are included in
        ``RuleViolation.violations`` so they are never silently discarded.
        """
        violations = self.check(context, stage=stage)
        hard = [v for v in violations if v.rule.severity == "hard"]
        soft = [v for v in violations if v.rule.severity == "soft"]
        if hard:
            raise RuleViolation(violations)  # all violations, not just hard
        return soft

    def __len__(self) -> int:
        return len(self._rules)

    def __iter__(self):
        return iter(self._rules)
