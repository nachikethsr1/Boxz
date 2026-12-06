"""Text cleaning and loading."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Optional

__all__ = ["load_text", "clean_text", "normalise_whitespace", "dedupe_documents",
           "split_documents", "split_source_documents"]

_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
#: A run of spaces/tabs that is *not* at the start of a line.  The previous
#: pattern was ``[ \t]+`` with no anchor, which also matched line-leading
#: indentation and collapsed it -- turning every indented file into an
#: unparseable one.  Indentation is structure, not noise.
_INNER_SPACES_RE = re.compile(r"(?<=\S)[ \t]{2,}")
_BLANKLINES_RE = re.compile(r"\n{3,}")
#: A file header written by ``tools/build_live_corpus.py`` for the web-code
#: corpus: ``<!-- file: examples/css2d_label.html -->``.
_CODE_MARKER_RE = re.compile(r"^<!-- file: .* -->[ \t]*$")
#: The header written for the p2b corpus: ``// python \u2014 repo \u2014 path``.
_P2B_MARKER_RE = re.compile(r"^// [^\n\u2014]+ \u2014 [^\n]+ \u2014 [^\n]+[ \t]*$")
#: A conversation begins at a role marker in column zero.
_CHAT_START_RE = re.compile(r"^<\|(?:system|user)\|>")


def load_text(path: Path, encoding: str = "utf-8") -> str:
    """Read a text file, tolerating invalid UTF-8 bytes."""
    raw = path.read_bytes()
    text = raw.decode(encoding, errors="replace")
    if "\ufffd" in text:
        # Fall back to latin-1 for files that are plainly not UTF-8.
        alt = raw.decode("latin-1")
        if alt.count("\ufffd") < text.count("\ufffd"):
            text = alt
    return text


def normalise_whitespace(text: str) -> str:
    """Normalise newlines and redundant *inner* spacing, preserving indentation.

    Three things this deliberately does **not** do:

    * collapse leading whitespace -- indentation is the only thing that makes
      Python, and the readability of every other language, work;
    * expand or normalise tabs -- the corpus mixes tabs (the ``three.js`` and
      ``jQuery`` examples) and spaces (``micrograd``), and rewriting one into
      the other changes byte offsets for no benefit;
    * touch a line at all beyond its inner runs of spaces.

    Only runs of two or more spaces *between non-space characters* are folded
    to a single space.  A single space is already normal, so folding
    " one space " would be a no-op anyway.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _INNER_SPACES_RE.sub(" ", text)
    text = _BLANKLINES_RE.sub("\n\n", text)
    return text


def _content_key(doc: str) -> str:
    """A hashable key for "is this the same document?".

    Trailing whitespace and blank-line padding are ignored, because they do not
    carry meaning; everything else -- including indentation and interior blank
    lines -- is significant.  Two files that differ only in indentation are
    *different* documents and must not be collapsed.
    """
    import hashlib

    return hashlib.sha256(doc.strip().encode("utf-8")).hexdigest()


def split_documents(text: str) -> list[str]:
    """Split an assembled corpus into documents on blank lines.

    ``​"\n\n".join(parts)`` is how every corpus builder in this repo writes
    its file, so blank lines recover the builder's own document boundaries.
    The result excludes empty pieces.
    """
    return [d for d in re.split(r"\n[ \t]*\n", text) if d.strip()]


