"""
Lieli by Loculie - product animation (Blender 5.3, EEVEE)
=========================================================
HOW TO USE
  1. Put these files in ONE folder (e.g. C:\\Lieli_Animation):
        assembley_final.glb      (Farhan's export, unchanged)
        loculie_logo.png         (from the zip)
        voiceover.mp3            (optional, from ElevenLabs; any name, set VOICEOVER below)
        music.mp3                (optional)
  2. Open Blender > File > New > General, then File > Save As... into that same folder (e.g. lieli.blend).
  3. Scripting tab > Open > lieli_animation.py > Run Script (the play button). Takes ~10-30 s.
  4. Press Numpad 0 to look through the camera, Space to play (Viewport Shading: Material Preview / Rendered).
  5. Render > Render Animation (Ctrl+F12). Frames go to the "render" folder next to your .blend.

Everything you might want to change is in the CONFIG block below. Re-running the script rebuilds the
scene from scratch (it deletes the objects in the current scene first).
"""
import bpy, math, os, colorsys
from mathutils import Vector

# ============================================================== CONFIG
GLB_FILE   = "assembley_final.glb"
LOGO_FILE  = "loculie_logo.png"
STROKES_FILE = "logo_strokes.json"  # outlines of the logo, used to draw it on line by line (from LoculieB.svg)
VOICEOVER  = "voiceover_timed.wav" # the ElevenLabs read, already re-spaced to match the shots (starts at frame 1)
MUSIC      = "music.mp3"           # optional; skipped if missing. Needs to be at least 50 s long
MUSIC_DB   = -20.0                 # music level while the narrator speaks
MUSIC_GAP_DB = -12.0               # music level in the colour montage, where nobody speaks
FINAL_VIDEO = False                # step 2: True = join the rendered PNG frames + voice + music into one MP4
ASSET_DIR  = ""                    # "" = folder of the saved .blend file
DRAFT      = False                 # True: 1280x720, fewer samples (~3x faster) for checking timing
OUTPUT     = "PNG"                 # "PNG" image sequence (safe) or "MP4" (one file, with audio)
FPS        = 24
ACCENT     = "#F0B954"             # callout colour (Loculie honey)
LED_IDLE   = "#F0B954"             # LED ring colours
LED_BREATH = "#2FB8FF"
EYE_COLOR  = "#7FF3EA"             # OLED eyes (cyan, like the real screen)

COLOURS = [  # name, shell colour (from the Loculie swatches)
    ("Midnight",   "#1A1A1C"),
    ("Blossom",    "#FBADBA"),
    ("Sage",       "#A1C7A2"),
    ("Honey",      "#F0B954"),
    ("Terracotta", "#E68660"),
    ("Oat",        "#EEDFCC"),
]

# Shot timing in seconds, matched to voiceover_timed.wav. If you change these, the voice will no longer line up.
T = dict(
    logo_in=0.0, reveal=3.3, assemble=6.6, face=21.3, buttons=28.8,
    colours=37.2, hero=43.0, outro=45.4, end=49.8,
)
CALLOUTS = [  # (start s, end s, camera shot, label, sub-line) - each starts with the narrator's line
    (7.0, 9.2, "assemble",  "CAT-EAR SHELL",     "Designed and 3D printed in-house"),
    (9.2, 11.7, "assemble", "BRAIN",             "ESP32-S3 on a custom PCB"),
    (11.8, 15.7, "assemble", "POWER",            "5000 mAh rechargeable LiPo"),
    (15.9, 21.2, "assemble", "EARS & VOICE",     "MEMS microphone + 8 \u03a9 speaker"),
    (21.8, 24.9, "face",     "EXPRESSIVE FACE",  "1.3\" OLED eyes + 12-LED ring"),
    (25.0, 28.6, "face",     "BREATHE TOGETHER", "The ring guides every breath"),
    (29.2, 31.6, "buttons",  "PUSH TO TALK",     "No always-on microphone"),
    (31.8, 36.9, "buttons",  "GENTLE REMINDERS", "Water, medicine and a moment of calm"),
    (43.4, 45.3, "hero",     "LISTENS  \u00b7  CARES  \u00b7  REMINDS", "Lieli by Loculie"),
]
# ============================================================== END CONFIG

F = lambda s: int(round(s * FPS)) + 1          # seconds -> frame
S = 10.0                                       # scene scale: the 18 cm robot becomes 1.8 m (easier lighting)
scene = bpy.context.scene
prefs = bpy.context.preferences.edit


def hex2lin(h, a=1.0):
    h = h.lstrip("#"); c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple((x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for x in c) + (a,)


def asset(name):
    base = ASSET_DIR or (os.path.dirname(bpy.data.filepath) if bpy.data.filepath else "")
    return os.path.join(base, name) if base else name


def interp(kind):
    prefs.keyframe_new_interpolation_type = kind


# ------------------------------------------------------------------ clean scene
for sc_ in [x for x in bpy.data.scenes if x.name.startswith("Lieli_Text")]:     # text scene from a previous run
    for o in list(sc_.objects):
        if o.name not in scene.objects: bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.scenes.remove(sc_)
for ng in [g for g in bpy.data.node_groups if g.name.startswith("Lieli_Comp")]:
    bpy.data.node_groups.remove(ng)
for o in list(scene.objects):
    bpy.data.objects.remove(o, do_unlink=True)
for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras, bpy.data.curves, bpy.data.actions):
    for d in list(coll):
        if d.users == 0:
            coll.remove(d)
scene.timeline_markers.clear()
if scene.sequence_editor:
    scene.sequence_editor_clear()

scene.render.fps = FPS
scene.frame_start, scene.frame_end = 1, F(T["end"]) - 1

# ------------------------------------------------------------------ import model
glb = asset(GLB_FILE)
if not os.path.exists(glb):
    raise FileNotFoundError(f"Can't find {glb}. Save the .blend next to the .glb, or set ASSET_DIR.")
bpy.ops.import_scene.gltf(filepath=glb)
for o in list(scene.objects):
    if o.type == "CAMERA" or o.type == "LIGHT":
        bpy.data.objects.remove(o, do_unlink=True)

def find(prefix):
    return [o for o in scene.objects if o.type == "MESH" and o.name.startswith(prefix)]

