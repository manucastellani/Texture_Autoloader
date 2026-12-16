"""
Editing the Auto-Loader preview: adding a map the scan didn't find to an
object, and filtering the list of texture sets when reassigning.
"""


def _entry(core, files, obj="SM_Termo_Cuerpo", base="Termo_Cuerpo"):
    return core.build_entry_from_files(obj, base, files, core.DEFAULT_CONFIG)


def test_an_added_map_joins_the_existing_channels(core_module):
    m = _entry(core_module, ["/t/Termo_Cuerpo_BaseColor.png", "/t/Termo_Cuerpo_Normal.png"])
    got = core_module.add_channel_to_match(m, "/other/Termo_Cuerpo_AO.png",
                                           core_module.DEFAULT_CONFIG)
    assert got == "ao"
    assert set(m["channels"]) == {"baseColor", "normal", "ao"}
    assert m["channels"]["ao"]["added"] and m["channels"]["ao"]["enabled"]


def test_an_added_map_of_an_existing_type_replaces_only_that_one(core_module):
    m = _entry(core_module, ["/t/Termo_Cuerpo_BaseColor.png", "/t/Termo_Cuerpo_Normal.png"])
    core_module.add_channel_to_match(m, "/t/v2_BaseColor.png", core_module.DEFAULT_CONFIG)
    assert m["channels"]["baseColor"]["file"] == "/t/v2_BaseColor.png"
    assert m["channels"]["normal"]["file"] == "/t/Termo_Cuerpo_Normal.png"


def test_a_name_that_says_nothing_needs_an_explicit_type(core_module):
    m = _entry(core_module, ["/t/Termo_Cuerpo_BaseColor.png"])
    assert core_module.add_channel_to_match(
        m, "/t/scan_final.png", core_module.DEFAULT_CONFIG) is None
    assert set(m["channels"]) == {"baseColor"}
    assert core_module.add_channel_to_match(
        m, "/t/scan_final.png", core_module.DEFAULT_CONFIG, map_id="ao") == "ao"


def test_an_unmatched_object_gets_a_set_name_from_the_file(core_module):
    m = core_module.build_entry_from_files("SM_Piedra", None, [], core_module.DEFAULT_CONFIG)
    core_module.add_channel_to_match(m, "/t/Roca_BaseColor.png", core_module.DEFAULT_CONFIG)
    assert m["tex_base"] == "Roca"


def test_added_maps_are_applied(core_module):
    m = _entry(core_module, ["/t/Termo_Cuerpo_BaseColor.png"])
    core_module.add_channel_to_match(m, "/t/Termo_Cuerpo_AO.png", core_module.DEFAULT_CONFIG)
    seen = {}
    core_module.apply_auto_textures(
        [m], core_module.DEFAULT_CONFIG,
        lambda obj, base, files: seen.update(files) or core_module.new_apply_result())
    assert set(seen) == {"baseColor", "ao"}


def test_channel_tags(core_module):
    tag = core_module.channel_tag_key
    assert tag({"added": True, "overridden": True}) == "added_tag"
    assert tag({"overridden": True}) == "overridden_tag"
    assert tag({"overridden": False, "is_udim": True}) == "udim_tag"
    assert tag({"overridden": False, "is_udim": False}) is None


def test_filter_ignores_case_and_separators(core_module):
    names = ["MAT_TermoMS_Cuerpo", "MAT_TermoMS_PicoTapa", "M_Mate", "M_Mate_Interior"]
    f = core_module.filter_names
    assert f(names, "termo cuer") == ["MAT_TermoMS_Cuerpo"]
    assert f(names, "picotapa") == ["MAT_TermoMS_PicoTapa"]
    assert f(names, "pico-tapa") == ["MAT_TermoMS_PicoTapa"]
    assert f(names, "m mate") == ["M_Mate", "M_Mate_Interior"]  # keeps the order
    assert f(names, "   ") == names
    assert f(names, "xyz") == []


def test_reassign_list_puts_the_likely_sets_first(core_module):
    tex_map = {name: [] for name in ("M_Mate", "MAT_TermoMS_Cuerpo",
                                     "MAT_TermoMS_PicoTapa", "M_Mate_Interior")}
    ordered = core_module.sets_for_reassign(
        {"obj": "SM_TermoMS_PicoTapa"}, tex_map, core_module.DEFAULT_CONFIG)
    assert ordered[0] == "MAT_TermoMS_PicoTapa"
    assert sorted(ordered) == sorted(tex_map)
