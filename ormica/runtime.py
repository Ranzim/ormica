"""Task, TaskRunner, AsyncTaskRunner — work queue + execution loops."""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from time import sleep, time
from typing import TYPE_CHECKING, Any, Callable, Optional, Union
from uuid import uuid4

from .agent import Agent, AsyncAgent
from .arbor import Node, NodeState
from .artifact import Artifact, ArtifactType
from .brain import AsyncBrain, Brain, Router
from .observe import (
    RUN_COMPLETED,
    RUN_STARTED,
    TASK_DEAD,
    TASK_DONE,
    TASK_FAILED,
    TASK_STARTED,
)

if TYPE_CHECKING:
    from .core import Ormica


_PRIORITY_RANK = {"high": 0, "normal": 1, "low": 2}


def _new_id() -> str:
    return uuid4().hex[:8]


@dataclass
class Task:
    """One unit of work for the org.

    Holds the request (``description``), where it should be routed
    (``target`` — a node name; root if empty), priority, and the
    runtime state and result populated by a runner.
    """

    description: str
    target: str = ""
    priority: str = "normal"
    id: str = field(default_factory=_new_id)
    status: str = "pending"  # pending | running | done | failed | blocked | dead
    result: Optional[str] = None
    error: Optional[str] = None
    created_at: float = field(default_factory=time)
    # ids of tasks that must reach ``done`` before this one may run. Empty for
    # a flat queue; populated by the planner (or you) to form a DAG that
    # :class:`AsyncDagRunner` executes with maximum safe parallelism.
    depends_on: list[str] = field(default_factory=list)
    # Optional typed-output contract. Set ``produces`` to an
    # :class:`~ormica.artifact.ArtifactType` and the runner parses the agent's
    # answer into a validated :class:`~ormica.artifact.Artifact`, stored on
    # ``artifact``. A parse/validation failure fails the task (pair with
    # ``grounded(artifact_oracle(T))`` for auto-retry). Downstream DAG tasks
    # receive the structured ``artifact`` rather than raw text. ``produces`` is
    # a runtime type and is not persisted; ``artifact`` is.
    produces: Optional[Any] = None
    artifact: Optional[Artifact] = None
    # tokens the brain reported for this task's run (0 until it runs).
    tokens_used: int = 0
    # Optional task-kind for stigmergic learning. When set, the runner
    # automatically reinforces org.learner after the task finishes so
    # arun / arun_dag build skill trails the same way dispatch() does.
    kind: Optional[str] = None

    @classmethod
    def from_record(cls, payload: dict) -> "Task":
        """Reconstruct a Task from a persisted ``tasks/{id}`` record."""
        art = payload.get("artifact")
        prod = payload.get("produces")
        return cls(
            description=payload["description"],
            target=payload.get("target", ""),
            priority=payload.get("priority", "normal"),
            id=payload["id"],
            status=payload.get("status", "pending"),
            result=payload.get("result"),
            error=payload.get("error"),
            created_at=payload.get("created_at", time()),
            depends_on=list(payload.get("depends_on", [])),
            artifact=Artifact.from_record(art) if art else None,
            produces=ArtifactType.from_record(prod) if prod else None,
            kind=payload.get("kind"),
        )


@dataclass
class RunResult:
    processed: int = 0
    succeeded: int = 0
    failed: int = 0
    tokens_used: int = 0
    seconds: float = 0.0

    def summary(self) -> str:
        """A one-line run report: outcomes, tokens burned, wall-clock time."""
        return (
            f"processed={self.processed} succeeded={self.succeeded} "
            f"failed={self.failed} tokens={self.tokens_used} in {self.seconds:.2f}s"
        )


BrainOrRouter = Union[Brain, Router]
AsyncBrainOrRouter = Union[AsyncBrain, Router]
TaskCallback = Callable[[Task], None]


# --- shared helpers (used by both runners) -----------------------------------


def _resolve_target(org: "Ormica", target: str) -> Node:
    if not target:
        return org.root
    return org.find(target)


def _brain_for(brain_or_router: Any, node: Node) -> Any:
    if isinstance(brain_or_router, Router):
        return brain_or_router.for_node(node)
    return brain_or_router


