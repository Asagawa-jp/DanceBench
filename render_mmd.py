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
style=cfg.get('style','signal')
game=style!='plain'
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
meshes=[o for o in s.objects if o.type=='MESH']
special=next((o for o in meshes if toon.layered(o)),None) if game else None
if special:
    toon.shade(special,style)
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
    key,band,*_=toon.LOOKS[style]
    dot.inputs[1].default_value=Vector(key).normalized()
    link(node('NewGeometry').outputs['Normal'],dot.inputs[0])
    ramp=node('ValToRGB')
    dark,light=ramp.color_ramp.elements
    dark.position=(band[0]+1)/2;light.position=(band[1]+1)/2
    dark.color={'signal':(.48,.38,.53,1),'day':(.78,.71,.69,1),'orbit':(.39,.43,.73,1)}.get(style,(.64,.55,.70,1))
    light.color={'day':(1.15,1.085,1,1),'orbit':(1.035,1.09,1.19,1)}.get(style,(1,1,1,1))
    shift=node('Math');shift.operation='MULTIPLY_ADD';shift.inputs[1].default_value=.5;shift.inputs[2].default_value=.5
    link(dot.outputs['Value'],shift.inputs[0])
    link(shift.outputs[0],ramp.inputs[0])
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
feet,skirt,quality=stage.performance(s,arm,special or max(meshes,key=lambda m:len(m.data.vertices)),cfg,folder)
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
    skirt.measure(f)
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
if skirt.stats.get('check_frames'):quality['warnings'].append('裙摆与腿部碰撞代理仍有重叠，请查看标出的帧')
(folder/'quality.json').write_text(json.dumps(quality,ensure_ascii=False,indent=2,allow_nan=False),'utf8')
print('QUALITY',quality,flush=True)
span=hi.z-lo.z
if not .1<span<20:raise ValueError('Invalid skeleton bounds')
cam.location.x=(hi.x+lo.x)/2
cam.location.z=(hi.z+lo.z)/2+.045*span
cam.data.ortho_scale=max(span*(1.265 if game else 1.32),(hi.x-lo.x)*1.49)
if game:
    if 'background' not in cfg:stage.studio(s,cam,span,feet)  # historical jobs
    else:cam.rotation_euler.x=math.pi/2-.156
    if np.isfinite(bounds).all():
        w,h=bounds[1]-bounds[0]
        x,z=bounds.mean(0)
        print('Screen envelope',bounds.tolist(),flush=True)
        cam.location.x=x
        cam.location.z=(z+6*math.sin(.156))/math.cos(.156)
        cam.data.ortho_scale=max(h/.876,w/.702)
s.frame_set(1)
if 'background' in cfg:
    # Composite in linear light to preserve antialiased hair and outline edges.
    s.render.film_transparent=True
    s.use_nodes=True
    nt=s.node_tree;nt.nodes.clear()
    layer=nt.nodes.new('CompositorNodeRLayers');layer.location=(-400,-180)
    over=nt.nodes.new('CompositorNodeAlphaOver')
    over.inputs[1].default_value=(1,1,1,1)
    if cfg['background']:
        pic=nt.nodes.new('CompositorNodeImage');pic.location=(-400,200)
        pic.image=bpy.data.images.load(str(folder/cfg['background']))
        pic.image.pack()
        plate=pic.outputs[0]
        if feet is not None and game:
            # A soft foot contact mask moves in camera space on uploaded photos only.
            w,h=s.render.resolution_x,s.render.resolution_y
            pixels=h/cam.data.ortho_scale
            y,x=np.ogrid[:h,:w]
            mask=np.zeros((h,w,4),dtype=np.float32)
            mask[...,3]=.53*np.exp(-(((x-w/2)/(.085*pixels))**2+((y-h/2)/(.022*pixels))**2))
            shadow=bpy.data.images.new('Sole falloff',width=w,height=h,alpha=True)
            shadow.pixels.foreach_set(mask.ravel());shadow.pack()
            stamp=nt.nodes.new('CompositorNodeImage');stamp.image=shadow;stamp.location=(-1010,440)
            pic.location=(-1010,900)
            for k in range(2):
                move=nt.nodes.new('CompositorNodeTranslate');move.location=(-780,750-k*260)
                mix=nt.nodes.new('CompositorNodeAlphaOver');mix.location=(-530+k*230,970-k*320)
                nt.links.new(stamp.outputs[0],move.inputs[0])
                nt.links.new(plate,mix.inputs[1]);nt.links.new(move.outputs[0],mix.inputs[2])
                for i,(pos,dist) in enumerate(zip(feet[0][:,k],feet[1][:,k])):
                    dx=(pos[0]-cam.location.x)*pixels
                    dy=((pos[1]-cam.location.y)*math.sin(.156)-cam.location.z*math.cos(.156))*pixels
                    for port,val in ((move.inputs[1],dx),(move.inputs[2],dy),(mix.inputs[0],max(0.,1.-dist*7))):
                        port.default_value=float(val)
                        port.keyframe_insert('default_value',frame=i+1)
                plate=mix.outputs[0]
        nt.links.new(plate,over.inputs[1])
    nt.links.new(layer.outputs['Image'],over.inputs[2])
    out=nt.nodes.new('CompositorNodeComposite');out.location=(300,0)
    nt.links.new(over.outputs[0],out.inputs[0])
s.render.filepath='//frames/f'
if cfg.get('draft'):
    from review_render import preview
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'draft.blend'),relative_remap=True)
    preview(s,folder,'prepare',quality)
else:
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
