"""Parse the text of a Davis-Bacon wage determination document into job wage rows.

SAM.gov has published two layouts. The legacy layout (through early 2026) puts footnotes and group
definitions in their own paragraphs under each rate block. The flat layout (from 2026-05-18) folds everything
about a rate into the classification text ahead of the rate: the job, its group, the counties and construction
types it covers, and its footnotes.
"""

import copy
import dataclasses
import datetime
import decimal
import html
import re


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


def collapse_whitespace(text):
    return re.sub(r'\s+', ' ', text).strip()


def split_text_list(text):
    text = text.replace(' and ', ', ').replace(',,', ',')
    return text.split(', ')


def to_iso_date(text):
    return datetime.datetime.strptime(text, '%m/%d/%Y').date().isoformat()


# Header


def is_flat_layout(document):
    return re.search(r'^Count(?:y|ies): .*Count(?:y|ies) of\s*$', document, re.MULTILINE) is not None


def get_publication_date(document):
    match = re.search(r'General Decision Number: ([A-Z]{2}[0-9]{6,8}) ([0-9/]{10})', document)
    return to_iso_date(match[2])


def get_counties(state, document):
    if is_flat_layout(document):
        match = re.search(r'^Count(?:y|ies): .*Count(?:y|ies) of\s*\n(.+?)\n\s*\n', document, re.MULTILINE | re.DOTALL)
        # An asterisk marks an independent city listed among the counties
        return split_text_list(collapse_whitespace(match[1].replace('*', ''))) if match else []
    match = re.search(r'Count(?:y|ies): (.+) Count(?:y|ies) in', collapse_whitespace(document))
    if not match:
        return []
    counties = split_text_list(match[1])
    if state == 'VA' and 'Prince William' in counties:
        counties.extend(['Manassas', 'Manassas Park'])
    return counties


def get_construction_types(document):
    match = re.search(r'^Construction Types?:[ \t]*(.+(?:(?:,|\band)[ \t]*\n.+)*)$', document, re.MULTILINE)
    if not match:
        return []
    construction_types = re.findall(r'\b(?:' + '|'.join(CONSTRUCTION_TYPES) + r')\b', match[1].lower())
    return list(dict.fromkeys(construction_types))


def get_excluded_scopes(document, counties):
    """Find header lines like 'Excludes Building Construction in COLUMBIA & GREENE Counties'."""
    excluded_scopes = set()
    pattern = r'^Excludes (\w+) Construction in (.+?) Count(?:y|ies)\s*$'
    for construction_type, county_text in re.findall(pattern, document, re.MULTILINE | re.IGNORECASE):
        mentions = find_county_mentions(county_text.upper(), counties)
        excluded_scopes.update((construction_type.lower(), county) for county, _, _ in mentions)
    return excluded_scopes


def welders_present(document):
    return 'WELDERS - Receive rate prescribed for craft' in document


def get_welder_job_wage(document):
    return JobWage('', get_publication_date(document), {'classification': 'WELDER'}, None)


def num_rate_rows(document):
    return len(re.findall(r'\.+\$', document))


# Holidays and footnotes


ELEVATOR_HOLIDAYS = [
    'New Year\'s Day',
    'Memorial Day',
    'Independence Day',
    'Labor Day',
    'Veterans Day',
    'Thanksgiving Day',
    'Day After Thanksgiving',
    'Christmas Day',
]

