"""The text of a flat-layout rate row: its classification, footnotes, holidays, vacation credit and rate line.

Each rate block is copied from the source document named in the test, under a header with the counties it needs.
"""

import pytest

from parse_document import get_job_wages


def flat_document(state, counties, block):
    header = (f'"General Decision Number: {state}20260001 12/03/2026\n\n\nState: Somewhere\n\n\n'
              f'Construction Types: Building\n\n\nCounties: Somewhere Counties of \n{counties}\n\n\n\n')
    return header + block.strip('\n') + '\n\n' + '=' * 96 + '\n'


def parse_rows(state, counties, block):
    return get_job_wages(state, flat_document(state, counties, block))


# Footnote headings


def test_lettered_footnote_heading_with_dash():
    # IL20260016.3, the end of a long equipment list
    rows = parse_rows('IL', 'Alexander, Franklin, Gallatin and Williamson', '''
 ENGI0318-001 04/01/2025
                                                     Rates                  Fringes
WOOD CHIPPER W/TRACTOR.    (ALEXANDER, FRANKLIN,
GALLATIN, HAMILTON, HARDIN, JACKSON, JOHNSON,
MASSAC, POPE, PULASKI, SALINE, UNION, WHITE, AND
WILLIAMSON COUNTIES)    FOOTNOTE A - HAZARDOUS
WASTE PREMIUM:  LEVEL (A)-RECEIVE $3.00 ABOVE RATE;
LEVEL (B)-RECEIVE $2.00 ABOVE RATE; LEVEL
(C)-RECEIVE $1.50 ABOVE RATE; LEVEL (D)-RECEIVE
$1.00 ABOVE RATE....................................$ 40.13                  32.00
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == ('WOOD CHIPPER W/TRACTOR. (ALEXANDER, FRANKLIN, GALLATIN, HAMILTON, '
                                             'HARDIN, JACKSON, JOHNSON, MASSAC, POPE, PULASKI, SALINE, UNION, WHITE, '
                                             'AND WILLIAMSON COUNTIES)')
    assert rows[0].notes.startswith('FOOTNOTE A - HAZARDOUS WASTE PREMIUM: LEVEL (A)')
    assert rows[0].counties == {'Alexander', 'Franklin', 'Gallatin', 'Williamson'}


def test_footnote_heading_with_semicolon_keeps_its_list_letter():
    # OH20260031.1
    rows = parse_rows('OH', 'Cuyahoga', '''
 ELEC0038-004 04/28/2025
                                                     Rates                  Fringes
ELECTRICIAN (HVAC/TEMPERATURE CONTROLS INSTALLATION
ONLY)   FOOTNOTES;    A. 6 PAID HOLIDAYS: NEW
YEAR'S DAY; MEMORIAL DAY; JULY 4TH; LABOR DAY;
THANKSGIVING DAY; & CHRISTMAS DAY     B. 1 WEEK'S
PAID VACATION FOR 1 YEAR'S SERVICE; 2 WEEKS' PAID
VACATION FOR 2 OR MORE YEARS' SERVICE...............$ 46.63                  24.92
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == 'ELECTRICIAN (HVAC/TEMPERATURE CONTROLS INSTALLATION ONLY)'
    assert rows[0].notes.startswith('FOOTNOTES; A. 6 PAID HOLIDAYS')
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day',
                                                  'Thanksgiving Day', 'Christmas Day']


