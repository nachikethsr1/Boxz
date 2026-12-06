"""Patch 6: the v3 multi-turn conversation set.

The audit measured what the model had actually seen: 116 turns, all identity
boilerplate, and **zero** multi-turn examples -- collapsing to a single formatted
turn after the old line-level de-duplication.  The Patch 5 termination
experiment then showed the cost.

These tests protect the properties that make this set usable rather than merely
large: no duplicated conversations, no leakage between splits, valid turn
structure, and tokenizer compatibility with a 192-token context.
"""

from __future__ import annotations

import json

import numpy as np
import pytest

from boxz.data.build_conversations_v3 import (
    DEV_FRACTION,
    SPLIT_SEED,
    TEST_FRACTION,
    _conversation_hash,
    build_conversations,
    split_conversations,
    stats,
)


@pytest.fixture(scope="module")
def conversations():
    return build_conversations()


# --------------------------------------------------------------------------
# volume and structure
# --------------------------------------------------------------------------

def test_target_volume_is_reached(conversations):
    """The audit asked for roughly 2,000 conversations."""
    assert 1800 <= len(conversations) <= 2100


def test_no_conversation_is_duplicated(conversations):
    """Volume must come from distinct content, not repetition."""
    keys = [_conversation_hash(c["messages"]) for c in conversations]
    assert len(set(keys)) == len(keys)


def test_every_conversation_alternates_user_and_assistant(conversations):
    for c in conversations:
        roles = [m["role"] for m in c["messages"]]
        assert roles[0] == "user", f"conversation does not open with user: {roles}"
        assert roles[-1] == "assistant", f"does not end with assistant: {roles}"
        assert len(roles) % 2 == 0, f"unpaired turn: {roles}"
        for i, role in enumerate(roles):
            assert role == ("user" if i % 2 == 0 else "assistant")


def test_no_conversation_is_empty(conversations):
    for c in conversations:
        for m in c["messages"]:
            assert m["content"].strip(), "empty message content"


def test_multi_turn_share_meets_the_documented_ratio(conversations):
    """docs/DATA_FORMAT_VERDICT.md specifies roughly 60% single, 40% multi."""
    multi = sum(1 for c in conversations if len(c["messages"]) > 2)
    frac = multi / len(conversations)
    assert 0.35 <= frac <= 0.50, f"multi-turn share {frac:.2f} outside 0.35-0.50"


def test_the_required_behaviours_are_all_present(conversations):
    kinds = {c["kind"] for c in conversations}
    for required in ("single", "followup", "context_reference",
                     "correction_0", "correction_1", "project_followup"):
        assert required in kinds, f"missing behaviour category: {required}"


def test_follow_ups_depend_on_the_previous_turn(conversations):
    """A follow-up must be unanswerable alone, or it teaches nothing.

    Every follow-up here is a short deictic question ("why does that matter"),
    which cannot be answered without the turn before it.
    """
    followups = [c for c in conversations if c["kind"] == "followup"]
    assert followups
    for c in followups:
        q = c["messages"][2]["content"]
        assert len(q.split()) <= 8, f"follow-up too self-contained: {q!r}"
        assert any(w in q for w in ("that", "it", "this", "example", "which")), q


def test_corrections_come_after_an_answer_not_instead_of_one(conversations):
    corrections = [c for c in conversations if c["kind"].startswith("correction")]
    assert corrections
    for c in corrections:
        assert len(c["messages"]) == 4
        assert c["messages"][2]["role"] == "user"
        # the revised answer must differ from the first one
        assert c["messages"][3]["content"] != c["messages"][1]["content"]


def test_project_followups_return_the_whole_file_again(conversations):
    """Per the format verdict: not a diff, not "change line 42"."""
    proj = [c for c in conversations if c["kind"] == "project_followup"]
    assert proj
    for c in proj:
        first, second = c["messages"][1]["content"], c["messages"][3]["content"]
        assert "<html>" in first and "<html>" in second
        assert second != first, "the follow-up answer did not actually change"
        assert len(second) > 200, "follow-up answer is not a complete file"