HOLIDAY_PATTERNS = {
    'New Year\'s Day': r'NEW YEAR[S\']*(?: DAY|(?![S\'])(?! EVE))',
    'Martin Luther King Jr. Day': r'MARTIN LUTHER|M\. ?L\. ?KING|MLK',
    'Lincoln\'s Birthday': r'LINCOLN\'?S BIRTHDAY',
    'Washington\'s Birthday': r'PRESIDENT\'?S?\'? (?:DAY|BIRTHDAY)|WASHINGTON\'?S BIRTHDAY',
    'Good Friday': r'GOOD FRIDAY',
    'Memorial Day': r'MEMORIAL DAY|DECORATION DAY',
    'Juneteenth National Independence Day': r'JUNETEENTH',
    'Independence Day': r'(?<!JUNETEENTH NATIONAL )INDEPENDENCE DAY|(?:FOURTH|4TH) OF J?ULY|JULY (?:THE )?(?:4|FOURTH)',
    'Labor Day': r'LA(?:BO|OB)R DAY',
    'Columbus Day': r'COLUMBUS DAY',
    'Election Day': r'ELECTION DAY',
    'Veterans Day': r'VETERAN\'?S\'? DAY|ARMISTICE DAY',
    'Thanksgiving Day': r'(?<!AFTER )(?<!BEFORE )THANKSGIVING',
    'Day After Thanksgiving': (r'(?:DAY|FRIDAY) AFTER THANKSGIVING|'
                               r'THANKSGIVING(?: DAY)?\s*(?:,|AND|&)\s*(?:THE )?FRIDAY AFTER'),
    'Christmas Eve': r'CHRISTMAS EVE|DAY BEFORE CHRISTMAS',
    'Christmas Day': r'(?<!AFTER )(?<!BEFORE )CHRISTMAS(?! EVE)',
    'New Year\'s Eve': r'NEW YEAR\'?S\'? EVE',
}

# Words of holiday names, to correct misspellings like VETERN'S DAY and THANKISGIVING before matching
HOLIDAY_WORDS = ('BIRTHDAY', 'CHRISTMAS', 'COLUMBUS', 'INDEPENDENCE', 'JUNETEENTH', 'LINCOLNS', 'MEMORIAL',
                 'PRESIDENTS', 'THANKSGIVING', 'VETERANS', 'WASHINGTONS')

ANY_HOLIDAY = '(?:' + '|'.join(HOLIDAY_PATTERNS.values()) + ')'
LIST_ITEM_MARKER = r'(?<![A-Z.])[A-Z]\.(?![A-Z]\.)\s*'

HOLIDAYS_HEADING = (r'(?:PAID )?(?<![A-Z])HOLI(?:DAY|DYA)S?\s*(?:PAY\s*)?(?:\([^()]*\)\s*)?(?::|-(?= ))|'
                    r'(?<![A-Z])THE FOLLOWING (?:PAID )?HOLIDAYS(?![A-Z])')
HOLIDAY_ITEM = LIST_ITEM_MARKER + '(?=' + ANY_HOLIDAY + ')'

