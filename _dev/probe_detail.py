import re, urllib.request
UA = {'User-Agent': 'Mozilla/5.0'}
def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read().decode('utf-8', 'replace')
h = get('https://www.snh48.com/member_details.html?sid=10093')
print('SCRIPTS', re.findall(r'<script[^>]+src=["\']([^"\']+)', h))
print('INLINE', [(m.group(0)[:300]) for m in re.finditer(r'<script[^>]*>(?:(?!</script>).)*member(?:(?!</script>).)*</script>', h, re.S)][:5])
idx = h.find('left_members')
print('index', idx, h[max(0, idx-200):idx+300])
print('TAIL', h[-1700:])
for n in ['member_details.js', 'member_detail.js', 'member.js', 'memberdata.js', 'data_member.js']:
    try:
        x = get('https://www.snh48.com/js/' + n)
        print('OK', n, len(x), x[:900])
    except Exception as e:
        print('ERR', n, e)
