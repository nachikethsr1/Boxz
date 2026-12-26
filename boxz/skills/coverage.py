"""Report which uploaded text skills have verified, pinned builder routes.

This does not execute text code or claim behaviour is proven. A skill is marked
connected only when its entire fixed adapter plan still passes hash and
dependency checks. Other registry entries remain unreviewed candidates.
"""
from __future__ import annotations
from pathlib import Path
from .text_registry import LIBRARIES_DIR, TextRegistry

NEW_EDITION_LIBRARIES = (
    '2D Physics and Collision Skill Library.txt', 'AI and Game Logic Skill Library.txt',
    'CSS Animations and Mobile UI Skill Library.txt', 'Game Architecture Skill Library.txt',
    'Game Feel and Polish Skill Library.txt', 'Game Loops and Rendering Skill Library.txt',
    'HTML and Canvas 2D Skill Library.txt', 'JS Fundamentals and Math Skill Library.txt',
    'Mobile Controls and Touch Skill Library.txt', 'Performance Optimization Skill Library.txt',
)

ORIGINAL_LIBRARIES = {'skills_basic_medium.txt', 'skills_advanced.txt', 'skills_open_world.txt'}


def report(registry: TextRegistry | None = None) -> dict:
    from ..plan import gta_city, grid_games, tower_defense, arcade_shooter, turn_based_rpg, racing, dungeon, falling_blocks, brick_breaker, skill_runner, numbered_block_shooter
    from ..coding import text_game
    registry = registry or TextRegistry.load()
    plans = {
        'endless_runner': (list(skill_runner.REVIEWED), lambda: skill_runner.reviewed_code(registry)),
        'brick_breaker': (list(brick_breaker.REVIEWED), lambda: brick_breaker.reviewed_code(registry)),
        'falling_blocks': (list(falling_blocks.REVIEWED), lambda: falling_blocks.reviewed_code(registry)),
        'dungeon': (list(dungeon.REVIEWED), lambda: dungeon.reviewed_code(registry)),
        'racing': (list(racing.REVIEWED), lambda: racing.reviewed_code(registry)),
        'turn_based_rpg': (list(turn_based_rpg.REVIEWED), lambda: turn_based_rpg.reviewed_code(registry)),
        'arcade_shooter': (list(arcade_shooter.REVIEWED), lambda: arcade_shooter.reviewed_code(registry)),
        'numbered_block_shooter': ([numbered_block_shooter.SKILL], lambda: numbered_block_shooter.reviewed_code(registry)),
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
    # Keep these source-qualified: 17 IDs collide with earlier libraries.
    edition = TextRegistry.load(LIBRARIES_DIR / name for name in NEW_EDITION_LIBRARIES)
    edition_connected = {}
    edition_problems = list(edition.issues)
    if 'brick_breaker' not in problems:
        try:
            brick_breaker.reviewed_new_code()
            edition_connected = {f'{name}::{sid}': ['brick_breaker']
                for pinset in (brick_breaker.NEW_REVIEWED, brick_breaker.NEW_STYLE_REVIEWED) for name, pins in pinset.items() for sid in pins}
        except (ValueError, KeyError) as exc:
            edition_problems.append(str(exc))
    if 'endless_runner' not in problems:
        for pinset in (skill_runner.NEW_REVIEWED, skill_runner.NEW_STYLE_REVIEWED):
            for name, pins in pinset.items():
                for sid in pins:
                    edition_connected.setdefault(f'{name}::{sid}', []).append('endless_runner')
    if 'racing' not in problems:
        for name, pins in racing.NEW_REVIEWED.items():
            for sid in pins:
                edition_connected.setdefault(f'{name}::{sid}', []).append('racing')
    if 'arcade_shooter' not in problems:
        for pinset in (arcade_shooter.NEW_REVIEWED, arcade_shooter.NEW_STYLE_REVIEWED):
            for name, pins in pinset.items():
                for sid in pins:
                    edition_connected.setdefault(f'{name}::{sid}', []).append('arcade_shooter')
    if 'falling_blocks' not in problems:
        for name, pins in falling_blocks.NEW_REVIEWED.items():
            for sid in pins:
                edition_connected.setdefault(f'{name}::{sid}', []).append('falling_blocks')
    if 'tower_defense' not in problems:
        for name, pins in tower_defense.NEW_REVIEWED.items():
            for sid in pins:
                edition_connected.setdefault(f'{name}::{sid}', []).append('tower_defense')
    if 'dungeon' not in problems:
        for name, pins in dungeon.NEW_REVIEWED.items():
            for sid in pins:
                edition_connected.setdefault(f'{name}::{sid}', []).append('dungeon')
    for kind in grid_games.PLANS:
        route = f'grid_{kind}'
        if route in problems:
            continue
        for name, pins in grid_games.new_pins_for(kind).items():
            for sid in pins:
                edition_connected.setdefault(f'{name}::{sid}', []).append(route)
    edition_ids = {f'{Path(skill.source).name}::{skill.id}' for skill in edition.skills.values()}
    edition_connected = {k: v for k, v in edition_connected.items() if k in edition_ids}
    return {'new_edition_total': len(edition_ids), 'new_edition_connected': edition_connected,
            'new_edition_not_connected': sorted(edition_ids - edition_connected.keys()),
            'new_edition_issues': edition_problems,
            'new_total': len(uploaded), 'connected_count': len(connected),
            'not_connected_count': len(pending), 'connected': connected,
            'not_connected': pending, 'unavailable_plans': problems,
            'warning': 'Connected means an exact pinned fixed-plan adapter, not general composition or real-browser verification.'}


def main() -> None:
    import json
    print(json.dumps(report(), indent=2))


if __name__ == '__main__':
    main()