# Text from the first of these markers to the end of a flat-layout row is footnote text rather than classification
NOTES_MARKER = '|'.join((
    r'(?<![A-Z])FOOTE? ?NOTES?(?![A-Z])',
    r'(?<![A-Z])(?:GENERAL )?NOTES?\s*:',
    HOLIDAYS_HEADING,
    r'(?<![A-Z])(?:PAID )?VACATION(?: PAY)?(?: CREDIT)?\s*:',
    r'(?<![A-Z])ADDITIONAL FRINGE(?![A-Z])',
    r'(?<![A-Z])EMPLOYER CONTRIBUTES(?![A-Z])',
    # Premium, zone and travel pay schedules
    r'(?<![A-Z])(?:(?:TRAVEL(?: OR ZONE)?|ZONE|PREMI(?:UM|MUM)|INCENTIVE|SPECIALTY|(?:LONG )?BOOM(?: LENGTH)?)'
    r'\s+PAY|PREMI(?:UM|MUM) RATE|ZONE DIFFERENTIALS?|TRAVEL ZONES)\s*(?:\([^()]*\)\s*)?(?::|-(?= ))',
    r'(?<![A-Z])ZONE PAY(?=\s*(?:\(|ZONE|\$))',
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


def correct_holiday_spelling(text):
    """Drop apostrophes and correct misspelled words of holiday names, so the patterns can be exact."""
    text = re.sub(r"['`\u2018\u2019\ufffd]", '', text)
    text = re.sub(r'(?<=[A-Z]{3})[ ,]S\b', 'S', text)  # WASHINGTON,S BIRTHDAY

    def correct(match):
        word = match[0]
        for holiday_word in HOLIDAY_WORDS:
            allowed = 2 if len(holiday_word) >= 10 else 1
            if word[0] == holiday_word[0] and edit_distance(word, holiday_word) <= allowed:
                return holiday_word
        return word

    return re.sub(r'[A-Z]{6,}', correct, text)


def get_holidays(notes):
    """Read the paid holidays named in a footnote, or None if it doesn't list any."""
    notes = notes.upper()
    match = re.search(HOLIDAYS_MARKER, notes)
    if not match:
        return None
    holidays = set()
    # The list may run over several lettered items; it ends at the first one that names no holiday
    for item in re.split(r'\s' + LIST_ITEM_MARKER, notes[match.end():]):
        item = correct_holiday_spelling(item)
        item_holidays = {h for h, pattern in HOLIDAY_PATTERNS.items() if re.search(pattern, item)}
        if not item_holidays:
            break
        holidays |= item_holidays
    return [h for h in HOLIDAY_PATTERNS if h in holidays] or None


def has_vacation_footnote(text):
    # Elevator rate blocks may footnote a 6%/8% vacation credit split at 5 years of service. The rate line
    # doesn't reliably carry a +a+b marker for it, so look for the footnote text itself.
    text = collapse_whitespace(text).upper()
    return '6%' in text and '8%' in text and '5 YEARS' in text


# County and construction type scope


def county_pattern(county):
    words = [r'(?:ST\.?|SAINT)' if w in ('ST.', 'ST', 'SAINT') else re.escape(w) for w in county.upper().split()]
    return r'(?<![A-Z])' + r'\s+'.join(words) + r'(?![A-Z])'


def edit_distance(a, b):
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (char_a != char_b)))
        previous = current
    return previous[-1]


def is_misspelling(text, county):
    county = county.upper()
    allowed = 2 if len(county) >= 8 else 1 if len(county) >= 5 else 0
    return allowed and text[0] == county[0] and 0 < edit_distance(text, county) <= allowed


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


def get_detail_span(text, end):
    """Span of a parenthetical right after a county, which describes part of that county (its towns, say)."""
    detail = re.match(r'\s*(?:COUNTY|CO\.)?[.:,]?\s*\(', text[end:])
    if not detail:
        return None
    closing = find_closing_parenthesis(text, end + detail.end() - 1)
    return None if 'COUNTIES' in text[end:closing] else (end, closing + 1)


def find_county_mentions(text, counties):
    """Find the document's counties named in upper-case text, as (county, start, end) in text order.

    Names inside a parenthetical that details part of a county aren't mentions. A misspelled county counts when
    it is a whole list item followed by 'COUNTY' or next to a correctly spelled county.
    """
    candidates = []
    for county in counties:
        candidates.extend((m.start(), m.end(), county) for m in re.finditer(county_pattern(county), text))
    candidates.sort(key=lambda c: (c[0], c[0] - c[1]))
    mentions = []
    masked_spans = []
    masked_until = 0
    for start, end, county in candidates:
        if start < masked_until:
            continue
        mentions.append((county, start, end))
        masked_until = end
        detail_span = get_detail_span(text, end)
        if detail_span:
            masked_spans.append(detail_span)
            masked_until = detail_span[1]

    def overlaps(start, end, spans):
        return any(start < span_end and end > span_start for span_start, span_end in spans)

    # Blank out the list words, keeping offsets, so each run of letters is one list item
    items_text = re.sub(r' (?:AND|OF) ', lambda m: ' ' * len(m[0]), text)
    items = [(m.start(), m.end(), m[0]) for m in re.finditer(r'[A-Z\']+(?: [A-Z\']+)*', items_text)]
    exact_spans = [(start, end) for _, start, end in mentions]
    is_exact = [overlaps(start, end, exact_spans) for start, end, _ in items]
    for index, (start, end, item) in enumerate(items):
        name = re.sub(r' COUNT(?:Y|IES)$', '', item)
        if is_exact[index] or overlaps(start, end, masked_spans):
            continue
        beside_county = any(is_exact[i] for i in (index - 1, index + 1) if 0 <= i < len(items))
        if name == item and not beside_county:
            continue
        mentioned = {county for county, _, _ in mentions}
        for county in counties:
            if county not in mentioned and is_misspelling(name, county):
                mentions.append((county, start, start + len(name)))
                break
    return sorted(mentions, key=lambda m: m[1])


