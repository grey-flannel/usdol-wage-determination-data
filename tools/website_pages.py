"""The website's static pages, which search engines index: one per state, county and decision, and the sitemap.

build_website.py calls write_pages with the latest document of each decision, in the folded form of the document files.

    connecticut/index.html                    a state's counties and decisions
    connecticut/fairfield-county/index.html   a county's current rates by construction type
    decisions/CT20260001/index.html           a decision's latest modification

and write_feeds with every document's summary, for the RSS feeds of newly published modifications:

    feed.xml                                  how many each state had published on each date
    connecticut/feed.xml                      each one of a state

A decision's page leaves the modification out of its address so that it lasts from one to the next, and a county's
lasts from year to year, when the decisions are renumbered. A decision that is no longer active keeps its page, which
says so and names its replacement. The amounts are written as web/format.js writes them in the search page.
"""

import collections
import datetime
import decimal
import email.utils
import html
import re
import unicodedata
import urllib.parse

import orjson

from county_fips import CENSUS_COUNTIES
from dataset import next_year_decision_number


SITE_URL = 'https://usdolwagedeterminations.com'
SITE_NAME = 'Davis-Bacon Wage Determinations'
REPOSITORY_URL = 'https://github.com/grey-flannel/usdol-wage-determination-data'
PUBLISHER = {'@type': 'Organization', 'name': 'Grey Flannel Consulting, LLC', 'url': 'https://greyflannelconsulting.com'}
DATA_LICENSE_URL = 'https://creativecommons.org/publicdomain/zero/1.0/'
STATES_MARKER = '<!-- states -->'
HEAD_MARKER = '<!-- structured data -->'
STATE_NAMES = {
    'AK': 'Alaska', 'AL': 'Alabama', 'AR': 'Arkansas', 'AS': 'American Samoa', 'AZ': 'Arizona', 'CA': 'California',
    'CO': 'Colorado', 'CT': 'Connecticut', 'DC': 'District of Columbia', 'DE': 'Delaware', 'FL': 'Florida',
    'GA': 'Georgia', 'GU': 'Guam', 'HI': 'Hawaii', 'IA': 'Iowa', 'ID': 'Idaho', 'IL': 'Illinois', 'IN': 'Indiana',
    'KS': 'Kansas', 'KY': 'Kentucky', 'LA': 'Louisiana', 'MA': 'Massachusetts', 'MD': 'Maryland', 'ME': 'Maine',
    'MI': 'Michigan', 'MN': 'Minnesota', 'MO': 'Missouri', 'MP': 'Northern Mariana Islands', 'MS': 'Mississippi',
    'MT': 'Montana', 'NC': 'North Carolina', 'ND': 'North Dakota', 'NE': 'Nebraska', 'NH': 'New Hampshire',
    'NJ': 'New Jersey', 'NM': 'New Mexico', 'NV': 'Nevada', 'NY': 'New York', 'OH': 'Ohio', 'OK': 'Oklahoma',
    'OR': 'Oregon', 'PA': 'Pennsylvania', 'PR': 'Puerto Rico', 'RI': 'Rhode Island', 'SC': 'South Carolina',
    'SD': 'South Dakota', 'TN': 'Tennessee', 'TX': 'Texas', 'UT': 'Utah', 'VA': 'Virginia', 'VI': 'Virgin Islands',
    'VT': 'Vermont', 'WA': 'Washington', 'WI': 'Wisconsin', 'WV': 'West Virginia', 'WY': 'Wyoming',
}
# SAM.gov's own code for a state, which decision numbers start with, where it isn't the USPS code
DECISION_PREFIXES = {'CM': 'MP'}
CENSUS_NAMES = {code: name for entries in CENSUS_COUNTIES.values() for code, name, _ in entries}
OPEN_END_DATE = '9999-12-31'
INLINE_LOCATIONS = 4
TOTAL_NOTE = 'Total is the hourly rate plus fringe, and names any fringe it leaves out.'
FEED_FILE = 'feed.xml'
FEED_DAYS = 60


