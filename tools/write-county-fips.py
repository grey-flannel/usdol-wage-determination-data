"""Write tools/county_fips.py, the Census Bureau's 2020 county FIPS codes, from its national county file.

Usage: uv run tools/write-county-fips.py [NATIONAL_COUNTY_FILE]

With no argument it downloads the file from census.gov. The 2020 vintage still has Connecticut's eight counties,
which the documents use, rather than the planning regions that replaced them in 2022.
"""

import sys
from pathlib import Path

import httpx


CENSUS_URL = 'https://www2.census.gov/geo/docs/reference/codes2020/national_county2020.txt'


def read_census_file(argument):
    if argument:
        return Path(argument).read_text(encoding='utf-8')
    response = httpx.get(CENSUS_URL, timeout=60.0)
    response.raise_for_status()
    return response.content.decode('utf-8')


def main():
    text = read_census_file(sys.argv[1] if len(sys.argv) > 1 else None)
    rows = [line.split('|') for line in text.splitlines()[1:] if line]
    counties = {}
    for state, state_fips, county_fips, _, name, class_code, _ in rows:
        counties.setdefault(state, []).append((f'{state_fips}{county_fips}', name, class_code))
    lines = ['"""County FIPS codes by state, from the Census Bureau\'s 2020 national county file:', CENSUS_URL, '',
             'Written by write-county-fips.py. Each entry is the five-digit code, the Census name and the Census class',
             'code, where C7 marks an independent city. dataset.get_county_fips matches document county names to it.',
             '"""', '', '', 'CENSUS_COUNTIES = {']
    for state, entries in sorted(counties.items()):
        lines.append(f'    {state!r}: (')
        lines += [f'        ({code!r}, {name!r}, {class_code!r}),' for code, name, class_code in sorted(entries)]
        lines.append('    ),')
    lines.append('}')
    (Path(__file__).parent / 'county_fips.py').write_text('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
