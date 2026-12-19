"""Header county lists, header exclusions, and the county and construction-type scope of flat-layout rows.

Each fixture under tests/scope/ is the header of a real document followed by some of its rate blocks, verbatim.
"""

from pathlib import Path

import pytest

from build_records import create_wage_determinations
from parse_document import get_construction_type_scope, get_counties, get_job_wages, is_slip_of, unquote_document


scope_path = Path(__file__).parent / 'scope'


def read(name):
    return unquote_document((scope_path / f'{name}.txt').read_text())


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


@pytest.mark.parametrize(('name', 'counties'), [
    # 'County: Arlington County in Virginia.' over 'Including the independent city of Alexandria*.'
    ('VA20260004.0', ['Arlington', 'Alexandria']),
    # 'Includes the independent cities of Fairfax* and Falls Church*', named as the flat layout names them
    ('VA20260178.0', ['Fairfax', 'Fairfax City', 'Falls Church']),
    # 'Galax* and Grayson' over '*including the independent city of Galax': already listed, not added again
    ('VA20260072.0', ['Galax', 'Grayson']),
    # A blank line between the list and 'Including the independent cities of Fredericksburg*, Manassas*, ...'
    ('VA20260210.0', ['Clarke', 'Culpeper', 'Fauquier', 'Frederick', 'Prince William', 'Rappahannock', 'Spotsylvania',
                      'Stafford', 'Warren', 'Fredericksburg', 'Manassas', 'Manassas Park', 'Winchester']),
])
def test_legacy_independent_cities_under_the_county_list_are_counties(name, counties):
    assert get_counties('VA', read(name)) == counties


def test_legacy_independent_cities_under_the_county_list_get_city_codes():
    assert {(r.location.county, r.location.county_fips) for r in build('VA20260178.0')} == {
        ('Fairfax', '51059'), ('Fairfax City', '51600'), ('Falls Church', '51610')}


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


@pytest.mark.parametrize(('prefix', 'expected'), [
    ('CARPENTER: BUILDING (', {'building'}),
    ('CARPENTER: RESIDENTIAL (', {'residential'}),
    ('CARPENTER; MILLWRIGHT; PILEDRIVERMEN (WILL COUNTY', {'building'}),
    ('CARPENTER (WILL COUNTY', {'residential'}),
    ('CARPENTER (KANE', {'residential'}),
])
def test_construction_type_after_the_job_or_the_county_list_is_a_scope(prefix, expected):
    assert {str(r.construction_type) for r in build('IL20260008.2')
            if r.job.classification.upper().startswith(prefix)} == expected


@pytest.mark.parametrize(('types', 'expected'), [
    ('BUILDING AND RESIDENTIAL', {'building', 'residential'}),
    ('HEAVY AND HIGHWAY', {'heavy', 'highway'}),
])
def test_construction_types_after_a_dash_and_the_county_are_a_scope(types, expected):
    # IL20260009.3 TEAM0786-001 and TEAM0731-001
    decision_types = ['building', 'heavy', 'highway', 'residential']
    text = f'TRUCK DRIVER: 6 AXLES (COOK COUNTY - {types})'
    assert get_construction_type_scope(text, decision_types) == expected


def test_type_list_ending_in_construction_names_every_type_in_it():
    # 'LABORER BUILDING, HEAVY AND RESIDENTIAL CONSTRUCTION UTILITY LABORER': not residential alone
    assert {(r.job.classification.split()[6], str(r.construction_type)) for r in build('NY20260003.2')
            if r.job.classification.startswith('LABORER BUILDING')} == {
        (job, construction_type) for job in ('UTILITY', 'LABORER:') for construction_type in
        ('building', 'heavy', 'residential')}


@pytest.mark.parametrize(('prefix', 'expected'), [
    ('CARPENTER, BUILDING & RESIDENTIAL (', {'building', 'residential'}),
    ('POWER EQUIPMENT OPERATOR GROUP 5 (BUILDING & RESIDENTIAL)', {'building', 'residential'}),
])
def test_type_list_after_the_jobs_comma_or_in_a_parenthetical_of_its_own_is_a_scope(prefix, expected):
    assert {str(r.construction_type) for r in build('NY20260003.2')
            if r.job.classification.upper().startswith(prefix)} == expected


