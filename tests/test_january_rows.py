"""What a flat row lost, restored from the decision's last legacy modification (tools/january_rows.py), on real rows."""

import sys

from pathlib import Path

import orjson

tests_path = Path(__file__).parent
sys.path.insert(0, str(tests_path.parent / 'tools'))
sys.path.insert(0, str(tests_path))

from refresh import parse_document_entry, refresh  # noqa: E402
from test_refresh import AL_MOD_0, AL_MOD_1, FakeSam, index_entry, read_json, read_records, run  # noqa: E402


HOLIDAYS = ["New Year's Day", 'Good Friday', 'Memorial Day', 'Independence Day', 'Labor Day', 'Veterans Day',
            'Thanksgiving Day', 'Christmas Day']
FOOTNOTE = ("FOOTNOTES: b.- Fourteen days paid vacation and eight paid holidays: New Year's Day; Good Friday; Memorial "
            "Day; Independence Day; Labor Day; Veteran's Day; Thanksgiving Day and Christmas Day, provided that "
            'employee has had one year or more of service.')
GROUPS = 'LABORER CLASSIFICATIONS GROUP 1: Asphalt ironer; Buggymobile GROUP 2: Asphalt shoveler'


def january_record(document, block, survey_date, job, rate, location, construction_type='heavy', fringe=None, **fields):
    decision_number, modification_number = document.split('.')
    return {'decision_number': decision_number, 'modification_number': int(modification_number),
            'construction_type': construction_type, 'location': location, 'rate_identifier': block,
            'survey_date': survey_date, 'job': {'classification': job},
            'wage': {'currency': 'USD', 'rate': rate, 'fringe': fringe or {}}, **fields}


def drag_tender(rate='20.36', job='Self-Propelled Hopper Dredge (Drag Tenders)', notes=FOOTNOTE):
    return january_record('AL20260001.0', 'SUAL1998-001', '1998-03-26', job, rate,
                          {'state': 'AL', 'county': 'Autauga', 'county_fips': '01001'},
                          fringe={'fixed': '7.24', 'holidays': HOLIDAYS}, notes=notes)


def parse_drag_tenders(*january_records):
    entry, records = parse_document_entry('AL20260001.1', AL_MOD_1, True, None, None, january_records=january_records)
    return entry, [r for r in records if r['rate_identifier'] == 'SUAL1998-001']


def test_a_footnote_left_out_of_an_unchanged_row_is_restored_and_noted():
    entry, records = parse_drag_tenders(drag_tender(notes=f'{FOOTNOTE} {GROUPS}'))
    note = 'Restored from AL20260001.0: SAM.gov left the footnote of SUAL1998-001 out of this row.'
    assert len(records) == 67
    assert all(r['wage']['fringe']['holidays'] == HOLIDAYS for r in records)
    # The jobs of the block's groups, which January's notes also hold, are left out
    assert {r['notes'] for r in records} == {f'{note} It reads: {FOOTNOTE}'}
    assert entry['corrections'] == [note]
    assert entry['flags'] == []


def test_a_footnote_left_out_of_a_row_whose_rate_has_changed_is_only_flagged():
    entry, records = parse_drag_tenders(drag_tender(rate='19.80'))
    assert not any('holidays' in r['wage']['fringe'] or r.get('notes') for r in records)
    assert entry['flags'] == [{'check': 'lost-footnotes', 'rate_identifiers': ['SUAL1998-001']}]
    assert entry['corrections'] == []


def test_a_row_of_another_job_or_a_footnote_for_some_rows_only_says_nothing():
    for january in (drag_tender(job='Hopper Dredge Cook'),
                    drag_tender(notes='FOOTNOTE (COMPOSITION ROOFER ONLY): PAID HOLIDAYS: Labor Day'),
                    drag_tender(job='Self-Propelled Hopper Dredge Drag Tenders Hazardous Waste')):
        entry, records = parse_drag_tenders(january)
        assert not any('holidays' in r['wage']['fringe'] for r in records)
        assert entry['flags'] == []


