"""The refresh pipeline, end to end over real documents, with SAM.gov faked at the HTTP boundary."""

import datetime
import gzip
import hashlib
import re
from pathlib import Path

import httpx
import orjson
import pyarrow.parquet
import pytest

from usdol_wage_determination_model import WageDetermination

import refresh as refresh_module
from dataset import RELEASE_FOOTER
from file_issues import get_issues, plan_actions
from parse_document import get_construction_types, get_counties
from refresh import DatasetError, parse_document_entry, refresh
from sam_client import SamClient, SamError


documents_path = Path(__file__).parent / 'documents'
statewide_path = Path(__file__).parent / 'statewide'


def read_document(key, path=documents_path):
    return (path / f'{key}.txt').read_text()


@pytest.fixture(autouse=True)
def no_committed_reviews(tmp_path_factory, monkeypatch):
    # The fake documents aren't the reviewed ones, so a committed review of the same key would fail them
    monkeypatch.setattr(refresh_module, 'DEFAULT_REVIEWS', tmp_path_factory.mktemp('no-reviews'))


NM_MOD_1 = read_document('NM20260044.1')
# An earlier modification of the same decision: the real document with an earlier publication date
NM_MOD_0 = NM_MOD_1.replace('NM20260044 05/18/2026', 'NM20260044 01/05/2026')
NY_MOD_2 = read_document('NY20260002.2')
TX_2022_MOD_1 = read_document('TX20220249.1')
TX_2023_MOD_0 = read_document('TX20230249.0')
# A legacy statewide decision, whose header names no counties, and its flat successor, which names them
AL_MOD_0 = read_document('AL20260001.0', statewide_path)
AL_MOD_1 = read_document('AL20260001.1', statewide_path)


def index_entry(decision_number, revision_number, document, drop_county=None):
    """A search result as SAM.gov's active index gives it, describing the document's header."""
    counties = [c for c in get_counties(decision_number[:2], document) if c != drop_county]
    return {
        'fullReferenceNumber': decision_number,
        'revisionNumber': revision_number,
        'modifiedDate': '2026-05-18T00:00:00-04:00',
        'constructionTypes': [t.capitalize() for t in get_construction_types(document)],
        'location': {'state': {'code': decision_number[:2], 'counties': [{'value': c} for c in counties]}},
    }


class FakeSam:
    """Serves an index and documents the way SAM.gov's API does, and records what was asked for."""

    def __init__(self, index, documents):
        self.index = index
        self.documents = documents
        self.requests = []

    def handle(self, request):
        self.requests.append(request.url.path)
        if request.url.path == '/api/prod/sgs/v1/search':
            page = int(request.url.params['page'])
            # Like SAM.gov, the empty page past the end reports a total of 0
            results = self.index if page == 0 else []
            return httpx.Response(200, json={'_embedded': {'results': results},
                                             'page': {'totalElements': len(results)}})
        match = re.fullmatch(r'/api/prod/wdol/v1/wd/([A-Z0-9]+)/([0-9]+)', request.url.path)
        document = self.documents.get(f'{match[1]}.{match[2]}') if match else None
        if document is None:
            return httpx.Response(404)
        return httpx.Response(200, json={'document': document, 'active': True})

    def client(self):
        return SamClient(httpx.Client(transport=httpx.MockTransport(self.handle)), interval=0, sleep=lambda _: None)

    def document_requests(self):
        return [path.removeprefix('/api/prod/wdol/v1/wd/') for path in self.requests if '/wd/' in path]


def run(dataset_path, fake):
    return refresh(dataset_path, fake.client(), log=lambda _: None)


def read_records(dataset_path, state):
    with gzip.open(dataset_path / 'records' / f'{state}.jsonl.gz') as records_file:
        return [orjson.loads(line) for line in records_file]


def read_json(path):
    return orjson.loads(path.read_bytes())


def record_files(dataset_path):
    return {path.name: path.read_bytes() for path in sorted((dataset_path / 'records').iterdir())}


@pytest.fixture
def fake():
    return FakeSam(
        [index_entry('NM20260044', 1, NM_MOD_1), index_entry('NY20260002', 2, NY_MOD_2)],
        {'NM20260044.0': NM_MOD_0, 'NM20260044.1': NM_MOD_1, 'NY20260002.2': NY_MOD_2},
    )


