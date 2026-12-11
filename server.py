import json,time,secrets,threading,random,re,unicodedata,os
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from urllib.parse import urlparse,parse_qs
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
class Handler(SimpleHTTPRequestHandler):
 def sendj(self,x,status=200):
  b=json.dumps(x).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(b)
 def do_GET(self):
  u=urlparse(self.path)
  if u.path!='/state': return super().do_GET()
  try:
   q=parse_qs(u.query);r=rooms[q['code'][0]];token=q['token'][0]
   with lock:
    p=r['players'][token];tick(r);t=r.get('track',{});self.sendj(dict(phase=r['phase'],round=r['round'],rounds=r['rounds'],genre=r['genre'],host=token==r['host'],players=[dict(name=v['name'],score=v['score'],solved=v['solved']) for v in r['players'].values()],stage=p['stage'],solved=p['solved'],remaining=max(0,r.get('deadline',0)-time.time()),answer=t.get('title','') if r['phase']=='reveal' else '',artist=t.get('artist','') if r['phase']=='reveal' else '',clip=t.get('clips',['']*4)[p['stage']] if r['phase']=='play' and not p['solved'] else '',count=len(r.get('tracks',[]))))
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
