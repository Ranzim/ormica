"""Stigmergic learning — a colony that gets better the more it runs.

Pheromone signals already decay. This closes the other half of the loop, the one
that makes an ant colony *smart*: when a choice leads to a good outcome, lay down
**stronger** pheromone on it. Over many runs the colony converges on the choices
that work, and because trails still decay, it quietly forgets advice that stops
paying off. That is Ant Colony Optimization, applied to agent workflows.

The most useful decision to learn is **routing**: of several agents that could
take a task of some kind, which one actually produces verified, cheap answers?
No one assigns that. The colony discovers it.

    router = org.stigmergic_router()
    node = router.select("billing-question", candidates=["alice", "bob", "carol"])
    # ... run the task on `node`, then reward the outcome ...
    router.reinforce("billing-question", node, route_reward(task))

Give it a persistent backend and the learning survives restarts. Give it time and
it develops **emergent specialists**: the ant that keeps solving a kind of problem
keeps getting that kind of problem.
"""
from __future__ import annotations

import math
import random
from typing import Any, Callable, Optional


def _make_skill_stigma(mycelium, *, half_life: float) -> Any:
    """Create a Stigma-like object that stores under 'skill/' instead of 'stigma/'.

    Using a separate key prefix keeps skill trails safe from the main colony's
    evaporate() calls, which only touch entries under 'stigma/'.
    """
    from ormica.stigma import Stigma

    class _SkillStigma(Stigma):
        KEY_PREFIX = "skill/"

    return _SkillStigma(mycelium, half_life=half_life, floor=0.0001)


class StigmergicRouter:
    """Learns which candidate handles a *kind* of task best, from outcomes.

    Routing knowledge is kept in a separate long-lived pheromone store (default
    half-life 7 days) so it survives across LLM task durations and restarts.
    Selection balances learned skill against current task load:

        score = (1 + min(skill, 5)) / (1 + load)

    The highest scorer wins (via softmax so equal-skill candidates are sampled
    uniformly); ``reinforce`` rewards successful choices. Because trails decay,
    stale winners fade and the colony re-explores.
    """

    def __init__(
        self,
        signals: Any,
        *,
        temperature: float = 0.6,
        explore: float = 0.4,
        epsilon: float = 0.05,
        max_strength: float = 4.0,
        prefix: str = "route",
        skill_half_life: float = 604800.0,   # 7 days — survives restarts, long enough for LLM workloads
        load_fn: Optional[Callable[[str], int]] = None,
    ) -> None:
        if temperature <= 0:
            raise ValueError("temperature must be > 0")
        if not (0.0 <= epsilon < 1.0):
            raise ValueError("epsilon must be in [0, 1)")
        self.signals = signals        # kept for backward-compat
        self.temperature = temperature
        self.explore = explore        # kept for backward-compat; score formula supersedes it
        self.epsilon = epsilon
        self.max_strength = max_strength
        self.prefix = prefix
        self.load_fn = load_fn

        # Build a separate long-lived skill Stigma sharing the same mycelium backend.
        # "skill/" prefix keeps it safe from the main Stigma's evaporate() calls.
        if hasattr(signals, "mycelium"):
            self._skill_stigma = _make_skill_stigma(
                signals.mycelium, half_life=skill_half_life
            )
        else:
            # Fallback for mocks or non-standard signals: use them directly.
            self._skill_stigma = signals

    def _key(self, kind: str, candidate: str) -> str:
        return f"{self.prefix}:{kind}:{candidate}"

    def _get_load(self, candidate: str) -> int:
        if self.load_fn is None:
            return 0
        try:
            return int(self.load_fn(candidate))
        except Exception:
            return 0

    def preferences(self, kind: str, candidates: list[str]) -> dict[str, float]:
        """Current learned skill strength for each candidate (decay-adjusted)."""
        out: dict[str, float] = {}
        for c in candidates:
            sig = self._skill_stigma.sense(self._key(kind, c))
            out[c] = sig.strength if sig is not None else 0.0
        return out

    def select(self, kind: str, candidates: list[str], *, rng: Optional[random.Random] = None) -> str:
        """Pick a candidate weighted by score = (1 + min(skill, 5)) / (1 + load).

        Equal-score candidates are sampled uniformly (softmax over scores preserves
        exploration when nothing is learned yet). ``epsilon`` guarantees a minimum
        floor of random exploration so no agent is ever permanently starved.
        """
        if not candidates:
            raise ValueError("need at least one candidate")
        r = rng or random
        if self.epsilon and r.random() < self.epsilon:
            return r.choice(candidates)

        strengths = self.preferences(kind, candidates)
        cap = self.max_strength or float("inf")
        scores = {
            c: (1.0 + min(strengths[c], cap)) / (1.0 + self._get_load(c))
            for c in candidates
        }
        # softmax over scores: equal scores → uniform; high scores → dominant
        logits = [scores[c] / self.temperature for c in candidates]
        hi = max(logits)
        weights = [math.exp(x - hi) for x in logits]
        total = sum(weights)
        pick = r.random() * total
        acc = 0.0
        for c, w in zip(candidates, weights):
            acc += w
            if pick <= acc:
                return c
        return candidates[-1]

    def best(self, kind: str, candidates: list[str]) -> str:
        """The current front-runner (exploit only) — the learned specialist."""
        prefs = self.preferences(kind, candidates)
        return max(candidates, key=lambda c: prefs[c])

    def trails(self) -> list:
        """All learned skill trails for this router, strongest first.

        Returns Signal objects whose topics match this router's prefix
        (default ``route:``). Used by the dashboard learning view.
        """
        return [
            s for s in self._skill_stigma.trails()
            if s.topic.startswith(f"{self.prefix}:")
        ]

    def reinforce(self, kind: str, candidate: str, reward: float) -> None:
        """Lay pheromone on ``candidate`` for ``kind`` proportional to ``reward``.

        Reward <= 0 lays nothing, so a bad choice simply lets its trail decay.
        Writes to the long-lived skill store, not the 60-second colony signals.
        """
        if reward > 0:
            self._skill_stigma.reinforce(self._key(kind, candidate), amount=float(reward), by="router")

    def evaporate(self) -> int:
        """Purge skill trails whose decayed strength has fallen below floor.

        Called automatically by the colony when ``signals_auto_evaporate=True``.
        Returns the number of trails removed.
        """
        return self._skill_stigma.evaporate()


def route_reward(task: Any, *, scale: float = 500.0) -> float:
    """A reward in ``[0, 1]`` from a finished task: 0 if it didn't succeed,
    otherwise higher the *cheaper* it was (fewer tokens).

    Because a task that fails verification is marked ``failed`` (not ``done``),
    "done" already means "verified good" when a grounding rule is attached — so
    this rewards *correct and cheap*, exactly the ACO objective.
    """
    if getattr(task, "status", None) != "done":
        return 0.0
    tokens = getattr(task, "tokens_used", 0) or 0
    return 1.0 / (1.0 + tokens / scale)
