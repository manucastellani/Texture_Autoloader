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