def test_untyped_group_takes_the_types_of_the_other_groups_of_its_job():
    # SAM.gov dropped '(HEAVY & HIGHWAY)' from ENGI0158-026's GROUP 3 and 'BUILDING' from two of ENGI0158-008's groups
    types = {}
    for r in build('NY20260002.2'):
        types.setdefault((r.rate_identifier, r.job.classification), set()).add(str(r.construction_type))
    assert types['ENGI0158-026', 'POWER EQUIPMENT OPERATORS: GROUP 3'] == {'heavy', 'highway'}
    assert all(t == {'building'} for (identifier, _), t in types.items() if identifier == 'ENGI0158-008')


def test_lone_heavy_after_the_job_is_not_a_scope():
    # 'LABORERS: HEAVY (BLASTERS)': heavy can be job text, so the row keeps every type
    assert all(w.construction_types is None for w in rows('NY20260003.2', 'LABORERS'))


# County scope


def test_parish_scopes_a_row_like_county():
    assert scoped_counties('LA20260006.3', 'LABORER (TERREBONNE PARISH)') == {'Terrebonne'}
    assert scoped_counties('LA20260006.3', 'IRONWORKER: STRUCTURAL (MADISON PARISH') == {'Madison'}


def test_misspelled_parish_in_a_list_is_matched():
    # 'ST. MARY AND VERMILLLION PARISHES'
    assert 'Vermilion' in scoped_counties('LA20260006.3', 'CARPENTER (ACADIA')


def test_misspelled_county_with_another_first_letter_or_two_edits_in_a_list_is_matched():
    # 'LA SALLE, MARSHALL (EXCEPT THE SOUTHWESTERN PART), AND PUTNMAN COUNTIES'
    assert row('IL20260013.3', 'IRONWORKER').counties == {'La Salle', 'Marshall', 'Putnam'}
    # 'LASALLE' run together, with the county named again around its detail
    electrician = rows('IL20260013.3', 'ELECTRICIAN (KANKAKEE')[0]
    assert electrician.counties == {'Kankakee', 'La Salle'}
    assert electrician.areas == {'La Salle': 'Deer Park, Eden, La Salle, Peru, Utica, & Vermilion'}
    # 'GUERNSEY, HOCKING, KNOX, KICKING, MORGAN'
    assert 'Licking' in row('OH20260001.6', 'BRICKLAYER').counties
    # '(SANALIC COUNTY)'
    assert row('MI20260008.4', 'LABORER: COMMON').counties == {'Sanilac'}


def test_job_words_next_to_a_county_list_are_not_misspelled_counties():
    # 'PAINTERS: BRUSH (JEFFERSON, MILWAUKEE, ...' in a decision with Rusk County
    assert 'Rusk' in get_counties('WI', read('WI20260010.1'))
    assert row('WI20260010.1', 'PAINTERS: BRUSH').counties == {'Jefferson', 'Milwaukee', 'Ozaukee', 'Washington',
                                                               'Waukesha'}


def test_unclosed_county_detail_does_not_swallow_the_counties_after_it():
    # 'BRISTOL (PORTION WITHIN 35 MILE RADIUS FROM BOSTON CITY HALL; MIDDLESEX (EXCEPT ...); NORFOLK; PLYMOUTH (...);
    # SUFFOLK)' never closes Bristol's parenthesis
    records = build('MA20260001.2')
    assert {r.location.county for r in records} == {'Bristol', 'Middlesex', 'Norfolk', 'Suffolk'}
    areas = {r.location.county: r.location.area for r in records}
    assert areas['Bristol'] is None and areas['Norfolk'] is None
    assert areas['Middlesex'].startswith('EXCEPT ASHBY, TOWNSEND')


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
    # Ammunition Plant) and Muscatine ...)' names no county, only cities
    assert row('IA20260028.4', 'BRICKLAYER/STONE MASON: ZONE 3').areas == {
        'Clinton': 'Clinton', 'Lee': 'Fort Madison, Keokuk',
        'Des Moines': 'Burlington (including West Burlington), Middleton (including the Iowa Army Ammunition Plant)',
        'Muscatine': 'Muscatine (and abutting municipalities of any such cities.)'}
    # '... the City of Council Bluffs, Lee County and Des Moines County.'
    zone_4 = row('IA20260028.4', 'BRICKLAYER/STONE MASON: ZONE 4').counties
    assert {'Lee', 'Des Moines', 'Clinton', 'Muscatine', 'Madison'} <= zone_4 and 'Iowa' not in zone_4
    # 'FORT WAYNE ADAMS, ALLEN, ...' is the Fort Wayne area, not Wayne County
    assert 'Wayne' not in scoped_counties('IN20260006.4', 'BRICKLAYER')


