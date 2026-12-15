"""Write tools/county_distances.py: how far each county is from the base points that zone pay is measured from.

Usage: uv run tools/write-county-distances.py [CENSUS_DIRECTORY]

The county outlines are the Census Bureau's 2020 cartographic boundary file (1:500,000) and the base points come from
the Census Bureau too: the 2020 Gazetteer internal point of the place the source names, or, for a place too large for
its internal point to stand for the spot the source measures from (an equivalent radius of four miles or more), or
where the source prints an address, the Census Geocoder's match for an address of that spot. A geocoded point more
than the place's equivalent radius from its internal point fails the run, so a mistyped address can't move a base
point out of its town. With no argument the Census files are downloaded; CENSUS_DIRECTORY can hold them unzipped
(cb_2020_us_county_500k.shp and .dbf, 2020_Gaz_place_national.txt). Addresses are geocoded either way.

For each base point it writes, for every county of each state with a county within 150 miles of the point, the
nearest and farthest straight-line distance from the point to the county, in miles, rounded outward to a tenth.

For each list of base points in POINT_LISTS it also writes the farthest any spot of the county is from its nearest
point of the list, which the distances from the single points only bound: a county between two points can reach far
from each without any of it being far from both. It is measured on the outline, sampled every tenth of a mile, and at
the spots inside the county equally far from three points, the only places inside it where the distance can peak.
parse_document.add_zone_rows reads both tables.
"""

import csv
import io
import itertools
import math
import struct
import sys
import textwrap
import zipfile
from pathlib import Path

import httpx


COUNTY_URL = 'https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_county_500k.zip'
PLACE_URL = 'https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2020_Gazetteer/2020_Gaz_place_national.zip'
GEOCODER_URL = 'https://geocoding.geo.census.gov/geocoder/locations/onelineaddress'
EARTH_RADIUS_MILES = 3958.8
STATE_RADIUS_MILES = 150
GEOCODE_RADIUS_MILES = 4
SAMPLE_MILES = 0.1

