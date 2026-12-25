"""Parse the text of a Davis-Bacon wage determination document into job wage rows.

Only the flat layout SAM.gov has published since 2026-05-18 is read, which folds everything about a rate into the
classification text ahead of the rate: the job, its group, the counties and construction types it covers, and its
footnotes. The records of the documents before it, in the legacy layout, are final; the parser and reviews that made
them are in the repository's history, at the tag legacy-parser.
"""

import collections
import copy
import dataclasses
import datetime
import decimal
import functools
import html
import itertools
import math
import re

from county_distances import BASE_POINT_NAMES, COUNTY_DISTANCES, FARTHEST_DISTANCES
from county_places import CITY_COUNTIES, TOWNSHIP_COUNTIES
from state_counties import STATE_COUNTIES


CONSTRUCTION_TYPES = ('building', 'heavy', 'highway', 'residential')


@dataclasses.dataclass
class JobWage:
    """One rate row. A scope of None means every county or construction type in the document."""

    rate_identifier: str
    survey_date: str
    job: dict
    wage: dict | None
    notes: str | None = None
    counties: frozenset | None = None
    construction_types: frozenset | None = None
    remaining_counties: bool = False
    areas: dict | None = None  # Part of a county the row is limited to, by county
    # The first and last line of the document, counted from 1, that the row was read from: its rate block
    source_lines: tuple | None = None
    # Places a detail after a county says the row includes there, by county (get_county_inclusions)
    inclusions: dict | None = None
    # The construction types the row's text names where they scope it, the decision's or not (get_named_types)
    named_types: frozenset = frozenset()


def collapse_whitespace(text):
    return re.sub(r'\s+', ' ', text).strip()


def split_text_list(text):
    # Only the last item is joined with 'and', so names like 'Lewis and Clark' earlier in the list stay whole.
    # A comma before 'D.C.' is part of the name 'Washington, D.C.'.
    items = re.split(r',+ (?!D\.C\.)', text)
    return items[:-1] + re.sub(r'^and ', '', items[-1]).split(' and ', 1)


def to_iso_date(text):
    return datetime.datetime.strptime(text, '%m/%d/%Y').date().isoformat()


def unquote_document(document):
    """The document's text with SAM.gov's CSV quoting undone: the quote opening the text and the one closing it
    dropped and each doubled quote inside it read as one, so 'AREA ""A""' is 'AREA "A"'. Every line stays where it
    is, so line numbers still count lines of the stored document. A text that doesn't open with a quote isn't quoted
    and comes back as it is, and an excerpt cut off before the closing quote (an odd run of quotes at the end) keeps
    its last line. A few documents quote some text twice (four quotes after the 3 of 3 inches), so a run of quotes
    of any length is read as one."""
    if not document.startswith('"'):
        return document
    document = document[1:]
    closing = re.search(r'("+)(\s*)$', document)
    if closing and len(closing[1]) % 2:
        document = document[:closing.end(1) - 1] + closing[2]
    return re.sub(r'"{2,}', '"', document)


# Header


def is_flat_layout(document):
    return re.search(r'^Count(?:y|ies): .*Count(?:y|ies) of\s*$', document, re.MULTILINE) is not None


def check_layout(document):
    """Fail on a document that isn't in the flat layout, the only one this parser reads."""
    if not is_flat_layout(document):
        raise ValueError('Not in the flat layout: the header has no "Counties: ... Counties of" line')


def get_publication_date(document):
    match = re.search(r'General Decision Number: ([A-Z]{2}[0-9]{6,8}) ([0-9/]{10})', document)
    return to_iso_date(match[2])


def check_counties(counties):
    """Fail on a header county list that can't be right, rather than publish records for junk counties."""
    for county in counties:
        if county != 'Washington, D.C.' and not re.fullmatch(r"[A-Za-z][A-Za-z.'&-]*(?: [A-Za-z.'&-]+){0,3}", county):
            raise ValueError(f'Not a county name in the header: {county[:80]}')
    duplicates = {county for county in counties if counties.count(county) > 1}
    if duplicates:
        raise ValueError(f'Header lists the same county more than once: {", ".join(sorted(duplicates))}')
    return counties


# Counties SAM.gov cuts to a first word and marks as independent cities. Virginia has no city of James or Charles, its
# dredging decision VA20260001 lists 'James City' in modification 0 and 'James*' in modification 2, and that list of
# every county has 'Charles*' and no Charles City.
MISREAD_COUNTIES = {'James*': 'James City', 'Charles*': 'Charles City'}


def name_independent_cities(names):
    names = [MISREAD_COUNTIES.get(name, name) for name in names]
    # An asterisk marks an independent city listed among the counties. A city that shares its name with a county in
    # the list (Virginia's Fairfax, Roanoke) is called '... City' to keep the two apart.
    return [f'{name[:-1]} City' if name.endswith('*') and name[:-1] in names else name.rstrip('*') for name in names]


# Statewide decisions divided by a natural boundary the header names, by state: the counties wholly on one side of it
# and the counties it crosses, which keep the header's words as their area on either side. Florida's two dredging
# decisions divide the state at the Aucilla River (FL20260002 east of it, FL20260140 west); the counties come from their
# legacy reviews, mapped from Census county boundaries and checked independently (at the tag legacy-parser).
HEADER_BOUNDARIES = {
    'FL': (r'WEST OF THE AUCILLA RIVER',
           frozenset({'Bay', 'Calhoun', 'Escambia', 'Franklin', 'Gadsden', 'Gulf', 'Holmes', 'Jackson', 'Leon',
                      'Liberty', 'Okaloosa', 'Santa Rosa', 'Wakulla', 'Walton', 'Washington'}),
           frozenset({'Jefferson'})),
}


def get_boundary_scope(state, document, counties):
    """The counties a decision covers on its side of a boundary in HEADER_BOUNDARIES, and the area of each one the
    boundary crosses, read from the header's parenthetical ('(Excluding West of the Aucilla River and its tributary
    waterways)' keeps the east side), or the counties as they are and no areas."""
    if state not in HEADER_BOUNDARIES:
        return counties, {}
    side_pattern, side_counties, crossed = HEADER_BOUNDARIES[state]
    header = document[:document.find('Modification Number') if 'Modification Number' in document else 3000]
    match = re.search(r'\(([^()]*?' + side_pattern + r'[^()]*)\)', collapse_whitespace(header), re.IGNORECASE)
    if match is None:
        return counties, {}
    area = match[1].strip()
    excluded = re.match(EXCLUSION, area.upper()) is not None
    kept = [county for county in counties if county in crossed or (county in side_counties) != excluded]
    return kept, {county: area for county in kept if county in crossed}


def read_header_county_list(document):
    """The header's county list as written, with SAM.gov's asterisk on each independent city."""
    match = re.search(r'^Count(?:y|ies): [^\n]*Count(?:y|ies) of\s*\n(.+?)\n\s*\n', document, re.MULTILINE | re.DOTALL)
    return split_text_list(collapse_whitespace(match[1])) if match else []


def get_header_counties(state, document):
    """The header's counties, and the names among them that SAM.gov marks as independent cities."""
    names = read_header_county_list(document)
    counties = name_independent_cities(names)
    return check_counties(counties), get_independent_cities(names, counties)


def get_independent_cities(names, counties):
    """The counties, named as name_independent_cities names them, whose names as written carry an asterisk."""
    return {county for name, county in zip(names, counties) 
            if name.endswith('*') and name not in MISREAD_COUNTIES}


def get_counties(state, document):
    return get_header_counties(state, document)[0]


# The construction type line, which runs on to the next line after a line ending in a comma or 'and', as in
# 'Building, Heavy (Heavy and Dredging) and' followed by 'Highway', or before a line starting with 'and', as in
# 'Heavy (Heavy and Sewer and Water Line)' followed by 'and Highway'
CONSTRUCTION_TYPES_LINE = r'^Construction Types?:[ \t]*(.*?(?:(?:(?:,|\band)[ \t]*\n|[ \t]*\n(?=and\b)).*?)*)[ \t]*$'


def get_construction_types(document):
    match = re.search(CONSTRUCTION_TYPES_LINE, document, re.MULTILINE)
    if not match:
        return []
    construction_types = re.findall(r'\b(?:' + '|'.join(CONSTRUCTION_TYPES) + r')\b', match[1].lower())
    return list(dict.fromkeys(construction_types))


HEADER_EXCLUSION_PATTERNS = (
    # Excludes Building Construction in COLUMBIA & GREENE Counties; Excludes building and heavy construction in X County
    r'^Excludes (\w+(?:(?:,| and| &) \w+)*) Construction in (.+?) Count(?:y|ies)\s*$',
    # Building Construction Projects (excluding Amador County only)
    r'^(\w+) Construction Projects \(excluding (.+?) Count(?:y|ies)(?: only)?\)',
    # Except Scott County
    r'^Except()(?:ing)? (.+?) Count(?:y|ies)\s*$',
)


def get_excluded_scopes(document, counties):
    """Find header lines that take construction types out of some counties, as (construction type, county) pairs.

    A line that names no construction type, like 'Except Scott County', takes the counties out altogether.
    """
    header = document.split('Modification Number')[0]
    excluded_scopes = set()
    for pattern in HEADER_EXCLUSION_PATTERNS:
        for type_text, county_text in re.findall(pattern, header, re.MULTILINE | re.IGNORECASE):
            words = re.findall(r'[a-z]+', type_text.lower())
            construction_types = [t for t in CONSTRUCTION_TYPES if t in words] if words else CONSTRUCTION_TYPES
            mentions = find_county_mentions(county_text.upper(), counties)
            excluded_scopes.update((construction_type, county) for construction_type in construction_types
                                   for county, _, _ in mentions)
    return excluded_scopes


# Header notes that aren't limits on the decision: SAM.gov's independent city key, the 29 CFR 1.6(c)(1) revision
# notice and Minnesota's pointer to its classification rules
HEADER_BOILERPLATE = (
    r'\* ?Designates Independent City',
    r'\* ?Independent Ci\w+(?: of .*?)?(?= (?:building|residential|heavy|highway)\b|$)',
    r'Non-collectively bargained prevailing wage and fringe benefits rates within this general wage determination were '
    r'revised pursuant to 29 CFR 1\.6\(c\)\(1\) on [0-9/]+\.',
    r'Please refer to Minnesota Rules .*? to the Branch of Construction Wage Determinations\.',
)
# The standard definitions of residential, building and highway construction, which the construction type already
# carries: '(consisting of single family homes and apartments up to and including 4 stories)', '(excluding tunnels,
# building structures in rest area projects & railroad construction; ... and other major bridges)'
STANDARD_DEFINITION = (r'\(?\s*(?:[a-z]+ )*?(?:single[- ]family homes|consisting of|consists of)'
                       r'[^()]*?(?:4|four) st[a-z]*\s*\.?\)?'
                       r'|\(excluding tunnels, building structures in rest area[^()]*? major bridges\)')
LIMIT_WORD = r'\b(?:only|exclud\w*|except\w*|not|limited)\b'
# What a line that adds to a decision rather than limiting it says: 'including the independent city of Alexandria*',
# '(Including Sewer and Water Lines)'
INCLUSION = r'\(?\b(?:also )?includ\w*\b(?:(?!' + LIMIT_WORD + r')[^()])*\)?'
# Words of a line that only names construction types, as 'HEAVY AND HIGHWAY CONSTRUCTION PROJECTS', with the
# misspellings the headers have ('RESIDENTAL', 'CONDTRUCTION', 'PROJEECTS')
CONSTRUCTION_TYPE_WORDS = (r'\b(?:build\w*|re+side?n\w*|heavy|highway|marine|con\w*ru\w*|proj\w*|and|statewide|'
                           r'count(?:y|ies))\b')


def read_header_notes(document):
    """The header's paragraphs between the county list and the modification table, each collapsed onto one line. A
    block whose lines each name a construction type, as California's 'Building Construction Projects', 'Heavy
    Construction Projects (excludes water well drilling)', is a paragraph per line; a line continuing an open
    parenthesis or starting in lower case belongs to the line before."""
    # Notes, as on the Executive Order minimum wages, end the header in documents that put them above the table
    header = re.split(r'^\s*Note:', document.split('Modification Number')[0], flags=re.MULTILINE)[0]
    match = re.search(r'^Count(?:y|ies):.*?\n[ \t]*\n(.*)', header, re.MULTILINE | re.DOTALL)
    blocks = re.split(r'\n[ \t]*\n', match[1]) if match else []
    paragraphs = []
    for block in blocks:
        lines = []
        for line in (line.strip() for line in block.splitlines()):
            if lines and line and (lines[-1].count('(') > lines[-1].count(')') or line[0].islower()):
                lines[-1] += ' ' + line
            elif line:
                lines.append(line)
        if len(lines) > 1 and all(
                re.match(r'(?:building|residential|heavy|highway|dredging)\b', line, re.IGNORECASE) for line in lines):
            paragraphs.extend(lines)
        elif lines:
            paragraphs.append(' '.join(lines))
    return [collapse_whitespace(paragraph) for paragraph in paragraphs]


def get_restrictions(document, counties):
    """The header's limits on the whole decision, as written: 'Navajo Indian Reservation Only', 'Excludes elevated
    storage tanks', 'Heavy Construction (Does not include work on or pertaining to the Mississippi or Missouri Rivers
    ...)'. Paragraphs are joined with '; '. None if nothing is left.

    Left out are the exclusions get_excluded_scopes applies, notes that limit nothing, and paragraphs with nothing
    besides construction type names, the standard residential and building definitions, additions like 'including
    the independent city of Alexandria*', and the names of the state and the header's counties."""
    state = re.search(r'^State: (.+?)\s*$', document, re.MULTILINE)
    names = [re.escape(name) for name in [*counties, *([state[1]] if state else [])]]
    # Dredging is part of heavy construction where the header's list says so ('Heavy (Heavy and Dredging)');
    # elsewhere, as 'Construction Type: Heavy Dredging' over 'DREDGING PROJECTS', it limits the decision
    types = re.search(r'^Construction Types?:(.*?)\n[ \t]*\n', document, re.MULTILINE | re.DOTALL)
    if types and re.search(r'HEAVY\s+AND\s+DREDGING', types[1], re.IGNORECASE):
        names.append(r'\bdredg\w*')
    restrictions = []
    for paragraph in read_header_notes(document):
        for pattern in (*HEADER_EXCLUSION_PATTERNS, *HEADER_BOILERPLATE):
            paragraph = re.sub(pattern, '', paragraph, flags=re.IGNORECASE | re.MULTILINE)
        paragraph = collapse_whitespace(paragraph).strip(' ;,')
        rest = paragraph
        for pattern in (STANDARD_DEFINITION, INCLUSION, CONSTRUCTION_TYPE_WORDS, *names):
            rest = re.sub(pattern, ' ', rest, flags=re.IGNORECASE)
        if re.search(r'[a-z]', rest, re.IGNORECASE):
            restrictions.append(paragraph)
    return '; '.join(restrictions) or None


# Executive Order minimum wage notices. The current form: 'If a contract is subject to Executive Order 13658, the
# contractor must pay all covered workers at least $13.65 per hour (or the applicable wage rate listed on this wage
# determination, if it is higher) for all hours spent performing on the contract from May 11, 2026, through December
# 31, 2026.' Earlier modifications say 'in 2025', and 2020 and 2021 ones 'in calendar year 2020'. From 2022 to 2025 the
# notice gave Executive Order 14026's rate and 13658's, in prose or in a boxed table whose right-hand column holds them,
# sometimes without the word 'spent'.
MINIMUM_WAGE = (r'AT LEAST \$\s*([0-9]+\.[0-9]{2}) PER HOUR \(OR THE APPLICABLE WAGE RATE LISTED ON THIS WAGE '
                r'DETERMINATION, IF IT IS HIGHER\) FOR ALL HOURS (?:SPENT )?PERFORMING ON (?:THAT|THE) CONTRACT '
                r'(?:IN (?:CALENDAR YEAR )?([0-9]{4})|FROM ([A-Z]+ [0-9]{1,2}, [0-9]{4}),? THROUGH ([A-Z]+ [0-9]{1,2}, '
                r'[0-9]{4}))(?![0-9])')
EXECUTIVE_ORDER = r'EXECUTIVE ORDER (?:\(EO\) )?([0-9]{5})(?![0-9])'


def unbox_tables(document):
    """The document with each row of a boxed two-column table replaced by its right-hand cell, which is where the
    minimum wage notice's table puts the order and its rate."""
    lines = []
    for line in document.splitlines():
        if re.fullmatch(r'\s*\|?_{5,}(?:\|_+)*\|?\s*', line):
            lines.append('')
        elif cells := re.fullmatch(r'\s*\|[^|]*\|([^|]*)\|\s*', line):
            lines.append(cells[1])
        else:
            lines.append(line)
    return '\n'.join(lines)


def get_minimum_wages(document):
    """The minimum wages the document's Executive Order notices state, in document order, as model MinimumWage dicts:
    each rate with the order named last before it and the dates it gives. None if there is no notice with a rate."""
    text = collapse_whitespace(unbox_tables(document)).upper()
    minimum_wages = []
    for match in re.finditer(MINIMUM_WAGE, text):
        orders = re.findall(EXECUTIVE_ORDER, text[:match.start()])
        if not orders:
            continue
        rate, year, start, end = match.groups()
        if year:
            effective = {'start_date': f'{year}-01-01', 'end_date': f'{year}-12-31'}
        else:
            effective = {'start_date': to_long_iso_date(start), 'end_date': to_long_iso_date(end)}
        minimum_wage = {'order': f'Executive Order {orders[-1]}', 'rate': rate, 'effective': effective}
        if minimum_wage not in minimum_wages:
            minimum_wages.append(minimum_wage)
    return minimum_wages or None


def to_long_iso_date(text):
    return datetime.datetime.strptime(text.title(), '%B %d, %Y').date().isoformat()


def welders_present(document):
    return 'WELDERS - Receive rate prescribed for craft' in document


def get_line_number(document, position):
    """The line, counted from 1, that a position in the document falls on."""
    return document.count('\n', 0, position) + 1


def set_source_lines(job_wages, first, last):
    for job_wage in job_wages:
        job_wage.source_lines = (first, last)


def get_welder_job_wage(document):
    """The welder row, read from the note's paragraph, which its notes carry as written on one line without the
    'WELDERS - ' lead-in. A few documents have printed the note in their last rate block as well as after it, so the
    last copy ahead of the notices is the one taken."""
    lead_in = 'WELDERS - '
    note = lead_in + 'Receive rate prescribed for craft'
    notices = document.find('=' * 64)
    start = document.rfind(note, 0, notices if notices >= 0 else len(document))
    if start < 0:
        start = document.index(note)
    end = re.compile(r'\n[ \t]*(?:\n|-{10}|={10})|$').search(document, start).start()
    return JobWage('', get_publication_date(document), {'classification': 'WELDER'}, None,
                   notes=collapse_whitespace(document[start + len(lead_in):end]),
                   source_lines=(get_line_number(document, start), get_line_number(document, end)))


# Holidays and footnotes


HOLIDAY_PATTERNS = {
    'New Year\'s Day': r'NEW YEAR[S\']*(?: DAY|(?![S\'])(?! EVE))',
    'Martin Luther King Jr. Day': r'MARTIN LUTHER|M\. ?L\. ?KING|MLK',
    'Inauguration Day': r'INAUGURA(?:L|TION) DAY',
    'Lincoln\'s Birthday': r'LINCOLN\'?S BIRTHDAY',
    'Washington\'s Birthday': r'PRESIDENT\'?S?\'? (?:DAY|BIRTHDAY)|WASHINGTON\'?S BIRTHDAY',
    'Good Friday': r'GOOD FRIDAY',
    'Patriots\' Day': r'PATRIOTS? DAY',
    'Memorial Day': r'MEMORIAL DAY|DECORATION DAY',
    'Juneteenth National Independence Day': r'JUNETEENTH',
    'Independence Day': r'(?<!JUNETEENTH NATIONAL )INDEPENDENCE DAY|(?:FOURTH|4TH) OF J?ULY|JULY (?:THE )?(?:4|FOURTH)',
    'Victory Day': r'VICTORY DAY|V-?J DAY',
    'Labor Day': r'LA(?:BO|OB)R DAY',
    'Columbus Day': r'COLUMBUS DAY',
    'Election Day': r'ELECTION DAY',
    'Veterans Day': r'VETERAN\'?S\'? DAY|ARMISTICE DAY',
    'Thanksgiving Day': r'(?<!AFTER )(?<!BEFORE )THANKSGIVING',
    'Day After Thanksgiving': (r'(?:DAY|FRIDAY) AFTER THANKSGIVING|'
                               r'THANKSGIVING(?: DAY)?\s*(?:,|AND|&)\s*(?:THE )?FRIDAY AFTER'),
    # 'THE LAST SCHEDULED WORKDAY PRIOR TO CHRISTMAS' is recorded as Christmas Eve, though it falls earlier when
    # December 24 is a weekend, since the model has no closer value and leaving it out would understate what is paid
    'Christmas Eve': r'(?<!BEFORE )CHRISTMAS EVE|DAY (?:BEFORE|PRIOR TO|PRECEDING) (?:THE )?CHRISTMAS(?! EVE)',
    'Christmas Day': r'(?<!AFTER )(?<!BEFORE )(?<!PRIOR TO )(?<!BEFORE THE )(?<!PRIOR TO THE )CHRISTMAS(?! EVE)',
    'New Year\'s Eve': r'NEW YEAR\'?S\'? EVE',
    'Floating Holiday': r'FLOATING (?:HOLI)?DAY',
    # 'EMPLOYEE'S BIRTHDAY AND 2 PERSONAL DAYS': the model holds a set of holidays, so the count stays in the notes. The
    # 'FIVE PERSONAL HOLIDAYS' an employee earns over the year are matched too, the reading that favors the worker.
    'Personal Day': r'PERSONAL (?:HOLI)?DAYS?',
    'Employee\'s Birthday': r'EMPLOYEES? BIRTHDAY',
}

