import urllib.request, urllib.parse, re, json, concurrent.futures, pathlib
D = pathlib.Path(r'D:\code\pythonPlace\pro17SibaNews\_dev')
UA={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64)','Referer':'https://www.snh48.com/'}
def get(url, timeout=22):
    return urllib.request.urlopen(urllib.request.Request(url,headers=UA),timeout=timeout).read().decode('utf-8','replace')
def rss(q):
    url='https://www.bing.com/news/search?q='+urllib.parse.quote(q)+'&format=rss'
    try:
        raw=get(url)
        items=re.findall(r'<item>(.*?)</item>',raw,re.S)
        out=[]
        for it in items:
            d={k: re.sub(r'\s+',' ',v)[:120] for k,v in re.findall(r'<(\w+)>(.*?)</\1>',it,re.S) if k in ('title','pubDate','News:Source')}
            if d: out.append(d)
        return q,out,raw
    except Exception as e: return q,[str(e)],''
qs=['丝芭传媒','SNH48 2026','GNZ48','BEJ48','CKG48','CGT48','SNH48 公演','SNH48 毕业','SNH48 新歌','SNH48 总选','site:bilibili.com GNZ48','site:bilibili.com SNH48 2026','site:bilibili.com 丝芭传媒']
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
    for q,out,raw in ex.map(rss,qs):
        print('\n@@',q,len(out))
        for d in out[:8]: print(' ',d.get('pubDate','')[:16],'|',d.get('News:Source',''),'|',d.get('title','')[:90])
        if out and len(out)>1: (D/('rss2_'+re.sub(r'[^a-z0-9]+','_',q.lower())[:40]+'.xml')).write_text(raw,encoding='utf-8')
# official top posts scan
ids=[]
g=(D/'official_group.js').read_text(encoding='utf-8'); m=re.search(r'var top_mem_id=(\[[^\]]+\])',g); top=json.loads(m.group(1)); print('\nTOP',len(top),top[:15])
def posts(sid):
    try:
        raw=get('https://api.snh48.com/getposts.php?sid='+sid+'&callback=cb',15)
        o=json.loads(raw[raw.find('(')+1:raw.rfind(')')]); return sid,o.get('desc') or []
    except Exception as e: return sid,[]
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
    allp=list(ex.map(posts,top[:24]))
for sid,ps in allp[:24]:
    non=[p for p in ps if p.get('title')!='生日祝福']
    print('P',sid,len(ps),'nonbirthday',len(non),[(p.get('title'),p.get('createAt'),len(p.get('previewImg') or []),(p.get('previewText') or '')[:40]) for p in non[:2]])
