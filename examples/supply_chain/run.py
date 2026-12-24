"""Supply Chain Colony — full order cycle with self-healing.

A colony of four departments handles one complete order:

  procurement  →  warehouse  →  quality  →  logistics

Each department writes its output to shared memory so the next reads it —
the same hand-off that happens across real supply-chain functions, but
emergent rather than hard-coded. One supplier delivery is marked flaky:
the HealingPolicy retries it automatically. The order ships anyway.

Offline by default (MockBrain). Set a provider key to run with a real LLM:

    python examples/supply_chain/run.py
    python examples/supply_chain/run.py --flaky       # simulate delivery failure
    python examples/supply_chain/run.py --brain gemini
"""
from __future__ import annotations

import argparse

from ormica import Ormica, HealingPolicy, make_brain
from ormica.observe import ConsoleObserver


def build_org(flaky: bool) -> Ormica:
    org = Ormica(
        "Global Widgets Co.",
        owner="COO",
        memory_db="supply_chain.db",
        signals_auto_emit=True,
    )
    org.plant("supply_chain")   # procurement, warehouse, logistics, quality

    # Mark one procurement task as fragile so the heal demo is predictable
    # when --flaky is set. In production this would come from a real API error.
    if flaky:
        org.memory.write(
            "sim/flaky_delivery", True, author=org.root.id
        )
    return org


def queue_order(org: Ormica, order_id: str) -> None:
    """Stage one complete order cycle as four dependent tasks."""

    # Step 1 — procurement sources the components
    org.task(
        f"Source 500 units of Widget-X (order {order_id}) from approved vendors. "
        "Confirm lead time ≤ 5 days and unit price ≤ $4.20.",
        dept="procurement",
        priority="high",
    )

    # Step 2 — warehouse receives and books inventory
    org.task(
        f"Receive inbound delivery for order {order_id}. "
        "Scan barcodes, update inventory ledger, and assign bin locations.",
        dept="warehouse",
        priority="high",
    )

    # Step 3 — quality inspects the batch
    org.task(
        f"Inspect the Widget-X batch for order {order_id}. "
        "Sample 10% of units. Accept if defect rate < 2%, else quarantine.",
        dept="quality",
        priority="normal",
    )

    # Step 4 — logistics ships the order
    org.task(
        f"Ship order {order_id} to customer address on file. "
        "Select carrier (cost vs. 2-day SLA), book pickup, and email tracking.",
        dept="logistics",
        priority="normal",
    )


def print_memory_trail(org: Ormica) -> None:
    """Show what each department left in shared memory — the coordination trail."""
    print("\n--- shared memory (department hand-offs) ---")
    entries = [
        e for e in sorted(org.memory.all(), key=lambda e: e.written_at)
        if not e.key.startswith(("tasks/", "traces/", "stigma/", "sim/"))
    ]
    if not entries:
        print("  (no domain writes — with a real LLM, agents write findings here)")
        return
    for entry in entries:
        snippet = str(entry.value).replace("\n", " ")[:72]
        print(f"  {entry.key:<32} {snippet}")


def print_results(org: Ormica, result) -> None:
    print("\n--- order results ---")
    for task in org.tasks:
        mark = "✓" if task.status == "done" else "✗"
        snippet = (task.result or task.error or "").strip().replace("\n", " ")[:68]
        print(f"  {mark} {task.target:<14} [{task.priority:<6}]  {snippet}")
    h = org.health()
    print(f"\nprocessed={result.processed}  succeeded={result.succeeded}  "
          f"failed={result.failed}  tokens={result.tokens_used}")
    if h["dead_letter"]:
        print(f"dead-letter: {h['dead_letter']} task(s) exhausted retries")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Supply chain colony demo")
    ap.add_argument("--brain", default="mock",
                    help="provider: mock (default), claude, openai, gemini, groq, …")
    ap.add_argument("--flaky", action="store_true",
                    help="simulate a flaky supplier delivery (shows self-healing)")
    ap.add_argument("--order", default="ORD-2024-001",
                    help="order ID to process")
    args = ap.parse_args(argv)

    brain = make_brain(args.brain)
    org = build_org(flaky=args.flaky)
    org.subscribe(ConsoleObserver())

    print(f"colony : {org.name}  ({len(org)} nodes)")
    print(f"brain  : {type(brain).__name__}")
    if args.flaky:
        print("mode   : flaky delivery enabled — self-healing will retry\n")
    else:
        print()

    queue_order(org, args.order)

    # Self-healing: failed tasks retry with backoff; a node that fails
    # circuit_threshold times in a row gets pruned and re-routed to root.
    heal = HealingPolicy(max_retries=2, backoff_base=0.0, circuit_threshold=3)
    result = org.run(brain=brain, heal=heal)

    print_results(org, result)
    print_memory_trail(org)

    return 0 if result.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