def test_list_letter_before_a_holiday_heading_moves_to_the_notes():
    # IN20260002.3: "A) PAID HOLIDAYS:" after the county list
    rows = parse_rows('IN', 'Boone, Hamilton and White', '''
 ELEV0034-001 01/01/2025
                                                     Rates                  Fringes
ELEVATOR MECHANIC (BOONE, HAMILTON AND WHITE COUNTIES)    A) PAID
HOLIDAYS: NEW YEAR'S DAY, MEMORIAL DAY,
INDEPENDENCE DAY, LABOR DAY, VETERN'S DAY,
THANKSGIVING DAY, THE FRIDAY AFTER THANKSGIVING,
AND CHRISTMAS DAY.  B) EMPLOYER CONTRIBUTES 8% OF
REGULAR HOURLY RATE TO VACATION PAY CREDIT FOR
EMPLOYEE WITH MORE THAN 5 YEARS OF SERVICE; 6% FOR
LESS THAN 5 YEARS' SERVICE..........................$ 60.17                  38.44
----------------------------------------------------------------
''')
    assert [row.job['classification'] for row in rows] == [
        'ELEVATOR MECHANIC (BOONE, HAMILTON AND WHITE COUNTIES) (Less than 5 years)',
        'ELEVATOR MECHANIC (BOONE, HAMILTON AND WHITE COUNTIES) (More than 5 years)',
    ]
    assert rows[0].notes.startswith('A) PAID HOLIDAYS:')
    # VETERN'S DAY is Veterans Day
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day',
                                                  'Veterans Day', 'Thanksgiving Day', 'Day After Thanksgiving',
                                                  'Christmas Day']