# Words of holiday names, to correct misspellings like VETERN'S DAY and THANKISGIVING before matching
HOLIDAY_WORDS = ('BIRTHDAY', 'CHRISTMAS', 'COLUMBUS', 'INDEPENDENCE', 'JUNETEENTH', 'LINCOLNS', 'MEMORIAL',
                 'PATRIOTS', 'PRESIDENTS', 'THANKSGIVING', 'VETERANS', 'WASHINGTONS')

ANY_HOLIDAY = '(?:' + '|'.join(HOLIDAY_PATTERNS.values()) + ')'
LIST_ITEM_MARKER = r'(?<![A-Z.])[A-Z]\.(?![A-Z]\.)\s*'

HOLIDAYS_HEADING = (r'(?:PAID )?(?<![A-Z])HOLI(?:DAY|DYA)S?\s*(?:PAY\s*)?(?:\([^()]*\)\s*)?(?::|-(?= ))|'
                    r'(?<![A-Z])THE FOLLOWING (?:PAID )?HOLIDAYS(?![A-Z])|'
                    # 'FOOTNOTE; PAID HOLIDAY; ELECTION DAY'. A bare 'HOLIDAY;' ends a clause about one.
                    r'(?<![A-Z])PAID HOLIDAYS?\s*;')
HOLIDAY_ITEM = LIST_ITEM_MARKER + '(?=' + ANY_HOLIDAY + ')'

# Text from the first of these markers to the end of a flat-layout row is footnote text rather than classification
NOTES_MARKER = '|'.join((
    r'(?<![A-Z])FOOTE? ?NOTES?(?![A-Z])',
    r'(?<![A-Z])(?:GENERAL )?NOTES?\s*:',
    HOLIDAYS_HEADING,
    r'(?<![A-Z])(?:PAID )?VACATION(?: PAY)?(?: CREDIT)?\s*:',
    r'(?<![A-Z])ADDI?TIONAL FRINGE(?![A-Z])',
    r'(?<![A-Z])EMPLOYER CONTRIBUTES(?![A-Z])',
    # Premium, zone and travel pay schedules
    r'(?<![A-Z])(?:(?:(?:HOURLY )?(?:TRAVEL(?: OR ZONE)?|ZONE)|PREMI(?:UM|MUM)|INCENTIVE|SPECIALTY|HAZARDOUS'
    r'|(?:LONG )?BOOM(?: LENGTH)?|HEIGHT|DEPTH)\s+PAY|PREMI(?:UM|MUM) RATE|HEIGHT RATES?|ZONE DIFFERENTIALS?'
    r'(?: FOR [A-Z ]+?)?|TRAVEL ZONES|BOOM LENG?THS?, INCLUDING JIBS?)\s*(?:\([^()]*\)\s*)?(?::|-(?= ))',
    r'(?<![A-Z])ZONE PAY(?=\s*(?:\(|ZONE|\$|-))',
    # 'ZONE DIFFERENTIALS (ADD TO ZONE 1 RATES). ZONE 1: BASE RATE.', with no colon after it
    r'(?<![A-Z])ZONE DIFFERENTIALS?(?=\s*\(ADD TO ZONE)',
    r'(?<![A-Z])(?:HOURLY|HAZARDOUS WASTE|HAZMAT) PREMIUMS?(?: FOR BOOM LENGTHS?)?\s*(?:\([^()]*\)\s*)?'
    r'(?::|-(?= )|(?=\$)|(?= (?:THE )?FOLLOWING ))',
    r'(?<![A-Z])(?:CRANE )?PREMIUMS?\s*(?:\([^()]*\)\s*)?:',
    r'(?<![A-Z])BOOMS? AND/OR LEADS\s*\(\s*HOURLY PREMIUMS?\s*\)\s*:',
    r'(?<![A-Z])(?:ZONE|AREA) DEFINITIONS?(?![A-Z])',
    r'(?<![A-Z])HAZARDOUS WASTE REMOVAL WORK\s*:',
    r'(?<![A-Z])AREA DESCRIPTIONS?(?![A-Z])',
    # A lettered footnote that starts with an amount, like 'A: $36.40 PER DAY'
    r'(?<![A-Z0-9])(?<!ZONE )(?<!AREA )(?<!GROUP )(?<!LEVEL )(?<!CLASS )[A-Z][.:]\s*\$\s*[0-9.]',
    HOLIDAY_ITEM,
))
# The list letter or opening parenthesis in front of a notes marker belongs to the note
NOTES_LABEL = r'(?:\(\s*|(?<![A-Z0-9.])\(?[A-Z](?:[.):]|\s+-)\s*)$'
HOLIDAYS_MARKER = '(?:' + HOLIDAYS_HEADING + r')\s*(?:' + LIST_ITEM_MARKER + ')?|' + HOLIDAY_ITEM


# Each row of a block reads the same footnotes, so the corrections are kept (here and in the county matching below)
@functools.lru_cache(maxsize=4096)
def correct_holiday_spelling(text):
    """Drop apostrophes and correct misspelled words of holiday names, so the patterns can be exact."""
    text = re.sub(r"['`\u2018\u2019\ufffd]", '', text)
    text = re.sub(r'(?<=[A-Z]{3})[ ,]S\b', 'S', text)  # WASHINGTON,S BIRTHDAY
    return re.sub(r'[A-Z]{6,}', lambda match: correct_holiday_word(match[0]), text)


@functools.lru_cache(maxsize=4096)
def correct_holiday_word(word):
    for holiday_word in HOLIDAY_WORDS:
        allowed = 2 if len(holiday_word) >= 10 else 1
        if word[0] == holiday_word[0] and edit_distance(word, holiday_word) <= allowed:
            return holiday_word
    return word


# A holiday the list itself says is unpaid: 'THANKSGIVING DAY, DAY AFTER THANKSGIVING (UNPAID), CHRISTMAS DAY'
UNPAID_HOLIDAY = ANY_HOLIDAY + r'\s*\(\s*(?:UNPAID|NOT PAID)\s*\)'
# The days before two holidays at once, as in 'THE LAST DAY PRIOR TO THE CHRISTMAS AND NEW YEARS DAY OBSERVED HOLIDAY: 4
# HRS. PAY' and 'THE LAST 4 HOURS OF THE WORKDAY PRIOR TO CHRISTMAS OR NEW YEARS DAY', which are the two eves
DAYS_BEFORE_CHRISTMAS_AND_NEW_YEAR = (r'DAYS? (?:BEFORE|PRIOR TO) (?:THE )?CHRISTMAS(?: DAY)?\s*(?:AND|&|OR)\s*'
                                      r'(?:THE )?NEW YEARS?(?: DAY)?')


def find_holidays(text):
    return {h for h, pattern in HOLIDAY_PATTERNS.items() if re.search(pattern, text)}


def get_item_holidays(item):
    """The holidays a list item names, other than those it says are unpaid.

    Where the text could be read either way, the reading that favors the worker is taken, so that underpayment is
    flagged even at the cost of a false positive: a part day ('THE AFTERNOON OF THE DAY BEFORE CHRISTMAS', '4 HOURS ON
    GOOD FRIDAY') is recorded as the holiday, and so is each holiday of a choice ('VETERANS DAY (OR THE DAY AFTER
    THANKSGIVING, AT THE OPTION OF THE CONTRACTOR)'). The limit or choice stays in the notes.
    """
    item = re.sub(UNPAID_HOLIDAY, ' ', item)
    item = re.sub(DAYS_BEFORE_CHRISTMAS_AND_NEW_YEAR, ' CHRISTMAS EVE AND NEW YEARS EVE ', item)
    return find_holidays(item)


def get_holidays(notes):
    """Read the paid holidays named in a footnote, or None if it doesn't list any. When it gives lists under several
    letters, as SC's 'a.' with Good Friday and 'b.' without, nothing says which applies, and the holidays of every
    list are kept, the reading that favors the worker."""
    notes = notes.upper()
    match = re.search(HOLIDAYS_MARKER, notes)
    # A list headed as observed ('THE FOLLOWING HOLIDAYS SHALL BE OBSERVED') is read as paid, as a list whose pay
    # carries a condition ('TO RECEIVE HOLIDAY PAY, THE EMPLOYEE MUST WORK THE DAY BEFORE ...') is
    if not match:
        return get_bare_holiday_list(notes)
    holidays = set()
    # The list may run over several lettered items; it ends at the first one that names no holiday
    for item in re.split(r'\s' + LIST_ITEM_MARKER, notes[match.end():]):
        item = correct_holiday_spelling(item)
        if not find_holidays(item):
            break
        # Two full lists may be alternatives, like NC's lists with and without Good Friday with nothing on the rate
        # line saying which applies; the holidays of either are kept
        holidays |= get_item_holidays(item)
    return [h for h in HOLIDAY_PATTERNS if h in holidays] or None


# A sentence that is nothing but a list of four or more holidays, with no heading: 'New Year's Day, Good Friday,
# Memorial Day, Fourth of July, Labor Day, Veterans' Day, Thanksgiving Day, and Christmas Day.'
BARE_HOLIDAY = ANY_HOLIDAY + r'(?:\s+DAY)?'
BARE_HOLIDAY_LIST = (r'(?:^|(?<=[.;:])\s)\s*(' + BARE_HOLIDAY + r'(?:\s*(?:,\s*(?:AND\s+|&\s*)?|AND\s+|&\s*)' +
                     BARE_HOLIDAY + r'){3,})\s*(?:\.|$)')


# Hours paid for a holiday, with no heading: '4 HOURS PAID HOLIDAYFOR CHRISTMAS EVE IF HOLIDAY FALLS ON MONDAY THROUGH
# FRIDAY', '4 HOURS PAID FOR CHRISTMAS EVE'
HOURS_PAID_FOR_HOLIDAY = r'(?<![A-Z])HOURS PAID\s+(?:HOLIDAY\s*)?FOR\s+(' + ANY_HOLIDAY + ')'


def get_bare_holiday_list(notes):
    """The holidays of a sentence of the notes that only lists them, or that pays hours for one, read as paid, the
    reading that favors the worker, or None."""
    notes = correct_holiday_spelling(notes)
    match = re.search(BARE_HOLIDAY_LIST, notes) or re.search(HOURS_PAID_FOR_HOLIDAY, notes)
    holidays = get_item_holidays(match[1]) if match else set()
    return [h for h in HOLIDAY_PATTERNS if h in holidays] or None


# Vacation that depends on length of service. The rate line doesn't reliably carry a +a+b marker for the footnote, so
# the row's text is read for ranges of service, each beside its benefit in either order: '8% ... FOR MORE THAN 5 YEARS
# OF SERVICE, AND 6% FOR 6 MONTHS TO 5 YEARS', 'AFTER 2, BUT LESS THAN 10 YEARS SERVICE - 10 DAYS PAID VACATION',
# '1 WEEK VACATION FOR 1 - 5 YEARS OF SERVICE', '5 YEARS BUT LESS THAN 10 YEARS, 1.48 PER HOUR TO VACATION FUND'.
# Apostrophes are dropped before matching.
SMALL_NUMBERS = {'ONE': 1, 'TWO': 2, 'THREE': 3, 'FOUR': 4, 'FIVE': 5, 'SIX': 6}
SMALL_NUMBER = r'(?<![A-Z0-9.$])(?:(?:' + '|'.join(SMALL_NUMBERS) + r')(?:\s*\([0-9]+\))?|[0-9]+)'
VACATION_BENEFIT = (r'(?P<percentage>[0-9]+(?:\.[0-9]+)?)\s*%|'
                    r'(?P<fixed>[0-9]*\.[0-9]+) PER HOUR TO VACATION FUND|'
                    r'(?P<time_off>' + SMALL_NUMBER + r') (?P<time_unit>WEEK|DAY)S?(?: OF)?(?: PAID)? VACATION')
SERVICE_RANGE = (r'(?P<low>' + SMALL_NUMBER + r')(?: (?P<low_unit>MONTH|YEAR)S?)?'
                 r'(?P<joint> TO | ?- ?|,? BUT LESS THAN )(?P<high>' + SMALL_NUMBER + r') YEARS?(?![A-Z])|'
                 r'(?:LESS THAN|UNDER) (?P<under>' + SMALL_NUMBER + r') YEARS?(?![A-Z])|'
                 r'(?P<first>FIRST YEAR)(?![A-Z])|'
                 # 'MORE THAN 5 YEARS', '5 YEARS OR MORE', '5 OR MORE YEARS', 'AFTER 1 YEAR' and '5 YEARS SERVICE'
                 r'(?P<start>' + SMALL_NUMBER + r')(?: OR MORE)? YEARS?(?![A-Z])')
VACATION_TOKEN = re.compile(VACATION_BENEFIT + '|' + SERVICE_RANGE)
# Vacation that takes a number of hours or days worked as well: '900 STRAIGHT TIME HOURS OR MORE IN 1 CALENDAR YEAR',
# 'HAS WORKED 150 DAYS', 'AFTER 130 WORK DAYS', '30 DAYS OF EMPLOYMENT', '125 DAYS RECEIVE TWO WEEKS'. No tier can say
# that, so the whole schedule stays in the notes. Working '5 CONSECUTIVE DAYS BEFORE' is about holidays.
VACATION_WORK_CONDITION = (r'(?<![0-9.])[0-9]+ (?:(?:STRAIGHT TIME )?(?:HOURS|HRS)|WORK ?DAYS|'
                           r'DAYS (?:OF EMPLOYMENT|RECEIVE|WITHIN A YEAR))(?![A-Z])|(?<![A-Z])WORKED [0-9]+ DAYS')
# Massachusetts' teamsters earn part of a day a month in the first year, which no tier can say, before their weeks
MONTHLY_VACATION = r'[0-9]+ MONTHS TO 1 YEAR OF SERVICE RECEIVE 1/2 DAYS PAY PER MONTH'


def read_small_number(text):
    return int(text) if text.isdigit() else SMALL_NUMBERS[re.match('[A-Z]+', text)[0]]


def read_service_range(match):
    """The months of service a VACATION_TOKEN names, from the first to the one it ends before (None when it has no
    end), and whether it ends with a year ('1 TO 4 YEARS') that the next range may show to be included."""
    if match['under']:
        return 0, 12 * read_small_number(match['under']), False
    if match['first']:
        return 0, 12, False
    if match['start']:
        return 12 * read_small_number(match['start']), None, False
    in_years = match['low_unit'] != 'MONTH'
    return (read_small_number(match['low']) * (12 if in_years else 1), 12 * read_small_number(match['high']),
            in_years and 'LESS' not in match['joint'])


def read_vacation_benefit(match):
    if match['percentage']:
        return {'percentage': str(decimal.Decimal(match['percentage']) / 100)}
    if match['fixed']:
        return {'fixed': str(decimal.Decimal(match['fixed']))}
    return {f'{match["time_unit"].lower()}s': read_small_number(match['time_off'])}


def get_vacation_tiers(text):
    """The vacation a row's footnote gives by length of service, as model VacationTier dicts in order of service, or
    None when it gives none or says anything the tiers can't hold: a condition on hours or days worked, a range or a
    benefit without the other, or ranges that overlap. 'MORE THAN 5 YEARS' and '5 YEARS OR MORE' both start at 60
    months. A range with no end stops where the next starts, and so does one that ends the year before ('1 TO 4 YEARS'
    before '5 TO 11 YEARS' is under 5 years); any other gap in the source is left as a gap."""
    text = re.sub("['\u2019]", '', collapse_whitespace(text).upper())
    if re.search(VACATION_WORK_CONDITION, text):
        return None
    tokens = list(VACATION_TOKEN.finditer(re.sub(MONTHLY_VACATION, '', text)))
    if not tokens or len(tokens) % 2:
        return None
    ranges = []
    for pair in zip(tokens[::2], tokens[1::2]):
        benefits = [token for token in pair if token['percentage'] or token['fixed'] or token['time_off']]
        if len(benefits) != 1:
            return None
        service = pair[0] if benefits[0] is pair[1] else pair[1]
        ranges.append((*read_service_range(service), read_vacation_benefit(benefits[0])))
    ranges.sort(key=lambda service: service[0])
    if len({tuple(benefit) for *_, benefit in ranges}) != 1:
        return None
    tiers = []
    for (low, high, ends_with_year, benefit), following in itertools.zip_longest(ranges, ranges[1:]):
        if following and (high is None or (ends_with_year and following[0] == high + 12)):
            high = following[0]
        if following and high > following[0] or high is not None and high <= low:
            return None
        tiers.append({'service_months_min': low, **({} if high is None else {'service_months_max': high}), **benefit})
    return tiers


# A vacation contribution paid on every hour worked, whatever the length of service, like 'VACATION: EIGHT PERCENT (8%)
# OF THE STRAIGHT TIME RATE, MULTIPLIED BY THE TOTAL HOURS WORKED'
UNCONDITIONAL_VACATION = (r'VACATION(?: CONTRIBUTION)?\s*(?::|OF)\s*(?:[A-Z]+ PERCENT\s*)?\(?([0-9]+(?:\.[0-9]+)?)%\)?'
                          r' OF (?:THE )?STRAIGHT TIME (?:RATE|PAY),? (?:MULTIPLIED BY THE TOTAL|FOR ALL) HOURS WORKED')


def get_vacation_percentage(text):
    """The vacation contribution as a fraction of the hourly rate, or None if there isn't a single unconditional one."""
    text = collapse_whitespace(text).upper()
    percentages = set(re.findall(UNCONDITIONAL_VACATION, text))
    # Alternative footnotes that agree are fine; ones that disagree, or other vacation percentages, are left in notes
    mentioned = re.findall(r'VACATION[^%]{0,80}?([0-9]+(?:\.[0-9]+)?)%', text)
    if len(percentages) != 1 or set(mentioned) != percentages:
        return None
    return str(decimal.Decimal(percentages.pop()) / 100)


# Money paid on every hour that the footnote says to add to the rate, with no condition after it, like Nevada's
# 'FOOT NOTE: SAVINGS ACCOUNT OF $5.55 SHOULD BE ADDED TO THE BASE RATE'. Premiums added to the base rate for some
# kinds of work ('$2.00 ADDED TO BASE RATE FOR ALL HAZARDOUS WASTE WORK') are conditional and stay in the notes.
UNCONDITIONAL_ADDITION = (r'(?<![A-Z])SAVINGS ACCOUNT OF \$\s*([0-9]+\.[0-9]{2}) SHOULD BE ADDED TO THE BASE RATE'
                          r'\s*(?:[.)]|$)')


def get_fringe_addition(text):
    """An unconditional amount the footnote adds to every hour, or None if there isn't exactly one."""
    amounts = set(re.findall(UNCONDITIONAL_ADDITION, collapse_whitespace(text).upper()))
    return amounts.pop() if len(amounts) == 1 else None


# A fringe paid by the day, week or month, stated for the row with no condition: 'A. $456.70 PER WEEK, PLUS $67.10 PER
# DAY', 'A: $36.40 PER DAY & 450.00 PER WEEK', 'A. FRINGE BENEFITS: $422.50 PER WEEK', 'HEALTH AND WELFARE: $448.80 PER
# WEEK PENSION: $562.80 PER WEEK', 'A. EMPLOYER CONTRIBUTES $2026.49 PER MONTH PER WORKER FOR HEALTH AND WELFARE'.
# The amount has to open a footnote item, after its letter, a footnote heading or the name of the benefit, or follow
# another such amount; one inside a sentence ('SEWER CLEANERS SHALL RECEIVE $4.00 PER DAY', 'MANHOLE WORK: $2.00 PER DAY
# ADDITIONAL', 'ZONE 2 30 - 60 MILES: $30.00/PER DAY', 'NOT TO EXCEED $14.00 PER DAY') or followed by a condition
# ('$4.00 PER DAY ON RECENTLY ACTIVE ... SEWERS') is pay for some work or some days, not a fringe, and stays in notes.
PERIODIC_BENEFIT = (r'(?:FRINGE BENEFITS|HEALTH\s*(?:AND|&)\s*WELFARE(?:\s+CONTRIBUTION\s+IS)?|PENSI?ON|'
                    r'EMPLOYER\s+CONTRIBUTES)')
PERIODIC_LABEL = r'(?<![A-Z0-9])\(?[A-Z]\s*[.:]\s*'
# The start of an item: the start of the text or a sentence, a footnote heading, or a list letter, which is captured
PERIODIC_LEAD = (r'(?:(?:^|(?<=[.;(])|(?<![A-Z])(?:FOOTE?\s*NOTES?|INCLUDE|REQUIRED)\s*:)\s*\.?\s*|(?=' +
                 PERIODIC_LABEL + r'))(?:(?<![A-Z0-9])\(?(?P<label>[A-Z])\s*[.:]\s*)?')
PERIODIC_AMOUNT = (r'\$\s*(?P<amount>[0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:(?:HEALTH\s*(?:AND|&)\s*WELFARE|PENSION)\s+)?'
                   r'(?:PER\s+(?P<period>DAY|WEEK|MONTH)|DAILY)(?![A-Z])')
