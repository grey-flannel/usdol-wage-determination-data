"""The search website built from a data set: its document files hold every record, and its indexes find them."""

import collections
import csv
import gzip
import io
import shutil
import subprocess  # noqa: S404 - runs node over the page's own records module

import orjson
import pytest

from usdol_wage_determination_model import TUPLE_COLUMNS, WageDetermination

from build_website import DOCUMENT_FIELDS, WEB_PATH, build_website
from refresh import refresh
from test_refresh import NOW, read_records, three_states


@pytest.fixture
def dataset(tmp_path):
    fake = three_states()
    # NY20260002.0 and .1 are missing on SAM.gov, so the data set has documents with no records
    refresh(tmp_path / 'dataset', fake.client(), now=NOW, log=lambda _: None)
    return tmp_path / 'dataset'


def expand(document):
    """The records a document file stands for, rebuilt as the model writes them."""
    shared = {name: document[name] for name in DOCUMENT_FIELDS if name in document}
    for row in document['rows']:
        row = dict(row)
        scopes = row.pop('scopes')
        provenance = dict(document['provenance'])
        if 'source_lines' in row:
            provenance['source_lines'] = row.pop('source_lines')
        for scope in scopes:
            ids = iter(scope['ids'])
            for construction_type in scope['construction_types']:
                for location in scope['locations']:
                    yield {'id': f'{document["key"]}-{next(ids)}', **shared, **row,
                           'construction_type': construction_type, 'location': location, 'provenance': provenance}


def canonical(records):
    return collections.Counter(orjson.dumps(record, option=orjson.OPT_SORT_KEYS) for record in records)


def read_json(path):
    return orjson.loads(path.read_bytes())


def test_document_files_hold_every_record_and_the_index_finds_them(dataset, tmp_path):
    site = tmp_path / 'site'
    build_website(dataset, site)
    assert (site / 'index.html').exists()
    manifest = read_json(dataset / 'manifest.json')
    every = read_json(site / 'data' / 'all.json')
    active = read_json(site / 'data' / 'active.json')
    assert [d['key'] for d in every['documents']] == sorted(manifest['documents'])
    assert [d['key'] for d in active['documents']] == ['AL20260001.1', 'NM20260044.1', 'NY20260002.2']
    for state in ('AL', 'NM', 'NY'):
        records = read_records(dataset, state)
        expanded = []
        for summary in every['documents']:
            if summary['state'] != state or 'file' not in summary:
                continue
            document = read_json(site / 'data' / 'documents' / summary['file'])
            document_records = list(expand(document))
            assert len(document_records) == summary['records'] == manifest['documents'][summary['key']]['record_count']
            assert {every['counties'][i] for i in summary['counties']} == \
                {r['location']['county'] for r in document_records}
            assert {every['classifications'][i] for i in summary['classifications']} == \
                {r['job']['classification'] for r in document_records}
            expanded += document_records
        assert canonical(expanded) == canonical(records)
    missing = {d['key']: d for d in every['documents'] if 'file' not in d}
    assert set(missing) == {'NY20260002.0', 'NY20260002.1'}
    assert {d['outcome'] for d in missing.values()} == {'missing'}


def test_the_gzipped_site_holds_the_same_data(dataset, tmp_path):
    build_website(dataset, tmp_path / 'plain')
    build_website(dataset, tmp_path / 'gzipped', compress=True)
    plain = sorted(path.relative_to(tmp_path / 'plain') for path in (tmp_path / 'plain').rglob('*') if path.is_file())
    for name in plain:
        content = (tmp_path / 'gzipped' / name).read_bytes()
        if name.parts[0] == 'data':
            content = gzip.decompress(content)
        assert content == (tmp_path / 'plain' / name).read_bytes()


def test_a_document_whose_records_disagree_on_a_shared_field_fails(dataset, tmp_path):
    records = read_records(dataset, 'NM')
    records[-1]['publication_date'] = '2020-01-01'
    with gzip.open(dataset / 'records' / 'NM.jsonl.gz', 'wb') as records_file:
        records_file.write(b''.join(orjson.dumps(record) + b'\n' for record in records))
    with pytest.raises(ValueError, match='differ in publication_date'):
        build_website(dataset, tmp_path / 'site')


def test_every_state_file_is_offered_for_download(dataset, tmp_path):
    site = tmp_path / 'site'
    build_website(dataset, site)
    downloads = read_json(site / 'data' / 'active.json')['downloads']
    assert sorted(downloads) == ['AL', 'NM', 'NY']
    for state, files in downloads.items():
        for suffix in ('jsonl.gz', 'parquet'):
            content = (site / 'downloads' / files[suffix]['file']).read_bytes()
            assert content == (dataset / 'records' / f'{state}.{suffix}').read_bytes()
            assert files[suffix]['size'] == len(content)


