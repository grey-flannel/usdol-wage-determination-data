"""MT TEAM0190 water truck zones (miles from the city center of seven cities), priced as the flat parser prices them:
the printed ZONE A row for the counties zone A reaches, and a copy per farther zone. Writes NAME.zones.json."""
import json, re, sys
from pathlib import Path
sys.path.insert(0, 'tools')
import parse_document as p
W = Path('data/legacy-review/MT')
for f in sorted(W.glob('*.records.json')):
    name = f.name[:-13]; lines = (W / f'{name}.source.txt').read_text().split('\n')
    at = next((i for i, l in enumerate(lines) if re.match(r'\s*ZONE B \(30-60 miles', l)), None)
    if at is None: continue
    end = next(i for i in range(at, len(lines)) if 'MISSOULA' in lines[i])
    _, bands, points = p.read_zones(re.sub(r'\s+', ' ', ' '.join(lines[at:end + 1])).strip())
    bands = p.complete_zone_bands(bands); assert len(points) == 7 and [b.label for b in bands] == ['A', 'B', 'C']
    edits, shown = [], {}
    for r in json.loads(f.read_text()):
        if not r['rate_identifier'].startswith('TEAM0190'): continue
        c, county, area = r['job']['classification'], r['location']['county'], r['location'].get('area'); assert 'ZONE A' in c, c
        dist = p.get_zone_distances('MT', county, points); reached = [b for b in bands if p.reaches_zone(dist, b)]
        shown[county] = (dist, ''.join(b.label for b in reached))
        base = {'source_lines': f'{at + 1}-{end + 1}', 'reason': f'{county} County is {dist[0]:g} to {dist[1]:g} miles from the nearest listed city', 'basis': 'geography'}
        m = {'rate_identifier': r['rate_identifier'], 'job.classification': c, 'location.county': county}
        fields = []
        for b in reached:
            g = {}
            if len(reached) > 1: g['location.area'] = f'{area}, {b.text}' if area else b.text
            if b.premium[1]:
                g['wage.rate'] = p.add_zone_premium(r['wage']['rate'], b.premium); g['job.classification'] = c.replace('ZONE A', f'ZONE {b.label}')
            fields.append(g)
        if fields[1:]: edits.append({'op': 'add', 'match': m, 'each': fields[1:], **base})
        if fields[0]: edits.append({'op': 'set', 'match': m, 'set': fields[0], **base})
    (W / f'{name}.zones.json').write_text(json.dumps(edits, indent=1))
    print(name, shown, len(edits)); last = edits
print(json.dumps(last[:2], indent=1))
