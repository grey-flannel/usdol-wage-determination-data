'''The text of a flat-layout rate row: its classification, footnotes, holidays, vacation credit and rate line.

Each rate block is copied from the source document named in the test, under a header with the counties it needs.
'''


import pytest

from build_records import create_wage_determinations, serialize_wage_determinations
from dataset import check_document
from parse_document import (find_base_points, get_county_areas, get_holidays, get_job_wages, get_vacation_tiers,
                            get_zone_distances, read_zones, unquote_document)


def flat_document(state, counties, block):
    header = (f'"General Decision Number: {state}20260001 12/03/2026\n\n\nState: Somewhere\n\n\n'
              f'Construction Types: Building\n\n\nCounties: Somewhere Counties of \n{counties}\n\n\n\n')
    return header + block.strip('\n') + '\n\n' + '=' * 96 + '\n'


def parse_rows(state, counties, block):
    return get_job_wages(state, unquote_document(flat_document(state, counties, block)))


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
        'ELEVATOR MECHANIC (BOONE, HAMILTON AND WHITE COUNTIES)']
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


def test_qualified_premium_headings_start_the_notes():
    # WI20260002.2, MO20260001.5 and CT20260004.1
    rows = parse_rows('WI', 'Adams', '''
 ENGI0139-002 06/02/2025
                                                     Rates                  Fringes
POWER EQUIPMENT OPERATOR: GROUP 1 CRANES, TOWER
CRANES AND DERRICKS WITH OR WITHOUT ATTACHMENTS
WITH A LIFTING CAPACITY OF OVER 100 TONS; CRANES,
TOWER CRANES, AND DERRICKS WITH BOOM, LEADS AND/OR
JIB LENGTHS 176 FT OR LONGER.

      HAZARDOUS WASTE PREMIUMS:  EPA LEVEL ""A""
PROTECTION: $3.00 PER HOUR  EPA LEVEL ""B""
PROTECTION: $2.00 PER HOUR  EPA LEVEL ""C""
PROTECTION: $1.00 PER HOUR..........................$ 55.28                  27.89
----------------------------------------------------------------
''') + parse_rows('MO', 'Iron, Madison, St. Francois, Ste. Genevieve and Washington', '''
 PAIN1292-003 09/01/2025
                                                     Rates                  Fringes
PAINTERS: BRIDGES, STACKS & TANKS (IRON, MADISON,
ST. FRANCOIS, STE. GENEVIEVE AND WASHINGTON
COUNTIES).   HEIGHT RATES (ALL AREAS):  0VER 60 FT.
$0.50 PER HOUR   UNDER 60 FT. $0.25 PER HOUR........$ 36.53                  17.92
----------------------------------------------------------------
''') + parse_rows('CT', 'Fairfield', '''
 ENGI0478-003 04/06/2025
                                                     Rates                  Fringes
POWER EQUIPMENT OPERATORS: FRONT END LOADERS (3 CY
UP TO 7 CY) HAZARDOUS WASTE PREMIUM $3.00 PER HOUR
OVER CLASSIFIED RATE.  A. PAID HOLIDAYS: NEW YEAR'S
DAY, GOOD FRIDAY, MEMORIAL DAY, INDEPENDENCE DAY,
LABOR DAY, THANKSGIVING DAY AND CHRISTMAS DAY.......$ 53.44                  29.80
----------------------------------------------------------------
''')
    assert [(row.job['classification'], row.notes[:30]) for row in rows] == [
        ('POWER EQUIPMENT OPERATOR: GROUP 1 CRANES, TOWER CRANES AND DERRICKS WITH OR WITHOUT ATTACHMENTS WITH A '
         'LIFTING CAPACITY OF OVER 100 TONS; CRANES, TOWER CRANES, AND DERRICKS WITH BOOM, LEADS AND/OR JIB LENGTHS '
         '176 FT OR LONGER', 'HAZARDOUS WASTE PREMIUMS: EPA '),
        ('PAINTERS: BRIDGES, STACKS & TANKS (IRON, MADISON, ST. FRANCOIS, STE. GENEVIEVE AND WASHINGTON COUNTIES)',
         'HEIGHT RATES (ALL AREAS): 0VER'),
        ('POWER EQUIPMENT OPERATORS: FRONT END LOADERS (3 CY UP TO 7 CY)', 'HAZARDOUS WASTE PREMIUM $3.00 '),
    ]
    assert len(rows[2].wage['fringe']['holidays']) == 7


def test_bare_premium_and_depth_pay_headings_start_the_notes():
    # CA20260018.5 and NY20260002.2
    rows = parse_rows('CA', 'Alameda, Contra Costa and Monterey', '''
 CARP0034-001 07/01/2021
                                                     Rates                  Fringes
DIVER: DIVER WET    DEPTH PAY (SURFACE DIVING):
050 TO 100 FT    $2.00 PER FOOT     101 TO 150 FT
 $3.00 PER FOOT     151 TO 220 FT    $4.00 PER FOOT
 221 FT.-DEEPER   $5.00 PER FOOT  SATURATION
DIVING:  THE STANDBY RATE SHALL APPLY UNTIL
SATURATION STARTS.  THE SATURATION DIVING RATE
APPLIES WHEN DIVERS ARE UNDER PRESSURE CONTINUOUSLY
UNTIL WORK TASK AND DECOMPRESSION ARE COMPLETE. THE
DIVER RATE SHALL BE PAID FOR ALL SATURATION HOURS.
  DIVING IN ENCLOSURES:  WHERE IT IS NECESSARY FOR
DIVERS TO ENTER PIPES OR TUNNELS, OR OTHER
ENCLOSURES WHERE THERE IS NO VERTICAL ASCENT, THE
FOLLOWING PREMIUM SHALL BE PAID:  DISTANCE TRAVELED
FROM ENTRANCE 26 FEET TO 300 FEET:  $1.00 PER FOOT.
 WHEN IT IS NECESSARY FOR A DIVER TO ENTER ANY
PIPE, TUNNEL OR OTHER ENCLOSURE LESS THAN 48"" IN
HEIGHT, THE PREMIUM WILL BE $1.00 PER FOOT.    WORK
IN COMBINATION OF CLASSIFICATIONS:  EMPLOYEES
WORKING IN ANY COMBINATION OF CLASSIFICATIONS
WITHIN THE DIVING CREW (EXCEPT DIVE SUPERVISOR) IN
A SHIFT ARE PAID IN THE CLASSIFICATION WITH THE
HIGHEST RATE FOR THAT SHIFT.........................$ 103.62                  34.69
----------------------------------------------------------------

 PAIN0016-001 01/01/2025
                                                     Rates                  Fringes
PAINTERS:   ALAMEDA, CONTRA COSTA, MONTEREY, SAN
BENITO, SAN MATEO, SANTA CLARA, AND SANTA CRUZ
COUNTIES)    PREMIUMS:  EXOTIC MATERIALS - $1.25
ADDITIONAL PER HOUR.  SPRAY WORK: - $0.50
ADDITIONAL PER HOUR.  INDUSTRIAL PAINTING - $0.25
ADDITIONAL PER HOUR  [WORK ON INDUSTRIAL BUILDINGS
USED FOR THE MANUFACTURE AND PROCESSING OF GOODS
FOR SALE OR SERVICE; STEEL CONSTRUCTION (BRIDGES),
STACKS, TOWERS, TANKS, AND SIMILAR STRUCTURES]
HIGH WORK:  OVER 50 FEET - $2.00 PER HOUR
ADDITIONAL  100 TO 180 FEET - $4.00 PER HOUR
ADDITIONAL  OVER 180 FEET - $6.00 PER HOUIR
ADDITIONAL..........................................$ 53.38                  28.04
----------------------------------------------------------------
''') + parse_rows('NY', 'Albany, Montgomery and Saratoga', '''
 ENGI0158-008 07/01/2025
                                                     Rates                  Fringes
POWER EQUIPMENT OPERATOR: GROUP A(1)  CRANE,
HYDRAULIC CRANES, TOWER CRANE, LOCOMOTIVE CRANE,
PILEDRIVER, CABLEWAY, DERRICKS, WHIRLIES, DRAGLINE,
BOOM TRUCK (OVER 5 TONS)      EXCLUDING MONTGOMERY
COUNTY    GROUP A(1):  CRANE PREMIUMS:   1  OVER
150'- $1.00   2  OVER 200'- $2.00    HAZARDOUS WORK
- ANYTIME OPERATING ENGINEERS ARE INVOLVED WITH
LEVEL C OR ABOVE, $2.50 PER HOUR OVER REGULAR RATE.
 FOOTNOTE:   A. PAID HOLIDAYS:  NEW YEARS DAY,
MEMORIAL DAY, INDEPENDENCE DAY, LABOR DAY,
THANKSGIVING DAY, CHRISTMAS DAY.....................$ 55.42                  33.20
----------------------------------------------------------------
''')
    # The colon that led into the heading doesn't stay on the end of the classification
    assert [(row.job['classification'], row.notes[:30]) for row in rows] == [
        ('DIVER: DIVER WET', 'DEPTH PAY (SURFACE DIVING): 05'),
        ('PAINTERS: ALAMEDA, CONTRA COSTA, MONTEREY, SAN BENITO, SAN MATEO, SANTA CLARA, AND SANTA CRUZ COUNTIES)',
         'PREMIUMS: EXOTIC MATERIALS - $'),
        ('POWER EQUIPMENT OPERATOR: GROUP A(1) CRANE, HYDRAULIC CRANES, TOWER CRANE, LOCOMOTIVE CRANE, PILEDRIVER, '
         'CABLEWAY, DERRICKS, WHIRLIES, DRAGLINE, BOOM TRUCK (OVER 5 TONS) EXCLUDING MONTGOMERY COUNTY GROUP A(1)',
         "CRANE PREMIUMS: 1 OVER 150'- $"),
    ]
    assert rows[2].counties == {'Albany', 'Saratoga'}
    assert len(rows[2].wage['fringe']['holidays']) == 6


