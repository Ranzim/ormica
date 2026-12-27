"""The Ormica facade — one entry point that wires arbor, canopy, mycelium, and stigma."""
from __future__ import annotations

from typing import Any, Iterator, Optional, Union

from ormica.arbor import Node, NodeNotFound, SpawnPolicy, Tree
from ormica.mycelium import Entry, Mycelium, Scope
from ormica.stigma import Signal, Stigma

ParentRef = Union[Node, str, None]
NodeRef = Union[Node, str]


def _tool_name(t: Any) -> Optional[str]:
    """Return the LLM-visible name of a tool, or None if not determinable."""
    return getattr(t, "name", None) or getattr(t, "__name__", None)


class Ormica:
    """A self-organizing colony — root node, shared memory, signals, permission chain.

    Wires :class:`Tree`, :class:`Mycelium`, and :class:`Stigma` together.
    Canopy plugs in through the ``policy`` argument exactly as it would on
    a bare ``Tree``.

    Example::

        org = Ormica("My Company", owner="Founder")
        ops = org.spawn("ops")
        org.spawn("scout", under=ops)
        org.emit("lead_found", strength=1.0)
    """

    def __init__(
        self,
        name: str,
        owner: str = "",
        *,
        policy: Optional[SpawnPolicy] = None,
        spawn_governor: Optional[SpawnPolicy] = None,
        budget: Optional[Any] = None,
        max_depth: int = 8,
        memory: Optional[Mycelium] = None,
        memory_path: Optional[str] = None,
        memory_db: Optional[str] = None,
        signals_half_life: float = 60.0,
        signals_floor: float = 0.01,
        signals_auto_emit: bool = False,
        signals_auto_evaporate: bool = False,
        constitution: Optional[Any] = None,
        preferences: Optional[Any] = None,
    ) -> None:
        from ormica.cortex import Constitution as _Constitution
        from ormica.preferences import Preferences

        # How the colony should self-organize toward an objective (cost / quality
        # / speed). Biases decomposition depth & fan-out, verify retries, and
        # concurrency. Defaults to balanced; override per call still wins.
        self.preferences = preferences if preferences is not None else Preferences.balanced()
        from ormica.cortex import ConstitutionPolicy
        from ormica.observe import EventBus

        # If a Constitution is supplied, it governs spawn permission too —
        # composing with any user-supplied SpawnPolicy. Without a Constitution
        # and without an explicit policy, still install an empty
        # ConstitutionPolicy so per-node spawn rules (attached to a Node via
        # ``node.rules``) cascade by default.
        # A spawn governor (economic ceilings) composes as the inner policy:
        # it chains the user's policy and is itself wrapped by ConstitutionPolicy
        # so per-node spawn rules still cascade.
        if spawn_governor is not None:
            if policy is not None and getattr(spawn_governor, "inner", None) is None:
                spawn_governor.inner = policy
            base = constitution if constitution is not None else _Constitution()
            policy = ConstitutionPolicy(base, inner=spawn_governor)
        elif constitution is not None:
            policy = ConstitutionPolicy(constitution, inner=policy)
        elif policy is None:
            policy = ConstitutionPolicy(_Constitution())
        self.constitution = constitution
        # Optional shared token budget: handed to every agent by the runner, so
        # spend accumulates colony-wide and a BudgetGovernor can gate spawns on it.
        self.budget = budget
        self.tree = Tree(
            name,
            owner=owner,
            max_depth=max_depth,
            policy=policy,
            on_spawn=self._emit_spawn,
            on_prune=self._emit_prune,
        )
        if memory_db and memory_path:
            raise ValueError(
                "set memory_db OR memory_path, not both — got "
                f"memory_db={memory_db!r}, memory_path={memory_path!r}"
            )
        if memory is None and memory_db:
            from ormica.mycelium import SqliteBackend

            memory = Mycelium(backend=SqliteBackend(memory_db))
        elif memory is None and memory_path:
            from ormica.mycelium import FileBackend

            memory = Mycelium(backend=FileBackend(memory_path))
        self.memory: Mycelium = memory if memory is not None else Mycelium()
        self.signals = Stigma(
            self.memory, half_life=signals_half_life, floor=signals_floor
        )
        # Read by the runtime's task-finalize path. Off by default in the bare
        # API so existing programmatic users see no behavior change; the CLI
        # flips it on so ``ormica signals`` is meaningful after ``ormica run``.
        self.signals_auto_emit: bool = signals_auto_emit
        # When true, ``run`` / ``arun`` call ``signals.evaporate()`` after
        # processing all tasks — drops trails below floor so persistent
        # backends (sqlite) don't accumulate stale data across invocations.
        self.signals_auto_evaporate: bool = signals_auto_evaporate
        self.events: EventBus = EventBus()
        # Always-on metrics: a cheap event counter for monitoring (org.metrics()).
        from ormica.observe import MetricsObserver

        self._metrics = MetricsObserver()
        self.events.subscribe(self._metrics)
        self._tasks: list = []
        # Custom tools attached per node (by node id). The runner hands these to
        # the node's agent alongside any emit/message tools it declared.
        self._node_tools: dict = {}
        # Tasks that exhausted their healing retries (see HealingPolicy).
        self._dead_letter: list = []
        # Persistent learner for ambient learning (org.dispatch). Lazy so the
        # cost is zero unless you use it; its pheromone lives in self.signals.
        self._learner: Any = None
        # Auto-save the tree after run()/arun() when a durable backend was
        # configured. Users who pass memory_db/memory_path expect persistence;
        # making save_tree() a separate call is an easy footgun.
        self._auto_save_tree: bool = bool(memory_db or memory_path)

    def _emit_spawn(self, node) -> None:
        """Tree hook: announce a new node on the bus (live-view / audit)."""
        from ormica.observe import NODE_SPAWNED

        parent = node.parent
        self.events.emit(
            NODE_SPAWNED,
            source="arbor",
            node_id=node.id,
            name=node.name,
            role=node.role,
            parent_id=parent.id if parent is not None else None,
            parent_name=parent.name if parent is not None else None,
            depth=node.depth,
        )

    def _emit_prune(self, node, removed: int) -> None:
        """Tree hook: announce a pruned subtree on the bus."""
        from ormica.observe import NODE_PRUNED

        self.events.emit(
            NODE_PRUNED,
            source="arbor",
            node_id=node.id,
            name=node.name,
            removed=removed,
            removed_ids=[n.id for n in node.walk()],
        )

    def subscribe(self, observer) -> None:
        """Register an :class:`Observer` to receive event notifications."""
        self.events.subscribe(observer)

    def trace_for(self, task_id: str):
        """Return the :class:`Trace` for a task, or ``None``.

        Looks first in mycelium under ``traces/{task_id}`` (populated by a
        :class:`TraceObserver` with ``store=self.memory``), then falls back
        to any in-memory ``TraceObserver`` currently subscribed.
        """
        from ormica.observe import Trace, TraceEntry, TraceObserver

        entry = self.memory.read(f"traces/{task_id}")
        if entry is not None and isinstance(entry.value, dict):
            data = dict(entry.value)
            entries_raw = data.pop("entries", []) or []
            data["entries"] = [TraceEntry(**e) for e in entries_raw]
            return Trace(**data)
        for obs in self.events.observers:
            if isinstance(obs, TraceObserver):
                trace = obs.for_task(task_id)
                if trace is not None:
                    return trace
        return None

    # --- identity ---

    @property
    def name(self) -> str:
        return self.tree.root.name

    @property
    def owner(self) -> str:
        return self.tree.owner

    @property
    def root(self) -> Node:
        return self.tree.root

    # --- tree ergonomics ---

    def spawn(
        self,
        name: str,
        *,
        under: ParentRef = None,
        role: str = "",
        task: str = "",
    ) -> Node:
        parent = self._resolve_parent(under)
        return self.tree.spawn(parent, name, role=role, task=task)

    def find(self, name: str) -> Node:
        """First node in depth-first order with ``name``. Raises :class:`NodeNotFound`."""
        for node in self.tree.walk():
            if node.name == name:
                return node
        raise NodeNotFound(f"no node named {name!r}")

    def find_all(self, name: str) -> list[Node]:
        return [n for n in self.tree.walk() if n.name == name]

    def prune(self, node: NodeRef) -> int:
        """Remove ``node`` and its entire subtree from the colony.

        Also cancels any pending or running tasks that targeted a removed agent
        and cleans up their tool registrations. Tasks that were already done or
        failed are left in the queue (they carry historical results).
        """
        n = self._resolve_node(node)
        # Collect before the prune — the subtree won't be walkable after removal
        removed_names = {m.name for m in n.walk()}
        removed_ids = {m.id for m in n.walk()}
        result = self.tree.prune(n)
        # Cancel pending/running tasks that have nowhere to go
        for t in self._tasks:
            if t.status in ("pending", "running") and t.target in removed_names:
                t.status = "failed"
                t.error = f"target agent {t.target!r} was pruned before this task ran"
        # Remove orphaned per-node tool registrations
        for nid in removed_ids:
            self._node_tools.pop(nid, None)
        return result

    def solve(
        self,
        goal: str,
        *,
        brain,
        target: Optional[NodeRef] = None,
        max_depth: Optional[int] = None,
        max_subtasks: Optional[int] = None,
        base_tools: Optional[list] = None,
        max_tokens: int = 1024,
    ):
        """Run ``goal`` on an agent that can **recursively delegate** subtasks.

        The agent gets a ``delegate`` tool: when the task is too complex it
        spawns sub-agents (under ``target``, root by default) to handle pieces,
        and those sub-agents can delegate further until ``max_depth``. Spawns go
        through the colony's spawn policy / governor, so growth stays bounded.
        Returns the top agent's final :class:`Response`.

        ``max_depth`` / ``max_subtasks`` default to what the colony's
        :class:`~ormica.Preferences` prescribe (quality decomposes deeper/wider,
        cost trims) — pass them explicitly to override.
        """
        from ormica.delegation import DelegationBuilder

        node = self._resolve_node(target) if target is not None else self.root
        base = list(base_tools or [])
        depth = self.preferences.max_depth if max_depth is None else max_depth
        fanout = self.preferences.max_subtasks if max_subtasks is None else max_subtasks
        agent = self.agent(node, brain=brain)
        delegate = DelegationBuilder(
            self, node, brain, max_depth=depth,
            max_subtasks=fanout, base_tools=base,
        ).as_tool()
        return agent.act_with_tools(goal, tools=[delegate, *base], max_tokens=max_tokens)

    def agent(self, target: Optional[NodeRef] = None, *, brain, **kwargs):
        """Build an :class:`~ormica.Agent` for a node, fully wired to the colony.

        Fills in the colony's ``memory``, ``signals``, ``constitution``, ``budget``
        and event bus for you — no more constructing an ``Agent`` by hand and
        remembering to set ``agent.events``. Any of them can be overridden with a
        keyword (e.g. ``constitution=…``, ``auto_recall=3``, ``system_prompt=…``).
        ``target`` is a Node or name; defaults to the root.
        """
        from ormica.agent import Agent

        node = self.root if target is None else self._resolve_node(target)
        params: dict = dict(
            memory=self.memory, signals=self.signals,
            constitution=self.constitution, budget=self.budget,
        )
        params.update(kwargs)   # caller overrides win
        a = Agent(node, brain, **params)
        a.events = self.events  # wire observability so think/verify events flow
        return a

    def ask(
        self,
        prompt: str,
        *,
        brain,
        target: Optional[NodeRef] = None,
        tools: Optional[list] = None,
        **act_kwargs,
    ) -> str:
        """One call: run ``prompt`` through the colony and return the text answer.

        The shortest path in — a single governed turn on a node (root by
        default), with the colony's memory / signals / constitution / budget /
        events all wired. The node's declared tools (emit, message,
        :meth:`give_tools`) are used automatically unless you pass ``tools``.
        Extra keywords (``max_tokens=``, ``max_verify_attempts=``) pass through
        to :meth:`Agent.act`; ``max_verify_attempts`` defaults to what the
        colony's :class:`~ormica.Preferences` prescribe (quality verifies harder).
        """
        from ormica.runtime import _build_tools

        act_kwargs.setdefault("max_verify_attempts", self.preferences.verify_attempts)
        agent = self.agent(target, brain=brain)
        use = _build_tools(self, agent.node) if tools is None else tools
        if use:
            return agent.act_with_tools(prompt, tools=use, **act_kwargs).content
        return agent.act(prompt, **act_kwargs).content

    # --- colony ergonomics ---

    def add(self, template: type) -> Node:
        """Plant a single AgentTemplate class as a child of the root."""
        return template.plant(self)

    def plant(self, colony_name: str) -> list[Node]:
        """Look up a colony by name and plant it under the root."""
        from ormica.colony import get_colony

        return get_colony(colony_name)().plant(self)

    # --- runtime ---

    def task(
        self,
        description: str,
        *,
        target: str = "",
        dept: Optional[str] = None,
        priority: str = "normal",
        produces: Optional[Any] = None,
        kind: Optional[str] = None,
    ):
        """Append a task to the work queue. ``dept`` is an alias for ``target``.

        Set ``produces`` to an :class:`~ormica.artifact.ArtifactType` to declare
        a typed output: the runner validates the answer into ``task.artifact``,
        and DAG dependents receive that structured artifact instead of raw text.

        Set ``kind`` to enable stigmergic learning on this task: the runner will
        automatically reinforce the learner after the task finishes, so ``arun``
        and ``arun_dag`` build skill trails the same way ``dispatch`` does.
        """
        from ormica.runtime import Task

        task = Task(
            description=description,
            target=target or dept or "",
            priority=priority,
            produces=produces,
            kind=kind,
        )
        self._tasks.append(task)
        return task

    def plan(
        self,
        goal: str,
        *,
        brain,
        targets: Optional[list] = None,
        max_depth: int = 1,
        max_tokens: int = 1024,
    ):
        """Decompose ``goal`` into a :class:`~ormica.planner.Plan` via ``brain``.

        Does not enqueue anything — inspect the plan (``plan.pretty()``) and
        call :meth:`enqueue_plan` when you're happy with it.
        """
        from ormica.planner import Planner

        return Planner(brain, max_tokens=max_tokens).plan(
            goal, targets=targets, max_depth=max_depth
        )

    def enqueue_plan(self, plan) -> list:
        """Append a plan's leaf steps to the queue as Tasks (dependency order).

        Returns the Tasks added, ready for a subsequent :meth:`run`.
        """
        tasks = plan.to_tasks()
        self._tasks.extend(tasks)
        return tasks

    def give_tools(self, target: NodeRef, tools: list) -> list:
        """Attach custom tools to a node (or every node with a given name).

        The runner hands these to the node's agent (via ``act_with_tools``)
        alongside any ``emit_signal`` / ``send_message`` tools it declared —
        so a node can e.g. run code in the sandbox or hit an external API.
        ``target`` is a Node or a department name. Returns the nodes affected.

        Calling this twice with the same tool is safe — duplicates are ignored
        by name so the LLM API never receives two tools with the same schema name.
        """
        if isinstance(target, Node):
            nodes = [target]
        else:
            nodes = self.find_all(target) or [self.find(target)]
        for node in nodes:
            existing = self._node_tools.setdefault(node.id, [])
            existing_names = {_tool_name(t) for t in existing}
            for t in tools:
                if _tool_name(t) not in existing_names:
                    existing.append(t)
                    existing_names.add(_tool_name(t))
        return nodes

    def tools_for(self, target: NodeRef) -> list:
        """The custom tools registered for a node (or named node)."""
        node = self._resolve_node(target)
        return list(self._node_tools.get(node.id, ()))

    @property
    def tasks(self) -> list:
        return list(self._tasks)

    def pending_tasks(self) -> list:
        return [t for t in self._tasks if t.status == "pending"]

    # --- durability / resume ---

    def save_tree(self, key: str = "arbor/tree") -> None:
        """Checkpoint the agent tree to mycelium under ``key``.

        Persists the colony's emergent structure — every node's identity,
        lineage, state, and JSON-safe ``meta`` — so a fresh process can
        reconstruct it with :meth:`load_tree`. Requires a durable backend
        (sqlite/file) to survive a restart. Policy, per-node rules, and
        observers are runtime wiring and are re-supplied when you rebuild the
        ``Ormica``, not stored here.
        """
        self.memory.write(key, self.tree.snapshot(), author=self.tree.root.id)

    def load_tree(self, key: str = "arbor/tree") -> bool:
        """Restore the agent tree from a :meth:`save_tree` checkpoint.

        Rebuilds ``self.tree`` in place from the record at ``key``, keeping the
        policy and observation hooks already wired on this colony. Returns
        ``True`` if a checkpoint was found and loaded, ``False`` if there was
        nothing to restore.

        Emits ``TREE_RESTORED`` so dashboards know to re-read the tree.
        Spawn/prune hooks do not fire for the reloaded nodes — restoring an
        existing colony is not new growth. Observers that build state from
        ``NODE_SPAWNED`` events should listen for ``TREE_RESTORED`` and
        enumerate ``list(org)`` at that point.
        """
        snapshot = self.memory.get(key)
        if not snapshot:
            return False
        self.tree.restore(snapshot)
        from ormica.observe import TREE_RESTORED

        self.events.emit(
            TREE_RESTORED,
            source="arbor",
            n_nodes=len(self.tree),
            root=self.root.name,
        )
        return True

    def load_tasks(self) -> list:
        """Rebuild the task queue from persisted ``tasks/{id}`` records.

        Replaces the in-memory queue with what's on the (persistent) backend —
        the basis for resuming a run in a fresh process. Order is restored by
        ``created_at``. Requires a durable backend (sqlite/file) to survive a
        restart; with the default in-memory backend it only reflects this
        process. Returns the loaded tasks.
        """
        from ormica.runtime import Task

        loaded = [
            Task.from_record(e.value)
            for e in self.memory.all()
            if e.key.startswith("tasks/") and isinstance(e.value, dict)
        ]
        loaded.sort(key=lambda t: t.created_at)
        self._tasks = loaded
        return loaded

    def resume(self, *, brain, retry_failed: bool = False, **run_kwargs):
        """Reload persisted tasks and re-run whatever didn't finish.

        ``done`` tasks are skipped; tasks interrupted mid-flight (``running``)
        are reset to ``pending`` and re-run. Set ``retry_failed=True`` to also
        re-run tasks that previously ``failed``. Accepts the same keyword
        arguments as :meth:`run`.

        **At-least-once semantics.** A task marked ``running`` at crash time is
        assumed incomplete and will run again. If that task had already produced
        a side effect (sent an email, written to a database, charged a card),
        it may happen a second time. Make tasks idempotent — check-then-act,
        upsert instead of insert, use idempotency keys on external APIs — if
        running them twice would cause harm.
        """
        for task in self.load_tasks():
            if task.status == "running":
                task.status = "pending"
            elif task.status in ("failed", "blocked") and retry_failed:
                task.status = "pending"
                task.error = None
        return self.run(brain=brain, **run_kwargs)

    def run_worker(
        self,
        *,
        brain,
        worker_id: str,
        lease_ttl: float = 30.0,
        max_tasks: int = 1000,
        idle_rounds: int = 1,
        poll: float = 0.0,
        heartbeat: bool = True,
    ):
        """Join the colony as a distributed worker draining the shared queue.

        Run this from many processes against one durable, claimable backend
        (``SqliteBackend`` on a shared path): each worker atomically leases and
        runs runnable tasks — no dispatcher, no double execution — until the
        queue is drained. Tasks blocked behind a failed prerequisite are skipped;
        a background heartbeat renews the lease so a long task isn't reclaimed
        mid-run. Returns this worker's :class:`~ormica.RunResult`. Requires a
        :class:`~ormica.mycelium.ClaimableBackend`.
        """
        from ormica.distributed import DistributedWorker

        return DistributedWorker(
            self,
            brain,
            worker_id=worker_id,
            lease_ttl=lease_ttl,
            max_tasks=max_tasks,
            idle_rounds=idle_rounds,
            poll=poll,
            heartbeat=heartbeat,
        ).run()

    def run(
        self,
        *,
        brain,
        max_tasks: int = 100,
        on_task_start=None,
        on_task_done=None,
        heal=None,
    ):
        """Process all pending tasks. ``brain`` is a Brain or a Router.

        Pass ``heal=HealingPolicy(...)`` to make the run self-repairing: failed
        tasks retry with backoff, chronically-failing targets trip a circuit
        breaker (re-routing to root and/or pruning + respawning the node), and
        tasks that exhaust their retries land in :attr:`dead_letter`.
        """
        import inspect
        from ormica.brain import Router

        think_fn = getattr(brain, "think", None)
        if think_fn is not None and inspect.iscoroutinefunction(think_fn):
            raise TypeError(
                f"{type(brain).__name__} is an async brain — use org.arun() instead of org.run()"
            )
        if isinstance(brain, Router):
            brain.warn_unmatched(self.tree)
        self._validate_task_targets(self.pending_tasks())
        from ormica.runtime import TaskRunner

        runner = TaskRunner(
            self,
            brain=brain,
            max_tasks=max_tasks,
            on_task_start=on_task_start,
            on_task_done=on_task_done,
            heal=heal,
        )
        result = runner.run(self.pending_tasks())
        self._maybe_evaporate()
        if self._auto_save_tree:
            self.save_tree()
        return result

    @property
    def dead_letter(self) -> list:
        """Tasks that exhausted their healing retries (see :meth:`run` ``heal=``)."""
        return list(self._dead_letter)

    def metrics(self, *, brain: Any = None) -> dict:
        """Live monitoring snapshot: outcomes, failure and verify-retry rates,
        spawns/prunes, memory writes, messages, and total tokens. Pass a
        ``CachingBrain`` to include its hit-rate. Complements :meth:`health`.
        """
        from ormica.observe import cache_stats

        snap = self._metrics.snapshot()
        snap["colony"] = self.health()
        if brain is not None:
            cache = cache_stats(brain)
            if cache:
                snap["cache"] = cache
        return snap

    def health(self) -> dict:
        """A snapshot of the colony's work: task states, dead-letter, node count."""
        from collections import Counter

        c = Counter(t.status for t in self._tasks)
        return {
            "nodes": len(self.tree),
            "tasks": len(self._tasks),
            "done": c.get("done", 0),
            "failed": c.get("failed", 0),
            "dead": c.get("dead", 0),
            "pending": c.get("pending", 0),
            "dead_letter": len(self._dead_letter),
        }

    async def arun(
        self,
        *,
        brain,
        max_tasks: int = 100,
        concurrency: int = 5,
        on_task_start=None,
        on_task_done=None,
        heal=None,
    ):
        """Async run — fans out same-priority tasks concurrently.

        ``brain`` is an :class:`AsyncBrain` or a :class:`Router` whose
        members are async cortexes. Bands of equal priority run via
        ``asyncio.gather`` capped at ``concurrency``; higher priority
        bands finish before lower ones start. Pass ``heal=HealingPolicy(...)``
        for self-repair (each retry pass stays concurrent).
        """
        import inspect
        from ormica.brain import Router

        think_fn = getattr(brain, "think", None)
        if think_fn is not None and not inspect.iscoroutinefunction(think_fn):
            raise TypeError(
                f"{type(brain).__name__} is a sync brain — use org.run() instead of org.arun()"
            )
        if isinstance(brain, Router):
            brain.warn_unmatched(self.tree)
        self._validate_task_targets(self.pending_tasks())
        from ormica.runtime import AsyncTaskRunner

        runner = AsyncTaskRunner(
            self,
            brain=brain,
            max_tasks=max_tasks,
            concurrency=concurrency,
            on_task_start=on_task_start,
            on_task_done=on_task_done,
            heal=heal,
        )
        result = await runner.run(self.pending_tasks())
        self._maybe_evaporate()
        if self._auto_save_tree:
            self.save_tree()
        return result

    @property
    def learner(self):
        """The persistent learner behind :meth:`dispatch` (created on first use)."""
        if self._learner is None:
            from ormica.learning import StigmergicRouter

            self._learner = StigmergicRouter(self.signals, load_fn=self._task_load)
        return self._learner

    def dispatch(self, description: str, *, kind: str, candidates: list, brain, **task_kwargs):
        """Route a task to the learned-best agent for its *kind*, run it, and learn.

        Ambient learning in one call: the colony picks whichever candidate has
        done this *kind* of work best so far, runs the task there, and reinforces
        from the real outcome (verified and cheap wins). Call it repeatedly and
        it gets better at your work on its own — no manual router wiring. This is
        domain-blind: ``kind`` and ``candidates`` are yours to define.
        """
        from ormica.runtime import Task, TaskRunner

        names = [c.name if hasattr(c, "name") else str(c) for c in candidates]
        choice = self.learner.select(kind, names)
        task = Task(description=description, target=choice, kind=kind, **task_kwargs)
        TaskRunner(self, brain=brain).run([task])
        # reinforcement happens inside the runner via _maybe_reinforce
        self._tasks.append(task)
        self._maybe_evaporate()
        return task

    def _task_load(self, name: str) -> int:
        """Current pending + running task count for the named agent."""
        return sum(
            1 for t in self._tasks
            if t.target == name and getattr(t, "status", None) in ("pending", "running")
        )

    def stigmergic_router(self, **kwargs):
        """A learning router over this colony's pheromone field.

        Learns which agent handles a *kind* of task best from the outcomes you
        feed back (`reinforce`), so the colony develops emergent specialists and
        gets better the more it runs. See :class:`~ormica.StigmergicRouter`.
        """
        from ormica.learning import StigmergicRouter

        kwargs.setdefault("load_fn", self._task_load)
        return StigmergicRouter(self.signals, **kwargs)

    async def arun_dag(
        self,
        *,
        brain,
        max_tasks: int = 100,
        concurrency: int = 5,
        on_task_start=None,
        on_task_done=None,
    ):
        """DAG-aware async run — honors each task's ``depends_on``.

        A task runs only after every task it depends on is ``done``; independent
        tasks run concurrently (capped by ``concurrency``); tasks downstream of a
        failure are skipped. Pair with :meth:`plan` + :meth:`enqueue_plan`, which
        wire the plan's dependencies onto the tasks.
        """
        import inspect
        from ormica.brain import Router

        think_fn = getattr(brain, "think", None)
        if think_fn is not None and not inspect.iscoroutinefunction(think_fn):
            raise TypeError(
                f"{type(brain).__name__} is a sync brain — use org.run() instead of org.arun_dag()"
            )
        if isinstance(brain, Router):
            brain.warn_unmatched(self.tree)
        from ormica.runtime import AsyncDagRunner

        runner = AsyncDagRunner(
            self,
            brain=brain,
            max_tasks=max_tasks,
            concurrency=concurrency,
            on_task_start=on_task_start,
            on_task_done=on_task_done,
        )
        result = await runner.run(self.pending_tasks())
        self._maybe_evaporate()
        return result

    def _maybe_evaporate(self) -> None:
        """Drop stale data if ``signals_auto_evaporate`` is set.

        Covers three stores in one pass:
        - signals.evaporate()       — pheromone trails below floor
        - learner.evaporate()       — skill trails below floor
        - memory.prune_expired()    — TTL-expired mycelium entries

        Swallow failures so a cleanup hiccup never masks a successful run.
        """
        if not getattr(self, "signals_auto_evaporate", False):
            return
        try:
            self.signals.evaporate()
        except Exception:
            pass
        if self._learner is not None:
            try:
                self._learner.evaporate()
            except Exception:
                pass
        try:
            self.memory.prune_expired()
        except Exception:
            pass

    # --- memory ergonomics ---

    def write(
        self,
        key: str,
        value: Any,
        *,
        by: Optional[NodeRef] = None,
        author: Optional[NodeRef] = None,
        ttl: Optional[float] = None,
        meta: Optional[dict] = None,
    ) -> Entry:
        """Write ``value`` under ``key`` in shared memory.

        ``by`` / ``author`` (synonyms) set who the entry is attributed to.
        Defaults to the root node when neither is supplied.
        """
        if by is not None and author is not None:
            raise ValueError("pass by= or author=, not both")
        who = by if by is not None else author
        resolved = self._id_of(who) if who is not None else self.root.id
        return self.memory.write(key, value, author=resolved, ttl=ttl, meta=meta)

    def read(self, key: str) -> Optional[Entry]:
        return self.memory.read(key)

    def recall(self, key: str, default: Any = None) -> Any:
        """Value-only shortcut over :meth:`Mycelium.get` — reads a stored value.

        Named ``recall`` to distinguish it from :meth:`~ormica.Agent.remember`,
        which *writes* a value. Using the same name for opposite operations would
        be confusing; ``recall`` / ``remember`` follows the read / write split.
        """
        return self.memory.get(key, default=default)

    def scope(self, node: NodeRef) -> Scope:
        return self.memory.scope(self._resolve_node(node))

    # --- signal ergonomics ---

    def emit(
        self,
        topic: str,
        *,
        strength: float = 1.0,
        by: Optional[NodeRef] = None,
    ) -> Signal:
        return self.signals.emit(topic, strength=strength, by=self._by_or_root(by))

    def reinforce(
        self,
        topic: str,
        *,
        amount: float = 1.0,
        by: Optional[NodeRef] = None,
    ) -> Signal:
        return self.signals.reinforce(topic, amount=amount, by=self._by_or_root(by))

    def sense(self, topic: str) -> Optional[Signal]:
        return self.signals.sense(topic)

    def top_signals(self, n: int = 1) -> list[Signal]:
        return self.signals.top(n)

    # --- direct messaging ---

    @property
    def postbox(self):
        """A :class:`~ormica.postbox.Postbox` over this org's shared memory."""
        from ormica.postbox import Postbox

        return Postbox(self.memory)

    def send(
        self,
        sender: NodeRef,
        recipient: NodeRef,
        body: str,
        *,
        subject: str = "",
        in_reply_to: Optional[str] = None,
    ):
        """Send a direct message. ``sender``/``recipient`` are Nodes or names."""
        return self.postbox.send(
            self._resolve_node(sender).id,
            self._resolve_node(recipient).id,
            body,
            subject=subject,
            in_reply_to=in_reply_to,
        )

    def inbox(self, recipient: NodeRef, *, unread_only: bool = False) -> list:
        """Messages addressed to ``recipient`` (a Node or a name)."""
        return self.postbox.inbox(
            self._resolve_node(recipient).id, unread_only=unread_only
        )

    # --- iteration ---

    def __iter__(self) -> Iterator[Node]:
        return self.tree.walk()

    def __len__(self) -> int:
        return len(self.tree)

    def __contains__(self, item: object) -> bool:
        return item in self.tree

    def __repr__(self) -> str:
        return f"Ormica(name={self.name!r}, owner={self.owner!r}, nodes={len(self)})"

    # --- internals ---

    def _resolve_parent(self, ref: ParentRef) -> Node:
        if ref is None:
            return self.root
        return self._resolve_node(ref)

    def _resolve_node(self, ref: NodeRef) -> Node:
        if isinstance(ref, Node):
            return ref
        return self.find(ref)

    def _by_or_root(self, ref: Optional[NodeRef]) -> str:
        return self._id_of(ref) if ref is not None else self.root.id

    @staticmethod
    def _id_of(ref: NodeRef) -> str:
        return ref.id if isinstance(ref, Node) else ref

    def _validate_task_targets(self, tasks: list) -> None:
        """Raise ValueError before a run if tasks are mis-configured.

        Two checks:

        1. ``depends_on`` is set — ``run()``/``arun()`` sort by priority only
           and silently ignore dependencies. Use ``arun_dag()`` for DAG runs.

        2. Unknown ``target``/``dept`` — a typo surfaces here as a clear error
           with a suggestion, not a silent task failure mid-run.
        """
        import difflib

        # Check 1: depends_on with a non-dag runner
        dep_tasks = [t for t in tasks if t.depends_on]
        if dep_tasks:
            raise ValueError(
                f"run()/arun() do not honor depends_on — "
                f"{len(dep_tasks)} task(s) declare dependencies. "
                f"Use arun_dag() to run a task DAG in dependency order.\n"
                f"Tasks with dependencies: "
                + ", ".join(repr(t.description) for t in dep_tasks[:3])
                + (" …" if len(dep_tasks) > 3 else "")
            )

        # Check 2: unknown target/dept
        known = {n.name for n in self.tree.walk()} | {
            n.role for n in self.tree.walk() if n.role
        }
        bad = [t for t in tasks if t.target and t.target not in known]
        if not bad:
            return
        messages = []
        for t in bad:
            hint = difflib.get_close_matches(t.target, known, n=1, cutoff=0.6)
            suggestion = f" — did you mean {hint[0]!r}?" if hint else ""
            messages.append(f"  {t.description!r} → target={t.target!r}{suggestion}")
        raise ValueError(
            f"run() aborted: {len(bad)} task(s) target an agent that doesn't exist:\n"
            + "\n".join(messages)
            + f"\nKnown agents: {sorted(known)}"
        )