def test_first_run_fetches_everything_and_writes_valid_records(tmp_path, fake):
    manifest = run(tmp_path, fake)
    assert sorted(fake.document_requests()) == ['NM20260044/0', 'NM20260044/1', 'NY20260002/0',
                                                'NY20260002/1', 'NY20260002/2']
    assert (tmp_path / 'documents' / 'NY' / 'NY20260002.2.txt').read_text(newline='') == NY_MOD_2
    for state in ('NM', 'NY'):
        records = read_records(tmp_path, state)
        for record in records:
            WageDetermination(**record)
        assert len(pyarrow.parquet.read_table(tmp_path / 'records' / f'{state}.parquet')) == len(records)
        for key, entry in manifest['documents'].items():
            if entry['state'] == state and entry['outcome'] == 'parsed':
                count = sum(1 for r in records if f'{r["decision_number"]}.{r["modification_number"]}' == key)
                assert count == entry['record_count'] > 0
    assert read_json(tmp_path / 'manifest.json') == manifest
    documents = manifest['documents']
    assert documents['NY20260002.0']['outcome'] == documents['NY20260002.1']['outcome'] == 'missing'
    assert documents['NY20260002.2']['verification'] == 'validated'
    assert documents['NM20260044.0']['end_date'] == '2026-05-18'
    assert {r['active'] for r in read_records(tmp_path, 'NM') if r['modification_number'] == 1} == {True}
    changes = read_json(tmp_path / 'changes.json')
    assert changes['changed']
    assert changes['decisions_added'] == ['NM20260044', 'NY20260002']
    assert changes['modifications_added'] == ['NM20260044.0', 'NM20260044.1', 'NY20260002.2']


def test_second_run_with_nothing_new_changes_nothing(tmp_path, fake):
    run(tmp_path, fake)
    first = record_files(tmp_path)
    fake.requests.clear()
    run(tmp_path, fake)
    # Only the index; modifications SAM.gov didn't have aren't asked for again unless they're the latest
    assert fake.document_requests() == []
    assert record_files(tmp_path) == first
    assert not read_json(tmp_path / 'changes.json')['changed']
    assert 'No changes.' in (tmp_path / 'changes.md').read_text()
    assert (tmp_path / 'changes.md').read_text().endswith(RELEASE_FOOTER)


def test_a_new_model_version_is_a_change_even_when_no_records_hash_moves(tmp_path, fake):
    run(tmp_path, fake)
    manifest = read_json(tmp_path / 'manifest.json')
    (tmp_path / 'manifest.json').write_bytes(orjson.dumps({**manifest, 'model_version': '0.0.1'}))
    run(tmp_path, fake)
    changes = read_json(tmp_path / 'changes.json')
    assert changes['changed']
    assert changes['model_version_changed'] == [f'0.0.1 to {manifest["model_version"]}']
    assert changes['records_changed'] == []
    assert '## Model version (1)' in (tmp_path / 'changes.md').read_text()


NOW = datetime.datetime(2026, 6, 1, tzinfo=datetime.UTC)


def outputs(dataset_path):
    """Every file a run writes, as bytes."""
    names = ['manifest.json', 'changes.json', 'changes.md', 'failures.json']
    return {**{name: (dataset_path / name).read_bytes() for name in names}, **record_files(dataset_path)}


def three_states():
    """NM and NY, and AL's statewide legacy modification, which takes its counties from its flat successor."""
    return FakeSam([index_entry('NM20260044', 1, NM_MOD_1), index_entry('NY20260002', 2, NY_MOD_2),
                    index_entry('AL20260001', 1, AL_MOD_1)],
                   {'NM20260044.0': NM_MOD_0, 'NM20260044.1': NM_MOD_1, 'NY20260002.2': NY_MOD_2,
                    'AL20260001.0': AL_MOD_0, 'AL20260001.1': AL_MOD_1})


def test_parsing_states_in_worker_processes_writes_what_one_process_does(tmp_path):
    for workers in (1, 2):
        refresh(tmp_path / str(workers), three_states().client(), now=NOW, log=lambda _: None, workers=workers)
    assert outputs(tmp_path / '2') == outputs(tmp_path / '1')
    assert set(record_files(tmp_path / '2')) == {f'{state}.{suffix}' for state in ('AL', 'NM', 'NY')
                                                 for suffix in ('jsonl.gz', 'parquet')}


def fail_to_parse(*arguments):
    raise AssertionError(f'{arguments[0]} was parsed')


def edit_document(dataset_path, key, old, new):
    path = dataset_path / 'documents' / key[:2] / f'{key}.txt'
    text = path.read_text(newline='')
    assert old in text
    path.write_text(text.replace(old, new), newline='')


def test_published_records_are_carried_forward_unparsed(tmp_path, fake, monkeypatch):
    refresh(tmp_path, fake.client(), now=NOW, log=lambda _: None)
    first = outputs(tmp_path)
    monkeypatch.setattr(refresh_module, 'parse_document', fail_to_parse)
    refresh(tmp_path, fake.client(), now=NOW, log=lambda _: None)
    second = outputs(tmp_path)
    assert {name for name in first if first[name] != second[name]} == {'changes.json', 'changes.md'}


