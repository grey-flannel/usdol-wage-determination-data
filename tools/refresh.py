"""Bring a data set directory up to date with SAM.gov: fetch new modifications, parse them, check, write.

Usage: refresh.py [DATASET] [--max-fetch N] [--offline-index INDEX_JSON] [--workers N] [--reparse NAMES]

DATASET defaults to data/dataset. A document is parsed once: its published records are carried forward from run to
run, checked against the manifest's hashes, and only their active flag and end date change. A run parses the documents
it fetched, the ones that failed before, and the ones --reparse names. When the installed model's version differs from
the manifest's, every record carried forward is validated against it, and one that isn't valid stops the run.

--offline-index reads the active index from a saved file (a JSON list of search results, as each online run saves to
DATASET/index.json) and fetches nothing. --workers handles that many states at once, in worker processes (default: one
per CPU; 1 stays in this process). --reparse parses published documents again: a comma-separated list of documents
(NY20260002.2), decisions (NY20260002) or states (NY), or, offline only, all. Legacy-layout documents are never parsed
again. Exits 0 when the run completes, whatever the documents did; nonzero only when the run itself breaks.
"""

import argparse
import concurrent.futures
import datetime
import decimal
import gzip
import hashlib
import importlib.metadata
import multiprocessing
import os
import pathlib
import re
import shutil
import subprocess  # noqa: S404 - only to read the parser's git commit
import sys

import httpx
import orjson
import pyarrow
import pyarrow.parquet

from usdol_wage_determination_model import TUPLE_COLUMNS, Provenance, WageDetermination

from build_records import create_located_wage_determinations, serialize_wage_determinations
from dataset import check_document, compare_manifests, describe_changes, document_key, get_end_dates
from dataset import drop_duplicate_records, get_record_ids, split_document_key
from parse_document import CORRECTION_NOTE_PATTERN, get_counties, get_publication_date, is_flat_layout
from parse_document import read_header_county_list
from review_edits import ReviewError, apply_edits
from sam_client import DOCUMENT_URL, SamClient, SamError


DEFAULT_DATASET = pathlib.Path('data', 'dataset')
# Reviews of legacy documents against their sources, whose corrections apply to the parsed records (README.md)
DEFAULT_REVIEWS = pathlib.Path(__file__).parent.parent / 'legacy-reviews'
# Give up fetching for this run after this many documents in a row fail every retry: SAM.gov is down
MAX_CONSECUTIVE_FETCH_ERRORS = 5