def get_excluded_counties(text, mentions):
    """Counties listed right after EXCLUDING or EXCEPT, with nothing but list punctuation in between."""
    excluded = set()
    for keyword in re.finditer(r'(?<![A-Z])(?:EXCLUD(?:ING|ES?)|EXCEPT(?:ING)?)(?![A-Z])', text):
        position = keyword.end()
        for county, start, end in mentions:
            if start < position:
                continue
            if not re.fullmatch(r'[\s,;&]*(?:AND\s+)?(?:THE\s+)?(?:COUNT(?:Y|IES)\s+OF\s+)?', text[position:start]):
                break
            excluded.add(county)
            position = end + len(re.match(r'(?:\s+COUNT(?:Y|IES))?', text[end:])[0])
    return excluded


def get_county_scope(classification, counties):
    """Work out which of the document's counties a flat-layout row covers, or None for all of them.

    Returns (counties, remaining), where remaining means the row covers whatever its craft's other rows don't.
    """
    text = classification.upper()
    mentions = find_county_mentions(text, counties)
    if re.search(r'(?:REMAINING|ALL OTHER) COUNTIES|REMAINDER OF (?:THE )?COUNTIES', text) and not mentions:
        return None, True
    if not mentions:
        return None, False
    excluded = get_excluded_counties(text, mentions)
    included = {county for county, _, _ in mentions} - excluded
    if len(included) == 1 and 'COUNT' not in text:
        end = next(end for county, _, end in mentions if county in included)
        if not re.match(r'\s*[:.]?\s*(?:\)|$)', text[end:]) and not get_detail_span(text, end):
            included = set()  # A lone county name mid-sentence is more likely an ordinary word than a scope
    if included:
        return frozenset(included), False
    if excluded:
        return frozenset(set(counties) - excluded), False
    return None, False


CONSTRUCTION_TYPE_PATTERNS = (
    (r'HEAVY\s*(?:&|AND|/)\s*HIGHWAY', ('heavy', 'highway')),
    (r'(?<![A-Z])BUILDING\s+CONSTRUCTION|\(\s*BUILDING\s*\)|(?<![A-Z])BUILDING\s*[:)]|:\s*BUILDING(?![A-Z])|'
     r'COUNTY\s+BUILDING(?![A-Z])', ('building',)),
    (r'(?<![A-Z])HEAVY\s+CONSTRUCTION|\(\s*HEAVY\s*\)', ('heavy',)),
    (r'(?<![A-Z-])HIGHWAY\s+CONSTRUCTION|\(\s*HIGHWAY\s*\)', ('highway',)),
    (r'(?<![A-Z])RESIDENTIAL\s+CONSTRUCTION|\(\s*RESIDENTIAL\s*\)', ('residential',)),
)


def get_construction_type_scope(classification, construction_types):
    """Work out which of the document's construction types a flat-layout row covers, or None for all of them."""
    text = classification.upper()
    scope = set()
    for pattern, pattern_types in CONSTRUCTION_TYPE_PATTERNS:
        if re.search(pattern, text):
            scope.update(pattern_types)
    scope &= set(construction_types)
    return frozenset(scope) if scope else None


def resolve_remaining_counties(job_wages, counties):
    """Give rows marked 'remaining counties' the counties that the other rows of the same craft don't name."""
    for job_wage in job_wages:
        if not job_wage.remaining_counties:
            continue
        craft = job_wage.rate_identifier[:4]
        named = set()
        for other in job_wages:
            if other.rate_identifier[:4] == craft and other.counties is not None and not other.remaining_counties:
                named |= other.counties
        if named and named != set(counties):
            job_wage.counties = frozenset(set(counties) - named)