# Text


def escape(value):
    return html.escape(str(value))


def link(path, text):
    return f'<a href="{escape(path)}">{escape(text)}</a>'


def count(number, noun):
    plural = f'{noun[:-1]}ies' if noun.endswith('y') else f'{noun}s'
    return f'{number:,} {noun if number == 1 else plural}'


def join_words(words):
    words = list(words)
    return ' and '.join([', '.join(words[:-1]), words[-1]] if len(words) > 1 else words)


def slugify(name):
    name = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', re.sub(r"['.]", '', name)).strip('-')


def get_state_name(code):
    """The name of a state by its USPS code or its decision number prefix."""
    return STATE_NAMES[DECISION_PREFIXES.get(code, code)]


def get_county_name(location):
    """The Census Bureau's name for a location's county, or the document's where it has no single code."""
    name = CENSUS_NAMES.get(location.get('county_fips'), location['county'])
    return re.sub(r' city$', ' City', name)


# Amounts, the same as web/format.js


def money(value):
    return f'${decimal.Decimal(str(value)).quantize(decimal.Decimal("0.01"), decimal.ROUND_HALF_UP)}'


def percent_text(fraction):
    return f'{round(float(fraction) * 100, 4):g}%'


def rate_text(wage):
    if not wage:
        return ''
    unit = wage.get('unit') or 'hour'
    return money(wage['rate']) + ('' if unit == 'hour' else f' / {unit}')


def service_text(tier):
    low, high = tier.get('service_months_min'), tier.get('service_months_max')

    def number(months):
        return months if months % 12 else months // 12

    def unit(months):
        return 'month' if months % 12 else 'year'

    def span(months):
        return f'{number(months)} {unit(months)}{"" if number(months) == 1 else "s"}'

    if high is None:
        return f'{span(low)} or more' if low else 'any service'
    if not low:
        return f'under {span(high)}'
    return f'{number(low) if unit(low) == unit(high) else span(low)} to {span(high)}'


def vacation_text(tiers):
    def benefit(tier):
        if tier.get('percentage') is not None:
            return percent_text(tier['percentage'])
        if tier.get('fixed') is not None:
            return money(tier['fixed'])
        return ' '.join(f'{tier[unit]} {unit[:-1] if tier[unit] == 1 else unit}'
                        for unit in ('weeks', 'days') if tier.get(unit) is not None)
    return f'vacation: {", ".join(f"{benefit(tier)} ({service_text(tier)})" for tier in tiers)}'


def fringe_text(wage):
    fringe = (wage or {}).get('fringe')
    if not fringe:
        return ''
    parts = []
    if fringe.get('fixed') is not None:
        parts.append(money(fringe['fixed']))
    if fringe.get('percentage') is not None:
        parts.append(percent_text(fringe['percentage']))
    parts += [f'{money(periodic["amount"])} / {periodic["period"]}' for periodic in fringe.get('periodic') or []]
    if fringe.get('vacation'):
        parts.append(vacation_text(fringe['vacation']))
    return ' + '.join(parts)


def total_text(wage):
    """The hourly rate and fringe together, naming what an hourly amount can't hold. Empty for a rate per day."""
    if not wage or (wage.get('unit') or 'hour') != 'hour':
        return ''
    rate = decimal.Decimal(str(wage['rate']))
    fringe = wage.get('fringe') or {}
    total = rate + decimal.Decimal(str(fringe.get('fixed') or 0)) + rate * decimal.Decimal(
        str(fringe.get('percentage') or 0))
    periods = dict.fromkeys(periodic['period'] for periodic in fringe.get('periodic') or [])
    others = [f'amount per {period}' for period in periods] + (['vacation'] if fringe.get('vacation') else [])
    return ' + '.join([money(total), *others])


def amount_text(wage):
    """A rate and its fringe as one amount, which is how two modifications are compared."""
    return f'{rate_text(wage)} + {fringe_text(wage) or money(0)}'