def test_a_document_that_failed_is_parsed_again_until_it_parses(tmp_path, fake, monkeypatch):
    with monkeypatch.context() as patch:
        # A parser that can't read any of them
        patch.setattr(refresh_module, 'create_located_wage_determinations', lambda *arguments: 1 / 0)
        assert run(tmp_path, fake)['documents']['NY20260002.2']['outcome'] == 'failed'
    assert run(tmp_path, fake)['documents']['NY20260002.2']['outcome'] == 'parsed'
    changes = read_json(tmp_path / 'changes.json')
    assert changes['newly_parsed'] == ['NM20260044.0', 'NM20260044.1', 'NY20260002.2']


def test_published_records_that_do_not_match_the_manifest_stop_the_run(tmp_path, fake):
    run(tmp_path, fake)
    path = tmp_path / 'records' / 'NM.jsonl.gz'
    path.write_bytes(gzip.compress(gzip.decompress(path.read_bytes()).replace(b'"36.66"', b'"36.67"')))
    before = outputs(tmp_path)
    with pytest.raises(DatasetError, match='NM20260044.1: the published records are not the ones'):
        run(tmp_path, fake)
    assert outputs(tmp_path) == before


def test_a_new_model_version_stops_the_run_when_a_published_record_is_not_valid(tmp_path, fake):
    run(tmp_path, fake)
    records = read_records(tmp_path, 'NY')
    records[0]['construction_type'] = 'orbital'
    (tmp_path / 'records' / 'NY.jsonl.gz').write_bytes(
        gzip.compress(b''.join(orjson.dumps(record) + b'\n' for record in records)))
    manifest = read_json(tmp_path / 'manifest.json')
    manifest['documents']['NY20260002.2']['published_sha256'] = refresh_module.hash_records(records)
    (tmp_path / 'manifest.json').write_bytes(orjson.dumps(manifest))
    run(tmp_path, fake)  # The same model version, so its records aren't validated again
    (tmp_path / 'manifest.json').write_bytes(orjson.dumps({**manifest, 'model_version': '0.0.1'}))
    with pytest.raises(DatasetError, match=f'{records[0]["id"]} is not valid under the installed model'):
        run(tmp_path, fake)


@pytest.mark.parametrize('name', ['NM20260044.1', 'nm20260044', 'NM'])
def test_reparsing_named_documents_changes_only_them(tmp_path, fake, name):
    run(tmp_path, fake)
    before = record_files(tmp_path)
    # Stands in for a parser change: the same document read differently
    edit_document(tmp_path, 'NM20260044.1', '$ 36.66', '$ 36.67')
    run(tmp_path, fake)
    assert record_files(tmp_path) == before
    refresh(tmp_path, fake.client(), log=lambda _: None, reparse=[name])
    assert read_json(tmp_path / 'changes.json')['records_changed'] == ['NM20260044.1']
    after = record_files(tmp_path)
    assert {file for file in before if before[file] != after[file]} == {'NM.jsonl.gz', 'NM.parquet'}
    assert '36.67' in {r['wage']['rate'] for r in read_records(tmp_path, 'NM') if r.get('wage')}


def test_a_reparse_that_fails_stops_an_online_run_and_is_reported_offline(tmp_path, fake):
    run(tmp_path, fake)
    edit_document(tmp_path, 'NM20260044.1', NM_MOD_1[NM_MOD_1.index('Modification Number'):], '')
    before = outputs(tmp_path)
    with pytest.raises(DatasetError, match='no longer parse: NM20260044.1'):
        refresh(tmp_path, fake.client(), log=lambda _: None, reparse=['NM'])
    assert outputs(tmp_path) == before
    refresh(tmp_path, index=fake.index, log=lambda _: None, reparse=['all'])
    assert read_json(tmp_path / 'changes.json')['newly_failed'] == ['NM20260044.1']


def test_a_reparse_of_everything_or_of_nothing_is_refused(tmp_path, fake):
    run(tmp_path, fake)
    with pytest.raises(ValueError, match='must be offline'):
        refresh(tmp_path, fake.client(), log=lambda _: None, reparse=['all'])
    with pytest.raises(ValueError, match='TX names no published document'):
        refresh(tmp_path, fake.client(), log=lambda _: None, reparse=['NM', 'TX'])


