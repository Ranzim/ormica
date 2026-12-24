# How to use Ormica — founder's step-by-step guide

## The mental model

Most AI tools are **one-shot** — you send a prompt, you get an answer, it's over. Next time starts from zero.

Ormica is different. You build a **colony** — a persistent team of agents that runs repeatedly, enforces rules, remembers outcomes, and gets better over time.

```
Traditional:
  You → prompt → LLM → answer
  (one call, starts from zero every time)

Ormica:
  You → colony of agents → coordinated work → result
  (persistent, learns, enforces rules, self-heals)
```

The colony is an org chart. Each agent has a role, a task, and a brain. Tasks route to the right agent. Rules are enforced at the runtime layer — the model cannot override them. Learning happens automatically from outcomes, no retraining needed.

---

## Stage 1 — One agent, one job (Day 1)

Start here. No colony yet. Just prove it works with a single agent on a single task.

```
┌──────────────────────────────────────────┐
│             YOUR PROBLEM                 │
│  "Score this interview transcript"       │
└──────────────────┬───────────────────────┘
                   │
                   ▼
┌──────────────────────────────────────────┐
│          Ormica (the shell)              │
│  org = Ormica("MyApp")                   │
│  agent = org.spawn("evaluator")          │
└──────────────────┬───────────────────────┘
                   │
                   ▼
┌──────────────────────────────────────────┐
│          Brain (the thinker)             │
│  brain = make_brain()                    │
│  auto-picks Claude / Gemini / Mock       │
└──────────────────┬───────────────────────┘
                   │
                   ▼
             Result ✓ or ✗
```

```python
from ormica import Ormica, make_brain

org = Ormica("MyApp")
org.spawn("evaluator", role="interviewer", task="Score the transcript")
org.task("Score this interview: ...", target="evaluator")
result = org.run(brain=make_brain())
print(result)
```

`make_brain()` auto-detects whichever API key is set in your environment — Anthropic, OpenAI, Gemini, Groq. Set none and it falls back to an offline MockBrain at no cost.

**What you learned in Stage 1:** one agent, one task, verified output. Takes 10 minutes.

---

## Stage 2 — Add a Constitution (rules it cannot break)

The model will hallucinate. Add rules before it matters. The Constitution sits between the agent and the output — the model *proposes*, the cortex *decides*.

```
┌──────────────────────────────────────────────┐
│                   AGENT                      │
│         "Score the transcript"               │
└──────────────────────┬───────────────────────┘
                       │ proposes answer
                       ▼
┌──────────────────────────────────────────────┐
│              CONSTITUTION                    │
│                                              │
│  Rule 1: every score must cite a verbatim    │
│          quote from the transcript           │
│                                              │
│  Rule 2: no illegal questions (age,          │
│          religion, disability…)              │
└──────────────────────┬───────────────────────┘
                       │
             ┌─────────┴──────────┐
             │                    │
          PASS ✓               FAIL ✗
             │                    │
        ship result         retry with
                          failure reason
                          fed back to model
                          (up to N attempts)
```

```python
from ormica.cortex import Constitution, verifier

constitution = Constitution([
    verifier(
        "has_evidence",
        lambda ctx: "transcript" in ctx["response"].content.lower(),
        description="answer must cite transcript evidence"
    )
])
agent = org.agent(lead, brain=brain, constitution=constitution)
```

If the rule fails, the failure reason is fed back to the model and it retries. After `max_verify_attempts` it fails cleanly — it never silently accepts a bad answer.

**What you learned in Stage 2:** the model cannot ship bad output. It retries and self-corrects.

---

## Stage 3 — Plant a colony (dept structure)

When one agent isn't enough. Build the org chart — each department gets its own agent, tasks route automatically.

```
                    ┌─────────────┐
                    │    ROOT     │
                    │  "MyCompany"│
                    └──────┬──────┘
                           │
          ┌────────────────┼────────────────┐
          │                │                │
   ┌──────┴──────┐  ┌──────┴──────┐  ┌──────┴──────┐
   │    SALES    │  │  MARKETING  │  │   FINANCE   │
   │  "closer"   │  │  "content"  │  │  "accounts" │
   └─────────────┘  └─────────────┘  └─────────────┘
        │                │                │
   follows up       writes post      reconciles
   warm leads       at launch         expenses
```

**Option A — Python (full control):**

```python
org = Ormica("MyCompany", memory_db="company.db")
org.spawn("sales",     role="head of sales")
org.spawn("marketing", role="head of marketing")
org.spawn("finance",   role="head of finance")

org.task("Follow up with 5 warm leads",    target="sales")
org.task("Write the product launch email", target="marketing")
org.task("Reconcile last month expenses",  target="finance")

result = org.run(brain=make_brain())
```

**Option B — YAML (drop-in template, no code):**

```yaml
# company.yaml
name: my-company
templates:
  - name: sales
    role: head of sales
    task: Close deals and follow up with leads
  - name: marketing
    role: head of marketing
    task: Drive awareness and inbound
  - name: finance
    role: finance lead
    task: Track cash, invoices, expenses
```

```python
from ormica.colony import load_colony
load_colony("company.yaml", register=True)
org.plant("my-company")   # spawns the full tree
```

Ormica ships 5 ready-made vertical templates: `agency`, `creator-studio`, `ecommerce-store`, `restaurant-group`, `saas-startup`. Drop one in and start running tasks immediately.