def test_classification_ending_in_a_colon_loses_it():
    # CA20260018.5
    rows = parse_rows('CA', 'Alameda, Contra Costa and Monterey', '''
 SHEE0104-015 07/01/2024
                                                     Rates                  Fringes
SHEET METAL WORKER: METAL DECKING AND SIDING ONLY
ALAMEDA, CONTRA COSTA, MONTEREY, SAN BENITO, SAN
FRANCISCO, SAN MATEO, SANTA CLARA AND SANTA CRUZ
COUNTIES:...........................................$ 56.23                  37.52
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == ('SHEET METAL WORKER: METAL DECKING AND SIDING ONLY ALAMEDA, CONTRA COSTA, '
                                             'MONTEREY, SAN BENITO, SAN FRANCISCO, SAN MATEO, SANTA CLARA AND SANTA '
                                             'CRUZ COUNTIES')
    assert rows[0].notes is None


def test_note_inside_a_job_list_stays_in_the_classification():
    # HI20260001.4: '(NOTE: ...)' closes and the job list goes on, and so does a second note the source never closes
    rows = parse_rows('HI', 'Hawaii', '''
 LABO0368-002 09/03/2024
                                                     Rates                  Fringes
LANDSCAPE & IRRIGATION LABORERS, GROUP 3: 
MAINTENANCE OF TREES, SHRUBS, GROUND COVERS, LAWNS 
AND OTHER PLANTED AREAS, INCLUDING THE REPLANTING 
OF TREES, SHRUBS, GROUND COVERS, AND OTHER 
PLANTINGS THAT DID NOT ""TAKE"" OR WHICH ARE DAMAGED; 
PROVIDED, HOWEVER, THAT RE-PLANTING THAT REQUIRES 
THE USE OF EQUIPMENT, MACHINERY, OR POWER TOOLS 
SHALL BE PAID FOR AT THE RATE OF PAY SPECIFIED 
UNDER LANDSCAPE AND IRRIGATION LABORER, GROUP 1; 
RAKING, MOWING, TRIMMING, AND RUNING, INCLUDING THE 
USE OF ""WEED EATERS"", HEDGE TRIMMERS, VACUUMS, 
BLOWERS, AND OTHER HAND-HELD GAS, AIR, ELECTRIC, OR 
SELF-POWERED TOOLS, AND THE OPERATION OF LAWN 
MOWERS (NOTE: THE OPERATION OF SIT-DOWN TYPE AND 
""GANG"" MOWERS SHALL BE PAID FOR AT THE RATE OF PAY 
SPECIFIED UNDER LANDSCAPE & IRRIGATION LABORER, 
GROUP 2); GUYWIRING, STAKING, PROPPING, AND 
SUPPORTING TREES; FERTILIZING, CHEMICAL SPRAYING 
USING SPRAY EQUIPMENT WITH LESS THAN 200 GALLON 
CAPACITY, MAINTAINING IRRIGATION AND SPRINKLER 
SYSTEMS, INCLUDING THE STAKING, CLAMPING, AND 
ADJUSTMENT OF RISERS, AND THE ADJUSTMENT AND/OR 
REPLACEMENT OF SPRINKLER HEADS, (NOTE: THE CLEANING 
AND GLUING OF PIPE AND FITTINGS SHALL BE PAID FOR 
AT THE RATE OF PAY SPECIFIED UNDER LANDSCAPE & 
IRRIGATION LABORER(GROUP 1); WATERING BY HAND OR 
SPRINKLER SYSTEM AND THE PEFORMANCE OF OTHER TYPES 
OF GARDENING, YARDMAN, AND HORTICULTURAL-RELATED 
WORK................................................$ 23.00                  17.15
----------------------------------------------------------------
''')
    assert rows[0].job['classification'].endswith('OTHER TYPES OF GARDENING, YARDMAN, AND HORTICULTURAL-RELATED WORK')
    assert '(NOTE: THE OPERATION OF SIT-DOWN TYPE' in rows[0].job['classification']
    assert rows[0].notes is None


def test_booms_and_leads_hourly_premiums_heading():
    # HI20260001.4
    rows = parse_rows('HI', 'Hawaii', '''
 ENGI0003-002 09/01/2025
                                                     Rates                  Fringes
POWER EQUIPMENT OPERATORS:, GROUP 12A: DOZER (D-11 
OR SIMILAR OR LARGER); HYDRAULIC EXCAVATORS (OVER 4 
CU. YDS.); LIFTING CRANES (50 TONS AND OVER); 
PIONEERING DOZER/BACKHOE (INITIAL CLEARING AND 
EXCAVATION FOR THE PURPOSE OF PROVIDING ACCESS FOR 
OTHER EQUIPMENT WHERE THE TERRAIN WORKED INVOLVES 
1-TO-1 SLOPES THAT ARE 50 FEET IN HEIGHT OR DEPTH, 
THE SCOPE OF THIS WORK DOES NOT INCLUDE NORMAL 
CLEARING AND GRUBBING ON USUAL HILLY TERRAIN NOR 
THE EXCAVATION WORK ONCE THE ACCESS IS PROVIDED); 
POWER BLADE OPERATOR (CAT 12 OR EQUIVALENT OR 
OVER); STRADDLE LIFTS (OVER 50 TONS); TOWER CRANE, 
MOBILE; TRAVELING TRUSS CRANES; UNIVERSAL, LIEBHER, 
LINDEN, AND SIMILAR TYPES OF TOWER CRANES (IN THE 
ERECTION, DISMANTLING, AND MOVING OF EQUIPMENT 
THERE SHALL BE AN ADDITIONAL OPERATING ENGINEER OR 
HEAVY DUTY REPAIRMAN); YO-YO CAT OR DOZER.   BOOMS 
AND/OR LEADS (HOURLY PREMIUMS):  THE OPERATOR OF A 
CRANE (UNDER 50 TONS) WITH A BOOM OF 80 FEET OR 
MORE (INCLUDING JIB), OR OF A CRANE (UNDER 50 TONS) 
WITH LEADS OF 100 FEET OR MORE, SHALL RECEIVE A PER 
HOUR PREMIUM FOR EACH HOUR WORKED ON SAID CRANE 
(UNDER 50 TONS) IN ACCORDANCE WITH THE FOLLOWING 
SCHEDULE:  BOOMS OF 80 FEET UP TO BUT   NOT 
INCLUDING 130 FEET OR   LEADS OF 100 FEET UP TO BUT 
  NOT INCLUDING 130 FEET                            
    0.50  BOOMS AND/OR LEADS OF 130 FEET   UP TO 
BUT NOT INCLUDING 180 FEET          0.75  BOOMS 
AND/OR LEADS OF 180 FEET UP   TO AND INCLUDING 250 
FEET                         1.15  BOOMS AND/OR 
LEADS OVER 250 FEET      1.50  THE OPERATOR OF A 
CRANE (50 TONS AND OVER) WITH A BOOM OF 180 FEET OR 
MORE (INCLUDING JIB) SHALL RECEIVE A PER HOUR 
PREMIUM FOR EACH HOUR WORKED ON SAID CRANE (50 TONS 
AND OVER) IN ACCORDANCE WITH THE FOLLOWING 
SCHEDULE:  BOOMS OF 180 FEET UP TO   AND INCLUDING 
250 FEET                              1.25  BOOMS 
OVER 250 FEET                                    
1.75................................................$ 61.02                  35.68
----------------------------------------------------------------
''')
    assert rows[0].job['classification'].endswith('HEAVY DUTY REPAIRMAN); YO-YO CAT OR DOZER')
    assert rows[0].notes.startswith('BOOMS AND/OR LEADS (HOURLY PREMIUMS): THE OPERATOR OF A CRANE')


def test_sentence_qualifying_the_holidays_ahead_of_the_heading_is_a_note():
    # RI20260001.6
    rows = parse_rows('RI', 'Bristol', '''
 ENGI0057-005 12/01/2025
                                                     Rates                  Fringes
POWER EQUIPMENT OPERATOR: HIGHWAY CONSTRUCTION 
PROJECTS; WATER AND SEWERLINE PROJECTS WHICH ARE 
INCIDENTAL TO HIGHWAY CONSTRUCTION PROJECTS; AND 
BRIDGE PROJECTS THAT DO NOT SPAN WATER: GROUP 1: 
CRANES, PILE DRIVERS, LIGHTERS, BOOM TRUCKS, 
HOISTS, DERRICKS. (ANY EMPLOYEE WHO WORKS THREE 
DAYS IN THE WEEK IN WHICH A HOLIDAY FALLS SHALL BE 
PAID FOR THE HOLIDAY.  PAID HOLIDAYS: NEW YEAR'S 
DAY, PRESIDENT'S DAY, MEMORIAL DAY, JULY FOURTH, 
VICTORY DAY, LABOR DAY, COLUMBUS DAY, VETERANS DAY, 
THANKSGIVING DAY & CHRISTMAS DAY.)..................$ 46.45                  29.95
----------------------------------------------------------------
''')
    assert rows[0].job['classification'].endswith('BOOM TRUCKS, HOISTS, DERRICKS')
    assert rows[0].notes.startswith('(ANY EMPLOYEE WHO WORKS THREE DAYS IN THE WEEK IN WHICH A HOLIDAY FALLS')
    assert len(rows[0].wage['fringe']['holidays']) == 10

def test_hourly_premiums_paragraph_without_a_colon():
    # MO20260001.5: "(HOURLY PREMIUMS FOLLOWING CLASSIFICATIONS ..." after the county list
    rows = parse_rows('MO', 'Cass, Clay, Jackson, Platte and Ray', '''
 ENGI0101-005 04/01/2025
                                                     Rates                  Fringes
POWER EQUIPMENT OPERATOR: GROUP 1 WOOD AND LOG
CHIPPERS (ALL TYPES) (CASS, CLAY, JACKSON,PLATTE
AND RAY COUNTIES) (HOURLY PREMIUMS FOLLOWING
CLASSIFICATIONS SHALL RECEIVE ($1.00) ABOVE GROUP 1
RATE: CLAMSHELLS - 3YD. CAPACITY OR OVER.)..........$ 40.17                  29.86
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == ('POWER EQUIPMENT OPERATOR: GROUP 1 WOOD AND LOG CHIPPERS (ALL TYPES) '
                                             '(CASS, CLAY, JACKSON,PLATTE AND RAY COUNTIES)')
    assert rows[0].notes.startswith('(HOURLY PREMIUMS FOLLOWING CLASSIFICATIONS')


def test_zone_pay_heading_with_the_dash_against_the_next_word():
    # NV20260002.4
    rows = parse_rows('NV', 'Nye', '''
 ELEC0396-004 10/01/2025
                                                     Rates                  Fringes
LINE CONSTRUCTION: GROUNDMAN (ZONE PAY -NNSS $5.00;
NTTR $5.00).........................................$ 49.66                  31.50
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == 'LINE CONSTRUCTION: GROUNDMAN'
    assert rows[0].notes == '(ZONE PAY -NNSS $5.00; NTTR $5.00)'


def test_zone_pay_heading_takes_its_qualifiers():
    # WA20260001.5 "HOURLY ZONE PAY:" and OR20260001.5 "ZONE DIFFERENTIAL FOR CEMENT MASON -"
    rows = parse_rows('WA', 'Clark, Klickitat and Skamania', '''
 ELEC0048-003 06/01/2025
                                                     Rates                  Fringes
ELECTRICIAN (CLARK, KLICKITAT AND SKAMANIA
COUNTIES).   HOURLY ZONE PAY:  HOURLY ZONE PAY SHALL
BE PAID ON JOBS LOCATED OUTSIDE OF THE FREE ZONE....$ 55.00                  29.73
----------------------------------------------------------------
''') + parse_rows('OR', 'Benton', '''
 PLAS0555-001 07/01/2025
                                                     Rates                  Fringes
CEMENT MASON (ZONE DIFFERENTIAL FOR CEMENT MASON -
ADD TO BASIC HOURLY RATE FOR THE FOLLOWING CITIES:
(REFERENCE CITY) BEND, PORTLAND, PENDLETON, MEDFORD,
CORVALLIS, SALEM, EUGENE.)..........................$ 41.98                  20.31
----------------------------------------------------------------
''')
    assert [(row.job['classification'], row.notes[:30]) for row in rows] == [
        ('ELECTRICIAN (CLARK, KLICKITAT AND SKAMANIA COUNTIES)', 'HOURLY ZONE PAY: HOURLY ZONE P'),
        ('CEMENT MASON', '(ZONE DIFFERENTIAL FOR CEMENT '),
    ]


def test_zone_differential_heading_with_no_colon():
    # WA20260001.7
    rows = parse_rows('WA', 'Clark, Klickitat and Skamania', '''
 ENGI0701-002 01/01/2025
                                                     Rates                  Fringes
POWER EQUIPMENT OPERATOR: GROUP 6- BROOM; CONCRETE
SAW. (CLARK, KLICKITAT, AND SKAMANIA COUNTIES). ZONE
DIFFERENTIALS (ADD TO ZONE 1 RATES). ZONE 1: BASE
RATE. ZONE 2: $3.00. ZONE 3: $6.00.  FOR THE
FOLLOWING METROPOLITAN COUNTIES: MULTNOMAH; CLARK;
AND COWLITZ COUNTY..................................$ 48.09                  17.15
----------------------------------------------------------------
''')
    assert [row.job['classification'] for row in rows] == [
        'POWER EQUIPMENT OPERATOR: GROUP 6- BROOM; CONCRETE SAW. (CLARK, KLICKITAT, AND SKAMANIA COUNTIES)']
    assert rows[0].notes.startswith('ZONE DIFFERENTIALS (ADD TO ZONE 1 RATES). ZONE 1: BASE RATE.')
    assert rows[0].counties == {'Clark', 'Klickitat', 'Skamania'}


def test_misspelled_additional_fringe_heading():
    # RI20260001.6
    rows = parse_rows('RI', 'Providence', '''
 ELEV0039-001 01/01/2025
                                                     Rates                  Fringes
ELEVATOR MECHANIC  (ADDTIONAL FRINGE TO BE PAID A.
PAID HOLIDAYS: NEW YEARS DAY; MEMORIAL DAY;
INDEPENDENCE DAY; LABOR DAY; VETERANS' DAY;
THANKSGIVING DAY; THE FRIDAY AFTER THANKSGIVING
DAY; AND CHRISTMAS DAY. B. EMPLOYER CONTRIBUTES 8%
BASIC HOURLY RATE FOR 5 YEARS OR MORE OF SERVICE OF
6% BASIC HOURLY RATE FOR 6 MONTHS TO 5 YEARS OF
SERVICE AS VACATION PAY CREDIT.)....................$ 64.52                  38.44
----------------------------------------------------------------
''')
    assert [row.job['classification'] for row in rows] == ['ELEVATOR MECHANIC']
    assert rows[0].notes.startswith('(ADDTIONAL FRINGE TO BE PAID A. PAID HOLIDAYS')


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


def test_holidays_listed_as_observed_are_recorded():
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
    # An observed day may go unpaid when not worked, but the reading that favors the worker is that it is paid
    assert rows[0].job['classification'] == 'IRONWORKER (BOONE; HAMILTON; WHITE COUNTIES)'
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day',
                                                  'Thanksgiving Day', 'Day After Thanksgiving', 'Christmas Day']
    assert rows[0].notes.startswith('THE FOLLOWING HOLIDAYS SHALL BE OBSERVED')


def test_observed_holidays_whose_pay_needs_attendance_are_recorded():
    # PA20260004.9 IRON0405-001 (issue #33): holiday pay subject to working the days around Christmas is holiday pay,
    # Christmas Eve's four hours are recorded as Christmas Eve, and the condition stays in the notes
    rows = parse_rows('PA', 'Bucks, Chester, Delaware and Montgomery', '''
 IRON0405-001 07/01/2025
                                                     Rates                  Fringes
IRONWORKER: REINFORCING (BUCKS, CHESTER, DELAWARE
AND MONTGOMERY COUNTIES)   THE FOLLOWING HOLIDAYS
SHALL BE OBSERVED AND WHEN WORK IS PERFORMED
THEREON IT SHALL BE PAID FOR AT TWICE THE BASE
RATE: NEW YEAR'S DAY, MEMORIAL DAY, INDEPENDENCE
DAY, LABOR DAY, THANKSGIVING DAY, AND CHRISTMAS
DAY.  EMPLOYEES SHALL BE OFF CHRISTMAS EVE DAY AND
RECEIVE FOUR HOURS PAY.  EMPLOYEES WHO HAVE TO WORK
ON CHRISTMAS EVE DAY SHALL WORK FOUR HOURS AND BE
PAID FOR EIGHT HOURS PAY FOR THE HOLIDAY.  ANY TIME
WORKED BEYOND FOURS HOURS SHALL BE PAID AT THE
DOUBLE TIME RATE PLUS THE FOUR HOURS HOLIDAY PAY.
TO RECEIVE HOLIDAY PAY, THE EMPLOYEE MUST WORK THE
DAY BEFORE CHRISTMAS EVE AND THE FIRST WORKING DAY
AFTER CHRISTMAS DAY.................................$ 47.80                  36.05
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == 'IRONWORKER: REINFORCING (BUCKS, CHESTER, DELAWARE AND MONTGOMERY COUNTIES)'
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day',
                                                  'Thanksgiving Day', 'Christmas Eve', 'Christmas Day']
    assert rows[0].notes.endswith('TO RECEIVE HOLIDAY PAY, THE EMPLOYEE MUST WORK THE DAY BEFORE CHRISTMAS EVE AND THE '
                                  'FIRST WORKING DAY AFTER CHRISTMAS DAY')


def test_comma_possessive_holiday():
    # MA20260008.2, the end of a crane premium list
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
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", "Washington's Birthday", "Patriots' Day",
                                                  'Memorial Day', 'Independence Day', 'Labor Day', 'Columbus Day',
                                                  'Veterans Day', 'Thanksgiving Day', 'Christmas Day']


def test_floating_day_is_a_floating_holiday():
    # OH20260001.1
    rows = parse_rows('OH', 'Adams', '''
 PAIN0639-001 05/01/2011
                                                     Rates                  Fringes
SIGN PAINTER & ERECTOR   FOOTNOTES: A. 7 PAID 
HOLIDAYS: NEW YEAR'S DAY; MEMORIAL DAY; JULY 4TH; 
LABOR DAY; THANKSGIVING DAY; CHRISTMAS DAY & 1 
FLOATING DAY    B. VACATION PAY: AFTER 1 YEAR'S 
SERVICE - 5 DAYS' PAID VACATION; AFTER 2, BUT LESS 
THAN 10 YEARS' SERVICE - 10 DAYS' PAID VACATION; 
AFTER 10, BUT LESS THAN 20 YEARS' SERVICE - 15 
DAYS' PAID VACATION; AFTER 20 YEARS' SERVICE - 20 
DAYS' PAID VACATION   C. FUNERAL LEAVE UP TO 3 DAYS 
MAXIMUM PAID LEAVE FOR DEATH OF MOTHER, FATHER, 
BROTHER, SISTER, SPOUSE, CHILD, MOTHER-IN-LAW, 
FATHER-IN-LAW, GRANDPARENT AND INLAW PROVIDED 
EMPLOYEE ATTENDS FUNERAL............................$ 20.61                  3.50
----------------------------------------------------------------
''')
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day',
                                                  'Thanksgiving Day', 'Christmas Day', 'Floating Holiday']
    # The three days of funeral leave are not vacation
    assert rows[0].wage['fringe']['vacation'] == [tier(12, 24, days=5), tier(24, 120, days=10),
                                                  tier(120, 240, days=15), tier(240, days=20)]


