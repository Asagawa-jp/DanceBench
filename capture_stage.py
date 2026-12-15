"""Run one FlowHMR stage per job, using its standard static-camera inputs."""
from pathlib import Path
import os,sys,time,gc,psutil
sys.path.insert(0,str(Path.cwd()))
os.environ['MPLCONFIGDIR']=str(Path.cwd()/'output'/'mpl')
import warnings
warnings.filterwarnings('ignore',category=FutureWarning)
from flowhmr.runtime_environments import RUNTIME
RUNTIME.configure_process()
from flowhmr.model_files import core_model_paths
from flowhmr.model_integrity import unverified_torch_weights
models=core_model_paths(None,None)
if RUNTIME.cuda_variant()=='cu121' and unverified_torch_weights(models):raise RuntimeError('Unverified checkpoint')
import numpy as np,cv2,torch
torch.set_num_threads(1);torch.set_num_interop_threads(1)
# Disable TorchScript LLVM/NNC JIT compilation on mhr_model.pt to prevent LLVM OOM under 5 GiB cap.
for _fn in ('_jit_set_texpr_fuser_enabled','_jit_override_can_fuse_on_cpu','_jit_override_can_fuse_on_gpu','_jit_set_profiling_executor','_jit_set_profiling_mode'):
 _f=getattr(torch._C,_fn,None)
 if _f is not None:_f(False)
cv2.setNumThreads(1);cv2.ocl.setUseOpenCL(False)
device=torch.device('cuda:0')
torch.cuda.set_per_process_memory_fraction(.55,device)
from flowhmr.pipeline.v2m_inference import V2MInferenceEngine as Engine,StageName,build_feature_dict,save_fbx
stage,name=sys.argv[1:]
assert name.startswith('db_') and name[3:].isalnum()
folder=Path('output')/name
folder.mkdir(exist_ok=True)
video=(folder/(name+'.mp4')).absolute()
source=cv2.VideoCapture(str(video));frames=int(source.get(7));source.release()
feature=folder/(name+'_sam3d_feat_static.pt')
boxes=folder/(name+'_bbox.npz')
cam=folder/(name+'_static_camera.npz')
dest=folder/'flowhmr_latest.npz'
def caution():
 if psutil.virtual_memory().available<2600*1024**2:raise RuntimeError('Insufficient RAM headroom')
def rest():
 torch.cuda.synchronize()
 time.sleep(.22)
 caution()
def mark(tag):
 mi=psutil.Process().memory_info()
 ca=torch.cuda.memory_allocated()//2**20 if torch.cuda.is_available() else 0
 cr=torch.cuda.memory_reserved()//2**20 if torch.cuda.is_available() else 0
 print(f'{tag} | priv={mi.private//2**20} MiB vms={mi.vms//2**20} MiB | cuda_alloc={ca} MiB cuda_res={cr} MiB',flush=True)
mark(stage+' '+name)
caution()
if stage=='detect':
 from flowhmr.utils.runtime_video_processing import VideoProcessor,build_human_detector
 assert not feature.exists()
 detector=build_human_detector(device)
 proc=VideoProcessor(detector)
 # The source clips were already cropped and resampled to 30 fps.
 meta=proc.get_video_meta(str(video))
 assert abs(meta.fps-30)<.001 and meta.total_frames==frames,meta
 proc.transcode=lambda path,**kwargs:str(video)
 engine=Engine(None,proc,None,None,None,None,device)
 class Saved(Exception):pass
 last=[-1]
 def progress(which,pct,msg):
  if which==StageName.FEATURE_EXTRACT:raise Saved
  if pct!=last[0]:
   last[0]=pct;rest()
   if pct%10==0:print(which,pct,msg)
 try:engine.process_video(str(video),str(folder.parent.absolute()),static_camera=True,sam_chunk_size=1,sam_hand_stride=1,progress_callback=progress)
 except Saved:pass
 assert cam.exists() and boxes.exists()
 mark('Tracked '+name)
