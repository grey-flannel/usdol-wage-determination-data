"""Every record in the newest published folder must regenerate byte for byte from its source document."""

import difflib
import itertools
from pathlib import Path

import orjson
import pytest

from build_records import create_wage_determinations, dump_wage_determination_records, serialize_wage_determinations


repo_path = Path(__file__).parent.parent
published_path = repo_path / 'wage-determinations'
documents_path = Path(__file__).parent / 'documents'


def version_key(path):
    return tuple(int(part) for part in path.name.split('.'))


newest_published_path = max((p for p in published_path.iterdir() if p.is_dir()), key=version_key)
record_paths = sorted(newest_published_path.glob('*.json'))


def describe_difference(published, generated):
    # Diff a window from the first changed line, since diffing a whole multi-megabyte record file takes minutes
    published_lines = published.decode().splitlines(keepends=True)
    generated_lines = generated.decode().splitlines(keepends=True)
    pairs = zip(published_lines, generated_lines)
    first = next((n for n, (p, g) in enumerate(pairs) if p != g), min(len(published_lines), len(generated_lines)))
    start = max(first - 3, 0)
    window = slice(start, first + 500)
    diff = difflib.unified_diff(published_lines[window], generated_lines[window], 'published', 'regenerated', n=3)
    return f'First difference at line {first + 1}:\n' + ''.join(itertools.islice(diff, 2, 60))


@pytest.mark.parametrize('record_path', record_paths, ids=[p.stem for p in record_paths])
def test_published_record_regenerates(record_path):
    decision_number, modification_number = record_path.stem.split('.')
    modification_number = int(modification_number)
    published = record_path.read_bytes()
    published_records = orjson.loads(published)[record_path.stem]
    # The active flag and end date come from SAM.gov rather than the document, so take them from the published record
    active = published_records[0]['active']
    end_date = published_records[0]['effective']['end_date']
    document = (documents_path / f'{record_path.stem}.txt').read_text()
    wage_determinations = create_wage_determinations(decision_number, modification_number, active, document, end_date)
    generated = dump_wage_determination_records(decision_number, modification_number,
                                                serialize_wage_determinations(wage_determinations))
    if generated != published:
        pytest.fail(f'{record_path.stem} changed\n' + describe_difference(published, generated), pytrace=False)
