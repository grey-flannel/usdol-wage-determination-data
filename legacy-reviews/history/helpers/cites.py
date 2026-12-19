"""Whether each edit's cited source lines fall in the rate block of the identifier it changes: cites.py ST..."""
import json,glob,re,pathlib,sys
for st in sys.argv[1:]:
    for f in sorted(glob.glob(f'data/legacy-review/{st}/*.edits.json')):
        n=f.split('/')[-1][:-11]
        if '.part' in n: continue
        ed=json.load(open(f)); c=pathlib.Path(f.replace('.edits.','.confirm.'))
        miss=json.loads(c.read_text()).get('missed',[]) if c.exists() else []
        if not ed and not miss: continue
        src=pathlib.Path(f.replace('.edits.json','.source.txt')).read_text().split('\n')
        starts=[(i+1,m[1]) for i,l in enumerate(src) if (m:=re.match(r'\s*\*?\s*([A-Z]{2,}[A-Z0-9]*-[0-9]{3,4}(?:-[0-9]{3})?) ',l))]
        bad=[]
        for e in ed+miss:
            rid=e.get('match',{}).get('rate_identifier'); m=re.match(r'(\d+)',str(e.get('source_lines','')))
            if not (rid and m): bad.append(('no ref',rid,e.get('source_lines'))); continue
            a=int(m[1]); near=[r for s,r in starts if s<=a][-1:]+[r for s,r in starts if a<s<=a+3]
            if rid not in near: bad.append((rid,e['source_lines'],near))
        print(n,len(ed),len(miss),'REF?' if bad else 'ok',bad[:4])