def test_new_modification_supersedes_the_previous_one(tmp_path):
    fake = FakeSam([index_entry('NM20260044', 0, NM_MOD_0)], {'NM20260044.0': NM_MOD_0})
    run(tmp_path, fake)
    assert {(r['active'], r['effective']['end_date']) for r in read_records(tmp_path, 'NM')} == {(True, '9999-12-31')}
    fake.index = [index_entry('NM20260044', 1, NM_MOD_1)]
    fake.documents['NM20260044.1'] = NM_MOD_1
    fake.requests.clear()
    manifest = run(tmp_path, fake)
    assert fake.document_requests() == ['NM20260044/1']
    records = read_records(tmp_path, 'NM')
    assert {(r['active'], r['effective']['end_date']) for r in records if r['modification_number'] == 0} == \
        {(False, '2026-05-18')}
    assert {r['active'] for r in records if r['modification_number'] == 1} == {True}
    assert manifest['documents']['NM20260044.0']['active'] is False
    changes = read_json(tmp_path / 'changes.json')
    assert changes['modifications_added'] == ['NM20260044.1']
    assert changes['records_superseded'] == ['NM20260044.0']
    assert changes['records_changed'] == []
    assert '## Modifications added (1)' in (tmp_path / 'changes.md').read_text()
    assert (tmp_path / 'changes.md').read_text().endswith(RELEASE_FOOTER)


def test_a_document_that_fails_to_parse_is_recorded_and_the_run_completes(tmp_path, fake):
    # The header with no rate blocks: a real document cut short
    fake.documents['NM20260044.1'] = NM_MOD_1[:NM_MOD_1.index('Modification Number')]
    manifest = run(tmp_path, fake)
    entry = manifest['documents']['NM20260044.1']
    assert entry['outcome'] == 'failed'
    assert entry['error']['type'] == 'ValueError'
    assert manifest['documents']['NY20260002.2']['outcome'] == 'parsed'
    assert {r['modification_number'] for r in read_records(tmp_path, 'NM')} == {0}
    failures = read_json(tmp_path / 'failures.json')
    assert [(f['key'], f['outcome']) for f in failures['documents']] == [('NM20260044.1', 'failed')]
    assert failures['newly_failed'] == ['NM20260044.1']


def test_a_statewide_legacy_modification_takes_the_counties_of_its_flat_successor(tmp_path):
    flat_counties = get_counties('AL', AL_MOD_1)
    fake = FakeSam([index_entry('AL20260001', 1, AL_MOD_1, drop_county=flat_counties[0])],
                   {'AL20260001.0': AL_MOD_0, 'AL20260001.1': AL_MOD_1})
    manifest = run(tmp_path, fake)
    assert get_counties('AL', AL_MOD_0) == []
    assert manifest['documents']['AL20260001.0']['outcome'] == 'parsed'
    records = read_records(tmp_path, 'AL')
    # The flat successor's counties, not the index's, which here leaves one out
    assert {r['location']['county'] for r in records if r['modification_number'] == 0} == set(flat_counties)
    assert [r['decision_number'] for r in records] == sorted(r['decision_number'] for r in records)
    assert [r['modification_number'] for r in records] == sorted(r['modification_number'] for r in records)


def test_a_legacy_document_stays_parsed_with_no_flags(tmp_path):
    fake = FakeSam([index_entry('AL20260001', 1, AL_MOD_1)], {'AL20260001.0': AL_MOD_0, 'AL20260001.1': AL_MOD_1})
    documents = run(tmp_path, fake)['documents']
    legacy, flat = documents['AL20260001.0'], documents['AL20260001.1']
    assert (legacy['layout'], legacy['flags'], legacy['verification']) == ('legacy', [], 'parsed')
    assert (flat['layout'], flat['flags'], flat['verification']) == ('flat', [], 'validated')
    levels = {(r['modification_number'], r['verification']) for r in read_records(tmp_path, 'AL')}
    assert levels == {(0, 'parsed'), (1, 'validated')}


def test_a_statewide_legacy_modification_without_a_flat_successor_takes_the_index_counties(tmp_path):
    flat_counties = get_counties('AL', AL_MOD_1)
    fake = FakeSam([index_entry('AL20260001', 0, AL_MOD_1, drop_county=flat_counties[0])],
                   {'AL20260001.0': AL_MOD_0})
    manifest = run(tmp_path, fake)
    entry = manifest['documents']['AL20260001.0']
    assert entry['outcome'] == 'parsed'
    assert not [flag for flag in entry['flags'] if flag['check'] == 'index-counties']
    assert {r['location']['county'] for r in read_records(tmp_path, 'AL')} == set(flat_counties[1:])


def test_a_county_the_index_names_twice_is_one_county(tmp_path):
    # The index names St Joseph twice for MI20260158; here the statewide legacy modification has no flat successor
    entry = index_entry('AL20260001', 0, AL_MOD_1)
    counties = entry['location']['state']['counties']
    entry['location']['state']['counties'] = counties + counties[:1]
    manifest = run(tmp_path, FakeSam([entry], {'AL20260001.0': AL_MOD_0}))
    assert manifest['decisions']['AL20260001']['counties'] == [county['value'] for county in counties]
    records = read_records(tmp_path, 'AL')
    keys = [(r['location']['county'], r['construction_type'], r['rate_identifier'], r['job']['classification'])
            for r in records]
    assert len(keys) == len(set(keys))


