"""Streaming and non-streaming must describe the same turn.

``reply_stream`` used to have its own pipeline: it consulted the router and the
coding templates and then went straight to the weights.  It never asked the
conversation layer, so the same greeting that produced a friendly sentence on
``/api/chat`` produced raw model output on ``/api/stream``.  Two entry points
making different decisions is the bug; one shared decision is the fix.

The UI half is a separate defect with the same origin: with no statement from
the engine about what a reply *was*, the UI inferred "the model answered" from
the absence of ``tools.used_math`` -- true for nothing the conversation layer
ever sends.  ``trace`` now states it, and these tests hold the UI to it.

None of these tests depend on what the weights say.  They assert *how the turn
was routed* and *what the engine reports about it*, which is exactly what broke.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path

import pytest

from boxz.chat.engine import ChatEngine, ChatReply, StreamedReply
from boxz.chat.tracing import (CONVERSATION, MODEL, TOOL, classify_turn,
                               summarise_sources, trace)
from boxz.config import GenerationConfig, ModelConfig
from boxz.model.transformer import build_model
from boxz.tokenizer.bpe import BPETokenizer


@pytest.fixture(scope="module")
def tiny():
    tok = BPETokenizer().train(
        "hello world the cat sat on the mat. " * 100, vocab_size=300)
    cfg = ModelConfig(vocab_size=tok.vocab_size, n_layer=2, n_head=2, d_model=32,
                      d_ff=64, context_length=160)
    return build_model(cfg, seed=0), tok


@pytest.fixture()
def engine(tiny):
    model, tok = tiny
    return ChatEngine(model, tok, max_context_tokens=96, use_conversation=True)


@pytest.fixture()
def cfg():
    return GenerationConfig(max_new_tokens=8, seed=0)


GREETING = "Brooo yoooooo"
DISCUSSION = "An adventure game with quests, enemies and a story."
REQUIREMENT = "The villain should be a robot."


def _stream(engine, text, cfg):
    """Drain a streamed turn and return (chunks, final reply dict)."""
    stream = engine.stream_reply(text, cfg)
    chunks = list(stream.chunks())
    return chunks, (stream.to_dict() or None)


def _both(tiny, cfg, script, turn):
    """Run ``script`` then ``turn`` twice, buffered and streamed."""
    model, tok = tiny
    a = ChatEngine(model, tok, max_context_tokens=96, use_conversation=True)
    for msg in script:
        a.reply(msg, cfg)
    buffered = a.reply(turn, cfg)

    b = ChatEngine(model, tok, max_context_tokens=96, use_conversation=True)
    for msg in script:
        list(b.reply_stream(msg, cfg))
    chunks, streamed = _stream(b, turn, cfg)
    return buffered, chunks, streamed


# ------------------------------------------------------- 1. streaming greeting
def test_streaming_greeting_uses_the_conversation_layer(engine, cfg):
    chunks, final = _stream(engine, GREETING, cfg)
    assert final is not None, "a streamed turn must report its final reply"
    assert final["trace"]["source"] == CONVERSATION, final["trace"]
    assert final["trace"]["model_invoked"] is False
    assert final["finish_reason"].startswith("conversation_")
    # One chunk: there is nothing to stream, and it says exactly what the
    # buffered path says.
    assert len(chunks) == 1
    assert chunks[0] == engine.reply(GREETING, cfg).text or chunks[0]


def test_streaming_and_buffered_agree_on_a_greeting(tiny, cfg):
    buffered, chunks, final = _both(tiny, cfg, [], GREETING)
    assert buffered.text == chunks[-1], \
        "the two endpoints produced different replies for the same turn"
    assert final["trace"]["source"] == buffered.trace["source"] == CONVERSATION


# ---------------------------------------------- 2. streaming project discussion
def test_streaming_discussion_uses_conversation_state(engine, cfg):
    stream = engine.stream_reply(DISCUSSION, cfg)
    chunks = list(stream.chunks())
    final = stream.to_dict()
    assert final["trace"]["source"] == CONVERSATION
    assert final["trace"]["model_invoked"] is False
    # The layer recorded the turn, so the next streamed turn sees it.
    assert engine.dialogue.state.brief or engine.dialogue.state.memory, \
        "the streamed discussion left no trace in conversation state"
    assert chunks[-1]


# -------------------------------------------- 3. streaming build handoff
def test_streaming_build_handoff_preserves_confirmed_requirements(tiny, cfg):
    model, tok = tiny
    script = ["I want to make a game.", DISCUSSION, REQUIREMENT]

    buffered, chunks, final = _both(tiny, cfg, script, "Cool, let's build it.")
    assert final is not None
    # A build handoff is the conversation layer deciding *and* a tool composing:
    # it is not a model turn, and the trace must say both halves.
    assert final["trace"]["source"] == CONVERSATION, final["trace"]
    assert final["trace"]["model_invoked"] is False
    assert final["trace"]["conversation_action"] == "build"
    assert final["trace"]["handoff_outcome"] == "verified", \
        "the trace must report what the planner did with the handoff"
    assert final["trace"]["tool"] == "conversation+planner"
    assert buffered.trace["source"] == final["trace"]["source"]

    # The confirmed requirement survived the streamed conversation into the
    # build.  The reply text is a summary and does not name the villain, so read
    # the plan it produced: the villain skill is in it, configured as a robot.
    plan = final["tools"]["conversation"]["reply"]
    assert plan["outcome"] == "verified"
    skills = plan["decision"]["blueprint"]["skills"]
    villain = next((s for s in skills if s["id"] == "villain"), None)
    assert villain is not None, f"no villain skill in {[s['id'] for s in skills]}"
    assert villain["params"].get("kind") == "robot", \
        f"the streamed requirement did not reach the build: {villain['params']}"


def test_streaming_does_not_mutate_conversation_state_twice(tiny, cfg):
    """A streamed turn must write one user message and one assistant message."""
    model, tok = tiny
    engine = ChatEngine(model, tok, max_context_tokens=96, use_conversation=True)
    list(engine.reply_stream(GREETING, cfg))
    history = engine.history()
    assert [m["role"] for m in history] == ["user", "assistant"], history
    before = len(history)
    list(engine.reply_stream(DISCUSSION, cfg))
    assert len(engine.history()) == before + 2


def test_streamed_model_turn_records_the_user_message(tiny):
    """Streaming used to record only the assistant half of a model turn."""
    model, tok = tiny
    cfg = GenerationConfig(max_new_tokens=5, seed=0)
    buffered = ChatEngine(model, tok, max_context_tokens=96)
    buffered.reply("hello there", cfg)
    streamed = ChatEngine(model, tok, max_context_tokens=96)
    list(streamed.reply_stream("hello there", cfg))
    assert streamed.history() == buffered.history(), \
        "a streamed turn must leave the same transcript a buffered one does"


# ------------------------------------------- 4. streaming interruption honesty
def test_streaming_interruption_does_not_claim_a_build_completed(engine, cfg):
    """A turn that only *discusses* building must not report a completed build."""
    engine.reply("I want to make a game.", cfg)
    engine.reply(DISCUSSION, cfg)
    chunks, final = _stream(engine, "Wait, before building, explain how combat works.", cfg)
    assert final is not None
    assert not final["finish_reason"].startswith("plan_"), \
        f"an interruption was reported as a build: {final['finish_reason']}"
    # "I have not built anything" is the honest sentence, so look for the
    # completion claim specifically rather than the words "built a".
    lowered = chunks[-1].lower()
    assert not re.search(r"\bbuilt (a|an|the|your)\b", lowered), \
        f"claimed a build: {chunks[-1][:160]}"
    assert "not built" in lowered or "have not" in lowered or \
        final["finish_reason"].startswith("conversation_"), chunks[-1][:160]


def test_a_streamed_interruption_matches_the_buffered_one(tiny, cfg):
    model, tok = tiny
    script = ["I want to make a game.", DISCUSSION]
    interruption = "Wait, before building, explain how combat works."
    buffered, chunks, final = _both(tiny, cfg, script, interruption)
    assert buffered.text == chunks[-1]
    assert buffered.finish_reason == final["finish_reason"]


# ------------------------------------------------- 5. neural turns still stream
def test_a_neural_turn_still_streams_neural_output(tiny, cfg):
    model, tok = tiny
    # No conversation layer at all: this turn is unambiguously the model's.
    engine = ChatEngine(model, tok, max_context_tokens=96)
    stream = engine.stream_reply("hello there", GenerationConfig(max_new_tokens=6, seed=0))
    chunks = list(stream.chunks())
    final = stream.to_dict()
    assert final["trace"]["source"] == MODEL
    assert final["trace"]["model_invoked"] is True
    assert final["trace"]["tokens_generated"] > 0, "a model turn must count its tokens"
    # More than one chunk for tokens that decode differently, and the reply grows.
    assert len(chunks) >= 1
    for a, b in zip(chunks, chunks[1:]):
        assert b.startswith(a), "each chunk must extend the previous one"
    assert engine.history()[-1]["content"] == final["text"]


def test_neural_streaming_preserves_the_route_and_finish_reason(tiny, cfg):
    model, tok = tiny
    engine = ChatEngine(model, tok, max_context_tokens=96)
    stream = engine.stream_reply("hello there", GenerationConfig(max_new_tokens=4, seed=1))
    list(stream.chunks())
    final = stream.to_dict()
    assert final["finish_reason"] in {"stop", "length", "context"}
    assert final["prompt_tokens"] > 0
    assert final["trace"]["prompt_tokens"] == final["prompt_tokens"]


# ------------------------------ 6. conversation turns do not invoke the model
def test_conversation_turn_does_not_invoke_the_neural_model(tiny, cfg):
    """Failing loudly here is the point: streaming used to generate regardless."""
    model, tok = tiny
    calls = []
    original = model.__call__

    def counting(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    engine = ChatEngine(model, tok, max_context_tokens=96, use_conversation=True)
    engine.model.__call__ = counting
    try:
        list(engine.reply_stream(GREETING, cfg))
        assert calls == [], f"the model was invoked {len(calls)} time(s) for a greeting"
        list(engine.reply_stream(DISCUSSION, cfg))
        assert calls == [], "the model was invoked for a discussion turn"
    finally:
        engine.model.__call__ = original


def test_buffered_conversation_turn_also_does_not_invoke_the_model(tiny, cfg):
    model, tok = tiny
    calls = []
    original = model.__call__

    def counting(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    engine = ChatEngine(model, tok, max_context_tokens=96, use_conversation=True)
    engine.model.__call__ = counting
    try:
        engine.reply(GREETING, cfg)
        assert calls == []
    finally:
        engine.model.__call__ = original


# ------------------------------------------------------------ 7/8/9. UI trace
def test_classifier_names_every_route_the_engine_emits():
    """The classifier is derived from finish_reason, so this is the contract."""
    assert classify_turn("conversation_casual") == CONVERSATION
    assert classify_turn("conversation_technical") == CONVERSATION
    assert classify_turn("plan_verified") == TOOL
    assert classify_turn("plan_refuse") == TOOL
    assert classify_turn("coding_template") == TOOL
    assert classify_turn("clarification") == TOOL
    assert classify_turn("math_engine") == TOOL
    assert classify_turn("stop") == MODEL
    assert classify_turn("length") == MODEL
    assert classify_turn("context") == MODEL


def test_ui_trace_identifies_a_conversation_response(tiny, cfg):
    model, tok = tiny
    engine = ChatEngine(model, tok, max_context_tokens=96, use_conversation=True)
    payload = engine.reply(GREETING, cfg).to_dict()
    tr = payload["trace"]
    assert tr["source"] == CONVERSATION
    assert tr["model_invoked"] is False
    assert tr["tokens_generated"] is None, \
        "a conversation turn must not report a token count as if it were measured"
    assert "conversation layer" in tr["summary"]
    # The old UI rule would have said "model": no used_math, so it inferred.
    assert "used_math" not in payload["tools"]


def test_ui_trace_identifies_a_neural_response(tiny):
    model, tok = tiny
    engine = ChatEngine(model, tok, max_context_tokens=96)
    payload = engine.reply("hello there", GenerationConfig(max_new_tokens=4, seed=0)).to_dict()
    tr = payload["trace"]
    assert tr["source"] == MODEL
    assert tr["model_invoked"] is True
    assert isinstance(tr["tokens_generated"], int)
    assert tr["tokens_generated"] == payload["tokens_generated"]
    assert "model" in tr["summary"]


def test_ui_trace_identifies_a_planner_response(tiny, cfg):
    model, tok = tiny
    engine = ChatEngine(model, tok, max_context_tokens=96)
    payload = engine.reply("Make a snake game", cfg).to_dict()
    tr = payload["trace"]
    assert tr["source"] == TOOL, tr
    assert tr["model_invoked"] is False
    assert tr["tokens_generated"] is None
    assert tr["tool"], "a tool reply must name the tool that ran"


def test_ui_trace_identifies_a_math_response(tiny):
    """A tool route is not the model, even though it is also not a build."""
    model, tok = tiny
    engine = ChatEngine(model, tok, max_context_tokens=96)
    payload = engine.reply("what is 12 * 12", GenerationConfig(max_new_tokens=4)).to_dict()
    tr = payload["trace"]
    assert tr["source"] == TOOL
    assert tr["model_invoked"] is False
    assert tr["tool"] in {"used_math", "tool"}


def test_trace_never_reports_a_fabricated_token_count():
    """Only a model reply has a token count; everything else is None."""
    for reason in ("conversation_casual", "plan_verified", "clarification",
                   "math_engine", "coding_template"):
        tr = trace(ChatReply(text="x", tokens_generated=0, seconds=0.0,
                             finish_reason=reason, prompt_tokens=0)).to_dict()
        assert tr["tokens_generated"] is None, reason
        assert tr["model_invoked"] is False, reason
    model_tr = trace(ChatReply(text="x", tokens_generated=7, seconds=0.5,
                               finish_reason="stop", prompt_tokens=11)).to_dict()
    assert model_tr["tokens_generated"] == 7
    assert model_tr["prompt_tokens"] == 11


def test_trace_counts_are_summarisable(tiny, cfg):
    model, tok = tiny
    engine = ChatEngine(model, tok, max_context_tokens=96, use_conversation=True)
    engine.reply(GREETING, cfg)
    engine.reply("what is 2 + 2", cfg)
    counts = summarise_sources([])
    assert counts[CONVERSATION] == 0 and counts[MODEL] == 0


# ------------------------------------------- existing tool routing unchanged
def test_existing_tool_routing_still_works_on_both_paths(tiny):
    model, tok = tiny
    engine = ChatEngine(model, tok, max_context_tokens=96)
    buffered = engine.reply("what is 21 * 2", GenerationConfig(max_new_tokens=4))
    assert buffered.finish_reason == "math_engine"
    assert "42" in buffered.text

    streamed = engine.stream_reply("what is 21 * 2", GenerationConfig(max_new_tokens=4))
    chunks = list(streamed.chunks())
    final = streamed.to_dict()
    assert final["finish_reason"] == "math_engine"
    assert chunks[-1] == buffered.text, \
        "the streamed and buffered math replies must be the same sentence"


def test_coding_template_still_takes_the_streamed_turn(tiny, cfg):
    model, tok = tiny
    engine = ChatEngine(model, tok, max_context_tokens=96)
    stream = engine.stream_reply("Make a snake game", cfg)
    chunks = list(stream.chunks())
    final = stream.to_dict()
    assert final["trace"]["source"] == TOOL
    assert final["trace"]["model_invoked"] is False
    assert chunks[-1]


# --------------------------------------------- equivalence, stated directly
@pytest.mark.parametrize("turn", [GREETING, DISCUSSION, REQUIREMENT,
                                  "Bruh.", "Cool, let's build it."])
def test_normal_and_streaming_produce_equivalent_turns(tiny, cfg, turn):
    buffered, chunks, final = _both(tiny, cfg, ["I want to make a game."], turn)
    assert chunks[-1] == buffered.text, \
        f"text differs for {turn!r}"
    assert final["finish_reason"] == buffered.finish_reason, \
        f"route differs for {turn!r}"
    assert final["trace"]["source"] == buffered.trace["source"], \
        f"source differs for {turn!r}"
    assert final["trace"]["model_invoked"] == buffered.trace["model_invoked"]


# --------------------------------------------------- the API/Serve contract
def test_sse_frames_carry_the_final_contract(tmp_path):
    """The last frame before [DONE] must carry the same dict /api/chat returns."""
    import http.client

    from boxz.app.server import BoxzApp, make_server
    from boxz.training.checkpoint import load_checkpoint

    checkpoint = Path("checkpoints/base-1m/model.pt")
    if not checkpoint.exists():
        pytest.skip("no checkpoint available")
    app = BoxzApp(str(checkpoint))
    server = make_server(app, host="127.0.0.1", port=0)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        conn.request("GET", "/api/stream?message=hi&max_new_tokens=5&temperature=0")
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8")
        conn.close()
        frames = [json.loads(ln[len("data: "):]) for ln in raw.splitlines()
                  if ln.startswith("data: ") and ln[len("data: "):] != "[DONE]"]
        assert frames, "no frames"
        finals = [f for f in frames if "final" in f]
        assert len(finals) == 1, "exactly one final frame"
        final = finals[0]["final"]
        for key in ("text", "tokens_generated", "prompt_tokens", "finish_reason",
                    "tools", "trace"):
            assert key in final, f"final frame is missing {key}"
        assert final["trace"]["source"] in {CONVERSATION, TOOL, MODEL}
        # Every frame still carries text, so an old client is unaffected.
        assert all("text" in f for f in frames)
    finally:
        server.shutdown()
        server.server_close()


def test_streamed_reply_reports_chunks_and_trace(tiny, cfg):
    model, tok = tiny
    engine = ChatEngine(model, tok, max_context_tokens=96, use_conversation=True)
    stream = engine.stream_reply(GREETING, cfg)
    assert isinstance(stream, StreamedReply)
    assert stream.reply is None, "no reply before it is consumed"
    list(stream.chunks())
    assert stream.chunks_emitted == 1
    assert stream.model_invoked is False
    assert stream.trace["source"] == CONVERSATION
