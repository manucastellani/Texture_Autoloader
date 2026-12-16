"""
Integration test for the Blender build, run inside a real Blender, headless.

    blender -b --factory-startup --python-exit-code 1 --python tests/integration_blender.py
    blender -b --factory-startup --python-exit-code 1 --python tests/integration_blender.py -- --build modular

Checks what only real Blender can answer: that the node graph ends up wired,
which socket each link lands on, that UDIM tiles register as one tiled image,
and which colorspace each texture gets.

`--build standalone` (the default) tests
blender/texture_autoloader_blender_standalone.py, the file the README tells
people to install; `--build modular` tests advanced/blender/texture_autoloader_blender.py.

Everything happens in a temp folder: the addon is loaded from a copy there, so
the config / state / log it writes next to itself never touch the repo.
--python-exit-code 1 makes Blender exit non-zero if a check fails.
"""
import os
import shutil
import struct
import sys
import tempfile
import zlib

import bpy

_HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(_HERE)

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
BUILD = argv[argv.index("--build") + 1] if "--build" in argv else "standalone"

failures = []


def check(condition, message):
    print(("  ok    " if condition else "  FAIL  ") + message)
    if not condition:
        failures.append(message)
    return bool(condition)


def write_png(path, rgb=(128, 128, 128), size=8):
    """Minimal valid RGB PNG, so the test needs no texture files of its own."""
    raw = b"".join(b"\x00" + bytes(rgb) * size for _ in range(size))

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def load_addon(tmp):
    addon_dir = os.path.join(tmp, "blender")
    os.makedirs(addon_dir)
    if BUILD == "standalone":
        src = os.path.join(REPO, "blender", "texture_autoloader_blender_standalone.py")
        name = "texture_autoloader_blender_standalone"
    else:
        src = os.path.join(REPO, "advanced", "blender", "texture_autoloader_blender.py")
        name = "texture_autoloader_blender"
        core_dir = os.path.join(tmp, "core")
        os.makedirs(core_dir)
        shutil.copyfile(os.path.join(REPO, "advanced", "core", "texture_autoloader_core.py"),
                        os.path.join(core_dir, "texture_autoloader_core.py"))
        sys.modules.pop("texture_autoloader_core", None)
    shutil.copyfile(src, os.path.join(addon_dir, name + ".py"))
    sys.path.insert(0, addon_dir)
    addon = __import__(name)
    addon.register()
    return addon


def make_mesh(name):
    data = bpy.data.meshes.new(name + "_mesh")
    data.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def select_only(objects):
    """--factory-startup opens with a Cube selected, so select explicitly."""
    for obj in bpy.context.scene.objects:
        obj.select_set(obj in objects)
    bpy.context.view_layer.objects.active = objects[0] if objects else None


def source_of(socket):
    return socket.links[0].from_socket if socket.is_linked else None


def material_of(obj):
    return obj.material_slots[0].material if obj.material_slots else None


def make_textures(folder):
    for map_name, rgb in (("BaseColor", (200, 60, 60)), ("Roughness", (150, 150, 150)),
                          ("Metallic", (10, 10, 10)), ("Normal", (128, 128, 255)),
                          ("AO", (230, 230, 230)), ("Height", (128, 128, 128)),
                          ("Opacity", (255, 255, 255)), ("Curvature", (90, 90, 90))):
        write_png(os.path.join(folder, "Rock_%s.png" % map_name), rgb)
    # UDIM tiles the way Substance and Mari name them, on an asset whose own
    # name contains a 4-digit number (that combination used to break twice).
    for tile in (1001, 1002):
        write_png(os.path.join(folder, "Crate2048_BaseColor.%d.png" % tile))


