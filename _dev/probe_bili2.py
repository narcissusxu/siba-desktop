import urllib.request,urllib.parse,http.cookiejar,hashlib,time,json,re
UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
cj=http.cookiejar.CookieJar(); op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
def get(url,ref=''):
 h={'User-Agent':UA,'Accept-Language':'zh-CN,zh;q=0.9','Referer':ref or 'https://www.bilibili.com/'}
 return op.open(urllib.request.Request(url,headers=h),timeout=20).read().decode('utf-8')
home=get('https://www.bilibili.com/'); print('home',len(home),'cookies',[c.name for c in cj]); nav=json.loads(get('https://api.bilibili.com/x/web-interface/nav','https://www.bilibili.com/')); w=nav['data']['wbi_img']; print('nav',nav['code'],w)
TABLE=[46,47,18,2,53,8,23,32,15,50,10,31,58,3,45,35,27,43,5,49,33,9,42,19,29,28,14,39,12,38,41,13,37,48,7,16,24,55,40,61,26,17,0,1,60,51,30,4,22,25,54,21,56,59,6,63,57,62,11,36,20,34,44,52]
def miximg(a,b): s=a+b; return ''.join(s[i] for i in TABLE)[:32]
ik=w['img_url'].rsplit('/',1)[-1].split('.')[0]; sk=w['sub_url'].rsplit('/',1)[-1].split('.')[0]; mix=miximg(ik,sk); print('mix',mix)
for kw in ['李艺彤','SNH48','朱怡欣']:
 p={'search_type':'video','keyword':kw,'page':1,'page_size':20,'order':'pubdate','platform':'pc','web_location':'1430654','wts':int(time.time())}
 p={k:re.sub(r"[!'()*]",'',str(v)) for k,v in sorted(p.items())}; p['w_rid']=hashlib.md5((urllib.parse.urlencode(p)+mix).encode()).hexdigest(); data=json.loads(get('https://api.bilibili.com/x/web-interface/wbi/search/type?'+urllib.parse.urlencode(p),'https://search.bilibili.com/all?keyword='+urllib.parse.quote(kw)))
 print('\nQUERY',kw,'code',data.get('code'),'message',data.get('message'),'num',data.get('data',{}).get('numResults'),'pages',data.get('data',{}).get('numPages'),'keys',list((data.get('data') or {}).keys()))
 for it in (data.get('data') or {}).get('result',[])[:6]:
  print({k:it.get(k) for k in ['type','result_type','title','author','bvid','aid','pubdate','play','video_review','like','favorites','arcurl','pic','description','tag','duration','typename']})
