"""Data set logic for the refresh pipeline: end dates, county FIPS codes, structural checks and run-to-run changes.
No I/O."""

import decimal
import hashlib
import itertools
import re
import unicodedata

import orjson

from county_fips import CENSUS_COUNTIES
from parse_document import get_boundary_scope, get_construction_types, get_counties, get_excluded_scopes
from parse_document import get_unmeasured_point_lists, name_independent_cities, unquote_document


# Classifications in the active corpus run to 1,028 characters at the 99th percentile, 2,059 at the 99.9th and 4,117
# with zone pay text left in it. The longest that are only a group's list of jobs reach 3,702 (Nevada's SANV2025-001).
MAX_CLASSIFICATION_LENGTH = 4000
# Text of a rate line (a dotted leader, or a rate followed by a fringe) inside a classification means a row swallowed
# the next. Other dollar amounts are expected: premium schedules without a heading stay in the classification, and
# some classifications name contract values ('ELECTRICAL CONTRACTS OVER $1,500,000').
RATE_TEXT = re.compile(r'\.{3,}\s*\$|\$\s*[0-9]+\.[0-9]{2}\s+[0-9]+\.[0-9]{2}')


def document_key(decision_number, modification_number):
    return f'{decision_number}.{modification_number}'


def split_document_key(key):
    decision_number, modification_number = key.split('.')
    return decision_number, int(modification_number)


# Hex digits of a record's identifying fields kept in its id: 64 bits, far past a document's record count
RECORD_ID_DIGITS = 16


def get_identity(record):
    """The fields that say which job, rate block and place a record prices, apart from its document."""
    location = {name: value for name, value in record['location'].items() if name != 'county_fips'}
    return [record['construction_type'], location, record['rate_identifier'], record['survey_date'], record['job']]


def get_rate_order(record):
    """Where a record falls among records of the same identity: by rate, then by everything else, so the order
    doesn't depend on the order the parser read them in."""
    rate = (record.get('wage') or {}).get('rate')
    return (rate is not None, decimal.Decimal(rate) if rate is not None else 0,
            orjson.dumps(record, option=orjson.OPT_SORT_KEYS))


def get_record_ids(key, records):
    """Each record's id: the document key, then the first RECORD_ID_DIGITS hex digits of a SHA-256 of its identity
    (KS20260122.2-3f9a1c0e7b2d4a61). Records of one identity differ only in what the source prints without saying
    which applies, as IA20260028.1's four unlabelled ZONE 5 operator rates; the lowest rate keeps the plain id and
    the others add -2, -3 and so on in rate order. The id leaves out the wage, notes and holidays, so it holds
    through a correction to them."""
    digests = [hashlib.sha256(orjson.dumps(get_identity(record), option=orjson.OPT_SORT_KEYS)).hexdigest()
               [:RECORD_ID_DIGITS] for record in records]
    groups = {}
    for index, digest in enumerate(digests):
        groups.setdefault(digest, []).append(index)
    ids = [None] * len(records)
    for digest, indexes in groups.items():
        for rank, index in enumerate(sorted(indexes, key=lambda i: get_rate_order(records[i])), start=1):
            ids[index] = f'{key}-{digest}' + (f'-{rank}' if rank > 1 else '')
    return ids

def drop_duplicate_records(records, source_lines):
    """The records with every exact copy of an earlier one left out, their source lines, and how many were left out.

    SAM.gov prints some flat-layout rate rows twice in a block (KS20260122.2's ENGI0101-002), which the parser reads
    faithfully into identical records. A copy tells a consumer nothing and double counts the row, so the first is kept.
    """
    kept, kept_lines, seen = [], [], set()
    for record, lines in zip(records, source_lines, strict=True):
        key = orjson.dumps(record, option=orjson.OPT_SORT_KEYS)
        if key not in seen:
            seen.add(key)
            kept.append(record)
            kept_lines.append(lines)
    return kept, kept_lines, len(records) - len(kept)


def next_year_decision_number(decision_number):
    """The decision that replaces this one when the year rolls over: same state and sequence, next year."""
    return f'{decision_number[0:2]}{int(decision_number[2:6]) + 1}{decision_number[6:]}'


