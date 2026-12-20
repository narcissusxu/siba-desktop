import json, collections, urllib.request, re
from pathlib import Path
D = Path(r'D:\code\pythonPlace\pro17SibaNews\_dev')
obj = json.loads((D/'members_all.json').read_text(encoding='utf-8'))
rows = obj['rows']
for key in ['status','gid','gname','tname','tid']:
    c = collections.Counter(str(r.get(key,'')) for r in rows)
    print(key, dict(c.most_common(40)))
print('keys', list(rows[0].keys()))
print('--- examples per status/tid ---')
seen = set()
for r in rows:
    k = (r.get('status'), r.get('gid'), r.get('tname'))
    if k not in seen and len(seen) < 35:
        seen.add(k)
        print(k, r.get('sname'), r.get('sid'), '|', r.get('experience','')[:260])
print('--- dup names ---')
names = collections.Counter(r.get('sname') for r in rows)
print({k:v for k,v in names.items() if v>1})
print('--- experience samples with graduation ---')
seen2 = 0
for r in rows:
    e = r.get('experience','')
    if any(w in e for w in ['毕业','退团','暂休','移籍','升格']) and seen2 < 12:
        if r.get('gid')=='10' or seen2<2:
            print(r.get('sname'), r.get('status'), r.get('tname'), '|', e[:400]); seen2+=1
print('--- unique experience separators ---')
print(collections.Counter(x for r in rows for x in re.findall(r'<[^>]+>', r.get('experience',''))).most_common(10))
print('--- last day/nonempty fields ---')
for k in rows[0]:
    print(k, sum(1 for r in rows if r.get(k)))
# test official news
UA={'User-Agent':'Mozilla/5.0','Referer':'https://www.snh48.com/'}
for name,url in [('news','https://api.snh48.com/m/getnews.php?callback=cb'),('news2','https://api.snh48.com/getnews.php?callback=cb'),('news3','https://api.snh48.com/m/getnewslist.php?callback=cb')]:
    try:
        raw=urllib.request.urlopen(urllib.request.Request(url,headers=UA),timeout=20).read().decode('utf-8','replace')
        print('###',name,len(raw),raw[:1300])
        (D/f'probe_{name}.txt').write_text(raw,encoding='utf-8')
    except Exception as e:
        print('###',name,'ERR',e)
