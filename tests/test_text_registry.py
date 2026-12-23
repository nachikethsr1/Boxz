"""Text registry inventories untrusted snippets; it never executes them."""
from pathlib import Path
import subprocess
import sys

from boxz.skills.text_registry import TextRegistry


def block(sid, deps='none', lang='JavaScript', extra=''):
    return (f'=== SKILL: {sid}\nNAME: {sid}\nPURPOSE: example\nLANGUAGE: {lang}\n'
            f'DEPENDS_ON: {deps}\nINPUTS: x\nOUTPUTS: y\n{extra}'
            f'CODE:\nthrow new Error("do not execute");\n=== END SKILL\n')


def test_real_library_inventory_and_cross_library_dependencies():
    reg = TextRegistry.load()
    assert len(reg.skills) == 530
    assert len(reg.sources) == 21
    assert not reg.duplicates
    assert not reg.issues
    result = reg.resolve_dependencies(['implement_pathfinding'])
    assert result['ok']
    assert result['order'] == ['create_grid', 'get_grid_neighbors', 'implement_priority_queue', 'implement_pathfinding']
    assert reg.get_skill('implement_pathfinding').fields['EXAMPLE']
    assert any(s.id == 'render_minimap' for s in reg.search_skills('minimap'))
    missing = reg.resolve_dependencies(['move_and_collide'])
    assert not missing['ok']
    assert 'missing' in str(missing['errors'])


def test_duplicate_missing_cycle_conflict_and_language(tmp_path):
    path = tmp_path / 'test.txt'
    path.write_text(block('a', 'b') + block('b', 'a') + block('dupe') + block('dupe') +
                    block('c', 'missing') + block('d', 'e', extra='CONFLICTS_WITH: e\n') +
                    block('e', lang='Python'))
    reg = TextRegistry.load([path])
    assert 'dupe' not in reg.skills and 'dupe' in reg.duplicates
    assert any('cycle:' in e for e in reg.resolve_dependencies(['a'])['errors'])
    assert any('missing' in e for e in reg.resolve_dependencies(['c'])['errors'])
    errors = reg.resolve_dependencies(['d'])['errors']
    assert any('conflict:' in e for e in errors)
    assert any('language incompatibility:' in e for e in errors)
    assert not reg.resolve_dependencies(['dupe'])['ok']


def test_bad_input_is_reported_and_never_executed(tmp_path):
    marker = tmp_path / 'owned'
    path = tmp_path / 'bad.txt'
    path.write_text(block('a', 'broken dependency') + '=== SKILL: unterminated\nNAME: bad\n' +
                    f'CODE:\nopen({str(marker)!r}, "w")\n')
    reg = TextRegistry.load([path, tmp_path / 'absent'])
    assert any('unparsed dependency' in x['message'] for x in reg.issues)
    assert any('end marker' in x['message'] for x in reg.issues)
    assert any('cannot read' in x['message'] for x in reg.issues)
    assert not reg.resolve_dependencies(['a'])['ok']
    assert not marker.exists()


def test_cli_returns_errors_for_missing_dependencies(tmp_path):
    path = tmp_path / 'skills.txt'
    path.write_text(block('a', 'missing'))
    p = subprocess.run([sys.executable, '-m', 'boxz.skills.text_registry', '--library', str(path),
                        'resolve', 'a'], capture_output=True, text=True)
    assert p.returncode == 1
    assert 'missing or duplicate skill' in p.stdout
