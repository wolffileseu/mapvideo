"""Wolffiles cinematic intro – Blender 4.2 bis 5.x (EEVEE, Grafikkarte).
Start über render_intro.bat / render_test.bat."""
import bpy, math, random, sys, os
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODE = argv[0] if argv else "full"          # full | test
LOGO = os.path.join(HERE, "logo_vec.svg")
TAG = os.path.join(HERE, "tagline.svg")
OUT = os.path.join(HERE, "fertig")
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.fps = 60
sc.frame_start, sc.frame_end = 1, 540
sc.render.resolution_x, sc.render.resolution_y = 1920, 1080
sc.render.resolution_percentage = 50 if MODE == "test" else 100
for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
    try:
        sc.render.engine = eng
        break
    except TypeError:
        pass


def safe(fn):
    """Einstellungen, die es in manchen Blender-Versionen nicht gibt, überspringen."""
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        print("Hinweis:", e)

ee = sc.eevee
ee.taa_render_samples = 24 if MODE == "test" else 64
for k_, v_ in (("use_raytracing", True), ("volumetric_tile_size", "4"), ("volumetric_samples", 64),
               ("volumetric_end", 80), ("use_volumetric_shadows", True)):
    safe(lambda: setattr(ee, k_, v_))
sc.render.use_motion_blur = True
sc.render.motion_blur_shutter = 0.5
sc.view_settings.view_transform = "AgX"
safe(lambda: setattr(sc.view_settings, "look", "AgX - Punchy"))

# ------------------------------------------------------------------ world + haze
world = bpy.data.worlds.new("w"); sc.world = world; world.use_nodes = True
wn = world.node_tree.nodes; wl = world.node_tree.links
wn["Background"].inputs[0].default_value = (0.002, 0.002, 0.003, 1)
vol = wn.new("ShaderNodeVolumePrincipled")
vol.inputs["Density"].default_value = 0.035
vol.inputs["Anisotropy"].default_value = 0.6
vol.inputs["Color"].default_value = (0.9, 0.85, 0.8, 1)
wl.new(vol.outputs[0], wn["World Output"].inputs["Volume"])


