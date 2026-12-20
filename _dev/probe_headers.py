# -*- coding: utf-8 -*-
import urllib.request, urllib.parse, sys, locale
print('STDOUT', sys.stdout.encoding, locale.getpreferredencoding())
queries = ['SNH48', 'site:bilibili.com SNH48', 'site:weibo.com SNH48', 'site:toutiao.com SNH48', 'site:douyin.com SNH48']
for q in queries:
    for suffix in ['&format=rss', '&format=rss&setlang=zh-cn&cc=CN']:
        url = 'https://www.bing.com/news/search?q=' + urllib.parse.quote(q) + suffix
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36', 'Accept': 'application/rss+xml,application/xml,text/xml,*/*'})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                raw = r.read()
                print('Q', repr(q), suffix, r.status, len(raw), r.headers.get('Content-Encoding'), r.geturl()[:100])
                print('HEAD', raw[:110])
        except Exception as e:
            print('ERR', repr(q), suffix, type(e).__name__, str(e)[:120])