def get_part_text(location):
    """What part of its county a location covers, or nothing when it is the whole county."""
    parts = [location['area']] if location.get('area') else []
    if location.get('zone'):
        zone = location['zone']
        center = zone['center']
        parts.append(f'{zone.get("radius_min") or 0}-{zone.get("radius_max") or ""} miles from '
                     f'{center["latitude"]}, {center["longitude"]}')
    return '; '.join(parts)


def get_note(row):
    """What a row says beyond its amounts: its paid holidays and the notes of the document."""
    holidays = ((row.get('wage') or {}).get('fringe') or {}).get('holidays')
    parts = [f'Paid holidays: {", ".join(holidays)}'] if holidays else []
    if row.get('notes'):
        parts.append(row['notes'])
    return '\n'.join(parts)


def number_notes(document):
    """The document's distinct notes, numbered from 1 in the order its rows first carry them."""
    numbers = {}
    for row in document['rows']:
        if note := get_note(row):
            numbers.setdefault(note, len(numbers) + 1)
    return numbers


def get_job_text(row):
    job = row['job']
    return ': '.join(filter(None, (job['classification'], job.get('subclassification'))))


# Pages


def get_page_path(output_path, path):
    return output_path / path.strip('/') / 'index.html'


def structured_data(value):
    """A JSON-LD block. It is data and not a script, so the site's CSP, which allows no inline script, lets it be."""
    text = orjson.dumps(value).decode().replace('<', '\\u003c')
    return f'<script type="application/ld+json">{text}</script>'


def get_breadcrumbs(crumbs):
    return {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': position, 'name': name, 'item': f'{SITE_URL}{path}'}
        for position, (path, name) in enumerate(crumbs, 1)]}


def render_page(path, title, description, body, crumbs, data=(), feed=None):
    """A whole page. crumbs are the (path, name) of the pages above this one, from the state down, and feed the
    (path, name) of its RSS feed."""
    trail = [('/', 'All states'), *crumbs]
    blocks = [structured_data(value) for value in (get_breadcrumbs([*trail, (path, title)]), *data)]
    if feed:
        blocks.insert(0, f'<link rel="alternate" type="application/rss+xml" title="{escape(feed[1])}" '
                         f'href="{escape(feed[0])}">')
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<meta name="description" content="{escape(description)}">
<link rel="canonical" href="{SITE_URL}{path}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{escape(description)}">
<meta property="og:url" content="{SITE_URL}{path}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/style.css">
{chr(10).join(blocks)}
</head>
<body>
<nav aria-label="Breadcrumb">{' › '.join(link(*crumb) for crumb in trail)}</nav>
<main>
{body}
</main>
<footer>
  <p>Unofficial copy of USDOL wage determinations published on SAM.gov, where the governing document is.
  Not a government website. <a href="/">Search</a> · <a href="/about/">About</a> ·
  <a href="{REPOSITORY_URL}">GitHub repository</a></p>
