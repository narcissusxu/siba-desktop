# -*- coding: utf-8 -*-
import urllib.request, re, gzip
for url in ['https://www.snh48.com/robots.txt','https://www.snh48.com/member_list.html','https://www.snh48.com/','https://www.snh48.com/news.html']:
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36'})
    try:
        with urllib.request.urlopen(req,timeout=20) as r: raw=r.read(); status=r.status; hdr=dict(r.headers)
        print('\nURL',url,status,len(raw),hdr.get('Content-Encoding'))
        for enc in ['utf-8','gbk']:
            try: text=raw.decode(enc); break
            except: pass
        else: text=raw.decode('utf-8','replace')
        print('TEXT',text[:300].replace('\n',' '))
        if 'robots' in url: print(text[:600])
        else:
            print('IMGS',re.findall(r'<img[^>]+src=["\']([^"\']+)',text)[:12])
            print('LINKS',re.findall(r'href=["\']([^"\']+)',text)[:25])
            print('HAS', {k:(k in text) for k in ['王奕','袁一琦','成员','member']})
    except Exception as e: print('ERR',url,type(e).__name__,str(e)[:180])
