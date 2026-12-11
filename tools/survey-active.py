"""Survey every active decision on SAM.gov: download the latest modification of each and report how it parses.

Usage: survey-active.py download | parse
"""

import collections
import os
import sys

import httpx
import orjson

from build_records import create_wage_determinations, dump_wage_determination_records
from build_records import serialize_wage_determinations
from parse_document import is_flat_layout
from sam_client import SamClient, SamError


survey_path = os.path.join('data', 'survey')
index_filename = os.path.join(survey_path, 'index.json')
results_filename = os.path.join(survey_path, 'results.jsonl')

sam_client = SamClient(httpx.Client(timeout=60.0))


def get_document_filename(record):
    decision_number = record['fullReferenceNumber'].upper()
    return os.path.join('data', 'documents', decision_number[:2],
                        f'{decision_number}.{record["revisionNumber"]}.txt')


def download():
    os.makedirs(survey_path, exist_ok=True)
    records = sam_client.get_active_index()
    with open(index_filename, 'wb') as index_file:
        index_file.write(orjson.dumps(records))
    print(f'Indexed {len(records)} active decisions')
    missing = 0
    for count, record in enumerate(records, start=1):
        document_filename = get_document_filename(record)
        if os.path.isfile(document_filename):
            continue
        decision_number = record['fullReferenceNumber'].upper()
        try:
            document = sam_client.get_document(decision_number, record['revisionNumber'])
        except SamError as error:
            print(f'ERROR {error}')
            document = None
        if document is None:
            print(f'MISSING {decision_number}.{record["revisionNumber"]}')
            missing += 1
            continue
        os.makedirs(os.path.dirname(document_filename), exist_ok=True)
        with open(document_filename, 'w') as document_file:
            document_file.write(document)
        if count % 100 == 0:
            print(f'Downloaded {count} of {len(records)}')
    print(f'Done, {missing} documents missing')


def write_records(decision_number, modification_number, wage_determinations):
    records_path = os.path.join('data', 'wage-determinations', decision_number[:2])
    os.makedirs(records_path, exist_ok=True)
    with open(os.path.join(records_path, f'{decision_number}.{modification_number}.json'), 'wb') as records_file:
        records_file.write(dump_wage_determination_records(decision_number, modification_number, wage_determinations))


def parse():
    with open(index_filename, 'rb') as index_file:
        records = orjson.loads(index_file.read())
    outcomes = collections.Counter()
    total_records = 0
    with open(results_filename, 'wb') as results_file:
        for record in records:
            decision_number = record['fullReferenceNumber'].upper()
            modification_number = record['revisionNumber']
            result = {'decision_number': decision_number, 'modification_number': modification_number}
            try:
                with open(get_document_filename(record)) as document_file:
                    document = document_file.read()
            except OSError:
                result['outcome'] = 'missing'
            else:
                result['layout'] = 'flat' if is_flat_layout(document) else 'legacy'
                result['bytes'] = len(document)
                try:
                    wage_determinations = serialize_wage_determinations(
                        create_wage_determinations(decision_number, modification_number, True, document))
                    write_records(decision_number, modification_number, wage_determinations)
                    result['outcome'] = 'parsed'
                    result['records'] = len(wage_determinations)
                    total_records += len(wage_determinations)
                except Exception as error:  # noqa: BLE001 - every failure is a survey finding
                    result['outcome'] = 'failed'
                    result['error_type'] = type(error).__name__
                    result['error'] = str(error)[:500]
            outcomes[(result.get('layout'), result['outcome'])] += 1
            results_file.write(orjson.dumps(result) + b'\n')
    for (layout, outcome), count in sorted(outcomes.items(), key=str):
        print(f'{layout} {outcome}: {count}')
    print(f'{total_records} records from {len(records)} decisions, details in {results_filename}')


if __name__ == '__main__':
    {'download': download, 'parse': parse}[sys.argv[1]]()
