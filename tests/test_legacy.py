'''Legacy-layout documents: header counties and construction types, fringe forms, and footnotes.

Each rate block and header is copied from the source document named in the test. Rate blocks go under a minimal legacy
header with the counties they need.
'''

import pytest

from build_records import create_wage_determinations
from parse_document import get_construction_types, get_counties, get_job_wages


def legacy_document(state, counties, blocks):
    header = (f'"General Decision Number: {state}20260001 01/02/2026\n\nState: Somewhere\n\n'
              f'Construction Types: Building\n\nCounties: {counties} Counties in Somewhere.\n\n'
              'Modification Number     Publication Date\n          0             01/02/2026\n\n')
    return header + blocks.strip('\n') + '\n\n' + '=' * 64 + '\n'


def parse_rows(state, counties, blocks):
    return get_job_wages(state, legacy_document(state, counties, blocks))


def fringes(rows):
    return [row.wage['fringe'] for row in rows]


# Header counties


def test_independent_city_asterisks_are_dropped():
    # VA20260143.0, where the header also names the cities Prince William County decisions add
    header = '''"General Decision Number: VA20260143 01/02/2026

Superseded General Decision Number: VA20250143

State: Virginia

Construction Type: Residential

Counties: Manassas Park*, Manassas* and Prince William
Counties in Virginia.


*INDEPENDENT CITIES
'''
    assert get_counties('VA', header) == ['Manassas Park', 'Manassas', 'Prince William']


def test_independent_city_named_like_a_county_is_called_city():
    # VA20260116.0, named as its flat-layout modifications name it
    header = '''"General Decision Number: VA20260116 01/02/2026

Superseded General Decision Number: VA20250116

State: Virginia

Construction Type: Highway

Counties: Fairfax, Fairfax* and Falls Church* Counties in
Virginia.

*including the independent cities of Falls Church and Fairfax
'''
    assert get_counties('VA', header) == ['Fairfax', 'Fairfax City', 'Falls Church']


def test_lost_accent_is_named_as_in_the_flat_layout():
    # PR20260006.0, where the source has a replacement character for the accent of Bayamón
    header = '''"General Decision Number: PR20260006 01/02/2026

Superseded General Decision Number: PR20250006

State: Puerto Rico

Construction Type: Highway

County: Bayam�n County in Puerto Rico.

HIGHWAY CONSTRUCTION PROJECTS
'''
    assert get_counties('PR', header) == ["Bayamo'n"]


def test_statewide_decision_names_no_counties():
    # OR20260001.0: the county regex used to run on into the header text and fail as junk
    header = '''"General Decision Number: OR20260001 01/02/2026

Superseded General Decision Number: OR20250001

State: Oregon

Construction Type: Highway

Counties: Oregon Statewide.

HIGHWAY CONSTRUCTION PROJECTS

Modification Number     Publication Date
          0             01/02/2026

 BROR0001-031 06/01/2025
'''
    assert get_counties('OR', header) == []


# Header construction types


def test_construction_types_run_on_after_a_line_ending_in_and():
    # CA20260026.2
    header = '''"General Decision Number: CA20260026 01/23/2026

Superseded General Decision Number: CA20250026

State: California

Construction Types: Building, Heavy (Heavy and Dredging) and
Highway


County: San Bernardino County in California.
'''
    assert get_construction_types(header) == ['building', 'heavy', 'highway']


def test_construction_types_run_on_after_a_line_ending_in_a_comma():
    # IL20260020.0
    header = '''State: Illinois

Construction Types: Building Landscape, Heavy Landscape,
Highway Landscape and Residential Landscape

Counties: Cook County in Illinois.
'''
    assert get_construction_types(header) == ['building', 'heavy', 'highway', 'residential']


# Fringe forms


