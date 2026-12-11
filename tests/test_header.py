'''Fields read from a document's header and notices rather than its rate rows: Executive Order minimum wages.

Excerpts are copied from the source document named in each test; the published fixtures under tests/documents are
read whole.
'''

from pathlib import Path

from parse_document import get_minimum_wages


documents_path = Path(__file__).parent / 'documents'


def minimum_wage(order, rate, start_date, end_date):
    return {'order': f'Executive Order {order}', 'rate': rate,
            'effective': {'start_date': start_date, 'end_date': end_date}}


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
