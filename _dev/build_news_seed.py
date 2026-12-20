"""Fetch an honest offline snapshot of currently indexed public news."""
import sys, json, time, pathlib
from concurrent.futures import ThreadPoolExecutor, as_completed
ROOT = pathlib.Path(r'D:\code\pythonPlace\pro17SibaNews')
sys.path.insert(0, str(ROOT))
from siba_news.collectors import build_queries, fetch_bing_query, MemberMatcher, is_relevant, prepare_item, extract_og_image
from siba_news.filter_engine import FilterEngine
from siba_news.config import DEFAULT_RULES
members = json.loads((ROOT/'assets/seed/members_snapshot.json').read_text(encoding='utf-8'))['members']
for i, m in enumerate(members, 1): m['id'] = i
matcher = MemberMatcher(members)
rules = [dict(id=i+1, name=r[0], rule_type=r[1], pattern=r[2], enabled=r[3], note=r[4]) for i, r in enumerate(DEFAULT_RULES)]
engine = FilterEngine(rules, [])
qs = build_queries()
def fetch(spec):
    q, hint = spec
    try: return fetch_bing_query(q, hint, timeout=20)
    except Exception as e: return [{'__error__': str(e), 'query': q}]
raw = []
with ThreadPoolExecutor(max_workers=5) as ex:
    for res in ex.map(fetch, qs):
        for x in res:
            if '__error__' in x: print('ERR', x)
            else: raw.append(x)
print('raw', len(raw))
now = time.time(); seen_u=set(); seen_t=set(); kept=[]; stats={'irrelevant':0,'dup':0,'filtered':0}
for r in raw:
    if not is_relevant(r): stats['irrelevant']+=1; continue
    it = prepare_item(r, matcher, fetched_at=now)
    if it['url_hash'] in seen_u or it['title_hash'] in seen_t: stats['dup']+=1; continue
    seen_u.add(it['url_hash']); seen_t.add(it['title_hash'])
    mt = engine.check(it)
    if mt: stats['filtered']+=1; print('FILTERED', mt.reason, it['title'][:40]); continue
    kept.append(it)
kept.sort(key=lambda x:(-x['heat'], -x['published_at']))
kept = kept[:54]
print('kept', len(kept), stats)
for i,it in enumerate(kept[:16]): print(i+1, round(it['heat'],1), time.strftime('%m-%d', time.localtime(it['published_at'])), it['platform'], len(it['relations']), it['title'][:55])
# fetch OG images for newest/highest ranked items, best effort
def og(it):
    try: return extract_og_image(it['url'], timeout=7)
    except Exception: return ''
with ThreadPoolExecutor(max_workers=6) as ex:
    futs = {ex.submit(og,it):it for it in kept[:18]}
    for fut in as_completed(futs):
        it=futs[fut]; img=fut.result()
        if img: it['image_url']=img
withimg=[it for it in kept if it.get('image_url')]
print('with images', len(withimg)); print([(it['title'][:25],it['image_url'][:70]) for it in withimg[:5]])
# Save clean payload (no runtime ids)
fields=['title','url','summary','author','platform','platform_hint','source_name','published_at','fetched_at','image_url','engagement']
out={'fetched_at':int(now),'captured_at':time.strftime('%Y-%m-%d %H:%M:%S'),'note':'公开新闻索引的真实离线快照；仅供首次离线浏览，不替代实时采集','items':[{k:it.get(k,'') for k in fields} for it in kept]}
p=ROOT/'assets/seed/news_snapshot.json'; p.write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf-8'); print('saved',p.stat().st_size)