# Flat layout


FLAT_RATE_IDENTIFIER_LINE = re.compile(r'^\s*([A-Z]{4}[A-Z0-9-]{4,10})\s+([0-9]{2}/[0-9]{2}/[0-9]{4})\s*$')
# Some rows have a third column of text between the rate and the fringe, such as the county in 'DOUGLAS' or a
# truncated 'Employee...', which is kept as a note
FLAT_RATE_LINE = re.compile(r'^(.*?)\.*\s*\$\s*([0-9]+\.[0-9]+)\s+'
                            r'(?:([A-Za-z][A-Za-z .\']*?)\s{2,})?([0-9]+\.[0-9]+)\s*$')

# Suffixes for the two rows an elevator vacation footnote produces, matching each state's footnote wording
VACATION_SUFFIXES = {
    'CA': (' (6 months to 5 years)', ' (More than 5 years)'),
    'CO': (' (Under 5 years)', ' (Over 5 years)'),
    'MO': (' (6 months to 5 years)', ' (5 years or more)'),
    'NH': (' (6 months to 5 years)', ' (5 years or more)'),
    'NM': (' (Less than 5 years)', ' (More than 5 years)'),
    'OH': (' (Less than 5 years)', ' (More than 5 years)'),
    'PA': (' (6 months to 5 years)', ' (5 years or more)'),
    'TX': (' (Under 5 years)', ' (Over 5 years)'),
    'UT': (' (Under 5 years)', ' (5 or more years)'),
}
DEFAULT_VACATION_SUFFIXES = (' (Under 5 years)', ' (Over 5 years)')

# A flat-layout row carries its own footnote, so the suffixes follow its wording, in order of preference
VACATION_LOW_WORDINGS = ((r'6 MONTHS (?:TO|BUT LESS THAN) 5 YEARS', ' (6 months to 5 years)'),
                         (r'LESS THAN 5 YEARS', ' (Less than 5 years)'), (r'UNDER 5 YEARS', ' (Under 5 years)'))
VACATION_HIGH_WORDINGS = ((r'MORE THAN 5 YEARS', ' (More than 5 years)'), (r'OVER 5 YEARS', ' (Over 5 years)'),
                          (r'5 YEARS OR MORE', ' (5 years or more)'), (r'5 OR MORE YEARS', ' (5 or more years)'))


def clean_flat_text(lines):
    text = ''.join(line if line.endswith(' ') else f'{line} ' for line in lines)
    text = text.replace('""', '"')
    while html.unescape(text) != text:
        text = html.unescape(text)
    return collapse_whitespace(text)


def split_notes(text, counties):
    """Split a flat-layout row into its classification and its footnote text."""
    match = re.search(NOTES_MARKER, text, re.IGNORECASE)
    if not match:
        return text, None
    start = match.start()
    label = re.search(NOTES_LABEL, text[:start], re.IGNORECASE)
    if label:
        # 'B)' after an open parenthesis, as in '(ZONE B)', closes it rather than labelling the note
        is_open = text.count('(', 0, label.start()) > text.count(')', 0, label.start())
        if not (label[0].rstrip().endswith(')') and is_open):
            start = label.start()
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
    return classification, notes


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


def get_vacation_suffix(text, wordings, default):
    text = collapse_whitespace(text).upper().replace("'", '')
    return next((suffix for pattern, suffix in wordings if re.search(pattern, text)), default)


def split_vacation_credit(state, job_wage, text=None):
    low_suffix, high_suffix = VACATION_SUFFIXES.get(state, DEFAULT_VACATION_SUFFIXES)
    if text is not None:
        low_suffix = get_vacation_suffix(text, VACATION_LOW_WORDINGS, low_suffix)
        high_suffix = get_vacation_suffix(text, VACATION_HIGH_WORDINGS, high_suffix)
    job_wages = []
    for suffix, percentage in ((low_suffix, '0.06'), (high_suffix, '0.08')):
        split_job_wage = copy.deepcopy(job_wage)
        split_job_wage.job['classification'] += suffix
        split_job_wage.wage['fringe']['percentage'] = percentage
        job_wages.append(split_job_wage)
    return job_wages


