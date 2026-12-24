"""Custom Industry — build your own colony from scratch.

This is the "make it yours" template. Everything here is minimal and
commented so you can copy the shape and fill in your own agents, tasks,
Constitution rules, and tools. The colony here is a small research lab, but
the pattern works for any domain: legal, healthcare, finance, creative, ops.

What you bring:
  - agent names and roles (what they know)
  - tasks (what they should do)
  - tools (Python functions or MCP servers they can call)
  - rules (what they may not do — the Constitution)

What Ormica handles:
  - routing tasks to the right agent
  - verifying answers before accepting them
  - remembering what was learned across runs
  - governing growth (no infinite agent explosion)

Offline by default. Set any provider key for a real LLM:

    python examples/custom_industry/run.py
    python examples/custom_industry/run.py --brain claude
    python examples/custom_industry/run.py --brain groq
"""
from __future__ import annotations

import argparse

from ormica import Ormica, make_brain
from ormica.brain import tool
from ormica.cortex import Constitution, verifier
from ormica.observe import ConsoleObserver, TraceObserver

# ---------------------------------------------------------------------------
# 1. Define your tools — any Python function becomes a callable tool.
#    Agents can call these when they need live data or computation.
# ---------------------------------------------------------------------------

@tool
def search_papers(query: str, max_results: int = 3) -> str:
    """Search the research database for papers matching the query.

    Replace this stub with a real API call (Semantic Scholar, arXiv, etc.).
    """
    return (
        f"[stub] Found {max_results} papers matching '{query}': "
        "Paper A (2024), Paper B (2023), Paper C (2024)."
    )


@tool
def run_experiment(config: str) -> str:
    """Run a computational experiment with the given config string.

    Replace with a real experiment runner (subprocess, API call, etc.).
    """
    return f"[stub] Experiment complete. Config: {config}. Result: p=0.03, effect_size=0.42."


# ---------------------------------------------------------------------------
# 2. Define a Constitution — rules the model cannot override.
#    The brain *proposes*, the cortex *decides*.
# ---------------------------------------------------------------------------

def build_constitution() -> Constitution:
    rules = [
        # Only accept responses that are substantive (more than 10 words).
        verifier(
            "substantive_response",
            lambda ctx: len(ctx["response"].content.split()) > 10,
            description="response must be substantive (more than 10 words)",
        ),
    ]
    return Constitution(rules)


# ---------------------------------------------------------------------------
# 3. Build the colony — spawn agents, give them tools.
# ---------------------------------------------------------------------------

def build_org(brain) -> Ormica:
    org = Ormica(
        "Research Lab",
        owner="Principal Investigator",
        memory_db="custom_industry.db",
    )
    org.subscribe(ConsoleObserver())
    org.subscribe(TraceObserver(store=org.memory))  # persist Thought Trail to db

    # Spawn three specialist agents under the root.
    literature = org.spawn("literature-review", role="researcher",
                           task="Survey existing work and identify gaps.")
    experiment = org.spawn("experiment-design", role="researcher",
                           task="Design and run experiments to test hypotheses.")
    synthesis = org.spawn("synthesis", role="researcher",
                          task="Synthesise findings into a coherent narrative.")

    # Give each agent the tools relevant to their role.
    org.give_tools(literature, [search_papers])
    org.give_tools(experiment, [run_experiment])
    # synthesis needs both — it reads prior work and validates against results.
    org.give_tools(synthesis, [search_papers, run_experiment])

    return org


# ---------------------------------------------------------------------------
# 4. Queue tasks and run.
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Custom industry colony template")
    ap.add_argument("--brain", default="mock",
                    help="provider: mock (default), claude, openai, gemini, groq, …")
    ap.add_argument("--topic", default="stigmergy in multi-agent AI systems",
                    help="research topic to investigate")
    args = ap.parse_args(argv)

    brain = make_brain(args.brain)
    constitution = build_constitution()
    org = build_org(brain)

    print(f"\ncolony : {org.name}  ({len(org)} nodes)")
    print(f"brain  : {type(brain).__name__}")
    print(f"topic  : {args.topic}\n")

    # Queue one task per agent. Each task is routed to the matching node.
    org.task(
        f"Search for recent papers on '{args.topic}'. "
        "Summarise the three most relevant, noting open questions.",
        target="literature-review",
        priority="high",
    )
    org.task(
        f"Propose one tractable experiment to test a key hypothesis about "
        f"'{args.topic}'. Specify inputs, expected output, and success criterion.",
        target="experiment-design",
        priority="high",
    )
    org.task(
        f"Given the literature and experimental results on '{args.topic}', "
        "write a two-paragraph synthesis: what we know, what we do not, next step.",
        target="synthesis",
        priority="normal",
    )

    result = org.run(brain=brain)

    # ---------------------------------------------------------------------------
    # 5. Read the results.
    # ---------------------------------------------------------------------------
    print("\n--- results ---")
    for task in org.tasks:
        mark = "✓" if task.status == "done" else "✗"
        snippet = (task.result or task.error or "").strip().replace("\n", " ")[:80]
        print(f"  {mark} {task.target:<22} {snippet}")

    print(f"\nprocessed={result.processed}  "
          f"succeeded={result.succeeded}  failed={result.failed}  "
          f"tokens={result.tokens_used}")

    # Show what persisted in memory — available to future runs and ormica trace.
    trace_keys = [e.key for e in org.memory.all() if e.key.startswith("traces/")]
    print(f"\n{len(trace_keys)} trace(s) persisted to custom_industry.db")
    if trace_keys:
        print(f"  inspect with: ormica trace {trace_keys[0].split('/')[1]}")

    return 0 if result.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