def principled(name, color, metal, rough, bump=0.0, emit=None, estr=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; p = nt.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Metallic"].default_value = metal
    p.inputs["Roughness"].default_value = rough
    if bump:
        tex = nt.nodes.new("ShaderNodeTexNoise"); tex.inputs["Scale"].default_value = 60; tex.inputs["Detail"].default_value = 10
        b = nt.nodes.new("ShaderNodeBump"); b.inputs["Strength"].default_value = bump
        nt.links.new(tex.outputs["Fac"], b.inputs["Height"]); nt.links.new(b.outputs["Normal"], p.inputs["Normal"])
        # Rauheit leicht variieren (gebürstetes Metall)
        mr = nt.nodes.new("ShaderNodeMapRange"); mr.inputs["To Min"].default_value = rough * 0.7; mr.inputs["To Max"].default_value = rough * 1.4
        nt.links.new(tex.outputs["Fac"], mr.inputs["Value"]); nt.links.new(mr.outputs["Result"], p.inputs["Roughness"])
    if emit:
        p.inputs["Emission Color"].default_value = (*emit, 1)
        p.inputs["Emission Strength"].default_value = estr
    return m


face = principled("face", (0.7, 0.012, 0.008), 0.5, 0.3, bump=0.06)
steel = principled("steel", (0.045, 0.045, 0.05), 1.0, 0.28, bump=0.05)


def import_svg(path):
    """SVG-Pfad (nur M/C/L/Z, absolute Koordinaten) selbst einlesen – unabhängig vom Blender-SVG-Import."""
    import re
    txt = open(path, encoding="utf-8").read()
    d = " ".join(re.findall(r' d="([^"]+)"', txt))
    toks = re.findall(r"[MCLZ]|-?\d+(?:\.\d+)?", d)
    subpaths, cur, i, cmd = [], None, 0, None
    while i < len(toks):
        t = toks[i]
        if t in "MCLZ":
            cmd = t; i += 1
            if t == "Z" and cur:
                subpaths.append(cur); cur = None
            continue
        if cmd == "M":
            cur = {"pts": [(float(toks[i]), -float(toks[i + 1]))], "segs": []}; i += 2; cmd = "L"
        elif cmd == "C":
            v = [float(x) for x in toks[i:i + 6]]; i += 6
            cur["segs"].append(((v[0], -v[1]), (v[2], -v[3]), (v[4], -v[5])))
        elif cmd == "L":
            p = (float(toks[i]), -float(toks[i + 1])); i += 2
            last = cur["segs"][-1][2] if cur["segs"] else cur["pts"][0]
            cur["segs"].append((last, p, p))
    if cur:
        subpaths.append(cur)
    cu = bpy.data.curves.new("logo", "CURVE"); cu.dimensions = "2D"
    for sp in subpaths:
        start = sp["pts"][0]
        segs = sp["segs"]
        if segs and abs(segs[-1][2][0] - start[0]) < 1e-6 and abs(segs[-1][2][1] - start[1]) < 1e-6:
            anchors = [start] + [sg[2] for sg in segs[:-1]]
        else:
            anchors = [start] + [sg[2] for sg in segs]
        n = len(anchors)
        spl = cu.splines.new("BEZIER"); spl.bezier_points.add(n - 1); spl.use_cyclic_u = True
        for j in range(n):
            bp = spl.bezier_points[j]
            bp.co = (*anchors[j], 0)
            out_seg = segs[j] if j < len(segs) else None
            in_seg = segs[j - 1] if j > 0 else (segs[-1] if len(segs) >= n else None)
            bp.handle_right_type = bp.handle_left_type = "FREE"
            bp.handle_right = (*out_seg[0], 0) if out_seg else (*anchors[j], 0)
            bp.handle_left = (*in_seg[1], 0) if in_seg else (*anchors[j], 0)
    o = bpy.data.objects.new("logo", cu); sc.collection.objects.link(o)
    return o


def bounds(o):
    cs = [o.matrix_world @ Vector(c) for c in o.bound_box]
    return (Vector((min(c.x for c in cs), min(c.y for c in cs), 0)), Vector((max(c.x for c in cs), max(c.y for c in cs), 0)))


def shape(o, center, s, depth, bevel):
    bpy.ops.object.select_all(action="DESELECT"); o.select_set(True); bpy.context.view_layer.objects.active = o
    sc.cursor.location = center
    bpy.ops.object.origin_set(type="ORIGIN_CURSOR")
    o.location = (0, 0, 0); o.scale = (o.scale.x * s,) * 3
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.data.dimensions = "2D"; o.data.fill_mode = "BOTH"
    o.data.extrude = 1.0; o.data.bevel_depth = 0.0
    bpy.context.view_layer.update()
    k = o.dimensions.z / 2.0
    o.data.extrude = depth / k; o.data.bevel_depth = bevel / k
    o.data.bevel_resolution = 4; o.data.resolution_u = 12
    o.data.materials.clear(); o.data.materials.append(face); o.data.materials.append(steel)
    bpy.ops.object.convert(target="MESH")
    for p in o.data.polygons:
        p.material_index = 0 if p.normal.z > 0.96 else 1      # nur die Vorderseite rot, Rest Stahl
    bpy.ops.object.shade_auto_smooth(angle=math.radians(30))
    o.rotation_euler = (math.radians(90), 0, 0)
    return o


logo = import_svg(LOGO)
bpy.context.view_layer.update()
lo, hi = bounds(logo)
center, S = (lo + hi) / 2, 12.0 / (hi.x - lo.x)
shape(logo, center, S, 0.55, 0.035)
logo_h = (hi.y - lo.y) * S

tag = None
if os.path.exists(TAG):
    tag = import_svg(TAG)
    tlo, thi = bounds(tag)
    ts = 4.6 / (thi.x - tlo.x)
    shape(tag, (tlo + thi) / 2, ts, 0.22, 0.015)

piv = bpy.data.objects.new("pivot", None); sc.collection.objects.link(piv)
logo.parent = piv
if tag:
    tag.parent = piv
    tag.location = (3.4, 0.0, -logo_h / 2 - 0.55)

# ------------------------------------------------------------------ set
bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, -logo_h / 2 - 0.9))
floor = bpy.context.object
fm = bpy.data.materials.new("floor"); fm.use_nodes = True
fn = fm.node_tree.nodes; fl = fm.node_tree.links; fp = fn["Principled BSDF"]
fp.inputs["Base Color"].default_value = (0.012, 0.012, 0.014, 1)
fp.inputs["Metallic"].default_value = 0.0
noise = fn.new("ShaderNodeTexNoise"); noise.inputs["Scale"].default_value = 1.5; noise.inputs["Detail"].default_value = 8
ramp = fn.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].position = 0.45; ramp.color_ramp.elements[0].color = (0.22, 0.22, 0.22, 1)
ramp.color_ramp.elements[1].position = 0.6; ramp.color_ramp.elements[1].color = (0.65, 0.65, 0.65, 1)
fl.new(noise.outputs["Fac"], ramp.inputs["Fac"]); fl.new(ramp.outputs["Color"], fp.inputs["Roughness"])   # nasse Pfützen
floor.data.materials.append(fm)