def split_source_documents(text: str) -> list[str]:
    """Recover the *author's* documents, not merely paragraphs.

    The corpus is one file assembled by ``tools/build_live_corpus.py`` from four
    sources, each of which wrote an explicit per-document header:

    * ``<!-- file: path -->``              -- the three.js / jQuery web code
    * ``// lang \u2014 repo \u2014 path``      -- the p2b permissive corpus
    * ``<|user|>``                          -- a conversation

    Splitting on blank lines alone is wrong for two of these.  A 300-line HTML
    file contains many blank lines, so a blank-line split cuts one source file
    into dozens of fragments; those fragments then land on different sides of
    the train/validation split, which is exactly the leakage the split exists to
    prevent.  Shakespeare has the same shape: a blank line separates speeches,
    not plays.

    Marker-delimited documents are therefore kept **whole**.  Regions with no
    marker (Shakespeare's speeches) still split on blank lines, which is the
    finest boundary available for them.
    """
    docs: list[str] = []
    cur: list[str] = []
    cur_is_whole = False

    def flush() -> None:
        nonlocal cur_is_whole
        chunk = "\n".join(cur)
        if chunk.strip():
            if cur_is_whole:
                docs.append(chunk)
            else:
                docs.extend(split_documents(chunk))
        cur.clear()
        cur_is_whole = False

    for line in text.split("\n"):
        if (_CODE_MARKER_RE.match(line) or _P2B_MARKER_RE.match(line)
                or _CHAT_START_RE.match(line)):
            flush()
            cur_is_whole = True
            cur.append(line)
        else:
            cur.append(line)
    flush()
    return docs


def dedupe_documents(
    docs: "list[str] | tuple[str, ...]",
    min_chars: int = 200,
) -> list[str]:
    """Remove whole documents that are byte-identical to an earlier one.

    This is the *only* de-duplication the pipeline applies by default, and it
    is deliberately coarse: it removes a document or keeps it whole.  The
    previous implementation de-duplicated **lines** across the entire corpus,
    which is safe for prose and destructive for everything else -- it deleted
    all 644 occurrences of a lone ``    }``, 71% of ``import`` lines, and 115 of
    116 copies of the ``<|user|>`` role marker, leaving exactly one intact
    conversation turn in 1.7M tokens.

    Document-level de-duplication cannot do that: a line is only removed if the
    *entire document containing it* is a repeat of one already seen.

    ``min_chars`` guards the remaining way this could still lose structure.  A
    document shorter than this is never removed, even when it repeats, because
    short repeats are usually structural rather than redundant: five files that
    all begin ``import os`` are not five copies of one file, and a chorus line
    repeated across a play is not a duplication error.  Genuine duplicate
    documents -- the case this exists to catch -- are whole files, which are far
    longer than this threshold.
    """
    seen: set[str] = set()
    out: list[str] = []
    for doc in docs:
        if len(doc.strip()) < min_chars:
            out.append(doc)
            continue
        key = _content_key(doc)
        if key in seen:
            continue
        seen.add(key)
        out.append(doc)
    return out


def clean_text(
    text: str,
    min_chars: int = 0,
    max_chars: Optional[int] = None,
    dedupe: bool = True,
    lowercase: bool = False,
    normalise_unicode: bool = True,
    line_dedupe: bool = False,
) -> str:
    """Normalise a corpus deterministically.

    Steps: unicode NFC, control-character removal, whitespace normalisation
    (indentation-preserving), optional lowercasing, **document-level**
    de-duplication, truncation.

    ``dedupe`` removes whole duplicate documents.  ``line_dedupe`` re-enables
    the old line-level pass and exists only for reproducing historical runs; it
    is off by default because it destroys code and conversation structure (see
    :func:`dedupe_documents`).
    """
    if normalise_unicode:
        text = unicodedata.normalize("NFC", text)
    text = _CTRL_RE.sub("", text)
    text = normalise_whitespace(text)
    if lowercase:
        text = text.lower()
    if dedupe:
        # Recover the author's documents first, so de-duplication removes whole
        # documents rather than slicing a code file at its own blank lines.
        docs = split_source_documents(text)
        if len(docs) > 1:
            text = "\n\n".join(dedupe_documents(docs))
    if line_dedupe:
        seen: set[str] = set()
        out: list[str] = []
        for line in text.split("\n"):
            key = line.strip()
            if key:
                if key in seen:
                    continue
                seen.add(key)
            out.append(line)
        text = "\n".join(out)
    text = text.strip()
    if len(text) < min_chars:
        raise ValueError(f"corpus has {len(text)} chars, below min_chars={min_chars}")
    if max_chars is not None and len(text) > max_chars:
        text = text[:max_chars]
    return text
