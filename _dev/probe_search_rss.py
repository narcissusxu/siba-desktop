# -*- coding: utf-8 -*-
import urllib.request, urllib.parse, xml.etree.ElementTree as ET, time
queries = [
 ('bingweb','site:weibo.com SNH48'), ('bingweb','site:toutiao.com SNH48'), ('bingweb','site:douyin.com SNH48'),
 ('bingweb','site:weibo.com GNZ48'), ('bingweb','site:bilibili.com 丝芭'),
 ('bingnews','SNH48 微博'), ('bingnews','SNH48 抖音'), ('bingnews','SNH48 今日头条'), ('bingnews','GNZ48'), ('bingnews','BEJ48'), ('bingnews','CKG48'), ('bingnews','CGT48'), ('bingnews','丝芭传媒'),
]
for kind,q in queries:
    base='https://www.bing.com/search' if kind=='bingweb' else 'https://www.bing.com/news/search'
    url=base+'?q='+urllib.parse.quote(q)+'&format=rss&count=20'
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36','Accept':'application/rss+xml,application/xml,text/xml,*/*'})
    try:
        with urllib.request.urlopen(req,timeout=15) as r: raw=r.read()
        root=ET.fromstring(raw); items=root.findall('.//item')
        print('\n',kind,q,'COUNT',len(items),'BYTES',len(raw))
        for it in items[:4]:
            print(' -',it.findtext('title'),'|',it.findtext('pubDate'),'|',(it.findtext('link') or '')[:150])
            print('   ',(it.findtext('description') or '')[:200])
    except Exception as e: print('\n',kind,q,'ERR',type(e).__name__,str(e)[:100])
    time.sleep(.3)