def test_employees_birthday_and_personal_days_are_holidays():
    # KS20260006.1. The model holds a set of holidays, so '2 PERSONAL DAYS' is one Personal Day and the count stays in
    # the notes.
    rows = parse_rows('KS', 'Johnson and Wyandotte', '''
 TEAM0541-008 03/25/2000
                                                     Rates                  Fringes
TRAFFIC CONTROL SERVICE DRIVER    A. PAID HOLIDAYS: 
NEW YEAR'S DAY, DECORATION DAY, JULY 4TH, LABOR 
DAY, THANKSGIVING DAY, CHRISTMAS DAY, EMPLOYEE'S 
BIRTHDAY AND 2 PERSONAL DAYS........................$ 14.15                  2.44
----------------------------------------------------------------
''')
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", 'Memorial Day', 'Independence Day', 'Labor Day',
                                                  'Thanksgiving Day', 'Christmas Day', 'Personal Day',
                                                  "Employee's Birthday"]
    assert '2 PERSONAL DAYS' in rows[0].notes


def test_personal_holidays_earned_over_the_year_are_recorded_as_one_personal_day():
    # PA20260004.8: the five personal holidays are earned over the year. The reading that favors the worker records
    # them, as one Personal Day since the model holds a set, and the count and the earning rule stay in the notes.
    rows = parse_rows('PA', 'Bucks', '''
 TEAM0107-002 05/01/2025
                                                     Rates                  Fringes
TRUCK DRIVER: GROUP 1 STAKE BODY TRUCK (SINGLE 
AXLE, DUMPSTER)  FOOTNOTE:     A. PAID HOLIDAYS:  
MEMORIAL DAY, INDEPENDENCE DAY, LABOR DAY, 
THANKSGIVING DAY AND FIVE PERSONAL HOLIDAYS 
PROVIDED EMPLOYEE WORKS AT LEAST ONE DAY IN THE 
THREE WORK DAYS BEFORE AND AT LEAST ONE DAY IN THE 
THREE WORK DAYS AFTER THE SAID HOLIDAY.  EMLOYEE 
EARNS A PERSONAL HOLIDAY EVERY TWO MONTHS, PROVIDED 
EMPLOYEE HAS WORKED TWENTY-SIX DAY IN EACH 
CONSECUTIVE TWO MONTH PERIOD, UP TO A MAXIMUM OF 
FIVE PER CALENDAR YEAR.  AFTER 130 WORK DAYS THE 
EMPLOYEE IS ENTITLED TO ALL FIVE PERSONAL HOLIDAYS. 
 B. PAID VACATION:  EMPLOYEE WILL EARN ONE VACATION 
DAY FOR EVERY TWO MONTHS, PROVIDED EMPLOYEE HAS 
WORKED TWENTY-SIX DAY IN EACH CONSECUTIVE TWO MONTH 
PERIOD, UP TO A MAXIMUM OF FIVE VACATION DAYS PER 
CALENDAR YEAR.  AFTER 130 WORKDAYS THE EMPLOYEE IS 
ENTITLED TO ALL FIVE DAYS OF VACATION.  EMPLOYEES 
WITH 5 YEARS OF SENIORITY, EARN AN ADDITIONAL WEEK 
OF VACATION, ACCRUED IN THE SAME WAY.  C. LOW BED 
TRAILERS SHALL BE PAID $0.50 HIGHER THAN THE HOURLY 
RATE FOR GROUP 2....................................$ 37.42                  23.32
----------------------------------------------------------------
''')
    assert rows[0].wage['fringe']['holidays'] == ['Memorial Day', 'Independence Day', 'Labor Day', 'Thanksgiving Day',
                                                  'Personal Day']
    assert 'UP TO A MAXIMUM OF FIVE PER CALENDAR YEAR' in rows[0].notes


def test_holidays_offered_as_alternatives_and_half_days_are_recorded():
    # NJ20260062.1: the source grants ten holidays, one of them a choice and one a half day. Both holidays of the
    # choice and the half day are recorded, the reading that favors the worker, and the limits stay in the notes.
    rows = parse_rows('NJ', 'Atlantic', '''
 TEAM0676-005 05/01/2025
                                                     Rates                  Fringes
TRUCK DRIVERS: OFF THE ROAD TRUCK; FLATBED TRUCK
SHIFT WORK:  AN OWNER MANDATED IRREGULAR SHIFT STARING
ANY TIME OTHER THAN BETWEEN 6:00 AM AND 8:00 AM TO
RECEIVE $1.00 PER HOUR, FOR EACH HOUR WORKED, IN
ADDITION TO THE REGULAR RATE OF PAY.  PAID HOLIDAYS:  NEW
YEAR'S DAY, PRESIDENT'S DAY, MEMORIAL DAY,
INDEPENDENCE DAY, LABOR DAY, PRESIDENTIAL ELECTION
DAY, VETERAN'S DAY (OR THE DAY AFTER THANKSGIVING,
AT THE OPTION OF THE CONTRACTOR), THANKSGIVING DAY,
THE AFTERNOON OF THE DAY BEFORE CHRISTMAS (DEC. 24)
PROVIDED THAT THE WORKER WORKS IN THE MORNING, AND
CHRISTMAS DAY, PROVIDED THAT THE WORKER WORKS OR IS
AVAILABLE FOR WORK ON AT LEAST TWO DAYS IN THE WEEK
IN WHICH THE HOLIDAY OCCURS.........................$ 44.65                  34.11
----------------------------------------------------------------
''')
    assert rows[0].wage['fringe']['holidays'] == ["New Year's Day", "Washington's Birthday", 'Memorial Day',
                                                  'Independence Day', 'Labor Day', 'Election Day', 'Veterans Day',
                                                  'Thanksgiving Day', 'Day After Thanksgiving', 'Christmas Eve',
                                                  'Christmas Day']
    assert 'VETERAN\'S DAY (OR THE DAY AFTER THANKSGIVING' in rows[0].notes
    assert 'THE AFTERNOON OF THE DAY BEFORE CHRISTMAS' in rows[0].notes


def test_part_day_holidays_are_recorded():
    # OH20260001.6 and NJ20260036.1
    rows = parse_rows('OH', 'Allen, Carroll, Columbiana, Harrison and Jefferson', '''
 ELEC0245-001 08/26/2024
                                                     Rates                  Fringes
LINE CONSTRUCTION: EQUIPMENT OPERATOR (ALLEN)   FOOTNOTE:  A. HALF DAY'S PAID
HOLIDAY: THE LAST 4 HOURS OF THE WORKDAY PRIOR TO
CHRISTMAS OR NEW YEAR'S DAY.........................$ 32.95                  17.08
----------------------------------------------------------------

 ELEC0246-001 10/26/2026
                                                     Rates                  Fringes
ELECTRICIAN (CARROLL, COLUMBIANA, HARRISON AND
JEFFERSON COUNTIES IN OHIO; BROOKE AND HANCOCK
COUNTIES IN WEST VIRGINIA.) FOOTNOTE:  A. 1 1/2
PAID HOLIDAYS: THE LAST SCHEDULED WORKDAY PRIOR TO
CHRISTMAS & 4 HOURS ON GOOD FRIDAY..................$ 49.00                  39.33
----------------------------------------------------------------
''') + parse_rows('NJ', 'Middlesex', '''
 ROOF0030-027 05/01/2025
                                                     Rates                  Fringes
ROOFER: SLATE AND TILE (MIDDLESEX COUNTY (SOUTH AND
WEST OF ROUTE #18))  MOPPER, AND OPERATOR OF
FELT-LAYING MACHINE: $.50 PER HOUR ADDITIONAL.
WORK APPLYING ROOFING MATERIAL, ON ANY NEW
CONSTRUCTION JOB, ON THOSE DAYS ON WHICH A
FELT-LAYING MACHINE OR SLAG-DISPENSING MACHINE IS
USED: $.50 PER HOUR ADDITIONAL.  PAID HOLIDAY:
THE LAST WORKING DAY BEFORE CHRISTMAS, TO BE PAID
AT THE RATE OF FOUR HOURS PAY.......................$ 38.95                  21.85
----------------------------------------------------------------
''')
    # A part day is recorded as its holiday, and the workday before two holidays as their eves, the reading that favors
    # the worker; the last workday before Christmas is Christmas Eve, the model's closest value. The hours stay in the
    # notes.
    assert [row.wage['fringe'].get('holidays') for row in rows] == [
        ['Christmas Eve', "New Year's Eve"], ['Good Friday', 'Christmas Eve'], ['Christmas Eve']]
    assert 'THE LAST 4 HOURS OF THE WORKDAY PRIOR TO' in rows[0].notes
    assert 'THE LAST SCHEDULED WORKDAY PRIOR TO CHRISTMAS & 4 HOURS ON GOOD FRIDAY' in rows[1].notes
    assert 'TO BE PAID AT THE RATE OF FOUR HOURS PAY' in rows[2].notes


def test_work_day_preceding_christmas_is_christmas_eve():
    # MN20260026.0 ELEC0110-006
    text = '8 Paid Holidays: Labor Day; the normal work day preceding Christmas Day; & Christmas Day'
    assert get_holidays(text) == ['Labor Day', 'Christmas Eve', 'Christmas Day']


def test_hours_paid_for_a_holiday_with_no_heading_are_recorded():
    # IL20260001 and IL20260007 PLUM0553, and IL20260030's, where the source runs two words together
    for text in ('FOOTNOTE: A. 4 HOURS PAID HOLIDAY FOR CHRISTMAS EVE IF HOLIDAY FALLS ON MONDAY THROUGH FRIDAY',
                 'FOOTNOTES: A. 4 HOURS PAID FOR CHRISTMAS EVE IF HOLIDAY FALLS ON MONDAY THRU FRIDAY',
                 'FOOTNOTE: A. 4 HOURS PAID HOLIDAYFOR CHRISTMAS EVE IF HOLIDAY FALLS ON MONDAY THROUGH FRIDAY'):
        assert get_holidays(text) == ['Christmas Eve']


def test_four_hours_pay_on_the_days_before_two_holidays_is_their_eves():
    # NJ20260048.3: half a day before Christmas and New Year's Day, written '4 HRS. PAY', which are the two eves and
    # not the holidays themselves
    rows = parse_rows('NJ', 'Burlington', '''
 ASBE0089-003 07/01/2025
                                                     Rates                  Fringes
ASBESTOS WORKER/HEAT & FROST INSULATOR: INCLUDES 
THE APPLICATION OF ALL INSULATING MATERIALS, 
PROTECTIVE COVERINGS, COATINGS AND FINISHINGS TO 
ALL TYPES OF MECHANICAL SYSTEMS; ALSO, THE 
APPLICATION OF FIRESTOPPING MATERIAL TO OPENINGS 
AND PENETRATIONS IN WALLS, FLOORS, CEILINGS AND 
CURTAIN WALLS; ALSO, ALL LEAD ABATEMENT (BURLINGTON 
COUNTY (TOWNSHIPS OF BORDENTOWN, BURLINGTON, 
CHESTERFIELD, EASTHAMPTON, FLORENCE, MANSFIELD, MT. 
HOLLY, NEW HANOVER, NORTH HANOVER, PEMBERTON, 
SPRINGFIELD AND WOODLAND) PAID HOLIDAYS:THE LAST 
DAY PRIOR TO THE CHRISTMAS AND NEW YEAR'S DAY 
OBSERVED HOLIDAY: 4 HRS. PAY........................$ 55.80                  40.80
----------------------------------------------------------------
''')
    assert rows[0].notes.startswith('PAID HOLIDAYS:THE LAST DAY PRIOR TO THE CHRISTMAS')
    assert rows[0].wage['fringe']['holidays'] == ['Christmas Eve', "New Year's Eve"]


def test_alternative_holiday_lists_record_the_holidays_of_either():
    # NC20260019.2: list A has Good Friday, list B doesn't, and nothing says which applies, so the holidays of either
    # are recorded, the reading that favors the worker
    rows = parse_rows('NC', 'Brunswick', '''
 ENGI0025-002 10/01/2025
                                                     Rates                  Fringes
WELDER (HYDRAULIC DREDGES UNDER 20""). PREMIUMS:
ADDITIONAL 20% FOR HAZARDOUS MATERIAL WORK
FOOTNOTE APPLICABLE TO ABOVE CRAFTS:     A. NEW
YEAR'S DAY, GOOD FRIDAY, MEMORIAL DAY, INDEPENDENCE
DAY, LABOR DAY, THANKSGIVING DAY AND  CHRISTMAS
DAY.  VACATION CONTRIBUTION OF 8% OF STRAIGHT TIME
RATE MULTIPLIED BY THE TOTAL HOURS WORKED.       B.
NEW YEAR'S DAY, MEMORIAL DAY, INDEPENDENCE DAY,
LABOR DAY, THANKSGIVING DAY, CHRISTMAS DAY. PLUS
VACATION CONTRIBUTION OF 8% OF STRAIGHT TIME PAY
FOR ALL HOURS WORKED.   INCENTIVE PAY : (ADD TO
HOURLY RATE)  OPERATOR (NCCCO
LICENSE/CERTIFICATION) $1.80........................$ 9.79                  1.73
----------------------------------------------------------------
''')
    assert rows[0].wage == {'rate': '9.79', 'fringe': {
        'fixed': '1.73', 'percentage': '0.08',
        'holidays': ["New Year's Day", 'Good Friday', 'Memorial Day', 'Independence Day', 'Labor Day',
                     'Thanksgiving Day', 'Christmas Day']}}


def test_paid_holiday_heading_ending_in_a_semicolon():
    # PA20260020.8
    rows = parse_rows('PA', 'Bedford, Blair, Centre, Franklin, Fulton, Huntingdon and Mifflin', '''
 SHEE0019-012 06/01/2025
                                                     Rates                  Fringes
SHEET METAL WORKER (CENTRE, BLAIR, BEDFORD,
FRANKLIN, FULTON, HUNTINGDON AND MIFFLIN COUNTIES)
FOOTNOTE; PAID HOLIDAY; ELECTION DAY................$ 45.02                  44.09
----------------------------------------------------------------
''')
    assert rows[0].notes == 'FOOTNOTE; PAID HOLIDAY; ELECTION DAY'
    assert rows[0].wage['fringe']['holidays'] == ['Election Day']


# Vacation


