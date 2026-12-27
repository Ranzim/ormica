"""Tests for the top-level Ormica facade."""
import pytest

from ormica import Ormica
from ormica.arbor import DuplicateName, Node, NodeNotFound, SpawnDenied
from ormica.canopy import Canopy, DenyApprover, RiskLevel, RoleRisk
from ormica.mycelium import Mycelium


def test_facade_creates_tree_memory_and_signals():
    org = Ormica("Acme", owner="Founder")
    assert org.name == "Acme"
    assert org.owner == "Founder"
    assert org.root.is_root
    assert len(org) == 1
    assert org.memory is not None
    assert org.signals is not None


def test_spawn_defaults_parent_to_root():
    org = Ormica("Acme")
    child = org.spawn("ops")
    assert child.parent is org.root
    assert child.depth == 1


def test_spawn_accepts_node_or_name_as_parent():
    org = Ormica("Acme")
    ops = org.spawn("ops")
    by_node = org.spawn("sales", under=ops)
    by_name = org.spawn("scout", under="ops")

    assert by_node.parent is ops
    assert by_name.parent is ops


def test_find_returns_first_match_and_raises_for_missing():
    org = Ormica("Acme")
    ops = org.spawn("ops")
    assert org.find("ops") is ops

    with pytest.raises(NodeNotFound):
        org.find("ghost")


def test_find_all_returns_matching_nodes():
    org = Ormica("Acme")
    scout = org.spawn("scout")
    org.spawn("ops")

    matches = org.find_all("scout")
    assert matches == [scout]
    assert org.find_all("ghost") == []


def test_duplicate_name_raises():
    org = Ormica("Acme")
    org.spawn("sales")
    with pytest.raises(DuplicateName):
        org.spawn("sales")


def test_duplicate_name_blocked_across_subtrees():
    org = Ormica("Acme")
    sales = org.spawn("sales")
    org.spawn("analyst", under=sales)
    marketing = org.spawn("marketing")
    with pytest.raises(DuplicateName):
        org.spawn("analyst", under=marketing)  # same name, different parent — still blocked


def test_name_reuse_allowed_after_prune():
    org = Ormica("Acme")
    sales = org.spawn("sales")
    org.prune(sales)
    reborn = org.spawn("sales")  # name is free again after pruning
    assert reborn.name == "sales"


def test_run_rejects_async_brain():
    from ormica.brain import AsyncMockBrain
    org = Ormica("Acme")
    org.task("hi")
    with pytest.raises(TypeError, match="async brain"):
        org.run(brain=AsyncMockBrain("async-bot"))


def test_arun_rejects_sync_brain():
    import asyncio
    from ormica.brain import MockBrain
    org = Ormica("Acme")
    org.task("hi")
    with pytest.raises(TypeError, match="sync brain"):
        asyncio.run(org.arun(brain=MockBrain("sync-bot")))


def test_prune_accepts_node_or_name():
    org = Ormica("Acme")
    org.spawn("ops")
    org.spawn("sales")

    removed = org.prune("ops")
    assert removed == 1
    assert len(org) == 2  # root + sales


def test_write_defaults_author_to_root():
    org = Ormica("Acme")
    entry = org.write("rule", "no overtime")
    assert entry.author == org.root.id

    fetched = org.read("rule")
    assert fetched.value == "no overtime"


def test_write_with_explicit_node_uses_its_id():
    org = Ormica("Acme")
    ops = org.spawn("ops")
    entry = org.write("note", "x", by=ops)
    assert entry.author == ops.id


def test_recall_returns_value_or_default():
    org = Ormica("Acme")
    org.write("k", "v")
    assert org.recall("k") == "v"
    assert org.recall("missing", default=42) == 42


def test_scope_returns_per_node_view():
    org = Ormica("Acme")
    scout = org.spawn("scout")
    view = org.scope(scout)
    view.write("sighting", "northeast")

    entry = org.read("sighting")
    assert entry.author == scout.id


def test_emit_defaults_by_to_root():
    org = Ormica("Acme")
    sig = org.emit("hot_lead", strength=2.0)
    assert sig.sources == {org.root.id}
    assert sig.strength == 2.0