def test_a_decision_that_leaves_the_index_stays_as_inactive(tmp_path):
    fake = FakeSam([index_entry('TX20220249', 1, TX_2022_MOD_1), index_entry('TX20230249', 0, TX_2023_MOD_0)],
                   {'TX20220249.1': TX_2022_MOD_1, 'TX20230249.0': TX_2023_MOD_0})
    run(tmp_path, fake)
    fake.index = [index_entry('TX20230249', 0, TX_2023_MOD_0)]
    manifest = run(tmp_path, fake)
    assert manifest['decisions']['TX20220249']['active'] is False
    entry = manifest['documents']['TX20220249.1']
    assert (entry['outcome'], entry['active']) == ('parsed', False)
    # The last modification of a decision that left the index ends when next year's decision is published
    assert entry['end_date'] == '2023-01-06'
    records = [r for r in read_records(tmp_path, 'TX') if r['decision_number'] == 'TX20220249']
    assert records and {(r['active'], r['effective']['end_date']) for r in records} == {(False, '2023-01-06')}
    assert read_json(tmp_path / 'changes.json')['decisions_deactivated'] == ['TX20220249']


def test_header_counties_that_differ_from_the_index_flag_the_document(tmp_path, fake):
    fake.index[1] = index_entry('NY20260002', 2, NY_MOD_2, drop_county='Albany')
    manifest = run(tmp_path, fake)
    entry = manifest['documents']['NY20260002.2']
    assert entry['verification'] == 'parsed'
    assert entry['flags'] == [{'check': 'index-counties', 'only_in_document': ['ALBANY'], 'only_in_index': []}]
    assert {r['verification'] for r in read_records(tmp_path, 'NY')} == {'parsed'}
    assert manifest['documents']['NM20260044.1']['verification'] == 'validated'
    failures = read_json(tmp_path / 'failures.json')
    assert [(f['key'], f['outcome']) for f in failures['documents']] == [('NY20260002.2', 'flagged')]
    # Put the county back in the index: the document keeps its flag until it's reparsed; its records hash doesn't move
    fake.index[1] = index_entry('NY20260002', 2, NY_MOD_2)
    assert run(tmp_path, fake)['documents']['NY20260002.2'] == entry
    manifest = refresh(tmp_path, fake.client(), log=lambda _: None, reparse=['NY20260002.2'])
    assert manifest['documents']['NY20260002.2']['verification'] == 'validated'
    assert {r['verification'] for r in read_records(tmp_path, 'NY')} == {'validated'}
    changes = read_json(tmp_path / 'changes.json')
    assert (changes['newly_validated'], changes['newly_flagged'], changes['records_changed']) == \
        (['NY20260002.2'], [], [])


def test_records_carry_their_verification_and_provenance(tmp_path, fake):
    manifest = run(tmp_path, fake)
    entry = manifest['documents']['NM20260044.1']
    records = [r for r in read_records(tmp_path, 'NM') if r['modification_number'] == 1]
    assert {r['verification'] for r in records} == {'validated'}
    provenance = {'source_sha256': entry['source_sha256'],
                  'source_url': 'https://sam.gov/api/prod/wdol/v1/wd/NM20260044/1',
                  'parser_version': manifest['parser_commit']}
    assert manifest['parser_commit']
    assert all({k: v for k, v in r['provenance'].items() if k != 'source_lines'} == provenance for r in records)
    # The records are written as the model writes them
    for record in records:
        assert orjson.loads(WageDetermination(**record).model_dump_json()) == record


def get_source_text(document, record):
    first, last = record['provenance']['source_lines']
    return '\n'.join(document.split('\n')[first - 1:last])


def test_records_carry_the_lines_of_their_rate_block(tmp_path, fake):
    run(tmp_path, fake)
    records = [r for r in read_records(tmp_path, 'NM') if r['modification_number'] == 1]
    document = (tmp_path / 'documents' / 'NM' / 'NM20260044.1.txt').read_text()
    lines = {}
    for record in records:
        lines.setdefault(record['provenance']['source_lines'][0], set()).add(record['job']['classification'])
        text = get_source_text(document, record)
        if record['rate_identifier']:
            assert text.split('\n')[0].strip().startswith(record['rate_identifier'])
            assert f"$ {record['wage']['rate']} " in text
            # The block runs to the line before the dashed line under it
            assert document.split('\n')[record['provenance']['source_lines'][1]].startswith('-' * 64)
    # The two elevator records split from one row share its block, footnote and all
    elevator = [r for r in records if r['rate_identifier'] == 'ELEV0131-002']
    assert {tuple(r['provenance']['source_lines']) for r in elevator} == {(41, 50)}
    assert get_source_text(document, elevator[0]).endswith('$ 53.35                  38.44')
    welder = next(r for r in records if r['job']['classification'] == 'WELDER')
    assert get_source_text(document, welder) == ('WELDERS - Receive rate prescribed for craft performing\n'
                                                  'operation to which welding is incidental.')
    survey = next(r for r in records if r['rate_identifier'] == 'SUNM2016-001')
    assert survey['provenance']['source_lines'] == [85, 93]
    assert len(lines[85]) == 7