det=np.load(boxes)
first,last=map(int,det['start_end'])
n=last-first+1
assert len(det['bbox'])==n and 0<=frames-n<=27 and np.isfinite(det['bbox']).all()
print('tracked',first,last,'observed',len(det['observed_frames']))
if stage=='detect':sys.exit(0)
# Keep the native model loader. Memory-map .ckpt files from disk (0 private CPU commit)
# and stream each pretrained tensor directly to GPU on assignment.
load_orig=torch.load
def _rel_ascii(p):
 try:
  rel=os.path.relpath(str(Path(p).resolve()),str(Path.cwd().resolve()))
  if rel.isascii() and Path(rel).is_file():return rel
 except Exception:pass
 return str(p)
def staged_load(src,*args,**kw):
 if isinstance(src,(str,Path)) and Path(src).suffix=='.ckpt' and kw.get('map_location')=='cpu':
  src_path=_rel_ascii(src)
  kw['map_location']=device
  return load_orig(src_path,*args,**kw)
 return load_orig(src,*args,**kw)
torch.load=staged_load
# Materialize the large linear layers directly from their pretrained tensors onto GPU.
# No weights are estimated or quantized. A missing layer fails on .to(device).
linear_init=torch.nn.Linear.__init__
linear_load=torch.nn.Linear._load_from_state_dict
def sparse_init(self,in_features,out_features,bias=True,device=None,dtype=None):
 if in_features*out_features>=131072 and device is None:device='meta'
 linear_init(self,in_features,out_features,bias=bias,device=device,dtype=dtype)
_ut_cnt=[0]
def use_trained(self,sd,prefix,metadata,*args,**kw):
 if self.weight.is_meta:
  metadata=dict(metadata,assign_to_params_buffers=True)
  for field in ('weight','bias'):
   v=getattr(self,field)
   if v is not None and prefix+field in sd:
    sd[prefix+field]=sd[prefix+field].to(device=device,dtype=v.dtype)
  _ut_cnt[0]+=1
  if _ut_cnt[0]%100==0:mark(f'load#{_ut_cnt[0]} {prefix}')
 return linear_load(self,sd,prefix,metadata,*args,**kw)
torch.nn.Linear.__init__=sparse_init
torch.nn.Linear._load_from_state_dict=use_trained
def finish_load(net):
 torch.nn.Linear.__init__=linear_init
 torch.nn.Linear._load_from_state_dict=linear_load
 torch.load=load_orig
 if any(p.is_meta for p in net.parameters()):raise RuntimeError('Missing required model weights')
 gc.collect()
 torch.cuda.empty_cache()
if stage=='generate':
 assert not dest.exists() and feature.stat().st_mtime>=video.stat().st_mtime
 tok=load_orig(feature,map_location='cpu',weights_only=True)
 assert tok.shape==(n,3072) and torch.isfinite(tok).all()
 engine=Engine.build_lite(str(models[0]),str(models[1]),device=str(device))
 finish_load(engine.pipeline)
 mark('FlowHMR lite')
 cond=build_feature_dict(tok.float(),torch.eye(4).repeat(n,1,1),device)
 rest()
 with torch.no_grad():
  output=engine.pipeline.generate(feature=cond,seeds=[0],length=n,cfg_scale=1.,step_callback=rest)
  mesh=engine.smpl_mesh({'rot6d':output['rot6d'][:,:1].reshape(1,52,6),'shapes':output['shapes'].reshape(1,-1),'trans':output['trans'][:,:1].reshape(1,3)})
  output['trans'][:,:,1]-=mesh['vertices'][:,:,1].min(-1).values[:,None]
  rest()
  save_fbx(output,length=n,output_path=str(folder/'staged.fbx'),save_npz=True,export_mesh=False,smpl_model_path=engine.smpl_model_path,body_reference=engine.body_reference)
 out=np.load(folder/'staged.npz')
 assert out['poses'].shape==(n,52,3) and all(np.isfinite(out[k]).all() for k in ('poses','trans','local_joints_positions','pelvis_world','smooth_root_pos','foot_contacts'))
 out.close()
 (folder/'staged.npz').replace(dest)
 mark('Verified '+str(dest))
 sys.exit(0)
