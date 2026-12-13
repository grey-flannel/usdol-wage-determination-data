"""Write the files a legacy review reads, from the data set's copy of each document: NAME.source.txt (the text, its
lines numbered as provenance numbers them), NAME.records.json (the records as the pipeline parses them, before any
review) and NAME.summary.txt (the records by rate row, with each row's counties per construction type).

Usage: build-review-files.py NAME...   (run from the repo root; files go in data/legacy-review/{state}/)
"""

import json
import sys

from parse_document import unquote_document
from review_files import parse_records, working_file, write_working


def get_summary(records):
    rows = {}
    for record in records:
        wage = record.get('wage', {})
        key = (record.get('rate_identifier', ''), record['job']['classification'], wage.get('rate'),
               json.dumps(wage.get('fringe', {}), sort_keys=True))
        location = record['location']
        rows.setdefault(key, {}).setdefault(record['construction_type'], []).append(
            location['county'] + (f" [{location['area']}]" if location.get('area') else ''))
    lines = []
    for (rate_identifier, classification, rate, fringe), types in rows.items():
        lines += [f'{rate_identifier} | {classification}', f'  rate: {rate}  fringe: {fringe}']
        lines += [f'  {kind} ({len(counties)}): {"; ".join(counties)}' for kind, counties in types.items()]
        lines.append('')
    return '\n'.join(lines)


for name in sys.argv[1:]:
    text, located = parse_records(name)
    records = [record for record, _ in located]
    write_working(name, 'records.json', records)
    working_file(name, 'source.txt').write_text(unquote_document(text))
    working_file(name, 'summary.txt').write_text(get_summary(records))
    print(name, len(records))