def test_legacy_records_carry_the_lines_of_their_rate_block():
    _, records = parse_document_entry('TX20220249.1', TX_2022_MOD_1, False, None, None)
    by_identifier = {}
    for record in records:
        by_identifier.setdefault(record['rate_identifier'], set()).add(tuple(record['provenance']['source_lines']))
    assert by_identifier['ENGI0178-005'] == {(80, 91)}
    assert by_identifier['PLUM0100-009'] == {(99, 106)}
    # A survey block whose identifier is marked with an asterisk, up to its last row
    assert by_identifier['SUTX2014-025'] == {(108, 183)}
    assert by_identifier[''] == {(186, 187)}
    tower_crane = next(r for r in records if r['rate_identifier'] == 'ENGI0178-005' and r['wage']['rate'] == '32.85')
    assert get_source_text(TX_2022_MOD_1, tower_crane).split('\n')[5] == \
        '     (1) Tower Crane.............$ 32.85            13.10'


def test_the_records_hash_does_not_change_with_the_parser_version():
    first, first_records = parse_document_entry('NM20260044.1', NM_MOD_1, True, None, None, parser_version='a' * 40)
    second, second_records = parse_document_entry('NM20260044.1', NM_MOD_1, True, None, None,
                                                  parser_version='b' * 40)
    assert first['records_sha256'] == second['records_sha256']
    assert first_records != second_records
    assert [{**r, 'provenance': None} for r in first_records] == [{**r, 'provenance': None} for r in second_records]
    # The hash still moves when the records do
    changed, _ = parse_document_entry('NM20260044.1', NM_MOD_1.replace('$ 36.66', '$ 36.67'), True, None, None,
                                      parser_version='a' * 40)
    assert changed['records_sha256'] != first['records_sha256']


ASBESTOS_ROW = 'ASBESTOS WORKER/HEAT & FROST INSULATOR..............$ 36.66                  11.83\n'


def test_a_rate_row_printed_twice_gives_its_records_once():
    # SAM.gov prints some rows twice in a block, as KS20260122.2 does ENGI0101-002's drill rig caissons operator
    entry, records = parse_document_entry('NM20260044.1', NM_MOD_1, True, None, None)
    doubled_entry, doubled_records = parse_document_entry('NM20260044.1', NM_MOD_1.replace(ASBESTOS_ROW,
                                                          ASBESTOS_ROW * 2), True, None, None)
    assert entry['duplicate_records'] == 0
    copies = [r for r in records if r['job']['classification'] == 'ASBESTOS WORKER/HEAT & FROST INSULATOR']
    assert copies
    assert doubled_entry['duplicate_records'] == len(copies)
    assert doubled_entry['record_count'] == entry['record_count']
    assert doubled_entry['records_sha256'] == entry['records_sha256']
    assert [{**r, 'provenance': None} for r in doubled_records] == [{**r, 'provenance': None} for r in records]


def test_every_record_has_an_id_that_holds_through_a_rate_correction():
    _, records = parse_document_entry('NM20260044.1', NM_MOD_1, True, None, None, parser_version='a' * 40)
    ids = [record['id'] for record in records]
    assert all(re.fullmatch(r'NM20260044\.1-[0-9a-f]{16}', record_id) for record_id in ids)
    assert len(set(ids)) == len(ids)
    _, again = parse_document_entry('NM20260044.1', NM_MOD_1.replace('$ 36.66', '$ 36.67'), True, None, None,
                                    parser_version='b' * 40)
    assert [record['id'] for record in again] == ids


def test_records_the_source_tells_apart_only_by_rate_number_their_ids_in_rate_order():
    # IA20260028.1 prints POWER EQUIPMENT OPERATOR: ZONE 5 at four rates, its group labels lost
    lower = ASBESTOS_ROW.replace('$ 36.66', '$ 30.00')
    _, records = parse_document_entry('NM20260044.1', NM_MOD_1, True, None, None)
    _, split = parse_document_entry('NM20260044.1', NM_MOD_1.replace(ASBESTOS_ROW, ASBESTOS_ROW + lower), True,
                                    None, None)
    ids = {(r['location']['county'], r['construction_type'], r['wage']['rate']): r['id'] for r in split
           if r['job']['classification'] == 'ASBESTOS WORKER/HEAT & FROST INSULATOR'}
    original = {(r['location']['county'], r['construction_type']): r['id'] for r in records
                if r['job']['classification'] == 'ASBESTOS WORKER/HEAT & FROST INSULATOR'}
    assert original
    for (county, construction_type), record_id in original.items():
        assert ids[county, construction_type, '30.00'] == record_id
        assert ids[county, construction_type, '36.66'] == f'{record_id}-2'
    assert len({r['id'] for r in split}) == len(split)