</footer>
</body>
</html>
'''


def render_table(headings, rows):
    """A table of cells that are already HTML."""
    head = ''.join(f'<th>{heading}</th>' for heading in headings)
    body = '\n'.join(f'<tr>{"".join(f"<td>{cell}</td>" for cell in row)}</tr>' for row in rows)
    return f'<div class="scroll"><table>\n<thead><tr>{head}</tr></thead>\n<tbody>\n{body}\n</tbody></table></div>'


def render_links(links):
    return f'<ul class="columns">{"".join(f"<li>{link(*item)}</li>" for item in links)}</ul>'


def get_types(document):
    return sorted({name for row in document['rows'] for scope in row['scopes'] for name in scope['construction_types']})


def decision_path(document):
    return f'/decisions/{document["decision_number"]}/'


def decision_link(document):
    return link(decision_path(document), document['decision_number'])


class Places:
    """The states and counties the active documents cover, each county with its rows, and their pages' paths."""

    def __init__(self, documents):
        self.names = collections.defaultdict(dict)      # state -> county page path -> county name
        self.documents = collections.defaultdict(dict)  # county page path -> decision number -> document
        self.printed = {}                               # county page path -> the name a document prints
        self.rows = collections.defaultdict(list)       # county page path -> (document, row, types, location)
        for document in documents:
            for row in document['rows']:
                for scope in row['scopes']:
                    for location in scope['locations']:
                        path = self.get_path(location)
                        name = get_county_name(location)
                        if self.names[location['state']].setdefault(path, name) != name:
                            raise ValueError(f'{path}: both {self.names[location["state"]][path]} and {name}')
                        self.documents[path][document['decision_number']] = document
                        self.printed.setdefault(path, location['county'])
                        self.rows[path].append((document, row, scope['construction_types'], location))

    @staticmethod
    def get_path(location):
        return f'{state_path(location["state"])}{slugify(get_county_name(location))}/'

    def get_counties(self, state):
        return sorted(self.names[state].items(), key=lambda item: item[1])

    def link(self, location):
        path, name = self.get_path(location), get_county_name(location)
        return link(path, name) if path in self.documents else escape(name)


def state_path(code):
    return f'/{slugify(get_state_name(code))}/'


def get_feed(state):
    """The path and title of a state's feed."""
    return f'{state_path(state)}{FEED_FILE}', f'{get_state_name(state)} Davis-Bacon wage determinations'


def render_county(path, state, name, places, notes):
    documents = [document for _, document in sorted(places.documents[path].items())]
    state_name = get_state_name(state)
    tables = collections.defaultdict(dict)
    for document, row, types, location in places.rows[path]:
        decision = document['decision_number']
        job = escape(get_job_text(row))
        if part := get_part_text(location):
            job += f'<div class="where">{escape(part)}</div>'
        note = notes[decision].get(get_note(row))
        note = link(f'{decision_path(document)}#note-{note}', f'Note {note}') if note else ''
        for construction_type in types:
            # A dict for its order: rows the page would show the same are one
            tables[construction_type][(job, escape(rate_text(row.get('wage'))), escape(fringe_text(row.get('wage'))),
                                       escape(total_text(row.get('wage'))), decision_link(document), note)] = True
    types = sorted(tables)
    title = f'{name}, {state} prevailing wage rates (Davis-Bacon)'
    updated = max(document['publication_date'] for document in documents)
    description = (f'Current Davis-Bacon prevailing wage and fringe rates for {join_words(types)} construction in '
                   f'{name}, {state_name}, from {count(len(documents), "wage determination")}. Updated {updated}.')
    decisions = render_table(['Decision', 'Construction types', 'Restrictions', 'Modification', 'Published',
                              'Verification'], [
        (decision_link(document), escape(', '.join(get_types(document))), escape(document.get('restrictions') or ''),
         document['modification_number'], document['publication_date'], escape(document['verification']))
        for document in documents])
    search = f'/?{urllib.parse.urlencode({"s": documents[0]["state"], "c": places.printed[path]})}'
    sections = [f'<h2 id="{slugify(kind)}">{escape(kind.capitalize())} construction</h2>\n' + render_table(
        ['Classification', 'Rate', 'Fringe', 'Total', 'Decision', 'Notes'], tables[kind]) for kind in types]
    contents = ' · '.join(link(f'#{slugify(kind)}', f'{kind.capitalize()} ({len(tables[kind]):,})') for kind in types)
    body = f'''<h1>{escape(name)}, {escape(state_name)} prevailing wage rates</h1>