def get_flat_row_job_wages(state, counties, construction_types, rate_identifier, survey_date, text, rate, fringe,
                           fringe_note=None):
    classification, notes = split_notes(text, counties)
    if fringe_note:
        notes = f'{notes} {fringe_note}' if notes else fringe_note
    classification = re.sub(r'[\s.]+$', '', classification)
    wage = {'rate': rate, 'fringe': {'fixed': fringe}}
    holidays = get_holidays(notes) if notes else None
    if holidays:
        wage['fringe']['holidays'] = holidays
    row_counties, remaining_counties = get_county_scope(classification, counties)
    job_wage = JobWage(rate_identifier, survey_date, {'classification': classification}, wage, notes, row_counties,
                       get_construction_type_scope(classification, construction_types), remaining_counties)
    if has_vacation_footnote(text):
        return split_vacation_credit(state, job_wage, text)
    return [job_wage]


def normalize_rate_identifier(rate_identifier):
    # The flat layout writes union average identifiers without their hyphens: UAVGNY0002 for UAVG-NY-0002
    return re.sub(r'^UAVG([A-Z]{2})([0-9]{4})$', r'UAVG-\1-\2', rate_identifier)


def get_flat_job_wages(state, document):
    counties = get_counties(state, document)
    construction_types = get_construction_types(document)
    body = document.split('=' * 64)[0]
    job_wages = []
    rate_identifier = None
    text_lines = []
    for line in body.splitlines():
        identifier_match = FLAT_RATE_IDENTIFIER_LINE.match(line)
        rate_match = FLAT_RATE_LINE.match(line)
        if identifier_match:
            rate_identifier = normalize_rate_identifier(identifier_match[1])
            survey_date = to_iso_date(identifier_match[2])
            text_lines = []
        elif line.startswith('-' * 20):
            if text_lines:
                raise ValueError(f'Text without a rate at the end of {rate_identifier}: {text_lines[0]}')
            rate_identifier = None
        elif rate_match and rate_identifier is None:
            raise ValueError(f'Rate outside of a rate block: {line}')
        elif rate_match:
            text = clean_flat_text(text_lines + [rate_match[1]])
            job_wages.extend(get_flat_row_job_wages(state, counties, construction_types, rate_identifier, survey_date,
                                                    text, rate_match[2], rate_match[4], rate_match[3]))
            text_lines = []
        elif re.search(r'\.{3,}\s*\$', line):
            raise ValueError(f'Unrecognized rate: {line}')
        elif rate_identifier is not None and line.strip() and not re.fullmatch(r'\s*Rates\s+Fringes\s*', line):
            text_lines.append(line)
    if not job_wages:
        raise ValueError('No rates found')
    resolve_remaining_counties(job_wages, counties)
    return job_wages


# Legacy layout


def get_legacy_wage_groups(document):
    document = document.split('================================================================')[0]
    document += '=========='
    wage_group_pattern = r'(?:[A-Z]{4}[0-9]{4}-[0-9]{3}|[A-Z]{4}-[A-Z]{2}-[0-9]{4}).*?(?:----------|==========)'
    groups = re.findall(wage_group_pattern, document, re.DOTALL)
    groups = (g.replace('----------', '').replace('==========', '').strip() for g in groups)
    groups = (re.sub(r'\s*Rates\s*Fringes\s*', '\n\n', g) for g in groups)
    return groups


def parse_legacy_wage_group(wage_group):
    wage_group_items = wage_group.split('\n\n')
    rate_identifier, survey_date = wage_group_items[0].split()
    classification_groups = wage_group_items[1:]
    return rate_identifier, to_iso_date(survey_date), classification_groups


