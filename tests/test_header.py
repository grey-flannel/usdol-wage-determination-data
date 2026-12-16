'''Fields read from a document's header and notices rather than its rate rows: construction types, Executive Order
minimum wages and the header's restrictions.

Excerpts are copied from the source document named in each test; the published fixtures under tests/documents are
read whole.
'''

from pathlib import Path

from parse_document import get_construction_types, get_counties, get_minimum_wages, get_restrictions
from parse_document import unquote_document


documents_path = Path(__file__).parent / 'documents'


def minimum_wage(order, rate, start_date, end_date):
    return {'order': f'Executive Order {order}', 'rate': rate,
            'effective': {'start_date': start_date, 'end_date': end_date}}


# Construction types


DC_HEADER = '''"General Decision Number: DC20260001 01/09/2026

Superseded General Decision Number: DC20250001

State: District of Columbia

Construction Types: Heavy (Heavy and Sewer and Water Line) 
and Highway


County: District of Columbia Statewide.

HEAVY CONSTRUCTION PROJECTS (Including Sewer and Water Lines);
HIGHWAY CONSTRUCTION PROJECTS


Modification Number     Publication Date
          0              01/02/2026
'''


def test_construction_type_list_continued_on_a_line_starting_with_and():
    # DC20260001.1
    assert get_construction_types(DC_HEADER) == ['heavy', 'highway']
    assert restrictions(DC_HEADER) is None


def test_continuation_naming_no_construction_type_adds_none():
    # MI20260001.0 continues inside the parenthetical, naming no further type
    assert get_construction_types('''State: Michigan

Construction Types: Highway (Highway, Airport & Bridge xxxxx 
and Sewer/Incid. to Hwy.)


Counties: Michigan Statewide.
''') == ['highway']


# Minimum wages


def test_notice_for_a_stated_period():
    # MI20260101.2, as every flat-layout modification words it
    assert get_minimum_wages('''
Note: Executive Order 13658 generally applies to contracts subject
to the Davis-Bacon Act that were awarded on or between January 1,
2015 and January 29, 2022, and that have not been renewed or
extended on or after January 30, 2022. Executive Order 13658 does
not apply to contracts subject only to the Davis-Bacon Related Acts
regardless of when they were awarded. If a contract is subject to
Executive Order 13658, the contractor must pay all covered workers
at least $13.65 per hour (or the applicable wage rate listed on this
wage determination, if it is higher) for all hours spent performing on
the contract from May 11, 2026, through December 31, 2026.  The
applicable Executive Order minimum wage rate will be adjusted annually.
''') == [minimum_wage(13658, '13.65', '2026-05-11', '2026-12-31')]


def test_notice_for_a_year_is_taken_as_written():
    # MI20260101.0, published in January 2026 with the rate for 2025
    assert get_minimum_wages('''
Note: Executive Order 13658 generally applies to contracts
subject to the Davis-Bacon Act that were awarded on or between
January 1, 2015 and January 29, 2022, and that have not been
renewed or extended on or after January 30, 2022. Executive
Order 13658 does not apply to contracts subject only to the
Davis-Bacon Related Acts regardless of when they were awarded.
If a contract is subject to Executive Order 13658, the
contractor must pay all covered workers at least $13.30 per
hour (or the applicable wage rate listed on this wage
determination, if it is higher) for all hours spent performing
on the contract in 2025.  The applicable Executive Order
minimum wage rate will be adjusted annually.
''') == [minimum_wage(13658, '13.30', '2025-01-01', '2025-12-31')]


def test_two_orders_in_prose():
    document = (documents_path / 'AZ20220031.0.txt').read_text()
    assert get_minimum_wages(document) == [minimum_wage(14026, '15.00', '2022-01-01', '2022-12-31'),
                                           minimum_wage(13658, '11.25', '2022-01-01', '2022-12-31')]


def test_two_orders_in_a_boxed_table():
    # The order and rate are in the right-hand column; MN20240160.0's second cell drops the word 'spent'
    expected = [minimum_wage(14026, '17.20', '2024-01-01', '2024-12-31'),
                minimum_wage(13658, '12.90', '2024-01-01', '2024-12-31')]
    assert get_minimum_wages((documents_path / 'TX20240271.7.txt').read_text()) == expected
    assert get_minimum_wages((documents_path / 'MN20240160.0.txt').read_text()) == expected


def test_calendar_year_notice():
    assert get_minimum_wages((documents_path / 'NH20200021.4.txt').read_text()) == [
        minimum_wage(13658, '10.80', '2020-01-01', '2020-12-31')]


def test_document_without_a_notice_has_no_minimum_wage():
    # The territories' documents (PR, VI, GU, AS and CM) carry no Executive Order notice
    assert get_minimum_wages((Path(__file__).parent / 'scope' / 'VI20260001.1.txt').read_text()) is None


# Restrictions


def restrictions(document):
    state, document = document[26:28], unquote_document(document)
    return get_restrictions(document, get_counties(state, document))


