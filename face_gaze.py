"""Eye gaze tracking toward the active camera and MMD expression check/refinement."""
import math
import bpy
import numpy as np
from mathutils import Quaternion, Vector
from stage import smooth

BLINK_KEYS = ('まばたき', '笑い', 'ウィンク', 'ウィンク右', 'ウィンク２', 'ウィンク２右')
BROW_KEYS = ('にこり', '真面目', '困る', '怒り', '上', '下')
MOUTH_KEYS = ('あ', 'い', 'う', 'え', 'お', 'ワ', 'にやり', 'にやり２', '口角上げ', '口角下げ')
CONFLICT_KEYS = ('怒り', '困る', '口角下げ', 'じと目', '怒り目', '怒り目２', '悲しむ', 'びっくり')
SMILE_TARGETS = {'にこり': 0.24, 'にやり': 0.22, '口角上げ': 0.36, 'あ': 0.16}


def _clear_bone_rot_fcurves(arm, bone_name):
    ad = arm.animation_data
    if not ad or not ad.action:
        return
    prefix = f'pose.bones["{bone_name}"].rotation_'
    for fc in [f for f in ad.action.fcurves if f.data_path.startswith(prefix)]:
        ad.action.fcurves.remove(fc)


def _additional_rot_gain(rig, eye_pb, both_name):
    """Return rotation gain if eye_pb inherits rotation from both_name via mmd_tools constraints."""
    for c in eye_pb.constraints:
        if c.type == 'TRANSFORM' and not c.mute and c.influence > 0 and c.map_from == 'ROTATION' and c.map_to == 'ROTATION':
            sub = rig.get(c.subtarget)
            if not sub:
                continue
            # Follow mmd_tools _shadow -> _dummy -> 両目 chain
            cur = sub
            linked = (cur.name == both_name)
            for _ in range(4):
                if linked:
                    break
                if cur.parent and cur.parent.name == both_name:
                    linked = True
                    break
                ct = next((k for k in cur.constraints if k.type == 'COPY_TRANSFORMS' and not k.mute and k.subtarget), None)
                if ct and ct.subtarget in rig:
                    cur = rig[ct.subtarget]
                    if cur.name == both_name or (cur.parent and cur.parent.name == both_name):
                        linked = True
                        break
                else:
                    break
            if linked:
                span_from = abs(c.from_max_x_rot - c.from_min_x_rot)
                span_to = abs(c.to_max_x_rot - c.to_min_x_rot)
                ratio = (span_to / span_from) if span_from > 1e-6 else 1.0
                return max(0.1, ratio * c.influence)
    return 0.0


def _eye_forward(arm, pb):
    return (arm.matrix_world @ pb.matrix).to_3x3().normalized() @ Vector((0.0, 1.0, 0.0))


