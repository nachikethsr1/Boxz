"""The level folders are indexes; original mixed-level source files remain intact."""
from pathlib import Path

from boxz.skills.coverage import report
from boxz.skills.text_registry import LIBRARIES_DIR
from tools.index_text_skills import inventory, render_indexes


def test_all_source_entries_are_indexed_by_declared_level():
    groups = inventory()
    assert len(list(LIBRARIES_DIR.glob('*.txt'))) == 31
    assert {name: len(rows) for name, rows in groups.items()} == {
        'basic': 253, 'medium': 167, 'advanced': 41, 'unclassified': 169,
    }
    allowed = {'basic': {'BASIC'}, 'medium': {'INTERMEDIATE', 'MEDIUM'},
               'advanced': {'ADVANCED', 'ULTRA'}}
    for group, rows in groups.items():
        keys = [(filename, sid) for filename, _, sid, _, _ in rows]
        assert len(keys) == len(set(keys))
        if group in allowed:
            assert all(level in allowed[group] for _, _, _, _, level in rows)
        else:
            assert all(level not in set.union(*allowed.values()) for _, _, _, _, level in rows)
    # Same ID in different editions remains discoverable in both sources.
    aabb = [row for rows in groups.values() for row in rows if row[2] == 'aabb_overlap']
    assert len(aabb) >= 2
    assert len({row[0] for row in aabb}) == len(aabb)


def test_level_indexes_are_current_and_point_to_existing_lines():
    for path, expected in render_indexes().items():
        assert path.read_text(encoding='utf-8') == expected
    for rows in inventory().values():
        for filename, line, sid, _, _ in rows:
            source = (LIBRARIES_DIR / filename).read_text(encoding='utf-8').splitlines()
            assert source[line - 1].strip() == f'=== SKILL: {sid}'


def test_coverage_and_pinned_routes_survive_move():
    coverage = report()
    assert (coverage['connected_count'], coverage['new_total']) == (219, 219)
    assert len(coverage['new_edition_connected']) == coverage['new_edition_total'] == 100
    assert not coverage['unavailable_plans']
    assert not coverage['new_edition_issues']
    assert not coverage['not_connected']
    assert not coverage['new_edition_not_connected']
