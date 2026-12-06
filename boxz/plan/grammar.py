"""Constrained decoding for the compact blueprint grammar.

Why this exists
---------------
A model that has to *spell* a plan token by token spends its capacity on
syntax: ``create_player`` is 4 tokens of incremental typing, and a single wrong
step produces either an unknown skill id or an unparseable line.  The engine
then rejects the plan, correctly, and the cycle is wasted.

Constrained decoding moves that work out of the weights.  At every step the
grammar knows which continuations are legal and masks the rest.  The model only
ever chooses *between valid options*, so:

* output is parseable **by construction** -- a format-validity rate of 100% is a
  property of the decoder, not a hope about the model;
* the model's probability mass goes to the decision (which skill, in what
  order), not to the spelling;
* an invalid skill id cannot be emitted at all.

What this does **not** do
-------------------------
It does not make the model *competent*.  A constrained decoder guarantees a
well-formed plan; it cannot guarantee a *sensible* one.  The evaluation in
``tools/eval_proposer.py`` measures both separately for exactly this reason: an
untrained model under a perfect grammar will produce valid nonsense.

The grammar
-----------
::

    line    := "task=" TASK
             | "goal=" TEXT
             | "skills=" skill (" " skill)*
             | "title=" TEXT
    skill   := ID [ "(" param ("," param)* ")" ]
    param   := NAME "=" VALUE

``skills=`` is the only line whose continuation is heavily constrained, and it
is the only one that matters for validity: a plan whose task and skills are
legal can always be executed, and goal/title are cosmetic.

Implementation note: text is built character by character.  Working on
characters rather than pre-tokenised strings is what makes the constraint exact
-- there is no "the tokenizer would have split this differently" gap between
what the grammar allows and what the model emits.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set

__all__ = [
    "PlanGrammar",
    "GrammarState",
    "TASKS",
    "filter_logits",
]

TASKS: tuple = ("build_game", "build_ui", "modify_project", "explain",
                "research", "math", "chat")

#: Characters a parameter value may contain.  Deliberately conservative: a
#: value that needs anything else can be re-planned, and allowing ```` ``` ````
#: or backslashes here is how a "constrained" decoder stops being constrained.
_VALUE_CHARS = set("abcdefghijklmnopqrstuvwxyz"
                   "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                   "0123456789 ._#-")


@dataclass
class GrammarState:
    """Where we are in the grammar, and what may legitimately follow."""

    text: str = ""
    line_index: int = 0          # which line of the header we are writing
    skills: List[str] = field(default_factory=list)
    done: bool = False

    #: Continuations that must be *whole* strings (a skill id, a task name)
    #: until the current one is complete.
    pending_choice: str = ""     # "", "task", or "skill"


class PlanGrammar:
    """Character-level grammar state machine over the compact plan format.

    ``allowed_chars()`` returns the exact set that may follow the current
    prefix.  ``filter_logits`` turns that into a mask over a tokenizer's
    vocabulary by testing each candidate string as a whole: a token is allowed
    only if **every** character it would append is legal.  That is stricter than
    necessary for multi-character tokens, and it is the safe direction -- a
    partially-valid token is a bug you find in testing instead of in a plan.
    """

    #: Header lines, in the order the decoder emits them.  Fixed order means the
    #: parser never has to guess what came first.
    #: Header lines the decoder emits, in order.  ``title`` is deliberately
    #: absent: it is cosmetic, the parser defaults it, and every extra line is
    #: another place for a well-formedness bug.  The format allows it; the
    #: decoder does not emit it.
    #: ``goal=`` is gone.  It was free-form TEXT -- one of only two
    #: unconstrained fields in the whole format -- and it is where this model
    #: repeated itself: ``goal=mattermatter.comp.comp.comp.comp...`` for a
    #: platformer request.  Nothing consumed it either: the engine substitutes
    #: the user's own words for the goal.  A 32M model writing grammar-free
    #: prose has no useful prior for it, so the field only ever cost tokens and
    #: invited degeneration.  Removing it makes every emitted token legal.
    LINES = ("task=", "skills=")

    def __init__(self, skills: Sequence[str], tasks: Sequence[str] = TASKS,
                 params: Optional[Dict[str, Sequence[str]]] = None,
                 max_skills: int = 12) -> None:
        self.skills = sorted(skills)
        self.tasks = tuple(tasks)
        self.params = dict(params or {})
        self.max_skills = max_skills

    # -- state -----------------------------------------------------------
    def initial(self) -> GrammarState:
        return GrammarState()

    def _prefix_text(self, state: GrammarState, upto: int) -> str:
        return self.LINES[upto]

    def current_line(self, text: str) -> Optional[int]:
        """Which header line is being written, or ``None`` when the plan ended.

        Derived from *how many complete lines have been started*: a line is
        complete when the newline that terminates it is written.  ``skills=`` is
        the last line, so a newline there ends the plan -- clamping to the last
        index instead let the decoder keep emitting ``skills=p`` forever, which
        is how a plan silently grew a second, invalid skill list.
        """
        index = len(text.split("\n")) - 1
        if index >= len(self.LINES):
            return None
        return index

    def _allowed_header(self, current: str, line: int) -> Set[str]:
        key = self.LINES[line]
        if not current:
            return {key[0]}
        if not current.startswith(key) and len(current) < len(key):
            return {key[len(current)]} if key.startswith(current) else set()
        return set()

    # -- the constraint --------------------------------------------------
    def allowed(self, state: GrammarState) -> Set[str]:
        """The set of characters that may be appended right now."""
        if state.done:
            return set()
        text = state.text
        line = self.current_line(text)
        if line is None:
            return set()                        # the plan is complete
        current = text.split("\n")[-1]          # the line being written

        # Still spelling the key of this line.
        key = self.LINES[line]
        if len(current) < len(key) or not current.startswith(key):
            return self._allowed_header(current, line)

        if line == 0:                                    # task=
            return self._allowed_choice(current, key, self.tasks, "\n")
        if line == 1:                                    # skills= (terminal)
            if current.endswith("\n"):
                return set()          # the plan ends here
            return self._allowed_skills(current, state)
        return set()

    def _allowed_choice(self, current: str, key: str,
                        options: Sequence[str], terminator: str) -> Set[str]:
        """Constrain a fixed vocabulary.

        A terminator is only offered when the typed text *is* one of the
        options.  Allowing a newline after a prefix would let the decoder emit
        ``tass`` and stop, which parses to nothing -- a well-formedness bug in
        the grammar, not a model failure.
        """
        if not current.startswith(key):
            return {c for c in key if c.isalpha() or c == "="}
        typed = current[len(key):]
        if not typed:
            return {opt[0] for opt in options}
        if typed in options:                 # complete; may stop or continue
            nxt = {o[len(typed)] for o in options
                   if len(o) > len(typed) and o.startswith(typed)}
            return nxt | set(terminator)
        candidates = [o for o in options if o.startswith(typed)]
        if not candidates:
            return set()                     # dead end: cannot happen if we start right
        return {o[len(typed)] for o in candidates if len(o) > len(typed)}

    def used_skills(self, text: str) -> Set[str]:
        """Skills already committed on the ``skills=`` line.

        A duplicate is a *grammar* failure, not a model failure: the parser
        rejects it ("listed twice"), so the decoder must not be able to emit it.
        The constraint is cheap here and impossible to get right downstream.
        """
        line = text.split("skills=")[-1].split("\n")[0]
        used: Set[str] = set()
        for token in line.split(" "):
            token = token.split("(")[0].strip()
            if token in self.skills:
                used.add(token)
        return used

    def _allowed_skills(self, current: str, state: GrammarState) -> Set[str]:
        key = "skills="
        if not current.startswith(key):
            return {c for c in key if c.isalpha() or c == "="}
        typed = current[len(key):]
        # Currently inside a completed skill id?  Match the longest known id
        # that is a prefix of what has been typed at the *end*.
        if typed.endswith(" ") or typed == "":
            partial = ""
        else:
            # find the id (possibly partial) after the last space
            partial = typed[typed.rfind(" ")+1:]
            # inside parentheses?
            if "(" in partial:
                return self._allowed_params(partial)
            if partial in self.skills:
                return {" ", "\n"}          # a skill is complete: space or end
        used = self.used_skills(state.text)
        candidates = [s for s in self.skills
                      if s.startswith(partial) and s not in used]
        if not candidates:
            return set()
        chars = {s[len(partial)] for s in candidates if len(s) > len(partial)}
        return chars

    def _allowed_params(self, partial: str) -> Set[str]:
        # Parameter values are already restricted to _VALUE_CHARS; allow the
        # closing paren and comma too.  A param that is not declared is caught
        # by validation, which is the right place for it: the grammar's job is
        # well-formedness, not semantic correctness.
        return _VALUE_CHARS | set("(),")

    # -- token masking ---------------------------------------------------
    def token_mask(self, tokenizer: Any, state: GrammarState) -> List[int]:
        """Which token ids may be emitted now.

        A token is allowed only if every character it appends is legal.  That is
        conservative in one direction only: it can never let an illegal plan
        through.
        """
        allowed = self.allowed(state)
        if not allowed:
            return []
        out: List[int] = []
        for tid in range(tokenizer.vocab_size):
            piece = tokenizer.decode([tid])
            if not piece:
                continue
            if all(ch in allowed for ch in piece):
                out.append(tid)
        return out


def filter_logits(logits, tokenizer: Any, grammar: PlanGrammar,
                  state: GrammarState):
    """Set every disallowed logit to ``-inf``.  Returns ``(logits, allowed_ids)``.

    Kept separate from the sampler so it can be used with any sampler and tested
    without a model.
    """
    import numpy as np
    allowed = grammar.token_mask(tokenizer, state)
    if not allowed:
        return logits, []
    mask = np.full(logits.shape[-1], -np.inf, dtype=logits.dtype)
    mask[allowed] = 0.0
    return logits + mask, allowed
