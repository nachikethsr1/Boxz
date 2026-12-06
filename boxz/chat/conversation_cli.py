"""Command-line view of conversation state and memory.

    PYTHONPATH=. python3 -m boxz.chat.conversation_cli \
        "Bro, I want to make a game." \
        "An adventure game with quests and enemies." \
        "Let's make the villain a dragon." \
        "Actually, make it a robot instead."

Each argument is one user turn, run in order through
:class:`~boxz.chat.conversation_engine.ConversationEngine` with no planner, so
this shows what the conversation *knows* without building anything.  The final
block is the state's own summary: topic, project, current decisions, and the
history of what was replaced.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Optional, Sequence

from .conversation_engine import ConversationEngine

__all__ = ["main", "run"]


def run(messages: Sequence[str], planner: object = None,
        as_json: bool = False) -> str:
    engine = ConversationEngine(planner=planner)
    turns = [engine.handle(message) for message in messages]
    if as_json:
        return json.dumps(
            {"turns": [t.to_dict() for t in turns],
             "state": engine.state.to_dict()}, indent=2)
    lines = []
    for message, turn in zip(messages, turns):
        lines.append(f"User: {message}")
        lines.append(f"Boxz: {turn.text}"
                     f"   [{turn.mode}/{turn.stage} -> {turn.action}]")
    lines.append("")
    lines.append("--- conversation state ---")
    lines.append(engine.brief(messages[-1] if messages else ""))
    lines.append("")
    lines.append("--- memory ---")
    lines.append(engine.state.memory.summary() or "(nothing remembered yet)")
    superseded = [r for r in engine.state.memory.records
                  if r.kind == "superseded"]
    if superseded:
        lines.append("")
        lines.append("--- replaced decisions (kept as history) ---")
        for item in superseded:
            lines.append(f"- {item.text}  (turn {item.turn})")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run a conversation through the state/memory layer.")
    parser.add_argument("messages", nargs="+", help="one user turn per argument")
    parser.add_argument("--json", action="store_true",
                        help="emit turns and state as JSON")
    args = parser.parse_args(argv)
    print(run(args.messages, as_json=args.json))
    return 0


if __name__ == "__main__":                 # pragma: no cover
    sys.exit(main())