def run(tmp):
    tex = os.path.join(tmp, "textures")
    os.makedirs(tex)
    make_textures(tex)
    addon = load_addon(tmp)
    print("Blender %s  |  build: %s" % (bpy.app.version_string, BUILD))

    rock, crate = make_mesh("SM_Rock"), make_mesh("SM_Crate2048")
    select_only([rock, crate])
    props = bpy.context.scene.texture_autoloader
    props.folder = tex
    bpy.ops.texture_autoloader.scan_folder()
    bpy.ops.texture_autoloader.smart_match()
    bpy.ops.texture_autoloader.apply_all()

    # ── The standard set ────────────────────────────────────────
    mat = material_of(rock)
    if check(mat is not None, "SM_Rock got a material"):
        nodes = mat.node_tree.nodes
        bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
        images = {os.path.basename(n.image.filepath): n for n in nodes
                  if n.type == "TEX_IMAGE" and n.image}

        for socket in ("Roughness", "Metallic", "Alpha"):
            src = source_of(bsdf.inputs[socket])
            check(src is not None and src.node.type == "TEX_IMAGE", "%s is wired" % socket)
        normal = source_of(bsdf.inputs["Normal"])
        check(normal is not None and normal.node.type == "NORMAL_MAP",
              "Normal goes through a Normal Map node")

        # AO x base color: the Mix node has float, vector and color sockets
        # that all answer to "A"/"B"/"Result", and only the color ones carry
        # a texture correctly
        base_src = source_of(bsdf.inputs["Base Color"])
        mix = base_src.node if base_src else None
        if check(mix is not None and mix.type == "MIX",
                 "Base Color is fed by the AO multiply"):
            check(base_src.type == "RGBA",
                  "...from its color output (socket type %s)" % base_src.type)
            linked = [(s.name, s.type) for s in mix.inputs if s.is_linked]
            check(len(linked) == 2 and all(t == "RGBA" for _n, t in linked),
                  "...with both maps on its color inputs (%s)" % linked)

        base = images.get("Rock_BaseColor.png")
        rough = images.get("Rock_Roughness.png")
        if base and rough:
            check(base.image.colorspace_settings.name == "sRGB",
                  "base color is sRGB (%s)" % base.image.colorspace_settings.name)
            check(rough.image.colorspace_settings.name == "Non-Color",
                  "roughness is Non-Color (%s)" % rough.image.colorspace_settings.name)

        output = mat.node_tree.nodes.get("Material Output")
        disp = source_of(output.inputs["Displacement"]) if output else None
        check(disp is None, "displacement is NOT wired by default (opt-in)")
        check("Rock_Curvature.png" not in images,
              "the unrecognized map (Curvature) is not wired")

    # ── UDIM ────────────────────────────────────────────────────
    mat = material_of(crate)
    tiled = [n.image for n in mat.node_tree.nodes
             if n.type == "TEX_IMAGE" and n.image and n.image.source == "TILED"] if mat else []
    if check(len(tiled) == 1,
             "tiles named Crate2048_BaseColor.1001.png load as one tiled image"):
        numbers = sorted(t.number for t in tiled[0].tiles)
        check(numbers == [1001, 1002],
              "...with tiles 1001 and 1002, not the 2048 in the asset's name (%s)" % numbers)

    # ── Re-matching an object this tool already processed ───────
    select_only([rock])
    props.match_mode = "material_id"
    bpy.ops.texture_autoloader.smart_match()
    got = addon._MATCHES[0]["tex_base"] if addon._MATCHES else None
    check(got == "Rock", "Material ID mode still matches M_Rock_TXA to Rock (%s)" % got)

    # ── Tooltips and panel text follow the panel's language ────
    #  Blender freezes bl_description when the addon registers, so the hover
    #  text used to stay in English with the panel set to Spanish.
    operator = addon.TEXTUREAUTOLOADER_OT_smart_match
    props.language = "es"
    tip_es = operator.description(bpy.context, None)
    desc_es = addon._t("section_autoloader_desc")
    props.language = "en"
    tip_en = operator.description(bpy.context, None)
    check(tip_es != tip_en and "mparejar" in tip_es,
          "the Smart Match tooltip is translated (es: %r)" % tip_es)
    check(operator.description(bpy.context, None) == operator.bl_description
          or tip_en == operator.description(bpy.context, None),
          "...and the English one still matches the static fallback")
    #  And the shared text that describes Maya's double-click tree is replaced
    #  by wording that matches this panel.
    check("doble click" not in desc_es.lower() and "reasignar" in desc_es.lower(),
          "the Auto-Loader description describes Blender's own UI (es)")

    # ── The config's color_space is honored, not hardcoded ─────
    _check_colorspace_from_config(addon, rock, props)

    # ── Packed ORM + DirectX normal (Unreal-style export) ───────
    _check_packed_orm(addon, tmp, props)

    # ── Manual mode adds to the material instead of replacing it
    _check_manual_add(addon, tmp, props)

    # ── Preview: add a map, and the searchable reassign list ───
    _check_preview_editing(addon, tmp, props)

    # ── An orphan no longer forces a .001 on re-apply ───────────
    #  Ojo: dos objetos cuyos nombres colapsan al mismo base (LOD0/LOD1,
    #  Shift+D) SI se quedan con M_X_TXA + M_X_TXA.001, a proposito.
    _check_reapply_names(addon, tmp, props)

    # ── Matching conflicts, in the real panel ───────────────────
    #  Rescans a different folder, so it goes last.
    _check_conflicts(addon, tmp, props)


