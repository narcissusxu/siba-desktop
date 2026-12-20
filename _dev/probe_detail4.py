import re, urllib.request, pathlib
UA = {'User-Agent': 'Mozilla/5.0'}
def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read().decode('utf-8', 'replace')
x = get('https://www.snh48.com/js/ot_nav_map.js')
pathlib.Path(r'D:\code\pythonPlace\pro17SibaNews\_dev\official_ot_nav_map.js').write_text(x, encoding='utf-8')
print('NAV', len(x))
for m in re.finditer(r'left_members\.|site_url\s*\+|jsonp|getmember', x):
    print(m.start(), x[max(0,m.start()-80):m.start()+160].replace('\n', ' '))
y = get('https://www.snh48.com/mobile/js/get-data.js')
pathlib.Path(r'D:\code\pythonPlace\pro17SibaNews\_dev\official_getdata.js').write_text(y, encoding='utf-8')
print('MOBILE URLS', sorted(set(re.findall(r'["\']([^"\']*(?:api|php|json)[^"\']*)["\']', y))))
for m in re.finditer(r'axios|fetch\(|getJSON|\.get\(|api\.snh48', y):
    print('MOB', m.start(), y[max(0,m.start()-70):m.start()+220].replace('\n', ' '))
    break
print('MOBILE vue URLs', sorted(set(re.findall(r'https?://[^\s"\']+', y)))[:30])
