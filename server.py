import json,time,secrets,threading,random,re,unicodedata,os
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from urllib.parse import urlparse,parse_qs,urlencode
from urllib.request import urlopen
import subprocess,base64,io,wave
os.chdir(os.path.dirname(os.path.abspath(__file__)))
rooms={}; lock=threading.RLock()
def norm(s): return ''.join(c for c in unicodedata.normalize('NFKD',s.lower()) if c.isalnum())
def tick(r):
 if r['phase']=='play' and (time.time()>=r['deadline'] or all(p['solved'] for p in r['players'].values())): r['phase']='reveal'
def advance(r):
 r['round']+=1
 if r['round']>r['rounds']: r['phase']='end';return
 r['track']=r['pool'][(r['round']-1)%len(r['pool'])];r['phase']='play';r['deadline']=time.time()+60
 for p in r['players'].values(): p.update(stage=0,solved=False)
def catalog(genre):
 key=os.environ.get('JAMENDO_CLIENT_ID','').strip()
 if not key: raise ValueError('JAMENDO_CLIENT_ID fehlt in Render Environment.')
 tags={'Pop':'pop','Rock':'rock','Alternative':'alternative','Rap':'hiphop','Sonstige':'electronic','Indie':'indie','Metal':'metal','Jazz':'jazz'}
 q=dict(client_id=key,format='json',limit=100,ccnd='false',ccsa='false',order='popularity_total',include='licenses')
 if genre in tags:q['tags']=tags[genre]
 with urlopen('https://api.jamendo.com/v3.0/tracks/?'+urlencode(q),timeout=15) as r: data=json.load(r)
 if data['headers']['status']!='success':raise ValueError('Jamendo API Fehler')
 tracks=[]
 for t in data['results']:
  license=t.get('license_ccurl',''); path=urlparse(license).path.split('/')
  if urlparse(license).hostname!='creativecommons.org' or len(path)<4 or path[2] not in ('by','by-nc') or not t.get('audiodownload_allowed') or not t.get('audio','').startswith('https://'):continue
  tracks.append(dict(title=t['name'],artist=t['artist_name'],genre=genre,url=t['audio'],license=license,link='https://www.jamendo.com/track/'+str(int(t['id']))))
 if not tracks:raise ValueError('Keine geeigneten Songs gefunden.')
 return tracks
class Handler(SimpleHTTPRequestHandler):
 def sendj(self,x,status=200):
  b=json.dumps(x).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(b)
 def do_GET(self):
  u=urlparse(self.path)
  if u.path=='/catalog':
   try: return self.sendj(catalog(parse_qs(u.query).get('genre',['Alle'])[0]))
   except Exception as e: return self.sendj({'error':str(e)},400)
  if u.path!='/state': return super().do_GET()
  try:
   q=parse_qs(u.query);r=rooms[q['code'][0]];token=q['token'][0]
   with lock:
    p=r['players'][token];tick(r);t=r.get('track',{});self.sendj(dict(phase=r['phase'],round=r['round'],rounds=r['rounds'],genre=r['genre'],host=token==r['host'],players=[dict(name=v['name'],score=v['score'],solved=v['solved']) for v in r['players'].values()],stage=p['stage'],solved=p['solved'],remaining=max(0,r.get('deadline',0)-time.time()),answer=t.get('title','') if r['phase']=='reveal' else '',artist=t.get('artist','') if r['phase']=='reveal' else '',clip=t.get('clips',['']*4)[p['stage']] if r['phase']=='play' and not p['solved'] else '',count=len(r.get('tracks',[])),credit=t.get('credit','') if r['phase']=='reveal' else ''))
  except Exception: self.sendj({'error':'Lobby nicht gefunden'},404)
 def do_POST(self):
  try:
   n=int(self.headers['Content-Length']);assert n<80_000_000;d=json.loads(self.rfile.read(n));a=d['action']
   with lock:
    if a in ('create','join'):
     token=secrets.token_urlsafe(24);name=d['name'].strip()[:30];assert name,'Name fehlt'
     if a=='create':
      code=secrets.token_hex(3).upper();r=rooms[code]=dict(host=token,players={},phase='lobby',round=0,rounds=10,genre='Alle',tracks=[])
     else: code=d['code'].upper();r=rooms[code];assert r['phase']=='lobby','Spiel läuft bereits';assert len(r['players'])<20,'Lobby voll'
     r['players'][token]=dict(name=name,score=0,stage=0,solved=False);return self.sendj(dict(code=code,token=token))
    r=rooms[d['code']];p=r['players'][d['token']];tick(r);host=d['token']==r['host']
    if a=='tracks':
     assert host and r['phase']=='lobby';r['tracks']=d['tracks']
    elif a=='settings':
     assert host and r['phase']=='lobby';r['genre']=d['genre'];r['rounds']=max(1,min(30,int(d['rounds'])))
    elif a=='start':
     assert host and r['phase']=='lobby';r['pool']=[t for t in r['tracks'] if r['genre']=='Alle' or t['genre']==r['genre']];assert r['pool'],'Keine Songs für dieses Genre';random.shuffle(r['pool']);advance(r)
    elif a=='next':
     assert host and r['phase']=='reveal';advance(r)
    elif a=='stage':
     assert r['phase']=='play' and not p['solved'];p['stage']=max(p['stage'],min(3,int(d['stage'])))
    elif a=='guess':
     assert r['phase']=='play' and not p['solved'];ok=norm(d['guess'])==norm(r['track']['title']);
     if ok: p['score']+=[100,75,50,25][p['stage']];p['solved']=True
     tick(r);return self.sendj({'ok':ok})
    self.sendj({'ok':True})
  except Exception as e: self.sendj({'error':str(e) or 'Aktion nicht möglich'},400)
if __name__=='__main__': ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','8000'))),Handler).serve_forever()