FILTER_SCRIPT = """
import { readFileSync } from 'node:fs';
import { isInEffect, matchCounties, narrowRows } from './filters.mjs';
import { expandRecords } from './records.mjs';
const document = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const filter = JSON.parse(process.argv[3]);
const names = [...new Set(document.rows.flatMap((row) => row.scopes.flatMap((s) => s.locations.map((l) => l.county))))];
const counties = matchCounties(names, filter.county);
const rows = narrowRows(document.rows, { counties, type: filter.type, terms: filter.terms });
const old = { published: '2026-05-18', end: '2026-12-10' };
process.stdout.write(JSON.stringify({
  records: expandRecords({ ...document, rows }),
  counties: ['kent', 'Ken', ' ', 'x'].map((text) => matchCounties(['Kent', 'Kenton', 'York'], text))
    .map((names) => names && [...names]),
  effective: ['2026-05-17', '2026-05-18', '2026-12-09', '2026-12-10'].map((date) => isInEffect(old, date)),
}));
"""


@pytest.mark.skipif(shutil.which('node') is None, reason='needs node')
def test_a_filtered_document_keeps_exactly_the_matching_records(dataset, tmp_path):
    site = tmp_path / 'site'
    build_website(dataset, site)
    for name in ('records', 'filters'):
        shutil.copy(WEB_PATH / f'{name}.js', tmp_path / f'{name}.mjs')
    (tmp_path / 'filter.mjs').write_text(FILTER_SCRIPT)
    summary = next(d for d in read_json(site / 'data' / 'active.json')['documents'] if d['state'] == 'NY')
    records = [record for record in read_records(dataset, 'NY') if record['active']]
    for query in ({'county': 'albany', 'type': 'heavy', 'terms': ['laborer']},
                  {'county': 'Sara', 'type': '', 'terms': []},
                  {'county': '', 'type': 'building', 'terms': []}):
        output = orjson.loads(subprocess.run(  # noqa: S603
            ['node', 'filter.mjs', str(site / 'data' / 'documents' / summary['file']), orjson.dumps(query)],  # noqa: S607
            cwd=tmp_path, capture_output=True, check=True).stdout)
        expected = [record for record in records
                    if record['location']['county'].lower().startswith(query['county'].lower())
                    and query['type'] in ('', record['construction_type'])
                    and all(term in record['job']['classification'].lower() for term in query['terms'])]
        assert 0 < len(expected) < len(records)
        # Whole records, so each one still has its own id
        assert canonical(output['records']) == canonical(expected)
    assert output['counties'] == [['kent'], ['kent', 'kenton'], None, []]
    assert output['effective'] == [False, True, True, False]


# The page's records module, run under node: a document file's records as JSON Lines and as CSV
NODE_SCRIPT = """
import { readFileSync } from 'node:fs';
import { expandRecords, toCsv, toJsonLines } from './records.mjs';
const records = expandRecords(JSON.parse(readFileSync(process.argv[2], 'utf8')));
process.stdout.write(JSON.stringify({ jsonl: toJsonLines(records), csv: toCsv(records) }));
"""


@pytest.mark.skipif(shutil.which('node') is None, reason='needs node')
def test_the_page_writes_a_documents_records_as_the_release_does(dataset, tmp_path):
    site = tmp_path / 'site'
    build_website(dataset, site)
    shutil.copy(WEB_PATH / 'records.js', tmp_path / 'records.mjs')
    (tmp_path / 'expand.mjs').write_text(NODE_SCRIPT)
    summaries = [d for d in read_json(site / 'data' / 'all.json')['documents'] if 'file' in d]
    assert summaries
    for summary in summaries:
        released = [line + b'\n' for line in gzip.decompress(
            (dataset / 'records' / f'{summary["state"]}.jsonl.gz').read_bytes()).splitlines()
            if orjson.loads(line)['decision_number'] + '.' + str(orjson.loads(line)['modification_number'])
            == summary['key']]
        # node from PATH, over the test's own files
        output = orjson.loads(subprocess.run(  # noqa: S603
            ['node', 'expand.mjs', str(site / 'data' / 'documents' / summary['file'])],  # noqa: S607
            cwd=tmp_path, capture_output=True, check=True).stdout)
        lines = output['jsonl'].encode().splitlines(keepends=True)
        # The same records, written byte for byte as the release writes them, though grouped by row
        assert collections.Counter(lines) == collections.Counter(released)
        expected = io.StringIO()
        writer = csv.writer(expected)
        writer.writerow(TUPLE_COLUMNS)
        writer.writerows(WageDetermination(**orjson.loads(line)).model_dump_tuple() for line in lines)
        assert output['csv'] == expected.getvalue()
