"""Build the search website from a data set: the pages in web/, a search index, and one file per document.

Usage: build_website.py DATASET OUTPUT [--gzip]

DATASET is a refreshed data set directory (manifest.json, documents/ and records/{ST}.jsonl.gz and .parquet, as
refresh.py writes them and the data releases carry them). OUTPUT is emptied and filled with the site, ready to sync
to the bucket:

    index.html, *.js, about/ ...     copied from web/, index.html with links to the states filled in
    {state}/, {state}/{county}/, decisions/{decision}/, sitemap.xml
                                     static pages for search engines and people (website_pages.py)
    feed.xml, {state}/feed.xml       RSS feeds of new modifications (website_pages.py)
    data/active.json                 search index of the active modifications
    data/all.json                    search index of every modification
    data/documents/{ST}/{decision}.{mod}.{hash}.json
    downloads/{ST}.{hash}.jsonl.gz   each state's record files, as the release has them
    downloads/{ST}.{hash}.parquet

A document file holds the document's records folded back into its rows, which is lossless: every record is a row
with one of the row's scopes' construction types and locations, and the document's own fields. It also says what
changed since the modification before it (document_changes.py), which is not part of any record. Its name carries a
digest of its content, as a download's does, so the files never change once written and the bucket can let them be
cached for good, while the indexes, which name the current files, are cached briefly. The page expands a document's
rows into its records, as JSON Lines or CSV, in web/records.js.

--gzip writes every file under data/ gzipped, under the same name, for the bucket to serve with
Content-Encoding: gzip: CloudFront compresses nothing over 10 MB, which the index of every modification is.
"""

import argparse
import gzip
import hashlib
import pathlib
import shutil
import sys

import orjson

from dataset import next_year_decision_number
from document_changes import get_changes
from refresh import read_document
from website_pages import amount_text, get_job_text, get_state_name, write_feeds, write_pages


WEB_PATH = pathlib.Path(__file__).parent.parent / 'web'
# The fields every record of a document shares, which the document file gives once
DOCUMENT_FIELDS = ('decision_number', 'modification_number', 'publication_date', 'effective', 'active',
                   'restrictions', 'minimum_wages', 'verification')
DIGEST_LENGTH = 16
DOWNLOAD_SUFFIXES = ('.jsonl.gz', '.parquet')


def get_digest(content):
    return hashlib.sha256(content).hexdigest()[:DIGEST_LENGTH]


def write_data(path, content, compress):
    path.parent.mkdir(parents=True, exist_ok=True)
    # A fixed mtime keeps the gzipped bytes the same from run to run
    path.write_bytes(gzip.compress(content, mtime=0) if compress else content)


def read_documents(records_path):
    """Each document's records, a document at a time, from a state's gzipped JSON Lines file."""
    key, records, seen = None, [], set()
    with gzip.open(records_path) as records_file:
        for line in records_file:
            record = orjson.loads(line)
            record_key = f'{record["decision_number"]}.{record["modification_number"]}'
            if record_key != key:
                if key is not None:
                    yield key, records
                if record_key in seen:
                    raise ValueError(f'{records_path.name}: the records of {record_key} are not together')
                key, records = record_key, []
                seen.add(record_key)
            records.append(record)
    if key is not None:
        yield key, records


def get_shared_value(key, name, values):
    if len({orjson.dumps(value, option=orjson.OPT_SORT_KEYS) for value in values}) > 1:
        raise ValueError(f'{key}: the records differ in {name}')
    return values[0]


def fold_records(key, records):
    """The document file's content: the shared fields once, and each row with the scopes it applies in."""
    document = {'key': key, 'state': records[0]['location']['state']}
    for name in DOCUMENT_FIELDS:
        value = get_shared_value(key, name, [record.get(name) for record in records])
        if value is not None:
            document[name] = value
    provenances = [{k: v for k, v in record['provenance'].items() if k != 'source_lines'} for record in records]
    document['provenance'] = get_shared_value(key, 'provenance', provenances)
    rows = {}
    for record in records:
        row = {name: value for name, value in record.items()
               if name not in DOCUMENT_FIELDS and name not in ('id', 'construction_type', 'location', 'provenance')}
        if 'source_lines' in record['provenance']:
            row['source_lines'] = record['provenance']['source_lines']
        locations = rows.setdefault(orjson.dumps(row, option=orjson.OPT_SORT_KEYS), (row, {}))[1]
        location = record['location']
        types = locations.setdefault(orjson.dumps(location, option=orjson.OPT_SORT_KEYS), (location, {}))[1]
        types[record['construction_type']] = get_id_suffix(key, record['id'])
    document['rows'] = []
    for row, locations in rows.values():
        scopes = {}
        for location, types in locations.values():
            scopes.setdefault(tuple(types), []).append((location, types))
        # A scope's ids follow its expansion, construction type by location, each without the document key
        row['scopes'] = [{'construction_types': list(types), 'locations': [location for location, _ in places],
                          'ids': [ids[construction_type] for construction_type in types for _, ids in places]}
                         for types, places in scopes.items()]
        document['rows'].append(row)
    return document


def get_id_suffix(key, record_id):
    prefix = f'{key}-'
    if not record_id.startswith(prefix):
        raise ValueError(f'{key}: record id {record_id} does not start with the document key')
    return record_id[len(prefix):]


