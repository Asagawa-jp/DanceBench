"""Toon shading for layered PMX materials. No bundled textures."""
import bpy as b
from mathutils import Vector
import numpy as np
def make_foot_probe(o,rig):
    # Rest vertices, decomposed by bone weight. All coordinates in armature space.
    curves=[]
    for side,sign in [('L',1),('R',-1)]:
        verts=[v for v in o.data.vertices if v.co.z<.103 and v.co.x*sign>0]
        mats=[]
        for n in ('足首D.','足先EX.','ひざD.'):
            p=rig[n+side]
            g=o.vertex_groups[p.name].index
            w=np.array([next((i.weight for i in v.groups if i.group==g),0.) for v in verts])
            xyz1=np.array([(*v.co,1.) for v in verts])*w[:,None]
            mats.append((p,xyz1@np.array(p.bone.matrix_local.inverted()).T))
        good=sum(m[:,3] for p,m in mats)>.99
        curves.append([(p,m[good]) for p,m in mats])
    def sample():
        return [float(np.min(sum(m @ np.array(p.matrix[2]) for p,m in mats))) for mats in curves]
    return sample


def layered(o):
 if not (all(o.data.materials.find(k)>=0 for k in ('髮+','肌','体','髮','颜','睫眉')) and 'sp.png' in b.data.images and '体.png' in b.data.images):
  return False
 for mat in o.data.materials:
  if not mat or not mat.node_tree:return False
  tex=mat.node_tree.nodes.get('mmd_base_tex')
  if mat.name!='髮+' and (not tex or not tex.image):return False
 return True

# Each preset controls the key, band transition and ink separately from the plate.
LOOKS={
 'signal':((-.58,-.78,.73),(-.22,-.091),(.107,.039,.067,1),.00143,(.103,.112,.13,1)),
 'day':((.48,-.62,.89),(-.38,.23),(.158,.085,.097,1),.00084,(.125,.093,.054,1)),
 'orbit':((-.83,-.56,.35),(-.04,.072),(.038,.033,.11,1),.00112,(.12,.23,.39,1)),
 'plain':((-.42,-.72,.55),(.12,.26),(.09,.09,.09,1),0,(0,0,0,1))}
