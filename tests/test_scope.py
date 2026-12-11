"""Header county lists, header exclusions, and the county and construction-type scope of flat-layout rows.

Each fixture under tests/scope/ is the header of a real document followed by some of its rate blocks, verbatim.
"""

from pathlib import Path

import pytest

from build_records import create_wage_determinations
from parse_document import get_counties, get_job_wages


scope_path = Path(__file__).parent / 'scope'


def read(name):
    return (scope_path / f'{name}.txt').read_text()


def build(name):
    decision_number, modification_number = name.split('.')
    return create_wage_determinations(decision_number, int(modification_number), True, read(name))


def rows(name, prefix):
    """The parsed rows of a fixture whose classification starts with prefix."""
    state = name[:2]
    matches = [w for w in get_job_wages(state, read(name)) if w.job['classification'].upper().startswith(prefix)]
    assert matches, f'no row starting {prefix!r}'
    return matches


def row(name, prefix):
    (match,) = rows(name, prefix)
    return match


def scoped_counties(name, prefix):
    """The counties a row's records cover."""
    return {r.location.county for r in build(name) if r.job.classification.upper().startswith(prefix)}


# Header county lists


def test_county_list_ends_at_the_first_blank_line():
    # A later row ending in 'ZONE 1 (The Counties of' must not be taken for the header
    counties = get_counties('IA', read('IA20260028.4'))
    assert len(counties) == 98
    assert counties[:2] == ['Adair', 'Adams'] and counties[-2:] == ['Worth', 'Wright']
    assert {'Polk', 'Des Moines', 'Cerro Gordo', 'Van Buren', "O'Brien"} <= set(counties)


def test_county_list_with_junk_fails():
    document = read('IA20260028.4').replace('Woodbury, Worth and Wright', 'Woodbury, Worth and Wright)....$ 30.25')
    with pytest.raises(ValueError, match='Not a county name'):
        get_counties('IA', document)


def test_washington_dc_is_one_county():
    assert get_counties('DC', read('DC20260002.4')) == ['Washington, D.C.']
    assert {r.location.county for r in build('DC20260002.4')} == {'Washington, D.C.'}


def test_county_name_containing_and_stays_whole():
    counties = get_counties('MT', read('MT20260080.3'))
    assert 'Lewis and Clark' in counties and 'Lewis' not in counties and 'Clark' not in counties
    # The list ends 'Yellowstone National Park and Lewis and Clark'
    assert counties[-2:] == ['Yellowstone National Park', 'Lewis and Clark']


def test_independent_city_named_like_a_county_is_kept_apart():
    # 'Botetourt, Craig, Franklin, Roanoke, Salem* and Roanoke*'
    assert get_counties('VA', read('VA20260208.3')) == ['Botetourt', 'Craig', 'Franklin', 'Roanoke', 'Salem',
                                                        'Roanoke City']


def test_decision_prefix_maps_to_usps_code():
    assert {r.location.state for r in build('CM20260002.1')} == {'MP'}


# Header exclusions


def test_header_excludes_several_construction_types_in_a_county():
    # 'Excludes building and heavy construction in Schuyler County'
    scopes = {(str(r.construction_type), r.location.county) for r in build('NY20260005.2')}
    assert ('building', 'Schuyler') not in scopes and ('heavy', 'Schuyler') not in scopes
    assert ('highway', 'Schuyler') in scopes and ('building', 'Chemung') in scopes


def test_header_excludes_a_county_from_one_construction_project():
    # 'Building Construction Projects (excluding Amador County only)'
    scopes = {(str(r.construction_type), r.location.county) for r in build('CA20260007.6')}
    assert ('building', 'Amador') not in scopes
    assert ('heavy', 'Amador') in scopes and ('building', 'Alpine') in scopes


def test_header_except_county_excludes_it_altogether():
    # 'Except Scott County / Sewer and Water Treatment Plants Only'
    counties = {r.location.county for r in build('IA20260003.2')}
    assert 'Scott' not in counties and 'Polk' in counties


# Construction type scope