P = dict(
    bottom=find("BottomCat")[0], top=find("TopCat")[0], pcb=find("PocketPal_PCB")[0],
    battery=find("Battery")[0], speaker=find("8ohm")[0], oled=find("oled")[0], ring=find("Ring_LED")[0],
)
caps = sorted([o for o in find("v2_button-")], key=lambda o: o.matrix_world.translation.x)
stems = find("v2_button_height")

# root: centred, scaled, sitting on the floor. Ears point to -X in the CAD model.
root = bpy.data.objects.new("LIELI_ROOT", None); scene.collection.objects.link(root)
pivot = bpy.data.objects.new("LIELI_PIVOT", None); scene.collection.objects.link(pivot)
pivot.parent = root
for o in list(scene.objects):
    if o.parent is None and o not in (root, pivot):
        o.parent = pivot
pivot.location = (-0.0257, -0.050, 0.019)        # CAD centre (mm: 25.7, 50, bottom at -19)
root.scale = (S, S, S)
root.rotation_euler = (0, 0, math.radians(-90))  # ears point away from the camera (+Y), eyes upright
bpy.context.view_layer.update()

# ------------------------------------------------------------------ materials
def principled(name, color, rough=0.5, metal=0.0, coat=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = color
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if "Coat Weight" in b.inputs: b.inputs["Coat Weight"].default_value = coat
    return m

def set_all(obj, mat):
    obj.data.materials.clear(); obj.data.materials.append(mat)

# shell: printed plastic with a fine fuzzy-skin bump; colour driven by one RGB node (animated later)
shell = principled("Shell", hex2lin(COLOURS[0][1]), rough=0.62, coat=0.05)
nt = shell.node_tree; b = nt.nodes["Principled BSDF"]
rgb = nt.nodes.new("ShaderNodeRGB"); rgb.name = "ShellColour"; rgb.outputs[0].default_value = hex2lin(COLOURS[0][1])
nt.links.new(rgb.outputs[0], b.inputs["Base Color"])
tc = nt.nodes.new("ShaderNodeTexCoord"); nz = nt.nodes.new("ShaderNodeTexNoise")
nz.inputs["Scale"].default_value = 900.0; nz.inputs["Detail"].default_value = 2.0
bump = nt.nodes.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.22; bump.inputs["Distance"].default_value = 0.0004
nt.links.new(tc.outputs["Object"], nz.inputs["Vector"]); nt.links.new(nz.outputs["Fac"], bump.inputs["Height"])
nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
for k in ("bottom", "top"): set_all(P[k], shell)

cap_mat = principled("ButtonCap", hex2lin("#202022"), rough=0.5)
for o in caps + stems: set_all(o, cap_mat)
set_all(P["battery"], principled("LiPo", hex2lin("#9CA0A8"), rough=0.55, metal=0.6))   # brushed foil pouch, no mirror hot-spots
set_all(P["speaker"], principled("Speaker", hex2lin("#2A2A2E"), rough=0.4, metal=0.6))

# PCB / modules: keep the CAD colours but make them less mirror-like
for o in (P["pcb"], P["oled"], P["ring"]):
    for m in o.data.materials:
        if m and m.node_tree and "Principled BSDF" in m.node_tree.nodes:
            m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.42

def emissive(name, color, strength):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree
    nt.nodes.clear(); out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission"); em.inputs["Color"].default_value = color; em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs[0], out.inputs[0]); return m, em

# OLED: active area black, eyes drawn as two emissive rounded rectangles just above the glass
for i, m in enumerate(P["oled"].data.materials):
    if m and m.name.startswith("color-28"):
        P["oled"].data.materials[i] = principled("OLED_Off", (0.002, 0.002, 0.003, 1), rough=0.08)
    if m and m.name.startswith("color-29"):
        P["oled"].data.materials[i] = principled("OLED_Glass", (0.01, 0.01, 0.012, 1), rough=0.05)
eye_mat, eye_em = emissive("OLED_Eyes", hex2lin(EYE_COLOR), 6.0)
eyes = []
for side in (-1, 1):
    bpy.ops.mesh.primitive_plane_add(size=1)
    e = bpy.context.active_object; e.name = f"Eye_{'L' if side < 0 else 'R'}"
    e.parent = pivot
    e.location = (0.0134, 0.0501 + side * 0.0062, 0.03862)   # centre of the screen, 0.1 mm above the glass (CAD metres)
    e.visible_shadow = False                                  # eye planes must not shade the screen under them
    e.scale = (0.0070, 0.0058, 1)                             # eye height (X, toward the ears) x width (Y)
    bev = e.modifiers.new("round", "BEVEL"); bev.affect = "VERTICES"; bev.width = 0.18; bev.segments = 6
    set_all(e, eye_mat); eyes.append(e)

# LED ring: the LED lenses become emitters driven by an angle-based "loading circle" shader
ring = P["ring"]
centre = bpy.data.objects.new("LED_CENTRE", None); scene.collection.objects.link(centre)
centre.parent = pivot; centre.location = (0.06375, 0.0500, 0.0390)
led = bpy.data.materials.new("LED"); led.use_nodes = True; nt = led.node_tree; nt.nodes.clear()
N = nt.nodes; L = nt.links.new
out = N.new("ShaderNodeOutputMaterial"); em = N.new("ShaderNodeEmission")
tco = N.new("ShaderNodeTexCoord"); tco.object = centre
sep = N.new("ShaderNodeSeparateXYZ"); L(tco.outputs["Object"], sep.inputs[0])
ang = N.new("ShaderNodeMath"); ang.operation = "ARCTAN2"; L(sep.outputs[1], ang.inputs[0]); L(sep.outputs[0], ang.inputs[1])
turn = N.new("ShaderNodeMath"); turn.operation = "MULTIPLY_ADD"; L(ang.outputs[0], turn.inputs[0])
turn.inputs[1].default_value = 1 / (2 * math.pi); turn.inputs[2].default_value = 0.5         # 0..1 around the ring
head = N.new("ShaderNodeValue"); head.name = "SpinHead"; head.outputs[0].default_value = 0.0
diff = N.new("ShaderNodeMath"); diff.operation = "SUBTRACT"; L(head.outputs[0], diff.inputs[0]); L(turn.outputs[0], diff.inputs[1])
wrap = N.new("ShaderNodeMath"); wrap.operation = "FRACT"; L(diff.outputs[0], wrap.inputs[0])
tail = N.new("ShaderNodeMapRange"); L(wrap.outputs[0], tail.inputs["Value"])
tail.inputs["From Min"].default_value = 0.0; tail.inputs["From Max"].default_value = 0.22
tail.inputs["To Min"].default_value = 1.0; tail.inputs["To Max"].default_value = 0.0         # bright head, fading tail
idx = N.new("ShaderNodeMath"); idx.operation = "MULTIPLY"; L(turn.outputs[0], idx.inputs[0]); idx.inputs[1].default_value = 12
flo = N.new("ShaderNodeMath"); flo.operation = "FLOOR"; L(idx.outputs[0], flo.inputs[0])
par = N.new("ShaderNodeMath"); par.operation = "PINGPONG"; L(flo.outputs[0], par.inputs[0]); par.inputs[1].default_value = 1.0
halfring = N.new("ShaderNodeMath"); halfring.operation = "LESS_THAN"; L(par.outputs[0], halfring.inputs[0]); halfring.inputs[1].default_value = 0.5
mode = N.new("ShaderNodeValue"); mode.name = "SpinMode"; mode.outputs[0].default_value = 0.0  # 0 = half ring, 1 = spinner
mix = N.new("ShaderNodeMix"); mix.data_type = "FLOAT"
L(mode.outputs[0], mix.inputs["Factor"]); L(halfring.outputs[0], mix.inputs["A"]); L(tail.outputs["Result"], mix.inputs["B"])
gain = N.new("ShaderNodeValue"); gain.name = "LedGain"; gain.outputs[0].default_value = 0.0
strength = N.new("ShaderNodeMath"); strength.operation = "MULTIPLY"; L(mix.outputs["Result"], strength.inputs[0]); L(gain.outputs[0], strength.inputs[1])
col = N.new("ShaderNodeRGB"); col.name = "LedColour"; col.outputs[0].default_value = hex2lin(LED_IDLE)
L(col.outputs[0], em.inputs["Color"]); L(strength.outputs[0], em.inputs["Strength"])
body = N.new("ShaderNodeBsdfPrincipled"); body.inputs["Base Color"].default_value = hex2lin("#6E6A64")      # frosted grey LED package when off
body.inputs["Roughness"].default_value = 0.5
addsh = N.new("ShaderNodeAddShader"); L(body.outputs[0], addsh.inputs[0]); L(em.outputs[0], addsh.inputs[1])
L(addsh.outputs[0], out.inputs[0])
for i, m in enumerate(ring.data.materials):
    if m and (m.name.startswith("color-25") or m.name.startswith("color-19")):
        ring.data.materials[i] = led

# ------------------------------------------------------------------ studio: cyclorama floor, world, lights
import bmesh
bm = bmesh.new(); prof = []
for i in range(25):                       # floor then a smooth curve up into a back wall
    t = i / 24
    if t < 0.55: prof.append((0, -12 + t / 0.55 * 16, 0))
    else:
        a = (t - 0.55) / 0.45 * math.pi / 2; prof.append((0, 4 + 5 * math.sin(a), 5 - 5 * math.cos(a)))
rows = []
for x in (-16, 16):
    rows.append([bm.verts.new((x, y, z)) for (_, y, z) in prof])
for i in range(len(prof) - 1):
    bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
me = bpy.data.meshes.new("Cyc"); bm.to_mesh(me); bm.free()
cyc = bpy.data.objects.new("Cyclorama", me); scene.collection.objects.link(cyc)
for p in me.polygons: p.use_smooth = True
set_all(cyc, principled("Studio", hex2lin("#141619"), rough=0.38))

world = scene.world or bpy.data.worlds.new("World"); scene.world = world; world.use_nodes = True
bg = world.node_tree.nodes.get("Background"); bg.inputs[0].default_value = hex2lin("#07080B"); bg.inputs[1].default_value = 1.0

def area(name, loc, rot_deg, size, energy, color="#FFFFFF", sx=None, spread=180):
    l = bpy.data.lights.new(name, "AREA"); l.energy = energy; l.color = hex2lin(color)[:3]
    l.shape = "RECTANGLE"; l.size = size; l.size_y = sx or size
    o = bpy.data.objects.new(name, l); scene.collection.objects.link(o)
    o.location = loc; o.rotation_euler = [math.radians(a) for a in rot_deg]
    try: l.spread = math.radians(spread)
    except Exception: pass
    return o

area("Key",  (-3.2, -3.4, 4.2), (48, 0, -42), 3.0, 900, "#FFF4E8")
area("Fill", (4.0, -2.0, 2.2), (68, 0, 62), 3.5, 180, "#E8F0FF")
def aim(o, target):
    o.rotation_euler = (Vector(target) - o.location).to_track_quat("-Z", "Y").to_euler()
# rim lights sit high behind the robot and point down at it, so they outline the shell without
# throwing hard cones of light on the floor and back wall
aim(area("RimL", (-2.6, 2.2, 3.2), (0, 0, 0), 2.2, 260, "#A9C9FF", 0.9, spread=100), (0, 0, 0.5))
aim(area("RimR", (2.8, 2.4, 3.0), (0, 0, 0), 2.2, 300, "#A9C9FF", 0.9, spread=100), (0, 0, 0.5))
# a broad, soft glow on the back wall behind the robot (the dark-studio gradient of the reference)
bg_l = area("BackGlow", (0, 3.0, 0.15), (0, 0, 0), 7.0, 220, "#B8C8E0", 3.0, spread=150); aim(bg_l, (0, 7.0, 3.5))
try: bg_l.data.specular_factor = 0.0     # lights the wall only, never shows up as a reflection on the parts
except Exception: pass
top = area("Top", (0, 0.4, 6.5), (0, 0, 0), 5.0, 650, "#FFFFFF")
spot = bpy.data.lights.new("FloorPool", "SPOT"); spot.energy = 2600; spot.spot_size = math.radians(55); spot.spot_blend = 1.0
so = bpy.data.objects.new("FloorPool", spot); scene.collection.objects.link(so); so.location = (0, 0.6, 9); so.rotation_euler = (0, 0, 0)

# ------------------------------------------------------------------ cameras
def camera(name, loc, target, lens=50, fstop=4.0):
    c = bpy.data.cameras.new(name); c.lens = lens; c.clip_start = 0.01; c.clip_end = 200
    o = bpy.data.objects.new(name, c); scene.collection.objects.link(o); o.location = loc
    tgt = bpy.data.objects.new(name + "_target", None); scene.collection.objects.link(tgt); tgt.location = target
    tr = o.constraints.new("TRACK_TO"); tr.target = tgt; tr.track_axis = "TRACK_NEGATIVE_Z"; tr.up_axis = "UP_Y"
    c.dof.use_dof = True; c.dof.focus_object = tgt; c.dof.aperture_fstop = fstop
    return o, tgt

def key(obj, path, frame, value):
    setattr(obj, path, value); obj.keyframe_insert(path, frame=frame)

cams = {}
bpy.context.view_layer.update()
def wpos(objs):
    v = Vector((0, 0, 0))
    for o in objs:
        bb = [o.matrix_world @ Vector(c) for c in o.bound_box]; v += sum(bb, Vector()) / 8
    return v / len(objs)
face_t = (wpos([P["oled"]]) + wpos([P["ring"]])) / 2
btn_t = wpos(caps)
LOGO_POS = Vector((60, 0, 0))   # the logo floats in an empty corner of the world, far from the studio
cams["logo"] = camera("CAM_Logo", LOGO_POS + Vector((0, -6, 0)), LOGO_POS, lens=50, fstop=16)
cams["reveal"] = camera("CAM_Reveal", (0.5, -5.0, 2.0), (0, 0.05, 0.32), lens=70, fstop=4.0)
cams["assemble"] = camera("CAM_Assemble", (-3.9, -5.3, 3.5), (0, 0.1, 1.15), lens=36, fstop=9.0)
cams["face"] = camera("CAM_Face", face_t + Vector((0.9, -2.45, 2.7)), face_t, lens=85, fstop=7.0)
cams["buttons"] = camera("CAM_Buttons", btn_t + Vector((-1.15, -0.95, 0.85)), btn_t, lens=85, fstop=5.6)
cams["colours"] = camera("CAM_Colours", (0, -5.4, 2.9), (0, 0.05, 0.3), lens=55, fstop=9.0)
cams["hero"] = camera("CAM_Hero", (2.3, -3.7, 2.0), (0, 0.1, 0.32), lens=50, fstop=8.0)
cams["outro"] = cams["logo"]

# camera moves (slow drifts, like the reference)
interp("BEZIER")
def drift(name, a_off, b_off, t0, t1):
    c, _ = cams[name]; base = c.location.copy()
    key(c, "location", F(t0), base + Vector(a_off)); key(c, "location", F(t1) - 1, base + Vector(b_off))
drift("reveal", (0.3, -0.9, 0.3), (0, 0.6, -0.2), T["reveal"], T["assemble"])
drift("assemble", (-0.4, -0.4, 0.4), (1.5, 0.2, -0.3), T["assemble"], T["face"])
c, t = cams["assemble"]
key(t, "location", F(T["assemble"]), Vector((0, 0.1, 1.2)))
key(t, "location", F(T["assemble"] + 12.0), Vector((0, 0.1, 1.2)))
key(t, "location", F(T["face"]) - 1, Vector((0, 0.1, 0.45)))
drift("face", (0.25, -0.2, 0.15), (-0.2, 0.25, -0.15), T["face"], T["buttons"])
drift("buttons", (-0.2, -0.1, 0.05), (0.2, 0.15, -0.05), T["buttons"], T["colours"])
drift("hero", (0.3, -0.3, 0.1), (-0.3, 0.3, -0.1), T["hero"], T["outro"])

# ---------- one render camera (CAM_Main) follows the shot cameras through a stack of Copy Transforms
# constraints. Each shot's constraint fades its influence 0 -> 1 over the move, so the camera glides
# from shot to shot instead of cutting. Shots in another place (the logo) switch while the picture is black.
MOVE = {"assemble": 1.0, "face": 1.2, "buttons": 1.0, "colours": 1.2, "hero": 1.0}   # glide length, s
SHOTS = ["logo_in", "reveal", "assemble", "face", "buttons", "colours", "hero", "outro"]
shot_cam = lambda sh: cams["logo" if sh == "logo_in" else sh]
mcd = bpy.data.cameras.new("CAM_Main"); mcd.clip_start = 0.01; mcd.clip_end = 200; mcd.dof.use_dof = True
main_cam = bpy.data.objects.new("CAM_Main", mcd); scene.collection.objects.link(main_cam)
focus = bpy.data.objects.new("CAM_Main_focus", None); scene.collection.objects.link(focus); mcd.dof.focus_object = focus
for sh in SHOTS:
    c, tgt = shot_cam(sh)
    t_end = T[sh]; t_beg = t_end - MOVE.get(sh, 0.0)
    f_beg, f_end = (F(t_beg) - 1, F(t_end) - 1) if sh in MOVE else (F(t_end) - 1, F(t_end))   # glide or cut
    for obj, typ, target in ((main_cam, "COPY_TRANSFORMS", c), (focus, "COPY_LOCATION", tgt)):
        con = obj.constraints.new(typ); con.target = target; con.name = sh
        if sh == "logo_in":
            con.influence = 1.0; continue
        con.influence = 0.0; con.keyframe_insert("influence", frame=f_beg)
        con.influence = 1.0; con.keyframe_insert("influence", frame=f_end)
    # lens and aperture follow the shots too
    if sh == "logo_in":
        key(mcd, "lens", 1, c.data.lens); mcd.dof.aperture_fstop = c.data.dof.aperture_fstop; mcd.dof.keyframe_insert("aperture_fstop", frame=1)
    else:
        prev = shot_cam(SHOTS[SHOTS.index(sh) - 1])[0]
        key(mcd, "lens", f_beg, prev.data.lens); key(mcd, "lens", f_end, c.data.lens)
        mcd.dof.aperture_fstop = prev.data.dof.aperture_fstop; mcd.dof.keyframe_insert("aperture_fstop", frame=f_beg)
        mcd.dof.aperture_fstop = c.data.dof.aperture_fstop; mcd.dof.keyframe_insert("aperture_fstop", frame=f_end)
scene.camera = main_cam
# markers name the shots (and drive the text-overlay cameras); the picture always uses CAM_Main
SHOT_MARKS = []
for sh in SHOTS:
    scene.timeline_markers.new(sh.upper(), frame=F(T[sh])); SHOT_MARKS.append((sh.upper(), F(T[sh]), shot_cam(sh)[0]))

# ------------------------------------------------------------------ logo (intro + outro)
logo_img = None
if os.path.exists(asset(LOGO_FILE)):
    logo_img = bpy.data.images.load(asset(LOGO_FILE), check_existing=True)
bpy.ops.mesh.primitive_plane_add(size=1, location=LOGO_POS)
logo = bpy.context.active_object; logo.name = "Logo"; logo.rotation_euler = (math.radians(90), 0, 0)
aspect = (logo_img.size[0] / logo_img.size[1]) if logo_img else 1.0
logo.scale = (1.5 * aspect, 1.5, 1)
lm = bpy.data.materials.new("LogoMat"); lm.use_nodes = True; nt = lm.node_tree; nt.nodes.clear()
try: lm.surface_render_method = "BLENDED"
except Exception: pass
o_ = nt.nodes.new("ShaderNodeOutputMaterial"); em = nt.nodes.new("ShaderNodeEmission"); tr = nt.nodes.new("ShaderNodeBsdfTransparent")
mx = nt.nodes.new("ShaderNodeMixShader"); fade = nt.nodes.new("ShaderNodeValue"); fade.name = "Fade"; fade.outputs[0].default_value = 0
mul = nt.nodes.new("ShaderNodeMath"); mul.operation = "MULTIPLY"
if logo_img:
    tx = nt.nodes.new("ShaderNodeTexImage"); tx.image = logo_img
    nt.links.new(tx.outputs["Color"], em.inputs["Color"]); nt.links.new(tx.outputs["Alpha"], mul.inputs[0])
else:
    mul.inputs[0].default_value = 1.0
em.inputs["Strength"].default_value = 1.0
nt.links.new(fade.outputs[0], mul.inputs[1]); nt.links.new(mul.outputs[0], mx.inputs["Fac"])
nt.links.new(tr.outputs[0], mx.inputs[1]); nt.links.new(em.outputs[0], mx.inputs[2]); nt.links.new(mx.outputs[0], o_.inputs[0])
set_all(logo, lm)

def text(name, body, size, color, parent=None, loc=(0, 0, 0), align="LEFT", bold=False):
    cu = bpy.data.curves.new(name, "FONT"); cu.body = body; cu.size = size; cu.align_x = align; cu.align_y = "CENTER"
    if bold: cu.offset_x = 0; cu.extrude = 0
    o = bpy.data.objects.new(name, cu); scene.collection.objects.link(o)
    m = bpy.data.materials.new(name + "_m"); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
    oo = nt.nodes.new("ShaderNodeOutputMaterial"); e = nt.nodes.new("ShaderNodeEmission"); tt = nt.nodes.new("ShaderNodeBsdfTransparent")
    mm = nt.nodes.new("ShaderNodeMixShader"); f = nt.nodes.new("ShaderNodeValue"); f.name = "Fade"; f.outputs[0].default_value = 0
    e.inputs["Color"].default_value = color; e.inputs["Strength"].default_value = 1.0
    nt.links.new(f.outputs[0], mm.inputs["Fac"]); nt.links.new(tt.outputs[0], mm.inputs[1]); nt.links.new(e.outputs[0], mm.inputs[2])
    nt.links.new(mm.outputs[0], oo.inputs[0]); o.data.materials.append(m)
    try: m.surface_render_method = "BLENDED"      # smooth fades, no dithering holes in the letters
    except Exception: pass
    if parent: o.parent = parent
    o.location = loc; return o, m

def fade(mat, f_in, f_out, dur=10, peak=1.0):
    v = mat.node_tree.nodes["Fade"].outputs[0]
    for fr, val in ((f_in - 1, 0), (f_in + dur, peak), (f_out - dur, peak), (f_out, 0)):
        v.default_value = val; v.keyframe_insert("default_value", frame=fr)

tagline, tag_m = text("Tagline", "A tiny friend with a very big heart.", 0.13, hex2lin("#EDE6DA"),
                      loc=LOGO_POS + Vector((0, -0.05, -0.86)), align="CENTER")
tagline.rotation_euler = (math.radians(90), 0, 0)
lm_fade = lm
# ---- the logo draws itself: its outlines sketch on, group after group, then the colour logo fades in
strokes_m = None
spath = asset(STROKES_FILE)
DRAW_IN, DRAW_OUT = (T["logo_in"] + 0.1, T["outro"] + 0.1)      # when the sketching starts
if os.path.exists(spath):
    import json
    groups = json.load(open(spath))["groups"]
    strokes_m = bpy.data.materials.new("LogoStrokes"); strokes_m.use_nodes = True; snt = strokes_m.node_tree; snt.nodes.clear()
    try: strokes_m.surface_render_method = "BLENDED"
    except Exception: pass
    so_ = snt.nodes.new("ShaderNodeOutputMaterial"); se = snt.nodes.new("ShaderNodeEmission"); st = snt.nodes.new("ShaderNodeBsdfTransparent")
    smx = snt.nodes.new("ShaderNodeMixShader"); sf = snt.nodes.new("ShaderNodeValue"); sf.name = "Fade"; sf.outputs[0].default_value = 0
    se.inputs["Color"].default_value = hex2lin("#F6E7CF"); se.inputs["Strength"].default_value = 1.4
    snt.links.new(sf.outputs[0], smx.inputs["Fac"]); snt.links.new(st.outputs[0], smx.inputs[1]); snt.links.new(se.outputs[0], smx.inputs[2])
    snt.links.new(smx.outputs[0], so_.inputs[0])
    interp("BEZIER")
    for gi, polys in enumerate(groups):
        cu = bpy.data.curves.new(f"LogoLines_{gi}", "CURVE"); cu.dimensions = "3D"
        cu.bevel_depth = 0.0032; cu.bevel_resolution = 2
        try: cu.bevel_factor_mapping_end = "SPLINE"
        except Exception: pass
        for poly in polys:
            sp = cu.splines.new("POLY"); sp.points.add(len(poly) - 1)
            for k, (u, v) in enumerate(poly):
                sp.points[k].co = (u, v, 0.003, 1)          # just in front of the logo plane
        ob = bpy.data.objects.new(f"LogoLines_{gi}", cu); scene.collection.objects.link(ob)
        ob.parent = logo; cu.materials.append(strokes_m)
        for t0 in (DRAW_IN, DRAW_OUT):
            a_ = t0 + gi * 0.10; b_ = a_ + 0.8
            cu.bevel_factor_end = 0.0; cu.keyframe_insert("bevel_factor_end", frame=F(t0) - 1)
            cu.keyframe_insert("bevel_factor_end", frame=F(a_))
            cu.bevel_factor_end = 1.0; cu.keyframe_insert("bevel_factor_end", frame=F(b_))
    fade(strokes_m, F(DRAW_IN) + 1, F(DRAW_IN + 2.2), dur=8)
    fade(strokes_m, F(DRAW_OUT) + 1, F(DRAW_OUT + 2.1), dur=8)
    fade(lm_fade, F(DRAW_IN + 1.2), F(T["reveal"]) - 2, dur=14)
    fade(lm_fade, F(DRAW_OUT + 1.2), F(T["end"]) + 30, dur=14)
    fade(tag_m, F(DRAW_OUT + 1.9), F(T["end"]) + 30, dur=14)
else:
    print("Logo strokes not found (logo will simply fade in):", spath)
    fade(lm_fade, F(T["logo_in"]) + 6, F(T["reveal"]) - 2, dur=22)
    fade(lm_fade, F(T["outro"]), F(T["end"]) + 30, dur=14)
    fade(tag_m, F(T["outro"]) + 14, F(T["end"]) + 30, dur=14)
interp("BEZIER")
key(logo, "scale", F(T["logo_in"]), Vector((1.3 * aspect, 1.3, 1))); key(logo, "scale", F(T["reveal"]) - 1, Vector((1.5 * aspect, 1.5, 1)))
key(logo, "scale", F(T["outro"]), Vector((1.28 * aspect, 1.28, 1))); key(logo, "scale", F(T["end"]), Vector((1.36 * aspect, 1.36, 1)))
logo.location = LOGO_POS + Vector((0, 0, 0.12))

# ------------------------------------------------------------------ callouts (attached to their camera)
for i, (s0, s1, shot, label, sub) in enumerate(CALLOUTS):
    cam = cams[shot][0]
    holder = bpy.data.objects.new(f"Callout_{i}", None); scene.collection.objects.link(holder)
    d = 0.5 * (cam.location - cams[shot][1].location).length       # well in front of the robot
    hw = d * 18.0 / cam.data.lens; hh = hw * 9 / 16; k = hw / 0.65    # half-width/height of the view there
    holder.parent = cam
    holder.location = (-0.84 * hw, (0.66 if shot != "hero" else -0.58) * hh, -d)
    holder.scale = (0.42 * k, 0.42 * k, 0.42 * k)
    a, am = text(f"Callout_{i}_label", label, 0.085, hex2lin(ACCENT), parent=holder)
    b_, bm_ = text(f"Callout_{i}_sub", sub, 0.045, hex2lin("#D9D4CC"), parent=holder, loc=(0, -0.085, 0))
    fade(am, F(s0) + 3, F(s1) - 3, dur=8); fade(bm_, F(s0) + 6, F(s1) - 3, dur=8)
    interp("BEZIER")
    key(holder, "location", F(s0), holder.location + Vector((-0.03, 0, 0)))
    key(holder, "location", F(s0) + 14, holder.location + Vector((0.03, 0, 0)))

# ------------------------------------------------------------------ animation: assembly
def rest(o): return o.location.copy()
parts_order = [  # object list, lift (CAD metres), start s, duration s
    ([P["battery"]], 0.075, T["assemble"] + 5.4, 1.2),      # "...five-thousand milliamp-hour battery"
    ([P["pcb"]], 0.115, T["assemble"] + 6.8, 1.4),          # board settles on top of it
    ([P["speaker"]], 0.095, T["assemble"] + 9.3, 1.1),      # "A tiny microphone listens. A speaker..."
    ([P["oled"]] + eyes, 0.135, T["assemble"] + 10.4, 1.1),
    ([P["ring"]], 0.150, T["assemble"] + 10.9, 1.1),
    (caps + stems, 0.165, T["assemble"] + 11.5, 0.9),
    ([P["top"]], 0.190, T["assemble"] + 12.1, 1.4),         # closed by 20.1 s, held before the face shot
]
interp("BEZIER")
for objs, lift, s0, dur in parts_order:
    for o in objs:
        r = rest(o)
        # assembled during the reveal, exploded when the assembly shot starts, then each part flies home
        key(o, "location", F(T["reveal"]), r)
        key(o, "location", F(T["assemble"] - 0.9 + lift * 2.0), r)                    # higher parts lift first
        key(o, "location", F(T["assemble"] + 0.5 + lift * 2.0), r + Vector((0, 0, lift)))
        key(o, "location", F(s0), r + Vector((0, 0, lift)))
        key(o, "location", F(s0 + dur), r)

# button press during the button shot (first button = Talk)
talk = caps[0]; r = talk.location.copy()
for t0 in (T["buttons"] + 1.0, T["buttons"] + 2.4):
    key(talk, "location", F(t0), r); key(talk, "location", F(t0) + 4, r - Vector((0, 0, 0.0016))); key(talk, "location", F(t0) + 10, r)

# eyes: blink now and then, squint happily in the hero shot
def blink(fr):
    for e in eyes:
        h = e.scale.copy()
        key(e, "scale", fr - 1, h); key(e, "scale", fr + 2, Vector((h.x * 0.08, h.y, 1))); key(e, "scale", fr + 5, h)
for s in (T["reveal"] + 2.2, T["face"] + 1.5, T["face"] + 4.2, T["buttons"] + 3.5, T["colours"] + 3.0, T["hero"] + 1.6):
    blink(F(s))
key(eye_em.inputs["Strength"], "default_value", 1, 0.0)
key(eye_em.inputs["Strength"], "default_value", F(T["reveal"]) + 30, 0.0)
key(eye_em.inputs["Strength"], "default_value", F(T["reveal"]) + 44, 6.0)

# LED ring: off -> glint on in the reveal -> half ring idle -> spinner in the face shot -> idle
gainS = led.node_tree.nodes["LedGain"].outputs[0]; modeS = led.node_tree.nodes["SpinMode"].outputs[0]
headS = led.node_tree.nodes["SpinHead"].outputs[0]; colS = led.node_tree.nodes["LedColour"].outputs[0]
interp("BEZIER")
for fr, v in ((1, 0.0), (F(T["reveal"]) + 12, 0.0), (F(T["reveal"]) + 30, 14.0), (F(T["reveal"]) + 50, 8.0),
               (F(T["face"]) - 1, 8.0), (F(T["face"]) + 8, 7.0), (F(T["buttons"]) - 4, 7.0), (F(T["buttons"]) + 4, 8.0)):
    gainS.default_value = v; gainS.keyframe_insert("default_value", frame=fr)
interp("CONSTANT")
for fr, v in ((1, 0.0), (F(T["face"]), 1.0), (F(T["buttons"]), 0.0)):
    modeS.default_value = v; modeS.keyframe_insert("default_value", frame=fr)
for fr, c in ((1, LED_IDLE), (F(T["face"]), LED_BREATH), (F(T["buttons"]), LED_IDLE)):
    colS.default_value = hex2lin(c); colS.keyframe_insert("default_value", frame=fr)
interp("LINEAR")
# one lap per breathing phase (in 5 s, hold 4 s, out 6 s) - like the real firmware
headS.default_value = 0.0; headS.keyframe_insert("default_value", frame=F(T["face"]))
headS.default_value = 1.0; headS.keyframe_insert("default_value", frame=F(T["face"] + 5.0))
headS.default_value = 2.0; headS.keyframe_insert("default_value", frame=F(T["face"] + 9.0))
interp("BEZIER")

# ------------------------------------------------------------------ colour montage + turntable
shell_rgb = shell.node_tree.nodes["ShellColour"].outputs[0]
interp("CONSTANT")
shell_rgb.default_value = hex2lin(COLOURS[0][1]); shell_rgb.keyframe_insert("default_value", frame=1)
step = (T["hero"] - T["colours"] - 0.9) / len(COLOURS)
dc = 0.5 * (cams["colours"][0].location - cams["colours"][1].location).length
interp("BEZIER")
for i, (name, hx) in enumerate(COLOURS):
    t0 = T["colours"] + 0.3 + i * step
    if i > 0:
        shell_rgb.default_value = hex2lin(COLOURS[i - 1][1]); shell_rgb.keyframe_insert("default_value", frame=F(t0))
        shell_rgb.default_value = hex2lin(hx); shell_rgb.keyframe_insert("default_value", frame=F(t0) + 6)
    lbl, lmm = text(f"ColourName_{i}", name.upper(), 0.032 * dc / 2, hex2lin(ACCENT), parent=cams["colours"][0], loc=(0, -0.27 * dc / 2, -dc), align="CENTER")
    fade(lmm, F(t0) + 2, F(t0 + step) - 1, dur=5)
# back to Midnight while gliding into the hero shot
shell_rgb.default_value = hex2lin(COLOURS[-1][1]); shell_rgb.keyframe_insert("default_value", frame=F(T["hero"] - 0.7))
shell_rgb.default_value = hex2lin(COLOURS[0][1]); shell_rgb.keyframe_insert("default_value", frame=F(T["hero"] - 0.1))
# turntable: one full turn that eases in and out, so the robot ends exactly where it started (no snap)
interp("BEZIER")
base_rot = root.rotation_euler.z
key(root, "rotation_euler", F(T["colours"] - 0.4), (0, 0, base_rot))
key(root, "rotation_euler", F(T["hero"]) - 1, (0, 0, base_rot + math.radians(360)))
interp("BEZIER")

# ------------------------------------------------------------------ keyframe interpolation (set on the curves themselves)
def fcurves_of(idb):
    ad = getattr(idb, "animation_data", None)
    if not ad or not ad.action: return []
    act = ad.action
    if hasattr(act, "layers") and len(act.layers):
        out = []
        for layer in act.layers:
            for strip in layer.strips:
                for cb in strip.channelbags: out += list(cb.fcurves)
        return out
    return list(getattr(act, "fcurves", []))

def set_interp(idb, match, kind):
    for fc in fcurves_of(idb):
        if match in fc.data_path:
            for kp in fc.keyframe_points: kp.interpolation = kind

set_interp(led.node_tree, "SpinMode", "CONSTANT")
set_interp(led.node_tree, "LedColour", "CONSTANT")
set_interp(led.node_tree, "SpinHead", "LINEAR")
set_interp(shell.node_tree, "ShellColour", "LINEAR")

# ------------------------------------------------------------------ render settings (tuned for a 4 GB T1200)
r = scene.render
r.engine = "BLENDER_EEVEE"
r.resolution_x, r.resolution_y = (1280, 720) if DRAFT else (1920, 1080)
r.resolution_percentage = 100
r.use_motion_blur = True
try: r.motion_blur_shutter = 0.5
except Exception: pass
e = scene.eevee
for attr, val in (("taa_render_samples", 24 if DRAFT else 48), ("taa_samples", 16), ("use_raytracing", True),
                  ("use_shadows", True), ("shadow_ray_count", 1), ("shadow_step_count", 6),
                  ("use_fast_gi", True), ("fast_gi_method", "GLOBAL_ILLUMINATION"),
                  ("volumetric_tile_size", "16"), ("motion_blur_steps", 1)):
    try: setattr(e, attr, val)
    except Exception: pass
try:
    e.ray_tracing_options.resolution_scale = "2" if DRAFT else "1"
    e.ray_tracing_options.screen_trace_quality = 0.4 if DRAFT else 0.6
except Exception: pass
try:
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
except Exception: pass
r.film_transparent = False

# ------------------------------------------------------------------ text overlay scene
# Callouts and colour names render in their own scene through copies of the shot cameras with no depth of
# field, then the compositor lays them over the main picture. This keeps the text razor sharp in the close-ups.
ov = bpy.data.scenes.new("Lieli_Text")
ov.frame_start, ov.frame_end = scene.frame_start, scene.frame_end
ov.render.fps = scene.render.fps
ov.render.resolution_x, ov.render.resolution_y = (1280, 720) if DRAFT else (1920, 1080)
ov.render.resolution_percentage = 100
ov.render.engine = "BLENDER_EEVEE"; ov.render.film_transparent = True; ov.render.use_motion_blur = False
try: ov.eevee.taa_render_samples = 16
except Exception: pass
ov_cams = {}
for key_, (c, tgt) in cams.items():
    if c.name in ov_cams: continue
    for o in (c, tgt):
        if o.name not in ov.collection.objects: ov.collection.objects.link(o)   # constraint/animation sources
    cd = bpy.data.cameras.new(c.name + "_TXT"); cd.lens = c.data.lens; cd.clip_start = 0.01; cd.clip_end = 200
    cd.dof.use_dof = False
    oc = bpy.data.objects.new(c.name + "_TXT", cd); ov.collection.objects.link(oc)
    ct = oc.constraints.new("COPY_TRANSFORMS"); ct.target = c
    ov_cams[c.name] = oc
for nm, fr, c in SHOT_MARKS:
    m2 = ov.timeline_markers.new(nm, frame=fr); m2.camera = ov_cams[c.name]
ov.camera = ov_cams[cams["logo"][0].name]
for o in list(scene.collection.objects):
    if o.name.startswith(("Callout_", "ColourName_")):
        if o.parent and o.parent.type == "CAMERA":
            o.parent = ov_cams[o.parent.name]
        ov.collection.objects.link(o); scene.collection.objects.unlink(o)

# glow on the LEDs, eyes and logo (compositor Glare) + text overlay
try:
    tree = bpy.data.node_groups.new("Lieli_Comp", "CompositorNodeTree"); scene.compositing_node_group = tree
    rl = tree.nodes.new("CompositorNodeRLayers"); gl = tree.nodes.new("CompositorNodeGlare")
    gl.inputs["Type"].default_value = "Bloom" if "Type" in gl.inputs else None
    for k, v in (("Threshold", 1.2), ("Strength", 0.35), ("Size", 0.6)):
        if k in gl.inputs: gl.inputs[k].default_value = v
    go = tree.nodes.new("NodeGroupOutput"); tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl2 = tree.nodes.new("CompositorNodeRLayers"); rl2.scene = ov
    ao = tree.nodes.new("CompositorNodeAlphaOver")
    tree.links.new(rl.outputs["Image"], gl.inputs["Image"])
    tree.links.new(gl.outputs["Image"], ao.inputs["Background"]); tree.links.new(rl2.outputs["Image"], ao.inputs["Foreground"])
    # dip to black around the logo shots (the studio fades up after the intro logo, and down before the end logo)
    ex = tree.nodes.new("CompositorNodeExposure"); ex.name = "Dip"
    tree.links.new(ao.outputs["Image"], ex.inputs["Image"]); tree.links.new(ex.outputs["Image"], go.inputs[0])
    xs = ex.inputs["Exposure"]
    for fr, v in ((1, 0.0), (F(T["reveal"]) - 1, 0.0), (F(T["reveal"]), -10.0), (F(T["reveal"]) + 16, 0.0),
                  (F(T["outro"]) - 14, 0.0), (F(T["outro"]) - 1, -10.0), (F(T["outro"]), 0.0)):
        xs.default_value = v; xs.keyframe_insert("default_value", frame=fr)
except Exception as ex:
    print("Compositor glow skipped:", ex)

# output
base = os.path.dirname(bpy.data.filepath) if bpy.data.filepath else ""
if OUTPUT == "MP4":
    try:
        r.image_settings.media_type = "VIDEO"
    except Exception: pass
    r.image_settings.file_format = "FFMPEG"
    r.ffmpeg.format = "MPEG4"; r.ffmpeg.codec = "H264"; r.ffmpeg.constant_rate_factor = "HIGH"
    r.ffmpeg.audio_codec = "AAC"; r.ffmpeg.audio_bitrate = 192
    r.filepath = os.path.join(base, "render", "Lieli_product.mp4") if base else "//render/Lieli_product.mp4"
else:
    try: r.image_settings.media_type = "IMAGE"    # Blender 5: switch back from video before choosing PNG
    except Exception: pass
    r.image_settings.file_format = "PNG"; r.image_settings.color_mode = "RGB"
    r.filepath = os.path.join(base, "render", "frame_") if base else "//render/frame_"

# ------------------------------------------------------------------ sound (voiceover + music) in the Video Sequencer
vse = scene.sequence_editor_create()
strips = vse.strips if hasattr(vse, "strips") else vse.sequences
pth = asset(VOICEOVER)
if os.path.exists(pth):
    vo = strips.new_sound("Voiceover", pth, 1, 1); vo.volume = 1.0
    print("Added voiceover:", pth)
else:
    print("Voiceover not found (skipped):", pth)
pth = asset(MUSIC)
if os.path.exists(pth):
    mu = strips.new_sound("Music", pth, 2, 1)
    end_f = F(T["end"]) - 1
    if mu.frame_final_end > end_f: mu.frame_final_end = end_f        # trim to the film length
    db = lambda x: 10 ** (x / 20)
    talk, gap = db(MUSIC_DB), db(MUSIC_GAP_DB)
    for fr, v in ((1, 0.0), (F(1.2), talk),                                   # fade in
                  (F(38.8), talk), (F(39.6), gap), (F(43.1), gap), (F(43.5), talk),  # louder in the montage
                  (end_f - F(3.0), talk), (end_f, 0.0)):                      # fade out
        mu.volume = v; mu.keyframe_insert("volume", frame=fr)
    print("Added music:", pth)
else:
    print("Music not found (skipped):", pth)

# step 2: turn the rendered PNG frames into the final MP4 (no 3D rendering, takes a few minutes)
if FINAL_VIDEO:
    fdir = os.path.join(base, "render") if base else bpy.path.abspath("//render")
    frames = sorted(f for f in os.listdir(fdir) if f.startswith("frame_") and f.endswith(".png")) if os.path.isdir(fdir) else []
    if not frames:
        raise RuntimeError("FINAL_VIDEO: no frame_*.png files found in " + fdir + " - render the PNG frames first.")
    if len(frames) < scene.frame_end:
        print(f"WARNING: only {len(frames)} of {scene.frame_end} frames are rendered; the video will be cut short.")
    img = strips.new_image("Frames", os.path.join(fdir, frames[0]), 3, 1)
    for f in frames[1:]:
        img.elements.append(f)
    r.use_sequencer = True
    try: r.image_settings.media_type = "VIDEO"
    except Exception: pass
    r.image_settings.file_format = "FFMPEG"
    r.ffmpeg.format = "MPEG4"; r.ffmpeg.codec = "H264"; r.ffmpeg.constant_rate_factor = "HIGH"
    r.ffmpeg.audio_codec = "AAC"; r.ffmpeg.audio_bitrate = 192; r.ffmpeg.audio_channels = "STEREO"
    r.filepath = os.path.join(base, "Lieli_final.mp4") if base else "//Lieli_final.mp4"
    print("FINAL_VIDEO ready: press Ctrl+F12 to write", r.filepath)
scene.sync_mode = "AUDIO_SYNC"

bpy.context.view_layer.update()
scene.frame_set(F(T["hero"]) + 10)
print(f"Lieli scene ready: {scene.frame_end} frames at {FPS} fps, {'DRAFT ' if DRAFT else ''}{r.resolution_x}x{r.resolution_y}")
