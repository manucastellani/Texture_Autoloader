"""
Packed ORM maps (AO / Roughness / Metallic in R / G / B) and the
DirectX / OpenGL normal convention.

The case that started this: Substance's "Unreal Engine 4 (Packed)" preset
writes Termo_Cuerpo_OcclusionRoughnessMetallic.png. The name contains
"_occlusion", so the AO rule used to claim it and nothing ever drove
roughness or metallic — a steel base rendered like the white paint next to it.
"""


def _classify(core, name, config=None):
    config = config or core.DEFAULT_CONFIG
    map_types = core.normalize_map_types(config["map_types"])
    return core.classify_map_type(f"/tex/{name}", map_types)


def test_substance_unreal_packed_name_is_orm_not_ao(core_module):
    assert _classify(core_module, "Termo_Cuerpo_OcclusionRoughnessMetallic.png") == "orm"


def test_short_packed_suffixes(core_module):
    assert _classify(core_module, "Rock_ORM.png") == "orm"
    assert _classify(core_module, "Rock_arm_4k.png") == "orm"


def test_arm_in_the_middle_of_a_name_is_not_a_packed_map(core_module):
    assert _classify(core_module, "Character_Arm_BaseColor.png") == "baseColor"
    assert _classify(core_module, "Character_Arm_Normal.png") == "normal"


def test_plain_ao_still_classifies_as_ao(core_module):
    assert _classify(core_module, "Rock_AmbientOcclusion.png") == "ao"
    assert _classify(core_module, "Rock_Mixed_AO.png") == "ao"


def test_packed_map_joins_its_set_when_scanning(core_module, tmp_path):
    for name in ("Cuerpo_BaseColor.png", "Cuerpo_Normal.png",
                 "Cuerpo_OcclusionRoughnessMetallic.png"):
        (tmp_path / name).write_bytes(b"")
    tex_map = core_module.scan_texture_folder(
        str(tmp_path), core_module.DEFAULT_CONFIG["suffix_strip_list"])
    assert list(tex_map) == ["Cuerpo"]
    assert len(tex_map["Cuerpo"]) == 3


def test_match_entry_exposes_the_orm_channel(core_module):
    files = ["/t/Cuerpo_BaseColor.png", "/t/Cuerpo_Normal.png",
             "/t/Cuerpo_OcclusionRoughnessMetallic.png"]
    entry = core_module.build_entry_from_files(
        "SM_Cuerpo", "Cuerpo", files, core_module.DEFAULT_CONFIG)
    assert set(entry["channels"]) == {"baseColor", "normal", "orm"}
    assert entry["unrecognized"] == []


def test_short_suffix_preset_knows_orm_too(core_module):
    config = core_module.apply_naming_preset(
        core_module.DEFAULT_CONFIG, "short_suffixes")
    assert _classify(core_module, "Rock_ORM.png", config) == "orm"


def test_packed_targets_in_rgb_order(core_module):
    assert core_module.packed_targets("orm", {"orm": "x", "baseColor": "y"}) == [
        ("R", "ao"), ("G", "roughness"), ("B", "metallic")]


def test_a_dedicated_map_wins_over_the_packed_channel(core_module):
    targets = core_module.packed_targets("orm", {"orm": "x", "roughness": "r"})
    assert ("G", "roughness") not in targets
    assert ("B", "metallic") in targets


def test_packed_targets_empty_when_everything_is_dedicated(core_module):
    files = {"orm": "x", "ao": "a", "roughness": "r", "metallic": "m"}
    assert core_module.packed_targets("orm", files) == []
    assert core_module.packed_targets("baseColor", files) == []


def test_normal_format_from_the_file_name(core_module):
    cfg = core_module.DEFAULT_CONFIG
    assert core_module.normal_is_directx("/t/Rock_Normal_DirectX.png", {}, cfg)
    assert core_module.normal_is_directx("/t/Rock_Normal_DX_4k.png", {}, cfg)
    assert not core_module.normal_is_directx("/t/Rock_Normal_OpenGL.png", {"orm": "x"}, cfg)
    assert not core_module.normal_is_directx("/t/Rock_Normal.png", {}, cfg)


def test_unnamed_normal_next_to_an_orm_is_taken_as_directx(core_module):
    files = {"normal": "/t/Rock_Normal.png", "orm": "/t/Rock_ORM.png"}
    assert core_module.normal_is_directx(files["normal"], files, core_module.DEFAULT_CONFIG)


def test_explicit_normal_format_overrides_auto(core_module):
    files = {"normal": "/t/Rock_Normal_DirectX.png", "orm": "/t/Rock_ORM.png"}
    cfg = dict(core_module.DEFAULT_CONFIG, normal_format="opengl")
    assert not core_module.normal_is_directx(files["normal"], files, cfg)
    cfg = dict(core_module.DEFAULT_CONFIG, normal_format="directx")
    assert core_module.normal_is_directx("/t/Rock_Normal.png", {}, cfg)


def test_superseded_packed_map_is_an_intentional_skip(core_module):
    entry = core_module.build_entry_from_files(
        "SM_Rock", "Rock", ["/t/Rock_ORM.png"], core_module.DEFAULT_CONFIG)
    entry["status"] = "applied"
    entry["result"] = core_module.new_apply_result("M_Rock")
    entry["result"]["skipped"]["orm"] = {"reason": "packed_superseded"}
    report = core_module.build_report([entry], "en")
    assert "– Rock_ORM.png → orm" in report
    assert "0 ✘" in report and "1 –" in report


def test_a_config_file_from_before_orm_gets_it(core_module, app_dir):
    """The config file is written once; an old one listed the old map types
    and the ORM kept being classified as AO for anyone already installed."""
    import json, os
    old = dict(core_module.DEFAULT_CONFIG)
    old["map_types"] = [mt for mt in old["map_types"] if mt["id"] != "orm"]
    old["suffix_strip_list"] = [t for t in old["suffix_strip_list"]
                                if t not in ("occlusionroughnessmetallic", "orm", "arm")]
    old.pop("normal_format")
    with open(os.path.join(app_dir, core_module.CONFIG_FILENAME), "w") as f:
        json.dump(old, f)
    config = core_module.load_config(app_dir)
    ids = [mt["id"] for mt in config["map_types"]]
    assert ids.index("orm") < ids.index("ao")
    assert "occlusionroughnessmetallic" in config["suffix_strip_list"]
    assert config["normal_format"] == "auto"
    assert _classify(core_module, "Termo_Cuerpo_OcclusionRoughnessMetallic.png",
                     config) == "orm"


def test_customized_map_types_are_kept_as_written(core_module, app_dir):
    import json, os
    custom = dict(core_module.DEFAULT_CONFIG)
    custom["map_types"] = [dict(mt, match=mt["match"] + ["_bc"]) if mt["id"] == "baseColor"
                           else mt for mt in custom["map_types"] if mt["id"] != "orm"]
    with open(os.path.join(app_dir, core_module.CONFIG_FILENAME), "w") as f:
        json.dump(custom, f)
    config = core_module.load_config(app_dir)
    base = next(mt for mt in config["map_types"] if mt["id"] == "baseColor")
    assert "_bc" in base["match"]
    assert sum(1 for mt in config["map_types"] if mt["id"] == "orm") == 1