PERIODIC_TAIL = r'(?:\s+(?:PER\s+(?:EMPLOYEE|WORKER)\s+FOR\s+[A-Z& ]+?|PENSION|IN\s+ADDITIONAL\s+FRINGE\s+BENEFITS))?'
# What may follow the amount: the end of the item, another amount, or a new item; not a word that limits it
PERIODIC_END = (r'(?=\s*(?:$|[.;,)]|PLUS\b|&|AND\b|' + PERIODIC_LABEL + '|' + PERIODIC_BENEFIT + r'|PAID\s+HOLIDAYS|'
                r'(?!(?:FOR|ON|IN|WHEN|IF|ADDITIONAL|ABOVE|OVER|WHILE|PROVIDED|NOT|OR|TO|AFTER|ONLY|DURING|WORKED|'
                r'EXCEPT|AT|PER|UP)\b)[A-Z]))')
PERIODIC_ITEM = re.compile(
    PERIODIC_LEAD + r'(?:' + PERIODIC_BENEFIT + r'\s*:?\s*)?(?:[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}\s*-\s*)?' +
    PERIODIC_AMOUNT + PERIODIC_TAIL + PERIODIC_END +
    # A benefit heading with a colon opens an item wherever it is, as in 'AN ADDITIONAL $1.50 PER HOUR HEALTH AND
    # WELFARE: $448.80 PER WEEK'
    '|(?<![A-Z])' + PERIODIC_BENEFIT + r'\s*:\s*' + PERIODIC_AMOUNT.replace('?P<', '?P<h_') + PERIODIC_TAIL +
    PERIODIC_END)
# Another amount joined to the one before it: ', PLUS $67.10 PER DAY', '& 450.00 PER WEEK', ', $562.80 PENSION PER WEEK'
PERIODIC_NEXT = re.compile(r'\s*(?:,\s*PLUS|PLUS|,|&|AND|;|\.)\s*(?:' + PERIODIC_BENEFIT + r'\s*:?\s*)?' +
                           PERIODIC_AMOUNT.replace(r'\$\s*', r'\$?\s*', 1) + PERIODIC_TAIL + PERIODIC_END)


def get_periodic_fringes(text):
    """Fringe amounts the footnote states per day, week or month for every row it belongs to, in source order, as
    model PeriodicAmount dicts, or None."""
    text = collapse_whitespace(text).upper()
    amounts = []
    position = 0
    while (match := PERIODIC_ITEM.search(text, position)) is not None:
        item = [match]
        while (following := PERIODIC_NEXT.match(text, item[-1].end())) is not None:
            item.append(following)
        position = item[-1].end()
        for part in item:
            groups = part.groupdict()
            amount = groups.get('amount') or groups.get('h_amount')
            period = groups.get('period') or groups.get('h_period') or 'DAY'  # DAILY
            amounts.append({'amount': amount.replace(',', ''), 'period': period.lower()})
    return amounts or None


# A statement that the rates are per day rather than per hour, as under California's diver rates: 'AMOUNTS IN
# "RATES' COLUMN ARE PER DAY'. Massachusetts' 'GROUP 8 AND GROUP 9 ARE PER DAY WAGES' sits over rates of $44 that
# can't be daily wages, so it stays in the notes.
DAILY_RATES = r'(?<![A-Z])AMOUNTS\s+IN\W+RATES\W*\s*COLUMN\s+ARE\s+PER\s+DAY(?![A-Z])'


def states_daily_rates(text):
    return re.search(DAILY_RATES, text, re.IGNORECASE) is not None


# County and construction type scope


# Louisiana's counties are parishes
COUNTY_WORD = r'(?:COUNT(?:Y|IES)|PARISH(?:ES)?)'
# 'TOWNSHIPS', 'TWPS' and 'TWNSHIPS'
TOWNSHIP_WORD = r'(?:TOWNSHIPS?|TWNSHI?PS|TWPS?)'
# The start of a list of places: 'TOWNSHIPS OF CANAJOHARIE AND MINDEN', 'The Cities of Burlington ...'
PLACE_LIST_LEAD = r'(?:THE\s+)?(?:CIT(?:Y|IES)|TOWNS?|VILLAGES?|BOROUGHS?|' + TOWNSHIP_WORD + r')\s+OF\s+'


SAINT = r'(?:ST\.\s*|ST\s+|SAINT\s+)'
SAINTE = r'(?:STE\.\s*|STE\s+|SAINTE\s+)'
SAINT_WORDS = {'ST': SAINT, 'SAINT': SAINT, 'STE': SAINTE, 'SAINTE': SAINTE}


@functools.lru_cache(maxsize=None)  # Bounded by the names of every state's counties
def county_pattern(county, separator=r'\s*'):
    # 'St Clair' is written 'ST. CLAIR', 'ST.CLAIR', 'ST CLAIR' or 'SAINT CLAIR', and 'Ste Genevieve' 'STE. GENEVIEVE'.
    # The words of other names may run together or come apart: 'DEKALB' and 'LASALLE' for De Kalb and La Salle, 'MC
    # LEAN' for McLean. separator goes between the first two words of a name of more than one.
    words = county.upper().split()
    pattern = ''
    for index, word in enumerate(words):
        saint = SAINT_WORDS.get(word.rstrip('.'))
        if saint and index < len(words) - 1:
            pattern += saint
        else:
            if re.fullmatch(r'MC[A-Z]{2,}', word):
                word = re.escape(word[:2]) + r'\s?' + re.escape(word[2:])
            else:
                word = re.escape(word)
            pattern += word + ((separator if index == 0 else r'\s*') if index < len(words) - 1 else '')
    # Not a county in a place name like 'FORT WAYNE', 'THE STATE OF IOWA' or 'ST. CLARE' (St Clair misspelled, not
    # Clare), in a make like 'BARBER-GREENE', or in a job like 'CEMENT MASON' or 'MASON TENDER'
    return (r'(?<![A-Z])(?<![A-Z]-)(?<!FORT )(?<!STATE OF )(?<!CEMENT )(?<!\bST\. )(?<!\bST )(?<!\bSAINT )' + pattern +
            r'(?![A-Z])(?!\s+TENDERS?\b)')


@functools.lru_cache(maxsize=65536)
def edit_distance(a, b):
    """Edits between two words, counting two swapped letters as one edit, as in 'TOULMNE' for 'TUOLUMNE'."""
    before, previous = None, list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (char_a != char_b)))
            if i > 1 and j > 1 and char_a == b[j - 2] and a[i - 2] == char_b:
                current[j] = min(current[j], before[j - 2] + 1)
        before, previous = previous, current
    return previous[-1]


def is_misspelling(text, county):
    # 'ST. CLARE' for St Clair
    text, county = re.sub(r'\.\s*', ' ', text), county.upper()
    allowed = 2 if len(county) >= 8 else 1 if len(county) >= 5 else 0
    return allowed and text[0] == county[0] and 0 < edit_distance(text, county) <= allowed


def is_slip_of(text, county):
    """Whether text is county with one letter added, dropped or changed, or two neighbors swapped ('YAHMILL' for
    YAMHILL), keeping the first letter."""
    if len(county) < 5 or text[0] != county[0] or text == county:
        return False
    if edit_distance(text, county) == 1:
        return True
    differences = [i for i, (a, b) in enumerate(zip(text, county)) if a != b]
    return (len(text) == len(county) and len(differences) == 2 and differences[1] == differences[0] + 1 and
            text[differences[0]] == county[differences[1]] and text[differences[1]] == county[differences[0]])


def find_closing_parenthesis(text, start):
    depth = 0
    for position in range(start, len(text)):
        if text[position] == '(':
            depth += 1
        elif text[position] == ')':
            depth -= 1
            if depth == 0:
                return position
    return len(text) - 1


def get_detail_span(text, end, counties=()):
    """Span of a parenthetical right after a county, which describes part of that county (its towns, say).

    When the text leaves a parenthesis open, a detail that runs on past a semicolon into another of the counties
    ('BRISTOL (PORTION WITHIN 35 MILE RADIUS FROM BOSTON CITY HALL; MIDDLESEX (EXCEPT ...); NORFOLK') was never
    closed, and ends with the semicolon, so it is cut off and gives no area.
    """
    detail = re.match(r'\s*(?:(?:COUNTY|PARISH|CO\.)?\s*[.:,]?|COUNTIES|PARISHES)\s*[(\[{]', text[end:])
    if not detail:
        return None
    opening = end + detail.end() - 1
    if text[opening] in '[{':
        # 'APACHE COUNTY [South of Highway 66]' and 'MIDDLESEX {Excluding Ashby, ...}', as the parentheses would have it
        closing = text.find(']' if text[opening] == '[' else '}', opening)
        return end, closing + 1 if closing >= 0 else len(text)
    closing = find_closing_parenthesis(text, opening)
    # A parenthetical that ends in 'COUNTIES' is a list of more counties, not a detail of this one
    inside = text[end + detail.end():closing if text[closing] == ')' else len(text)]
    if re.search(r'(?<![A-Z])(?:COUNTIES|PARISHES)[\s.:]*$', inside):
        return None
    if counties and text.count('(') > text.count(')'):
        unclosed = find_unclosed_detail_end(text, end + detail.end(), closing, counties)
        if unclosed is not None:
            return end, unclosed + 1
    return end, closing + 1


def get_detail_text(text, span):
    """What a detail span from get_detail_span holds inside its parentheses or brackets, or None when the text never
    closes them."""
    if text[span[1] - 1] not in ')]}':
        return None
    inside = text[span[0]:span[1] - 1]
    return inside[re.search(r'[(\[{]', inside).end():]


def find_unclosed_detail_end(text, start, closing, counties):
    """Where a detail running from start to closing meets a semicolon at its own level followed by a county name
    and the punctuation of a list item, or None."""
    depth = 0
    for position in range(start, closing):
        depth += {'(': 1, ')': -1}.get(text[position], 0)
        if depth == 0 and text[position] == ';':
            for county in counties:
                if re.match(r'\s*' + county_pattern(county) + r'(?:\s+' + COUNTY_WORD + r')?\s*(?:[;,()]|$)',
                            text[position + 1:]):
                    return position
    return None


def find_enclosing_end(text, start):
    """End of the parenthetical that start is in, or of the text."""
    depth = 0
    for position in range(start, len(text)):
        depth += {'(': 1, ')': -1}.get(text[position], 0)
        if depth < 0:
            return position
    return len(text)


def find_list_end(text, start):
    """End of a list that starts at start: the first semicolon, colon or sentence end outside parentheses, or the
    parenthesis that closes around it."""
    depth = 0
    for position in range(start, len(text)):
        char = text[position]
        if char == '(':
            depth += 1
        elif char == ')':
            depth -= 1
            if depth < 0:
                return position
        elif depth == 0 and (char in ';:' or text.startswith('. ', position) and text[position - 2:position] != 'ST'):
            return position
    return len(text)


def get_reference_spans(text):
    """Spans of text that name a county only as a landmark or as part of a place name, not as a scope: city lists
    ('THE CITIES OF CLINTON, FORT MADISON'), county lines ('THE EL PASO/PUEBLO COUNTY LINE') and zone pay schedules
    ('ZONE 1: BASE RATE. ZONE 2: $3.00. ... FOR THE FOLLOWING COUNTIES: ...'), which cover every zone."""
    spans = []
    for match in re.finditer(r'(?<![A-Z])ZONE \w+\s*:\s*(?:BASE|\$)', text):
        spans.append((match.start(), find_enclosing_end(text, match.start())))
    place_list = r'(?<![A-Z])(?:CIT(?:Y|IES) OF |FOLLOWING CITIES\s*:|(?:THE )?' + TOWNSHIP_WORD + ' OF )'
    for match in re.finditer(place_list, text):
        end = find_list_end(text, match.end())
        # The list goes back to counties at the first item that says so: 'THE CITY OF COUNCIL BLUFFS, LEE COUNTY'
        county_item = re.search(r"(?:,|\bAND)\s+[A-Z.' ]+?\s+" + COUNTY_WORD + r'(?![A-Z])', text[match.end():end])
        spans.append((match.start(), match.end() + county_item.start() if county_item else end))
    # Lakes named after counties: 'THE ISLANDS OF LAKE ERIE', 'LAKE ST. CLAIR'
    great_lake = r'(?<![A-Z])LAKES?\s+(?:ERIE|HURON|MICHIGAN|ONTARIO|SUPERIOR|ST\.?\s*CLAIR)(?![A-Z])'
    spans.extend(match.span() for match in re.finditer(great_lake, text))
    name = r"[A-Z.']+(?: [A-Z.']+){0,2}"
    county_line = (r'(?<![A-Z])' + name + r'(?:\s*[/&-]\s*' + name + r')?\s+' + COUNTY_WORD +
                   r'\s+(?:LINES?|BOUNDAR(?:Y|IES)|BORDERS?)(?![A-Z])')
    for match in re.finditer(county_line, text):
        spans.append(match.span())
    # 'THE NORTH BOUNDARY LINE OF WAHKIAKUM COUNTY'
    for match in re.finditer(r'(?<![A-Z])(?:BOUNDARY|BORDER)(?:\s+LINE)?\s+OF\s+(?:THE\s+)?' + name + r'\s+' +
                             COUNTY_WORD + r'(?![A-Z])', text):
        spans.append(match.span())
    return spans


CITY_AND_COUNTY = r'\s*\(?\s*(?:CITY\s*(?:AND|&)\s*COUNTY|COUNTY\s*(?:AND|&)\s*CITY(?!\s+OF\b))(?![A-Z])'


@functools.lru_cache(maxsize=None)  # Bounded as county_pattern is
def compile_county_pattern(county, separator=r'\s*'):
    return re.compile(county_pattern(county, separator))


def find_county_mentions(text, counties):
    """Find the document's counties named in upper-case text, as (county, start, end) in text order.

    Names inside a parenthetical that details part of a county aren't mentions, and nor are names used as
    landmarks or in place names (see get_reference_spans). A misspelled county counts when it is a whole list item
    followed by 'COUNTY' or next to a correctly spelled county.
    """
    # The scope and classification functions ask about the same row text many times over
    return list(find_cached_county_mentions(text, tuple(counties)))


@functools.lru_cache(maxsize=8192)
def find_cached_county_mentions(text, counties):
    candidates = []
    upper_counties = {county.upper() for county in counties}
    for county in counties:
        candidates.extend((m.start(), m.end(), county) for m in compile_county_pattern(county).finditer(text))
        # A stray comma can split a name into two list items, as in 'GREEN, LAKE' for Green Lake, when the second
        # half isn't a county itself
        first, _, rest = county.upper().partition(' ')
        if rest and rest not in upper_counties and first not in SAINT_WORDS:
            pattern = compile_county_pattern(county, r',\s*')
            candidates.extend((m.start(), m.end(), county) for m in pattern.finditer(text))
    candidates.sort(key=lambda c: (c[0], c[0] - c[1]))
    mentions = []
    masked_spans = get_reference_spans(text)
    masked_until = 0
    for start, end, county in candidates:
        if start < masked_until or any(span_start <= start < span_end for span_start, span_end in masked_spans):
            continue
        mentions.append((county, start, end))
        masked_until = end
        detail_span = get_detail_span(text, end, counties)
        if detail_span:
            masked_spans.append(detail_span)
            masked_until = detail_span[1]
        # 'ST. LOUIS (CITY AND COUNTY)', 'ST. LOUIS COUNTY AND CITY' and 'ST. LOUIS CITY AND COUNTY' name both
        # St Louis and St Louis City
        if f'{county} City' in counties and re.match(CITY_AND_COUNTY, text[end:]):
            mentions.append((f'{county} City', start, end))
        elif county.endswith(' City') and county[:-5] in counties and re.match(r'\s*(?:AND|&)\s*COUNTY\b', text[end:]):
            mentions.append((county[:-5], start, end))

    def overlaps(start, end, spans):
        return any(start < span_end and end > span_start for span_start, span_end in spans)

    # Blank out the list words, keeping offsets, so each run of letters is one list item, which ends at a county word
    # ('MIIDDLESEX COUNTY' over the towns 'CHESTER, CLINTON, ...')
    items_text = re.sub(r' (?:AND|OF) ', lambda m: ' ' * len(m[0]), text)
    item_pattern = r"(?:STE?\.\s*)?[A-Z']+(?: (?!" + COUNTY_WORD + r"(?![A-Z']))[A-Z']+)*(?: " + COUNTY_WORD + ')?'
    items = [(m.start(), m.end(), m[0]) for m in re.finditer(item_pattern, items_text)]
    exact_spans = [(start, end) for _, start, end in mentions]
    is_exact = [overlaps(start, end, exact_spans) for start, end, _ in items]
    for index, (start, end, item) in enumerate(items):
        name = re.sub(r' ' + COUNTY_WORD + '$', '', item)
        if is_exact[index] or overlaps(start, end, masked_spans):
            continue
        mentioned = {county for county, _, _ in mentions}
        # SAM.gov cuts some long rows off mid-word, so a county name can be truncated at the very end
        is_last_list_item = end == len(text.rstrip(' .)')) and re.search(r'(?:,|&|\bAND)\s*$', text[:start])
        if is_last_list_item and len(name) >= 4:
            prefix = re.sub(r'\.\s*', ' ', name)  # 'ST. CRO' for St Croix
            truncated = [c for c in counties if c not in mentioned and
                         c.upper().replace('.', '').startswith(prefix) and c.upper() != name]
            if len(truncated) == 1:
                mentions.append((truncated[0], start, end))
                continue
        beside_county = any(is_exact[i] for i in (index - 1, index + 1) if 0 <= i < len(items))
        # 'EMMETT (TOWNSHIP OF WAWATAN)' for Emmet
        heads_places = re.match(r'\s*\(\s*' + PLACE_LIST_LEAD, text[end:]) is not None
        # A name standing alone in the row's last parenthetical ('ASPHALT ROLLER (SEDQWICK)'), or with a detail
        # between it and its county word ('(YAHMILL (NORTH) COUNTY)'), is in the place a county list would be, and
        # counts when it is a close misspelling
        is_lone_scope = (re.search(r'\(\s*$', text[:start]) is not None and
                         re.fullmatch(r'\s*\)[\s.]*', text[end:]) is not None)
        heads_detail = re.match(r'\s*\([^()]*\)\s*' + COUNTY_WORD + r'(?![A-Z])', text[end:]) is not None
        if name == item and not beside_county and not heads_places and not is_parallel_heading(
                text, start, end, exact_spans):
            if is_lone_scope or heads_detail:
                # Job words sit there too ('(HANDYMAN)' is two letters from Hardeman), so only one slip counts
                county = next((county for county in counties if county not in mentioned and
                               is_slip_of(name, county.upper())), None)
                if county is not None:
                    mentions.append((county, start, start + len(name)))
            continue
        county = next((county for county in counties if county not in mentioned and is_misspelling(name, county)),
                      None)
        # get_list_misspelling's wider reach would take job words there ('(OILER)', '(CRANES)', '(COMMON)')
        if county is None and is_county_list_item(text, items, is_exact, index, name != item):
            county = get_list_misspelling(name, counties, mentioned)
        if county is not None:
            mentions.append((county, start, start + len(name)))
    return tuple(sorted(mentions, key=lambda m: m[1]))


# A county heading the place list after it: 'CATTARAUGUS- Townships of Perryburg, ...;' at the start of the text or of
# an item of a semicolon list, set off by a dash or a colon
COUNTY_HEADING_BEFORE = r'(?:^|[;(])\s*$'
COUNTY_HEADING_AFTER = r'\s*(?:-|:)\s'


def is_parallel_heading(text, start, end, exact_spans):
    """Whether an item is written as a heading over a place list in the same form as a correctly spelled county of the
    text, as 'CHATAUQUA- Townships of Hanover, ...' is beside 'CATTARAUGUS- Townships of ...' and 'ERIE- All
    Townships ...', so a misspelling of a county there is that county."""
    def is_heading(item_start, item_end):
        return (re.search(COUNTY_HEADING_BEFORE, text[:item_start]) is not None and
                re.match(COUNTY_HEADING_AFTER, text[item_end:]) is not None)

    return is_heading(start, end) and any(is_heading(*span) for span in exact_spans)


# Separators between the items of a county list
LIST_SEPARATOR = r'\s*(?:[,;&]\s*)*(?:AND\s+)?'
ANY_STATE_COUNTY = frozenset(county.upper() for state_counties in STATE_COUNTIES.values() for county in state_counties)


def is_county_list_item(text, items, is_exact, index, has_county_word):
    """Whether an item sits in a county list for certain: joined to a correctly spelled county by list separators
    alone ('KNOX, KICKING, MORGAN'), the last item of a list that ends in 'COUNTIES' ('..., AND PUTNMAN COUNTIES'),
    or an item of its own followed by 'COUNTY' ('(SANALIC COUNTY)')."""
    start, end, item = items[index]
    if index > 0 and is_exact[index - 1] and re.fullmatch(LIST_SEPARATOR, text[items[index - 1][1]:start]):
        return True
    if (index + 1 < len(items) and is_exact[index + 1] and not has_county_word and
            re.fullmatch(LIST_SEPARATOR, text[end:items[index + 1][0]]) and ',' in text[end:items[index + 1][0]]):
        return True
    if not has_county_word:
        return False
    # A plural needs a list before it, since 'BOTH COUNTIES' or 'THESE COUNTIES' alone names none
    before = r'(?:[,;&]|(?<![A-Z])AND)\s*$' if re.search(r'(?:IES|ES)$', item) else r'(?:^|[(,;:&]|(?<![A-Z])AND)\s*$'
    return re.search(before, text[:start]) is not None


def get_list_misspelling(name, counties, mentioned):
    """The county a list item misspells beyond what is_misspelling allows, such as 'KICKING' for Licking, 'YANDOT' for
    Wyandot or 'PUTNMAN' for Putnam: the one county of the document closest to it, within one edit for a name of four
    letters and two for a longer one. A name that is a county of any state is that county, not a misspelling."""
    name = re.sub(r'\.\s*', ' ', name)
    if len(name) < 4 or name in ANY_STATE_COUNTY or not counties:
        return None
    distances = sorted((edit_distance(name, county.upper()), county) for county in counties)
    best_distance, best = distances[0]
    allowed = 1 if len(name) <= 4 or len(best) <= 4 else 2
    if best_distance > allowed or len(distances) > 1 and distances[1][0] == best_distance or best in mentioned:
        return None
    return best


