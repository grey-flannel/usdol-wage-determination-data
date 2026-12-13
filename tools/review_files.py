"""The legacy review's working files, in data/legacy-review/{state}/, and the parsed records they are made from, for
the review tools. Run them from the repo root, over a data set the refresh pipeline has run on."""

import pathlib

import orjson

from refresh import DEFAULT_DATASET, get_fallback_counties, parse_document_entry, read_document, read_json
from review_edits import get_effective_edits


WORKING_PATH = pathlib.Path('data', 'legacy-review')
# Each edit's fields, in the order a review file gives them
EDIT_FIELDS = ('op', 'match', 'set', 'each', 'source_lines', 'reason', 'basis')


def working_file(name, suffix):
    return WORKING_PATH / name[:2] / f'{name}.{suffix}'


def read_working(name, suffix, default=None):
    return read_json(working_file(name, suffix), default)


def write_working(name, suffix, value):
    path = working_file(name, suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(orjson.dumps(value, option=orjson.OPT_INDENT_2) + b'\n')


def read_effective_edits(name):
    """The edits a document's readers agreed on: the first reader's, as the second's confirm.json leaves them."""
    edits = read_working(name, 'edits.json')
    if edits is None:
        raise SystemExit(f'{name}: no {working_file(name, "edits.json")}')
    return [{field: edit[field] for field in EDIT_FIELDS if field in edit}
            for edit in get_effective_edits(edits, read_working(name, 'confirm.json'))]


def parse_records(name, dataset_path=DEFAULT_DATASET):
    """A document's text and its records as the refresh pipeline parses them before any review, each paired with
    the first and last line of its rate block."""
    manifest = read_json(dataset_path / 'manifest.json', None)
    if manifest is None or name not in manifest['documents']:
        raise SystemExit(f'{name}: not in {dataset_path}; run tools/refresh.py first')
    entry = manifest['documents'][name]
    text = read_document(dataset_path, name)
    fallback_counties = get_fallback_counties(dataset_path, name, text, manifest['documents'],
                                              manifest['decisions'][entry['decision_number']])
    parsed, records = parse_document_entry(name, text, entry['active'], entry['end_date'], None, fallback_counties)
    if parsed['outcome'] != 'parsed':
        raise SystemExit(f'{name}: {parsed["error"]["type"]}: {parsed["error"]["message"]}')
    return text, [({field: value for field, value in record.items() if field not in ('verification', 'provenance')},
                   tuple(record['provenance'].get('source_lines', ()))) for record in records]
