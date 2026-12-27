# Changelog

All notable changes to Ormica will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

Audit of Layers 0–7: every real bug found across the hook system, three runners,
and the postbox is fixed and test-covered. 1084 tests, all green.

### Fixed

#### Hook system (`arbor/tree.py`, `core.py`, `observe/`)

- **`_emit_prune()` missing `removed_ids`** — `NODE_PRUNED` now carries
  `removed_ids=[n.id for n in node.walk()]` so dashboard and observer callbacks
  know which nodes left the tree, not just the root of the pruned subtree.
- **`load_tree()` missing `TREE_RESTORED` event** — after `tree.restore(snapshot)`
  the facade now emits `TREE_RESTORED` (new event constant in `ormica.observe`)
  with `n_nodes` and `root` payload. Dashboards and observers can subscribe and
  re-read the tree instead of holding stale state.
- **Silent hook errors** — bare `pass` in `on_spawn` / `on_prune` exception
  handlers is replaced with `logging.warning`, so a buggy hook surfaces a
  traceback-free one-liner to the application log instead of vanishing silently.

#### Runners (`runtime.py`)

- **Dep outside DAG queue silently skipped** — `AsyncDagRunner.run()` now
  validates every task's `depends_on` entries before building the internal
  graph. If a dependency is not in the current run's queue and is not `done`,
  a `ValueError` is raised immediately with the dep id and its current status,
  instead of silently treating it as satisfied.
- **`"blocked"` vs `"failed"` status** — downstream tasks that never ran because
  a prerequisite failed now get `status="blocked"` and
  `error="blocked: prerequisite <id> failed"`, distinct from `"failed"` (task
  ran and raised). `RunResult._tally()` counts `"blocked"` as failed in the
  summary. `resume(retry_failed=True)` resets `"blocked"` alongside `"failed"`.
- **Respawn loses `meta` and tools** — `HealingPolicy` respawn in both
  `TaskRunner` and `AsyncTaskRunner` now captures `node.meta` and
  `org.tools_for(node)` before pruning, then restores them on the new node via
  `new_node.meta.update(old_meta)` and `org.give_tools(new_node, old_tools)`.
  Previously a respawned node silently shed all configuration.
- **Node state race with concurrent tasks** — `AsyncTaskRunner` tracks a
  `_node_active: dict[str, int]` counter per node. When a task finishes but
  other tasks are still running on the same node, the node's state is kept
  `WORKING` instead of being flipped to `DONE` prematurely.
- **Budget exhaustion race** — the pre-task budget check in `AsyncTaskRunner`
  is now serialized under `_budget_lock: asyncio.Lock`. Without the lock, N
  concurrent tasks could all see "not exhausted" simultaneously and all
  proceed, over-drawing the budget.

#### Postbox / agent inbox (`agent.py`, `postbox.py`)

- **Inbox messages never reached the LLM** — `act()`, `act_with_tools()`,
  and their async equivalents never read the agent's inbox before building the
  LLM prompt. Messages sent via `Agent.send()` or the `send_message` tool
  were permanently ignored by the receiver. Fixed by adding `_drain_inbox()`
  to `_AgentBase`: called once at the top of each act variant, it fetches
  unread messages (marking them read immediately so they don't repeat on
  verify retries) and prepends them as a formatted block to the string prompt.
- **Sender shown as UUID** — `Agent.send()` and `MessageToolBuilder.__call__()`
  now store `meta={"sender_name": node.name}` on every outbound message.
  `_drain_inbox()` reads `meta["sender_name"]` so the receiver sees `"alice"`,
  not a hex node id.

#### Canopy (`canopy/governor.py`)

- **`BudgetGovernor.headroom(parent)`** — new method returns how many more agents
  the governor will approve right now (smallest headroom across `max_agents`,
  `max_spawns`, and token budget). Use it before a batch spawn to avoid a
  half-planted colony: check `gov.headroom(parent) >= len(batch)` before
  iterating, rather than discovering mid-loop that the limit was hit.
- **`max_agents=0` documented and tested** — treated as "deny everything" (the
  root already occupies one slot). Previously undocumented edge case.
- **Module docstring expanded** — root-counting semantics, `max_agents=0`,
  restart counter-reset, and batch-spawn half-planted-colony risks are all
  explicitly documented.

#### Cortex (`cortex/rule.py`, `cortex/constitution.py`, `cortex/grounding.py`)

- **`Rule` validates `stage` and `severity` on construction** — a typo like
  `stage="verifiy"` or `severity="Hard"` now raises a clear `ValueError`
  immediately instead of silently creating a rule that never fires.
- **`Constitution.enforce()` includes soft violations in `RuleViolation`** —
  previously, when a hard rule failed, any co-occurring soft violations were
  silently discarded. The raised `RuleViolation` now carries all violations so
  callers have the full picture.
- **`Constitution.for_stage()` validates the stage name** — unknown stage strings
  raise `ValueError` instead of returning an empty list that looks like "no rules".
- **`grounded()` wraps bare booleans in `CheckResult`** — a predicate returning
  plain `False` previously gave the LLM "check returned False" with no context.
  It now returns `CheckResult(False, "grounded check '<name>' failed")` so the
  retry feedback names the specific check that failed.
- **`strip_fence()` exported** — the markdown code-fence stripper used internally
  by `sandbox_oracle` and `artifact_oracle` is now a public helper in
  `ormica.cortex`. Useful in custom oracles where the LLM wraps its output in a
  code block even when not asked to.
- **`artifact_oracle` strips fences before parsing** — previously
  `artifact_type.parse(text)` would fail on fenced JSON (a common LLM habit);
  it now calls `strip_fence(text)` first.

#### CLI (`cli/main.py`)

