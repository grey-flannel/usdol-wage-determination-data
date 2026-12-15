"""Write tools/county_places.py: the counties each city, town and township lies in, from the Census Bureau's 2020
code files.

Usage: uv run tools/write-county-places.py [CENSUS_DIRECTORY]

Cities (and incorporated towns, villages and boroughs) come from the place-by-county file, which gives a city in two
counties a line for each, and townships (and New England and New York towns) from the county subdivision file. Places
with no government, census designated places and county divisions among them, are left out. With no argument the files
are downloaded; CENSUS_DIRECTORY can hold them.
"""

import csv
import io
import re
import sys
import textwrap
from pathlib import Path

import httpx


CENSUS_URL = 'https://www2.census.gov/geo/docs/reference/codes2020/'
PLACE_FILE = 'national_place_by_county2020.txt'
TOWNSHIP_FILE = 'national_cousub2020.txt'
NAME_SUFFIX = (r' (?:\(balance\)|(?:(?:consolidated|metropolitan|metro|unified|urban county) government|'
               r'city and borough|charter township|city|town|village|borough|township|municipality|plantation)'
               r'(?: \(balance\))?)$')
COUNTY_SUFFIX = r' (?:County|Parish|Census Area|City and Borough|Borough|Municipality|Municipio)$'


def read_census_file(directory, name):
    if directory:
        return (Path(directory) / name).read_text(encoding='utf-8')
    response = httpx.get(CENSUS_URL + name, timeout=120.0)
    response.raise_for_status()
    return response.content.decode('utf-8')


def get_places(text, name_column, class_pattern):
    """The counties of each named place whose Census class code, matches the pattern."""
    places = {}
    for row in csv.DictReader(io.StringIO(text), delimiter='|', quoting=csv.QUOTE_NONE):
        if re.fullmatch(class_pattern, row['CLASSFP']):
            name = re.sub(NAME_SUFFIX, '', row[name_column]).upper()
            county = re.sub(COUNTY_SUFFIX, '', row['COUNTYNAME'])
            places.setdefault(row['STATE'], {}).setdefault(name, set()).add(county)
    return places


def main():
    directory = sys.argv[1] if len(sys.argv) > 1 else None
    cities = get_places(read_census_file(directory, PLACE_FILE), 'PLACENAME', r'C\d')
    townships = get_places(read_census_file(directory, TOWNSHIP_FILE), 'COUSUBNAME', r'T\d')
    lines = ['"""The counties each city, town and township lies in, by state, from the Census Bureau\'s 2020 code',
             'files:',
             CENSUS_URL + PLACE_FILE, CENSUS_URL + TOWNSHIP_FILE, '',
             'Written by write-county-places.py. CITY_COUNTIES holds cities and other incorporated places,',
             'TOWNSHIP_COUNTIES townships and New England and New York towns; a name two townships share has the',
             'counties of both. parse_document.set_place_scopes reads them.', '"""']
    for table, places in (('CITY_COUNTIES', cities), ('TOWNSHIP_COUNTIES', townships)):
        lines += ['', '', f'{table} = {{']
        for state, by_name in sorted(places.items()):
            lines.append(f'    {state!r}: {{')
            for name, counties in sorted(by_name.items()):
                # A no-break space keeps 'Van Wert' on one line
                names = ', '.join(repr(county).replace(' ', '\u00a0') for county in sorted(counties))
                wrapped = textwrap.wrap(f'({names}{"," if len(counties) == 1 else ""}),', 96,
                                        break_long_words=False, break_on_hyphens=False)
                first, *rest = [line.replace('\u00a0', ' ') for line in wrapped]
                lines += [f'        {name!r}: {first}', *(f'            {line}' for line in rest)]
            lines.append('    },')
        lines.append('}')
    (Path(__file__).parent / 'county_places.py').write_text('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
