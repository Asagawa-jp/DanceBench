"""Blender-side checkpoint review. Open only this job's own generated scene."""
import json,sys,time
from pathlib import Path
import bpy

def preview(s,folder,phase,quality):
    import face_gaze
    hits=quality.get('hand_mesh',{}).get('before',{})
    indices=[round(1+(s.frame_end-1)*i/4) for i in range(5)]
    if hits:
        peaks=sorted(hits,key=hits.get,reverse=True)
        chosen=[]
        for f in peaks:
            if all(abs(int(f)-p)>max(3,s.frame_end//15) for p in chosen):chosen.append(int(f))
            if len(chosen)==3:break
        indices+=chosen
    dest=folder/phase
    dest.mkdir(exist_ok=True)
    s.cycles.samples=2
    s.render.resolution_percentage=min(100,round(32000/s.render.resolution_x))
    for f in sorted(set(indices)):
        s.frame_set(f)
        s.render.filepath=str(dest/f'{f:06d}.png')
        bpy.ops.render.render(write_still=True)
    arm=next((o for o in s.objects if o.type=='ARMATURE'),None)
    if arm:
        face_frames=quality.get('gaze',{}).get('sample_frames') or sorted(set(indices))[:6]
        face_gaze.render_face_preview(s,arm,folder,phase,face_frames)
    (folder/(phase+'.json')).write_text(json.dumps(quality,ensure_ascii=False,indent=2),'utf8')

def run(folder,phase):
    sys.path.insert(0,str(Path(__file__).parent))
    sys.dont_write_bytecode=True
    import addon_utils
    addon_utils.enable("bl_ext.user_default.mmd_tools",default_set=False,persistent=False)
    import stage,hand_contact,face_gaze
    final=phase=='finish'
    bpy.ops.wm.open_mainfile(filepath=str(folder/('dance.blend' if final else 'draft.blend')),load_ui=False,use_scripts=False)
    s=bpy.context.scene
    arm=next(o for o in s.objects if o.type=='ARMATURE')
    mesh=max((o for o in s.objects if o.type=='MESH'),key=lambda m:len(m.data.vertices))
    quality=json.loads((folder/'quality.json').read_text('utf8'))
    if not final:
        assert quality.get('arm_clearance')
        pair=hand_contact.avoid_pairs(s,mesh,arm.pose.bones,stage.arm_sample,stage.apply_hands,passes=3)
        quality['hand_mesh']=pair
        if pair['enabled'] and not pair['after']:
            quality['warnings']=[v for v in quality['warnings'] if not v.startswith('双手仍有网格相交')]
        expr=face_gaze.check_and_refine_expression(s,mesh)
        gaze=face_gaze.apply_gaze(s,arm,mesh)
        quality['expression']=expr
        quality['gaze']=gaze
        quality['warnings']=[v for v in quality['warnings'] if not v.startswith(('缺少可用眼骨','眼珠','表情','模型缺少表情'))]
        if not gaze['enabled']:
            quality['warnings'].append('缺少可用眼骨控制器，未启用双眼直视镜头（缺失：'+'、'.join(gaze['missing'])+'）')
        elif gaze['flipped_frames']:
            quality['warnings'].append(f"眼珠方向异常共 {gaze['flipped_frames']} 帧，请检查特写预览")
        if not expr['enabled']:
            quality['warnings'].append('模型缺少表情形态键，无法检查或修正表情')
        else:
            if expr['missing']:
                quality['warnings'].append('表情控制器不完整，缺少：'+'、'.join(expr['missing']))
            if not expr['harmonious']:
                quality['warnings'].append('表情形态键组合可能冲突或过强，请复看面部特写')
        (folder/'quality.json').write_text(json.dumps(quality,ensure_ascii=False,indent=2),'utf8')
        s.frame_set(1)
        bpy.ops.wm.save_as_mainfile(filepath=str(folder/'dance.blend'),relative_remap=True)
        preview(s,folder,phase,quality)
        return
    surface=hand_contact.Hands(mesh,arm.pose.bones)
    assert surface.halves
    for f in range(1,s.frame_end+1):
        s.frame_set(f)
        if surface.overlap(surface.points()):raise ValueError('双手复核未通过 F'+str(f))
        s.render.filepath=str(folder/'frames'/f'f{f:06d}.png')
        bpy.ops.render.render(write_still=True)
        print('DANCE_FRAME',f,flush=True)
        if f%100==0 and f<s.frame_end:time.sleep(20)
    (folder/'verified.json').write_text(json.dumps(dict(frames=s.frame_end,hand_intersections=0)),'utf8')

if __name__=='__main__':run(Path(sys.argv[-2]),sys.argv[-1])