PARQUET_TYPES = {
    'modification_number': pyarrow.int32(),
    'publication_date': pyarrow.date32(),
    'effective.start_date': pyarrow.date32(),
    'effective.end_date': pyarrow.date32(),
    'active': pyarrow.bool_(),
    'location.zone.center.latitude': pyarrow.float64(),
    'location.zone.center.longitude': pyarrow.float64(),
    'location.zone.radius_min': pyarrow.float64(),
    'location.zone.radius_max': pyarrow.float64(),
    'survey_date': pyarrow.date32(),
    # Precision and scale follow the model's max_digits and decimal_places
    'wage.rate': pyarrow.decimal128(6, 3),
    'wage.fringe.fixed': pyarrow.decimal128(7, 4),
    'wage.fringe.percentage': pyarrow.decimal128(5, 4),
    # Totals of amounts of up to nine digits each, so a few more digits
    'wage.fringe.periodic.day': pyarrow.decimal128(12, 4),
    'wage.fringe.periodic.week': pyarrow.decimal128(12, 4),
    'wage.fringe.periodic.month': pyarrow.decimal128(12, 4),
    'wage.fringe.holidays': pyarrow.list_(pyarrow.string()),
    'provenance.source_lines.first': pyarrow.int32(),
    'provenance.source_lines.last': pyarrow.int32(),
}
# Every other column, including minimum_wages as a JSON array, is a string, as in the model's model_dump_tuple
PARQUET_SCHEMA = pyarrow.schema([(name.replace('.', '_'), PARQUET_TYPES.get(name, pyarrow.string()))
                                 for name in TUPLE_COLUMNS])


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def get_parser_commit():
    tools_path = pathlib.Path(__file__).parent
    try:
        result = subprocess.run(['git', '-C', str(tools_path), 'describe', '--always', '--dirty', '--abbrev=40'],  # noqa: S603, S607
                                capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def read_json(path, default):
    try:
        return orjson.loads(path.read_bytes())
    except FileNotFoundError:
        return default


def write_json(path, value):
    path.write_bytes(orjson.dumps(value, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b'\n')


def document_path(dataset_path, key):
    return dataset_path / 'documents' / key[:2] / f'{key}.txt'


def list_documents(dataset_path):
    return {path.stem for path in (dataset_path / 'documents').glob('*/*.txt')}


def get_decisions(previous_decisions, index, document_keys):
    """Every decision the data set knows of, with what the index last said about it."""
    decisions = {number: {**entry, 'active': False} for number, entry in previous_decisions.items()}
    for key in document_keys:
        decision_number, modification_number = split_document_key(key)
        entry = decisions.setdefault(decision_number, {'active': False, 'revision_number': modification_number})
        entry['revision_number'] = max(entry['revision_number'], modification_number)
    for index_entry in index.values():
        decisions[index_entry['fullReferenceNumber'].upper()] = {
            'active': True,
            'revision_number': index_entry['revisionNumber'],
            'modified_date': index_entry.get('modifiedDate'),
            'construction_types': index_entry.get('constructionTypes', []),
            # The index can name a county twice (St Joseph in MI20260158), which would double a statewide document's
            # records where its counties stand in for the header's
            'counties': list(dict.fromkeys(county['value']
                                           for county in index_entry['location']['state'].get('counties', []))),
        }
    return dict(sorted(decisions.items()))


def get_wanted_documents(decisions, document_keys, previous_documents):
    """Documents to fetch: every modification of every active decision not already held, latest first.

    A modification SAM.gov said it doesn't have is asked for again only while it's the latest one, in case the
    index got ahead of the document.
    """
    wanted = []
    for decision_number, entry in decisions.items():
        if not entry['active']:
            continue
        for modification_number in range(entry['revision_number'] + 1):
            key = document_key(decision_number, modification_number)
            if key in document_keys:
                continue
            latest = modification_number == entry['revision_number']
            if not latest and previous_documents.get(key, {}).get('outcome') == 'missing':
                continue
            wanted.append((not latest, key))
    return [key for _, key in sorted(wanted)]


def fetch_documents(dataset_path, sam_client, wanted, log):
    """Fetch what's wanted, write each document, and return the keys SAM.gov doesn't have and the fetch errors."""
    missing, errors = [], []
    consecutive_errors = 0
    for count, key in enumerate(wanted, start=1):
        decision_number, modification_number = split_document_key(key)
        try:
            document = sam_client.get_document(decision_number, modification_number)
        except SamError as error:
            log(f'Fetch failed for {key}: {error}')
            errors.append(key)
            consecutive_errors += 1
            if consecutive_errors >= MAX_CONSECUTIVE_FETCH_ERRORS:
                log(f'Stopping fetches after {consecutive_errors} failures in a row')
                break
            continue
        consecutive_errors = 0
        if document is None:
            missing.append(key)
            continue
        path = document_path(dataset_path, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w', newline='') as document_file:  # Keep the text exactly as served
            document_file.write(document)
        if count % 100 == 0:
            log(f'Fetched {count} of {len(wanted)}')
    return missing, errors


def get_field(record, name):
    """A column's value from a serialized record, as model_dump_tuple derives it but left as JSON types."""
    if name.startswith('wage.fringe.periodic.'):
        period = name.rsplit('.', 1)[1]
        amounts = [decimal.Decimal(p['amount']) for p in get_field(record, 'wage.fringe.periodic') or ()
                   if p['period'] == period]
        return sum(amounts, decimal.Decimal(0)) if amounts else None
    if name.startswith('provenance.source_lines.'):
        lines = get_field(record, 'provenance.source_lines')
        return lines[name.endswith('.last')] if lines else None
    value = record
    for part in name.split('.'):
        if value is None:
            return None
        value = value.get(part)
    if name == 'minimum_wages' and value is not None:
        return orjson.dumps(value).decode()
    if name == 'wage.unit' and value is None and record.get('wage'):
        return 'hour'  # Left out of the JSON when it is the default
    return value


def to_parquet_value(name, value):
    if value is None:
        return None
    column_type = PARQUET_TYPES.get(name)
    if column_type == pyarrow.date32():
        return datetime.date.fromisoformat(value)
    if isinstance(column_type, pyarrow.Decimal128Type):
        return decimal.Decimal(value)
    return value


def write_records(records_path, state, records):
    """Write one state's records as gzipped JSON Lines (canonical) and Parquet (flattened, for analysis)."""
    lines = b''.join(orjson.dumps(record) + b'\n' for record in records)
    with open(records_path / f'{state}.jsonl.gz', 'wb') as records_file:
        # A fixed mtime and no file name keep unchanged data byte-identical from run to run
        with gzip.GzipFile(filename='', mode='wb', fileobj=records_file, mtime=0) as gzip_file:
            gzip_file.write(lines)
    columns = {name.replace('.', '_'): [to_parquet_value(name, get_field(record, name)) for record in records]
               for name in TUPLE_COLUMNS}
    table = pyarrow.Table.from_pydict(columns, schema=PARQUET_SCHEMA)
    pyarrow.parquet.write_table(table, records_path / f'{state}.parquet', compression='zstd')


def hash_records(records):
    return sha256(b''.join(orjson.dumps(record) + b'\n' for record in records))


# A legacy document whose records two readers checked against the source and corrected
REVIEWED_VERIFICATION = 'reviewed'


def get_corrections(records):
    """The source typo corrections the parser applied to a document, as its records' notes word them."""
    notes = (record.get('notes') or '' for record in records)
    return sorted({match for text in notes for match in re.findall(CORRECTION_NOTE_PATTERN, text)})


def parse_document_entry(key, text, active, end_date, index_entry, fallback_counties=None, parser_version=None,
                         review=None):
    """Parse one document into its records and manifest entry.

    Every record gets the document's verification level and its provenance. A flat-layout document is validated
    when it passes the structural checks and parsed when they flag it. A legacy-layout document stays parsed either
    way until it is reviewed against its source (REVIEWED_VERIFICATION).

    The entry's records hash leaves out both, so it changes only when what the parser read from the document does,
    not with the parser's commit or the checks' verdict, which the flags record.

    A review ({"source_sha256": ..., "edits": [...]}, as legacy-reviews/ holds them) corrects the parsed records
    before they are checked and hashed; a copy an edit adds keeps the lines of the record it was copied from. A
    review made for another text of the document, or whose edits don't apply, fails the document as a parse error
    does, so no record is published uncorrected or half corrected.
    """
    return stamp_document_entry(*parse_document(key, text, active, end_date, index_entry, fallback_counties, review),
                                parser_version)


def parse_document(key, text, active, end_date, index_entry, fallback_counties=None, review=None):
    """What parse_document_entry makes before it stamps the records with their provenance: the manifest entry, the
    records without verification or provenance, and each record's source lines. Nothing in it depends on the
    parser's commit."""
    decision_number, modification_number = split_document_key(key)
    entry = {'decision_number': decision_number, 'modification_number': modification_number, 'state': key[:2],
             'source_sha256': sha256(text.encode()), 'active': active, 'end_date': end_date,
             'reviewed': review is not None, 'review_edits': len(review['edits']) if review else 0}
    try:
        entry['publication_date'] = get_publication_date(text)
    except (TypeError, ValueError):
        entry['publication_date'] = None
    try:
        wage_determinations, source_lines = zip(*create_located_wage_determinations(
            decision_number, modification_number, active, text, end_date, fallback_counties), strict=True)
        records = serialize_wage_determinations(wage_determinations)
        if review is not None:
            if review['source_sha256'] != entry['source_sha256']:
                raise ReviewError(f'the review is of source {review["source_sha256"]}, not this one')
            corrected = apply_edits(records, review['edits'])
            if not corrected:
                raise ReviewError('the edits leave no records')
            source_lines = [source_lines[origin] for origin, _ in corrected]
            records = [record for _, record in corrected]
        records, source_lines, duplicates = drop_duplicate_records(records, source_lines)
    except Exception as error:  # noqa: BLE001 - any parse error is an outcome to record, not a crash
        entry.update(outcome='failed', error={'type': type(error).__name__, 'message': str(error)[:1000]},
                     record_count=0, duplicate_records=0, records_sha256=None, flags=[], layout=None, verification=None,
                     corrections=[])
        return entry, [], []
    flags = check_document(key[:2], text, records, index_entry, fallback_counties)
    layout = 'flat' if is_flat_layout(text) else 'legacy'
    verification = 'parsed' if flags else 'validated' if layout == 'flat' else \
        REVIEWED_VERIFICATION if review is not None else 'parsed'
    entry.update(outcome='parsed', error=None, record_count=len(records), duplicate_records=duplicates,
                 records_sha256=hash_records(records), flags=flags, layout=layout, verification=verification,
                 corrections=get_corrections(records))
    return entry, records, list(source_lines)


def stamp_document_entry(entry, records, source_lines, parser_version):
    """The entry and the records of parse_document, each record given its id, the document's verification level and
    its provenance. None of them is in the records hash."""
    if not records:
        return entry, []
    decision_number, modification_number, verification = \
        entry['decision_number'], entry['modification_number'], entry['verification']
    provenances = {lines: get_provenance(entry['source_sha256'], decision_number, modification_number, lines,
                                         parser_version) for lines in set(source_lines)}
    ids = get_record_ids(document_key(decision_number, modification_number), records)
    WageDetermination(**records[0], id=ids[0], verification=verification, provenance=provenances[source_lines[0]])
    for provenance in provenances.values():
        Provenance(**provenance)  # Each record's differs from the first's only in its lines
    records = [{'id': record_id, **record, 'verification': verification, 'provenance': provenances[lines]}
               for record_id, record, lines in zip(ids, records, source_lines, strict=True)]
    entry['published_sha256'] = hash_records(records)
    return entry, records


class DatasetError(Exception):
    """The published data set isn't what its manifest says, or a run would make it worse. Stops the run."""


# Fields of a published record the records hash leaves out
STAMPED_FIELDS = {'id', 'verification', 'provenance'}
# What the model writes for a record with no end date
NO_END_DATE = datetime.date.max.isoformat()


def hash_unstamped_records(records):
    return hash_records([{name: value for name, value in record.items() if name not in STAMPED_FIELDS}
                         for record in records])


def carry_document(key, entry, records, active, end_date, validate):
    """A published document's manifest entry and records, brought forward unparsed: checked against the entry's
    hashes, validated against the installed model if asked, and given the active flag and end date they have now."""
    if 'published_sha256' in entry:
        intact = hash_records(records) == entry['published_sha256']
    else:  # Published before 2026-12-22, when the manifest only had the hash of the unstamped records
        intact = hash_unstamped_records(records) == entry['records_sha256']
    if not intact:
        raise DatasetError(f'{key}: the published records are not the ones the manifest describes')
    if (active, end_date) != (entry['active'], entry['end_date']):
        records = [{**record, 'active': active,
                    'effective': {**record['effective'], 'end_date': end_date or NO_END_DATE}} for record in records]
        entry = {**entry, 'active': active, 'end_date': end_date, 'records_sha256': hash_unstamped_records(records)}
    if validate:
        for record in records:
            try:
                WageDetermination(**record)
            except ValueError as error:
                raise DatasetError(f'{record["id"]} is not valid under the installed model: {error}') from None
    return {**entry, 'published_sha256': hash_records(records)}, records


def read_published_records(records_path, state):
    """A state's published records by document key, or nothing when it has none."""
    records = {}
    try:
        with gzip.open(records_path / f'{state}.jsonl.gz') as records_file:
            for line in records_file:
                record = orjson.loads(line)
                records.setdefault(document_key(record['decision_number'], record['modification_number']),
                                   []).append(record)
    except FileNotFoundError:
        pass
    return records


def select_reparse(names, documents):
    """The published documents that names (document keys, decision numbers, states or ALL) pick out to parse again,
    leaving out the legacy layout, whose records are final. A name that picks out nothing is an error."""
    selected = set()
    for name in names:
        matches = {key for key, entry in documents.items() if entry['outcome'] == 'parsed' and
                   entry['layout'] != 'legacy' and
                   name in ('ALL', key, entry['decision_number'], entry['state'])}
        if not matches:
            raise ValueError(f'{name} names no published document that can be parsed again')
        selected |= matches
    return selected


def get_provenance(source_sha256, decision_number, modification_number, source_lines, parser_version):
    """A record's provenance, in the model's field order: its document, the lines of it the record was read from
    (its rate block) and the parser's commit."""
    provenance = {'source_sha256': source_sha256,
                  'source_url': DOCUMENT_URL.format(decision_number=decision_number,
                                                    modification_number=modification_number)}
    if source_lines:
        provenance['source_lines'] = list(source_lines)
    if parser_version:
        provenance['parser_version'] = parser_version
    return provenance


def get_fallback_counties(dataset_path, key, text, documents, decision_entry):
    """Counties for a legacy document whose header names none, as a statewide decision's doesn't: the header
    county list of the decision's latest flat-layout modification that parsed, or else the SAM.gov index's, as written,
    with an asterisk on each independent city. None for any other document."""
    if is_flat_layout(text) or get_counties(key[:2], text):
        return None
    decision_number, modification_number = split_document_key(key)
    later = sorted((k for k, entry in documents.items() if entry['decision_number'] == decision_number and
                    entry['modification_number'] > modification_number and entry['outcome'] == 'parsed'),
                   key=split_document_key, reverse=True)
    for later_key in later:
        later_text = read_document(dataset_path, later_key)
        counties = is_flat_layout(later_text) and read_header_county_list(later_text)
        if counties:
            return counties
    return list(dict.fromkeys(decision_entry.get('counties') or [])) or None


def read_document(dataset_path, key):
    # Universal newlines, as the other tools read documents, so records match theirs
    with open(document_path(dataset_path, key)) as document_file:
        return document_file.read()


def get_failures(documents, changes, generated):
    failures = []
    for key, entry in documents.items():
        if entry['outcome'] == 'parsed' and not entry['flags']:
            continue
        if entry['outcome'] == 'missing':
            continue
        failure = {'key': key, 'decision_number': entry['decision_number'],
                   'modification_number': entry['modification_number'], 'state': entry['state'],
                   'outcome': 'failed' if entry['outcome'] == 'failed' else 'flagged',
                   'publication_date': entry['publication_date'], 'active': entry['active'],
                   'source_url': DOCUMENT_URL.format(decision_number=entry['decision_number'],
                                                     modification_number=entry['modification_number']),
                   'document': f'documents/{entry["state"]}/{key}.txt'}
        if entry['outcome'] == 'failed':
            failure['error'] = entry['error']
        else:
            failure['flags'] = entry['flags']
        failures.append(failure)
    return {'generated': generated, 'newly_failed': changes['newly_failed'], 'documents': failures}


# Where a run writes the record files until every check has passed, so one that stops leaves the data set as it was
NEW_RECORDS = 'records.new'


def update_state(dataset_path, state, keys, to_parse, previous_documents, decisions, end_dates, index, parser_commit,
                 reviews_path, validate):
    """Parse the state's documents in to_parse, carry the others forward, write its record files to
    NEW_RECORDS, and return its documents' manifest entries.

    States are independent of each other, so each can run in its own worker process: the other arguments need only hold
    the state's own. Within a state the documents go latest first, so a legacy statewide modification can take its
    counties from a later flat one.
    """
    documents, state_records = {}, {}
    published = read_published_records(dataset_path / 'records', state)
    for key in sorted(keys, key=split_document_key, reverse=True):
        decision_number, modification_number = split_document_key(key)
        latest = decisions[decision_number]['active'] and \
            modification_number == decisions[decision_number]['revision_number']
        end_date = end_dates.get((decision_number, modification_number))
        if key not in to_parse:
            documents[key], state_records[key] = carry_document(key, previous_documents[key], published.get(key, []),
                                                                latest, end_date, validate)
            continue
        text = read_document(dataset_path, key)
        documents[key], state_records[key] = parse_document_entry(
            key, text, latest, end_date, index.get(decision_number) if latest else None,
            get_fallback_counties(dataset_path, key, text, documents, decisions[decision_number]), parser_commit,
            read_json(pathlib.Path(reviews_path, state, f'{key}.json'), None))
    records = [record for key in sorted(keys, key=split_document_key) for record in state_records[key]]
    if records:
        write_records(dataset_path / NEW_RECORDS, state, records)
    return documents


def update_states(dataset_path, keys_by_state, to_parse, previous_documents, decisions, end_dates, index,
                  parser_commit, reviews_path, validate, workers):
    """Update every state, in worker processes when workers is more than 1, and return the manifest entries of all of
    them in state order, as one process taking the states in turn would."""
    def arguments(state):
        def in_state(number):
            return number[:2] == state
        return (dataset_path, state, keys_by_state[state], {key for key in to_parse if in_state(key)},
                {key: entry for key, entry in previous_documents.items() if in_state(key)},
                {number: entry for number, entry in decisions.items() if in_state(number)},
                {document: date for document, date in end_dates.items() if in_state(document[0])},
                {number: entry for number, entry in index.items() if in_state(number)},
                parser_commit, reviews_path, validate)

    states = sorted(keys_by_state)
    if workers <= 1:
        results = {state: update_state(*arguments(state)) for state in states}
    else:
        # Spawned, as macOS starts them, rather than forked from a process that may hold threads (Linux's default)
        context = multiprocessing.get_context('spawn')
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers, mp_context=context) as executor:
            # The states with the most documents go first, so a big one doesn't start last and hold up the end
            futures = {state: executor.submit(update_state, *arguments(state))
                       for state in sorted(states, key=lambda state: -len(keys_by_state[state]))}
            results = {state: futures[state].result() for state in states}
    return {key: entry for state in states for key, entry in results[state].items()}


def refresh(dataset_path, sam_client=None, index=None, max_fetch=None, now=None, log=print, reviews_path=None,
            workers=1, reparse=()):
    """Run the pipeline over a data set directory and return the new manifest.

    Pass a SamClient to fetch the index and documents, or an index (list of search results) to work offline.
    reviews_path holds the document reviews, as {state}/{key}.json, DEFAULT_REVIEWS when None. workers is how many
    states are handled at once, each in a worker process; fetching stays in this process. With 1, the default, no
    worker process is started. reparse names published documents to parse again (select_reparse).

    An online run can become a release, so it refuses to reparse everything, and stops if a published document it
    reparses fails, rather than drop the document's records. Offline, that is a result to read in changes.json.
    """
    reviews_path = DEFAULT_REVIEWS if reviews_path is None else reviews_path
    reparse = {name.upper() for name in reparse}
    if 'ALL' in reparse and sam_client is not None:
        raise ValueError('reparsing everything is a test of the parser, so it must be offline')
    dataset_path = pathlib.Path(dataset_path)
    generated = (now or datetime.datetime.now(datetime.UTC)).isoformat(timespec='seconds')
    parser_commit = get_parser_commit()
    model_version = importlib.metadata.version('usdol-wage-determination-model')
    previous = read_json(dataset_path / 'manifest.json', {})
    previous_documents = previous.get('documents', {})
    published = {key for key, entry in previous_documents.items() if entry['outcome'] == 'parsed'}
    document_keys = list_documents(dataset_path)
    textless = sorted(published - document_keys)
    if textless:
        raise DatasetError(f'no source text for published documents: {", ".join(textless[:20])}')
    reparse_keys = select_reparse(reparse, previous_documents)

    if index is None:
        index = sam_client.get_active_index()
        log(f'Indexed {len(index)} active decisions')
        dataset_path.mkdir(parents=True, exist_ok=True)
        (dataset_path / 'index.json').write_bytes(orjson.dumps(index))
    index = {entry['fullReferenceNumber'].upper(): entry for entry in index}

    decisions = get_decisions(previous.get('decisions', {}), index, document_keys)
    wanted = get_wanted_documents(decisions, document_keys, previous_documents)
    missing, fetch_errors = [], []
    if sam_client is not None and wanted:
        to_fetch = wanted if max_fetch is None else wanted[:max_fetch]
        log(f'Fetching {len(to_fetch)} of {len(wanted)} documents not yet held')
        missing, fetch_errors = fetch_documents(dataset_path, sam_client, to_fetch, log)
        document_keys = list_documents(dataset_path)
    not_fetched = len([key for key in wanted if key not in document_keys and key not in missing])

    to_parse = (document_keys - published) | reparse_keys
    publication_dates = {split_document_key(key): previous_documents[key]['publication_date']
                         for key in document_keys - to_parse}
    for key in to_parse:
        try:
            publication_dates[split_document_key(key)] = get_publication_date(read_document(dataset_path, key))
        except (TypeError, ValueError):
            pass
    active_decisions = {number for number, entry in decisions.items() if entry['active']}
    end_dates = get_end_dates(publication_dates, active_decisions)

    records_path, new_records_path = dataset_path / 'records', dataset_path / NEW_RECORDS
    shutil.rmtree(new_records_path, ignore_errors=True)
    new_records_path.mkdir(parents=True)
    keys_by_state = {}
    for key in document_keys:
        keys_by_state.setdefault(key[:2], []).append(key)
    validate = previous.get('model_version') not in (None, model_version)
    documents = update_states(dataset_path, keys_by_state, to_parse, previous_documents, decisions, end_dates, index,
                              parser_commit, reviews_path, validate, workers)
    lost = sorted(key for key in reparse_keys if documents[key]['outcome'] != 'parsed')
    if lost and sam_client is not None:
        raise DatasetError(f'published documents no longer parse: {", ".join(lost[:20])}')
    shutil.rmtree(records_path, ignore_errors=True)
    new_records_path.rename(records_path)

    # A modification SAM.gov lacks stays recorded as missing until it turns up
    for key in missing + [k for k, e in previous_documents.items() if e['outcome'] == 'missing']:
        if key not in documents:
            decision_number, modification_number = split_document_key(key)
            documents[key] = {'decision_number': decision_number, 'modification_number': modification_number,
                              'state': key[:2], 'outcome': 'missing'}

    manifest = {
        'generated': generated,
        'model_version': model_version,
        'parser_commit': parser_commit,
        'decisions': decisions,
        'documents': dict(sorted(documents.items(), key=lambda item: split_document_key(item[0]))),
    }
    changes = compare_manifests(previous, manifest)
    write_json(dataset_path / 'manifest.json', manifest)
    write_json(dataset_path / 'changes.json', {'generated': generated, 'changed': any(changes.values()),
                                               'fetch_errors': fetch_errors, **changes})
    (dataset_path / 'changes.md').write_text(describe_changes(changes, generated))
    write_json(dataset_path / 'failures.json', get_failures(manifest['documents'], changes, generated))

    outcomes = [entry['outcome'] for entry in documents.values()]
    flagged = sum(1 for entry in documents.values() if entry.get('flags'))
    log(f'{len(to_parse)} documents parsed, {len(document_keys) - len(to_parse)} carried forward'
        f'{" and validated against model " + model_version if validate else ""}')
    log(f'{outcomes.count("parsed")} published ({flagged} flagged), {outcomes.count("failed")} failed, '
        f'{outcomes.count("missing")} missing on SAM.gov, {not_fetched} not fetched, {len(fetch_errors)} fetch errors; '
        f'{sum(entry.get("record_count", 0) for entry in documents.values())} records')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('dataset', nargs='?', default=DEFAULT_DATASET, type=pathlib.Path)
    parser.add_argument('--max-fetch', type=int, help='fetch at most this many documents this run')
    parser.add_argument('--offline-index', type=pathlib.Path,
                        help='read the active index from this file, fetch nothing')
    parser.add_argument('--workers', type=int, default=os.cpu_count() or 1,
                        help='handle this many states at once in worker processes (default: one per CPU)')
    parser.add_argument('--reparse', type=lambda text: [name.strip() for name in text.split(',')], default=[],
                        help='parse these published documents, decisions or states again, as NY20260002.2,CT; '
                             'or, offline only, all')
    arguments = parser.parse_args()
    arguments.dataset.mkdir(parents=True, exist_ok=True)
    try:
        if arguments.offline_index:
            refresh(arguments.dataset, index=orjson.loads(arguments.offline_index.read_bytes()),
                    workers=arguments.workers, reparse=arguments.reparse)
        else:
            with httpx.Client(timeout=60.0) as http_client:
                refresh(arguments.dataset, SamClient(http_client), max_fetch=arguments.max_fetch,
                        workers=arguments.workers, reparse=arguments.reparse)
    except (SamError, DatasetError, OSError, ValueError) as error:
        print(f'Refresh failed: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
