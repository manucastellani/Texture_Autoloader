"""
Integration test for the Maya build, run inside a real Maya (mayapy), headless.

    "C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" tests/integration_maya.py
    "C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" tests/integration_maya.py --build modular

The unit suites under advanced/ replace maya.cmds with a stub, which is right
for the matching logic but cannot tell whether the shading network really gets
built: every bug this file checks for shipped while those suites were green.
So this one builds the network in a real Maya scene, with Arnold loaded, and
inspects the actual connections and attributes.

`--build standalone` (the default) tests maya/texture_autoloader_maya_standalone.py,
the file the README tells people to paste into the Script Editor;
`--build modular` tests advanced/maya/texture_autoloader_maya.py.

Everything happens in a temp folder: the module is loaded from a copy there, so
the config / state / log it writes next to itself never touch the repo or your
Maya preferences. Exits non-zero if any check fails.
"""
import argparse
import os
import shutil
import struct
import sys
import tempfile
import traceback
import zlib

_HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(_HERE)

failures = []


def check(condition, message):
    line = ("  ok    " if condition else "  FAIL  ") + message
    try:
        print(line)
    except UnicodeEncodeError:
        # mayapy's console is cp1252: the ⚠ and → of a preview row would
        # turn a passing check into a crash on the way out.
        encoding = getattr(sys.stdout, "encoding", None) or "ascii"
        print(line.encode(encoding, "backslashreplace").decode(encoding))
    sys.stdout.flush()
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


def load_module(tmp, build):
    maya_dir = os.path.join(tmp, "maya")
    os.makedirs(maya_dir)
    if build == "standalone":
        src = os.path.join(REPO, "maya", "texture_autoloader_maya_standalone.py")
        name = "texture_autoloader_maya_standalone"
    else:
        src = os.path.join(REPO, "advanced", "maya", "texture_autoloader_maya.py")
        name = "texture_autoloader_maya"
        core_dir = os.path.join(tmp, "core")
        os.makedirs(core_dir)
        shutil.copyfile(os.path.join(REPO, "advanced", "core", "texture_autoloader_core.py"),
                        os.path.join(core_dir, "texture_autoloader_core.py"))
        sys.modules.pop("texture_autoloader_core", None)
    shutil.copyfile(src, os.path.join(maya_dir, name + ".py"))
    sys.path.insert(0, maya_dir)
    return __import__(name)


def source_node(cmds, plug):
    sources = cmds.listConnections(plug, source=True, destination=False) or []
    return sources[0] if sources else None


def make_textures(folder):
    for map_name in ("BaseColor", "Roughness", "Metallic", "Normal", "AO", "Height",
                     "Curvature"):
        write_png(os.path.join(folder, "Rock_%s.png" % map_name))
    # UDIM tiles the way Substance and Mari name them, on an asset whose own
    # name contains a 4-digit number (that combination used to break twice).
    for tile in (1001, 1002):
        write_png(os.path.join(folder, "Crate2048_BaseColor.%d.png" % tile))
    write_png(os.path.join(folder, "Cliff_BaseColor.png"))
    write_png(os.path.join(folder, "Cliff_Height.png"))


def apply_to(ta, objects, folder, config):
    """Scan + match + apply. Both builds expose the same entry points now
    that the single-file one is generated from the modular sources."""
    tex_map = ta.scan_folder(folder, config)
    matches = ta.match_objects_to_textures(objects, tex_map, config)
    ta.apply_auto_textures(matches, config)
    return matches