# (key, state, Gazetteer place name, names the documents use for it, address or None, where the address comes from).
# The documents' names must each belong to one base point. Add a point when a new zone schedule names one.
BASE_POINTS = (
    ('PHOENIX AZ', 'AZ', 'Phoenix city', ('PHOENIX',), '200 W Washington St, Phoenix, AZ 85003',
     'Phoenix City Hall, half a block from the Central Ave. and Washington St. intersection and the old courthouse'),
    ('TUCSON AZ', 'AZ', 'Tucson city', ('TUCSON',), '255 W Alameda St, Tucson, AZ 85701', 'Tucson City Hall'),
    ('GALLUP NM', 'NM', 'Gallup city', ('GALLUP',), None, None),
    ('ASHLAND KY', 'KY', 'Ashland city', ('ASHLAND',), '1643 Greenup Ave, Ashland, KY 41101',
     'the union hall, as the documents give it'),
    ('LINCOLN NE', 'NE', 'Lincoln city', ('LINCOLN',), '700 R St, Lincoln, NE 68508', 'Lincoln main post office'),
    ('BOISE ID', 'ID', 'Boise City city', ('BOISE',), '304 N 8th St, Boise, ID 83702',
     'the post office, as the documents give it'),
    ('TWIN FALLS ID', 'ID', 'Twin Falls city', ('TWIN FALLS',), '253 2nd Ave W, Twin Falls, ID 83301',
     'the post office, as the documents give it'),
    ('POCATELLO ID', 'ID', 'Pocatello city', ('POCATELLO',), None, None),
    ('IDAHO FALLS ID', 'ID', 'Idaho Falls city', ('IDAHO FALLS',), '875 N Capital Ave, Idaho Falls, ID 83402',
     'the post office, as the documents give it'),
    ('LEWISTON ID', 'ID', 'Lewiston city', ('LEWISTON',), None, None),
    ('BILLINGS MT', 'MT', 'Billings city', ('BILLINGS',), None, None),
    ('BOZEMAN MT', 'MT', 'Bozeman city', ('BOZEMAN',), None, None),
    ('BUTTE MT', 'MT', 'Butte-Silver Bow (balance)', ('BUTTE',), '155 W Granite St, Butte, MT 59701',
     'the Butte-Silver Bow courthouse'),
    ('GREAT FALLS MT', 'MT', 'Great Falls city', ('GREAT FALLS',), None, None),
    ('HELENA MT', 'MT', 'Helena city', ('HELENA',), None, None),
    ('KALISPELL MT', 'MT', 'Kalispell city', ('KALISPELL',), None, None),
    ('MISSOULA MT', 'MT', 'Missoula city', ('MISSOULA',), None, None),
    ('ALBANY OR', 'OR', 'Albany city', ('ALBANY',), None, None),
    ('ASTORIA OR', 'OR', 'Astoria city', ('ASTORIA',), None, None),
    ('BAKER CITY OR', 'OR', 'Baker City city', ('BAKER CITY', 'BAKER'), None, None),
    ('BEND OR', 'OR', 'Bend city', ('BEND',), None, None),
    ('BROOKINGS OR', 'OR', 'Brookings city', ('BROOKINGS',), None, None),
    ('BURNS OR', 'OR', 'Burns city', ('BURNS',), None, None),
    ('COOS BAY OR', 'OR', 'Coos Bay city', ('COOS BAY',), None, None),
    ('CORVALLIS OR', 'OR', 'Corvallis city', ('CORVALLIS',), None, None),
    ('EUGENE OR', 'OR', 'Eugene city', ('EUGENE',), None, None),
    ('GRANTS PASS OR', 'OR', 'Grants Pass city', ('GRANTS PASS',), None, None),
    ('HERMISTON OR', 'OR', 'Hermiston city', ('HERMISTON',), None, None),
    ('HOOD RIVER OR', 'OR', 'Hood River city', ('HOOD RIVER',), None, None),
    ('KLAMATH FALLS OR', 'OR', 'Klamath Falls city', ('KLAMATH FALLS',), None, None),
    ('LA GRANDE OR', 'OR', 'La Grande city', ('LA GRANDE', 'LAGRANDE'), None, None),
    ('LAKEVIEW OR', 'OR', 'Lakeview town', ('LAKEVIEW',), None, None),
    ('MADRAS OR', 'OR', 'Madras city', ('MADRAS',), None, None),
    ('MCMINNVILLE OR', 'OR', 'McMinnville city', ('MCMINNVILLE',), None, None),
    ('MEDFORD OR', 'OR', 'Medford city', ('MEDFORD',), None, None),
    ('NEWPORT OR', 'OR', 'Newport city', ('NEWPORT',), None, None),
    ('ONTARIO OR', 'OR', 'Ontario city', ('ONTARIO',), None, None),
    ('OREGON CITY OR', 'OR', 'Oregon City city', ('OREGON CITY',), None, None),
    ('PENDLETON OR', 'OR', 'Pendleton city', ('PENDLETON',), None, None),
    ('PORT ORFORD OR', 'OR', 'Port Orford city', ('PORT ORFORD',), None, None),
    ('PORTLAND OR', 'OR', 'Portland city', ('PORTLAND',), '1221 SW 4th Ave, Portland, OR 97204',
     'Portland City Hall'),
    ('REEDSPORT OR', 'OR', 'Reedsport city', ('REEDSPORT',), None, None),
    ('ROSEBURG OR', 'OR', 'Roseburg city', ('ROSEBURG',), None, None),
    ('SALEM OR', 'OR', 'Salem city', ('SALEM',), None, None),
    ('SEASIDE OR', 'OR', 'Seaside city', ('SEASIDE',), None, None),
    ('THE DALLES OR', 'OR', 'The Dalles city', ('THE DALLES',), None, None),
    ('TILLAMOOK OR', 'OR', 'Tillamook city', ('TILLAMOOK',), None, None),
    ('ABERDEEN WA', 'WA', 'Aberdeen city', ('ABERDEEN',), None, None),
    ('ANACORTES WA', 'WA', 'Anacortes city', ('ANACORTES',), None, None),
    ('BELLEVUE WA', 'WA', 'Bellevue city', ('BELLEVUE',), None, None),
    ('BELLINGHAM WA', 'WA', 'Bellingham city', ('BELLINGHAM',), None, None),
    ('BINGEN WA', 'WA', 'Bingen city', ('BINGEN',), None, None),
    ('BREMERTON WA', 'WA', 'Bremerton city', ('BREMERTON',), None, None),
    ('CENTRALIA WA', 'WA', 'Centralia city', ('CENTRALIA',), None, None),
    ('CHELAN WA', 'WA', 'Chelan city', ('CHELAN',), None, None),
    ('EVERETT WA', 'WA', 'Everett city', ('EVERETT',), None, None),
    ('GOLDENDALE WA', 'WA', 'Goldendale city', ('GOLDENDALE',), None, None),
    ('KENT WA', 'WA', 'Kent city', ('KENT',), None, None),
    ('LONGVIEW WA', 'WA', 'Longview city', ('LONGVIEW',), None, None),
    ('MOUNT VERNON WA', 'WA', 'Mount Vernon city', ('MOUNT VERNON', 'MT. VERNON', 'MT VERNON'), None, None),
    ('OLYMPIA WA', 'WA', 'Olympia city', ('OLYMPIA',), None, None),
    ('PASCO WA', 'WA', 'Pasco city', ('PASCO',), None, None),
    ('PORT ANGELES WA', 'WA', 'Port Angeles city', ('PORT ANGELES', 'PT. ANGELES', 'PT ANGELES'), None, None),
    ('PORT TOWNSEND WA', 'WA', 'Port Townsend city', ('PORT TOWNSEND', 'PT. TOWNSEND', 'PT TOWNSEND'), None, None),
    ('RAYMOND WA', 'WA', 'Raymond city', ('RAYMOND',), None, None),
    ('SEATTLE WA', 'WA', 'Seattle city', ('SEATTLE',), '600 4th Ave, Seattle, WA 98104', 'Seattle City Hall'),
    ('SHELTON WA', 'WA', 'Shelton city', ('SHELTON',), None, None),
    ('SPOKANE WA', 'WA', 'Spokane city', ('SPOKANE',), '904 W Riverside Ave, Spokane, WA 99201',
     'Spokane main post office'),
    ('SUNNYSIDE WA', 'WA', 'Sunnyside city', ('SUNNYSIDE',), None, None),
    ('TACOMA WA', 'WA', 'Tacoma city', ('TACOMA',), '747 Market St, Tacoma, WA 98402', 'Tacoma City Hall'),
    ('VANCOUVER WA', 'WA', 'Vancouver city', ('VANCOUVER',), None, None),
    ('WENATCHEE WA', 'WA', 'Wenatchee city', ('WENATCHEE',), None, None),
    ('YAKIMA WA', 'WA', 'Yakima city', ('YAKIMA',), None, None),
)

