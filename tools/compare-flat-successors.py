"""Check legacy-layout parsing against the flat-layout successors of the same decisions.

Usage: compare-flat-successors.py [DOCUMENTS] [--details FILE]

DOCUMENTS defaults to data/dataset/documents (a STATE/decision.mod.txt tree, as refresh.py keeps it). Each legacy
modification is paired with the next flat-layout modification of the same decision. A rate block that appears in
both with the same identifier and survey date is usually unchanged, so the construction types and counties each of
its rows covers should agree. Coverage is compared over the counties and construction types both headers list.

Blocks are compared as a whole (the union of their rows' coverage), then row by row, pairing rows by a rate that
only one row of the block has in each layout, since the flat layout reorders rows and rewrites their
classifications. Paired rows' holidays are compared too. --details writes every disagreement as JSON.
"""

import argparse
import collections
import pathlib
import sys

import orjson

from build_records import covers_scope
from parse_document import get_construction_types, get_counties, get_excluded_scopes, get_job_wages, is_flat_layout
from parse_document import unquote_document


def read_documents(documents_path):
    """Every document, as {decision: {mod: text}}."""
    decisions = collections.defaultdict(dict)
    for path in documents_path.glob('*/*.txt'):
        decision_number, modification_number = path.stem.split('.')
        with open(path) as document_file:
            decisions[decision_number][int(modification_number)] = unquote_document(document_file.read())
    return decisions


def get_pairs(decisions):
    """(legacy key, legacy text, flat key, flat text) for every legacy modification with a later flat one."""
    for decision_number, modifications in sorted(decisions.items()):
        flat = sorted(m for m, text in modifications.items() if is_flat_layout(text))
        for modification_number, text in sorted(modifications.items()):
            successor = next((m for m in flat if m > modification_number), None)
            if successor is not None and not is_flat_layout(text):
                yield (f'{decision_number}.{modification_number}', text, f'{decision_number}.{successor}',
                       modifications[successor])


Row = collections.namedtuple('Row', 'classification rate coverage holidays')


def match_rows(legacy_rows, flat_rows):
    """Pairs of rows that are the same job: the flat layout reorders a block's rows and rewrites their
    classifications, but keeps the rate, so rows are paired by a rate that only one row of each block has."""
    def by_unique_rate(rows):
        rates = collections.Counter(row.rate for row in rows)
        return {row.rate: row for row in rows if rates[row.rate] == 1}

    flat_by_rate = by_unique_rate(flat_rows)
    return [(row, flat_by_rate[rate]) for rate, row in by_unique_rate(legacy_rows).items() if rate in flat_by_rate]


def parse(state, document, fallback_counties=None):
    """The document's counties and construction types, and its rows grouped by block, each row as its coverage."""
    counties = get_counties(state, document) or fallback_counties or []
    construction_types = get_construction_types(document)
    excluded_scopes = get_excluded_scopes(document, counties)
    blocks = collections.defaultdict(list)
    for job_wage in get_job_wages(state, document, counties):
        if not job_wage.rate_identifier:
            continue  # The welder row
        coverage = frozenset((t, c) for t in construction_types for c in counties
                             if covers_scope(job_wage, t, c, excluded_scopes))
        wage = job_wage.wage or {}
        holidays = frozenset(wage.get('fringe', {}).get('holidays') or ())
        blocks[(job_wage.rate_identifier, job_wage.survey_date)].append(
            Row(job_wage.job['classification'], wage.get('rate'), coverage, holidays))
    return counties, construction_types, blocks


def classify(legacy, flat):
    """Disagreement classes between two coverages, already restricted to the scope both documents share."""
    classes = []
    legacy_counties, flat_counties = {c for _, c in legacy}, {c for _, c in flat}
    legacy_types, flat_types = {t for t, _ in legacy}, {t for t, _ in flat}
    if legacy_counties - flat_counties:
        classes.append('legacy-extra-counties')
    if flat_counties - legacy_counties:
        classes.append('legacy-missing-counties')
    if legacy_types - flat_types:
        classes.append('legacy-extra-construction-types')
    if flat_types - legacy_types:
        classes.append('legacy-missing-construction-types')
    if not classes and legacy != flat:
        classes.append('county-and-type-combinations')
    return classes


def describe(legacy, flat):
    return {'legacy_only': sorted(map(list, legacy - flat)), 'flat_only': sorted(map(list, flat - legacy))}


def compare_pair(legacy_key, legacy_text, flat_key, flat_text, details):
    """Compare one pair, adding counters to a Counter and disagreements to details, and return the counter."""
    counts = collections.Counter()
    state = legacy_key[:2]
    try:
        flat_counties, flat_types, flat_blocks = parse(state, flat_text)
    except Exception:  # noqa: BLE001 - a successor that fails to parse just can't be compared
        counts['flat-failed'] += 1
        return counts
    try:
        legacy_counties, legacy_types, legacy_blocks = parse(state, legacy_text, flat_counties)
    except Exception:  # noqa: BLE001
        counts['legacy-failed'] += 1
        return counts
    counts['pairs'] += 1
    shared = {(t, c) for t in set(legacy_types) & set(flat_types) for c in set(legacy_counties) & set(flat_counties)}
    for block, legacy_rows in legacy_blocks.items():
        flat_rows = flat_blocks.get(block)
        if flat_rows is None:
            continue
        counts['blocks'] += 1
        legacy_coverage = frozenset().union(*(row.coverage for row in legacy_rows)) & shared
        flat_coverage = frozenset().union(*(row.coverage for row in flat_rows)) & shared
        classes = classify(legacy_coverage, flat_coverage)
        counts.update(f'blocks {c}' for c in classes)
        if classes:
            details.append({'legacy': legacy_key, 'flat': flat_key, 'block': list(block), 'classes': classes,
                            **describe(legacy_coverage, flat_coverage)})
        else:
            counts['blocks agreeing'] += 1
        for legacy_row, flat_row in match_rows(legacy_rows, flat_rows):
            counts['rows'] += 1
            row_classes = classify(legacy_row.coverage & shared, flat_row.coverage & shared)
            if legacy_row.holidays != flat_row.holidays:
                row_classes.append('holidays')
            counts.update(f'rows {c}' for c in row_classes)
            if not row_classes:
                counts['rows agreeing'] += 1
                continue
            details.append({'legacy': legacy_key, 'flat': flat_key, 'block': list(block), 'classes': row_classes,
                            'classification': legacy_row.classification,
                            'flat_classification': flat_row.classification[:300],
                            **describe(legacy_row.coverage & shared, flat_row.coverage & shared),
                            'legacy_holidays': sorted(legacy_row.holidays),
                            'flat_holidays': sorted(flat_row.holidays)})
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('documents', nargs='?', default=pathlib.Path('data', 'dataset', 'documents'),
                        type=pathlib.Path)
    parser.add_argument('--details', type=pathlib.Path, help='write every disagreement to this JSON file')
    arguments = parser.parse_args()
    counts = collections.Counter()
    details = []
    for pair in get_pairs(read_documents(arguments.documents)):
        counts.update(compare_pair(*pair, details))
    for name, count in sorted(counts.items()):
        print(f'{name}: {count}')
    if arguments.details:
        arguments.details.write_bytes(orjson.dumps(details, option=orjson.OPT_INDENT_2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
