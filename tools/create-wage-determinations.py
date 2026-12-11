import os
import itertools
import sys

import cachier
import httpx
import orjson

from usdol_wage_determination_model import WageDetermination

from parse_document import get_construction_types, get_counties, get_excluded_scopes, get_job_wages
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


def get_effective_dates(decision_number, modification_number, publication_date):
    effective_dates = {'start_date': publication_date}
    superseding_record = get_superseding_record(decision_number, modification_number)
    if superseding_record:
        effective_dates['end_date'] = get_publication_date(superseding_record[4])
    return effective_dates


def create_wage_determinations(decision_number, modification_number, active, state, document):
    publication_date = get_publication_date(document)
    counties = get_counties(state, document)
    construction_types = get_construction_types(document)
    excluded_scopes = get_excluded_scopes(document, counties)
    job_wages = get_job_wages(state, document)
    common = {
        'decision_number': decision_number,
        'modification_number': modification_number,
        'publication_date': publication_date,
        'effective': get_effective_dates(decision_number, modification_number, publication_date),
        'active': active,
    }
    wage_determinations = []
    for construction_type, county, job_wage in itertools.product(construction_types, counties, job_wages):
        if job_wage.construction_types is not None and construction_type not in job_wage.construction_types:
            continue
        if job_wage.counties is not None and county not in job_wage.counties:
            continue
        if (construction_type, county) in excluded_scopes:
            continue
        wage_determination = {
            **common,
            'construction_type': construction_type,
            'location': {'state': state, 'county': county},
            'rate_identifier': job_wage.rate_identifier,
            'survey_date': job_wage.survey_date,
            'job': job_wage.job,
        }
        if job_wage.wage is not None:
            wage_determination['wage'] = job_wage.wage
        if job_wage.notes is not None:
            wage_determination['notes'] = job_wage.notes
        wage_determinations.append(WageDetermination(**wage_determination))
    if not wage_determinations:
        raise ValueError('No wage determinations found')
    return wage_determinations


def serialize_wage_determinations(wage_determinations):
    serialized_wage_determinations = [orjson.loads(w.model_dump_json()) for w in wage_determinations]
    for serialized_wage_determination in serialized_wage_determinations:
        WageDetermination(**serialized_wage_determination)  # Confirm the output round-trips through the model
    return serialized_wage_determinations


def write_wage_determination_records(decision_number, modification_number, state, wage_determinations):
    wage_determination_path = os.path.join('data', 'wage-determinations', state)
    wage_determination_filename = os.path.join(wage_determination_path, f'{decision_number}.{modification_number}.json')
    os.makedirs(wage_determination_path, exist_ok=True)
    print(f'Writing wage determination record to {wage_determination_filename}')
    with open(wage_determination_filename, 'wb') as wage_determination_file:
        wage_determination_records = {f'{decision_number}.{modification_number}': wage_determinations}
        wage_determination_file.write(orjson.dumps(wage_determination_records, option=orjson.OPT_INDENT_2))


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
            wage_determinations = create_wage_determinations(decision_number, modification_number, active, state,
                                                             document)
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