def test_amount_then_percentage():
    # AZ20260007.0
    (row,) = parse_rows('AZ', 'Gila', '''
 ELEC0518-001 08/01/2024

APACHE COUNTY [South of Highway 66]; All of GILA COUNTY; NAVAJO
COUNTY [South and East of boundary beginning at a point where
Clear Creek crosses the Coconino-Navajo County line, extending
Northeasterly along Clear Creek and Northeasterly to Cottonwood
Wash, along Cottonwood Wash North easterly to where it
intersects the Navajo Indian Reservation, then East along the
Navajo Indian Reservation Boundary line to a point where it
intersects the Navajo-Apache County Line]; and PINAL COUNTY
[North of the line, ""First Standard Parallel South"" and East of
the line, ""Second Guide Meridian East""]


                                  Rates          Fringes

ELECTRICIAN......................$ 34.50      9.75+13.25%
----------------------------------------------------------------
''')
    # The model holds a percentage to three places
    assert row.wage == {'rate': '34.50', 'fringe': {'fixed': '9.75', 'percentage': '0.133'}}


def test_amount_with_a_dollar_sign():
    # CO20260003.0
    rows = parse_rows('CO', 'Adams', '''
 ELEC0111-002 09/01/2025

                                  Rates          Fringes

Line Construction:
     Groundmen...................$ 27.39     21.25%+$8.50
     Line Equipment Operator.....$ 44.27     21.25%+$8.50
     Lineman and Welder..........$ 61.36     24.25%+$8.50
----------------------------------------------------------------
''')
    assert fringes(rows) == [{'fixed': '8.50', 'percentage': '0.212'}, {'fixed': '8.50', 'percentage': '0.212'},
                             {'fixed': '8.50', 'percentage': '0.242'}]


def test_two_amounts_are_added():
    # WI20260021.0; the flat-layout modification 1 has 25.82
    (row,) = parse_rows('WI', 'Forest', '''
 ELEC0388-005 05/31/2021

FOREST, LANGLADE, LINCOLN, ONEIDA & VILAS COUNTIES

                                  Rates          Fringes

ELECTRICIAN......................$ 23.16     15.725+10.10
----------------------------------------------------------------
''')
    assert row.wage['fringe'] == {'fixed': '25.825'}


def test_percentages_are_added_including_fractions():
    # OK20260037.0
    (row,) = parse_rows('OK', 'Tulsa', '''
 ELEC1141-027 06/01/2019

                                  Rates          Fringes

ELECTRICIAN (Low Voltage
Wiring, Alarm Installation,
and Sound and Communications
Systems Installation Only).......$ 21.60 3%+12%+1/2%+8.60
----------------------------------------------------------------
''')
    assert row.wage == {'rate': '21.60', 'fringe': {'fixed': '8.60', 'percentage': '0.155'}}


def test_mixed_number_percentage():
    # TX20260023.0
    rows = parse_rows('TX', 'Harris', '''
  SUTX1990-003 02/09/1990

                                  Rates          Fringes

CARPENTER........................$  9.00

ELECTRICIAN......................$ 13.45       .80+8 1/2%
----------------------------------------------------------------
''')
    assert fringes(rows) == [{'fixed': '0.00'}, {'fixed': '.80', 'percentage': '0.085'}]


def test_weekly_fringe_fails():
    # IN20260017.0: the record model has no weekly amount
    with pytest.raises(ValueError, match='Weekly fringe'):
        parse_rows('IN', 'Lake', '''
 TEAM0414-002 07/01/2024

                                  Rates          Fringes

TRUCK DRIVER (Water Truck).......$ 39.81        838.45/WK
----------------------------------------------------------------
''')


def test_unrecognized_fringe_fails():
    with pytest.raises(ValueError, match='Unrecognized fringe'):
        parse_rows('IN', 'Lake', '''
 TEAM0414-002 07/01/2024

                                  Rates          Fringes

TRUCK DRIVER (Water Truck).......$ 39.81        838.45/DAY
----------------------------------------------------------------
''')