def _record_task(org: "Ormica", task: Task, author: Node) -> None:
    payload: dict[str, Any] = {
        "id": task.id,
        "description": task.description,
        "target": task.target,
        "priority": task.priority,
        "status": task.status,
        "result": task.result,
        "error": task.error,
        "created_at": task.created_at,
        "depends_on": list(task.depends_on),
        "artifact": task.artifact.to_record() if task.artifact is not None else None,
        "produces": task.produces.to_record() if task.produces is not None else None,
        "kind": task.kind,
    }
    org.memory.write(f"tasks/{task.id}", payload, author=author.id)


def _capture_result(task: Task, response: Any) -> None:
    """Record an agent's answer on the task, parsing a typed artifact if declared.

    Always stores the text on ``task.result``. If the task declared a
    ``produces`` :class:`~ormica.artifact.ArtifactType`, the answer is parsed and
    validated into ``task.artifact``; a failure raises (marking the task failed),
    so a typed contract is enforced at the task boundary.
    """
    task.result = response.content
    if task.produces is not None:
        task.artifact = task.produces.parse(response.content)
    task.status = "done"


def _checkpoint_queue(org: "Ormica", queue: list[Task]) -> None:
    """Persist every queued task up front so a crash before/mid-run is resumable.

    Without this, only tasks that have *finished* are durable; pending tasks
    live only in RAM. Recording them at run start means :meth:`Ormica.resume`
    can reload the full queue and re-run whatever didn't reach ``done``.
    """
    for task in queue:
        _record_task(org, task, org.root)


def _build_emit_tool(org: "Ormica", node: Node):
    """If the node declares emit_tool_config, build a fresh EmitToolBuilder + Tool.

    Per-task — each task gets a new builder so the rate-limit counter
    starts at zero. Returns ``(builder, tool)`` or ``(None, None)`` when
    the node has no emit_tool declared (back-compat path).
    """
    cfg = node.meta.get("emit_tool_config")
    if cfg is None:
        return None, None
    from ormica.stigma import EmitToolBuilder

    builder = EmitToolBuilder(org.signals, node, cfg)
    return builder, builder.as_tool()


def _build_message_tool(org: "Ormica", node: Node):
    """Build the LLM-facing send_message tool if the node declares one.

    Reads ``node.meta["message_tool_config"]`` (a
    :class:`~ormica.postbox.MessageToolConfig`). Recipient names are resolved
    to node ids via ``org.find``. Returns the Tool or ``None``.
    """
    cfg = node.meta.get("message_tool_config")
    if cfg is None:
        return None
    from ormica.postbox import MessageToolBuilder

    builder = MessageToolBuilder(
        org.postbox, node, cfg, resolve=lambda name: org.find(name).id
    )
    return builder.as_tool()


def _build_tools(org: "Ormica", node: Node) -> list:
    """Assemble every tool a node gets: declared emit/message tools + any custom
    tools registered via ``Ormica.give_tools``."""
    tools: list = []
    _, emit_tool = _build_emit_tool(org, node)
    if emit_tool is not None:
        tools.append(emit_tool)
    message_tool = _build_message_tool(org, node)
    if message_tool is not None:
        tools.append(message_tool)
    tools.extend(getattr(org, "_node_tools", {}).get(node.id, ()))
    return tools


def _maybe_auto_emit(org: "Ormica", task: Task, node: Node) -> None:
    """Reinforce stigma trails after a task finalizes.

    Two layers, both swallow exceptions so a stigma write failure never
    turns a successful task into a failed one:

    1. Org-wide auto-emit (gated on ``org.signals_auto_emit``):
       reinforces ``activity:<node.id>`` and ``topic:<task.target>``.
       Provides a default "what's been busy" signal landscape with no
       per-node configuration.

    2. Per-node declared emits (always on when present): reads
       ``node.meta["emits"]`` — a list of ``(topic, strength)`` pairs
       stamped by ``AgentTemplate.plant()`` when a colony template
       declares ``emits:`` in yaml. Lets a colony author publish a
       domain-meaningful topic vocabulary (e.g. ``trending:weekly-shifts``)
       without writing a custom Agent.

    ``reinforce`` (not ``emit``) so repeated work accumulates a trail
    instead of clobbering itself at the declared strength each time.
    """
    try:
        if getattr(org, "signals_auto_emit", False):
            org.signals.reinforce(f"activity:{node.id}", amount=0.5, by=node.id)
            if task.target:
                org.signals.reinforce(
                    f"topic:{task.target}", amount=0.5, by=node.id
                )
        for topic, strength in node.meta.get("emits", ()):
            org.signals.reinforce(topic, amount=float(strength), by=node.id)
    except Exception:
        pass


