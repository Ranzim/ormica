<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0d0d1a,40:1a0533,80:2d1b69,100:0d0d1a&height=260&section=header&text=🐜%20Ormica&fontSize=82&fontColor=c084fc&animation=twinkling&fontAlignY=42&desc=An%20Autonomous%20Coordination%20Engine%20for%20multi-agent%20AI&descSize=19&descColor=a78bfa&descAlignY=64" width="100%" />

<a href="https://git.io/typing-svg">
  <img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=17&duration=2600&pause=900&color=C084FC&center=true&vCenter=true&width=620&height=48&lines=Seed+the+colony.+Let+the+organization+emerge.;Self-organizing.+Self-healing.+Self-optimizing.;The+colony+is+the+program.;Ant+Colony+Optimization+for+agent+workflows." alt="Typing SVG" />
</a>

<br/><br/>

[![PyPI](https://img.shields.io/pypi/v/ormica.svg?style=for-the-badge&logo=pypi&logoColor=white&color=6d28d9)](https://pypi.org/project/ormica/)
[![CI](https://img.shields.io/github/actions/workflow/status/Ranzim/ormica/ci.yml?style=for-the-badge&logo=githubactions&logoColor=white&label=CI&color=7c3aed)](https://github.com/Ranzim/ormica/actions/workflows/ci.yml)
[![CodeQL](https://img.shields.io/github/actions/workflow/status/Ranzim/ormica/github-code-scanning/codeql.yml?style=for-the-badge&logo=github&label=CodeQL&logoColor=white&color=5b21b6)](https://github.com/Ranzim/ormica/security/code-scanning)
[![License: MIT](https://img.shields.io/badge/License-MIT-4c1d95.svg?style=for-the-badge)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-312e81.svg?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/downloads/)
[![Tests](https://img.shields.io/badge/Tests-960%2B-1e1b4b.svg?style=for-the-badge&logo=pytest&logoColor=white)](tests/)

<br/>

`#AgenticAI` &nbsp; `#MultiAgent` &nbsp; `#Stigmergy` &nbsp; `#SwarmIntelligence` &nbsp; `#LLM` &nbsp; `#DistributedSystems` &nbsp; `#Python`

</div>

---

A biologically inspired runtime where LLM agents **self-organize, self-verify, self-heal, and self-optimize.** You give a goal. A colony grows to meet it, coordinates through a shared pheromone field instead of chatting, stays inside rules the model cannot override, checks its own work, and prunes itself when done. The more you run it, the sharper it gets at your work.

Traditional agent stacks are machines. You wire a fixed graph and it breaks at the first edge case. Ormica is a cybernetic organism. It grows toward the goal, reinforces what works, heals around failure, and governs itself inside your constraints. **The colony is the program.**

---

## 🧠 Architecture

```mermaid
flowchart TB
    GOAL(["🎯 Goal"])

    subgraph COGNITION ["  Cognition  "]
        PLANNER["📐 Planner\ndependency graph"]
        ARBOR["🌳 arbor\nliving agent tree · spawn · prune"]
    end

    subgraph FIELD ["  Coordination Field  "]
        STIGMA["🐜 stigma\npheromone signals · decay · reinforce"]
        MYCELIUM["🧬 mycelium\nshared persistent memory"]
    end

    subgraph GOVERNANCE ["  Governance  "]
        CORTEX["⚖️ cortex\nconstitution · rules · grounding"]
        CANOPY["🛡️ canopy\npermission gate · budget cap · human escalation"]
    end

    OBSERVE["👁️ observe\nThought Trail · metrics · live 3D graph"]
    RESULT(["✅ Verified, Typed Result"])

    GOAL --> PLANNER --> ARBOR
    ARBOR <--> STIGMA <--> MYCELIUM
    ARBOR --> CORTEX --> CANOPY
    ARBOR -.-> OBSERVE
    CANOPY --> RESULT
    OBSERVE -.-> RESULT
```

| Subsystem | Role | In one line |
|---|---|---|
| `arbor` | the tree | agents spawn and prune as a living hierarchy |
| `stigma` + `mycelium` | the field | pheromone signals over shared, persistent memory |
| `canopy` | the gate | a permission chain and budget governor that bound every spawn |
| `cortex` | the law | a Constitution the model cannot override |
| `observe` | the record | a Thought Trail of every reasoning step |

---

## ⚡ Quickstart

```bash
pip install ormica
ormica solve "Design a URL shortener for a billion links. Pick the data model, the hashing scheme, and the cache strategy, and justify each choice." --brain gemini --preference quality
```

One command plants a colony, decomposes the goal into a dependency graph, runs the pieces in parallel, verifies the result, and returns a structured answer with a full trail.

```python
from ormica import Ormica
from ormica.brain import GeminiBrain

org = Ormica("Acme", memory_db="acme.db")     # memory survives restarts
org.plant("business")                          # departments appear under the root
org.dispatch("Follow up with warm leads", kind="outreach",
             candidates=["closer", "nurture"], brain=GeminiBrain())
```

> [!TIP]
> Reach for Ormica when the work is genuinely complex and needs many agents with governance, cost limits, memory, and an audit trail. For a single answer, just call the model.

---

## 🔬 What makes it different

| | Feature | How it works |
|:---:|---|---|
| 🌱 | **Emergent, not wired** | A planner turns a goal into a dependency graph. Overloaded agents spawn sub-agents that spawn their own. No fixed chains. |
| 🌿 | **Coordination through the environment** | Agents leave decaying pheromone signals in shared memory. Strong trails win, weak ones fade. No message spaghetti. |
| 🛡️ | **Governed by construction** | Every spawn passes a permission gate. A budget governor caps spend. Risky actions escalate to a human. |
| ⚖️ | **Law the model cannot break** | A Constitution decides what agents may do, whatever the model generates. The brain proposes. The cortex decides. |
| ✅ | **Verified answers** | Run the code, check the schema, ask a judge, retry until it passes. Typed, structured results, not loose prose. |
| 🔄 | **Self-healing** | Retries with backoff, a circuit breaker, a dead-letter queue, and respawn of failed branches. |
| 📈 | **Self-optimizing** | `dispatch` reinforces whatever verified and came back cheap — the best agent, tool, and decomposition per kind. ACO for agent workflows. |
| 🌐 | **Scales out** | Many workers drain one shared queue across machines with no central dispatcher. Any run resumes after a crash. |
| 🤖 | **Any model** | Claude, Gemini, and OpenAI natively, plus one universal adapter for Ollama, OpenRouter, Groq, Together, DeepSeek, and vLLM. |
| 🔍 | **Auditable and observable** | The full Thought Trail plus a dependency-free live 3D view of the colony as it works. |

---

## 🎯 Make it yours

The core is domain-blind. It coordinates, governs, verifies, and learns, but it never hard-codes what a sale, a netlist, or a protein is. You bring the agents, the tools, and the kinds of work. Any Python function or MCP server becomes a tool. **The `kind` is the seam** — the colony learns a separate specialist for each one, in your vocabulary.

| You are a | You wire in | The colony learns |
|---|---|---|
| Founder or operator | inbox, CRM, analytics | which outreach closes your funnel |
| Researcher or analyst | solver, sandbox, ground truth | which method holds up for your problems |
| Engineer or hardware team | build tool, formal checker | the flows that pass, fully audited |
| Creative or media team | renderer, editor | the stages worth running in parallel |

---

## 📊 How it compares

The closest neighbors are the multi-agent orchestration frameworks. Where they hand you wiring and prompts, Ormica hands you a colony that organizes, governs, and improves itself.

| Framework | Coordination model | What Ormica does instead |
|---|---|---|
| LangGraph | a state graph you wire by hand | grows the graph from the goal, no fixed wiring |
| CrewAI | fixed crews with assigned roles | roles spawn on demand and prune when done |
| AutoGen | agents that coordinate by chatting | a shared pheromone field, not conversation |
| OpenAI Agents SDK | handoffs across a fixed set | emergent hierarchy under a permission chain and budget cap |
| MetaGPT | a hard-coded software company SOP | domain-blind core, you bring the roles and the work |

> [!NOTE]
> The real difference is three things none of them combine: **stigmergy and emergence** for coordination, a **cortex the model cannot override** for governance, and a **learning flywheel** that tunes the engine to your domain over time.

---

## 🧪 Examples

Runnable and offline by default — no API key needed. Set any provider key to run with a real LLM.

**Start here**

| Example | What it shows |
|---|---|
| [`solo_founder`](./examples/solo_founder) | A founder runs a full business colony and uses `org.dispatch` to discover the best closer. **The clearest entry point.** |
| [`compute_lab`](./examples/compute_lab) | Answers verified by running them in the sandbox. Watchable in the live 3D dashboard. |
| [`architect`](./examples/architect) | A colony of specialists returns a validated, schema-checked software architecture. |

**Domain colonies**

| Example | What it shows |
|---|---|
| [`supply_chain`](./examples/supply_chain) | Full order cycle — procurement → warehouse → quality → logistics. `HealingPolicy` retries a flaky delivery. |
| [`saas_helpdesk`](./examples/saas_helpdesk) | Multi-department helpdesk with per-department rules, tools, and YAML config. |
| [`custom_industry`](./examples/custom_industry) | The "make it yours" template — manual spawn, `@tool` functions, `Constitution` rule. Copy into your domain. |

**Coordination · Learning · Scale**

| Example | What it shows |
|---|---|
| [`distributed_colony`](./examples/distributed_colony) | Many workers drain one shared queue across processes — no dispatcher. |
| [`forest_vote`](./examples/forest_vote) | Many independent colonies vote. Consensus beats a single noisy sample. |
| [`live_swarm`](./examples/live_swarm) | A self-growing colony lighting up the live 3D graph in real time. |
| [`learning`](./examples/learning) | A colony that discovers its own specialist from verified outcomes. |
| [`learning_strategy`](./examples/learning_strategy) | The same learning applied to tool choice and plan decomposition. |

---

## 📦 Install

```bash
pip install ormica            # core and mock brain, no LLM cost
pip install ormica[gemini]    # add Google Gemini
pip install ormica[claude]    # add Anthropic Claude
pip install ormica[universal] # add OpenAI, Ollama, Groq, every OpenAI-compatible provider
pip install ormica[all]       # everything
```

Python 3.10 or newer. Over 1000 tests, no API keys needed — run in seconds:

```bash
pip install -e ".[dev]" && pytest
```

---

## 📚 Docs

[Getting started](./docs/getting-started.md) &nbsp;·&nbsp; [Concepts](./docs/concepts.md) &nbsp;·&nbsp; [Architecture](./docs/architecture/README.md) &nbsp;·&nbsp; [Guides](./docs/README.md) &nbsp;·&nbsp; [CLI reference](./docs/reference/cli.md) &nbsp;·&nbsp; [Your First PR](./CONTRIBUTING.md) &nbsp;·&nbsp; [Security](./SECURITY.md)

---

## 📄 License

MIT. Yours to use, change, and build on.

---

<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0d0d1a,40:1a0533,80:2d1b69,100:0d0d1a&height=140&section=footer&animation=twinkling" width="100%" />

**Ormica.** Organize like a colony. Grow like a forest. Decide like an organization. Audit like infrastructure.

<br/>

`#AgenticAI` &nbsp; `#MultiAgentSystems` &nbsp; `#Stigmergy` &nbsp; `#SwarmIntelligence` &nbsp; `#Emergence` &nbsp; `#LLM` &nbsp; `#AIAgents` &nbsp; `#DistributedSystems` &nbsp; `#Autonomy` &nbsp; `#Python`

</div>
