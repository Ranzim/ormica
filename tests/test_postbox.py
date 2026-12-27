"""Tests for direct agent-to-agent messaging (Postbox)."""
from ormica import Message, Ormica, Postbox
from ormica.agent import Agent
from ormica.arbor import Tree
from ormica.brain import MockBrain
from ormica.mycelium import InMemoryBackend, Mycelium
from ormica.observe import MESSAGE_SENT, CollectObserver, EventBus


def _mem() -> Mycelium:
    return Mycelium(InMemoryBackend())


# --- Postbox core -------------------------------------------------------------


def test_send_and_inbox():
    box = Postbox(_mem())
    box.send("alice", "bob", "hello bob", subject="hi")
    inbox = box.inbox("bob")
    assert len(inbox) == 1
    assert isinstance(inbox[0], Message)
    assert inbox[0].sender == "alice"
    assert inbox[0].body == "hello bob"
    assert box.inbox("alice") == []  # not addressed to alice


def test_unread_and_fetch_marks_read():
    box = Postbox(_mem())
    box.send("a", "b", "one")
    box.send("a", "b", "two")
    assert len(box.unread("b")) == 2
    drained = box.fetch("b")
    assert len(drained) == 2
    assert box.unread("b") == []  # fetch marked them read
    assert len(box.inbox("b")) == 2  # still there, just read


def test_mark_read_persists():
    mem = _mem()
    box = Postbox(mem)
    msg = box.send("a", "b", "hi")
    box.mark_read(msg)
    # A fresh Postbox over the same memory sees it as read.
    assert Postbox(mem).inbox("b")[0].read is True


def test_inbox_sorted_by_time():
    clock = {"t": 100.0}
    box = Postbox(Mycelium(InMemoryBackend(), clock=lambda: clock["t"]))
    box.send("a", "b", "first")
    clock["t"] = 200.0
    box.send("a", "b", "second")
    assert [m.body for m in box.inbox("b")] == ["first", "second"]


# --- replies + threads --------------------------------------------------------


def test_reply_swaps_sender_recipient_and_links():
    box = Postbox(_mem())
    original = box.send("alice", "bob", "can you help?", subject="help")
    reply = box.reply(original, "sure!")
    assert reply.sender == "bob"
    assert reply.recipient == "alice"
    assert reply.in_reply_to == original.id
    assert reply.subject == "Re: help"
    assert box.inbox("alice")[0].body == "sure!"


def test_thread_reconstructs_conversation_across_mailboxes():
    clock = {"t": 0.0}
    box = Postbox(Mycelium(InMemoryBackend(), clock=lambda: clock["t"]))
    m1 = box.send("a", "b", "q1")
    clock["t"] += 1
    m2 = box.reply(m1, "a1")
    clock["t"] += 1
    box.reply(m2, "q2")
    thread = box.thread(m1)
    assert [m.body for m in thread] == ["q1", "a1", "q2"]


# --- Agent shortcuts ----------------------------------------------------------


def _two_agents():
    mem = _mem()
    tree = Tree("HQ")
    a = tree.spawn(tree.root, "alice")
    b = tree.spawn(tree.root, "bob")
    return (
        Agent(a, MockBrain(replies=["x"]), memory=mem),
        Agent(b, MockBrain(replies=["x"]), memory=mem),
        a,
        b,
    )


def test_agent_send_and_inbox():
    alice, bob, a_node, b_node = _two_agents()
    alice.send(b_node, "need the pricing table", subject="pricing")
    got = bob.inbox()
    assert len(got) == 1
    assert got[0].sender == a_node.id
    assert got[0].body == "need the pricing table"


def test_agent_reply_and_fetch():
    alice, bob, a_node, b_node = _two_agents()
    alice.send(b_node, "ping")
    incoming = bob.fetch_messages()
    assert len(incoming) == 1
    bob.reply(incoming[0], "pong")
    assert alice.inbox()[0].body == "pong"
    assert bob.unread() == []  # fetch drained bob's inbox


def test_agent_messaging_noop_without_memory():
    tree = Tree("HQ")
    node = tree.spawn(tree.root, "solo")
    agent = Agent(node, MockBrain(replies=["x"]))  # no memory
    assert agent.send("someone", "hi") is None
    assert agent.inbox() == []


