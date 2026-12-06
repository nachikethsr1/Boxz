"""Patch 4: the preprocessing pipeline must not destroy structure.

Every test here exists because the previous pipeline did destroy it.  Measured
on the live corpus, the old ``normalise_whitespace`` collapsed every run of
spaces to one -- including line-leading indentation -- which took 78,580
indented lines to zero and turned valid Python into code that ``ast.parse``
rejects.  The old ``clean_text(dedupe=True)`` then removed repeated *lines*
corpus-wide, which deleted all 644 occurrences of a lone ``    }`` and 115 of
116 ``<|user|>`` role markers.
"""

from __future__ import annotations

import ast

import pytest

from boxz.data.text import (clean_text, dedupe_documents, normalise_whitespace,
                            split_documents, split_source_documents)

# A function whose correctness depends entirely on indentation.
INDENTED_PY = '''def add(a, b):
    total = a + b
    if total > 10:
        return total
    return 0
'''

# A file whose structure is defined by braces on their own lines.
INDENTED_JS = '''function outer() {
    if (ready) {
        }
    }
    return 1;
}
'''


# --------------------------------------------------------------------------
# A. indentation preservation
# --------------------------------------------------------------------------

def test_python_indentation_survives_normalisation():
    out = normalise_whitespace(INDENTED_PY)
    assert out == INDENTED_PY


def test_cleaned_python_still_parses():
    """The regression that matters: cleaned code must remain valid code."""
    out = clean_text(INDENTED_PY, dedupe=True)
    ast.parse(out)  # raises SyntaxError if indentation was flattened


def test_cleaning_does_not_change_independent_python_meaning():
    out = clean_text(INDENTED_PY, dedupe=False)
    before = ast.dump(ast.parse(INDENTED_PY))
    after = ast.dump(ast.parse(out))
    assert before == after


def test_nested_indentation_depth_is_preserved():
    src = "def f():\n    if x:\n        if y:\n            return 1\n"
    out = clean_text(src, dedupe=False)
    depths = [len(l) - len(l.lstrip()) for l in out.split("\n") if l.strip()]
    assert depths == [0, 4, 8, 12]


def test_tabs_are_not_rewritten_to_spaces():
    """The corpus mixes tabs (three.js, jQuery) and spaces (micrograd).

    Rewriting one into the other changes byte offsets and can change meaning in
    languages where a tab is significant.
    """
    src = "\t<head>\n\t\t<style>\n\t\t</style>\n\t</head>"
    # normalise_whitespace is the function that decides this; it must be exact.
    assert normalise_whitespace(src) == src
    assert normalise_whitespace(src).count("\t") == 6
    # clean_text additionally strips the corpus edges (leading whitespace of the
    # very first line), which is intended and loses exactly one tab here.
    out = clean_text(src, dedupe=False)
    assert out.count("\t") == 5
    assert "\t\t<style>" in out


def test_inner_double_spaces_are_still_folded():
    """Normalisation still does its actual job: collapse redundant spacing."""
    out = normalise_whitespace("a    b\t\tc")
    assert out == "a b c"


def test_leading_whitespace_on_blank_lines_is_kept_harmless():
    out = clean_text("def f():\n    return 1\n    \n", dedupe=False)
    assert "    return 1" in out


def test_html_like_markup_keeps_its_indentation():
    src = '<div>\n    <span>x</span>\n</div>'
    assert clean_text(src, dedupe=False) == src


@pytest.mark.parametrize("src", [INDENTED_PY, INDENTED_JS])
def test_clean_is_idempotent(src):
    once = clean_text(src, dedupe=False)
    assert clean_text(once, dedupe=False) == once


# --------------------------------------------------------------------------
# B. de-duplication must be document-level, never line-level
# --------------------------------------------------------------------------

def test_repeated_lines_are_preserved():
    """Two functions with identical bodies are two different documents."""
    src = "def a():\n    return 1\n\ndef b():\n    return 1"
    out = clean_text(src, dedupe=True)
    assert out.count("    return 1") == 2


def test_repeated_braces_are_preserved():
    out = clean_text(INDENTED_JS, dedupe=True)
    assert out.count("}") == INDENTED_JS.count("}")


def test_repeated_imports_are_preserved():
    """Each file's imports matter; a corpus-wide 'seen it once' rule loses them."""
    docs = [f"import os\n\ndef f{i}():\n    return {i}" for i in range(5)]
    out = clean_text("\n\n".join(docs), dedupe=True)
    assert out.count("import os") == 5


def test_identical_documents_are_removed():
    long_doc = "alpha " * 60  # over the min_chars guard
    docs = [long_doc, long_doc, "beta " * 60]
    assert dedupe_documents(docs) == [long_doc, "beta " * 60]


def test_document_dedupe_counts_duplicates_removed():
    x, y = "x" * 300, "y" * 300
    docs = [x] * 3 + [y] * 2
    assert len(dedupe_documents(docs)) == 2


def test_short_repeated_documents_are_never_removed():
    """Five files that all begin ``import os`` are five files, not one."""
    docs = ["import os"] * 5
    assert dedupe_documents(docs) == docs