def get_legacy_job(classification, subclassification=''):
    classification = re.sub(r'\s+', ' ', classification).strip()
    classification = re.sub(r'\(\d+\)', '', classification)
    classification = re.sub(r'\.*$', '', classification)
    subclassification = re.sub(r'\s+', ' ', subclassification).strip()
    subclassification = re.sub(r'\(\d+\)', '', subclassification)
    subclassification = re.sub(r'\.*$', '', subclassification)
    if subclassification:
        subclassification = subclassification.replace('(', '').replace(')', '')
        classification = f'{classification} ({subclassification.strip()})'
    return {'classification': classification}


def get_legacy_wage(wage_text):
    wage_items = re.sub(r'\s*\+\s*', '+', collapse_whitespace(wage_text)).split()
    num_wage_items = len(wage_items)
    if num_wage_items == 0:
        rate = '0.00'
        fringe_string = '0.00'
    elif num_wage_items == 1:
        rate = wage_items[0]
        fringe_string = '0.00'
    elif num_wage_items == 2:
        rate = wage_items[0]
        fringe_string = '0.00' if wage_items[1] == '**' else wage_items[1]
    elif num_wage_items == 3:
        rate = wage_items[0]
        fringe_string = wage_items[2]
    else:
        raise ValueError(f'Unrecognized rate and fringe: {wage_text.strip()}')
    if re.match(r'[a-z](?:\+|$)', fringe_string):
        fringe_string = f'+{fringe_string}'  # The fringe starts with a footnote marker
    fringe_string = re.sub(r'\+[a-z]', '', fringe_string)
    if '%+' in fringe_string:
        percentage, fixed = fringe_string.split('%+')
        percentage = float(percentage) / 100.0
        fringe = {'fixed': fixed, 'percentage': f'{percentage:0.03f}'}
    elif fringe_string.endswith('%'):
        percentage = float(fringe_string[:-1]) / 100.0
        fringe = {'percentage': f'{percentage:0.03f}'}
    else:
        fixed = fringe_string if fringe_string else '0.0'
        fringe = {'fixed': fixed}
    return {'rate': rate, 'fringe': fringe}


# Legacy documents keep zone differentials and holidays in free-form footnotes, so the ones that have been
# checked by hand are spelled out here by state and rate identifier or classification.

LEGACY_RATE_INCREASES = {
    ('AZ', 'BRAZ0003-009'): [
        (f' (Zone {zone} miles from the intersection of Central Ave, and Washington St., Phoenix, AZ)', increase)
        for zone, increase in (('A: 0-60', '0.00'), ('B: 61-75', '2.00'), ('C: 75-100', '3.00'),
                               ('D: 101-200', '3.50'), ('E: Over 200', '6.50'))
    ],
    ('AZ', 'IRON0075-011'): [
        (f' (Zone {zone} miles from City Hall in Phoenix or Tucson)', increase)
        for zone, increase in (('1: 0-60', '0.00'), ('2: 61-75', '4.00'), ('3: 75-100', '5.00'),
                               ('4: 101-200', '6.50'))
    ],
    ('GA', 'SHEE0085-004'): [
        ('', '0.00'),
        (' (Work on swinging stages, boatswains chairs or scaffolds, booms, or scissors lifts over 50 ft. high)',
         '1.25'),
    ],
}

LEGACY_ZONE_NOTES = {
    ('AZ', 'PAIN0086-006'): {
        'ZONE A': 'ZONE A: Free Zone: A distance of 0 to 100 miles from the old Phoenix courthouse',
        'ZONE B': 'ZONE B: A distance of 101 miles and over from the old Phoenix courthouse',
    },
}

FEDERAL_HOLIDAYS = ['New Year\'s Day', 'Memorial Day', 'Independence Day', 'Labor Day', 'Thanksgiving Day',
                    'Christmas Day']
VA_HOLIDAYS = ELEVATOR_HOLIDAYS + ['Martin Luther King Jr. Day']