def _maybe_reinforce(org: "Ormica", task: Task) -> None:
    """Auto-reinforce the learner when a task was routed with a kind.

    Swallows exceptions so a learning failure never masks a successful task.
    ``route_reward`` returns 0 for non-done tasks, so failures lay no trail.
    """
    if not task.kind:
        return
    try:
        from ormica.learning import route_reward
        org.learner.reinforce(task.kind, task.target, route_reward(task))
    except Exception:
        pass


def _dep_prompt(task: Task, by_id: dict[str, Task]) -> str:
    """Prepend a task's prerequisite results so a dependent sees its inputs.

    A prerequisite that produced a typed :class:`~ormica.artifact.Artifact` is
    injected as labeled JSON — structured input the dependent can rely on rather
    than prose it must re-parse. Shared by :class:`AsyncDagRunner` and the
    distributed worker so both hand off results identically.
    """
    upstream = [
        by_id[d]
        for d in task.depends_on
        if d in by_id and (by_id[d].artifact is not None or by_id[d].result is not None)
    ]
    if not upstream:
        return task.description
    lines = ["Results from prerequisite tasks:"]
    for dep in upstream:
        if dep.artifact is not None:
            body = json.dumps(dep.artifact.data, indent=2, default=str)
            lines.append(f"\n[{dep.description}] ({dep.artifact.kind})\n{body}")
        else:
            lines.append(f"\n[{dep.description}]\n{dep.result}")
    lines.append(f"\nYour task: {task.description}")
    return "\n".join(lines)


def _sorted_queue(tasks: list[Task], max_tasks: int) -> list[Task]:
    if len(tasks) > max_tasks:
        import warnings

        warnings.warn(
            f"{len(tasks)} tasks pending but max_tasks={max_tasks} — only the "
            f"first {max_tasks} (by priority) will run this call. Pass "
            f"max_tasks={len(tasks)} to run them all.",
            stacklevel=3,
        )
    return sorted(
        tasks,
        key=lambda t: (_PRIORITY_RANK.get(t.priority, 99), t.created_at),
    )[:max_tasks]


def _tally(queue: list[Task]) -> RunResult:
    result = RunResult()
    for t in queue:
        result.processed += 1
        result.tokens_used += getattr(t, "tokens_used", 0) or 0
        if t.status == "done":
            result.succeeded += 1
        elif t.status in ("failed", "dead", "blocked"):
            result.failed += 1
    return result


# --- sync runner --------------------------------------------------------------