def tier(low, high=None, **benefit):
    return {'service_months_min': low, **({} if high is None else {'service_months_max': high}), **benefit}


def test_vacation_credit_without_a_heading_becomes_tiers():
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
    assert [row.job['classification'] for row in rows] == ['ELEVATOR MECHANIC']
    assert 'percentage' not in rows[0].wage['fringe']
    assert rows[0].wage['fringe']['vacation'] == [tier(6, 60, percentage='0.06'), tier(60, percentage='0.08')]
    assert rows[0].notes.startswith('(EMPLOYER CONTRIBUTES a. 8%')
    assert len(rows[0].wage['fringe']['holidays']) == 8


def test_vacation_credit_after_an_elevator_footnote_heading_becomes_tiers():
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
    assert [row.job['classification'] for row in rows] == ['ELEVATOR MECHANIC']
    assert 'percentage' not in rows[0].wage['fringe']
    assert rows[0].wage['fringe']['vacation'] == [tier(0, 60, percentage='0.06'), tier(60, percentage='0.08')]
    assert rows[0].notes.startswith('FOOTNOTE FOR ELEVATOR MECHANICS: A.VACATION:')


def test_unconditional_vacation_contribution_is_a_fringe_percentage():
    # CT20260006.2
    rows = parse_rows('CT', 'Fairfield', '''
 ENGI0025-001 10/01/2025
                                                     Rates                  Fringes
DREDGING: CLASS D: OILER, DECKHAND, SHOREMAN,
RODMAN, SCOWMAN, COOK, MESSMAN, PORTER/JANITOR.
   INCENTIVE PAY: (ADD TO HOURLY RATE)  OPERATOR
(NCCCO LICENSE/CERTIFICATION) $1.80    FOOTNOTES APPLICABLE
TO ABOVE CRAFTS:  A. PAID HOLIDAYS:  NEW YEAR'S
DAY, MARTIN LUTHER KING, JR.'S BIRTHDAY, MEMORIAL
DAY, GOOD FRIDAY, INDEPENDENCE DAY, LABOR DAY,
VETERANS' DAY, THANKSGIVING DAY AND CHRISTMAS DAY
B. VACATION:  EIGHT PERCENT (8%) OF THE STRAIGHT
TIME RATE, MULTIPLIED BY THE TOTAL HOURS WORKED.....$ 30.86                  14.15
----------------------------------------------------------------
''')
    assert rows[0].job['classification'] == ('DREDGING: CLASS D: OILER, DECKHAND, SHOREMAN, RODMAN, SCOWMAN, COOK, '
                                             'MESSMAN, PORTER/JANITOR')
    assert rows[0].wage['fringe']['percentage'] == '0.08'
    assert 'vacation' not in rows[0].wage['fringe']
    assert len(rows[0].wage['fringe']['holidays']) == 9


def test_savings_account_added_to_the_base_rate_goes_into_the_fringe():
    # NV20260002.4
    rows = parse_rows('NV', 'Clark, Lincoln and Nye', '''
 LABO0872-010 10/01/2025
                                                     Rates                  Fringes
LABORER: BULLGANG, MUCKER, TRACKMAN (ZONE PAY:
MERCURY, FORWARD AREAS & NTTR $5.00  FOOT NOTE:
SAVINGS ACCOUNT OF $4.22 SHOULD BE ADDED TO THE
BASE RATE)..........................................$ 46.44                  27.27
LABORER: MINER-TUNNEL HARDROCK (ZONE PAY: MERCURY,
FORWARD AREAS & NTTR $5.00  FOOT NOTE:  SAVINGS
ACCOUNT OF $4.22 SHOULD BE ADDED TO THE BASE RATE)..$ 46.69                  27.27
----------------------------------------------------------------
''')
    assert [(row.wage['rate'], row.wage['fringe']['fixed']) for row in rows] == [('46.44', '31.49'),
                                                                                  ('46.69', '31.49')]
    assert rows[0].notes == ('(ZONE PAY: MERCURY, FORWARD AREAS & NTTR $5.00 FOOT NOTE: SAVINGS ACCOUNT OF $4.22 '
                             'SHOULD BE ADDED TO THE BASE RATE)')


def test_footnote_amounts_per_week_and_day_are_periodic_fringes():
    # MI20260101.1, IN20260002.3 and IL20260016.3
    rows = parse_rows('MI', 'Kent', '''
 TEAM0247-001 06/01/2025
                                                     Rates                  Fringes
TRUCK DRIVER: GROUP 3   LOWBOY     PAID HOLIDAYS: 
NEW YEAR'S DAY, MEMORIAL DAY, INDEPENDENCE DAY, 
LABOR DAY, THANKSGIVING DAY AND CHRISTMAS DAY.  IF 
ANY OF THE ABOVE HOLIDAYS FALL ON A SUNDAY, THE 
FOLLOWING MONDAY SHALL BE CONSIDERED THE HOLIDAY 
AND, IF WORK IS PERFORMED, THE RATE SHALL BE DOUBLE 
TIME.        FOOTNOTE:   A. $456.70 PER WEEK, PLUS 
$67.10 PER DAY......................................$ 31.28                  0.70
----------------------------------------------------------------
''') + parse_rows('IN', 'Fulton', '''
 TEAM0364-002 06/01/2025
                                                     Rates                  Fringes
TRUCK DRIVER: GROUP 1PICK-UP TRUCKS  (FULTON 
COUNTY)   FOOTNOTE:  A. FRINGE BENEFITS: $422.50 
PER WEEK  B.  HOLIDAYS:  NEW YEAR'S DAY, MEMORIAL 
DAY, FOURTH OF JULY, LABOR DAY, THANKSGIVING DAY 
AND CHRISTMAS DAY...................................$ 33.75                  0.00
----------------------------------------------------------------
''') + parse_rows('IL', 'Crawford', '''
 TEAM0135-009 05/01/2025
                                                     Rates                  Fringes
TRUCK DRIVER, GROUP 1: DRIVERS ON 2 AXLE 
TRUCKSHAULING LESS THAN 9 TON  (CRAWFORD, 
EDWARDS, LAWRENCE, RICHLAND, AND WABASH COUNTIES)   
FOOTNOTE:  A. $46.20  PER DAY.......................$ 38.55                  16.11
----------------------------------------------------------------
''')
    assert [row.wage['fringe']['periodic'] for row in rows] == [
        [{'amount': '456.70', 'period': 'week'}, {'amount': '67.10', 'period': 'day'}],
        [{'amount': '422.50', 'period': 'week'}],
        [{'amount': '46.20', 'period': 'day'}],
    ]
    assert [row.wage['fringe']['fixed'] for row in rows] == ['0.70', '0.00', '16.11']
    assert rows[0].notes.endswith('FOOTNOTE: A. $456.70 PER WEEK, PLUS $67.10 PER DAY')


def test_amounts_per_day_for_some_work_or_capped_are_not_periodic_fringes():
    # ID20260036.1 (zone pay), CA20260018.5 (sewer work) and NY20260017.2 (an hourly premium with a cap)
    rows = parse_rows('ID', 'Ada', '''
 ENGI0302-040 01/01/2025
                                                     Rates                  Fringes
POWER EQUIPMENT OPERATOR: GROUP 8  BULLDOZER, 
SCRAPER (OVER 80 YDS TO 100 YDS)     ZONE PAY:  
ZONE 1  0 - 30 MILES:  FREE  ZONE 2  30 - 60 MILES: 
 $30.00/PER DAY  ZONE 3  MORE THAN 60 MILES:  
$35.00/PER DAY.  IF A PROJECT IS LOCATED IN MORE 
THAN ONE ZONE THE LOWER ZONE RATE SHALL APPLY  
ZONES SHALL BE MEASURED FROM THE THE FOLLOWING U.S. 
POST OFFICES:   BOISE: 304 N. 8TH STREET  TWIN 
FALLS: 253 2ND AVE. WEST  POCATELLO: CLARK STREET  
IDAHO FALLS: 875 NORTH CAPITAL AVE.  BOOM PAY:  ALL 
CRANES AND CONCRETE PUMP BOOM TRUCKS        100 FT 
TO 150 FT      $.15 OVER SCALE        150 FT TO 200 
FT      $.30 OVER SCALE        OVER 200 FT          
 $.45 OVER SCALE....................................$ 37.58                  16.10
----------------------------------------------------------------
''') + parse_rows('CA', 'San Francisco and San Mateo', '''
 LABO0261-011 07/01/2023
                                                     Rates                  Fringes
MASON TENDER, BRICK   SAN FRANCISCO AND SAN MATEO 
COUNTIES    FOOTNOTES: UNDERGROUND WORK SUCH AS 
SEWERS, MANHOLES, CATCH BASINS, SEWER PIPES, 
TELEPHONE CONDUITS, TUNNELS AND CUT TRENCHES: $5.00 
PER DAY ADDITIONAL. WORK IN LIVE SEWAGE: $2.50 PER 
DAY ADDITIONAL......................................$ 37.05                  27.45
----------------------------------------------------------------
''') + parse_rows('NY', 'Albany', '''
 ELEC0003-003 04/17/2025
                                                     Rates                  Fringes
ELECTRICIAN (TELEDATA TECHNICIAN)   A. $2.00 PER 
HOUR NOT TO EXCEED $14.00 PER DAY...................$ 58.75                  60.50
----------------------------------------------------------------
''')
    assert [row.wage['fringe']['fixed'] for row in rows] == ['16.10', '27.45', '60.50']
    assert not any('periodic' in row.wage['fringe'] for row in rows)
    assert all('PER DAY' in row.notes for row in rows)


def test_premium_added_to_the_base_rate_for_some_work_stays_in_the_notes():
    # NY20260008.3
    rows = parse_rows('NY', 'Cattaraugus, Chautauqua and Erie', '''
 LABO0210-003 07/01/2023
                                                     Rates                  Fringes
LABORER GROUP  1 LABORERS; FLAGMEN; OUTBOARD AND
HAND BOATS; DEMOLITION WORKER; IBC BARRIERS (EXCEPT
ON STRUCTURES); GUARD RAILS;ROAD MARKERS  (ERIE
COUNTY HEAVY & HIGHWAY)  FOR HEAVY/HIGHWAY &
TUNNEL: ADDITIONAL $1.00  ADDED TO BASE RATE FOR
ALL DELEADER & ASBESTOS WORK. ADDITIONAL $2.00
ADDED TO BASE RATE FOR ALL HAZARDOUS WASTE WORK.....$ 34.66                  28.65
----------------------------------------------------------------
''')
    assert rows[0].wage['fringe'] == {'fixed': '28.65'}


def test_three_tier_vacation_credit():
    # NY20260003.7
    rows = parse_rows('NY', 'Kings', '''
 ELEV0001-002 03/17/2022
                                                     Rates                  Fringes
ELEVATOR MECHANIC (ELEVATOR CONSTRUCTOR)
FOOTNOTE:    A. PAID HOLIDAYS:  NEW YEAR'S DAY,
GOOD FRIDAY, PRESIDENT'S DAY, MEMORIAL DAY,
INDEPENDENCE DAY, LABOR DAY, COLUMBUS DAY,
VETERAN'S DAY, THANKSGIVING DAY, FRIDAY AFTER
THANKSGIVING, AND CHRISTMAS DAY.  B. PAID VACATION:
AN EMPLOYEE WHO HAS WORKED LESS THAN 5 YEARS SHALL
RECIEVE VACATION PAY CREDIT ON THE BASIS OF 4% OF
HIS HOURLY RATE FOR ALL HOURS WORKED; AN EMPLOYEE
WHO HAS WORKED 5 TO 15 YEARS SHALL RECEIVE VACATION
PAY CREDIT ON THE BASIS OF 6% OF HIS HOURLY RATE
FOR ALL HOURS WORKED; AN EMPLOYEE WHO HAS WORKED 15
OR MORE YEARS SHALL RECEIVE VACATION PAY CREDIT ON
THE BASIS OF 8% OF HIS HOURLY RATE FOR ALL HOURS
WORKED..............................................$ 75.14                  47.45
----------------------------------------------------------------
''')
    assert len(rows) == 1
    assert rows[0].job['classification'] == 'ELEVATOR MECHANIC (ELEVATOR CONSTRUCTOR)'
    assert rows[0].wage['fringe']['vacation'] == [tier(0, 60, percentage='0.04'), tier(60, 180, percentage='0.06'),
                                                  tier(180, percentage='0.08')]
    assert 'ON THE BASIS OF 4%' in rows[0].notes


