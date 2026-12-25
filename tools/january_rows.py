"""What SAM.gov's conversion to the flat layout lost from a rate row, restored from the decision's last legacy-layout
modification. No I/O.

Those modifications (January to May 2026) are published, reviewed against their source and final, so they show what a
flat row lacks. Two things are restored, each with a note naming the document it came from:

- a footnote's holidays, amounts per day, week or month and vacation pay, for a row with the same rate block, survey
  date, rate and job. Once a block is renewed the old amounts may no longer apply, so find_lost_footnotes only
  reports it.
- the rest of a county list cut off at about 500 characters, for a row with the same rate block and job. A block's
  counties are its local's territory, which a renewal keeps, and the counties that can still be read have to agree.
"""

import collections
import functools
import re

from parse_document import add_note


FOOTNOTE_NOTE = 'Restored from {document}: SAM.gov left the footnote of {block} out of this row.'
COUNTY_NOTE = 'Restored from {document}: SAM.gov cut off the county list of {block} before or within this county.'
RESTORED_NOTE_PATTERN = (r'Restored from [A-Z]{2}[0-9]+\.[0-9]+: SAM\.gov (?:left the footnote of \S+ out of this row|'
                         r'cut off the county list of \S+ before or within this county)\.')
# Lengths of a classification SAM.gov cut off, counting each ampersand as the '&amp;' it was stored as
CUT_OFF_LENGTHS = range(478, 511)
# A footnote for some of its block's rows only: 'FOOTNOTE (COMPOSITION ROOFER ONLY)'
LIMITED_FOOTNOTE = re.compile(r'FOOTNOTES?\s*\([^()]*\bONLY\)', re.IGNORECASE)
# The jobs of each group, which a block's notes list beside its footnotes: 'LABORER CLASSIFICATIONS GROUP 1: ...'
GROUP_DEFINITIONS = re.compile(r"(?:[A-Z&,/'-]+ )*CLASSIFICATIONS?\b[^:]*?\b(?:GROUP|CLASS) [0-9A-Z]+\s*:.*?"
                               r'(?=\bFOOTNOTES?\b|\bPAID HOLIDAYS?\b|$)', re.DOTALL)
JOB_FILLER = frozenset({'AND', 'OF', 'OR', 'THE'})
FOOTNOTE_FIELDS = ('holidays', 'periodic', 'percentage')


@functools.lru_cache(maxsize=4096)
def get_job_words(classification):
    """The words and numbers of a classification, singular, however the layout punctuates and orders them."""
    words = re.findall(r'[A-Z]+|[0-9]+', classification.upper())
    return frozenset(re.sub(r'(?<=[A-Z]{2})S$', '', word) for word in words) - JOB_FILLER


def names_hazardous_waste(classification):
    """Whether a row's heading, ahead of its group, is for hazardous waste work."""
    return 'HAZARDOUS' in re.split(r'\bGROUP\b', classification.upper())[0]


def is_same_job(classification, january_classification):
    """Whether two rows of one rate block price the same job: one row's words are all in the other's, since the flat
    layout adds the group's job list and the counties to a row and leaves out some of the townships. Michigan's flat
    documents have hazardous waste rows that January's lack, beside groups of the same number."""
    if names_hazardous_waste(classification) != names_hazardous_waste(january_classification):
        return False
    words, january_words = get_job_words(classification), get_job_words(january_classification)
    return words <= january_words or january_words <= words


def group_rows(records):
    """The positions of the records that come from one rate row, by its rate block, survey date, rate and job."""
    rows = collections.defaultdict(list)
    for position, record in enumerate(records):
        if record.get('wage'):
            rows[(record['rate_identifier'], record['survey_date'], record['wage'].get('rate'),
                  record['job']['classification'])].append(position)
    return rows


def group_blocks(records):
    """The rows of each rate block, as (survey date, rate, classification, records)."""
    blocks = collections.defaultdict(list)
    for (block, survey_date, rate, classification), positions in group_rows(records).items():
        blocks[block].append((survey_date, rate, classification, [records[position] for position in positions]))
    return blocks


def get_job_records(january_rows, classification):
    """The records of the January rows for a job, or none when their footnote is for some of the block's rows only."""
    records = [record for row in january_rows if is_same_job(classification, row[2]) for record in row[3]]
    return [] if any(LIMITED_FOOTNOTE.search(record.get('notes') or '') for record in records) else records


def get_agreed_value(records, get_value):
    """What get_value gives for every one of the records, or None when they differ."""
    values = [get_value(record) for record in records]
    return values[0] if values and all(value == values[0] for value in values) else None


def get_fringe(record, name):
    return record['wage'].get('fringe', {}).get(name)


def get_lost_value(record, january_records, name):
    """The value of a fringe field the January rows agree on, when the record has none. A percentage is a footnote's
    only when it is for vacation and the hourly fringe is unchanged, since the flat layout prints other percentages as
    dollars."""
    if get_fringe(record, name):
        return None
    if name == 'percentage' and (get_fringe(record, 'vacation') or not all(
            'VACATION' in (january.get('notes') or '').upper() and
            get_fringe(january, 'fixed') == get_fringe(record, 'fixed') for january in january_records)):
        return None
    return get_agreed_value(january_records, lambda january: get_fringe(january, name))