@pytest.mark.parametrize(('state', 'block', 'fringe'), [
    # TX20260216.0; modification 1 has 11.48
    ('TX', '''
 PLUM0142-004 07/02/2025

                                  Rates          Fringes

  Plumber........................$ 38.97             1148
----------------------------------------------------------------
''', {'fixed': '11.48'}),
    # NJ20260020.0, the second row; ELEC0102-016 has 40.5% at the same rate
    ('NJ', '''
 ELEC0102-018 06/02/2025

                                  Rates          Fringes

  Electricians:
     Work on single family
     homes and apartments not
     to exceed four-unit
     apartments..................$ 13.63             40.5
----------------------------------------------------------------
''', {'percentage': '0.405'}),
])
def test_mistyped_fringe_is_corrected(state, block, fringe):
    (row,) = parse_rows(state, 'Somerset', block)
    assert row.wage['fringe'] == fringe


# Footnotes


def test_footnote_letter_carries_the_footnote_and_its_holidays():
    # DE20260010.0
    (row,) = parse_rows('DE', 'Kent', '''
 ENGI0542-008 05/01/2025

                                  Rates          Fringes

POWER EQUIPMENT OPERATOR
(Backhoe/Excavator/Trackhoe,
Crane, Forklift, and Scraper)....$ 48.73          32.23+A

  FOOTNOTE:  A.  PAID HOLIDAYS:  New Year's Day, Memorial Day,
  Independence Day, Labor Day, Thanksgiving Day, Christmas
  Day, and Election Day (provided the employee works the
  scheduled work day following the holiday.)

----------------------------------------------------------------
''')
    assert row.wage['fringe']['fixed'] == '32.23'
    assert row.notes.startswith("FOOTNOTE: A. PAID HOLIDAYS: New Year's Day, Memorial Day,")
    assert row.wage['fringe']['holidays'] == ["New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day',
                                              'Election Day', 'Thanksgiving Day', 'Christmas Day']


def test_footnote_paying_by_the_day_or_week_stays_in_the_notes():
    # IN20260009.0, the first two of five rows: the fringe column holds only the footnote letter
    rows = parse_rows('IN', 'Lake', '''
 TEAM0135-010 04/01/2025

                                  Rates          Fringes

TRUCK DRIVER
     GROUP 1.....................$ 32.67                A
     GROUP 2.....................$ 33.17                A

A: $36.40 PER DAY & 450.00 PER WEEK.

----------------------------------------------------------------
''')
    assert fringes(rows) == [{'fixed': '0.0'}, {'fixed': '0.0'}]
    assert [row.notes for row in rows] == ['A: $36.40 PER DAY & 450.00 PER WEEK.'] * 2


def test_vacation_footnote_on_every_hour_is_a_percentage():
    # NH20260003.1; the flat-layout modification 2 folds the 8% into the fringe
    rows = parse_rows('NH', 'Rockingham', '''
* ENGI0025-001 10/01/2025

STATEWIDE

                                  Rates          Fringes

Dredging:
     CLASS C2....................$ 37.15        14.57+a+b
     CLASS D.....................$ 30.86        14.15+a+b

FOOTNOTES APPLICABLE TO ABOVE CRAFTS:
  a. PAID HOLIDAYS:  New Year's Day, Martin Luther King, Jr.'s
  Birthday, Memorial Day, Good Friday, Independence Day,
  Labor Day, Veterans' Day, Thanksgiving Day and Christmas Day
  b. VACATION:  Eight percent (8%) of the straight time rate,
  multiplied by the total hours worked.

----------------------------------------------------------------
''')
    assert fringes(rows)[1] == {'fixed': '14.15', 'percentage': '0.08', 'holidays': [
        "New Year's Day", 'Martin Luther King Jr. Day', 'Good Friday', 'Memorial Day', 'Independence Day',
        'Labor Day', 'Veterans Day', 'Thanksgiving Day', 'Christmas Day']}


