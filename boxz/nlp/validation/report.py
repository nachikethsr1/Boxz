"""Print the held-out audit as a table.

    PYTHONPATH=. python3 -m boxz.nlp.validation.report

The engine here loads the corpus vocabulary, because that is what production
loads; a measurement taken without it would be a measurement of a different
program.
"""

from __future__ import annotations

import sys

from ...skills import SkillRegistry
from ..engine import LanguageUnderstandingEngine
from ..lexicon import Vocabulary

from .harness import format_report, score
from .heldout import HELD_OUT

#: The engine the product actually ships: corpus vocabulary loaded.
SKILLS = "data/skills"


def build_engine(load_corpus: bool = True) -> LanguageUnderstandingEngine:
    registry = SkillRegistry.from_directory(SKILLS)
    return LanguageUnderstandingEngine(
        registry, vocabulary=Vocabulary(registry=registry,
                                        load_corpus=load_corpus))


def main(argv=None) -> int:
    load_corpus = "--no-corpus" not in (argv or sys.argv[1:])
    engine = build_engine(load_corpus)
    results, tallies = score(engine, HELD_OUT)
    print(format_report(results, tallies))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