def get_end_dates(publication_dates, active_decisions):
    """Effective end date of each document, from the publication date of whatever supersedes it locally.

    publication_dates maps (decision number, modification number) to a publication date, for every document in
    the data set. A modification ends when the next one present is published. The last modification of a
    decision still in the active index has no end. The last one of a decision that has left the index ends when
    modification 0 of next year's decision is published, if that is in the data set.
    """
    modifications = {}
    for decision_number, modification_number in publication_dates:
        modifications.setdefault(decision_number, []).append(modification_number)
    end_dates = {}
    for decision_number, numbers in modifications.items():
        numbers.sort()
        for current, following in zip(numbers, numbers[1:]):
            end_dates[(decision_number, current)] = publication_dates[(decision_number, following)]
        last = (decision_number, numbers[-1])
        if decision_number in active_decisions:
            end_dates[last] = None
        else:
            end_dates[last] = publication_dates.get((next_year_decision_number(decision_number), 0))
    return end_dates


# County FIPS codes


# Census class code of an independent city: Virginia's, Baltimore, St. Louis and Carson City
INDEPENDENT_CITY_CLASS = 'C7'
CENSUS_NAME_SUFFIX = re.compile(r' (?:County|Parish|Borough|Census Area|Municipality|City and Borough|Municipio|'
                                r'District|Island|city)$')
# Areas the documents still name that the Census Bureau dropped before its 2020 file, with the codes they had, as
# CENSUS_COUNTIES entries. Each is given its own old code rather than that of a part or of the county that took it in.
# Codes and dates: https://www.census.gov/programs-surveys/geography/technical-documentation/county-changes.html
RETIRED_COUNTIES = {
    'AK': (
        ('02201', 'Prince of Wales-Outer Ketchikan Census Area', 'H5'),  # Split in 2008
        ('02231', 'Skagway-Yakutat-Angoon Census Area', 'H5'),  # Split in 1992
        ('02261', 'Valdez-Cordova Census Area', 'H5'),  # Split in 2019
        ('02280', 'Wrangell-Petersburg Census Area', 'H5'),  # Split in 2008
    ),
    'MT': (('30113', 'Yellowstone National Park', 'H5'),),  # Divided between Gallatin and Park Counties in 1997
    'VA': (
        ('51515', 'Bedford city', INDEPENDENT_CITY_CLASS),  # A town in Bedford County since 2013
        ('51560', 'Clifton Forge city', INDEPENDENT_CITY_CLASS),  # A town in Alleghany County since 2001
        ('51780', 'South Boston city', INDEPENDENT_CITY_CLASS),  # A town in Halifax County since 1995
    ),
}
# Names that stand for a whole territory of several county equivalents, which have no code by design, by USPS code
WHOLE_TERRITORIES = {('MP', 'Mariana')}
# Document county names no normalization turns into the Census name, by state
COUNTY_ALIASES = {
    ('AK', 'Northwest Artic'): 'Northwest Arctic Borough',  # Misspelled
    ('AK', 'Peninsula & Lake'): 'Lake and Peninsula Borough',
    ('AK', 'Prince Of Wales-Outer Ketchika'): 'Prince of Wales-Outer Ketchikan Census Area',  # Cut off
    ('AK', 'Wade Hampton'): 'Kusilvak Census Area',  # Renamed in 2015, same area
    ('DC', 'Washington, D.C.'): 'District of Columbia',
    ('PR', 'Luqillo'): 'Luquillo Municipio',  # Misspelled
}


def normalize_county(name):
    name = re.sub(r'\s+', ' ', name.upper().replace('.', '')).strip()
    return re.sub(r'^SAINTE? ', lambda m: 'STE ' if m[0].startswith('SAINTE') else 'ST ', name)


def county_key(name):
    """A county name reduced to its letters, so 'De Kalb' meets 'DeKalb', "Bayamo'n" 'Bayamón' and 'Saint Clair'
    'St. Clair'."""
    name = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode()
    return re.sub(r'[^A-Z]', '', normalize_county(name))