def shade(o,style='signal'):
 key_dir,band,ink_color,ink_width,rim_color=LOOKS[style]
 ng=b.data.node_groups.new('PMX • single surface hair','GeometryNodeTree')
 for d in ['INPUT','OUTPUT']:ng.interface.new_socket(name='Geometry',in_out=d,socket_type='NodeSocketGeometry')
 gi=ng.nodes.new('NodeGroupInput');go=ng.nodes.new('NodeGroupOutput');sel=ng.nodes.new('GeometryNodeMaterialSelection');dele=ng.nodes.new('GeometryNodeDeleteGeometry')
 sel.inputs['Material'].default_value=b.data.materials['髮+'];dele.domain='FACE'
 ng.links.new(gi.outputs[0],dele.inputs[0]);ng.links.new(sel.outputs[0],dele.inputs['Selection']);ng.links.new(dele.outputs[0],go.inputs[0])
 gi.location=(-430,100);sel.location=(-430,-70);dele.location=(-130,100);go.location=(100,100)
 o.modifiers.new('MMD highlight transfer','NODES').node_group=ng
 # The PMX author uses a second mesh layer for skin and an identical layer for hair shine.
 # Keep this non-destructive: mask coplanar triangles after the armature has been evaluated.
 def keyface(p):
  return tuple(sorted(tuple(round(v,5) for v in o.data.vertices[i].co) for i in p.vertices))
 mes=o.data
 is_skin=mes.materials.find('肌');is_body=mes.materials.find('体');hair_over=mes.materials.find('髮+')
 dupes={keyface(p) for p in mes.polygons if p.material_index==is_skin}
 mask=mes.attributes.new('Layered PMX surface','BOOLEAN','FACE')
 values=[p.material_index==hair_over or (p.material_index==is_body and keyface(p) in dupes) for p in mes.polygons]
 print("Coplanar layers",sum(values))
 mask.data.foreach_set('value',values)
 ng.nodes.remove(sel)
 sel=ng.nodes.new('GeometryNodeInputNamedAttribute');sel.data_type='BOOLEAN'
 sel.inputs['Name'].default_value=mask.name;sel.location=(-435,-90);sel.width=230
 ng.links.new(sel.outputs['Attribute'],dele.inputs['Selection'])
 joins=dele
 def put(sock,v):
  if isinstance(v,b.types.NodeSocket): L(v,sock)
  else: sock.default_value=v
 def new(typ,name=None,**kwargs):
  n=N.new('ShaderNode'+typ)
  if name:n.label=name
  for k,v in kwargs.items():setattr(n,k,v)
  return n
 def mix(fac,a1,a2,mode='MIX',name=''):
  n=new('MixRGB',name,blend_type=mode)
  for i,v in enumerate([fac,a1,a2]):put(n.inputs[i],v)
  return n.outputs[0]
 def mathnode(op,u,v):
  n=new('Math',operation=op);put(n.inputs[0],u);put(n.inputs[1],v)
  return n.outputs[0]
 def tex(img,label='',coord=None):
  n=new('TexImage',label or img,image=b.data.images[img])
  if coord:put(n.inputs[0],coord)
  return n
 def layout(end):
  depths={}
  def rec(n,level):
   if level<=depths.get(n,-1):return
   depths[n]=level
   for port in n.inputs:
    for link in port.links:rec(link.from_node,level+1)
  rec(end,0)
  pos={}
  for n,l in depths.items():
   n.location=(430-315*l,pos.get(l,330))
   pos[l]=n.location.y-({'BSDF_PRINCIPLED':700,'TEX_IMAGE':340,'VALTORGB':310}.get(n.type,220))
 def uvspot(cx,cy,sx,sy,blur=.5,uvout=None):
  if uvout is None:uvout=new('TexCoord').outputs['UV']
  step=new('VectorMath','Offset',operation='SUBTRACT')
  put(step.inputs[0],uvout);put(step.inputs[1],(cx,cy,0))
  scale=new('VectorMath','Size',operation='MULTIPLY');put(scale.inputs[0],step.outputs[0]);put(scale.inputs[1],(1/sx,1/sy,0))
  r=new('VectorMath','Radius',operation='LENGTH');put(r.inputs[0],scale.outputs[0])
  mask=new('MapRange','Feather',interpolation_type='SMOOTHERSTEP');put(mask.inputs[0],r.outputs['Value'])
  put(mask.inputs[1],1-blur);put(mask.inputs[2],1.);put(mask.inputs[3],1.);put(mask.inputs[4],0.)
  return mask.outputs[0]
 for m in list(o.data.materials):
  name=m.name
  if name=='髮+':continue
  old=m.node_tree.nodes.get('mmd_base_tex').image.name
  nt=m.node_tree;N=nt.nodes;L=nt.links.new
  N.clear()
  end=new('OutputMaterial')
  t=tex(old);col=t.outputs[0];alpha=None
  face=name=='颜'
  hair=name in ['髮','髮2']
  skin=name in ['肌','肌2']
  eye=name in ['目光','目','白目','目影','睫眉','口线','口舌','齿','颜2']
  if name=='肌':
   col=mix(t.outputs[1],tex('体.png','Gloves and cuffs').outputs[0],col,name='Restore opaque fabric')
  if name in ['目光','目','目影','睫眉']:
   alpha=t.outputs[1]
  if name=='目光':alpha=mathnode('MULTIPLY',alpha,.65)
  if hair:
   tip=tex('sp.png','Bang highlight mask')
  sat=new('HueSaturation')
  put(sat.inputs['Saturation'],(.97 if style=="day" else 1.12 if style=="orbit" and not skin else 1.015 if hair else 1.04 if skin else 1.07));put(sat.inputs['Color'],col);col=sat.outputs[0]
  def ndotl(direction):
   dot=new('VectorMath','Studio key direction',operation='DOT_PRODUCT')
   put(dot.inputs[0],new('NewGeometry').outputs['Normal']);put(dot.inputs[1],Vector(direction).normalized())
   return dot.outputs['Value']
  def fade(o,lo,hi):
   r=new('MapRange',interpolation_type='SMOOTHSTEP')
   for j,v in enumerate([o,lo,hi]):put(r.inputs[j],v)
   return r.outputs[0]
  def curve(v,k):
   n=new('Gamma');put(n.inputs[0],v);put(n.inputs[1],k)
   return n.outputs[0]
  def colored(col,ton):return mix(1,col,(*ton,1),'MULTIPLY')
  def expose(x,val):
   e=new('Emission');put(e.inputs[0],x);put(e.inputs[1],val)
   return e
  if eye:
   if name=='白目':col=mix(.6,col,(1.0,.94,.95,1))
   if name=='目影':alpha=mathnode('MULTIPLY',alpha,.38)
   if name=='目光':
    alpha=fade(t.outputs[1],.045,.21)
    split=new('SeparateXYZ');put(split.inputs[0],new('TexCoord').outputs['UV'])
    alpha=mathnode('MULTIPLY',alpha,mathnode('ADD',.1,mathnode('MULTIPLY',.9,fade(split.outputs[1],.09,.104))))
   if name=='口舌':col=colored(col,(1,.6,1.21))
   if name=='目':
    col=curve(col,.755)
    col=mix(.085,col,(.92,.88,1,1))
    col=mix(uvspot(.892,.115,.016,.013,.31),col,(2,2,2,1),'ADD')
   surf=expose(col,1.15 if name=='目' else 1.08 if name=='目光' else .986 if name=='白目' else 1)
  else:
   facing=ndotl(key_dir)
   if face:
    uv=new('TexCoord').outputs['UV']
    lc=uvspot(.36,.556,.118,.065,1,uv);rc=uvspot(.64,.556,.118,.065,1,uv)
    col=mix(mathnode('MULTIPLY',mathnode('MAXIMUM',lc,rc),.126),col,(.98,.295,.28,1),name='Blush')
    col=colored(col,(1.38,1.47,1.43))
    col=mix(uvspot(.495,.524,.007,.016,.61,uv),col,(1.3,1.20,1.16,1),name='Nose glint')
    # Face stays bright even under the fringe
    ao=new('AmbientOcclusion','Soft hair contact');ao.samples=2;ao.inputs['Distance'].default_value=.021
    col=mix(.27,col,mix(fade(ao.outputs[1],.13,.87),(.42,.26,.29,1),(1,1,1,1)),'MULTIPLY')
    surf=expose(col,1.01)
   else:
    if hair: shadow=(.764,.54,.64,1);lit=(1.115,1.19,1.178,1)
    elif skin:shadow=(.81,.56,.55,1);lit=(1.21,1.16,1.16,1)
    else:shadow=(.48,.53,.65,1);lit=(1.16,1.20,1.24,1)
    if style=='day':
     shadow=(.86,.704,.71,1) if skin else (.71,.72,.82,1)
     lit=(1.28,1.205,1.105,1)
    elif style=='orbit':
     shadow=(.745,.51,.625,1) if skin else (.39,.425,.725,1)
     lit=(1.21,1.16,1.19,1) if skin else (1.07,1.19,1.38,1)
    ramp=mix(fade(facing,*band),shadow,lit,name='Key band')
    col=mix(1,col,ramp,'MULTIPLY')
    if hair:
     col=mix(.72,col,mix(fade(facing,.22,.89),(1,.91,.88,1),(1.05,1.08,1.074,1)),'MULTIPLY')
     lightness=new("RGBToBW");put(lightness.inputs[0],col)
     col=mix(mathnode("MULTIPLY",.22,fade(lightness.outputs[0],.147,.49)),col,(1,.646,.71,1),name="Pastel pink")
     col=mix(mathnode('MULTIPLY',tip.outputs[1],.45 if style=='day' else .92 if style=='orbit' else .73),col,(1.17,1.025,1.0,1),name='Ribbon gloss')
    else:
     col=mix(.29,col,mix(fade(facing,.14,.63),(.73,.73,.85,1),(1.05,1.03,1,1)),'MULTIPLY')
    ao=new('AmbientOcclusion','Narrow contact shadows');ao.samples=2;ao.inputs['Distance'].default_value=.032
    oc=mix(fade(ao.outputs[1],.34,.78),(.31,.205,.34,1),(1,1,1,1))
    col=mix(.39 if skin else .26 if hair else .39,col,oc,'MULTIPLY','Contact')
    if not skin:
     edge=new('LayerWeight');edge.inputs[0].default_value=.5
     rim=mathnode('MULTIPLY',fade(edge.outputs['Facing'],.56 if style=='orbit' else .73,.87),fade(ndotl((.65,.27,.6)),.1,.5))
     col=mix(rim,col,rim_color,'ADD','Edge light')
   surf=expose(col,1.012)
  if alpha:
   cut=new('MixShader');put(cut.inputs[0],alpha);put(cut.inputs[1],new('BsdfTransparent').outputs[0]);put(cut.inputs[2],surf.outputs[0]);surf=cut
  put(end.inputs[0],surf.outputs[0])
  layout(end)
  m.cycles.emission_sampling='NONE'
 # Backface hull ink, on the deforming character only.
 ink_attr=mes.attributes.new('Ink area','BOOLEAN','FACE')
 ink_attr.data.foreach_set('value',[mes.materials[p.material_index].name in {'颜','髮','髮2','肌','体','体2','裙饰1','裙饰2','肌2','带'} for p in mes.polygons])
 ink=b.data.materials.new('Outline • mulberry')
 ink.use_nodes=True;nt=ink.node_tree;N=nt.nodes;N.clear();L=nt.links.new
 end=new('OutputMaterial');g=new('NewGeometry');lp=new('LightPath')
 see=mathnode('MULTIPLY',mathnode('SUBTRACT',1,g.outputs['Backfacing']),lp.outputs['Is Camera Ray'])
 ink.diffuse_color=ink_color
 ink.use_backface_culling=True
 line=new('Emission')
 put(line.inputs[0],ink_color)
 mx=new('MixShader');put(mx.inputs[0],see);put(mx.inputs[1],new('BsdfTransparent').outputs[0]);put(mx.inputs[2],line.outputs[0])
 put(end.inputs[0],mx.outputs[0]);layout(end)
 def gn(typ,x,y):
  n=ng.nodes.new(typ);n.location=(x,y);return n
 def link(n,out,to,i):ng.links.new(n.outputs[out],to.inputs[i])
 ar=gn('GeometryNodeInputNamedAttribute',790,-240);ar.data_type='BOOLEAN';ar.inputs['Name'].default_value='Ink area'
 island=gn('GeometryNodeSeparateGeometry',1030,-100);island.domain='FACE';link(joins,0,island,0);link(ar,0,island,1)
 vn=gn('GeometryNodeInputNormal',810,-455)
 mag=gn('ShaderNodeVectorMath',1030,-450);mag.operation='SCALE';mag.inputs['Scale'].default_value=ink_width
 link(vn,0,mag,0)
 pos=gn('GeometryNodeSetPosition',1270,-170);link(island,0,pos,0);link(mag,0,pos,'Offset')
 paint=gn('GeometryNodeSetMaterial',1490,-150);link(pos,0,paint,0);paint.inputs['Material'].default_value=ink
 flip=gn('GeometryNodeFlipFaces',1700,-180);link(paint,0,flip,0)
 merged=gn('GeometryNodeJoinGeometry',1920,100);link(joins,0,merged,0);link(flip,0,merged,0)
 go.location=(2140,100);link(merged,0,go,0)
 ink.cycles.emission_sampling='NONE'