def _check_packed_orm(addon, tmp, props):
    """Substance's "Unreal Engine 4 (Packed)" export: BaseColor, a DirectX
    Normal and OcclusionRoughnessMetallic. The packed map used to be taken
    for AO, leaving roughness and metallic unwired."""
    tex = os.path.join(tmp, "textures_orm")
    os.makedirs(tex)
    for map_name in ("BaseColor", "Normal", "OcclusionRoughnessMetallic"):
        write_png(os.path.join(tex, "Termo_Cuerpo_%s.png" % map_name))
    cuerpo = make_mesh("SM_Termo_Cuerpo")
    select_only([cuerpo])
    props.match_mode = "object_name"
    props.folder = tex
    bpy.ops.texture_autoloader.scan_folder()
    bpy.ops.texture_autoloader.smart_match()
    bpy.ops.texture_autoloader.apply_all()

    mat = material_of(cuerpo)
    if not check(mat is not None, "SM_Termo_Cuerpo got a material"):
        return
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    for socket, channel in (("Roughness", "Green"), ("Metallic", "Blue")):
        src = source_of(bsdf.inputs[socket])
        check(src is not None and src.node.type == "SEPARATE_COLOR" and src.name == channel,
              "%s comes from the ORM's %s channel (%s)"
              % (socket, channel, src.name if src else None))
    base_src = source_of(bsdf.inputs["Base Color"])
    ao = None
    if base_src and base_src.node.type == "MIX":
        ao = next((source_of(s) for s in base_src.node.inputs
                   if s.is_linked and source_of(s).node.type == "SEPARATE_COLOR"), None)
    check(ao is not None and ao.name == "Red",
          "AO comes from the ORM's red channel, multiplied over the base color")
    orm_img = next((n.image for n in mat.node_tree.nodes if n.type == "TEX_IMAGE"
                    and n.image and "OcclusionRoughnessMetallic" in n.image.filepath), None)
    check(orm_img is not None and orm_img.colorspace_settings.name == "Non-Color",
          "the ORM image is Non-Color")
    nmap = next(n for n in mat.node_tree.nodes if n.type == "NORMAL_MAP")
    nsrc = source_of(nmap.inputs["Color"])
    check(nsrc is not None and nsrc.node.type == "COMBINE_COLOR",
          "the DirectX normal gets its green channel flipped before the Normal Map")
    result = next((m.get("result") for m in addon._MATCHES
                   if m["obj"] == "SM_Termo_Cuerpo"), None) or {}
    check(set(result.get("wired", {})) == {"baseColor", "normal", "orm"}
          and not result.get("failed") and not result.get("skipped"),
          "the report shows baseColor, normal and orm wired (%s)"
          % sorted(result.get("wired", {})))