def test_emit_with_node_records_node_as_source():
    org = Ormica("Acme")
    scout = org.spawn("scout")
    sig = org.emit("food", by=scout)
    assert sig.sources == {scout.id}


def test_reinforce_accumulates_via_facade():
    # Fixed clock so stigma decay can't shrink the accumulated strength between
    # reinforce and sense — the assertion is about accumulation, not decay.
    org = Ormica("Acme", memory=Mycelium(clock=lambda: 1000.0))
    a = org.spawn("a")
    b = org.spawn("b")
    org.emit("trail", strength=1.0, by=a)
    org.reinforce("trail", amount=1.0, by=b)

    sensed = org.sense("trail")
    assert sensed.strength == pytest.approx(2.0)
    assert sensed.sources == {a.id, b.id}


def test_top_signals_returns_strongest():
    org = Ormica("Acme")
    org.emit("low", strength=0.5)
    org.emit("hi", strength=5.0)
    top1 = org.top_signals(1)
    assert top1[0].topic == "hi"


def test_iteration_walks_tree_in_dfs_order():
    org = Ormica("HQ")
    a = org.spawn("a")
    org.spawn("a1", under=a)
    org.spawn("b")

    names = [n.name for n in org]
    assert names == ["HQ", "a", "a1", "b"]


def test_contains_accepts_node_and_id():
    org = Ormica("Acme")
    scout = org.spawn("scout")
    assert scout in org
    assert scout.id in org
    assert Node(name="ghost") not in org


def test_canopy_policy_is_enforced_through_facade():
    canopy = Canopy(
        assessor=RoleRisk({"finance": RiskLevel.ROOT}),
        root_approver=DenyApprover(),
    )
    org = Ormica("Acme", owner="Founder", policy=canopy)
    org.spawn("scout")  # AUTO — fine

    with pytest.raises(SpawnDenied):
        org.spawn("finance")  # ROOT — denied


def test_external_mycelium_can_be_injected():
    mem = Mycelium()
    org = Ormica("Acme", memory=mem)
    org.write("k", "v")
    # Signals also write to the same store.
    org.emit("hello", strength=1.0)

    assert org.memory is mem
    assert mem.read("k") is not None
    assert mem.read("stigma/hello") is not None


def test_repr_includes_name_owner_and_size():
    org = Ormica("Acme", owner="Founder")
    org.spawn("a")
    text = repr(org)
    assert "Acme" in text
    assert "Founder" in text
    assert "2" in text


# --- item 1: recall() reads, agent.remember() writes -------------------------


def test_recall_is_a_read_not_a_write():
    """org.recall() must read; agent.remember() writes — opposite operations."""
    from ormica import Agent
    from ormica.brain import MockBrain

    org = Ormica("Acme")
    node = org.spawn("scout")
    agent = Agent(node, MockBrain(replies=["done"]), memory=org.memory)
    agent.remember("note", "found it")           # write via agent
    assert org.recall("note") == "found it"      # read via org
    assert org.recall("missing", default=99) == 99


# --- item 3: auto-save tree with durable backend -----------------------------


def test_auto_save_tree_after_run_with_memory_db(tmp_path):
    """When memory_db is provided, run() auto-saves the tree — no manual save needed."""
    from ormica.brain import MockBrain

    db = str(tmp_path / "colony.db")
    org = Ormica("Acme", memory_db=db)
    org.spawn("sales")
    org.task("hello", dept="sales")
    org.run(brain=MockBrain(replies=["hi"]))

    # A fresh instance using the same DB must be able to restore the tree.
    org2 = Ormica("Acme", memory_db=db)
    assert org2.load_tree()
    assert org2.find("sales") is not None


def test_no_auto_save_without_durable_backend():
    """In-memory backend: auto-save is off — save_tree() is a no-op on in-memory anyway."""
    from ormica.brain import MockBrain

    org = Ormica("Acme")  # no memory_db / memory_path
    assert org._auto_save_tree is False
    org.spawn("scout")
    org.task("hi", dept="scout")
    org.run(brain=MockBrain(replies=["ok"]))  # should not raise