def test_agent_send_emits_event():
    bus = EventBus()
    collector = CollectObserver()
    bus.subscribe(collector)
    alice, bob, a_node, b_node = _two_agents()
    alice.events = bus
    alice.send(b_node, "hello")
    sent = [e for e in collector.events if e.type == MESSAGE_SENT]
    assert len(sent) == 1
    assert sent[0].payload["recipient"] == b_node.id


# --- facade -------------------------------------------------------------------


def test_org_send_and_inbox_by_department_name():
    org = Ormica("Acme")
    org.plant("business")
    # Resolve two real departments by name.
    depts = [n.name for n in org]
    src, dst = depts[1], depts[2]
    org.send(src, dst, "sync up on the launch", subject="launch")
    got = org.inbox(dst)
    assert len(got) == 1
    assert got[0].body == "sync up on the launch"


# --- inbox reaches the agent's prompt -----------------------------------------


def test_inbox_messages_appear_in_act_prompt():
    """Messages sent to an agent must surface in its prompt, not be silently ignored."""
    alice, bob, a_node, b_node = _two_agents()
    alice.send(b_node, "please summarise the Q3 numbers", subject="Q3")

    seen_prompt: list[str] = []

    def capture(messages, **_kw):
        seen_prompt.append(messages[-1].content if isinstance(messages, list) else messages)
        return "done"

    bob.brain = MockBrain(reply_fn=capture)
    bob.act("your task")

    assert seen_prompt, "brain was never called"
    combined = seen_prompt[0]
    assert "please summarise the Q3 numbers" in combined
    assert "Q3" in combined        # subject line
    assert "your task" in combined # original task still present


def test_inbox_messages_appear_in_act_with_tools_prompt():
    """Same guarantee for act_with_tools — messages prefix the tool-loop history."""

    alice, bob, a_node, b_node = _two_agents()
    alice.send(b_node, "urgent: check inventory", subject="inventory")

    seen_first_user: list[str] = []
    calls = [0]

    def capture(messages, **_kw):
        if calls[0] == 0:
            user_msgs = [m for m in messages if m.role == "user"] if isinstance(messages, list) else []
            if user_msgs:
                seen_first_user.append(user_msgs[0].content)
        calls[0] += 1
        return "done"

    from ormica.brain import Tool
    dummy = Tool(name="noop", description="does nothing", fn=lambda: "ok",
                 schema={"type": "object", "properties": {}, "required": []})
    bob.brain = MockBrain(reply_fn=capture)
    bob.act_with_tools("your task", tools=[dummy])

    assert seen_first_user, "brain was never called"
    assert "urgent: check inventory" in seen_first_user[0]
    assert "your task" in seen_first_user[0]


def test_inbox_messages_marked_read_after_act():
    """Messages drained by act() must be marked read — no double-delivery on retry."""
    alice, bob, a_node, b_node = _two_agents()
    alice.send(b_node, "first message")

    bob.act("do something")

    assert bob.unread() == []


def test_messages_do_not_repeat_on_verify_retry():
    """On a verify retry the inbox is already drained — messages must not repeat."""
    from ormica.cortex import Constitution, Rule

    alice, bob, a_node, b_node = _two_agents()
    alice.send(b_node, "context: use metric units")

    prompt_calls: list[str] = []
    attempts = [0]

    def brain_fn(messages, **_kw):
        text = messages if isinstance(messages, str) else (
            next((m.content for m in reversed(messages) if m.role == "user"), "")
        )
        prompt_calls.append(text)
        attempts[0] += 1
        # Fail verify on first attempt, pass on second
        return "bad" if attempts[0] == 1 else "good"

    # A verify rule that rejects "bad"
    rule = Rule(
        name="must_say_good",
        description="Response must not contain 'bad'",
        stage="verify",
        severity="hard",
        check=lambda ctx: "bad" not in getattr(ctx.get("response"), "content", ""),
    )
    bob.constitution = Constitution([rule])
    bob.brain = MockBrain(reply_fn=brain_fn)
    bob.act("the task")

    # First call should have the inbox message; second (retry) should not repeat it
    assert "context: use metric units" in prompt_calls[0]
    assert len(prompt_calls) == 2
    assert "context: use metric units" not in prompt_calls[1]


def test_send_stores_sender_name_in_meta():
    """Sender name must be stored in meta so the receiver sees a name, not a UUID."""
    alice, bob, a_node, b_node = _two_agents()
    alice.send(b_node, "hi")
    msg = bob.inbox()[0]
    assert msg.meta.get("sender_name") == a_node.name