# The lists of base points the documents' zone schedules measure from, where they name more than one. A schedule with a
# list that isn't here is priced by the bound the single points give, so add the list when a new one appears.
POINT_LISTS = (
    ('PHOENIX AZ', 'TUCSON AZ'),
    ('LEWISTON ID', 'PASCO WA', 'SPOKANE WA'),
    ('LEWISTON ID', 'PASCO WA', 'SPOKANE WA', 'WENATCHEE WA'),
    ('BOISE ID', 'IDAHO FALLS ID', 'POCATELLO ID', 'TWIN FALLS ID'),
    ('BILLINGS MT', 'BOZEMAN MT', 'BUTTE MT', 'GREAT FALLS MT', 'HELENA MT', 'KALISPELL MT', 'MISSOULA MT'),
    ('ASTORIA OR', 'HOOD RIVER OR', 'PORTLAND OR', 'SEASIDE OR', 'THE DALLES OR', 'TILLAMOOK OR'),
    ('GRANTS PASS OR', 'KLAMATH FALLS OR', 'MEDFORD OR', 'ROSEBURG OR'),
    ('ALBANY OR', 'ASTORIA OR', 'BAKER CITY OR', 'BEND OR', 'BURNS OR', 'COOS BAY OR', 'EUGENE OR', 'GRANTS PASS OR',
     'HERMISTON OR', 'KLAMATH FALLS OR', 'MEDFORD OR', 'PENDLETON OR', 'PORTLAND OR', 'ROSEBURG OR', 'SALEM OR',
     'THE DALLES OR'),
    ('ALBANY OR', 'ASTORIA OR', 'BAKER CITY OR', 'BEND OR', 'BINGEN WA', 'BROOKINGS OR', 'BURNS OR', 'COOS BAY OR',
     'CORVALLIS OR', 'EUGENE OR', 'GOLDENDALE WA', 'GRANTS PASS OR', 'HERMISTON OR', 'HOOD RIVER OR',
     'KLAMATH FALLS OR', 'LA GRANDE OR', 'LAKEVIEW OR', 'LONGVIEW WA', 'MADRAS OR', 'MCMINNVILLE OR', 'MEDFORD OR',
     'NEWPORT OR', 'ONTARIO OR', 'OREGON CITY OR', 'PENDLETON OR', 'PORT ORFORD OR', 'PORTLAND OR', 'REEDSPORT OR',
     'ROSEBURG OR', 'SALEM OR', 'THE DALLES OR', 'TILLAMOOK OR', 'VANCOUVER WA'),
    ('BEND OR', 'CORVALLIS OR', 'EUGENE OR', 'MEDFORD OR', 'PORTLAND OR', 'SALEM OR', 'THE DALLES OR',
     'VANCOUVER WA'),
    ('ASTORIA OR', 'LONGVIEW WA', 'THE DALLES OR', 'VANCOUVER WA'),
    ('CENTRALIA WA', 'OLYMPIA WA', 'TACOMA WA'),
    ('ABERDEEN WA', 'BELLINGHAM WA', 'BREMERTON WA', 'CENTRALIA WA', 'CHELAN WA', 'EVERETT WA', 'KENT WA',
     'MOUNT VERNON WA', 'OLYMPIA WA', 'PORT ANGELES WA', 'PORT TOWNSEND WA', 'SEATTLE WA', 'SHELTON WA',
     'SUNNYSIDE WA', 'TACOMA WA', 'WENATCHEE WA', 'YAKIMA WA'),
    ('ABERDEEN WA', 'ANACORTES WA', 'BELLEVUE WA', 'BELLINGHAM WA', 'BREMERTON WA', 'CENTRALIA WA', 'EVERETT WA',
     'KENT WA', 'MOUNT VERNON WA', 'OLYMPIA WA', 'PORT ANGELES WA', 'PORT TOWNSEND WA', 'RAYMOND WA', 'SEATTLE WA',
     'SHELTON WA', 'TACOMA WA'),
    ('ABERDEEN WA', 'BELLINGHAM WA', 'BREMERTON WA', 'CENTRALIA WA', 'EVERETT WA', 'KENT WA', 'MOUNT VERNON WA',
     'OLYMPIA WA', 'PORT ANGELES WA', 'PORT TOWNSEND WA', 'SEATTLE WA', 'SHELTON WA', 'TACOMA WA'),
    ('ABERDEEN WA', 'BELLINGHAM WA', 'BREMERTON WA', 'EVERETT WA', 'KENT WA', 'MOUNT VERNON WA', 'PORT ANGELES WA',
     'PORT TOWNSEND WA', 'SEATTLE WA', 'SHELTON WA', 'WENATCHEE WA', 'YAKIMA WA'),
    ('ABERDEEN WA', 'BELLINGHAM WA', 'BREMERTON WA', 'EVERETT WA', 'KENT WA', 'MOUNT VERNON WA', 'PORT ANGELES WA',
     'PORT TOWNSEND WA', 'SHELTON WA', 'WENATCHEE WA', 'YAKIMA WA'),
)


