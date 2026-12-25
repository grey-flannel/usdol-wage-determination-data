"""What a modification changed, worked out from two documents' rows and their text."""

from document_changes import get_changes
from website_pages import amount_text, get_job_text


def document(key, blocks):
    """A document of rate blocks, each (identifier, date, [(job, rate, fringe)]), and its lines."""
    rows, lines = [], ['header']
    for identifier, date, jobs in blocks:
        first = len(lines) + 1
        lines += [f'{identifier} {date}', *(f'{job}....$ {rate}   {fringe}' for job, rate, fringe in jobs)]
        rows += [{'rate_identifier': identifier, 'job': {'classification': job}, 'source_lines': [first, len(lines)],
                  'wage': {'rate': rate, 'fringe': {'fixed': fringe}}} for job, rate, fringe in jobs]
    return {'key': key, 'rows': rows}, lines


def compare(before, after):
    (previous, previous_lines), (current, lines) = document('NM20260001.0', before), document('NM20260001.1', after)
    return get_changes(previous, current, previous_lines, lines, get_job_text, amount_text)


def test_jobs_are_repriced_added_and_removed():
    assert compare(
        [('ELEC0611-001', '01/01/2026', [('ELECTRICIAN', '40.00', '10.00'), ('CABLE SPLICER', '42.00', '10.00')])],
        [('ELEC0611-001', '06/01/2026', [('ELECTRICIAN', '41.50', '10.25'), ('LINEMAN', '50.00', '12.00')])],
    ) == {'previous': 'NM20260001.0',
          'repriced': [{'job': 'ELECTRICIAN', 'rate_identifier': 'ELEC0611-001', 'before': ['$40.00 + $10.00'],
                        'after': ['$41.50 + $10.25']}],
          'added': [{'job': 'LINEMAN', 'rate_identifier': 'ELEC0611-001', 'after': ['$50.00 + $12.00']}],
          'removed': [{'job': 'CABLE SPLICER', 'rate_identifier': 'ELEC0611-001', 'before': ['$42.00 + $10.00']}]}


def test_a_block_with_the_same_text_has_no_changes_however_it_was_parsed():
    block = [('LABO0016-001', '01/01/2026', [('LABORER', '20.00', '5.00')])]
    (previous, previous_lines), (current, lines) = document('NM20260001.0', block), document('NM20260001.1', block)
    # As when a later version of the parser adds a savings account to the rate
    current['rows'][0]['wage']['rate'] = '22.29'
    changes = get_changes(previous, current, previous_lines, lines, get_job_text, amount_text)
    assert not changes['repriced'] and not changes['added'] and not changes['removed']


def test_a_renumbered_or_reworded_job_is_still_the_same_job():
    changes = compare(
        [('SUNM2010-001', '01/01/2010', [('ROOFER', '15.00', '1.00')]),
         ('SUNM2011-002', '01/01/2011', [('OPERATOR: LOADER', '18.00', '0.00'),
                                         ('OPERATOR: SKID LOADER', '17.00', '0.00'),
                                         ('LABORER GROUP 1', '12.00', '0.00')])],
        [('SUNM2026-001', '01/01/2026', [('ROOFER', '19.00', '1.00')]),
         ('SUNM2011-002', '01/01/2011', [('POWER EQUIPMENT OPERATOR: LOADER', '18.50', '0.00'),
                                         ('POWER EQUIPMENT OPERATOR: SKID LOADER', '17.00', '0.00'),
                                         ('LABORER GROUP 2', '12.00', '0.00')])])
    assert [(change['job'], change['before'], change['after']) for change in changes['repriced']] == [
        ('ROOFER', ['$15.00 + $1.00'], ['$19.00 + $1.00']),
        ('POWER EQUIPMENT OPERATOR: LOADER', ['$18.00 + $0.00'], ['$18.50 + $0.00'])]
    assert [change['job'] for change in changes['added']] == ['LABORER GROUP 2']
    assert [change['job'] for change in changes['removed']] == ['LABORER GROUP 1']