class TaskRunner:
    """Processes an org's task queue sequentially.

    For each task: resolve the target node, build an ``Agent`` around it
    using the supplied brain (a single :class:`Brain` or a :class:`Router`
    for per-node selection), call ``agent.act(task.description)``, and
    record the result on the task and in shared memory under ``tasks/{id}``.

    Failures mark the task ``failed`` and the loop continues — one bad
    task does not abort the whole run.
    """

    def __init__(
        self,
        org: "Ormica",
        *,
        brain: BrainOrRouter,
        max_tasks: int = 100,
        on_task_start: Optional[TaskCallback] = None,
        on_task_done: Optional[TaskCallback] = None,
        heal: Optional[Any] = None,
    ) -> None:
        if max_tasks < 1:
            raise ValueError("max_tasks must be >= 1")
        self.org = org
        self.brain = brain
        self.max_tasks = max_tasks
        self.on_task_start = on_task_start
        self.on_task_done = on_task_done
        self.heal = heal

    def run(self, tasks: list[Task]) -> RunResult:
        queue = _sorted_queue(tasks, self.max_tasks)
        _checkpoint_queue(self.org, queue)
        self.org.events.emit(RUN_STARTED, source="runner", n_tasks=len(queue), mode="sync")
        started = time()
        if self.heal is not None:
            self._run_healing(queue)
        else:
            for task in queue:
                self._process(task)
        result = _tally(queue)
        result.seconds = time() - started
        self.org.events.emit(
            RUN_COMPLETED,
            source="runner",
            processed=result.processed,
            succeeded=result.succeeded,
            failed=result.failed,
        )
        return result

    def _run_healing(self, queue: list[Task]) -> None:
        """Process the queue with the :class:`~ormica.HealingPolicy`.

        A failed task is retried (with backoff) up to ``max_retries``; a target
        that fails ``circuit_threshold`` times in a row has its circuit opened
        for a cooldown — while open, work is re-routed to the root (``reroute``)
        and/or the node is pruned and respawned (``respawn``). A task that
        exhausts its retries is parked in ``org.dead_letter`` and announced.
        """
        from collections import deque

        h = self.heal
        now = self.org.memory.now
        pending: deque = deque(queue)
        attempts: dict = {}
        fails: dict = {}          # consecutive failures per target
        open_until: dict = {}     # target -> time its circuit reopens

        while pending:
            task = pending.popleft()
            tgt = task.target or ""
            # circuit open → route this attempt to the root instead
            if tgt and h.reroute and open_until.get(tgt, 0.0) > now():
                task.target = ""
                tgt = ""

            self._process(task)

            if task.status == "done":
                fails[tgt] = 0
                continue

            attempts[task.id] = attempts.get(task.id, 0) + 1
            fails[tgt] = fails.get(tgt, 0) + 1
            if tgt and fails[tgt] >= h.circuit_threshold and open_until.get(tgt, 0.0) <= now():
                open_until[tgt] = now() + h.circuit_cooldown
                if h.respawn:
                    self._respawn(tgt)

            if attempts[task.id] <= h.max_retries:
                delay = h.backoff(attempts[task.id])
                if delay:
                    sleep(delay)
                task.status = "pending"
                task.error = None
                pending.append(task)          # retry
            else:
                task.status = "dead"
                self.org._dead_letter.append(task)
                _record_task(self.org, task, self.org.root)
                self.org.events.emit(
                    TASK_DEAD, source="healing", task_id=task.id,
                    target=task.target, error=task.error,
                )

    def _respawn(self, name: str) -> None:
        """Prune a chronically-failing node and grow a fresh one in its place."""
        try:
            node = self.org.find(name)
            parent, role = node.parent, node.role
            if parent is None:
                return                        # never respawn the root
            old_meta = dict(node.meta)
            old_tools = self.org.tools_for(node)
            self.org.prune(node)
            new_node = self.org.spawn(name, under=parent, role=role)
            new_node.meta.update(old_meta)
            if old_tools:
                self.org.give_tools(new_node, old_tools)
        except Exception:  # noqa: BLE001 — healing must never crash the run
            pass

    def _task_prompt(self, task: Task) -> str:
        """The prompt handed to the agent. Overridden by DAG runners to inject
        prerequisite results. Default: the task's own description."""
        return task.description

    def _process(self, task: Task) -> None:
        task.status = "running"
        _record_task(self.org, task, self.org.root)  # durable "running" checkpoint
        self.org.events.emit(
            TASK_STARTED,
            source="runner",
            task_id=task.id,
            target=task.target,
            priority=task.priority,
            description=task.description,
        )
        if self.on_task_start is not None:
            self.on_task_start(task)

        record_author = self.org.root
        tokens_used = 0
        try:
            node = _resolve_target(self.org, task.target)
            record_author = node
            brain = _brain_for(self.brain, node)
            agent = Agent(
                node,
                brain,
                memory=self.org.memory,
                signals=self.org.signals,
                constitution=self.org.constitution,
                budget=self.org.budget,
            )
            agent.events = self.org.events
            agent.task_id = task.id
            agent.runtime_task = task
            tools = _build_tools(self.org, node)
            prompt = self._task_prompt(task)
            if tools:
                response = agent.act_with_tools(prompt, tools=tools)
            else:
                response = agent.act(prompt)
            tokens_used = response.tokens_used
            task.tokens_used += tokens_used
            _capture_result(task, response)
        except Exception as exc:
            task.error = f"{type(exc).__name__}: {exc}"
            task.status = "failed"
        finally:
            _record_task(self.org, task, record_author)
            _maybe_auto_emit(self.org, task, record_author)
            _maybe_reinforce(self.org, task)
            if task.status == "done":
                self.org.events.emit(
                    TASK_DONE,
                    source="runner",
                    task_id=task.id,
                    target=task.target,
                    tokens_used=tokens_used,
                )
            elif task.status == "failed":
                self.org.events.emit(
                    TASK_FAILED,
                    source="runner",
                    task_id=task.id,
                    target=task.target,
                    error=task.error,
                )
            if self.on_task_done is not None:
                self.on_task_done(task)


