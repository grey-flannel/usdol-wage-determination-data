"""groups.py ST SIZE ...: write each state's documents awaiting a first read to groups.txt, SIZE at most to a line.
groups.py check ST1 OH3: which of a group's files are missing, and how many edits each has."""
import glob, json, pathlib, sys
W = pathlib.Path('data/legacy-review'); G = W / 'groups.txt'
def read(): return {l.split(': ')[0]: l.split(': ')[1].split(', ') for l in G.read_text().split('\n') if l}
if sys.argv[1] == 'check':
    g = read()
    for k in sys.argv[2:]:
        out = []
        for n in g[k]:
            e, c = W / n[:2] / f'{n}.edits.json', W / n[:2] / f'{n}.confirm.json'
            a = len(json.loads(e.read_text())) if e.exists() else '-'
            d = json.loads(c.read_text()) if c.exists() else None
            out.append(f'{n[6:]}:{a}' + (f'/m{len(d["missed"])}' if d else ''))
        print(k, ' '.join(out))
else:
    lines = []
    for st, k in zip(sys.argv[1::2], map(int, sys.argv[2::2])):
        n = sorted(f.split('/')[-1][:-11] for f in glob.glob(f'{W}/{st}/*.source.txt')); n = [x for x in n if x != 'OH20260001.0']
        g = -(-len(n) // k)
        lines += [f'{st}{i + 1}: ' + ', '.join(n[i * len(n) // g:(i + 1) * len(n) // g]) for i in range(g)]
    G.write_text('\n'.join(lines) + '\n')
