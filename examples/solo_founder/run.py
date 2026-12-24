"""Solo Founder — running a whole business with a colony.

The core Ormica use case in one file: a founder plants a business colony
(ops, sales, marketing, finance), delegates a week's work across departments,
and uses ambient learning (org.dispatch) to let the colony discover which
outreach agent closes leads best over repeated runs.

Offline and deterministic by default (MockBrain). Set any provider key to
run with a real LLM — make_brain() auto-detects whichever key is present:

    python examples/solo_founder/run.py
    python examples/solo_founder/run.py --rounds 3   # simulate 3 weeks
    python examples/solo_founder/run.py --brain claude  # or openai / gemini / groq
    python examples/solo_founder/run.py --dashboard      # live 3D graph
"""
from __future__ import annotations

import argparse
import threading
import time

from ormica import Ormica, make_brain
from ormica.observe import ConsoleObserver


def build_org() -> Ormica:
    """Plant a business colony backed by a persistent SQLite store.

    The SQLite backend means learning and signals survive restarts: run the
    example twice and the colony already knows which outreach agent works best.
    """
    org = Ormica(
        "Acme",
        owner="Founder",
        memory_db="solo_founder.db",
        signals_auto_emit=True,
        signals_auto_evaporate=True,
    )
    org.plant("business")   # spawns ops, sales, marketing, finance under root
    return org


def queue_work(org: Ormica) -> None:
    """Add one week's work across all four departments."""
    org.task("Review sprint velocity and unblock the two stalled tickets",
             dept="operations", priority="high")
    org.task("Follow up with 5 warm inbound leads from last week's webinar",
             dept="sales", priority="high")
    org.task("Draft a LinkedIn post for the new feature launch",
             dept="marketing")
    org.task("Reconcile last month's expenses and flag anything over budget",
             dept="finance")
    org.task("Write three cold outreach emails for enterprise prospects",
             dept="sales")
    org.task("Summarise Q3 pipeline: total value, avg deal size, win rate",
             dept="sales")


def run_outreach_learning(org: Ormica, brain, rounds: int) -> None:
    """Use org.dispatch() to learn which outreach style closes best.

    'closer' goes straight for the ask. 'nurture' builds rapport first.
    The colony routes each task to whichever has earned more pheromone
    (verified + cheap wins), and reinforces from the real outcome each time.
    Over rounds it discovers the better approach for your funnel.
    """
    if rounds < 1:
        return
    candidates = ["closer", "nurture"]
    # Spawn the two candidate agents if they don't already exist.
    if not org.find_all("closer"):
        org.spawn("closer", under="sales", role="closer",
                  task="Drive prospects to a decision with a direct ask.")
    if not org.find_all("nurture"):
        org.spawn("nurture", under="sales", role="nurturer",
                  task="Build rapport and qualify before pitching.")

    print(f"\nambient learning: routing {rounds} outreach task(s) across "
          f"{candidates} to discover the better closer...\n")
    for i in range(rounds):
        org.dispatch(
            f"Outreach attempt {i + 1}: convert warm lead at Contoso Inc.",
            kind="outreach",
            candidates=candidates,
            brain=brain,
            priority="high",
        )

    # Show what the colony learned.
    router = org.learner
    prefs = router.preferences("outreach", candidates)
    best = router.best("outreach", candidates)
    print("outreach preference (pheromone strength):")
    for c in sorted(prefs, key=lambda k: prefs[k], reverse=True):
        bar = "█" * min(round(prefs[c] / max(prefs.values(), default=1) * 20), 20)
        print(f"  {c:<10} {bar:<20} {prefs[c]:.2f}")
    print(f"  → colony routes new outreach to: {best}\n")


def print_results(org: Ormica, result) -> None:
    print("\n--- results ---")
    for task in org.tasks:
        if task.status not in ("done", "failed"):
            continue
        mark = "✓" if task.status == "done" else "✗"
        snippet = (task.result or task.error or "").strip().replace("\n", " ")[:72]
        dept = task.target or "root"
        print(f"  {mark} [{task.priority:<6}] {dept:<12} {snippet}")
    h = org.health()
    m = org.metrics()
    print(f"\nhealth:  nodes={h['nodes']}  done={h['done']}  "
          f"failed={h['failed']}  pending={h['pending']}")
    print(f"metrics: tasks_succeeded={m.get('tasks_succeeded', 0)}  "
          f"tasks_failed={m.get('tasks_failed', 0)}  "
          f"tokens_used={result.tokens_used}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Solo Founder — Ormica business colony demo")
    ap.add_argument("--brain", default="mock",
                    help="provider name: mock, claude, openai, gemini, groq, … "
                    "(default: mock — no key needed)")
    ap.add_argument("--rounds", type=int, default=1,
                    help="outreach dispatch rounds for ambient learning (default: 1)")
    ap.add_argument("--dashboard", action="store_true",
                    help="serve the live 3D colony graph")
    ap.add_argument("--port", type=int, default=8777)
    args = ap.parse_args(argv)

    brain = make_brain(args.brain)
    org = build_org()
    org.subscribe(ConsoleObserver())

    if args.dashboard:
        from ormica.dashboard import serve
        threading.Thread(
            target=lambda: serve(org, port=args.port), daemon=True
        ).start()
        time.sleep(0.8)
        print(f"dashboard: http://127.0.0.1:{args.port}/graph\n")

    print(f"colony : {org.name}  ({len(org)} nodes)")
    print(f"brain  : {type(brain).__name__}\n")

    # Queue the week's work and drain it.
    queue_work(org)
    result = org.run(brain=brain)

    # Ambient learning — route outreach tasks and let the colony learn.
    run_outreach_learning(org, brain, args.rounds)

    print_results(org, result)

    if args.dashboard:
        print("\ndashboard still live — Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass

    return 0 if result.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