@pytest.mark.parametrize('footnote, tiers', [
    # NJ20260042.4: the source says nothing of the years from 10 to 15
    ("(PAID VACATION: A WORKER WHO HAS WORKED LESS THAN 5 YEARS: 4% OF HIS OR HER HOURLY RATE FOR ALL HOURS WORKED. A "
     "WORKER WHO HAS WORKED 5 TO 10 YEARS: 6% OF HIS OR HER HOURLY RATE FOR ALL HOURS WORKED. A WORKER WHO HAS WORKED "
     "15 OR MORE YEARS: 8% OF HIS OR HER HOURLY RATE FOR ALL HOURS WORKED.)",
     [tier(0, 60, percentage='0.04'), tier(60, 120, percentage='0.06'), tier(180, percentage='0.08')]),
    # NV20260002.6
    ('FOOTNOTE: A: PAID VACATION: EMPLOYER CONTRIBUTES 8% OF REGULAR HOURLY RATE AS VACATION PAY CREDIT FOR EMPLOYEES '
     'WITH MORE THAN 5 YEARS OF SERVICE, AND 6% FOR 0 MONTHS TO 5 YEARS OF SERVICE.',
     [tier(0, 60, percentage='0.06'), tier(60, percentage='0.08')]),
    # OH20260102.4
    ("FOOTNOTES; B. 1 WEEK'S PAID VACATION FOR 1 YEAR'S SERVICE; 2 WEEKS' PAID VACATION FOR 2 OR MORE YEARS' SERVICE",
     [tier(12, 24, weeks=1), tier(24, weeks=2)]),
    # MA20260015.2: part of a day a month from 4 months to 1 year has no tier
    ("FOOTNOTES: B. PAID VACATION: EMPLOYEES WITH 4 MONTHS TO 1 YEAR OF SERVICE RECEIVE 1/2 DAY'S PAY PER MONTH; 1 "
     'WEEK VACATION FOR 1 - 5 YEARS OF SERVICE; 2 WEEKS VACATION FOR 5 - 10 YEARS OF SERVICE; AND 3 WEEKS VACATION FOR '
     'MORE THAN 10 YEARS OF SERVICE', [tier(12, 60, weeks=1), tier(60, 120, weeks=2), tier(120, weeks=3)]),
    # NY20260002.5
    ('FOOTNOTES: A. ONE WEEK VACATION AFTER 1 YEAR; 2 WEEKS VACATION AFTER 5 YEARS',
     [tier(12, 60, weeks=1), tier(60, weeks=2)]),
    # MN20260026.4: '1 TO 4 YEARS' lasts until the 5 years the next range starts at
    ("FOOTNOTE: 1 TO 4 YEARS' SERVICE - 1 WEEK'S PAID VACATION; 5 TO 11 YEARS SERVICE - 2 WEEKS PAID VACATION; 11 OR "
     'MORE YEARS SERVICE - 3 WEEKS PAID VACATION', [tier(12, 60, weeks=1), tier(60, 132, weeks=2), tier(132, weeks=3)]),
    # KS20260006.4
    ('A. PAID VACATION: EMPLOYED FOR 1 YEAR BUT LESS THAN 2 YEARS SHALL RECEIVE 1 WEEK VACATION WITH PAY; 2 YEARS OR '
     'MORE SHALL RECEIVE 2 WEEKS VACATION WITH PAY; 10 YEARS OF MORE SHALL RECEIVE 3 WEEKS OF VACATION WITH PAY',
     [tier(12, 24, weeks=1), tier(24, 120, weeks=2), tier(120, weeks=3)]),
    # DC20260001.9
    ("(VACATION: EMPLOYEES WILL RECEIVE ONE (1) WEEK'S PAID VACATION AFTER ONE (1) YEAR OF SERVICE.)",
     [tier(12, weeks=1)]),
    # NJ20260045.4
    ('(VACATION PAY CREDIT: A WORKER WITH 6 MONTHS BUT LESS THAN 5 YEARS OF SERVICE RECEIVES TWO WEEKS VACATION; A '
     'WORKER WITH 5 YEARS OR MORE OF SERVICE RECEIVES THREE WEEKS VACATION.)',
     [tier(6, 60, weeks=2), tier(60, weeks=3)]),
    # MN20260026.4
    ('FOOTNOTES: A. 1 YEAR SERVICE - 5 DAYS PAID VACATION; 2 YEARS SERVICE - 10 DAYS PAID VACATION; 5 YEARS SERVICE - '
     '12 DAYS PAID VACATION', [tier(12, 24, days=5), tier(24, 60, days=10), tier(60, days=12)]),
    # CA20260023.1: paid on top of the listed fringe, which the legacy modification prints as '2.00 + b'
    ('b. Employer contributes $ .80 per hour to vacation fund for the first year of employment; 1 year but less than 5 '
     'years, 1.13 per hour to vacation fund; 5 years but less than 10 years, 1.48 per hour to vacation fund; over 10 '
     'years 1.83 per hour to vacation fund',
     [tier(0, 12, fixed='0.80'), tier(12, 60, fixed='1.13'), tier(60, 120, fixed='1.48'), tier(120, fixed='1.83')]),
])
def test_vacation_by_length_of_service(footnote, tiers):
    assert get_vacation_tiers(footnote) == tiers


@pytest.mark.parametrize('footnote', [
    # IL20260065.4
    '900 STRAIGHT TIME HOURS OR MORE IN 1 CALENDAR YEAR FOR THE SAME EMPLOYER SHALL RECEIVE 1 WEEK PAID VACATION; 3 '
    'YEARS - 2 WEEKS PAID VACATION; 10 YEARS - 3 WEEKS PAID VACATION; 20 YEARS - 4 WEEKS PAID VACATION',
    # RI20260001.3
    'B. EMPLOYEE WHO HAS BEEN ON THE PAYROLL FOR 1 YEAR OR MORE BUT LESS THAN 5 YEARS AND HAS WORKED 150 DAYS DURING '
    "THE LAST YEAR OF EMPLOYMENT SHALL RECEIVE 1 WEEK'S PAID VACATION; 5 TO 10 YEARS - 2 WEEKS' PAID VACATION; 10 OR "
    "MORE YEARS - 3 WEEK'S PAID VACATION.",
    # NY20260025.5, shortened
    'PAID VACATION: 4 WEEKS PAID VACATION AFTER 20 YEARS OF SERVICE AND 30 DAYS OF EMPLOYMENT IN CURRENT CONTRACT YEAR',
    # NJ20260058.4
    'VACATION PAY CREDIT: WORKERS WORKING OR RECEIVING PAY FOR 80 DAYS WITHIN A YEAR RECEIVE ONE WEEK PAID VACATION '
    '(48 HOURS); 15 YEARS SENIORITY AND 145 DAYS RECEIVE 4 WEEKS PAID VACATION (160 HOURS)',
    # KS20260006.4
    'A. PAID VACATION: AN EMPLOYEE WHO HAS WORKED 1300 HRS. OR MORE FOR AN EMPLOYER DURING THE LAST FULL YEAR SHALL '
    'RECEIVE 1 WEEK VACATION WITH PAY FOR THAT YEAR',
    # VI20260001.0
    'b. 6-2/3 (six and two-thirds) hours vacation pay per month when a minimum of 120 hours is worked in the month. '
    'e. 40 hours paid vacation after 2 years with employer.',
])
def test_vacation_that_also_depends_on_time_worked_stays_in_the_notes(footnote):
    assert get_vacation_tiers(footnote) is None


# Rate lines


def test_rates_stated_per_day_have_a_daily_unit():
    # CA20260015.6
    rows = parse_rows('CA', 'Alpine', '''
 CARP0213-002 07/01/2025
                                                     Rates                  Fringes
DIVER: (1) WET  AMOUNTS IN ""RATES' COLUMN ARE PER 
DAY.................................................$ 901.92                  26.18
DIVER: (4) ASSISTANT TENDER  AMOUNTS IN ""RATES' 
COLUMN ARE PER DAY..................................$ 418.96                  26.18
----------------------------------------------------------------
''')
    assert [row.wage for row in rows] == [{'rate': '901.92', 'unit': 'day', 'fringe': {'fixed': '26.18'}},
                                          {'rate': '418.96', 'unit': 'day', 'fringe': {'fixed': '26.18'}}]


def test_parenthetical_after_a_county_is_the_part_of_it_the_row_covers():
    # CA20260007.4
    rows = parse_rows('CA', 'Alpine, Amador and Calaveras', '''
 PLUM0442-003 01/01/2026
                                                     Rates                  Fringes
PLUMBER   AMADOR (SOUTH OF SAN JOAQUIN RIVER) AND 
ALPINE COUNTIES.....................................$ 58.45                  38.74
----------------------------------------------------------------
''')
    assert rows[0].counties == {'Alpine', 'Amador'}
    assert rows[0].areas == {'Amador': 'SOUTH OF SAN JOAQUIN RIVER'}


def test_parenthetical_naming_what_a_county_includes_is_not_an_area():
    # IA20260003.1
    rows = parse_rows('IA', 'Dubuque and Johnson', '''
 SUIA2002-004 12/01/2005
                                                     Rates                  Fringes
POWER EQUIPMENT OPERATOR: (WATER) CLASS A- Trenching 
Machine (Cleveland 80 or similar capacity).    
(DUBUQUE COUNTY (INCLUDING CITY OF DUBUQUE) AND 
JOHNSON COUNTY).....................................$ 35.73                  14.55
----------------------------------------------------------------
''')
    assert rows[0].counties == {'Dubuque', 'Johnson'}
    assert rows[0].areas is None


def test_detail_in_square_brackets_is_an_area():
    # AZ20260007.3, where SAM.gov cut the row off in Pinal
    rows = parse_rows('AZ', 'Apache, Gila and Navajo', '''
 ELEC0518-001 08/01/2025
                                                     Rates                  Fringes
ELECTRICIAN (APACHE COUNTY [SOUTH OF HIGHWAY 66]; 
ALL OF GILA COUNTY; NAVAJO COUNTY [SOUTH AND EAST 
OF BOUNDARY BEGINNING AT A POINT WHERE CLEAR CREEK 
CROSSES THE COCONINO-NAVAJO COUNTY LINE, EXTENDING 
NORTHEASTERLY ALONG CLEAR CREEK AND NORTHEASTERLY 
TO COTTONWOOD WASH, ALONG COTTONWOOD WASH NORTH 
EASTERLY TO WHERE IT INTERSECTS THE NAVAJO INDIAN 
RESERVATION, THEN EAST ALONG THE NAVAJO INDIAN 
RESERVATION BOUNDARY LINE TO A POINT WHERE IT 
INTERSECTS THE NAVAJO-APACHE COUNTY LINE]; AND 
PINAL COU...........................................$ 36.50                  14.84
----------------------------------------------------------------
''')
    assert rows[0].counties == {'Apache', 'Gila', 'Navajo'}
    assert rows[0].areas['Apache'] == 'SOUTH OF HIGHWAY 66'
    assert rows[0].areas['Navajo'].startswith('SOUTH AND EAST OF BOUNDARY BEGINNING AT A POINT WHERE CLEAR CREEK')
    assert rows[0].areas['Navajo'].endswith('INTERSECTS THE NAVAJO-APACHE COUNTY LINE')
    assert 'Gila' not in rows[0].areas


def test_construction_types_given_county_by_county_leave_the_row_every_type():
    # NY20260004.2: Broome's boilermakers do building work too, which one set of types for the row can't say
    document = flat_document('NY', 'Broome and Chenango', '''
 BOIL0197-004 01/01/2025
                                                     Rates                  Fringes
BOILERMAKER    BROOME (BUILDING, HEAVY, AND 
HIGHWAY) AND CHENANGO (HEAVY AND HIGHWAY)...........$ 43.34                  27.66
----------------------------------------------------------------
''').replace('Construction Types: Building', 'Construction Types: Building, Heavy and Highway')
    rows = get_job_wages('NY', unquote_document(document))
    assert rows[0].construction_types is None


def test_county_limit_on_the_last_item_of_a_job_list_is_not_scope_or_an_area():
    # NJ20260002.2: only the asphalt screedperson is limited to Middlesex north of the Raritan, not the whole group
    rows = parse_rows('NJ', 'Bergen, Essex, Hudson, Hunterdon, Middlesex, Morris, Passaic, Somerset, Sussex, Union and '
                            'Warren', '''
 LABO0172-005 03/01/2025
                                                     Rates                  Fringes
LABORERS: GROUP 3 FINISHER; RAMMER; SETTER OF BRICK 
OR STONE PAVERS; HARDSCAPING; GUNITE NOZZLE PERSON; 
STONECUTTER; FORM SETTER; MANHOLE; CATCH BASIN AND 
INLET BUILDER; ASPHALT SCREEDPERSON (ONLY IN 
BERGEN, ESSEX, HUDSON AND HUNTERDON COUNTIES; 
MIDDLESEX COUNTY (NORTH OF THE RARITAN RIVER); 
MORRIS, PASSAIC, SOMERSET, SUSSEX, UNION AND WARREN 
COUNTIES)  HAZARDOUS WASTE REMOVAL WORK:  WORK ON  
A STATE OR FEDERALLY DESIGNATED HAZARDOUS WASTE 
SITE, WHERE THE WORKER IS REQUIRED TO WEAR LEVEL A, 
B OR C PERSONAL PROTECTION: $3.00 PER HOUR 
ADDITIONAL.  WORK ON A STATE OR FEDERALLY 
DESIGNATED HAZARDOUS WASTE SITE, WHERE THE WORKER 
IS NOT REQUIRED TO WEAR LEVEL A, B, OR C PERSONAL 
PROTECTION: $1.00 PER HOUR ADDITIONAL.  PAID 
HOLIDAYS:  NEW YEAR'S DAY, PRESIDENT'S DAY, 
MEMORIAL DAY, INDEPENDENCE DAY, LABOR DAY, 
PRESIDENTIAL ELECTION DAY, VETERAN'S DAY, 
THANKSGIVING DAY AND CHRISTMAS DAY; PROVIDED THAT 
THE WORKER WORKS THREE DAYS FOR THE SAME EMPLOYER 
WITHIN A PERIOD OF TEN WORKING DAYS CONSISTING OF 
FIVE WORKING DAYS BEFORE AND FIVE WORKING DAYS 
AFTER THE DAY UPON WHICH THE HOLIDAY FALLS OR IS 
OBSERVED............................................$ 51.90                  38.53
----------------------------------------------------------------
''')
    assert rows[0].counties is None and rows[0].areas is None


def test_detail_of_an_excluded_county_is_not_an_area():
    # MI20260001.3: the townships are what the row leaves out of Allegan
    rows = parse_rows('MI', 'Allegan, Barry, Berrien and Branch', '''
 PAIN0312-001 06/01/2018
                                                     Rates                  Fringes
PAINTER: BRUSH AND ROLLER (EXCLUDES: ALLEGAN COUNTY 
(TOWNSHIPS OF DORR, FILLMORE, HEATH, HOPKINS, 
LAKETOWN, LEIGHTON, MANLIUS, MONTEREY, OVERISEL, 
SALEM, SAUGATUCK AND WAYLAND);  INCLUDES: BARRY, 
BERRIEN, BRANCH, CALHOUN, CASS, HILLSDALE, 
KALAMAZOO, ST. JOSEPH, VAN BUREN)...................$ 23.74                  13.35
----------------------------------------------------------------
''')
    assert rows[0].areas is None

def test_detail_saying_all_of_a_county_is_not_an_area():
    # IL20260011.0 ELEC0364-003
    text = 'ELECTRICIAN (BOONE (All) & DEKALB (Remainder) COUNTIES)'
    counties = ['Boone', 'DeKalb']
    assert get_county_areas(text, counties, frozenset(counties)) == {'DeKalb': 'Remainder'}


def test_detail_naming_only_construction_types_is_not_an_area():
    # NY20260007.0, LABO0017 as the legacy parser builds its row text
    text = 'LABORER (ORANGE, ULSTER, AND SULLIVAN COUNTIES (HEAVY & HIGHWAY)) (GROUP 1)'
    counties = ['Orange', 'Sullivan', 'Ulster']
    assert get_county_areas(text, counties, frozenset(counties)) is None

def test_detail_after_a_plural_list_reaches_every_county_when_it_names_counties_only_as_landmarks():
    # OR20260001.5 ELEC0932-004: the line runs between corners of Coos and Lincoln, which aren't list items there
    line = 'AREA LYING WEST OF A LINE NORTH AND SOUTH FROM THE N.E. CORNER OF COOS COUNTY TO THE S.E. CORNER OF ' \
           'LINCOLN COUNTY'
    text = f'ELECTRICIAN (COOS, CURRY, LINCOLN, DOUGLAS AND LANE COUNTIES ({line}))'
    counties = ['Coos', 'Curry', 'Douglas', 'Harney', 'Lane', 'Lincoln']
    areas = get_county_areas(text, counties, frozenset(counties))
    assert areas == dict.fromkeys(['Coos', 'Curry', 'Douglas', 'Lane', 'Lincoln'], line)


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