def test_manifest_entry_lists_the_source_typos_corrected():
    # MT20260068.1 prints group 1's rate as 2,347.00
    document = read_document('MT20260068.1', Path(__file__).parent / 'corrections')
    entry, records = parse_document_entry('MT20260068.1', document, True, None, None)
    assert entry['outcome'] == 'parsed'
    assert entry['corrections'] == ["Corrected source typo: rate written '2,347.00' read as '23.47'."]
    assert {str(r['wage']['rate']) for r in records if 'Corrected source typo' in (r.get('notes') or '')} == {'23.47'}
    assert parse_document_entry('NM20260044.1', NM_MOD_1, True, None, None)[0]['corrections'] == []


TX_2022_REVIEW = {
    'source_sha256': hashlib.sha256(TX_2022_MOD_1.encode()).hexdigest(),
    'edits': [
        {'op': 'set', 'match': {'rate_identifier': 'IRON0263-004'}, 'set': {'location.area': 'Sherman'},
         'source_lines': '93-97', 'reason': 'A made-up area, to see it applied'},
        {'op': 'add', 'match': {'rate_identifier': 'BOIL0074-003'},
         'each': [{'location.county': 'Collin', 'location.county_fips': '48085'}],
         'source_lines': '74-78', 'reason': 'A made-up county, to see a copy keep its block'},
    ],
}


def run_reviewed(dataset_path, review):
    """Refresh TX20220249.1, a legacy document, with a review of it."""
    reviews_path = dataset_path / 'reviews'
    (reviews_path / 'TX').mkdir(parents=True, exist_ok=True)
    (reviews_path / 'TX' / 'TX20220249.1.json').write_bytes(orjson.dumps(review))
    fake = FakeSam([index_entry('TX20220249', 1, TX_2022_MOD_1)], {'TX20220249.1': TX_2022_MOD_1})
    return refresh(dataset_path, fake.client(), log=lambda _: None, reviews_path=reviews_path)


def test_a_review_corrects_a_legacy_documents_records(tmp_path):
    fake = FakeSam([index_entry('TX20220249', 1, TX_2022_MOD_1)], {'TX20220249.1': TX_2022_MOD_1})
    parsed = refresh(tmp_path, fake.client(), log=lambda _: None, reviews_path=tmp_path / 'reviews')
    before = read_records(tmp_path, 'TX')
    entry = parsed['documents']['TX20220249.1']
    assert (entry['reviewed'], entry['review_edits']) == (False, 0)
    tmp_path = tmp_path / 'reviewed'
    entry = run_reviewed(tmp_path, TX_2022_REVIEW)['documents']['TX20220249.1']
    assert (entry['outcome'], entry['reviewed'], entry['review_edits']) == ('parsed', True, 2)
    assert (entry['layout'], entry['verification'], entry['record_count']) == ('legacy', 'reviewed', len(before) + 1)
    assert entry['records_sha256'] != parsed['documents']['TX20220249.1']['records_sha256']
    after = read_records(tmp_path, 'TX')
    for record in after:
        assert orjson.loads(WageDetermination(**record).model_dump_json()) == record
    iron = [r for r in after if r['rate_identifier'] == 'IRON0263-004']
    assert [r['location'].get('area') for r in iron] == ['Sherman']
    # The records no edit touched differ only in the level
    assert [r for r in after if r['rate_identifier'] != 'IRON0263-004' and r['location']['county'] == 'Grayson'] == \
        [{**r, 'verification': 'reviewed'} for r in before if r['rate_identifier'] != 'IRON0263-004']
    # The copy reads from the block of the record it was copied from
    boilermakers = [r for r in after if r['rate_identifier'] == 'BOIL0074-003']
    assert [r['location']['county'] for r in boilermakers] == ['Grayson', 'Collin']
    assert boilermakers[0]['provenance'] == boilermakers[1]['provenance']
    assert get_source_text(TX_2022_MOD_1, boilermakers[1]).split('\n')[0].strip().startswith('BOIL0074-003')


