"""Patch 4: document-aware, duplicate-grouped train/validation splitting.

The defect these tests prevent: ``build_corpus`` cut the token stream at
``len(ids) * (1 - val_fraction)`` with no knowledge of document boundaries.  On
the live corpus the cut landed inside the string ``functions-execution``,
leaving ``functions-exec`` at the end of training and ``ution`` at the start of
validation, so validation scored the model on the second half of a token it had
already seen.
"""

from __future__ import annotations

import numpy as np
import pytest

from boxz.data.corpus import (build_corpus, split_documents_by_content)
from boxz.data.text import (clean_text, dedupe_documents, split_documents,
                            split_source_documents)
from boxz.tokenizer.bpe import BPETokenizer

BISECTED_WORD = "functions-execution"


@pytest.fixture(scope="module")
def tokenizer() -> BPETokenizer:
    return BPETokenizer().train(
        "the quick brown fox jumps over the lazy dog " * 40, vocab_size=320, verbose=False)


def _docs(n=60):
    return [f"document number {i} discusses topic {i} at some length in several words"
            for i in range(n)]


def _content_keys(docs, idx):
    import hashlib
    return {hashlib.sha256(docs[i].strip().encode()).hexdigest()[:16] for i in idx}


# --------------------------------------------------------------------------
# the original defect
# --------------------------------------------------------------------------

def test_boundary_does_not_bisect_a_word(tokenizer):
    text = "\n\n".join(
        [f"section {i} about {BISECTED_WORD} and related topics" for i in range(100)])
    corpus = build_corpus(text, tokenizer, 0.03, source_documents=False)
    train = tokenizer.decode(corpus.train_tokens.tolist())
    val = tokenizer.decode(corpus.val_tokens.tolist())
    for side, body in (("train", train), ("val", val)):
        assert not body.endswith("functions-exec"), f"{side} ends mid-word"
        assert not body.startswith("ution"), f"{side} starts mid-word"


def test_train_and_val_share_no_document():
    docs = _docs()
    train_idx, val_idx = split_documents_by_content(docs, 0.03, seed=1337)
    assert _content_keys(docs, train_idx).isdisjoint(_content_keys(docs, val_idx))


def test_train_and_val_share_no_document_after_duplicate_removal():
    docs = dedupe_documents(_docs() + _docs())  # second copy removed entirely
    train_idx, val_idx = split_documents_by_content(docs, 0.03, seed=1337)
    assert _content_keys(docs, train_idx).isdisjoint(_content_keys(docs, val_idx))


def test_every_document_lands_on_exactly_one_side():
    docs = _docs(50)
    train_idx, val_idx = split_documents_by_content(docs, 0.10, seed=1)
    assert sorted(train_idx + val_idx) == list(range(len(docs)))
    assert set(train_idx).isdisjoint(val_idx)


# --------------------------------------------------------------------------
# determinism
# --------------------------------------------------------------------------

def test_split_is_deterministic(tokenizer):
    text = "\n\n".join(_docs())
    a = build_corpus(text, tokenizer, 0.03, split_seed=1337)
    b = build_corpus(text, tokenizer, 0.03, split_seed=1337)
    assert a.train_tokens.tolist() == b.train_tokens.tolist()
    assert a.stats.doc_hashes_val == b.stats.doc_hashes_val


def test_seed_changes_the_split(tokenizer):
    text = "\n\n".join(_docs())
    a = build_corpus(text, tokenizer, 0.03, split_seed=1337)
    b = build_corpus(text, tokenizer, 0.03, split_seed=99)
    assert a.stats.doc_hashes_val != b.stats.doc_hashes_val


def test_seed_and_method_are_recorded(tokenizer):
    corpus = build_corpus("\n\n".join(_docs()), tokenizer, 0.03, split_seed=4242)
    d = corpus.stats.to_dict()
    assert d["split_seed"] == 4242
    assert d["split_method"] == "document"
    assert d["split_version"] == 2
    assert d["doc_count_train"] + d["doc_count_val"] == len(_docs())


# --------------------------------------------------------------------------
# representativeness
# --------------------------------------------------------------------------

def test_validation_is_not_a_source_prefix():
    """The corpus is source-ordered; a prefix split would be all Shakespeare."""
    shakespeare = [f"Enter CITIZEN {i} with a lantern and a long speech" for i in range(100)]
    code = [f"def function_{i}(argument):\n    return argument + {i}" for i in range(100)]
    docs = shakespeare + code
    _, val_idx = split_documents_by_content(docs, 0.10, seed=1337)
    assert any(i < 100 for i in val_idx), "no Shakespeare in val"
    assert any(i >= 100 for i in val_idx), "no code in val"


def test_both_sides_are_non_empty():
    train_idx, val_idx = split_documents_by_content(_docs(), 0.03)
    assert train_idx and val_idx


# --------------------------------------------------------------------------
# degenerate inputs
# --------------------------------------------------------------------------

def test_single_document_is_never_split():
    train_idx, val_idx = split_documents_by_content(["only one document here"], 0.03)
    assert train_idx == [0] and val_idx == []


