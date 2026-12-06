"""Command-line view of the reasoning layer, for a human or a test.

    PYTHONPATH=. python3 -m boxz.plan.reasoning_cli "make a platformer with no coins"
    PYTHONPATH=. python3 -m boxz.plan.reasoning_cli --json "a snake game"

The output is the *developer* view: the task state, the dependency graph and the
comparison against the unchanged planner.  Nothing here is user-facing prose, and
nothing here executes anything -- the layer this reports on plans nothing and
runs nothing.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Optional, Sequence

from .reasoning import ReasonedPlanner

__all__ = ["main", "describe"]


def describe(text: str, planner: Optional[ReasonedPlanner] = None) -> str:
    planner = planner or ReasonedPlanner()
    turn = planner.handle(text)
    parts = [turn.state.render(), "", "planner says: " + turn.decision.outcome]
    if turn.decision.message:
        parts.append("  " + turn.decision.message)
    parts.append(turn.comparison.render())
    return "\n".join(parts)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Show the task state and dependency graph for a request.")
    parser.add_argument("request", nargs="+", help="the user request")
    parser.add_argument("--json", action="store_true",
                        help="emit the whole turn as JSON")
    args = parser.parse_args(argv)
    text = " ".join(args.request)
    planner = ReasonedPlanner()
    if args.json:
        print(json.dumps(planner.handle(text).to_dict(), indent=2))
    else:
        print(describe(text, planner))
    return 0


if __name__ == "__main__":                 # pragma: no cover
    sys.exit(main())
