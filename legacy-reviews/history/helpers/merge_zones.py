"""Append NAME.zones.json to NAME.confirm.json's missed list once."""
import json
from pathlib import Path
W = Path('data/legacy-review/NE')
for z in sorted(W.glob('*.zones.json')):
    c = W / z.name.replace('.zones.', '.confirm.'); d = json.loads(c.read_text()); e = json.loads(z.read_text())
    assert not [x for x in json.loads((W / z.name.replace('.zones.', '.edits.')).read_text()) if x['match']['rate_identifier'].startswith('ELEC0265')], z
    d['missed'] = [x for x in d['missed'] if x not in e] + e
    c.write_text(json.dumps(d, indent=1) + '\n')