def index_census_counties(*tables):
    """Codes by (state, independent city, key), each Census name keyed with and without its suffix. A key that two
    entries of the same kind share would be a guess, so it maps to None."""
    codes = {}
    for state, entries in itertools.chain.from_iterable(table.items() for table in tables):
        for code, name, class_code in entries:
            for key in {county_key(name), county_key(CENSUS_NAME_SUFFIX.sub('', name))}:
                index_key = (state, class_code == INDEPENDENT_CITY_CLASS, key)
                codes[index_key] = code if codes.get(index_key, code) == code else None
    return codes


CENSUS_CODES = index_census_counties(CENSUS_COUNTIES, RETIRED_COUNTIES)


def get_county_fips(state, county, independent_city=False):
    """The Census FIPS code of a document's county name, or None when there is no single match.

    state is the USPS code. An independent city, which SAM.gov marks with an asterisk, matches only a Census
    independent city, so Virginia's Richmond city and Richmond County keep apart. Any other name matches a county
    first and an independent city only if no county has the name, as with 'Roanoke City' or 'Alexandria'.
    """
    key = county_key(COUNTY_ALIASES.get((state, county), county))
    if independent_city:
        return CENSUS_CODES.get((state, True, key))
    return CENSUS_CODES.get((state, False, key)) or CENSUS_CODES.get((state, True, key))


# Structural checks


def get_index_counties(index_entry):
    names = [county['value'] for county in index_entry['location']['state'].get('counties', [])]
    return {normalize_county(name) for name in name_independent_cities(names)}


def get_index_construction_types(index_entry):
    return {construction_type.lower() for construction_type in index_entry.get('constructionTypes', [])}


def check_document(state, document, records, index_entry=None):
    """Structural checks on one parsed document, as a list of flags. No flags means the document passed.

    index_entry is the document's entry in the active index, given only for the latest modification of an active
    decision, since the index describes only that one.
    """
    flags = []
    document = unquote_document(document)
    counties = get_counties(state, document)
    construction_types = get_construction_types(document)
    if index_entry is not None:
        header_counties = {normalize_county(county) for county in counties}
        index_counties = get_index_counties(index_entry)
        if header_counties != index_counties:
            flags.append({'check': 'index-counties',
                          'only_in_document': sorted(header_counties - index_counties),
                          'only_in_index': sorted(index_counties - header_counties)})
        index_construction_types = get_index_construction_types(index_entry)
        if set(construction_types) != index_construction_types:
            flags.append({'check': 'index-construction-types',
                          'only_in_document': sorted(set(construction_types) - index_construction_types),
                          'only_in_index': sorted(index_construction_types - set(construction_types))})
    classifications = sorted({record['job']['classification'] for record in records})
    with_rates = [c for c in classifications if RATE_TEXT.search(c)]
    if with_rates:
        flags.append({'check': 'classification-rate-text', 'classifications': [c[:300] for c in with_rates[:5]]})
    too_long = [c for c in classifications if len(c) > MAX_CLASSIFICATION_LENGTH]
    if too_long:
        flags.append({'check': 'classification-length', 'lengths': sorted(len(c) for c in too_long)[-5:]})
    # Counties a header line excludes from every construction type, or that lie across a boundary the header limits the
    # decision by, are meant to have no records
    excluded = get_excluded_scopes(document, counties)
    wholly_excluded = {county for county in counties if all((t, county) in excluded for t in construction_types)}
    wholly_excluded |= set(counties) - set(get_boundary_scope(state, document, counties)[0])
    covered_counties = {record['location']['county'] for record in records}
    uncovered_counties = [c for c in counties if c not in covered_counties and c not in wholly_excluded]
    if uncovered_counties:
        flags.append({'check': 'county-without-records', 'counties': uncovered_counties})
    # A county name with no single Census code
    without_fips = {record['location']['county'] for record in records if 'county_fips' not in record['location']
                    and (record['location']['state'], record['location']['county']) not in WHOLE_TERRITORIES}
    if without_fips:
        flags.append({'check': 'county-fips', 'counties': [c for c in counties if c in without_fips]})
    # A list of base points with no exact farthest distances can give a county a pay zone it doesn't reach.
    point_lists = get_unmeasured_point_lists(records)
    if point_lists:
        flags.append({'check': 'zone-base-points', 'point_lists': point_lists})
    covered_construction_types = {record['construction_type'] for record in records}
    uncovered_construction_types = [t for t in construction_types if t not in covered_construction_types]
    if uncovered_construction_types:
        flags.append({'check': 'construction-type-without-records', 'construction_types': uncovered_construction_types})
    return flags


