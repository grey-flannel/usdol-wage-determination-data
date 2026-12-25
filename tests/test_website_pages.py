"""The website's static pages: every active decision and county has one, their links resolve, and they say what the
records say."""

import copy
import html
import json
import pathlib
import re
import shutil
import subprocess  # noqa: S404 - runs node over the site's own scripts
import xml.etree.ElementTree as ElementTree  # noqa: S405 - reads the feeds the build wrote

import orjson
import pytest

from build_website import WEB_PATH, build_website
from website_pages import (SITE_URL, fringe_text, get_county_name, get_page_path, get_standing, money, rate_text,
                           slugify, structured_data, total_text, write_feeds, write_pages)
from test_refresh import read_records
from test_website import dataset  # noqa: F401 - a fixture

REDIRECT_PATH = pathlib.Path(__file__).parent.parent / 'infra' / 'redirect-www.js'
needs_node = pytest.mark.skipif(shutil.which('node') is None, reason='needs node')


@pytest.fixture
def site(dataset, tmp_path):  # noqa: F811
    build_website(dataset, tmp_path / 'site')
    return tmp_path / 'site'


def run_node(script, path, value):
    (path / 'script.mjs').write_text(script)
    return json.loads(subprocess.run(  # noqa: S603
        ['node', 'script.mjs'], cwd=path, input=json.dumps(value), text=True,  # noqa: S607
        capture_output=True, check=True).stdout)


def test_every_active_county_shows_its_rates_and_every_decision_has_a_page(dataset, site):  # noqa: F811
    for state, name in (('AL', 'alabama'), ('NM', 'new-mexico'), ('NY', 'new-york')):
        pages = {}
        for record in read_records(dataset, state):
            assert (site / 'decisions' / record['decision_number'] / 'index.html').exists()
            if not record['active']:
                continue
            county = get_county_name(record['location'])
            path = site / name / slugify(county) / 'index.html'
            text = pages.setdefault(path, path.read_text())
            assert html.escape(record['job']['classification']) in text
            assert f'<td>{rate_text(record.get("wage"))}</td>' in text
            assert f'<td>{total_text(record.get("wage"))}</td>' in text
            assert html.escape(record.get('restrictions') or '') in text
            assert f'<td>{html.escape(fringe_text(record.get("wage")))}</td>' in text
        assert pages
        state_page = (site / name / 'index.html').read_text()
        assert all(f'href="/{path.parent.relative_to(site)}/"' in state_page for path in pages)


def test_the_sitemap_lists_every_page_and_every_link_resolves(site):
    addresses = re.findall(r'<loc>([^<]+)</loc>', (site / 'sitemap.xml').read_text())
    listed = {get_page_path(site, address.removeprefix(SITE_URL)) for address in addresses}
    pages = set(site.rglob('*.html'))
    assert len(addresses) == len(listed)
    assert listed == pages - {site / '404.html'}
    titles = [re.search(r'<title>(.*?)</title>', page.read_text())[1] for page in listed]
    assert len(titles) == len(set(titles))
    for address in addresses:
        text = get_page_path(site, address.removeprefix(SITE_URL)).read_text()
        assert f'<link rel="canonical" href="{address}">' in text
        assert re.search(r'<meta name="description" content="[^"]+">', text)
    for page in pages:
        text = page.read_text()
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text):
            assert orjson.loads(block)['@context'] == 'https://schema.org'
        for target in re.findall(r'href="(/[^"]*|#[^"]*)"', text):
            address, _, fragment = html.unescape(target).partition('#')
            address = address.partition('?')[0]
            file = page if not address else site / address.strip('/')
            file = file / 'index.html' if file.is_dir() else file
            assert file.is_file(), f'{page}: {target}'
            assert not fragment or f'id="{fragment}"' in file.read_text(), f'{page}: {target}'


def test_a_decision_that_left_the_index_keeps_a_page_that_says_so(dataset, site, tmp_path):  # noqa: F811
    entries = orjson.loads((dataset / 'manifest.json').read_bytes())['documents']
    index = orjson.loads((site / 'data' / 'active.json').read_bytes())
    documents = [orjson.loads((site / 'data' / 'documents' / summary['file']).read_bytes())
                 for summary in index['documents']]
    old = next(document for document in documents if document['state'] == 'NM')
    new = copy.deepcopy(old)
    old['active'] = False
    new['decision_number'], new['modification_number'] = 'NM20270044', 0
    entries['NM20270044.0'] = {'decision_number': 'NM20270044', 'modification_number': 0, 'outcome': 'parsed',
                               'publication_date': '2027-01-01'}
    output = tmp_path / 'next-year'
    shutil.copytree(WEB_PATH, output)
    write_pages(output, [*documents, new], entries, index['downloads'], index['generated'])
    text = (output / 'decisions' / 'NM20260044' / 'index.html').read_text()
    assert 'no longer active' in text
    assert '<a href="/decisions/NM20270044/">NM20270044</a> replaces it' in text
    assert 'NM20260044' not in (output / 'new-mexico' / 'index.html').read_text()
    assert 'Modification 9 is newer' in get_standing(old, 9, {})


def read_feed(path):
    channel = ElementTree.parse(path).getroot().find('channel')  # noqa: S314
    return [{field.tag: field.text for field in item} for item in channel.findall('item')]


