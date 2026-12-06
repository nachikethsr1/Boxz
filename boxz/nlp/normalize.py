"""Module B -- conservative text normalization.

The rule that governs this whole module: **normalization may never destroy
meaning.**  Every transformation here is one that cannot change what the user
asked for.  Anything that could change meaning belongs downstream, where it can
be attached to a confidence and a correction record.

What is deliberately *not* done
-------------------------------
* No lowercasing of the text that gets interpreted.  A lowercase comparison
  form is produced alongside, and downstream reading is case-insensitive, but
  the preserved form keeps ``Qween`` distinct from ``qween`` -- a user-defined
  name must survive.
* No collapsing of repeated letters inside words.  "soooo cool" is intent, not
  a typo.  Repeated-character collapse is offered as a *hypothesis* by the
  candidate generator, never applied here.
* No removal of negation words, ever.  They are listed as protected vocabulary.
* No punctuation rewriting that could merge two sentences into one.

Code and technical text
-----------------------
Fenced blocks, inline code, URLs, file paths and identifiers are masked before
normalization and restored afterwards, so a path like ``./src/app.js`` cannot
have its whitespace or punctuation "cleaned".
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

__all__ = ["NormalizedText", "normalize", "mask_protected", "unmask"]


#: Things that must not be touched by normalization or spelling correction.
_PROTECTED_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("fence", re.compile(r"```.*?```", re.S)),
    ("inline_code", re.compile(r"`[^`\n]+`")),
    ("url", re.compile(r"\b(?:https?://|www\.)\S+", re.I)),
    ("path", re.compile(r"(?<![\w.])(?:\.{0,2}/)?(?:[\w.\-]+/)+[\w.\-]+\.[A-Za-z0-9]+")),
    ("file", re.compile(r"\b[\w\-]+\.(?:py|js|ts|json|txt|md|html|css|c|cpp|rs|go|java)\b", re.I)),
    ("version", re.compile(r"\bv?\d+\.\d+(?:\.\d+)*\b")),
    ("ident", re.compile(r"\b[a-z]+_[a-z0-9_]+\b")),
    ("camel", re.compile(r"\b[a-z]+[A-Z][A-Za-z0-9]*\b")),
)

_MASK_OPEN, _MASK_CLOSE = "\u0001", "\u0002"

#: Sentence-final punctuation that may be legitimately repeated for emphasis.
_EMPHASIS_RE = re.compile(r"([!?])\1{1,}")
#: Repeated characters *within* a word -- counted, never collapsed.
_REPEAT_IN_WORD_RE = re.compile(r"([A-Za-z])\1{2,}")


@dataclass
class NormalizedText:
    """The result of normalization, with everything needed to audit it."""

    raw: str
    text: str
    #: Lowercased comparison form.  Reading is case-insensitive; identity is
    #: not, which is why this is a separate field.
    comparison: str
    #: Surface forms that were masked and restored (code, paths, URLs).
    protected: List[str] = field(default_factory=list)
    #: Human-readable notes on what changed.  Empty means "nothing changed".
    changes: List[str] = field(default_factory=list)
    #: Words with suspicious repeated characters, offered to the spelling
    #: stage as hints rather than acted on here.
    repeats: Dict[str, str] = field(default_factory=dict)

    @property
    def changed(self) -> bool:
        return bool(self.changes)

    def to_dict(self) -> dict:
        return {"raw": self.raw, "text": self.text,
                "comparison": self.comparison,
                "protected": list(self.protected),
                "changes": list(self.changes),
                "repeats": dict(self.repeats)}


def mask_protected(text: str) -> Tuple[str, List[str]]:
    """Replace code/paths/URLs/identifiers with numbered placeholders."""
    kept: List[str] = []
    out = text
    for _kind, pattern in _PROTECTED_PATTERNS:
        def _sub(match: re.Match, _kept=kept) -> str:
            _kept.append(match.group(0))
            return f"{_MASK_OPEN}{len(_kept) - 1}{_MASK_CLOSE}"
        out = pattern.sub(_sub, out)
    return out, kept


def unmask(text: str, kept: List[str]) -> str:
    """Restore the masked regions."""
    def _sub(match: re.Match) -> str:
        idx = int(match.group(1))
        return kept[idx] if 0 <= idx < len(kept) else match.group(0)
    return re.sub(rf"{_MASK_OPEN}(\d+){_MASK_CLOSE}", _sub, text)


#: Unambiguous informal spellings.  Deliberately short: a word belongs here
#: only when it has exactly one full form, so expanding it cannot change what
#: the user meant.
_INFORMAL = {
    "pls": "please", "plz": "please", "plox": "please", "ty": "thank you",
    "thx": "thanks", "u": "you", "ur": "your", "r": "are", "n": "and",
    "wanna": "want to", "gonna": "going to", "gotta": "got to",
    "dunno": "do not know", "lil": "little", "alot": "a lot",
    "kinda": "kind of", "sorta": "sort of", "outta": "out of",
    "cmon": "come on", "ima": "i am going to",
}


#: One word typed with a space inside it.  Keyed by the split as it appears in
#: the text; the value is the word the engine acts on.
_SPLIT_WORDS = {
    "plat former": "platformer",
    "plat form": "platformer",
    "platform er": "platformer",
    "platfrom er": "platformer",
}


def normalize(text: str) -> NormalizedText:
    """Normalize without changing meaning.

    Order matters: mask first (so protected text is never edited), then
    whitespace, then unicode, then punctuation.
    """
    raw = text if text is not None else ""
    changes: List[str] = []

    masked, kept = mask_protected(raw)

    # Informal spellings that mean one specific word.  These are not typos to
    # be *guessed* at -- the mapping is unambiguous -- and leaving them as
    # unknown words made "pls" correct to "plus" and the whole request
    # unrecognisable.
    for informal, formal in _INFORMAL.items():
        new = re.sub(rf"(?<!\w){informal}(?!\w)", formal, masked,
                     flags=re.IGNORECASE)
        if new != masked:
            changes.append(f"informal: {informal} -> {formal}")
            masked = new

    # A word split around a dropped letter ("plat former" for "platformer")
    # is one word the user typed with a space in it.  Only the forms whose
    # joined spelling is a game word are listed, so this cannot fuse two
    # ordinary words into something invented.
    for split_form, joined in _SPLIT_WORDS.items():
        new = re.sub(rf"(?<!\w){split_form}(?!\w)", joined, masked,
                     flags=re.IGNORECASE)
        if new != masked:
            changes.append(f"split word: {split_form} -> {joined}")
            masked = new

    # Unicode: NFKC folds ligatures and fullwidth forms.  It is applied to the
    # masked text so a paths' characters are never folded.
    folded = unicodedata.normalize("NFKC", masked)
    if folded != masked:
        changes.append("unicode: normalized to NFKC")

    # Whitespace: collapse runs, strip the ends.  Newlines are preserved as
    # sentence boundaries first, so a two-sentence request does not become one.
    working = folded.replace("\r\n", "\n").replace("\r", "\n")
    working = re.sub(r"[ \t\u00a0]+", " ", working)
    working = "\n".join(line.strip() for line in working.split("\n"))
    working = re.sub(r"\n{3,}", "\n\n", working)
    working = working.strip()
    if working != folded.strip():
        changes.append("whitespace: collapsed and trimmed")

    # Repeated terminal punctuation: "!!!" -> "!", which preserves emphasis as
    # a feature while not producing nonsense tokens.  Interior punctuation is
    # left alone.
    deduped = _EMPHASIS_RE.sub(r"\1", working)
    if deduped != working:
        changes.append("punctuation: collapsed repeated ! or ?")
        working = deduped

    # A comma or full stop separated from its word by a space ("hello , world")
    # is glued back.  Meaning-preserving, and it stops the tokenizer treating
    # punctuation as a word.
    glued = re.sub(r"\s+([,;:.!?])", r"\1", working)
    glued = re.sub(r"([,;:.!?])(?=[A-Za-z])", r"\1 ", glued)
    if glued != working:
        changes.append("punctuation: normalised spacing")
        working = glued

    # Record intra-word repeats as *hints* only.  Never collapse them: "nooo"
    # might be emphasis the user wants reflected in the game's tone.
    repeats: Dict[str, str] = {}
    for match in _REPEAT_IN_WORD_RE.finditer(working):
        word = _word_at(working, match.start())
        if word:
            repeats[word] = re.sub(r"([A-Za-z])\1{2,}", r"\1", word)

    restored = unmask(working, kept)
    comparison = restored.lower()

    return NormalizedText(raw=raw, text=restored, comparison=comparison,
                          protected=list(kept), changes=changes, repeats=repeats)


def _word_at(text: str, index: int) -> str:
    start = index
    while start > 0 and text[start - 1].isalpha():
        start -= 1
    end = index
    while end < len(text) and text[end].isalpha():
        end += 1
    return text[start:end]
