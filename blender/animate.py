import bpy, sys, json, math, os
from mathutils import Vector

def args_after_dashes():
    return sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []

args = args_after_dashes()
if len(args) < 4:
    raise SystemExit("Usage: blender -b --python animate.py -- STORY_JSON OUTPUT_MP4 FRAME_DIRECTORY short|long")
story_path, output_path, frame_dir, kind = args[:4]
story = json.load(open(story_path, encoding="utf-8"))
short = kind == "short"
default_width, default_height = (1080, 1920) if short else (1920, 1080)
W = int(os.getenv("VIDEO_WIDTH", str(default_width)))
H = int(os.getenv("VIDEO_HEIGHT", str(default_height)))
FPS = int(os.getenv("FPS", "30"))

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
scene = bpy.context.scene

available_engines = bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items.keys()

if "BLENDER_EEVEE_NEXT" in available_engines:
    scene.render.engine = "BLENDER_EEVEE_NEXT"
elif "BLENDER_EEVEE" in available_engines:
    scene.render.engine = "BLENDER_EEVEE"
else:
    scene.render.engine = "CYCLES"
    
scene.render.resolution_x, scene.render.resolution_y = W, H
scene.render.resolution_percentage = 100
scene.render.fps = FPS
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
os.makedirs(frame_dir, exist_ok=True)
scene.render.filepath = os.path.join(os.path.abspath(frame_dir), "frame_")
scene.world.color = (0.006, 0.009, 0.025)

def emission(name, color, strength=1.0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*color, 1)
        emission_socket = "Emission Color" if "Emission Color" in bsdf.inputs else "Emission"
        if emission_socket in bsdf.inputs:
            bsdf.inputs[emission_socket].default_value = (*color, 1)
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = strength
        bsdf.inputs["Roughness"].default_value = 0.45
    return mat

INK = emission("Ink | midnight", (0.015,0.025,0.055), 0.5)
WHITE = emission("Anime linework", (0.78,0.91,1.0), 1.1)
CYAN = emission("Kairo | cyan", (0.02,0.72,1.0), 2.0)
MAGENTA = emission("Vexa | magenta", (1.0,0.05,0.55), 2.0)
AMBER = emission("Bront | amber", (1.0,0.48,0.04), 2.0)
BG = emission("Arena | deep blue", (0.012,0.025,0.075), 0.8)
GLOW = emission("Energy glow", (0.05,0.55,1.0), 2.5)
VIOLET = emission("Rift | violet", (0.38,0.12,1.0), 2.8)
IMPACT = emission("Impact | white", (1.0,0.9,0.62), 2.2)
PALETTE = {"Kairo": CYAN, "Vexa": MAGENTA, "Bront": AMBER}

def curve_line(name, points, mat, parent=None, bevel=0.035):
    c = bpy.data.curves.new(name, "CURVE")
    c.dimensions = "3D"
    c.resolution_u = 12
    c.bevel_depth = bevel
    c.bevel_resolution = 3
    spl = c.splines.new("POLY")
    spl.points.add(len(points)-1)
    for p, co in zip(spl.points, points):
        p.co = (*co, 1)
    ob = bpy.data.objects.new(name, c)
    bpy.context.collection.objects.link(ob)
    ob.data.materials.append(mat)
    if parent: ob.parent = parent
    return ob

def sphere(name, loc, scale, mat, parent=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=1, location=loc)
    ob = bpy.context.object
    ob.name = name
    ob.scale = scale
    ob.data.materials.append(mat)
    if parent: ob.parent = parent
    bpy.ops.object.shade_smooth()
    return ob

def text_obj(body, name, loc, size, mat, align="CENTER"):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = body
    cu.size = size
    cu.align_x = align
    cu.extrude = 0
    ob = bpy.data.objects.new(name, cu)
    bpy.context.collection.objects.link(ob)
    ob.location = loc
    ob.data.materials.append(mat)
    return ob

