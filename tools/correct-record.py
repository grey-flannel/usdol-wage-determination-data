"""Add a correction of one published record to corrections.json, which refresh.py applies on its next run:

    uv run tools/correct-record.py ID FIELD=VALUE [FIELD=VALUE ...] --reason TEXT [--dataset DIR]
    uv run tools/correct-record.py VI20260001.0-1b2c40aae86a0d50 wage.rate=7.35 --reason 'Source line 20 reads 7.35'

The record is looked up in a data set directory (data/dataset by default; tools/restore-dataset.bash fills one from the
latest release), corrected and validated against the model, and nothing is written unless that works. A value is text,
or JSON when it is null, which takes the field away, or a list or object, as wage.fringe.holidays='["Labor Day"]'.
"""

import argparse
import pathlib
import sys

import orjson

from record_corrections import CorrectionError, correct_records, get_document_key
from refresh import DEFAULT_CORRECTIONS, DEFAULT_DATASET, read_corrections, read_published_records


def parse_setting(text):
    path, equals, value = text.partition('=')
    if not equals:
        raise argparse.ArgumentTypeError(f'{text} is not FIELD=VALUE')
    try:
        return path, orjson.loads(value) if value == 'null' or value[:1] in ('[', '{') else value
    except orjson.JSONDecodeError as error:
        raise argparse.ArgumentTypeError(f'{path}: {error}') from None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('id', help='the id of the published record')
    parser.add_argument('settings', nargs='+', type=parse_setting, metavar='FIELD=VALUE')
    parser.add_argument('--reason', required=True, help='why, with the evidence; it is published in the manifest')
    parser.add_argument('--dataset', type=pathlib.Path, default=DEFAULT_DATASET)
    parser.add_argument('--corrections', type=pathlib.Path, default=DEFAULT_CORRECTIONS)
    arguments = parser.parse_args()
    correction = {'id': arguments.id, 'set': dict(arguments.settings), 'reason': arguments.reason}
    corrections = read_corrections(arguments.corrections)
    key = get_document_key(arguments.id)
    records = read_published_records(arguments.dataset / 'records', key[:2]).get(key, [])
    try:
        before = correct_records(records, [c for c in corrections if get_document_key(c['id']) == key])
        after = correct_records(before, [correction])
    except CorrectionError as error:
        print(error, file=sys.stderr)
        return 1
    changed = [(old, new) for old, new in zip(before, after) if old != new]
    if not changed:
        print('The record already reads that way, so nothing was added', file=sys.stderr)
        return 1
    for name, record in zip(('Before', 'After'), changed[0]):
        print(f'{name}:\n{orjson.dumps(record, option=orjson.OPT_INDENT_2).decode()}')
    arguments.corrections.write_bytes(orjson.dumps([*corrections, correction], option=orjson.OPT_INDENT_2) + b'\n')
    print(f'Added to {arguments.corrections}. Commit it, and the next refresh publishes it.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