ember = principled("ember", (1, 0.3, 0.05), 0, 0.5, emit=(1, 0.32, 0.06), estr=60)
prefs = bpy.context.preferences.edit
_old_interp = prefs.keyframe_new_interpolation_type
prefs.keyframe_new_interpolation_type = "LINEAR"
random.seed(11)
for i in range(110):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=random.uniform(0.01, 0.028),
                                          location=(random.uniform(-12, 12), random.uniform(-6, 10), random.uniform(-2, 5)))
    e = bpy.context.object; e.data.materials.append(ember)
    v = Vector((random.uniform(-0.5, 0.5), random.uniform(-0.2, 0.2), random.uniform(0.6, 1.6))) * 9
    e.keyframe_insert("location", frame=1); e.location += v; e.keyframe_insert("location", frame=541)

prefs.keyframe_new_interpolation_type = _old_interp


# ------------------------------------------------------------------ lights
def light(name, kind, loc, energy, color, size=1.0, spot=None, blend=0.3, target=None):
    d = bpy.data.lights.new(name, kind); d.energy = energy; d.color = color
    if kind == "AREA":
        d.size = size
    if kind == "SPOT":
        d.spot_size = math.radians(spot or 45); d.spot_blend = blend; d.shadow_soft_size = 0.2
    o = bpy.data.objects.new(name, d); sc.collection.objects.link(o); o.location = loc
    if target:
        c = o.constraints.new("TRACK_TO"); c.target = target; c.track_axis = "TRACK_NEGATIVE_Z"; c.up_axis = "UP_Y"
    return o


aim = bpy.data.objects.new("aim", None); sc.collection.objects.link(aim)
god = light("god", "SPOT", (2, 7, 14), 60000, (1, 0.9, 0.8), spot=28, blend=0.5, target=piv)       # Lichtschacht von oben hinten
rim_l = light("rimL", "SPOT", (-7, 7, 6), 9000, (1, 0.25, 0.08), spot=35, target=piv)
rim_r = light("rimR", "SPOT", (7, 7, 6), 9000, (1, 0.25, 0.08), spot=35, target=piv)
key = light("key", "AREA", (-5, -10, 5), 0, (1, 0.95, 0.9), size=6, target=piv)
fill = light("fill", "AREA", (7, -9, -1), 0, (0.55, 0.65, 1.0), size=6, target=piv)
sweep = light("sweep", "AREA", (-14, -5, 0.5), 0, (1, 1, 1), size=0.8, target=piv)
flash = light("flash", "POINT", (0, -3, 0), 0, (1, 0.6, 0.3))


def k(obj, prop, f, val, data=False):
    tgt = obj.data if data else obj
    setattr(tgt, prop, val); tgt.keyframe_insert(prop, frame=f)


# Enthüllung: zuerst nur Gegenlicht + Streiflicht, dann volles Licht
for f, e in ((1, 0), (150, 0), (200, 6000), (540, 7000)):
    k(key, "energy", f, e, True)
for f, e in ((1, 0), (150, 0), (200, 1500), (540, 1800)):
    k(fill, "energy", f, e, True)
for f, x, e in ((10, -14, 0), (20, -14, 1500), (140, 14, 1500), (150, 14, 0),
                (440, -14, 0), (450, -14, 5000), (520, 14, 5000), (530, 14, 0)):
    sweep.location.x = x; sweep.keyframe_insert("location", frame=f); k(sweep, "energy", f, e, True)
for f, e in ((1, 0), (178, 0), (181, 30000), (192, 0)):
    k(flash, "energy", f, e, True)

# ------------------------------------------------------------------ camera
camd = bpy.data.cameras.new("cam"); camd.lens = 85; camd.sensor_width = 36
camd.dof.use_dof = True; camd.dof.focus_object = aim; camd.dof.aperture_fstop = 1.8
cam = bpy.data.objects.new("cam", camd); sc.collection.objects.link(cam); sc.camera = cam
tc = cam.constraints.new("TRACK_TO"); tc.target = aim; tc.track_axis = "TRACK_NEGATIVE_Z"; tc.up_axis = "UP_Y"


def key(obj, f, loc, ease="BEZIER"):
    obj.location = loc; obj.keyframe_insert("location", frame=f)