# Camera looks down -Z; XY is the animation plane.
bpy.ops.object.camera_add(location=(0,0,24))
cam = bpy.context.object
cam.name = "Camera | 2D anime stage"
cam.data.type = "ORTHO"
cam.data.ortho_scale = 12.8 if short else 18.0
scene.camera = cam
cam.rotation_euler = (0,0,0)

# Background plane, rings and stage grid.
bpy.ops.mesh.primitive_plane_add(size=200, location=(0,0,-1))
plane = bpy.context.object
plane.name = "Midnight arena"
plane.data.materials.append(BG)
for x in range(-10,11):
    curve_line("Grid vertical", [(x,-12,-0.7),(x,12,-0.7)], emission("grid"+str(x),(0.025,0.07,0.13),0.4), bevel=0.006)
for y in range(-12,13,2):
    curve_line("Grid horizontal", [(-15,y,-0.7),(15,y,-0.7)], emission("gridy"+str(y),(0.025,0.07,0.13),0.4), bevel=0.006)
def make_character(name, x, y, scale=1.0):
    root = bpy.data.objects.new(name+" | rig root", None)
    bpy.context.collection.objects.link(root)
    root.location=(x,y,0)
    root.scale=(scale,scale,scale)
    accent=PALETTE.get(name,WHITE)
    # Torso, neck and head
    curve_line(name+" torso",[(0,-0.55,0),(0,0.52,0)],WHITE,root,0.055)
    curve_line(name+" neck",[(0,0.48,0),(0,0.63,0)],accent,root,0.035)
    sphere(name+" head",(0,0.95,0),(0.37,0.43,0.22),WHITE,root)
    # hair/crest, eyes
    curve_line(name+" anime crest",[(-0.25,1.2,0.02),(-0.05,1.48,0.02),(0.08,1.19,0.02),(0.28,1.35,0.02)],accent,root,0.06)
    sphere(name+" eye L",(-0.13,0.99,0.205),(0.045,0.07,0.025),INK,root)
    sphere(name+" eye R",(0.13,0.99,0.205),(0.045,0.07,0.025),INK,root)
    # limbs as separate parented curves, pivot around shoulder/hip
    arm_l=curve_line(name+" arm L",[(0,0.42,0),(-0.58,-0.05,0)],accent,root,0.055)
    arm_r=curve_line(name+" arm R",[(0,0.42,0),(0.58,-0.05,0)],accent,root,0.055)
    leg_l=curve_line(name+" leg L",[(0,-0.55,0),(-0.38,-1.22,0)],WHITE,root,0.065)
    leg_r=curve_line(name+" leg R",[(0,-0.55,0),(0.38,-1.22,0)],WHITE,root,0.065)
    # Chest emblem
    sphere(name+" core",(0,0.05,0.18),(0.13,0.13,0.08),accent,root)
    return root, [arm_l,arm_r,leg_l,leg_r]

def key_visibility(obj, start, end):
    # Keep each scene's elements visible only during their own storyboard interval.
    obj.hide_render = True
    obj.keyframe_insert(data_path="hide_render", frame=max(1, start-1))
    obj.hide_render = False
    obj.keyframe_insert(data_path="hide_render", frame=start)
    obj.keyframe_insert(data_path="hide_render", frame=end)
    obj.hide_render = True
    obj.keyframe_insert(data_path="hide_render", frame=end+1)

def scene_text(item):
    return " ".join(str(item.get(key, "")) for key in ("title", "visual", "action", "location", "camera")).lower()

def circle_points(cx, cy, rx, ry, z, segments=64):
    return [
        (cx + rx * math.cos(index * math.tau / segments),
         cy + ry * math.sin(index * math.tau / segments), z)
        for index in range(segments + 1)
    ]

city_backdrop_objects = []

