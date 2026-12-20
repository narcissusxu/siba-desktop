# -*- coding: utf-8 -*-
import urllib.request, re
UA={'User-Agent':'Mozilla/5.0'}
def get(u): return urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=20).read().decode('utf-8')
t=get('https://www.snh48.com/js/member_list.js')
i=t.find('function member_list')
print(t[i:i+2800])
print('---SITEURL---')
for x in re.findall(r'.{0,100}site_url.{0,200}',t)[:8]: print(x)
h=get('https://www.snh48.com/member_list.html')
print('---HTML SCRIPTS---')
print(re.findall(r'<script[^>]+src=["\']([^"\']+)',h))
i=h.find('site_url')
print(h[max(0,i-300):i+500])
print('---HEAD SCRIPTS---')
print(h[:3000])
