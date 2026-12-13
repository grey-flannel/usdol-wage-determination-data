"""Corrections from the review of a legacy document: an edit list applied to the document's parsed records. No I/O.

An edit is {"op": "set" | "drop" | "add", "match": {path: value}, ...}, where a path is a dotted record field and a
record matches when every path has its value. set sets the fields of "set" on every matching record, drop removes
them, and add copies each once per entry of "each", with that entry's fields set on the copy. A null value removes
the field. legacy-reviews/BRIEF.md gives the readers' side of it.
"""

import copy

import orjson

from usdol_wage_determination_model import WageDetermination


class ReviewError(ValueError):
    pass


def get_effective_edits(edits, confirm=None):
    """A first reader's edits as the second reader left them: those confirmed, in order, then the missed ones."""
    if confirm is None:
        return edits
    verdicts = {verdict['edit']: verdict['verdict'] for verdict in confirm['verdicts']}
    if set(verdicts) != set(range(1, len(edits) + 1)):
        raise ReviewError('the confirmation needs one verdict per edit')
    return [edit for number, edit in enumerate(edits, start=1) if verdicts[number] == 'confirm'] + confirm['missed']


def get_field(record, path):
    for part in path.split('.'):
        record = record.get(part) if isinstance(record, dict) else None
    return record


def put_field(record, path, value):
    parts = path.split('.')
    for part in parts[:-1]:
        record = record.setdefault(part, {})
    if value is None:
        record.pop(parts[-1], None)
    else:
        record[parts[-1]] = value


def matches(record, match):
    return all(get_field(record, path) == value for path, value in match.items())


def apply_edits(records, edits):
    """The records after the edits, each as (index of the parsed record it comes from, record), so a caller can carry
    what it keeps beside a record (its source lines) over to the corrected one and to its copies.

    A record an edit touched is validated with the model and written as the model writes it. Raises ReviewError, naming
    the edit, for an edit that matches no record, an unknown op, a record the model rejects or two records that come
    out the same. The records passed in are left as they were.
    """
    # [origin, record, number of the last edit that touched it]
    entries = [[origin, record, None] for origin, record in enumerate(records)]
    for number, edit in enumerate(edits, start=1):
        if edit['op'] not in ('set', 'drop', 'add'):
            raise ReviewError(f'edit {number} has unknown op {edit["op"]!r}')
        hits = [entry for entry in entries if matches(entry[1], edit['match'])]
        if not hits:
            raise ReviewError(f'edit {number} matches no record: {edit["match"]}')
        if edit['op'] == 'drop':
            entries = [entry for entry in entries if not matches(entry[1], edit['match'])]
        elif edit['op'] == 'set':
            for entry in hits:
                entry[1], entry[2] = copy.deepcopy(entry[1]), number
                for path, value in edit['set'].items():
                    put_field(entry[1], path, value)
        else:
            for origin, record, _ in hits:
                for fields in edit['each']:
                    new = copy.deepcopy(record)
                    for path, value in fields.items():
                        put_field(new, path, value)
                    entries.append([origin, new, number])
    seen = {}  # each record's text, with the edit that last touched it
    for entry in entries:
        origin, record, number = entry
        if number is not None:
            try:
                entry[1] = record = orjson.loads(WageDetermination(**record).model_dump_json())
            except ValueError as error:
                raise ReviewError(f'edit {number} leaves a record the model rejects: {error}') from error
        key = orjson.dumps(record, option=orjson.OPT_SORT_KEYS)
        if key in seen:
            raise ReviewError(f'edit {number or seen[key]} leaves a duplicate record: {record.get("rate_identifier")} '
                              f'{record["job"]["classification"]} {record["construction_type"]} {record["location"]}')
        seen[key] = number
    return [(origin, record) for origin, record, _ in entries]
