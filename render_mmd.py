"""Run only in the pinned Blender with MMD Tools enabled."""
import sys, math, time, json
from pathlib import Path
import bpy
from mathutils import Vector
folder=Path(sys.argv[sys.argv.index('--')+1])
cfg=json.loads((folder/'scene.json').read_text('utf8'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
sys.dont_write_bytecode=True
import toon,stage
game=cfg.get('style')=='signal'
bpy.ops.wm.read_factory_settings(use_empty=True)
try:
    import addon_utils
    addon_utils.enable("bl_ext.user_default.mmd_tools",default_set=False,persistent=False)
except Exception as e:print(e)
s=bpy.context.scene
s.render.engine='CYCLES'
s.cycles.device='CPU'
s.render.threads_mode='FIXED'
s.render.threads=1
s.cycles.samples=cfg['samples']
s.cycles.use_denoising=False
s.cycles.max_bounces=1
s.cycles.transparent_max_bounces=24
s.render.resolution_x=cfg['width']
s.render.resolution_y=cfg['width']*5//4
s.render.resolution_percentage=100
s.render.fps=30
s.frame_start=1
s.frame_end=cfg['frames']
s.view_settings.view_transform='Standard'
s.render.image_settings.file_format='PNG'
s.render.image_settings.color_mode='RGB'
s.world=bpy.data.worlds.new('Studio')
s.world.use_nodes=True
s.world.node_tree.nodes['Background'].inputs[0].default_value=(.55,.72,.92,1)
pmx=Path(cfg['model'])
status=bpy.ops.mmd_tools.import_model(filepath=str(pmx),scale=.08,types={'MESH','ARMATURE','MORPHS'},rename_bones=True)
assert 'FINISHED' in status,status
arm=next(o for o in s.objects if o.type=='ARMATURE')
rig=arm.pose.bones
special=next((o for o in s.objects if o.type=='MESH' and toon.layered(o)),None) if game else None
if special:
    toon.shade(special)
    print('TOON layered PMX',special.name,flush=True)
for k in ('頭','センター','上半身','下半身'):
    if k not in rig:raise ValueError('Missing MMD bone '+k)
for mat in bpy.data.materials:
    if not mat.users or not mat.node_tree:continue
    nt=mat.node_tree
    tex=nt.nodes.get('mmd_base_tex')
    if not tex or not tex.image:continue
    image=tex.image
    nt.nodes.clear()
    def node(t):return nt.nodes.new('ShaderNode'+t)
    link=nt.links.new
    t=node('TexImage');t.image=image
    dot=node('VectorMath');dot.operation='DOT_PRODUCT'
    dot.inputs[1].default_value=(-.42,-.72,.55)
    link(node('NewGeometry').outputs['Normal'],dot.inputs[0])
    ramp=node('ValToRGB')
    dark,light=ramp.color_ramp.elements
    dark.position=.12;dark.color=(.64,.55,.70,1)
    light.position=.26
    link(dot.outputs['Value'],ramp.inputs[0])
    mul=node('MixRGB');mul.blend_type='MULTIPLY';mul.inputs[0].default_value=1
    link(t.outputs['Color'],mul.inputs[1]);link(ramp.outputs[0],mul.inputs[2])
    emit=node('Emission');link(mul.outputs[0],emit.inputs[0])
    cut=node('Math');cut.operation='GREATER_THAN';cut.inputs[1].default_value=.45
    link(t.outputs['Alpha'],cut.inputs[0])
    mix=node('MixShader');link(cut.outputs[0],mix.inputs[0])
    link(node('BsdfTransparent').outputs[0],mix.inputs[1]);link(emit.outputs[0],mix.inputs[2])
    link(mix.outputs[0],node('OutputMaterial').inputs[0])
bpy.ops.object.select_all(action='DESELECT')
arm.select_set(True)
bpy.context.view_layer.objects.active=arm
status=bpy.ops.mmd_tools.import_vmd(filepath=str(folder/'motion.vmd'),scale=.08,margin=0,use_nla=False,update_scene_settings=False)
assert 'FINISHED' in status and arm.animation_data and arm.animation_data.action
action=arm.animation_data.action
print('ACTION',action.frame_range,len(action.fcurves),flush=True)
if len(action.fcurves)<20:raise ValueError('Insufficient animation channels')
for p in rig:
    for c in p.constraints:
        if c.type=='IK' and any(k in p.name for k in ['ひざ','膝','足','つま先']):c.mute=True
s.frame_start=1;s.frame_end=cfg['frames']
s.render.fps=30
s.frame_set(1)
feet=stage.performance(s,arm,special,cfg,folder) if game else None
bpy.ops.object.camera_add(location=(0,-6,0),rotation=(math.pi/2,0,0))
cam=s.camera=bpy.context.object
cam.data.type='ORTHO'
# Fit a single camera to all animated head, wrist, toe and knee positions.
landmarks=[p for p in rig if any(k in p.name for k in ['頭','手首','中指','ひざ','足首','足先','つま先','肩']) and 'IK' not in p.name and 'ＩＫ' not in p.name]
lo=Vector((100,100,100));hi=-lo
if game:
    import numpy as np
    visible=[o for o in s.objects if o.type=='MESH' and not o.hide_render and not o.hide_get() and len(o.data.vertices)>0]
    bounds=np.array([[math.inf,math.inf],[-math.inf,-math.inf]])
    projection=np.array([[1,0,0],[0,math.sin(.156),math.cos(.156)]])
for f in range(1,s.frame_end+1):
    s.frame_set(f)
    if game:
        dg=bpy.context.evaluated_depsgraph_get()
        for obj in visible:
            ev=obj.evaluated_get(dg)
            verts=ev.data.vertices
            if not len(verts):continue
            coords=np.empty(len(verts)*3,np.float32)
            verts.foreach_get('co',coords)
            mat=projection@np.asarray(ev.matrix_world)[:3,:]
            screen=coords.reshape(-1,3)@mat[:,:3].T+mat[:,3]
            bounds[0]=np.minimum(bounds[0],screen.min(0))
            bounds[1]=np.maximum(bounds[1],screen.max(0))
    for p in landmarks:
        for v in [p.head,p.tail]:
            w=arm.matrix_world@v
            for k in (0,2):
                lo[k]=min(lo[k],w[k]);hi[k]=max(hi[k],w[k])
span=hi.z-lo.z
if not .1<span<20:raise ValueError('Invalid skeleton bounds')
cam.location.x=(hi.x+lo.x)/2
cam.location.z=(hi.z+lo.z)/2+.045*span
cam.data.ortho_scale=max(span*(1.265 if game else 1.32),(hi.x-lo.x)*1.49)
if game:
    stage.studio(s,cam,span,feet)
    if np.isfinite(bounds).all():
        w,h=bounds[1]-bounds[0]
        x,z=bounds.mean(0)
        print('Screen envelope',bounds.tolist(),flush=True)
        cam.location.x=x
        cam.location.z=(z+6*math.sin(.156))/math.cos(.156)
        cam.data.ortho_scale=max(h/.876,w/.702)
s.frame_set(1)
s.render.filepath='//frames/f'
if not (folder/'dance.blend').exists():
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'dance.blend'),relative_remap=True)
for f in range(1,s.frame_end+1):
    dest=folder/'frames'/f'f{f:06d}.png'
    if dest.exists() and dest.stat().st_size>1024:continue
    s.frame_set(f)
    s.render.filepath=str(dest)
    bpy.ops.render.render(write_still=True)
    print('DANCE_FRAME',f,flush=True)
    if f%100==0 and f<s.frame_end:time.sleep(20)
