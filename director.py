"""Local AI jobs. The agent selects a job id, never an executable or an output path."""
from pathlib import Path
import argparse,json,uuid,re,shutil,msvcrt,contextlib
ROOT=Path(__file__).resolve().parent/'workspace'
def read(p):return json.loads(p.read_text('utf8'))
def jobdir(key):
    if not re.fullmatch('ai-[a-f0-9]{12}',key):raise ValueError('无效任务号')
    d=ROOT/key
    if d.resolve()!=d or not d.is_dir():raise ValueError('找不到本地任务')
    return d
def new(video,model,background='',motion='',seconds=10,width=480,style='signal',start=0):
    from dance import check,save,STYLES
    check(0<=seconds and start>=0 and width in (240,320,480,720) and style in STYLES,'请选择有效的时长、尺寸和风格')
    def local(f,ext):
        p=Path(f).resolve()
        check(p.is_file() and p.suffix.lower() in ext,'素材无效 '+p.name)
        return str(p)
    args=dict(video=local(video,['.mp4']),model=local(model,['.pmx','.png','.jpg','.jpeg','.webp']),
              background=local(background,['.png','.jpg','.jpeg','.webp']) if background else '',
              motion=local(motion,['.npz']) if motion else '',seconds=seconds,width=width,style=style,start=start)
    d=ROOT/('ai-'+uuid.uuid4().hex[:12])
    d.mkdir(parents=True)
    save(d/'inputs.json',args)
    save(d/'status.json',dict(job=d.name,phase='new',seconds=seconds,width=width,style=style,reuse=bool(motion)))
    return read(d/'status.json')

@contextlib.contextmanager
def exclusive():
    with (ROOT/'compute.lock').open('a+b') as lock:
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise ValueError('还有计算任务在运行')
        yield

