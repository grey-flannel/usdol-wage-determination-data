"""Builds model records from a parsed document. Like parse_document, this module does no I/O."""

import itertools

import orjson

from usdol_wage_determination_model import WageDetermination

from dataset import get_county_fips
from parse_document import get_boundary_scope, get_construction_types, get_excluded_scopes, get_header_counties
from parse_document import get_independent_cities
from parse_document import get_job_wages, get_minimum_wages, get_publication_date, get_restrictions
from parse_document import name_independent_cities, unquote_document


# Decision number prefixes that aren't the USPS code of their state or territory
USPS_STATE_CODES = {'CM': 'MP'}  # Northern Mariana Islands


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
    legacy statewide decision's doesn't, written as a header writes it, with an asterisk on each independent city."""
    return [wage_determination for wage_determination, _ in create_located_wage_determinations(
        decision_number, modification_number, active, document, end_date, fallback_counties)]


def create_located_wage_determinations(decision_number, modification_number, active, document, end_date=None,
                                       fallback_counties=None):
    """The document's records, as create_wage_determinations makes them, each paired with the first and last line of
    the document it was read from, for its provenance."""
    state = decision_number[0:2]
    document = unquote_document(document)
    publication_date = get_publication_date(document)
    counties, independent_cities = get_header_counties(state, document)
    if not counties and fallback_counties:
        counties = name_independent_cities(list(fallback_counties))
        independent_cities = get_independent_cities(list(fallback_counties), counties)
    counties, boundary_areas = get_boundary_scope(state, document, counties)
    usps_state = USPS_STATE_CODES.get(state, state)
    locations = {}
    for county in counties:
        locations[county] = {'state': usps_state, 'county': county}
        county_fips = get_county_fips(usps_state, county, county in independent_cities)
        if county_fips is not None:
            locations[county]['county_fips'] = county_fips
    construction_types = get_construction_types(document)
    excluded_scopes = get_excluded_scopes(document, counties)
    job_wages = get_job_wages(state, document, counties)
    minimum_wages = get_minimum_wages(document)
    restrictions = get_restrictions(document, counties)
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
    if restrictions is not None:
        common['restrictions'] = restrictions
    wage_determinations = []
    for construction_type, county, job_wage in itertools.product(construction_types, counties, job_wages):
        if not covers_scope(job_wage, construction_type, county, excluded_scopes):
            continue
        location = locations[county]
        if job_wage.areas and county in job_wage.areas:
            location = {**location, 'area': job_wage.areas[county]}
        elif county in boundary_areas:
            location = {**location, 'area': boundary_areas[county]}
        wage_determination = {
            **common,
            'construction_type': construction_type,
            'location': location,
            'rate_identifier': job_wage.rate_identifier,
            'survey_date': job_wage.survey_date,
            'job': job_wage.job,
        }
        if job_wage.wage is not None:
            wage_determination['wage'] = job_wage.wage
        if minimum_wages:
            wage_determination['minimum_wages'] = minimum_wages
        if job_wage.notes is not None:
            wage_determination['notes'] = job_wage.notes
        wage_determinations.append((WageDetermination(**wage_determination), job_wage.source_lines))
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