EXCLUSION = r'(?<![A-Z])(?:EXCLUD(?:ING|ES?)|EXCEPT(?:ING)?|DOES NOT INCLUDE|NOT INCLUDING)(?![A-Z])'


# 'ALL COUNTIES EXCEPT ...' leaves nothing after it in scope
ALL_COUNTIES_EXCEPT = r'(?<![A-Z])ALL (?:OTHER )?' + COUNTY_WORD + r'[\s,:]*' + EXCLUSION


def get_excluded_counties(text, mentions):
    """Whole counties listed right after EXCLUDING or EXCEPT, with nothing but list punctuation in between. After 'ALL
    COUNTIES EXCEPT' the list may name counties of other decisions as well: 'DEL NORTE, MODOC & SISKIYOU'."""
    excluded = set()
    for keyword in re.finditer(EXCLUSION, text):
        position = keyword.end()
        separator = r'[\s,;:&]*(?:AND\s+)?(?:THE\s+)?(?:' + COUNTY_WORD + r'\s+OF\s+)?'
        if re.search(ALL_COUNTIES_EXCEPT + '$', text[:keyword.end()]):
            separator = r"(?:[\s,;:&]*(?:AND\s+)?[A-Z.']+(?: [A-Z.']+){0,2}(?=\s*[,;&]))*" + separator
        for county, start, end in mentions:
            if start < position:
                continue
            # 'EXCLUDES: ALLEGAN COUNTY (TOWNSHIPS OF ...)' takes out only part of the county
            if not re.fullmatch(separator, text[position:start]) or get_detail_span(text, end):
                break
            excluded.add(county)
            position = end + len(re.match(r'(?:\s+' + COUNTY_WORD + ')?', text[end:])[0])
    return excluded


def get_exclusion_spans(text):
    """Spans of exclusions whose counties are neither the row's scope nor taken out of it: work in some place, like
    'DOES NOT INCLUDE BUILDING CONSTRUCTION IN MERCER COUNTY' to the end of the phrase, and what follows 'ALL
    COUNTIES EXCEPT' ('THE PORTION OF MENOMINEE SOUTH OF ...') to the end of the parenthetical."""
    spans = [match.span() for match in re.finditer(EXCLUSION + r"[A-Z0-9,&/' -]*?\sIN\s[^;:()]*", text)]
    spans.extend((match.start(), find_enclosing_end(text, match.start()))
                 for match in re.finditer(ALL_COUNTIES_EXCEPT, text))
    return spans


REMAINING_COUNTIES = (r'(?:REMAINING|ALL OTHER) (?:COUNTIES|PARISHES)|'
                      r'REMAINDER OF (?:THE )?(?:COUNTIES|PARISHES|STATE)|ALL (?:OTHER )?AREAS OF THE STATE NOT LISTED')
# The same in an Iowa survey whose other rows name cities as well as counties
ALL_BUT_NAMED_PLACES = (r'ALL OF THE STATE(?: OF [A-Z]+)?,? EXCEPT (?:FOR )?THE NAMED CITIES (?:AND|OR) COUN?TIES '
                        r'(?:OTHERWISE )?LISTED')
DIRECTION = r'(?:(?:NORTH|SOUTH)(?:EAST|WEST)?|EAST|WEST)(?:ERN)?(?![A-Z])'
LISTED_COUNTY_END = (r'\s*(?:[,;)&({-]|AND\b|$|[:.](?:\s|$)|(?:(?:AND|&)\s*)?(?:COUN[TI][A-Z]*|PARISH|CO\.)|' +
                     DIRECTION + r'|REMAINDER\b)')


def is_listed_county(text, mention, mentions):
    """Whether a county mention is a whole item of a list, as a scope is, rather than a word in a longer phrase like
    'JACKSON OR ANY OTHER SIMILAR TAMP' or 'ST. LOUIS AREA WAGES'. The source sometimes drops a comma ('SOLANO
    SONOMA') or the parentheses ('ZONE 2 - MONROE AND WASHTENAW DISTRIBUTION WORK'), so a county next to another one
    counts too."""
    _, start, end = mention
    if re.match(LISTED_COUNTY_END, text[end:]) or re.match(CITY_AND_COUNTY, text[end:]):
        return True
    if re.search(r'(?<![A-Z])(?:' + DIRECTION + '|' + COUNTY_WORD + r'\s+OF)\s+$', text[:start]):
        return True  # 'SOUTHWESTERN PLACER', 'THE COUNTIES OF DUBUQUE FOR ALL CRAFTS'
    # Anything in a parenthetical that ends in 'COUNTIES' is in a list: '(... MONO ORANGE, RIVERSIDE ... COUNTIES)'
    parenthetical = get_enclosing_parenthetical(text, start)
    if parenthetical and re.search(r'(?<![A-Z])(?:COUNTIES|PARISHES)[\s.:]*\)?$', text[slice(*parenthetical)]):
        return True
    return any(other_start > end and re.fullmatch(r'\s+', text[end:other_start]) or
               other_end < start and re.fullmatch(r'[\s,;&]*(?:AND\s+)?', text[other_end:start])
               for _, other_start, other_end in mentions)


def get_enclosing_parenthetical(text, start):
    """Span of the innermost parenthetical around start, or None."""
    opening = text.rfind('(', 0, start)
    while opening >= 0 and find_closing_parenthesis(text, opening) < start:
        opening = text.rfind('(', 0, opening)
    return (opening, find_closing_parenthesis(text, opening) + 1) if opening >= 0 else None


def qualifies_job_list_item(text, mention):
    """Whether a county is in an 'ONLY' parenthetical on one item of a semicolon-separated job list, like 'ASPHALT
    RAKER (ONLY IN MONMOUTH COUNTY); WALK-BEHIND SAW CUTTER', which limits that item rather than the row. The last
    item counts too: '...; MANHOLE; CATCH BASIN AND INLET BUILDER; ASPHALT SCREEDPERSON (ONLY IN BERGEN, ...
    COUNTIES)' at the end of the row."""
    parenthetical = get_enclosing_parenthetical(text, mention[1])
    if parenthetical is None or not re.search(r'(?<![A-Z])ONLY(?![A-Z])', text[slice(*parenthetical)]):
        return False
    is_last_item = (re.match(r'\(\s*ONLY(?![A-Z])', text[parenthetical[0]:]) and text[parenthetical[1] - 1] == ')' and
                    ';' in text[:parenthetical[0]].rsplit(':', 1)[-1] and not text[parenthetical[1]:].strip(' .;:'))
    return is_last_item or is_job_list_item(text, *parenthetical)


def get_county_scope(classification, counties):
    """Work out which of the document's counties a flat-layout row covers, or None for all of them.

    Returns (counties, remaining), where remaining means the row covers whatever its craft's other rows don't.
    """
    text = classification.upper()
    mentions = find_county_mentions(text, counties)
    # A county name in the middle of a phrase is an ordinary word, not a scope: 'JACKSON OR ANY OTHER SIMILAR TAMP'
    mentions = [mention for mention in mentions if is_listed_county(text, mention, mentions) and
                not qualifies_job_list_item(text, mention)]
    if re.search(REMAINING_COUNTIES, text) and not mentions:
        return None, True
    if not mentions:
        return None, False
    excluded = get_excluded_counties(text, mentions)
    exclusion_spans = get_exclusion_spans(text)
    mentions = [(county, start, end) for county, start, end in mentions
                if county in excluded or not any(s <= start < e for s, e in exclusion_spans)]
    included = {county for county, _, _ in mentions} - excluded
    if len(included) == 1 and not re.search(COUNTY_WORD, text):
        end = next(end for county, _, end in mentions if county in included)
        start = next(start for county, start, _ in mentions if county in included)
        if (not re.match(r'\s*[:.]?\s*(?:\)|$)', text[end:]) and not get_detail_span(text, end) and
                not get_heading_part_span(text, start, end, mentions)):
            included = set()  # A lone county name mid-sentence is more likely an ordinary word than a scope
        elif re.search(r'[A-Z]\s*:\s*$', text[:start]) and re.match(r'\s*\.?\s*$', text[end:]):
            included = set()  # The kind of job after its colon ('OPERATOR: CRANE' in Crane County's decision)
    if included:
        return frozenset(included), False
    if excluded:
        return frozenset(set(counties) - excluded), False
    return None, False


# Details after a county that don't limit the row to part of it, as 'ALL TOWNSHIPS IN THE COUNTY' and
# 'BOONE (ALL)', but not 'ENTIRE COUNTY, EXCLUDING AREA NORTH OF WHITEHAVEN ROAD'
NOT_AN_AREA = (r'(?:(?!.*' + EXCLUSION + r')(?:CITY\s*(?:AND|&)\s*COUNTY|ALL OF (?:THE )?COUNTY|ENTIRE COUNTY|'
               r'ALL\s+[A-Z]+\s+(?:IN|OF)\s+(?:THE\s+)?COUNTY|ALL\s*$|(?:IN ITS )?ENTIRETY\s*$)|INCLUD)')

# A county heading its part, set off by a dash or a colon, at the start of the text, after a sentence or list item or
# after a zone's name: 'BUCKS COUNTY - That portion east of a line ...', 'DELAWARE COUNTY:  That portion ...',
# 'CATTARAUGUS- Townships of ...'
COUNTY_PART_HEADING = r'(?:\s+' + COUNTY_WORD + r')?\s*(?:-|:)\s+(?=\S)'
COUNTY_PART_POSITION = r'(?:^|[;.(]|(?<![A-Z])ZONE\s+[A-Z0-9]{1,3})\s*$'


# A heading that names a part of a place rather than a kind of work: 'TOWNSHIPS OF BRIGHTON', 'WEST OF HWY. M-53',
# 'REMAINDER OF COUNTY', 'WITHIN 15 MILES BEYOND THE CITY LIMITS OF PHILADELPHIA'
PLACE_HEADING = (r'(?<![A-Z])(?:' + TOWNSHIP_WORD + r'|TOWNS?|CIT(?:Y|IES)|VILLAGES?|BOROUGHS?|PORTION|'
                        r'PART|HALF|HALVES|THIRD|REMAINDER|RADIUS|MILES?|VICINITY|PARALLEL|MERIDIAN|HWY|THEREOF|' +
                        DIRECTION + r'\s+(?:OF|HALF|PART|PORTION|THIRD|SIDE))(?![A-Z])|'
                        r'(?<![0-9/])[0-9]/[0-9](?![0-9/])')
# 'AREA 3:', 'AREA "A" -', 'Zone 1 - Macomb, Oakland and Wayne', a bare 'ZONE A' heading over a county list, and
# 'A-1 AREA:' with the name first
AREA_DEFINITION = (r'(?<![A-Z])(?:AREA|ZONE)\s+(?:([A-Z0-9]{1,3})\s*:|"([A-Z0-9]{1,3})"\s*-|'
                          r'([A-Z0-9]{1,3})\s+-\s|([A-Z0-9]{1,3})\s+(?=[A-Z]))|'
                          r'(?<![A-Z0-9-])([A-Z]-[0-9]{1,2})\s+(?:AREA|ZONE)\s*:')


def get_heading_part_span(text, start, end, mentions):
    """Span of the part of a county written after it as a heading, or None. The part runs to the next semicolon outside
    parentheses, cut back to the end of the sentence or list item before the next county the text names other than as
    a landmark ('from Montgomery County to Maple' and 'the Delaware River' are landmarks). It has to name a place, as
    'Townships of', 'That portion' and 'Starting at the Delaware River' do, and define no area."""
    heading = re.match(COUNTY_PART_HEADING, text[end:])
    if not heading or not re.search(COUNTY_PART_POSITION, text[:start]):
        return None
    part_start = end + heading.end()
    part_end = find_part_end(text, part_start)
    for _, other_start, other_end in mentions:
        if part_start <= other_start < part_end and not is_landmark_mention(text, other_start, other_end):
            boundary = max(text.rfind('.', part_start, other_start), text.rfind(';', part_start, other_start))
            part_end = boundary if boundary > part_start else other_start
            break
    part = text[part_start:part_end]
    # A county's part in each of several areas ('COLUSA COUNTY: AREA 1: EASTERN PART, AREA 2: REMAINDER') is the area
    # definitions' to read
    if (not re.search(PLACE_WORD + '|' + PLACE_HEADING, part) or is_work_description(part) or
            re.search(AREA_DEFINITION, part)):
        return None
    return part_start, part_end


def find_part_end(text, start):
    """The first semicolon after start outside parentheses, the parenthesis closing around it, or the end."""
    depth = 0
    for position in range(start, len(text)):
        depth += {'(': 1, ')': -1}.get(text[position], 0)
        if depth < 0 or depth == 0 and text[position] == ';':
            return position
    return len(text)


def is_landmark_mention(text, start, end):
    """Whether a county is named only to place something: after a preposition ('FROM BUCKS COUNTY SOUTHWEST') or as
    the name of a river or road ('THE DELAWARE RIVER')."""
    return bool(re.search(r'(?<![A-Z])(?:OF|TO|IN|FROM|NEAR|AT|WITH|WITHIN|BEYOND|ADJOINING|BETWEEN|ALONG|ON)\s+'
                          r'(?:THE\s+)?$', text[:start]) or
                re.match(r'\s+(?:RIVER|CREEK|BAY|ROAD|RD|AVE\w*|STREET|ST|PIKE|LINE)(?![A-Z])', text[end:]))


# A detail that only names construction types, as in 'BROOME COUNTY (BUILDING, HEAVY, AND HIGHWAY)'
CONSTRUCTION_TYPES_ONLY = r'(?:(?:BUILDING|HEAVY|HIGHWAY|RESIDENTIAL|CONSTRUCTION|AND|ONLY|[,&/\s])+)$'


def get_county_areas(classification, counties, included):
    """The parts of the row's counties it is limited to, as the parenthetical after each county words it: 'AMADOR
    (SOUTH OF SAN JOAQUIN RIVER)' gives Amador 'SOUTH OF SAN JOAQUIN RIVER'. A county named twice with different
    details, or once with and once without, gets none, and so does a parenthetical cut off by the end of the row, one
    that only names construction types, and one after a county the text excludes ('EXCLUDES: ALLEGAN COUNTY
    (TOWNSHIPS OF ...)')."""
    if not included:
        return None
    text = classification.upper()
    mentions = find_county_mentions(text, counties)
    heading_parts = {}
    for county, start, end in mentions:
        if not get_detail_span(text, end, counties) and (part := get_heading_part_span(text, start, end, mentions)):
            heading_parts[start] = part
    # A county named inside another's part only places it: 'from Montgomery County to Maple'
    mentions = [mention for mention in mentions
                if not any(part_start <= mention[1] < part_end for part_start, part_end in heading_parts.values())]
    found = []
    for county, start, end in mentions:
        span = get_detail_span(text, end, counties)
        detail = None
        heading_part = heading_parts.get(start)
        if heading_part:
            # 'BUCKS COUNTY - That portion east of a line ...', 'CATTARAUGUS- Townships of Perryburg, ...;'
            detail = collapse_whitespace(classification[slice(*heading_part)]).rstrip(' ;,.') or None
        elif span and get_detail_text(classification, span) is not None:
            # A colon ending the detail leads into the rates: 'SOMERSET COUNTY (Township of Montgomery (... line):'
            detail = collapse_whitespace(get_detail_text(classification, span)).rstrip(' :') or None
        elif not span and re.search(r'(?:^|[(:;])\s*$', text[:start]):
            # A lone county with its part after a comma: 'NEWTON COUNTY, West of Highway #41' or 'CLINTON COUNTY,
            # CITY OF CLINTON', but not the next item of a list: 'LAPORTE COUNTY, EASTERN PORTION OF PORTER COUNTY'
            part = re.match(r'\s+' + COUNTY_WORD + r'\s*,\s*((?:(?:NORTH|SOUTH|EAST|WEST)(?:ERN|ERLY)?\s+'
                            r'(?:OF|PART|PORTION|HALF|SIDE)(?![A-Z])[^();]*|CITY\s+OF\s[^()]*))', text[end:])
            if part and not find_county_mentions(part[1], counties):
                detail = classification[end + part.start(1):end + part.end(1)]
                detail = collapse_whitespace(re.sub(r'[\s.,]+$', '', detail))
        # The rest of a county that other rows cover part of: 'DUTCHESS COUNTY AND THE REMAINDER OF ULSTER COUNTY'
        remainder = re.search(r'(?<![A-Z])REMAINDER\s+OF\s+$', text[:start])
        if remainder and not span:
            word = re.match(r'\s+' + COUNTY_WORD + r'(?![A-Z])', text[end:])
            detail = collapse_whitespace(classification[remainder.start():end + (word.end() if word else 0)])
        # The county named again around its detail: 'KANKAKEE AND LASALLE COUNTIES (LA SALLE (DEER PARK, ...))'
        restated = detail and re.fullmatch(county_pattern(county) + r'\s*\((.*)\)', detail, re.IGNORECASE)
        if restated:
            detail = restated[1].strip() or None
        if detail and re.search(EXCLUSION + r'[\s:,;]*(?:THE\s+)?$', text[:start]):
            detail = None
        # A detail after the plural ends a list it covers whole: 'EL DORADO AND PLACER COUNTIES (LAKE TAHOE BASIN
        # ONLY)'. It goes back to the list's items without one of their own, unless it names a county other than as
        # a landmark ('FROM THE N.E. CORNER OF COOS COUNTY').
        if (detail and re.match(r'\s+(?:COUNTIES|PARISHES)\s*\(', text[end:]) and
                names_counties_only_as_landmarks(text[span[0]:span[1]], counties)):
            for i in range(len(found) - 1, -1, -1):
                between = text[mentions[i][2]:mentions[i + 1][1]]
                if not re.fullmatch(r'(?:\s*\([^()]*\))?' + COUNTY_LIST_SEPARATOR, between):
                    break
                if found[i][1] is None:
                    found[i] = (found[i][0], detail)
        found.append((county, detail))
    details = {}
    for county, detail in found:
        if county in included:
            details.setdefault(county, set()).add(detail)
    areas = {county: next(iter(options)) for county, options in details.items()
             if len(options) == 1 and None not in options and not re.match(NOT_AN_AREA, next(iter(options)).upper())
             and not re.match(CONSTRUCTION_TYPES_ONLY, next(iter(options)).upper())
             and not is_work_description(next(iter(options)))}
    for county, part in get_situated_parts(classification, counties).items():
        if county in included and details.get(county) == {None}:
            areas[county] = part
    return areas or None


# A detail after a county that names a kind of work rather than a part of the county: 'DUTCHESS COUNTY (Asbestos, lead,
# toxic and hazardous waste abatement and any other environmental related work)'
WORK_WORD = r'(?<![A-Z])(?:WORK|ABATEMENT|REMEDIATION)(?![A-Z])'
PLACE_WORD = (r'(?<![A-Z])(?:TOWNS?|' + TOWNSHIP_WORD + r'|CIT(?:Y|IES)|VILLAGES?|BOROUGHS?|'
              r'(?:NORTH|SOUTH|EAST|WEST)\w*|PORTIONS?|PARTS?|REMAINDER|MILES?|RADIUS|LINE|RIVER|ROUTE|HIGHWAY|HWY|'
              r'EXCEPT\w*|EXCLUD\w*|WITHIN|INSIDE|OUTSIDE|AREAS?|PROPERT(?:Y|IES)|SITES?|PLANTS?|FACILIT(?:Y|IES)|BASES?|RESERVATIONS?)(?![A-Z])')


INCLUDED_PLACES = r'INCLUD(?:ING|ES?)\s+(.*?)[\s.,;:]*'


def get_county_inclusions(text, counties, included):
    """The places a detail after a county of the row says it takes in, as written: 'WARREN (Including Columbus and
    Freehold twps)' gives Warren 'Columbus and Freehold twps'. Such a detail limits nothing by itself (NOT_AN_AREA);
    set_included_areas makes it the county's area when another block takes the places out of the county."""
    included = set(counties) if included is None else included
    inclusions = {}
    for county, _, end in find_county_mentions(text.upper(), counties):
        span = get_detail_span(text.upper(), end, counties)
        if county not in included or not span or get_detail_text(text, span) is None:
            continue
        places = re.fullmatch(INCLUDED_PLACES, collapse_whitespace(get_detail_text(text, span)), re.IGNORECASE)
        if places:
            inclusions[county] = places[1]
    return inclusions or None


def set_included_areas(job_wages, counties):
    """Give a county the places a row's detail says it includes as its area when the county is plainly split: a block
    of the same craft names the county excluding those same places (PA20260002's PAIN0057-022 'WARREN (Including
    Columbus and Freehold twps)' beside PAIN0057-027's 'WARREN, (Excluding Columbus and Freehold twps)' covers only
    those townships of Warren) or prices the rest of the county apart (PA20260004's 'CHESTER (Remainder of County)'),
    or a block of the same craft pricing the same classification names the county too
    (CO20260003's PLUM0058-010 'KIT CARSON (Including towns of ...)' beside PLUM0003-003's 'PARTS OF ... KIT CARSON
    ... COUNTIES'). An inclusion with no such block says what the county takes in and limits nothing."""
    def key(text):
        return re.sub(r'[^A-Z]', '', text.upper())

    def splits(job_wage, other, county, places):
        if (other.rate_identifier == job_wage.rate_identifier or
                other.rate_identifier[:4] != job_wage.rate_identifier[:4]):
            return False
        other_area = ((other.areas or {}).get(county) or '').upper()
        excluded = re.match(EXCLUSION + r'\W*(.*)', other_area)
        if excluded:
            return key(excluded[1]) == key(places)
        # The rest of the county, priced apart: 'CHESTER (Remainder of County)'
        if re.match(r'(?:THE\s+)?REMAINDER(?![A-Z])', other_area):
            return True
        return (other.counties is not None and county in other.counties and
                bool(get_block_classifications(other, counties) & get_block_classifications(job_wage, counties)))

    for job_wage in job_wages:
        for county, places in (job_wage.inclusions or {}).items():
            if not (job_wage.areas or {}).get(county) and any(splits(job_wage, other, county, places)
                                                              for other in job_wages):
                job_wage.areas = {**(job_wage.areas or {}), county: places}


