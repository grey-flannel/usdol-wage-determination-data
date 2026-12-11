'''Rate identifiers as the flat layout writes them, restored to the forms the model requires.

Each rate block is copied from the source document named in the test, under a header with one of its counties.
'''

import pytest

from build_records import create_wage_determinations
from parse_document import normalize_rate_identifier


def flat_document(state, county, block):
    header = (f'"General Decision Number: {state}20260001 05/18/2026\n\n\nState: Somewhere\n\n\n'
              f'Construction Types: Building\n\n\nCounties: Somewhere Counties of \n{county}\n\n\n\n')
    return header + block.strip('\n') + '\n\n' + '=' * 96 + '\n'


def rate_identifiers(state, county, block):
    records = create_wage_determinations(f'{state}20260001', 1, True, flat_document(state, county, block))
    return [record.rate_identifier for record in records]


@pytest.mark.parametrize(('written', 'restored'), [
    ('UAVGNY0002', 'UAVG-NY-0002'),
    ('SUUAVGAZ0006', 'SUUAVG-AZ-0006'),
    ('UAVG-NY-0002', 'UAVG-NY-0002'),
    ('SUWY2004', 'SUWY2004'),
    ('SAWY2025', 'SAWY2025'),
    ('LABO0324-012', 'LABO0324-012'),
])
def test_normalize_rate_identifier(written, restored):
    assert normalize_rate_identifier(written) == restored


def test_survey_from_a_union_average():
    # AZ20260044.1
    assert rate_identifiers('AZ', 'Maricopa', '''
 SUUAVGAZ0006 01/01/2025
                                                     Rates                  Fringes
LABORER: MASON TENDER...............................$ 27.79                  8.87
----------------------------------------------------------------
''') == ['SUUAVG-AZ-0006']


def test_survey_without_a_sequence_number():
    # WY20260003.1
    assert rate_identifiers('WY', 'Albany', '''
 SUWY2004 06/12/2003
                                                     Rates                  Fringes
TRUCK DRIVER, DUMP..................................$ 10.88                  0.00
ROOFER..............................................$ 13.28                  0.00
----------------------------------------------------------------
''') == ['SUWY2004', 'SUWY2004']


def test_state_adopted_rate_without_a_sequence_number():
    # WY20260042.1
    assert rate_identifiers('WY', 'Albany', '''
 SAWY2025 05/01/2025
                                                     Rates                  Fringes
TRUCK DRIVERS: GROUP 2 DUMP TRUCK DRIVER (13 TO 45
CY.); FLAT RACK MATERIAL TRUCK DRIVER (OVER 5
TONS); LOW BOY & TANDEM AXLE FLOAT DRIVER; MULTIPLE
AXLE TYPE TRUCK (SEMI); WINCH TRAILER TRUCK DRIVER;
WATER TRUCK DRIVER (3,600 GAL. & LARGER); OIL
DISTRIBUTOR DRIVER (3,600 GAL. & LARGER); TRUCK
MECHANICS...........................................$ 25.89                  10.61
----------------------------------------------------------------
''') == ['SAWY2025']