def run(build, tmp):
    import maya.cmds as cmds
    cmds.loadPlugin("mtoa", quiet=True)
    tex = os.path.join(tmp, "textures")
    os.makedirs(tex)
    make_textures(tex)

    ta = load_module(tmp, build)
    print("Maya %s  |  build: %s  |  mtoa loaded: %s"
          % (cmds.about(version=True), build,
             cmds.pluginInfo("mtoa", query=True, loaded=True)))
    print("  config/state/log go to: %s" % ta._app_dir())

    config = ta._load_config()

    rock = cmds.polyCube(name="SM_Rock")[0]
    crate = cmds.polyCube(name="SM_Crate2048")[0]
    apply_to(ta, [rock, crate], tex, config)

    # ── The standard set ────────────────────────────────────────
    shader = ta._find_autoloader_shader(rock)
    if check(shader is not None and cmds.nodeType(shader) == "aiStandardSurface",
             "SM_Rock got an aiStandardSurface (%s)" % shader):
        for attr, node_type in (("specularRoughness", "file"), ("metalness", "file"),
                                ("normalCamera", "bump2d")):
            src = source_node(cmds, "%s.%s" % (shader, attr))
            check(src is not None and cmds.nodeType(src) == node_type,
                  "%s is fed by a %s (%s)" % (attr, node_type, src))
        # scalar inputs must read the luminance: a Substance export has no
        # alpha channel, so outAlpha alone is a constant 1.0
        rough = source_node(cmds, "%s.specularRoughness" % shader)
        check(rough is not None and cmds.getAttr("%s.alphaIsLuminance" % rough) is True,
              "...roughness reads the luminance (alphaIsLuminance)")
        mult = source_node(cmds, "%s.baseColor" % shader)
        check(mult is not None and cmds.nodeType(mult) == "multiplyDivide",
              "baseColor comes from the AO multiply (%s)" % mult)
        wired = [os.path.basename(cmds.getAttr("%s.fileTextureName" % n))
                 for n in (cmds.listHistory(shader) or []) if cmds.nodeType(n) == "file"]
        check("Rock_Curvature.png" not in wired,
              "the unrecognized map (Curvature) is not wired")

    # ── UDIM ────────────────────────────────────────────────────
    shader = ta._find_autoloader_shader(crate)
    fn = source_node(cmds, "%s.baseColor" % shader) if shader else None
    pattern = os.path.basename(cmds.getAttr("%s.computedFileTextureNamePattern" % fn) or "") \
        if fn else ""
    tiling = cmds.getAttr("%s.uvTilingMode" % fn) if fn else -1
    check(fn is not None and tiling == 3 and "<UDIM>" in pattern,
          "tiles named Crate2048_BaseColor.1001.png become one <UDIM> node "
          "(uvTilingMode=%s, %s)" % (tiling, pattern))

    # ── Displacement, opted in ──────────────────────────────────
    cliff = cmds.polyCube(name="SM_Cliff")[0]
    disp_config = dict(config, enable_displacement_wiring=True)
    apply_to(ta, [cliff], tex, disp_config)
    shader = ta._find_autoloader_shader(cliff)
    sg = (cmds.listConnections("%s.outColor" % shader, type="shadingEngine") or [None])[0] \
        if shader else None
    disp = source_node(cmds, "%s.displacementShader" % sg) if sg else None
    if check(disp is not None and cmds.nodeType(disp) == "displacementShader",
             "enable_displacement_wiring feeds a displacementShader to the SG (%s)" % disp):
        height = source_node(cmds, "%s.displacement" % disp)
        check(height is not None and cmds.getAttr("%s.alphaIsLuminance" % height) is True,
              "...reading the height map's luminance, not a constant 1.0")

    # ── A map type the tool cannot wire ─────────────────────────
    gem = cmds.polyCube(name="SM_Gem")[0]
    write_png(os.path.join(tex, "Gem_BaseColor.png"))
    write_png(os.path.join(tex, "Gem_Specular.png"))
    custom = dict(config)
    custom["map_types"] = list(config["map_types"]) + [
        {"id": "specular", "match": ["_specular"], "color_space": "Raw", "raw": True}]
    custom["suffix_strip_list"] = list(config["suffix_strip_list"]) + ["specular"]
    before = set(cmds.ls(type="file") or [])
    apply_to(ta, [gem], tex, custom)
    new_files = [n for n in (cmds.ls(type="file") or []) if n not in before]
    dangling = [n for n in new_files
                if not (cmds.listConnections(n + ".outColor", destination=True,
                                             source=False) or [])
                and not (cmds.listConnections(n + ".outAlpha", destination=True,
                                              source=False) or [])]
    check(not dangling,
          "a map type with no wiring rule leaves no unconnected node (%s)" % (dangling or "none"))

    # ── Packed ORM + DirectX normal, manual add-to-existing ────
    check_packed_orm(ta, tmp, config)
    check_manual_add(ta, tmp, config)

    # ── The dialog ──────────────────────────────────────────────
    dialog = ta.TextureAutoloaderDialog
    check(dialog.MINIMUM_HEIGHT <= 1032,
          "the dialog's minimum height fits a 1080p screen (%s)" % dialog.MINIMUM_HEIGHT)
    try:
        dlg = dialog()
        built = dlg.windowTitle() != ""
        check(built, "the Qt dialog builds")
        check_conflicts_in_tree(ta, dlg, tmp, config)
        check_new_widgets(ta, dlg)
        dlg.close()
    except Exception as e:
        import traceback
        traceback.print_exc()
        check(False, "the Qt dialog builds: %s" % e)


