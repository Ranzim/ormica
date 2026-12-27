# Runtime — Agent · Task · Runner

**Files:** [`ormica/agent.py`](../../ormica/agent.py) · [`ormica/runtime.py`](../../ormica/runtime.py)
**Role:** turn nodes into thinking entities, queue them work, and drive the work — sync or async.

## Agent — Node + Brain

`Agent` is the bridge. It pairs an `arbor.Node` with a `brain.Brain` and (optionally) memory, signals, a token budget, a constitution, and observability hooks.

```python
from ormica import Agent
from ormica.brain import ClaudeBrain

agent = Agent(
    node,                             # from Tree.spawn
    brain=ClaudeBrain(),
    memory=org.memory,                # optional Mycelium
    signals=org.signals,              # optional Stigma
    budget=TokenBudget(limit=10_000), # optional cap
    constitution=org.constitution,    # optional governance
    system_prompt="be concise",       # optional override
)

response = agent.act("Summarize the latest pull requests")
```

`AsyncAgent` is the same surface with `async def act(...)`. Both share a `_AgentBase` mixin so memory/signal/budget logic isn't duplicated.

### What `act()` does, in order

1. **Drain inbox** — `_drain_inbox()` fetches any unread postbox messages and prepends them as a formatted block to the prompt. Messages are marked read immediately so they don't repeat on verify retries.
2. **Budget check** — raise `BudgetExhausted` if the token cap is hit.
3. **Constitution enforce** — run `pre`-stage rules; raise `RuleViolation` if any hard rule fails.
4. **Compose system prompt** — explicit kwarg ▸ template prompt (from `node.meta`) ▸ `Your role: ...` ▸ `Your task: ...`.
5. **Mark node `WORKING`.**
6. **Call `brain.think(...)`.**
7. **Emit `think.recorded`** to the org's event bus (for the Thought Trail).
8. **Mark node `DONE`** (or `FAILED` on exception).
9. **Consume budget tokens.**
10. **Return the Response.**

The same drain-first order applies to `act_with_tools()` and their async equivalents — inbox messages surface at the start of the first LLM call, whatever the entry point.

### Tool-use loop

`act_with_tools(prompt, tools=[...], max_iterations=8)` is the multi-turn loop:

```
think → if response.wants_tools:
            execute each tool, append tool_result messages
            loop again
        else:
            return final response
```

Hits `max_iterations` without resolving → `ToolLoopExceeded`. Unknown tool names land as error messages (not crashes). Tool exceptions land as error tool_result messages — the model can recover. See [Writing tools](../guides/writing-tools.md).

## Task — one unit of work

```python
from ormica.runtime import Task

t = Task(description="Reach out to 3 SMB leads", target="sales", priority="high")
```

| Field | Meaning |
|---|---|
| `description` | What to do (becomes the user prompt) |
| `target` | Node name to route to. Empty = root. |
| `priority` | `high` / `normal` / `low` |
| `id` | Auto-generated 8-char hex |
| `status` | `pending` → `running` → `done` / `failed` / `blocked` / `dead` |
| `result` | Final response content if done |
| `error` | Exception text if failed or blocked |

**Status values in full:**

| Status | Meaning |
|---|---|
| `pending` | Waiting to run |
| `running` | Currently executing |
| `done` | Completed successfully |
| `failed` | Ran and raised an exception |
| `blocked` | Never ran — a prerequisite failed (DAG runner only) |
| `dead` | Exhausted all retries and parked in `org.dead_letter` (HealingPolicy) |

`blocked` is distinct from `failed`: the task itself didn't throw, it simply never got a chance to start. `resume(retry_failed=True)` resets both `failed` and `blocked` to `pending`.

The Ormica facade exposes a sugar method:

```python
org.task("Reach out to 3 SMB leads", dept="sales", priority="high")
# dept= is an alias for target=
```

## TaskRunner — sync drain

```python
runner = TaskRunner(org, brain=ClaudeBrain(), max_tasks=100)
result = runner.run(org.pending_tasks())
# RunResult(processed=N, succeeded=N, failed=N)
```

**Priority-then-FIFO scheduling.** `high` tasks first, then `normal`, then `low`; ties broken by creation time. Failures (resolution errors, brain exceptions, budget exhaustion, rule violations) mark the task `failed` and the loop **continues** — one bad task ≠ a dead run.

The same `cortex` / `brain` selection logic supports a `Router` instead of a bare `Brain`:

```python
runner = TaskRunner(org, brain=router)    # per-node brain selection
```