**What you learned in Stage 3:** one `org.run()` drains all departments in parallel. Failed tasks surface clearly — nothing silently disappears.

---

## Stage 4 — Add tools (real-world actions)

Agents can now call your APIs, databases, and external services. Any Python function becomes a tool with one decorator.

```
┌───────────────────────────────────────────────┐
│                   AGENT                       │
│  "Find the top 3 leads from our CRM"          │
└──────────────────────┬────────────────────────┘
                       │ agent decides to call a tool
                       ▼
         ┌─────────────────────────────┐
         │      @tool functions        │
         │                             │
         │  search_crm(query)  ───────► your CRM API
         │  send_email(to, body) ─────► your email server
         │  query_db(sql)       ───────► your database
         └─────────────────────────────┘
                       │ result back to agent
                       ▼
              agent uses result
              in its final answer
```

```python
from ormica.brain import tool

@tool
def search_crm(query: str) -> str:
    """Search the CRM for matching leads."""
    return my_crm_api.search(query)   # your real code here

@tool
def send_email(to: str, body: str) -> str:
    """Send an email to a contact."""
    return email_client.send(to, body)

org.give_tools("sales", [search_crm, send_email])
```

The docstring is what the agent reads to decide when to call the tool. Write it like you're explaining it to a smart colleague.

MCP servers work too — `MCPClient(...).as_tools()` drops straight in.

**What you learned in Stage 4:** agents can take real-world actions, not just generate text.

---

## Stage 5 — Enable learning (the colony gets smarter)

Run it repeatedly. The colony discovers which agent does each job best — no config change, no retraining, no labels.

```
Round 1:
  "closer"  handles outreach → succeeds → pheromone +1.0
  "nurture" handles outreach → fails    → pheromone -0.5

Round 5:
  Colony routes ALL outreach → closer (learned)
  Pheromone trail:
    closer   ████████████████████  1.00
    nurture  ████                  0.20

Round 10:
  Colony has an emergent specialist.
  No config change. No retraining. It learned from outcomes.
```

```python
# Instead of org.task() for repeated work, use dispatch:
org.dispatch(
    "Convert warm lead at Contoso Inc.",
    kind="outreach",
    candidates=["closer", "nurture"],
    brain=brain,
)
# Call this every day. The colony converges on the best closer.
```

This is **stigmergic learning** — the same mechanism ant colonies use. Each successful outcome leaves a pheromone trail. Trails decay over time. The colony keeps finding the current best, not the historical one.

See the preference at any time:

```python
prefs = org.learner.preferences("outreach", ["closer", "nurture"])
best  = org.learner.best("outreach", ["closer", "nurture"])
```

**What you learned in Stage 5:** the colony develops emergent specialists from outcomes. The system improves every run without any code change.

---

## Stage 6 — Production setup

Persistence, fault tolerance, and observability. The colony survives restarts, heals broken agents, and leaves a full audit trail.

```
┌──────────────────────────────────────────────────────┐
│                  PRODUCTION COLONY                   │
│                                                      │
│  memory_db="company.db"  ◄── SQLite, survives restart│
│                                                      │
│  HealingPolicy(                                      │
│    max_retries=3,         ◄── retry on failure       │
│    circuit_threshold=5,   ◄── pause after 5 fails    │
│    respawn=True,          ◄── rebuild dead agents    │
│  )                                                   │
│                                                      │
│  TraceObserver(store=org.memory)  ◄── full audit log │
│  ConsoleObserver()                ◄── live output    │
│                                                      │
│  org.health()   → nodes / done / failed / pending   │
│  org.metrics()  → tokens / cache / failure rate     │
└──────────────────────────────────────────────────────┘
```

```python
from ormica import Ormica, HealingPolicy, make_brain
from ormica.observe import ConsoleObserver, TraceObserver

org = Ormica(
    "MyCompany",
    memory_db="company.db",
    healing=HealingPolicy(max_retries=3, respawn=True),
)
org.subscribe(ConsoleObserver())
org.subscribe(TraceObserver(store=org.memory))
```

The Thought Trail records every agent's reasoning step-by-step. Inspect any task after the fact:

```bash
ormica trace <task_id>
```

**What you learned in Stage 6:** the colony runs reliably under real conditions. It heals itself, remembers everything, and gives you a full trace when something goes wrong.

---

## The full journey at a glance

```
Day 1    One agent, one task
           └── prove it works, no complexity

Week 1   Add Constitution rules
           └── model can't ship bad output

Week 2   Plant full colony (dept structure)
           └── delegate a week's work in 10 lines

Month 1  Add tools (CRM, DB, email)
           └── agents take real-world actions

Month 2  Enable dispatch + learning
           └── colony discovers its best agents automatically

Month 3  Production hardening
           └── persistence, healing, traces, dashboard
```

## Which stage fits your situation

| Stage | Who | Setup time |
|---|---|---|
| 1 — Single agent | Solo founder testing an idea | 10 min |
| 2 — Constitution | Anyone shipping to real users | 30 min |
| 3 — Colony | Small team, multiple departments | 1 hour |
| 4 — Tools | Team with existing APIs / databases | Half day |
| 5 — Learning | Running the same ops repeatedly | Already done |
| 6 — Production | Real users depending on it | 1 day |

The key insight: **you don't skip to Stage 6 on Day 1.** Each stage adds one concept. By the time learning kicks in you already have the structure it learns over.

---

**Start here →** `pip install ormica` then run `python examples/solo_founder/run.py` for a working colony in under 5 minutes.
