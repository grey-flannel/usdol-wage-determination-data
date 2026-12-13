"""Promote a document's reviewed edits from the working folder into legacy-reviews/, where the refresh pipeline
applies them, after checking they apply cleanly to the records the pipeline parses from the document now.

Usage: write-review.py NAME...   (run from the repo root, over the data set the documents were reviewed from)

Writes legacy-reviews/{state}/NAME.json: the document's source digest and the edits its readers agreed on, possibly
none, since the file is the record that the document was reviewed.
"""

import sys

import orjson

from refresh import DEFAULT_REVIEWS, sha256
from review_edits import ReviewError, apply_edits
from review_files import parse_records, read_effective_edits


for name in sys.argv[1:]:
    text, located = parse_records(name)
    try:
        edits = read_effective_edits(name)
        records = apply_edits([record for record, _ in located], edits)
    except ReviewError as error:
        sys.exit(f'{name}: {error}')
    path = DEFAULT_REVIEWS / name[:2] / f'{name}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    review = {'source_sha256': sha256(text.encode()), 'edits': edits}
    path.write_bytes(orjson.dumps(review, option=orjson.OPT_INDENT_2) + b'\n')
    print(name, f'{len(edits)} edits, {len(located)} records parsed, {len(records)} after review')
