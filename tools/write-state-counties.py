"""Add to tools/state_counties.py every county named in a header county list of a document in the data set, by state.

The counties already there stay, since some come from the headers of legacy-layout documents, which are no longer read.

Usage: uv run tools/write-state-counties.py [DATA_SET_DIRECTORY]
"""

import collections
import sys
from pathlib import Path

from parse_document import get_counties, is_flat_layout
from state_counties import STATE_COUNTIES


def main():
    documents_path = Path(sys.argv[1] if len(sys.argv) > 1 else 'data/dataset') / 'documents'
    spellings = collections.defaultdict(collections.Counter)
    for path in sorted(documents_path.glob('*/*.txt')):
        state = path.name[:2]
        document = path.read_text(errors='replace')
        if not is_flat_layout(document):
            continue
        try:
            counties = get_counties(state, document)
        except ValueError:
            continue
        for county in counties:
            spellings[(state, county.upper())][county] += 1
    for state, counties in STATE_COUNTIES.items():
        for county in counties:
            if (state, county.upper()) not in spellings:
                spellings[(state, county.upper())][county] += 1
    state_counties = collections.defaultdict(list)
    for (state, _), counter in sorted(spellings.items()):
        state_counties[state].append(counter.most_common(1)[0][0])  # 'Lewis and Clark' over 'Lewis And Clark'
    lines = ['"""Every county named in a header county list of a document in the data set, by state.', '',
             'Written by write-state-counties.py. The flat-layout parser uses it to tell a county outside a decision',
             'from an ordinary word.', '"""', '', '', 'STATE_COUNTIES = {']
    for state, counties in sorted(state_counties.items()):
        lines.append(f'    {state!r}: (')
        line = ''
        for county in counties:
            item = f'{county!r},'
            if len(line) + len(item) + 1 > 112:
                lines.append(' ' * 8 + line)
                line = ''
            line = f'{line} {item}' if line else item
        lines.append(' ' * 8 + line)
        lines.append('    ),')
    lines.append('}')
    (Path(__file__).parent / 'state_counties.py').write_text('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
