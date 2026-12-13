'''Legacy-layout documents: header counties and construction types, fringe forms, and footnotes.

Each rate block and header is copied from the source document named in the test. Rate blocks go under a minimal legacy
header with the counties they need.
'''

import pytest

from build_records import create_wage_determinations
from parse_document import get_construction_types, get_counties, get_job_wages, unquote_document


def legacy_document(state, counties, blocks, construction_types='Building'):
    header = (f'"General Decision Number: {state}20260001 01/02/2026\n\nState: Somewhere\n\n'
              f'Construction Types: {construction_types}\n\nCounties: {counties} Counties in Somewhere.\n\n'
              'Modification Number     Publication Date\n          0             01/02/2026\n\n')
    return header + blocks.strip('\n') + '\n\n' + '=' * 64 + '\n'


def parse_rows(state, counties, blocks, construction_types='Building'):
    return get_job_wages(state, unquote_document(legacy_document(state, counties, blocks, construction_types)))


def scopes(rows):
    return [(row.job['classification'], row.counties and sorted(row.counties),
             row.construction_types and sorted(row.construction_types)) for row in rows]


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
    # The model holds a percentage to four places
    assert row.wage == {'rate': '34.50', 'fringe': {'fixed': '9.75', 'percentage': '0.1325'}}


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
    assert fringes(rows) == [{'fixed': '8.50', 'percentage': '0.2125'}, {'fixed': '8.50', 'percentage': '0.2125'},
                             {'fixed': '8.50', 'percentage': '0.2425'}]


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


def test_weekly_fringe_is_a_periodic_amount():
    # IN20260017.0; the flat-layout successors print 0.00 for it
    (row,) = parse_rows('IN', 'Lake', '''
 TEAM0414-002 07/01/2024

                                  Rates          Fringes

TRUCK DRIVER (Water Truck).......$ 39.81        838.45/WK
----------------------------------------------------------------
''')
    assert row.wage['fringe'] == {'fixed': '0.0', 'periodic': [{'amount': '838.45', 'period': 'week'}]}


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


