"""Live stage. Geometry, foot registration and atmosphere for MMD."""
import bpy as b, numpy as np, math
from math import cos,sin,pi
from mathutils import Vector
from toon import make_foot_probe
from cloth import Skirt

def smooth(a,r):
    u=np.arange(-int(r*3),int(r*3)+1)
    w=np.exp(-.5*(u/r)**2);w/=w.sum()
    return np.apply_along_axis(lambda x:np.convolve(np.pad(x,len(u)//2,mode='edge'),w,'valid'),0,a)

def arm_sample(rig,side):
    # The hand retains the captured orientation. Estimate clearance in armature space.
    chain=[rig[name+'.'+side] for name in ('腕','ひじ','手首')]
    positions=[p.head.copy() for p in chain]
    head=rig['頭'].matrix @ Vector((0,.071,0))
    pelvis=rig['下半身'].head
    probes=[(positions[-1],.034)]
    for finger in ('人指','中指','薬指','小指','親指'):
        for digit in ('１','３'):
            p=rig.get(finger+digit+'.'+side)
            if p:probes.append((p.tail.copy() if digit=='３' else p.head.copy(),.017))
    forward=0.;waist=0.
    for point,thickness in probes:
        v=point-head
        # Ellipsoidal volume for the face and fringe on this layered PMX.
        radius=.112+thickness
        h=1-(v.x/radius)**2-(v.z/(radius+.006))**2
        if h>0 and v.y<.09:
            forward=max(forward,(v.y+radius*math.sqrt(h)+.012)*min(1,h*3.3))
        v=point-pelvis
        # Use a flared envelope around the waist, including the skirt ornaments.
        if -.24<v.z<.2 and v.y<.058:
            r=min(.258,max(.09,.158-v.z*.67))+thickness
            h=1-(v.x/r)**2
            if h>0:
                blend=min(1,(v.z+.24)/.045,(.2-v.z)/.046,h*3)
                waist=max(waist,(v.y+.96*r*math.sqrt(h)+.010)*blend)
    z=positions[-1].z-pelvis.z
    lift=min(.047,waist*.4)*min(1,max(0,(.115-z)/.11))
    shift=(0,-min(.208,max(forward,waist)),lift)
    return shift,positions,[(p,p.matrix.to_quaternion(),p.rotation_quaternion.copy()) for p in chain]

def apply_hands(frames,rows,signed=False):
    from mathutils import Quaternion
    changed=set()
    for data in zip(*rows):
        offsets=np.array([row[0] for row in data])
        if signed and len(data)>1:
            offsets=.72*smooth(offsets,.94)+.28*offsets
        elif len(data)>1:
            # Filter across frames so a fingertip crossing the boundary never snaps the arm.
            raw=np.abs(offsets)
            offsets=smooth(np.maximum.reduce([np.abs(offsets),np.abs(np.vstack([offsets[:1],offsets[:-1]]))*.72,
                                               np.abs(np.vstack([offsets[1:],offsets[-1:]]))*.72]),.90)
            offsets=np.maximum(offsets,raw*.9)*[1,-1,1]
        for frame,off,(_,positions,chain) in zip(frames,offsets,data):
            if not chain or np.linalg.norm(off)<.0005:continue
            shoulder,elbow,wrist=positions
            axis=wrist-shoulder
            new=axis+Vector(off)
            a=(elbow-shoulder).length;b=(wrist-elbow).length
            if min(a,b,new.length,axis.length)<.001:continue
            d=min(a+b-.00045,max(abs(a-b)+.00045,new.length))
            pole=elbow-shoulder-axis.normalized()*(elbow-shoulder).dot(axis.normalized())
            if pole.length<.00001:continue
            pole=axis.rotation_difference(new) @ pole.normalized()
            along=(d*d+a*a-b*b)/(2*d)
            bend=math.sqrt(max(0,a*a-along*along))
            joint=shoulder+new.normalized()*along+pole*bend
            dest=shoulder+new.normalized()*d
            upper=(elbow-shoulder).rotation_difference(joint-shoulder)
            lower=(wrist-elbow).rotation_difference(dest-joint)
            # Convert the two-segment analytic solution to the PMX local FK channels.
            inherited=Quaternion()
            for (p,world,local),delta in zip(chain,(upper,lower,Quaternion())):
                q=local @ world.inverted() @ inherited.inverted() @ delta @ world
                q.normalize()
                q.make_compatible(local)
                p.rotation_quaternion=q
                p.keyframe_insert('rotation_quaternion',frame=frame,group=p.name)
                inherited=delta
            changed.add(frame)
    print('HAND CLEARANCE',len(changed),'frames',flush=True)
    return changed


def finger_check(arm):
    tracks={f.data_path for f in arm.animation_data.action.fcurves if len(f.keyframe_points)}
    rig=arm.pose.bones
    out={'expected':30,'bound':0,'moving':0,'missing':[]}
    for side in 'LR':
        for name in ('親指','人指','中指','薬指','小指'):
            for digit in ('０１２' if name=='親指' else '１２３'):
                key=name+digit+'.'+side
                p=rig.get(key)
                if not p or p.path_from_id('rotation_quaternion') not in tracks:out['missing'].append(key)
                else:out['bound']+=1
    paths={p.path_from_id('rotation_quaternion') for p in rig if p.name.startswith(('親指','人指','中指','薬指','小指')) and p.name.endswith(('.L','.R'))}
    changing=set()
    for fc in arm.animation_data.action.fcurves:
        if fc.data_path not in paths:continue
        vals=[k.co[1] for k in fc.keyframe_points]
        if vals and max(vals)-min(vals)>1e-4:changing.add(fc.data_path)
    out['moving']=len(changing)
    return out

def performance(s,arm,mesh,cfg,folder):
    skirt=Skirt(arm)
    info=dict(fingers=finger_check(arm),skirt=skirt.stats,source=cfg.get('source','npz'),
              background=cfg.get('background') or 'white',style=cfg['style'],warnings=[])
    print('FINGERS',info['fingers'],flush=True)
    if info['fingers']['missing']:info['warnings'].append('部分手指轨道未绑定，请核对 PMX 骨名')
    if s.frame_end>2 and not info['fingers']['moving']:info['warnings'].append('未检测到手指变化')
    if not skirt.chains:info['warnings'].append('无兼容的环形裙骨，未启用裙摆碰撞')
    rig=arm.pose.bones
    # For compatible D/EX rigs, use the sole vertices and the real skinned transforms.
    feet=None
    if all(name+side in mesh.vertex_groups and name+side in rig for name in ('ひざD.','足首D.','足先EX.') for side in 'LR'):
        try:
            feet=make_foot_probe(mesh,rig)
            feet()
        except ValueError:feet=None
    info['foot_contact']=bool(feet)
    if mesh.data.shape_keys:
        keys=mesh.data.shape_keys.key_blocks
        for name,value in [('にこり',.20),('にやり',.37),('口角上げ',.4),('あ',.16)]:
            if name in keys:keys[name].value=value
        if 'まばたき' in keys:
            for f in range(39,s.frame_end,109):
                for dt,v in [(-3,0),(0,1),(3,0)]:
                    keys['まばたき'].value=v
                    keys['まばたき'].keyframe_insert('value',frame=f+dt)
    z=[];xy=[];hands=[]
    avoid=all(name+side in rig and rig[name+side].rotation_mode=='QUATERNION'
              for name in ('腕.','ひじ.','手首.') for side in 'LR')
    for f in range(1,s.frame_end+1):
        s.frame_set(f)
        skirt.sample()
        if feet:z.append(feet())
        if feet:xy.append([tuple((p.head*.6+p.tail*.4)[:2]) for p in (rig['足先EX.L'],rig['足先EX.R'])])
        if avoid:hands.append([arm_sample(rig,side) for side in 'LR'])
    info['arm_clearance']=avoid
    info['arm_frames']=len(apply_hands(range(1,s.frame_end+1),hands)) if hands else 0
    if not avoid:info['warnings'].append('无兼容的手臂骨，未启用手部避让')
    if avoid:
        from hand_contact import avoid_pairs
        pair=avoid_pairs(s,mesh,rig,arm_sample,apply_hands,0 if cfg.get('draft') else 2)
        info['hand_mesh']=pair
        if not pair['enabled']:info['warnings'].append('无可识别的手部蒙皮，跳过双手相交检查')
        if pair['after']:info['warnings'].append('双手仍有网格相交，请复看 F'+'、F'.join(str(f) for f in pair['after']))
    skirt.bake()
    if not feet:return None,skirt,info
    z=np.array(z);xy=np.array(xy)
    low=z.min(1)
    with np.load(cfg['motion']) as raw:
        k=cfg['motion_start']
        joints=raw['local_joints_positions'][k:k+s.frame_end]
        floor=(joints[:,[7,8,10,11],1]-[.078,.078,.041,.041]).min(1)
        air=smooth(np.clip(floor-.022,0,.16),.95)*.75
        aim=np.zeros((len(low),2))
    lifts=z-low[:,None]+air[:,None]
    if len(low)>1:
        stance=np.exp(-(np.maximum(lifts[1:],lifts[:-1])/.044)**2)
        step=-(stance[:,:,None]*np.diff(xy,axis=0)).sum(1)/np.maximum(.45,stance.sum(1)[:,None])
        step*=np.exp(-(np.linalg.norm(step,axis=1)/.12)**2)[:,None]
        integrated=np.cumsum(np.vstack(([0,0],step)),axis=0)
        aim=smooth(integrated-smooth(integrated,12),.85)
    aim=np.clip(aim,[-.13,-.085],[.13,.085])
    h=np.maximum(-low+.001,smooth(-low+air,.75))
    root=arm.parent or arm
    origin=root.location.copy()
    print('CONTACT',len(h),h.min(),h.max(),root.name,flush=True)
    for i,(a,z0) in enumerate(zip(aim,h)):
        root.location=origin+Vector((a[0],a[1],z0))
        root.keyframe_insert('location',frame=i+1)
    s.frame_set(1)
    return (xy+aim[:,None,:],z+h[:,None]),skirt,info

def studio(s,cam,span,footdata):
    # Work in a 1.60 m stage space. Primitives in one indexed mesh keep BVH rebuilds small.
    r=span/1.47
    cx=cam.location.x
    mats=[];verts=[];faces=[];mi=[]
    def color(name,c):
        mat=b.data.materials.new(name)
        mat.use_nodes=True
        tree=mat.node_tree;tree.nodes.clear()
        node=tree.nodes.new('ShaderNodeEmission');node.inputs[0].default_value=(*c,1)
        end=tree.nodes.new('ShaderNodeOutputMaterial');end.location=(300,0)
        tree.links.new(node.outputs[0],end.inputs[0]);mat.cycles.emission_sampling='NONE'
        mats.append(mat)
        return len(mats)-1
    black=color('Midnight',(.006,.009,.021))
    base=color('Graphite',(.017,.023,.052))
    panel=color('Rack',(.04,.055,.095))
    steel=color('Titanium',(.098,.13,.20))
    ink=color('Blue steel',(.035,.07,.13))
    cyan=color('Ice',(.15,.86,.92))
    pink=color('Neon pink',(.97,.09,.29))
    paper=color('Lemon',(.98,.79,.24))
    pearl=color('Porcelain',(.62,.72,.91))
    def poly(coords,mat):
        faces.append(tuple(range(len(verts),len(verts)+len(coords))));mi.append(mat)
        verts.extend([(cx+x*r,y*r,z*r) for x,y,z in coords])
    def rect(x,y,z,w,h,mat,sk=0):
        poly([(x+i*w/2+sk*j*h/2,y,z+j*h/2) for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]],mat)
    def disc(x,y,z,r0,m,sz=1):
        poly([(x+r0*cos(i*pi/32),y,z+r0*sz*sin(i*pi/32)) for i in range(64)],m)
    def star(x,y,z,r0,m):
        poly([(x+r0*(.34 if i%2 else 1)*cos(i*pi/4+.14),y,z+r0*(.34 if i%2 else 1)*sin(i*pi/4+.14)) for i in range(8)],m)
    def plank(x,y,w,h,z,m):
        poly([(x+i*w/2,y+j*h/2,z) for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]],m)
    rect(0,1.3,1,4,3,black)
    rect(0,1.2,.88,3,1.46,base)
    # Backlit display with two-tone dot matrix, star and broken rhythm marks.
    led=color('Turquoise screen',(.039,.185,.225));shade=color('Screen pitch',(.035,.139,.185))
    rect(0,1.14,1.13,3,.72,led)
    for i in range(79):rect(0,1.13,.775+i*.009,3,.002,shade)
    for x in (-.63,.44):
        for i in range(4):rect(x+i*.058,1.115,1.22,.026,.45,ink,.58)
    for x in [-.42,.43]:
        star(x,1.10,1.23,.104,ink);star(x-.006,1.09,1.24,.084,pink)
        star(x+.076,1.08,1.32,.026,pearl)
    for i in range(75):
        ht=.03+.054*(.5+.5*sin(i*.87))**2
        rect(-1.1+i*.03,1.07,.78+ht/2,.016,ht,base)
    rect(0,1.06,.732,3,.09,color('Berry',(.29,.021,.09)))
    rect(0,1.055,.675,3,.005,pink)
    rect(0,1.05,1.5,3,.007,cyan)
    for x in [-.7,-.37,0,.37,.7]:
        for i in range(7):rect(x+i*.024-.075,1.045,.73,.012,.037,pink,.4)
    for side in [-1,1]:
        x=side*.596
        rect(x,.92,.337,.412,.67,black)
        rect(x,.90,.339,.391,.642,panel)
        rect(x,.89,.335,.365,.625,base)
        for z0,r0 in [(.218,.167),(.503,.10)]:
            for j,(rad,mat) in enumerate([(1,black),(.964,steel),(.932,base),(.87,black),(.745,panel),(.66,ink),(.635,base),(.43,black),(.40,ink),(.355,panel)]):
                disc(x,.88-j*.004,z0,r0*rad,mat)
            star(x,.83,z0,.22*r0,steel)
        for j in range(8):rect(x-.095+j*.027,.825,.633,.017,.006,cyan if j<6 else paper)
        rect(side*.373,.816,.333,.010,.568,cyan)
        rect(side*.806,.808,.342,.014,.61,pink)
        for j in range(9):rect(side*.895,.814,.07+j*.07,.08,.021,steel,.45)
    # A stage floor with illuminated concentric rings and tile seams.
    plank(0,0,6,5,-.004,black)
    for i in range(-6,7):
        for j in range(-4,3):plank(i*.355,j*.48,.352,.476,-.003,panel if (i+j)%2==0 else ink)
    for k,(radius,m) in enumerate([(.815,black),(.79,steel),(.78,base),(.714,cyan),(.70,black),(.671,steel),(.663,ink),(.55,panel)]):
        poly([(radius*cos(i*pi/64),radius*sin(i*pi/64),-.002+k*.00025) for i in range(128)],m)
    mesh=b.data.meshes.new('Signal • venue');mesh.from_pydata(verts,[],faces)
    for m in mats:mesh.materials.append(m)
    mesh.polygons.foreach_set('material_index',mi)
    obj=b.data.objects.new('Signal • venue',mesh);s.collection.objects.link(obj)
    obj.visible_shadow=False
    if footdata is not None:
        xy,heights=footdata
        for k in range(2):
            for j,mat in enumerate([base,black]):
                b.ops.mesh.primitive_circle_add(vertices=36,radius=1,fill_type='NGON')
                ob=b.context.object;ob.data.materials.append(mats[mat])
                ob.name='Sole contact'
                for i,(position,height) in enumerate(zip(xy[:,k],heights[:,k])):
                    ob.location=(*position,.0005+j*.0003)
                    w=max(.0002,1-height*(6 if j else 3))
                    ob.scale=(w*(.06 if j else .107),w*(.09 if j else .14),1)
                    ob.keyframe_insert('location',frame=i+1)
                    ob.keyframe_insert('scale',frame=i+1)
    # Looking gently down gives the fixed orthographic lens visible floor depth.
    angle=.156
    cam.rotation_euler.x=pi/2-angle
    cam.location.z=cam.location.z+6*math.tan(angle)-span*.012
    s.frame_set(1)