def test_one_document_corpus_falls_back_and_records_it(tokenizer):
    """An empty val split would make every evaluation raise."""
    one = "the cat sat on the mat and then the dog sat on the log " * 30
    corpus = build_corpus(one, tokenizer, 0.10)
    assert corpus.stats.split_method == "token_tail_fallback"
    assert corpus.stats.tokens_val > 0


def test_fallback_split_is_usable_for_evaluation(tokenizer):
    one = "alpha beta gamma delta epsilon zeta eta theta " * 40
    corpus = build_corpus(one, tokenizer, 0.10)
    batches = list(corpus.sequential_batches(2, 16, "val"))
    assert batches


def test_empty_corpus_has_zero_tokens(tokenizer):
    corpus = build_corpus("", tokenizer, 0.03)
    assert corpus.stats.tokens_train == 0
    assert corpus.stats.tokens_val == 0


def test_duplicate_only_corpus_falls_back(tokenizer):
    corpus = build_corpus("\n\n".join(["same text"] * 30), tokenizer, 0.10)
    assert corpus.stats.split_method == "token_tail_fallback"
    assert corpus.stats.tokens_val > 0


# --------------------------------------------------------------------------
# reconstruction
# --------------------------------------------------------------------------

def test_split_reconstructs_the_corpus_exactly(tokenizer):
    """Documents joined by blank lines, separators included."""
    docs = _docs(30)
    text = "\n\n".join(docs)
    corpus = build_corpus(text, tokenizer, 0.03)
    decoded = tokenizer.decode(
        corpus.train_tokens.tolist() + corpus.val_tokens.tolist(), skip_special_tokens=False)
    train_idx, val_idx = split_documents_by_content(docs, 0.03, seed=1337)
    expected = "\n\n".join(docs[i] for i in train_idx)
    if val_idx:
        expected += "\n\n".join(docs[i] for i in val_idx)
    assert decoded == expected


def test_legacy_tail_split_still_available(tokenizer):
    corpus = build_corpus("\n\n".join(_docs()), tokenizer, 0.03, document_split=False)
    assert corpus.stats.split_method == "token_tail"
    assert corpus.stats.tokens_train + corpus.stats.tokens_val == len(corpus.tokens)


def test_document_split_is_the_default(tokenizer):
    corpus = build_corpus("\n\n".join(_docs()), tokenizer, 0.03)
    assert corpus.stats.split_method == "document"


# --------------------------------------------------------------------------
# source-document integrity through the real pipeline
# --------------------------------------------------------------------------

CODE_HEADER = "<!-- file: examples/thing.js -->"


def test_code_file_does_not_leak_across_the_split(tokenizer):
    """Fragments of one source file must never appear on both sides.

    This is the case a blank-line split gets wrong: it cuts a file at its own
    blank lines, and the pieces then land on different sides.
    """
    body = "function f() {\n    return 1;\n}\n\nfunction g() {\n    return 2;\n}"
    docs = [f"{CODE_HEADER}\n{body}"] * 1 + _docs(40)
    text = "\n\n".join(docs)
    corpus = build_corpus(text, tokenizer, 0.03)
    train = tokenizer.decode(corpus.train_tokens.tolist())
    val = tokenizer.decode(corpus.val_tokens.tolist())
    # the whole file, both functions, is on exactly one side
    on_train = "function f()" in train and "function g()" in train
    on_val = "function f()" in val and "function g()" in val
    assert on_train != on_val


def test_conversations_are_not_split_across_sides(tokenizer):
    # Delimited markers, so "answer 1" cannot match inside "answer 10".
    chats = [
        f"<|user|>\nQ<<{i}>>\n<|end|>\n<|assistant|>\nA<<{i}>>\n<|end|>"
        for i in range(20)
    ]
    text = "\n\n".join(chats + _docs(60))
    corpus = build_corpus(text, tokenizer, 0.05)
    train = tokenizer.decode(corpus.train_tokens.tolist())
    val = tokenizer.decode(corpus.val_tokens.tolist())
    for i in range(20):
        q, a = f"Q<<{i}>>", f"A<<{i}>>"
        in_t = a in train
        in_v = a in val
        assert in_t != in_v, f"conversation {i} appears on both sides"
        assert (q in train) == in_t, f"conversation {i} was split from its question"


def test_clean_pipeline_preserves_chat_markers_end_to_end(tokenizer):
    chats = [f"<|user|>\nq{i}\n<|end|>\n<|assistant|>\na{i}\n<|end|>" for i in range(10)]
    raw = "\n\n".join(chats + _docs(40))
    clean = clean_text(raw, dedupe=True)
    assert clean.count("<|user|>") == 10
    assert clean.count("<|assistant|>") == 10
    assert clean.count("<|end|>") == 20


def test_stats_record_chat_turns_and_duplicates(tokenizer):
    chats = [f"<|user|>\nq{i}\n<|end|>\n<|assistant|>\na{i}\n<|end|>" for i in range(5)]
    text = "\n\n".join(chats + _docs(40))
    corpus = build_corpus(text, tokenizer, 0.05)
    assert corpus.stats.chat_turns == 5
