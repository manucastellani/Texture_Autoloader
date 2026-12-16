"""
Preview slots: an object with a texture set always shows baseColor, normal,
roughness, metallic and ao — empty ones included, so they can be filled by
hand — plus whatever else its set has.
"""


def _entry(core, files, base="Termo_Cuerpo"):
    return core.build_entry_from_files("SM_" + base, base, files, core.DEFAULT_CONFIG)


def test_missing_core_maps_show_as_empty_slots(core_module):
    m = _entry(core_module, ["/t/Termo_Cuerpo_BaseColor.png", "/t/Termo_Cuerpo_Normal.png"])
    rows = core_module.preview_slots(m, core_module.DEFAULT_CONFIG)
    assert [r[0] for r in rows] == ["baseColor", "normal", "roughness", "metallic", "ao"]
    assert [r[1] is None for r in rows] == [False, False, True, True, True]
    assert all(r[2] is None for r in rows)


def test_slots_an_orm_covers_say_where_they_come_from(core_module):
    m = _entry(core_module, ["/t/Termo_Cuerpo_BaseColor.png", "/t/Termo_Cuerpo_Normal.png",
                             "/t/Termo_Cuerpo_OcclusionRoughnessMetallic.png"])
    rows = {r[0]: r for r in core_module.preview_slots(m, core_module.DEFAULT_CONFIG)}
    assert rows["roughness"][1] is None and rows["roughness"][2] == ("orm", "G")
    assert rows["metallic"][2] == ("orm", "B")
    assert rows["ao"][2] == ("orm", "R")
    assert list(rows)[-1] == "orm"        # the extra map goes after the fixed slots


def test_a_disabled_orm_doesnt_claim_the_slots(core_module):
    m = _entry(core_module, ["/t/Termo_Cuerpo_ORM.png"])
    m["channels"]["orm"]["enabled"] = False
    rows = {r[0]: r for r in core_module.preview_slots(m, core_module.DEFAULT_CONFIG)}
    assert rows["metallic"][2] is None


def test_extra_maps_are_listed_after_the_slots(core_module):
    m = _entry(core_module, ["/t/Termo_Cuerpo_BaseColor.png", "/t/Termo_Cuerpo_Emissive.png"])
    ids = [r[0] for r in core_module.preview_slots(m, core_module.DEFAULT_CONFIG)]
    assert ids == ["baseColor", "normal", "roughness", "metallic", "ao", "emission"]


def test_an_object_without_a_set_shows_no_empty_slots(core_module):
    m = core_module.build_entry_from_files("SM_X", None, [], core_module.DEFAULT_CONFIG)
    assert core_module.preview_slots(m, core_module.DEFAULT_CONFIG) == []


def test_filling_an_empty_slot_by_hand(core_module):
    m = _entry(core_module, ["/t/Termo_Cuerpo_BaseColor.png"])
    core_module.add_channel_to_match(m, "/t/whatever.png", core_module.DEFAULT_CONFIG,
                                     map_id="metallic")
    rows = {r[0]: r for r in core_module.preview_slots(m, core_module.DEFAULT_CONFIG)}
    assert rows["metallic"][1]["file"] == "/t/whatever.png"


def test_preview_slots_are_configurable(core_module):
    cfg = dict(core_module.DEFAULT_CONFIG, preview_slots=["baseColor", "emission"])
    m = _entry(core_module, ["/t/Termo_Cuerpo_BaseColor.png"])
    assert [r[0] for r in core_module.preview_slots(m, cfg)] == ["baseColor", "emission"]


def test_blender_duplicate_suffix_doesnt_change_the_material_name(core_module):
    prefixes = core_module.DEFAULT_CONFIG["mesh_prefixes"]
    assert core_module.material_base_name("M_TermoMS_Cuerpo_TXA.002", prefixes) == \
        core_module.material_base_name("M_TermoMS_Cuerpo_TXA", prefixes) == "TermoMS_Cuerpo"


def test_a_disabled_map_still_says_the_orm_feeds_it(core_module):
    """Destildar roughness con un ORM activo no cambia lo que hace el apply:
    el canal sale igual del verde del ORM. La fila tiene que decirlo, o el
    preview promete un archivo que el shader no usa."""
    m = _entry(core_module, ["/t/Termo_Cuerpo_Roughness.png",
                             "/t/Termo_Cuerpo_OcclusionRoughnessMetallic.png"])
    m["channels"]["roughness"]["enabled"] = False
    rows = {r[0]: r for r in core_module.preview_slots(m, core_module.DEFAULT_CONFIG)}
    assert rows["roughness"][1] is not None          # el archivo sigue en la fila
    assert rows["roughness"][2] == ("orm", "G")      # y de dónde sale de verdad
    # y es lo mismo que cablea el apply
    files = {mid: ch["file"] for mid, ch in m["channels"].items() if ch["enabled"]}
    assert ("G", "roughness") in core_module.packed_targets("orm", files)


def test_slots_that_the_preset_doesnt_define_are_dropped(core_module):
    """Un slot que no está en map_types no se puede cablear: en Maya se podía
    elegir un archivo para él y salía ✘ sin explicación."""
    cfg = dict(core_module.DEFAULT_CONFIG,
               map_types=[mt for mt in core_module.DEFAULT_CONFIG["map_types"]
                          if mt["id"] != "metallic"])
    assert "metallic" not in core_module.preview_slot_ids(cfg)
    m = _entry(core_module, ["/t/Termo_Cuerpo_BaseColor.png"])
    assert "metallic" not in [r[0] for r in core_module.preview_slots(m, cfg)]


def test_a_broken_preview_slots_value_falls_back(core_module):
    """Lo edita el usuario a mano y lo lee el draw() del panel de Blender:
    un valor mal escrito tiene que caer al default, no tirar el panel."""
    default = core_module.DEFAULT_CONFIG["preview_slots"]
    for broken in (None, "baseColor", 7, {"baseColor": True}):
        cfg = dict(core_module.DEFAULT_CONFIG, preview_slots=broken)
        assert core_module.preview_slot_ids(cfg) == default
    cfg = dict(core_module.DEFAULT_CONFIG, preview_slots=["ao", "ao", "normal", 3, None])
    assert core_module.preview_slot_ids(cfg) == ["ao", "normal"]


def test_every_duplicate_suffix_normalizes_the_material_name(core_module):
    """Blender duplica con ".001"; Maya no admite el punto en un nodo y usa un
    dígito pegado. Los dos tienen que comparar como el original."""
    prefixes = core_module.DEFAULT_CONFIG["mesh_prefixes"]
    for name in ("M_Rock_TXA", "M_Rock_TXA.002", "M_Rock_TXA_001", "M_Rock_TXA1",
                 "M_Rock_MAT2"):
        assert core_module.material_base_name(name, prefixes) == "Rock", name


def test_a_default_shader_name_keeps_its_digit(core_module):
    """El dígito final sólo se saca pegado a un sufijo conocido: "lambert1" es
    el nombre entero, y el port de Unreal lo usa para detectar el material
    default."""
    prefixes = core_module.DEFAULT_CONFIG["mesh_prefixes"]
    assert core_module.material_base_name("lambert1", prefixes) == "lambert1"
    assert core_module.material_base_name("lambert1.001", prefixes) == "lambert1"
