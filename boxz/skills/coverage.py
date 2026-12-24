"""Report which uploaded text skills have verified, pinned builder routes.

This does not execute text code or claim behaviour is proven. A skill is marked
connected only when its entire fixed adapter plan still passes hash and
dependency checks. Other registry entries remain unreviewed candidates.
"""
from __future__ import annotations
from pathlib import Path
from .text_registry import TextRegistry

ORIGINAL_LIBRARIES = {'skills_basic_medium.txt', 'skills_advanced.txt', 'skills_open_world.txt'}


def report(registry: TextRegistry | None = None) -> dict:
    from ..plan import gta_city, grid_games, tower_defense, arcade_shooter, turn_based_rpg, racing, dungeon, falling_blocks, brick_breaker
    from ..coding import text_game
    registry = registry or TextRegistry.load()
    plans = {
        'brick_breaker': (list(brick_breaker.REVIEWED), lambda: brick_breaker.reviewed_code(registry)),
        'falling_blocks': (list(falling_blocks.REVIEWED), lambda: falling_blocks.reviewed_code(registry)),
        'dungeon': (list(dungeon.REVIEWED), lambda: dungeon.reviewed_code(registry)),
        'racing': (list(racing.REVIEWED), lambda: racing.reviewed_code(registry)),
        'turn_based_rpg': (list(turn_based_rpg.REVIEWED), lambda: turn_based_rpg.reviewed_code(registry)),
        'arcade_shooter': (list(arcade_shooter.REVIEWED), lambda: arcade_shooter.reviewed_code(registry)),
        'tower_defense': (list(tower_defense.REVIEWED), lambda: tower_defense.reviewed_code(registry)),
        'gta_city': (list(gta_city.REVIEWED), lambda: gta_city.reviewed_code(registry)),
        'platformer_2d': (list(text_game.PLATFORMER_2D), lambda: text_game.load_reviewed_2d(registry)),
        **{f'grid_{kind}': (list(ids), lambda kind=kind: grid_games.reviewed_code(kind, registry))
           for kind, ids in grid_games.PLANS.items()},
    }
    routes: dict[str, list[str]] = {}
    problems = {}
    for route, (ids, check) in plans.items():
        try:
            check()
        except (ValueError, KeyError) as exc:
            problems[route] = str(exc)
            continue
        for sid in ids:
            routes.setdefault(sid, []).append(route)
    uploaded = sorted(sid for sid, skill in registry.skills.items()
                      if Path(skill.source).name not in ORIGINAL_LIBRARIES)
    connected = {sid: routes[sid] for sid in uploaded if sid in routes}
    pending = [sid for sid in uploaded if sid not in routes]
    return {'new_total': len(uploaded), 'connected_count': len(connected),
            'not_connected_count': len(pending), 'connected': connected,
            'not_connected': pending, 'unavailable_plans': problems,
            'warning': 'Connected means an exact pinned fixed-plan adapter, not general composition or real-browser verification.'}


def main() -> None:
    import json
    print(json.dumps(report(), indent=2))


if __name__ == '__main__':
    main()