def compare_documents(dataset_path, entries, previous, document):
    """What changed since the previous document, or only its key where SAM.gov changed the layout in between, since
    the two write the same jobs differently."""
    keys = previous['key'], document['key']
    if len({entries[key]['layout'] for key in keys}) > 1:
        return {'previous': previous['key']}
    texts = [read_document(dataset_path, key).split('\n') for key in keys]
    return get_changes(previous, document, *texts, get_job_text, amount_text)


def summarize_document(key, entry, records, file_name):
    summary = {
        'key': key,
        'state': entry['state'],
        'published': entry['publication_date'],
        'end': entry.get('end_date'),
        'active': entry['active'],
        'verification': entry['verification'],
        'records': len(records),
        'types': sorted({record['construction_type'] for record in records}),
        'counties': sorted({record['location']['county'] for record in records}),
        'classifications': sorted({record['job']['classification'] for record in records}),
        'file': file_name,
    }
    return {name: value for name, value in summary.items() if value is not None}


def write_index(path, manifest, summaries, downloads, compress):
    """An index of the documents, giving each county and classification once and naming them by position."""
    tables = {'counties': {}, 'classifications': {}}
    documents = []
    for summary in summaries:
        summary = dict(summary)
        for name, positions in tables.items():
            if name in summary:
                summary[name] = [positions.setdefault(value, len(positions)) for value in summary[name]]
        documents.append(summary)
    index = {
        'generated': manifest['generated'],
        'model_version': manifest['model_version'],
        'parser_commit': manifest['parser_commit'],
        **{name: list(positions) for name, positions in tables.items()},
        'states': {state: get_state_name(state) for state in sorted({summary['state'] for summary in summaries})},
        'downloads': downloads,
        'documents': documents,
    }
    write_data(path, orjson.dumps(index), compress)


def copy_downloads(records_path, downloads_path):
    """Copy each state's record files, named by their content, and list them by state and suffix with their sizes."""
    downloads = {}
    downloads_path.mkdir(parents=True)
    for path in sorted(records_path.iterdir()):
        suffix = next((suffix for suffix in DOWNLOAD_SUFFIXES if path.name.endswith(suffix)), None)
        if suffix is None:
            continue
        state = path.name.removesuffix(suffix)
        content = path.read_bytes()
        file_name = f'{state}.{get_digest(content)}{suffix}'
        (downloads_path / file_name).write_bytes(content)
        downloads.setdefault(state, {})[suffix.lstrip('.')] = {'file': file_name, 'size': len(content)}
    return downloads


def build_website(dataset_path, output_path, compress=False, web_path=WEB_PATH):
    """Write the site to output_path, replacing whatever it held, and return the documents' summaries by key."""
    manifest = orjson.loads((dataset_path / 'manifest.json').read_bytes())
    entries = manifest['documents']
    if output_path.exists():
        shutil.rmtree(output_path)
    shutil.copytree(web_path, output_path)
    documents_path = output_path / 'data' / 'documents'
    summaries = {}
    latest = {}
    replaced = {}
    for records_path in sorted((dataset_path / 'records').glob('*.jsonl.gz')):
        for key, records in read_documents(records_path):
            document = fold_records(key, records)
            decision = document['decision_number']
            # The decision's last modification, or for its first one the decision of last year that it replaces
            if previous := latest.get(decision) or replaced.get(decision):
                document['changes'] = compare_documents(dataset_path, entries, previous, document)
            replaced[next_year_decision_number(decision)] = document
            if decision not in latest or latest[decision]['modification_number'] < document['modification_number']:
                latest[decision] = document
            content = orjson.dumps(document)
            state = entries[key]['state']
            file_name = f'{state}/{key}.{get_digest(content)}.json'
            write_data(documents_path / file_name, content, compress)
            summaries[key] = summarize_document(key, entries[key], records, file_name)
    # A document with no records (missing on SAM.gov, or failed) is still listed, so a search for it says why
    for key, entry in entries.items():
        if key not in summaries:
            summary = {'key': key, 'state': entry['state'], 'published': entry.get('publication_date'),
                       'active': entry.get('active', False), 'outcome': entry['outcome']}
            summaries[key] = {name: value for name, value in summary.items() if value is not None}
    ordered = [summaries[key] for key in sorted(summaries)]
    downloads = copy_downloads(dataset_path / 'records', output_path / 'downloads')
    write_index(output_path / 'data' / 'all.json', manifest, ordered, downloads, compress)
    write_index(output_path / 'data' / 'active.json', manifest, [s for s in ordered if s['active']], downloads,
                compress)
    write_pages(output_path, latest.values(), entries, downloads, manifest['generated'])
    write_feeds(output_path, ordered, manifest['generated'])
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('dataset', type=pathlib.Path)
    parser.add_argument('output', type=pathlib.Path)
    parser.add_argument('--gzip', action='store_true', help='write the files under data/ gzipped')
    arguments = parser.parse_args()
    summaries = build_website(arguments.dataset, arguments.output, arguments.gzip)
    print(f'{len(summaries)} documents, {sum(1 for s in summaries.values() if s["active"])} active')
    return 0


if __name__ == '__main__':
    sys.exit(main())
