# Examples

Every example runs offline by default — no API key needed. Set any provider
key (`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, …) to run with a
real LLM. Start at the top and work down.

## Start here

| Example | What it shows |
|---|---|
| [solo_founder](./solo_founder) | A founder runs a full business colony — ops, sales, marketing, finance — and uses `org.dispatch` to let the colony discover its best closer over time. **The clearest entry point.** |
| [compute_lab](./compute_lab) | Answers verified by actually running them in the sandbox. Watchable in the live 3D dashboard. The flagship technical demo. |
| [architect](./architect) | A colony of specialists designs a real software architecture and returns a validated, structured result. Runs on Gemini. |

## Domain colonies

| Example | What it shows |
|---|---|
| [supply_chain](./supply_chain) | Full order cycle — procurement → warehouse → quality → logistics. `HealingPolicy` retries a flaky delivery. Shared memory hand-offs between departments. |
| [saas_helpdesk](./saas_helpdesk) | A multi-department helpdesk with per-department Constitution rules, tools, and a YAML config. End-to-end. |
| [colonies/](./colonies) | Ready-made colony YAML files for agency, e-commerce, restaurant, SaaS startup, and creator studio. Drop-in starting points. |

## Make it yours

| Example | What it shows |
|---|---|
| [custom_industry](./custom_industry) | The "make it yours" template. Spawn agents manually, attach `@tool` functions, add a `Constitution` rule, persist traces. Copy this into your own domain. |

## Coordination at scale

| Example | What it shows |
|---|---|
| [distributed_colony](./distributed_colony) | Many worker processes drain one shared queue across machines with no central dispatcher. |
| [forest_vote](./forest_vote) | Many independent colonies solve one goal and vote. Consensus beats a single noisy sample. |
| [live_swarm](./live_swarm) | A self-growing colony that lights up every part of the live 3D graph at once. |

## Learning and evolution

| Example | What it shows |
|---|---|
| [learning](./learning) | A colony that discovers its own specialist from verified outcomes. Stigmergic learning end-to-end. |
| [learning_strategy](./learning_strategy) | The same learning applied to tool choice and plan decomposition — not just which agent, but how. |

## Primitives

| Example | What it shows |
|---|---|
| [human_approval.py](./human_approval.py) | Gating a risky action behind a human in the loop. |
| [emergent_swarm.py](./emergent_swarm.py) | Emergent agent spawning under a Constitution. |

---

Guides for the concepts behind these live in [docs/](../docs/README.md).
