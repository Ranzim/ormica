# Supply Chain Colony — full order cycle with self-healing

A colony of four departments processes one complete order end-to-end:

```
procurement  →  warehouse  →  quality  →  logistics
```

Each department writes its output to shared memory so the next can read it —
the same hand-off that happens across real supply-chain functions, but
emergent rather than hard-coded. One flag (`--flaky`) simulates a supplier
delivery failure; the `HealingPolicy` retries it automatically and the order
ships anyway.

```bash
python examples/supply_chain/run.py                    # offline, no key
python examples/supply_chain/run.py --flaky            # watch self-healing
python examples/supply_chain/run.py --brain gemini     # real LLM
python examples/supply_chain/run.py --order ORD-2025-007
```

## What it shows

**1. The supply_chain colony**

```python
org = Ormica("Global Widgets Co.", owner="COO", memory_db="supply_chain.db")
org.plant("supply_chain")   # procurement, warehouse, logistics, quality
```

**2. Shared memory as the coordination layer**

Agents write findings to `org.memory` — the same `mycelium` every node
shares. The next department reads what the previous one left. No explicit
message passing; coordination emerges from the environment.

**3. Self-healing with HealingPolicy**

```python
heal = HealingPolicy(max_retries=2, backoff=0.0, circuit_threshold=3)
result = org.run(brain=brain, heal=heal)
```

A flaky procurement task fails on first attempt. `HealingPolicy` retries it
with backoff; if it keeps failing the circuit breaker trips and the work
re-routes to root. Tasks that exhaust all retries land in `org.dead_letter`.

## Sample output (--flaky mode)

```
colony : Global Widgets Co.  (5 nodes)
brain  : MockBrain
mode   : flaky delivery enabled — self-healing will retry

» task … started  (target=procurement)
✗ task … failed   retrying (1/2)…
✓ task … done     (tokens=16)
✓ task … done     (target=warehouse)
✓ task … done     (target=quality)
✓ task … done     (target=logistics)

--- order results ---
  ✓ procurement   [high  ]  …
  ✓ warehouse     [high  ]  …
  ✓ quality       [normal]  …
  ✓ logistics     [normal]  …

processed=4  succeeded=4  failed=0
```

## Persistence

State is written to `supply_chain.db` (SQLite). Delete it to start fresh.
Pheromone trails (which dept handled what, how well) accumulate over runs and
bias routing toward what has worked — the colony learns your supply chain.