def test_known_source_typos_are_corrected_and_noted():
    # IN20260003.3: a fringe of 1,315.00 on a $23.38 rate, 13.15 in the legacy modifications
    rows = parse_rows('IN', 'Gibson, Greene, Parke, Sullivan, Vermillion and Vigo', '''
 BRIN0005-001 09/21/2023
                                                     Rates                  Fringes
BRICKLAYER: TERRAZZO (TERRE HAUTE CLAY, GIBSON,  
REENE, PARKE, SULLIVAN, VERMILLION AND VIGO 
COUNTIES)...........................................$ 27.50                  15.20
BRICKLAYER: TERRAZZO FINISHER (TERRE HAUTE CLAY, 
GIBSON,  REENE, PARKE, SULLIVAN, VERMILLION AND 
VIGO COUNTIES)......................................$ 23.38                  1,315.00
BRICKLAYER: TILE, MARBLE, MOSAIC (TERRE HAUTE CLAY, 
GIBSON,  REENE, PARKE, SULLIVAN, VERMILLION AND 
VIGO COUNTIES)......................................$ 35.63                  17.23
''')
    assert rows[1].wage['fringe']['fixed'] == '13.15'
    assert rows[1].notes.endswith("Corrected source typo: fringe written '1,315.00' read as '13.15'.")
    assert rows[0].notes is None
    # MT20260068.1: a rate of 2,347.00 for group 1, 23.47 in modifications 0, 2 and 3
    rows = parse_rows('MT', 'Yellowstone', '''
 ENGI0400-008 05/01/2025
                                                     Rates                  Fringes
POWER EQUIPMENT OPERATOR:, ZONE 1: (7) CRANES, 150 
TONS TO INCLUDING 250 TONS (ADD $1.00 FOR EVERY 100 
TONS OVER 250 TONS); CRANE, STIFF-LEG OR DERRICK; 
HELICOPTER HOIST; CRANE, TOWER (ALL). ZONE 
DEFINITIONS FOR POWER EQUPMENT OPERATORS:  THE ZONE 
HOURLY RATES APPLICABLE TO EACH PROJECT SHALL BE 
DETERMINED BY MEASURING THE ROAD MILES OVER THE 
SHORTEST PRACTICAL MAINTAINED ROUTE FROM THE 
NEAREST COUNTY COURT HOUSE OF THE FOLLOWING LISTED 
TOWNS TO THE CENTER OF THE JOB:  BILLINGS, BOZEMAN, 
BUTTE, GREAT FALLS, HELENA, KALISPELL, MISSOULA  
ZONE 1:   0 TO 30 MILES - BASE PAY  ZONE 2:  30 TO 
60 MILES - BASE PAY + $3.50  ZONE 3:  OVER 60 MILES 
- BASE PAY + $5.50..................................$ 42.23                  16.20
POWER EQUIPMENT OPERATOR: ZONE 1: (6) CRANES 75 TO 
AND INCL. 149 TONS; CRANES, WHIRLEY (ALL). ZONE 
DEFINITIONS FOR POWER EQUPMENT OPERATORS:  THE ZONE 
HOURLY RATES APPLICABLE TO EACH PROJECT SHALL BE 
DETERMINED BY MEASURING THE ROAD MILES OVER THE 
SHORTEST PRACTICAL MAINTAINED ROUTE FROM THE 
NEAREST COUNTY COURT HOUSE OF THE FOLLOWING LISTED 
TOWNS TO THE CENTER OF THE JOB:  BILLINGS, BOZEMAN, 
BUTTE, GREAT FALLS, HELENA, KALISPELL, MISSOULA  
ZONE 1:   0 TO 30 MILES - BASE PAY  ZONE 2:  30 TO 
60 MILES - BASE PAY + $3.50  ZONE 3:  OVER 60 MILES 
- BASE PAY + $5.50..................................$ 41.15                  16.20
POWER EQUIPMENT OPERATOR: ZONE 1: (5) CRANES 45-74 
TONS. ZONE DEFINITIONS FOR POWER EQUPMENT 
OPERATORS:  THE ZONE HOURLY RATES APPLICABLE TO 
EACH PROJECT SHALL BE DETERMINED BY MEASURING THE 
ROAD MILES OVER THE SHORTEST PRACTICAL MAINTAINED 
ROUTE FROM THE NEAREST COUNTY COURT HOUSE OF THE 
FOLLOWING LISTED TOWNS TO THE CENTER OF THE JOB:  
BILLINGS, BOZEMAN, BUTTE, GREAT FALLS, HELENA, 
KALISPELL, MISSOULA  ZONE 1:   0 TO 30 MILES - BASE 
PAY  ZONE 2:  30 TO 60 MILES - BASE PAY + $3.50  
ZONE 3:  OVER 60 MILES - BASE PAY + $5.50...........$ 40.07                  16.20
POWER EQUIPMENT OPERATOR: ZONE 1: (4) CRANES 25-44 
TONS. ZONE DEFINITIONS FOR POWER EQUPMENT 
OPERATORS:  THE ZONE HOURLY RATES APPLICABLE TO 
EACH PROJECT SHALL BE DETERMINED BY MEASURING THE 
ROAD MILES OVER THE SHORTEST PRACTICAL MAINTAINED 
ROUTE FROM THE NEAREST COUNTY COURT HOUSE OF THE 
FOLLOWING LISTED TOWNS TO THE CENTER OF THE JOB:  
BILLINGS, BOZEMAN, BUTTE, GREAT FALLS, HELENA, 
KALISPELL, MISSOULA  ZONE 1:   0 TO 30 MILES - BASE 
PAY  ZONE 2:  30 TO 60 MILES - BASE PAY + $3.50  
ZONE 3:  OVER 60 MILES - BASE PAY + $5.50...........$ 38.98                  16.20
POWER EQUIPMENT OPERATOR: ZONE 1: (3) MECHANIC, 
SCRAPER. ZONE DEFINITIONS FOR POWER EQUPMENT 
OPERATORS:  THE ZONE HOURLY RATES APPLICABLE TO 
EACH PROJECT SHALL BE DETERMINED BY MEASURING THE 
ROAD MILES OVER THE SHORTEST PRACTICAL MAINTAINED 
ROUTE FROM THE NEAREST COUNTY COURT HOUSE OF THE 
FOLLOWING LISTED TOWNS TO THE CENTER OF THE JOB:  
BILLINGS, BOZEMAN, BUTTE, GREAT FALLS, HELENA, 
KALISPELL, MISSOULA  ZONE 1:   0 TO 30 MILES - BASE 
PAY  ZONE 2:  30 TO 60 MILES - BASE PAY + $3.50  
ZONE 3:  OVER 60 MILES - BASE PAY + $5.50...........$ 24.34                  10.40
POWER EQUIPMENT OPERATOR: ZONE 1: (2) BACKHOE, 
CRANE OILER, EXCAVATOR. ZONE DEFINITIONS FOR POWER 
EQUPMENT OPERATORS:  THE ZONE HOURLY RATES 
APPLICABLE TO EACH PROJECT SHALL BE DETERMINED BY 
MEASURING THE ROAD MILES OVER THE SHORTEST 
PRACTICAL MAINTAINED ROUTE FROM THE NEAREST COUNTY 
COURT HOUSE OF THE FOLLOWING LISTED TOWNS TO THE 
CENTER OF THE JOB:  BILLINGS, BOZEMAN, BUTTE, GREAT 
FALLS, HELENA, KALISPELL, MISSOULA  ZONE 1:   0 TO 
30 MILES - BASE PAY  ZONE 2:  30 TO 60 MILES - BASE 
PAY + $3.50  ZONE 3:  OVER 60 MILES - BASE PAY + 
$5.50...............................................$ 23.94                  10.40
POWER EQUIPMENT OPEARTOR: ZONE 1: (1) A-FRAME TRUCK 
CRANE, FORKLIFT, OILER (EXCEPT CRANE), FRONT END 
LOADER. ZONE DEFINITIONS FOR POWER EQUPMENT 
OPERATORS:  THE ZONE HOURLY RATES APPLICABLE TO 
EACH PROJECT SHALL BE DETERMINED BY MEASURING THE 
ROAD MILES OVER THE SHORTEST PRACTICAL MAINTAINED 
ROUTE FROM THE NEAREST COUNTY COURT HOUSE OF THE 
FOLLOWING LISTED TOWNS TO THE CENTER OF THE JOB:  
BILLINGS, BOZEMAN, BUTTE, GREAT FALLS, HELENA, 
KALISPELL, MISSOULA  ZONE 1:   0 TO 30 MILES - BASE 
PAY  ZONE 2:  30 TO 60 MILES - BASE PAY + $3.50  
ZONE 3:  OVER 60 MILES - BASE PAY + $5.50...........$ 2,347.00                  10.40
----------------------------------------------------------------
''')
    assert rows[-1].wage['rate'] == '23.47'
    assert "Corrected source typo: rate written '2,347.00' read as '23.47'." in rows[-1].notes


def test_a_fringe_with_a_misplaced_decimal_point_is_corrected_and_noted():
    # MO20260031.5: a fringe of 2,285.00 on a $41.60 rate, 22.85 in every other ROOF0002 block of 03/01/2026
    rows = parse_rows('MO', 'Pike', '''
 ROOF0002-014 03/01/2026
                                                     Rates                  Fringes
ROOFER (PIKE COUNTY)................................$ 41.60                  2,285.00
''')
    assert rows[0].wage['rate'] == '41.60'
    assert rows[0].wage['fringe']['fixed'] == '22.85'
    assert rows[0].notes.endswith("Corrected source typo: fringe written '2,285.00' read as '22.85'.")


def test_unscoped_bare_job_is_the_remainder_of_kinds_under_its_heading():
    # NY20260008.2
    rows = parse_rows('NY', 'Cattaraugus, Chautauqua and Erie', '''
 ROOF0074-001 06/01/2024
                                                     Rates                  Fringes
ROOFERS: SLATE & TILE (ERIE COUNTY).................$ 35.11                  26.03
ROOFERS: COMPOSITION (ERIE COUNTY)..................$ 34.96                  26.03
----------------------------------------------------------------

 ROOF0210-005 06/01/2010
                                                     Rates                  Fringes
ROOFER..............................................$ 23.65                  11.99
----------------------------------------------------------------
''')
    assert sorted(rows[2].counties) == ['Cattaraugus', 'Chautauqua']


def test_rows_naming_a_type_the_decision_lacks_drop_beside_rows_of_its_own_types():
    # IN20260006.2, a heavy and highway decision: the building row goes, since the block prices the decision's own
    # types; the row naming no type stays
    document = flat_document('IN', 'Jasper, Newton, Pulaski, Starke and White', '''
 PAIN0460-004 06/01/2025
                                                     Rates                  Fringes
PAINTERS: DRYWALL TAPING & FINISHING (JASPER, 
NEWTON, PULASKI, STARKE AND WHITE COUNTIES).........$ 41.80                  31.26
PAINTERS: BRUSH AND ROLLER (HEAVY AND HIGHWAY)   
(JASPER, NEWTON, PULASKI, STARKE AND WHITE 
COUNTIES)...........................................$ 41.00                  31.26
PAINTERS: BRUSH & ROLLER (BUILDING)   (JASPER, 
NEWTON, PULASKI, STARKE AND WHITE COUNTIES).........$ 41.00                  31.26
----------------------------------------------------------------
''').replace('Construction Types: Building', 'Construction Types: Heavy and Highway')
    rows = get_job_wages('IN', unquote_document(document))
    assert [row.job['classification'].split(' (JASPER')[0] for row in rows] == [
        'PAINTERS: DRYWALL TAPING & FINISHING', 'PAINTERS: BRUSH AND ROLLER (HEAVY AND HIGHWAY)']


def test_rows_naming_a_type_the_decision_lacks_stay_beside_rows_naming_none():
    # NY20260046.2, a heavy and highway decision: the block is all building, though the first row says so where no
    # pattern reads it, so every row stays
    document = flat_document('NY', 'Cayuga', '''
 ENGI0158-003 07/01/2025
                                                     Rates                  Fringes
POWER EQUIPMENT OPERATORS: GROUP A(1)  CRANE, 
HYDRAULIC CRANES, TOWER CRANE, LOCOMOTIVE CRANE, 
PILEDRIVER, CABLEWAY, DERRICKS, WHIRLIES, DRAGLINE, 
BOOM TRUCK (OVER 5 TONS)      BUILDING    HAZARDOUS 
WORK - ANYTIME OPERATING ENGINEERS ARE INVOLVED 
WITH LEVEL C OR ABOVE, $2.50 PER HOUR OVER REGULAR 
RATE.  ..............................................$ 55.42                  33.20
POWER EQUIPMENT OPERATORS (BUILDING): GROUP B 
BACKHOE.............................................$ 53.91                  33.20
----------------------------------------------------------------
''').replace('Construction Types: Building', 'Construction Types: Heavy and Highway')
    assert [row.wage['rate'] for row in get_job_wages('NY', unquote_document(document))] == ['55.42', '53.91']


NY_PAINTERS_BY_SURVEY = '''
 PAIN0004-001 05/01/2019
                                                     Rates                  Fringes
PAINTERS: CATTARAUGUS, CHAUTAUQUA & ERIE COUNTIES...$ 38.50                  28.40
----------------------------------------------------------------

 PAIN0004-001 05/01/2025
                                                     Rates                  Fringes
PAINTERS:, BUILDING CONSTRUCTION: BRUSH AND ROLLER 
(ERIE COUNTY).......................................$ 33.00                  28.21
PAINTERS:, BUILDING CONSTRUCTION: DRYWALL/TAPING 
(ERIE COUNTY).......................................$ 34.00                  28.51
----------------------------------------------------------------
'''


def test_rows_naming_a_type_the_decision_lacks_drop_beside_the_job_for_their_county_naming_none():
    # NY20260008.3, a heavy and highway decision: the painters' row names no type, but it prices the job the building
    # rows are kinds of, in their county too, so it is the decision's own rate and the building rows go
    document = flat_document('NY', 'Cattaraugus, Chautauqua and Erie', NY_PAINTERS_BY_SURVEY).replace(
        'Construction Types: Building', 'Construction Types: Heavy and Highway')
    assert [row.wage['rate'] for row in get_job_wages('NY', unquote_document(document))] == ['38.50']


