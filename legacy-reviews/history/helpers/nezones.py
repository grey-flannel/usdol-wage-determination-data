"""NE ELEC0265 electrician zones (miles from the Lincoln main post office): drop the zones a county doesn't reach and
make a zone the county only partly lies in its area, with the parser's own distance table. Writes NAME.zones.json."""
import json, math, re, sys
from pathlib import Path
sys.path.insert(0, 'tools')
from parse_document import ZoneBand, get_zone_distances, is_within_zone, reaches_zone
from county_distances import BASE_POINTS
W = Path('data/legacy-review/NE')
point = next(p for p in BASE_POINTS if 'Lincoln' in str(p))
for f in sorted(W.glob('*.records.json')):
    name = f.name[:-13]; lines = (W / f'{name}.source.txt').read_text().split('\n')
    bands = {}
    for i, l in enumerate(lines, 1):
        if m := re.match(r'\s*(Zone (\d): (\d+)(?: to (\d+))? miles.*)', l):
            text = re.sub(r'\s+', ' ', m[1]).strip()
            if 'main Post Office in' in text and 'Lincoln' not in text: text += ' ' + lines[i].strip()
            bands[m[2]] = (ZoneBand(m[2], float(m[3]), float(m[4]) if m[4] else None, None, text), i)
    if not bands: continue
    edits, seen, kept = [], set(), {}
    for r in json.loads(f.read_text()):
        c = r['job']['classification']; county = r['location']['county']; area = r['location'].get('area')
        m = re.search(r'\(Zone (\d)\)', c)
        if not r['rate_identifier'].startswith('ELEC0265') or not m or (r['rate_identifier'], c, county) in seen: continue
        seen.add((r['rate_identifier'], c, county))
        band, line = bands[m[1]]; dist = get_zone_distances('NE', county, {point})
        match = {'rate_identifier': r['rate_identifier'], 'job.classification': c, 'location.county': county}
        span = f'{dist[0]:g} to {dist[1]:g} miles'
        base = {'source_lines': f'{line}', 'reason': f'{county} County lies {span} from the Lincoln main post office', 'basis': 'geography'}
        if not reaches_zone(dist, band):
            edits.append({'op': 'drop', 'match': match, **base})
        else:
            kept.setdefault(county, []).append(m[1])
            if not is_within_zone(dist, band):
                edits.append({'op': 'set', 'match': match, 'set': {'location.area': f'{area}, {band.text}' if area else band.text}, **base})
    (W / f'{name}.zones.json').write_text(json.dumps(edits, indent=1))
    print(name, kept, [e['set']['location.area'] for e in edits if e['op'] == 'set'], sum(e['op'] == 'drop' for e in edits))
