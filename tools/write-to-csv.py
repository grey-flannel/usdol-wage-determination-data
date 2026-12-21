"""Writes records from a JSON Lines file, as a release's <STATE>.jsonl.gz holds them (gzipped or not), as CSV with the
model's columns:
    uv run tools/write-to-csv.py NM.jsonl.gz NM.csv
"""

import csv
import gzip
import sys

import orjson

from usdol_wage_determination_model import TUPLE_COLUMNS, WageDetermination


input_filename = sys.argv[1]
output_filename = sys.argv[2]


opener = gzip.open if input_filename.endswith('.gz') else open
with opener(input_filename, 'rb') as input_file:
    rows = [WageDetermination(**orjson.loads(line)).model_dump_tuple() for line in input_file if line.strip()]


with open(output_filename, 'w', newline='') as output_file:
    writer = csv.writer(output_file)
    writer.writerow(TUPLE_COLUMNS)
    writer.writerows(rows)


print(f'Wrote {len(rows)} total records to {output_filename}')