# --- item 4: unknown dept name gives a clear error before the run ------------


def test_run_raises_on_unknown_dept():
    """A typo in dept= must raise ValueError before any task executes."""
    from ormica.brain import MockBrain

    org = Ormica("Acme")
    org.spawn("sales")
    org.task("send email", dept="slaes")  # typo
    with pytest.raises(ValueError, match="slaes"):
        org.run(brain=MockBrain(replies=["ok"]))


def test_run_suggests_closest_match_for_typo():
    from ormica.brain import MockBrain

    org = Ormica("Acme")
    org.spawn("sales")
    org.task("hi", dept="slaes")
    with pytest.raises(ValueError, match="sales"):  # suggestion included
        org.run(brain=MockBrain(replies=["ok"]))


def test_run_empty_target_goes_to_root():
    """Empty target is valid — routes to root agent, not an error."""
    from ormica.brain import MockBrain

    org = Ormica("Acme")
    org.task("hi")  # no dept
    result = org.run(brain=MockBrain(replies=["ok"]))
    assert result.succeeded == 1


# --- depends_on raises on non-dag runner -------------------------------------


def test_run_raises_when_task_has_depends_on():
    """run() ignores depends_on — it must refuse, not silently produce wrong order."""
    from ormica.brain import MockBrain

    org = Ormica("Acme")
    t1 = org.task("step A")
    t2 = org.task("step B")
    t2.depends_on = [t1.id]
    with pytest.raises(ValueError, match="arun_dag"):
        org.run(brain=MockBrain(replies=["a", "b"]))


# --- prune() cleans up orphaned tasks and tools ------------------------------


def test_prune_cancels_pending_tasks_for_removed_agent():
    from ormica.brain import MockBrain

    org = Ormica("Acme")
    sales = org.spawn("sales")
    org.task("send email", dept="sales")

    org.prune(sales)

    # The task was never run, so it should now be failed with a clear reason
    assert org.tasks[0].status == "failed"
    assert "pruned" in org.tasks[0].error


def test_prune_removes_tool_registrations():
    from ormica.brain import MockBrain, tool

    org = Ormica("Acme")
    sales = org.spawn("sales")

    @tool
    def ping() -> str:
        """Returns pong."""
        return "pong"

    org.give_tools(sales, [ping])
    assert len(org.tools_for(sales)) == 1

    org.prune(sales)
    # The node is gone but the internal dict should be clean
    assert sales.id not in org._node_tools


def test_prune_does_not_cancel_done_tasks():
    """Finished tasks stay in the queue — they carry historical results."""
    from ormica.brain import MockBrain

    org = Ormica("Acme")
    sales = org.spawn("sales")
    org.task("hi", dept="sales")
    org.run(brain=MockBrain(replies=["done"]))   # task is now "done"

    org.prune(sales)
    assert org.tasks[0].status == "done"  # untouched


# --- give_tools() deduplication by name -------------------------------------


def test_give_tools_deduplicates_by_name():
    from ormica.brain import tool

    org = Ormica("Acme")
    node = org.spawn("scout")

    @tool
    def ping() -> str:
        """Returns pong."""
        return "pong"

    org.give_tools(node, [ping])
    org.give_tools(node, [ping])  # second call — same tool
    assert len(org.tools_for(node)) == 1


def test_give_tools_allows_different_tools():
    from ormica.brain import tool

    org = Ormica("Acme")
    node = org.spawn("scout")

    @tool
    def ping() -> str:
        """Returns pong."""
        return "pong"

    @tool
    def pong() -> str:
        """Returns ping."""
        return "ping"

    org.give_tools(node, [ping])
    org.give_tools(node, [pong])
    assert len(org.tools_for(node)) == 2


# --- write() author= alias ---------------------------------------------------


def test_write_author_alias():
    org = Ormica("Acme")
    sales = org.spawn("sales")
    entry = org.write("note", "hi", author=sales)
    assert entry.author == sales.id


def test_write_by_and_author_together_raises():
    org = Ormica("Acme")
    sales = org.spawn("sales")
    with pytest.raises(ValueError, match="by= or author="):
        org.write("note", "hi", by=sales, author=sales)