- **`ormica run` surfaces `ValueError` from runners** — a DAG dep validation
  error (outside-queue non-done dependency) previously escaped as an unhandled
  exception. It now prints `error: <message>` to stderr and exits with code 1.

### Docs

- `docs/architecture/01-hierarchy.md` — events table, hook safety, `removed_ids`
- `docs/architecture/05-observability.md` — `NODE_SPAWNED`, `NODE_PRUNED`,
  `TREE_RESTORED`, `MESSAGE_SENT` in canonical events table; hook safety section
- `docs/architecture/07-runtime.md` — `act()` sequence updated, Task status table
  extended, AsyncTaskRunner safety guarantees, AsyncDagRunner section, inbox
  format, HealingPolicy respawn note
- `docs/guides/async-and-routing.md` — DAG-aware parallel execution section
- `docs/guides/dag-execution.md` — `"blocked"` vs `"failed"` corrected, dep
  validation guarantee documented
- `docs/guides/durable-runs.md` — `blocked` reset by `resume()`, tree
  persistence section, stale caveat removed
- `docs/guides/messaging.md` — inbox-reaches-prompt section, `sender_name` meta
- `docs/guides/persistence.md` — `mailbox/*` and `arbor/tree` in persisted table
- `docs/guides/planning.md` — parallel dep scheduling note updated to point at
  `arun_dag`

### Test coverage

- **1084 tests**, up from 1071 before this audit cycle.
- New / expanded: `test_observe.py`, `test_dag_runner.py`, `test_postbox.py`,
  `test_governor.py`, `test_grounding.py`, `test_cortex.py`, `test_ormica.py`,
  `test_async_runtime.py`, `test_cli.py`, `test_runtime.py`,
  `test_file_backend.py`, `test_sqlite_backend.py`.

## [0.12.0] — 2026-12-24

Any brain, one call. Cross-brain tool-calling is now a verified guarantee.

### Added

- **`make_brain()`** — one call to get a Brain by name or from the environment.
  `make_brain("groq:llama-3.3-70b-versatile")`, `make_brain("openai", model=...)`,
  or `make_brain()` to auto-detect a provider from whatever API key is set
  (falling back to the offline `MockBrain` with a warning). Removes the last
  friction in switching models. Exported from both `ormica.brain` and the
  top-level `ormica` namespace.
- **Cross-brain tool-calling conformance suite** — one shared contract that every
  adapter (Claude, OpenAI, Gemini, and the OpenAI-compatible universal adapter)
  must pass: protocol conformance, text round-trip, tool encode, and tool-call
  parsing. Makes "any brain works, tool calling included" a verified,
  regression-proof guarantee rather than a hope.

### Fixed

- **`GPTBrain` docstring** wrongly claimed "no function calling" — it has
  supported `tools=` and tool-call parsing all along, alongside the Claude,
  Gemini, and universal adapters. Corrected the docstring.
- **Subprocess tests** (`test_benchmarks_smoke`, `test_example_distributed_colony`)
  failed on editable installs because child processes did not inherit `PYTHONPATH`.
  Both tests now inject `PYTHONPATH=<project_root>` into the subprocess environment.

## [0.11.1] — 2026-09-23

Ambient learning: the flywheel turns on its own.

### Added

- **`org.dispatch(description, kind=, candidates=, brain=)`** — ambient learning
  in one call. It routes a task to the learned-best candidate for its kind, runs
  it, and reinforces from the real outcome (verified and cheap wins). Call it
  repeatedly and the colony gets better at your work with no manual router
  wiring. `org.learner` exposes the persistent learner. Domain-blind: `kind` and
  `candidates` are yours to define.
- **Dashboard learning view** (`/learning`) — shows, per task kind, which agent
  the colony now prefers and how strong the preference is. The emergent
  specialists, made visible.

## [0.11.0] — 2026-09-23

The learning release: a colony that gets better over runs, evolves its strategy,
speaks MCP both ways, exposes real metrics, and comes with a sleek dark
dashboard. Everything is additive.

### Added

- **Ops metrics.** Always-on `MetricsObserver`; `org.metrics()` returns failure
  rate, verify-retry rate, spawns/prunes, memory writes, messages, tokens, and
  cache hit-rate (pass a `CachingBrain`). Surfaced on the dashboard overview.
- **Sleek dark dashboard + CLI polish.** The server pages get a modern dark
  theme matching the live 3D graph; the graph now visualizes `task.dead`
  (dead-lettered) events; and the CLI colorizes `doctor`, `health`, and run
  output (TTY-gated, so pipes stay clean). New `ormica mcp` command serves a
  colony over MCP.
- **Stigmergic learning — a colony that gets better the more it runs.** Pheromone
  already decays; this closes the other half of the loop. `StigmergicRouter`
  (via `org.stigmergic_router()`) learns which agent handles a *kind* of task
  best from the outcomes you feed back: `select(kind, candidates)` samples a
  candidate weighted by learned pheromone (with exploration), and
  `reinforce(kind, choice, reward)` rewards what worked. `route_reward(task)`
  scores a finished task 0 unless it verified, and higher the cheaper it was, so
  the objective is *correct and cheap*. Over runs the colony converges on the
  best route and develops **emergent specialists**; with a persistent backend
  the learning survives restarts; and because trails decay, stale advice fades.
  This is Ant Colony Optimization applied to agent workflows. See
  `examples/learning` for a colony that discovers its own specialist.
- **Learn the whole strategy, not just routing.** The same `StigmergicRouter`
  learns over any `(kind, candidates)` pair, so it also learns which **tool** and
  which **decomposition** works best for a kind of task. See
  `examples/learning_strategy`.
