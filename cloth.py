"""Lightweight rig-space skirt solver. No external physics add-on or global cache."""
import re
from collections import Counter
import numpy as np
from mathutils import Vector,Quaternion

def norm(x):return np.sqrt((x*x).sum(-1,keepdims=True)).clip(1e-8)
def unit(x):return x/norm(x)

def panels(rig):
    # Discover an actual skirt hierarchy. Never guess from bone order or touch hair.
    tag=re.compile(r"^(?:q_\d+_\d+$)|(?:skirt|スカート|裙)",re.I)
    names={p.name for p in rig if tag.search(p.name)}
    chains=[]
    for p in rig:
        if p.name not in names or not p.parent or p.parent.name in names:continue
        chain=[p]
        while len(chain)<24:
            children=[c for c in chain[-1].children if c.name in names]
            if len(children)!=1:break
            chain+=children
        if len(chain)<2:continue
        # A terminal reference bone locates the hem but has no driven segment.
        if any(c.rotation_mode!='QUATERNION' or c.lock_rotation[0] and all(c.lock_rotation)
               or any(not k.mute and k.influence for k in c.constraints) for c in chain[:-1]):continue
        if any((c.head-d.head).length<.001 or (c.tail-d.head).length>.012 for c,d in zip(chain,chain[1:])):continue
        if chain[0].bone.head_local.z-chain[-1].bone.head_local.z<.035:continue
        chains.append(chain)
    if not chains:return []
    n,parent=Counter((len(c),c[0].parent.name) for c in chains).most_common(1)[0][0]
    chains=[c for c in chains if len(c)==n and c[0].parent.name==parent]
    if len(chains)<4:return []
    xy=np.array([tuple(c[-1].bone.head_local[:2]) for c in chains])
    xy-=xy.mean(0)
    angles=np.arctan2(xy[:,1],xy[:,0])
    if np.diff(np.r_[np.sort(angles),angles.min()+2*np.pi]).max()>2.45:return []
    return [chains[i] for i in np.argsort(angles)]

def push(points,legs,scale):
    # Vectorized nearest-point projection on four tapered leg capsules.
    a=legs[:,:-1].reshape(4,3)
    ab=legs[:,1:].reshape(4,3)-a
    v=points[...,None,:]-a
    t=((v*ab).sum(-1)/np.maximum((ab*ab).sum(-1),1e-8)).clip(0,1)
    d=v-t[...,None]*ab
    radii=scale*(np.array([.092,.069]*2)-t*np.array([.023,.017]*2))
    # Ease into the fitted waist near the anchor ring.
    w=np.linspace(0,1,len(points)).reshape(-1,1,1)
    radii=radii*np.minimum(1,.58+1.12*w)
    delta=(radii[...,None]-norm(d)).clip(0)
    outward=points-points.mean(axis=1,keepdims=True)
    outward[...,2]=0
    direction=unit(d)
    normal=unit(outward)[...,None,:]
    inward=(direction*normal).sum(-1,keepdims=True).clip(-1,0)
    correction=unit(direction+normal*(.16-inward))*delta
    return correction.sum(-2),delta

def correction(x,legs,scale):
    # Test the chord between panels as well as the bone nodes.
    a,da=push(x,legs,scale)
    b,db=push(.5*(x+np.roll(x,-1,1)),legs,scale)
    delta=a+.5*(b+np.roll(b,1,1))
    return delta,float(max(da[1:].max(),db[1:].max()))