@pytest.mark.parametrize('review, message', [
    ({**TX_2022_REVIEW, 'source_sha256': '0' * 64}, f'the review is of source {"0" * 64}, not this one'),
    ({**TX_2022_REVIEW, 'edits': [{**TX_2022_REVIEW['edits'][0], 'match': {'rate_identifier': 'IRON0263-005'}}]},
     "edit 1 matches no record: {'rate_identifier': 'IRON0263-005'}"),
])
def test_a_review_that_does_not_apply_fails_the_document(tmp_path, review, message):
    entry = run_reviewed(tmp_path, review)['documents']['TX20220249.1']
    assert (entry['outcome'], entry['reviewed'], entry['record_count']) == ('failed', True, 0)
    assert entry['error'] == {'type': 'ReviewError', 'message': message}
    assert not (tmp_path / 'records' / 'TX.jsonl.gz').exists()
    failures = read_json(tmp_path / 'failures.json')
    assert [(f['key'], f['outcome'], f['error']) for f in failures['documents']] == \
        [('TX20220249.1', 'failed', entry['error'])]
    assert failures['newly_failed'] == ['TX20220249.1']


def failure(key, message='Unrecognized rate: X'):
    decision_number, modification_number = key.split('.')
    return {'key': key, 'decision_number': decision_number, 'modification_number': int(modification_number),
            'state': key[:2], 'outcome': 'failed', 'publication_date': '2026-05-18', 'active': True,
            'source_url': f'https://sam.gov/api/prod/wdol/v1/wd/{decision_number}/{modification_number}',
            'document': f'documents/{key[:2]}/{key}.txt', 'error': {'type': 'ValueError', 'message': message}}


def test_issues_group_by_decision_and_error_and_do_not_duplicate_open_ones():
    failures = {'newly_failed': ['IN20260003.3'], 'documents': [
        failure('IN20260003.2'), failure('IN20260003.3'), failure('WY20260003.1', 'Other'),
        {**failure('NY20260002.2'), 'outcome': 'flagged', 'flags': [{'check': 'index-counties'}]},
    ]}
    issues = get_issues(failures, threshold=25)
    assert [issue['title'] for issue in issues] == ['IN20260003 fails to parse: ValueError: Unrecognized rate: X',
                                                    'WY20260003 fails to parse: ValueError: Other']
    assert '`IN20260003.2`' in issues[0]['body'] and '`IN20260003.3`' in issues[0]['body']
    assert [action for action, _, _ in plan_actions(issues, [])] == ['create', 'create']
    # The same issue already open, as GitHub returns it: nothing to do
    open_issues = [{'number': 7, 'title': issues[0]['title'], 'body': issues[0]['body'].replace('\n', '\r\n')}]
    assert [(action, number) for action, number, _ in plan_actions(issues, open_issues)] == [('create', None)]
    # A new modification failing the same way updates the open issue instead of filing another
    failures['documents'].append(failure('IN20260003.4'))
    assert [(action, number) for action, number, _ in plan_actions(get_issues(failures, 25), open_issues)] == \
        [('update', 7), ('create', None)]


def test_a_review_that_no_longer_applies_is_not_filed_for_the_fix_agent():
    review_failure = failure('TX20220249.1', 'the edits match no record')
    review_failure['error']['type'] = 'ReviewError'
    issues = get_issues({'newly_failed': ['TX20220249.1', 'WY20260003.1'],
                         'documents': [review_failure, failure('WY20260003.1')]}, threshold=25)
    assert [(issue['title'], issue['label']) for issue in issues] == [
        ('TX20220249 review no longer applies: ReviewError: the edits match no record', 'review-failure'),
        ('WY20260003 fails to parse: ValueError: Unrecognized rate: X', 'parse-failure')]
    assert 'Redo the review' in issues[0]['body']


def test_many_new_failures_file_one_format_changed_issue():
    keys = [f'CA2026{n:04}.1' for n in range(30)]
    issues = get_issues({'newly_failed': keys, 'documents': [failure(key) for key in keys]}, threshold=25)
    assert len(issues) == 1
    assert issues[0]['title'] == 'Document format changed? 30 documents newly fail to parse'


def test_server_errors_are_retried_and_an_unreachable_index_stops_the_run(tmp_path, fake):
    handle = fake.handle
    attempts = []

    def flaky(request):
        attempts.append(request.url.path)
        return httpx.Response(503) if len(attempts) % 2 else handle(request)

    client = SamClient(httpx.Client(transport=httpx.MockTransport(flaky)), interval=0, sleep=lambda _: None)
    manifest = refresh(tmp_path, client, log=lambda _: None)
    assert manifest['documents']['NY20260002.2']['outcome'] == 'parsed'
    down = SamClient(httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503))), interval=0,
                     sleep=lambda _: None)
    with pytest.raises(SamError):
        refresh(tmp_path / 'down', down, log=lambda _: None)
    assert not (tmp_path / 'down' / 'manifest.json').exists()