- **Evolutionary Forest.** Treat each colony's `Preferences` as a genome, score
  it, keep the best, and breed the next generation by crossover and mutation.
  `evolve(evaluate, generations=, population=)` returns the winning strategy and
  the per-generation history. Self-evolving strategy search over the objective
  space.
- **MCP bridge, both directions.** Consume any MCP server as Ormica tools
  (`ormica.mcp.MCPClient(...).as_tools()`), and expose a colony *as* an MCP
  server (`python -m ormica.mcp`, or `ormica.mcp.serve_stdio(org, brain)`) so any
  MCP client — including Claude — can hand a whole colony a goal. Minimal stdlib
  JSON-RPC over stdio, no new dependencies.

### Changed

- **`StigmergicRouter` is robust by default.** An exploration floor (`epsilon`)
  and an MMAS-style trail ceiling (`max_strength`), plus softer default
  temperature, stop it from locking onto whatever it tried first. It keeps
  exploring so the best option can win.

### Docs

- New guides: stigmergic learning, the Evolutionary Forest, and the MCP bridge.
  An `examples/README.md` now maps all the examples.

## [0.10.1] — 2026-09-22

A reliability point release: ship the distributed SQLite fix, close two
resilience gaps the benchmark surfaced, and add the benchmark harness.

### Added

- **Async self-healing** — `HealingPolicy` now works in `arun()` too
  (`org.arun(brain=…, heal=…)`): failures retry across concurrent passes, with
  the same circuit breaker, dead-letter, and prune/respawn/re-route as the sync
  runner. Previously self-healing was sync-only.
- **Benchmark harness** (`benchmarks/bench.py`) — offline, deterministic
  measurements of throughput (sync + async runners), `CachingBrain` hit-rate and
  savings, distributed worker scaling over shared SQLite, and colony memory
  footprint, with a `--latency-ms` flag to simulate a real model (free,
  reproducible). Indicative numbers in `benchmarks/README.md`.

### Fixed

