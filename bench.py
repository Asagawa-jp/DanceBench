"""DanceBench • local 30 fps dance comparison tool."""
import os,sys,subprocess,time,threading,queue,uuid,shutil
from pathlib import Path
for key in ('OPENCV_FFMPEG_THREADS','OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ[key]='1'
import numpy as np
import cv2 as cv
from PIL import Image,ImageDraw,ImageFont,ImageTk
import tkinter as tk
from tkinter import filedialog,messagebox
import imageio_ffmpeg,psutil
cv.setNumThreads(1)
cv.ocl.setUseOpenCL(False)
HERE=Path(__file__).resolve().parent
FLOW=Path(sys.executable).resolve().parent.parent
FF=[imageio_ffmpeg.get_ffmpeg_exe(),'-nostdin','-n','-loglevel','error','-xerror','-threads','1','-filter_threads','1']
PARENTS=[-1,0,0,0,1,2,3,4,5,6,7,8,9,9,9,12,13,14,16,17,18,19,20,22,23,20,25,26,20,28,29,20,31,32,20,34,35,21,37,38,21,40,41,21,43,44,21,46,47,21,49,50]
def check(ok,msg):
    if not ok:raise ValueError(msg)
def guard():
    check(psutil.virtual_memory().available>=4*1024**3,'可用内存不足 4 GiB，请稍后再试。')
def generate(video,progress,limit=0,trace=None):
    guard()
    run=FLOW/'run_v2m_demo_generation.py'
    check(run.is_file(),'请用 FlowHMR-Windows 的 runtime/python.exe 启动。')
    name='db_'+uuid.uuid4().hex[:10]
    folder=FLOW/'output'/name
    folder.mkdir(parents=True)
    clip=folder/(name+'.mp4')
    progress('正在转换为 30 fps…')
    duration=['-t',str(limit)] if limit>0 else []
    subprocess.run(FF+['-i',str(video),*duration,'-vf','fps=30','-c:v','libx264','-threads','1','-crf','16','-pix_fmt','yuv420p','-c:a','aac',str(clip)],check=True)
    progress('FlowHMR 正在提取动作，请查看终端进度…')
    if trace is not None and shutil.which('nvidia-smi') and os.getenv('CUDA_VISIBLE_DEVICES')!='-1':
        gpu=subprocess.check_output(['nvidia-smi','--query-gpu=memory.free,utilization.gpu','--format=csv,noheader,nounits'],text=True)
        free,busy=map(int,gpu.splitlines()[0].split(','))
        check(free>=5400 and busy<50 and psutil.virtual_memory().available>=5*1024**3,'显卡忙或可用内存不足，已停止。')
        for part in ('detect','sam','generate'):
            guard()
            progress(part)
            subprocess.run([sys.executable,'-u','-B',str(HERE/'capture_stage.py'),part,name],cwd=FLOW,check=True,stdout=trace,stderr=subprocess.STDOUT)
    else:
        subprocess.run([sys.executable,'-B',str(run),str(clip),'--static_camera','--sam_chunk_size','1','--sam_hand_stride','1'],cwd=FLOW,check=True,stdout=trace,stderr=subprocess.STDOUT)
    motion=folder/'flowhmr_latest.npz'
    check(motion.exists(),'没有找到生成的动作。请检查终端日志。')
    return clip,motion
def capture(path):
    v=cv.VideoCapture(str(path))
    check(v.isOpened() and abs(v.get(5)-30)<.01,'请使用恒定 30 fps 的视频。')
    return v
def read(v,n):
    if round(v.get(1))!=n:v.set(1,n)
    ok,b=v.read()
    check(ok and round(v.get(1))==n+1,'视频帧不足或定位失败')
    return b
def fit(b,w,h):
    y,x=b.shape[:2]
    s=min(w/x,h/y)
    a=cv.resize(b,(round(s*x),round(s*y)),interpolation=cv.INTER_AREA)
    r=np.full((h,w,3),(42,30,23),np.uint8)
    top,left=(h-len(a))//2,(w-a.shape[1])//2
    r[top:top+len(a),left:left+a.shape[1]]=a
    return r
class Take:
    def __init__(self,video,motion,actor,credit,start,length,angle,offset):
        self.video=Path(video)
        self.start=int(round(float(start)*30))
        check(self.start>=0 and float(length)>=0,'起点和时长不能为负')
        path=Path(motion)
        check(path.is_file() and path.suffix.lower()=='.npz','请选择 FlowHMR 动作 NPZ')
        self.offset=int(offset)
        bbox=list(path.parent.glob('*_bbox.npz'))
        if len(bbox)==1:
            with np.load(bbox[0],allow_pickle=False) as f:self.offset+=int(f['start_end'][0])
        self.first=self.start+self.offset
        self.sources=[capture(self.video)]
        if actor:self.sources.append(capture(actor))
        with np.load(path,allow_pickle=False) as f:
            check('local_joints_positions' in f,'动作文件缺少 local_joints_positions')
            xyz=f['local_joints_positions']
            check(xyz.ndim==3 and xyz.shape[1:]==(52,3),'仅支持 52 关节 SMPL-H 数据')
            if 'mocap_framerate' in f:check(abs(float(f['mocap_framerate'].item())-30)<.01,'动作必须为 30 fps')
            self.count=min(len(xyz)-self.start,*[int(v.get(7))-self.first for v in self.sources])
            if float(length)>0:self.count=min(self.count,round(float(length)*30))
            check(self.first>=0 and self.count>0,'没有可用的重叠帧，请检查起点及偏移')
            sl=slice(self.start,self.start+self.count)
            self.motion={k:f[k][sl] for k in ['poses','trans','valid_frames'] if k in f}
            xyz=xyz[sl]
        check(np.isfinite(xyz).all(),'动作含无效坐标')
        a=np.deg2rad(float(angle))
        x,y,z=xyz.transpose(2,0,1)
        uv=np.stack([-x*np.cos(a)+z*np.sin(a),-y],-1)
        lo,hi=uv.min((0,1)),uv.max((0,1))
        scale=min(472/max(.01,hi[0]-lo[0]),586/max(.01,hi[1]-lo[1]))
        self.points=np.rint((uv-(lo+hi)/2)*scale+[270,337]).astype(int)
        self.header=Image.new('RGB',(540*len(self.sources)+540,72),'#14213b')
        g=ImageDraw.Draw(self.header)
        for j,t in enumerate(['原舞  /  '+(credit or '本地预览')]+(['角色动画'] if actor else [])+['FlowHMR  /  52 关节']):
            for size in range(26,13,-1):
                font=ImageFont.truetype('msyhbd.ttc',size)
                if font.getlength(t)<510:break
            check(font.getlength(t)<510,'署名过长，请缩短至 35 字以内')
            g.text((270+540*j,36),t,font=font,anchor='mm',fill='#b5f4f2' if j==len(self.sources) else 'white')
        self.bar=np.asarray(self.header)[:,:,::-1]
    def frame(self,i):
        p=self.points[i]
        canvas=np.full((672,540,3),(54,39,29),np.uint8)
        for y in range(0,672,48):cv.line(canvas,(0,y),(540,y),(67,51,38))
        for x in range(30,540,48):cv.line(canvas,(x,0),(x,672),(67,51,38))
        for j in range(1,52):
            color=(237,225,89) if j in [1,4,7,10,13,16,18,20] or 22<=j<37 else (112,166,255)
            cv.line(canvas,tuple(p[PARENTS[j]]),tuple(p[j]),color,3 if j>=22 else 7,cv.LINE_AA)
        for j,q in enumerate(p):cv.circle(canvas,tuple(q),2 if j>=22 else 6,(255,255,255),-1,cv.LINE_AA)
        return np.vstack([self.bar,np.hstack([fit(read(v,self.first+i),540,672) for v in self.sources]+[canvas])])
    def close(self):
        for v in self.sources:v.release()
    def export(self,dest,progress):
        check(not dest.exists(),'请选择新的文件名，原文件不覆盖。')
        if dest.suffix.lower()=='.vmd':
            check('poses' in self.motion and 'trans' in self.motion,'VMD 需要 poses 和 trans。')
            sys.path.insert(0,str(FLOW))
            from flowhmr.core.export.vmd import export_vmd
            export_vmd(self.motion,str(dest))
            check(dest.stat().st_size>50,'VMD 写入失败')
            return
        check(dest.suffix.lower()=='.mp4','请选择 MP4 或 VMD')
        temp=dest.with_name(dest.stem+'.'+uuid.uuid4().hex[:8]+'.partial.mp4')
        cmd=FF+['-f','rawvideo','-pix_fmt','bgr24','-s',f'{self.bar.shape[1]}x744','-r','30','-i','pipe:0','-ss',str(self.first/30),'-threads','1','-i',str(self.video),'-map','0:v','-map','1:a:0?','-t',str(self.count/30),'-c:a','aac','-c:v','libx264','-threads','1','-preset','veryfast','-crf','17','-pix_fmt','yuv420p','-movflags','+faststart',str(temp)]
        with subprocess.Popen(cmd,stdin=subprocess.PIPE) as job:
            for i in range(self.count):
                job.stdin.write(self.frame(i).tobytes())
                if i%15==0:progress(f'合成中  {i+1} / {self.count}')
            job.stdin.close()
            check(job.wait()==0,'FFmpeg 编码失败')
        v=capture(temp)
        check(int(v.get(7))==self.count,'输出帧数异常')
        v.release()
        subprocess.run(FF+['-i',str(temp),'-f','null','-'],check=True)
        temp.rename(dest)
