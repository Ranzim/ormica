# Colony YAML files — drop-in vertical templates

Ready-made colonies for five common business types. Each file defines an
agent tree with roles, tasks, and Constitution rules already tuned for
the domain. Drop one in and start running tasks — no agent code to write.

## Colonies

| File | What it is |
|---|---|
| [`agency.yaml`](./agency.yaml) | Creative / marketing agency — accounts, creative, strategy, production, finance. ~15-50 person shop. |
| [`creator-studio.yaml`](./creator-studio.yaml) | Solo or small-team content creator — short-form, long-form, brand deals, community, finance, shoot ops. Nested tree with per-node rules. |
| [`ecommerce-store.yaml`](./ecommerce-store.yaml) | DTC ecommerce — merchandising, marketing, ops, customer experience, finance. FTC-safe banned words on all marketing nodes. |
| [`restaurant-group.yaml`](./restaurant-group.yaml) | Multi-location restaurant operator — regional ops, kitchen, FOH, marketing, finance, HR. Food-safety rules cascade to kitchen subnodes. |
| [`saas-startup.yaml`](./saas-startup.yaml) | B2B SaaS at seed / Series-A — product, engineering, growth, CS, finance, people. Credential-leak guard on all engineering nodes. |

## How to use them

**From the CLI** — point `industry` at the YAML file in `ormica.yaml`:

```yaml
name: My Agency
industry: ./examples/colonies/agency.yaml
brain:
  type: claude
tasks:
  - description: "Draft a campaign brief for the Nike account"
    dept: creative
    priority: high
```

```bash
ormica run
```

**From Python** — load and register the colony, then plant it:

```python
from ormica import Ormica, make_brain
from ormica.colony import load_colony

load_colony("examples/colonies/agency.yaml", register=True)

org = Ormica("My Agency", memory_db="agency.db")
org.plant("agency")                       # spawns the full tree

org.task("Draft a campaign brief for Nike", dept="creative", priority="high")
org.task("Chase the overdue invoice for Adidas", dept="finance")

result = org.run(brain=make_brain())
```

See [`run.py`](./run.py) for a runnable demo of all five colonies.

## Constitution rules baked in

Each colony ships with domain-appropriate rules already set:

| Colony | Built-in rules |
|---|---|
| `agency` | Banned competitor/NDA codes on client-facing outputs; pitch output cap |
| `creator-studio` | FTC-style disclosure rules cascade to all brand-deals subnodes |
| `ecommerce-store` | FTC banned words on all marketing nodes; SKU codes blocked in CS replies |
| `restaurant-group` | Health-claim guard on kitchen + marketing; minimum length on food-safety responses |
| `saas-startup` | Credential-leak guard on all engineering nodes; no unwritten SLA promises in CS |

## Customising

Fork a YAML file and edit:
- `templates[].name` / `role` / `task` — rename or reframe agents
- `templates[].rules` — add per-node rules (or remove the defaults)
- `templates[].children` — nest sub-agents under a department
- Top-level `constitution.rules` — org-wide rules that apply everywhere

See [Writing a colony](../../docs/guides/writing-a-colony.md) and
[Writing a Constitution](../../docs/guides/writing-a-constitution.md) for
the full reference.