def is_work_description(detail):
    detail = detail.upper()
    return bool(re.search(WORK_WORD, detail)) and not re.search(PLACE_WORD, detail)


# The part of each county of a list that the list is limited to, written after it: 'those areas of BARNSTABLE,
# BRISTOL, ... and PLYMOUTH COUNTIES situated INSIDE Boston Beltway (I-495) and North of Cape Cod Canal', 'the area of
# GRAHAM and GREENLEE COUNTIES located East and South of the San Francisco River to the Gila River'
SITUATED_PARTS = (r'(?<![A-Z])(?:THE|THOSE)\s+(?:AREAS?|PARTS?|PORTIONS?)\s+OF\s+([^.;()]+?)\s+' + COUNTY_WORD +
                  r'\s+(?:SITUATED|LOCATED)\s+((?:\([^()]*\)|[^.;()])+)')


# A list of counties the row covers only parts of, with no more said about which: 'PARTS OF ELBERT, EAGLE, KIT CARSON,
# LINCOLN, AND PARK COUNTIES', 'and portions of BOONE, CAMDEN, ... and RALLS Counties'
PARTS_OF_COUNTIES = r'(?<![A-Z])(PART|PORTION)S\s+OF\s+([^.;:()]+?)\s+(?:COUNTIES|PARISHES)(?![A-Z])'


# One county's part named by its direction, with its bounds if they follow: 'the Northeast portion of LIVINGSTON COUNTY
# bordered by Oak Grove Road on the West and M-59 on the South', 'EASTERN PORTION OF PORTER COUNTY WEST TO BUT NOT
# INCLUDING CHESTERTON ...', 'WESTERN PART OF GENESEE COUNTY'. The bounds end at a dash set off by spaces (' - Zone 2').
DIRECTION_PART = (r'(?<![A-Z])(?:THE\s+)?(' + DIRECTION + r'\s+(?:PORTION|PART|HALF|SECTION|THIRD))\s+OF\s+'
                  r"([A-Z][A-Z.' ]*?)\s+(?:COUNTY|PARISH)(?![A-Z])(?:\s+((?:BORDERED\s+BY|BOUNDED\s+BY|" + DIRECTION +
                  r'\s+(?:TO|OF))\s[^.;()]*?)(?=\s+-\s|\s*[.;()]|\s*$))?')


def get_situated_parts(classification, counties):
    """The counties of a list followed by where in them the row applies, with that part as written, a county's part
    named by its direction, and the counties of a list of parts of counties that says no more, with the part named in
    the source's word: 'Part of the county'."""
    parts = {}
    upper = classification.upper()
    for match in re.finditer(DIRECTION_PART, upper):
        named = [county for county, start, end in find_county_mentions(match[2], counties)
                 if start == 0 and end == len(match[2])]
        if len(named) == 1 and not re.search(EXCLUSION + r'[\s:,;]*$', upper[:match.start()]):
            part = ' '.join(classification[match.start(i):match.end(i)] for i in (1, 3) if match[i])
            parts[named[0]] = collapse_whitespace(part)
    for match in re.finditer(PARTS_OF_COUNTIES, upper):
        if not re.match(r'\s+(?:SITUATED|LOCATED)(?![A-Z])', upper[match.end():]):
            for county, _, _ in find_county_mentions(match[2], counties):
                parts[county] = f'{match[1].capitalize()} of the county'
    for match in re.finditer(SITUATED_PARTS, upper):
        part = collapse_whitespace(classification[match.start(2):match.end(2)]).rstrip(' ,')
        for county, _, _ in find_county_mentions(match[1], counties):
            parts[county] = part
    return parts


# A county list item, which may carry a detail like 'OGLE (OREGON AND SOUTH THEREOF)'
COUNTY_LIST_ITEM = r"[A-Z.']+(?: [A-Z.']+){0,3}(?:\s*\([^()]*\))?"
COUNTY_LIST_SEPARATOR = r'(?:,\s*(?:AND\s+|&\s*)?|\s*(?:(?<![A-Z])AND|&)\s*)'
# The rest of a list that ends in 'COUNTIES', unless the word goes on to a pay note or a boundary, like 'SAN
# BERNARDINO/RIVERSIDE COUNTY HOURLY WAGE RATE'
COUNTY_LIST_END = (r'(?:\s*\([^()]*\))?(?:' + COUNTY_LIST_SEPARATOR + COUNTY_LIST_ITEM +
                   r')*?\s*,?\s*(?:AND\s+|&\s*)?' + COUNTY_WORD +
                   r'(?![A-Z])(?!\s*(?:HOURLY|WAGES?|RATES?|SCALES?|LINES?|BORDERS?|BOUNDAR|COURTHOUSE|SEAT)(?![A-Z]))')
COUNTY_LIST_HEADING = r'(?<![A-Z])' + COUNTY_WORD + r'\s*(?:OF\s+|:\s*)$'
# A list after one of these places something relative to the counties: 'THE CORNER OF HIGHLANDS COUNTY', 'NORTH TO
# GENESEE COUNTY', 'TOWNSHIPS IN IOSCO COUNTY'
PLACE_PREPOSITION = r'(?<![A-Z])(?:OF|TO|IN|FROM|NEAR|AT|WITH|WITHIN|BEYOND|ADJOINING|BETWEEN)\s*$'


def names_counties_only_as_landmarks(detail, counties):
    """Whether every county a detail names follows a preposition, directly or as a later item of a list after one:
    'THE N.E. CORNER OF COOS COUNTY', 'A LINE DRAWN FROM NATCHITOCHES TO ANACOCO', 'THE WESTERNMOST BORDER BETWEEN
    RAPIDES & EVANGELINE'. True for a detail naming no county."""
    mentions = find_county_mentions(detail, counties)
    for i, (_, start, _) in enumerate(mentions):
        first = i
        while first and re.fullmatch(r'(?:\s+' + COUNTY_WORD + r')?' + COUNTY_LIST_SEPARATOR,
                                     detail[mentions[first - 1][2]:mentions[first][1]]):
            first -= 1
        if not re.search(PLACE_PREPOSITION, detail[:mentions[first][1]]):
            return False
    return True


# A list of these is a list of places inside a county, even when it ends in 'COUNTIES', as in '(TOWNS OF ADDISON,
# ... URBANA AND WAYNE COUNTIES)'
PLACE_LIST_HEADING = r'(?<![A-Z])(?:TOWNS?|' + TOWNSHIP_WORD + r'|BOROUGHS?|CIT(?:Y|IES)|VILLAGES?)(?![A-Z])'


def is_explicit_county_list_item(text, mention):
    """Whether a county mention is an item of a list that says it is a list of counties: one that ends in
    'COUNTIES', follows 'THE COUNTIES OF', or fills a parenthetical that ends in 'COUNTIES'. Lists of towns, and
    counties named only to place something relative to them, don't count."""
    _, start, end = mention
    parenthetical = get_enclosing_parenthetical(text, start)
    segment = text[parenthetical[0] + 1 if parenthetical else 0:start]
    while re.search(r'\([^()]*\)', segment):
        segment = re.sub(r'\([^()]*\)', '', segment)
    if re.search(PLACE_LIST_HEADING, re.split(r'[:;]', segment)[-1]):
        return False
    list_start = start
    while separator := re.search(COUNTY_LIST_SEPARATOR + '$', text[:list_start]):
        item = re.search(COUNTY_LIST_ITEM + '$', text[:separator.start()].rstrip())
        if not item:
            break
        list_start = item.start()
    before = text[:list_start]
    if re.search(COUNTY_LIST_HEADING, before):
        return True
    if re.search(PLACE_PREPOSITION, before):
        return False
    if re.match(COUNTY_LIST_END, text[end:]):
        return True
    return parenthetical is not None and re.search(r'(?<![A-Z])(?:COUNTIES|PARISHES)[\s.:]*\)?$',
                                                   text[slice(*parenthetical)]) is not None


def names_only_other_counties(classification, counties, state_counties):
    """Whether a flat-layout row's county list names only counties of the state outside the decision, as in
    'CEMENT MASON/CONCRETE FINISHER (DAVIESS & MARTIN COUNTIES)' in a decision for Spencer County, where the rate
    block was written for a wider area. Anything less certain, such as a decision county named anywhere in the row,
    a county named as a word or landmark, or a county list inside an exclusion, keeps the row."""
    text = classification.upper()
    # Every explicit county list says 'COUNTY' or 'COUNTIES' somewhere
    if not re.search(COUNTY_WORD, text) or re.search(REMAINING_COUNTIES, text) or find_county_mentions(text, counties):
        return False
    # A decision county written without its apostrophe or period, like OBRIEN for O'Brien
    if any(re.search(r'(?<![A-Z])' + re.sub(r"[\s.']+", '', county.upper()) + r'(?![A-Z])', text)
           for county in counties if re.search(r"[.']", county)):
        return False
    mentions = find_county_mentions(text, [county for county in state_counties if county not in counties])
    mentions = [mention for mention in mentions if is_listed_county(text, mention, mentions) and
                not qualifies_job_list_item(text, mention)]
    if not mentions or get_excluded_counties(text, mentions):
        return False
    exclusion_spans = get_exclusion_spans(text)
    mentions = [mention for mention in mentions if not any(s <= mention[1] < e for s, e in exclusion_spans)]
    return bool(mentions) and all(is_explicit_county_list_item(text, mention) for mention in mentions)


CONSTRUCTION_TYPE_PATTERNS = (
    (r'HEAVY\s*(?:&|AND|/)\s*HIGHWAY', ('heavy', 'highway')),
    # 'SCAFFOLD BUILDING)' and 'OUTSIDE OF THE BUILDING)' are work, not a construction type. 'BUILDING, HEAVY &
    # HIGHWAY' and 'BUILDING/RESIDENTIAL CONSTRUCTION' name building along with the others.
    (r'(?<![A-Z])BUILDING\s+CONSTRUCTION|\(\s*BUILDING\s*\)|(?<![A-Z])(?<!SCAFFOLD )(?<!THE )BUILDING\s*[:)]|'
     r':\s*BUILDING(?![A-Z])|COUNTY\s+BUILDING(?![A-Z])|(?<![A-Z])BUILDING\s*[,/]?\s*HEAVY\s*(?:&|AND|/)\s*HIGHWAY',
     ('building',)),
    (r'(?<![A-Z])HEAVY\s+CONSTRUCTION|\(\s*HEAVY\s*\)', ('heavy',)),
    (r'(?<![A-Z-])HIGHWAY\s+CONSTRUCTION|\(\s*HIGHWAY\s*\)', ('highway',)),
    (r'(?<![A-Z])RESIDENTIAL\s+CONSTRUCTION|\(\s*RESIDENTIAL\s*\)', ('residential',)),
)


def is_job_list_item(text, start, end):
    """Whether a match sits inside a semicolon-separated list of jobs or equipment, like 'NOZZLEMAN; LABORERS
    (BUILDING); LANDSCAPE', where it qualifies one item rather than the whole row."""
    before = text[:start].rsplit(':', 1)[-1]
    after = text[end:].split(':', 1)[0]
    return ';' in before and ';' in after


# A segment of a row naming only construction types: a list of them, or building or residential alone, since a lone
# 'HEAVY' or 'HIGHWAY' can be job text ('LABORERS: HEAVY (BLASTERS)', 'HIGHWAY LINE')
CONSTRUCTION_TYPE_WORD = r'(?:BUILDING|HEAVY|HIGHWAY|RESIDENTIAL)'
CONSTRUCTION_TYPE_SERIES = (CONSTRUCTION_TYPE_WORD + r'(?:\s*(?:,\s*AND|,|&|AND|/)\s*' + CONSTRUCTION_TYPE_WORD + r')+')
CONSTRUCTION_TYPE_LIST = r'(?:' + CONSTRUCTION_TYPE_SERIES + r'|BUILDING|RESIDENTIAL)(?:\s+CONSTRUCTION)?'
# A list of types ending in 'CONSTRUCTION' names every type in it, wherever it stands ('LABORER BUILDING, HEAVY AND
# RESIDENTIAL CONSTRUCTION UTILITY LABORER', 'BUILDING/RESIDENTIAL CONSTRUCTION')
CONSTRUCTION_TYPE_SERIES_CONSTRUCTION = r'(?<![A-Z])' + CONSTRUCTION_TYPE_SERIES + r'\s+CONSTRUCTION(?![A-Z])'
# Where such a segment scopes the row: between the job's colon and its parenthetical or the end of the row
# ('CARPENTER: RESIDENTIAL (DU PAGE AND LAKE COUNTIES)'), between the job's comma and its colon, parenthetical or the
# end of the row ('CARPENTER, BUILDING & RESIDENTIAL (RICHMOND COUNTY)', 'LABORER, BUILDING & RESIDENTIAL: GROUP 1'),
# after the county list inside its parenthetical ('CARPENTER (WILL COUNTY RESIDENTIAL)', 'TRUCK DRIVER: 6 AXLES (COOK
# COUNTY - HEAVY AND HIGHWAY)'), and as a parenthetical of its own, where any type alone counts ('(BUILDING &
# RESIDENTIAL)', '(BUILDING CONSTRUCTION:)', '(HEAVY ONLY)')
CONSTRUCTION_TYPE_SEGMENTS = (
    r'^[^:;()]*:\s*(' + CONSTRUCTION_TYPE_LIST + r')\s*(?=\(|$)',
    r'^[^:;(),]*,\s*(' + CONSTRUCTION_TYPE_LIST + r')\s*(?=[(:]|$)',
    r'(?<![A-Z])(?:COUNTY|COUNTIES)\s+(?:-\s*)?(' + CONSTRUCTION_TYPE_LIST + r')\s*(?=\)|$)',
    r'\(((?=[^()]*' + CONSTRUCTION_TYPE_WORD + r')(?:\b(?:' + CONSTRUCTION_TYPE_WORD[3:-1] +
    r'|CONSTRUCTION|AND|ONLY)\b|[,&/\s:;.])+)\)',
)


def get_type_segment_scope(text):
    """The construction types named by a segment of a row that names nothing else, where it scopes the row, other
    than in an item of a semicolon-separated job list ('NOZZLEMAN; LABORERS (BUILDING); LANDSCAPE')."""
    names = set()
    for pattern in CONSTRUCTION_TYPE_SEGMENTS:
        for match in re.finditer(pattern, text):
            if not is_job_list_item(text, match.start(1), match.end(1)):
                names.update(re.findall(CONSTRUCTION_TYPE_WORD, match[1]))
    return {name.lower() for name in names}


# A construction type closing a list of kinds of work, joined to a kind that isn't a type after 'OTHER': RI20260001's
# operating engineers on 'power plants, ..., bridges, wind turbines, subterranean & other marine and heavy construction
# work', which the highway work of those kinds (a bridge spanning water) takes too. It names work, not the row's types.
OTHER_KINDS_OF_WORK = (r'(?<![A-Z])OTHER\s+(?:(?!' + CONSTRUCTION_TYPE_WORD + r'(?![A-Z]))[A-Z]+\s*(?:,|AND|&)\s*)+' +
                       CONSTRUCTION_TYPE_WORD + r'\s+CONSTRUCTION')


def get_construction_type_scope(classification, construction_types):
    """Work out which of the document's construction types a flat-layout row covers, or None for all of them."""
    text = re.sub(OTHER_KINDS_OF_WORK, lambda match: '#' * len(match[0]), classification.upper())
    scope = get_type_segment_scope(text)
    for pattern, pattern_types in CONSTRUCTION_TYPE_PATTERNS:
        if any(not is_job_list_item(text, m.start(), m.end()) for m in re.finditer(pattern, text)):
            scope.update(pattern_types)
    for match in re.finditer(CONSTRUCTION_TYPE_SERIES_CONSTRUCTION, text):
        if not is_job_list_item(text, match.start(), match.end()):
            scope.update(name.lower() for name in re.findall(CONSTRUCTION_TYPE_WORD, match[0]))
    scope &= set(construction_types)
    return frozenset(scope) if scope else None


# Work a row leaves out, to the end of its clause: 'BUT NOT FOR HEAVY AND HIGHWAY CONSTRUCTION WORK'
EXCLUDED_WORK = r'(?:' + EXCLUSION + r'|(?<![A-Z])NOT\s+(?:FOR|ON|TO\s+INCLUDE)(?![A-Z]))[^;:()]*'
# A parenthetical on the last item of a semicolon-separated job list, which limits that item: '...; TUGBOAT 100 H.P AND
# OVER (HIGHWAY AND HEAVY ONLY)' at the end of the row
LAST_LIST_ITEM_LIMIT = r';[^;:]*?(\([^()]*\))[\s.)]*$'


def get_named_types(classification):
    """The construction types a row's text names where they scope it, whether the decision has them or not:
    'building' for 'PAINTERS:, BUILDING CONSTRUCTION: BRUSH AND ROLLER (ERIE COUNTY)'. Types named in work the row
    leaves out or as a limit on the last item of a job list don't count, since they don't scope the row."""
    text = re.sub(EXCLUDED_WORK, lambda match: '#' * len(match[0]), classification.upper())
    if (item := re.search(LAST_LIST_ITEM_LIMIT, text)) and ';' in text[:item.start(1)].rsplit(':', 1)[-1]:
        text = text[:item.start(1)] + '#' * len(item[1]) + text[item.end(1):]
    return get_construction_type_scope(text, CONSTRUCTION_TYPES) or frozenset()


def prices_job_for(row, other, counties):
    """Whether a row naming no construction type prices the job another row is a kind of, in every county the other
    row covers: 'PAINTERS: CATTARAUGUS, CHAUTAUQUA & ERIE COUNTIES' for 'PAINTERS:, BUILDING CONSTRUCTION: BRUSH AND
    ROLLER (ERIE COUNTY)', compared as resolve_unscoped_blocks compares a bare job with the kinds under its heading."""
    return (not row.named_types and get_heading_job(other) in get_block_classifications(row, counties) and
            (row.counties is None or other.counties is not None and other.counties <= row.counties))


def drop_other_type_rows(job_wages, construction_types, counties):
    """Drop the rows naming only construction types the decision doesn't have from a rate block (all the blocks of
    its identifier, which the flat layout splits by survey date) that also has rows naming the decision's own types:
    PAIN0004-001 in NY20260008, a heavy and highway decision, prices painters for building construction in Erie County
    and for heavy and highway construction in all three counties, and the building rates aren't the decision's. A row
    naming no type counts as the decision's own only where it prices the job the dropped row is a kind of for the
    dropped row's counties (prices_job_for: NY20260008.2's flat 'PAINTERS: CATTARAUGUS, CHAUTAUQUA & ERIE COUNTIES'),
    since the type may be written where no pattern reads it ('BUILDING' in the middle of NY20260046.2's ENGI0158-003,
    whose untyped row is another group of operators). A block with no such rows keeps them for every type,
    since dropping them could leave the work with no rate."""
    decision_types = set(construction_types)
    blocks = collections.defaultdict(list)
    for job_wage in job_wages:
        blocks[job_wage.rate_identifier].append(job_wage)

    def is_other_type_row(job_wage):
        if not job_wage.named_types or job_wage.named_types & decision_types:
            return False
        siblings = blocks[job_wage.rate_identifier]
        return any(other.named_types & decision_types or prices_job_for(other, job_wage, counties)
                   for other in siblings)

    return [job_wage for job_wage in job_wages if not is_other_type_row(job_wage)]


def get_group_frame(classification):
    """The job a group row prices, ahead of its group label and without construction type words, in letters only:
    'POWEREQUIPMENTOPERATORS' for both 'POWER EQUIPMENT OPERATORS (HEAVY & HIGHWAY): GROUP 7' and 'POWER EQUIPMENT
    OPERATORS: GROUP 3', or None for a row with no group label."""
    head = re.match(r'(.*?)(?<![A-Z])GROUP\s+[A-Z0-9]', classification.upper())
    if head is None:
        return None
    return re.sub(r'[^A-Z]', '', re.sub(r'(?<![A-Z])(?:BUILDING|HEAVY|HIGHWAY|RESIDENTIAL|CONSTRUCTION|AND)(?![A-Z])',
                                        '', head[1]))


def type_untyped_rows(job_wages, construction_types):
    """Give a flat group row naming no construction type the types every other row of its rate block names, when they
    are the same few of the decision's types, at least two rows name them and every row is a group of the same job:
    SAM.gov's conversion of NY20260002 keeps '(HEAVY & HIGHWAY)' on every group of ENGI0158-026 but GROUP 3, whose
    block was headed HEAVY & HIGHWAY before the conversion, and the group would otherwise take the building rates'
    place beside ENGI0158-008. A row of another job or kind of work in the block (NY20260007's oilostatic pipeline
    groups beside building steel erection) keeps every type."""
    decision_types = frozenset(construction_types)
    blocks = collections.defaultdict(list)
    for job_wage in job_wages:
        blocks[job_wage.rate_identifier].append(job_wage)
    for rows in blocks.values():
        untyped = [row for row in rows if row.construction_types is None and not row.named_types]
        typed = [row for row in rows if row.construction_types is not None]
        if not untyped or len(typed) < 2 or len(typed) + len(untyped) != len(rows):
            continue
        types = {row.construction_types for row in typed}
        frames = {get_group_frame(row.job['classification']) for row in rows}
        if len(types) != 1 or len(frames) != 1 or None in frames:
            continue
        block_types = next(iter(types))
        if block_types and block_types < decision_types:
            for row in untyped:
                row.construction_types = block_types