def check_conflicts_in_tree(ta, dlg, tmp, config):
    """The scene that applied wrong textures silently, in the real tree.

    Maya's duplicates are "Text1", not Blender's "Text.001" (a dot is not a
    legal node name), so this is the same case with the other suffix."""
    conflict_dir = os.path.join(tmp, "conflicts")
    os.makedirs(conflict_dir)
    for name in ("M_Texto_MC", "M_Texto_2", "M_Bombilla", "M_Bombilla_Filtro",
                 "M_Bombilla_Pico", "M_Mate", "M_Mate_Interior", "M_Virola", "M_Hilo"):
        for map_name in ("BaseColor", "Roughness", "Normal"):
            write_png(os.path.join(conflict_dir, "%s_%s.png" % (name, map_name)))
    import maya.cmds as cmds
    objects = [cmds.polyCube(name=n)[0] for n in
               ("Text", "Text1", "BOMBILLA", "BOMBILLA1", "picobombilla",
                "MATE", "MATE1", "VIROLA", "Hilo")]

    dlg.tex_map = ta.scan_folder(conflict_dir, config)
    dlg.matches = ta.match_objects_to_textures(objects, dlg.tex_map, config)
    dlg._populate_tree()

    summary = dlg.match_summary
    check(sorted(summary["conflicts"]) == ["M_Bombilla", "M_Mate", "M_Texto_2"],
          "the tree flags the three conflicting sets (%s)" % sorted(summary["conflicts"]))
    check(summary["unused_sets"] == ["M_Bombilla_Filtro", "M_Bombilla_Pico",
                                     "M_Mate_Interior", "M_Texto_MC"],
          "...and lists the sets nobody claimed (%s)" % summary["unused_sets"])

    rows = {}
    for i in range(dlg.tree_matches.topLevelItemCount()):
        item = dlg.tree_matches.topLevelItem(i)
        rows[dlg.matches[i]["obj"]] = (item.text(0), item.foreground(0).color().name())
    text, color = rows["picobombilla"]
    check("⚠" in text and "BOMBILLA" in text.split("⚠")[1],
          "picobombilla's row says which objects it collides with (%r)" % text)
    check("M_Bombilla_Pico" in text,
          "...and which set the one-to-one assignment suggests")
    check(color.lower() == "#e8a33d",
          "a conflicting row is painted amber, whatever its score (%s)" % color)
    check("⚠" not in rows["VIROLA"][0],
          "an object with its own set carries no warning")
    status = dlg.lbl_match_status.text()
    check("3 conflict" in status and "4 set" in status,
          "the status line counts the conflicts (%r)" % status)

    #  And the reassignment that already exists resolves it
    index = [i for i, m in enumerate(dlg.matches) if m["obj"] == "picobombilla"][0]
    getattr(ta, "core", ta).reassign_match(dlg.matches, index, "M_Bombilla_Pico", dlg.tex_map, config)
    dlg._populate_tree()
    picobombilla = dlg.matches[index]
    check(picobombilla["tex_base"] == "M_Bombilla_Pico"
          and "conflict_with" not in picobombilla,
          "reassigning by hand clears that object's conflict")
    check("M_Bombilla_Pico" not in dlg.match_summary["unused_sets"],
          "...and the set stops being listed as unused")