def test_rows_naming_a_type_the_decision_lacks_stay_beside_the_job_for_other_counties():
    # NY20260008.3 with the painters' row cut down to counties the building rows don't cover: Erie County's painters
    # would be left with no rate, so the building rows stay
    document = flat_document('NY', 'Cattaraugus, Chautauqua and Erie', NY_PAINTERS_BY_SURVEY.replace(
        'PAINTERS: CATTARAUGUS, CHAUTAUQUA & ERIE COUNTIES...', 'PAINTERS: CATTARAUGUS & CHAUTAUQUA COUNTIES.......'))
    document = document.replace('Construction Types: Building', 'Construction Types: Heavy and Highway')
    assert [row.wage['rate'] for row in get_job_wages('NY', unquote_document(document))] == ['38.50', '33.00', '34.00']


# Area premiums


def test_area_premium_lists():
    # CA20260018.10: Area 1 and Area 2 lists with parts in parentheses. Piledrivers carry no premium sentence.
    rows = parse_rows('CA', 'Alameda, Calaveras and Monterey', '''
 ENGI0003-001 06/29/2026
                                                     Rates                  Fringes
OPERATOR:  POWER EQUIPMENT- CRANES AND ATTACHMENTS
- AREA 1: GROUP 1 (CRANES)- CLAMSHELL AND DRAGLINE
OVER 7 CU. YDS.; CRANE, OVER 100 TONS; DERRICK,
OVER 100 TONS; DERRICK BARGE PEDESTAL-MOUNTED, OVER
100 TONS; SELF-PROPELLED BOOM-TYPE LIFTING DEVICE,
OVER 100 TONS. (AREA 1: LISTED WAGE RATES. AREA 2:
RECEIVES AN ADDITIONAL $2.00 PER HOUR ABOVE AREA 1
RATES.) (AREA 1: ALAMEDA, CALAVERAS (EXCEPT EASTERN
PART), CONTRA COSTA, FRESNO (EXCEPT EASTERN PART),
KINGS, MADERA (EXCEPT EASTERN PART), MARIPOSA
(EXCEPT EASTERN PART), MERCED, MONTEREY (EXCEPT
SOUTHWESTERN PART), SAN BENITO, SAN FANCISCO, SAN
JOAQUIN, SAN MATEO, SANTA CLARA, SANTA CRUZ,
STANISLAUS, TUOLUMNE (EXCEPT EASTERN PART)
COUNTIES. AREA 2: CALAVERAS (EASTERN PART), FRESNO
(EASTERN PART), MADERA (EASTERN PART), MARIPOSA
(EASTERN PART), MONTEREY (SOUTHWESTERN PART),
TUOLUMNE (EASTERN PART) COUNTIES)...................$ 72.00                  34.12
OPERATOR:  POWER EQUIPMENT, PILEDRIVING: GROUP 1
(LIFTING DEVICES)- DERRICK BARGE PEDESTAL MOUNTED
OVER 100 TONS; CLAMSHELL OVER 7 CU. YDS.;
SELF-PROPELLED BOOM-TYHPE LIFTING DEVICE OVER 100
TONS; TRUCK CRANE OR CRAWLER, LAND OR BARGE MOUNTED
OVER 100 TONS.......................................$ 56.05                  32.74
----------------------------------------------------------------
''')
    printed, area_2, piledriver = rows
    assert printed.wage['rate'] == '72.00'
    assert printed.counties == {'Alameda', 'Calaveras', 'Monterey'}
    assert printed.areas == {'Calaveras': 'EXCEPT EASTERN PART', 'Monterey': 'EXCEPT SOUTHWESTERN PART'}
    assert area_2.wage['rate'] == '74.00'
    assert area_2.job['classification'].startswith('OPERATOR: POWER EQUIPMENT- CRANES AND ATTACHMENTS - AREA 2:')
    assert area_2.counties == {'Calaveras', 'Monterey'}
    assert area_2.areas == {'Calaveras': 'EASTERN PART', 'Monterey': 'SOUTHWESTERN PART'}
    assert piledriver.wage['rate'] == '56.05'
    assert 'AREA 2' not in piledriver.job['classification']


def test_area_premium_inline_parts():
    # CA20260007.7: each split county gives its parts inline, Lassen with no 'AREA 1'; the border counties named
    # inside a part aren't counties of the list. Modoc is named in neither area, so it gets both rates.
    rows = parse_rows('CA', 'Lassen, Modoc, Shasta, Tehama, Trinity and Yuba', '''
 ENGI0003-038 06/29/2026
                                                     Rates                  Fringes
OPERATOR:  POWER EQUIPMENT, AREA 1: GROUP 1 -
OPERATOR OF HELICOPTER (WHEN USED IN ERECTION
WORK); HYDRAULIC EXCAVATOR, 7 CU. YDS. AND OVER;
POWER SHOVELS, OVER 7 CU. YDS. (FOOTNOTE: WORK
SUSPENDED BY ROPES OR CABLES, OR WORK ON A YO-YO
CAT: $0.60 PER HOUR ADDITIONAL.) (AREA 1 WAGE RATES
AS PUBLISHED. AREA 2 RECEIVES AN ADDITIONAL $2.00
PER HOUR ABOVE AREA 1 RATES) (AREA DEFINITIONS:
AREA 1 - AMADOR, BUTTE, MARIN, NAPA, SACRAMENTO,
SOLANO, SUTTER, YOLO, YUBA. THE REMAINING COUNTIES
ARE SPLIT BETWEEN AREA 1 AND AREA 2: ALPINE - AREA
1, NORTHERNMOST PART; AREA 2, REMAINDER. COLUSA -
AREA 1, EASTERN PART; AREA 2, REMAINDER. EL DORADO
- AREA 1, NORTH CENTRAL PART; AREA 2, REMAINDER.
GLENN - AREA 1, EASTERN PART; AREA 2, REMAINDER.
LASSEN - WESTERN PART ALONG THE SOURTHERN PORTION
OF THE BORDER WITH SHASTA COUNTY; AREA 2,
REMAINDER. NEVADA - AREA 1, ALL BUT THE NORTHERN
PORTION ALONG HTE BORDER OF SIEERA COUNTY; AREA 2,
REMAINDER. PLACER - AREA 1, ALL BUT THE CENTRAL
PORTION; AREA 2, REMAINDER. PLUMAS - AREA 1,
WESTERN PORTION; AREA 2, REMAINDER. SHASTA - AREA
1, ALL BUT THE NORTHESTERN CORNER; AREA 2,
REMAINDER. SIERRA - AREA 1, WESTERN PART; AREA 2,
REMAINDER. SISKIYOU - AREA 1, CENTRAL PART; AREA 2,
REMAINDER. SONOMA - AREA 1, ALL BUT THE
NORTHWESTERN CORNER; AREA 2, REMAINDER. TEHAMA -
AREA 1, ALL BUT THE WESTERN BORDER WITH MENDOCINO
AND TRINITY COUNTIES; AREA 2, REMAINDER. TRINITY -
AREA 1, EAST CENTRAL PART AND THE NORTHESTERN
BORDER WITH SHASTA COUNTY; AREA 2, REMAINDER.)......$ 70.37                  34.12
----------------------------------------------------------------
''')
    printed, area_2 = rows
    assert printed.wage['rate'] == '70.37'
    assert printed.counties == {'Lassen', 'Modoc', 'Shasta', 'Tehama', 'Trinity', 'Yuba'}
    assert printed.areas == {
        'Lassen': 'WESTERN PART ALONG THE SOURTHERN PORTION OF THE BORDER WITH SHASTA COUNTY',
        'Shasta': 'ALL BUT THE NORTHESTERN CORNER',
        'Tehama': 'ALL BUT THE WESTERN BORDER WITH MENDOCINO AND TRINITY COUNTIES',
        'Trinity': 'EAST CENTRAL PART AND THE NORTHESTERN BORDER WITH SHASTA COUNTY'}
    assert area_2.wage['rate'] == '72.37'
    assert area_2.job['classification'].startswith('OPERATOR: POWER EQUIPMENT, AREA 2: GROUP 1 - OPERATOR OF')
    assert area_2.counties == {'Lassen', 'Modoc', 'Shasta', 'Tehama', 'Trinity'}
    assert area_2.areas == {'Lassen': 'REMAINDER', 'Shasta': 'REMAINDER', 'Tehama': 'REMAINDER',
                            'Trinity': 'REMAINDER'}


def test_area_premium_cut_off_part():
    # CA20260019.8: the premium sentence and descriptions in the footnotes, and El Dorado's Area 2 part cut off.
    # Sutter is named in neither area.
    rows = parse_rows('CA', 'El Dorado, Napa and Sutter', '''
 ENGI0003-009 06/30/2025
                                                     Rates                  Fringes
OPERATOR:  POWER EQUIPMENT, AREA 1:: GROUP 8-A:
Elevator operator; Skidsteer loader-Bobcat 743
series or smaller, and similar (without
attachments); Mini excavator under 25 H.P.
(backhoe-trencher); Tub grinder wood chipper (EL
DORADO, MONTEREY, NAPA,  PLACER, SACRAMENTO, SAN
BENITO, SANTA CRUZ, SONOMA, SUTTER,  YOLO AND YUBA
COUNTIES   FOOTNOTE: Work suspended by ropes or
cables, or work on a Yo-Yo Cat: $.60 per hour
additional.  ""AREA 1"" WAGE RATES ARE LISTED  ""AREA
2"" RECEIVES AN ADDITIONAL $2.00 PER HOUR ABOVE AREA
1 RATES.  (SEE AREA DESCRIPTIONS BELOW) AREA 1:
ALAMEDA, CONTRA COSTA, MARIN,  NAPA, SACRAMENTO,
SAN BENITO, SAN FRANCISCO, SANTA CLARA, SANTA CRUZ,
SOLANO, YOLO, AND YUBA COUNTIES THE REMAINING
COUNTIES ARE SPLIT BETWEEN AREA 1 AND AREA 2 AS
NOTED
ELDORADO
Area 1: North Central
Area 2:
MONTEREY COUNTY
Area 1: Remainder
Area 2: Southwestern
PLACER
Area 1: All but the Central
Area 2:
SONOMA
Area 1: All but the Northwestern
Area 2: Reaminder...................................$ 54.69                  34.69
----------------------------------------------------------------
''')
    printed, area_2 = rows
    assert printed.wage['rate'] == '54.69'
    assert printed.counties == {'El Dorado', 'Napa', 'Sutter'}
    assert printed.areas == {'El Dorado': 'North Central'}
    assert area_2.wage['rate'] == '56.69'
    assert area_2.job['classification'].startswith('OPERATOR: POWER EQUIPMENT, AREA 2:: GROUP 8-A')
    assert area_2.counties == {'El Dorado', 'Sutter'}
    assert area_2.areas == {'El Dorado': 'Area 2 portion'}


# Zone pay


def zone_rows(rows):
    return {(row.wage['rate'], row.job['classification']): (row.counties, row.areas) for row in rows}


def test_zone_premiums_by_county():
    # AZ20260029.2: zones measured from central Phoenix. Greenlee lies wholly in zone D; La Paz reaches zones B
    # to D, each its own record with the zone as its area.
    rows = parse_rows('AZ', 'Greenlee and La Paz', '''
 BRAZ0003-009 07/01/2024
                                                     Rates                  Fringes
BRICKLAYER    ZONE PAY:   (RADIUS MILES FROM THE 
INTERSECTION OF CENTRAL AVE. AND WASHINGTON ST., 
PHOENIX, AZ)   ZONE A: 0-60 MILES- BASE RATE  ZONE 
B: 61-75 MILES- BASE RATE PLUS $2.00 PER HOUR  ZONE 
C: 75-100 MILES- BASE RATE PLUS $3.00 PER HOUR  
ZONE D: 101-200 MILES- BASE RATE PLUS $3.50 PER 
HOUR  ZONE E: OVER 200 MILES- BASE RATE PLUS $6.50 
PER HOUR............................................$ 32.29                  9.97
----------------------------------------------------------------
''')
    assert zone_rows(rows) == {
        ('34.29', 'BRICKLAYER (ZONE B)'): (
            {'La Paz'}, {'La Paz': 'ZONE B: 61-75 MILES- BASE RATE PLUS $2.00 PER HOUR'}),
        ('35.29', 'BRICKLAYER (ZONE C)'): (
            {'La Paz'}, {'La Paz': 'ZONE C: 75-100 MILES- BASE RATE PLUS $3.00 PER HOUR'}),
        ('35.79', 'BRICKLAYER (ZONE D)'): ({'Greenlee', 'La Paz'},
                                           {'La Paz': 'ZONE D: 101-200 MILES- BASE RATE PLUS $3.50 PER HOUR'})}


def test_zone_premiums_from_listed_base_points():
    # WA20260034.3: the premiums and the ranges given apart, measured from the nearest of a list of cities. The
    # copies name their zone in place of the row's ZONE 1. San Juan County is 14 to 35 miles from the nearest.
    rows = parse_rows('WA', 'King and San Juan', '''
 LABO0252-008 06/01/2026
                                                     Rates                  Fringes
LABORER: ZONE 1: GROUP 3 GENERAL OR COMMON LABORER  
                    ZONE DIFFERENTIAL (ADD TO ZONE 
1 RATES):  ZONE 2 - $1.00  ZONE 3 - $1.30  BASE 
POINTS: BELLINGHAM, MT. VERNON, EVERETT, SEATTLE, 
KENT, TACOMA, OLYMPIA, CENTRALIA, ABERDEEN, 
SHELTON, PT. TOWNSEND, PT. ANGELES, AND BREMERTON   
 ZONE 1 - PROJECTS WITHIN 25 RADIUS MILES OF THE 
RESPECTIVE CITY HALL   ZONE 2 - MORE THAN 25 BUT 
LESS THAN 45 RADIUS MILES FROM THE RESPECTIVE CITY 
HALL   ZONE 3 - MORE THAN 45 RADIUS MILES FROM THE 
RESPECTIVE CITY HALL................................$ 52.92                  16.70
----------------------------------------------------------------
''')
    zone_1 = 'ZONE 1 - PROJECTS WITHIN 25 RADIUS MILES OF THE RESPECTIVE CITY HALL'
    zone_2 = 'ZONE 2 - MORE THAN 25 BUT LESS THAN 45 RADIUS MILES FROM THE RESPECTIVE CITY HALL'
    zone_3 = 'ZONE 3 - MORE THAN 45 RADIUS MILES FROM THE RESPECTIVE CITY HALL'
    assert zone_rows(rows) == {
        ('52.92', 'LABORER: ZONE 1: GROUP 3 GENERAL OR COMMON LABORER'): (
            {'King', 'San Juan'}, {'King': zone_1, 'San Juan': zone_1}),
        ('53.92', 'LABORER: ZONE 2: GROUP 3 GENERAL OR COMMON LABORER'): (
            {'King', 'San Juan'}, {'King': zone_2, 'San Juan': zone_2}),
        ('54.22', 'LABORER: ZONE 3: GROUP 3 GENERAL OR COMMON LABORER'): ({'King'}, {'King': zone_3})}