# NJ20260001.4, whose row SAM.gov cut off after two of its seven counties
CUT_OFF_ROW = ''' ELEC0351-001 09/27/2026
                                                     Rates                  Fringes
ELECTRICIANS:: ELECTRICIAN AND CABLE SPLICER 
(ATLANTIC COUNTY; BURLINGTON COUNTY (SOUTH OF A 
LINE FOLLOWING THE WEST AND SOUTH LIMITS OF 
BURLINGTON BOROUGH FROM THE DELAWARE RIVER, IN A 
SOUTHEASTERLY DIRECTION, TO THE BURLINGTON - MT. 
HOLLY ROAD; THEN, SOUTH-SOUTHEAST ALONG THE 
BURLINGTON - MT. HOLLY ROAD TO THE TOWN OF MT. 
HOLLY, DOES NOT INCLUDE MT. HOLLY; THEN, EAST ALONG 
THE PENNSYLVANIA RAILROAD TO THE TOWN OF NEW 
LISBON, DOES NOT INCLUDE NEW LISBON; THEN, 
CONTINUING ALONG THE PENNSYLVANIA...................$ 59.22                  53.54
----------------------------------------------------------------
'''  # noqa: W291
NJ_DOCUMENT = ('"General Decision Number: NJ20260001 12/03/2026\n\n\nState: New Jersey\n\n\n'
               'Construction Types: Highway\n\n\nCounties: New Jersey Counties of \n'
               'Atlantic, Burlington, Camden, Ocean and Salem\n\n\n\n' + CUT_OFF_ROW +
               '\nWELDERS - Receive rate prescribed for craft performing\noperation to which welding is incidental.\n' +
               '=' * 96 + '\n')
BURLINGTON_AREA = ('south of a line following the west and south limits of Burlington Borough from the Delaware River, '
                   'in a southeasterly direction, to the Burlington - Mt. Holly road; then, south-southeast along the '
                   'Burlington - Mt. Holly road to the town of Mt. Holly, does not include Mt. Holly; then, east along '
                   'the Pennsylvania Railroad to the town of New Lisbon, does not include New Lisbon; then, continuing '
                   'along the Pennsylvania Railroad to the Ocean County line')


def parse_electricians(*places):
    january = [january_record('NJ20260001.1', 'ELEC0351-001', '2024-09-30',
                              'Electricians: (Electrician and cable splicer)', '55.05',
                              {'state': 'NJ', 'county': county, **({'area': area} if area else {})},
                              construction_type='highway') for county, area in places]
    entry, records = parse_document_entry('NJ20260001.4', NJ_DOCUMENT, True, None, None, january_records=january)
    return entry, [r for r in records if r.get('wage')]


def test_the_counties_after_the_cut_in_a_county_list_are_restored():
    entry, records = parse_electricians(('Atlantic', None), ('Burlington', BURLINGTON_AREA), ('Camden', None),
                                        ('Salem', None), ('Gloucester', None))
    by_county = {r['location']['county']: r for r in records}
    # Not Gloucester, which this document's header doesn't have, nor Ocean, which January's row doesn't name
    assert sorted(by_county) == ['Atlantic', 'Burlington', 'Camden', 'Salem']
    assert by_county['Burlington']['location']['area'] == BURLINGTON_AREA
    assert {r['wage']['rate'] for r in records} == {'59.22'}
    note = 'Restored from NJ20260001.1: SAM.gov cut off the county list of ELEC0351-001 before or within this county.'
    assert [county for county, r in sorted(by_county.items()) if r.get('notes') == note] == ['Burlington', 'Camden',
                                                                                             'Salem']
    assert by_county['Camden']['location']['county_fips'] == '34007'
    assert by_county['Camden']['provenance'] == by_county['Atlantic']['provenance']
    assert len({r['id'] for r in records}) == 4
    assert entry['corrections'] == [note]


def test_a_january_list_without_a_county_the_row_names_restores_nothing():
    _, records = parse_electricians(('Atlantic', None), ('Salem', None))
    assert sorted(r['location']['county'] for r in records) == ['Atlantic', 'Burlington']


def test_a_refresh_restores_from_the_published_legacy_records(tmp_path):
    # Modification 0 stands in for one published from the legacy layout, with the footnote modification 1 lost
    row_end = '1.6(C)(1) ON 02/07/2025'
    noted = AL_MOD_0.replace(row_end, f"{row_end}\nPAID HOLIDAYS: NEW YEAR'S DAY AND LABOR DAY")
    fake = FakeSam([index_entry('AL20260001', 1, AL_MOD_1)], {'AL20260001.0': noted, 'AL20260001.1': AL_MOD_1})
    run(tmp_path, fake)
    manifest = read_json(tmp_path / 'manifest.json')
    manifest['documents']['AL20260001.0']['layout'] = 'legacy'
    (tmp_path / 'manifest.json').write_bytes(orjson.dumps(manifest))
    refresh(tmp_path, index=fake.index, log=lambda _: None, reparse=['AL20260001.1'])
    restored = [r for r in read_records(tmp_path, 'AL')
                if r['modification_number'] == 1 and 'Restored from AL20260001.0' in (r.get('notes') or '')]
    assert len(restored) == 67
    assert all(r['wage']['fringe']['holidays'] == ["New Year's Day", 'Labor Day'] for r in restored)