def get_unscoped_text(classification, counties):
    """The classification up to where its county scope starts, in capitals."""
    text = classification.upper()
    positions = [start for _, start, _ in find_county_mentions(text, counties)]
    remaining = re.search(REMAINING_COUNTIES + '|' + ALL_BUT_NAMED_PLACES, text)
    if remaining:
        positions.append(remaining.start())
    unscoped = re.sub(r'[\s(,:;-]+$', '', text[:min(positions)]) if positions else text
    # Rows of one classification for different zones, 'LABORER (DISTRIBUTION WORK) (Zone 1)', 'ZONES 1, 2, & 3 (ZONE 1
    # THE COUNTIES OF' and '... ZONE 5 - REMAINING COUNTIES', are the same classification
    return re.sub(r'[\s(,:;-]*(?<![A-Z])(?:ZONE|AREA)S?\s+["\']?[A-Z0-9]{1,3}(?![A-Z0-9]).*$', '', unscoped)


def get_unscoped_classification(classification, counties):
    """The classification up to where its county scope starts, in letters only, to compare rows by: 'FORMWORKER'
    for both 'FORM WORKER (WASHITA COUNTY)' and 'FORM WORKER (REMAINING COUNTIES)'."""
    # Spacing and punctuation vary between rows of one classification: 'EXCAVATOR (OVER1/2 CU. YD.)'
    return re.sub(r'[^A-Z]', '', get_unscoped_text(classification, counties))


# A row's own group number, which its block's footnotes may define: 'Laborers: (Group 1)', 'GROUP 1 - Common or ...'
GROUP_NUMBER = r'(?<![A-Z])GROUP\s*([0-9]+|[A-Z])(?![A-Z0-9])'


def get_group_definition(classification, notes):
    """The jobs the block's footnotes put in the group a row names, in letters only, or ''."""
    group = re.search(GROUP_NUMBER, classification.upper())
    if not group or not notes:
        return ''
    next_group = r'(?=(?<![A-Z])GROUP\s*[0-9A-Z]{1,2}\s*[:.-]|$)'
    definition = re.search(r'(?<![A-Z])GROUP\s*' + group[1] + r'\s*[:.-]\s*(.*?)' + next_group, notes.upper())
    return re.sub(r'[^A-Z]', '', definition[1]) if definition else ''


def get_block_classifications(job_wage, counties):
    """A row's classification compared across rate blocks, as get_unscoped_classification compares it, and also with
    its words made singular and a word said twice running said once, since union blocks of one job word it as
    'ROOFER' or as 'Roofers:' over 'Roofer'. A row naming a group its block's footnotes define
    ('Laborers: (Group 1)' over 'Group 1: Adzeman, Wrecking Laborer') is compared with the group's jobs as well, since
    blocks of one craft number different jobs alike."""
    classification = job_wage.job['classification']
    words = [re.sub(r'(?<=[A-Z]{2})S$', '', word)
             for word in re.findall(r'[A-Z]+', get_unscoped_text(classification, counties))]
    singular = ''.join(word for i, word in enumerate(words) if not i or word != words[i - 1])
    group = get_group_definition(classification, job_wage.notes)
    return {key + group for key in (get_unscoped_classification(classification, counties), singular) if key}


def get_heading_job(job_wage):
    """The job a row of kinds under a heading is a kind of, compared as get_block_classifications compares it:
    'ROOFER' for 'Roofers: (Composition)' and the flat layout's 'ROOFERS: COMPOSITION (ERIE COUNTY)', or ''."""
    heading = re.match(r'([^:()]+):(?=\s*\S)', job_wage.job['classification'])
    if not heading:
        return ''
    return ''.join(re.sub(r'(?<=[A-Z]{2})S$', '', word) for word in re.findall(r'[A-Z]+', heading[1].upper()))


def get_partial_counties(areas):
    """The counties of a row's areas that name the places it covers rather than the ones it leaves out."""
    return {county for county, area in (areas or {}).items() if not re.match(EXCLUSION, area.upper())}


def resolve_remaining_counties(job_wages, counties):
    """Give rows marked 'remaining counties' the counties that the other rows of the same classification in its
    rate block don't name, or failing that, the other rows of the same craft, or where those between them name every
    county, the craft's rows under the same job heading.

    A survey block has many classifications under one identifier, each split by county in its own way. Union
    blocks of one craft word the same job differently ('PLUMBERS AND PIPEFITTERS', 'PLUMBER/PIPEFITTER'), so
    across blocks the craft (the identifier's first four letters) is what groups them. The heading tells apart a
    craft's jobs where the craft leaves no county over: IN20260006's 'LINE CONSTRUCTION: LINEMAN (REMAINING
    COUNTIES)' is what the other line construction blocks leave, not the electricians'.
    """
    for job_wage in job_wages:
        if not job_wage.remaining_counties:
            continue
        craft = job_wage.rate_identifier[:4]
        siblings = [other for other in job_wages if other.rate_identifier[:4] == craft and
                    other.counties is not None and not other.remaining_counties]
        classification = get_unscoped_classification(job_wage.job['classification'], counties)
        same_classification = [other for other in siblings if other.rate_identifier == job_wage.rate_identifier and
                               get_unscoped_classification(other.job['classification'], counties) == classification]
        heading = get_heading_job(job_wage)
        same_heading = [other for other in siblings if heading and get_heading_job(other) == heading]
        # A row that already holds some counties takes the remainder of those
        scope = set(job_wage.counties if job_wage.counties is not None else counties)
        # A county the other rows cover only some places of, like 'LIVINGSTON (TOWNSHIPS OF BRIGHTON, ...)', has a
        # remainder; one they cover all but some places of, like 'CLINTON COUNTY (EXCEPT THE CITY OF CLINTON)', doesn't
        for others in (same_classification,) if same_classification else (siblings, same_heading):
            named = set().union(*(other.counties - get_partial_counties(other.areas) for other in others))
            if named and named != scope and scope - named:
                job_wage.counties = frozenset(scope - named)
                break


def covers_construction_types(row, other):
    """Whether a row covers every construction type another row does."""
    return row.construction_types is None or (other.construction_types is not None and
                                              other.construction_types <= row.construction_types)


STATEWIDE = r'(?<![A-Z])STATEWIDE(?![A-Z])'


# Counties of rate blocks whose scope SAM.gov left out of one flat modification, by state and rate identifier, then by
# the label that ends the row ('' for any row): taken from the decision's other modifications, which state it. None
# stands for every county.
LOST_BLOCK_SCOPES = {
    # OH20260001.3 drops the STATEWIDE that every other modification has
    ('OH', 'ELEC0071-010'): {'': None},
    # CA20260018.5 drops the area definitions; CA20260018.4 has them, and from .6 on the rows name the counties
    ('CA', 'LABO0270-003'): {'(AREA A)': ('Santa Clara',), '(AREA B)': ('Monterey', 'San Benito', 'Santa Cruz')},
    # CA20260018.5 also drops this block's Area 1 and Area 3 rows. Area 2 is Monterey and San Benito, but its rate stays
    # in the block's other counties, which would otherwise have none.
    ('CA', 'SHEE0104-001'): {'(AREA 2)': ('Alameda', 'Contra Costa', 'Monterey', 'San Benito', 'San Francisco',
                                          'San Mateo', 'Santa Clara', 'Santa Cruz')},
}


def restore_lost_scopes(state, job_wages, counties):
    """Give the rows naming no county in a block of LOST_BLOCK_SCOPES the counties it has there."""
    for row in job_wages:
        if row.counties is not None or row.remaining_counties or row.areas:
            continue
        for label, names in LOST_BLOCK_SCOPES.get((state, row.rate_identifier), {}).items():
            scope = frozenset(counties if names is None else set(names) & set(counties))
            if row.job['classification'].upper().endswith(label) and scope:
                row.counties = scope


def resolve_unscoped_blocks(job_wages, counties):
    """Give the rows of a rate block that names no counties, beside blocks that price the same classification for
    named counties, the remaining counties only: IN20260004's ROOF0119-005 'ROOFER', with no county line, beside
    ROOF0042-005's 'Roofers: Roofer' for Dearborn, Ohio and Ripley and ROOF0106-013's 'ROOFER' for Clark, Floyd,
    Harrison and Switzerland. This holds even where it takes the higher of two rates from a county.

    Only rows of the same craft and classification (get_block_classifications) that cover every construction type
    the row does take counties from it, never the craft's other jobs, and a county another block covers only part of
    ('LIVINGSTON (TOWNSHIPS OF BRIGHTON, ...)', see get_partial_counties) stays. A block that says it is statewide
    (OH20260001's ELEC0071-010 'Statewide' beside ELEC0245-001 for Allen, Hardin, Van Wert and part of Wyandot) covers
    every county, as it says. A block whose label tells its rows
    apart ('ELECTRICIAN (Line Construction)') has a classification of its own."""
    blocks = collections.defaultdict(list)
    for job_wage in job_wages:
        if job_wage.rate_identifier:
            blocks[job_wage.rate_identifier].append(job_wage)
    keys = {id(job_wage): get_block_classifications(job_wage, counties)
            for job_wage in job_wages}
    named_rows = [job_wage for job_wage in job_wages if job_wage.counties is not None]
    for rate_identifier, rows in blocks.items():
        if any(row.counties is not None or row.remaining_counties or row.areas or
               re.search(STATEWIDE, row.job['classification'], re.IGNORECASE) for row in rows):
            continue
        for row in rows:
            # A bare job ('ROOFER') is also the job of the kinds under its heading in another block ('Roofers:' over
            # 'Composition'); a row that is itself a kind under a heading is not
            bare = ':' not in row.job['classification']
            named = set().union(*(other.counties - get_partial_counties(other.areas) for other in named_rows
                                  if other.rate_identifier != rate_identifier and
                                  other.rate_identifier[:4] == rate_identifier[:4] and
                                  (keys[id(other)] | ({get_heading_job(other)} if bare else set())) & keys[id(row)] and
                                  covers_construction_types(other, row)))
            if named and set(counties) - named:
                row.counties = frozenset(set(counties) - named)


# Flat layout


FLAT_RATE_IDENTIFIER_LINE = re.compile(r'^\s*([A-Z]{4}[A-Z0-9-]{4,10})\s+([0-9]{2}/[0-9]{2}/[0-9]{4})\s*$')
# Some rows have a third column of text between the rate and the fringe, such as the county in 'DOUGLAS' or a
# truncated 'Employee...', which is kept as a note
# Thousands separators are matched so a mistyped amount like '1,315.00' can be corrected (see SOURCE_CORRECTIONS)
FLAT_RATE_LINE = re.compile(r'^(.*?)\.*\s*\$\s*([0-9][0-9,]*\.[0-9]+)\s+'
                            r'(?:([A-Za-z][A-Za-z .\']*?)\s{2,})?([0-9][0-9,]*\.[0-9]+)\s*$')
# A blank fringe column means no fringe, as SAM.gov prints one. The dotted leader is required, since footnote
# text can end a line with a dollar amount.
FLAT_RATE_ONLY_LINE = re.compile(r'^(.*?)\.{3,}\s*\$\s*([0-9][0-9,]*\.[0-9]+)()()\s*$')


def clean_flat_text(lines):
    text = ''.join(line if line.endswith(' ') else f'{line} ' for line in lines)
    while html.unescape(text) != text:
        text = html.unescape(text)
    return collapse_whitespace(text)


def find_notes_marker(text):
    """The first notes marker that isn't a note inside a job list, like '... LAWN MOWERS (NOTE: THE OPERATION OF
    SIT-DOWN TYPE ... GROUP 2); GUYWIRING, STAKING, ...', where the list goes on after the note: the note's
    parenthetical, or its first clause if the source never closes it, is followed by a semicolon and more than notes."""
    position = 0
    while match := re.compile(NOTES_MARKER, re.IGNORECASE).search(text, position):
        opening = re.search(r'\(\s*$', text[:match.start()])
        if not opening or not re.match(INLINE_NOTE, text[match.start():], re.IGNORECASE):
            return match
        end = find_closing_parenthesis(text, opening.start())
        if text[end] != ')':
            end = find_list_end(text, match.end())  # The first semicolon outside the note's own parentheses
        rest = re.match(r'\s*;(.*)', text[end + 1 if text[end] == ')' else end:])
        if not rest or not rest[1].strip() or re.match(r'\s*\(?\s*(?:' + NOTES_MARKER + ')', rest[1], re.IGNORECASE):
            return match
        position = len(text) - len(rest[1])
    return None


INLINE_NOTE = r'(?:GENERAL )?NOTES?\s*:'


def get_holiday_condition_start(text, start):
    """Where a sentence qualifying the holidays starts, when it opens the parenthetical that the notes marker at start
    sits in: '(ANY EMPLOYEE WHO WORKS THREE DAYS IN THE WEEK IN WHICH A HOLIDAY FALLS SHALL BE PAID FOR THE HOLIDAY.
    PAID HOLIDAYS: ...)'."""
    opening = get_enclosing_parenthetical(text, start)
    if opening is None:
        return None
    sentence = text[opening[0] + 1:start]
    if '(' in sentence or not re.search(r'(?<![A-Z])HOLIDAYS?(?![A-Z])', sentence, re.IGNORECASE) or \
            not re.search(r'\.\s*$', sentence):
        return None
    return opening[0]


def split_notes(text, counties):
    """Split a flat-layout row into its classification and its footnote text."""
    match = find_notes_marker(text)
    if not match:
        return text, None
    start = match.start()
    label = re.search(NOTES_LABEL, text[:start], re.IGNORECASE)
    if label:
        # 'B)' after an open parenthesis, as in '(ZONE B)', closes it rather than labelling the note
        is_open = text.count('(', 0, label.start()) > text.count(')', 0, label.start())
        if not (label[0].rstrip().endswith(')') and is_open):
            start = label.start()
    condition_start = get_holiday_condition_start(text, start)
    if condition_start is not None:
        start = condition_start
    classification = text[:start].strip()
    notes = text[start:].strip()
    # A county list after the footnote, like '(EL DORADO COUNTY (EAST OF ...); LASSEN COUNTY)', is the row's scope
    scope_start = get_trailing_parenthetical(notes.rstrip(' .'))
    if scope_start:
        scope = notes[scope_start:].rstrip(' .')
        is_note = re.match(r'\(\s*(?:' + NOTES_MARKER + ')', scope, re.IGNORECASE)
        if not is_note and find_county_mentions(scope.upper(), counties):
            classification = f'{classification} {scope}'
            notes = notes[:scope_start].strip()
    # Or with no parentheses, as a sentence of its own, for a row that names no county before its notes: '... IN GROUP
    # 1-A BELOW.   MARIPOSA, MERCED, STANISLAUS, AND TUOLUMNE , COUNTIES' (CA20260018.5's LABO1130-007)
    elif not find_county_mentions(classification.upper(), counties) and (
            scope := get_trailing_county_list(notes, counties)):
        classification = f'{classification} ({scope})'
        notes = notes.rstrip()[:-len(scope)].rstrip()
    return classification, notes


def get_trailing_county_list(notes, counties):
    """A list of the decision's counties ending in COUNTIES that closes the notes as a sentence of its own, with
    nothing in it but county names and list words, or None."""
    notes = notes.rstrip()
    if not re.search(COUNTY_WORD + r'\s*\.?$', notes):
        return None
    for boundary in reversed(list(re.finditer(r'\.\s+(?=[A-Z])', notes))):
        scope = notes[boundary.end():]
        if not re.fullmatch(r"[A-Z .,&']+", scope):
            return None
        mentions = find_county_mentions(scope.upper(), counties)
        rest = scope.upper()
        for _, start, end in sorted(mentions, key=lambda m: -m[1]):
            rest = rest[:start] + rest[end:]
        if mentions and re.fullmatch(r'(?:[\s,.&]|(?<![A-Z])AND(?![A-Z]))*' + COUNTY_WORD + r'[\s.]*', rest):
            return scope
    return None


def get_trailing_parenthetical(text):
    """Where the parenthetical ending the text starts, allowing nested parentheses, or None if it doesn't end in one."""
    if not text.endswith(')'):
        return None
    depth = 0
    for position in range(len(text) - 1, -1, -1):
        if text[position] == ')':
            depth += 1
        elif text[position] == '(':
            depth -= 1
            if depth == 0:
                return position
    return None


def get_flat_row_job_wages(state, counties, construction_types, rate_identifier, survey_date, text, rate, fringe,
                           fringe_note=None):
    classification, notes = split_notes(text, counties)
    if fringe_note:
        notes = f'{notes} {fringe_note}' if notes else fringe_note
    classification = re.sub(r'[\s.:;,]+$', '', classification)
    wage = {'rate': rate, 'fringe': {'fixed': fringe}}
    if states_daily_rates(text):
        wage['unit'] = 'day'
    holidays = get_holidays(notes) if notes else None
    if holidays:
        wage['fringe']['holidays'] = holidays
    percentage = get_vacation_percentage(notes) if notes else None
    if percentage:
        wage['fringe']['percentage'] = percentage
    vacation = get_vacation_tiers(text)
    if vacation:
        wage['fringe']['vacation'] = vacation
    addition = get_fringe_addition(notes) if notes else None
    if addition:
        wage['fringe']['fixed'] = str(decimal.Decimal(fringe) + decimal.Decimal(addition))
    periodic = get_periodic_fringes(notes) if notes else None
    if periodic:
        wage['fringe']['periodic'] = periodic
    scope_text = drop_block_county_list(classification, counties)
    row_counties, remaining_counties = get_county_scope(scope_text, counties)
    if row_counties is None and re.search(ALL_BUT_NAMED_PLACES, classification.upper()):
        remaining_counties = True
    row_counties = drop_craft_limited_counties(scope_text, counties, row_counties)
    if (row_counties is None and not remaining_counties and
            names_only_other_counties(classification, counties, STATE_COUNTIES.get(state, ()))):
        return []
    # Different types for different counties ('BROOME (BUILDING, HEAVY, AND HIGHWAY) AND CHENANGO (HEAVY AND
    # HIGHWAY)') are more than one set of types can hold, so the row keeps every type. One county's types ('BROOME
    # COUNTY (BUILDING)') are the row's.
    by_county = get_county_construction_types(classification.upper(), counties)
    row_types = (None if len(set(by_county.values())) > 1 else
                 get_construction_type_scope(classification, construction_types))
    job_wage = JobWage(rate_identifier, survey_date, {'classification': classification}, wage, notes, row_counties,
                       row_types, remaining_counties,
                       get_county_areas(scope_text, counties, row_counties),
                       inclusions=get_county_inclusions(classification, counties, row_counties),
                       named_types=frozenset() if by_county else get_named_types(classification))
    return [job_wage]


def drop_block_county_list(classification, counties):
    """The classification without its block's county list, which SAM.gov appends in parentheses to a row that names its
    own counties: MI20260001's 'IRONWORKER - ... ERECTOR: ALLEGAN, ANTRIM, ... AND WEXFORD COUNTIES: (ALCONA, ALPENA,
    ... LIVINGSTON, MACOM'. The row's own list is its scope."""
    text = classification.upper()
    for opening in find_top_parentheses(text):
        inside = text[opening + 1:find_closing_parenthesis(text, opening) + 1]
        own = [mention for mention in find_county_mentions(text[:opening], counties)
               if get_enclosing_parenthetical(text, mention[1]) is None]
        listed = find_county_mentions(inside, counties)
        if len({m[0] for m in own}) < 2 or len(listed) < 3:
            continue
        rest = re.sub(r'(?<![A-Z])(?:AND|' + COUNTY_WORD + r')(?![A-Z])|[^A-Z]', ' ',
                      ''.join(inside[end:start] for end, start in zip(
                          [0] + [m[2] for m in listed], [m[1] for m in listed] + [len(inside)], strict=True)))
        if not rest.strip():
            return classification[:opening].rstrip()
    return classification


def find_top_parentheses(text):
    """Where each parenthetical that isn't inside another one starts."""
    position = text.find('(')
    while position >= 0:
        yield position
        position = text.find('(', find_closing_parenthesis(text, position) + 1)


# A county a scope gives to one craft only, or to every craft but one: 'Linn County Carpenters only' in Zone 1 and 'Linn
# County for all Crafts except Carpenters' in Zone 2
CRAFT_LIMIT = (r"\s+COUNTY\s+(?:FOR\s+ALL\s+CRAFTS\s+EXCEPT\s+(?P<excepted>[A-Z]+?)S?(?![A-Z])|"
               r"(?:FOR\s+)?(?P<only>[A-Z]+?)S?\s+ONLY(?![A-Z]))")


def drop_craft_limited_counties(classification, counties, included):
    """Take a county out of a row's scope when every mention of it is for crafts other than the row's."""
    text = classification.upper()
    if not included or not re.search(CRAFT_LIMIT, text):
        return included
    mentions = find_county_mentions(text, counties)
    job = text[:mentions[0][1]]
    covered = set()
    for county, _, end in mentions:
        limit = re.match(CRAFT_LIMIT, text[end:])
        if not limit or (limit['only'] in job if limit['only'] else limit['excepted'] not in job):
            covered.add(county)
    return frozenset(included & covered) or included