@pytest.mark.parametrize('places, areas', [
    # Keokuk the city is in Lee County, not Keokuk County
    ('BURLINGTON AND KEOKUK', {'Des Moines': 'BURLINGTON', 'Lee': 'KEOKUK'}),
    ('CLINTON COUNTY, CITY OF CLINTON', {'Clinton': 'CITY OF CLINTON'}),
    ('COUNCIL BLUFFS', {'Pottawattamie': 'COUNCIL BLUFFS'}),
    ('SIOUX CITY', {'Plymouth': 'SIOUX CITY', 'Woodbury': 'SIOUX CITY'}),
    ('WATERLOO/CEDAR FALLS', {'Black Hawk': 'WATERLOO/CEDAR FALLS'}),
])
def test_city_list_is_the_part_of_its_counties(places, areas):
    carpenters = row('IA20260003.2', f'CARPENTERS ({places})')
    assert carpenters.areas == areas and carpenters.counties == set(areas)


def test_city_listed_among_counties_is_the_part_of_its_own_county():
    zone_4 = row('IA20260028.4', 'BRICKLAYER/STONE MASON: ZONE 4')
    assert zone_4.areas['Pottawattamie'] == 'the City of Council Bluffs'
    # The rest of the county is in the zone for areas not listed
    assert 'Pottawattamie' in scoped_counties('IA20260028.4', 'BRICKLAYER/STONE MASON: ZONE 5')


def test_state_except_the_named_places_is_the_remaining_counties():
    counties = scoped_counties('IA20260003.2', 'CARPENTERS (ALL OF THE STATE')
    # Counties other rows price whole are out; one with only its cities priced keeps its remainder
    assert not counties & {'Polk', 'Linn', 'Dubuque', 'Lee', 'Des Moines', 'Scott'}
    assert {'Black Hawk', 'Plymouth', 'Pottawattamie', 'Woodbury', 'Keokuk'} <= counties


def test_county_limited_to_one_craft():
    assert row('IA20260028.4', 'CARPENTER & PILEDRIVERMEN: ZONE 1').counties == {'Dallas', 'Linn', 'Polk', 'Warren'}
    assert row('IA20260028.4', 'CARPENTER & PILEDRIVERMEN: ZONE 2').counties == {'Dubuque'}
    assert row('IA20260028.4', 'BRICKLAYER/STONE MASON: ZONE 1').counties == {'Dallas', 'Polk', 'Warren'}
    assert row('IA20260028.4', 'BRICKLAYER/STONE MASON: ZONE 2').counties == {'Dubuque', 'Linn'}


def test_all_areas_not_listed_is_the_remaining_counties():
    zone_5 = scoped_counties('IA20260028.4', 'BRICKLAYER/STONE MASON: ZONE 5')
    named = set().union(*(row('IA20260028.4', f'BRICKLAYER/STONE MASON: ZONE {n}').counties for n in (1, 2, 4)))
    named -= {'Pottawattamie'}  # Zone 4 takes only Council Bluffs
    assert zone_5 == set(get_counties('IA', read('IA20260028.4'))) - named


def test_remaining_counties_of_zones_whose_rows_differ_in_spacing():
    # ZONE 4's row has 'EXCAVATOR (OVER1/2 CU. YD.)' where the others have 'OVER 1/2', and is still the same job
    zones = rows('IA20260028.4', 'POWER EQUIPMENT OPERATOR: GROUP A')
    (zone_5,) = [row for row in zones if row.remaining_counties]
    named = set().union(*(row.counties for row in zones if row is not zone_5 and row.counties))
    named -= {'Pottawattamie'}  # Zone 4 takes only Council Bluffs
    assert zone_5.counties == set(get_counties('IA', read('IA20260028.4'))) - named


def test_county_cut_off_at_the_end_of_a_row_is_matched():
    # '... CORNER OF LIVINGSTON COUNTY), AND WOODF'
    assert row('IL20260001.8', 'TRUCK DRIVER: 2 OR 3 AXLE').counties == {'Livingston', 'McLean', 'Woodford'}