# --------------------------------------------------------------------------
# split integrity
# --------------------------------------------------------------------------

def test_split_is_90_5_5(conversations):
    train, dev, test = split_conversations(conversations)
    n = len(conversations)
    assert len(train) + len(dev) + len(test) == n
    assert abs(len(dev) / n - DEV_FRACTION) < 0.01
    assert abs(len(test) / n - TEST_FRACTION) < 0.01
    assert len(train) / n > 0.88


def test_splits_share_no_conversation(conversations):
    train, dev, test = split_conversations(conversations)
    h = lambda cs: {_conversation_hash(c["messages"]) for c in cs}
    assert h(train).isdisjoint(h(dev))
    assert h(train).isdisjoint(h(test))
    assert h(dev).isdisjoint(h(test))


def test_split_is_deterministic(conversations):
    a = split_conversations(conversations, seed=SPLIT_SEED)
    b = split_conversations(conversations, seed=SPLIT_SEED)
    for x, y in zip(a, b):
        assert [c["kind"] for c in x] == [c["kind"] for c in y]


def test_split_changes_with_seed(conversations):
    a = split_conversations(conversations, seed=1)[2]
    b = split_conversations(conversations, seed=2)[2]
    assert [c["kind"] for c in a] != [c["kind"] for c in b]


def test_every_conversation_is_kept_whole(conversations):
    """A follow-up must never be separated from the question it depends on."""
    train, dev, test = split_conversations(conversations)
    for split in (train, dev, test):
        for c in split:
            if c["kind"] == "followup":
                assert len(c["messages"]) == 4


# --------------------------------------------------------------------------
# no contamination of the pretraining corpus
# --------------------------------------------------------------------------

def test_conversations_are_not_copied_from_the_pretraining_corpus(conversations):
    """Every answer is project-original, so none may appear verbatim in the
    existing instruction sets or the corpus."""
    from pathlib import Path

    corpus = Path("data/processed/live_corpus.txt")
    if not corpus.exists():
        pytest.skip("corpus not present")
    text = corpus.read_text(encoding="utf-8", errors="replace")
    leaks = 0
    for c in conversations[:300]:
        for m in c["messages"]:
            if m["role"] != "assistant":
                continue
            snippet = " ".join(m["content"].split())[:80]
            if snippet and snippet in text:
                leaks += 1
    assert leaks == 0, f"{leaks} assistant answers appear verbatim in the corpus"


# --------------------------------------------------------------------------
# tokenizer compatibility
# --------------------------------------------------------------------------

def test_most_conversations_fit_the_context_window(conversations):
    """The pilot runs at ctx 192; over-long examples would be truncated."""
    from boxz.data.instructions import InstructionExample, _render
    from boxz.training.checkpoint import load_checkpoint
    from pathlib import Path

    ckpt = Path("checkpoints/live-5m/best")
    if not ckpt.exists():
        pytest.skip("checkpoint not present")
    tok = load_checkpoint(str(ckpt)).tokenizer
    lengths = np.array([len(_render(InstructionExample(c["messages"]), tok)[0])
                        for c in conversations])
    over = int((lengths > 193).sum())
    assert over / len(lengths) < 0.02, f"{100*over/len(lengths):.1f}% exceed context"
    assert lengths.mean() < 120


def test_role_markers_survive_rendering(conversations):
    from boxz.chat.template import render_messages

    for c in conversations[:50]:
        text = render_messages(c["messages"])
        assert "<|user|>" in text and "<|assistant|>" in text
        assert text.count("<|end|>") >= 1
        assert not text.startswith("<|assistant|>")


# --------------------------------------------------------------------------
# stats
# --------------------------------------------------------------------------

def test_stats_reports_the_documented_shape(conversations):
    s = stats(conversations)
    assert s["conversations"] == len(conversations)
    assert s["multi_turn"] > 0
    assert sum(s["split"].values()) == len(conversations)
    assert s["by_kind"]["single"] > 0