def test_footnote_no_fringe_names_governs_the_whole_block():
    # OH20260001.0
    (row,) = parse_rows('OH', 'Belmont', '''
 ELEC0038-002 04/28/2025

                                  Rates          Fringes

ELECTRICIAN
     Excluding Sound &
     Communications Work.........$ 46.63            24.92

FOOTNOTES;
  a. 6 Paid Holidays: New Year's Day; Memorial Day; July 4th;
  Labor Day; Thanksgiving Day; & Christmas Day
  b. 1 week's paid vacation for 1 year's service; 2 weeks' paid
  vacation for 2 or more years' service

----------------------------------------------------------------
''')
    assert row.notes.startswith("FOOTNOTES; a. 6 Paid Holidays: New Year's Day;")
    assert row.wage['fringe'] == {'fixed': '24.92', 'holidays': [
        "New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day', 'Thanksgiving Day', 'Christmas Day']}


def test_row_without_a_letter_in_a_lettered_block_carries_the_footnote_as_notes_only():
    # NY20260039.0, whose finishers' fringe alone names no footnote
    rows = parse_rows('NY', 'Warren', '''
 BRNY0002-004 07/01/2024

ALBANY CHAPTER

                                  Rates          Fringes

BRICKLAYER
     MARBLE, TILE AND TERRAZZO
      & WORKERS..................$ 34.66          19.58+a
     MARBLE, TILE AND TERRAZZO
     FINISHERS...................$ 29.38            19.16

FOOTNOTE:
  a. PAID HOLIDAYS: Memorial Day, July the 4th, Labor Day,
  Thankgiving Day (provided the employee is employed one day
  before and one day after the holiday.

----------------------------------------------------------------
''')
    assert [row.notes[:25] for row in rows] == ['FOOTNOTE: a. PAID HOLIDAY'] * 2
    assert [row.wage['fringe'].get('holidays') for row in rows] == [
        ['Memorial Day', 'Independence Day', 'Labor Day', 'Thanksgiving Day'], None]


def test_footnote_paying_by_the_day_and_week_is_a_periodic_fringe():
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
    assert fringes(rows) == [{'fixed': '0.0', 'periodic': [{'amount': '36.40', 'period': 'day'},
                                                          {'amount': '450.00', 'period': 'week'}]}] * 2
    assert [row.notes for row in rows] == ['A: $36.40 PER DAY & 450.00 PER WEEK.'] * 2


def test_periodic_fringe_under_a_letter_the_fringe_does_not_name_is_left_in_the_notes():
    # VI20260002.0: c is a monthly amount for the rows that name it; d is for none of these
    rows = parse_rows('VI', 'St. Croix', '''
 SUVI2024-001 02/09/1990

                                  Rates          Fringes

BOILERMAKER......................$  8.42            a+b+c
  
Insulation Mechanic..............$  7.67          .17+e+f

FOOTNOTES:

  a. 6-2/3 (six and two-thirds) hours vacation pay per month
  when a minimum of 120 hours is worked in the month.
b  10 Paid Holidays
c. $25.52 per month
d. $23.16 per month.
e. 11 Paid Holidays
f. 12 hours per month paid vacation.

----------------------------------------------------------------
''')
    assert fringes(rows) == [{'fixed': '0.0', 'periodic': [{'amount': '25.52', 'period': 'month'}]},
                             {'fixed': '.17'}]
    assert all('d. $23.16 per month.' in row.notes for row in rows)


def test_benefit_amounts_after_an_hourly_premium_are_periodic_fringes():
    # IL20260009.0: the weekly amounts sit under footnote a after the low-boy premium, which stays in the notes
    (row,) = parse_rows('IL', 'Cook', '''
 TEAM0786-001 06/01/2025

COOK COUNTY - BUILDING AND RESIDENTIAL

                                  Rates          Fringes

TRUCK DRIVER  
     2 & 3 Axles.................$ 53.95           0.30+a

FOOTNOTES:

  a.  An additional $.20 per axle shall be paid for all
  vehicles with more than six (6) axles.
   
  Low-Boy work classification is an additional $1.50 per
  hour.
     Health and Welfare: $445.00 per week
     Pension: $408 per week.

  B.  900 straight time hours or more in 1 calendar year for
  the same employer shall receive 1 week paid vacation; 3
  years - 2 weeks paid vacation; 10 years - 3 weeks paid
  vacation; 20 years - 4 weeks paid vacation.

----------------------------------------------------------------
''')
    assert row.wage['fringe'] == {'fixed': '0.30', 'periodic': [{'amount': '445.00', 'period': 'week'},
                                                                {'amount': '408', 'period': 'week'}]}


def test_statement_under_the_rates_that_they_are_per_day_covers_the_block():
    # CA20260001.0
    rows = parse_rows('CA', 'Alpine', '''
 CARP0619-004 07/01/2025

                                  Rates          Fringes

Diver  
     (1) Wet.....................$ 901.92           26.18
     (2) Standby.................$ 450.96           26.18
     (3) Tender..................$ 442.96           26.18
     (4) Assistant Tender........$ 418.96           26.18

Amounts in ""Rates' column are per day
----------------------------------------------------------------
''')
    assert [(row.wage['rate'], row.wage['unit']) for row in rows] == [
        ('901.92', 'day'), ('450.96', 'day'), ('442.96', 'day'), ('418.96', 'day')]


def test_daily_rate_without_a_dotted_leader_is_a_row():
    # OH20260001.0
    rows = parse_rows('OH', 'Allen, Hardin and Wyandot', '''
 CARP1090-002 05/01/2025

ALLEN, HARDIN & WYANDOT

                                  Rates          Fringes

Piledrivermen & Diver's Tender...$ 35.94            28.39

DIVERS - $250.00 per day
----------------------------------------------------------------
''')
    assert [(row.job['classification'], row.wage, row.notes) for row in rows] == [
        ("Piledrivermen & Diver's Tender", {'rate': '35.94', 'fringe': {'fixed': '28.39'}}, None),
        ('DIVERS', {'rate': '250.00', 'unit': 'day', 'fringe': {'fixed': '0.00'}}, None)]
    assert all(sorted(row.counties) == ['Allen', 'Hardin', 'Wyandot'] for row in rows)


def test_per_day_wages_note_over_hourly_amounts_sets_no_unit():
    # MA20260002.0, two of the fifteen rows: the footnote calls groups 8 and 9 per day wages, but their rates are
    # hourly amounts
    rows = parse_rows('MA', 'Barnstable', '''
 ENGI0098-005 12/01/2024

                                  Rates          Fringes

Power equipment operators:  
     Group  8....................$ 44.06          31.04+A
     Group  9....................$ 44.37          31.04+A

HAZARDOUS WASTE PREMIUM  $2.00

FOOTNOTE FOR POWER EQUIPMENT OPERATORS:  
Group 8 and Group 9 are per day wages.  
  A.  Paid Holidays: New year's Day, Washington's Birthday,
  Memorial Day, Independence Day, Labor Day, Columbus Day,
  Veterans Day, Thanksgiving Day and Christmas Day
----------------------------------------------------------------
''')
    assert not any('unit' in row.wage for row in rows)
    assert all('per day wages' in row.notes for row in rows)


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
    assert all(row.notes.startswith('FOOTNOTES: a) Employer contributes 8%') for row in rows)


def test_elevator_split_for_a_mixed_case_classification():
    # NJ20260027.1 writes the classification in mixed case
    rows = parse_rows('NJ', 'Burlington', '''
 ELEV0005-004 01/01/2025

                                  Rates          Fringes

  Elevator mechanic..............$ 71.85       38.435+a+b

  A.  PAID VACATION: Employer contributes 8% of basic hourly
  rate for 5 years or more of service or 6% for 6 months to 5
  years of service.

  B. Eight Paid Holidays (provided employee has worked 5
  consecutive days before and the working day after the
  holiday):  New Years's Day; Memorial Day; Independence Day;
  Labor Day; Veteran's Day; Thanksgiving Day and the Friday
  after Thanksgiving Day, and Christmas Day.

----------------------------------------------------------------
''')
    assert [row.job['classification'] for row in rows] == ['Elevator mechanic (6 months to 5 years)',
                                                           'Elevator mechanic (5 years or more)']
    assert [row.wage['fringe']['percentage'] for row in rows] == ['0.06', '0.08']
    assert all(len(row.wage['fringe']['holidays']) == 8 for row in rows)


def test_holiday_table_needs_a_holiday_footnote():
    # VA20260002.0: the VA plumber holidays come from union blocks' footnotes, and this survey block has none
    rows = parse_rows('VA', 'Alleghany', '''
  SUVA2013-012 01/11/2016

                                  Rates          Fringes

CARPENTER........................$ 15.60             0.00
  
LABORER:  Common or General......$ 13.20             2.00
  
OPERATOR:    
Backhoe/Excavator/Trackhoe.......$ 14.11             0.00
  
PLUMBER..........................$ 21.74             5.45
  
ROOFER...........................$ 15.56             3.06
  
SHEET METAL WORKER, Includes   
HVAC Duct Installation...........$ 16.88             2.30
  
TRUCK DRIVER:  Dump Truck........$ 11.25             0.57
----------------------------------------------------------------
''')
    assert [row.wage['fringe'] for row in rows if row.job['classification'].startswith(('PLUMBER', 'SHEET METAL'))] == [
        {'fixed': '5.45'}, {'fixed': '2.30'}]


# Scope


def test_block_header_names_the_counties():
    # MI20260009.0, where the block after a county's own block covers the rest
    rows = parse_rows('MI', 'Antrim, Benzie, Charlevoix, Emmet, Kalkaska, Leelanau, Manistee, Missaukee and Wexford',
                      '''
 ENGI0325-015 06/01/2025

MANISTEE COUNTY

                                  Rates          Fringes

OPERATOR:  Power Equipment  
     Backhoe/Excavator; Loader; 
     Roller......................$ 44.00            25.25

  PAID HOLIDAYS: New Year's Day, Memorial Day, Fourth of July,
  Labor Day, Thanksgiving Day and Christmas Day.

----------------------------------------------------------------
 ENGI0325-027 06/01/2025

REMAINING COUNTIES

                                  Rates          Fringes

OPERATOR:  Power Equipment  
     Backhoe/Excavator; Loader; 
     Roller......................$ 44.00            25.25

  PAID HOLIDAYS: New Year's Day, Memorial Day, Fourth of July,
  Labor Day, Thanksgiving Day and Christmas Day.

----------------------------------------------------------------
''')
    assert [sorted(row.counties) for row in rows] == [
        ['Manistee'],
        ['Antrim', 'Benzie', 'Charlevoix', 'Emmet', 'Kalkaska', 'Leelanau', 'Missaukee', 'Wexford']]


def test_remainder_of_state_leaves_out_what_other_blocks_name_but_not_counties_they_name_in_part():
    # MI20260001.1, with fewer counties
    rows = parse_rows('MI', 'Kent, Livingston, Macomb, Monroe and Wayne', '''
* CARP0004-004 06/01/2025

REMAINDER OF STATE

                                  Rates          Fringes

CARPENTER ( Piledriver)..........$ 35.57            21.54
----------------------------------------------------------------
* CARP0004-005 06/01/2025

LIVINGSTON (Townships of Brighton, Deerfield, Genoa, Hartland,
Oceola & Tyrone), MACOMB, MONROE AND WAYNE COUNTIES


                                  Rates          Fringes

CARPENTER (Piledriver)...........$ 41.37            28.69
----------------------------------------------------------------
''')
    assert [sorted(row.counties) for row in rows] == [
        ['Kent', 'Livingston'], ['Livingston', 'Macomb', 'Monroe', 'Wayne']]


def test_block_without_counties_is_the_remainder_of_blocks_of_the_same_job():
    # IN20260004.1, with fewer counties: ROOF0119-005 has no county line, and 'Roofers:' over 'Roofer' is the same
    # job as 'ROOFER'
    rows = parse_rows('IN', 'Brown, Clark, Dearborn, Floyd, Harrison, Ohio, Ripley, Switzerland and Wayne', '''
 ROOF0042-005 08/01/2024

DEARBORN, OHIO and RIPLEY COUNTIES

                                  Rates          Fringes

Roofers:
     Roofer......................$ 33.00            19.51
----------------------------------------------------------------
 ROOF0106-013 07/01/2025

CLARK, FLOYD, HARRISON and SWITZERLAND COUNTIES

                                  Rates          Fringes

ROOFER...........................$ 30.97            14.66
----------------------------------------------------------------
 ROOF0119-005 09/01/2025

                                  Rates          Fringes

ROOFER...........................$ 32.00            16.61
----------------------------------------------------------------
''')
    assert [sorted(row.counties) for row in rows] == [
        ['Dearborn', 'Ohio', 'Ripley'], ['Clark', 'Floyd', 'Harrison', 'Switzerland'], ['Brown', 'Wayne']]


def test_block_without_counties_keeps_them_beside_another_job_of_its_craft():
    # NY20260003.0: MILLWRIGHT shares the CARP prefix with the carpenters but is not their job
    rows = parse_rows('NY', 'Bronx, Kings, New York, Queens and Richmond', '''
 CARP0020-001 07/01/2025

Richmond County

                                  Rates          Fringes

CARPENTER (BUILDING &
RESIDENTIAL)
     Carpenters..................$ 59.05            48.08
----------------------------------------------------------------
 CARP0740-001 07/01/2025

                                  Rates          Fringes

MILLWRIGHT.......................$ 60.83            58.03
----------------------------------------------------------------
''', 'Building and Residential')
    assert [row.counties and sorted(row.counties) for row in rows] == [['Richmond'], None]


def test_statewide_block_keeps_every_county():
    # OH20260001.0, with fewer counties and rows: ELEC0071-010 says it is statewide
    rows = parse_rows('OH', 'Allen, Hardin, Lucas, Van Wert and Wyandot', '''
 ELEC0071-010 01/06/2025

Statewide

                                  Rates          Fringes

Line Construction
     Equipment Operator..........$ 40.44         4%+16.09
----------------------------------------------------------------
 ELEC0245-001 08/26/2024

ALLEN, HARDIN, VAN WERT & WYANDOT (Crawford, Jackson,
Marseilles, Mifflin, Richland, Ridge & Salem Townships)


                                  Rates          Fringes

Line Construction
     Equipment Operator..........$ 32.95         28%+7.85
----------------------------------------------------------------
''', 'Heavy and Highway')
    assert [row.counties and sorted(row.counties) for row in rows] == [None, ['Allen', 'Hardin', 'Van Wert', 'Wyandot']]


def test_block_without_counties_keeps_them_beside_groups_of_other_jobs():
    # MA20260010.0, with two groups of each block: LABO1421-002's groups are wrecking laborers' jobs, which LABO0473-005
    # numbers alike for other jobs
    rows = parse_rows('MA', 'Berkshire, Franklin, Hampden and Hampshire', '''
 LABO0473-005 12/01/2024

FRANKLIN (Except Orange and Warrick); HAMPDEN and HAMPSHIRE
COUNTIES (with the exception of Chesterfield, Cummington,
Goshen, Middlefield, Plainfield, and Worthington)


                                  Rates          Fringes

Laborers:
     Group 1.....................$ 35.00            29.70
     Group 2.....................$ 35.00            29.70

LABORERS CLASSIFICATIONS

  Group 1:  Carpenter tenders, cement finisher tenders,
  laborers, wrecking laborers

  Group 2:  Asphalt rakers, fence and guard rail erectors,
  laser beam operator, mason tender, pipelayer, pneumatic
  drill operator, pneumatic tool operator, wagon drill
  operator

----------------------------------------------------------------
 LABO1421-002 12/02/2024

                                  Rates          Fringes

Laborers:
     Group 1.....................$ 46.25            29.70
     Group 2.....................$ 47.00            29.70

Group 1: Adzeman, Wrecking Laborer.
Group 2: Burners, Jackhammers.

----------------------------------------------------------------
''', 'Heavy')
    assert [row.counties for row in rows if row.rate_identifier == 'LABO1421-002'] == [None, None]


def test_lakes_townships_and_counties_of_another_state_are_not_counties():
    # OH20260001.0, under a header that names the state as documents do
    document = legacy_document('OH', 'Belmont, Carroll, Erie, Hancock, Jefferson, Lake, Monroe and Warren', '''
 BROH0009-002 06/01/2024

BELMONT & MONROE COUNTIES and the Townships of Warren & Mt.
Pleasant and the Village  of Dillonvale in JEFFERSON COUNTY


                                  Rates          Fringes

Bricklayer, Stonemason...........$ 33.39            20.06
----------------------------------------------------------------
 BROH0046-002 06/01/2024

ERIE, HANCOCK and WYANDOT (Tymochtee, Crawford, Ridge &
Richland Townships) COUNTIES & the Islands of Lake Erie north
of Sandusky


                                  Rates          Fringes

Bricklayer, Stonemason...........$ 33.39            20.06
----------------------------------------------------------------
 ELEC0246-001 10/28/2024

Carroll, Columbiana, Harrison and Jefferson Counties in Ohio;
Brooke and Hancock Counties in West Virginia.


                                  Rates          Fringes

ELECTRICIAN......................$ 44.00     30.38%+24.31
----------------------------------------------------------------
''').replace('State: Somewhere', 'State: Ohio')
    assert [sorted(row.counties) for row in get_job_wages('OH', document)] == [
        ['Belmont', 'Jefferson', 'Monroe'], ['Erie', 'Hancock'], ['Carroll', 'Jefferson']]


def test_places_in_a_county_are_its_area():
    # OH20260001.0
    (row,) = parse_rows('OH', 'Belmont, Jefferson and Monroe', '''
 BROH0009-002 06/01/2024

BELMONT & MONROE COUNTIES and the Townships of Warren & Mt.
Pleasant and the Village  of Dillonvale in JEFFERSON COUNTY


                                  Rates          Fringes

Bricklayer, Stonemason...........$ 33.39            20.06
----------------------------------------------------------------
''')
    assert sorted(row.counties) == ['Belmont', 'Jefferson', 'Monroe']
    assert row.areas == {'Jefferson': 'the Townships of Warren & Mt. Pleasant and the Village of Dillonvale'}


def test_misspelled_state_after_a_county_list_is_the_decisions_own():
    # CO20260002.0
    document = legacy_document('CO', 'Adams, Mesa and Weld', '''
 ELEC0111-007 01/01/2025

MESA COUNTY in COLRADO.

                                  Rates          Fringes

ELECTRICIAN......................$ 31.75            13.25
----------------------------------------------------------------
''').replace('State: Somewhere', 'State: Colorado')
    assert [sorted(row.counties) for row in get_job_wages('CO', document)] == [['Mesa']]


def test_rate_lines_name_the_counties_and_cement_mason_is_not_mason_county():
    # WA20260085.0
    rows = parse_rows('WA', 'Grays Harbor, Island, Jefferson, Mason and San Juan', '''
 SHEE0066-038 06/01/2025

                                  Rates          Fringes

SHEET METAL WORKER (Including   
HVAC Duct and Metal Roof   
Installation)  
     Grays Harbor, Jefferson, 
     and Mason Counties..........$ 52.40            32.72
     Island and San Juan 
     Counties....................$ 52.84            31.16
----------------------------------------------------------------
  SUWA2011-005 06/27/2014

                                  Rates          Fringes

CARPENTER........................$ 20.96             0.00
  
CEMENT MASON/CONCRETE FINISHER...$ 27.83             0.00
----------------------------------------------------------------
''')
    assert [row.counties and sorted(row.counties) for row in rows] == [
        ['Grays Harbor', 'Jefferson', 'Mason'], ['Island', 'San Juan'], None, None]


def test_row_counties_narrow_the_block_header():
    # MO20260001.1, whose header gives the union of the rows' counties
    rows = parse_rows('MO', 'Jefferson, Lincoln, Montgomery, St Charles, Warren and Washington', '''
 LABO0110-005 05/01/2025

Jefferson and Washington Counties

                                  Rates          Fringes

LABORER (Jefferson County)
     GROUP 1.....................$ 40.36            15.96
     GROUP 2.....................$ 40.36            15.96
LABORER (Washington County)
     GROUP 1.....................$ 37.25            15.96
     GROUP 2.....................$ 37.25            15.96
----------------------------------------------------------------
 LABO0660-006 06/02/2025

Lincoln, Montgomery, St Charles and Warren Counties

                                  Rates          Fringes

LABORER (Common or General)......$ 36.91            15.62
     Lincoln, Montgomery, and
     Warren Counties.............$ 39.76            15.96
     St. Charles County..........$ 41.18            15.96
----------------------------------------------------------------
''')
    assert [(row.job['classification'], sorted(row.counties)) for row in rows] == [
        ('LABORER (Jefferson County) (GROUP 1)', ['Jefferson']),
        ('LABORER (Jefferson County) (GROUP 2)', ['Jefferson']),
        ('LABORER (Washington County) (GROUP 1)', ['Washington']),
        ('LABORER (Washington County) (GROUP 2)', ['Washington']),
        # The indented rows under a row at the margin share its classification
        ('LABORER (Common or General)', ['Lincoln', 'Montgomery', 'St Charles', 'Warren']),
        ('LABORER (Common or General) (Lincoln, Montgomery, and Warren Counties)', ['Lincoln', 'Montgomery', 'Warren']),
        ('LABORER (Common or General) (St. Charles County)', ['St Charles'])]


def test_row_counties_outside_the_block_header_stand():
    # MI20260001.1, whose header names only the second row's counties, and NY20260008.0, whose header names only
    # the second row's townships
    rows = parse_rows('MI', 'Allegan, Bay, Clare, Kent, Livingston, Midland, Van Buren and Washtenaw', '''
 IRON0025-002 06/01/2025

BAY, CLARE, LIVINGSTON, MIDLAND AND WASHTENAW COUNTIES:


                                  Rates          Fringes

Ironworker - pre-engineered
metal building erector
     ALLEGAN, KENT, VAN
     BUREN COUNTIES:.............$ 28.80            27.43
     Bay, Livingston (east of
     Burkhardt Road), Midland,
     Washtenaw...................$ 30.02            28.13
IRONWORKER
     Ornamental and Structural...$ 36.55            35.93
----------------------------------------------------------------
''')
    assert [(sorted(row.counties), row.areas) for row in rows] == [
        (['Allegan', 'Kent', 'Van Buren'], None),
        (['Bay', 'Livingston', 'Midland', 'Washtenaw'], {'Livingston': 'east of Burkhardt Road'}),
        (['Bay', 'Clare', 'Livingston', 'Midland', 'Washtenaw'], None)]
    rows = parse_rows('NY', 'Cattaraugus and Chautauqua', '''
 LABO0621-002 07/01/2025

CHAUTAUQUA COUNTY (Townships of Ripley, Westfield, Portland,
Pomfret, Dunkirk, Sheridan, Hanover, Villenova, Arkwright,
Cherry Creek and Charlotte)


                                  Rates          Fringes

Laborers:
     CATTARAUGUS COUNTY AND
     CHAUTAUQUA COUNTY
     (Remaining Townships)
     HEAVY AND HIGHWAY
      GROUP 1....................$ 33.93            28.69
     CHAUTAUQUA COUNTY
     (Townships of Ripley,
     Westfield, Portland,
     Pomfret, Dunkirk,
     Sheridan, Hanover,
     Villenova, Arkwright,
     Cherry Creek and
     Charlotte) HEAVY AND
     HIGHWAY CONSTRUCTION
      GROUP 1....................$ 31.19            25.03
----------------------------------------------------------------
''', 'Heavy and Highway')
    assert [sorted(row.counties) for row in rows] == [['Cattaraugus', 'Chautauqua'], ['Chautauqua']]


def test_remaining_counties_row_takes_them_from_the_block_header():
    # IN20260006.0
    rows = parse_rows('IN', 'Clay, Daviess, Greene, Sullivan, Vigo and Warrick', '''
 BRIN0004-015 06/01/2024

TERRE HAUTE
CLAY, DAVIESS, GREENE, SULLIVAN and VIGO COUNTIES


                                  Rates          Fringes

BRICKLAYER
     BRICKLAYERS, STONE MASONS
     and POINTER/
     CLEANER/CAULKER.............$ 38.16            18.22
     CEMENT MASON (Greene and
     Sullivan Counties)..........$ 27.78            11.02
     CEMENT MASON (REMAINING
     COUNTIES)...................$ 37.16            18.22
----------------------------------------------------------------
''')
    assert [sorted(row.counties) for row in rows] == [
        ['Clay', 'Daviess', 'Greene', 'Sullivan', 'Vigo'], ['Greene', 'Sullivan'], ['Clay', 'Daviess', 'Vigo']]


PAINTERS_OF_WARREN = '''
 PAIN0057-022 05/01/2024

                                  Rates          Fringes

Painters: (ERIE, McKEAN, AND   
WARREN (Including Columbus   
and Freehold twps) COUNTIES)  
     Brush and Roller............$ 26.37            24.89
----------------------------------------------------------------
 PAIN0057-027 06/01/2023

CAMERON, CRAWFORD, POTTER, WARREN, (Excluding Columbus and
Freehold twps)


                                  Rates          Fringes

PAINTER  
     Brush and Roller............$ 30.56            23.72
----------------------------------------------------------------
'''


def test_places_a_county_includes_are_its_area_when_another_block_excludes_them():
    # PA20260002.3, with fewer counties and rows
    rows = parse_rows('PA', 'Cameron, Crawford, Erie, McKean, Potter and Warren', PAINTERS_OF_WARREN)
    assert [row.areas for row in rows] == [
        {'Warren': 'Columbus and Freehold twps'}, {'Warren': 'Excluding Columbus and Freehold twps'}]


def test_places_a_county_includes_limit_nothing_alone():
    # The same block without the one that excludes the places
    rows = parse_rows('PA', 'Erie, McKean and Warren', PAINTERS_OF_WARREN.split(' PAIN0057-027')[0])
    assert [row.areas for row in rows] == [None]


def test_places_a_county_includes_are_its_area_when_another_block_of_the_classification_names_it():
    # CO20260003.0, with fewer counties: PLUM0003-003 covers parts of Kit Carson, Lincoln and Park, so the towns
    # PLUM0058-010 says they include are its parts of them
    counties = 'Alamosa, Clear Creek, Elbert, Kit Carson, Lincoln and Park'
    rows = parse_rows('CO', counties, '''
 PLUM0003-003 06/01/2024

CLEAR CREEK, GILPIN, GRAND, JACKSON, LAKE, LOGAN, MORGAN,
PHILLIPS, SEDGWICK, SUMMIT, WASHINGTON, AND YUMA. PARTS OF
ELBERT, EAGLE, KIT CARSON, LINCOLN, AND PARK COUNTIES


                                  Rates          Fringes

PLUMBER..........................$ 50.68            20.15
----------------------------------------------------------------
 PLUM0058-010 07/01/2024

ALAMOSA, BACA, BENT, CHAFFEE, CHEYENNE, CONEJOS, COSTILLA,
CROWLEY, CUSTER, ELBERT (Southern portion including towns of
Elbert, Matherson and Simla), FREMONT, HUERFANO, KIOWA, KIT
CARSON (Including towns of Dfalgler, Siebert, Vona, Stratton
and Bethune), LAS ANIMAS, LINCOLN (Including towns of Geona and
Arriba in the southern portion of the county), MINERAL, OTERO,
PARK (Including towns of Fauplay, Hartsel and Lake George),
PROWERS, PUEBLO, RIO GRANDE, AND SAGUACHE  COUNTIES


                                  Rates          Fringes

PLUMBER..........................$ 45.90            17.17
----------------------------------------------------------------
''', 'Heavy')
    assert rows[0].areas == {county: 'Part of the county' for county in ('Elbert', 'Kit Carson', 'Lincoln', 'Park')}
    assert rows[1].areas == {
        'Elbert': 'Southern portion including towns of Elbert, Matherson and Simla',
        'Kit Carson': 'towns of Dfalgler, Siebert, Vona, Stratton and Bethune',
        'Lincoln': 'towns of Geona and Arriba in the southern portion of the county',
        'Park': 'towns of Fauplay, Hartsel and Lake George'}


def test_area_rows_take_their_area_definition():
    # CA20260018.3, with one county the block doesn't name
    rows = parse_rows('CA', 'Alameda, Contra Costa, Fresno, Monterey, San Benito, San Francisco, San Mateo, Santa '
                      'Clara and Santa Cruz', '''
* SHEE0104-001 07/01/2025

AREA 1: ALAMEDA, CONTRA COSTA, SAN FRANCISCO, SAN MATEO, SANTA
CLARA

AREA 2: MONTEREY & SAN BENITO

AREA 3: SANTA CRUZ


                                  Rates          Fringes

SHEET METAL WORKER  
     AREA 1:
      Mechanical Contracts 
      under $200,000.............$ 55.92            45.29
      All Other Work.............$ 64.06            46.83
     AREA 2......................$ 58.52            38.67
     AREA 3......................$ 55.16            34.18
----------------------------------------------------------------
 SHEE0104-007 07/01/2021

FRESNO, KINGS, AND MADERA COUNTIES:

                                  Rates          Fringes

SHEET METAL WORKER...............$ 44.07            40.79
----------------------------------------------------------------
''')
    # Fresno, which no area places, has its sheet metal worker rate in SHEE0104-007, so the area rows leave it out
    area_1 = ['Alameda', 'Contra Costa', 'San Francisco', 'San Mateo', 'Santa Clara']
    assert [sorted(row.counties) for row in rows[:4]] == [area_1, area_1, ['Monterey', 'San Benito'], ['Santa Cruz']]


def test_zone_rows_take_their_zone_definitions_written_with_a_dash():
    # MI20260001.1, with fewer counties and the definition of distribution work cut out
    rows = parse_rows('MI', 'Alger, Bay, Kent, Macomb, Monroe, Oakland, Washtenaw and Wayne', '''
 LABO1076-005 04/01/2025

MICHIGAN STATEWIDE

                                  Rates          Fringes

LABORER (DISTRIBUTION WORK)
     Zone 1......................$ 28.41            13.45
     Zone 2......................$ 24.55            13.45
     Zone 3......................$ 23.55            13.45
     Zone 4......................$ 22.92            13.45
     Zone 5......................$ 22.95            13.45

  Underground Duct Layer Pay: $.40 per hour above the base pay
  rate.

Zone 1 - Macomb, Oakland and Wayne
Zone 2 - Monroe and Washtenaw
  Zone 3 - Bay
  Zone 4 - Alger
Zone 5 - Remaining Counties in Michigan

----------------------------------------------------------------
''')
    assert [sorted(row.counties) for row in rows] == [
        ['Macomb', 'Oakland', 'Wayne'], ['Monroe', 'Washtenaw'], ['Bay'], ['Alger'], ['Kent']]


def test_area_rows_take_the_parts_of_counties_defined_under_county_headings():
    # CA20260019.4, without the group descriptions: area 1 is twelve whole counties and parts of three more, defined
    # county by county, and area 2 the rest of those three
    rows = parse_rows('CA', 'Alameda, Contra Costa, El Dorado, Marin, Monterey, Napa, Placer, Sacramento, San Benito, '
                      'San Francisco, Santa Clara, Santa Cruz, Solano, Sonoma, Yolo and Yuba', '''
 ENGI0003-011 06/30/2025

SEE AREA DESCRIPTIONS BELOW

                                  Rates          Fringes

OPERATOR:  Power Equipment   
(LANDSCAPE WORK ONLY)  
     GROUP 1
      AREA 1.....................$ 55.85            28.56
      AREA 2.....................$ 57.85            28.56
     GROUP 2
      AREA 1.....................$ 52.25            28.56
      AREA 2.....................$ 54.25            28.56
     GROUP 3
      AREA 1.....................$ 47.64            28.56
      AREA 2.....................$ 49.64            28.56

AREA DESCRIPTIONS:

  AREA 1: ALAMEDA, CONTRA COSTA, MARIN,  NAPA, SACRAMENTO, SAN
  BENITO, SAN FRANCISCO, SANTA CLARA, SANTA CRUZ, SOLANO,
  YOLO, AND YUBA COUNTIES


  THE REMAINING COUNTIES ARE SPLIT BETWEEN AREA 1 AND AREA 2 AS
  NOTED BELOW:

ELDORADO COUNTY:
Area 1: North Central part
Area 2: Remainder

MONTEREY COUNTY 
Area 1: Remainder 
Area 2: Southwestern part

PLACER COUNTY:
Area 1: All but the Central portion
Area 2: Remainder

----------------------------------------------------------------
''')
    # Sonoma, which SAM.gov's cut-short descriptions don't place, keeps both areas' rows with no area, since no other
    # block gives it landscape operators. 'THE REMAINING COUNTIES ARE SPLIT' heads the split counties; it doesn't make
    # area 1 the remaining counties.
    area_1 = {'Alameda', 'Contra Costa', 'El Dorado', 'Marin', 'Monterey', 'Napa', 'Placer', 'Sacramento', 'San Benito',
              'San Francisco', 'Santa Clara', 'Santa Cruz', 'Solano', 'Sonoma', 'Yolo', 'Yuba'}
    assert [row.counties for row in rows[:2]] == [area_1, {'El Dorado', 'Monterey', 'Placer', 'Sonoma'}]
    assert 'Sonoma' not in rows[0].areas and 'Sonoma' not in rows[1].areas
    assert rows[0].areas['El Dorado'] == 'North Central part'
    assert rows[0].areas['Placer'] == 'All but the Central portion'
    assert rows[1].areas['Monterey'] == 'Southwestern part'


def test_area_named_before_the_word_area():
    # WA20260001.1, without the group definitions
    rows = parse_rows('WA', 'Adams, Asotin, Benton, Columbia, Douglas, Ferry, Franklin, Garfield, Grant, King, '
                      'Lincoln, Okanogan, Pend Oreille, Spokane, Stevens, Walla Walla and Whitman', '''
 LABO0238-004 06/01/2025

A-1 AREA: ASOTIN, BENTON, FRANKLIN, GARFIELD, LINCOLN, SPOKANE,
WALLA WALLA, AND WHITMAN COUNTIES
A-2 AREA: ADAMS,COLUMBIA,DOUGLAS (East of 120th Meridian),
FERRY, GRANT, OKANOGAN, PEND OREILLE, AND STEVENS COUNTIES


                                  Rates          Fringes

LABORER (A-1)  
     GROUP 1.....................$ 34.03            16.90
     GROUP 2.....................$ 37.13            16.90
     GROUP 3.....................$ 37.46            16.90
     GROUP 4.....................$ 37.80            16.90
     GROUP 5.....................$ 38.14            16.90
LABORER (A-2)  
     GROUP 1.....................$ 37.03            16.90
     GROUP 2.....................$ 40.13            16.90
     GROUP 3.....................$ 40.46            16.90
     GROUP 4.....................$ 40.80            16.90
     GROUP 5.....................$ 41.14            16.90

----------------------------------------------------------------
 LABO0242-003 06/01/2025

KING COUNTY

                                  Rates          Fringes

LABORER  
     GROUP 1.....................$ 36.07            15.79
----------------------------------------------------------------
''')
    # King, which neither area places, has its laborers in LABO0242-003
    assert [sorted(row.counties) for row in rows[:10:5]] == [
        ['Asotin', 'Benton', 'Franklin', 'Garfield', 'Lincoln', 'Spokane', 'Walla Walla', 'Whitman'],
        ['Adams', 'Columbia', 'Douglas', 'Ferry', 'Grant', 'Okanogan', 'Pend Oreille', 'Stevens']]
    assert rows[5].areas == {'Douglas': 'East of 120th Meridian'}


def test_area_definitions_in_the_classification_over_the_rows():
    # WA20260001.1, without the zone pay and group definitions; area 1 is defined twice, once per zone center
    rows = parse_rows('WA', 'Adams, Asotin, Benton, Chelan, Columbia, Douglas, Ferry, Franklin, Garfield, Grant, '
                      'King, Kittitas, Lincoln, Okanogan, Pend Oreille, Spokane, Stevens, Walla Walla, Whitman and '
                      'Yakima', '''
 TEAM0690-004 06/01/2024

ADAMS, ASOTIN, BENTON, CHELAN, COLUMBIA, DOUGLAS, FERRY,
FRANKLIN, GARFIELD, GRANT KITTITAS, LINCOLN, OKANOGAN, PEND
OREILLE, SPOKANE, STEVENS, WALLA WALLA, WHITMAN AND YAKIMA
COUNTIES


                                  Rates          Fringes

Truck drivers: (AREA 1:   
SPOKANE ZONE CENTER: Adams,   
Chelan, Douglas, Ferry,   
Grant, Kittitas, Lincoln,   
Okanogan, Pen Oreille,   
Spokane, Stevens, and Whitman   
Counties   
  
AREA 1: LEWISTON ZONE CENTER:   
Asotin, Columbia, and   
Garfield Counties  
  
AREA 2: PASCO ZONE CENTER:   
Benton, Franklin, Walla Walla   
and Yakima Counties)  
     AREA 1:
      GROUP 1....................$ 36.83            20.93
      GROUP 2....................$ 39.47            20.93
      GROUP 3....................$ 39.58            20.93
      GROUP 4....................$ 39.91            20.93
      GROUP 5....................$ 40.02            20.93
      GROUP 6....................$ 40.22            20.93
      GROUP 7....................$ 40.56            20.93
      GROUP 8....................$ 40.88            20.93
     AREA 2:
      GROUP 1....................$ 33.83            20.93
      GROUP 2....................$ 36.47            20.93
      GROUP 3....................$ 36.58            20.93
      GROUP 4....................$ 36.91            20.93
      GROUP 5....................$ 37.02            20.93
      GROUP 6....................$ 37.22            20.93
      GROUP 7....................$ 37.56            20.93
      GROUP 8....................$ 37.88            20.93

----------------------------------------------------------------
''')
    assert sorted(rows[0].counties) == ['Adams', 'Asotin', 'Chelan', 'Columbia', 'Douglas', 'Ferry', 'Garfield',
                                        'Grant', 'Kittitas', 'Lincoln', 'Okanogan', 'Pend Oreille', 'Spokane',
                                        'Stevens', 'Whitman']
    assert sorted(rows[8].counties) == ['Benton', 'Franklin', 'Walla Walla', 'Yakima']


def test_bare_zone_heading_over_a_county_list_defines_the_zone():
    # MA20260001.0
    rows = parse_rows('MA', 'Barnstable, Bristol, Dukes, Essex, Middlesex, Nantucket, Norfolk and Suffolk', '''
 ASBE0006-001 09/01/2024

                                  Rates          Fringes

Insulator/asbestos worker  
     Includes the application 
     of all insulating 
     materials, protective 
     coverings, coatings, and 
     finishes to all types of 
     mechanical systems
      (ZONE A)...................$ 55.45            36.63
      (ZONE B)...................$ 55.45            36.63

ZONES:

ZONE A
  BARNSTABLE COUNTY (Brewster, Chatham, Dennis, Eastham,
  Harwich, Orleans, Provincetown, Truro, Wellfleet, Yarmouth)
  BRISTOL COUNTY (Easton), MIDDLESEX COUNTY, and NORFOLK
  COUNTY (Avon, Braintree, Brookline, Canton, Cohasset,
  Dedham, Dover, Foxborough, Holbrook, Medfield, Medway,
  Millis, Milton, Needham, Norfolk, Norwood, Quincy,
  Randolph, Sharon, Stoughton, Walpole, Wellesley, Westwood,
  Weymouth)

ZONE B
  BARNSTABLE COUNTY (Barnstable, Bourne, Falmouth, Mashpee,
  Sandwich), BRISTOL COUNTY (All cities except Easton),and
  NORFOLK COUNTY (Bellingham, Franklin, Plainville)

----------------------------------------------------------------
 ASBE0006-010 09/01/2024

BARNSTABLE (Barnstable, Bourne, Falmouth, Mashpee and
Sandwich); BRISTOL (Acushnet, Attleboro city, Berkeley,
Dartmouth, Dighton, Fairhaven, Fall river City, Freetown,
Marion, Mansfield, New Bedford City, North Attleboro, Norton,
Raynham, Rehoboth, Seekonk, Somerset, Swansea, Taunton City and
Westport); DUKES; NANTUCKET; NORFOLK (Bellingham, Franklin,
Plainville, and Wrentham); PLYMOUTH (Lakeville, Mattapoisett,
Middleboro, Rochester and Wareham)


                                  Rates          Fringes

Insulator/asbestos worker   
(Includes the application of   
all insulating materials,   
protective coverings,   
coatings and finishes to all   
types of mechanical systems.)....$ 55.45            36.63
----------------------------------------------------------------
''')
    # Dukes and Nantucket have their insulators in ASBE0006-010. No block gives Essex or Suffolk insulators, so they
    # keep both zones' rows, with no area.
    assert [sorted(row.counties) for row in rows[:2]] == [
        ['Barnstable', 'Bristol', 'Essex', 'Middlesex', 'Norfolk', 'Suffolk'],
        ['Barnstable', 'Bristol', 'Essex', 'Norfolk', 'Suffolk']]
    assert rows[0].areas['Bristol'] == 'Easton' and rows[1].areas['Bristol'] == 'All cities except Easton'


def test_block_pricing_one_area_covers_every_county_it_names():
    # CA20260019.4, cut short: the rows are area 1's rates and area 2 is paid more, so the area 1 definition, which
    # leaves out Sutter, doesn't narrow them
    rows = parse_rows('CA', 'El Dorado, Napa, Sutter and Yolo', '''
 ENGI0003-009 06/30/2025

EL DORADO, NAPA, SUTTER, AND YOLO COUNTIES

""AREA 1"" WAGE RATES ARE LISTED BELOW

""AREA 2"" RECEIVES AN ADDITIONAL $2.00 PER HOUR ABOVE AREA 1
RATES.

SEE AREA DESCRIPTIONS BELOW


                                  Rates          Fringes

OPERATOR:  Power Equipment   
(AREA 1:)  
     GROUP 1.....................$ 65.54            34.69

AREA DESCRIPTIONS:

AREA 1: NAPA AND YOLO COUNTIES

ELDORADO COUNTY:
Area 1: North Central part
Area 2: Remainder

----------------------------------------------------------------
''')
    assert rows[0].counties == {'El Dorado', 'Napa', 'Sutter', 'Yolo'}


def test_heading_over_rows_gives_their_construction_types():
    # NY20260007.0, cut off before the block's notes
    rows = parse_rows('NY', 'Dutchess, Orange, Sullivan and Ulster', '''
 ENGI0825-007 07/01/2025

ORANGE, ULSTER AND SULLIVAN COUNTIES

                                  Rates          Fringes

Power Equipment Operator  
     BUILDING, HEAVY & HIGHWAY
      GROUP 1....................$ 61.72            37.50
      GROUP 2....................$ 60.13            37.50
----------------------------------------------------------------
''', 'Building, Heavy and Highway')
    assert scopes(rows) == [
        ('Power Equipment Operator (BUILDING, HEAVY & HIGHWAY GROUP 1)', ['Orange', 'Sullivan', 'Ulster'],
         ['building', 'heavy', 'highway']),
        ('Power Equipment Operator (BUILDING, HEAVY & HIGHWAY GROUP 2)', ['Orange', 'Sullivan', 'Ulster'],
         ['building', 'heavy', 'highway'])]


def test_heading_listing_types_up_to_construction_gives_every_type_in_it():
    # NY20260003.0, cut off before the block's holidays
    rows = parse_rows('NY', 'Bronx, Kings, New York, Queens and Richmond', '''
 LABO0731-001 07/01/2023

                                  Rates          Fringes

LABORER
     Building, Heavy and
     Residential Construction
      LABORER: (Asbestos, Lead,
      Hazardous Waste Removal
      (including
      soil)/CEMENT/CONCRETE......$ 44.50            52.08
      UTILITY LABORER............$ 44.35            52.08
----------------------------------------------------------------
''', 'Building, Heavy, Highway and Residential')
    assert [row.construction_types for row in rows] == [{'building', 'heavy', 'residential'}] * 2


# NY20260003.0, cut off before the group definitions
LIST_HEADING_BLOCK = '''
 ENGI0014-002 07/01/2025

                                  Rates          Fringes

Power Equipment Operator
     BUILDING & RESIDENTIAL
      GROUP 1....................$ 92.32            38.95
      GROUP 2....................$ 97.79            38.95
----------------------------------------------------------------
'''
# NY20260003.0: the list is in the classification at the margin
LIST_CLASSIFICATION_BLOCK = '''
 CARP0020-001 07/01/2025

Richmond County

                                  Rates          Fringes

CARPENTER (BUILDING &
RESIDENTIAL)
     Carpenters..................$ 59.05            48.08
----------------------------------------------------------------
'''
# IL20260009.0: the paragraph names the block's types, and each row narrows them
NARROWED_BLOCK = '''
 CARP0555-001 06/01/2022

BUILDING, HEAVY, AND HIGHWAY

                                  Rates          Fringes

CARPENTER
     Carpenter, Lather,
     Millwright, Piledriver,
     and Soft Floor Layer
      Building...................$ 52.01            38.85
      Heavy & Highway............$ 52.01            38.85
----------------------------------------------------------------
'''


@pytest.mark.parametrize(('block', 'construction_types', 'expected'), [
    (LIST_HEADING_BLOCK, 'Building, Heavy, Highway and Residential', [{'building', 'residential'}] * 2),
    (LIST_CLASSIFICATION_BLOCK, 'Building, Heavy, Highway and Residential', [{'building', 'residential'}]),
    # A list naming only types the decision lacks scopes nothing
    (LIST_HEADING_BLOCK, 'Heavy and Highway', [None] * 2),
    (NARROWED_BLOCK, 'Building, Heavy, Highway and Residential', [{'building'}, {'heavy', 'highway'}]),
])
def test_type_list_heading_without_construction_gives_its_types(block, construction_types, expected):
    rows = parse_rows('NY', 'Bronx, Kings, New York, Queens and Richmond', block, construction_types)
    assert [row.construction_types for row in rows] == expected


def test_row_at_the_margin_after_indented_rows_starts_a_new_classification():
    # GA20220313.0
    rows = parse_rows('GA', 'Barrow', '''
 PLUM0072-003 08/01/2021

                                  Rates          Fringes

PIPEFITTER  
     (Excluding HVAC Pipe and 
     Unit Installation)..........$ 33.68            16.11
     (HVAC Pipe Installation 
     Only).......................$ 31.68            16.11
     (HVAC Unit Installation 
     Only).......................$ 31.68            16.11
PLUMBER..........................$ 33.68            16.11
----------------------------------------------------------------
''')
    assert [row.job['classification'] for row in rows] == [
        'PIPEFITTER (Excluding HVAC Pipe and Unit Installation)', 'PIPEFITTER (HVAC Pipe Installation Only)',
        'PIPEFITTER (HVAC Unit Installation Only)', 'PLUMBER']


def test_row_at_the_margin_after_group_definitions_starts_a_new_classification():
    # CA20260005.0, an excerpt of a survey block whose zone differentials sit between two classifications
    rows = parse_rows('CA', 'Del Norte, Lake and Mendocino', '''
*  SUCA1986-001 06/01/1986

                                  Rates          Fringes

Line Construction  
     LAKE AND MENDICINO 
     COUNTIES:
      Cable splicer..............$ 25.14          3%+4.74
      Ground person..............$ 18.28          3%+4.74
  ZONE DIFFERENTIAL:       
  Add to Zone 1 Base rate:         ZONE 2 - $2.40         
  ZONE 3 - $3.15         
  ZONE 4 - $3.90         
  ZONE 5 - $5.15
  
Marble and terrazzo setter.......$ 21.09             4.13
----------------------------------------------------------------
''')
    assert [(row.job['classification'], row.counties and sorted(row.counties)) for row in rows] == [
        ('Line Construction (LAKE AND MENDICINO COUNTIES: Cable splicer)', ['Lake', 'Mendocino']),
        ('Line Construction (LAKE AND MENDICINO COUNTIES: Ground person)', ['Lake', 'Mendocino']),
        ('Marble and terrazzo setter', None)]


def test_construction_types_given_county_by_county_are_left_to_the_header():
    # NY20260004.0, whose header limits building to Broome County
    document = '''"General Decision Number: NY20260004 01/02/2026

Superseded General Decision Number: NY20250004

State: New York

Construction Types: Building, Heavy and Highway

Counties: Broome and Chenango Counties in New York.

BUILDING CONSTRUCTION PROJECTS FOR BROOME COUNTY ONLY (does not
include single family homes and apartments up to and including
4 stories, HEAVY AND HIGHWAY CONSTRUCTION PROJECTS


Modification Number     Publication Date
          0             01/02/2026

 BOIL0197-004 01/01/2025

BROOME (Building, Heavy, and Highway) and CHENANGO (Heavy and
Highway)


                                  Rates          Fringes

BOILERMAKER......................$ 43.34            27.66
----------------------------------------------------------------

''' + '=' * 64 + '\n'
    records = create_wage_determinations('NY20260004', 0, False, document)
    assert sorted((record.location.county, record.construction_type.value) for record in records) == [
        ('Broome', 'building'), ('Broome', 'heavy'), ('Broome', 'highway'), ('Chenango', 'heavy'),
        ('Chenango', 'highway')]


def test_pay_conditions_over_and_right_under_the_rates_and_text_after_short_dash_lines_go_in_the_notes():
    # CA20260019.4 ENGI0003-009, cut down: the extra pay for area 2 is over the rates, and the crane groups follow a
    # dashed line shorter than the one between blocks. HI20260001.0 IRON0625-001: the footnote follows the rate with
    # no blank line.
    rows = parse_rows('CA', 'El Dorado and Napa', '''
 ENGI0003-009 06/30/2025

EL DORADO AND NAPA COUNTIES

""AREA 1"" WAGE RATES ARE LISTED BELOW

""AREA 2"" RECEIVES AN ADDITIONAL $2.00 PER HOUR ABOVE AREA 1
RATES.


                                  Rates          Fringes

OPERATOR:  Power Equipment
(AREA 1:)
     GROUP 1.....................$ 65.54            34.69

----------------------------------------------------------

     ALL CRANES AND ATTACHMENTS

GROUP 1: Clamshell and dragline over 7 cu. yds.; Crane, over
100 tons
-----------------------------------------------------------
----------------------------------------------------------------
 IRON0625-001 09/01/2024

                                  Rates          Fringes

Ironworkers:.....................$ 48.00            41.86
  a. Employees will be paid $.50 per hour more while working in
  tunnels and coffer dams.
----------------------------------------------------------------
''')
    assert [row.notes for row in rows] == [
        '"AREA 2" RECEIVES AN ADDITIONAL $2.00 PER HOUR ABOVE AREA 1 RATES. ALL CRANES AND ATTACHMENTS GROUP 1: '
        'Clamshell and dragline over 7 cu. yds.; Crane, over 100 tons',
        'a. Employees will be paid $.50 per hour more while working in tunnels and coffer dams.']
    assert [row.wage['rate'] for row in rows] == ['65.54', '48.00']


def test_county_parts_after_a_plural_a_comma_or_saying_the_whole_county():
    # CA20260019.0 PLUM0350-002, IN20260005.0 PAIN0027-005 and PLAS0438-002
    rows = parse_rows('IN', 'El Dorado, Jasper, Newton, Placer, Pulaski and Starke', '''
 PLUM0350-002 08/01/2023

EL DORADO AND PLACER COUNTIES (LAKE TAHOE BASIN ONLY)

                                  Rates          Fringes

Plumbers and Pipefitters.........$ 52.14            18.71
----------------------------------------------------------------
 PAIN0027-005 06/01/2025

NEWTON COUNTY, West of Highway #41

                                  Rates          Fringes

GLAZIER..........................$ 53.55            44.88
----------------------------------------------------------------
 PLAS0438-002 06/01/2018

PULASKI (NORTHERN 2/3), JASPER (N. EASTERN PORTION OF, WEST TO,
BUT NOT INCLUDING WHEATFIELD), STARKE (ENTIRETY)


                                  Rates          Fringes

CEMENT MASON/CONCRETE FINISHER...$ 36.01            25.40
----------------------------------------------------------------
''')
    assert [row.areas for row in rows] == [
        {'El Dorado': 'LAKE TAHOE BASIN ONLY', 'Placer': 'LAKE TAHOE BASIN ONLY'},
        {'Newton': 'West of Highway #41'},
        {'Pulaski': 'NORTHERN 2/3', 'Jasper': 'N. EASTERN PORTION OF, WEST TO, BUT NOT INCLUDING WHEATFIELD'}]


def test_detail_after_a_plural_reaches_back_only_through_its_own_list():
    # LA20260006.0 IRON0623-018: Plaquemines Parish is an item of its own, ahead of the list the line divides
    rows = parse_rows('LA', 'Lafourche, Livingston, Plaquemines, St. James, Tangipahoa, Terrebonne and Washington', '''
 IRON0623-018 01/01/2025

PLAQUEMINES PARISH, LAFOURCHE, LIVINGSTON, ST. JAMES,
TANGIPAHOA, TERREBONNE, and WASHINGTON PARISHES (West of a
straight line drawn from the Louisiana-Mississippi border, east
of the city limits of Warrenton, Louisiana, southwest through
Hammond, Louisiana to the Gulf of Mexico)


                                  Rates          Fringes

IRONWORKER.......................$ 34.75            13.86
----------------------------------------------------------------
''')
    assert len(rows[0].counties) == 7
    assert sorted(rows[0].areas) == ['Lafourche', 'Livingston', 'St. James', 'Tangipahoa', 'Terrebonne', 'Washington']


def test_observed_holidays_with_double_time_for_work_are_recorded():
    # KY20260064.0 ELEC0245-005, and NJ20260001.0's paid list with an observed day in it
    rows = parse_rows('KY', 'Boone', '''
 ELEC0245-005 08/28/2017

                                  Rates          Fringes

LINE CONSTRUCTION
     Truck Driver................$ 16.93     25.2%+5.50+A

  FOOTNOTE:  a. 6 Observed Holidays: New Year's Day; Memorial
  Day; Independence Day; Labor Day; Thanksgiving Day; &
  Christmas Day. Employees who work on a holiday shall be
  paid at a rate of double their applicable classified
  straight-time rates for the work performed on such holiday.
----------------------------------------------------------------
 ENGI0825-003 05/01/2025

                                  Rates          Fringes

POWER EQUIPMENT OPERATOR.........$ 56.59            37.50

PAID HOLIDAYS: New Year's Day, Washington's Birthday Observed,
Memorial Day, Independence Day, Labor Day, Presidential
Election Day, Veteran's Day, Thanksgiving Day and Christmas Day
----------------------------------------------------------------
''')
    # An observed list is read as paid, the reading that favors the worker
    assert rows[0].wage['fringe']['holidays'] == [
        "New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day', 'Thanksgiving Day', 'Christmas Day']
    assert '6 Observed Holidays' in rows[0].notes
    assert rows[1].wage['fringe']['holidays'] == [
        "New Year's Day", "Washington's Birthday", 'Memorial Day', 'Independence Day', 'Labor Day', 'Election Day',
        'Veterans Day', 'Thanksgiving Day', 'Christmas Day']


def test_observed_holidays_with_an_attendance_condition_on_holiday_pay_are_recorded():
    # PA20260003.0 IRON0405-002 (issue #33): holiday pay subject to working the days around Christmas is still holiday
    # pay, and Christmas Eve's four hours are recorded as Christmas Eve
    rows = parse_rows('PA', 'Philadelphia', '''
 IRON0405-002 07/01/2025

                                  Rates          Fringes

IRONWORKER, REINFORCING..........$ 50.39            36.05

  The following holidays shall be observed and when work is
  performed thereon it shall be paid for at twice the base
  rate: New Year's Day, Memorial Day, Independence Day, Labor
  Day, Thanksgiving Day, and Christmas Day.  Employees shall
  be off Christmas Eve Day and receive four hours pay.
  Employees who have to work on Christmas Eve Day shall work
  four hours and be paid for eight hours pay for the holiday.
  Any time worked beyond fours hours shall be paid at the
  double time rate plus the four hours holiday pay.  To
  receive holiday pay, the employee must work the day before
  Christmas Eve and the first working day after Christmas Day.

----------------------------------------------------------------
''')
    assert rows[0].wage['fringe']['holidays'] == [
        "New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day', 'Thanksgiving Day', 'Christmas Eve',
        'Christmas Day']
    assert rows[0].notes.startswith('The following holidays shall be observed')
    assert 'To receive holiday pay, the employee must work the day before Christmas Eve' in rows[0].notes


def test_holiday_the_list_says_is_unpaid_is_left_out():
    # NY20260007.0 IRON0417-001
    rows = parse_rows('NY', 'Dutchess', '''
 IRON0417-001 07/01/2025

                                  Rates          Fringes

IRONWORKER.......................$ 42.63          53.70+a

  a) Paid Holidays: New Year's Day, Memorial Day, Fourth of
  July, Labor Day, Thanksgiving Day, Day after Thanksgiving
  (unpaid), Christmas Day.

----------------------------------------------------------------
''')
    assert rows[0].wage['fringe']['holidays'] == [
        "New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day', 'Thanksgiving Day', 'Christmas Day']


def test_construction_type_headings_at_the_rows_depth_and_after_a_county_list():
    # NY20260007.0: '(BUILDING CONSTRUCTION:)' is indented like the rows it heads, and '(HEAVY & HIGHWAY)' after the
    # plural covers the whole county list
    rows = parse_rows('NY', 'Dutchess, Orange, Sullivan and Ulster', '''
* LABO0017-002 06/01/2023

                                  Rates          Fringes

LABORER  
     DUTCHESS COUNTY (Asbestos, 
     lead, toxic and hazardous 
     waste abatement and any 
     other environmental 
     related work): (BUILDING 
     CONSTRUCTION)
      GROUP 1....................$ 35.95            27.15
      GROUP 2....................$ 37.75            27.15
     DUTCHESS COUNTY (Asbestos, 
     lead, toxic and hazardous 
     waste abatement and any 
     other environmental 
     related work): (HEAVY & 
     HIGHWAY:)
      GROUP 2....................$ 44.80          32.45+a
      GROUP 3....................$ 49.40          32.45+a
     ORANGE AND ULSTER COUNTIES 
      (BUILDING CONSTRUCTION:)
      GROUP 1....................$ 35.95            27.15
      GROUP 2....................$ 37.75            27.15
      GROUP 3....................$ 40.50            27.15
     ORANGE, ULSTER, AND  
     SULLIVAN COUNTIES (HEAVY & 
     HIGHWAY)
      GROUP 1....................$ 40.80          32.45+a
      GROUP 2....................$ 44.80          32.45+a
      GROUP 3....................$ 49.40          32.45+a
      GROUP 4....................$ 54.70          32.45+a

----------------------------------------------------------------
''', 'Building, Heavy and Highway')
    assert [(row.wage['rate'], sorted(row.counties or []), sorted(row.construction_types or []))
            for row in rows] == [
        ('35.95', ['Dutchess'], ['building']),
        ('37.75', ['Dutchess'], ['building']),
        ('44.80', ['Dutchess'], ['heavy', 'highway']),
        ('49.40', ['Dutchess'], ['heavy', 'highway']),
        ('35.95', ['Orange', 'Ulster'], ['building']),
        ('37.75', ['Orange', 'Ulster'], ['building']),
        ('40.50', ['Orange', 'Ulster'], ['building']),
        ('40.80', ['Orange', 'Sullivan', 'Ulster'], ['heavy', 'highway']),
        ('44.80', ['Orange', 'Sullivan', 'Ulster'], ['heavy', 'highway']),
        ('49.40', ['Orange', 'Sullivan', 'Ulster'], ['heavy', 'highway']),
        ('54.70', ['Orange', 'Sullivan', 'Ulster'], ['heavy', 'highway'])]


def test_part_written_after_a_county_list_is_each_countys_area():
    # MA20260008.0: the piledriver rates split six counties at I-495 and the Cape Cod Canal
    counties = 'Barnstable, Bristol, Dukes, Essex, Middlesex, Nantucket, Norfolk, Plymouth and Suffolk'
    rows = parse_rows('MA', counties, '''
 CARP0056-001 08/01/2024

All of SUFFOLK COUNTY; and those areas of BARNSTABLE, BRISTOL,
ESSEX, MIDDLESEX, NORFOLK, and PLYMOUTH COUNTIES situated
INSIDE Boston Beltway (I-495) and North of Cape Cod Canal. ALL
of DUKES and NANTUCKET COUNTIES


                                  Rates          Fringes

PILEDRIVERMAN....................$ 55.79            35.47
----------------------------------------------------------------
 CARP0056-002 08/01/2024

The areas of BARNSTABLE, BRISTOL, PLYMOUTH, and NORFOLK
COUNTIES situated OUTSIDE Boston Beltway (I-495) and South of
Cape Cod Canal


                                  Rates          Fringes

PILEDRIVERMAN....................$ 51.97            35.47
----------------------------------------------------------------
 CARP0056-003 08/01/2024

Those areas of ESSEX and MIDDLESEX COUNTIES situated OUTSIDE
Boston Beltway (I-495)


                                  Rates          Fringes

PILEDRIVERMAN....................$ 49.19            35.47
----------------------------------------------------------------
''')
    inside = 'INSIDE Boston Beltway (I-495) and North of Cape Cod Canal'
    assert rows[0].areas == {county: inside for county in
                             ('Barnstable', 'Bristol', 'Essex', 'Middlesex', 'Norfolk', 'Plymouth')}
    assert sorted(rows[0].counties) == ['Barnstable', 'Bristol', 'Dukes', 'Essex', 'Middlesex', 'Nantucket',
                                        'Norfolk', 'Plymouth', 'Suffolk']
    outside = 'OUTSIDE Boston Beltway (I-495) and South of Cape Cod Canal'
    assert rows[1].areas == {county: outside for county in ('Barnstable', 'Bristol', 'Norfolk', 'Plymouth')}
    assert rows[2].areas == {'Essex': 'OUTSIDE Boston Beltway (I-495)', 'Middlesex': 'OUTSIDE Boston Beltway (I-495)'}


def test_area_located_in_a_county_list_leaves_the_rest_to_the_unscoped_block():
    # AZ20260007.1: BRAZ0003-005 has no county line, so it covers the counties BRAZ0003-013 doesn't, which takes only
    # part of Graham and Greenlee
    counties = 'Apache, Cochise, Graham, Greenlee and Santa Cruz'
    rows = parse_rows('AZ', counties, '''
 BRAZ0003-005 07/01/2021

                                  Rates          Fringes

BRICKLAYER.......................$ 31.68             8.90
----------------------------------------------------------------
 BRAZ0003-013 07/01/2023

COCHISE and SANTA CRUZ COUNTIES; and the area of GRAHAM and
GREENLEE COUNTIES located East and South of the San Francisco
River to the Gila River


                                  Rates          Fringes

BRICKLAYER.......................$ 32.74             9.52
----------------------------------------------------------------
''', 'Heavy')
    part = 'East and South of the San Francisco River to the Gila River'
    assert rows[1].areas == {'Graham': part, 'Greenlee': part}
    assert sorted(rows[1].counties) == ['Cochise', 'Graham', 'Greenlee', 'Santa Cruz']
    assert sorted(rows[0].counties) == ['Apache', 'Graham', 'Greenlee']


def test_part_of_a_county_named_by_direction_is_its_area():
    # MI20260158.0's Zone 2 hazardous waste laborers, with one of the two rows
    rows = parse_rows('MI', 'Livingston, Oakland and Washtenaw', '''
 LABO0005-006 10/01/2022

                                  Rates          Fringes

Laborers - hazardous waste   
abatement: (OAKLAND COUNTY   
and the Northeast portion of   
LIVINGSTON COUNTY bordered by   
Oak Grove Road on the West   
and M-59 on the South - Zone   
2)  
     Level A, B, C...............$ 29.93            16.90
----------------------------------------------------------------
''', 'Heavy')
    assert sorted(rows[0].counties) == ['Livingston', 'Oakland']
    part = 'Northeast portion bordered by Oak Grove Road on the West and M-59 on the South'
    assert rows[0].areas == {'Livingston': part}


def test_part_of_a_county_named_by_direction_and_excluded_is_not_its_area():
    # MN20260007.0
    rows = parse_rows('MN', 'Kandiyohi and Meeker', '''
  SUMN1990-012 04/04/1990

                                  Rates          Fringes

Sheet Metal Worker (Except   
the eastern part of Meeker   
County)..........................$ 11.94             2.48
----------------------------------------------------------------
''', 'Residential')
    assert rows[0].areas is None


def test_rate_row_indented_under_a_rate_row_takes_its_text():
    # MI20260158.0's Zone 10 hazardous waste laborers: 'class b' prices a class of the levels row over it
    rows = parse_rows('MI', 'Alcona and Alpena', '''
 LABO0005-006 10/01/2022

                                  Rates          Fringes

Laborers - hazardous waste   
abatement: (ALCONA, ALPENA   
COUNTIES - Zone 10)  
     Levels A, B or C............$ 17.45            12.75
      class b....................$ 18.64            12.90
     Work performed in 
     conjunction with site 
     preparation not requiring 
     the use of personal 
     protective equipment; 
     Also, Level D...............$ 16.45            12.75
      class a....................$ 17.64            12.90
----------------------------------------------------------------
''', 'Heavy')
    prefix = 'Laborers - hazardous waste abatement: (ALCONA, ALPENA COUNTIES - Zone 10) '
    level_d = ('Work performed in conjunction with site preparation not requiring the use of personal protective '
               'equipment; Also, Level D')
    assert [row.job['classification'] for row in rows] == [
        prefix + '(Levels A, B or C)', prefix + '(Levels A, B or C class b)', prefix + f'({level_d})',
        prefix + f'({level_d} class a)']


def test_remainder_of_a_county_is_its_area():
    # NY20260007.0
    rows = parse_rows('NY', 'Dutchess, Orange, Sullivan and Ulster', '''
 PLUM0021-005 05/01/2025

ZONE 2

DUTCHESS COUNTY AND THE REMAINDER  OF ULSTER COUNTY

                                  Rates          Fringes

PLUMBER/PIPEFITTER...............$ 60.66            45.35
----------------------------------------------------------------
''')
    assert sorted(rows[0].counties) == ['Dutchess', 'Ulster']
    assert rows[0].areas == {'Ulster': 'REMAINDER OF ULSTER COUNTY'}


def test_kind_of_work_after_a_county_is_not_an_area():
    # NY20260007.0 LABO0017-002
    rows = parse_rows('NY', 'Dutchess, Orange, Sullivan and Ulster', '''
* LABO0017-002 06/01/2023

                                  Rates          Fringes

LABORER  
     DUTCHESS COUNTY (Asbestos, 
     lead, toxic and hazardous 
     waste abatement and any 
     other environmental 
     related work): (BUILDING 
     CONSTRUCTION)
      GROUP 1....................$ 35.95            27.15
----------------------------------------------------------------
''', 'Building, Heavy and Highway')
    assert rows[0].counties == {'Dutchess'}
    assert rows[0].areas is None


def test_rows_at_the_first_rows_depth_are_rows_of_their_own():
    # NJ20260027.1: both rows are indented two spaces, with no heading over them
    rows = parse_rows('NJ', 'Burlington', '''
 BRNJ0007-017 06/02/2025

                                  Rates          Fringes

  Tile finisher..................$ 43.63            32.12
  Tile setter....................$ 52.31            38.01

Tile finisher:
  Work grouting all epoxy: $10.00 additional per day.

----------------------------------------------------------------
''')
    assert [row.job['classification'] for row in rows] == ['Tile finisher', 'Tile setter']


def test_group_definitions_right_after_the_last_rate_are_notes():
    # DC20260001.1: the definitions follow the last rate with no blank line between
    rows = parse_rows('DC', 'District of Columbia', '''
 LABO0011-005 06/01/2025

                                  Rates          Fringes

Laborers: (TUNNEL, RAISE &   
SHAFT (FREE AIR)  
FOR HEAVY AND SEWER & WATER   
LINES CONSTRUCTION)  
     GROUP 1.....................$ 34.41             8.70
     GROUP 2.....................$ 35.48             8.70
     GROUP 3.....................$ 38.17             8.70
     GROUP 4.....................$ 39.29             8.70
  LABORERS CLASSIFICATIONS:
  GROUP 1: Brakeman, Bull Gang, Dumper, Trackmen, Concrete Man.
  GROUP 2: Chuck Tender, Powdermen in Prime House, Form Setters 
  and Movers, Nippers, Cableman, Houseman, Groutman, Bell or 
  Signalman, Top or Bottom Vibrator Operator.
  GROUP 3: Miners, Re-Bar Underground, Concrete or Gunnite 
  Nozzlemen, Powdermen, Timbermen and Re-Timbermen, Wood Steel 
  Including Liner plate or Other Support, Material Motorman, 
  Caulkers, Diamond Drill Operators, Riggers, Cement Finishers-
  Underground, Welders and Burners, Shield Driver, Air Trac 
  Operator, Shotcrete Nozzlemen and Potman.
  GROUP 4: Mucking Machine Operator (Air).
----------------------------------------------------------------
''', 'Heavy')
    assert len(rows) == 4
    assert all(row.notes.startswith('LABORERS CLASSIFICATIONS: GROUP 1: Brakeman, Bull Gang') for row in rows)
    assert all(row.notes.endswith('GROUP 4: Mucking Machine Operator (Air).') for row in rows)


def test_block_for_counties_outside_the_decision_is_left_out():
    # IN20260011.0, for Crawford and Perry: the cement mason block was written for two other counties of the state
    rows = parse_rows('IN', 'Crawford and Perry', '''
 PLAS0692-026 04/01/2024

DAVIESS & MARTIN COUNTIES

                                  Rates          Fringes

CEMENT MASON/CONCRETE FINISHER...$ 31.25            19.71
----------------------------------------------------------------
 PLUM0136-011 07/01/2025

PERRY

                                  Rates          Fringes

PLUMBER (Including HVAC Work)....$ 32.26            13.70
----------------------------------------------------------------
''')
    assert scopes(rows) == [('PLUMBER (Including HVAC Work)', ['Perry'], None)]


def test_explicit_county_list_stands_beside_counties_placed_by_meridian():
    # WA20260001.1: the meridian phrase is carried over from another block, the county named only in a boundary
    # description is no scope, and Lewis is in the millwright block only for piledrivers, who have no row in it
    rows = parse_rows('WA', 'Adams, Clallam, Clark, Cowlitz, Grays Harbor, Island, Jefferson, King, Kitsap, Lewis, '
                      'Mason, Pacific, Pierce, San Juan, Skagit, Skamania, Snohomish, Thurston, Wahkiakum and Whatcom',
                      '''
 CARP0096-007 06/01/2025

SOUTHWEST WASHINGTON:  CLARK, COWLITZ, LEWIS (Piledriver only),
PACIFIC (South of a straight line made by extending the north
boundary line of Wahkiakum County west to Willapa Bay to the
Pacific Ocean), SKAMANIA, and WAHKIAKUM Counties.


                                  Rates          Fringes

MILLWRIGHT.......................$ 59.35            22.38
----------------------------------------------------------------
* CARP0196-006 06/01/2025

CLALLAM, GRAYS HARBOR, ISLAND, JEFFERSON, KING, KITSAP, LEWIS,
MASON, *PACIFIC, PIERCE, SAN JUAN, SKAGIT, SNOHOMISH, THURSTON
AND WHATCOM COUNTIES
* PORTION OF PACIFIC COUNTY NORTH OF A STRAIGHT LINE MADE BY
EXTENDING THE NORTH BOUNDARY LINE OF WAHKIAKUM COUNTY WEST TO
THE PACIFIC OCEAN COUNTIES OR PARTS OF COUNTIES EAST OF THE
120TH MERIDIAN


                                  Rates          Fringes

Piledriver.......................$ 65.53            19.13
----------------------------------------------------------------
* CARP0360-006 09/15/2025

PACIFIC COUNTY
PORTION OF PACIFIC COUNTY NORTH OF A STRAIGHT LINE MADE BY
EXTENDING THE NORTH BOUNDARY LINE OF WAHKIAKUM COUNTY WEST TO
THE PACIFIC OCEAN COUNTIES OR PARTS OF COUNTIES EAST OF THE
120TH MERIDIAN


                                  Rates          Fringes

Carpenters:  
     Bridge Carpenter............$ 65.58            19.13
----------------------------------------------------------------
''')
    assert [sorted(row.counties) for row in rows] == [
        ['Clark', 'Cowlitz', 'Pacific', 'Skamania', 'Wahkiakum'],
        ['Clallam', 'Grays Harbor', 'Island', 'Jefferson', 'King', 'Kitsap', 'Lewis', 'Mason', 'Pacific', 'Pierce',
         'San Juan', 'Skagit', 'Snohomish', 'Thurston', 'Whatcom'],
        ['Pacific']]
    assert 'Lewis' not in rows[0].areas


# Records


def test_statewide_decision_takes_its_counties_from_elsewhere():
    # AK20260001.0 names no counties, so there is nothing to expand the rates into unless the caller gives some
    document = legacy_document('AK', 'Alaska', '''
 BOIL0502-002 01/01/2025

                                  Rates          Fringes

BOILERMAKER......................$ 58.33            28.79
----------------------------------------------------------------
''').replace('Counties: Alaska Counties in Somewhere.', 'Counties: Alaska Statewide.')
    with pytest.raises(ValueError, match='No wage determinations found'):
        create_wage_determinations('AK20260001', 0, False, document)
    records = create_wage_determinations('AK20260001', 0, False, document, fallback_counties=['Juneau', 'Sitka'])
    assert [record.location.county for record in records] == ['Juneau', 'Sitka']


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


# Areas


def test_county_detail_in_a_block_heading_is_the_area_of_each_row_under_it():
    # NY20260007.0: Orange County is split at the town of Tuxedo
    document = legacy_document('NY', 'Dutchess, Orange and Ulster', '''
 BRNY0005-001 06/01/2024

                                  Rates          Fringes

BRICKLAYER (BUILDING   
CONSTRUCTION)  
     DUTCHESS, ORANGE 
     (Excluding the town of 
     Tuxedo) and ULSTER COUNTIES
      Bricklayers, Cement 
      Masons, Plasterers, Stone 
      Masons.....................$ 46.45            37.50
     ORANGE COUNTY (Town of 
     Tuxedo)
      Bricklayers, Cement 
      Masons, Plasterers, Stone 
      Masons.....................$ 47.44            38.00
''')
    records = create_wage_determinations('NY20260001', 0, True, document)
    assert sorted((r.location.county, r.location.area, str(r.wage.rate)) for r in records) == [
        ('Dutchess', None, '46.45'),
        ('Orange', 'Excluding the town of Tuxedo', '46.45'),
        ('Orange', 'Town of Tuxedo', '47.44'),
        ('Ulster', None, '46.45'),
    ]


def test_county_names_run_together_or_spaced_apart_keep_their_detail():
    # IL20260001.0: 'MC LEAN' for McLean and 'DEKALB' for De Kalb, each followed by its part of the county
    rows = parse_rows('IL', 'Boone, Carroll, De Kalb, Jo Daviess, Lee, McLean, Ogle, Stephenson, Whiteside, Winnebago '
                      'and Woodford', '''
 ELEC0197-001 06/01/2024

MC LEAN (Except Anchor, Belleflower, Cropsey, Cheney Grove
TWPS) and  WOODFORD (Palestine, El Paso & Kansas TWPS) COUNTIES


                                  Rates          Fringes

ELECTRICIAN......................$ 43.86            23.72
----------------------------------------------------------------
 IRON0498-001 06/01/2021

BOONE, CARROLL (Except Thompson, Savanna & vicinity.), DEKALB
(Except Southeastern 2/3), JO DAVIESS (Except  East Dubuque,
Galena, Hanover & vicinity), LEE, OGLE, STEPHENSON, WHITESIDE
(Cities of Rock Falls, Sterling, West Sterling), and  WINNEBAGO
COUNTIES


                                  Rates          Fringes

IRONWORKER.......................$ 41.37            44.41
----------------------------------------------------------------
''')
    assert rows[0].counties == {'McLean', 'Woodford'}
    assert rows[0].areas['McLean'] == 'Except Anchor, Belleflower, Cropsey, Cheney Grove TWPS'
    assert rows[1].counties == {'Boone', 'Carroll', 'De Kalb', 'Jo Daviess', 'Lee', 'Ogle', 'Stephenson', 'Whiteside',
                                'Winnebago'}
    assert rows[1].areas['De Kalb'] == 'Except Southeastern 2/3'


# Holidays


def test_inaugural_day_is_inauguration_day():
    # DC20260001.2
    rows = parse_rows('DC', 'District of Columbia', '''
 ENGI0077-001 05/01/2025

                                  Rates          Fringes

Power equipment operators:   
(HEAVY AND HIGHWAY   
CONSTRUCTION)  
     GROUP 1.....................$ 45.76          13.27+a
     GROUP 2.....................$ 43.44          13.27+a
     GROUP 3.....................$ 40.73          13.27+a
     GROUP 4.....................$ 36.31          13.27+a
     GROUP 5.....................$ 31.09          13.27+a
     GROUP 6.....................$ 28.39          13.27+a
     GROUP 7.....................$ 47.18          13.27+a

POWER EQUIPMENT OPERATORS CLASSIFICATIONS 

  GROUP 1: Tower Cranes and Cranes 100 ton and over.

  GROUP 2: 35 ton cranes & above, derricks, concrete boom pump,
  drill rigs (+50,000 lbs torque), mole, mechanic.

  GROUP 3: Cranes, hoists, drill rigs (under 50,000 lbs
  torque), tie back machines, paving mixers, tunnel shovels,
  batch plants, shields, tunnel mining machines, draglines,
  mucking machines, graders in tunnels, pile driving engines,
  welder, horizontal directional drill operator, Tug boats.

  GROUP 4: Front end loaders, boom trucks, backhoes,
  excavators, gradalls, power driven wheel scoops & scrapers,
  blade graders, motor graders, bulldozers, trenching
  machines,  ballast regulator,hoe ram, locomotive (standard,
  narrow gauge, tuggers).

  GROUP 5: Boilers (skelton), asphalt  spreaders, bullfloat
  finishing machines, concrete finishing machines, concrete
  spreaders,concrete mixer, concrete pump, well points,
  hydraulic pumps, elevators, freeze uniits, tunnel motorman
  or dinky operator, conveyors,  grout pump, fireman, ultra
  high pressure water jet cutting tool system
  operator/mechanic, horizontal directional drill locator,
  skid steers (fine grading), High lifts (lull type lifts).

  GROUP 6: Fork lifts, ditch witch, bobcat, skid steer, space
  heaters, sweepers, assistant engineers, oilers, service
  unit equipment, roller.

GROUP 7: Master mechanic.

  a. PAID HOLIDAYS: New Years Day, Inaugural Day, Decoration
  Day, Independence Day, Labor Day, Martin Luther King's
  Birthday, Veterans' Day, Thanksgiving Day, Friday after
  Thanksgiving and Christmas Day.

''')
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", 'Martin Luther King Jr. Day', 'Inauguration Day',
                                                  'Memorial Day', 'Independence Day', 'Labor Day', 'Veterans Day',
                                                  'Thanksgiving Day', 'Day After Thanksgiving', 'Christmas Day']


def test_victory_day():
    # RI20260002.1
    rows = parse_rows('RI', 'Bristol, Kent, Providence and Washington', '''
 ENGI0057-004 12/01/2021

                                  Rates          Fringes

Power Equipment Operator  
     Grader and Roller...........$ 39.90          28.25+a
     Paver.......................$ 40.82          28.25+a

  a. FOOTNOTES: Any employee who works 3 days in the week in
  which a holiday falls shall be paid for the holiday.

  a. PAID HOLIDAYS: New Year's Day, President's Day, Memorial
  Day, July Fourth, Victory Day, Labor Day, Columbus Day,
  Veterans Day, Thanksgiving Day & Christmas Day.

Hazmat work: $2.00 per hour additional.
Tunnel/Shaft work: $5.00 per hour additional.

''')
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", "Washington's Birthday", 'Memorial Day',
                                                  'Independence Day', 'Victory Day', 'Labor Day', 'Columbus Day',
                                                  'Veterans Day', 'Thanksgiving Day', 'Christmas Day']


# Source typos


def test_known_fringe_typo_is_corrected_and_noted():
    # IN20260003.1
    rows = parse_rows('IN', 'Gibson, Greene, Parke, Sullivan, Vermillion and Vigo', '''
 BRIN0005-001 09/21/2023

TERRE HAUTE CLAY, GIBSON,  REENE, PARKE, SULLIVAN, VERMILLION
and VIGO COUNTIES


                                  Rates          Fringes

BRICKLAYER  
     BRICKLAYER, STONE MASON 
     and POINTER/CLEANER/CAULKER.$ 30.13            11.65
     CEMENT MASON (GREENE and 
     SULLIVAN COUNTIES)..........$ 27.78            11.02
     CEMENT MASON (REMAINING 
     COUNTIES)...................$ 27.93            11.02
     TERRAZZO FINISHER...........$ 23.38             1315
     TERRAZZO....................$ 27.50            15.20
     TILE and MARBLE FINISHER....$ 19.83             6.32
     TILE, MARBLE, MOSAIC........$ 35.63            17.23
''')
    finisher = next(row for row in rows if row.job['classification'] == 'BRICKLAYER (TERRAZZO FINISHER)')
    assert finisher.wage['fringe']['fixed'] == '13.15'
    assert finisher.notes == "Corrected source typo: fringe written '1315' read as '13.15'."


def test_savings_account_footnote_without_a_letter_goes_into_the_fringe():
    # NV20260002.0: 26.62 plus the $4.22 savings account, as the flat-layout modifications fold it into each row
    rows = parse_rows('NV', 'Clark, Lincoln and Nye', '''
 LABO0872-010 10/01/2024

                                  Rates          Fringes

LABORER  
     Bullgang, Mucker, Trackman..$ 43.90            26.62
     Miner-Tunnel Hardrock.......$ 44.15            26.62
     Shaft, Raise, Stope Miner...$ 45.15            26.62

Zone Pay: Mercury, Forward Areas & NTTR $5.00

  FOOT NOTE:  Savings Account of $4.22 should be added to the
  base rate

''')
    assert [row.wage['fringe']['fixed'] for row in rows] == ['30.84', '30.84', '30.84']
    assert 'SAVINGS ACCOUNT OF $4.22' in rows[0].notes.upper()


# Block headings that tell rows apart


def test_region_heading_over_the_rates_goes_in_the_classification():
    # AK20260001.0: three plumber rates for the whole state, told apart only by the heading
    rows = parse_rows('AK', 'Anchorage and Fairbanks North Star', '''
 PLUM0262-002 01/01/2023

East of the 141st Meridian

                                  Rates          Fringes

Plumber; Steamfitter.............$ 41.50            27.62
----------------------------------------------------------------
 PLUM0375-002 07/01/2025

North of the 63rd Parallel

                                  Rates          Fringes

Plumber; Steamfitter.............$ 55.66            34.90
----------------------------------------------------------------
 ELEC1547-005 04/01/2025

Line Construction

                                  Rates          Fringes

CABLE SPLICER....................$ 74.34         3%+33.47
Linemen (Including Equipment   
Operators, Technician)...........$ 72.59         3%+33.47
----------------------------------------------------------------
''')
    assert [row.job['classification'] for row in rows] == [
        'Plumber; Steamfitter (East of the 141st Meridian)', 'Plumber; Steamfitter (North of the 63rd Parallel)',
        'CABLE SPLICER (Line Construction)', 'Linemen (Including Equipment Operators, Technician) (Line Construction)']
    # A region across several counties is no county's area
    assert all(row.counties is None and row.areas is None for row in rows)


def test_kind_of_work_heading_goes_in_the_classification_beside_zone_definitions():
    # UT20260011.0
    rows = parse_rows('UT', 'Summit', '''
 ENGI0003-056 07/01/2013

Natural Gas Pipeline Construction Only

                                  Rates          Fringes

OPERATOR:  Power Equipment  
     Backhoe/Excavator/Trackhoe, 
     Blade/Grader, Boom, 
     Bulldozer, Mechanic.........$ 35.68            17.57
     Oiler.......................$ 22.03            11.88
----------------------------------------------------------------
 TEAM0222-002 07/01/2025

NATURAL GAS PIPELINE CONSTRUCTION ONLY

ZONE 1 - Summit County (Western Half)
ZONE 2 - Summit County (Eastern Half)


                                  Rates          Fringes

TRUCK DRIVER  
     ZONE 1:
         Group 1.................$ 41.39            15.10
     ZONE 2:
         Group 1.................$ 46.65            15.75
----------------------------------------------------------------
''', 'Heavy')
    assert [row.job['classification'] for row in rows] == [
        'OPERATOR: Power Equipment (Backhoe/Excavator/Trackhoe, Blade/Grader, Boom, Bulldozer, Mechanic) (Natural Gas '
        'Pipeline Construction Only)',
        'OPERATOR: Power Equipment (Oiler) (Natural Gas Pipeline Construction Only)',
        'TRUCK DRIVER (ZONE 1: Group 1) (NATURAL GAS PIPELINE CONSTRUCTION ONLY)',
        'TRUCK DRIVER (ZONE 2: Group 1) (NATURAL GAS PIPELINE CONSTRUCTION ONLY)']
    # Pipeline work is no part of the county
    assert [row.areas for row in rows] == [None, None, {'Summit': 'Western Half'}, {'Summit': 'Eastern Half'}]


def test_name_ahead_of_a_county_list_goes_in_the_classification():
    # LA20260006.0, with fewer parishes
    rows = parse_rows('LA', 'Acadia, Allen, Ascension and Assumption', '''
 PAIN1244-007 11/01/2019

NEW ORLEANS AREA - ASCENSION, AND ASSUMPTION PARISHES


                                  Rates          Fringes

PAINTER..........................$ 21.91             9.73
----------------------------------------------------------------
 PAIN1244-008 11/01/2019

LAKE CHARLES AREA - ACADIA, AND ALLEN PARISHES


                                  Rates          Fringes

PAINTER..........................$ 21.91             9.73
----------------------------------------------------------------
''')
    assert [(row.job['classification'], sorted(row.counties)) for row in rows] == [
        ('PAINTER (NEW ORLEANS AREA)', ['Ascension', 'Assumption']),
        ('PAINTER (LAKE CHARLES AREA)', ['Acadia', 'Allen'])]


def test_heading_naming_part_of_the_one_county_is_its_area():
    # MI20260064.0, a decision for Livingston County
    rows = parse_rows('MI', 'Livingston', '''
 PLUM0098-010 06/01/2019

Township of Brighton

                                  Rates          Fringes

PLUMBER..........................$ 35.77            35.13
----------------------------------------------------------------
 PLUM0333-023 06/01/2025

Remainder of County

                                  Rates          Fringes

PLUMBER/PIPEFITTER...............$ 42.29            25.36
----------------------------------------------------------------
''')
    assert [(row.job['classification'], row.areas) for row in rows] == [
        ('PLUMBER (Township of Brighton)', {'Livingston': 'Township of Brighton'}),
        ('PLUMBER/PIPEFITTER (Remainder of County)', {'Livingston': 'Remainder of County'})]


def test_block_pricing_one_area_gives_split_counties_their_part_in_it():
    # CA20260019.4 ENGI0003-009, with fewer counties and rows
    rows = parse_rows('CA', 'El Dorado, Napa and Sonoma', '''
 ENGI0003-009 06/30/2025

EL DORADO, NAPA, AND SONOMA COUNTIES

""AREA 1"" WAGE RATES ARE LISTED BELOW

""AREA 2"" RECEIVES AN ADDITIONAL $2.00 PER HOUR ABOVE AREA 1
RATES.

SEE AREA DESCRIPTIONS BELOW

                                  Rates          Fringes

OPERATOR:  Power Equipment   
(AREA 1:)  
     GROUP 1.....................$ 65.54            34.69

AREA DESCRIPTIONS:

AREA 1: ALAMEDA, CONTRA COSTA, MARIN,  NAPA, SACRAMENTO, SAN
BENITO, SAN FRANCISCO, SANTA CLARA, SANTA CRUZ, SOLANO, YOLO,
AND YUBA COUNTIES


THE REMAINING COUNTIES ARE SPLIT BETWEEN AREA 1 AND AREA 2 AS
NOTED BELOW:

ELDORADO COUNTY:
Area 1: North Central part
Area 2: Remainder

SONOMA COUNTY:
Area 1: All but the Northwestern corner
Area 2: Reaminder
----------------------------------------------------------------
''')
    # The pointers to the area descriptions say nothing the rows don't
    assert rows[0].job['classification'] == 'OPERATOR: Power Equipment (AREA 1:) (GROUP 1)'
    assert rows[0].counties == {'El Dorado', 'Napa', 'Sonoma'}
    assert rows[0].areas == {'El Dorado': 'North Central part', 'Sonoma': 'All but the Northwestern corner'}


def test_welder_priced_under_a_block_heading_gets_no_welder_row():
    # TX20260019.0 prices WELDER under 'WATER & SEWER LINES:' and has the welder note
    rows = parse_rows('TX', 'Grayson', '''
  SUTX1992-003 04/10/1992

WATER & SEWER LINES:

                                  Rates          Fringes

Air Tool Operator................$  7.50                 
  
WELDER...........................$  9.85                 
----------------------------------------------------------------

WELDERS - Receive rate prescribed for craft performing
operation to which welding is incidental.
''', 'Heavy')
    assert [(row.job['classification'], row.wage['rate']) for row in rows] == [
        ('Air Tool Operator (WATER & SEWER LINES)', '7.50'), ('WELDER (WATER & SEWER LINES)', '9.85')]


def test_welder_row_carries_the_note_on_one_line():
    # TX20260023.0, with fewer rows: the note is indented in the last rate block, without the period, and again after it
    rows = parse_rows('TX', 'Grayson', """
  SUTX1990-003 02/09/1990

                                  Rates          Fringes

CARPENTER........................$  9.00                 
  
Utility Laborer..................$  7.25

  WELDERS - Receive rate prescribed for craft performing
  operation to which welding is incidental

----------------------------------------------------------------

WELDERS - Receive rate prescribed for craft performing
operation to which welding is incidental.
""", 'Heavy')
    welder = rows[-1]
    assert (welder.job['classification'], welder.wage) == ('WELDER', None)
    assert welder.notes == 'Receive rate prescribed for craft performing operation to which welding is incidental.'


def test_county_portion_after_the_list_is_its_area():
    # WA20260001.1: the asterisk on PACIFIC points to the line naming its part
    rows = parse_rows('WA', 'Clark, Cowlitz, King and Pacific', '''
* CARP0196-004 06/01/2025

CLARK, COWLITZ, *PACIFIC, SKAMANIA, AND WAHKIAKUM COUNTIES
*PORTION OF PACIFIC COUNTY SOUTH OF A STRAIGHT LINE MADE BY
EXTENDING THE NORTH BOUNDARY LINE OF WAHKIAKUM COUNTY WEST TO
WILLAPA BAY TO THE PACIFIC OCEAN, AND THENCE NORTH THROUGH THE
NATURAL WATERWAY TO THE PACIFIC OCEAN (THIS INCLUDES THE ENTIRE
PENINSULA WEST OF WILLAPA BAY)


                                  Rates          Fringes

Piledriver.......................$ 56.06            16.81
----------------------------------------------------------------
* CARP0196-006 06/01/2025

CLALLAM, GRAYS HARBOR, ISLAND, JEFFERSON, KING, KITSAP, LEWIS,
MASON, *PACIFIC, PIERCE, SAN JUAN, SKAGIT, SNOHOMISH, THURSTON
AND WHATCOM COUNTIES
* PORTION OF PACIFIC COUNTY NORTH OF A STRAIGHT LINE MADE BY
EXTENDING THE NORTH BOUNDARY LINE OF WAHKIAKUM COUNTY WEST TO
THE PACIFIC OCEAN COUNTIES OR PARTS OF COUNTIES EAST OF THE
120TH MERIDIAN


                                  Rates          Fringes

Piledriver.......................$ 65.53            19.13
----------------------------------------------------------------
''')
    south = ('SOUTH OF A STRAIGHT LINE MADE BY EXTENDING THE NORTH BOUNDARY LINE OF WAHKIAKUM COUNTY WEST TO WILLAPA '
             'BAY TO THE PACIFIC OCEAN, AND THENCE NORTH THROUGH THE NATURAL WATERWAY TO THE PACIFIC OCEAN (THIS '
             'INCLUDES THE ENTIRE PENINSULA WEST OF WILLAPA BAY)')
    north = ('NORTH OF A STRAIGHT LINE MADE BY EXTENDING THE NORTH BOUNDARY LINE OF WAHKIAKUM COUNTY WEST TO THE '
             'PACIFIC OCEAN')
    assert [(sorted(row.counties), row.areas) for row in rows] == [
        (['Clark', 'Cowlitz', 'Pacific'], {'Pacific': south}), (['King', 'Pacific'], {'Pacific': north})]


def test_area_rows_skip_counties_a_block_excluding_some_work_covers():
    # CA20260018.4: SHEE0104-005's general sheet metal rate, written with what it excludes, covers Merced and its
    # neighbors, so SHEE0104-001's areas, which don't place them, don't spread to them
    rows = parse_rows('CA', 'Alameda, Contra Costa, Mariposa, Merced, Monterey, San Benito, San Francisco, San Mateo, '
                            'Santa Clara, Santa Cruz, Stanislaus and Tuolumne', '''
* SHEE0104-001 07/01/2025

AREA 1: ALAMEDA, CONTRA COSTA, SAN FRANCISCO, SAN MATEO, SANTA
CLARA

AREA 2: MONTEREY & SAN BENITO

AREA 3: SANTA CRUZ


                                  Rates          Fringes

SHEET METAL WORKER  
     AREA 1:
      Mechanical Contracts 
      under $200,000.............$ 55.92            45.29
      All Other Work.............$ 64.06            46.83
     AREA 2......................$ 64.23            39.65
     AREA 3......................$ 55.16            34.18
----------------------------------------------------------------
 SHEE0104-005 07/01/2021

MARIPOSA, MERCED, STANISLAUS AND TUOLUMNE COUNTIES:

                                  Rates          Fringes

SHEET METAL WORKER (Excluding   
metal deck and siding)...........$ 41.28            45.41
----------------------------------------------------------------
''')
    area_1 = ['Alameda', 'Contra Costa', 'San Francisco', 'San Mateo', 'Santa Clara']
    assert [sorted(row.counties) for row in rows] == [
        area_1, area_1, ['Monterey', 'San Benito'], ['Santa Cruz'], ['Mariposa', 'Merced', 'Stanislaus', 'Tuolumne']]


def test_text_indented_under_a_rate_at_the_margin_is_its_classification():
    # WY20260043.0's group job lists and TX20260240.0's limit on plumbing work, which the flat successors keep in
    # the classification; the pipefitter's line runs straight into the next row, so it isn't read as the pipefitter's
    rows = parse_rows('WY', 'Natrona', '''
  SAWY2025-003 05/01/2025

                                  Rates          Fringes

Ironworker.......................$ 35.24            28.33
  
Laborers (Group 1)...............$ 20.99             4.08
  Erector & Installer (fences, guardrail & barrier); Flag 
  persons (traffic control); Form stripper; General laborer; 
  Heater tender; Material checker; Pick-up truck driver; Pilot 
  car driver; Pre-watering, presetting & pre-irrigation (all 
  work); Riprap man; Tar & asphalt pot tender
  
Power Equipment Operators   
(Group 1)........................$ 25.00             6.28
  Skid Steer (all attachments); Air Compressor (all types); 
  Tractor Operator (farm with/without power attachments); Tugger (all types)
----------------------------------------------------------------
 PLUM0142-009 06/01/2025

                                  Rates          Fringes

PIPEFITTER (Including HVAC   
Pipe Installation)...............$ 38.97            11.48
  Including HVAC Pipe Installation
PLUMBER..........................$ 38.97            11.48
  Excludes HVAC Pipe Installation
----------------------------------------------------------------
''', 'Heavy and Highway')
    assert [row.job['classification'] for row in rows] == [
        'Ironworker',
        'Laborers (Group 1) (Erector & Installer (fences, guardrail & barrier); Flag persons (traffic control); Form '
        'stripper; General laborer; Heater tender; Material checker; Pick-up truck driver; Pilot car driver; '
        'Pre-watering, presetting & pre-irrigation (all work); Riprap man; Tar & asphalt pot tender)',
        'Power Equipment Operators (Group 1) (Skid Steer (all attachments); Air Compressor (all types); Tractor '
        'Operator (farm with/without power attachments); Tugger (all types))',
        'PIPEFITTER (Including HVAC Pipe Installation)',
        'PLUMBER (Excludes HVAC Pipe Installation)']
    assert all(row.counties is None and row.construction_types is None for row in rows)
    assert all(row.notes is None for row in rows)


def test_text_indented_under_a_margin_rate_stays_a_heading_over_indented_rows():
    # MI20260081.0: indented lines under a row at the margin head the indented row after them, not the row
    rows = parse_rows('MI', 'Clinton', '''
 ELEC0665-001 05/31/2023

                                  Rates          Fringes

ELECTRICIAN......................$ 32.30            20.22
     Alarm Installation & Low 
     Voltage Wiring..............$ 30.43       18.61+5.5%
     Excludes Alarm 
     Installation & Low Voltage 
     Wiring......................$ 40.50       5.5%+26.07
----------------------------------------------------------------
''')
    assert [row.job['classification'] for row in rows] == [
        'ELECTRICIAN', 'ELECTRICIAN (Alarm Installation & Low Voltage Wiring)',
        'ELECTRICIAN (Excludes Alarm Installation & Low Voltage Wiring)']


def test_line_indented_between_two_at_the_margin_is_the_middle_of_the_classification():
    # AL20260150.0, whose flat successor reads 'HIGHWAY/PARKING LOT STRIPING:  TRUCK DRIVER (LINE STRIPING TRUCK)'
    rows = parse_rows('AL', 'Chilton', '''
  SUAL2019-029 11/13/2019

                                  Rates          Fringes

HIGHWAY/PARKING LOT STRIPING:   
 Operator (Striping Machine).....$ 20.32             0.00
  
HIGHWAY/PARKING LOT STRIPING:   
 Truck Driver (Line Striping   
Truck)...........................$ 14.62             0.00
  
INSTALLER - GUARDRAIL............$ 17.24             0.00
----------------------------------------------------------------
''', 'Highway')
    assert [row.job['classification'] for row in rows] == [
        'HIGHWAY/PARKING LOT STRIPING: (Operator (Striping Machine))',
        'HIGHWAY/PARKING LOT STRIPING: Truck Driver (Line Striping Truck)',
        'INSTALLER - GUARDRAIL']


def test_county_headings_indented_under_a_rate_limit_its_counties():
    # CT20260001.0: the towns of each county under ELEC0090-002's rate, with Middlesex misspelled 'MIIDDLESEX'
    counties = 'Fairfield, Hartford, Litchfield, Middlesex, New Haven, New London, Tolland and Windham'
    rows = parse_rows('CT', counties, '''
 ELEC0090-002 06/01/2025

                                  Rates          Fringes

Electricians:....................$ 46.48         3%+36.66
  LITCHFIELD COUNTY
  Plymouth Township;
  MIIDDLESEX COUNTY
  Chester, Clinton, Deep River, Durham, East Haddam, East 
  Hampton, Essex, Haddam, Killingworth, Old Saybrook, Westbrook;
  NEW HAVEN COUNTY 
  All Townships excluding Beacon Falls, Middlebury,Milford, 
  Naugatuck, Oxford, Prospect, Seymour, Southbury, Waterbury and 
  Wolcott.
----------------------------------------------------------------
''')
    assert [sorted(row.counties) for row in rows] == [['Litchfield', 'Middlesex', 'New Haven']]
    assert rows[0].job['classification'].startswith('Electricians: (LITCHFIELD COUNTY Plymouth Township; MIIDDLESEX')


def test_area_rows_keep_unplaced_counties_when_zones_are_distances():
    # NE20260079.0: zones measured from Lincoln's post office place no county, so every county keeps every zone's row
    rows = parse_rows('NE', 'Arthur, Chase, Keith and Lincoln', '''
 ELEC0265-003 09/01/2025

                                  Rates          Fringes

ELECTRICIAN  
     Zone 1......................$ 35.00            18.88
     Zone 2......................$ 35.30            18.91
     Zone 3......................$ 35.60            18.94
     Zone 4......................$ 36.00            18.99

ZONE DEFINITIONS:
  Zone 1: 0 to 35 miles from the main Post Office in Lincoln
  Zone 2: 36 to 50 miles from the main Post Office in Lincoln
  Zone 3: 51 to 75 miles from the main Post Office in Lincoln
  Zone 4: 76 miles and over from the main Post Office in
  Lincoln

----------------------------------------------------------------
''')
    assert all(row.counties == {'Arthur', 'Chase', 'Keith', 'Lincoln'} for row in rows)


def test_pay_zone_heading_over_a_one_county_block_is_not_its_area():
    # WA20260001.1: zone 1 is a radius from base points, not a part of Pierce County
    rows = parse_rows('WA', 'Lewis, Pierce and Thurston', '''
 ENGI0612-001 06/01/2025

PIERCE County  

ON PROJECTS DESCRIBED IN FOOTNOTE A BELOW, THE RATE FOR EACH
GROUP SHALL BE 90% OF THE BASE RATE PLUS FULL FRINGE BENEFITS.
ON ALL OTHER WORK, THE FOLLOWING RATES APPLY.

Zone 1 (0-25 radius miles):


                                  Rates          Fringes

POWER EQUIPMENT OPERATOR  
     GROUP  1A...................$ 62.32            27.32
     GROUP 4.....................$ 56.15            27.32

Zone Differential (Add to Zone 1 rates):
Zone 2 (26-45 radius miles) = $1.00
Zone 3 (Over 45 radius miles) - $1.30   

BASEPOINTS:  CENTRALIA, OLYMPIA, TACOMA        
----------------------------------------------------------------
''')
    assert [(row.job['classification'], row.counties, row.areas) for row in rows] == [
        ('POWER EQUIPMENT OPERATOR (GROUP 1A) (Zone 1 (0-25 radius miles))', {'Pierce'}, None),
        ('POWER EQUIPMENT OPERATOR (GROUP 4) (Zone 1 (0-25 radius miles))', {'Pierce'}, None)]


def test_group_numbers_stay_and_trailing_colons_go():
    # UT20260011.0 and NV20260001.0, whose flat successors keep the numbers
    rows = parse_rows('UT', 'Summit', '''
 LABO0295-015 07/01/2014

                                  Rates          Fringes

LABORER  
     (1)Flagger..................$ 20.59             8.65
     (3)Mason Tender 
     (Cement/Concrete), Hand 
     Held Saw, Jackhammer, 
     Power Saw...................$ 20.85             8.65
----------------------------------------------------------------
 PAIN0159-001 10/01/2025

                                  Rates          Fringes

PAINTER  
     GROUP 1:....................$ 52.75            28.70
----------------------------------------------------------------
''')
    assert [row.job['classification'] for row in rows] == [
        'LABORER ((1)Flagger)', 'LABORER ((3)Mason Tender (Cement/Concrete), Hand Held Saw, Jackhammer, Power Saw)',
        'PAINTER (GROUP 1)']


def test_county_left_out_of_plain_area_lists_keeps_the_rows_no_other_block_gives_it():
    # CA20260019.4: PAIN0016-011's area lists name neither Marin nor Yolo, and no other block gives them a drywall
    # taper rate, so they keep both areas' rows with no area rather than have no rate at all
    rows = parse_rows('CA', 'Alameda, Contra Costa, El Dorado, Marin, Monterey, Napa, Placer, Sacramento, San Benito, '
                      'San Francisco, San Mateo, Santa Clara, Santa Cruz, Solano, Sonoma, Sutter, Yolo and Yuba', '''
 PAIN0016-011 01/01/2025

AREA 1: ALAMEDA, CONTRA COSTA, NAPA, SAN FRANCISCO, SAN MATEO,
SANTA CLARA, SOLANO AND SONOMA COUNTIES

AREA 2:  EL DORADO COUNTY, MONTEREY, PLACER, SACRAMENTO, SAN
BENITO, SANTA CRUZ, SIERRA, SUTTER AND YUBA COUNTIES


                                  Rates          Fringes

Drywall Finisher/Taper  
     AREA 1......................$ 63.76            32.69
     AREA 2......................$ 59.63            31.29
----------------------------------------------------------------
''')
    assert [sorted(row.counties) for row in rows] == [
        ['Alameda', 'Contra Costa', 'Marin', 'Napa', 'San Francisco', 'San Mateo', 'Santa Clara', 'Solano', 'Sonoma',
         'Yolo'],
        ['El Dorado', 'Marin', 'Monterey', 'Placer', 'Sacramento', 'San Benito', 'Santa Cruz', 'Sutter', 'Yolo',
         'Yuba']]
    assert all('Marin' not in (row.areas or {}) for row in rows)


def test_row_for_a_list_of_areas_covers_each_area():
    # WI20260011.0: the hazardous material remover is priced for 'Area 1, 2, and 3', so it covers all three areas, and
    # Clark and Taylor, split between areas 1 and 2, are covered whole; Columbia, which no area names and no other block
    # of this excerpt prices, keeps every row
    rows = parse_rows('WI', 'Barron, Burnett, Clark, Columbia, Dunn, Iron, Langlade, Lincoln, Oneida, Pepin, Polk, '
                            'Price, Rusk, Sawyer, Taylor, Vilas, Washburn and Wood', '''
 LABO0268-005 06/02/2025

AREA 1:  BARRON, CLARK (West 1/3), DUNN, PEPIN, POLK, RUSK
TAYLOR (West 1/3)

AREA 2:  CLARK (East 2/3), LANGLADE,  LINCOLN,  ONEIDA, PRICE,
TAYLOR (East 2/3), VILAS, WOOD

AREA 3:  BURNETT, IRON, SAWYER, WASHBURN


                                  Rates          Fringes

Laborer, General  
     Area 1......................$ 37.70            19.97
     Area 2......................$ 37.05            19.97
     Area 3......................$ 36.35            19.97
Laborer: Asbestos/hazardous   
material remover   
(Preparation, Removal,   
Encapsulation of Hazardous   
materials from Non-mechanical   
Systems)  
     Area 1, 2, and 3............$ 36.65            19.97
----------------------------------------------------------------
''')
    assert rows[0].areas == {'Clark': 'West 1/3', 'Taylor': 'West 1/3'}
    assert sorted(rows[3].counties) == ['Barron', 'Burnett', 'Clark', 'Columbia', 'Dunn', 'Iron', 'Langlade',
                                        'Lincoln', 'Oneida', 'Pepin', 'Polk', 'Price', 'Rusk', 'Sawyer', 'Taylor',
                                        'Vilas', 'Washburn', 'Wood']
    assert rows[3].areas is None


def test_area_list_takes_the_areas_defined_by_county():
    # IA20260028.0: zones 1 and 2 are counties, zone 3 is cities, and zone 4 has its own rows, so 'ZONE 1, 2, AND 3'
    # and 'ZONES 1, 2, & 3' cover the counties of zones 1 and 2
    rows = parse_rows('IA', 'Black Hawk, Dallas, Dubuque, Linn, Polk, Story and Warren', '''
  SAIA2025-001 12/26/2024

                                  Rates          Fringes

ELECTRICIAN (STREET AND   
HIGHWAY LIGHTING AND TRAFFIC   
SIGNALS)  
     ZONE 1, 2, AND 3............$ 41.40            18.80
     ZONE 4......................$ 40.10            17.80
  
LABORER  
     ZONE 4
      GROUP A....................$ 25.42            13.42
     ZONES 1, 2, & 3
      GROUP A....................$ 26.29            13.64

ZONE DEFINITIONS
  ZONE 1 The Counties of Polk, Warren, and Dallas for all
  Crafts, and Linn County Carpenters only.
  ZONE 2 The Counties of Dubuque for all Crafts and Linn County
  for all Crafts except Carpenters.
  ZONE 3 The Cities of Burlington (including West Burlington),
  Clinton, Fort Madison, Keokuk, and Middleton (including the
  Iowa Army Ammunition Plant) and Muscatine (and abutting
  municipalities of any such cities).
  ZONE 4 Story, Black Hawk, Cedar, Jasper, Jones, Jackson,
  Louisa, Madison, and Marion Counties.
----------------------------------------------------------------
''')
    zones = ['Dallas', 'Dubuque', 'Linn', 'Polk', 'Warren']
    assert [sorted(row.counties) for row in rows] == [zones, ['Black Hawk', 'Story'], ['Black Hawk', 'Story'], zones]


LOW_VOLTAGE_BUILDING = '''
 ELEC0702-016 09/01/2024

BUILDING

ALEXANDER, BOND (Eastside), CLAY, CLINTON (Eastside), EDWARDS,
EFFINGHAM (Southwestern side), FAYETTE (Southside), FRANKLIN,
GALLATIN, HAMILTON, HARDIN, JACKSON, JEFFERSON, JOHNSON,
MARION, MASSAC, PULASKI, PERRY, POPE, RANDOLPH (Southeastern
side), SALINE, UNION, WASHINGTON (Southeastern side), WAYNE,
WHITE, and WILLIAMSON COUNTIES


                                  Rates          Fringes

ELECTRICAL LOW VOLTAGE WIRING   
INSTALLER........................$ 38.44            19.37
'''


@pytest.mark.parametrize(('construction_types', 'classification'), [
    # IL20260016.0, a heavy and highway decision: the heading scopes nothing, so it stays with the row
    ('Heavy and Highway', 'ELECTRICAL LOW VOLTAGE WIRING INSTALLER (BUILDING)'),
    # In a decision with building construction it is a construction type heading, not a label
    ('Building and Heavy', 'ELECTRICAL LOW VOLTAGE WIRING INSTALLER'),
])
def test_a_heading_naming_a_type_the_decision_lacks_is_a_label(construction_types, classification):
    rows = parse_rows('IL', 'Effingham and Jefferson', LOW_VOLTAGE_BUILDING, construction_types)
    assert [row.job['classification'] for row in rows] == [classification]


# NY20260002.1: the county line under the type heading is an exclusion
BUILDING_EXCLUDING_MONTGOMERY = '''
 ENGI0158-008 07/01/2025

BUILDING

EXCLUDING MONTGOMERY COUNTY

                                  Rates          Fringes

POWER EQUIPMENT OPERATOR
     GROUP A(1)..................$ 55.42            33.20
     GROUP B.....................$ 53.91            33.20
'''
# IL20260008.0: the county line under the type heading is a county list
RESIDENTIAL_DU_PAGE_AND_LAKE = '''
 CARP0555-004 10/01/2023

Residential

DU PAGE and LAKE COUNTIES

                                  Rates          Fringes

CARPENTER........................$ 45.61            35.31
'''


@pytest.mark.parametrize(('state', 'counties', 'block', 'construction_types', 'expected'), [
    ('NY', 'Albany, Montgomery and Schenectady', BUILDING_EXCLUDING_MONTGOMERY, 'Building, Heavy and Highway',
     [['Albany', 'Schenectady'], ['building']]),
    ('IL', 'Du Page, Kane and Lake', RESIDENTIAL_DU_PAGE_AND_LAKE, 'Building and Residential',
     [['Du Page', 'Lake'], ['residential']]),
    # A type the decision lacks is still a label (IL20260016.0), and the row keeps every type
    ('IL', 'Effingham and Jefferson', LOW_VOLTAGE_BUILDING, 'Heavy and Highway',
     [['Effingham', 'Jefferson'], None]),
])
def test_a_heading_opening_with_a_type_line_gives_the_block_its_type(state, counties, block, construction_types,
                                                                      expected):
    rows = parse_rows(state, counties, block, construction_types)
    assert [list(scope[1:]) for scope in scopes(rows)] == [expected] * len(rows)


# IL20260008.0: the type paragraph comes after the county line
WILL_COUNTY_RESIDENTIAL = '''
 CARP0555-007 10/01/2023

WILL COUNTY

RESIDENTIAL

                                  Rates          Fringes

CARPENTER........................$ 45.61            35.31
'''
# NY20260007.0
DUTCHESS_BUILDING_CONSTRUCTION = '''
 ENGI0137-001 03/04/2024

DUTCHESS COUNTY (POUGHKEEPSIE AND SOUTH THEREOF)

BUILDING CONSTRUCTION


                                  Rates          Fringes

Power Equipment Operator
     GROUP 1A....................$ 59.04          31.32+a
     GROUP 1B....................$ 54.41          31.32+a
'''
# NY20260004.0: 'Highway' ends a wrapped sentence that gives Chenango's types, not the block's
BROOME_AND_CHENANGO = '''
 ELEC0325-002 06/01/2025

BROOME (Building, Heavy, and Highway) and CHENANGO (Entire
County, except Columbus, New Berlin and Sherburne Townships)
Heavy and Highway


                                  Rates          Fringes

CABLE SPLICER....................$ 50.43            33.29
ELECTRICIAN......................$ 42.68            33.06
'''


@pytest.mark.parametrize(('state', 'counties', 'block', 'construction_types', 'expected'), [
    ('IL', 'Kane, Lake and Will', WILL_COUNTY_RESIDENTIAL, 'Building and Residential', [['Will'], ['residential']]),
    ('NY', 'Dutchess, Orange, Sullivan and Ulster', DUTCHESS_BUILDING_CONSTRUCTION, 'Building, Heavy and Highway',
     [['Dutchess'], ['building']]),
    ('NY', 'Broome and Chenango', BROOME_AND_CHENANGO, 'Building, Heavy and Highway',
     [['Broome', 'Chenango'], None]),
])
def test_a_type_paragraph_after_the_county_line_gives_the_block_its_type(state, counties, block, construction_types,
                                                                          expected):
    rows = parse_rows(state, counties, block, construction_types)
    assert [list(scope[1:]) for scope in scopes(rows)] == [expected] * len(rows)


@pytest.mark.parametrize(('stored', 'text'), [
    # A wrapped document with Windows line ends, as SAM.gov stores it (CA20260018.3's area heading)
    ('"Rates\r\n""AREA 1"" WAGE RATES ARE LISTED BELOW\r\n"\r\n',
     'Rates\r\n"AREA 1" WAGE RATES ARE LISTED BELOW\r\n\r\n'),
    # Quoted twice in the source ('water pumps (under 3""""),'): a run of quotes is one quote
    ('"water pumps (under 3""""), \n"\n', 'water pumps (under 3"), \n\n'),
    # An excerpt cut off before the closing quote keeps its last line, quotes and all
    ('"EPA LEVEL ""A""\n', 'EPA LEVEL "A"\n'),
    # A text that doesn't open with a quote isn't quoted
    ('EPA LEVEL ""A""\n', 'EPA LEVEL ""A""\n'),
])
def test_unquoting_a_document_keeps_its_lines(stored, text):
    assert unquote_document(stored) == text
    assert unquote_document(stored).count('\n') == stored.count('\n')


def test_colon_ending_an_unclosed_county_detail_is_not_in_its_area():
    # NJ20260002.1's ELEC0269-010 leaves SOMERSET COUNTY's parenthesis open and ends the paragraph in a colon
    rows = parse_rows('NJ', 'Hunterdon and Somerset', '''
 ELEC0269-010 01/05/2026

HUNTERDON COUNTY (Township of Delaware (east of a line
following County Route 523 from the Delaware River north to the
Raritan Township line); Township of East Amwell (west of State
Hwy. 31); Borough of Flemington; City of Lambertville; Township
of Raritan (west of State Hwy. 31 and south of County Route
523); Borough of Stockton; Township of West Amwell); SOMERSET
COUNTY (Township of Montgomery (west and south of a line
following U.S. Hwy. 206 (formerly State Hwy. 31) north from the
Mercer County line to Harlingen Rd.; then, west along Harlingen
Rd. and the Dutchtown-Zion road to the Hillsborough township
line):


                                  Rates          Fringes

  Electrician....................$ 63.82           65.80%
----------------------------------------------------------------
''')
    assert rows[0].areas['Somerset'].endswith('Hillsborough township line)')


def test_misspelled_county_heading_a_place_list_like_the_others_is_matched():
    # NY20260008.1's PLUM0022-001 spells Chautauqua 'CHATAUQUA-' in a paragraph of its own
    rows = parse_rows('NY', 'Cattaraugus, Chautauqua and Erie', '''
 PLUM0022-001 04/29/2024

CATTARAUGUS- Townships of Perryburg, Dayton, Persia, Otto,
Leon, and New Albion;

CHATAUQUA- Townships of Hanover, Sheridan, Dunkirk, Pomfret,
Arkwright, Villanova, Portland, Stockton, Charlotte, Ripley and
Westfield;

ERIE- All Townships in the County.


                                  Rates          Fringes

PLUMBER/PIPEFITTER  
     ZONE 1......................$ 42.20            29.80
----------------------------------------------------------------
''')
    assert [(row.job['classification'], sorted(row.counties)) for row in rows] == [
        ('PLUMBER/PIPEFITTER (ZONE 1)', ['Cattaraugus', 'Chautauqua', 'Erie'])]


def test_row_list_giving_some_counties_a_part_in_braces_leaves_the_others_whole():
    # MA20260004.0's ELEC0103-010: the teledata row's own list stands for the header's town lists
    rows = parse_rows('MA', 'Essex, Middlesex, Norfolk, Plymouth and Suffolk', '''
 ELEC0103-010 09/01/2025

ESSEX (Lynn, Lynnfield, Nahant, Saugus, Swampscott); MIDDLESEX
(Acton, Arlington, Belmont,  Cambridge, Concord, Everett,
Framingham, Holliston, Lexington, Lincoln, Malden, Maynard,
Medford, Melrose, Natick, Newton, Reading, Sherborn,
Somerville, Stoneham, Sudbury, Wakefield, Waltham, Watertown,
Wayland, Weston, Winchester, Woburn); NORFOLK (Bellingham,
Braintree, Brookline, Canton, Coahasset, Dedham, Dover,
Foxboro, Franklin, Medfield, Medway, Millis, Milton, Needham,
Norfolk, Norwood, Quincy, Sharon, Walpole, Wellesley, Westwood,
Weymouth, Wrentham); PLYMOUTH (Hingham and Hull); SUFFOLK


                                  Rates          Fringes

ELECTRICIAN......................$ 66.17            37.08
Teledata System Installer   
(ESSEX; MIDDLESEX {Excluding   
Ashby, Ashland, Ayer, Ft.   
Devens, Groton, Hokinton,   
Hudson, Marlboro, Pepperell,   
Shirley, Stow, Townsend};   
NORFOLK {Excluding Avon,   
Holbrook, Plainville,   
Randolph, Stoughton}; SUFFOLK)...$ 52.94            34.74
----------------------------------------------------------------
''')
    assert rows[0].areas['Essex'] == 'Lynn, Lynnfield, Nahant, Saugus, Swampscott'
    assert sorted(rows[1].counties) == ['Essex', 'Middlesex', 'Norfolk', 'Suffolk']
    assert rows[1].areas == {
        'Middlesex': 'Excluding Ashby, Ashland, Ayer, Ft. Devens, Groton, Hokinton, Hudson, Marlboro, Pepperell, '
                     'Shirley, Stow, Townsend',
        'Norfolk': 'Excluding Avon, Holbrook, Plainville, Randolph, Stoughton'}


def test_area_rows_skip_a_county_another_block_gives_operators_under_another_name():
    # MI20260044.0: Lenawee is in neither area of ENGI0326-014 and has its own operator block, ENGI0326-024
    rows = parse_rows('MI', 'Branch, Huron and Lenawee', '''
 ENGI0326-014 06/01/2025

AREA 1: BRANCH COUNTY

AREA 2: HURON COUNTY


                                  Rates          Fringes

Operating Engineer:  
     AREA 1
      Group 1....................$ 48.98            25.25
Operating Engineers:  
     AREA 2
      Group 1....................$ 48.98            25.25
----------------------------------------------------------------
 ENGI0326-024 06/01/2025

LENAWEE COUNTY

                                  Rates          Fringes

OPERATOR:  Power Equipment  
     GROUP  1....................$ 51.29            25.35
----------------------------------------------------------------
''')
    assert [(row.rate_identifier, sorted(row.counties)) for row in rows] == [
        ('ENGI0326-014', ['Branch']), ('ENGI0326-014', ['Huron']), ('ENGI0326-024', ['Lenawee'])]


def test_unscoped_block_of_a_bare_job_is_the_remainder_of_kinds_under_its_heading():
    # NY20260008.1: ROOF0074-001 prices the kinds of roofer for Erie County, so ROOF0210-005's ROOFER is the remainder
    rows = parse_rows('NY', 'Cattaraugus, Chautauqua and Erie', '''
 ROOF0074-001 06/01/2024

ERIE COUNTY

                                  Rates          Fringes

Roofers:  
     Composition.................$ 34.96            26.03
     Slate & Tile................$ 35.11            26.03
----------------------------------------------------------------
 ROOF0210-005 06/01/2010

                                  Rates          Fringes

ROOFER...........................$ 23.65            11.99
----------------------------------------------------------------
''')
    assert [(row.job['classification'], sorted(row.counties)) for row in rows] == [
        ('Roofers: (Composition)', ['Erie']), ('Roofers: (Slate & Tile)', ['Erie']),
        ('ROOFER', ['Cattaraugus', 'Chautauqua'])]


def test_zone_definitions_of_county_headings_over_place_lists_scope_the_zone_rows():
    # NY20260008.1's PLUM0022-004, in a decision without Erie, which PLUM0022-001 places
    rows = parse_rows('NY', 'Cattaraugus and Chautauqua', '''
 PLUM0022-004 04/29/2024

ZONE 2
CATTARAUGUS- Townships of Conewango, Napoli, East Otto,
Mansfield, Little Valley, Randolph, South Valley, Colesprings,
Portville;

ZONE 1
CHAUTAUQUA - Townships of Cherry Creek, Ellington, Polland,
Carroll, Gerry, Ellicott, Kiantone, Ellery, Busti, Harmony,
North Harmony, Chautauqua, Sherman, Mina, French Creek, Clymer.


                                  Rates          Fringes

PLUMBER/PIPEFITTER  
     ZONE 1......................$ 42.20            29.80
     ZONE 2......................$ 42.20            29.80
----------------------------------------------------------------
''')
    assert [(sorted(row.counties), row.areas) for row in rows] == [
        (['Chautauqua'], {'Chautauqua': 'Townships of Cherry Creek, Ellington, Polland, Carroll, Gerry, Ellicott, '
                                        'Kiantone, Ellery, Busti, Harmony, North Harmony, Chautauqua, Sherman, Mina, '
                                        'French Creek, Clymer'}),
        (['Cattaraugus'], {'Cattaraugus': 'Townships of Conewango, Napoli, East Otto, Mansfield, Little Valley, '
                                          'Randolph, South Valley, Colesprings, Portville'})]


def test_county_heading_its_part_with_a_dash_or_a_colon_gives_it_the_part():
    # PA20260004.3's ELEC0098-001, cut short, and ELEC0313-003, with a space before the colon
    rows = parse_rows('PA', 'Chester, Delaware, Montgomery and Philadelphia', '''
 ELEC0098-001 05/05/2025

DELAWARE COUNTY:  That portion east of a line following State
Highway 320 from Montgomery County to Maple, then along the
Springfield Road to Saxer Ave and continuing in a  straight line
to the Delaware River. MONTGOMERY COUNTY:
That portion southeast of a line following  Lower State Road
from Bucks County southwest to the Spring Mill Road and
southwest on the Spring Mill Road to Delaware County.
PHILADELPHIA COUNTY


                                  Rates          Fringes

ELECTRICIAN......................$ 70.97            46.13
----------------------------------------------------------------
 ELEC0313-003 06/01/2011

DELAWARE COUNTY :(That portion south of U.S. Highway No. 1 and
west of U.S. Highway No. 202) Chester County (That portion
South and east of U. S. Highway 1)


                                  Rates          Fringes

ELECTRICIAN......................$ 63.82           65.80%
----------------------------------------------------------------
''')
    assert sorted(rows[0].counties) == ['Delaware', 'Montgomery', 'Philadelphia']
    assert rows[0].areas == {
        'Delaware': 'That portion east of a line following State Highway 320 from Montgomery County to Maple, then '
                    'along the Springfield Road to Saxer Ave and continuing in a straight line to the Delaware River',
        'Montgomery': 'That portion southeast of a line following Lower State Road from Bucks County southwest to the '
                      'Spring Mill Road and southwest on the Spring Mill Road to Delaware County'}
    assert rows[1].areas == {
        'Delaware': 'That portion south of U.S. Highway No. 1 and west of U.S. Highway No. 202',
        'Chester': 'That portion South and east of U. S. Highway 1'}


def test_entire_county_with_an_exception_is_an_area():
    # OK20260054.0's ELEC0584-009
    rows = parse_rows('OK', 'Le Flore and Sequoyah', '''
 ELEC0584-009 06/01/2025

LE FLORE (Entire County except Braden, Pocola and Spiro
Townships) and SEQUOYAH (That portion west of Akins, Gans,
Hansen, Long and Redland Townships) COUNTIES


                                  Rates          Fringes

ELECTRICIAN......................$ 36.00            16.15
----------------------------------------------------------------
''')
    assert rows[0].areas == {'Le Flore': 'Entire County except Braden, Pocola and Spiro Townships',
                             'Sequoyah': 'That portion west of Akins, Gans, Hansen, Long and Redland Townships'}


def test_townships_abbreviated_twnships_in_a_county_are_its_area():
    # NY20260008.1's LABO0621-001
    rows = parse_rows('NY', 'Cattaraugus and Chautauqua', '''
 LABO0621-001 07/01/2025

CATTARAUGUS COUNTY and Twnships of French Creek, Clymer,
Harmony, Busti,Kiantone, Carroll, Mina, Sherman, Ellicott,
Poland, Jamestown, North Harmony, Gerry, Chautaqua, Ellington,
Ellery, and Stockton in CHAUTAUQUA COUNTY


                                  Rates          Fringes

Laborers:  
     HEAVY AND HIGHWAY
     (ZONE I)
      GROUP 1....................$ 33.93            28.69
----------------------------------------------------------------
''', 'Heavy and Highway')
    assert rows[0].areas == {'Chautauqua': 'Twnships of French Creek, Clymer, Harmony, Busti,Kiantone, Carroll, Mina, '
                                           'Sherman, Ellicott, Poland, Jamestown, North Harmony, Gerry, Chautaqua, '
                                           'Ellington, Ellery, and Stockton'}


def test_places_a_county_includes_are_its_area_when_its_craft_prices_the_remainder_apart():
    # PA20260004.3's IRON0405-003 and IRON0451-004, cut short
    rows = parse_rows('PA', 'Bucks, Chester and Delaware', '''
 IRON0405-003 07/01/2025

BUCKS COUNTY (Includes the towns of Bensalem, Breadysville,
Bristol), DELAWARE (North of a line running along State Route
352 to right on Stae Route 291 to State Line); CHESTER (Includes
the towns of Alsham, Anselma, Bacton, Williams Corner)


                                  Rates          Fringes

IRONWORKER (Rigger and   
Machinery Mover).................$ 44.77            36.05
----------------------------------------------------------------
 IRON0451-004 07/01/2024

CHESTER (Remainder of County), AND DELAWARE (Remainder of
County)  COUNTIES


                                  Rates          Fringes

Ironworkers:  
     Structural, Ornamental, 
     and Reinforcing.............$ 46.06            41.21
----------------------------------------------------------------
''')
    assert rows[0].areas == {
        'Delaware': 'North of a line running along State Route 352 to right on Stae Route 291 to State Line',
        'Chester': 'the towns of Alsham, Anselma, Bacton, Williams Corner'}


def test_bare_list_of_holidays_under_the_rates_is_paid_holidays():
    # PA20260004.3's ELEC0743-001
    rows = parse_rows('PA', 'Chester', '''
 ELEC0743-001 09/01/2025

                                  Rates          Fringes

ELECTRICIAN......................$ 46.02            27.98

  New Year's Day, Good Friday, Memorial Day, Fourth of July,
  Labor Day, Veterans' Day, Thanksgiving Day, and Christmas
  Day.

----------------------------------------------------------------
''')
    assert rows[0].wage['fringe']['holidays'] == [
        "New Year's Day", 'Good Friday', 'Memorial Day', 'Independence Day', 'Labor Day', 'Veterans Day',
        'Thanksgiving Day', 'Christmas Day']


PAINTERS_BY_TYPE = '''
 PAIN0004-001 05/01/2025

CHAUTAUQUA COUNTY (Townships of Awkwright, Dunkirk, Hanover,
Pomfret, Portland, Sheridan, Villenova); CATTARAUGUS COUNTY
(Townships of Ashford, Dayton, East Otto, Machias, Otto,
Perrysburg, Persia, Yorkshire); ERIE COUNTY (Entire county,
excluding area North of Whitehaven Road, Grand Island)


                                  Rates          Fringes

Painters: (BUILDING   
CONSTRUCTION)  
     ERIE COUNTY
      BRUSH AND ROLLER...........$ 33.00            28.21
      DRYWALL/TAPING.............$ 34.00            28.51
      WALLCOVERING...............$ 33.00            28.21
Painters: (HEAVY & HIGHWAY   
CONSTRUCTION)  
     CATTARAUGUS, CHAUTAUQUA & 
     ERIE COUNTIES...............$ 38.50            28.40
----------------------------------------------------------------
 PAIN0004-004 05/01/2023

ERIE COUNTY, (AREA NORTH OF WHITEHAVEN ROAD, GRAND ISLAND,  NEW
YORK)


                                  Rates          Fringes

Painters:  
     BUILDING CONSTRUCTION
      Lead Abatement.............$ 25.43            19.51
      Painters...................$ 24.68            19.51
     HEAVY & HIGHWAY 
     CONSTRUCTION
      Bridge Painter.............$ 42.06            30.59
'''


def test_rows_naming_a_type_the_decision_lacks_drop_beside_rows_of_its_own_types():
    # NY20260008.1, a heavy and highway decision: its building rates aren't the decision's, and the block still
    # prices the work it covers
    rows = parse_rows('NY', 'Cattaraugus, Chautauqua and Erie', PAINTERS_BY_TYPE, 'Heavy and Highway')
    assert [(row.rate_identifier, row.wage['rate'], sorted(row.construction_types)) for row in rows] == [
        ('PAIN0004-001', '38.50', ['heavy', 'highway']),
        ('PAIN0004-004', '42.06', ['heavy', 'highway']),
    ]


OPERATORS_BY_KIND_OF_WORK = '''
 ENGI0057-001 12/01/2025

                                  Rates          Fringes

Operating Engineer: (power   
plants, sewer treatment   
plants, pumping stations,   
tunnels, caissons, piers,   
docks, bridges, wind   
turbines, subterranean &   
other marine and heavy   
construction work)  
     GROUP 1.....................$ 51.30            29.95
----------------------------------------------------------------
 ENGI0057-005 12/01/2025

                                  Rates          Fringes

Power Equipment Operator   
(highway construction   
projects; water and sewerline   
projects which are incidental   
to highway construction   
projects; and bridge projects   
that do not span water)  
     GROUP 1.....................$ 46.45            29.95
'''


def test_a_type_closing_a_list_of_kinds_of_work_does_not_scope_the_row():
    # RI20260001.2: the kinds of work, a bridge spanning water among them, are highway work too, so the first block
    # keeps every type; the second is highway work
    rows = parse_rows('RI', 'Statewide', OPERATORS_BY_KIND_OF_WORK, 'Building, Heavy (Heavy and Marine) and Highway')
    assert [row.construction_types and sorted(row.construction_types) for row in rows] == [None, ['highway']]
