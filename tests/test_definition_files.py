from tools.check_definitions import FILES, check


def test_uploaded_definition_files_are_structurally_valid():
    counts, errors, collisions = check()
    assert not errors
    assert list(counts.values()) == [156, 120, 120]
    # Ambiguous everyday words must not silently select a single meaning.
    assert {entry[0] for entry in collisions['bike']} == {'bicycle', 'motorbike'}
    assert len(collisions['map']) >= 2


def test_check_reports_duplicate_ids_missing_fields_and_aliases(tmp_path):
    template = '''=== DEFINITION: {ident}
NAME: Example
ALIASES: bike | example
GAME_CONTEXT: Example
MEANING: Example
VISUAL: Example
BEHAVIOR: Example
RELATIONSHIPS: Example
NEEDS_TO_WORK: Example
ASK_IF_UNCLEAR: Example
=== END DEFINITION
'''
    first = tmp_path / 'first.txt'
    second = tmp_path / 'second.txt'
    first.write_text(template.format(ident='one'))
    second.write_text(template.format(ident='two').replace('VISUAL: Example\n', '') + template.format(ident='one'))
    counts, errors, collisions = check([first, second])
    assert counts == {'first.txt': 1, 'second.txt': 2}
    assert any('missing or empty VISUAL' in error for error in errors)
    assert any('duplicate ID' in error for error in errors)
    assert {ref[0] for ref in collisions['bike']} == {'one', 'two'}


def test_check_reports_missing_file_and_incomplete_definition(tmp_path):
    incomplete = tmp_path / 'incomplete.txt'
    incomplete.write_text('=== DEFINITION: unfinished\nNAME: Test\n')
    _, errors, _ = check([incomplete, tmp_path / 'missing.txt'])
    assert any('missing end marker' in error for error in errors)
    assert any('missing.txt' in error for error in errors)
