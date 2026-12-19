"""OR20260081.0's dredging zones are road miles from Portland City Hall. A road is never shorter than the straight line,
so a county past a zone's outer limit in a straight line is certainly outside it: drop those rows, and give a county
more than one zone can reach the zone as its area. Writes NAME.zones.json."""
import json, sys
from pathlib import Path
sys.path.insert(0, 'tools')
import parse_document as p
W = Path('data/legacy-review/OR'); name = 'OR20260081.0'
pts = p.find_base_points('PORTLAND CITY HALL'); tol = p.ZONE_TOLERANCE_MILES
text = {'A': 'ZONE A - All jobs or projects located within 30 road miles of Portland City Hall', 'B': 'ZONE B - Over 30-60 road miles from Portland City Hall', 'C': 'ZONE C - Over 60 road miles from Portland City Hall'}
limit = {'A': 30, 'B': 60, 'C': float('inf')}; edits, shown = [], {}
for r in json.loads((W / f'{name}.records.json').read_text()):
    c = r['job']['classification']; county = r['location']['county']
    if not c.startswith('Dredging: (ZONE '): print('other', c); continue
    z = c[16]; near = p.get_zone_distances('OR', county, pts)[0]
    reach = [x for x in 'ABC' if near - tol <= limit[x]]; shown[county] = (near, reach)
    e = {'match': {'rate_identifier': r['rate_identifier'], 'job.classification': c, 'location.county': county}, 'source_lines': '43-48', 'basis': 'geography',
         'reason': f'{county} County is at least {near:g} miles from Portland in a straight line, and road miles are no shorter'}
    if z not in reach: edits.append({'op': 'drop', **e})
    elif len(reach) > 1: edits.append({'op': 'set', 'set': {'location.area': text[z]}, **e})
print(shown); json.dump(edits, open(W / f'{name}.zones.json', 'w'), indent=1); print(len(edits), sum(e['op'] == 'drop' for e in edits))