def test_remaining_counties_follow_the_rows_own_classification():
    # A survey block splits each classification by county in its own way: 'FORM WORKER (WASHITA COUNTY)' and
    # 'FORM WORKER (REMAINING COUNTIES)' leave the remaining form workers 12 of the 13 counties
    counties = set(get_counties('OK', read('OK20260018.1')))
    assert row('OK20260018.1', 'FORM WORKER (REMAINING').counties == counties - {'Washita'}
    assert row('OK20260018.1', 'CEMENT MASON/CONCRETE FINISHER (REMAINING').counties == counties - {
        'Washita', 'Custer', 'Caddo'}
    assert row('OK20260018.1', 'POWER EQUIPMENT OPERATOR: ROLLER (ASPHALT) (REMAINING').counties == counties - {
        'Caddo'}


def test_remaining_counties_across_blocks_of_one_craft():
    # Plumber blocks word the job differently, so 'PLUMBERS AND PIPEFITTERS (REMAINING COUNTIES)' is what the other
    # PLUM blocks leave
    assert row('IN20260004.3', 'PLUMBERS AND PIPEFITTERS (REMAINING').counties == {'Brown', 'Decatur', 'Jennings'}
    # 'LABORER, ASBESTOS/MOLD/LEAD LABORER: REMAINING COUNTIES' after '... MARIN AND NAPA COUNTIES'
    remaining = row('CA20260007.6', 'LABORER, ASBESTOS/MOLD/LEAD LABORER: REMAINING').counties
    assert remaining == set(get_counties('CA', read('CA20260007.6'))) - {'Marin', 'Napa'}


def test_block_without_counties_beside_blocks_of_the_same_job_is_the_remainder():
    # ROOF0119-005 prints 'ROOFER' with no counties beside ROOF0042-005's and ROOF0106-013's roofers for named counties
    named = {'Dearborn', 'Ohio', 'Ripley', 'Clark', 'Floyd', 'Harrison', 'Switzerland'}
    (unscoped,) = [r for r in rows('IN20260004.3', 'ROOFER') if r.rate_identifier == 'ROOF0119-005']
    assert unscoped.counties == set(get_counties('IN', read('IN20260004.3'))) - named


def test_places_a_county_includes_are_its_area_when_another_block_excludes_them():
    # PAIN0057-022 '... WARREN (INCLUDING COLUMBUS AND FREEHOLD TWPS) COUNTIES' beside PAIN0057-027 'WARREN, (EXCLUDING
    # COLUMBUS AND FREEHOLD TWPS)'
    for job_wage in rows('PA20260002.5', 'PAINTER'):
        expected = 'COLUMBUS AND FREEHOLD TWPS'
        if job_wage.rate_identifier == 'PAIN0057-027':
            expected = 'EXCLUDING ' + expected
        assert job_wage.areas == {'Warren': expected}


def test_saint_counties_in_every_spelling():
    # '... ST.FRANCOIS, STE. GENEVIEVE, ST. LOUIS ...' and '... POLK, ST.CLAIR, SALINE ...'
    assert {'St Francois', 'Ste Genevieve', 'St Louis'} <= row('MO20260001.5', 'PLUMBERS AND PIPEFITTERS').counties
    assert 'St Clair' in row('MO20260001.5', 'LABORER, GROUP 1').counties


def test_city_and_county_of_the_same_name():
    both = {'St Louis', 'St Louis City'}
    assert row('MO20260001.5', 'CARPENTERS (ST. LOUIS COUNTY AND CITY)').counties == both
    # '... WELL DRILLING MACHINE (ST. LOUIS CITY AND COUNTY)'
    assert row('MO20260001.5', 'POWER EQUIPMENT OPERATORS: GROUP 2').counties == both
    # 'CEMENT MASON (JEFFERSON, ST. CHARLES COUNTIES AND ST.LOUIS (CITY AND COUNTY))'
    assert row('MO20260001.5', 'CEMENT MASON (JEFFERSON').counties == {'Jefferson', 'St Charles'} | both


def test_county_names_inside_job_text_are_not_scope():
    # '... LASER BEAM MAN; JACKSON OR ANY OTHER SIMILAR TAMP; ... (LAFAYETTE COUNTY)'
    assert row('MO20260001.5', 'LABORER: GROUP 2').counties == {'Lafayette'}
    # '... LOADING MACHINE (SUCH AS BARBER-GREENE) ...'
    assert 'Greene' not in row('MO20260001.5', 'POWER EQUIPMENT OPERATORS: GROUP 2').counties


