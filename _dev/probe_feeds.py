# -*- coding: utf-8 -*-
import urllib.request, urllib.parse, urllib.error, xml.etree.ElementTree as ET, time
queries = ['SNH48', 'SNH48 成员', 'site:bilibili.com SNH48', 'site:weibo.com SNH48', 'site:toutiao.com SNH48', 'site:douyin.com SNH48', 'site:weibo.com GNZ48', 'site:bilibili.com 袁一琦']
for q in queries:
    url = 'https://www.bing.com/news/search?q=' + urllib.parse.quote(q) + '&format=rss'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36', 'Accept': 'application/rss+xml,application/xml,text/xml,*/*'})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read()
        root = ET.fromstring(raw)
        items = root.findall('.//item')
        print('\nQUERY', q, 'COUNT', len(items), 'BYTES', len(raw))
        for it in items[:5]:
            print('TITLE', it.findtext('title'))
            print('DATE', it.findtext('pubDate'))
            print('LINK', it.findtext('link'))
            print('SRC', [(c.tag, (c.text or '')[:100]) for c in it if c.tag not in ('title', 'link', 'description', 'pubDate')])
            print('DESC', (it.findtext('description') or '')[:220])
    except Exception as e:
        print('ERR', q, type(e).__name__, str(e)[:200])
    time.sleep(0.5)
