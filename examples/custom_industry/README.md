# Custom Industry — build your own colony from scratch

This is the **"make it yours"** template. A research lab colony built entirely
from scratch — no pre-built colony template, no assumed domain. Copy the shape
and fill in your own agents, tasks, rules, and tools. The pattern works for any
vertical: legal, healthcare, creative, finance, hardware, ops.

```bash
python examples/custom_industry/run.py                      # offline, no key
python examples/custom_industry/run.py --brain claude       # real LLM
python examples/custom_industry/run.py --topic "CRISPR off-target effects"
```

## What you bring. What Ormica handles.

| You bring | Ormica handles |
|---|---|
| Agent names and roles | Routing tasks to the right agent |
| Tasks (what to do) | Running them, verifying answers, retrying |
| Tools (Python functions) | Making them callable from agent prompts |
| Constitution rules | Enforcing them — the model cannot override |
| Domain knowledge | Nothing domain-specific is in the core |

## The four building blocks

**1. Tools — any Python function**

```python
from ormica.brain import tool

@tool
def search_papers(query: str, max_results: int = 3) -> str:
    """Search the research database."""
    return ...   # call your real API here

org.give_tools("literature-review", [search_papers])
```

Decorate a function with `@tool`, give it a docstring (the agent reads it),
and attach it to whichever nodes need it. Any Python function works. Any MCP
server works too — `MCPClient(...).as_tools()`.

**2. Constitution — rules the model cannot break**

```python
from ormica.cortex import Constitution, verifier

constitution = Constitution([
    verifier(
        "substantive_response",
        lambda ctx: len(ctx["response"].content.split()) > 10,
        description="response must be substantive",
    ),
])
```

The brain *proposes*. The cortex *decides*. A rule that fails triggers a retry
with the failure message fed back to the model. After `max_verify_attempts` the
task fails cleanly — it never silently accepts a bad answer.

**3. Agents — spawn with intent**

```python
org.spawn("literature-review", role="researcher",
          task="Survey existing work and identify gaps.")
org.spawn("experiment-design", role="researcher",
          task="Design experiments to test hypotheses.")
```

The `role` and `task` strings go into the agent's system prompt automatically.
No prompt engineering needed for the basics — name it what it does.

**4. Tasks — route by name**

```python
org.task("Summarise the three most relevant papers on X.",
         target="literature-review", priority="high")
result = org.run(brain=brain)
```

Tasks route by node name. `priority` controls execution order (high before
normal). The result lands in `task.result`; failures in `task.error`.

## Adapting to your domain

| Swap | For |
|---|---|
| `search_papers` | Your CRM, database, or external API |
| `run_experiment` | Your build tool, simulator, or formal checker |
| Agent names | Your actual roles (closer, underwriter, reviewer, …) |
| `verifier` rule | Your domain acceptance criterion |
| `memory_db` path | A shared path for multi-process or persistent runs |

## Next step — make it learn

Once your colony is running, add `org.dispatch()` to route repeated tasks
through the stigmergic router. The colony reinforces whatever verified and
came back cheap, and converges on the best agent for each kind of work over
time — no labels, no training loop.

```python
# Instead of org.task(...) for repeated work, use dispatch:
org.dispatch(
    "Summarise new papers on stigmergy",
    kind="literature-review",
    candidates=["literature-review", "synthesis"],
    brain=brain,
)
# Call it repeatedly. The colony learns which agent does it best.
```

See [`examples/learning/`](../learning/) for the full stigmergic learning
demo, and [`examples/solo_founder/`](../solo_founder/) to see `dispatch`
wired into a real business colony.