def _camera_dir(cam, eye_world):
    if cam.data.type == 'ORTHO':
        return (cam.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    v = cam.matrix_world.translation - eye_world
    return v.normalized() if v.length > 1e-6 else Vector((0.0, -1.0, 0.0))


def apply_gaze(scene, arm, mesh):
    """Drive PMX eye bones in local coordinates to look at the active camera smoothly."""
    rig = arm.pose.bones
    cam = scene.camera
    both = rig.get('両目')
    left = rig.get('目.L')
    right = rig.get('目.R')
    missing = []
    if not cam:
        missing.append('camera')
    if not both:
        missing.append('両目')
    if not left:
        missing.append('目.L')
    if not right:
        missing.append('目.R')

    stats = {
        'enabled': False,
        'mode': 'none',
        'controllers': {'both': bool(both), 'left': bool(left), 'right': bool(right)},
        'missing': missing,
        'gain': 1.0,
        'before_mean_deg': None,
        'after_mean_deg': None,
        'max_yaw_deg': 0.0,
        'max_pitch_deg': 0.0,
        'max_lr_diff_deg': 0.0,
        'max_step_deg': 0.0,
        'flipped_frames': 0,
        'sample_frames': [],
    }

    if not cam or not (left and right):
        return stats

    gain_l = _additional_rot_gain(rig, left, '両目') if both else 0.0
    gain_r = _additional_rot_gain(rig, right, '両目') if both else 0.0
    if both and both.rotation_mode == 'QUATERNION' and gain_l > 0 and gain_r > 0:
        mode = 'both'
        drivers = [both]
        ref_pb = both
        gain = 0.5 * (gain_l + gain_r)
    elif left.rotation_mode == 'QUATERNION' and right.rotation_mode == 'QUATERNION':
        mode = 'pair'
        drivers = [left, right]
        ref_pb = both if both else left
        gain = 1.0
    else:
        return stats

    stats['enabled'] = True
    stats['mode'] = mode
    stats['gain'] = round(gain, 3)

    # Clear previous gaze fcurves on driver bones so sampling reads the exact rest-pose frame.
    for pb in drivers:
        _clear_bone_rot_fcurves(arm, pb.name)
        pb.rotation_quaternion = Quaternion()
    if mode == 'both':
        for pb in (left, right):
            _clear_bone_rot_fcurves(arm, pb.name)
            pb.rotation_quaternion = Quaternion()

    n = scene.frame_end
    angles = np.zeros((n, 2), dtype=np.float64)  # (driver_x, driver_z)
    head_angles = np.zeros(n, dtype=np.float64)
    head_yaws = np.zeros(n, dtype=np.float64)
    head_pitches = np.zeros(n, dtype=np.float64)
    before_errs = []
    rest_lr_angle = None
    rest_fwd_list = []

    max_yaw = math.radians(10.0)
    max_up = math.radians(4.5)
    max_down = math.radians(4.0)
    max_driver = math.radians(12.0)
    yaw_scale = 0.80
    pitch_scale = 0.25

    for i in range(n):
        f = i + 1
        scene.frame_set(f)
        eL_pos = arm.matrix_world @ left.head
        eR_pos = arm.matrix_world @ right.head
        mid_pos = 0.5 * (eL_pos + eR_pos)
        to_cam = _camera_dir(cam, mid_pos)

        fL = _eye_forward(arm, left)
        fR = _eye_forward(arm, right)
        if rest_lr_angle is None:
            rest_lr_angle = math.degrees(fL.angle(fR))
        rest_fwd_list.append(((fL + fR).normalized(), to_cam.copy()))

        # Reference local coordinate frame (with eye driver at identity)
        if mode == 'both':
            M = (arm.matrix_world @ ref_pb.matrix).to_3x3().normalized()
        else:
            # Parallel frame built from midpoint of left/right eye bones
            fwd = (fL + fR).normalized()
            up_world = (arm.matrix_world @ left.matrix).to_3x3().normalized() @ Vector((0.0, 0.0, 1.0))
            x_axis = fwd.cross(up_world).normalized()
            z_axis = x_axis.cross(fwd).normalized()
            M = (arm.matrix_world @ left.matrix).to_3x3().normalized()
            M.col[0], M.col[1], M.col[2] = x_axis, fwd, z_axis

        local = M.inverted() @ to_cam
        head_ang = math.acos(max(-1.0, min(1.0, local.y)))
        head_angles[i] = head_ang
        if head_ang <= math.radians(52.0):
            before_errs.append(0.5 * (math.degrees(fL.angle(to_cam)) + math.degrees(fR.angle(to_cam))))

        # Smooth visibility fade when head turns far away from camera (prevents eyeball flip)
        if head_ang <= math.radians(52.0):
            w_vis = 1.0
        elif head_ang >= math.radians(82.0):
            w_vis = 0.0
        else:
            t = (head_ang - math.radians(52.0)) / math.radians(30.0)
            w_vis = 1.0 - t * t * (3.0 - 2.0 * t)

        raw_z = math.atan2(-local.x, max(local.y, 1e-4))
        raw_x = math.atan2(local.z, math.hypot(local.x, max(local.y, 1e-4)))
        head_yaws[i] = raw_z
        head_pitches[i] = raw_x

        z_up = 1.0 if (M @ Vector((0.0, 0.0, 1.0))).z >= 0.0 else -1.0
        eff_z = max(-max_yaw, min(max_yaw, raw_z * yaw_scale)) * w_vis
        if z_up < 0.0:
            eff_x = max(-max_up, min(max_down, raw_x * pitch_scale)) * w_vis
        else:
            eff_x = max(-max_down, min(max_up, raw_x * pitch_scale)) * w_vis

        drv_z = max(-max_driver, min(max_driver, eff_z / gain))
        drv_x = max(-max_driver, min(max_driver, eff_x / gain))
        angles[i] = (drv_x, drv_z)

    if n > 2:
        angles = smooth(angles, 1.6)

    prev_qs = [Quaternion() for _ in drivers]
    for i in range(n):
        f = i + 1
        dx, dz = float(angles[i, 0]), float(angles[i, 1])
        q = Quaternion((0.0, 0.0, 1.0), dz) @ Quaternion((1.0, 0.0, 0.0), dx)
        q.normalize()
        for k, pb in enumerate(drivers):
            qk = q.copy()
            qk.make_compatible(prev_qs[k])
            pb.rotation_quaternion = qk
            pb.keyframe_insert('rotation_quaternion', frame=f, group=pb.name)
            prev_qs[k] = qk

    # Re-evaluate all frames to verify gaze accuracy, smoothness, no cross-eye, no flip.
    after_errs = []
    max_lr_diff = 0.0
    max_step = 0.0
    flipped = 0
    prev_mid_fwd = None
    for i in range(n):
        f = i + 1
        scene.frame_set(f)
        fL = _eye_forward(arm, left)
        fR = _eye_forward(arm, right)
        mid_fwd = (fL + fR).normalized()
        rest_fwd, to_cam = rest_fwd_list[i]
        if head_angles[i] <= math.radians(52.0):
            after_errs.append(0.5 * (math.degrees(fL.angle(to_cam)) + math.degrees(fR.angle(to_cam))))
        lr_diff = abs(math.degrees(fL.angle(fR)) - rest_lr_angle)
        if lr_diff > max_lr_diff:
            max_lr_diff = lr_diff
        if prev_mid_fwd is not None:
            step = math.degrees(prev_mid_fwd.angle(mid_fwd))
            if step > max_step:
                max_step = step
        prev_mid_fwd = mid_fwd
        if mid_fwd.dot(rest_fwd) < 0.7:
            flipped += 1

    stats['before_mean_deg'] = round(float(np.mean(before_errs)), 2) if before_errs else 0.0
    stats['after_mean_deg'] = round(float(np.mean(after_errs)), 2) if after_errs else 0.0
    stats['max_yaw_deg'] = round(float(math.degrees(np.max(np.abs(angles[:, 1])) * gain)), 2)
    stats['max_pitch_deg'] = round(float(math.degrees(np.max(np.abs(angles[:, 0])) * gain)), 2)
    stats['max_lr_diff_deg'] = round(float(max_lr_diff), 2)
    stats['max_step_deg'] = round(float(max_step), 2)
    stats['flipped_frames'] = int(flipped)

    # Pick representative frames for face close-up verification:
    # front, max side yaw, max pitch tilt, and 3 consecutive frames around a blink or active turn.
    open_mask = np.ones(n, dtype=bool)
    blink_peaks = []
    sk = mesh.data.shape_keys
    if sk and 'まばたき' in sk.key_blocks:
        fc = None
        if sk.animation_data and sk.animation_data.action:
            fc = next((c for c in sk.animation_data.action.fcurves if c.data_path == 'key_blocks["まばたき"].value'), None)
        base_val = float(sk.key_blocks['まばたき'].value)
        for i in range(n):
            v = float(fc.evaluate(i + 1)) if fc else base_val
            if v > 0.35:
                open_mask[i] = False
            if v >= 0.85:
                blink_peaks.append(i + 1)

    valid = np.where(open_mask & (head_angles <= math.radians(55.0)))[0]
    if not len(valid):
        valid = np.arange(n)
    front_f = int(valid[np.argmin(head_angles[valid])]) + 1
    side_f = int(valid[np.argmax(np.abs(head_yaws[valid]))]) + 1
    tilt_f = int(valid[np.argmax(np.abs(head_pitches[valid]))]) + 1
    chosen = [front_f, side_f, tilt_f]
    # Add 3 consecutive frames (around a blink if present, otherwise around side_f)
    pivot = blink_peaks[0] if blink_peaks else max(2, min(n - 1, side_f))
    seq = [max(1, pivot - 1), pivot, min(n, pivot + 1)]
    for sf in seq:
        if sf not in chosen:
            chosen.append(sf)
    # Also add first and last frames if space allows (up to 8 frames total)
    for extra in (1, n):
        if len(chosen) < 8 and extra not in chosen:
            chosen.append(extra)
    stats['sample_frames'] = sorted(set(chosen))
    print('GAZE', stats, flush=True)
    return stats


def check_and_refine_expression(scene, mesh):
    """Inspect PMX shape keys and animations, preserve natural blinks, and balance brow/eye/mouth."""
    sk = mesh.data.shape_keys
    if not sk:
        return {
            'enabled': False,
            'missing': ['shape_keys'],
            'animated': [],
            'blinks': [],
            'before': {},
            'after': {},
            'adjusted': [],
            'harmonious': False,
        }

    keys = sk.key_blocks
    animated = set()
    if sk.animation_data and sk.animation_data.action:
        for fc in sk.animation_data.action.fcurves:
            if fc.data_path.startswith('key_blocks["') and fc.data_path.endswith('"].value') and len(fc.keyframe_points):
                name = fc.data_path[len('key_blocks["'):-len('"].value')]
                animated.add(name)

    missing = []
    if not any(k in keys for k in BLINK_KEYS):
        missing.append('blink')
    if not any(k in keys for k in BROW_KEYS):
        missing.append('brow')
    if not any(k in keys for k in MOUTH_KEYS):
        missing.append('mouth')

    before = {kb.name: round(float(kb.value), 3) for kb in keys if kb.name != 'Basis' and abs(kb.value) > 1e-4}
    adjusted = []

    # Clamp out-of-range static shape keys and clear conflicting un-animated negative morphs.
    for kb in keys:
        if kb.name == 'Basis' or kb.name in animated:
            continue
        if kb.value < 0.0 or kb.value > 1.0:
            clamped = max(0.0, min(1.0, float(kb.value)))
            adjusted.append(f'{kb.name}:{kb.value:.2f}->{clamped:.2f}')
            kb.value = clamped
        if kb.name in CONFLICT_KEYS and kb.value > 0.15:
            adjusted.append(f'{kb.name}:{kb.value:.2f}->0.00')
            kb.value = 0.0

    # Balance static smile/brow/mouth weights so mouth corners never over-stack.
    for name, target in SMILE_TARGETS.items():
        if name in keys and name not in animated:
            cur = float(keys[name].value)
            if abs(cur - target) > 0.03:
                adjusted.append(f'{name}:{cur:.2f}->{target:.2f}')
                keys[name].value = target

    # Ensure natural blinks exist on clips >= 60 frames without overwriting existing blink/eye-close curves.
    if 'まばたき' in keys and 'まばたき' not in animated and scene.frame_end >= 60:
        for f in range(39, scene.frame_end, 109):
            for dt, v in [(-3, 0.0), (0, 1.0), (3, 0.0)]:
                keys['まばたき'].value = v
                keys['まばたき'].keyframe_insert('value', frame=f + dt)
        animated.add('まばたき')
        adjusted.append('まばたき:added_natural_blinks')

    blinks = []
    if 'まばたき' in keys:
        fc = None
        if sk.animation_data and sk.animation_data.action:
            fc = next((c for c in sk.animation_data.action.fcurves if c.data_path == 'key_blocks["まばたき"].value'), None)
        base_val = float(keys['まばたき'].value)
        for f in range(1, scene.frame_end + 1):
            v = float(fc.evaluate(f)) if fc else base_val
            if v >= 0.85:
                blinks.append(f)

    after = {kb.name: round(float(kb.value), 3) for kb in keys if kb.name != 'Basis' and abs(kb.value) > 1e-4}
    mouth_sum = sum(after.get(k, 0.0) for k in ('にやり', 'にやり２', '口角上げ', 'あ'))
    conflicts = [k for k in CONFLICT_KEYS if after.get(k, 0.0) > 0.15 and k not in animated]
    harmonious = (not conflicts) and (mouth_sum <= 0.90)

    stats = {
        'enabled': True,
        'missing': missing,
        'animated': sorted(animated),
        'blinks': blinks,
        'before': before,
        'after': after,
        'adjusted': adjusted,
        'harmonious': harmonious,
    }
    print('EXPRESSION', stats, flush=True)
    return stats


def render_face_preview(scene, arm, folder, phase, frames):
    """Render face close-ups with a temporary orthographic camera, then restore original scene settings."""
    if not frames:
        return
    rig = arm.pose.bones
    left = rig.get('目.L')
    right = rig.get('目.R')
    head = rig.get('頭')
    if not (left and right) and not head:
        return

    dest = folder / (phase + '_face')
    dest.mkdir(exist_ok=True)

    orig_cam = scene.camera
    orig_samples = scene.cycles.samples
    orig_rx = scene.render.resolution_x
    orig_ry = scene.render.resolution_y
    orig_pct = scene.render.resolution_percentage
    orig_nodes = scene.use_nodes
    orig_trans = scene.render.film_transparent

    bpy.ops.object.camera_add(location=(0, -2.5, 1.25), rotation=(math.pi / 2, 0, 0))
    fcam = bpy.context.object
    fcam.data.type = 'ORTHO'
    fcam.data.ortho_scale = 0.42

    try:
        scene.camera = fcam
        scene.cycles.samples = 3
        scene.use_nodes = False
        scene.render.film_transparent = False
        scene.render.resolution_x = 320
        scene.render.resolution_y = 320
        scene.render.resolution_percentage = 100

        for f in sorted(set(frames)):
            scene.frame_set(f)
            if left and right:
                mid = 0.5 * ((arm.matrix_world @ left.head) + (arm.matrix_world @ right.head))
            else:
                mid = arm.matrix_world @ (head.head * 0.4 + head.tail * 0.6)
            fcam.location = (mid.x, mid.y - 2.0, mid.z - 0.02)
            fcam.rotation_euler = (math.pi / 2, 0.0, 0.0)
            scene.render.filepath = str(dest / f'{f:06d}.png')
            bpy.ops.render.render(write_still=True)
    finally:
        scene.camera = orig_cam
        scene.cycles.samples = orig_samples
        scene.render.resolution_x = orig_rx
        scene.render.resolution_y = orig_ry
        scene.render.resolution_percentage = orig_pct
        scene.use_nodes = orig_nodes
        scene.render.film_transparent = orig_trans
        bpy.data.objects.remove(fcam, do_unlink=True)