def test_zone_definition_ends_before_the_heading_after_it():
    # WA20260001.2's LABO0348-003 prints its zone differential after the last zone's definition, and a legacy
    # laborer row's notes go on to its group list, neither of which is part of the zone
    assert [band.text for band in read_zones(
        'ZONE 3 - MORE THAN 45 RADIUS MILES FROM THE RESPECTIVE CITY HALL     ZONE DIFFERENTIAL (ADD TO ZONE 1 '
        'RATES):  ZONE 2 - $1.00  ZONE 3 - $1.30')[1].values() if band.text] == [
        'ZONE 3 - MORE THAN 45 RADIUS MILES FROM THE RESPECTIVE CITY HALL']
    assert [band.text for band in read_zones(
        'ZONE 1 - Projects within 25 radius miles of the respective city hall ZONE 3 - More than 45 radius miles '
        'from the respective city hall LABORERS CLASSIFICATIONS GROUP 3: General or Common Laborer')[1].values()] == [
        'ZONE 1 - Projects within 25 radius miles of the respective city hall',
        'ZONE 3 - More than 45 radius miles from the respective city hall']


def test_a_list_of_base_points_without_exact_distances_is_flagged():
    # WA20260034.3's list, and the same one with a city dropped, as a later modification might print it
    block = '''
 LABO0252-008 06/01/2026
                                                     Rates                  Fringes
LABORER: ZONE 1: GROUP 3 GENERAL OR COMMON LABORER  
                    ZONE DIFFERENTIAL (ADD TO ZONE 
1 RATES):  ZONE 2 - $1.00  ZONE 3 - $1.30  BASE 
POINTS: BELLINGHAM, MT. VERNON, EVERETT, SEATTLE, 
KENT, TACOMA, OLYMPIA, CENTRALIA, ABERDEEN, 
SHELTON, PT. TOWNSEND, PT. ANGELES, AND BREMERTON   
 ZONE 1 - PROJECTS WITHIN 25 RADIUS MILES OF THE 
RESPECTIVE CITY HALL   ZONE 2 - MORE THAN 25 BUT 
LESS THAN 45 RADIUS MILES FROM THE RESPECTIVE CITY 
HALL   ZONE 3 - MORE THAN 45 RADIUS MILES FROM THE 
RESPECTIVE CITY HALL................................$ 52.92                  16.70
----------------------------------------------------------------
'''

    def get_zone_flags(block):
        document = flat_document('WA', 'King and San Juan', block)
        records = serialize_wage_determinations(create_wage_determinations('WA20260001', 1, True, document))
        return [flag for flag in check_document('WA', document, records) if flag['check'] == 'zone-base-points']

    assert get_zone_flags(block) == []
    assert get_zone_flags(block.replace('KENT, ', '')) == [{'check': 'zone-base-points', 'point_lists': [
        ['ABERDEEN WA', 'BELLINGHAM WA', 'BREMERTON WA', 'CENTRALIA WA', 'EVERETT WA', 'MOUNT VERNON WA', 'OLYMPIA WA',
         'PORT ANGELES WA', 'PORT TOWNSEND WA', 'SEATTLE WA', 'SHELTON WA', 'TACOMA WA']]}]


def test_farthest_zone_is_the_one_some_spot_reaches():
    # OR20260001.6's truck driver base points. Each of them is more than 49 miles from some part of Coos County,
    # but no spot in the county is 36 miles from the nearest one, so it doesn't reach the zone past 40 miles.
    points = find_base_points('ALBANY, ASTORIA, BAKER, BEND, BINGEN, BROOKINGS, BURNS, COOS BAY, '
                                             'CORVALLIS, EUGENE, GOLDENDALE, GRANTS PASS, HERMISTON, HOOD RIVER, '
                                             'KLAMATH FALLS, LAGRANDE, LAKEVIEW, LONGVIEW, MADRAS, MEDFORD, '
                                             'MCMINNVILLE, NEWPORT, OREGON CITY, ONTARIO, PENDLETON, PORTLAND, '
                                             'PORT ORFORD, REEDSPORT, ROSEBURG, SALEM, THE DALLES, TILLAMOOK, '
                                             'VANCOUVER')
    nearest, farthest = get_zone_distances('OR', 'Coos', points)
    assert nearest == 0
    assert farthest < 36
    assert 49 < min(get_zone_distances('OR', 'Coos', {point})[1] for point in points)


@pytest.mark.parametrize('counties', [
    'ADAMS, CHELAN, KITTITAS, LINCOLN, WALLA WALLA, AND YAKIMA COUNTIES',  # WA20260001.2
    'CHELAN (WEST OF THE 120TH MERIDIAN), CLALLAM, WHATCOM AND YAKIMA (WEST OF THE 120TH MERIDIAN) COUNTIES'])
def test_counties_are_not_base_points(counties):
    text = f'({counties}) ZONE 2 - $3.00 BASE POINTS: SPOKANE, PASCO, LEWISTON; WENATCHEE'
    assert find_base_points(text) == {'SPOKANE WA', 'PASCO WA', 'LEWISTON ID', 'WENATCHEE WA'}


def test_zone_rows_keep_the_counties_they_reach():
    # KY20260042.3: a row for each zone, zone 1 defined only as the distance short of zone 2. Boyd County holds the
    # union hall and lies within 19 miles of it; Barren County is more than 190 miles away.
    rows = parse_rows('KY', 'Barren and Boyd', '''
 IRON0769-005 06/01/2026
                                                     Rates                  Fringes
IRONWORKER, REINFORCING (ZONE 1)....................$ 40.55                  30.24
IRONWORKER, REINFORCING ZONE 2 - (ADD $0.40 PER 
HOUR TO BASE RATE) 10 TO 50 MILE RADIUS OF UNION 
HALL, 1643 GREENUP AVE, ASHLAND, KY.................$ 40.95                  30.24
IRONWORKER, REINFORCING ZONE 3 - (ADD $2.00 PER 
HOUR TO BASE RATE) 50 MILE RADIUS & OVER OF UNION 
HALL, 1643 GREENUP AVE, ASHLAND, KY.................$ 43.70                  30.24
----------------------------------------------------------------
''')
    assert [(row.wage['rate'], row.counties, row.areas) for row in rows] == [
        ('40.55', {'Boyd'}, {'Boyd': 'ZONE 1: within 10 miles'}),
        ('40.95', {'Boyd'}, {'Boyd': 'ZONE 2 - (ADD $0.40 PER HOUR TO BASE RATE) 10 TO 50 MILE RADIUS OF UNION HALL, '
                                     '1643 GREENUP AVE, ASHLAND, KY'}),
        ('43.70', {'Barren'}, None)]


def test_road_mile_zones_stay_in_the_notes():
    # MT20260052.3: zones in road miles can't be read from the county outlines
    rows = parse_rows('MT', 'Cascade and Teton', '''
 LABO1686-005 05/01/2021
                                                     Rates                  Fringes
LABORER, ZONE 1: COMMON OR GENERAL, MASON 
TENDER-BRICK  ZONE DEFINITIONS FOR LABORERS    THE 
ZONE HOURLY RATES APPLICABLE TO EACH PROJECT SHALL 
BE DETERMINED BY MEASURING THE ROAD MILES OVER THE 
SHORTEST PRACTICAL MAINTAINED ROUTE FROM THE COUNTY 
COURTHOUSE OF THE FOLLOWING LISTED TOWN TO THE 
CENTER OF THE JOB:    BILLINGS, BOZEMAN, BUTTE, 
HELENA, GREAT FALLS, MISSOULA, KALISPELL  TRAVEL 
ZONES:   ZONE 1:   0 TO 30 MILES, BASE PAY  ZONE 2: 
 30-60, ADD $3.05 TO BASE PAY      ZONE 3:  OVER 60 
MILES, ADD $4.85 TO BASE PAY........................$ 23.05                  12.72
----------------------------------------------------------------
''')
    assert [(row.wage['rate'], row.counties, row.areas) for row in rows] == [('23.05', None, None)]


# Places, block county lists and remaining counties


def scope_rows(state, counties, *rows):
    """Parsed (counties, areas) of rows given as (rate identifier, text)."""
    block = '\n'.join(f' {identifier} 06/01/2026\n{text}....$ 31.40                  20.00\n{"-" * 64}'
                      for identifier, text in rows)
    return [(row.counties, row.areas) for row in parse_rows(state, counties, block)]


def test_township_list_is_the_part_of_its_county():
    # NY20260002.4
    assert scope_rows('NY', 'Fulton, Montgomery and Schenectady', (
        'PLUM0112-019', 'PLUMBER, INCLUDING STEAMFITTING (TOWNSHIPS OF CANAJOHARIE AND MINDEN)')) == [
            ({'Montgomery'}, {'Montgomery': 'TOWNSHIPS OF CANAJOHARIE AND MINDEN'})]
    # MI20260039.2, where Lincoln is also a township of eight other counties
    assert scope_rows('MI', 'Clare, Isabella and Midland', (
        'ELEC0557-010', 'ELECTRICIAN (TOWNSHIPS OF LINCOLN & COE)')) == [
            ({'Isabella'}, {'Isabella': 'TOWNSHIPS OF LINCOLN & COE'})]
    # MI20260104.2: the misspelled township doesn't matter in a decision of one county
    assert scope_rows('MI', 'Allegan', (
        'ELEC0275-005', 'ELECTRICIAN (TOWNSHIPS OF DORR, FILLMORE, LAKETON & SALEM)')) == [
            ({'Allegan'}, {'Allegan': 'TOWNSHIPS OF DORR, FILLMORE, LAKETON & SALEM'})]


def test_place_list_that_cannot_be_placed_keeps_every_county():
    for text in ('PLUMBER (TOWNSHIPS OF CANAJOHARIE AND NOWHERE FALLS)', 'PLUMBER (TOWNSHIP OF AMITYVILLE)',
                 # IA20260028.3 lost part of its list
                 'TRUCK DRIVER (THE TOWNS OF MINDEN (INCLUDING ROOT, CANAJOHARIE (AND FORT PLAIN)))'):
        assert scope_rows('NY', 'Fulton and Montgomery', ('PLUM0112-019', text)) == [(None, None)], text


def test_job_words_that_are_also_places_are_not_scope():
    # Concrete is a town in Skagit County, as it could be in WA20260001.6's lists of operators' equipment
    assert scope_rows('WA', 'Skagit and Spokane', (
        'ENGI0302-124', 'POWER EQUIPMENT OPERATOR: (CONCRETE)')) == [(None, None)]
    assert scope_rows('WA', 'Skagit and Spokane', (
        'ENGI0302-124', 'OPERATOR: DRILLS (CONCRETE); PUMPS (SPOKANE)'))[0][0] == {'Spokane'}


def test_misspelled_county_over_its_townships():
    # MI20260009.2
    assert scope_rows('MI', 'Alger, Emmet and Luce', (
        'ELEC0692-014', 'ELECTRICIAN (EMMETT (TOWNSHIP OF WAWATAN))')) == [
            ({'Emmet'}, {'Emmet': 'TOWNSHIP OF WAWATAN'})]


def test_rows_own_county_list_stands_over_its_blocks():
    # MI20260001.4, cut short: the second list is the block's, printed on every row and cut off mid-word
    assert scope_rows('MI', 'Alcona, Alpena, Bay, Genesee, Livingston, Macomb and Wayne', (
        'IRON0025-002', 'IRONWORKER: BAY, LIVINGSTON (EAST OF BURKHARDT\nROAD) & WAYNE (ALCONA, ALPENA, BAY, GENESEE,\n'
        'LIVINGSTON, MACOM')) == [({'Bay', 'Livingston', 'Wayne'}, {'Livingston': 'EAST OF BURKHARDT ROAD'})]
    # OH20260001.7: the first list limits one job, so the last is the row's
    ((counties, _),) = scope_rows('OH', 'Erie, Geauga, Lake, Portage, Stark and Summit', (
        'ENGI0018-003', 'OPERATOR: PAVER (PORTAGE AND SUMMIT COUNTIES ONLY);\n'
        'HOIST (ERIE, GEAUGA, LAKE, PORTAGE AND SUMMIT\nCOUNTIES)'))
    assert counties == {'Erie', 'Geauga', 'Lake', 'Portage', 'Summit'}


def test_remaining_counties_of_a_job_in_a_craft_that_names_every_county():
    # IN20260006.5: the electricians name every county, so the line construction rows settle the remainder
    assert scope_rows('IN', 'Dearborn, Lake, Marion and Ohio', (
        'ELEC0071-006', 'LINE CONSTRUCTION: GROUNDMAN (DEARBORN AND OHIO\nCOUNTIES)'), (
        'ELEC0481-001', 'ELECTRICIAN (DEARBORN, LAKE, MARION AND OHIO\nCOUNTIES)'), (
        'ELEC1393-001', 'LINE CONSTRUCTION:: LINEMAN (REMAINING COUNTIES)'))[2][0] == {'Lake', 'Marion'}


def test_scope_lost_from_one_modification_comes_from_the_others():
    # OH20260001.3: every other modification prints (STATEWIDE) on ELEC0071-010's rows
    assert scope_rows('OH', 'Adams, Allen, Hardin and Van Wert', (
        'ELEC0071-010', 'LINE CONSTRUCTION: EQUIPMENT OPERATOR'), (
        'ELEC0245-001', 'LINE CONSTRUCTION: EQUIPMENT OPERATOR (ALLEN,\nHARDIN & VAN WERT)'))[0][0] == {
            'Adams', 'Allen', 'Hardin', 'Van Wert'}
    # CA20260018.5: CA20260018.4 defines the areas
    counties = 'Alameda, Merced, Monterey, San Benito, Santa Clara and Santa Cruz'
    assert [names for names, _ in scope_rows('CA', counties, (
        'LABO0270-003', 'LABORER, TRAFFIC CONTROL/LANE CLOSURE: ESCORT\nDRIVER, FLAG PERSON (Area B)'), (
        'LABO0270-003', 'LABORER, TRAFFIC CONTROL/LANE CLOSURE: ESCORT\nDRIVER, FLAG PERSON (Area A)'), (
        'SHEE0104-001', 'SHEET METAL WORKER:  (AREA 2)'))] == [
            {'Monterey', 'San Benito', 'Santa Cruz'}, {'Santa Clara'},
            {'Alameda', 'Monterey', 'San Benito', 'Santa Clara', 'Santa Cruz'}]