# 0–2,5 s: Makrofahrt über die Buchstaben (Teleobjektiv, geringe Schärfentiefe)
key(cam, 1, (-8.5, -11.0, -0.5)); key(aim, 1, (-4.5, 0, 0.1))
key(cam, 150, (4.5, -10.5, 0.3)); key(aim, 150, (2.5, 0, 0.0))
# 2,5–3,3 s: Rückzug, Logo komplett (Aufprall-Blitz bei 3 s)
key(cam, 182, (0, -22, 0.6)); key(aim, 182, (0, 0, -1.0))
# Heldenaufnahme: langsam heran, Logo in der oberen Bildhälfte (Platz für Texte)
key(cam, 200, (0, -21.6, 0.6)); key(aim, 200, (0, 0, -1.1))
key(cam, 440, (-0.6, -20.0, 0.9)); key(aim, 440, (0, 0, -1.1))
key(cam, 540, (0, -20.8, 0.7)); key(aim, 540, (0, 0, -0.9))
for f, ap, lens in ((1, 2.0, 85), (150, 2.0, 85), (182, 4.0, 50), (540, 5.6, 50)):
    camd.dof.aperture_fstop = ap; camd.dof.keyframe_insert("aperture_fstop", frame=f)
    camd.lens = lens; camd.keyframe_insert("lens", frame=f)
# Kamerawackeln beim Aufprall
random.seed(3)
for f in range(182, 200, 2):
    a = (200 - f) / 18 * 0.25
    cam.location = (random.uniform(-a, a), -22 + random.uniform(-a, a) * 0.3, 0.6 + random.uniform(-a, a))
    cam.keyframe_insert("location", frame=f)

# Logo: steht still; Tagline erscheint am Ende
if tag:
    tag.scale = (0.001,) * 3; tag.keyframe_insert("scale", frame=470)
    tag.scale = (1.12,) * 3; tag.keyframe_insert("scale", frame=480)
    tag.scale = (1,) * 3; tag.keyframe_insert("scale", frame=487)

# ------------------------------------------------------------------ compositor
def compositor():
    sc.use_nodes = True
    tree = sc.node_tree; rl = tree.nodes["Render Layers"]; comp = tree.nodes["Composite"]
    gl = tree.nodes.new("CompositorNodeGlare"); gl.glare_type = "FOG_GLOW"; gl.quality = "HIGH"; gl.size = 8; gl.threshold = 0.9; gl.mix = 0.1
    st = tree.nodes.new("CompositorNodeGlare"); st.glare_type = "STREAKS"; st.quality = "HIGH"; st.streaks = 2; st.angle_offset = 0; st.threshold = 2.5; st.mix = 0.3; st.fade = 0.88
    lens = tree.nodes.new("CompositorNodeLensdist"); lens.inputs["Dispersion"].default_value = 0.01; lens.inputs["Distortion"].default_value = -0.01
    cb = tree.nodes.new("CompositorNodeColorBalance"); cb.correction_method = "LIFT_GAMMA_GAIN"
    cb.lift = (0.97, 1.0, 1.04); cb.gamma = (1.0, 0.99, 0.98); cb.gain = (1.04, 1.0, 0.96)          # Teal/Orange-Look
    ell = tree.nodes.new("CompositorNodeEllipseMask"); ell.width = 1.7; ell.height = 1.5
    blur = tree.nodes.new("CompositorNodeBlur"); blur.size_x = blur.size_y = 250; blur.filter_type = "FAST_GAUSS"
    mix = tree.nodes.new("CompositorNodeMixRGB"); mix.blend_type = "MULTIPLY"; mix.inputs[0].default_value = 0.6
    links = tree.links
    links.new(rl.outputs["Image"], gl.inputs["Image"]); links.new(gl.outputs["Image"], st.inputs["Image"])
    links.new(st.outputs["Image"], lens.inputs["Image"]); links.new(lens.outputs["Image"], cb.inputs["Image"])
    links.new(ell.outputs["Mask"], blur.inputs["Image"])
    links.new(cb.outputs["Image"], mix.inputs[1]); links.new(blur.outputs["Image"], mix.inputs[2])
    links.new(mix.outputs["Image"], comp.inputs["Image"])



