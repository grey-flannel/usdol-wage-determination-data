"""Data set logic for the refresh pipeline: end dates, structural checks and run-to-run changes. No I/O."""

import re

from parse_document import get_construction_types, get_counties, get_excluded_scopes


# Classifications in the active corpus run to 1,028 characters at the 99th percentile, 2,059 at the 99.9th and 4,117
# at most; the few past 3,000 are long group lists that carry zone pay text
MAX_CLASSIFICATION_LENGTH = 3000
# Text of a rate line (a dotted leader, or a rate followed by a fringe) inside a classification means a row swallowed
# the next. Other dollar amounts are expected: premium schedules without a heading stay in the classification, and
# some classifications name contract values ('ELECTRICAL CONTRACTS OVER $1,500,000').
RATE_TEXT = re.compile(r'\.{3,}\s*\$|\$\s*[0-9]+\.[0-9]{2}\s+[0-9]+\.[0-9]{2}')


def document_key(decision_number, modification_number):
    return f'{decision_number}.{modification_number}'


def split_document_key(key):
    decision_number, modification_number = key.split('.')
    return decision_number, int(modification_number)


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


# Structural checks


def normalize_county(name):
    name = re.sub(r'\s+', ' ', name.upper().replace('.', '')).strip()
    return re.sub(r'^SAINTE? ', lambda m: 'STE ' if m[0].startswith('SAINTE') else 'ST ', name)


def get_index_county_names(names):
    """The index's county names, with independent cities named the way get_counties names them."""
    return [f'{name[:-1]} City' if name.endswith('*') and name[:-1] in names else name.rstrip('*') for name in names]


def get_index_counties(index_entry):
    names = [county['value'] for county in index_entry['location']['state'].get('counties', [])]
    return {normalize_county(name) for name in get_index_county_names(names)}


def get_index_construction_types(index_entry):
    return {construction_type.lower() for construction_type in index_entry.get('constructionTypes', [])}


def check_document(state, document, records, index_entry=None, fallback_counties=None):
    """Structural checks on one parsed document, as a list of flags. No flags means the document passed.

    index_entry is the document's entry in the active index, given only for the latest modification of an active
    decision, since the index describes only that one. fallback_counties are the counties the document was parsed
    with when its header names none.
    """
    flags = []
    counties = get_counties(state, document) or list(fallback_counties or [])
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
    # Counties a header line excludes from every construction type are meant to have no records
    excluded = get_excluded_scopes(document, counties)
    wholly_excluded = {county for county in counties if all((t, county) in excluded for t in construction_types)}
    covered_counties = {record['location']['county'] for record in records}
    uncovered_counties = [c for c in counties if c not in covered_counties and c not in wholly_excluded]
    if uncovered_counties:
        flags.append({'check': 'county-without-records', 'counties': uncovered_counties})
    covered_construction_types = {record['construction_type'] for record in records}
    uncovered_construction_types = [t for t in construction_types if t not in covered_construction_types]
    if uncovered_construction_types:
        flags.append({'check': 'construction-type-without-records', 'construction_types': uncovered_construction_types})
    return flags


# Changes between runs


CHANGE_KINDS = {
    'decisions_added': 'Decisions added',
    'decisions_deactivated': 'Decisions that left the active index',
    'modifications_added': 'Modifications added',
    'modifications_missing': 'Modifications SAM.gov does not have',
    'records_changed': 'Documents whose records changed with the parser or model',
    'records_superseded': 'Documents whose active flag or end date changed',
    'newly_failed': 'Documents that newly fail to parse',
    'newly_parsed': 'Documents that newly parse',
    'newly_flagged': 'Documents newly flagged',
    'newly_checked': 'Documents no longer flagged',
}


def compare_manifests(previous, current):
    """What changed between two manifests, as lists of decision numbers or document keys under CHANGE_KINDS."""
    previous_decisions = previous.get('decisions', {})
    current_decisions = current['decisions']
    previous_documents = previous.get('documents', {})
    current_documents = current['documents']
    changes = {kind: [] for kind in CHANGE_KINDS}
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
        if entry['verification'] == 'flagged' and before.get('verification') != 'flagged':
            changes['newly_flagged'].append(key)
        elif entry['verification'] == 'checked' and before.get('verification') == 'flagged':
            changes['newly_checked'].append(key)
    # A new document that fails is a new failure too, so the issue filer sees it
    changes['newly_failed'] += [key for key in changes['modifications_added']
                                if current_documents[key]['outcome'] == 'failed']
    changes['newly_failed'].sort()
    return changes


def describe_changes(changes, generated, limit=200):
    """changes.md: counts, then the keys of each kind, capped so the release notes stay under GitHub's limit."""
    lines = [f'# Data set changes, {generated}', '']
    if not any(changes.values()):
        return '\n'.join(lines + ['No changes.', ''])
    for kind, title in CHANGE_KINDS.items():
        keys = changes[kind]
        if not keys:
            continue
        lines += [f'## {title} ({len(keys)})', '']
        lines += [f'- `{key}`' for key in keys[:limit]]
        if len(keys) > limit:
            lines.append(f'- and {len(keys) - limit} more, listed in `changes.json`')
        lines.append('')
    return '\n'.join(lines)