def check_packed_orm(ta, tmp, config):
    """Substance's "Unreal Engine 4 (Packed)" export: the ORM used to be taken
    for AO, so roughness and metalness stayed unwired."""
    import maya.cmds as cmds
    tex = os.path.join(tmp, "textures_orm")
    os.makedirs(tex)
    for map_name in ("BaseColor", "Normal", "OcclusionRoughnessMetallic"):
        write_png(os.path.join(tex, "Termo_Cuerpo_%s.png" % map_name))
    cuerpo = cmds.polyCube(name="SM_Termo_Cuerpo")[0]
    apply_to(ta, [cuerpo], tex, config)
    shader = ta._find_autoloader_shader(cuerpo)
    if not check(shader is not None, "SM_Termo_Cuerpo got a shader (%s)" % shader):
        return
    for attr, channel in (("specularRoughness", "outColorG"), ("metalness", "outColorB")):
        plugs = cmds.listConnections("%s.%s" % (shader, attr), source=True,
                                     destination=False, plugs=True) or []
        check(len(plugs) == 1 and plugs[0].endswith("." + channel)
              and cmds.nodeType(plugs[0].split(".")[0]) == "file",
              "%s comes from the ORM file's %s (%s)" % (attr, channel, plugs))
    mult = source_node(cmds, "%s.baseColor" % shader)
    ao_plugs = (cmds.listConnections("%s.input2X" % mult, source=True, destination=False,
                                     plugs=True) or []) if mult else []
    check(ao_plugs and ao_plugs[0].endswith(".outColorR"),
          "AO comes from the ORM's red channel into the multiply (%s)" % ao_plugs)
    bump = source_node(cmds, "%s.normalCamera" % shader)
    flip = cmds.getAttr("%s.aiFlipG" % bump) if bump and cmds.attributeQuery(
        "aiFlipG", node=bump, exists=True) else None
    check(flip in (True, 1), "the DirectX normal's green is flipped on the bump2d (aiFlipG=%s)"
          % flip)
    core = getattr(ta, "core", ta)   # the single-file build inlines the core
    record = core.decode_channel_record(
        cmds.getAttr("%s.%s" % (shader, core.CHANNEL_RECORD_KEY)))
    check(set(record) == {"baseColor", "normal", "orm"},
          "the shader records which file went to each channel (%s)" % sorted(record))


def check_manual_add(ta, tmp, config):
    """Manual mode with "Add to the maps already applied": an AO picked by
    hand joins what SM_Termo_Cuerpo already had instead of replacing it."""
    import maya.cmds as cmds
    extra = os.path.join(tmp, "extra")
    os.makedirs(extra)
    ao = os.path.join(extra, "Termo_Cuerpo_AO.png")
    write_png(ao)
    cmds.select("SM_Termo_Cuerpo", replace=True)
    real_dialog = cmds.fileDialog2
    cmds.fileDialog2 = lambda **kw: [ao]
    ta.cmds.fileDialog2 = cmds.fileDialog2
    try:
        report = ta.load_textures_and_apply(config, "en", add_to_existing=True)
    finally:
        cmds.fileDialog2 = real_dialog
        ta.cmds.fileDialog2 = real_dialog
    shader = ta._find_autoloader_shader("SM_Termo_Cuerpo")
    files = sorted(os.path.basename(cmds.getAttr("%s.fileTextureName" % n))
                   for n in (cmds.listHistory(shader) or []) if cmds.nodeType(n) == "file")
    check(files == ["Termo_Cuerpo_AO.png", "Termo_Cuerpo_BaseColor.png",
                    "Termo_Cuerpo_Normal.png", "Termo_Cuerpo_OcclusionRoughnessMetallic.png"],
          "adding an AO by hand keeps BaseColor, Normal and ORM (%s)" % files)
    check("Kept from the previous material" in (report or ""),
          "...and the report says what was kept")