assert stage in ('sample','sam') and not feature.exists()
from flowhmr.utils.runtime_sam_features import build_sam3d_extractor
# Both decoder heads use the identical immutable MHR model. Share one copy
# during inference, and use FlowHMR's own skeleton-only hand feedback.
from flowhmr.utils.sam_feature_only import make_hand_skeleton
jit_orig=torch.jit.load
mhr_cache={}
def shared_jit(src,*args,**kwargs):
 ref=Path(getattr(src,'name',src) if hasattr(src,'name') or isinstance(src,(str,Path)) else 'unused')
 if ref.name!='mhr_model.pt':return jit_orig(src,*args,**kwargs)
 key=str(ref.absolute())
 if key not in mhr_cache:
  mark('before mhr')
  # Use relative ASCII path so C++ TorchScript opens file directly without copying 664 MiB stream to RAM!
  rel=_rel_ascii(ref)
  mhr_cache[key]=jit_orig(rel if rel.isascii() else src,*args,**kwargs)
  mark('after mhr')
 return mhr_cache[key]
torch.jit.load=shared_jit
sam=build_sam3d_extractor(device,use_compile=False,frame_batch_size=1,hand_stride=1)
torch.jit.load=jit_orig
mhr_cache.clear()
finish_load(sam.estimator.model)
sam.fast_features=True
sam.use_gpu_preprocess=True
sam._hand_skeleton=make_hand_skeleton(sam.estimator.model.head_pose_hand)
_ef_orig=sam.extract_frames
def _ef_low(*a,**k):
 k['merge_hands']=False
 k['use_gpu_preprocess']=True
 return _ef_orig(*a,**k)
sam.extract_frames=_ef_low
torch.backends.cudnn.benchmark=False
torch.cuda.synchronize()
assert sam.estimator.model.head_pose.mhr is sam.estimator.model.head_pose_hand.mhr
assert psutil.Process().memory_info().private < 4010*1024**2,'Limited memory headroom'
mark('SAM only')
camera=np.load(cam)
print('camera keys',camera.files)
ix=np.clip(np.arange(frames)-first,0,n-1)
k=camera['K']
assert len(k)==n
kw=dict(bbox_xyxy=torch.tensor(det['bbox'][ix],dtype=torch.float32),K_all=torch.tensor(k[ix],dtype=torch.float32),frame_batch_size=1,sam_hand_stride=1)
def progress(stage,done,count,msg):
 if done%2==0:rest()
gc.collect();torch.cuda.empty_cache()
cache=folder/'serial_features';cache.mkdir(exist_ok=True)
max_new=int(os.environ.get('FLOWHMR_MAX_CHUNKS','0'))
new_done=0
chunks=[]
for start in range(first,last+1,60):
 end=min(last+1,start+60)
 path=cache/f'{start:04d}_{end:04d}.pt'
 if stage=='sample':end=start+4
 if path.exists() and stage!='sample':
  tok=load_orig(path,weights_only=True,map_location='cpu')
 else:
  if max_new>0 and new_done>=max_new:
   mark(f'paused batch {name} after {new_done} new chunks')
   sys.exit(0)
  rest()
  tok=sam.extract_video_tokens(str(video),start_frame=start,max_frames=end,progress_cb=progress,**kw).contiguous().cpu().float()
  assert tok.shape==(end-start,3072) and torch.isfinite(tok).all()
  if stage=='sample':
   mark('4 frames validated')
   sys.exit(0)
  torch.save(tok,path.with_suffix('.part'))
  path.with_suffix('.part').replace(path)
  new_done+=1
  gc.collect();torch.cuda.empty_cache()
  time.sleep(6.0)
 assert tok.shape==(end-start,3072) and torch.isfinite(tok).all()
 chunks.append(tok)
 mark(f'{name} {end}/{last+1}')
tokens=torch.cat(chunks)
assert tokens.shape==(n,3072) and torch.isfinite(tokens).all()
for index,side in enumerate(('left','right'),start=1):
 hand=tokens[:,index*1024:(index+1)*1024]
 seen=int((hand.abs().sum(1)>0).sum().item())
 mark(f'hand features {side} {seen}/{n}, stride=1')
 if not seen:raise ValueError(f'No {side} hand features were extracted')
torch.save(tokens,feature.with_suffix('.part'))
feature.with_suffix('.part').replace(feature)
mark('complete '+name)
