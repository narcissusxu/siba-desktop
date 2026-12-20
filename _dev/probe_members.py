import re, json, urllib.request, pathlib
UA = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.snh48.com/'}
def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25).read().decode('utf-8', 'replace')
for name, url in [('all', 'https://h5.48.cn/resource/json/allmembers_0.jsonp?callback=get_members_success'), ('simple', 'https://h5.48.cn/resource/json/allmembers_simple_0.jsonp?gid=00&callback=cb')]:
    try:
        raw = get(url)
        print(name, len(raw), raw[:260].replace('\n', ' '))
        s = raw.find('(') + 1
        obj = json.loads(raw[s:raw.rfind(')')])
        print(' type', type(obj).__name__, 'keys', list(obj.keys())[:20] if isinstance(obj, dict) else len(obj))
        pathlib.Path(r'D:\code\pythonPlace\pro17SibaNews\_dev\members_' + name + '.json').write_text(json.dumps(obj, ensure_ascii=False), encoding='utf-8')
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, list) and v:
                    print(' list', k, len(v), str(v[0])[:1500])
        elif obj:
            print(' first', str(obj[0])[:2000]); print(' last', str(obj[-1])[:300])
    except Exception as e:
        print(name, 'ERR', type(e).__name__, e)
