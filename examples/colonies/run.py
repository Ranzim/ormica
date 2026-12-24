"""Colony YAML demo — load and run all five vertical templates.

Shows how to consume a YAML colony file from Python: load it, register it,
plant it, queue a domain-appropriate task, and inspect the result. All five
colonies run offline by default (MockBrain — no key needed).

    python examples/colonies/run.py               # all five colonies
    python examples/colonies/run.py --colony agency      # one colony
    python examples/colonies/run.py --brain claude       # real LLM
"""
from __future__ import annotations

import argparse
from pathlib import Path

from ormica import Ormica, make_brain
from ormica.colony import load_colony

_HERE = Path(__file__).resolve().parent

_COLONIES: list[dict] = [
    {
        "file": "agency.yaml",
        "task": "Draft a 3-bullet positioning brief for the Nike pitch",
        "target": "new-business",
        "db": "colony_agency.db",
    },
    {
        "file": "creator-studio.yaml",
        "task": "Write a 60-second hook script for this week's short-form video",
        "target": "short-form",
        "db": "colony_creator.db",
    },
    {
        "file": "ecommerce-store.yaml",
        "task": "Write a Black Friday email for our top-selling product category",
        "target": "lifecycle",
        "db": "colony_ecommerce.db",
    },
    {
        "file": "restaurant-group.yaml",
        "task": "Draft the weekly specials menu for the north flagship",
        "target": "menu-development",
        "db": "colony_restaurant.db",
    },
    {
        "file": "saas-startup.yaml",
        "task": "Write a one-page technical spec for the new webhook delivery system",
        "target": "backend",
        "db": "colony_saas.db",
    },
]


def run_colony(spec: dict, brain) -> None:
    path = _HERE / spec["file"]
    colony_cls = load_colony(path, register=True)

    org = Ormica(colony_cls.name, memory_db=spec["db"])
    org.plant(colony_cls.name)

    org.task(spec["task"], target=spec["target"], priority="high")

    print(f"\n{'─' * 56}")
    print(f"colony : {colony_cls.name}  ({len(org)} nodes)")
    print(f"task   : {spec['task'][:60]}")
    print(f"target : {spec['target']}")

    result = org.run(brain=brain)

    for t in org.tasks:
        mark = "✓" if t.status == "done" else "✗"
        snippet = (t.result or t.error or "").strip().replace("\n", " ")[:72]
        print(f"  {mark} {snippet or '(no output)'}")

    h = org.health()
    print(f"health : nodes={h['nodes']}  done={h['done']}  failed={h['failed']}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Colony YAML demo — all five verticals")
    ap.add_argument(
        "--colony",
        default=None,
        help="run a single colony by name: agency, creator-studio, "
        "ecommerce-store, restaurant-group, saas-startup",
    )
    ap.add_argument(
        "--brain",
        default="mock",
        help="provider: mock (default), claude, openai, gemini, groq, …",
    )
    args = ap.parse_args(argv)

    brain = make_brain(args.brain)
    print(f"brain  : {type(brain).__name__}")

    specs = _COLONIES
    if args.colony:
        name = args.colony.lower()
        specs = [s for s in _COLONIES if s["file"].startswith(name)]
        if not specs:
            names = [s["file"].removesuffix(".yaml") for s in _COLONIES]
            print(f"unknown colony {name!r}. choose from: {', '.join(names)}")
            return 1

    failed = 0
    for spec in specs:
        try:
            run_colony(spec, brain)
        except Exception as exc:
            print(f"  ✗ {spec['file']}: {exc}")
            failed += 1

    print(f"\n{'─' * 56}")
    print(f"ran {len(specs)} colony / colonies  —  {failed} error(s)")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
