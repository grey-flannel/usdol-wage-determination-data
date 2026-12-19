"""OR20260001.1's straight-line zone schedules (ELEC0048, ELEC0659, LABO0737, TEAM0037), priced as the flat parser
prices them: a copy of each row per zone its county reaches, at the rate plus the premium. Writes NAME.zones.json."""
import json, re, sys
from pathlib import Path
sys.path.insert(0, 'tools')
import parse_document as p
W = Path('data/legacy-review/OR'); name = 'OR20260001.1'
BLOCKS = {'ELEC0048-006': '65-81', 'ELEC0659-004': '129-140', 'LABO0737-008': '569-595', 'TEAM0037-004': '737-765'}
lines = (W / f'{name}.source.txt').read_text().split('\n')
recs = json.loads((W / f'{name}.records.json').read_text())
edits, shown = [], {}
for ident, span in BLOCKS.items():
    a, b = map(int, span.split('-'))
    text = re.sub(r'\s+', ' ', ' '.join(lines[a - 1:b])).strip()
    label, bands, points = p.read_zones(text)
    bands = p.complete_zone_bands(dict(bands) if isinstance(bands, dict) else {x.label: x for x in bands})
    print(ident, sorted(str(x) for x in points)); [print('   ', x) for x in bands]
    for r in recs:
        if r['rate_identifier'] != ident: continue
        c, county, area = r['job']['classification'], r['location']['county'], r['location'].get('area')
        dist = p.get_zone_distances('OR', county, points)
        reached = [x for x in bands if p.reaches_zone(dist, x)]
        shown.setdefault((ident, county), (dist, [x.label for x in reached], area))
        base = {'source_lines': span, 'reason': f'{county} County is {dist[0]:g} to {dist[1]:g} miles from the nearest base point', 'basis': 'geography'}
        m = {'rate_identifier': ident, 'job.classification': c, 'location.county': county}
        fields = []
        for x in reached:
            f = {}
            if len(reached) > 1: f['location.area'] = f'{area}, {x.text}' if area else x.text
            if x.premium[1]:
                f['wage.rate'] = p.add_zone_premium(r['wage']['rate'], x.premium)
                f['job.classification'] = f'{c} (ZONE {x.label})' if x.label else f'{c} (ZONE PAY)'
            fields.append(f)
        # copies first, from the untouched printed row; then the printed row becomes the lowest zone reached
        if fields[1:]: edits.append({'op': 'add', 'match': m, 'each': fields[1:], **base})
        if fields[0]: edits.append({'op': 'set', 'match': m, 'set': fields[0], **base})
for k, v in shown.items(): print(*k, *v)
json.dump(edits, open(W / f'{name}.zones.json', 'w'), indent=1, default=str); print(len(edits), sum(len(e.get('each', [])) for e in edits))