def split_place_list(text):
    """The items of a place list, as written, split at the commas, slashes, ampersands and ANDs outside parentheses."""
    items, depth, start = [], 0, 0
    for separator in re.finditer(r'[()]|[,;/&]|(?<![A-Z])AND(?![A-Z])', text, re.IGNORECASE):
        if separator[0] in '()':
            depth += 1 if separator[0] == '(' else -1
        elif depth == 0:
            items.append(text[start:separator.start()])
            start = separator.end()
    items.append(text[start:])
    return [item.strip(' .:') for item in items if item.strip(' .:')]


@functools.lru_cache(maxsize=4096)
def find_place_counties(state, name, is_township, is_labeled):
    """The Census names of the counties a place lies in, or none when the state has no such place. A name is a city's
    unless the list says towns or townships, or no city has it. In a list that says what its places are, one letter off
    a single place's name is a misspelling of it ('MIDDLETON' for Middletown)."""
    tables = [CITY_COUNTIES.get(state, {}), TOWNSHIP_COUNTIES.get(state, {})]
    if is_township:
        tables.reverse()
    for table in tables:
        if name in table:
            return table[name]
    if is_labeled and len(name) >= 6:
        close = {place for table in tables for place in table
                 if abs(len(place) - len(name)) <= 1 and edit_distance(name, place) == 1}
        if len(close) == 1:
            return next(table[place] for place in close for table in tables if place in table)
    return ()


def get_place_areas(state, items, counties, is_labeled):
    """The decision counties a list of places lies in, each with the items in it, or None when a place can't be put in
    a county. Places outside the decision are left out. A township name that several counties use goes to those the
    rest of the list is in, or else to each of them."""
    by_letters = {county_letters(county): county for county in counties}
    found, is_township = [], False
    for item in items:
        if re.search(r'\([^()]*,[^()]*(?:\(|$)', item):
            return None  # Text dropped inside parentheses: 'BURLINGTON (INCLUDING WEST CLINTON, FORT MADISON, ... ('
        lead = re.match(PLACE_LIST_LEAD, item, re.IGNORECASE)
        if lead:
            is_township = re.match(r'(?:THE\s+)?(?:TOWN|TWP|TWN)', lead[0], re.IGNORECASE) is not None
            item = item[lead.end():]
        name = collapse_whitespace(re.sub(r'\(.*', '', item)).upper()
        places = find_place_counties(state, name, is_township, is_labeled)
        if not places:
            return None
        found.append((item, {by_letters[key] for key in map(county_letters, places) if key in by_letters}))
    settled = set().union(*(places for _, places in found if len(places) == 1))
    areas = collections.defaultdict(list)
    for item, places in found:
        for county in sorted(places & settled if is_township and places & settled else places):
            areas[county].append(item)
    return areas


# A city as an item of a county list: 'Muscatine County (except the City of Muscatine), the City of Council Bluffs, Lee
# County and Des Moines County'
LISTED_CITY = r"(?<=,)\s*(THE\s+CITY\s+OF\s+([A-Z][A-Z. ']*?))\s*(?=,|\)|\s+AND(?![A-Z]))"


def add_listed_cities(state, job_wage, counties):
    """Add the counties of the cities listed among a row's counties, with the city as the county's area."""
    for listed, name in re.findall(LISTED_CITY, job_wage.job['classification'], re.IGNORECASE):
        for county in get_place_areas(state, [name], counties, True) or ():
            if county not in job_wage.counties:
                job_wage.counties |= {county}
                job_wage.areas = {**(job_wage.areas or {}), county: collapse_whitespace(listed)}


def set_place_scopes(state, job_wages, counties):
    """Give a row scoped by a list of places and no county ('(TOWNSHIPS OF CANAJOHARIE AND MINDEN)', '(COUNCIL
    BLUFFS)') the counties the places are in, with the places as each one's area.

    A list that doesn't say what its places are can be job text ('POWER EQUIPMENT OPERATOR: (CRANE)' in Crane County),
    so it counts only where it has three places or more, or where another row of the block gives the same job a county
    scope in the same spot. Such a list can also be taken for a county's name: Keokuk the city is not in Keokuk
    County."""
    for job_wage in job_wages:
        if job_wage.counties is not None:
            add_listed_cities(state, job_wage, counties)

    def get_lead_key(job_wage, opening):
        return job_wage.rate_identifier, re.sub(r'[^A-Z]', '', job_wage.job['classification'][:opening].upper())

    openings = [(job_wage, opening) for job_wage in job_wages
                for opening in find_top_parentheses(job_wage.job['classification'])]
    scoped_jobs = {get_lead_key(job_wage, opening) for job_wage, opening in openings
                   if job_wage.counties is not None or job_wage.remaining_counties}
    for job_wage, opening in openings:
        text = job_wage.job['classification']
        if job_wage.areas or job_wage.remaining_counties:
            continue
        inside = text[opening + 1:find_closing_parenthesis(text, opening) + 1]
        inside = inside.removesuffix(')') if inside.count(')') > inside.count('(') else inside
        items = split_place_list(inside)
        is_labeled = re.match(r'\s*' + PLACE_LIST_LEAD, inside, re.IGNORECASE) is not None
        # Only a list of places that a county's name was read from can be put in place of the row's counties
        names = {re.sub(r'\s*\(.*', '', item).upper() for item in items}
        if job_wage.counties is not None and (is_labeled or re.search(COUNTY_WORD, text.upper()) or
                                              not {county.upper() for county in job_wage.counties} < names):
            continue
        if not items or not is_labeled and len(items) < 3 and get_lead_key(job_wage, opening) not in scoped_jobs:
            continue
        if is_labeled and len(counties) == 1:
            # Nothing turns on an unknown place when there is one county for the rest to be in
            areas = {county: items for item in items for county in get_place_areas(state, [item], counties, True) or ()}
        else:
            areas = get_place_areas(state, items, counties, is_labeled)
        if areas:
            job_wage.counties = frozenset(areas)
            whole = collapse_whitespace(inside).rstrip(' .:')
            job_wage.areas = {county: whole if len(areas) == 1 else collapse_whitespace(', '.join(places))
                              for county, places in areas.items()}


def normalize_rate_identifier(rate_identifier):
    # The flat layout writes union average identifiers without their hyphens: UAVGNY0002 for UAVG-NY-0002, and
    # SUUAVGAZ0006 for SUUAVG-AZ-0006, a survey from a union average
    return re.sub(r'^((?:SU)?UAVG)([A-Z]{2})([0-9]{4})$', r'\1-\2-\3', rate_identifier)


def get_flat_job_wages(state, document):
    counties = get_counties(state, document)
    construction_types = get_construction_types(document)
    body = document.split('=' * 64)[0]
    job_wages = []
    num_rows = 0
    rate_identifier = None
    text_lines = []
    block = None  # (index of the block's first row, line of its identifier, line of its last rate)
    line_number = 1
    for line, raw_line in zip(body.splitlines(), body.splitlines(keepends=True), strict=True):
        identifier_match = FLAT_RATE_IDENTIFIER_LINE.match(line)
        rate_match = FLAT_RATE_LINE.match(line) or FLAT_RATE_ONLY_LINE.match(line)
        if (identifier_match or line.startswith('-' * 20)) and block:
            set_source_lines(job_wages[block[0]:], block[1], block[2])
            block = None
        if identifier_match:
            rate_identifier = normalize_rate_identifier(identifier_match[1])
            survey_date = to_iso_date(identifier_match[2])
            text_lines = []
            block = (len(job_wages), line_number, line_number)
        elif line.startswith('-' * 20):
            if text_lines:
                raise ValueError(f'Text without a rate at the end of {rate_identifier}: {text_lines[0]}')
            rate_identifier = None
        elif rate_match and rate_identifier is None:
            raise ValueError(f'Rate outside of a rate block: {line}')
        elif rate_match:
            text = clean_flat_text(text_lines + [rate_match[1]])
            rate, rate_note = correct_source_typo(state, rate_identifier, 'rate', rate_match[2])
            fringe, fringe_note = correct_source_typo(state, rate_identifier, 'fringe', rate_match[4] or '0.00')
            if ',' in rate + fringe:
                raise ValueError(f'Unrecognized rate: {line}')
            fringe_note = ' '.join(note for note in (rate_match[3], rate_note, fringe_note) if note) or None
            job_wages.extend(get_flat_row_job_wages(state, counties, construction_types, rate_identifier, survey_date,
                                                    text, rate, fringe, fringe_note))
            num_rows += 1
            text_lines = []
            block = (block[0], block[1], line_number)
        elif re.search(r'\.{3,}\s*\$', line):
            raise ValueError(f'Unrecognized rate: {line}')
        elif rate_identifier is not None and line.strip() and not re.fullmatch(r'\s*Rates\s+Fringes\s*', line):
            text_lines.append(line)
        line_number += raw_line.count('\n')
    if block:
        set_source_lines(job_wages[block[0]:], block[1], block[2])
    if not num_rows:
        raise ValueError('No rates found')
    if not job_wages:
        raise ValueError(f'Every one of the {num_rows} rates names only counties outside the decision')
    job_wages = drop_other_state_rows(job_wages, document)
    job_wages = drop_other_type_rows(job_wages, construction_types, counties)
    type_untyped_rows(job_wages, construction_types)
    set_place_scopes(state, job_wages, counties)
    resolve_remaining_counties(job_wages, counties)
    restore_lost_scopes(state, job_wages, counties)
    resolve_unscoped_blocks(job_wages, counties)
    job_wages = add_zone_rows(state, add_area_premium_rows(state, job_wages, counties), counties)
    add_footer_notes(job_wages, body)
    return job_wages


# A row sending the reader to the text after the last rate block: 'Laborers: Group 1 (See Group Description in Footer)',
# '(SEE FOOTER FOR PEO CLASS DESCRIPTIONS)', 'SEE LABORERS: LABORER I IN FOOTER', but not 'FOOTERS/FOUNDATIONS'
FOOTER_REFERENCE = re.compile(r'(?<![A-Z])(?:SEE|IN)(?![A-Z])[^.;]{0,60}?(?<![A-Z])FOOTER(?![A-Z])', re.IGNORECASE)


def get_flat_footer(body):
    """The text between the last rate block and the WELDERS paragraph, where some documents define the groups their
    rows name, collapsed to one paragraph, or None."""
    blocks_end = [m.end() for m in re.finditer(r'^-{64}[ \t]*$', body, re.MULTILINE)]
    if not blocks_end:
        return None
    footer = body[blocks_end[-1]:]
    footer = footer[:footer.find('WELDERS - ')] if 'WELDERS - ' in footer else footer
    footer = collapse_whitespace(re.sub(r'^\s*-{20,}\s*$', ' ', footer, flags=re.MULTILINE))
    return footer or None


def add_footer_notes(job_wages, body):
    """Give every row that refers to the footer the footer's text in its notes. The group headings in it vary too much
    to split it by group, and every such reference has a footer to go with it."""
    footer = None
    for job_wage in job_wages:
        if FOOTER_REFERENCE.search(job_wage.job['classification']):
            footer = footer or get_flat_footer(body)
            if footer:
                job_wage.notes = add_note(job_wage.notes, footer)


# A row that prints one area's rate and prices the other by a premium in prose (California's operating engineers:
# '"AREA 2" RECEIVES AN ADDITIONAL $2.00 PER HOUR ABOVE AREA 1 RATES'), followed by the area descriptions
AREA_PREMIUM = re.compile(r'"?AREA 2"?:?\s+RECEIVES\s+AN?D?\s+ADDITIONAL\s+\$\s*(\d+\.\d\d)\s+PER\s+HOUR\s+ABOVE\s+'
                          r'"?AREA 1"?(?:\s+RATES)?', re.IGNORECASE)
AREA_MARKER = re.compile(r'(?<![A-Z])AREA\s+([12])(?![0-9])', re.IGNORECASE)
AREA_ONE = re.compile(r'(?<![A-Z])AREA\s+1(?![0-9])', re.IGNORECASE)
AREAS_SPLIT_SENTENCE = re.compile(r'THE\s+REMAINING\s+COUNTIES\s+ARE\s+SPLIT\s+BETWEEN\s+AREA\s+1\s+AND\s+AREA\s+2'
                                  r'(?:\s+AS\s+NOTED)?\s*:?', re.IGNORECASE)


def clean_area_part(text):
    """The part of a county an area description gives, as written: 'COUNTY-EXTREME SOUTHWEST CORNER, ' and
    '(EXCEPT EASTERN PART), ' give the part, 'COUNTIES. ' gives '' (the whole county)."""
    text = re.sub(r'^[\s,;:.()\-]*(?:COUNT(?:Y|IES)(?![A-Z]))?[\s,;:.(\-]*(?:(?:AND|&)(?![A-Z]))?', '', text,
                  flags=re.IGNORECASE)
    text = re.split(r'[;,)]|\.(?:\s|$)', text, maxsplit=1)[0]
    return re.sub(r'[\s.:]+$', '', collapse_whitespace(text))


def get_area_descriptions(text, counties):
    """{county: {area: part}} from the area descriptions after an area premium sentence, with '' for a whole county.

    Reads lists headed by an area ('AREA 1: ALAMEDA, CALAVERAS (EXCEPT EASTERN PART), ...'), counties given their
    parts inline ('ALPINE - AREA 1, NORTHERNMOST PART; AREA 2, REMAINDER', 'ELDORADO Area 1: North Central Area 2:'),
    where text ahead of the first inline area belongs to the area of the list it stands in, and skips counties named
    as a border ('THE BORDER WITH SHASTA COUNTY').
    """
    # Parts are kept as written, and found in the text in capitals, which is as long
    text = AREAS_SPLIT_SENTENCE.sub(lambda m: ';' + ' ' * (len(m[0]) - 1), text)
    mentions = []
    for county, start, end in find_county_mentions(text.upper(), counties):
        clause = re.split(r'[;.]', text[mentions[-1][2] if mentions else 0:start])[-1]
        if not re.search(r'(?<![A-Z])BORDER(?![A-Z])', clause, flags=re.IGNORECASE):
            mentions.append((county, start, end))
    if not mentions:
        return {}
    descriptions = collections.defaultdict(dict)
    markers = list(AREA_MARKER.finditer(text, 0, mentions[0][1]))
    context = int(markers[-1][1]) if markers else 1
    for index, (county, _, end) in enumerate(mentions):
        segment = text[end:mentions[index + 1][1] if index + 1 < len(mentions) else len(text)]
        markers = list(AREA_MARKER.finditer(segment))
        # An area right before the next county heads the list that follows
        next_context = context
        if markers and index + 1 < len(mentions) and not re.sub(r'[\s,:\-]', '', segment[markers[-1].end():]):
            next_context = int(markers[-1][1])
            segment = segment[:markers[-1].start()]
            markers = markers[:-1]
        lead = clean_area_part(segment[:markers[0].start()] if markers else segment)
        if lead or not markers:
            descriptions[county][context] = lead
        for marker, following in itertools.zip_longest(markers, markers[1:]):
            descriptions[county][int(marker[1])] = clean_area_part(
                segment[marker.end():following.start() if following else len(segment)])
        context = next_context
    return dict(descriptions)


def add_area_premium_rows(state, job_wages, counties):
    """Give the second area of a row that prices it by a premium in prose its own records.

    SAM.gov prints the premium sentence and the area descriptions on every row they apply to, and not on the work
    they exempt ('These areas do not apply to Piledrivers and Steel Erectors'). Counties the descriptions put wholly
    in Area 1 keep the printed rate. A county split between the areas keeps the printed row with its Area 1 part as
    the area, and gets a copy at the printed rate plus the premium, AREA 1 changed to AREA 2, with its Area 2 part; a
    part SAM.gov cut off ('Area 2:' with nothing after it) is 'Area 2 portion'. A county named in neither area gets
    the copy too, as a missing rate is worse than an extra record, and one wholly in Area 2 gets only the copy.
    """
    result = []
    for job_wage in job_wages:
        classification = job_wage.job['classification']
        row_text = f'{classification} {job_wage.notes or ""}'
        premiums = list(AREA_PREMIUM.finditer(row_text))
        if not premiums:
            result.append(job_wage)
            continue
        # The descriptions can name counties outside the decision, which end the part of the county before them
        descriptions = get_area_descriptions(row_text[premiums[-1].end():],
                                             sorted({*counties, *STATE_COUNTIES.get(state, ())}))
        printed_areas, premium_areas = {}, {}
        for county in sorted(job_wage.counties if job_wage.counties is not None else counties):
            parts = descriptions.get(county, {})
            if parts.get(1) == '' and 2 not in parts:
                printed_areas[county] = None
            elif parts.get(2) == '' and 1 not in parts:
                premium_areas[county] = None
            elif parts:
                printed_areas[county] = parts.get(1) or 'Area 1 portion'
                premium_areas[county] = parts.get(2) or 'Area 2 portion'
            else:
                printed_areas[county] = premium_areas[county] = None
        premium_rate = str(decimal.Decimal(job_wage.wage['rate']) + decimal.Decimal(premiums[-1][1]))
        premium_classification = (AREA_ONE.sub('AREA 2', classification, count=1) if AREA_ONE.search(classification)
                                  else f'{classification} (AREA 2)')
        for areas, rate, area_classification in ((printed_areas, job_wage.wage['rate'], classification),
                                                 (premium_areas, premium_rate, premium_classification)):
            if areas:
                row = copy.deepcopy(job_wage)
                row.counties = frozenset(areas)
                row.areas = {**(job_wage.areas or {}), **{c: a for c, a in areas.items() if a}} or None
                row.wage['rate'] = rate
                row.job['classification'] = area_classification
                result.append(row)
    return result


# Zone pay measured in straight-line miles from named base points: a row prices its lowest zone and gives the others
# as premiums ('ZONE B: 61-75 MILES- BASE RATE PLUS $2.00 PER HOUR'), or a block prints a row for each zone
# ('IRONWORKER, REINFORCING ZONE 2 - (ADD $0.40 PER HOUR TO BASE RATE) 10 TO 50 MILE RADIUS OF UNION HALL, ...').
# A zone marker after TO, OVER or ABOVE names the zone a premium is added to, not one being defined, and one after
# RECEIVE ends a definition rather than starting one.
ZONE_MARKER = re.compile(r'(?<![A-Z])(?<!TO )(?<!OVER )(?<!ABOVE )(?<!RECEIVE )ZONE\s+([0-9]{1,2}|[A-F])(?![A-Z0-9])',
                         re.IGNORECASE)
ZONE_WORD = re.compile(r'(?<![A-Z])ZONE(?![A-Z])', re.IGNORECASE)
ZONE_HEADING = re.compile(r'ZONE\s+(?:PAY|DIFFERENTIALS?|DEFINITIONS?|CENTERS?)|BASE\s*POINTS?', re.IGNORECASE)
# A heading that ends a zone's definition; a base point named without a colon is the place it is measured from
ZONE_TAIL_STOP = re.compile(r'ZONE\s+(?:PAY|DIFFERENTIALS?|DEFINITIONS?|CENTERS?)|BASE\s*POINTS?\s*:|'
                            r'\b[A-Z]+\s+CLASSIFICATIONS?\b|\bGROUP\s+\d', re.IGNORECASE)
# Measures that straight-line distance from a base point can't settle: road miles (and a misspelling of them), the
# distance to the worker's home, zones ending in the pay they receive, and pay by the day
UNMEASURED_ZONES = re.compile(r'R(?:OA|AO)D\s+MILES|RESIDENCE|SHORTEST\s+PRACTICAL|(?<!NOT )MILES\s+DRIVEN|'
                              r'RECEIVE\s+ZONE|\$\s*[\d.,]+\s*/?\s*(?:PER\s+)?DAY(?![A-Z])', re.IGNORECASE)
ZONE_NUMBER = r'(\d+(?:\.\d+)?)'
ZONE_MILES = r'\s*\)?\s*(?:RADIUS\s+|AIR\s+)?MILES?'
ZONE_RANGES = (
    (re.compile(rf'MORE\s+THAN\s+{ZONE_NUMBER}(?:{ZONE_MILES})?\s+(?:BUT|AND)\s+LESS\s+THAN\s+{ZONE_NUMBER}{ZONE_MILES}',
                re.IGNORECASE), 2),
    (re.compile(rf'{ZONE_NUMBER}\s*(?:-|TO)\s*{ZONE_NUMBER}{ZONE_MILES}', re.IGNORECASE), 2),
    (re.compile(rf'(?:OVER|MORE\s+THAN|BEYOND|>)\s*{ZONE_NUMBER}{ZONE_MILES}', re.IGNORECASE), 1),
    (re.compile(rf'{ZONE_NUMBER}{ZONE_MILES}\s*(?:RADIUS\s*)?(?:&|AND)\s*(?:OVER|MORE|BEYOND)', re.IGNORECASE), 1),
    (re.compile(rf'{ZONE_NUMBER}{ZONE_MILES}\s+RADIUS\b.*?OUTER\s+LIMITS', re.IGNORECASE), 1),
    (re.compile(rf'(?:WITHIN|UP\s+TO|LESS\s+THAN)\s+(?:AN?\s+)?(?:[A-Z-]+\s+\(\s*)?{ZONE_NUMBER}{ZONE_MILES}',
                re.IGNORECASE), 0),
)
# A list of counties in a row's zone text, some of them named like a base point ('CHELAN, ... AND YAKIMA COUNTIES')
ZONE_COUNTY_LIST = re.compile(r"(?:(?<![A-Z.'])[A-Z][A-Z.' ]*(?:\([^()]*\)\s*)?,\s*)+(?:(?:AND|&)\s+)?"
                              r"[A-Z][A-Z.' ]*(?:\([^()]*\)\s*)?\s*COUNTIES")
