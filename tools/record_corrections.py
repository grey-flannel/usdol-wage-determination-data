"""Corrections to single published records, as corrections.json holds them and refresh.py applies them. No I/O.

A correction is {"id": record id, "set": {field: value, ...}, "reason": why}, with fields named by their path
(wage.rate, location.area) and null taking an optional field away. The record keeps its id, whatever changes, so the
correction applies again, and changes nothing, on every later run.
"""

import copy

import orjson

from usdol_wage_determination_model import WageDetermination


# What a correction may set. The other fields belong to the whole document or say where the record came from.
CORRECTABLE_FIELDS = ('construction_type', 'location', 'rate_identifier', 'survey_date', 'job', 'wage', 'notes')


class CorrectionError(Exception):
    """A correction that can't be applied."""


def get_document_key(record_id):
    return record_id.split('-')[0]


def correct_record(record, correction):
    """The record with a correction's fields set, as the model writes it."""
    corrected = copy.deepcopy(record)
    for path, value in correction['set'].items():
        *parents, name = path.split('.')
        if (parents or [name])[0] not in CORRECTABLE_FIELDS:
            raise CorrectionError(f'{correction["id"]}: {path} is not a field a correction can set')
        target = corrected
        for parent in parents:
            target = target.setdefault(parent, {})
            if not isinstance(target, dict):
                raise CorrectionError(f'{correction["id"]}: {path} is not a field of the record')
        if value is None:
            target.pop(name, None)
        else:
            target[name] = value
    try:
        written = orjson.loads(WageDetermination(**corrected).model_dump_json())
    except ValueError as error:
        raise CorrectionError(f'{correction["id"]}: the corrected record is not valid: {error}') from None
    # The model ignores a field it doesn't have, so a misspelled one would otherwise do nothing
    for path, value in correction['set'].items():
        found = written
        for part in path.split('.'):
            found = found.get(part) if isinstance(found, dict) else None
        if value is not None and found is None:
            raise CorrectionError(f'{correction["id"]}: the model has no field {path}')
    return written


def correct_records(records, corrections):
    """A document's records with its corrections applied. Each has to name one of them."""
    positions = {record['id']: position for position, record in enumerate(records)}
    records = list(records)
    for correction in corrections:
        position = positions.get(correction['id'])
        if position is None:
            raise CorrectionError(f'{correction["id"]} names no published record')
        records[position] = correct_record(records[position], correction)
    return records


def describe_correction(correction):
    """A correction as the manifest entry of its document lists it."""
    return f'{correction["id"]}: {", ".join(correction["set"])} corrected. {correction["reason"]}'