def add_environment(item, start, end, idx):
    text = scene_text(item)
    location = str(item.get("location") or "Rift City").upper()[:32]
    label = text_obj(location, "Location | " + location, (0,4.0,0.35), 0.25, CYAN)
    key_visibility(label, start, end)

    if any(word in text for word in ("rift", "portal", "signal", "crack", "sky")):
        portal = curve_line(
            "Rift portal",
            circle_points(0, 1.25, 1.05, 2.15, -0.35),
            VIOLET,
            bevel=0.045,
        )
        inner = curve_line(
            "Rift portal | inner ring",
            circle_points(0, 1.25, 0.72, 1.72, -0.3),
            GLOW,
            bevel=0.018,
        )
        for obj in (portal, inner):
            obj.scale = (0.15, 0.15, 1)
            obj.keyframe_insert(data_path="scale", frame=start)
            obj.scale = (1, 1, 1)
            obj.keyframe_insert(data_path="scale", frame=start + max(2, (end-start)//3))
            key_visibility(obj, start, end)

    if any(word in text for word in ("city", "street", "ruin", "tower", "district")):
        if not city_backdrop_objects:
            skyline_mat = emission("City silhouette", (0.018,0.045,0.095), 0.7)
            for building_index in range(7):
                x = (-3.25 + building_index * 1.08) if short else (-7.0 + building_index * 2.25)
                height = 1.4 + ((building_index * 7) % 5) * 0.48
                bpy.ops.mesh.primitive_cube_add(size=1, location=(x, -3.1 + height/2, -0.82))
                building = bpy.context.object
                building.name = "City skyline | " + str(building_index)
                building.scale = (0.92 if short else 1.75, height, 0.2)
                building.data.materials.append(skyline_mat)
                city_backdrop_objects.append(building)
                for window_index in range(2):
                    window_y = -2.9 + window_index * 0.58
                    window = curve_line(
                        "City light",
                        [(x-0.35, window_y, -0.58), (x+0.35, window_y, -0.58)],
                        CYAN if (building_index + window_index) % 2 else MAGENTA,
                        bevel=0.025,
                    )
                    city_backdrop_objects.append(window)
        for obj in city_backdrop_objects:
            key_visibility(obj, start, end)

def add_action_effects(item, start, end, idx):
    text = scene_text(item)
    midpoint = (start + end) // 2
    if any(word in text for word in ("attack", "strike", "hit", "punch", "impact", "blast", "fight", "counterattack")):
        slash = curve_line(
            "Action slash",
            [(-1.8,-0.65,0.05),(-0.9,0.0,0.05),(0,0.58,0.05),(1.1,0.72,0.05)],
            IMPACT if idx % 2 == 0 else CYAN,
            bevel=0.065,
        )
        slash.scale = (0.15,0.15,1)
        slash.keyframe_insert(data_path="scale", frame=start)
        slash.scale = (1,1,1)
        slash.keyframe_insert(data_path="scale", frame=midpoint)
        slash.scale = (0.4,0.4,1)
        slash.keyframe_insert(data_path="scale", frame=end)
        key_visibility(slash, start, end)

        for ring_index in range(3):
            ring = curve_line(
                "Impact ring | " + str(ring_index),
                circle_points(0, 0.25, 0.4 + ring_index * 0.28, 0.4 + ring_index * 0.28, 0.55),
                IMPACT if ring_index == 0 else (CYAN if idx % 2 == 0 else MAGENTA),
                bevel=0.025 if ring_index else 0.04,
            )
            ring.scale = (0.2,0.2,1)
            ring.keyframe_insert(data_path="scale", frame=midpoint)
            ring.scale = (1.8,1.8,1)
            ring.keyframe_insert(data_path="scale", frame=min(end, midpoint + max(2, FPS//2)))
            key_visibility(ring, midpoint, end)

    if any(word in text for word in ("shield", "protect", "defend", "guard", "block", "barrier")):
        shield = curve_line(
            "Guardian shield",
            circle_points(-1.35, 0.2, 1.25, 1.65, 0.45),
            AMBER,
            bevel=0.07,
        )
        shield.scale = (0.55,0.55,1)
        shield.keyframe_insert(data_path="scale", frame=start)
        shield.scale = (1,1,1)
        shield.keyframe_insert(data_path="scale", frame=midpoint)
        key_visibility(shield, start, end)

    if any(word in text for word in ("scan", "scanner", "warning", "detect", "signal")):
        for ring_index in range(2):
            scan = curve_line(
                "Signal scan",
                circle_points(2.0, 0.4, 0.5 + ring_index * 0.45, 0.5 + ring_index * 0.45, 0.38),
                MAGENTA,
                bevel=0.028,
            )
            scan.scale = (0.25,0.25,1)
            scan.keyframe_insert(data_path="scale", frame=start)
            scan.scale = (1.15,1.15,1)
            scan.keyframe_insert(data_path="scale", frame=end)
            key_visibility(scan, start, end)

def animate_character(rig, limbs, start, end, x0, x1, action_index, action_text, role):
    rig.location.x=x0
    rig.keyframe_insert(data_path="location",frame=start)
    midpoint=(start+end)//2
    if any(word in action_text for word in ("attack", "strike", "hit", "punch", "blast", "fight")):
        rig.location.x = x1 + (0.7 if role == 0 else -0.25)
        rig.location.y = 0.55 if role == 0 else -0.2
    elif any(word in action_text for word in ("dodge", "evade", "rush", "run", "chase")):
        rig.location.x = x1 + (0.65 if role == 0 else -0.55)
        rig.location.y = 0.65 if role == 0 else -0.35
    elif any(word in action_text for word in ("protect", "defend", "guard", "block", "hold the line")):
        rig.location.x = x1 + (0.15 if role == 0 else -0.15)
        rig.location.y = 0.2 if role == 0 else 0
    else:
        rig.location.x=x0 + (x1-x0)*0.55
        rig.location.y=0.10 if action_index%2 else 0
    rig.keyframe_insert(data_path="location",frame=midpoint)
    rig.location.x=x1
    rig.location.y=0
    rig.keyframe_insert(data_path="location",frame=end)
    poses=[(-0.65,0.85,0.45,-0.25),(0.9,-0.8,-0.35,0.55),(-1.1,0.3,0.65,-0.7),(0.2,1.2,-0.5,0.2)]
    if any(word in action_text for word in ("attack", "strike", "hit", "punch", "blast", "fight")):
        pose=(0.95,-0.9,-0.55,0.7) if role == 0 else (-0.7,0.8,0.65,-0.5)
    elif any(word in action_text for word in ("protect", "defend", "guard", "block")):
        pose=(-0.35,1.3,-0.15,0.2) if role == 0 else (0.7,-0.7,-0.45,0.45)
    elif any(word in action_text for word in ("scan", "warn", "discover", "notice")):
        pose=(-0.9,0.3,0.1,-0.1)
    else:
        pose=poses[action_index%len(poses)]
    for obj, rot in zip(limbs,pose):
        obj.rotation_euler[1]=0
        obj.rotation_euler[2]=rot
        obj.keyframe_insert(data_path="rotation_euler",frame=start)
        obj.rotation_euler[2]=rot*1.35
        obj.keyframe_insert(data_path="rotation_euler",frame=midpoint)
        obj.rotation_euler[2]=rot*0.25
        obj.keyframe_insert(data_path="rotation_euler",frame=end)
    rig.scale=(1,1,1)
    rig.keyframe_insert(data_path="scale",frame=start)
    rig.scale=(1.10,0.92,1) if role == 0 else (0.92,1.08,1)
    rig.keyframe_insert(data_path="scale",frame=midpoint)
    rig.scale=(1,1,1)
    rig.keyframe_insert(data_path="scale",frame=end)

# Scene titles and character staging
cursor=1
for idx, item in enumerate(story.get("scenes",[])):
    duration=max(2,int(item.get("duration",5)))
    start=cursor
    end=cursor+duration*FPS
    caption=(item.get("caption") or item.get("action") or "")[:90]
    # Top-left series tag and lower caption band
    tag_x = -3.05 if short else -8.5
    tag=text_obj("THESTICKRIOT  //  RIFTBOUND","Series tag",(tag_x,5.0,0.5),0.28,CYAN,"LEFT")
    tag.keyframe_insert(data_path="location",frame=start)
    key_visibility(tag,start,end)
    title=text_obj(caption,"Scene caption",(0,-5.1,0.5),0.42,WHITE,"CENTER")
    title.keyframe_insert(data_path="location",frame=start)
    title.location.y=-5.35
    title.keyframe_insert(data_path="location",frame=end)
    key_visibility(title,start,end)
    add_environment(item,start,end,idx)
    action_text = " ".join(
        str(item.get(key, "")) for key in ("action", "visual")
    ).lower()
    add_action_effects(item,start,end,idx)
    available_names = [
        name for name in (item.get("characters",[]) or ["Kairo","Vexa","Bront"])
        if isinstance(name, str)
    ]
    mentioned_names = [
        name for name in available_names
        if isinstance(name, str) and name.lower() in action_text
    ]
    names = (mentioned_names + [name for name in available_names if name not in mentioned_names])[:2]
    if not names:
        names=["Kairo"]
    character_spread = 3.0 if short else 4.8
    character_scale = 1.25 if short else 1.0
    for j,name in enumerate(names):
        start_x = -character_spread/2 + j*character_spread
        target_x = -1.0 + j*2.0 if short else -1.5 + j*3.0
        scale = character_scale * (1.14 if name == "Bront" else 1.0)
        rig,limbs=make_character(name,start_x,-0.2,scale)
        for obj in [rig] + list(rig.children):
            key_visibility(obj,start,end)
        animate_character(rig,limbs,start,end,start_x,target_x,idx+j,action_text,j)
    camera_text = str(item.get("camera") or "").lower()
    default_scale = 12.8 if short else 18.0
    if "close" in camera_text:
        shot_scale = 10.8 if short else 15.0
    elif "wide" in camera_text or "establish" in camera_text or "pull-back" in camera_text:
        shot_scale = 15.5 if short else 22.0
    else:
        shot_scale = default_scale
    cam.data.ortho_scale = default_scale
    cam.data.keyframe_insert(data_path="ortho_scale",frame=start)
    cam.data.ortho_scale = shot_scale
    cam.data.keyframe_insert(data_path="ortho_scale",frame=(start+end)//2)
    cam.data.ortho_scale = default_scale
    cam.data.keyframe_insert(data_path="ortho_scale",frame=end)
    cam.location.x=-0.35 if idx%2 else 0.35
    cam.keyframe_insert(data_path="location",frame=start)
    cam.location.x=0.10 if idx%2 else -0.10
    cam.keyframe_insert(data_path="location",frame=(start+end)//2)
    cam.location.x=0
    cam.keyframe_insert(data_path="location",frame=end)
    cursor=end+1

scene.frame_start=1
scene.frame_end=max(2,cursor)
scene.render.filepath=os.path.join(os.path.abspath(frame_dir), "frame_")
scene.view_settings.view_transform="Standard"
scene.view_settings.look="Medium High Contrast"
scene.view_settings.exposure=0
scene.view_settings.gamma=1
# Add area lighting for dimensional linework.
bpy.ops.object.light_add(type="AREA", location=(0,0,10))
light=bpy.context.object
light.data.energy=1200
light.data.shape="DISK"
light.data.size=12
# Use Eevee; save a .blend artifact alongside output for later editing.
blend_path=os.path.splitext(os.path.abspath(output_path))[0]+".blend"
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
bpy.ops.render.render(animation=True)
print("BLENDER_RENDER_COMPLETE", frame_dir)
