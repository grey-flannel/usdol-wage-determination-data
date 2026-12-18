"""Where a state's legacy review stands, from the files on disk, and what to run next.

Usage: review-status.py ST [--batch N]   (run from the repo root, over the data set the documents are reviewed from)

Each legacy document of the state is at one stage:

- build: the latest legacy modification of its decision (the lead), not yet built
- first read: built, no NAME.edits.json (a lead, or a sibling its lead's review couldn't be carried to)
- second read: a lead with NAME.edits.json and no NAME.confirm.json
- carry: a sibling with no files, whose lead has its second read
- build carried: a sibling with a carried NAME.edits.json and no records to check it against
- promote: agreed edits that legacy-reviews/ doesn't hold yet
- done: legacy-reviews/ holds its agreed edits

Then the next batch of names for each stage, and two cross-checks over every document with agreed edits: blocks with
a paragraph over their rates, no edit and no record with an area, and blocks of a job that leave a county whole
beside blocks of the same job giving it an area. Both are leads for a second look, not errors.
"""

import argparse
import collections
import re

from refresh import DEFAULT_DATASET, DEFAULT_REVIEWS, read_json
from review_edits import ReviewError, apply_edits, get_field
from review_files import WORKING_PATH, read_effective_edits, read_working, working_file

STAGES = ('build', 'first read', 'second read', 'carry', 'build carried', 'promote', 'done')
RATES_LINE = re.compile(r'^\s*Rates\s+Fringes\s*$')


def get_documents(state):
    """The state's legacy documents by decision, latest modification first."""
    documents = read_json(DEFAULT_DATASET / 'manifest.json', None)['documents']
    decisions = collections.defaultdict(list)
    for name, entry in documents.items():
        if entry['state'] == state and entry.get('layout') == 'legacy':  # a missing document has no layout
            decisions[entry['decision_number']].append((entry['modification_number'], name))
    return {decision: [name for _, name in sorted(names, reverse=True)]
            for decision, names in sorted(decisions.items())}


def get_agreed_edits(name):
    try:
        return read_effective_edits(name)
    except (SystemExit, ReviewError):
        return None


def get_stage(name, lead):
    built = working_file(name, 'records.json').exists()
    has_edits = working_file(name, 'edits.json').exists()
    read = working_file(name, 'review.md').exists()
    if not has_edits:
        if built:
            return 'first read'
        return 'build' if name == lead else 'carry'
    if read and not working_file(name, 'confirm.json').exists():
        return 'second read'
    if not built:
        return 'build carried'
    review = read_json(DEFAULT_REVIEWS / name[:2] / f'{name}.json', None)
    return 'done' if review is not None and review['edits'] == get_agreed_edits(name) else 'promote'


PART_WORDS = re.compile(
    r'[(\[]|\b(EXCEPT|EXCLUDING|PORTIONS?|PARTS?|REMAINDER|TOWNS?|TOWNSHIPS?|CITY|CITIES|ZONE|AREA|MILES?'
    r'|NORTH|SOUTH|EAST|WEST)\b', re.I)


def get_block_paragraphs(source):
    """The rate identifiers whose blocks have a paragraph between the identifier line and the Rates line that names
    part of a place (a parenthetical, an exception, a portion, towns, zones), not only whole counties."""
    lines = source.split('\n')
    found = set()
    for number, line in enumerate(lines):
        words = line.replace('*', ' ').split()
        if len(words) != 2 or not re.fullmatch(r'\d{2}/\d{2}/\d{4}', words[1]):
            continue
        paragraph = []
        for following in lines[number + 1:number + 60]:
            if RATES_LINE.match(following):
                break
            paragraph.append(following)
        if PART_WORDS.search(' '.join(paragraph)):
            found.add(words[0])
    return found


def get_heading(classification):
    """The job a classification is a kind of, singular, so a bare `Ironworker` meets `Ironworkers: Precast`."""
    words = classification.split(':')[0].split('(')[0].upper().split()
    return ' '.join(word.rstrip('S') for word in words)


def check_document(name):
    """Cross-check lines for one document with agreed edits."""
    edits = get_agreed_edits(name)
    try:
        records = [record for _, record in apply_edits(read_working(name, 'records.json'), edits)]
    except ReviewError as error:
        return [f'{name}: edits no longer apply: {error}']
    touched = {edit['match'].get('rate_identifier') for edit in edits}
    found = []
    areas = collections.defaultdict(lambda: collections.defaultdict(set))
    for record in records:
        identifier = record.get('rate_identifier')
        if identifier:
            location = record['location']
            key = (get_heading(record['job']['classification']), location['county'], record['construction_type'])
            areas[key][identifier].add(get_field(record, 'location.area'))
    paragraphs = get_block_paragraphs(working_file(name, 'source.txt').read_text())
    for identifier in sorted(paragraphs - touched):
        block = [record for record in records if record.get('rate_identifier') == identifier]
        if block and not any(get_field(record, 'location.area') for record in block):
            found.append(f'{name} {identifier}: paragraph over the rates, no record with an area, no edit')
    for (heading, county, kind), blocks in sorted(areas.items()):
        whole = sorted(identifier for identifier, values in blocks.items() if None in values)
        parted = sorted(identifier for identifier, values in blocks.items() if values - {None})
        if whole and parted:
            found.append(f'{name} {heading} {county} {kind}: {", ".join(whole)} whole beside {", ".join(parted)}')
    return list(dict.fromkeys(found))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('state')
    parser.add_argument('--batch', type=int, default=10, help='names to list per stage (default 10)')
    args = parser.parse_args()
    state = args.state.upper()
    stages = collections.defaultdict(list)
    for names in get_documents(state).values():
        lead = names[0]
        lead_confirmed = working_file(lead, 'confirm.json').exists()
        for name in names:
            stage = get_stage(name, lead)
            if stage == 'carry' and not lead_confirmed:
                stage = 'waiting'
            stages[stage].append((name, lead))
    total = sum(map(len, stages.values()))
    print(f'{state}: {total} legacy documents, ' +
          ', '.join(f'{stage} {len(stages[stage])}' for stage in STAGES + ('waiting',) if stages[stage]))
    for stage in STAGES[:-1]:
        if stages[stage]:
            batch = stages[stage][:args.batch]
            if stage == 'carry':
                print(f'\n{stage}:\n' + '\n'.join(f'  {lead} {name}' for name, lead in batch))
            else:
                print(f'\n{stage}: {",".join(name for name, _ in batch)}')
    rates = WORKING_PATH / state / 'carried-rates.txt'
    checked = rates.with_name('carried-rates.checked.md')
    if rates.exists() and not (checked.exists() and checked.stat().st_mtime >= rates.stat().st_mtime):
        print(f'\nrate check: {rates} is newer than {checked.name}')
    checks = [line for stage in ('promote', 'done') for name, _ in stages[stage] for line in check_document(name)]
    if checks:
        print('\ncross-checks:\n' + '\n'.join(f'  {line}' for line in checks))


if __name__ == '__main__':
    main()
