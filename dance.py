"""DanceBench command interface. Stdout is JSON lines."""
from bench import HERE,FLOW,FF,Take,generate,guard,check,cv,np,sys,os,Path,uuid,subprocess
import json,argparse,threading,shutil,hashlib
sys.path.insert(0,str(FLOW))
BLENDER=Path(os.getenv('DANCEBENCH_BLENDER',HERE/'support/Blender/blender-4.5.17-windows-x64/blender.exe'))
LOCK=threading.RLock()
LIB=HERE/'workspace/roles.json'
def roles():
    return json.loads(LIB.read_text('utf8')) if LIB.exists() else []
def fingerprint(path):
    with path.open('rb') as f:
        h=hashlib.sha256()
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
        return h.hexdigest()
def resolve_role(p):
    if p.suffix.lower() not in ('.jpg','.jpeg','.png','.webp'):return p
    digest=fingerprint(p)
    for row in roles():
        if row.get('sha256')==digest and Path(row['model']).is_file():return Path(row['model'])
    raise ValueError('首次使用这张角色图，请先选 PMX，再点击添加封面图。')
def emit(**data):print(json.dumps(data,ensure_ascii=False),flush=True)
def save(path,data):
    tmp=path.with_name(uuid.uuid4().hex+'.part')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),'utf8')
    tmp.replace(path)
def doctor():
    from flowhmr.model_files import core_model_paths,missing_model_paths,smplh_reference
    missing=missing_model_paths(core_model_paths())
    addon=BLENDER.parent/'portable/extensions/user_default/mmd_tools/blender_manifest.toml'
    return dict(blender=BLENDER.is_file(),mmd_tools=addon.exists(),flow=(FLOW/'run_v2m_demo_generation.py').exists(),smplh=smplh_reference(),missing=missing,ffmpeg=Path(FF[0]).is_file())
def video_info(movie):
    v=cv.VideoCapture(str(movie))
    try:
        check(v.isOpened() and v.get(5)>0 and v.get(7)>0,'无法读取视频')
        return dict(width=int(v.get(3)),height=int(v.get(4)),fps=v.get(5),frames=int(v.get(7)))
    finally:v.release()
def review(movie,action='list',frame=0,box=None,text='',key='',status='open'):
    movie=Path(movie).resolve()
    meta=video_info(movie)
    d=movie.parent/(movie.name+'.review')
    file=d/'comments.json'
    with LOCK:
        import msvcrt
        d.mkdir(exist_ok=True)
        with (d/'review.lock').open('a+b') as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_LOCK,1)
            sign=[movie.stat().st_size,movie.stat().st_mtime_ns]
            data=json.loads(file.read_text('utf8')) if file.exists() else dict(version=1,video=movie.name,signature=sign,**meta,comments=[])
            check(data['signature']==sign,'视频已被替换，请另存新版后再审片')
            if action=='list':return data
            if action=='add':
                check(isinstance(frame,int) and 0<=frame<meta['frames'],'无效帧号')
                check(text.strip() and len(text)<2001,'请输入 1–2000 字')
                x,y,w,h=map(float,box)
                check(0<=x<=x+w<=1.000001 and 0<=y<=y+h<=1.000001,'区域超出画面')
                key=uuid.uuid4().hex[:12]
                v=cv.VideoCapture(str(movie))
                try:
                    from bench import read
                    image=read(v,frame)
                    ok,buf=cv.imencode('.png',image)
                    check(ok,'截图失败')
                    buf.tofile(d/(key+'.png'))
                finally:v.release()
                data['comments'].append(dict(id=key,frame=frame,blender_frame=frame+1,seconds=frame/meta['fps'],xywh=[x,y,w,h],text=text.strip(),status='open',screenshot=key+'.png'))
            elif action=='update':
                item=next((i for i in data['comments'] if i['id']==key),None)
                check(item and status in ['open','done','archived'],'无效评论或状态')
                item['status']=status
                if text.strip():
                    check(len(text)<=2000,'评论过长')
                    item['text']=text.strip()
            else:raise ValueError('未知审片操作')
            save(file,data)
            return data
