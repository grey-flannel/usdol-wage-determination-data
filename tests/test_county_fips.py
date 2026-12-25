"""County FIPS codes: document county names matched to the Census Bureau's table, and the codes on records."""

from pathlib import Path

import pytest

from build_records import create_wage_determinations, serialize_wage_determinations
from dataset import check_document, get_county_fips


tests_path = Path(__file__).parent


# Names as the parser gives them from real headers, the state as the record writes it, and whether the header marks
# the name with SAM.gov's independent city asterisk
@pytest.mark.parametrize(('state', 'county', 'independent_city', 'county_fips'), [
    ('TX', 'Harris', False, '48201'),
    ('LA', 'St John the Baptist', False, '22095'),  # A parish, and a saint
    ('MO', 'Ste Genevieve', False, '29186'),
    ('AL', 'De Kalb', False, '01049'),  # DeKalb County
    ('AK', 'Kenai Peninsula', False, '02122'),  # A borough
    ('AK', 'Juneau', False, '02110'),  # A city and borough
    ('AK', 'Aleutians West', False, '02016'),  # A census area
    ('AK', 'Wade Hampton', False, '02158'),  # Renamed Kusilvak
    ('AK', 'Northwest Artic', False, '02188'),  # Misspelled
    ('AK', 'Peninsula & Lake', False, '02164'),  # Lake and Peninsula
    ('PR', "Bayamo'n", False, '72021'),  # Bayamón
    ('PR', 'Anasco', False, '72011'),  # Añasco
    ('PR', 'Luqillo', False, '72089'),  # Misspelled
    ('VI', 'St Croix', False, '78010'),
    ('AS', "Manu'a", False, '60020'),
    ('GU', 'Guam', False, '66010'),
    ('DC', 'Washington, D.C.', False, '11001'),
    ('MD', 'Baltimore', False, '24005'),
    ('MD', 'Baltimore City', False, '24510'),
    ('MO', 'St Louis', False, '29189'),
    ('MO', 'St Louis City', False, '29510'),
    ('NV', 'Carson City', False, '32510'),
    ('VA', 'James City', False, '51095'),  # A county despite its name
    # Areas the 2020 file no longer has keep the codes they had
    ('AK', 'Prince Of Wales-Outer Ketchika', False, '02201'),
    ('AK', 'Skagway-Yakutat-Angoon', False, '02231'),
    ('AK', 'Valdez-Cordova', False, '02261'),
    ('AK', 'Wrangell-Petersburg', False, '02280'),
    ('MT', 'Yellowstone National Park', False, '30113'),
    ('VA', 'Bedford City', True, '51515'),
    ('VA', 'Bedford', False, '51019'),
    ('VA', 'Clifton Forge', True, '51560'),
    ('VA', 'South Boston', True, '51780'),
    ('VA', 'Alexandria', True, '51510'),
    ('VA', 'Manassas', False, '51683'),  # No county has the name, so the unmarked name finds the city
    # The asterisk decides between a city and the county of the same name
    ('VA', 'Richmond', True, '51760'),
    ('VA', 'Richmond', False, '51159'),
    ('VA', 'Roanoke City', True, '51770'),
    ('VA', 'Roanoke', False, '51161'),
])
def test_county_fips(state, county, independent_city, county_fips):
    assert get_county_fips(state, county, independent_city) == county_fips


@pytest.mark.parametrize(('state', 'county', 'independent_city'), [
    ('MP', 'Mariana', False),  # The whole territory, four municipalities
    ('TX', 'Nowhere', False),
])
def test_names_without_a_single_census_code_get_none(state, county, independent_city):
    assert get_county_fips(state, county, independent_city) is None


def county_codes(decision_number, path):
    records = create_wage_determinations(decision_number, 1, True, path.read_text())
    return {(record.location.county, record.location.county_fips) for record in records}


def test_an_independent_city_alone_in_the_header_gets_the_city_code():
    # 'Henrico and Richmond*': Richmond city, not Richmond County on the Northern Neck
    assert county_codes('VA20260126', tests_path / 'counties' / 'VA20260126.1.txt') == {
        ('Henrico', '51087'), ('Richmond', '51760')}


def test_a_city_and_a_county_of_the_same_name_get_their_own_codes():
    # 'Botetourt, Craig, Franklin, Roanoke, Salem* and Roanoke*'
    assert county_codes('VA20260208', tests_path / 'scope' / 'VA20260208.3.txt') == {
        ('Botetourt', '51023'), ('Craig', '51045'), ('Franklin', '51067'), ('Roanoke', '51161'),
        ('Roanoke City', '51770'), ('Salem', '51775')}


def richmond_document(header_counties):
    document = (tests_path / 'counties' / 'VA20260126.1.txt').read_text()
    return document.replace('Henrico and Richmond*', header_counties)


def get_codes_and_flags(state, document):
    records = serialize_wage_determinations(create_wage_determinations(f'{state}20260126', 1, True, document))
    codes = {(record['location']['county'], record['location'].get('county_fips')) for record in records}
    return codes, [flag for flag in check_document(state, document, records) if flag['check'] == 'county-fips']


def test_counties_sam_gov_marks_as_cities_are_named_and_coded_as_counties():
    assert get_codes_and_flags('VA', richmond_document('Charles*, James* and Bedford*')) == (
        {('Charles City', '51036'), ('James City', '51095'), ('Bedford', '51515')}, [])


def test_a_county_without_a_code_is_left_without_one_and_flagged():
    assert get_codes_and_flags('VA', richmond_document('Henrico and Nowhere')) == (
        {('Henrico', '51087'), ('Nowhere', None)}, [{'check': 'county-fips', 'counties': ['Nowhere']}])


def test_a_whole_territory_has_no_code_and_no_flag():
    document = (tests_path / 'scope' / 'CM20260002.1.txt').read_text()
    assert get_codes_and_flags('CM', document) == ({('Mariana', None)}, [])
