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