ZONE_PERCENT = re.compile(r'ADD\s+(\d+(?:\.\d+)?)\s*%', re.IGNORECASE)
ZONE_AMOUNT = re.compile(r'\$\s*(\d*\.\d+|\d+)')
ZONE_FREE = re.compile(r'(?<![A-Z])FREE(?![A-Z])|BASE\s+RATE(?!\s+PLUS)|PUBLISHED\s+RATE|'
                       r'NO\s+(?:BASE\s+RATE\s+INCREASE|ZONE\s+PAY)', re.IGNORECASE)
# How far a county's distances may be off and still be read as reaching a zone: the base point stands for a city
# hall, post office or courthouse, and the county outlines are drawn at 1:500,000
ZONE_TOLERANCE_MILES = 2


@dataclasses.dataclass
class ZoneBand:
    label: str
    low: float | None = None
    high: float | None = None  # None: no upper limit
    premium: tuple | None = None  # ('$', amount) or ('%', percentage)
    text: str = ''


def read_zone_range(text):
    """(low, high, end of the match) of the first range of miles in the text, high None for no upper limit."""
    for pattern, kind in ZONE_RANGES:
        if match := pattern.search(text):
            numbers = [float(number) for number in match.groups()]
            low, high = (numbers[0], numbers[1]) if kind == 2 else (numbers[0], None) if kind == 1 else (0, numbers[0])
            return low, high, match.end()
    return None


def read_zone_premium(text):
    """(premium, end of the match) of the first premium in the text: ('%', percentage) or ('$', amount)."""
    for pattern, kind in ((ZONE_PERCENT, '%'), (ZONE_AMOUNT, '$'), (ZONE_FREE, None)):
        if match := pattern.search(text):
            return (kind, decimal.Decimal(match[1])) if kind else ('$', decimal.Decimal(0)), match.end()
    return None


def get_zone_band_text(marker, segment, ends):
    """A zone's definition as written: its marker and text through its range and premium, with the place the range
    is measured from or the unit of the premium that follows them, not the notes that run on after it."""
    end = max(ends)
    tail = re.match(r'\s*(?:/\s*|PER\s+)HOUR(?:\s+(?:OVER|ABOVE)\s+ZONE\s+\w+)?|'
                    r'\s*(?:RADIUS\s+)?(?:FROM|OF|IN)\s[^$:;*\[\]]*', segment[end:], flags=re.IGNORECASE)
    tail_end = end + (tail.end() if tail else 0)
    # A heading after the place ('... FROM THE RESPECTIVE CITY HALL ZONE DIFFERENTIAL (ADD TO ZONE 1 RATES)', '...
    # CITY HALL LABORERS CLASSIFICATIONS GROUP 3') starts the notes
    stop = ZONE_TAIL_STOP.search(segment, end, tail_end)
    text = collapse_whitespace(marker + segment[:stop.start() if stop else tail_end])
    return re.sub(r'[\s(:;,.*\-]+$', '', text)


@functools.cache
def get_base_point_pattern():
    names = sorted(BASE_POINT_NAMES, key=len, reverse=True)
    return re.compile(r'(?<![A-Z])(' + '|'.join(re.escape(name) for name in names) + r')(?![A-Z])(?!\s+COUNT)')


def find_base_points(text):
    """The base points named in a row's zone text, other than as a county or in a list of counties."""
    text = ZONE_COUNTY_LIST.sub(' ', text.upper())
    return frozenset(BASE_POINT_NAMES[match[1]] for match in get_base_point_pattern().finditer(text))


def read_zones(text):
    """(label, bands, base points) from a row's zone text, or None when there is none it can measure.

    The label is a zone named ahead of any zone definition or heading ('LABORER: ZONE 1: GROUP 3', '(ZONE A) ZONE
    PAY:'). Bands are by zone, each with the range and premium read from the text after its markers, up to the next
    marker or the end of a sentence; a zone can be given its premium and its range in different places ('ZONE 2 -
    $1.00 ... ZONE 2 - MORE THAN 25 BUT LESS THAN 45 RADIUS MILES').
    """
    start = ZONE_WORD.search(text)
    if not start:
        return None
    zone_text = text[start.start():]
    if UNMEASURED_ZONES.search(zone_text):
        return None
    markers = list(ZONE_MARKER.finditer(zone_text))
    if not markers:
        return None
    label, bands = None, {}
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(zone_text)
        segment = re.split(r'\.\s', zone_text[marker.end():end], maxsplit=1)[0]
        zone = marker[1].upper()
        zone_range = read_zone_range(segment)
        if (index == 0 and zone_range is None and not ZONE_HEADING.search(zone_text, 0, marker.start())):
            label = zone
            continue
        band = bands.setdefault(zone, ZoneBand(zone))
        premium = read_zone_premium(segment)
        if zone_range and band.low is None:
            band.low, band.high = zone_range[:2]
            band.text = get_zone_band_text(marker[0], segment, [zone_range[2]] + ([premium[1]] if premium else []))
        if band.premium is None and premium:
            band.premium = premium[0]
    return label, bands, find_base_points(zone_text)


def get_defined_bands(reading):
    """The zones a row's zone text gives a range of miles."""
    return [band for band in reading[1].values() if band.low is not None] if reading else []


def complete_zone_bands(bands, priced=True):
    """The bands in order of distance, with the zone short of the first one when the text starts past 0 miles ('ZONE
    1: 31-50 MILES $1.50/HOUR'), and the lowest zone free when no premium is given for it; None when a zone has no
    range or, for zones priced by premium, a zone past the first has no premium."""
    if not bands or any(band.low is None for band in bands.values()):
        return None
    ordered = sorted(bands.values(), key=lambda band: band.low)
    if ordered[0].low > 0:
        first = ordered[0].label
        label = (chr(ord(first) - 1) if first.isalpha() and first > 'A'
                 else str(int(first) - 1) if first.isdigit() and int(first) > 1 else None)
        name = f'ZONE {label}' if label else 'FREE ZONE'
        ordered.insert(0, ZoneBand(label or '', 0.0, ordered[0].low, ('$', decimal.Decimal(0)),
                                   f'{name}: within {ordered[0].low:g} miles'))
    if ordered[0].premium is None:
        ordered[0] = dataclasses.replace(ordered[0], premium=('$', decimal.Decimal(0)))
    if priced and any(band.premium is None for band in ordered):
        return None
    return ordered


@functools.cache
def get_census_county_names(state):
    names = {}
    for point in COUNTY_DISTANCES.values():
        for name in point.get(state, ()):
            names[county_letters(name)] = name
    return names


def county_letters(name):
    name = re.sub(r'^SAINTE?\b', 'ST', name.upper())
    return re.sub(r'[^A-Z]', '', name)


def get_zone_distances(state, county, points):
    """The nearest and the farthest distance from the county to its nearest base point, or None when the county isn't
    in the table. A state with no county within 150 miles of a point is that far from it. The farthest distance from a
    list of points FARTHEST_DISTANCES doesn't have is the smallest of the single points', which is no less than it."""
    name = get_census_county_names(state).get(county_letters(county))
    if name is None:
        return None
    nearest, farthest = math.inf, math.inf
    for point in points:
        by_state = COUNTY_DISTANCES[point].get(state)
        point_nearest, point_farthest = by_state[name] if by_state else (150.0, math.inf)
        nearest, farthest = min(nearest, point_nearest), min(farthest, point_farthest)
    farthest = FARTHEST_DISTANCES.get(frozenset(points), {}).get(state, {}).get(name, farthest)
    return nearest, farthest


def reaches_zone(distances, band):
    nearest, farthest = distances
    high = math.inf if band.high is None else band.high
    return nearest - ZONE_TOLERANCE_MILES <= high and farthest + ZONE_TOLERANCE_MILES >= band.low


def is_within_zone(distances, band):
    nearest, farthest = distances
    high = math.inf if band.high is None else band.high
    return nearest + ZONE_TOLERANCE_MILES >= band.low and farthest - ZONE_TOLERANCE_MILES <= high


def add_zone_premium(rate, premium):
    kind, value = premium
    amount = decimal.Decimal(rate)
    if kind == '%':
        return str((amount * (1 + value / 100)).quantize(decimal.Decimal('0.01'), rounding=decimal.ROUND_HALF_UP))
    return str(amount + value)


def get_zone_row(job_wage, counties, areas, rate=None, suffix='', label=None):
    """A copy of the row for some of its counties, with their zone areas after any area they had, and, for a zone
    priced by a premium, its rate and the zone in place of the row's own zone label (or after the classification)."""
    row = copy.deepcopy(job_wage)
    row.counties = frozenset(counties)
    merged = dict(job_wage.areas or {})
    for county, area in areas.items():
        merged[county] = f'{merged[county]}, {area}' if merged.get(county) else area
    row.areas = {county: area for county, area in merged.items() if county in row.counties} or None
    if rate is not None:
        row.wage['rate'] = rate
        classification = row.job['classification']
        row.job['classification'] = (classification.replace(label, suffix, 1) if label and label in classification
                                     else f'{classification} ({suffix})')
    return row


def split_zone_premium_row(state, job_wage, counties, bands, points, label=None):
    """The row's records by zone: a county gets the zones it reaches, each copy at the rate plus its premium (the
    lowest zone's being the printed row), and a county more than one zone reaches has the zone as its area. A county
    the table doesn't know keeps the printed row alone."""
    by_band = collections.defaultdict(dict)
    for county in sorted(job_wage.counties if job_wage.counties is not None else counties):
        distances = get_zone_distances(state, county, points)
        reached = [band for band in bands if reaches_zone(distances, band)] if distances else [bands[0]]
        for band in reached:
            by_band[band.label][county] = band.text if len(reached) > 1 else None
    if set(by_band) == {bands[0].label} and not any(by_band[bands[0].label].values()):
        return [job_wage]
    rows = []
    for band in bands:
        if band.label in by_band:
            areas = {county: area for county, area in by_band[band.label].items() if area}
            if band.premium[1]:
                rows.append(get_zone_row(job_wage, by_band[band.label], areas,
                                         add_zone_premium(job_wage.wage['rate'], band.premium),
                                         f'ZONE {band.label}' if band.label else 'ZONE PAY', label))
            else:
                rows.append(get_zone_row(job_wage, by_band[band.label], areas))
    return rows


def narrow_zone_row(state, job_wage, counties, band, points):
    """The row limited to the counties its zone reaches, a county it only partly covers having the zone as its area;
    None when it reaches none. A county the table doesn't know keeps the row."""
    kept, areas = [], {}
    for county in sorted(job_wage.counties if job_wage.counties is not None else counties):
        distances = get_zone_distances(state, county, points)
        if distances is None or reaches_zone(distances, band):
            kept.append(county)
            if distances is not None and not is_within_zone(distances, band):
                areas[county] = band.text
    if not kept:
        return None
    if job_wage.counties is None and len(kept) == len(counties) and not areas:
        return job_wage
    return get_zone_row(job_wage, kept, areas)


def get_block_zones(readings):
    """(bands in order, base points, each row's own zone) of a block from its rows' readings. The bands are None when
    the block can't be measured; a row's own zone is its label or the one zone its text defines."""
    block_bands, points, own_zones = {}, set(), []
    for reading in readings:
        defined = get_defined_bands(reading)
        for band in defined:
            block_bands.setdefault(band.label, band)
        points |= reading[2] if reading else set()
        own_zones.append(reading and (reading[0] or (defined[0].label if len(defined) == 1 else None)))
    return complete_zone_bands(block_bands, priced=False) if points else None, points, own_zones


def get_premium_bands(reading):
    """The bands a row priced by zone premiums is split into, or None for any other row."""
    bands = complete_zone_bands(reading[1]) if reading and reading[2] else None
    return bands if bands and len(bands) > 1 and reading[0] in (bands[0].label, None) else None


def add_zone_rows(state, job_wages, counties):
    """Price zone pay measured in straight-line miles from named base points, county by county.

    A block whose rows are each priced for one zone (each named by a label or the one zone its text defines, two
    zones or more among them) keeps each row only in the counties its zone reaches; any other row whose text gives
    zone premiums becomes a record for each zone a county reaches (split_zone_premium_row). The zones of a block are
    read from all its rows, so a row labeled ZONE 1 whose block defines only zones 2 and 3 takes the distance short of
    zone 2. A zone a county only partly lies in is its area. Zones measured in road miles, to the worker's home or
    from a base point the table doesn't have stay in the notes, as before; so does a block that would leave a county
    without a row.
    """
    result = []
    for _, block in itertools.groupby(job_wages, key=lambda row: (row.rate_identifier, row.source_lines)):
        block = list(block)
        readings = [read_zones(f'{row.job["classification"]} {row.notes or ""}') for row in block]
        ordered, points, own_zones = get_block_zones(readings)
        if not ordered:
            result.extend(block)
            continue
        if len({zone for zone in own_zones if zone}) >= 2:
            narrowed = []
            for row, reading, own in zip(block, readings, own_zones, strict=True):
                defined = get_defined_bands(reading)
                band = (defined[0] if len(defined) == 1
                        else next((band for band in ordered if band.label == own), None) if own else None)
                narrowed.append(narrow_zone_row(state, row, counties, band, points) if band else row)
            kept = {county for row in narrowed if row for county in (row.counties or counties)}
            covered = {county for row in block for county in (row.counties or counties)}
            result.extend([row for row in narrowed if row] if kept >= covered else block)
            continue
        for row, reading in zip(block, readings, strict=True):
            bands = get_premium_bands(reading)
            if bands:
                result.extend(split_zone_premium_row(state, row, counties, bands, reading[2],
                                                     reading[0] and f'ZONE {reading[0]}'))
            else:
                result.append(row)
    return result


def get_unmeasured_point_lists(records):
    """The lists of base points the records' zones are measured from that FARTHEST_DISTANCES doesn't have, each
    sorted: get_zone_distances only bounds a county's farthest distance from those, so a county can have records for
    a zone it doesn't reach. A row priced by premium is measured from its own points, the rows of a block with a row
    for each zone from all of the block's (see add_zone_rows)."""
    blocks = collections.defaultdict(set)
    for record in records:
        blocks[record['rate_identifier']].add(f'{record["job"]["classification"]} {record.get("notes") or ""}')
    unmeasured = set()
    for texts in blocks.values():
        readings = [read_zones(text) for text in sorted(texts)]
        ordered, points, own_zones = get_block_zones(readings)
        if not ordered:
            continue
        # Whatever its label, since add_zone_rows relabels a copy with the zone it is priced for
        lists = {frozenset(reading[2]) for reading in readings
                 if reading and reading[2] and len(complete_zone_bands(reading[1]) or []) > 1}
        if len({zone for zone in own_zones if zone}) >= 2:
            lists.add(frozenset(points))
        unmeasured |= {points for points in lists if len(points) > 1 and points not in FARTHEST_DISTANCES}
    return sorted(sorted(points) for points in unmeasured)


# Source typos


# Rates and fringes mistyped in the source, by state, rate identifier, column and the text as
# written, with the one reading the evidence supports. README.md's Data Issues table gives the documents and the
# evidence for each.
SOURCE_CORRECTIONS = {
    ('ID', 'SUID1989-001', 'fringe', 'l.70'): '1.70',  # PLUMBER: a letter l for the digit 1
    # TERRAZZO FINISHER: 13.15 in BRIN0003-001, BRIN0011-001 and BRIN0019-001
    ('IN', 'BRIN0005-001', 'fringe', '1315'): '13.15',
    ('IN', 'BRIN0005-001', 'fringe', '1,315.00'): '13.15',
    ('IN', 'PLUM0172-006', 'fringe', '23.23.03'): '23.03',  # Steamfitter: 23.03 in PLUM0172-001 and -002
    ('MI', 'ASBE0075-002', 'fringe', '30..93'): '30.93',  # INSULATOR: a doubled decimal point
    # ROOFER (PIKE COUNTY): 22.85 in every other ROOF0002 block of 03/01/2026 at the same rate
    ('MO', 'ROOF0002-014', 'fringe', '2,285.00'): '22.85',
    # Power equipment operator group 1: 23.47 in modifications 0, 2 and 3
    ('MT', 'ENGI0400-008', 'rate', '2,347.00'): '23.47',
    # Alarms and Computers: 6.25%+11.36 in ELEC0233-010 at the same rate
    ('MT', 'ELEC0233-011', 'fringe', '11.36+625%'): '11.36+6.25%',
    ('MT', 'ELEC0233-014', 'fringe', '11.36+625%'): '11.36+6.25%',
    ('MT', 'ELEC0233-015', 'fringe', '11.36+625%'): '11.36+6.25%',
    ('MT', 'ELEC0233-016', 'fringe', '11.36+625%'): '11.36+6.25%',
    # The same 625% added up by the flat-layout conversion: 12.85 in ELEC0233-014 and -016 at the same rate
    ('MT', 'ELEC0233-011', 'fringe', '160.74'): '12.85',
    ('MT', 'ELEC0233-015', 'fringe', '160.74'): '12.85',
    # Electricians on homes and small apartments: 40.5% in ELEC0102-016 at the same rate, and 5.52 (40.5% of 13.63)
    # in the flat-layout modifications
    ('NJ', 'ELEC0102-017', 'fringe', '40.5'): '40.5%',
    ('NJ', 'ELEC0102-018', 'fringe', '40.5'): '40.5%',
    # Plumber: 11.48 in modification 1 and in PLUM0142-002, -003 and -005 to -007
    ('TX', 'PLUM0142-004', 'fringe', '1148'): '11.48',
}
# Every corrected record's notes say so in these words, so corrections can be found by searching for them
CORRECTION_NOTE = "Corrected source typo: {column} written '{source}' read as '{reading}'."
CORRECTION_NOTE_PATTERN = r"Corrected source typo: [a-z]+ written '[^']*' read as '[^']*'\."


def correct_source_typo(state, rate_identifier, column, text):
    """The text with a known typo corrected, and the note saying so, or the text unchanged and None."""
    reading = SOURCE_CORRECTIONS.get((state, rate_identifier, column, text))
    if reading is None:
        return text, None
    return reading, CORRECTION_NOTE.format(column=column, source=text, reading=reading)


def add_note(notes, note):
    return f'{notes} {note}' if notes else note


# The state a dredging rate is for, where a Great Lakes decision prints every lake state's rates (IL20260018): 'Class I
# (FLOATING EQUIPMENT: INDIANA)', 'FLOATING EQUIPMENT: New York:(Albany, ... Counties) Class I'
FLOATING_EQUIPMENT_STATE = re.compile(r'\(FLOATING\s+EQUIPMENT:\s*((?:NEW\s+)?[A-Z]+)(?=\s*[:)]|\s+CLASS\b)',
                                      re.IGNORECASE)


def drop_other_state_rows(job_wages, document):
    """The rows without those priced for another state's waters. A row naming the decision's own state, or no state,
    stays."""
    state_name = re.search(r'^State: (.+?)\s*$', document, re.MULTILINE)
    if not state_name:
        return job_wages
    return [job_wage for job_wage in job_wages
            if not (match := FLOATING_EQUIPMENT_STATE.search(job_wage.job['classification'])) or
            collapse_whitespace(match[1]).upper() == state_name[1].upper()]


def get_county_construction_types(text, counties):
    """The construction types the detail after each county names, as in 'BROOME (Building, Heavy, and Highway) and
    CHENANGO (Heavy and Highway)', by county. Types after the plural that ends a list ('ORANGE, ULSTER, AND SULLIVAN
    COUNTIES (HEAVY & HIGHWAY)') are the whole list's, not one county's."""
    named = {}
    for county, _, end in find_county_mentions(text, counties):
        span = get_detail_span(text, end)
        if span and not re.match(r'\s+(?:COUNTIES|PARISHES)\s*\(', text[end:]):
            types = frozenset(re.findall(r'(?<![A-Z])' + CONSTRUCTION_TYPE_WORD + r'(?![A-Z])', text[slice(*span)]))
            if types:
                named[county] = types
    return named


def get_job_name(classification):
    """The letters of a classification up to its first qualifier: 'PILEDRIVER' for 'PILEDRIVER (CLARK, ...)'."""
    return re.sub(r'[^A-Z]', '', re.split(r'[(:]', classification.upper(), maxsplit=1)[0])


def apply_job_limited_counties(job_wages):
    """Take a county whose detail limits it to one of the document's jobs ('LEWIS (PILEDRIVER ONLY)' in a millwright
    block) out of the rows for other jobs, and give it no area in the rows for that job."""
    jobs = {get_job_name(job_wage.job['classification']) for job_wage in job_wages} - {''}
    for job_wage in job_wages:
        for county, area in list((job_wage.areas or {}).items()):
            limit = re.fullmatch(r'([A-Z][A-Z /&-]*?)S?\s+ONLY', area.upper())
            job = limit and re.sub(r'[^A-Z]', '', limit[1])
            if not job or job not in jobs:
                continue
            job_wage.areas = {c: a for c, a in job_wage.areas.items() if c != county} or None
            # The row's own job, leaving out the limit itself, which a flat-layout classification holds
            detail = r'\(\s*' + r'\s*'.join(map(re.escape, area.upper().split())) + r'\s*\)'
            own = re.sub(r'[^A-Z]', '', re.sub(detail, '', job_wage.job['classification'].upper()))
            if job not in own and len(job_wage.counties) > 1:
                job_wage.counties = job_wage.counties - {county}


def get_job_wages(state, document):
    """Parse every rate row in the document, then add the welder row if the document has the welder note. A document
    that prices WELDER as a classification of its own doesn't get the welder row, which would give the same
    classification a second record with no wage."""
    check_layout(document)
    job_wages = get_flat_job_wages(state, document)
    apply_job_limited_counties(job_wages)
    set_included_areas(job_wages, get_counties(state, document))
    if welders_present(document) and not any(w.job['classification'].upper() == 'WELDER' for w in job_wages):
        job_wages.append(get_welder_job_wage(document))
    return job_wages
