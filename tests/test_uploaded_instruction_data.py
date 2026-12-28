import json
import pytest

from boxz.data.instructions import load_instruction_file


def test_jsonl_txt_upload_is_read_as_jsonl(tmp_path):
    path = tmp_path / 'upload.jsonl.txt'
    rows = [{'messages': [{'role': 'user', 'content': 'Hey'},
                          {'role': 'assistant', 'content': 'Hello!'}]}]
    path.write_text('\n'.join(json.dumps(r) for r in rows), encoding='utf-8')
    examples = load_instruction_file(path)
    assert len(examples) == 1
    assert examples[0].messages == rows[0]['messages']


def test_malformed_jsonl_txt_reports_error_instead_of_silent_empty_data(tmp_path):
    path = tmp_path / 'upload.JSONL.TXT'
    path.write_text('{not valid json}\n', encoding='utf-8')
    with pytest.raises(json.JSONDecodeError):
        load_instruction_file(path)



def test_jsonl_with_numbered_duplicate_suffix_is_loaded(tmp_path):
    path = tmp_path / 'training.jsonl (1).txt'
    row = {'messages': [{'role': 'user', 'content': 'Hello'},
                        {'role': 'assistant', 'content': 'Hi there'}]}
    path.write_text(json.dumps(row) + '\n', encoding='utf-8')
    assert load_instruction_file(path)[0].messages == row['messages']


def test_bad_numbered_jsonl_upload_fails_loudly(tmp_path):
    path = tmp_path / 'training.JSONL (2).TXT'
    path.write_text('not-json\n', encoding='utf-8')
    with pytest.raises(json.JSONDecodeError):
        load_instruction_file(path)
