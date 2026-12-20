"""Build the bundled snapshot from the official public roster (no fake members)."""
import sys, json, time, urllib.request, io, hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
ROOT = Path(r'D:\code\pythonPlace\pro17SibaNews')
sys.path.insert(0, str(ROOT))
from siba_news.member_utils import normalize_member
from siba_news.formatting import now_ts
from PIL import Image
D = ROOT / '_dev'
AV = ROOT / 'assets' / 'avatars'
AV.mkdir(parents=True, exist_ok=True)
raw = json.loads((D / 'members_all.json').read_text(encoding='utf-8'))['rows']
members = [normalize_member(r) for r in raw]
HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36', 'Referer': 'https://www.snh48.com/'}

def fetch(m):
    if m['status'] != '在团':
        return m['sid'], False, 'skip'
    dest = AV / (m['sid'] + '.jpg')
    url = m.get('avatar_url') or ''
    if not url:
        return m['sid'], False, 'no-url'
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        data = urllib.request.urlopen(req, timeout=18).read(3_000_000)
        img = Image.open(io.BytesIO(data))
        if img.width < 80 or img.height < 80:
            return m['sid'], False, f'small {img.size}'
        if img.format != 'JPEG' or img.mode != 'RGB':
            buf = io.BytesIO(); img.convert('RGB').save(buf, 'JPEG', quality=92); data = buf.getvalue()
        if not dest.exists():
            dest.write_bytes(data)
        return m['sid'], True, f'{len(data)} bytes'
    except Exception as e:
        return m['sid'], False, type(e).__name__ + ':' + str(e)[:50]

start = time.time(); ok = 0; fails = []
with ThreadPoolExecutor(max_workers=12) as ex:
    futs = [ex.submit(fetch, m) for m in members]
    for fut in as_completed(futs):
        sid, good, info = fut.result()
        if good: ok += 1
        elif info != 'skip': fails.append((sid, info))
print('members', len(members), 'avatars downloaded', ok, 'failed', len(fails), 'elapsed', round(time.time()-start, 1))
print('fail sample', fails[:12])
from collections import Counter
print('status', Counter(m['status'] for m in members), 'division', Counter(m['division'] for m in members), 'teams', len(set((m['division'],m['team']) for m in members)))
# trim bulky official raw, keep only normalized snapshot fields
payload = {'built_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'source': 'https://h5.48.cn/resource/json/allmembers_0.jsonp', 'source_note': 'SNH48 GROUP 官方网站公开成员资料快照', 'members': members}
out = ROOT / 'assets' / 'seed' / 'members_snapshot.json'; out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(payload, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
print('snapshot', out.stat().st_size, 'avatar files', len(list(AV.glob('*.jpg'))), 'avatar bytes', sum(p.stat().st_size for p in AV.glob('*.jpg')))
print('sample', json.dumps({k: members[0][k] for k in ['sid','name','division','team','status','status_raw','avatar_url']}, ensure_ascii=False))
print('sample history', json.dumps(members[3]['history'][:2], ensure_ascii=False)[:500])