def check_new_widgets(ta, dlg):
    """The add-map button, the manual checkbox and the filterable reassign list."""
    check(dlg.btn_add_map.text().strip().endswith("ADD MAP") or "MAPA" in dlg.btn_add_map.text(),
          "the preview has the add-map button (%r)" % dlg.btn_add_map.text())
    check(dlg.chk_manual_add.isChecked(), "'Add to the maps already applied' is on by default")
    # Empty slots in the real tree: a set with only BaseColor + Normal.
    core = getattr(ta, "core", ta)   # the single-file build inlines the core
    dlg.matches = [core.build_entry_from_files(
        "SM_Slot", "Slot", ["/t/Slot_BaseColor.png", "/t/Slot_Normal.png"], dlg._cfg())]
    dlg._populate_tree()
    top = dlg.tree_matches.topLevelItem(0)
    rows = [top.child(i).text(0).split()[0] for i in range(top.childCount())]
    check(rows == ["baseColor", "normal", "roughness", "metallic", "ao"],
          "the tree shows the empty slots too (%s)" % rows)
    empty = top.child(3)
    check(not (empty.flags() & ta.QtCore.Qt.ItemIsUserCheckable),
          "an empty slot has no checkbox")

    #  Un canal destildado que igual sale del ORM: el apply lo cablea desde
    #  ahi, asi que la fila tiene que decirlo y no mostrar solo el archivo.
    dlg.matches = [core.build_entry_from_files(
        "SM_Orm", "Orm", ["/t/Orm_BaseColor.png", "/t/Orm_Roughness.png",
                          "/t/Orm_OcclusionRoughnessMetallic.png"], dlg._cfg())]
    dlg.matches[0]["channels"]["roughness"]["enabled"] = False
    dlg._populate_tree()
    top = dlg.tree_matches.topLevelItem(0)
    rough = [top.child(i).text(0) for i in range(top.childCount())
             if top.child(i).text(0).split()[0] == "roughness"]
    check(bool(rough) and "ORM" in rough[0].upper() and "G" in rough[0],
          "a disabled channel says the ORM feeds it (%r)" % (rough[0] if rough else None))
    names = ["MAT_TermoMS_Cuerpo", "MAT_TermoMS_PicoTapa", "M_Mate"]
    pick = ta.FilterPickDialog(dlg, "t", "l", names, pinned="-", placeholder="filter")
    pick.edit_filter.setText("pico tapa")
    check(pick.choice() == "MAT_TermoMS_PicoTapa",
          "typing in the reassign list filters it (%s)" % pick.choice())
    pick.edit_filter.setText("zzz")
    check(pick.choice() is None, "...and with no results Enter picks nothing")
    pick.close()


def close_tool_logs():
    """An open .log file blocks deleting its folder on Windows."""
    import logging
    for name, logger in list(logging.Logger.manager.loggerDict.items()):
        if "TextureAutoloader" in name and isinstance(logger, logging.Logger):
            for handler in list(logger.handlers):
                handler.close()
                logger.removeHandler(handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", choices=("standalone", "modular"), default="standalone")
    args = parser.parse_args()

    # A GUI QApplication has to exist BEFORE maya.standalone starts, or Maya
    # creates a plain QCoreApplication and building any widget aborts the
    # process. Kept in a module-level name so Python can't free it early.
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    global _app
    try:
        from PySide6 import QtWidgets
    except ImportError:
        from PySide2 import QtWidgets
    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    import maya.standalone
    maya.standalone.initialize(name="python")

    tmp = tempfile.mkdtemp(prefix="tal_integration_")
    code = 0
    try:
        run(args.build, tmp)
    except Exception:
        traceback.print_exc()
        failures.append("unhandled exception")
    finally:
        close_tool_logs()
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if failures:
        print("FAILED (%d): %s" % (len(failures), "; ".join(failures)))
        code = 1
    else:
        print("PASSED")
    sys.stdout.flush()
    # Leave without Maya's shutdown: with a live QApplication it can crash
    # while unloading Arnold/Qt, after the result is already printed, and it
    # leaves a recovery .ma behind. On Windows os._exit still runs the DLL
    # unload path, so terminate the process outright.
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), code)
    os._exit(code)


_app = None
main()