- **SQLite concurrent-open crash** — a distributed-worker startup storm could
  hit `database is locked` while setting `PRAGMA journal_mode=WAL` (busy_timeout
  doesn't cover the journal-mode switch). Init now retries briefly, so many
  processes opening the same shared DB at once succeed. Surfaced by the new
  distributed benchmark; guarded by a regression test.
- **Silent `max_tasks` truncation** — `run()` / `arun()` default to
  `max_tasks=100`; queueing more than that quietly dropped the rest. It now
  emits a `UserWarning` telling you how many were skipped and to raise
  `max_tasks`.

## [0.10.0] — 2026-09-22

Easier, faster, safer, self-healing. This release is about the engine *around*
the model: one-call ergonomics, an objective you can steer, resilience that
repairs itself, real speed/cost + security wins, and a CLI that reaches every
capability — plus a clean, user-first README. Everything is additive.

### Added

- **CLI: every major capability is now reachable from the shell.** New commands
  close the last access gaps — `ormica resume` (re-run whatever didn't finish,
  `--retry-failed`), `ormica worker --id …` (join a shared colony as a
  distributed worker: `--lease-ttl` / `--idle-rounds` / `--poll` /
  `--no-heartbeat`), and `ormica plan "<goal>"` (decompose + preview without
  running). `ormica run` gains `--preference {balanced,cost,quality,speed}` and
  `--heal` (self-healing, sync runs).
- **Secret redaction (security).** Credential-shaped strings (OpenAI / Anthropic
  / Google keys, AWS, GitHub, Slack tokens, `Bearer` headers) are now masked
  before a Thought Trail is persisted, so a pasted key in a prompt can't leak
  into `traces/`. `redact()` / `redact_deep()` are exported for use anywhere;
  the `TraceObserver` applies them automatically on persist.
- **Run report (speed / cost visibility).** `RunResult` now carries
  `tokens_used` (summed across tasks) and `seconds` (wall-clock), with a
  `.summary()` one-liner; each `Task` records its own `tokens_used`. Pairs with
  `CachingBrain` to *show* the savings.
- **`CachingBrain` — memoize identical LLM calls (speed + cost).** Wrap any brain
  so a prompt it has already seen returns the stored `Response` — no second API
  call, no second bill. A big win where colonies repeat themselves (Forest
  voting, delegation, resumed runs). In-process LRU (`maxsize`), keyed on full
  prompt + system + model, exposes `hits` / `misses`; tool-use turns bypass the
  cache (they depend on live state).
- **Quick CLI commands for fast onboarding** — no config file needed:
  `ormica ask "<prompt>"` (one governed turn → answer), `ormica solve "<goal>"`
  (recursive delegation), both with `--brain`, `--model`, and `--preference`
  (balanced/cost/quality/speed); `ormica doctor` (environment check — provider
  SDKs, API-key **presence only, values never printed**, sandbox availability);
  `ormica version`; and `ormica health` (task states, dead-letter, node count).
- **Self-healing runs (`HealingPolicy`).** `org.run(heal=HealingPolicy(...))`
  makes a run repair itself: a failed task **retries with backoff**; a target
  that fails `circuit_threshold` times in a row trips a **circuit breaker** for a
  cooldown; while open the colony **re-routes** the work to the root and/or
  **prunes + respawns** the failing node (emergent self-repair via the same
  primitives growth uses); a task that exhausts its retries is parked in
  `org.dead_letter` and announced as `task.dead`. Presets `resilient()` /
  `off()` / `from_preferences()` (quality heals harder). New `org.health()`
  snapshot (task states, dead-letter, node count). Off by default — existing
  runs are unchanged.
- **Preferences — self-organization toward an objective.** Declare *what you
  want* and let the colony bias its emergent behaviour to match, without
  touching agent code. `Preferences(cost=, quality=, speed=)` (three 0–1 dials)
  with presets `balanced()` / `cost_saver()` / `quality_first()` / `fastest()`
  derives the knobs the engine consumes — decomposition **depth** & **fan-out**,
  **verify retries**, retry budget, and **concurrency** (quality decomposes
  deeper and verifies harder; cost trims; speed widens). `Ormica(preferences=…)`
  wires it: `solve()` takes its depth/fan-out and `ask()` its verify attempts
  from the objective unless you override per call.
- **Ergonomic agent helpers** — stop hand-wiring agents. `Ormica.agent(node,
  brain=…)` builds an `Agent` already wired to the colony's memory, signals,
  constitution, budget, and event bus (no more forgetting `agent.events = …`);
  any of those can be overridden per call. `Ormica.ask("prompt", brain=…)` is
  the one-call entry point — a single governed turn on a node (root by default)
  that auto-includes the node's declared tools and returns the text answer.
  `solve()` and the examples now use these instead of constructing agents by hand.

### Docs

- **Architect example** — `examples/architect`: a colony of specialist agents
  (services / data / infra), driven by a real LLM (Gemini), whose lead
  synthesises their notes into a **schema-checked, grounded** `architecture`
  artifact (components, connections, data stores, risks). Shows the engine on a
  genuinely hard real-world task — multi-agent breadth + typed/verified output —
  with a `RetryingBrain` wrap so free-tier rate limits (429s) back off instead
  of crashing. Runs offline with a MockBrain (deterministic; 2 smoke tests) and
  saves a structured spec you can render as a diagram (e.g. Figma/Mermaid).

## [0.9.0] — 2026-09-22

The colony, made legible and beautiful. The live 3D graph becomes a deep,
readable "universe" view, and two new runnable examples land the Forest and the
live swarm. Additive; no API changes.

### Added

- **Live graph: a universe you can read.** The `/graph` view now renders each
  node as a tiny crawling **ant** whose **abdomen swells with its task load**
  (energy/tokens), on a rotating **parallax starfield** with soft additive glow
  halos (brighter for the queen and hard-working ants), richer nebula depth, and
  a cinematic vignette. End-states now read differently, grounded in the
  concepts: **burn** (culled/failed branch → fiery embers), **retire** (an ant
  that delivered its harvest → gold motes) and **evaporate** (pheromone fading on
  its half-life → cool motes), plus a **gold bloom** when a harvest lands. A
  legend teaches the visual language.
- **`examples/live_swarm`** — a self-growing colony that drives every graph
  concept at once (spawn, delegate to uneven task-complexity-driven depths,
  forage, pheromone, harvest, message, verify retry, cascading branch burn).

### Docs

- **Forest example + guide** — `examples/forest_vote` runs an unreliable analyst
  across many independent colonies and shows the majority vote land on the right
  answer despite individual trees being wrong; paired with
  `docs/guides/forest-voting.md` and a deterministic smoke test.

## [0.8.0] — 2026-09-21

Grow like a forest: robustness by consensus. Many independent colonies now solve
one goal in parallel and reconcile their answers by voting — emergence at the
population level. Everything is additive; single-colony runs are unchanged.

### Added

- **The Forest** — many independent colonies solve one goal, and their answers
  are reconciled by **voting**, not by any tree being authoritative — robustness
  emergent at the population level (ensemble / self-consistency). `Forest(build,
  size=)` grows a fresh colony per tree; `solve()` / `asolve()` (concurrent) run
  the goal and return a `ForestResult(answer, agreement, consensus, votes)`.
  Pluggable `attempt` (default: root agent answers directly; swap in `org.solve`,
  a task run, tools) and `reconcile` (`majority_vote` with `key=` / `threshold=`,
  or `unanimous`). Composes with grounding — each colony can verify before the
  Forest votes on already-checked answers.

### Docs

- **Distributed colony example + guide** — `examples/distributed_colony` runs
  many worker processes against one shared SQLite colony (no dispatcher, jobs
  split with no double execution), with a matching
  `docs/guides/distributed-execution.md` and a subprocess smoke test.
- **README refresh** — the roadmap now reflects reality through v0.7 (v0.4–v0.7
  marked shipped), and the "New in v0.3" hero is now a "beyond the four pillars"
  capability table covering delegation, grounding, typed artifacts, persistence,
  and distributed execution.

## [0.7.0] — 2026-09-20

Distributed colonies: one colony now runs across many worker processes with no
central dispatcher — workers coordinate through the shared substrate, the same
stigmergic principle behind signals, applied to compute. Everything is additive;
single-process runs are unchanged.

### Added

- **Distributed execution** — run one colony across many worker processes with
  no central dispatcher. Workers share a durable, claimable mycelium and
  coordinate stigmergically: each atomically **leases** a runnable task
  (dependencies satisfied), runs it, and checkpoints the result, so no two
  workers run the same task. `Ormica.run_worker(brain=, worker_id=)` /
  `DistributedWorker`. Crash-safe via lease TTLs — a dead worker's task is
  reclaimed once its lease expires. New `ClaimableBackend` protocol with atomic
  `claim` / `release` on `InMemoryBackend` (in-process, lock-based) and
  `SqliteBackend` (cross-process, transactional). Task output contracts now
  survive the store too: `ArtifactType.to_record` / `from_record` and a
  persisted `Task.produces`, so a worker validates typed output on tasks it
  reloaded from the shared queue. Workers skip tasks blocked behind a failed
  prerequisite (transitively, matching the DAG runner), and a background
  **heartbeat** renews a running task's lease so long tasks aren't reclaimed
  mid-flight (`run_worker(heartbeat=…)`).

## [0.6.0] — 2026-09-20

Durable, typed colonies: the emergent structure now survives a restart, and
results can be schema-checked artifacts that flow between agents instead of
free text. Everything is additive; existing APIs are unchanged.

### Added

- **Typed artifacts** — schema-checked structured results, so one agent's output
  can be another's input without fragile re-parsing. `ArtifactType(name, fields)`
  declares a shape with plain Python types (nesting, `required=`, `allow_extra=`
  supported, no pydantic dependency); `.parse()` extracts JSON from a chatty /
  fenced reply, validates, and returns an `Artifact(kind, data, meta)` that
  serializes (`to_record` / `from_record`) like tasks and nodes. Integrates with
  grounding: `cortex.artifact_oracle(type)` makes a verify-stage oracle that
  feeds the exact validation problems back to the model on retry, so malformed
  structured output self-corrects.
- **Typed results flow between tasks** — declare a task's output contract with
  `org.task(..., produces=ArtifactType)`: the runner validates the answer into
  `task.artifact` (a parse failure fails the task; pair with
  `grounded(artifact_oracle(T))` for auto-retry), the artifact persists in the
  `tasks/{id}` record, and DAG dependents receive the upstream artifact as
  labeled JSON instead of re-parsing prose. Untyped tasks are unchanged — text
  still flows as before.
- **Persistent agent tree** — checkpoint and restore the colony's emergent
  structure. `Ormica.save_tree()` serializes every node's identity, lineage,
  state, and JSON-safe `meta` to one atomic mycelium record (`arbor/tree`);
  `Ormica.load_tree()` rebuilds `self.tree` in place in a fresh process,
  keeping the live policy and observation hooks. Backed by `Node.to_record` /
  `Node.from_record` and `Tree.snapshot` / `Tree.restore`. Policy, per-node
  rules, and observers are runtime wiring, re-supplied on rebuild rather than
  persisted. With a durable backend (sqlite/file), a colony survives a restart
  with its structure intact — the prerequisite for distributed execution.

## [0.5.0] — 2026-09-20

Grounding, recall, and native async: agents can now check their answers against
the real world, pull relevant memory in automatically, and run async tools
without blocking. Everything is additive; existing APIs are unchanged.

### Added

- **Grounding framework (`cortex`)** — verify a response against a real oracle,
  not the model's say-so. `grounded(oracle)` turns any
  `callable(answer, ctx) -> CheckResult | bool` into a verify-stage rule; the
  oracle's reason is fed back on retry. Two batteries ship: `sandbox_oracle`
  (run the answer's Python and check stdout via `expected=` / `checker=`, with
  markdown-fence extraction and clean error/timeout reporting) and
  `judge_oracle` (LLM-as-judge against a rubric). New `CheckResult(ok, reason,
  score)` dataclass; `Rule.evaluate` accepts a `CheckResult` or a bool.
- **Auto-RAG (`Agent(auto_recall=k)`)** — an agent automatically recalls the *k*
  most relevant memories for the incoming prompt and prepends them to the system
  context, so semantic memory feeds reasoning without a manual `recall_relevant`
  call. Configurable per node via `node.meta["auto_recall"]`.
- **Native async tools** — `act_with_tools` awaits coroutine tools directly and
  offloads sync tools to a thread (`asyncio.to_thread`) via `_run_tool_async`,
  so slow I/O tools no longer block the event loop. The sync tool path guards
  against being handed an async tool.

## [0.4.0] — 2026-09-20

Engine hardening: make the colony self-organizing at runtime, survive real LLMs,
and verify what tool-using agents actually do.

### Added

- **Recursive delegation** — an agent facing a task too big spawns sub-agents to
  handle pieces, and those sub-agents can delegate further, recursively, until
  the depth cap. `DelegationBuilder` + the `delegate` tool + `Ormica.solve()`.
  Bounded by depth, fan-out (`max_subtasks`), and the colony's own spawn policy /
  `BudgetGovernor` — planner + spawn + run unified into one recursive primitive.
- **`RetryingBrain` / `AsyncRetryingBrain`** — wrap any brain with bounded
  exponential backoff + jitter on transient API errors (rate limits, 5xx,
  timeouts); non-transient errors (auth, 400) re-raise immediately. Provider-
  agnostic (`default_is_transient`).

### Fixed

- **Verify/grounding now runs in `act_with_tools`** — the verify-retry loop
  previously ran only in `act()`, so tool-using agents (the main real-work path)
  skipped verification. The tool loop's final response is now verified, with
  feedback-and-retry up to `max_verify_attempts`.

### Changed

- CI: bumped GitHub Actions (checkout, setup-python, artifacts, codeql,
  scorecard, gh-release, pypi-publish).

## [0.3.0] — 2026-09-15

The complex-task release: the engine gains the pieces needed to plan, coordinate,
execute, verify, and observe genuinely hard multi-agent work — plus a live 3D
dashboard to watch it happen. Everything is additive; existing APIs are unchanged.

### Added

- **Semantic memory** — relevance recall on top of the mycelium storage seam.
  `SearchableBackend` (`Backend` + `search`) with `Match` results; `Embedder`
  protocol; `HashingEmbedder` (zero-dep default) and `SentenceTransformerEmbedder`
  (behind the `[memory]` extra); `InMemorySemanticBackend` and a persistent
  `ChromaBackend`; `Mycelium.search` / `Scope.search` / `Agent.recall_relevant`.
- **Verify stage (`cortex`)** — a corrective counterpart to `post`: a `verify`
  rule checks the response and, on hard failure, re-prompts with the reason and
  retries up to `max_verify_attempts`, then raises `VerificationFailed`.
  Factories `must_match` / `must_contain` / `must_be_json` and the `verifier()`
  escape hatch (domain checks, LLM-as-judge, sandbox grounding). Emits
  `verify.retry` / `verify.failed`.
- **Planner** — `Planner`/`AsyncPlanner` decompose a goal into a dependency-aware
  `Plan` of subtasks (structured JSON, cycle detection, bounded recursion,
  routing). `Ormica.plan()` / `enqueue_plan()`.
- **Parallel DAG execution** — `Task.depends_on` + `AsyncDagRunner`: runs the
  plan's graph with max safe parallelism, skips downstream of failures, and
  passes each prerequisite's result into the dependent's prompt.
  `Ormica.arun_dag()`.
- **Direct messaging (`postbox`)** — addressed agent-to-agent messages over the
  mycelium: `Postbox`, `Message`, agent/facade shortcuts, and an LLM-facing
  `send_message` tool (bounded recipients, rate limit) with colony-YAML support.
- **Durable, resumable runs** — the task queue is checkpointed to mycelium;
  `Ormica.load_tasks()` / `Ormica.resume()` re-run whatever didn't finish.
- **Spawn-time budget/cost governor** — `canopy.BudgetGovernor` (a `SpawnPolicy`)
  caps `max_agents` / `max_spawns` / shared `TokenBudget`. `Ormica(budget=…,
  spawn_governor=…)`.
- **Sandboxed tool execution** — `Sandbox` runs code/argv in a subprocess with a
  timeout, POSIX resource limits, isolated cwd, minimal env, and no shell;
  `python_tool()` / `command_tool()`.
- **Human-in-the-loop action gates** — `approval.require_approval()` wraps a
  tool so a human approves high-risk calls (fail-closed; optional `when`
  predicate); `Console`/`Callback` approvers.
- **Per-node custom tools** — `Ormica.give_tools()` hands arbitrary tools to a
  node's agent via the runner.
- **First-party GitHub integration** — `ormica.integrations.data.github` (five
  `@tool`s via the `gh` CLI, no new dependency).
- **Live 3D dashboard** — a dependency-free `/graph` view of the running colony
  (force-directed 3D, ant-colony naming, filters, click-to-reveal, live log),
  fed by new activity events: `node.spawned` / `node.pruned` / `memory.write` /
  `memory.read`.
- **Flagship example** — `examples/compute_lab`: a colony whose answers are
  grounded by executing them in the sandbox and verified with retry.

### Fixed

- CI is deterministic again: pinned the ruff rule set (`[tool.ruff.lint]`)
  so a ruff version bump can't silently change what lint enforces.

## [0.2.0] — 2026-06-07

Cortex matures, the CLI gets a face, supply chain hardens. Every roadmap row for v0.2 plus the UX scaffolding to ship it credibly.

### Added — Cortex

- **Post-stage rule enforcement** (#24) — `Rule(stage="post")` was documented but dead in v0.1; `Agent.act` and `Agent.act_with_tools` (sync + async) now call `constitution.enforce(...stage="post")` after each successful `brain.think`, with `response` added to the context. For `act_with_tools`, post fires only on the final text response — never on intermediate tool-use turns. Hard violations raise `RuleViolation` and mark the node `FAILED`; the response never leaves the agent. Soft violations emit `RULE_SOFT_VIOLATION` with `stage="post"`, matching the pre-stage pattern.
- **Standard rule library** in `ormica.cortex.rules` (#25) — ten ready-made `Rule` factories covering the most common production needs:
  - Spawn: `max_depth(n)` · `block_role(role)` · `no_child_name(name)` · `unique_role_in_subtree(role)`
  - Pre: `max_tokens(n)` · `block_prompt_pattern(pattern)` · `min_task_description(n)`
  - Post: `banned_words(words)` · `max_response_tokens(n)` · `min_response_length(n)` · `require_json()`
- **Per-node rule overrides** (#26) — `Node.rules: list` field; rules cascade down the subtree, so a rule on a department applies to every descendant and a rule on root behaves like an org-wide Constitution. Per-node rules work without an org Constitution — `Ormica.__init__` installs an empty `ConstitutionPolicy` by default so spawn rules still cascade.
- **YAML Constitutions** (#27) — `ormica.cortex.loader.build_rule` / `build_constitution` translate declarative specs into `Rule` objects. New `constitution:` block in `ormica.yaml` and per-template `rules:` field in colony YAML. Unknown rule names raise a clear `ValueError` listing what's available. Registry of nameable factories: `ormica.cortex.loader.RULE_FACTORIES`.

### Added — CLI

- **`ormica rules`** (#28) — list the active Constitution (org-wide + per-node), each rule's stage, severity, and description.
- **`ormica signals`** (#28) — list stigma trails currently in shared memory, sorted by strength, with sources.
- **`ormica trace <task_id>`** (#28) — dump a stored Thought Trail for a task, with token counts and per-think-call message history. Backed by `org.trace_for()` which reads from `mycelium['traces/{id}']`.
- **Live event ticker on `ormica run`** (#29) — new `ConsoleObserver` subscribes by default. Prints one symbol-prefixed line per task start/done/failed and per soft rule fire as the colony works. `--quiet` suppresses; the final `processed=/succeeded=/failed=` summary always prints.
- **`cmd_run` persists Thought Trails** (#28) — auto-subscribes `TraceObserver(store=org.memory)` so `ormica trace` actually has data after a run.

### Added — Supply chain & infrastructure

- **OpenSSF Scorecard workflow** (#22) — weekly + on-push analysis, publishes to securityscorecards.dev, SARIF uploaded to GitHub Code Scanning.
- **CI hardening** (#18) — every third-party Action pinned to a full commit SHA with `# vX.Y.Z` comments; `ci.yml` gets `permissions: contents: read` and a `concurrency:` block that cancels superseded PR runs.
- **GitHub Private Vulnerability Reporting** is now the preferred channel; `SECURITY.md` restructured with email as fallback. Maintainer contact moved off personal Gmail to a project-scoped forwarder (#21).
- **README polish** (#23) — accurate test counts, dynamic CI / CodeQL / Scorecard badges, security callout near the top, roadmap reflects what's shipped.

### Changed

- `Rule` docstring lists the full context schema for each stage (spawn / pre / post) — was inferred from examples in v0.1.
- `writing-a-constitution.md` gains stage-by-stage table, "block disallowed response content" pattern, per-node rules section, YAML Constitutions section, and standard rule library section.
- `docs/concepts.md` (#30) — the "random forest" framing now reads as conceptual intuition; the single-tree-per-Ormica implementation is stated explicitly; a Forest abstraction is called out as roadmap territory.

### Fixed

- `Rule(stage="post")` no longer silently does nothing (#24).
- Spawn-stage Constitution rules now receive `role` and `task_text` in context (closes #5).
- Pre-stage rule context no longer collides Node.task string with the runtime Task object — split into `task_text` (string) and `task` (runtime `Task` or `None`) (closes #6).
- `ormica status` reports `tasks defined: N`, not the misleading `tasks queued: N` (closes #10).
- `tests/test_stigma.py::test_nodes_can_emit_via_their_id` no longer flakes on slow CI runners (#19).

### Test coverage

- **455 tests across 22 files**, all green in ~450ms.
- New test files: `test_cortex_rules.py`, `test_cortex_per_node_rules.py`, `test_cortex_loader.py`.

### Migration notes

- **`SpawnPolicy.allow` is widened.** Implementations must accept `*, role: str = "", task: str = ""` kwargs. Built-in `AllowAllPolicy`, `ConstitutionPolicy`, and canopy `Policy` already do; if you have a custom policy, add `**_` (one-liner) to absorb the new kwargs.
- **Pre-stage `ctx["task"]` semantics changed.** It was the `Node.task` string; it's now the runtime `Task` object (or `None` when an `Agent` is driven directly). The string lives under `ctx["task_text"]`. Code that wrote `ctx["task"].description` now works; code that read `ctx["task"]` expecting a string should switch to `ctx["task_text"]`.

## [0.1.1] — 2026-06-06

Brain layer pivot: 3 native adapters + 1 universal adapter + 5 helpers cover ~12 providers through one well-tested code path.

### Added

- **`UniversalBrain`** — one adapter for every OpenAI-compatible LLM endpoint. Configure with `base_url=` and `api_key=`. Covers OpenAI, Ollama (local), OpenRouter (300+ models), Groq, Together AI, DeepSeek, Mistral La Plateforme, Anyscale, Fireworks, vLLM, LM Studio, and any other OpenAI-compatible provider.
- **`GeminiBrain` / `AsyncGeminiBrain`** — native Google Gemini support behind `pip install ormica[gemini]`. Maps our `Message`/`ToolCall` types to Gemini's content blocks and function declarations.
- **Provider convenience constructors** in `ormica.brain.providers`: `ollama_brain()`, `openrouter_brain()`, `groq_brain()`, `together_brain()`, `deepseek_brain()` (plus `async_*` variants). One-liners over `UniversalBrain` with the right `base_url` baked in.
- **CLI provider shortcuts** under `--brain`: `mock` · `claude` · `openai` · `gemini` · `ollama` · `openrouter` · `groq` · `together` · `deepseek`. Each picks a sensible default model.
- **`docs/guides/llm-providers.md`** — single page documenting every recipe for every provider (15+ providers).
- **`[gemini]` extra** in `pyproject.toml` pulling `google-generativeai>=0.8`.
- **`[universal]` extra** as an alias for `[openai]` — semantic clarity for users picking the universal adapter.
- **Soft-violation events** (#4) — `Agent._enforce_constitution` now captures the soft list returned by `Constitution.enforce` and emits one `RULE_SOFT_VIOLATION` event per soft fire. Previously these fired invisibly.
- New tests: 17 for `UniversalBrain`, 22 for `GeminiBrain`, 8 for the provider helpers, 4 new CLI integration tests. Total suite **361 tests** (up from 310 in v0.1.0).

### Changed

- Architectural pivot: **the brain layer is 3 native adapters (Claude, Gemini, GPT) + 1 universal adapter (UniversalBrain) + 5 convenience helpers** — not one adapter per provider. Most providers have converged on OpenAI-compatible HTTP APIs, so one well-tested code path covers ~12 of them. Anthropic Claude and Google Gemini stay native because their wire formats are meaningfully different (content blocks, function declarations).
- `docs/architecture/03-brain.md` — adds the UniversalBrain section and a "native vs universal" guidance table.
- README install section — replaces `[ollama]` extra with `[universal]`, mentions all four primary install paths.

### Fixed

- `GeminiBrain` no longer passes the unsupported `system_instruction=` kwarg to the genai SDK (#3).
- `Ormica()` raises a clear `ValueError` when both `memory_db=` and `memory_path=` are set, instead of silently dropping `memory_path` (closes #8).
- `ormica run --brain openrouter` now honors `OPENROUTER_API_KEY` and falls back to `OPENAI_API_KEY` only as a last resort (closes #7).

---

## [0.1.0] — 2026-06-05

Initial public release. All four functional pillars + runtime + CLI working end-to-end.

### Added

#### Pillar 1 — Hierarchical Structure
- `arbor` — `Tree`, `Node`, `Branch`, `SpawnPolicy` protocol. Trees grow to N depth with a configurable cap.
- `canopy` — permission chain with `AUTO` / `CHAIN` / `ROOT` risk levels. Wraps as a `SpawnPolicy`.

#### Pillar 2 — Stigmergic Signaling
- `mycelium` — shared KV store with `Backend` protocol and three implementations:
  - `InMemoryBackend` (default, RAM only)
  - `FileBackend` (atomic JSON via write-to-`.tmp` + `os.replace`)
  - `SqliteBackend` (WAL journal mode, O(1) writes, async-safe)
- `stigma` — pheromone trails layered on top of mycelium. Exponential half-life decay, lazy evaluation, `evaporate` for cleanup.

#### Pillar 3 — Constitutional Governance
- `cortex` — `Rule`, `Constitution`, `Violation`, `RuleViolation`. Three stages (`pre`, `post`, `spawn`), two severities (`hard`, `soft`).
- `ConstitutionPolicy` — wraps a Constitution as a `SpawnPolicy`, composes with canopy.

#### Pillar 4 — Observability + Thought Trail
- `observe` — `Event`, `EventBus`, `Observer` protocol.
- Built-in observers: `LogObserver`, `CounterObserver`, `CollectObserver`.
- `TraceObserver` aggregates per-task reasoning into `Trace` / `TraceEntry`; optionally persists to mycelium under `traces/{id}`.
- `Ormica.trace_for(task_id)` queryable from in-memory or persistent storage.

#### Runtime
- `brain` — LLM seam with `Brain` / `AsyncBrain` protocols.
  - `MockBrain` / `AsyncMockBrain` (no SDK required, scripted replies + scripted tool calls).
  - `ClaudeBrain` / `AsyncClaudeBrain` (Anthropic SDK, behind `[claude]` extra).
  - `GPTBrain` / `AsyncGPTBrain` (OpenAI SDK, behind `[openai]` extra).
  - `Router` for per-node brain selection (`by_name` → `by_role` → `default`).
  - `TokenBudget` + `BudgetExhausted`.
  - `Tool` + `@tool` decorator with auto-schema from type hints; `act_with_tools` multi-turn loop with `max_iterations` cap.
- `Agent` / `AsyncAgent` — bridge Node + Brain + Memory + Signals + Constitution + observability.
- `Task` + `TaskRunner` + `AsyncTaskRunner`. Priority bands (`high` → `normal` → `low`) sequentially; same-band tasks fan out concurrently via `asyncio.Semaphore`.

#### Industries
- `colony` — `AgentTemplate` + `Colony` base classes, name-based registry.
- Bundled colonies: `business` (ops/sales/marketing/finance), `supply_chain` (procurement/warehouse/logistics/quality).
- `load_colony(path, register=True)` — declarative YAML colony loader.

#### Facade
- `Ormica` — single import wires everything. Accepts `constitution=`, `policy=`, `memory=` / `memory_path=` / `memory_db=`, `signals_half_life=`.
- Sugar methods: `org.task / run / arun / plant / add / spawn / find / prune / write / read / emit / sense / top_signals / scope / subscribe / trace_for`.

#### CLI
- `ormica init` — write starter `ormica.yaml`.
- `ormica run` — drain the queue (sync). `--async --concurrency N` for parallel.
- `ormica status` — show tree + queued tasks (no execution).
- `ormica colonies` — list registered colonies.
- `--brain {mock,claude,openai}` overrides config and picks matching default model.
- Industry field auto-detects path-like YAML colony files.

#### Documentation
- `docs/README.md` — onboarding map and table of contents.
- `docs/concepts.md` — Computational Stigmergy explained.
- `docs/getting-started.md` — 5-minute Python + CLI tour.
- `docs/architecture/` — 9 pages (overview + 4 pillars + brain + colony + runtime + facade).
- `docs/guides/` — 6 task-focused how-tos (writing colonies, tools, constitutions, traces, persistence, async).
- `docs/reference/` — CLI commands + `ormica.yaml` schema.
- README rewritten as an "Autonomous Coordination Engine" pitch with mermaid diagrams (hero colony, pillar map, permission sequence, signal field, state machine).
- `CONTRIBUTING.md` revised as a where-to-put-what matrix.
- This `CHANGELOG.md`, plus `CODE_OF_CONDUCT.md` and `SECURITY.md`.

### Test coverage
- **310 tests across 18 files**, all green in ~370ms.
- Provider SDKs are not required for CI — adapters use injected fake clients.

### Naming convention finalized
- LLM seam is `brain` (was `cortex` in early drafts).
- `cortex` is reserved for governance — the colony's law. Brain *generates*; cortex *constrains*.

---

[Unreleased]: https://github.com/Ranzim/ormica/compare/v0.12.0...HEAD
[0.11.1]: https://github.com/Ranzim/ormica/releases/tag/v0.11.1
[0.11.0]: https://github.com/Ranzim/ormica/releases/tag/v0.11.0
[0.10.1]: https://github.com/Ranzim/ormica/releases/tag/v0.10.1
[0.10.0]: https://github.com/Ranzim/ormica/releases/tag/v0.10.0
[0.9.0]: https://github.com/Ranzim/ormica/releases/tag/v0.9.0
[0.8.0]: https://github.com/Ranzim/ormica/releases/tag/v0.8.0
[0.7.0]: https://github.com/Ranzim/ormica/releases/tag/v0.7.0
[0.6.0]: https://github.com/Ranzim/ormica/releases/tag/v0.6.0
[0.5.0]: https://github.com/Ranzim/ormica/releases/tag/v0.5.0
[0.4.0]: https://github.com/Ranzim/ormica/releases/tag/v0.4.0
[0.3.0]: https://github.com/Ranzim/ormica/releases/tag/v0.3.0
[0.2.0]: https://github.com/Ranzim/ormica/releases/tag/v0.2.0
[0.1.1]: https://github.com/Ranzim/ormica/releases/tag/v0.1.1
[0.1.0]: https://github.com/Ranzim/ormica/releases/tag/v0.1.0
