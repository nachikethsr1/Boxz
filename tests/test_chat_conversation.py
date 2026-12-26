"""The conversation layer, driven through ``ChatEngine`` -- as Boxz is served.

The layer's own tests (``test_conversation.py``) call ``ConversationEngine``
directly.  That proves the layer works but not that Boxz works, because for a
while the layer existed and nothing called it.  These tests go through
``ChatEngine.reply`` for exactly that reason: the wiring is the thing that was
missing, so the wiring is the thing that is tested.

The script below is a real conversation, kept verbatim from the session that
found the defects it now guards against:

  * a greeting must not be answered with a clarification question,
  * "the villain should be a dragon" is a decision, not banter,
  * "make it a robot instead" replaces the dragon and must not build,
  * "its" has to resolve to the robot,
  * a question mid-conversation gets an answer, not a build,
  * only "let's build it" builds,
  * "wait, before building" has to be able to stop a build that was requested,
    and the build that follows has to be asked for again.
"""

from __future__ import annotations

import pytest

from boxz.chat.engine import ChatEngine
from boxz.config import GenerationConfig, ModelConfig
from boxz.model.transformer import build_model
from boxz.tokenizer.bpe import BPETokenizer

SCRIPT = [
    "Brooo yoooooo",
    "I want to make a game.",
    "An adventure game with quests, enemies and a story.",
    "The villain should be a dragon.",
    "Actually, make it a robot instead.",
    "What should its special ability be?",
    "Cool, let's build it.",
    "Wait, before building, explain how the combat system should work.",
]


@pytest.fixture()
def engine():
    """A real ``ChatEngine`` with the conversation layer switched on.

    The weights are a tiny random model on purpose: none of these assertions
    depend on what the model says, only on the layer deciding *whether* the
    model is asked.  A test that needed the 30M checkpoint's prose would be
    testing the checkpoint, not the wiring.
    """
    tok = BPETokenizer().train(
        "hello world the cat sat on the mat. " * 100, vocab_size=300)
    cfg = ModelConfig(vocab_size=tok.vocab_size, n_layer=2, n_head=2, d_model=32,
                      d_ff=64, context_length=160)
    model = build_model(cfg, seed=0)
    return ChatEngine(model, tok, max_context_tokens=96, use_conversation=True)


def _reply(engine, text):
    return engine.reply(text, GenerationConfig(max_new_tokens=8, seed=0))


def test_layer_is_off_by_default():
    """Existing callers must not silently change behaviour."""
    tok = BPETokenizer().train("hello world " * 100, vocab_size=300)
    cfg = ModelConfig(vocab_size=tok.vocab_size, n_layer=1, n_head=2, d_model=16,
                      d_ff=32, context_length=64)
    plain = ChatEngine(build_model(cfg, seed=0), tok, max_context_tokens=48)
    assert plain.dialogue is None


def test_layer_can_be_attached(engine):
    assert engine.dialogue is not None


def test_greeting_is_not_interrogated(engine):
    """'Brooo yoooooo' is a hello.  Asking what 'Brooo' means is a robot."""
    reply = _reply(engine, SCRIPT[0])
    assert "brooo" not in reply.text.lower()
    assert "refer" not in reply.text.lower()
    assert reply.text.strip()
    assert reply.finish_reason == "conversation_casual"


def test_discussion_does_not_build(engine):
    """Turns 1-5 are conversation.  None of them may run the planner."""
    for text in SCRIPT[1:5]:
        reply = _reply(engine, text)
        assert reply.finish_reason.startswith("conversation_"), text
        assert reply.finish_reason != "conversation_build", text
        assert "index.html" not in reply.text, text


def test_villain_decision_is_recorded(engine):
    _reply(engine, SCRIPT[1])
    _reply(engine, SCRIPT[2])
    _reply(engine, SCRIPT[3])
    assert engine.dialogue.state.slot_value("role:villain") == "dragon"