<p>Current Davis-Bacon rates, per hour unless marked. {TOTAL_NOTE}
{link(search, 'Search or download these records')}</p>
{decisions}
<p>{contents}</p>
{chr(10).join(sections)}'''
    return render_page(path, title, description, body, [(state_path(state), state_name)]), updated


def render_locations(locations, places, everywhere):
    """A scope's locations, or how many there are when they are the whole of every county of the decision."""
    if len(everywhere) > INLINE_LOCATIONS and not any(get_part_text(location) for location in locations) \
            and {places.get_path(location) for location in locations} == everywhere:
        return f'all {len(everywhere)} counties'
    labels = [escape(get_county_name(location) + (f' ({part})' if (part := get_part_text(location)) else ''))
              for location in locations]
    if len(labels) <= INLINE_LOCATIONS:
        return '; '.join(labels)
    return (f'<details><summary>{len(labels):,} locations</summary>'
            f'<ul>{"".join(f"<li>{label}</li>" for label in labels)}</ul></details>')


def render_changes(document):
    """What the modification changed, in the words web/app.js uses for the same thing."""
    changes = document.get('changes')
    if not changes:
        return ''
    decision, modification = changes['previous'].rsplit('.', 1)
    previous = link(f'/?doc={changes["previous"]}', f'modification {modification}' if
                    decision == document['decision_number'] else changes['previous'])
    heading = f'<h2>Changes since {previous}</h2>'
    if 'repriced' not in changes:
        return f'{heading}\n<p>Not compared, because SAM.gov changed the document layout in between.</p>'
    kinds = [(kind, changes[kind]) for kind in ('repriced', 'added', 'removed') if changes[kind]]
    if not kinds:
        return f'{heading}\n<p>No job, rate or fringe changed.</p>'
    rows = [(kind.capitalize(), escape(change['job']), escape(change['rate_identifier']),
             escape(', '.join(change.get('before', []))), escape(', '.join(change.get('after', []))))
            for kind, items in kinds for change in items]
    summary = ', '.join(f'{count(len(items), "job")} {kind}' for kind, items in kinds)
    return (f'{heading}\n<details><summary>{summary}</summary>\n'
            '<p>A job SAM.gov reworded can show as removed and added.</p>\n'
            f'{render_table(["Change", "Classification", "Identifier", "Before", "After"], rows)}</details>')


def get_standing(document, newest_modification, by_decision):
    """A warning for a document that isn't the current word of its decision, as HTML."""
    if document['active']:
        return ''
    if newest_modification > document['modification_number']:
        text = (f'Modification {newest_modification} is newer, but its records are not available here. '
                'See SAM.gov for the current rates.')
        return f'<p class="warning">{text}</p>'
    replacement = by_decision.get(next_year_decision_number(document['decision_number']))
    following = f'{decision_link(replacement)} replaces it.' if replacement else \
        "See the counties' pages for the current rates."
    return f'<p class="warning">This decision is no longer active. {following}</p>'


def render_decision(document, places, notes, history, by_decision):
    """history is the (modification number, publication date) of each modification held, newest first."""
    decision = document['decision_number']
    path = decision_path(document)
    counties = {places.get_path(location): location for row in document['rows'] for scope in row['scopes']
                for location in scope['locations']}
    state = next(iter(counties.values()))['state']
    state_name = get_state_name(state)
    names = sorted(get_county_name(location) for location in counties.values())
    types = get_types(document)
    where = names[0] if len(names) == 1 else count(len(names), 'county')
    title = f'{decision}: {state_name} Davis-Bacon wage determination'
    description = (f'Davis-Bacon general decision {decision}, modification {document["modification_number"]}, '
                   f'published {document["publication_date"]}: {join_words(types)} construction rates and fringes for '
                   f'{where} in {state_name}.')
    rows = []
    for row in document['rows']:
        scopes = ''.join(f'<div>{escape(", ".join(scope["construction_types"]))}: '
                         f'{render_locations(scope["locations"], places, set(counties))}</div>'
                         for scope in row['scopes'])
        note = notes.get(get_note(row))
        rows.append((escape(get_job_text(row)), escape(row.get('rate_identifier') or ''),
                     escape(rate_text(row.get('wage'))), escape(fringe_text(row.get('wage'))),
                     escape(total_text(row.get('wage'))), f'<div class="where">{scopes}</div>',
                     link(f'#note-{note}', f'Note {note}') if note else ''))
    fields = [('Modification', str(document['modification_number'])), ('Published', document['publication_date']),
              ('Construction types', ', '.join(types)), ('Verification', document['verification']),
              ('Restrictions', document.get('restrictions'))]
    for wage in document.get('minimum_wages') or []:
        effective = wage.get('effective') or {}
        end = effective.get('end_date')
        dates = f', from {effective["start_date"]}' if effective.get('start_date') else ''
        dates += f' to {end}' if end and end != OPEN_END_DATE else ''
        fields.append(('Minimum wage', f'{wage["order"]}: {money(wage["rate"])} per hour{dates}'))
    listed = ''.join(f'<dt>{name}</dt><dd>{escape(value)}</dd>' for name, value in fields if value)
    modifications = ''.join(f'<li>{link(f"/?doc={decision}.{number}", f"Modification {number}")}, {date}</li>'
                            for number, date in history)
    noted = ''.join(f'<li id="note-{number}" value="{number}"><div class="notes">{escape(note)}</div></li>'
                    for note, number in notes.items())
    noted = f'<h2>Notes</h2>\n<ol>{noted}</ol>' if noted else ''
    source = f'https://sam.gov/wage-determination/{decision}/{document["modification_number"]}'
    county_list = ''.join(f'<li>{places.link(location)}</li>' for location in
                          sorted(counties.values(), key=get_county_name))
    body = f'''<h1>Wage determination {decision}, {escape(state_name)}</h1>
{get_standing(document, max(number for number, _ in history), by_decision)}
<p>{link(source, 'View on SAM.gov')} · {link(f'/?doc={document["key"]}', 'Filter or download these records')}</p>
<dl class="fields">{listed}</dl>
<h2>Counties</h2>
<ul class="columns">{county_list}</ul>
{render_changes(document)}
<h2>Rates</h2>
<p>{TOTAL_NOTE}</p>
{render_table(['Classification', 'Identifier', 'Rate', 'Fringe', 'Total', 'Applies to', 'Notes'], rows)}
{noted}
<h2>Modifications</h2>
<ul>{modifications}</ul>'''
    return render_page(path, title, description, body, [(state_path(state), state_name)])


def get_dataset(name, description, url, generated, **others):
    return {'@context': 'https://schema.org', '@type': 'Dataset', 'name': name, 'description': description, 'url': url,
            'license': DATA_LICENSE_URL, 'isAccessibleForFree': True, 'creator': PUBLISHER, 'publisher': PUBLISHER,
            'dateModified': generated, **others}


def render_state(state, places, documents, downloads, generated):
    """documents are the state's active ones, by decision number."""
    name = get_state_name(state)
    path = state_path(state)
    counties = places.get_counties(state)
    updated = max(document['publication_date'] for document in documents)
    title = f'{name} prevailing wage rates by county (Davis-Bacon)'
    description = (f'Current Davis-Bacon prevailing wage determinations for {name}: rates and fringe benefits for '
                   f'{count(len(counties), "county")} from {count(len(documents), "active decision")}. '
                   f'Updated {updated}.')
    decisions = render_table(['Decision', 'Construction types', 'Counties', 'Modification', 'Published'], [
        (decision_link(document), escape(', '.join(get_types(document))),
         len({location['county'] for row in document['rows'] for scope in row['scopes']
              for location in scope['locations']}),
         document['modification_number'], document['publication_date']) for document in documents])
    prefix = documents[0]['state']
    formats = [(suffix, label, media) for suffix, label, media in (
        ('jsonl.gz', 'JSON Lines', 'application/gzip'), ('parquet', 'Parquet', 'application/vnd.apache.parquet'))
        if suffix in downloads.get(prefix, {})]
    files = ' · '.join(link(f'/downloads/{downloads[prefix][suffix]["file"]}', label) for suffix, label, _ in formats)
    files = f' · Download every record: {files}' if files else ''
    feed = get_feed(state)
    body = f'''<h1>{escape(name)} prevailing wage rates</h1>
