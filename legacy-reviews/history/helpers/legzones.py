"""legzones.py ST [NAME ...] [--merge]: price straight-line zone pay in legacy records as the flat parser does.

For each document of the state with a confirm file (or the names given), reads its records after the effective edits,
and splits every record whose zone text the parser can measure (read_zones, get_premium_bands) with
split_zone_premium_row, one county at a time: the first zone the county reaches is a `set` on the record, each farther
one an `add`. Writes NAME.zones.json; with --merge also replaces the zone edits in NAME.confirm.json's missed list
(or NAME.edits.json when there is no confirm file, as for a carried sibling). Rows of a block that prices a zone per
row are left alone and reported, since none were seen when this was written.
"""
import json, re, sys
from pathlib import Path

sys.path.insert(0, 'tools')
import parse_document as p  # noqa: E402
from review_edits import apply_edits  # noqa: E402
from review_files import read_effective_edits, read_working  # noqa: E402

TAG = 'Zone pay measured from '
st, names = sys.argv[1], [a for a in sys.argv[2:] if not a.startswith('--')]
W = Path(f'data/legacy-review/{st}')
if not names:
    names = sorted(f.name[:-13] for f in W.glob('*.confirm.json'))


def block_lines(lines, rid):
    start = next(i for i, l in enumerate(lines) if l.strip().startswith(rid))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith('-' * 64)), len(lines))
    while not lines[end - 1].strip():
        end -= 1
    return f'{start + 1}-{end}'


for name in names:
    edits = [e for e in read_effective_edits(name) if not e.get('reason', '').startswith(TAG)]
    records = [r for _, r in apply_edits(read_working(name, 'records.json'), edits)]
    lines = (W / f'{name}.source.txt').read_text().split('\n')
    by_block = {}
    for r in records:
        by_block.setdefault(r['rate_identifier'], set()).add(f"{r['job']['classification']} {r.get('notes') or ''}")
    out, report = [], {}
    for r in records:
        rid = r['rate_identifier']
        reading = p.read_zones(f"{r['job']['classification']} {r.get('notes') or ''}")
        bands = p.get_premium_bands(reading)
        if not bands:
            continue
        _, _, own = p.get_block_zones([p.read_zones(t) for t in sorted(by_block[rid])])
        if len({z for z in own if z}) >= 2:
            report.setdefault('SKIPPED per-zone block', set()).add(rid)
            continue
        county, area = r['location']['county'], r['location'].get('area')
        row = p.JobWage(rid, r['survey_date'], dict(r['job']), dict(r['wage']), r.get('notes'),
                        frozenset([county]), areas={county: area} if area else None)
        rows = p.split_zone_premium_row(st, row, [county], bands, reading[2], reading[0] and f'ZONE {reading[0]}')
        if len(rows) == 1 and rows[0] is row:
            continue
        fields = []
        for z in rows:
            f = {}
            if z.job['classification'] != r['job']['classification']:
                f['job.classification'] = z.job['classification']
            if z.wage['rate'] != r['wage']['rate']:
                f['wage.rate'] = z.wage['rate']
            new_area = (z.areas or {}).get(county)
            if new_area != area:
                f['location.area'] = new_area
            fields.append(f)
        dist = p.get_zone_distances(st, county, reading[2])
        points = ', '.join(sorted(reading[2]))
        base = {'source_lines': block_lines(lines, rid), 'basis': 'geography',
                'reason': f'{TAG}{points}: {county} County lies {dist[0]:g} to {dist[1]:g} miles from the nearest'}
        m = {'rate_identifier': rid, 'job.classification': r['job']['classification'], 'location.county': county,
             'construction_type': r['construction_type'], 'wage.rate': r['wage']['rate']}
        if area:
            m['location.area'] = area
        if fields[1:]:
            out.append({'op': 'add', 'match': m, 'each': fields[1:], **base})
        if fields[0]:
            out.append({'op': 'set', 'match': m, 'set': fields[0], **base})
        report.setdefault(rid, {})[county] = ''.join(z.job['classification'][-2] if z.wage['rate'] != r['wage']['rate'] else '1' for z in rows)
    (W / f'{name}.zones.json').write_text(json.dumps(out, indent=1) + '\n')
    print(name, len(out), {k: (sorted(v) if isinstance(v, set) else v) for k, v in report.items()})
    if '--merge' in sys.argv:
        target = W / f'{name}.confirm.json'
        if target.exists():
            d = json.loads(target.read_text())
            d['missed'] = [e for e in d['missed'] if not e.get('reason', '').startswith(TAG)] + out
        else:
            target = W / f'{name}.edits.json'
            d = [e for e in json.loads(target.read_text()) if not e.get('reason', '').startswith(TAG)] + out
        target.write_text(json.dumps(d, indent=1) + '\n')