def _stitch(folder,out_jpg,cell_w,cell_h):
    from PIL import Image,ImageDraw
    frames=sorted(folder.glob('*.png'))
    if not frames:return False
    cols=min(4,len(frames))
    page=Image.new('RGB',(cols*(cell_w+8),(cell_h+40)*((len(frames)+cols-1)//cols)),'#211e36')
    pen=ImageDraw.Draw(page)
    for i,f in enumerate(frames):
        x,y=(i%cols)*(cell_w+8),(i//cols)*(cell_h+40)
        with Image.open(f) as im:page.paste(im.convert('RGB').resize((cell_w,cell_h),Image.Resampling.LANCZOS),(x+4,y+4))
        pen.text((x+12,y+cell_h+11),'F '+str(int(f.stem)),fill='white')
    page.save(out_jpg,quality=94)
    for f in frames:f.unlink()
    folder.rmdir()
    return True

def sheet(project,phase):
    if not _stitch(project/phase,project/(phase+'.jpg'),252,315):raise ValueError('无预览')
    face_dir=project/(phase+'_face')
    if face_dir.is_dir():_stitch(face_dir,project/(phase+'_face.jpg'),256,256)

def execute(key,phase):
    from dance import check,save,render,pipeline,fingerprint,video_info,emit
    d=jobdir(key);p=d/'take';state=d/'status.json'
    if phase=='status':return read(state)
    with exclusive():
        last=read(state)
        check(last['phase']==dict(prepare='new',repair='prepare',finish='repair')[phase],'阶段不匹配，请读取 status')
        if phase!='prepare':
            scene=p/('draft.blend' if phase=='repair' else 'dance.blend')
            check(fingerprint(scene)==last['digest'],'工程已变化，请建立新任务')
        if phase=='finish':check(last['passed'],'首轮检测未通过，保留预览供人工检查')
        def report(**kw):
            result=dict(job=key,**kw)
            save(state,result)
            return result
        def log(*values):
            report(phase='running',step=phase,progress=values)
            emit(progress=values)
        log('start')
        try:
            args=read(d/'inputs.json')
            if phase=='prepare':
                pipeline(output=p,log=log,draft=True,**args)
            else:render(p,log,phase)
            cfg=read(p/'scene.json')
            if phase=='finish':
                info=video_info(p/'dance.mp4')
                check(info['frames']==read(p/'verified.json')['frames']==cfg['frames'],'帧数不符')
                return report(phase='finish',output='workspace/'+key+'/take/dance.mp4',verified=read(p/'verified.json'),**info)
            sheet(p,phase)
            q=read(p/'quality.json')
            pair=q.get('hand_mesh',{})
            skirt=q['skirt']
            gaze=q.get('gaze')
            expr=q.get('expression')
            gaze_ok=(not gaze) or (not gaze.get('enabled')) or (gaze.get('flipped_frames',0)==0 and gaze.get('max_lr_diff_deg',0)<=3.0)
            expr_ok=(not expr) or (not expr.get('enabled')) or bool(expr.get('harmonious'))
            passed=bool(pair.get('enabled') and not pair['after'] and q['fingers']['bound']==30
                        and q['fingers']['moving'] and not skirt.get('check_frames') and gaze_ok and expr_ok
                        and (not args['seconds'] or cfg['frames']==round(args['seconds']*30)))
            extra={}
            if gaze is not None:extra['gaze']=gaze
            if expr is not None:extra['expression']=expr
            if (p/(phase+'_face.jpg')).is_file():extra['face_preview']='workspace/'+key+'/take/'+phase+'_face.jpg'
            return report(phase=phase,frames=cfg['frames'],source=cfg['source'],passed=passed,
                fingers=q['fingers'],hand_check=pair.get('enabled',False),before=len(pair.get('before',{})),
                after=len(pair.get('after',{})),skirt=skirt,warnings=q['warnings'],
                preview='workspace/'+key+'/take/'+phase+'.jpg',
                digest=fingerprint(p/('draft.blend' if phase=='prepare' else 'dance.blend')),**extra)
        except Exception as e:
            report(phase='error',step=phase,error=str(e)[:500])
            raise
def recover(key):
    from dance import check,save,fingerprint
    d=jobdir(key);p=d/'take';state=d/'status.json';log=d/'worker.log'
    with exclusive():
        last=read(state)
        step=last.get('step')
        target={'repair':'prepare','finish':'repair'}.get(step)
        check(last.get('phase')=='running' and target,'仅支持从中断的 repair 或 finish 阶段恢复')
        if target=='prepare':check(not (p/'dance.blend').exists(),'已存在 dance.blend，请人工核对后再处理')
        else:check(not (p/'dance.mp4').exists(),'已存在 dance.mp4，请人工核对后再处理')
        check(log.is_file(),'找不到 worker.log，无法核对上一阶段')
        found=None
        for line in reversed(log.read_text('utf8',errors='replace').splitlines()):
            line=line.strip()
            if not line.startswith('{'):continue
            try:obj=json.loads(line)
            except ValueError:continue
            if obj.get('job')==key and obj.get('phase')==target and isinstance(obj.get('digest'),str):
                found=obj
                break
        check(found is not None,'worker.log 中未找到完整的 '+target+' 成功记录')
        scene=p/('draft.blend' if target=='prepare' else 'dance.blend')
        check(scene.is_file() and fingerprint(scene)==found['digest'],'工程文件与日志摘要不一致，停止恢复')
        backup=d/'status.interrupted.json'
        if not backup.exists():shutil.copy2(state,backup)
        save(state,found)
        return read(state)

def cli(argv):
    from dance import emit
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest='op',required=True)
    a=sub.add_parser('new')
    for k in ['video','model']:a.add_argument('--'+k,required=True)
    for k in ['background','motion','style']:a.add_argument('--'+k,default=argparse.SUPPRESS)
    for k,t in [('seconds',float),('width',int),('start',float)]:a.add_argument('--'+k,type=t,default=argparse.SUPPRESS)
    for name in ['prepare','repair','finish','status','recover']:sub.add_parser(name).add_argument('job')
    args=vars(parser.parse_args(argv));op=args.pop('op')
    emit(**(new(**args) if op=='new' else recover(args['job']) if op=='recover' else execute(args['job'],op)))
