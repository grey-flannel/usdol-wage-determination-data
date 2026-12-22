"""The tabular exports, CSV and Parquet, take their columns from the model's model_dump_tuple."""

import csv
import datetime
import decimal
import gzip
import shutil
import subprocess  # noqa: S404 - runs the CSV script as a user would
import sys
from pathlib import Path

import orjson
import pyarrow.parquet

from usdol_wage_determination_model import TUPLE_COLUMNS, WageDetermination

from refresh import refresh


repo_path = Path(__file__).parent.parent
documents_path = Path(__file__).parent / 'documents'
exports_path = Path(__file__).parent / 'exports'


def test_csv_header_and_rows_follow_the_model(tmp_path):
    dataset_path = tmp_path / 'dataset'
    (dataset_path / 'documents' / 'NY').mkdir(parents=True)
    shutil.copy(documents_path / 'NY20260002.2.txt', dataset_path / 'documents' / 'NY' / 'NY20260002.2.txt')
    refresh(dataset_path, index=[], log=lambda _: None)
    input_path = dataset_path / 'records' / 'NY.jsonl.gz'
    output_path = tmp_path / 'records.csv'
    subprocess.run([sys.executable, repo_path / 'tools' / 'write-to-csv.py', input_path, output_path],  # noqa: S603
                   check=True, capture_output=True, cwd=repo_path)
    with open(output_path, newline='') as output_file:
        rows = list(csv.reader(output_file))
    records = [orjson.loads(line) for line in gzip.open(input_path)]
    assert records
    assert tuple(rows[0]) == TUPLE_COLUMNS
    assert [tuple(row) for row in rows[1:]] == [WageDetermination(**record).model_dump_tuple() for record in records]


def same_value(parquet_value, tuple_value):
    """Whether a typed Parquet value says what the model's string column says."""
    if parquet_value is None:
        return tuple_value == ''
    if isinstance(parquet_value, decimal.Decimal):
        return parquet_value == decimal.Decimal(tuple_value)
    if isinstance(parquet_value, datetime.date):
        return parquet_value.isoformat() == tuple_value
    if isinstance(parquet_value, list):  # Holidays, which the tuple sorts by name
        return str(sorted(parquet_value)) == tuple_value
    return str(parquet_value) == tuple_value


def test_parquet_columns_follow_the_model_and_agree_with_it(tmp_path):
    # MI20260017.1 has fringes paid by the week and the day, and both have a minimum wage
    sources = (('NY20260002.2', documents_path), ('MI20260017.1', exports_path))
    for key, path in sources:
        (tmp_path / 'documents' / key[:2]).mkdir(parents=True, exist_ok=True)
        shutil.copy(path / f'{key}.txt', tmp_path / 'documents' / key[:2] / f'{key}.txt')
    refresh(tmp_path, index=[], log=lambda _: None)
    for state in ('NY', 'MI'):
        table = pyarrow.parquet.read_table(tmp_path / 'records' / f'{state}.parquet')
        assert table.column_names == [name.replace('.', '_') for name in TUPLE_COLUMNS]
        with gzip.open(tmp_path / 'records' / f'{state}.jsonl.gz') as records_file:
            records = [WageDetermination(**orjson.loads(line)) for line in records_file]
        rows = table.to_pylist()
        assert len(rows) == len(records)
        for row, record in zip(rows, records):
            for (name, parquet_value), tuple_value in zip(row.items(), record.model_dump_tuple(), strict=True):
                assert same_value(parquet_value, tuple_value), (name, parquet_value, tuple_value)
        assert all(row['minimum_wages'] for row in rows)
        # New York's elevator mechanics have vacation by length of service
        assert any(row['wage_fringe_vacation'] for row in rows) == (state == 'NY')
        # Every record has the lines of its rate block
        assert all(0 < row['provenance_source_lines_first'] <= row['provenance_source_lines_last'] for row in rows)
    rows = pyarrow.parquet.read_table(tmp_path / 'records' / 'MI.parquet').to_pylist()
    assert {(row['wage_fringe_periodic_week'], row['wage_fringe_periodic_day']) for row in rows
            if row['wage_fringe_periodic_week'] is not None} == {(decimal.Decimal('456.70'), decimal.Decimal('67.10'))}
