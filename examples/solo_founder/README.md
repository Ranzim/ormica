# Solo Founder — running a whole business with a colony

The core Ormica use case in one file. A founder plants a standard business
colony — ops, sales, marketing, finance — queues a week's work, drains it,
and uses **ambient learning** to let the colony discover which outreach agent
closes leads best over repeated runs.

```bash
python examples/solo_founder/run.py                    # offline, no key
python examples/solo_founder/run.py --rounds 5         # more outreach learning
python examples/solo_founder/run.py --brain claude     # real LLM
python examples/solo_founder/run.py --dashboard        # live 3D graph
```

## What it shows

**1. Planting a colony**

```python
org = Ormica("Acme", owner="Founder", memory_db="solo_founder.db")
org.plant("business")   # spawns ops, sales, marketing, finance
```

`memory_db` gives the colony persistent memory — learning and signals survive
restarts. Run the example twice and the router already knows which agent works.

**2. Delegating a week's work**

One call per task. The runtime routes each to the right department and runs
them. Failed tasks show up clearly; nothing silently disappears.

```python
org.task("Follow up with 5 warm leads", dept="sales", priority="high")
org.task("Reconcile last month's expenses", dept="finance")
result = org.run(brain=brain)
```

**3. Ambient learning — the colony discovers its best closer**

`dispatch` routes a task to the learned-best candidate, runs it, and
reinforces from the real outcome. Call it repeatedly and the colony converges
on whichever agent verifies and comes back cheap — no manual wiring.

```python
org.dispatch(
    "Convert warm lead at Contoso Inc.",
    kind="outreach",
    candidates=["closer", "nurture"],
    brain=brain,
)
```

Over rounds the pheromone trail on the better closer grows; the other's fades.
The colony develops an **emergent specialist** from outcomes, not from labels.

**4. Health and metrics at a glance**

```python
org.health()    # nodes, done, failed, pending, dead-letter
org.metrics()   # failure rate, tokens, cache hit-rate, …
```

## Sample output (offline)

```
colony : Acme  (5 nodes)
brain  : MockBrain

[running tasks …]

outreach preference (pheromone strength):
  closer     ████████████████████ 1.00
  nurture                         0.00
  → colony routes new outreach to: closer

--- results ---
  ✓ [high  ] operations   ok
  ✓ [high  ] sales        ok
  ✓ [normal] marketing    ok
  ✓ [normal] finance      ok

health:  nodes=7  done=4  failed=0  pending=0
```

## Persistence

The colony writes to `solo_founder.db` (SQLite). Delete it to start fresh.
Run multiple times to watch the outreach preference sharpen. The database
also stores the full Thought Trail for every task — inspect it with:

```bash
ormica trace <task_id> --config examples/solo_founder/ormica.yaml
```
