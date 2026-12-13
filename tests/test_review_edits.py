"""Review edits applied to the records of a real legacy document (TX20220249.1: one county, building only)."""

import copy
import re
from pathlib import Path

import orjson
import pytest

from build_records import create_wage_determinations, serialize_wage_determinations
from review_edits import ReviewError, apply_edits, get_effective_edits


DOCUMENT = (Path(__file__).parent / 'documents' / 'TX20220249.1.txt').read_text()
RECORDS = serialize_wage_determinations(create_wage_determinations('TX20220249', 1, False, DOCUMENT))
PLUMBERS = {'rate_identifier': 'PLUM0100-009'}


def apply(edits):
    before = copy.deepcopy(RECORDS)
    result = apply_edits(RECORDS, edits)
    assert RECORDS == before
    return result


def test_set_changes_every_matching_record_and_only_those():
    result = apply([{'op': 'set', 'match': PLUMBERS, 'set': {'location.area': 'Sherman'}}])
    assert [origin for origin, _ in result] == list(range(len(RECORDS)))
    for origin, record in result:
        plumber = RECORDS[origin]['rate_identifier'] == 'PLUM0100-009'
        assert record.get('location').get('area') == ('Sherman' if plumber else None)
        assert record == RECORDS[origin] or plumber


def test_a_null_value_removes_the_field():
    edits = [{'op': 'set', 'match': PLUMBERS, 'set': {'location.area': 'Sherman'}},
             {'op': 'set', 'match': PLUMBERS, 'set': {'location.area': None, 'location.county_fips': None}}]
    for origin, record in apply(edits):
        if record['rate_identifier'] == 'PLUM0100-009':
            assert record['location'] == {'state': 'TX', 'county': 'Grayson'}
            assert {**record, 'location': RECORDS[origin]['location']} == RECORDS[origin]


def test_drop_removes_the_matching_records():
    result = apply([{'op': 'drop', 'match': PLUMBERS}])
    assert len(result) == len(RECORDS) - 2
    assert all(RECORDS[origin] == record and record['rate_identifier'] != 'PLUM0100-009' for origin, record in result)


def test_add_copies_each_match_once_per_entry_and_keeps_its_origin():
    each = [{'location.county': 'Collin', 'location.county_fips': '48085'},
            {'location.county': 'Fannin', 'location.county_fips': '48147', 'location.area': 'Bonham'}]
    result = apply([{'op': 'add', 'match': PLUMBERS, 'each': each}])
    added = result[len(RECORDS):]
    assert len(added) == 4
    assert [RECORDS[origin]['rate_identifier'] for origin, _ in added] == ['PLUM0100-009'] * 4
    assert sorted((r['location']['county'], r['location'].get('area')) for _, r in added) == \
        [('Collin', None), ('Collin', None), ('Fannin', 'Bonham'), ('Fannin', 'Bonham')]
    for origin, record in added:
        assert {**record, 'location': RECORDS[origin]['location']} == RECORDS[origin]


def test_an_edited_record_is_written_as_the_model_writes_it():
    # Removed and set again, the county's code would come after the area; the model puts it back ahead of it
    edits = [{'op': 'set', 'match': PLUMBERS, 'set': {'location.county_fips': None}},
             {'op': 'set', 'match': PLUMBERS, 'set': {'location.area': 'Sherman', 'location.county_fips': '48181'}}]
    for origin, record in apply(edits):
        if record['rate_identifier'] == 'PLUM0100-009':
            assert list(record['location']) == ['state', 'county', 'county_fips', 'area']


def test_an_edit_that_matches_nothing_is_an_error_naming_it():
    edits = [{'op': 'set', 'match': PLUMBERS, 'set': {'location.area': 'Sherman'}},
             {'op': 'drop', 'match': {'rate_identifier': 'PLUM0100-009', 'location.county': 'Collin'}}]
    with pytest.raises(ReviewError, match='^edit 2 matches no record'):
        apply(edits)


def test_an_unknown_op_is_an_error():
    with pytest.raises(ReviewError, match='^edit 1 has unknown op'):
        apply([{'op': 'move', 'match': PLUMBERS}])


def test_a_duplicate_record_is_an_error():
    # Both plumber rows priced the same and named the same: two identical records
    edits = [{'op': 'set', 'match': PLUMBERS, 'set': {'job.classification': 'PLUMBER', 'wage.rate': '30.00'}}]
    with pytest.raises(ReviewError, match='^edit 1 leaves a duplicate record: PLUM0100-009 PLUMBER'):
        apply(edits)


def test_a_record_the_model_rejects_is_an_error():
    with pytest.raises(ReviewError, match='^edit 1 leaves a record the model rejects'):
        apply([{'op': 'set', 'match': PLUMBERS, 'set': {'construction_type': 'marine'}}])


def test_the_effective_edits_are_the_confirmed_then_the_missed():
    edits = [{'op': 'drop', 'match': {'n': 1}}, {'op': 'drop', 'match': {'n': 2}}]
    missed = [{'op': 'drop', 'match': {'n': 3}}]
    confirm = {'verdicts': [{'edit': 1, 'verdict': 'reject'}, {'edit': 2, 'verdict': 'confirm'}], 'missed': missed}
    assert get_effective_edits(edits) == edits
    assert get_effective_edits(edits, confirm) == [edits[1], missed[0]]
    with pytest.raises(ReviewError, match='one verdict per edit'):
        get_effective_edits(edits, {'verdicts': confirm['verdicts'][:1], 'missed': []})


@pytest.mark.parametrize('path', sorted((Path(__file__).parent.parent / 'legacy-reviews').glob('*/*.json')),
                         ids=lambda path: path.stem)
def test_committed_reviews_are_well_formed(path):
    # Whether each applies is checked where the documents are: refresh.py fails a document whose review doesn't
    review = orjson.loads(path.read_bytes())
    assert re.fullmatch(r'[A-Z]{2}[0-9]{8}\.[0-9]+', path.stem) and path.parent.name == path.stem[:2]
    assert set(review) == {'source_sha256', 'edits'} and re.fullmatch('[0-9a-f]{64}', review['source_sha256'])
    for edit in review['edits']:
        assert edit['op'] in ('set', 'drop', 'add') and edit['match'] and edit['reason']
        assert set(edit) <= {'op', 'match', 'set', 'each', 'source_lines', 'reason', 'basis'}