<p>Davis-Bacon wage determinations. {link(f'/?s={prefix}', f'Search {name}')}{files} · {link(feed[0], 'RSS feed')}</p>
<h2>Counties</h2>
{render_links(counties)}
<h2>Active decisions</h2>
{decisions}'''
    dataset = get_dataset(
        f'{name} Davis-Bacon wage determinations',
        f'Every prevailing wage and fringe rate in the USDOL Davis-Bacon wage determinations for {name}, by county, '
        'construction type and job classification, parsed from the documents on SAM.gov.',
        f'{SITE_URL}{path}', generated, spatialCoverage=name,
        # The release's own addresses, since the site's file names change with their content
        distribution=[{'@type': 'DataDownload', 'encodingFormat': media, 'name': label,
                       'contentUrl': f'{REPOSITORY_URL}/releases/latest/download/{prefix}.{suffix}'}
                      for suffix, label, media in formats])
    return render_page(path, title, description, body, [], [dataset], feed), updated


def fill_home(text, states, generated):
    """The search page with the links to the states and the structured data in place of their markers."""
    website = {'@context': 'https://schema.org', '@type': 'WebSite', 'name': SITE_NAME, 'url': f'{SITE_URL}/'}
    dataset = get_dataset(
        'USDOL Davis-Bacon wage determinations',
        'Every prevailing wage and fringe rate in the active USDOL Davis-Bacon wage determinations and their earlier '
        'modifications, by county, construction type and job classification, parsed from the documents on SAM.gov and '
        'updated as they change.',
        f'{SITE_URL}/', generated, spatialCoverage='United States', sameAs=f'{REPOSITORY_URL}/releases/latest',
        keywords=['Davis-Bacon', 'prevailing wage', 'wage determination', 'construction', 'fringe benefits'])
    replacements = {STATES_MARKER: render_links((state_path(state), get_state_name(state)) for state in states),
                    HEAD_MARKER: f'{structured_data(website)}\n{structured_data(dataset)}'}
    for marker, content in replacements.items():
        if text.count(marker) != 1:
            raise ValueError(f'index.html must have {marker} once')
        text = text.replace(marker, content)
    return text


def render_sitemap(pages):
    """pages maps each path to the date it last changed, or None."""
    entries = '\n'.join(f'<url><loc>{SITE_URL}{path}</loc>{f"<lastmod>{date}</lastmod>" if date else ""}</url>'
                        for path, date in pages.items())
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f'{entries}\n</urlset>\n')


def render_feed(path, title, description, page_path, items, generated):
    """An RSS feed. items are (title, path, description, publication date, id), and page_path the page it belongs to."""
    def date_text(value):
        return email.utils.format_datetime(value, usegmt=True)

    entries = []
    for name, target, text, published, guid in items:
        # At noon, since midnight UTC is the day before in every state
        date = datetime.datetime.combine(datetime.date.fromisoformat(published), datetime.time(12), datetime.UTC)
        entries.append(f'<item><title>{escape(name)}</title><link>{escape(SITE_URL + target)}</link>'
                       f'<description>{escape(text)}</description><pubDate>{date_text(date)}</pubDate>'
                       f'<guid isPermaLink="false">{escape(guid)}</guid></item>\n')
    built = datetime.datetime.fromisoformat(generated).astimezone(datetime.UTC)
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
<title>{escape(title)}</title>
<link>{SITE_URL}{page_path}</link>
<atom:link href="{SITE_URL}{path}" rel="self" type="application/rss+xml"/>
<description>{escape(description)}</description>
<language>en-us</language>
<lastBuildDate>{date_text(built)}</lastBuildDate>
{"".join(entries)}</channel>
</rss>
'''