def read_census_file(directory, url, name):
    if directory:
        return (Path(directory) / name).read_bytes()
    response = httpx.get(url, timeout=120.0)
    response.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        return archive.read(name)


def read_dbf(data):
    count, header_length, record_length = struct.unpack('<IHH', data[4:12])
    fields, offset = [], 32
    while data[offset] != 0x0D:
        fields.append((data[offset:offset + 11].split(b'\0')[0].decode(), data[offset + 16]))
        offset += 32
    records = []
    for index in range(count):
        start = header_length + index * record_length + 1
        record = {}
        for name, length in fields:
            record[name] = data[start:start + length].decode('utf-8').strip()
            start += length
        records.append(record)
    return records


def read_shp_polygons(data):
    """Each record's rings as lists of (longitude, latitude)."""
    polygons, offset = [], 100
    while offset < len(data):
        _, length = struct.unpack('>II', data[offset:offset + 8])
        content = data[offset + 8:offset + 8 + length * 2]
        offset += 8 + length * 2
        shape_type = struct.unpack('<i', content[:4])[0]
        if shape_type != 5:
            raise ValueError(f'Unexpected shape type {shape_type}')
        num_parts, num_points = struct.unpack('<ii', content[36:44])
        parts = list(struct.unpack(f'<{num_parts}i', content[44:44 + 4 * num_parts])) + [num_points]
        start = 44 + 4 * num_parts
        points = list(struct.iter_unpack('<2d', content[start:start + 16 * num_points]))
        polygons.append([points[parts[i]:parts[i + 1]] for i in range(num_parts)])
    return polygons