def test_feeds_list_new_modifications_by_state_and_count_them_nationally(tmp_path):
    def summary(key, published, **others):
        return {'key': key, 'state': key[:2], 'published': published, 'active': True, 'types': ['Building', 'Heavy'],
                'counties': ["Prince George's", 'Kent & Co'], 'file': f'{key}.json', **others}

    summaries = [summary('CT20260001.3', '2026-12-10', active=False), summary('CT20260001.4', '2026-12-17'),
                 summary('CT20260002.1', '2026-12-17'), summary('CT20260003.0', '2026-01-02'),
                 summary('CM20260002.1', '2026-12-17')]
    # Missing on SAM.gov, so there is nothing to show
    summaries.append({'key': 'CT20260009.1', 'state': 'CT', 'active': False, 'outcome': 'missing'})
    for name in ('connecticut', 'northern-mariana-islands'):
        (tmp_path / name).mkdir()
    write_feeds(tmp_path, summaries, '2026-12-25T20:16:32+00:00')
    items = read_feed(tmp_path / 'connecticut' / 'feed.xml')
    assert [item['guid'] for item in items] == ['CT20260001.4', 'CT20260002.1', 'CT20260001.3']
    assert items[0] == {
        'title': 'CT20260001 modification 4: Building and Heavy', 'link': f'{SITE_URL}/?doc=CT20260001.4',
        'description': "Counties: Prince George's, Kent & Co", 'pubDate': 'Thu, 17 Dec 2026 12:00:00 GMT',
        'guid': 'CT20260001.4'}
    assert [(item['title'], item['guid']) for item in read_feed(tmp_path / 'feed.xml')] == [
        ('Connecticut: 2 modifications published 2026-12-17', 'CT-2026-12-17-2'),
        ('Northern Mariana Islands: 1 modification published 2026-12-17', 'CM-2026-12-17-1'),
        ('Connecticut: 1 modification published 2026-12-10', 'CT-2026-12-10-1')]


def test_document_text_cannot_become_markup():
    assert '</script>' not in structured_data({'name': '</script><b>'}).removesuffix('</script>')


def test_counties_take_their_census_names():
    assert get_county_name({'county': 'Richmond', 'county_fips': '51760'}) == 'Richmond City'
    assert get_county_name({'county': 'Richmond', 'county_fips': '51159'}) == 'Richmond County'
    assert get_county_name({'county': 'Valdez-Cordova'}) == 'Valdez-Cordova'
    assert slugify("Prince George's County") == 'prince-georges-county'
    assert slugify('Bayamón Municipio') == 'bayamon-municipio'


FORMAT_SCRIPT = """
import { readFileSync } from 'node:fs';
import { fringeText, money, rateText, totalText } from './format.mjs';
const { wages, amounts } = JSON.parse(readFileSync(0, 'utf8'));
const shown = wages.map((wage) => [rateText(wage), fringeText(wage), totalText(wage)]);
process.stdout.write(JSON.stringify([shown, amounts.map(money)]));
"""


@needs_node
def test_amounts_read_the_same_on_the_static_pages_and_the_search_page(dataset, tmp_path):  # noqa: F811
    wages = [record.get('wage') for state in ('AL', 'NM', 'NY') for record in read_records(dataset, state)]
    tiers = [{'percentage': '0.06', 'service_months_max': 60}, {'percentage': '0.08', 'service_months_min': 60},
             {'weeks': 1, 'service_months_min': 6, 'service_months_max': 12}, {'fixed': '1.5'},
             {'weeks': 2, 'days': 1, 'service_months_min': 12, 'service_months_max': 60},
             {'days': 3, 'service_months_min': 18, 'service_months_max': 24}]
    wages += [None, {'rate': '400', 'unit': 'day', 'fringe': {
        'percentage': '0.0825', 'periodic': [{'amount': '12.5', 'period': 'week'}], 'vacation': tiers}}]
    wages += [{'rate': '0.125', 'fringe': {'fixed': '0.1', 'percentage': '0.0825'}}, {'rate': '69.43', 'fringe': {
        'fixed': '38.435', 'percentage': '0.08', 'periodic': [{'amount': '12.5', 'period': 'week'}],
        'vacation': tiers}}]
    assert total_text(wages[-1]) == '$113.42 + amount per week + vacation'
    assert total_text({'rate': '400', 'unit': 'day'}) == ''
    amounts = ['46.09', '7', '0.5', '1234.10']
    shutil.copy(WEB_PATH / 'format.js', tmp_path / 'format.mjs')
    shown, written = run_node(FORMAT_SCRIPT, tmp_path, {'wages': wages, 'amounts': amounts})
    assert shown == [[rate_text(wage), fringe_text(wage), total_text(wage)] for wage in wages]
    assert written == [money(amount) for amount in amounts]


@needs_node
def test_addresses_are_redirected_once_and_read_from_their_index(tmp_path):
    script = REDIRECT_PATH.read_text().replace('${domain}', 'example.com') + """
import { readFileSync } from 'node:fs';
const requests = JSON.parse(readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(requests.map(([host, uri, querystring]) => {
  const result = handler({ request: { uri, querystring, headers: { host: { value: host } } } });
  return result.statusCode ? result.headers.location.value : result.uri;
})));
"""
    query = {'s': {'value': 'CT'}}
    assert run_node(script, tmp_path, [
        ['example.com', '/', query], ['example.com', '/connecticut/', {}], ['example.com', '/app.js', {}],
        ['example.com', '/data/documents/CT/CT20260001.4.0123.json', {}], ['example.com', '/connecticut', query],
        ['www.example.com', '/connecticut', query], ['www.example.com', '/', {}],
    ]) == ['/index.html', '/connecticut/index.html', '/app.js', '/data/documents/CT/CT20260001.4.0123.json',
           'https://example.com/connecticut/?s=CT', 'https://example.com/connecticut/?s=CT', 'https://example.com/']