STYLES=('signal','day','orbit','plain')
def prepare_background(src,project,width):
    """Resolve once at import time and keep a portable, exact-size backdrop."""
    if not src:return None
    p=Path(src).resolve()
    check(p.is_file() and p.suffix.lower() in ('.png','.jpg','.jpeg','.webp'),'背景请选 PNG、JPEG 或 WebP 图片')
    check(p.stat().st_size<=48*1024**2,'背景图片过大，请先缩小至 48 MB 以内')
    data=np.fromfile(p,dtype=np.uint8)
    img=cv.imdecode(data,cv.IMREAD_COLOR if p.suffix.lower() in ('.jpg','.jpeg') else cv.IMREAD_UNCHANGED)
    check(img is not None and img.size,'无法解码背景图片，请换一张图片')
    if img.dtype==np.uint16:img=cv.convertScaleAbs(img,alpha=1/257)
    if img.ndim==2:img=cv.cvtColor(img,cv.COLOR_GRAY2BGR)
    h,w=img.shape[:2]
    height=width*5//4
    cw=min(w,max(1,round(h*width/height)))
    ch=min(h,max(1,round(w*height/width)))
    x=(w-cw)//2;y=(h-ch)//2
    crop=img[y:y+ch,x:x+cw]
    if crop.shape[2]==4:
        a=crop[:,:,3]
        crop=cv.cvtColor(crop,cv.COLOR_BGRA2BGR) if a.min()==255 else (
            (crop[:,:,:3].astype(np.float32)-255)*(a[:,:,None].astype(np.float32)/255)+255.5).clip(0,255).astype(np.uint8)
    out=cv.resize(crop,(width,height),interpolation=cv.INTER_AREA if cw>=width else cv.INTER_CUBIC)
    ok,buf=cv.imencode('.png',out)
    check(ok,'背景处理失败')
    buf.tofile(project/'background.png')
    return 'background.png'
def render(project,log,step="render"):
    cfg=json.loads((project/'scene.json').read_text('utf8'))
    frames=project/'frames'
    frames.mkdir(exist_ok=True)
    if step!='render':
        check(step in ('prepare','repair','finish'),'Unknown AI stage')
        check(not any(frames.iterdir()),'帧目录非空，不复用未核实的缓存')
    guard()
    log('render',0,cfg['frames'])
    with (project/'render.log').open('a',encoding='utf8') as trace:
        args=[str(BLENDER),'-b','--disable-autoexec','-t','1','--python-exit-code','1','-P',str(HERE/'render_mmd.py'),'--',str(project)]
        if step in ('repair','finish'):
            args[args.index('-P')+1]=str(HERE/'review_render.py')
            args.append(step)
        with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf8',errors='replace') as proc:
            for line in proc.stdout:
                trace.write(line)
                for tag,msg in (('FINGERS ','核对手指动画轨道'),('HAND MESH CONTACT','复查双手相交'),('HAND MESH ','检查左右手蒙皮'),('SKIRT ','复核裙摆与腿部间距'),('CONTACT ','检查落脚和全身取景'),('EXPRESSION ','核对并修正面部表情'),('GAZE ','调整双眼直视镜头')):
                    if line.startswith(tag):
                        trace.flush()
                        log('render',0,cfg['frames'],msg)
                        break
                if line.startswith('DANCE_FRAME'):
                    trace.flush()
                    log('render',int(line.split()[1]),cfg['frames'])
            check(proc.wait()==0,'Blender 失败，请查看 '+str(project/'render.log'))
    if step in ('prepare','repair'):return
    dest=project/'dance.mp4'
    tmp=project/(uuid.uuid4().hex+'.mp4')
    log('encode')
    n=cfg['frames']
    subprocess.run(FF+['-framerate','30','-start_number','1','-i',str(frames/'f%06d.png'),'-ss',str(cfg['first']/30),'-threads','1','-i',cfg['video'],'-map','0:v','-map','1:a:0?','-t',str(n/30),'-c:a','aac','-c:v','libx264','-threads','1','-crf','16','-pix_fmt','yuv420p','-movflags','+faststart',str(tmp)],check=True)
    check(video_info(tmp)['frames']==n,'帧数验证失败')
    subprocess.run(FF+['-i',str(tmp),'-f','null','-'],check=True)
    check(not dest.exists(),'输出已存在')
    tmp.rename(dest)
    for i in range(n):
        f=frames/f'f{i+1:06d}.png'
        if not frames.is_symlink() and f.resolve().parent==project/'frames' and not f.is_symlink():f.unlink()
    return str(dest)
