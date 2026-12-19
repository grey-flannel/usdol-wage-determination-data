"""Split review of a large legacy document. Run from the repo root.

part.py ranges NAME N          print N line ranges of about equal block counts (start-end, 1-based)
part.py check NAME K           apply NAME.edits.json (if merged) then NAME.partK.edits.json, or for a confirm
                               part every merged edit then partK.confirm.json's missed edits; validate
part.py merge-edits NAME N     write NAME.edits.json and NAME.review.md from the N parts
part.py merge-confirm NAME N   write NAME.confirm.json from the N confirm parts
"""
import json, re, sys
from pathlib import Path

sys.path.insert(0, 'tools')
from review_edits import ReviewError, apply_edits  # noqa: E402

SEP = '-' * 64
IDENT = re.compile(r'^\s*[A-Z][A-Z0-9-]{3,}\s+\d\d/\d\d/\d{4}\s*$')


def folder(name):
    return Path('data/legacy-review') / name[:2]


def load(name, suffix, default=None):
    path = folder(name) / f'{name}.{suffix}'
    return json.loads(path.read_text()) if path.exists() else default


def ranges(name, n):
    lines = (folder(name) / f'{name}.source.txt').read_text().split('\n')
    starts = [i + 1 for i, line in enumerate(lines) if IDENT.match(line)]
    size = -(-len(starts) // n)
    groups = [starts[i:i + size] for i in range(0, len(starts), size)]
    out = []
    for k, group in enumerate(groups):
        end = groups[k + 1][0] - 1 if k + 1 < len(groups) else len(lines)
        out.append((group[0], end, len(group)))
    return out


def check(name, k):
    records = load(name, 'records.json')
    merged = load(name, 'edits.json', [])
    confirm = load(name, f'part{k}.confirm.json')
    if confirm is not None:
        edits = merged + confirm.get('missed', [])
    else:
        edits = load(name, f'part{k}.edits.json')
    try:
        result = apply_edits(records, edits)
    except ReviewError as error:
        sys.exit(f'{name} part {k}: {error}')
    print(name, f'part {k}: {len(edits)} edits applied, {len(result)} records')


def merge_edits(name, n):
    edits, notes = [], []
    for k in range(1, n + 1):
        edits += load(name, f'part{k}.edits.json')
        notes.append(f'## Part {k}\n\n' + (folder(name) / f'{name}.part{k}.review.md').read_text().strip())
    (folder(name) / f'{name}.edits.json').write_text(json.dumps(edits, indent=1) + '\n')
    (folder(name) / f'{name}.review.md').write_text(f'EDITS: {len(edits)}\n\n' + '\n\n'.join(notes) + '\n')
    print(name, len(edits), 'edits merged')


def merge_confirm(name, n):
    total = len(load(name, 'edits.json'))
    verdicts, missed, unsure = {}, [], []
    for k in range(1, n + 1):
        part = load(name, f'part{k}.confirm.json')
        for verdict in part['verdicts']:
            if verdict['edit'] in verdicts:
                sys.exit(f'{name}: edit {verdict["edit"]} judged twice')
            verdicts[verdict['edit']] = verdict
        missed += part.get('missed', [])
        unsure += part.get('unsure', [])
    absent = sorted(set(range(1, total + 1)) - set(verdicts))
    if absent:
        sys.exit(f'{name}: no verdict for edits {absent}')
    confirm = {'verdicts': [verdicts[i] for i in sorted(verdicts)], 'missed': missed, 'unsure': unsure}
    (folder(name) / f'{name}.confirm.json').write_text(json.dumps(confirm, indent=1) + '\n')
    print(name, f'{total} verdicts, {len(missed)} missed merged')


command, name = sys.argv[1], sys.argv[2]
if command == 'ranges':
    for k, (start, end, count) in enumerate(ranges(name, int(sys.argv[3])), 1):
        print(k, f'{start}-{end}', count, 'blocks')
elif command == 'check':
    check(name, sys.argv[3])
elif command == 'merge-edits':
    merge_edits(name, int(sys.argv[3]))
elif command == 'merge-confirm':
    merge_confirm(name, int(sys.argv[3]))