# (state, classification prefix) -> paid holidays
LEGACY_HOLIDAYS = {
    ('MO', 'TRUCK DRIVER'): FEDERAL_HOLIDAYS,
    ('VA', 'ASBESTOS WORKER'): VA_HOLIDAYS,
    ('VA', 'FIRESTOPPER'): VA_HOLIDAYS,
    ('VA', 'PLUMBER'): VA_HOLIDAYS,
    ('VA', 'PIPEFITTER'): VA_HOLIDAYS,
    ('VA', 'SHEET METAL WORKER'): [h for h in VA_HOLIDAYS if h != 'Day After Thanksgiving'],
}

# New Hampshire's elevator footnote is worded differently, so its split doesn't wait for has_vacation_footnote
LEGACY_VACATION_STATES_WITHOUT_FOOTNOTE = ('NH',)


def apply_legacy_special_cases(state, job_wage, vacation_footnote):
    classification = job_wage.job['classification']
    rate_increases = LEGACY_RATE_INCREASES.get((state, job_wage.rate_identifier))
    if rate_increases:
        job_wages = []
        for suffix, increase in rate_increases:
            modified = copy.deepcopy(job_wage)
            modified.job['classification'] += suffix
            modified.wage['rate'] = str(decimal.Decimal(modified.wage['rate']) + decimal.Decimal(increase))
            job_wages.append(modified)
        return job_wages
    for zone, zone_note in LEGACY_ZONE_NOTES.get((state, job_wage.rate_identifier), {}).items():
        if zone in job_wage.job['classification']:
            job_wage.job['classification'] = job_wage.job['classification'].replace(zone, zone_note)
    if classification.startswith('ELEVATOR MECHANIC'):
        if vacation_footnote or state in LEGACY_VACATION_STATES_WITHOUT_FOOTNOTE:
            # The footnote comes from the national elevator constructors agreement, so its holidays don't vary
            job_wage.wage['fringe']['holidays'] = ELEVATOR_HOLIDAYS
            return split_vacation_credit(state, job_wage)
    for (holiday_state, prefix), holidays in LEGACY_HOLIDAYS.items():
        if state == holiday_state and classification.startswith(prefix):
            job_wage.wage['fringe']['holidays'] = holidays
            break
    return [job_wage]


def process_legacy_classification_lines(state, rate_identifier, survey_date, classification_lines, vacation_footnote,
                                        job_wages):
    num_rows = 0
    classification = ''
    subclassification = ''
    for classification_line in classification_lines:
        is_indented = classification_line.startswith(' ')
        has_wage = '.$ ' in classification_line
        if is_indented:
            subclassification = subclassification + classification_line
        else:
            classification += classification_line
        if not has_wage:
            continue
        if is_indented:
            subclassification, wage_text = subclassification.split('.$')
            job = get_legacy_job(classification, subclassification)
        else:
            classification, wage_text = classification.split('.$')
            job = get_legacy_job(classification)
            classification = ''
        subclassification = ''
        job_wage = JobWage(rate_identifier, survey_date, job, get_legacy_wage(wage_text))
        job_wages.extend(apply_legacy_special_cases(state, job_wage, vacation_footnote))
        num_rows += 1
    return num_rows


def get_legacy_job_wages(state, document):
    job_wages = []
    num_rows = 0
    for wage_group in get_legacy_wage_groups(document):
        rate_identifier, survey_date, classification_groups = parse_legacy_wage_group(wage_group)
        vacation_footnote = has_vacation_footnote(wage_group)
        for classification_group in classification_groups:
            num_rows += process_legacy_classification_lines(state, rate_identifier, survey_date,
                                                            classification_group.splitlines(), vacation_footnote,
                                                            job_wages)
    if num_rows != num_rate_rows(document):
        raise ValueError(f'Parsed {num_rows} rate rows but expected {num_rate_rows(document)}')
    return job_wages


def get_job_wages(state, document):
    """Parse every rate row in the document, then add the welder row if the document has the welder note."""
    if is_flat_layout(document):
        job_wages = get_flat_job_wages(state, document)
    else:
        job_wages = get_legacy_job_wages(state, document)
    if welders_present(document):
        job_wages.append(get_welder_job_wage(document))
    return job_wages