def pipeline(video,model,output,motion='',seconds=5,start=0,width=320,style='signal',log=lambda *a:emit(progress=a),background='',draft=False):
    guard()
    video=Path(video).resolve()
    pmx=resolve_role(Path(model).resolve())
    project=Path(output).resolve()
    check(pmx.suffix.lower()=='.pmx' and pmx.is_file(),'请提供已绑定的 PMX 及完整贴图目录')
    check(video.is_file() and not project.exists(),'视频不存在或目标目录已占用')
    check(width in [240,320,480,720] and seconds>=0 and start>=0,'参数超出范围')
    check(style in STYLES,'未知渲染风格')
    diag=doctor()
    check(diag['blender'] and diag['mmd_tools'],'请先安装 Blender 和 MMD Tools')
    project.mkdir(parents=True)
    backdrop=prepare_background(background,project,width)
    reuse=bool(motion)
    if not motion:
        check(not diag['missing'],'缺少模型，请运行 doctor')
        log('capture')
        with (project/'capture.log').open('w',encoding='utf8') as out:
            video,motion=generate(video,lambda s:log('capture',s),start+seconds if seconds else 0,trace=out)
    log('vmd')
    take=Take(video,motion,'','',start,seconds,0,0)
    try:
        # Same centered root convention as the project's sky_motion VMD pass.
        take.motion['trans']=np.tile([0.,1.16,0.],(take.count,1))
        if take.count>2:
            from scipy.spatial.transform import Rotation
            from scipy.ndimage import gaussian_filter1d
            q=Rotation.from_rotvec(take.motion['poses'].reshape(-1,3)).as_quat().reshape(take.count,52,4)
            q[1:]*=np.cumprod(np.where((q[:-1]*q[1:]).sum(-1)<0,-1,1),axis=0)[...,None]
            for a,z,sigma in [(0,16,.82),(16,22,.72),(22,52,.74)]:
                q[:,a:z]=gaussian_filter1d(q[:,a:z],sigma,axis=0,mode='nearest')
            take.motion['poses']=Rotation.from_quat(q.reshape(-1,4)).as_rotvec().reshape(take.count,52,3)
        take.export(project/'motion.vmd',log)
        save(project/'scene.json',dict(frames=take.count,draft=draft,background=backdrop,source='npz' if reuse else 'video',video=str(video),first=take.first,model=str(pmx),motion=str(Path(motion).resolve()),motion_start=take.start,style=style,width=width,samples=3 if width<=320 else 6))
    finally:take.close()
    return render(project,log,"prepare" if draft else "render")
def main():
    if sys.argv[1:2]==['codex']:
        from codex_task import main as run_codex
        return run_codex(sys.argv[2])
    if sys.argv[1:2]==['ai']:
        from director import cli
        return cli(sys.argv[2:])
    if sys.argv[1:2]==['mcp']:
        from bridge import serve
        return serve()
    p=argparse.ArgumentParser(description=__doc__)
    cmds=p.add_subparsers(dest='cmd',required=True)
    cmds.add_parser('doctor')
    cmds.add_parser('schema')
    r=cmds.add_parser('render')
    for k in ['video','model','output']:r.add_argument('--'+k,required=True)
    r.add_argument('--motion',default='')
    r.add_argument('--background',default='',help='Optional still image (PNG/JPEG/WebP). Default is solid white.')
    r.add_argument('--start',type=float,default=0)
    r.add_argument('--seconds',type=float,default=5)
    r.add_argument('--width',type=int,choices=[240,320,480,720],default=320)
    r.add_argument('--style',choices=STYLES,default='signal')
    c=cmds.add_parser('comments')
    c.add_argument('movie')
    c.add_argument('--action',choices=['list','add','update'],default='list')
    c.add_argument('--frame',type=int,default=0)
    c.add_argument('--box',type=float,nargs=4)
    c.add_argument('--text',default='')
    c.add_argument('--key',default='')
    c.add_argument('--status',choices=['open','done','archived'],default='open')
    args=vars(p.parse_args());cmd=args.pop('cmd')
    if cmd=='doctor':emit(**doctor())
    if cmd=='schema':emit(version=3,ai=["ai new","ai prepare","ai repair","ai finish","ai status","mcp","codex JOB"],styles=STYLES,background='center crop 4:5, white when omitted',commands={k:v.format_usage() for k,v in cmds.choices.items()},coordinates='xywh normalized from upper left; frame starts at 0, blender_frame at 1',input='30fps video + PMX with textures; optional matching FlowHMR NPZ',outputs=['motion.vmd','dance.blend','dance.mp4','scene.json','quality.json'])
    if cmd=='comments':emit(**review(**args))
    if cmd=='render':
        movie=Path(pipeline(**args))
        emit(output=str(movie),quality=json.loads(movie.with_name('quality.json').read_text('utf8')))
if __name__=='__main__':
    try:main()
    except Exception as e:emit(error=str(e));sys.exit(1)