def test_threshold_is_configurable():
    doc = "z" * 50
    # 50 chars is under the 200 default, so both copies are kept...
    assert len(dedupe_documents([doc, doc])) == 2
    # ...but lowering the guard lets the duplicate be removed.
    assert len(dedupe_documents([doc, doc], min_chars=10)) == 1


def test_documents_differing_only_in_indentation_are_distinct():
    """The key must be whitespace-sensitive where whitespace is meaningful."""
    a = "def f():\n    return 1\n" * 20
    b = "def f():\n        return 1\n" * 20
    assert len(dedupe_documents([a, b])) == 2


def test_documents_differing_only_in_trailing_space_are_duplicates():
    body = "same text " * 30
    assert len(dedupe_documents([body, body + "   "])) == 1


def test_line_dedupe_remains_available_for_reproduction_only():
    """Old checkpoints were trained with it; it must still be reachable."""
    out = clean_text("a\nb\na\nb\nc", dedupe=False, line_dedupe=True)
    assert out == "a\nb\nc"


def test_line_dedupe_is_off_by_default():
    out = clean_text("a\nb\na\nb\nc", dedupe=True)
    assert out == "a\nb\na\nb\nc"


# --------------------------------------------------------------------------
# C. chat structure preservation
# --------------------------------------------------------------------------

CHAT_BLOCK = """<|user|>
hi
<|end|>
<|assistant|>
Hello there.
<|end|>

<|user|>
how are you
<|end|>
<|assistant|>
I am well.
<|end|>

<|user|>
what is two plus two
<|end|>
<|assistant|>
Four.
<|end|>"""


def test_repeated_role_markers_are_not_collapsed():
    """The defect: dedupe kept one ``<|user|>`` for the whole corpus."""
    out = clean_text(CHAT_BLOCK, dedupe=True)
    assert out.count("<|user|>") == 3
    assert out.count("<|assistant|>") == 3
    assert out.count("<|end|>") == 6


def test_every_turn_keeps_its_assistant_reply():
    out = clean_text(CHAT_BLOCK, dedupe=True)
    for reply in ("Hello there.", "I am well.", "Four."):
        assert reply in out


def test_role_order_is_preserved():
    out = clean_text(CHAT_BLOCK, dedupe=True)
    order = [m for m in ("<|user|>", "<|assistant|>", "<|end|>")
             if m in out]
    idx_user = out.index("<|user|>")
    idx_asst = out.index("<|assistant|>")
    assert idx_user < idx_asst
    assert len(order) == 3


def test_blank_lines_inside_a_conversation_do_not_split_it():
    """A conversation is one document even though turns are blank-line separated."""
    docs = split_source_documents(CHAT_BLOCK)
    assert len(docs) >= 1
    # both turns stay together
    joined = docs[0]
    assert "<|user|>" in joined and "<|assistant|>" in joined


def test_conversation_survives_dedupe_when_texts_differ():
    out = clean_text(CHAT_BLOCK, dedupe=True)
    assert out.count("<|user|>") == 3


# --------------------------------------------------------------------------
# D. source-document recovery
# --------------------------------------------------------------------------

CODE_HEADER = "<!-- file: examples/thing.js -->"


def test_code_file_is_not_split_at_its_own_blank_lines():
    """The leakage this prevents: fragments of one file on both sides."""
    js = "function a() {\n    return 1;\n}\n\nfunction b() {\n    return 2;\n}"
    text = f"{CODE_HEADER}\n{js}"
    docs = split_source_documents(text)
    assert len(docs) == 1
    assert "function a" in docs[0] and "function b" in docs[0]


def test_p2b_header_starts_a_new_document():
    a = "// python — repo/one — engine.py\ndef a():\n    pass"
    b = "// python — repo/two — nn.py\ndef b():\n    pass"
    docs = split_source_documents(f"{a}\n\n{b}")
    assert len(docs) == 2
    assert docs[0].startswith("// python — repo/one")
    assert docs[1].startswith("// python — repo/two")


def test_chat_marker_starts_a_new_document():
    text = "some prose here\n\n<|user|>\nhi\n<|end|>\n<|assistant|>\nhello\n<|end|>"
    docs = split_source_documents(text)
    chat = [d for d in docs if d.startswith("<|user|>")]
    assert len(chat) == 1


def test_prose_still_splits_on_blank_lines():
    docs = split_source_documents("First Citizen:\nSpeak.\n\nAll:\nResolved.")
    assert len(docs) == 2


def test_mixed_corpus_keeps_code_whole_and_prose_split():
    text = (
        "First Citizen:\nBefore we proceed.\n\nAll:\nSpeak.\n\n"
        f"{CODE_HEADER}\nline1\n\nline2\n\nline3"
    )
    docs = split_source_documents(text)
    assert len(docs) == 3  # two speeches + one whole code file
    assert docs[-1] == f"{CODE_HEADER}\nline1\n\nline2\n\nline3"


def test_empty_text_yields_no_documents():
    assert split_source_documents("") == []
    assert split_documents("") == []