def test_job_kind_after_the_colon_is_not_a_county():
    # 'OPERATOR:  CRANE' in the decision for Borden, Crane and Dawson Counties
    assert row('TX20260194.3', 'OPERATOR: CRANE').counties is None
    assert {r.location.county for r in build('TX20260194.3') if r.job.classification.upper() == 'OPERATOR: CRANE'} \
        == {'Borden', 'Crane', 'Dawson'}


def test_misspelled_county_alone_in_the_last_parenthetical_is_its_scope():
    assert scoped_counties('CO20260011.2', 'POWER EQUIPMENT OPERATOR: ASPHALT ROLLER (SEDQWICK)') == {'Sedgwick'}
    # 'ELECTRICIAN (YAHMILL (NORTH) COUNTY)' beside 'ELECTRICIAN (YAMHILL (SOUTH) COUNTY)'
    assert {(r.location.county, r.location.area) for r in build('OR20260020.3')
            if r.rate_identifier == 'ELEC0048-017'} == {('Yamhill', 'NORTH')}


def test_only_one_slip_makes_a_lone_parenthetical_a_county():
    # Job words sit in the same place: '(HANDYMAN)' under a Texas dredge is two letters from Hardeman
    assert is_slip_of('YAHMILL', 'YAMHILL') and is_slip_of('SEDQWICK', 'SEDGWICK')
    assert not is_slip_of('HANDYMAN', 'HARDEMAN') and not is_slip_of('BERNALLLILO', 'BERNALILLO')


def test_bare_county_list_after_the_footnotes_is_the_scope():
    # '... IN GROUP 1-A BELOW.        MARIPOSA, MERCED, STANISLAUS, AND TUOLUMNE , COUNTIES'
    expected = {'Mariposa', 'Merced', 'Stanislaus', 'Tuolumne'}
    assert scoped_counties('CA20260018.5', 'LABORER, WRECKING - AREA B: GROUP 1- SKILLED') == expected
    assert scoped_counties('CA20260018.5', 'LABORER, GUNITE - AREA B: GROUP 1- GROUP 1') == expected
    assert 'MARIPOSA' not in row('CA20260018.5', 'LABORER, GUNITE - AREA B: GROUP 1- GROUP 1').notes


def test_statewide_decision_divided_by_a_river_keeps_its_side():
    west = {'Bay', 'Calhoun', 'Escambia', 'Franklin', 'Gadsden', 'Gulf', 'Holmes', 'Jackson', 'Leon', 'Liberty',
            'Okaloosa', 'Santa Rosa', 'Wakulla', 'Walton', 'Washington'}
    # '(West of the Aucilla River and all tributary waterways)'; Jefferson, which the river bounds, keeps those words
    west_records = build('FL20260140.2')
    assert {r.location.county for r in west_records} == west | {'Jefferson'}
    assert {r.location.area for r in west_records if r.location.county == 'Jefferson'} == {
        'West of the Aucilla River and all tributary waterways'}
    # '(Excluding West of the Aucilla River and its tributary waterways)'
    east_counties = {r.location.county for r in build('FL20260002.2')}
    assert 'Jefferson' in east_counties and not east_counties & west and len(east_counties) == 52


def test_rows_referring_to_the_footer_carry_its_text():
    # 'Laborers: Group 1 (See Group Description in Footer)', with the groups defined after the last rate block
    for prefix in ('LABORERS: GROUP 1 (SEE', 'LABORERS: GROUP 3 (SEE'):
        notes = row('NV20260065.3', prefix).notes
        assert notes.startswith('LABORERS: Group 1 - Fire watchmen') and notes.endswith('Shotcrete/Gunnite.')
    assert all('Fire watchmen' not in (w.notes or '') for w in rows('NV20260065.3', 'LABORERS: GROUP 1A'))


def test_zone_pay_schedule_naming_counties_and_cities_is_not_scope():
    # '(ZONE 1: BASE RATE. ZONE 2: $3.00. ZONE 3: $6.00. FOR THE FOLLOWING COUNTIES: MULTNOMAH; CLACKAMAS; ...
    # FOR THE FOLLOWING CITIES: ALBANY, BEND, COOS BAY, ...)' applies to every county
    assert row('OR20260001.5', 'POWER EQUIPMENT OPERATOR GROUP 1A').counties is None