## AsyncTaskRunner — concurrent drain

```python
runner = AsyncTaskRunner(org, brain=AsyncClaudeBrain(), concurrency=5)
await runner.run(org.pending_tasks())
```

**Priority bands run sequentially; within a band, tasks fan out concurrently** (capped by `concurrency` via an `asyncio.Semaphore`). So a queued `high` task blocks a `normal` from starting, but two `normal` tasks race freely.

Two concurrency-safety guarantees:

- **Node state correctness** — a `_node_active` counter per node tracks how many tasks are currently running on it. When a task finishes but other tasks are still running on the same node, the node stays `WORKING` rather than flipping to `DONE` prematurely.
- **Budget exhaustion gate** — the pre-task budget check is serialized under `_budget_lock`. Without the lock, N concurrent tasks starting simultaneously could all pass a "not exhausted" check and over-draw the budget; with it, only the first through the gate depletes the budget and subsequent tasks fail cleanly.

Tested in [`tests/test_async_runtime.py`](../../tests/test_async_runtime.py).

## AsyncDagRunner — dependency-aware parallel execution

```python
result = await org.arun_dag(brain=AsyncClaudeBrain(), concurrency=4)
```

Executes a task queue as a **DAG**: tasks whose prerequisites are all `done` become ready and run concurrently; tasks that depend on a failed task receive `status="blocked"` and are skipped. Each downstream task receives its prerequisites' results in its prompt.

```python
org._tasks = [
    Task(description="gather data",   id="a"),
    Task(description="analyse data",  id="b", depends_on=["a"]),
    Task(description="write summary", id="c", depends_on=["b"]),
]
result = await org.arun_dag(brain=AsyncClaudeBrain())
# a → b → c, in order; b's prompt carries a's result
```

**Dep validation.** Before building the internal graph, `AsyncDagRunner` checks every `depends_on` entry. If a dependency is not in the current run's queue and is not already `done`, a `ValueError` is raised immediately with the dep id and its current status — no silent partial runs.

Tested in [`tests/test_dag_runner.py`](../../tests/test_dag_runner.py).

## Lifecycle events emitted per task

| Event | Payload (selected) |
|---|---|
| `run.started` | `n_tasks` · `mode` · `concurrency` |
| `task.started` | `task_id` · `target` · `priority` · `description` |
| `think.recorded` | `task_id` · `node_id` · `messages` · `tool_names` · `response_content` · `tokens_used` |
| `task.done` | `task_id` · `target` · `tokens_used` |
| `task.failed` | `task_id` · `target` · `error` |
| `run.completed` | `processed` · `succeeded` · `failed` |

A `TraceObserver` aggregates these into per-task `Trace` objects ([Pillar 4](./05-observability.md)).

## Persistence side-effect

Every task's outcome lands in mycelium under `tasks/{task_id}`:

```python
org.read("tasks/abc12345").value
# → {"id": ..., "description": ..., "target": ..., "priority": ..., "status": "done", "result": "...", "error": None}
```

Pair with `SqliteBackend` and you have task history across process restarts.

## Direct messaging — inbox reaches the LLM

Agents receive messages via `Postbox` (see [`postbox.py`](../../ormica/postbox.py)). The `_drain_inbox()` step at the top of every `act` variant ensures those messages are never silently ignored:

```
You have 2 unread messages:

From: alice  |  Subject: pricing
Please send me the current pricing table.

From: manager  |  Subject: priority
Treat the enterprise account first.

---

[your original task prompt]
```

Messages are drained once per `act` call and marked read immediately — they won't repeat on verify retries or subsequent calls. The sender's name (not hex node id) is shown because `Agent.send()` stores `meta={"sender_name": node.name}` on every outbound message.

## HealingPolicy — self-healing runs

`org.run(heal=HealingPolicy(...))` wraps the sync runner with retry, circuit breaker, reroute, and respawn. When a node is respawned, its `meta` dict and registered tools are preserved — the new node gets the same configuration the original had.

See [`ormica/healing.py`](../../ormica/healing.py) for the full policy surface.

## Related

- [Pillar 3 — Governance](./04-governance.md) — Constitution enforcement happens inside `Agent.act`.
- [Pillar 4 — Observability](./05-observability.md) — every think call emits an event.
- [Async + Router](../guides/async-and-routing.md) — the parallelism story.
- [Brain](./03-brain.md) — what `brain.think` actually does.
- [Postbox](../../ormica/postbox.py) — direct agent-to-agent messaging.
