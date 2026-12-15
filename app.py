"""Local browser workspace, with native file selectors and no external requests."""
import http.server as http
import director
import secrets,webbrowser,threading,sys,subprocess,os,json,re,uuid,time
from pathlib import Path
from dance import HERE,doctor,review,pipeline,video_info,save,check,cv,roles,LIB,fingerprint,resolve_role
ROOT=HERE/'workspace'
ROOT.mkdir(exist_ok=True)
SHELF=ROOT/'素材'
SHELF.mkdir(exist_ok=True)
INDEX=ROOT/'shelf.json'
TOKEN=secrets.token_urlsafe(32)
paths={}
state=dict(busy=False,phase='ready')
mutex=threading.RLock()
def register(path):
    key=secrets.token_hex(12)
    paths[key]=Path(path).resolve()
    return dict(key=key,name=paths[key].name,url='/media/'+key)
def pick(kind):
    filters={'asset':'*.pmx *.mp4 *.jpg *.jpeg *.png *.webp','background':'*.png *.jpg *.jpeg *.webp','model':'*.pmx','movie':'*.mp4','review':'*.mp4','motion':'*.npz','cover':'*.png *.jpg *.jpeg *.webp'}
    filters['model']='*.pmx *.png *.jpg *.jpeg *.webp'
    code='import tkinter as t,sys;from tkinter import filedialog as f;r=t.Tk();r.withdraw();r.attributes("-topmost",True);print(f.askopenfilename(parent=r,filetypes=[("DanceBench",sys.argv[1])]))'
    raw=subprocess.check_output([sys.executable,'-X','utf8','-c',code,filters[kind]]).decode('utf8').strip()
    if not raw:return {}
    if kind=='asset':
        pinned=json.loads(INDEX.read_text('utf8')) if INDEX.exists() else []
        save(INDEX,[raw]+[p for p in pinned if p!=raw])
        return dict(imported=True)
    item=register(raw)
    if kind=='model' and Path(raw).suffix.lower()!='.pmx':
        return dict(**register(resolve_role(Path(raw))),cover=item)
    if kind in ('movie','review'):item.update(video_info(raw))
    return item
def assets():
    pinned=json.loads(INDEX.read_text('utf8')) if INDEX.exists() else []
    # Look for standalone backdrops only at the top level, not inside PMX texture folders.
    pictures=[f for f in SHELF.glob('*') if f.suffix.lower() in ('.jpg','.jpeg','.webp','.png')]
    candidates=[*pictures,*SHELF.rglob('*.mp4'),*SHELF.rglob('*.pmx'),*map(Path,pinned)]
    files=list(dict.fromkeys(p.resolve() for p in candidates if p.is_file() and not p.is_symlink()))
    mapped={Path(t['model']).resolve():Path(t['cover']) for t in roles() if t.get('cover')}
    items=[]
    for f in files:
        if f.suffix.lower() not in ('.mp4','.pmx','.jpg','.jpeg','.webp','.png'):continue
        kind={'.mp4':'movie','.pmx':'model'}.get(f.suffix.lower(),'background')
        item=register(f)
        item.update(kind=kind,bytes=f.stat().st_size)
        if kind=='movie':
            try:item.update(video_info(f))
            except ValueError:continue
        elif kind=='model':
            cover=mapped.get(f)
            if cover and cover.is_file():item['cover']=register(cover)
        items.append(item)
    return items
def progress(phase,*values):
    with mutex:state.update(phase=phase,detail=list(values))
def process(args):
    try:
        with director.exclusive():path=pipeline(**args,log=progress)
        quality=json.loads((args['output']/'quality.json').read_text('utf8'))
        with mutex:state.update(phase='done',result=register(path),quality=quality)
    except Exception as ex:
        with mutex:state.update(phase='error',error=str(ex))
    finally:
        with mutex:state.update(busy=False)
