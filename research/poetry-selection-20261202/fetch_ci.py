import urllib.request,urllib.parse,json,pathlib,concurrent.futures
r=pathlib.Path('var/datasets/poetry-public-2000/sources');base='https://raw.githubusercontent.com/chinese-poetry/chinese-poetry/b8594f81a89752241442f2ce267d6f66f96704ee/'
def fetch(i):
 path='宋词/ci.song.'+str(i)+'.json';p=r/('classical-'+path.replace('/','--'))
 if not p.exists():p.write_bytes(urllib.request.urlopen(base+urllib.parse.quote(path),timeout=60).read())
 return i
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
 for i in pool.map(fetch,range(0,22000,1000)):print('ci',i,flush=True)