def test_legacy_limit_running_on_from_the_construction_type_line():
    # NV20260001.0, whose limit sits above the county list, and ID20260036.0, whose line says what Heavy takes in
    assert restrictions('''"General Decision Number: NV20260001 01/02/2026

Superseded General Decision Number: NV20250001

State: Nevada

Construction Types: Building, Heavy and Highway
DEPARTMENT OF DEFENSE - TONOPAH TEST RANGE (TTR) AND NATIONAL 
TEST AND TRAINING RANGE (NTTR)    


Counties: Clark, Lincoln and Nye Counties in Nevada.

Modification Number     Publication Date
          0             01/02/2026
''') == 'DEPARTMENT OF DEFENSE - TONOPAH TEST RANGE (TTR) AND NATIONAL TEST AND TRAINING RANGE (NTTR)'
    assert restrictions('''"General Decision Number: ID20260036 01/02/2026

Superseded General Decision Number: ID20250036

State: Idaho

Construction Type: Heavy
HEAVY CONSTRUCTION, Including water and sewer line construction 
and heavy construction projects on treatment plants and 
industrial (power plants, manufacturing plants, processing 
plants, etc.) sites


County: Adams County in Idaho.

Modification Number     Publication Date
          0             01/02/2026
''') is None


def test_flat_header_line_limiting_the_decision():
    # AZ20260005.1
    assert restrictions('''"General Decision Number: AZ20260005 05/18/2026


State: Arizona


Construction Types: Residential


Counties: Arizona Counties of 
Apache, Coconino and Navajo




Navajo Indian Reservation Only


Modification Number     Publication Date
''') == 'Navajo Indian Reservation Only'


def test_dredging_is_a_limit_only_where_the_construction_types_dont_make_it_part_of_heavy():
    # HI20260001.0, whose paragraph only names the construction types, and SC20260004.0, a dredging decision
    assert restrictions('''"General Decision Number: HI20260001 01/02/2026

Superseded General Decision Number: HI20250001

State: Hawaii

Construction Types: Building, Heavy (Heavy and Dredging),
Highway and Residential


Counties: Hawaii Statewide.

BUILDING CONSTRUCTION PROJECTS; RESIDENTIAL CONSTRUCTION
PROJECTS (consisting of single family homes and apartments up
to and  including 4 stories); HEAVY AND HIGHWAY CONSTRUCTION
PROJECTS AND DREDGING


Modification Number     Publication Date
''') is None
    assert restrictions('''"General Decision Number: SC20260004 01/02/2026

Superseded General Decision Number: SC20250004

State: South Carolina

Construction Type: Heavy Dredging
DREDGING

Counties: South Carolina Statewide.
STATEWIDE

DREDGING

Modification Number     Publication Date
''') == 'DREDGING'


def test_legacy_paragraph_with_a_limit_is_kept_whole():
    # AZ20260005.0, where the limit and the residential definition share a paragraph
    assert restrictions('''"General Decision Number: AZ20260005 01/02/2026

Superseded General Decision Number: AZ20250005

State: Arizona

Construction Type: Residential

Counties: Apache, Coconino and Navajo Counties in Arizona.


NAVAJO INDIAN RESERVATION ONLY  RESIDENTIAL CONSTRUCTION
PROJECTS (consisting of single family homes and apartments up
to and including four stories)


Modification Number     Publication Date
''') == ('NAVAJO INDIAN RESERVATION ONLY RESIDENTIAL CONSTRUCTION PROJECTS (consisting of single family homes and '
             'apartments up to and including four stories)')


def test_limit_on_one_construction_type_is_kept_whole():
    # IA20260028.4: each construction type's line is its own paragraph, the first wrapped inside its parenthesis
    assert restrictions('''"General Decision Number: IA20260028 06/25/2026


State: Iowa


Construction Types: Heavy and Highway


Counties: Iowa Counties of 
Woodbury, Worth and Wright




Heavy Construction (Does not include work on or pertaining to the Mississippi 
or Missouri Rivers or on Water and Sewage Treatment Plants)

Highway Construction (does not include building structures in rest areas)


Modification Number     Publication Date
''') == ('Heavy Construction (Does not include work on or pertaining to the Mississippi or Missouri Rivers or on Water '
             'and Sewage Treatment Plants); Highway Construction (does not include building structures in rest areas)')


def test_exclusion_already_applied_to_the_records_is_not_repeated():
    # NY20260002.2's 'Excludes Building Construction in COLUMBIA, FULTON, GREENE & MONTGOMERY Counties' takes those
    # counties' building records out, so it isn't a restriction too
    assert restrictions((documents_path / 'NY20260002.2.txt').read_text()) is None


