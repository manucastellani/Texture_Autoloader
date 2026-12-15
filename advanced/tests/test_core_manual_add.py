"""
Manual mode, "Add to the maps already applied": the picked files are merged
into what the object's material already had instead of replacing it.

The case: an object textured by the Auto-Loader (BaseColor, Normal, ORM),
then the AO picked by hand — it used to rebuild the material with the AO
alone.
"""


def test_added_map_keeps_what_was_there(core_module):
    existing = {"baseColor": "/t/Rock_BaseColor.png", "normal": "/t/Rock_Normal.png"}
    merged, kept = core_module.merge_channel_files(existing, {"ao": "/t/Rock_AO.png"})
    assert merged == {"baseColor": "/t/Rock_BaseColor.png",
                      "normal": "/t/Rock_Normal.png", "ao": "/t/Rock_AO.png"}
    assert kept == ["baseColor", "normal"]


def test_a_map_of_the_same_type_is_replaced(core_module):
    existing = {"baseColor": "/t/old_BaseColor.png", "normal": "/t/Rock_Normal.png"}
    merged, kept = core_module.merge_channel_files(
        existing, {"baseColor": "/t/new_BaseColor.png"})
    assert merged["baseColor"] == "/t/new_BaseColor.png"
    assert kept == ["normal"]


def test_nothing_existing_is_the_old_behavior(core_module):
    merged, kept = core_module.merge_channel_files({}, {"ao": "/t/Rock_AO.png"})
    assert merged == {"ao": "/t/Rock_AO.png"} and kept == []


def test_channel_record_round_trip(core_module):
    files = {"orm": "C:/t/Termo_ORM.png", "baseColor": "C:/t/Termo_BaseColor.png"}
    text = core_module.encode_channel_record(files)
    assert core_module.decode_channel_record(text) == files


def test_unreadable_record_is_empty(core_module):
    for bad in (None, "", "not json", "[1, 2]", '{"ao": 3}'):
        assert core_module.decode_channel_record(bad) == {}


def test_channels_from_files_for_materials_without_a_record(core_module):
    map_types = core_module.normalize_map_types(core_module.DEFAULT_CONFIG["map_types"])
    files = ["/t/Cuerpo_BaseColor.png", "/t/Cuerpo_Normal.png",
             "/t/Cuerpo_OcclusionRoughnessMetallic.png", "/t/something_else.png"]
    assert core_module.channels_from_files(files, map_types) == {
        "baseColor": "/t/Cuerpo_BaseColor.png", "normal": "/t/Cuerpo_Normal.png",
        "orm": "/t/Cuerpo_OcclusionRoughnessMetallic.png"}


def test_kept_line_is_translated(core_module):
    assert "baseColor" in core_module.tr("es", "report_kept_channels", channels="baseColor")
    assert core_module.tr("en", "manual_add_to_existing") != core_module.tr(
        "es", "manual_add_to_existing")
