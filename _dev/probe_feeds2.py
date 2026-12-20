import urllib.request, urllib.parse, json, re, pathlib, concurrent.futures
D = pathlib.Path(r'D:\code\pythonPlace\pro17SibaNews\_dev')
UA={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64)','Referer':'https://www.snh48.com/'}
def get(url, timeout=20):
    r=urllib.request.urlopen(urllib.request.Request(url,headers=UA),timeout=timeout)
    return r.read().decode('utf-8','replace')
for suffix in ['getnews.php?gid=10&callback=cb','m/getnews.php?gid=10&callback=cb','m/getnews.php?gid=10&page=0&n=20&callback=cb','getnews.php?source=10&callback=cb','getnews.php?gid=0&callback=cb','getposts.php?sid=10093&callback=cb','getposts.php?sid=10337&callback=cb']:
    try:
        raw=get('https://api.snh48.com/'+suffix)
        print('\n###',suffix,len(raw),raw[:500].replace('\n',' '))
        if len(raw)>500: (D/('official_'+re.sub(r'[^a-z0-9]+','_',suffix)[:40]+'.txt')).write_text(raw,encoding='utf-8')
    except Exception as e: print('\n###',suffix,'ERR',e)
# official names? test RSS bing
def rss(q, locale):
    url='https://www.bing.com/news/search?q='+urllib.parse.quote(q)+'&format=rss'+locale
    try:
        raw=get(url,25)
        items=re.findall(r'<item>(.*?)</item>',raw,re.S)
        print('\n@@ RSS',q,locale,'len',len(raw),'items',len(items))
        for it in items[:2]:
            print({k: re.sub(r'\s+',' ',v)[:200] for k,v in re.findall(r'<(\w+)>(.*?)</\1>',it,re.S) if k in ('title','link','pubDate','description','News:Source')})
            print('raw',it[:1300].replace('\n',' '))
        (D/('rss_'+re.sub(r'[^a-z0-9]+','_',(q+locale).lower())[:40]+'.xml')).write_text(raw,encoding='utf-8')
    except Exception as e: print('@@ RSS',q,locale,'ERR',e)
for q,loc in [('SNH48',''),('site:bilibili.com SNH48',''),('site:weibo.com SNH48',''),('site:douyin.com SNH48',''),('site:toutiao.com SNH48',''),('SNH48','&mkt=zh-CN'),('柏欣妤 SNH48','')]:
    rss(q,loc)