# --- async runner -------------------------------------------------------------


class AsyncTaskRunner:
    """Async sibling of :class:`TaskRunner`.

    Tasks are grouped into priority bands (``high`` → ``normal`` → ``low``).
    Each band is fanned out via :func:`asyncio.gather`, capped by
    ``concurrency``. Bands run sequentially so a queued ``high`` task
    blocks a ``normal`` one — within a band tasks race freely.
    """

    def __init__(
        self,
        org: "Ormica",
        *,
        brain: AsyncBrainOrRouter,
        max_tasks: int = 100,
        concurrency: int = 5,
        on_task_start: Optional[TaskCallback] = None,
        on_task_done: Optional[TaskCallback] = None,
        heal: Optional[Any] = None,
    ) -> None:
        if max_tasks < 1:
            raise ValueError("max_tasks must be >= 1")
        if concurrency < 1:
            raise ValueError("concurrency must be >= 1")
        self.org = org
        self.brain = brain
        self.max_tasks = max_tasks
        self.concurrency = concurrency
        self.on_task_start = on_task_start
        self.on_task_done = on_task_done
        self.heal = heal
        # Tracks how many tasks are currently running against each node id.
        # Used to avoid marking a node DONE while a second concurrent task
        # is still running against it.
        self._node_active: dict[str, int] = {}
        # Serialises the pre-task budget exhaustion check so concurrent tasks
        # cannot all pass "not exhausted" simultaneously and over-draw together.
        self._budget_lock: asyncio.Lock = asyncio.Lock()

    async def run(self, tasks: list[Task]) -> RunResult:
        queue = _sorted_queue(tasks, self.max_tasks)
        _checkpoint_queue(self.org, queue)
        self.org.events.emit(
            RUN_STARTED,
            source="runner",
            n_tasks=len(queue),
            mode="async",
            concurrency=self.concurrency,
        )

        started = time()
        sem = asyncio.Semaphore(self.concurrency)
        if self.heal is not None:
            await self._run_healing_async(queue, sem)
        else:
            bands: dict[int, list[Task]] = {}
            for t in queue:
                rank = _PRIORITY_RANK.get(t.priority, 99)
                bands.setdefault(rank, []).append(t)
            for rank in sorted(bands):
                await asyncio.gather(*(self._bounded(t, sem) for t in bands[rank]))

        result = _tally(queue)
        result.seconds = time() - started
        self.org.events.emit(
            RUN_COMPLETED,
            source="runner",
            processed=result.processed,
            succeeded=result.succeeded,
            failed=result.failed,
        )
        return result

    async def _bounded(self, task: Task, sem: asyncio.Semaphore) -> None:
        async with sem:
            await self._process(task)

    async def _run_healing_async(self, queue: list[Task], sem: asyncio.Semaphore) -> None:
        """Concurrent healing: run a pass, then retry / break / dead-letter the
        failures, and run another pass — mirroring the sync :class:`HealingPolicy`
        while keeping each pass parallel."""
        h = self.heal
        now = self.org.memory.now
        attempts: dict = {}
        fails: dict = {}
        open_until: dict = {}
        pending = list(queue)

        while pending:
            for t in pending:                     # reroute off open circuits
                tgt = t.target or ""
                if tgt and h.reroute and open_until.get(tgt, 0.0) > now():
                    t.target = ""
            await asyncio.gather(*(self._bounded(t, sem) for t in pending))

            retry: list[Task] = []
            for t in pending:
                tgt = t.target or ""
                if t.status == "done":
                    fails[tgt] = 0
                    continue
                attempts[t.id] = attempts.get(t.id, 0) + 1
                fails[tgt] = fails.get(tgt, 0) + 1
                if tgt and fails[tgt] >= h.circuit_threshold and open_until.get(tgt, 0.0) <= now():
                    open_until[tgt] = now() + h.circuit_cooldown
                    if h.respawn:
                        self._respawn(tgt)
                if attempts[t.id] <= h.max_retries:
                    t.status = "pending"
                    t.error = None
                    retry.append(t)
                else:
                    t.status = "dead"
                    self.org._dead_letter.append(t)
                    _record_task(self.org, t, self.org.root)
                    self.org.events.emit(
                        TASK_DEAD, source="healing", task_id=t.id,
                        target=t.target, error=t.error,
                    )
            pending = retry
            if pending and h.backoff_base:
                await asyncio.sleep(h.backoff(1))

    def _respawn(self, name: str) -> None:
        """Prune a chronically-failing node and grow a fresh one in its place."""
        try:
            node = self.org.find(name)
            parent, role = node.parent, node.role
            if parent is None:
                return
            old_meta = dict(node.meta)
            old_tools = self.org.tools_for(node)
            self.org.prune(node)
            new_node = self.org.spawn(name, under=parent, role=role)
            new_node.meta.update(old_meta)
            if old_tools:
                self.org.give_tools(new_node, old_tools)
        except Exception:  # noqa: BLE001 — healing must never crash the run
            pass

    def _task_prompt(self, task: Task) -> str:
        """The prompt handed to the agent. :class:`AsyncDagRunner` overrides this
        to inject prerequisite results. Default: the task's own description."""
        return task.description

    async def _process(self, task: Task) -> None:
        task.status = "running"
        _record_task(self.org, task, self.org.root)  # durable "running" checkpoint
        self.org.events.emit(
            TASK_STARTED,
            source="runner",
            task_id=task.id,
            target=task.target,
            priority=task.priority,
            description=task.description,
        )
        if self.on_task_start is not None:
            self.on_task_start(task)

        record_author = self.org.root
        tokens_used = 0
        _active_node_id: Optional[str] = None  # set once we know which node runs
        try:
            node = _resolve_target(self.org, task.target)
            _active_node_id = node.id
            self._node_active[_active_node_id] = self._node_active.get(_active_node_id, 0) + 1
            record_author = node

            # Budget gate: check exhaustion under a lock so concurrent tasks
            # cannot all pass "not exhausted" simultaneously and over-draw.
            if self.org.budget is not None:
                async with self._budget_lock:
                    if self.org.budget.exhausted:
                        raise RuntimeError(
                            f"BudgetExhausted: token budget exhausted before this task "
                            f"started ({self.org.budget.used}/{self.org.budget.limit})"
                        )

            brain = _brain_for(self.brain, node)
            agent = AsyncAgent(
                node,
                brain,
                memory=self.org.memory,
                signals=self.org.signals,
                constitution=self.org.constitution,
                budget=self.org.budget,
            )
            agent.events = self.org.events
            agent.task_id = task.id
            agent.runtime_task = task
            tools = _build_tools(self.org, node)
            prompt = self._task_prompt(task)
            if tools:
                response = await agent.act_with_tools(prompt, tools=tools)
            else:
                response = await agent.act(prompt)
            tokens_used = response.tokens_used
            task.tokens_used += tokens_used
            _capture_result(task, response)
        except Exception as exc:
            task.error = f"{type(exc).__name__}: {exc}"
            task.status = "failed"
        finally:
            # Decrement active count; if other tasks are still running on this
            # node, restore WORKING so the node does not appear idle/done early.
            if _active_node_id is not None:
                remaining = self._node_active.get(_active_node_id, 1) - 1
                self._node_active[_active_node_id] = max(0, remaining)
                if remaining > 0:
                    try:
                        self.org.tree.get(_active_node_id).state = NodeState.WORKING
                    except Exception:
                        pass
            _record_task(self.org, task, record_author)
            _maybe_auto_emit(self.org, task, record_author)
            _maybe_reinforce(self.org, task)
            if task.status == "done":
                self.org.events.emit(
                    TASK_DONE,
                    source="runner",
                    task_id=task.id,
                    target=task.target,
                    tokens_used=tokens_used,
                )
            elif task.status == "failed":
                self.org.events.emit(
                    TASK_FAILED,
                    source="runner",
                    task_id=task.id,
                    target=task.target,
                    error=task.error,
                )
            if self.on_task_done is not None:
                self.on_task_done(task)