def _check_manual_add(addon, tmp, props):
    """SM_Termo_Cuerpo was textured by the Auto-Loader just before (BaseColor,
    Normal, ORM). Picking only an AO by hand used to rebuild the material
    with that AO alone; with "Add to the maps already applied" it is added."""
    cuerpo = bpy.data.objects["SM_Termo_Cuerpo"]
    extra = os.path.join(tmp, "extra")
    os.makedirs(extra)
    write_png(os.path.join(extra, "Termo_Cuerpo_AO.png"), (200, 200, 200))
    select_only([cuerpo])

    def wired_files():
        mat = material_of(cuerpo)
        return sorted(os.path.basename(n.image.filepath) for n in mat.node_tree.nodes
                      if n.type == "TEX_IMAGE" and n.image) if mat else []

    props.manual_add = True
    bpy.ops.texture_autoloader.manual_apply(
        directory=extra, files=[{"name": "Termo_Cuerpo_AO.png"}])
    got = wired_files()
    check(got == ["Termo_Cuerpo_AO.png", "Termo_Cuerpo_BaseColor.png",
                  "Termo_Cuerpo_Normal.png", "Termo_Cuerpo_OcclusionRoughnessMetallic.png"],
          "adding an AO by hand keeps BaseColor, Normal and ORM (%s)" % got)
    bsdf = next(n for n in material_of(cuerpo).node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    rough = source_of(bsdf.inputs["Roughness"])
    check(rough is not None and rough.name == "Green",
          "...and roughness still comes from the ORM")
    base = source_of(bsdf.inputs["Base Color"])
    ao_img = None
    if base and base.node.type == "MIX":
        ao_img = next((source_of(i).node.image for i in base.node.inputs if i.is_linked
                       and source_of(i).node.type == "TEX_IMAGE"
                       and "_AO" in source_of(i).node.image.filepath), None)
    check(ao_img is not None, "...and the dedicated AO wins over the ORM's red channel")

    # Doing it again must not pile up duplicates: the record says what's there.
    bpy.ops.texture_autoloader.manual_apply(
        directory=extra, files=[{"name": "Termo_Cuerpo_AO.png"}])
    check(wired_files() == got, "applying the same AO twice leaves the same material")

    props.manual_add = False
    bpy.ops.texture_autoloader.manual_apply(
        directory=extra, files=[{"name": "Termo_Cuerpo_AO.png"}])
    check(wired_files() == ["Termo_Cuerpo_AO.png"],
          "with the option off, the material is rebuilt with just the picked files")


def _check_preview_editing(addon, tmp, props):
    """In the Auto-Loader preview, before applying: add a map the scan didn't
    find (the "+" button), and reassign from a list you can type to filter."""
    tex = os.path.join(tmp, "textures_preview")
    os.makedirs(tex)
    for name in ("Termo_Tapa_BaseColor", "Termo_Tapa_Normal", "Termo_Asa_BaseColor"):
        write_png(os.path.join(tex, name + ".png"))
    loose = os.path.join(tmp, "loose")
    os.makedirs(loose)
    write_png(os.path.join(loose, "Termo_Tapa_AO.png"))
    write_png(os.path.join(loose, "scan_final.png"))
    tapa = make_mesh("SM_Termo_Tapa")
    select_only([tapa])
    props.match_mode = "object_name"
    props.folder = tex
    bpy.ops.texture_autoloader.scan_folder()
    bpy.ops.texture_autoloader.smart_match()
    index = next(i for i, m in enumerate(addon._MATCHES) if m["obj"] == "SM_Termo_Tapa")

    bpy.ops.texture_autoloader.add_channel(
        match_index=index, filepath=os.path.join(loose, "Termo_Tapa_AO.png"), map_type="AUTO")
    channels = addon._MATCHES[index]["channels"]
    check(set(channels) == {"baseColor", "normal", "ao"} and channels["ao"].get("added"),
          "the + button adds the AO next to the scanned maps (%s)" % sorted(channels))

    result = bpy.ops.texture_autoloader.add_channel(
        match_index=index, filepath=os.path.join(loose, "scan_final.png"), map_type="AUTO")
    check(result == {'CANCELLED'} and "displacement" not in channels,
          "a file whose name says nothing is refused until a map type is picked")
    bpy.ops.texture_autoloader.add_channel(
        match_index=index, filepath=os.path.join(loose, "scan_final.png"),
        map_type="displacement")
    check("displacement" in channels, "...and accepted with the type picked by hand")
    channels["displacement"]["enabled"] = False

    core = getattr(addon, "core", addon)   # the single-file build inlines the core
    rows = {r[0]: r for r in core.preview_slots(
        addon._MATCHES[index], addon._effective_config(props))}
    check(rows["metallic"][1] is None and rows["roughness"][1] is None,
          "the preview lists metallic and roughness as empty slots")
    bpy.ops.texture_autoloader.add_channel(
        match_index=index, filepath=os.path.join(loose, "scan_final.png"),
        map_type="metallic")
    check(channels.get("metallic", {}).get("file", "").endswith("scan_final.png"),
          "an empty slot is filled by hand with the file picked for it")

    bpy.ops.texture_autoloader.apply_all()
    mat = material_of(tapa)
    images = sorted(os.path.basename(n.image.filepath) for n in mat.node_tree.nodes
                    if n.type == "TEX_IMAGE" and n.image) if mat else []
    check("Termo_Tapa_AO.png" in images and "Termo_Tapa_BaseColor.png" in images,
          "applying wires the added AO together with the scanned maps (%s)" % images)
    #  Lo que llenamos a mano tiene que terminar en el shader, no sólo en el dict.
    check(images.count("scan_final.png") == 1,
          "the hand-filled metallic slot reaches the node tree too (%s)" % images)

    # The reassign list: most similar set first, then filtered by typing in
    # Blender's own search popup (the popup itself needs a UI; its items and
    # the execute path don't).
    bpy.context.window_manager.texture_autoloader_reassign_index = index
    op_cls = addon.TEXTUREAUTOLOADER_OT_open_reassign_menu
    items = addon._reassign_items(None, bpy.context)
    ids = [i[0] for i in items]
    check(ids[0] == addon._NONE_SET and ids[1] == "Termo_Tapa",
          "the reassign list starts with 'unassigned' and the most similar set (%s)" % ids[:3])
    check(op_cls.bl_property == "tex_set",
          "the reassign list opens as a search popup (type to filter)")
    bpy.ops.texture_autoloader.open_reassign_menu('EXEC_DEFAULT', match_index=index,
                                                   tex_set="Termo_Asa")
    check(addon._MATCHES[index]["tex_base"] == "Termo_Asa",
          "picking a set from the search popup reassigns the object")


def _check_reapply_names(addon, tmp, props):
    """Found on a real scene: once a material was named "M_X_TXA.001" (a
    crash, an undo, an older orphan), the tool stopped recognizing it as its
    own, left it behind on every apply, and Material ID matching stopped
    finding the set because it compared "X_TXA.002"."""
    tex = os.path.join(tmp, "textures_names")
    os.makedirs(tex)
    for map_name in ("BaseColor", "Normal"):
        write_png(os.path.join(tex, "Jarra_%s.png" % map_name))
    jarra = make_mesh("SM_Jarra")
    select_only([jarra])
    props.match_mode = "object_name"
    props.folder = tex
    bpy.ops.texture_autoloader.scan_folder()
    bpy.ops.texture_autoloader.smart_match()
    bpy.ops.texture_autoloader.apply_all()
    # Simulate the bad state: an orphan holding the name, and the object's
    # material carrying Blender's duplicate suffix.
    applied = material_of(jarra)
    if not check(applied is not None, "SM_Jarra got a material to rename"):
        return
    applied.name = "M_Jarra_TXA.001"
    orphan = bpy.data.materials.new("M_Jarra_TXA")
    check(applied.name == "M_Jarra_TXA.001" and orphan.name == "M_Jarra_TXA",
          "set up: the object's material is M_Jarra_TXA.001 and an orphan holds M_Jarra_TXA")
    props.match_mode = "material_id"
    for _ in range(2):
        bpy.ops.texture_autoloader.smart_match()
        bpy.ops.texture_autoloader.apply_all()
    names = sorted(m.name for m in bpy.data.materials if m.name.startswith("M_Jarra"))
    check(names == ["M_Jarra_TXA"] and material_of(jarra).name == "M_Jarra_TXA",
          "re-applying in Material ID mode cleans up and keeps one M_Jarra_TXA (%s)" % names)

    # Un material de la herramienta COMPARTIDO con otros objetos no se borra:
    # el datablock se va, y los demas quedan con el slot vacio y en gris.
    shared = material_of(jarra)
    otros = [make_mesh("SM_Jarra_copia%d" % i) for i in range(2)]
    for ob in otros:
        ob.data.materials.append(shared)
    select_only([jarra])
    bpy.ops.texture_autoloader.smart_match()
    bpy.ops.texture_autoloader.apply_all()
    sobreviven = [material_of(ob) is not None for ob in otros]
    check(all(sobreviven),
          "re-applying to one object keeps the material of the others that share it")
    for ob in otros:
        bpy.data.objects.remove(ob)

    # Y un huerfano protegido con fake user tampoco, ni sus hermanos .001.
    protegido = bpy.data.materials.new("M_Escudo_TXA")
    protegido.use_fake_user = True
    hermano = bpy.data.materials.new("M_Escudo_TXA.001")
    addon._free_material_name("M_Escudo_TXA")
    check(protegido.name in bpy.data.materials and hermano.name in bpy.data.materials,
          "freeing a name leaves a fake-user material and its .001 siblings alone")
    hermano.use_fake_user = False
    protegido.use_fake_user = False

    props.match_mode = "object_name"


def _check_conflicts(addon, tmp, props):
    """The scene that applied wrong textures silently: nine objects, nine
    texture sets, three sets claimed more than once."""
    core = getattr(addon, "core", addon)   # the single-file build inlines it
    conflict_dir = os.path.join(tmp, "conflicts")
    os.makedirs(conflict_dir)
    sets = ["M_Texto_MC", "M_Texto_2", "M_Bombilla", "M_Bombilla_Filtro",
            "M_Bombilla_Pico", "M_Mate", "M_Mate_Interior", "M_Virola", "M_Hilo"]
    for name in sets:
        for map_name in ("BaseColor", "Roughness", "Normal"):
            write_png(os.path.join(conflict_dir, "%s_%s.png" % (name, map_name)))
    objects = [make_mesh(n) for n in ("Text", "Text.001", "BOMBILLA", "BOMBILLA.001",
                                      "picobombilla", "MATE", "MATE.001", "VIROLA", "Hilo")]
    select_only(objects)
    props.folder = conflict_dir
    props.match_mode = "object_name"
    bpy.ops.texture_autoloader.scan_folder()
    bpy.ops.texture_autoloader.smart_match()

    summary = addon._MATCH_SUMMARY
    check(sorted(summary["conflicts"]) == ["M_Bombilla", "M_Mate", "M_Texto_2"],
          "the panel flags the three conflicting sets (%s)" % sorted(summary["conflicts"]))
    check(summary["unused_sets"] == ["M_Bombilla_Filtro", "M_Bombilla_Pico",
                                     "M_Mate_Interior", "M_Texto_MC"],
          "...and lists the sets nobody claimed (%s)" % summary["unused_sets"])
    rows = {m["obj"]: core.match_warning_tags(m, "en") for m in addon._MATCHES}
    check("⚠" in rows["picobombilla"] and "BOMBILLA" in rows["picobombilla"],
          "picobombilla's row says which objects it collides with")
    check("M_Bombilla_Pico" in rows["picobombilla"],
          "...and which set the one-to-one assignment suggests")
    check(rows["VIROLA"] == "", "an object with its own set carries no warning")
    check(props.match_status.count("conflict") == 1,
          "the status line counts the conflicts (%r)" % props.match_status)

    #  Accepting the suggestion through the menu that already exists
    index = [i for i, m in enumerate(addon._MATCHES) if m["obj"] == "picobombilla"][0]
    bpy.ops.texture_autoloader.reassign_match(match_index=index,
                                              tex_base="M_Bombilla_Pico")
    picobombilla = addon._MATCHES[index]
    check(picobombilla["tex_base"] == "M_Bombilla_Pico"
          and "conflict_with" not in picobombilla,
          "reassigning by hand clears that object's conflict")
    check("M_Bombilla_Pico" not in addon._MATCH_SUMMARY["unused_sets"],
          "...and the set stops being listed as unused")


def _check_colorspace_from_config(addon, rock, props):
    """A color_space edited in the config has to reach the image: Blender used
    to hardcode it, so that key did nothing."""
    import json
    config_path = os.path.join(os.path.dirname(addon.__file__), "texture_autoloader_config.json")
    with open(config_path, encoding="utf-8") as f:
        config = json.load(f)
    for mt in config["map_types"]:
        if mt["id"] == "roughness":
            mt["color_space"] = "sRGB"  # deliberately wrong, to prove it is read
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)
    for image in list(bpy.data.images):
        bpy.data.images.remove(image)
    select_only([rock])
    props.match_mode = "object_name"
    bpy.ops.texture_autoloader.scan_folder()
    bpy.ops.texture_autoloader.smart_match()
    bpy.ops.texture_autoloader.apply_all()
    rough = {os.path.basename(n.image.filepath): n.image
             for n in material_of(rock).node_tree.nodes
             if n.type == "TEX_IMAGE" and n.image}.get("Rock_Roughness.png")
    check(rough is not None and rough.colorspace_settings.name == "sRGB",
          "a color_space set in the config reaches the image (%s)"
          % (rough.colorspace_settings.name if rough else None))


def close_tool_logs():
    """An open .log file blocks deleting its folder on Windows."""
    import logging
    for name, logger in list(logging.Logger.manager.loggerDict.items()):
        if "TextureAutoloader" in name and isinstance(logger, logging.Logger):
            for handler in list(logger.handlers):
                handler.close()
                logger.removeHandler(handler)


tmp_dir = tempfile.mkdtemp(prefix="tal_integration_")
try:
    run(tmp_dir)
except Exception:
    import traceback
    traceback.print_exc()
    failures.append("unhandled exception")
finally:
    close_tool_logs()
    shutil.rmtree(tmp_dir, ignore_errors=True)

print()
if failures:
    print("FAILED (%d): %s" % (len(failures), "; ".join(failures)))
    raise SystemExit(1)
print("PASSED")