def test_footnote_text_with_a_dollar_amount_is_not_a_rate_row():
    # IL20260020.0: 'a.$500.00 per week pension.' used to count as a rate row and fail the document
    rows = parse_rows('IL', 'Lake', '''
* TEAM0301-001 06/01/2024

LAKE AND MCHENRY COUNTIES

                                  Rates          Fringes

TRUCK DRIVER
     2-3 AXLES...................$ 44.54          13.40+a
     4 AXLES.....................$ 44.69          13.40+a

FOOTNOTES:
a.$500.00 per week pension.
b. Lowboy is an additional $1.50 per hour

  Paid Holidays:  New Year's Day, Memorial Day, Independence
  Day, Labor Day, Thanksgiving Day, and Christmas Day.

----------------------------------------------------------------
''')
    assert [row.wage['rate'] for row in rows] == ['44.54', '44.69']
    assert rows[0].notes.startswith('FOOTNOTES: a.$500.00 per week pension. b. Lowboy')
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day',
                                                  'Thanksgiving Day', 'Christmas Day']


def test_footnote_letter_without_footnote_text():
    # NY20260101.0 marks the fringe but prints no footnote, as does its flat-layout successor
    (row,) = parse_rows('NY', 'Albany', '''
 ELEV0035-004 01/01/2025

                                  Rates          Fringes

ELEVATOR MECHANIC................$ 57.73       38.435+a+b
----------------------------------------------------------------
''')
    assert row.wage['fringe'] == {'fixed': '38.435'}
    assert row.notes is None


def test_hand_checked_elevator_split_keeps_its_reading():
    # MO20260025.0: the vacation split and holidays come from the elevator table, not the notes
    rows = parse_rows('MO', 'Jackson', '''
 ELEV0003-001 01/01/2025

                                  Rates          Fringes

ELEVATOR MECHANIC................$ 62.73       38.435+a+b

FOOTNOTES:
  a)  Employer contributes 8% of regular basic hourly rate as
  as vacation pay credit for employees with more than 5 years
  of service, and 6% for less than 5 years of service
  b) Eight paid holidays:  New Year's Day, Memorial Day,
  Independence Day, Labor Day, Thanksgiving Day Friday after
  Thanksgiving Day, Veterans' Day and Christmas Day

----------------------------------------------------------------
''')
    assert [row.job['classification'] for row in rows] == ['ELEVATOR MECHANIC (6 months to 5 years)',
                                                           'ELEVATOR MECHANIC (5 years or more)']
    assert [row.wage['fringe']['percentage'] for row in rows] == ['0.06', '0.08']
    assert [row.notes for row in rows] == [None, None]


# Records


def test_statewide_decision_has_no_records():
    # AK20260001.0 names no counties, so there is nothing to expand the rates into
    document = legacy_document('AK', 'Alaska', '''
 BOIL0502-002 01/01/2025

                                  Rates          Fringes

BOILERMAKER......................$ 58.33            28.79
----------------------------------------------------------------
''').replace('Counties: Alaska Counties in Somewhere.', 'Counties: Alaska Statewide.')
    with pytest.raises(ValueError, match='No wage determinations found'):
        create_wage_determinations('AK20260001', 0, False, document)


def test_records_cover_every_construction_type_in_a_run_on_list():
    # CA20260026.2's header with one of its rate blocks
    document = '''"General Decision Number: CA20260026 01/23/2026

Superseded General Decision Number: CA20250026

State: California

Construction Types: Building, Heavy (Heavy and Dredging) and
Highway


County: San Bernardino County in California.

Modification Number     Publication Date
          0              01/02/2026

 ASBE0005-002 09/01/2024

                                  Rates          Fringes

Asbestos Workers/Insulator   
(Includes the application of   
all insulating materials,   
protective coverings,   
coatings, and finishes to all   
types of mechanical systems).....$ 56.32            26.52
================================================================
'''
    records = create_wage_determinations('CA20260026', 2, False, document)
    assert [r.construction_type for r in records] == ['building', 'heavy', 'highway']