# Changes between runs


RELEASE_FOOTER = """---

Released under [CC0 1.0](https://github.com/grey-flannel/usdol-wage-determination-data/blob/main/LICENSE-DATA.md).
Not an official USDOL or SAM.gov publication; the document on SAM.gov governs.
See the [data dictionary](https://github.com/grey-flannel/usdol-wage-determination-data/blob/main/docs/data-dictionary.md).
"""

CHANGE_KINDS = {
    'model_version_changed': 'Model version',
    'decisions_added': 'Decisions added',
    'decisions_deactivated': 'Decisions that left the active index',
    'modifications_added': 'Modifications added',
    'modifications_missing': 'Modifications SAM.gov does not have',
    'records_changed': 'Documents whose records were corrected or reparsed',
    'records_superseded': 'Documents whose active flag or end date changed',
    'newly_failed': 'Documents that newly fail to parse',
    'newly_parsed': 'Documents that newly parse',
    'newly_flagged': 'Documents newly flagged',
    'newly_validated': 'Documents no longer flagged',
}


def compare_manifests(previous, current):
    """What changed between two manifests, as lists of decision numbers or document keys under CHANGE_KINDS."""
    previous_decisions = previous.get('decisions', {})
    current_decisions = current['decisions']
    previous_documents = previous.get('documents', {})
    current_documents = current['documents']
    changes = {kind: [] for kind in CHANGE_KINDS}
    # Every published record is validated against the new model, so the release says which version they meet
    if previous.get('model_version') and previous['model_version'] != current['model_version']:
        changes['model_version_changed'] = [f'{previous["model_version"]} to {current["model_version"]}']
    changes['decisions_added'] = sorted(d for d in current_decisions if d not in previous_decisions)
    changes['decisions_deactivated'] = sorted(d for d, entry in current_decisions.items() if not entry['active']
                                              and previous_decisions.get(d, {}).get('active'))
    for key, entry in sorted(current_documents.items()):
        before = previous_documents.get(key)
        if entry['outcome'] == 'missing':
            if before is None or before['outcome'] != 'missing':
                changes['modifications_missing'].append(key)
            continue
        if before is None or before['outcome'] == 'missing':
            changes['modifications_added'].append(key)
            continue
        if entry['outcome'] == 'failed' and before['outcome'] != 'failed':
            changes['newly_failed'].append(key)
        elif entry['outcome'] == 'parsed' and before['outcome'] != 'parsed':
            changes['newly_parsed'].append(key)
        elif entry['outcome'] == 'parsed' and entry['records_sha256'] != before['records_sha256']:
            if (entry['active'], entry['end_date']) != (before['active'], before['end_date']):
                changes['records_superseded'].append(key)
            else:
                changes['records_changed'].append(key)
        # By the flags rather than the verification level, whose names changed with model 0.7.0
        if entry['outcome'] == 'parsed' and entry['flags'] and not before.get('flags'):
            changes['newly_flagged'].append(key)
        elif entry['outcome'] == 'parsed' and not entry['flags'] and before.get('flags'):
            changes['newly_validated'].append(key)
    # A new document that fails is a new failure too, so the issue filer sees it
    changes['newly_failed'] += [key for key in changes['modifications_added']
                                if current_documents[key]['outcome'] == 'failed']
    changes['newly_failed'].sort()
    return changes


def describe_changes(changes, generated, limit=200):
    """changes.md: counts, then the keys of each kind, capped so the release notes stay under GitHub's limit,
    then the license footer."""
    lines = [f'# Data set changes, {generated}', '']
    if not any(changes.values()):
        return '\n'.join(lines + ['No changes.', '', RELEASE_FOOTER])
    for kind, title in CHANGE_KINDS.items():
        keys = changes[kind]
        if not keys:
            continue
        lines += [f'## {title} ({len(keys)})', '']
        lines += [f'- `{key}`' for key in keys[:limit]]
        if len(keys) > limit:
            lines.append(f'- and {len(keys) - limit} more, listed in `changes.json`')
        lines.append('')
    return '\n'.join(lines + [RELEASE_FOOTER])
