import os
import itertools
import sys

import cachier
import httpx

from build_records import create_wage_determinations, dump_wage_determination_records, serialize_wage_determinations
from parse_document import get_publication_date


http_client = httpx.Client()


def write_wage_determination_document(decision_number, modification_number, state, document):
    document_path = os.path.join('data', 'documents', state)
    document_filename = os.path.join(document_path, f'{decision_number}.{modification_number}.txt')
    if os.path.isfile(document_filename):
        return
    os.makedirs(document_path, exist_ok=True)
    print(f'Writing wage determination document to {document_filename}')
    with open(document_filename, 'w') as document_file:
        document_file.write(document)


# An interrupted or concurrent run can leave a cache entry marked as in progress; recalculate rather than wait on it
@cachier.cachier(wait_for_calc_timeout=30)
def get_wage_determination_record_from_sam(decision_number, modification_number):
    state = decision_number[0:2]
    api_url = f'https://sam.gov/api/prod/wdol/v1/wd/{decision_number}/{modification_number}'
    print(f'Fetching {decision_number} modification {modification_number} from {api_url}')
    response = http_client.get(api_url)
    try:
        record = response.json()
        active = record.get('active', False)
        document = record['document']
        return (decision_number, modification_number, active, state, document)
    except Exception:
        return None


def get_wage_determination_record_from_document(decision_number, modification_number):
    state = decision_number[0:2]
    document_filename = f'data/documents/{state}/{decision_number}.{modification_number}.txt'
    print(f'Fetching {decision_number} modification {modification_number} from {document_filename}')
    try:
        with open(document_filename) as document_file:
            active = False  # This is an assumption but mostly likely all local doc records are inactive
            document = document_file.read()
        return (decision_number, modification_number, active, state, document)
    except Exception:
        return None


def get_wage_determination_record(decision_number, modification_number):
    sam_record = get_wage_determination_record_from_sam(decision_number, modification_number)
    if sam_record:
        state = sam_record[3]
        document = sam_record[4]
        write_wage_determination_document(decision_number, modification_number, state, document)
        return sam_record
    file_record = get_wage_determination_record_from_document(decision_number, modification_number)
    if file_record:
        return file_record
    return {}


def get_wage_determination_records(decision_number):
    modification_numbers = itertools.count()
    records = (get_wage_determination_record(decision_number, m) for m in modification_numbers)
    return itertools.takewhile(lambda r: r, records)


def get_superseding_record(decision_number, modification_number):
    superseding_record = get_wage_determination_record(decision_number, modification_number + 1)
    if superseding_record:
        return superseding_record
    next_year = int(decision_number[2:6]) + 1
    next_decision_number = f'{decision_number[0:2]}{next_year}{decision_number[6:]}'
    superseding_record = get_wage_determination_record(next_decision_number, 0)
    return superseding_record


def get_effective_end_date(decision_number, modification_number):
    superseding_record = get_superseding_record(decision_number, modification_number)
    if superseding_record:
        return get_publication_date(superseding_record[4])
    return None


def write_wage_determination_records(decision_number, modification_number, state, wage_determinations):
    wage_determination_path = os.path.join('data', 'wage-determinations', state)
    wage_determination_filename = os.path.join(wage_determination_path, f'{decision_number}.{modification_number}.json')
    os.makedirs(wage_determination_path, exist_ok=True)
    print(f'Writing wage determination record to {wage_determination_filename}')
    with open(wage_determination_filename, 'wb') as wage_determination_file:
        wage_determination_file.write(
            dump_wage_determination_records(decision_number, modification_number, wage_determinations))


def get_decision_numbers(decision_numbers_parameter):
    try:
        with open(decision_numbers_parameter) as decision_numbers_file:
            return [d.strip() for d in decision_numbers_file if d.strip()]
    except OSError:
        return [d.upper() for d in decision_numbers_parameter.split(',')]


def main():
    decision_numbers = get_decision_numbers(sys.argv[1])
    record_list = [r for n in decision_numbers for r in get_wage_determination_records(n)]
    print(f'Collected {len(record_list)} wage determination documents to be parsed')
    for decision_number, modification_number, active, state, document in record_list:
        try:
            end_date = get_effective_end_date(decision_number, modification_number)
            wage_determinations = create_wage_determinations(decision_number, modification_number, active, document,
                                                             end_date)
        except Exception as error:
            print(f'Unable to parse document {decision_number}.{modification_number}: {error}')
            continue
        try:
            wage_determinations = serialize_wage_determinations(wage_determinations)
        except Exception as error:
            print(f'Unable to validate wage determinations from {decision_number}.{modification_number}: {error}')
            continue
        write_wage_determination_records(decision_number, modification_number, state, wage_determinations)


if __name__ == '__main__':
    main()