class Skirt:
    def __init__(self,arm):
        self.rig=rig=arm.pose.bones
        self.action=arm.animation_data.action
        self.legs=[[rig.get(n+'.'+side) for n in ('足','ひざ','足首')] for side in 'LR']
        self.chains=panels(rig) if all(all(line) for line in self.legs) else []
        self.records=[]
        self.stats={'enabled':False,'panels':len(self.chains)}
        if not self.chains:return
        self.rows=list(zip(*self.chains))
        self.parent=self.chains[0][0].parent
        self.rest=np.array([[tuple(c.bone.head_local) for c in row] for row in self.rows])
        self.local=[[c.rotation_quaternion.copy() for c in row] for row in self.rows[:-1]]
        self.world=[[c.matrix.to_quaternion() for c in row] for row in self.rows[:-1]]
        self.reference=self.parent.matrix.to_quaternion().inverted()
        animated={c.data_path for c in self.action.fcurves}
        if any(p.path_from_id('rotation_quaternion') in animated for row in self.rows for p in row):
            self.chains=[];return
        self.scale=np.clip((self.legs[0][0].bone.head_local-self.legs[0][1].bone.head_local).length/.34,.55,1.85)
        self.stats.update(enabled=True,bones=(len(self.rows)-1)*len(self.chains),
                          before_mm=0.,after_mm=0.,check_frames=[])
    def legs_xyz(self):return np.array([[tuple(p.head) for p in line] for line in self.legs])
    def sample(self):
        if not self.chains:return
        mat=self.parent.matrix@self.parent.bone.matrix_local.inverted()
        goal=self.rest@np.array(mat.to_3x3()).T+np.array(mat.translation)
        self.records.append((goal,self.legs_xyz(),self.parent.matrix.to_quaternion()@self.reference))
    def bake(self):
        if not self.records:return
        rest=self.rest
        lengths=norm(np.diff(rest,axis=0))
        seams=norm(np.roll(rest,-1,1)-rest)
        follow=np.linspace(.23,.034,len(rest))[:,None,None]
        last,prevlegs,_=self.records[0]
        x=last.copy();velocity=np.zeros_like(x)
        keys=np.zeros((len(self.records),len(rest)-1,rest.shape[1],4),dtype=np.float32)
        for frame,(goal,legs,turn) in enumerate(self.records):
            before=correction(goal,legs,self.scale)[1]
            self.stats['before_mm']=max(self.stats['before_mm'],round(before*1000,2))
            for step in range(1,7):
                t=step/6
                guide=last+(goal-last)*t
                limb=prevlegs+(legs-prevlegs)*t
                old=x.copy()
                x+=.79*velocity+(guide-x)*follow
                x[...,2]-=9.81/(180*180)
                x[0]=guide[0]
                for _ in range(3):
                    # Sew adjacent panels. Relax longitudinal strain with pinned top.
                    edge=np.roll(x,-1,1)-x
                    pull=edge*(1-seams/norm(edge))
                    x[1:]+=.22*(pull-np.roll(pull,1,1))[1:]
                    edge=np.diff(x,axis=0)
                    pull=edge*(1-lengths/norm(edge))
                    x[1:]-=.47*pull
                    x[1:-1]+=.47*pull[1:]
                    x[1]-=.47*pull[0]
                    delta,_=correction(x,limb,self.scale)
                    x[1:]+=.67*delta[1:]
                velocity=x-old
            last=goal;prevlegs=legs
            # Project onto fixed-length FK links. Keep twist and cancel inherited bend.
            solved=goal[0].copy()
            inherit=[Quaternion() for _ in self.chains]
            for i,row in enumerate(self.rows[:-1]):
                guide=goal[i+1]-goal[i]
                vec=.63*(x[i+1]-x[i])+.37*(x[i+1]-solved)
                target=unit(vec)*lengths[i]
                solved+=target
                for j,p in enumerate(row):
                    delta=Vector(guide[j]).rotation_difference(Vector(target[j]))
                    w=turn@self.world[i][j]
                    q=self.local[i][j]@w.inverted()@inherit[j].inverted()@delta@w
                    q.normalize()
                    if frame and np.dot(keys[frame-1,i,j],tuple(q))<0:q.negate()
                    keys[frame,i,j]=tuple(q)
                    inherit[j]=delta
        assert np.isfinite(keys).all()
        for i,row in enumerate(self.rows[:-1]):
            for j,p in enumerate(row):
                for index in range(4):
                    values=keys[:,i,j,index]
                    fc=self.action.fcurves.new(p.path_from_id('rotation_quaternion'),index=index,action_group=p.name)
                    fc.keyframe_points.add(len(values))
                    fc.keyframe_points.foreach_set('co',np.column_stack((np.arange(1,len(values)+1),values)).astype(np.float32).ravel())
                    fc.update()
        print('SKIRT',self.stats,flush=True)
    def measure(self,f):
        if not self.chains:return
        xyz=np.array([[tuple(c.head) for c in row] for row in self.rows])
        depth=round(1000*correction(xyz,self.legs_xyz(),self.scale)[1],2)
        self.stats['after_mm']=max(self.stats['after_mm'],depth)
        if depth>6:self.stats['check_frames'].append(f)