def project(latitude, longitude, point):
    """A point on the azimuthal equidistant plane centered on point, in miles: its distance from the center is
    exact."""
    lat1, lon1, lat2, lon2 = map(math.radians, (point[0], point[1], latitude, longitude))
    delta = lon2 - lon1
    cosine = math.sin(lat1) * math.sin(lat2) + math.cos(lat1) * math.cos(lat2) * math.cos(delta)
    distance = EARTH_RADIUS_MILES * math.acos(max(-1.0, min(1.0, cosine)))
    bearing = math.atan2(math.sin(delta) * math.cos(lat2),
                         math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(delta))
    return distance * math.sin(bearing), distance * math.cos(bearing)


def segment_distance(a, b):
    """Distance from the origin to the segment a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    t = 0.0 if not length else max(0.0, min(1.0, -(a[0] * dx + a[1] * dy) / length))
    return math.hypot(a[0] + t * dx, a[1] + t * dy)


def get_county_distances(rings, point):
    """The nearest and farthest distance from point to the county, 0 nearest when the point is inside it."""
    inside, nearest, farthest = False, math.inf, 0.0
    for ring in rings:
        projected = [project(latitude, longitude, point) for longitude, latitude in ring]
        for a, b in zip(projected, projected[1:] + projected[:1], strict=True):
            if (a[1] > 0) != (b[1] > 0) and a[0] + (0 - a[1]) * (b[0] - a[0]) / (b[1] - a[1]) > 0:
                inside = not inside
            nearest = min(nearest, segment_distance(a, b))
            farthest = max(farthest, math.hypot(*a))
    return (0.0 if inside else nearest), farthest


def to_vector(latitude, longitude):
    latitude, longitude = math.radians(latitude), math.radians(longitude)
    return (math.cos(latitude) * math.cos(longitude), math.cos(latitude) * math.sin(longitude), math.sin(latitude))


def get_nearest_distance(vector, points):
    """Distance from a spot to the nearest of the points, all unit vectors."""
    return 2 * EARTH_RADIUS_MILES * math.asin(min(1.0, min(math.dist(vector, point) for point in points) / 2))


def get_equidistant_spots(points):
    """The (latitude, longitude) of each spot whose three nearest points are equally far from it."""
    spots = []
    for a, b, c in itertools.combinations(points, 3):
        u, v = [j - i for i, j in zip(a, b, strict=True)], [j - i for i, j in zip(a, c, strict=True)]
        normal = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        length = math.hypot(*normal)
        if not length:
            continue
        sign = math.copysign(length, sum(i * j for i, j in zip(normal, a, strict=True)))
        spot = tuple(i / sign for i in normal)
        if min(math.dist(spot, point) for point in points) > math.dist(spot, a) - 1e-9:
            spots.append((math.degrees(math.asin(spot[2])), math.degrees(math.atan2(spot[1], spot[0]))))
    return spots


def is_inside(rings, latitude, longitude):
    inside = False
    for ring in rings:
        for (x1, y1), (x2, y2) in itertools.pairwise(ring):
            if (y1 > latitude) != (y2 > latitude) and x1 + (latitude - y1) * (x2 - x1) / (y2 - y1) > longitude:
                inside = not inside
    return inside


def get_farthest_distance(rings, points, spots):
    """The farthest any spot of the county is from the nearest of the points."""
    farthest = max((get_nearest_distance(to_vector(*spot), points) for spot in spots if is_inside(rings, *spot)),
                   default=0.0)
    for ring in rings:
        for (x1, y1), (x2, y2) in itertools.pairwise(ring):
            length = EARTH_RADIUS_MILES * math.dist(to_vector(y1, x1), to_vector(y2, x2))
            steps = math.ceil(length / SAMPLE_MILES) or 1
            for step in range(steps):
                spot = to_vector(y1 + (y2 - y1) * step / steps, x1 + (x2 - x1) * step / steps)
                farthest = max(farthest, get_nearest_distance(spot, points))
    return farthest


def geocode(address):
    response = httpx.get(GEOCODER_URL, params={'address': address, 'benchmark': 'Public_AR_Current',
                                               'format': 'json'}, timeout=60.0)
    response.raise_for_status()
    matches = response.json()['result']['addressMatches']
    if not matches:
        raise ValueError(f'The Census Geocoder has no match for {address}')
    return matches[0]['coordinates']['y'], matches[0]['coordinates']['x']


def get_base_point(entry, places):
    _, state, place, _, address, address_source = entry
    row = places.get((state, place))
    if row is None:
        raise ValueError(f'No Gazetteer place {place}, {state}')
    internal_point = float(row['INTPTLAT']), float(row['INTPTLONG'])
    radius = math.sqrt(float(row['ALAND_SQMI']) / math.pi)
    if not address:
        if radius >= GEOCODE_RADIUS_MILES:
            raise ValueError(f'{place}, {state} is too large for its internal point: give an address')
        return internal_point, f'Census 2020 Gazetteer internal point of {place}, {state}'
    point = geocode(address)
    offset = math.hypot(*project(*point, internal_point))
    if offset > max(radius, 1.0):
        raise ValueError(f'{address} is {offset:.1f} miles from the internal point of {place}, {state}')
    return point, f'Census Geocoder match for {address} ({address_source})'


def main():
    directory = sys.argv[1] if len(sys.argv) > 1 else None
    counties = read_dbf(read_census_file(directory, COUNTY_URL, 'cb_2020_us_county_500k.dbf'))
    polygons = read_shp_polygons(read_census_file(directory, COUNTY_URL, 'cb_2020_us_county_500k.shp'))
    place_text = read_census_file(directory, PLACE_URL, '2020_Gaz_place_national.txt').decode('utf-8')
    reader = csv.DictReader(io.StringIO(place_text), delimiter='\t')
    places = {(row['USPS'].strip(), row['NAME'].strip()): {k.strip(): v.strip() for k, v in row.items()}
              for row in reader}
    names = [name for entry in BASE_POINTS for name in entry[3]]
    if len(names) != len(set(names)):
        raise ValueError('A document name belongs to more than one base point')
    lines = ['"""How far each county is from the base points zone pay is measured from, in straight-line miles.', '',
             'Written by write-county-distances.py from the Census Bureau\'s 2020 county boundaries (1:500,000)',
             'and its Gazetteer places and Geocoder. BASE_POINTS gives each point\'s latitude, longitude and source;',
             'BASE_POINT_NAMES the names the documents use for them; COUNTY_DISTANCES, by point and state, the nearest',
             'and farthest distance to each county of every state with a county within 150 miles of the point, by',
             'its Census name; FARTHEST_DISTANCES, by list of points and state, the farthest any spot of the county is',
             'from its nearest point. parse_document.add_zone_rows reads them.', '"""', '', '', 'BASE_POINTS = {']
    points = {}
    for entry in BASE_POINTS:
        point, source = get_base_point(entry, places)
        points[entry[0]] = point
        parts = textwrap.wrap(source, 100, drop_whitespace=False)
        lines += [f'    {entry[0]!r}: ({point[0]:.6f}, {point[1]:.6f},']
        lines += [f'        {part!r}' for part in parts[:-1]] + [f'        {parts[-1]!r}),']
    lines += ['}', '', 'BASE_POINT_NAMES = {']
    lines += [f'    {name!r}: {entry[0]!r},' for entry in BASE_POINTS for name in entry[3]]
    lines += ['}', '', 'COUNTY_DISTANCES = {']
    states = {}
    for key, point in points.items():
        distances = {}
        for county, rings in zip(counties, polygons, strict=True):
            nearest, farthest = get_county_distances(rings, point)
            distances.setdefault(county['STUSPS'], {})[county['NAME']] = (
                math.floor(nearest * 10) / 10, math.ceil(farthest * 10) / 10)
        lines.append(f'    {key!r}: {{')
        for state, by_county in sorted(distances.items()):
            if min(nearest for nearest, _ in by_county.values()) <= STATE_RADIUS_MILES:
                states.setdefault(key, set()).add(state)
                lines.append(f'        {state!r}: {{')
                lines += [f'            {name!r}: {value!r},' for name, value in sorted(by_county.items())]
                lines.append('        },')
        lines.append('    },')
    lines += ['}', '', 'FARTHEST_DISTANCES = {']
    for keys in POINT_LISTS:
        vectors = [to_vector(*points[key]) for key in keys]
        spots = get_equidistant_spots(vectors)
        near_states = set().union(*(states[key] for key in keys))
        distances = {}
        for county, rings in zip(counties, polygons, strict=True):
            if county['STUSPS'] in near_states:
                farthest = get_farthest_distance(rings, vectors, spots)
                distances.setdefault(county['STUSPS'], {})[county['NAME']] = math.ceil(farthest * 10) / 10
        lines += ['    frozenset({'] + [f'        {key!r},' for key in sorted(keys)] + ['    }): {']
        for state, by_county in sorted(distances.items()):
            lines.append(f'        {state!r}: {{')
            lines += [f'            {name!r}: {value!r},' for name, value in sorted(by_county.items())]
            lines.append('        },')
        lines.append('    },')
    lines.append('}')
    (Path(__file__).parent / 'county_distances.py').write_text('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
