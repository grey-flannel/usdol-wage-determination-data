"""Builds model records from a parsed document. Like parse_document, this module does no I/O."""

import itertools

import orjson

from usdol_wage_determination_model import WageDetermination

from parse_document import get_construction_types, get_counties, get_excluded_scopes, get_job_wages
from parse_document import get_publication_date


# Decision number prefixes that aren't the USPS code of their state or territory
USPS_STATE_CODES = {'CM': 'MP'}  # Northern Mariana Islands


# Flattened record columns, in the order of the model's model_dump_tuple
FIELD_NAMES = (
    'decision_number',
    'modification_number',
    'publication_date',
    'effective.start_date',
    'effective.end_date',
    'active',
    'construction_type',
    'location.state',
    'location.county',
    'location.zone.center.latitude',
    'location.zone.center.longitude',
    'location.zone.radius_min',
    'location.zone.radius_max',
    'survey_date',
    'job.classification',
    'job.subclassification',
    'wage.currency',
    'wage.rate',
    'wage.fringe.fixed',
    'wage.fringe.percentage',
    'wage.fringe.holidays',
    'notes',
)


def covers_scope(job_wage, construction_type, county, excluded_scopes):
    """Whether a row applies to a construction type and county of its document."""
    if job_wage.construction_types is not None and construction_type not in job_wage.construction_types:
        return False
    if job_wage.counties is not None and county not in job_wage.counties:
        return False
    return (construction_type, county) not in excluded_scopes


def create_wage_determinations(decision_number, modification_number, active, document, end_date=None,
                               fallback_counties=None):
    """The document's records. fallback_counties stands in for the header's county list when it names none, as a
    legacy statewide decision's doesn't."""
    state = decision_number[0:2]
    publication_date = get_publication_date(document)
    counties = get_counties(state, document) or list(fallback_counties or [])
    construction_types = get_construction_types(document)
    excluded_scopes = get_excluded_scopes(document, counties)
    job_wages = get_job_wages(state, document, counties)
    effective = {'start_date': publication_date}
    if end_date is not None:
        effective['end_date'] = end_date
    common = {
        'decision_number': decision_number,
        'modification_number': modification_number,
        'publication_date': publication_date,
        'effective': effective,
        'active': active,
    }
    wage_determinations = []
    for construction_type, county, job_wage in itertools.product(construction_types, counties, job_wages):
        if not covers_scope(job_wage, construction_type, county, excluded_scopes):
            continue
        wage_determination = {
            **common,
            'construction_type': construction_type,
            'location': {'state': USPS_STATE_CODES.get(state, state), 'county': county},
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


def dump_wage_determination_records(decision_number, modification_number, serialized_wage_determinations):
    wage_determination_records = {f'{decision_number}.{modification_number}': serialized_wage_determinations}
    return orjson.dumps(wage_determination_records, option=orjson.OPT_INDENT_2)
