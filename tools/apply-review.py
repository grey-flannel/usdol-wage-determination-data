"""Apply a legacy review's edits to the working records and validate them, as a reader checks an edit list.

Usage: apply-review.py NAME [--check]   (run from the repo root)

Reads NAME.records.json and NAME.edits.json in data/legacy-review/{state}/, and NAME.confirm.json when the second
reader has written it, applying only the edits it confirms and then those it adds. Writes the corrected records to
NAME.final.json, or with --check only reports.
"""

import sys

from review_edits import ReviewError, apply_edits
from review_files import read_effective_edits, read_working, write_working


name = sys.argv[1]
try:
    edits = read_effective_edits(name)
    records = [record for _, record in apply_edits(read_working(name, 'records.json'), edits)]
except ReviewError as error:
    sys.exit(f'{name}: {error}')
if '--check' not in sys.argv:
    write_working(name, 'final.json', records)
print(name, f'{len(edits)} edits applied, {len(records)} records')
