"""Carry a reviewed document's edits to another modification of its decision, when the two parse the same.

Usage: carry-review.py REVIEWED OTHER   (run from the repo root)

Safe when, outside the rate blocks whose text differs between the two sources, the records are the same apart from
modification number, dates, active flag and minimum wages (and the survey date of the WELDER record, which has no
block), and inside them the same apart from wage, survey date and notes, and the edits name none of those fields.
Then REVIEWED's agreed edits are written as OTHER's NAME.edits.json in data/legacy-review/{state}/, and the differing
blocks, as OTHER prints them and with the rate and fringe of each row parsed from them, are appended to
carried-rates.txt beside it, for a reader to check the rates. Otherwise says which check failed and writes nothing.
Run build-review-files.py OTHER for the files apply-review.py checks it with.
"""

import sys

import orjson

from parse_document import unquote_document
from review_edits import ReviewError, apply_edits
from review_files import parse_records, read_effective_edits, working_file, write_working


DOCUMENT_FIELDS = {'modification_number', 'publication_date', 'effective', 'active', 'minimum_wages'}
RATE_FIELDS = {'wage', 'survey_date', 'notes'}


def get_blocks(text, located):
    """Each rate identifier's block text, from the lines its records were read from."""
    lines = unquote_document(text).split('\n')
    blocks = {}
    for record, source_lines in located:
        blocks.setdefault(record.get('rate_identifier', ''), set()).add(source_lines)
    return {identifier: '\n'.join('\n'.join(lines[first - 1:last]) for first, last in sorted(spans))
            for identifier, spans in blocks.items()}


def get_keys(located, inside, differing):
    """The records inside the differing blocks, or outside them, with the fields that may differ left out, as sorted
    text."""
    keys = []
    for record, _ in located:
        identifier = record.get('rate_identifier', '')
        if (identifier in differing) != inside:
            continue
        ignored = DOCUMENT_FIELDS | (RATE_FIELDS if inside else set() if identifier else {'survey_date'})
        keys.append(orjson.dumps({k: v for k, v in record.items() if k not in ignored}, option=orjson.OPT_SORT_KEYS))
    return sorted(keys)


def get_rows(located, identifier):
    rows = {}
    for record, _ in located:
        if record.get('rate_identifier', '') == identifier:
            wage = record.get('wage', {})
            rows[(record['job']['classification'], wage.get('rate'), orjson.dumps(wage.get('fringe')).decode())] = None
    return [f'  {classification} | {rate} | {fringe}' for classification, rate, fringe in rows]


reviewed, other = sys.argv[1:3]
if reviewed.split('.')[0] != other.split('.')[0]:
    sys.exit(f'{reviewed} and {other} are not modifications of one decision')
if working_file(other, 'edits.json').exists():
    sys.exit(f'{working_file(other, "edits.json")} already exists')
reviewed_text, reviewed_located = parse_records(reviewed)
other_text, other_located = parse_records(other)
reviewed_blocks, other_blocks = get_blocks(reviewed_text, reviewed_located), get_blocks(other_text, other_located)
differing = {identifier for identifier in reviewed_blocks.keys() | other_blocks.keys()
             if reviewed_blocks.get(identifier) != other_blocks.get(identifier)}
for inside, allowed in ((False, 'modification number, dates, active flag and minimum wages'),
                        (True, 'wage, survey date and notes')):
    reviewed_keys = get_keys(reviewed_located, inside, differing)
    other_keys = get_keys(other_located, inside, differing)
    if reviewed_keys != other_keys:
        where = 'inside' if inside else 'outside'
        sys.exit(f'Records {where} the differing blocks differ by more than {allowed}: '
                 f'{len(set(reviewed_keys) - set(other_keys))} only in {reviewed}, '
                 f'{len(set(other_keys) - set(reviewed_keys))} only in {other}')
try:
    edits = read_effective_edits(reviewed)
    apply_edits([record for record, _ in other_located], edits)
except ReviewError as error:
    sys.exit(f'{reviewed}: {error}')
for number, edit in enumerate(edits, start=1):
    fields = {path.split('.')[0] for part in ('match', 'set') for path in edit.get(part, {})}
    fields |= {path.split('.')[0] for entry in edit.get('each', ()) for path in entry}
    if fields & (DOCUMENT_FIELDS | RATE_FIELDS):
        sys.exit(f'{reviewed} edit {number} names {", ".join(sorted(fields & (DOCUMENT_FIELDS | RATE_FIELDS)))}, '
                 'which may differ between modifications')
write_working(other, 'edits.json', edits)
listing = [f'== {other}, carried from {reviewed}: {len(differing)} blocks with different text', '']
for identifier in sorted(differing):
    block = other_blocks.get(identifier, f'({identifier} is not in {other})')
    listing += [block, '', *get_rows(other_located, identifier), '']
with open(working_file(other, 'txt').with_name('carried-rates.txt'), 'a') as listing_file:
    listing_file.write('\n'.join(listing) + '\n')
print(f'{other}: {len(edits)} edits carried from {reviewed}; {len(differing)} blocks to check in carried-rates.txt')