def get_footnote_note(document, block, january_records):
    note = FOOTNOTE_NOTE.format(document=document, block=block)
    notes = next((record['notes'] for record in january_records if record.get('notes')), '')
    quoted = GROUP_DEFINITIONS.sub('', notes).strip()
    return f'{note} It reads: {quoted}' if quoted else note


def restore_footnotes(records, january_blocks, document):
    """The records with the footnotes their rows lost."""
    records = list(records)
    for (block, survey_date, rate, classification), positions in group_rows(records).items():
        same_rate = [row for row in january_blocks.get(block, ()) if row[:2] == (survey_date, rate)]
        january_records = get_job_records(same_rate, classification)
        lost = {}
        for name in FOOTNOTE_FIELDS:
            value = get_lost_value(records[positions[0]], january_records, name)
            if value:
                lost[name] = value
        note = get_footnote_note(document, block, january_records)
        for position in positions if lost else ():
            record = records[position]
            fringe = {**record['wage'].get('fringe', {}), **lost}
            records[position] = {**record, 'wage': {**record['wage'], 'fringe': fringe},
                                 'notes': add_note(record.get('notes'), note)}
    return records


def is_cut_off(classification):
    """Whether SAM.gov cut the row off inside a parenthetical, where its counties are."""
    length = len(classification) + 4 * classification.count('&')
    return length in CUT_OFF_LENGTHS and classification.count('(') > classification.count(')')


def is_cut_off_area(area, january_area):
    """Whether an area is the start of the January one, by letters, or is missing: the parser publishes none from a
    parenthetical that is never closed, which would leave the whole county."""
    letters, january_letters = (re.sub(r'[^a-z0-9]', '', (text or '').casefold()) for text in (area, january_area))
    return letters != january_letters and january_letters.startswith(letters)


def get_place(record):
    return record['construction_type'], record['location']['county'], record['location'].get('area')


def restore_counties(records, source_lines, january_blocks, document):
    """The records and their source lines, with records added for the counties their rows' cut off lists lost and the
    rest of the area of the county the text stops in. A county's name and code come from the document's other records:
    the welder row covers every county."""
    records, source_lines = list(records), list(source_lines)
    locations = {record['location']['county']: {name: value for name, value in record['location'].items()
                                                if name in ('state', 'county', 'county_fips')} for record in records}
    construction_types = {record['construction_type'] for record in records}
    for (block, survey_date, rate, classification), positions in group_rows(records).items():
        if not is_cut_off(classification):
            continue
        same_job = [row for row in january_blocks.get(block, ()) if is_same_job(classification, row[2])]
        same_rate = [row for row in same_job if row[:2] == (survey_date, rate)]
        places = get_agreed_value([rows for _, _, _, rows in same_rate or same_job],
                                  lambda rows: {get_place(record) for record in rows})
        counties = {records[position]['location']['county'] for position in positions}
        if not places or not counties <= {county for _, county, _ in places}:
            continue
        note = COUNTY_NOTE.format(document=document, block=block)
        template = records[positions[0]]
        areas = {(construction_type, county): area for construction_type, county, area in places}
        for position in positions:
            record = records[position]
            area = areas.get(get_place(record)[:2])
            if is_cut_off_area(record['location'].get('area'), area):
                records[position] = {**record, 'location': {**record['location'], 'area': area},
                                     'notes': add_note(record.get('notes'), note)}
        for construction_type, county, area in sorted(places, key=str):
            if county in counties or county not in locations or construction_type not in construction_types:
                continue
            location = {**locations[county], **({'area': area} if area else {})}
            records.append({**template, 'construction_type': construction_type, 'location': location,
                            'notes': add_note(template.get('notes'), note)})
            source_lines.append(source_lines[positions[0]])
    return records, source_lines


def restore_lost_text(records, source_lines, january_records):
    """The records of a flat document and their source lines, with what its rows lost restored from the records of the
    decision's last legacy modification."""
    if not january_records:
        return records, source_lines
    document = f"{january_records[0]['decision_number']}.{january_records[0]['modification_number']}"
    january_blocks = group_blocks(january_records)
    records, source_lines = restore_counties(records, source_lines, january_blocks, document)
    return restore_footnotes(records, january_blocks, document), source_lines


def find_lost_footnotes(records, january_records):
    """The rate blocks with a priced row that has no holidays, or no amounts per day, week or month, where every January
    row of its job has them. The restored ones have them, so these are blocks or rates changed since."""
    january_blocks = group_blocks(january_records)
    blocks = set()
    for block, rows in group_blocks(records).items():
        for _, rate, classification, row_records in rows:
            january = get_job_records(january_blocks.get(block, ()), classification)
            if january and float(rate or 0) and any(
                    not get_fringe(row_records[0], name) and all(get_fringe(record, name) for record in january)
                    for name in ('holidays', 'periodic')):
                blocks.add(block)
    return sorted(blocks)
