"""Check actual deformed triangles of the two PMX hands, then re-evaluate the result."""
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

DIGITS=('手首','親指','人指','人差指','中指','薬指','小指')
class Hands:
    def __init__(self,mesh,rig):
        self.mesh=mesh
        self.rig=rig
        self.dg=bpy.context.evaluated_depsgraph_get()
        self.halves=[]
        # Use the evaluated topology so the check includes the same skinning as the render.
        data=mesh.evaluated_get(self.dg).data
        self.count=len(data.vertices)
        data.calc_loop_triangles()
        triangles=np.empty(len(data.loop_triangles)*3,np.int32)
        data.loop_triangles.foreach_get("vertices",triangles)
        triangles=triangles.reshape(-1,3)
        indices=np.empty(len(data.loop_triangles),np.int32)
        data.loop_triangles.foreach_get('material_index',indices)
        for i,mat in enumerate(data.materials):
            if mat and mat.name.startswith('Outline'):triangles=triangles[indices!=i];break
        groups=[set(g.index for g in mesh.vertex_groups if g.name.endswith('.'+k) and g.name.startswith(DIGITS)) for k in 'LR']
        if not all(groups):return
        labels=np.zeros(self.count,dtype=np.int8)
        for v in data.vertices:
            for k,part in enumerate(groups):
                if sum(g.weight for g in v.groups if g.group in part)>.48:
                    labels[v.index]=k+1;break
        for k in (1,2):
            tris=triangles[(labels[triangles]==k).all(1)]
            if not len(tris):self.halves=[];return
            idx,faces=np.unique(tris.ravel(),return_inverse=True)
            self.halves.append((idx,faces.reshape(-1,3).tolist()))
        print('HAND MESH',[(len(ids),len(faces)) for ids,faces in self.halves],flush=True)
    def points(self):
        data=self.mesh.evaluated_get(self.dg).data
        if len(data.vertices)!=self.count:raise ValueError('PMX evaluated topology changed during the clip')
        coords=np.empty(self.count*3,np.float32)
        data.vertices.foreach_get('co',coords)
        return [coords.reshape(-1,3)[ids] for ids,_ in self.halves]
    def tree(self,k,x):
        return BVHTree.FromPolygons(x.tolist(),self.halves[k][1],all_triangles=True,epsilon=0)
    def overlap(self,pts):
        a,b=pts
        if (a.max(0)<b.min(0)).any() or (b.max(0)<a.min(0)).any():return 0
        return len(self.tree(0,a).overlap(self.tree(1,b)))
    def displacement(self,pts,front):
        # Move the nearer hand a little forward. Try a restrained side shift if
        # separating along the camera ray would change the pose too much.
        a,b=pts[front],pts[1-front]
        other=self.tree(1-front,b)
        sign=1 if a[:,0].mean()>b[:,0].mean() else -1
        options=[(0,-1,0),(.55*sign,-.835,0),(sign,0,0)]
        best=np.array([0.,-.107,0.])
        score=.108
        for direction,cost in zip(options,[1.,1.45,2.15]):
            direction=np.array(direction)
            for step in range(1,19):
                d=step*.006
                if d*cost>=score:break
                if not other.overlap(self.tree(front,a+direction*d)):
                    best=direction*(d+.004)
                    score=d*cost
                    break
        return best

def avoid_pairs(scene,mesh,rig,sample,apply,passes=2):
    surface=Hands(mesh,rig)
    stats={'enabled':bool(surface.halves),'before':{},'after':{},'adjusted':[]}
    if not surface.halves:return stats
    n=scene.frame_end
    changed=set()
    frames=range(1,n+1)
    active=set(frames)
    for iteration in range(passes+1):
        hits={}
        for f in sorted(active):
            scene.frame_set(f)
            pair=surface.points()
            overlap=surface.overlap(pair)
            if overlap:hits[f]=(pair,overlap)
        counts={f:v[1] for f,v in hits.items()}
        print('HAND MESH CONTACT',iteration,counts,flush=True)
        if iteration==0:stats['before']=counts
        stats['after']=counts
        if not hits or iteration==passes:break
        # Stick to one front hand per gesture. Spread the correction over the
        # neighboring frames so the wrist does not jump at the point of contact.
        groups=[]
        for f in hits:
            if not groups or f-groups[-1][-1]>6:groups.append([])
            groups[-1].append(f)
        offsets=np.zeros((n,2,3))
        for group in groups:
            front=int(np.median([hits[f][0][0][:,1].mean()-hits[f][0][1][:,1].mean() for f in group])>0)
            for f in group:
                shift=surface.displacement(hits[f][0],front)
                for j,gain in enumerate((1.,.91,.65,.36,.13)):
                    for i in {f-1-j,f-1+j}:
                        if 0<=i<n and np.linalg.norm(offsets[i,front])<np.linalg.norm(shift)*gain:
                            offsets[i,front]=shift*gain
        active={i+1 for i in range(n) if np.any(offsets[max(0,i-3):i+4])}
        # Keep the complete timeline for filtering, including the zero boundaries.
        rows=[]
        for f in frames:
            if f not in active:
                rows.append([((0.,0.,0.),None,None)]*2)
                continue
            scene.frame_set(f)
            rows.append([(offsets[f-1,k],*sample(rig,side)[1:]) for k,side in enumerate('LR')])
        changed.update(apply(frames,rows,signed=True))
    stats['adjusted']=sorted(changed)
    return stats