# --- DAG runner ---------------------------------------------------------------


def _detect_cycle(deps: dict[str, list[str]]) -> None:
    """Raise ValueError if the dependency graph has a cycle (Kahn's)."""
    indeg = {tid: len(ds) for tid, ds in deps.items()}
    dependents: dict[str, list[str]] = {tid: [] for tid in deps}
    for tid, ds in deps.items():
        for d in ds:
            dependents[d].append(tid)
    ready = [tid for tid, n in indeg.items() if n == 0]
    seen = 0
    while ready:
        cur = ready.pop()
        seen += 1
        for nxt in dependents[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                ready.append(nxt)
    if seen != len(deps):
        raise ValueError("task graph has a dependency cycle")


class AsyncDagRunner(AsyncTaskRunner):
    """Runs tasks respecting ``depends_on`` — maximum safe parallelism.

    A task runs only once every task it depends on has reached ``done``.
    Independent tasks race concurrently (capped by ``concurrency``). If a
    prerequisite ``failed``, every task downstream of it is skipped (marked
    failed with a "prerequisite failed" reason) rather than run against an
    incomplete input. Reuses :class:`AsyncTaskRunner`'s per-task execution.
    """

    def _task_prompt(self, task: Task) -> str:
        return _dep_prompt(task, getattr(self, "_dag_by_id", {}))

    async def run(self, tasks: list[Task]) -> RunResult:
        started = time()
        queue = _sorted_queue(tasks, self.max_tasks)
        _checkpoint_queue(self.org, queue)
        by_id = {t.id: t for t in queue}
        # Validate cross-queue dependencies: a dep outside this queue must be
        # already done, not silently skipped — otherwise the task runs without
        # its prerequisite result.
        all_by_id = {t.id: t for t in self.org.tasks}
        for t in queue:
            for dep_id in t.depends_on:
                if dep_id not in by_id:
                    dep = all_by_id.get(dep_id)
                    dep_status = dep.status if dep is not None else "not found"
                    if dep_status != "done":
                        raise ValueError(
                            f"Task {t.id!r} ({t.description!r}) depends on "
                            f"{dep_id!r} which is not in this run's queue and "
                            f"has status {dep_status!r}. Include it in the queue "
                            f"or ensure it reached 'done' before this run."
                        )
        # Only honor dependencies that point inside this queue.
        deps = {t.id: [d for d in t.depends_on if d in by_id] for t in queue}
        _detect_cycle(deps)
        # Expose the graph to _task_prompt so dependents receive upstream results.
        self._dag_by_id = by_id
        self._dag_deps = deps

        indeg = {tid: len(deps[tid]) for tid in by_id}
        dependents: dict[str, list[str]] = {tid: [] for tid in by_id}
        for tid, ds in deps.items():
            for d in ds:
                dependents[d].append(tid)

        self.org.events.emit(
            RUN_STARTED,
            source="runner",
            n_tasks=len(queue),
            mode="dag",
            concurrency=self.concurrency,
        )

        remaining = set(by_id)
        launched: set[str] = set()
        sem = asyncio.Semaphore(self.concurrency)

        async def _run_one(t: Task) -> Task:
            await self._bounded(t, sem)
            return t

        def _block_downstream(failed_id: str) -> None:
            stack = list(dependents[failed_id])
            while stack:
                tid = stack.pop()
                if tid not in remaining or tid in launched:
                    continue
                downstream = by_id[tid]
                downstream.status = "blocked"
                downstream.error = f"blocked: prerequisite {failed_id} failed"
                _record_task(self.org, downstream, self.org.root)
                self.org.events.emit(
                    TASK_FAILED,
                    source="runner",
                    task_id=tid,
                    target=downstream.target,
                    error=downstream.error,
                )
                remaining.discard(tid)
                launched.add(tid)
                stack.extend(dependents[tid])

        def _schedule_ready(pending_aws: set) -> None:
            order = sorted(
                remaining,
                key=lambda i: (
                    _PRIORITY_RANK.get(by_id[i].priority, 99),
                    by_id[i].created_at,
                ),
            )
            for tid in order:
                if tid not in launched and indeg[tid] == 0:
                    launched.add(tid)
                    pending_aws.add(asyncio.create_task(_run_one(by_id[tid])))

        aws: set = set()
        _schedule_ready(aws)
        while aws:
            done, aws = await asyncio.wait(
                aws, return_when=asyncio.FIRST_COMPLETED
            )
            for fut in done:
                finished = fut.result()
                remaining.discard(finished.id)
                if finished.status == "done":
                    for dep in dependents[finished.id]:
                        indeg[dep] -= 1
                else:
                    _block_downstream(finished.id)
            _schedule_ready(aws)

        result = _tally(queue)
        result.seconds = time() - started
        self.org.events.emit(
            RUN_COMPLETED,
            source="runner",
            processed=result.processed,
            succeeded=result.succeeded,
            failed=result.failed,
        )
        return result
