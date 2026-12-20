import re, urllib.request, pathlib
UA = {'User-Agent': 'Mozilla/5.0'}
def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read().decode('utf-8', 'replace')
h = get('https://www.snh48.com/member_list.html')
print('SCRIPTS', re.findall(r'<script[^>]+src=["\']([^"\']+)', h))
print('INLINE KEYS', [m.group(0)[:90] for m in re.finditer(r'<script[^>]*src=["\']([^"\']+)', h)])
# all js referenced in html or inline strings
jsrefs = set(re.findall(r'[\w./-]+\.js(?:\?[\w=&.]*)?', h))
print('JSREFS', jsrefs)
for ref in ['footer.js', 'json_datalist.js', 'json_data_list.js']:
    try:
        x = get('https://www.snh48.com/js/' + ref)
        print('FILE', ref, len(x), 'left_members' in x, 'sname' in x, x[:300].replace('\n', ' '))
        if 'left_members' in x:
            pathlib.Path(r'D:\code\pythonPlace\pro17SibaNews\_dev\official_' + ref).write_text(x, encoding='utf-8')
    except Exception as e:
        print('ERR', ref, e)
# try mobile member page
try:
    m = get('https://www.snh48.com/mobile/member.html')
    print('MOBILE', re.findall(r'<script[^>]+src=["\']([^"\']+)', m)[:30])
    print('mobile snippets', [x[:200] for x in re.findall(r'https?://[^\s"\']+', m) if 'api' in x][:20])
except Exception as e:
    print('MOBILE ERR', e)