def compositor_v5():
    """Blender 5: Compositor als Node-Gruppe, Einstellungen sind Eingänge."""
    ng = bpy.data.node_groups.new("comp", "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    N, L = ng.nodes, ng.links

    def setin(node, name, val, idx=0):
        socks = [i for i in node.inputs if i.name == name]
        if not socks:
            return
        sock = socks[min(idx, len(socks) - 1)]
        if isinstance(val, str):
            for v in (val, val.replace("_", " ").title(), val.title()):
                try:
                    sock.default_value = v
                    return
                except Exception:  # noqa: BLE001
                    pass
            print("Hinweis: Menüwert", name, val)
        else:
            sock.default_value = val

    rl = N.new("CompositorNodeRLayers")
    g1 = N.new("CompositorNodeGlare")
    for k_, v_ in (("Type", "Fog Glow"), ("Quality", "High"), ("Threshold", 0.9), ("Strength", 0.35), ("Size", 0.6)):
        setin(g1, k_, v_)
    g2 = N.new("CompositorNodeGlare")
    for k_, v_ in (("Type", "Streaks"), ("Quality", "High"), ("Threshold", 2.5), ("Strength", 0.3), ("Streaks", 2), ("Fade", 0.88)):
        setin(g2, k_, v_)
    ld = N.new("CompositorNodeLensdist"); setin(ld, "Dispersion", 0.01); setin(ld, "Distortion", -0.01)
    cb = N.new("CompositorNodeColorBalance"); setin(cb, "Type", "Lift/Gamma/Gain")
    setin(cb, "Lift", (0.97, 1.0, 1.04, 1.0), 1); setin(cb, "Gain", (1.04, 1.0, 0.96, 1.0), 1)
    out = N.new("NodeGroupOutput")
    L.new(rl.outputs["Image"], g1.inputs["Image"]); L.new(g1.outputs["Image"], g2.inputs["Image"])
    L.new(g2.outputs["Image"], ld.inputs["Image"]); L.new(ld.outputs["Image"], cb.inputs["Image"])
    L.new(cb.outputs["Image"], out.inputs[0])
    sc.compositing_node_group = ng


if hasattr(sc, "compositing_node_group"):
    safe(compositor_v5)
else:
    safe(compositor)

def encode():
    """Einzelbilder → fertig/wolffiles_intro.mp4 (H.264, hohe Qualität) mit Blenders eigenem Video-Export."""
    import glob
    frames = sorted(glob.glob(os.path.join(OUT, "frames", "f_*.png")))
    if not frames:
        return
    enc = bpy.data.scenes.new("encode")
    enc.render.resolution_x, enc.render.resolution_y, enc.render.resolution_percentage = 1920, 1080, 100
    enc.render.fps = 60
    ed = enc.sequence_editor_create()
    coll = ed.strips if hasattr(ed, "strips") else ed.sequences   # leere Sammlung ist "falsy" – darum hasattr
    strip = coll.new_image("frames", frames[0], 1, 1)
    for f in frames[1:]:
        strip.elements.append(os.path.basename(f))
    enc.frame_start, enc.frame_end = 1, len(frames)
    safe(lambda: setattr(enc.render.image_settings, "media_type", "VIDEO"))
    enc.render.image_settings.file_format = "FFMPEG"
    enc.render.ffmpeg.format = "MPEG4"
    enc.render.ffmpeg.codec = "H264"
    enc.render.ffmpeg.constant_rate_factor = "PERC_LOSSLESS"
    enc.render.ffmpeg.ffmpeg_preset = "GOOD"
    enc.render.ffmpeg.audio_codec = "NONE"
    enc.view_settings.view_transform = "Standard"
    enc.render.filepath = os.path.join(OUT, "wolffiles_intro.mp4")
    enc.render.use_file_extension = False
    bpy.ops.render.render(animation=True, scene=enc.name)
    print("Video:", enc.render.filepath)


if MODE == "encode":
    encode()
elif MODE == "test":
    # drei Probebilder (Nahaufnahme, Blitz, Logo mit Texten-Platz)
    sc.render.image_settings.file_format = "PNG"
    for f in (90, 186, 330):
        sc.frame_set(f)
        sc.render.filepath = os.path.join(OUT, f"test_{f}.png")
        bpy.ops.render.render(write_still=True)
else:
    # Einzelbilder (PNG): bricht etwas ab, kann man einfach neu starten – fertige Bilder werden übersprungen
    sc.render.image_settings.file_format = "PNG"
    sc.render.use_overwrite = False
    sc.render.use_placeholder = True
    sc.render.filepath = os.path.join(OUT, "frames", "f_")
    if len(argv) >= 3:                      # nur zum Testen: Bereich
        sc.frame_start, sc.frame_end = int(argv[1]), int(argv[2])
    bpy.ops.render.render(animation=True)
    encode()
print("FERTIG")