def write_feeds(output_path, summaries, generated):
    """Write the feeds of the modifications published in the last FEED_DAYS days, newest first.

    summaries are build_website's, of every document. A state has a feed when it has a page, which takes an active
    document. One day can bring over a thousand modifications, so the national feed only counts them, and an item's id
    holds the count: when more turn up under the same date, readers see a new item.
    """
    since = (datetime.date.fromisoformat(generated[:10]) - datetime.timedelta(days=FEED_DAYS)).isoformat()
    published = {summary['state']: [] for summary in summaries if summary['active']}
    for summary in summaries:
        if 'file' in summary and summary['state'] in published and summary['published'] >= since:
            published[summary['state']].append(summary)
    counted = []
    for state, documents in published.items():
        documents.sort(key=lambda summary: summary['key'])
        documents.sort(key=lambda summary: summary['published'], reverse=True)
        items = []
        for summary in documents:
            decision, modification = summary['key'].rsplit('.', 1)
            items.append((f'{decision} modification {modification}: {join_words(summary["types"])}',
                          f'/?doc={summary["key"]}', f'Counties: {", ".join(summary["counties"])}',
                          summary['published'], summary['key']))
        path, title = get_feed(state)
        text = render_feed(path, title, f'New modifications of the wage determinations for {get_state_name(state)}.',
                           state_path(state), items, generated)
        (output_path / path.strip('/')).write_text(text, encoding='utf-8')
        for date, number in collections.Counter(summary['published'] for summary in documents).items():
            counted.append((f'{get_state_name(state)}: {count(number, "modification")} published {date}',
                            state_path(state), 'See the state\'s feed or page for each one.', date,
                            f'{state}-{date}-{number}'))
    counted.sort(key=lambda item: item[0])
    counted.sort(key=lambda item: item[3], reverse=True)
    text = render_feed(f'/{FEED_FILE}', SITE_NAME, 'New modifications of wage determinations, counted by state and '
                       'date. Each state page has a feed that lists them.', '/', counted, generated)
    (output_path / FEED_FILE).write_text(text, encoding='utf-8')