def test_notes_and_additions_are_not_restrictions():
    # VA20260025.1: the independent city key and the 29 CFR 1.6(c)(1) notice
    assert restrictions('''"General Decision Number: VA20260025 05/18/2026


State: Virginia


Construction Types: Heavy


Counties: Virginia Counties of 
Bland, Carroll, Dickenson, Grayson, 
Henry, Lee, Russell, Wise, Wythe, 
Martinsville*, Norton* and Galax*




* Designates Independent City

Non-collectively bargained prevailing wage and fringe benefits rates within 
this general wage determination were revised pursuant to 29 CFR 1.6(c)(1) 
on 12/13/2024.


Modification Number     Publication Date
''') is None
    # KS20260016.0: what the heavy construction includes
    assert restrictions('''"General Decision Number: KS20260016 01/02/2026


State: Kansas

Construction Type: Heavy

County: Ellis County in Kansas.

HEAVY CONSTRUCTION PROJECTS (including sewer/water
construction).


Modification Number     Publication Date
''') is None


def test_standard_highway_definition_is_not_a_restriction():
    # AL20260122.0: the flat layout drops this definition, which every legacy highway decision in the South carries
    assert restrictions('''"General Decision Number: AL20260122 01/02/2026


State: Alabama

Construction Type: Highway

County: Barbour County in Alabama.

HIGHWAY CONSTRUCTION PROJECTS (excluding tunnels, building
structures in rest area projects & railroad construction;
bascule, suspension & spandrel arch bridges designed for
commercial navigation, bridges involving marine construction;
and other major bridges).


Modification Number     Publication Date
''') is None


def test_paragraph_under_a_county_heading_is_kept_as_written():
    # IL20260016.0: the heading is written for some of the decision's counties, so the standard definitions under it
    # are kept with it
    assert restrictions('''"General Decision Number: IL20260016 01/02/2026

Superseded General Decision Number: IL20250016

State: Illinois

Construction Types: Heavy and Highway

Counties: Alexander, Clay, Crawford, Edwards, Effingham, 
Fayette, Franklin, Gallatin, Hamilton, Hardin, Jackson, Jasper, 
Jefferson, Johnson, Lawrence, Marion, Massac, Perry, Pope, 
Pulaski, Randolph, Richland, Saline, Union, Wabash, Wayne, 
White and Williamson Counties in Illinois.

CRAWFORD, EFFINGHAM & JASPER COUNTIES:

HEAVY CONSTRUCTION PROJECTS (including Sewer & Water Line
Construction & Drainage Projects) & HIGHWAY CONSTRUCTION
PROJECTS (excluding tunnels, building structures in rest area
projects, and railroad construction; bascule, suspension &
spandrel arch bridges; bridges designed for commercial
navigation; bridges involving marine construction, other major
bridges).


Modification Number     Publication Date
''') == (
        'CRAWFORD, EFFINGHAM & JASPER COUNTIES: HEAVY CONSTRUCTION PROJECTS (including Sewer & Water Line Construction '
        '& Drainage Projects) & HIGHWAY CONSTRUCTION PROJECTS (excluding tunnels, building structures in rest area '
        'projects, and railroad construction; bascule, suspension & spandrel arch bridges; bridges designed for '
        'commercial navigation; bridges involving marine construction, other major bridges).')


def test_county_heading_printed_right_under_the_county_list():
    # IL20260053.0
    assert restrictions('''"General Decision Number: IL20260053 01/02/2026

Superseded General Decision Number: IL20250053

State: Illinois

Construction Type: Residential

County: Boone County in Illinois.
BOONE COUNTY:

RESIDENTIAL CONSTRUCTION PROJECTS (consisting of single family
homes and apartments up to and including 4 stories)


Modification Number     Publication Date
''') == (
        'BOONE COUNTY: RESIDENTIAL CONSTRUCTION PROJECTS (consisting of single family homes and apartments up to and '
        'including 4 stories)')


def test_header_paragraph_under_parts_of_counties_is_kept():
    # IL20260017.3
    assert restrictions('''"General Decision Number: IL20260017 01/30/2026

Superseded General Decision Number: IL20250017

State: Illinois

Construction Types: Heavy and Highway

Counties: Macoupin and Montgomery Counties in Illinois.

MACOUPIN (upper 1/2) & MONTGOMERY (upper 1/2, INCLUDING
WAGGONER, STANDARD CITY, & NORTH THEREOF) COUNTIES:


HEAVY CONSTRUCTION PROJECTS (including Sewer & Water Line
Construction & Drainage Projects)


Modification Number     Publication Date
''') == (
        'MACOUPIN (upper 1/2) & MONTGOMERY (upper 1/2, INCLUDING WAGGONER, STANDARD CITY, & NORTH THEREOF) COUNTIES: '
        'HEAVY CONSTRUCTION PROJECTS (including Sewer & Water Line Construction & Drainage Projects)')


def test_older_documents_end_the_header_at_the_minimum_wage_note():
    # AZ20240039.7 puts the Executive Order notes above the modification table
    assert restrictions((documents_path / 'AZ20240039.7.txt').read_text()) is None
