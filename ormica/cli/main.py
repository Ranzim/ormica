"""``ormica`` CLI entry point."""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path
from typing import Optional

from .config import (
    BrainConfig,
    OrmicaConfig,
    StigmaConfig,
    load_config,
    save_config,
)

DEFAULT_CONFIG = Path("ormica.yaml")

# When ``init`` picks a brain type, give the config a model string that
# matches that provider so the file is runnable as-is.
_DEFAULT_MODELS = {
    "mock": "mock",
    "claude": "claude-opus-4-7",
    "openai": "gpt-4o",
    "gemini": "gemini-3.6-flash",
    "ollama": "llama3.2",
    "openrouter": "anthropic/claude-opus-4-7",
    "groq": "llama-3.3-70b-versatile",
    "together": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
    "deepseek": "deepseek-chat",
}


# --- terminal styling (only when stdout is a TTY, so pipes stay clean) ---------

def _color(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if sys.stdout.isatty() else text


def _bold(t: str) -> str: return _color(t, "1")
def _dim(t: str) -> str: return _color(t, "2")
def _gold(t: str) -> str: return _color(t, "38;5;214")
def _green(t: str) -> str: return _color(t, "32")
def _red(t: str) -> str: return _color(t, "31")
def _cyan(t: str) -> str: return _color(t, "36")


# --- command implementations ---------------------------------------------------


def cmd_init(args: argparse.Namespace) -> int:
    out = Path(args.out)
    if out.exists() and not args.force:
        print(f"error: {out} already exists. Use --force to overwrite.", file=sys.stderr)
        return 1

    config = OrmicaConfig(
        name=args.name,
        owner=args.owner,
        industry=args.industry,
        brain=BrainConfig(
            type=args.brain,
            model=_DEFAULT_MODELS[args.brain],
        ),
    )
    save_config(config, out)
    print(f"Wrote {out}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    path = Path(args.config)
    if not path.exists():
        print(
            f"error: {path} not found. Run 'ormica init <name>' first.",
            file=sys.stderr,
        )
        return 1

    config = load_config(path)
    try:
        org = _build_org(config)
        if getattr(args, "preference", None):
            org.preferences = _prefs(args.preference)
        brain = _build_brain(
            config.brain, override=args.brain, async_mode=args.async_
        )
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    # Subscribe a TraceObserver so per-task Thought Trails persist to
    # mycelium under traces/{task_id}. Without persistence configured
    # they survive only for this process, but `ormica trace` can still
    # read them while the same `ormica run` invocation is in scope.
    from ormica.observe import ConsoleObserver, TraceObserver

    org.subscribe(TraceObserver(store=org.memory))
    if not args.quiet:
        org.subscribe(ConsoleObserver())

    for t in config.tasks:
        org.task(t.description, dept=t.dept or t.target, priority=t.priority)

    try:
        if args.async_:
            if args.heal:
                print("note: --heal applies to sync runs only; ignoring for --async",
                      file=sys.stderr)
            result = asyncio.run(
                org.arun(brain=brain, concurrency=args.concurrency)
            )
        else:
            heal = None
            if args.heal:
                from ormica import HealingPolicy

                heal = HealingPolicy.from_preferences(org.preferences)
            result = org.run(brain=brain, heal=heal)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(
        f"processed={result.processed} succeeded={result.succeeded} "
        f"failed={result.failed}"
    )
    for task in org.tasks:
        mark = {"done": _green("[ok]"), "failed": _red("[fail]")}.get(task.status, _dim("[--]"))
        body = task.result or task.error or ""
        target = task.target or "root"
        print(f"  {mark} {_dim('[' + task.priority + ']')} {_cyan(target)}: {body}")
    return 0 if result.failed == 0 else 2


def cmd_status(args: argparse.Namespace) -> int:
    path = Path(args.config)
    if not path.exists():
        print(f"error: {path} not found.", file=sys.stderr)
        return 1

    config = load_config(path)
    try:
        org = _build_org(config)
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    industry = config.industry or "(none)"
    owner = config.owner or "(unset)"
    print(f"name:     {config.name}")
    print(f"owner:    {owner}")
    print(f"industry: {industry}")
    print(f"brain:   {config.brain.type} (model={config.brain.model})")
    print(f"tree ({len(org)} nodes):")
    for node in org:
        indent = "  " * node.depth
        role = node.role or "-"
        print(f"  {indent}- {node.name} [{role}]")
    print(f"tasks defined: {len(config.tasks)}")
    for t in config.tasks:
        target = t.dept or t.target or "root"
        print(f"  - [{t.priority}] {target}: {t.description}")
    return 0


def cmd_colonies(_: argparse.Namespace) -> int:
    from ormica.colony import colonies, get_colony

    for name in colonies():
        cls = get_colony(name)
        print(f"{name}: {cls.description}")
    return 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    """Start the web dashboard. Reads from the same ormica.yaml the other commands use."""
    path = Path(args.config)
    if not path.exists():
        print(f"error: {path} not found.", file=sys.stderr)
        return 1

    config = load_config(path)
    try:
        org = _build_org(config)
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    from ormica.dashboard import serve

    try:
        serve(org, host=args.host, port=args.port)
    except OSError as exc:
        print(f"error: failed to bind {args.host}:{args.port} — {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_rules(args: argparse.Namespace) -> int:
    """List the active Constitution — org-level + per-node rules."""
    path = Path(args.config)
    if not path.exists():
        print(f"error: {path} not found.", file=sys.stderr)
        return 1

    config = load_config(path)
    try:
        org = _build_org(config)
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    org_rules = list(org.constitution) if org.constitution is not None else []
    if org_rules:
        print(f"org-wide rules ({len(org_rules)}):")
        for rule in org_rules:
            print(f"  - [{rule.stage}/{rule.severity}] {rule.name} — {rule.description}")
    else:
        print("org-wide rules: (none)")

    nodes_with_rules = [n for n in org if n.rules]
    if nodes_with_rules:
        print("\nper-node rules:")
        for node in nodes_with_rules:
            print(f"  {node.name} [{node.role or '-'}]:")
            for rule in node.rules:
                print(
                    f"    - [{rule.stage}/{rule.severity}] {rule.name} "
                    f"— {rule.description}"
                )
    else:
        print("\nper-node rules: (none)")
    return 0


def cmd_signals(args: argparse.Namespace) -> int:
    """List stigma trails currently in shared memory, sorted by strength."""
    path = Path(args.config)
    if not path.exists():
        print(f"error: {path} not found.", file=sys.stderr)
        return 1

    config = load_config(path)
    try:
        org = _build_org(config)
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    # --evaporate is a write — do it before listing so the print
    # reflects what the user just chose to keep.
    if getattr(args, "evaporate", False):
        dropped = org.signals.evaporate()
        print(
            f"evaporated {dropped} trail(s) below floor={org.signals.floor}"
        )

    trails = org.signals.trails()
    stored = sum(
        1 for e in org.memory.all() if e.key.startswith(org.signals.KEY_PREFIX)
    )
    decayed = max(stored - len(trails), 0)
    target = config.memory_db or config.memory_file or "(in-memory only)"

    if not trails:
        if stored == 0:
            print(
                f"no signals found — nothing has been emitted. "
                f"(backend: {target}; set stigma.auto_emit: true in {args.config} "
                f"to reinforce trails on every task)"
            )
        else:
            print(
                f"no live signals — {stored} stored trail(s) all decayed below "
                f"floor={org.signals.floor} (half_life={org.signals.half_life}s, "
                f"backend: {target})"
            )
        return 0

    suffix = f" ({decayed} decayed)" if decayed > 0 else ""
    print(f"{len(trails)} live signal(s){suffix}:")
    print(f"  {'topic':<24}  {'strength':>10}  sources")
    for s in trails[: args.top]:
        sources = ",".join(sorted(s.sources)) if s.sources else "-"
        print(f"  {s.topic:<24}  {s.strength:>10.3f}  {sources}")
    return 0


def cmd_trace(args: argparse.Namespace) -> int:
    """Dump a stored Thought Trail for a task by id."""
    path = Path(args.config)
    if not path.exists():
        print(f"error: {path} not found.", file=sys.stderr)
        return 1

    config = load_config(path)
    try:
        org = _build_org(config)
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    trace = org.trace_for(args.task_id)
    if trace is None:
        backend = config.memory_db or config.memory_file or "(in-memory only)"
        print(
            f"no trace found for task_id={args.task_id!r}. "
            f"Backend: {backend}",
            file=sys.stderr,
        )
        return 1

    if args.format == "json":
        from ormica.observe import trace_to_json
        print(trace_to_json(trace))
        return 0

    print(f"task_id:     {trace.task_id}")
    print(f"target:      {trace.target or '(root)'}")
    print(f"description: {trace.description}")
    print(f"status:      {trace.status}")
    if trace.error:
        print(f"error:       {trace.error}")
    if trace.result:
        print(f"result:      {trace.result}")
    # `--full` disables truncation entirely (negative width is the sentinel).
    # Otherwise honour `--width` (default 80). Both controls only affect the
    # text format; JSON output is always full content.
    width = -1 if getattr(args, "full", False) else getattr(args, "width", 80)
    print(f"think calls: {len(trace.entries)}")
    for i, entry in enumerate(trace.entries, start=1):
        print(f"\n  [{i}] tokens={entry.tokens_used} tools={entry.tool_names or '-'}")
        if entry.system:
            print(f"      system: {_truncate(entry.system, width)}")
        for msg in entry.messages:
            content = _truncate(str(msg.get("content", "")), width)
            print(f"      {msg.get('role', '?'):<8} {content}")
        if entry.response_content:
            print(f"      → {_truncate(entry.response_content, width)}")
    # `warnings:` (soft-rule violations) — surface here so the auditor sees
    # them without having to round-trip through JSON. Always full-length;
    # the messages are usually short and matter for governance review.
    if trace.warnings:
        print(f"\nwarnings ({len(trace.warnings)}):")
        for w in trace.warnings:
            print(
                f"  - {w.get('rule', '?')}  [{w.get('stage', '?')}]  "
                f"{w.get('reason', '')}"
            )
    return 0


def _truncate(s: str, n: int) -> str:
    """Truncate to ``n`` chars with an ellipsis. Pass ``-1`` for no truncation."""
    if n < 0 or len(s) <= n:
        return s
    return s[: n - 1] + "…"


def cmd_export(args: argparse.Namespace) -> int:
    """Bulk export every stored Thought Trail as JSONL or CSV."""
    path = Path(args.config)
    if not path.exists():
        print(f"error: {path} not found.", file=sys.stderr)
        return 1

    config = load_config(path)
    try:
        org = _build_org(config)
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    # Pull every persisted trace via the trace_for path so backend wrappers
    # all kick in consistently.
    task_ids: list[str] = [
        e.key.split("/", 1)[1]
        for e in org.memory.all()
        if e.key.startswith("traces/")
    ]
    traces = [t for t in (org.trace_for(tid) for tid in task_ids) if t is not None]

    from ormica.observe import (
        traces_to_csv_detail,
        traces_to_csv_summary,
        traces_to_jsonl,
    )

    if args.format == "json":
        body = traces_to_jsonl(traces)
    elif args.mode == "detail":
        body = traces_to_csv_detail(traces)
    else:
        body = traces_to_csv_summary(traces)

    if args.out and args.out != "-":
        Path(args.out).write_text(body)
        print(
            f"wrote {len(traces)} trace(s) to {args.out} "
            f"({args.format}{'/' + args.mode if args.format == 'csv' else ''})",
            file=sys.stderr,
        )
    else:
        sys.stdout.write(body)
        if not body.endswith("\n"):
            sys.stdout.write("\n")
    return 0


# --- helpers ------------------------------------------------------------------


def _build_org(config: OrmicaConfig):
    from ormica import Ormica

    constitution = None
    if config.constitution is not None and (
        config.constitution.rules or config.constitution.packs
    ):
        from ormica.cortex.loader import build_constitution
        from ormica.cortex.packs import load_pack

        # Packs first, inline rules appended — inline can layer on top of
        # a pack (e.g. add max_tokens to an FTC pack) but cannot remove
        # a pack's rules. That's the intended composition direction.
        all_specs: list = []
        for pack_ref in config.constitution.packs:
            all_specs.extend(load_pack(pack_ref))
        all_specs.extend(config.constitution.rules)
        constitution = build_constitution(all_specs)

    stigma_cfg = config.stigma or StigmaConfig()
    org = Ormica(
        config.name,
        owner=config.owner,
        max_depth=config.max_depth,
        memory_path=config.memory_file or None,
        memory_db=config.memory_db or None,
        signals_half_life=stigma_cfg.half_life,
        signals_floor=stigma_cfg.floor,
        signals_auto_emit=stigma_cfg.auto_emit,
        signals_auto_evaporate=stigma_cfg.auto_evaporate,
        constitution=constitution,
    )
    if config.industry:
        industry = config.industry
        if industry.endswith((".yaml", ".yml")) or "/" in industry or "\\" in industry:
            from ormica.colony import load_colony

            colony_cls = load_colony(industry, register=True)
            org.plant(colony_cls.name)
        else:
            org.plant(industry)

    if config.node_rules:
        from ormica.cortex.loader import build_rule

        by_name: dict[str, list] = {}
        for node in org:
            by_name.setdefault(node.name, []).append(node)
        for node_name, specs in config.node_rules.items():
            targets = by_name.get(node_name)
            if not targets:
                available = ", ".join(sorted(by_name)) or "(none)"
                raise ValueError(
                    f"node_rules: no node named {node_name!r}. "
                    f"Available: {available}"
                )
            rules = [build_rule(spec) for spec in specs]
            for node in targets:
                node.rules.extend(rules)
    return org


def _build_brain(
    brain_config: BrainConfig,
    *,
    override: Optional[str] = None,
    async_mode: bool = False,
):
    type_name = (override or brain_config.type).lower()
    # When overriding the type, the configured model probably belongs to the
    # old provider — fall back to the new provider's default instead.
    model = (
        _DEFAULT_MODELS.get(type_name, brain_config.model)
        if override is not None
        else brain_config.model
    )

    if type_name == "mock":
        if async_mode:
            from ormica.brain import AsyncMockBrain

            return AsyncMockBrain(replies=brain_config.replies or ["ok"])
        from ormica.brain import MockBrain

        return MockBrain(replies=brain_config.replies or ["ok"])
    if type_name == "claude":
        if async_mode:
            from ormica.brain import AsyncClaudeBrain

            return AsyncClaudeBrain(model=model or _DEFAULT_MODELS["claude"])
        from ormica.brain import ClaudeBrain

        return ClaudeBrain(model=model or _DEFAULT_MODELS["claude"])
    if type_name == "openai":
        if async_mode:
            from ormica.brain import AsyncGPTBrain

            return AsyncGPTBrain(model=model or _DEFAULT_MODELS["openai"])
        from ormica.brain import GPTBrain

        return GPTBrain(model=model or _DEFAULT_MODELS["openai"])
    # OpenAI-compatible providers route through UniversalBrain with a base_url.
    _OPENAI_COMPAT = {
        "ollama":     "http://localhost:11434/v1",
        "openrouter": "https://openrouter.ai/api/v1",
        "groq":       "https://api.groq.com/openai/v1",
        "together":   "https://api.together.xyz/v1",
        "deepseek":   "https://api.deepseek.com/v1",
    }
    # Each provider documents its own env var (see ormica/brain/providers.py).
    # Without this map the OpenAI SDK would silently fall back to
    # OPENAI_API_KEY for every provider, contradicting the docs.
    _PROVIDER_ENV_VARS = {
        "openrouter": "OPENROUTER_API_KEY",
        "groq":       "GROQ_API_KEY",
        "together":   "TOGETHER_API_KEY",
        "deepseek":   "DEEPSEEK_API_KEY",
    }
    if type_name in _OPENAI_COMPAT:
        base_url = _OPENAI_COMPAT[type_name]
        if type_name == "ollama":
            # Ollama ignores the key but the OpenAI SDK requires a non-empty
            # string. Match what ormica.brain.providers.ollama_brain does.
            api_key: Optional[str] = "ollama"
        else:
            env_var = _PROVIDER_ENV_VARS.get(type_name)
            # Prefer the provider's documented env var; fall back to
            # OPENAI_API_KEY so users who already wired things that way
            # (and the case where the provider isn't in the map) still work.
            api_key = (os.environ.get(env_var) if env_var else None) \
                or os.environ.get("OPENAI_API_KEY")
        if async_mode:
            from ormica.brain import AsyncUniversalBrain

            return AsyncUniversalBrain(
                model=model or _DEFAULT_MODELS[type_name],
                base_url=base_url,
                api_key=api_key,
            )
        from ormica.brain import UniversalBrain

        return UniversalBrain(
            model=model or _DEFAULT_MODELS[type_name],
            base_url=base_url,
            api_key=api_key,
        )
    if type_name == "gemini":
        if async_mode:
            from ormica.brain import AsyncGeminiBrain

            return AsyncGeminiBrain(model=model or _DEFAULT_MODELS["gemini"])
        from ormica.brain import GeminiBrain

        return GeminiBrain(model=model or _DEFAULT_MODELS["gemini"])
    raise ValueError(
        f"unknown brain type: {type_name!r} "
        f"(expected one of: mock, claude, openai, gemini, ollama, openrouter, groq, together, deepseek)"
    )


_BRAIN_CHOICES = [
    "mock", "claude", "openai", "gemini",
    "ollama", "openrouter", "groq", "together", "deepseek",
]


def _prefs(name: Optional[str]):
    """Map a --preference name to a Preferences preset."""
    from ormica import Preferences

    return {
        "cost": Preferences.cost_saver,
        "quality": Preferences.quality_first,
        "speed": Preferences.fastest,
        "balanced": Preferences.balanced,
    }.get(name or "balanced", Preferences.balanced)()


def _standalone_brain(brain_type: str, model: Optional[str]):
    """Build a brain for the no-config quick commands (ask / solve)."""
    cfg = BrainConfig(type=brain_type, model=model or _DEFAULT_MODELS.get(brain_type, ""))
    return _build_brain(cfg, override=None)


def cmd_ask(args: argparse.Namespace) -> int:
    """Run a single prompt through a fresh colony — the 10-second quick start."""
    from ormica import Ormica

    try:
        brain = _standalone_brain(args.brain, args.model)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    org = Ormica("ormica", preferences=_prefs(args.preference))
    if args.target:
        org.spawn(args.target, role=args.target)
    try:
        print(org.ask(args.prompt, brain=brain, target=args.target or None))
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_solve(args: argparse.Namespace) -> int:
    """Decompose a goal via recursive delegation (respects --preference)."""
    from ormica import Ormica

    try:
        brain = _standalone_brain(args.brain, args.model)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    org = Ormica("ormica", preferences=_prefs(args.preference))
    try:
        print(org.solve(args.goal, brain=brain, max_tokens=args.max_tokens).content)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_doctor(_: argparse.Namespace) -> int:
    """Check the environment: version, provider SDKs, keys (presence only), sandbox."""
    import platform
    import warnings

    from ormica import __version__

    print(_bold(_gold("🐜 ormica doctor")))
    print(f"  ormica   {_cyan(__version__)}")
    print(f"  python   {platform.python_version()}  ({platform.system()})")
    print(_bold("  provider SDKs:"))
    for mod, label in (
        ("anthropic", "claude"),
        ("openai", "openai / universal (ollama, groq, …)"),
        ("google.generativeai", "gemini"),
    ):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")   # SDKs may warn on import; keep output clean
                __import__(mod)
            mark = _green("ok")
        except ImportError:
            mark = _dim("--")
        print(f"    [{mark}] {label}")
    print(_bold("  API keys (presence only — values never shown):"))
    for env in (
        "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY",
        "OPENROUTER_API_KEY", "GROQ_API_KEY", "TOGETHER_API_KEY", "DEEPSEEK_API_KEY",
    ):
        flag = _green("set") if os.environ.get(env) else _dim(" — ")
        print(f"    {flag}  {env}")
    box = "available" if os.name == "posix" else "unavailable"
    print(f"  sandbox (POSIX code execution): {_green(box) if os.name == 'posix' else _dim(box)}")
    return 0


def cmd_version(_: argparse.Namespace) -> int:
    from ormica import __version__

    print(__version__)
    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    """Reload persisted tasks and re-run whatever didn't finish."""
    path = Path(args.config)
    if not path.exists():
        print(f"error: {path} not found. Run 'ormica init <name>' first.", file=sys.stderr)
        return 1
    config = load_config(path)
    try:
        org = _build_org(config)
        brain = _build_brain(config.brain, override=args.brain, async_mode=args.async_)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    from ormica.observe import ConsoleObserver, TraceObserver

    org.subscribe(TraceObserver(store=org.memory))
    if not args.quiet:
        org.subscribe(ConsoleObserver())

    kwargs = {"retry_failed": args.retry_failed}
    if args.async_:
        result = asyncio.run(org.resume(brain=brain, concurrency=args.concurrency, **kwargs))
    else:
        result = org.resume(brain=brain, **kwargs)
    print(result.summary())
    return 0 if result.failed == 0 else 2


def cmd_worker(args: argparse.Namespace) -> int:
    """Join a shared colony as a distributed worker draining its queue."""
    path = Path(args.config)
    if not path.exists():
        print(f"error: {path} not found. Run 'ormica init <name>' first.", file=sys.stderr)
        return 1
    config = load_config(path)
    try:
        org = _build_org(config)
        brain = _build_brain(config.brain, override=args.brain)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    # seed the shared queue with the config's tasks (idempotent across workers)
    for t in config.tasks:
        org.task(t.description, dept=t.dept or t.target, priority=t.priority)
    try:
        result = org.run_worker(
            brain=brain,
            worker_id=args.id,
            lease_ttl=args.lease_ttl,
            idle_rounds=args.idle_rounds,
            poll=args.poll,
            heartbeat=not args.no_heartbeat,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"{args.id}: {result.summary()}")
    return 0 if result.failed == 0 else 2


def cmd_plan(args: argparse.Namespace) -> int:
    """Decompose a goal into a plan and print it — without running anything."""
    from ormica import Ormica

    try:
        brain = _standalone_brain(args.brain, args.model)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    org = Ormica("ormica")
    try:
        plan = org.plan(args.goal, brain=brain, max_depth=args.max_depth, max_tokens=args.max_tokens)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(plan.pretty())
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    """Serve a colony as an MCP server over stdio.

    Any MCP client (including Claude) can then hand this colony a goal via the
    ``ormica_ask`` / ``ormica_solve`` tools. The JSON-RPC channel is stdout, so
    startup notices go to stderr only.
    """
    from ormica import Ormica
    from ormica.mcp import serve_stdio

    path = Path(args.config)
    if path.exists():
        try:
            org = _build_org(load_config(path))
        except Exception as exc:  # noqa: BLE001
            print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
    else:
        org = Ormica("mcp-colony")
    try:
        brain = _standalone_brain(args.brain, args.model)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"ormica MCP server on stdio (brain={args.brain}). Connect an MCP client; Ctrl+C to stop.",
          file=sys.stderr)
    serve_stdio(org, brain)
    return 0


def cmd_health(args: argparse.Namespace) -> int:
    """Show a colony's health snapshot (from its persisted state)."""
    path = Path(args.config)
    if not path.exists():
        print(f"error: {path} not found. Run 'ormica init <name>' first.", file=sys.stderr)
        return 1
    try:
        org = _build_org(load_config(path))
        org.load_tasks()
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    h = org.health()
    print(_bold(_gold(f"🐜 {org.name}")) + _dim("  health"))
    color = {"done": _green, "failed": _red, "dead": _red, "dead_letter": _red}
    for k in ("nodes", "tasks", "done", "failed", "dead", "pending", "dead_letter"):
        val = str(h[k])
        val = color[k](val) if k in color and h[k] else val
        print(f"  {_dim(k.ljust(12))} {val}")
    return 0


# --- parser + entry point -----------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ormica",
        description="Run self-organizing AI agent colonies.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="Create a starter ormica.yaml")
    init.add_argument("name", help="Organization name")
    init.add_argument("--owner", default="", help="Owner / human-in-the-loop")
    init.add_argument(
        "--industry",
        default="business",
        help="Colony to plant (run 'ormica colonies' to list)",
    )
    init.add_argument("--out", default=str(DEFAULT_CONFIG), help="Config file path")
    init.add_argument("--force", action="store_true", help="Overwrite existing file")
    init.add_argument(
        "--brain",
        default="mock",
        choices=[
            "mock", "claude", "openai", "gemini",
            "ollama", "openrouter", "groq", "together", "deepseek",
        ],
        help="Default brain type for the new config",
    )
    init.set_defaults(func=cmd_init)

    run = sub.add_parser("run", help="Run the colony's pending tasks")
    run.add_argument("--config", default=str(DEFAULT_CONFIG))
    run.add_argument(
        "--brain",
        default=None,
        choices=[
            "mock", "claude", "openai", "gemini",
            "ollama", "openrouter", "groq", "together", "deepseek",
        ],
        help="Override the brain type from config",
    )
    run.add_argument(
        "--async",
        dest="async_",
        action="store_true",
        help="Run tasks concurrently via the async runner",
    )
    run.add_argument(
        "--concurrency",
        type=int,
        default=5,
        help="Max concurrent tasks when --async is set (default 5)",
    )
    run.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress the live event ticker (task start/done, soft rule fires)",
    )
    run.add_argument(
        "--preference",
        default=None,
        choices=["balanced", "cost", "quality", "speed"],
        help="Objective that biases decomposition / verify effort",
    )
    run.add_argument(
        "--heal",
        action="store_true",
        help="Self-heal: retry failed tasks, break circuits, dead-letter (sync only)",
    )
    run.set_defaults(func=cmd_run)

    resume = sub.add_parser("resume", help="Reload persisted tasks and re-run the unfinished")
    resume.add_argument("--config", default=str(DEFAULT_CONFIG))
    resume.add_argument("--brain", default=None, choices=_BRAIN_CHOICES,
                        help="Override the brain type from config")
    resume.add_argument("--retry-failed", dest="retry_failed", action="store_true",
                        help="Also re-run tasks that previously failed")
    resume.add_argument("--async", dest="async_", action="store_true")
    resume.add_argument("--concurrency", type=int, default=5)
    resume.add_argument("--quiet", action="store_true")
    resume.set_defaults(func=cmd_resume)

    worker = sub.add_parser("worker", help="Join a shared colony as a distributed worker")
    worker.add_argument("--id", required=True, help="Unique worker id")
    worker.add_argument("--config", default=str(DEFAULT_CONFIG))
    worker.add_argument("--brain", default=None, choices=_BRAIN_CHOICES,
                        help="Override the brain type from config")
    worker.add_argument("--lease-ttl", dest="lease_ttl", type=float, default=30.0,
                        help="Seconds a claimed task is protected (default 30)")
    worker.add_argument("--idle-rounds", dest="idle_rounds", type=int, default=1,
                        help="Empty polls before the worker exits (default 1)")
    worker.add_argument("--poll", type=float, default=0.0,
                        help="Seconds between empty polls (default 0)")
    worker.add_argument("--no-heartbeat", dest="no_heartbeat", action="store_true",
                        help="Disable lease renewal for long tasks")
    worker.set_defaults(func=cmd_worker)

    plan = sub.add_parser("plan", help="Decompose a goal into a plan (preview, no run)")
    plan.add_argument("goal", help="The goal to decompose")
    plan.add_argument("--brain", default="mock", choices=_BRAIN_CHOICES)
    plan.add_argument("--model", default=None, help="Override the model for the brain")
    plan.add_argument("--max-depth", dest="max_depth", type=int, default=1,
                      help="How many levels to decompose (default 1)")
    plan.add_argument("--max-tokens", dest="max_tokens", type=int, default=1024)
    plan.set_defaults(func=cmd_plan)

    status = sub.add_parser("status", help="Show the org's structure and defined tasks")
    status.add_argument("--config", default=str(DEFAULT_CONFIG))
    status.set_defaults(func=cmd_status)

    col = sub.add_parser("colonies", help="List available colonies")
    col.set_defaults(func=cmd_colonies)

    dash = sub.add_parser(
        "dashboard",
        help="Start the web dashboard (stdlib-only HTTP server, view-only + live events)",
    )
    dash.add_argument("--config", default=str(DEFAULT_CONFIG))
    dash.add_argument("--port", type=int, default=8000, help="default 8000")
    dash.add_argument(
        "--host",
        default="127.0.0.1",
        help="default 127.0.0.1 (use 0.0.0.0 to expose on LAN — there is no auth)",
    )
    dash.set_defaults(func=cmd_dashboard)

    rules = sub.add_parser(
        "rules",
        help="List the active Constitution — org-level + per-node rules",
    )
    rules.add_argument("--config", default=str(DEFAULT_CONFIG))
    rules.set_defaults(func=cmd_rules)

    signals = sub.add_parser(
        "signals",
        help="List stigma trails currently in shared memory, sorted by strength",
    )
    signals.add_argument("--config", default=str(DEFAULT_CONFIG))
    signals.add_argument("--top", type=int, default=20, help="Limit to top N (default 20)")
    signals.add_argument(
        "--evaporate",
        action="store_true",
        help="Drop trails whose decayed strength is below floor before listing. "
        "Useful when a persistent backend has accumulated stale trails across runs.",
    )
    signals.set_defaults(func=cmd_signals)

    trace = sub.add_parser(
        "trace",
        help="Dump a stored Thought Trail for a task by id",
    )
    trace.add_argument("task_id")
    trace.add_argument("--config", default=str(DEFAULT_CONFIG))
    trace.add_argument(
        "--format",
        default="text",
        choices=["text", "json"],
        help=(
            "Output format. text (default) truncates long fields per --width; "
            "json always preserves full content."
        ),
    )
    trace.add_argument(
        "--width",
        type=int,
        default=80,
        help=(
            "Truncation width for the text format (default 80). "
            "Has no effect on --format json."
        ),
    )
    trace.add_argument(
        "--full",
        action="store_true",
        help=(
            "Disable truncation in the text format — show full system prompts, "
            "messages, and responses. Equivalent to --width -1. Useful when "
            "inspecting injected stigma signals or long compliance blocks."
        ),
    )
    trace.set_defaults(func=cmd_trace)

    export = sub.add_parser(
        "export",
        help="Bulk export every stored Thought Trail as JSONL or CSV",
    )
    export.add_argument("--config", default=str(DEFAULT_CONFIG))
    export.add_argument(
        "--format",
        default="json",
        choices=["json", "csv"],
        help="json → JSON Lines (one trace per line); csv → CSV (see --mode)",
    )
    export.add_argument(
        "--mode",
        default="summary",
        choices=["summary", "detail"],
        help="CSV shape — summary (1 row/task) or detail (1 row/think call). Ignored when --format=json.",
    )
    export.add_argument(
        "--out",
        default="-",
        help="Output path, or '-' for stdout (default).",
    )
    export.set_defaults(func=cmd_export)

    # --- quick, config-free commands for fast onboarding ---
    ask = sub.add_parser("ask", help="Run one prompt through a colony and print the answer")
    ask.add_argument("prompt", help="The prompt to send")
    ask.add_argument("--brain", default="mock", choices=_BRAIN_CHOICES)
    ask.add_argument("--model", default=None, help="Override the model for the brain")
    ask.add_argument("--target", default="", help="Route to a named node (spawned if new)")
    ask.add_argument(
        "--preference", default="balanced",
        choices=["balanced", "cost", "quality", "speed"],
        help="Objective that biases how hard the colony verifies/decomposes",
    )
    ask.set_defaults(func=cmd_ask)

    solve = sub.add_parser("solve", help="Decompose a goal via recursive delegation")
    solve.add_argument("goal", help="The goal to solve")
    solve.add_argument("--brain", default="mock", choices=_BRAIN_CHOICES)
    solve.add_argument("--model", default=None, help="Override the model for the brain")
    solve.add_argument(
        "--preference", default="balanced",
        choices=["balanced", "cost", "quality", "speed"],
        help="Objective that biases decomposition depth / fan-out",
    )
    solve.add_argument("--max-tokens", type=int, default=1024, dest="max_tokens")
    solve.set_defaults(func=cmd_solve)

    doctor = sub.add_parser("doctor", help="Check environment: SDKs, keys, sandbox")
    doctor.set_defaults(func=cmd_doctor)

    ver = sub.add_parser("version", help="Print the installed ormica version")
    ver.set_defaults(func=cmd_version)

    health = sub.add_parser("health", help="Show a colony's health snapshot")
    health.add_argument("--config", default=str(DEFAULT_CONFIG))
    health.set_defaults(func=cmd_health)

    mcp = sub.add_parser("mcp", help="Serve a colony as an MCP server over stdio")
    mcp.add_argument("--config", default=str(DEFAULT_CONFIG),
                     help="Colony config to serve (falls back to a fresh colony)")
    mcp.add_argument("--brain", default="mock", choices=_BRAIN_CHOICES)
    mcp.add_argument("--model", default=None, help="Override the model for the brain")
    mcp.set_defaults(func=cmd_mcp)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
