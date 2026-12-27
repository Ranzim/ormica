"""BudgetGovernor — hard economic ceilings on colony growth.

Canopy's permission chain (:class:`Canopy`) answers *"who must approve this
spawn?"*. The governor answers a different, blunter question: *"can the colony
afford another agent at all?"* — the ceiling that stops a self-spawning colony
from exploding in agent count or burning through a token budget.

It's an arbor :class:`~ormica.arbor.SpawnPolicy`, so it plugs into the same
seam every other spawn control uses, and composes with them via ``inner``
(both must say yes). Three independent ceilings, any subset active:

- ``max_agents`` — cap the number of *live* nodes in the tree.
- ``max_spawns`` — cap the *cumulative* spawns this governor has approved
  (counts even nodes later pruned — bounds churn, not just size).
- ``budget`` + ``reserve_tokens`` — deny new spawns once a shared
  :class:`~ormica.brain.TokenBudget` is (nearly) spent: don't grow the
  colony when there's no budget left to run the new agent.

Denials return ``False`` (arbor raises ``SpawnDenied``); the reason is stored
on ``last_denial`` for observability.

**Root counting.** ``max_agents`` counts *all* live nodes including the root.
``max_agents=1`` means "root only, no children ever spawned". If you want to
allow N children, set ``max_agents=N+1``.

**max_agents=0.** Treated as "deny everything" — the root already occupies one
slot and ``live >= 0`` is always true. Use ``None`` (the default) to impose no
limit.

**Restart resets the counter.** ``approved`` is an in-memory counter that starts
at 0 each time a new ``BudgetGovernor`` is created. Recreating the governor
after a restart will allow ``max_spawns`` more approvals even if the colony
already has a history. If that matters, initialise ``approved`` manually from
persisted state.

**Counter advances on approval, not on node creation.** ``approved`` is
incremented inside :meth:`allow` before the actual tree insertion. If a later
step (name collision, constitution violation) causes the spawn to fail, the
counter is one ahead. This is intentional — the governor approves the *intent*
to spawn, and callers must not retry a denied spawn. The discrepancy is at most
one and does not affect correctness of denials.

**Batch spawns and the half-planted colony.** When spawning multiple agents in a
loop (e.g. via ``org.plant()``), each call to :meth:`allow` is evaluated
independently. If a limit is reached mid-loop, the remaining spawns are denied
but the already-created agents stay in the tree. Use :meth:`headroom` to check
how many more agents the governor will approve before starting a batch, so you
can bail out before creating a partial colony.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ormica.arbor import Node, SpawnPolicy
from ormica.brain import TokenBudget


@dataclass
class BudgetGovernor:
    """A :class:`SpawnPolicy` enforcing economic ceilings on growth.

    See the module docstring for important notes on root counting, restarts,
    and batch spawning.
    """

    max_agents: Optional[int] = None
    max_spawns: Optional[int] = None
    budget: Optional[TokenBudget] = None
    reserve_tokens: int = 0
    inner: Optional[SpawnPolicy] = None
    approved: int = field(default=0, init=False)
    last_denial: str = field(default="", init=False)

    def _deny(self, reason: str) -> bool:
        self.last_denial = reason
        return False

    def allow(
        self,
        parent: Node,
        child_name: str,
        *,
        role: str = "",
        task: str = "",
    ) -> bool:
        if self.max_agents is not None:
            root = parent.path()[0]
            live = sum(1 for _ in root.walk())
            if live >= self.max_agents:
                return self._deny(
                    f"max_agents={self.max_agents} reached ({live} live nodes)"
                )
        if self.max_spawns is not None and self.approved >= self.max_spawns:
            return self._deny(f"max_spawns={self.max_spawns} reached")
        if self.budget is not None and self.budget.remaining <= self.reserve_tokens:
            return self._deny(
                f"token budget too low to spawn "
                f"(remaining={self.budget.remaining}, reserve={self.reserve_tokens})"
            )
        if self.inner is not None and not self.inner.allow(
            parent, child_name, role=role, task=task
        ):
            return self._deny("inner policy denied")
        self.approved += 1
        return True

    def headroom(self, parent: Node) -> int:
        """Return how many more agents the governor will approve right now.

        Checks all active limits and returns the smallest headroom across them.
        ``math.inf`` (returned as a large integer sentinel) is not used here;
        callers may treat any value >= their batch size as "enough room".

        Use this before a batch spawn to avoid a half-planted colony::

            if gov.headroom(parent) < len(agents_to_spawn):
                raise SpawnDenied("not enough capacity for full batch")
            for name in agents_to_spawn:
                tree.spawn(parent, name)
        """
        room = 2 ** 31  # effectively unlimited if no ceiling applies

        if self.max_agents is not None:
            root = parent.path()[0]
            live = sum(1 for _ in root.walk())
            room = min(room, max(0, self.max_agents - live))

        if self.max_spawns is not None:
            room = min(room, max(0, self.max_spawns - self.approved))

        if self.budget is not None:
            available = self.budget.remaining - self.reserve_tokens
            if available <= 0:
                room = 0

        # inner policy headroom can't be queried generically; return room
        # from the numeric limits only. Callers that need inner-policy
        # awareness should check the inner policy's own API.
        return room