def write_pages(output_path, documents, entries, downloads, generated):
    """Write every static page and the sitemap into output_path, which already holds the files of web/.

    documents are the latest one with records of each decision, in the folded form, and entries the manifest's, by key.
    """
    documents = sorted(documents, key=lambda document: document['decision_number'])
    by_decision = {document['decision_number']: document for document in documents}
    active = [document for document in documents if document['active']]
    places = Places(active)
    notes = {decision: number_notes(document) for decision, document in by_decision.items()}
    history = collections.defaultdict(list)
    for entry in entries.values():
        if entry['outcome'] != 'missing':
            history[entry['decision_number']].append(
                (entry['modification_number'], entry.get('publication_date') or ''))
    states = sorted(places.names, key=get_state_name)

    def write(path, content):
        page_path = get_page_path(output_path, path)
        if page_path.exists():
            raise ValueError(f'{path}: two pages have this address')
        page_path.parent.mkdir(parents=True, exist_ok=True)
        page_path.write_text(content, encoding='utf-8')

    pages = {'/': generated[:10], '/about/': None}
    for state in states:
        state_documents = [document for document in active
                           if DECISION_PREFIXES.get(document['state'], document['state']) == state]
        content, pages[state_path(state)] = render_state(state, places, state_documents, downloads, generated)
        write(state_path(state), content)
        for path, name in places.get_counties(state):
            content, pages[path] = render_county(path, state, name, places, notes)
            write(path, content)
    for decision, document in by_decision.items():
        path = decision_path(document)
        write(path, render_decision(document, places, notes[decision], sorted(history[decision], reverse=True),
                                    by_decision))
        pages[path] = document['publication_date']
    home_path = output_path / 'index.html'
    home_path.write_text(fill_home(home_path.read_text(encoding='utf-8'), states, generated), encoding='utf-8')
    (output_path / 'sitemap.xml').write_text(render_sitemap(pages), encoding='utf-8')
    return pages