def test_excluded_construction_in_a_county_is_not_scope():
    # 'CEMENT MASON (DOES NOT INCLUDE BUILDING CONSTRUCTION IN MERCER COUNTY - SEE SUNJ1993-001)'
    assert row('NJ20260001.2', 'CEMENT MASON').counties is None


def test_all_counties_except_a_list_naming_other_decisions_counties():
    # '(ALL COUNTIES EXCEPT DEL NORTE, MODOC & SISKIYOU)', where Del Norte isn't in this decision
    counties = set(get_counties('CA', read('CA20260007.6')))
    assert row('CA20260007.6', 'LINE CONSTRUCTION: (3) GROUNDMAN').counties == counties - {'Modoc', 'Siskiyou'}


def test_county_limit_on_one_item_of_a_job_list_is_not_scope():
    # '... TRAFFIC CONTROL COORDINATOR; ASPHALT RAKER/LUTE PERSON (ONLY IN MONMOUTH COUNTY); WALK-BEHIND SAW CUTTER'
    assert row('NJ20260001.2', 'LABORERS: HIGHWAY CONSTRUCTION: GROUP 2').counties is None


def test_two_word_county_split_by_a_stray_comma():
    # '... GREEN, LAKE (EXCEPT TOWNSHIPS OF BERLIN, SENECA, AND ST. MARIE), IOWA ...' is Green Lake
    counties = row('WI20260015.2', 'ELECTRICIAN').counties
    assert 'Green Lake' in counties and 'Green' not in counties


def test_row_naming_only_counties_outside_the_decision_is_dropped():
    # 'CEMENT MASON/CONCRETE FINISHER (DAVIESS & MARTIN COUNTIES)' in a decision for Spencer County
    classifications = {r.job.classification for r in build('IN20260012.2')}
    assert classifications == {'LABORER (UNSKILLED)'}


def test_dredging_rates_for_other_states_are_dropped():
    # 'MECHANIC (UNDEFINED): CLASS I (FLOATING EQUIPMENT: INDIANA)', one of eight states' rates in an Illinois decision
    classes = {w.job['classification'].split(':')[1][:12].split('(')[0].strip(): w.wage['rate']
               for w in rows('IL20260018.2', 'MECHANIC (UNDEFINED): CLASS')}
    assert classes == {'CLASS I': '73.95', 'CLASS II-A': '72.45', 'CLASS II-B': '75.45', 'CLASS III': '67.95',
                       'CLASS IV': '63.45'}
    assert len(rows('IL20260018.2', 'DREDGING')) == 2


def test_decision_whose_every_row_names_other_counties_fails():
    # 'LABORER (BREMER COUNTY)', the only rate kept in this excerpt of a decision for Woodbury County
    with pytest.raises(ValueError, match='outside the decision'):
        get_job_wages('IA', read('IA20260023.1'))


def test_rows_naming_other_counties_less_certainly_are_kept():
    # '(TOWNS OF ADDISON, ... URBANA AND WAYNE COUNTIES)' lists towns of Steuben County
    assert row('NY20260018.1', 'PLUMBER, PIPEFITTER').counties == {'Steuben'}
    # 'DEWITT (NORTHSIDE), WESTERN (NORTHSIDE), MCLEAN (SOUTHSIDE), AND WOODFORD (SOUTHSIDE) COUNTIES' names De Witt
    assert rows('IL20260002.5', 'ELECTRICAL LOW VOLTAGE WIRING INSTALLER')
    # '(THAT PORTION WEST OF A LINE FROM THE SOUTH SOUTHEAST CORNER OF HIGHLANDS COUNTY TO ... COLLIER COUNTY)'
    assert row('FL20260015.1', 'ELECTRICIAN').counties is None
    # '... THREE DOLLARS ($3.00) ABOVE THE STANDARD SAN BERNARDINO/RIVERSIDE COUNTY HOURLY WAGE RATE'
    assert row('CA20260012.6', 'BRICKLAYER; MARBLE SETTER').counties is None


def test_welder_note_does_not_duplicate_a_priced_welder_row():
    welders = [w for w in get_job_wages('VI', read('VI20260001.1')) if w.job['classification'] == 'WELDER']
    assert [w.wage['rate'] for w in welders] == ['7.25']