def api(action,d):
    if action=='pick':return pick(d['kind'])
    if action=='shelf':return assets()
    if action=='init':
        return dict(doctor=doctor(),roles=[dict(model=register(row['model']),cover=register(row['cover']) if row.get('cover') else None) for row in roles() if Path(row['model']).exists()])
    if action=='bind':
        p=paths[d['model']]
        check(p.suffix.lower()=='.pmx','请选择 PMX')
        saved=[i for i in roles() if i['model']!=str(p)]
        cover=paths.get(d.get('cover'))
        check(cover and cover.suffix.lower() in ('.png','.jpg','.jpeg','.webp'),'请选图片')
        digest=fingerprint(cover)
        save(LIB,[dict(model=str(p),cover=str(cover),sha256=digest)]+[r for r in saved if r.get('sha256')!=digest])
        return {}
    if action=='status':
        with mutex:return state.copy()
    if action=='ai_status':
        d=director.jobdir(d['job'])
        result=director.read(d/'status.json')
        if result['phase']=='finish':
            result.update(result=register(d/'take/dance.mp4'),quality=director.read(d/'take/quality.json'))
        return result
    if action in ('run','ai'):
        with mutex:
            check(not state['busy'],'已有任务运行中')
            job=ROOT/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
            bg=paths[d['background']] if d.get('background') else ''
            args=dict(background=bg,video=paths[d['movie']],model=paths[d['model']],motion=paths.get(d.get('motion'),''),output=job,width=int(d['width']),seconds=float(d['seconds']),start=float(d['start']),style=d.get('style','signal'))
            if action=='ai':
                args.pop('output')
                return director.new(**args)
            state.clear();state.update(busy=True,phase='prepare',project=job.name)
            threading.Thread(target=process,args=(args,),daemon=False).start()
            return state.copy()
    if action=='comments':
        path=paths[d.pop('keyVideo')]
        check(path.suffix.lower()=='.mp4','请选择 MP4')
        return review(path,**d)
    if action=='files':
        os.startfile(ROOT)
        return {}
    if action=='frame':
        path=paths[d['key']]
        idx=int(d['frame'])
        v=cv.VideoCapture(str(path))
        try:
            from bench import read
            import base64
            im=read(v,idx)
            return dict(data='data:image/jpeg;base64,'+base64.b64encode(cv.imencode('.jpg',im,[cv.IMWRITE_JPEG_QUALITY,94])[1]).decode())
        finally:v.release()
    raise ValueError('未知操作')
class Handler(http.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def valid(self):
        return self.headers.get('Host')==self.server.addr and self.headers.get('Sec-Fetch-Site','none') in ('same-origin','none')
    def respond(self,body,mime='application/json',code=200):
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_POST(self):
        if not self.valid() or self.headers.get('X-Session')!=TOKEN:return self.send_error(403)
        try:
            length=int(self.headers['Content-Length'])
            check(0<=length<=16000,'请求过长')
            value=api(self.path[1:],json.loads(self.rfile.read(length)))
            self.respond(json.dumps(value,allow_nan=False).encode())
        except Exception as e:self.respond(json.dumps(dict(message=str(e))).encode(),code=400)
    def do_GET(self):
        if not self.valid():return self.send_error(403)
        if self.path in ('/dj.svg','/beat.svg'):
            return self.respond((HERE/self.path[1:]).read_bytes(),'image/svg+xml')
        if self.path=='/whale-girl.png':
            return self.respond((HERE/'whale-girl.png').read_bytes(),'image/png')
        if self.path=='/fonts/SmileySans-Oblique.ttf.woff2':
            return self.respond((HERE/self.path[1:]).read_bytes(),'font/woff2')
        if self.path in ['/','/ui.js','/style.css']:
            file,mime={'/':('index.html','text/html; charset=utf-8'),'/ui.js':('ui.js','application/javascript'),'/style.css':('style.css','text/css')}[self.path]
            return self.respond((HERE/file).read_bytes().replace(b'__SESSION__',TOKEN.encode()),mime)
        p=paths.get(self.path[7:]) if self.path.startswith('/media/') else None
        if not p or not p.is_file():return self.send_error(404)
        mime={'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.mp4':'video/mp4'}.get(p.suffix.lower())
        if not mime:return self.send_error(403)
        n=p.stat().st_size
        match=re.fullmatch(r'bytes=(\d+)-(\d*)',self.headers.get('Range',''))
        a,b=(int(match[1]),min(n-1,int(match[2] or n-1))) if match else (0,n-1)
        if a>b:return self.send_error(416)
        self.send_response(206 if match else 200)
        self.send_header('Content-Type',mime)
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Accept-Ranges','bytes')
        if match:self.send_header('Content-Range',f'bytes {a}-{b}/{n}')
        self.send_header('Content-Length',str(b-a+1))
        self.end_headers()
        with p.open('rb') as f:
            f.seek(a)
            try:
                while a<=b:
                    buf=f.read(min(262144,b-a+1))
                    if not buf:break
                    self.wfile.write(buf);a+=len(buf)
            except (ConnectionError,OSError):pass
if __name__=='__main__':
    server=http.ThreadingHTTPServer(('127.0.0.1',0),Handler)
    server.addr='127.0.0.1:'+str(server.server_port)
    url='http://'+server.addr
    print(url,flush=True)
    if '--no-browser' not in sys.argv:webbrowser.open(url)
    server.serve_forever()