def test_zone_letter_in_parentheses_stays_in_the_classification():
    # AZ20260027.2
    rows = parse_rows('AZ', 'Maricopa', '''
 PAIN0086-006 06/30/2021
                                                     Rates                  Fringes
DRYWALL FINISHER/TAPER (ZONE B)  ZONE PAY:   ZONE
A: FREE ZONE: A DISTANCE OF 0 TO 100 MILES FROM THE
OLD PHOENIX COURTHOUSE.  ZONE B: A DISTANCE OF 101
MILES AND OVER FROM THE OLD PHOENIX COURTHOUSE:
$3.50 PER HOUR OVER ZONE A..........................$ 27.05                  7.49
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == 'DRYWALL FINISHER/TAPER (ZONE B)'
    assert rows[0].notes.startswith('ZONE PAY: ZONE A: FREE ZONE')


def test_travel_pay_paragraph_is_a_note_and_not_a_county_scope():
    # CO20260004.2: the county line in the travel pay rule isn't the row's scope
    rows = parse_rows('CO', 'El Paso, Pueblo and Teller', '''
 PLUM0058-011 07/01/2024
                                                     Rates                  Fringes
PLUMBERS (INCLUDE HVAC PIPE) & PIPEFITTERS (EXCLUDE
HVAC PIPE)    TRAVEL OR ZONE PAY: TRAVEL OR ZONE
PAY SHALL APPLY TO PROJECTS OVER SEVENTY-FIVE (75)
MILES FROM THE INTERSECTION OF I-25 AND THE EL
PASO/PUEBLO COUNTY LINE. APPRENTICE SHALL RECEIVE
THE SAME ZONE PAY AS A JOURNEYMAN. TRAVEL PAY,
WHERE APPLICABLE, SHALL BE THE BASIC JOURNEYMAN
RATE, PLUS THREE DOLLARS ($3.00) PER HOUR, OR AT
THE EMPLOYER?S DISCRETION THE EMPLOYER MAY PROVIDE
SUITABLE HOUSING IN LIEU OF THE THREE DOLLARS
($3.00) PER HOUR....................................$ 41.40                  17.17
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == 'PLUMBERS (INCLUDE HVAC PIPE) & PIPEFITTERS (EXCLUDE HVAC PIPE)'
    assert rows[0].notes.startswith('TRAVEL OR ZONE PAY:')
    assert rows[0].counties is None


def test_lettered_amount_without_a_heading_is_a_note():
    # IN20260002.3: the per-day and per-week fringe was left in the classification
    rows = parse_rows('IN', 'Hamilton, Hancock, Hendricks, Johnson, Morgan and Shelby', '''
 TEAM0135-012 04/01/2025
                                                     Rates                  Fringes
TRUCK DRIVER: GROUP 1 TRUCK DRIVER HELPER
(HAMILTON, HANCOCK, HENDRICKS, JOHNSON, MORGAN, AND
SHELTBY COUNTIES)   A: $36.40 PER DAY & $450.00 PER
WEEK................................................$ 32.67                  0.00
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == ('TRUCK DRIVER: GROUP 1 TRUCK DRIVER HELPER (HAMILTON, HANCOCK, HENDRICKS, '
                                             'JOHNSON, MORGAN, AND SHELTBY COUNTIES)')
    assert rows[0].notes == 'A: $36.40 PER DAY & $450.00 PER WEEK'
    assert len(rows[0].counties) == 6


def test_additional_fringe_benefits_lead_in_is_a_note():
    # VA20260162.5
    rows = parse_rows('VA', 'Arlington', '''
 PLUM0005-014 08/01/2025
                                                     Rates                  Fringes
PLUMBER (ADDITIONAL FRINGE BENEFITS INCLUDE THE
FOLLOWING PAID HOLIDAYS: NEW YEAR'S DAY, MARTIN
LUTHER KING'S BIRTHDAY, MEMORIAL DAY, INDEPENDENCE
DAY, LABOR DAY, VETERANS' DAY, THANKSGIVING DAY AND
THE DAY AFTER THANKSGIVING, AND CHRISTMAS DAY.).....$ 53.30                  23.71
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == 'PLUMBER'
    assert rows[0].notes.startswith('(ADDITIONAL FRINGE BENEFITS INCLUDE THE FOLLOWING PAID HOLIDAYS:')
    assert len(rows[0].wage['fringe']['holidays']) == 9


def test_county_list_after_the_footnote_stays_in_the_classification():
    # CA20260007.6: the scope comes last, after a holiday footnote and a premium
    rows = parse_rows('CA', 'Alpine, Amador, Marin, Solano and Yuba', '''
 PAIN0767-004 01/01/2024
                                                     Rates                  Fringes
GLAZIER  (PAID HOLIDYAS: NEW YEAR'S DAY, MARTIN
LUTHER KING JR. DAY, PRESIDETN'S DAY, MEMORIAL DAY,
INDEPENDENCE DAY, LABOR DAY, VETERAN'S DAY,
THANKSGIVING DAY, AND CHRISTMAS DAY) (EMPLOYEE
REQUIRED TO WEAR A BODY HARNESS SHALL RECEIVE $1.50
PER HOUR ABOVE THE BASIC HOURLY RATE AT ANY
ELEVATION) (ALPINE, AMADOR, SOLANO (REMAINDER),
YUBA COUNTIES)......................................$ 43.25                  35.62
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == 'GLAZIER (ALPINE, AMADOR, SOLANO (REMAINDER), YUBA COUNTIES)'
    assert rows[0].notes.startswith('(PAID HOLIDYAS:')
    assert rows[0].counties == {'Alpine', 'Amador', 'Solano', 'Yuba'}
    # PRESIDETN'S DAY is Washington's Birthday
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", 'Martin Luther King Jr. Day',
                                                  "Washington's Birthday", 'Memorial Day', 'Independence Day',
                                                  'Labor Day', 'Veterans Day', 'Thanksgiving Day', 'Christmas Day']


# Holidays


def test_misspelled_holidays_and_friday_after():
    # CA20260012.6
    rows = parse_rows('CA', 'Riverside', '''
 SHEE0273-002 08/01/2026
                                                     Rates                  Fringes
SHEET METAL WORKER (HOLIDAYS: NEW YEAR'S DAY,
MARTIN LUTHER KING DAY, PRESIDENT'S DAY, GOOD
FRIDAY, MEMORIAL DAY, INDEPDENDENCE DAY, LABOR DAY,
VETERANS DAY,THANKISGIVING DAY & FRIDAY AFTER,
CHRISTMAS DAY)......................................$ 55.32                  35.87
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == 'SHEET METAL WORKER'
    assert rows[0].wage['fringe']['holidays'] == [
        "New Year's Day", 'Martin Luther King Jr. Day', "Washington's Birthday", 'Good Friday', 'Memorial Day',
        'Independence Day', 'Labor Day', 'Veterans Day', 'Thanksgiving Day', 'Day After Thanksgiving',
        'Christmas Day']


def test_lettered_holiday_pay_heading_and_july_fourth():
    # FL20260010.1
    rows = parse_rows('FL', 'Duval', '''
 SHEE0435-005 04/01/2025
                                                     Rates                  Fringes
SHEET METAL WORKER: INCLUDES HVAC DUCT INSTALLATION
   A:  HOLIDAY PAY: NEW YEAR'S DAY, MEMORIAL DAY,
JULY FOURTH, LABOR DAY, THANKSGIVING DAY, DAY AFTER
THANKSGIVING AND CHRISTMAS DAY......................$ 31.64                  15.98
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == 'SHEET METAL WORKER: INCLUDES HVAC DUCT INSTALLATION'
    assert rows[0].notes.startswith('A: HOLIDAY PAY:')
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day',
                                                  'Thanksgiving Day', 'Day After Thanksgiving', 'Christmas Day']


def test_holidays_shall_be_observed_heading():
    # IN20260002.3, with the county list shortened
    rows = parse_rows('IN', 'Boone, Hamilton and White', '''
 IRON0022-004 06/01/2025
                                                     Rates                  Fringes
IRONWORKER (BOONE; HAMILTON; WHITE COUNTIES)
THE FOLLOWING HOLIDAYS SHALL BE OBSERVED: NEW
YEAR'S DAY, MEMORIAL DAY, INDEPENDENCE DAY, LABOR
DAY, THANKSGIVING DAY AND THE DAY AFTER
THANKSGIVING AND CHRISTMAS DAY. ANY HOLIDAY WHICH
OCCURS ON A SUNDAY SHALL BE OBSERVED THE FOLLOWING
MONDAY, UNLESS THE LEGAL OBSERVANCE OF THESE
HOLIDAYS IS CHANGED BY LAW..........................$ 38.00                  26.39
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == 'IRONWORKER (BOONE; HAMILTON; WHITE COUNTIES)'
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day',
                                                  'Thanksgiving Day', 'Day After Thanksgiving', 'Christmas Day']


def test_comma_possessive_holiday():
    # MA20260008.2, the end of a crane premium list. PATRIOT'S DAY has no model value, so it is only in the notes.
    rows = parse_rows('MA', 'Suffolk', '''
 ENGI0004-009 06/01/2025
                                                     Rates                  Fringes
+11.29    OVER 350 FT. +13.14    FOOTNOTE FOR POWER
EQUIPMENT OPERATORS:   A.  PAID HOLIDAYS:  NEW
YEAR'S DAY, WASHINGTON,S BIRTHDAY, LABOR DAY,
MEMORIAL DAY, INDEPENDENCE DAY, PATRIOT'S DAY,
COLUMBUS DAY, VETERAN'S DAY, THANKSGIVING DAY,
CHRISTMAS DAY.......................................$ 57.83                  33.70
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == '+11.29 OVER 350 FT. +13.14'
    assert "PATRIOT'S DAY" in rows[0].notes
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", "Washington's Birthday", 'Memorial Day',
                                                  'Independence Day', 'Labor Day', 'Columbus Day', 'Veterans Day',
                                                  'Thanksgiving Day', 'Christmas Day']


# Elevator vacation credit


def test_vacation_credit_without_a_heading_is_split():
    # AK20260001.6
    rows = parse_rows('AK', 'Anchorage', '''
 ELEV0019-002 01/01/2025
                                                     Rates                  Fringes
ELEVATOR MECHANIC  (EMPLOYER CONTRIBUTES a. 8% OF
THE BASIC HOURLY RATE FOR OVER 5 YEAR'S SERVICE AND
6% OF THE BASIC HOURLY RATE FOR 6 MONTHS TO 5
YEARS' OF SERVICE AS VACATION PAID CREDIT. b. EIGHT
PAID HOLIDAYS: NEW YEAR'S DAY; MEMORIAL DAY;
INDEPENDENCE DAY; LABOR DAY; VETERAN'S DAY;
THANKSGIVING DAY; FRIDAY AFTER THANKSGIVING, AND
CHRISTMAS DAY.......................................$ 71.44                  38.44
----------------------------------------------------------------
''')
    assert [(row.job['classification'], row.wage['fringe']['percentage']) for row in rows] == [
        ('ELEVATOR MECHANIC (6 months to 5 years)', '0.06'),
        ('ELEVATOR MECHANIC (Over 5 years)', '0.08'),
    ]
    assert rows[0].notes.startswith('(EMPLOYER CONTRIBUTES a. 8%')
    assert len(rows[0].wage['fringe']['holidays']) == 8


def test_vacation_credit_after_an_elevator_footnote_heading():
    # MA20260012.2
    rows = parse_rows('MA', 'Suffolk', '''
 ELEV0004-005 01/01/2025
                                                     Rates                  Fringes
ELEVATOR MECHANIC    FOOTNOTE FOR ELEVATOR
MECHANICS:    A.VACATION: 6%/UNDER 5 YEARS BASED ON
REGULAR HOURLY RATE FOR ALL HOURS WORKED.  8%/OVER
5 YEARS BASED ON REGULAR HOURLY RATE FOR ALL HOURS
WORKED.     B. PAID HOLIDAYS:  NEW YEAR'S DAY;
MEMORIAL DAY; INDEPENDENCE DAY; LABOR DAY;
VETERANS' DAY; THANKSGIVING DAY; THE FRIDAY AFTER
THANKSGIVING DAY; AND CHRISTMAS DAY.................$ 74.17                  38.44
----------------------------------------------------------------
''')
    assert [(row.job['classification'], row.wage['fringe']['percentage']) for row in rows] == [
        ('ELEVATOR MECHANIC (Under 5 years)', '0.06'),
        ('ELEVATOR MECHANIC (Over 5 years)', '0.08'),
    ]
    assert rows[0].notes.startswith('FOOTNOTE FOR ELEVATOR MECHANICS: A.VACATION:')


# Rate lines


def test_text_between_rate_and_fringe_is_a_note():
    # KY20260054.1 and MN20260047.2
    rows = parse_rows('KY', 'Boone', '''
 ENGI0181-010 07/01/2025
                                                     Rates                  Fringes
POWER EQUIPMENT OPERATOR GROUP 4  Oiler.............$ 38.37  Employee...      9.50
----------------------------------------------------------------
''') + parse_rows('MN', 'Douglas', '''
 SAMN2025-001 12/22/2025
                                                     Rates                  Fringes
ROOFER..............................................$ 46.93  DOUGLAS         24.21
----------------------------------------------------------------
''')
    assert [(row.job['classification'], row.wage, row.notes) for row in rows] == [
        ('POWER EQUIPMENT OPERATOR GROUP 4 Oiler', {'rate': '38.37', 'fringe': {'fixed': '9.50'}}, 'Employee...'),
        ('ROOFER', {'rate': '46.93', 'fringe': {'fixed': '24.21'}}, 'DOUGLAS'),
    ]


def test_blank_fringe_column_is_no_fringe():
    # NV20260094.2: the first row has no fringe, the next an explicit one
    rows = parse_rows('NV', 'Clark', '''
 SANV2025-001 10/01/2025
                                                     Rates                  Fringes
Boilermaker: Journeyman.............................$ 79.07                      
Bricklayer: Journeyman..............................$ 45.94                  18.44
----------------------------------------------------------------
''')
    assert [(row.job['classification'], row.wage) for row in rows] == [
        ('Boilermaker: Journeyman', {'rate': '79.07', 'fringe': {'fixed': '0.00'}}),
        ('Bricklayer: Journeyman', {'rate': '45.94', 'fringe': {'fixed': '18.44'}}),
    ]


def test_rate_line_the_model_cannot_hold_fails_loudly():
    # IN20260003.3: a fringe of 1,315.00 on a $23.38 rate
    with pytest.raises(ValueError, match='Unrecognized rate'):
        parse_rows('IN', 'Vigo', '''
 SUIN2022-002 06/27/2024
                                                     Rates                  Fringes
VIGO COUNTIES)......................................$ 23.38                  1,315.00
----------------------------------------------------------------
''')