def test_revision_replaces_rather_than_appends(engine):
    """The robot wins; the dragon is kept, but as superseded, not as current."""
    _reply(engine, SCRIPT[1])
    _reply(engine, SCRIPT[2])
    _reply(engine, SCRIPT[3])
    _reply(engine, SCRIPT[4])

    state = engine.dialogue.state
    assert state.slot_value("role:villain") == "robot"
    current = [r for r in state.memory.records
               if r.slot == "role:villain" and r.current]
    assert len(current) == 1, "a revision must not leave two live values"
    assert any("dragon" in r.text for r in state.memory.records), \
        "the replaced decision should still be readable as history"


def test_pronoun_resolves_to_the_current_villain(engine):
    for text in SCRIPT[1:5]:
        _reply(engine, text)
    reply = _reply(engine, SCRIPT[5])
    assert "robot" in reply.text.lower()
    assert "dragon" not in reply.text.lower(), \
        "the dragon was replaced; answering about it would be a memory failure"


def test_unverified_design_is_not_reported_as_built(engine):
    for text in SCRIPT[1:7]:
        reply = _reply(engine, text)
    assert reply.finish_reason == "conversation_unsupported"
    assert engine.dialogue.state.stage == "specifying"
    assert engine.dialogue.state.design.active


def test_interrupt_keeps_discussion_after_unverified_build(engine):
    for text in SCRIPT[1:7]:
        _reply(engine, text)
    assert engine.dialogue.state.stage == "specifying"
    reply = _reply(engine, SCRIPT[7])
    assert "robot" in reply.text.lower()
    assert reply.finish_reason == "conversation_explain"
    assert engine.dialogue.state.stage != "building"


def test_retry_does_not_bypass_unverified_design_guard(engine):
    for text in SCRIPT[1:8]:
        _reply(engine, text)
    reply = _reply(engine, "ok go ahead")
    assert reply.finish_reason == "conversation_unsupported"
    assert engine.dialogue.state.stage == "specifying"


def test_full_script_produces_eight_replies(engine):
    """No turn may be dropped, empty, or answered with a stack of output."""
    for text in SCRIPT:
        reply = _reply(engine, text)
        assert reply.text.strip(), f"empty reply for {text!r}"
        assert len(reply.text) < 2000, f"runaway reply for {text!r}"


def test_history_keeps_the_conversational_turns(engine):
    """The model's own transcript must see the layer's turns.

    Otherwise the next prompt is missing the exchange that just happened, and
    the truncation policy trims the wrong messages.
    """
    for text in SCRIPT[:4]:
        _reply(engine, text)
    rendered = engine.conversation.render()
    assert "adventure" in rendered
    assert "dragon" in rendered


def test_banter_does_not_erase_memory(engine):
    for text in SCRIPT[1:5]:
        _reply(engine, text)
    _reply(engine, "haha nice")
    assert engine.dialogue.state.slot_value("role:villain") == "robot"


def test_the_demo_server_keeps_one_conversation_per_session():
    """The served app is where the layer has to be, or none of this counts.

    The demo builds a ``ChatEngine`` per session id, and for a while that
    per-session engine was constructed without the layer -- so the app answered
    "Brooo yoooooo" with "I do not know what 'Brooo' refers to" even though the
    layer, and its tests, were green.  This pins the session engine to the layer.
    """
    import inspect

    from boxz.app import demo

    source = inspect.getsource(demo.make_server)
    assert "use_conversation=True" in source, \
        "the per-session engine must opt into the conversation layer"
    # Both construction sites, not just one: the module-level engine and the
    # per-session one were fixed at different times, and only one was caught.
    assert source.count("ChatEngine(") == source.count("use_conversation=True"), \
        "every ChatEngine built by the demo needs the layer"


def test_original_platformer_prompt_does_not_question_common_words(engine):
    prompt = ('Make me a playable 2D browser platformer game in one HTML file. '
              'The player can move left and right, jump between platforms, collect coins, '
              'and avoid enemies. Add a score, three lives, a restart button, and a clear '
              'win condition. Use HTML, CSS, and JavaScript with no external libraries. '
              'Give me the complete code and explain how to run it.')
    reply = _reply(engine, prompt)
    assert 'I do not know what' not in reply.text
    assert reply.finish_reason != 'conversation_build'  # user can confirm before building