def test_construction_type_inside_a_job_list_is_not_a_scope():
    # '...HYDRO-SEEDER NOZZLEMAN; LABORERS (BUILDING); LANDSCAPE OR PLANTER...'
    assert all(w.construction_types is None for w in rows('AK20260001.6', 'LABORER: GROUP 1'))
    # '...AIRPORT, RUNWAYS AND SIMILAR TYPE HEAVY CONSTRUCTION; GAS, OIL...'
    assert row('CA20260015.6', 'LABORER GROUP 2').construction_types is None


def test_scaffold_building_is_not_building_construction():
    assert row('ID20260008.2', 'CARPENTER').construction_types is None


def test_construction_type_naming_the_row_is_a_scope():
    types = {str(r.construction_type) for r in build('CA20260001.4') if r.job.classification.endswith('HIGHWAY')}
    assert types == {'heavy', 'highway'}


# County scope


def test_parish_scopes_a_row_like_county():
    assert scoped_counties('LA20260006.3', 'LABORER (TERREBONNE PARISH)') == {'Terrebonne'}
    assert scoped_counties('LA20260006.3', 'IRONWORKER: STRUCTURAL (MADISON PARISH') == {'Madison'}


def test_misspelled_parish_in_a_list_is_matched():
    # 'ST. MARY AND VERMILLLION PARISHES'
    assert 'Vermilion' in scoped_counties('LA20260006.3', 'CARPENTER (ACADIA')


def test_parishes_named_in_a_boundary_description_are_not_scope():
    # '...MEETING POINT OF THE BOUNDARIES OF THE PARISHES OF AVOYELLES, EVANGELINE AND RAPIDES...'
    assert 'Rapides' not in scoped_counties('LA20260006.3', 'IRONWORKER (ASCENSION')
    # '...THE JUNCTION OF THE PARISH BOUNDARIES OF WINN, BIENVILLE & JACKSON'
    plumber = scoped_counties('LA20260006.3', 'PLUMBER AND STEAMFITTER')
    assert 'Jackson' not in plumber and {'Bienville', 'Winn', 'Natchitoches'} <= plumber


def test_county_line_landmark_is_not_scope():
    # '...FROM THE INTERSECTION OF I-25 AND THE EL PASO/PUEBLO COUNTY LINE'
    assert row('CO20260004.2', 'PLUMBERS').counties is None


def test_city_names_are_not_counties():
    # 'ZONE 3 (The Cities of Burlington ..., Clinton, Fort Madison, Keokuk, and Middleton (including the Iowa Army
    # Ammunition Plant) and Muscatine ...)' names no county, so it can't be narrowed
    assert row('IA20260028.4', 'BRICKLAYER/STONE MASON: ZONE 3').counties is None
    # '... the City of Council Bluffs, Lee County and Des Moines County.'
    zone_4 = row('IA20260028.4', 'BRICKLAYER/STONE MASON: ZONE 4').counties
    assert {'Lee', 'Des Moines', 'Clinton', 'Muscatine', 'Madison'} <= zone_4 and 'Iowa' not in zone_4
    # 'FORT WAYNE ADAMS, ALLEN, ...' is the Fort Wayne area, not Wayne County
    assert 'Wayne' not in scoped_counties('IN20260006.4', 'BRICKLAYER')


def test_all_areas_not_listed_is_the_remaining_counties():
    zone_5 = scoped_counties('IA20260028.4', 'BRICKLAYER/STONE MASON: ZONE 5')
    named = set().union(*(row('IA20260028.4', f'BRICKLAYER/STONE MASON: ZONE {n}').counties for n in (1, 2, 4)))
    assert zone_5 == set(get_counties('IA', read('IA20260028.4'))) - named


def test_county_cut_off_at_the_end_of_a_row_is_matched():
    # '... CORNER OF LIVINGSTON COUNTY), AND WOODF'
    assert row('IL20260001.8', 'TRUCK DRIVER: 2 OR 3 AXLE').counties == {'Livingston', 'McLean', 'Woodford'}
