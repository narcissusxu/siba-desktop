import re, urllib.request, pathlib
UA = {'User-Agent': 'Mozilla/5.0'}
def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read().decode('utf-8', 'replace')
js = get('https://www.snh48.com/js/member_details.js')
pathlib.Path(r'D:\code\pythonPlace\pro17SibaNews\_dev\official_member_details.js').write_text(js, encoding='utf-8')
for key in ['details =', 'function details', 'get_Pocket', 'getPocket', 'getmember', 'site_url', '$.ajax', '$.post', '$.get(']:
    for m in re.finditer(re.escape(key), js):
        print('\n@@', key, m.start(), js[m.start():m.start()+1400].replace('\r', ''))
        break
left = get('https://www.snh48.com/left.html')
print('LEFT scripts', re.findall(r'<script[^>]+src=["\']([^"\']+)', left), 'left_members' in left)
for m in re.finditer(r'<script[^>]*>(.*?)</script>', left, re.S):
    print('INLINE', m.group(1)[:800])
