"""
Tests for matching conflict detection.

The case below is a real scene that applied wrong textures without saying
anything: nine objects, nine texture sets, and three sets claimed twice or
three times — so three objects got another object's textures while three sets
were never used. The node graph was correct; the assignment wasn't, and
nothing warned about it.
"""

OBJECTS = ["Text", "Text.001", "BOMBILLA", "BOMBILLA.001", "picobombilla",
           "MATE", "MATE.001", "VIROLA", "Hilo"]
SETS = ["M_Texto_MC", "M_Texto_2", "M_Bombilla", "M_Bombilla_Filtro", "M_Bombilla_Pico",
        "M_Mate", "M_Mate_Interior", "M_Virola", "M_Hilo"]


def _tex_map(sets=SETS):
    """What scan_texture_folder would return for M_<set>_<map>.png exports."""
    return {s: [f"/tex/{s}_{m}.png"
                for m in ("BaseColor", "Roughness", "Metallic", "Normal", "Height")]
            for s in sets}


def _match(core_module, objects=OBJECTS, sets=SETS, **config_overrides):
    config = dict(core_module.DEFAULT_CONFIG, **config_overrides)
    tex_map = _tex_map(sets)
    matches = core_module.match_objects_to_textures(
        [(o, None) for o in objects], tex_map, config)
    summary = core_module.analyze_matches(matches, tex_map, config)
    return matches, summary, tex_map, config


def _by_obj(matches):
    return {m["obj"]: m for m in matches}


def test_two_objects_claiming_the_same_set_are_flagged(core_module):
    matches, summary, _tm, _cfg = _match(core_module)
    assert summary["conflicts"]["M_Texto_2"] == ["Text", "Text.001"]

    by_obj = _by_obj(matches)
    assert by_obj["Text"]["conflict_with"] == ["Text.001"]
    assert by_obj["Text.001"]["conflict_with"] == ["Text"]


def test_three_objects_claiming_the_same_set_are_flagged(core_module):
    _matches, summary, _tm, _cfg = _match(core_module)
    assert summary["conflicts"]["M_Bombilla"] == ["BOMBILLA", "BOMBILLA.001", "picobombilla"]


def test_every_conflict_is_found_and_nothing_else_is(core_module):
    """MATE / MATE.001 were not in the original report but collide the same
    way, which is exactly why this has to be detected and not eyeballed."""
    _matches, summary, _tm, _cfg = _match(core_module)
    assert sorted(summary["conflicts"]) == ["M_Bombilla", "M_Mate", "M_Texto_2"]


def test_the_sets_nobody_used_are_listed(core_module):
    """The giveaway of a conflict: the set that should have gone to the object
    that lost it is sitting there unused."""
    _matches, summary, _tm, _cfg = _match(core_module)
    assert summary["unused_sets"] == ["M_Bombilla_Filtro", "M_Bombilla_Pico",
                                      "M_Mate_Interior", "M_Texto_MC"]


def test_an_almost_tie_is_flagged_as_ambiguous_with_both_candidates(core_module):
    """The two text sets are nearly tied, so the preview has to show both.

    How near depends on the fuzzy engine — rapidfuzz scores this pair 0.06
    apart, the difflib fallback 0.02 — so the margin is read from the engine
    in use instead of hardcoded: what is asserted is that the gap decides."""
    matches, _summary, _tm, _cfg = _match(core_module)
    candidates = _by_obj(matches)["Text"]["candidates"]
    gap = candidates[0][1] - candidates[1][1]
    assert 0 < gap < 0.1, candidates          # a near tie on either engine

    matches, summary, _tm, _cfg = _match(core_module, ambiguity_margin=gap + 0.01)
    text = _by_obj(matches)["Text"]
    assert "Text" in summary["ambiguous"]
    assert text["tex_base"] == "M_Texto_2"
    assert text["ambiguous"]["runner_up"] == "M_Texto_MC"
    assert text["ambiguous"]["runner_up_score"] < text["score"]
    assert abs(text["ambiguous"]["margin"] - gap) < 1e-9

    _m, tight, _tm, _cfg = _match(core_module, ambiguity_margin=gap - 0.01)
    assert "Text" not in tight["ambiguous"]


def test_the_ambiguity_margin_is_configurable(core_module):
    _matches, summary, _tm, _cfg = _match(core_module, ambiguity_margin=0.0)
    assert summary["ambiguous"] == []
    _matches, wide, _tm, _cfg = _match(core_module, ambiguity_margin=0.5)
    assert "BOMBILLA" in wide["ambiguous"]


def test_the_suggestion_gives_every_object_its_own_set(core_module):
    """One to one, greedy by descending score. BOMBILLA keeps the set it
    matches exactly and the duplicates take what is left."""
    _matches, summary, _tm, _cfg = _match(core_module)
    suggestion = summary["suggestion"]

    assert suggestion["BOMBILLA"] == "M_Bombilla"
    assert suggestion["BOMBILLA.001"] == "M_Bombilla_Filtro"
    assert suggestion["picobombilla"] == "M_Bombilla_Pico"
    assert suggestion["MATE"] == "M_Mate"
    assert suggestion["MATE.001"] == "M_Mate_Interior"
    # Text and Text.001 normalize to the same name and score the same, so the
    # pair is split deterministically by object name. Which of the two text
    # sets is "the main one" is not in the names — that is why the pair is
    # also reported as ambiguous, for the artist to settle.
    assert {suggestion["Text"], suggestion["Text.001"]} == {"M_Texto_2", "M_Texto_MC"}

    # no set is proposed twice, and nobody is left out
    assert len(set(suggestion.values())) == len(suggestion) == 7
    # the objects that were never in conflict are left alone
    assert "VIROLA" not in suggestion and "Hilo" not in suggestion


def test_the_suggestion_is_only_a_suggestion(core_module):
    matches, summary, _tm, _cfg = _match(core_module)
    by_obj = _by_obj(matches)
    assert by_obj["picobombilla"]["tex_base"] == "M_Bombilla"      # unchanged
    assert by_obj["picobombilla"]["suggestion"] == "M_Bombilla_Pico"
    # and it can be turned off
    _m, off, _tm, _cfg = _match(core_module, suggest_conflict_resolution=False)
    assert off["suggestion"] == {}


def test_names_that_match_exactly_raise_no_warnings(core_module):
    objects = ["Bombilla", "Mate", "Virola", "Hilo"]
    sets = ["M_Bombilla", "M_Mate", "M_Virola", "M_Hilo"]
    matches, summary, _tm, _cfg = _match(core_module, objects=objects, sets=sets)

    assert summary["conflicts"] == {}
    assert summary["ambiguous"] == []
    assert summary["unused_sets"] == []
    assert summary["suggestion"] == {}
    for m in matches:
        assert m["score"] == 1.0
        assert "conflict_with" not in m and "ambiguous" not in m
        assert core_module.match_warning_tags(m, "en") == ""


#  A margin wide enough for either fuzzy engine, so the ambiguous section is
#  in the report whichever one is installed (see the test above).
WIDE_MARGIN = 0.08


def test_the_report_records_a_conflict_that_was_never_resolved(core_module):
    matches, _summary, tex_map, _cfg = _match(core_module, ambiguity_margin=WIDE_MARGIN)
    report = core_module.build_report(matches, "en", tex_map=tex_map, preview=True)

    assert "CONFLICTS" in report
    assert "M_Bombilla  ←  BOMBILLA, BOMBILLA.001, picobombilla" in report
    assert "AMBIGUOUS" in report
    #  both candidates, each with its own score, whatever the engine scored
    side_by_side = [ln for ln in report.splitlines() if " vs " in ln]
    assert any("M_Texto_2 (" in ln and "M_Texto_MC (" in ln and ln.count("%") == 2
               for ln in side_by_side), side_by_side
    assert "SUGGESTED ONE-TO-ONE ASSIGNMENT" in report
    assert "picobombilla  →  M_Bombilla_Pico" in report
    assert "M_Texto_MC" in report.split("no object")[-1]      # listed as unused
    # and the object's own row carries the mark
    assert "⚠" in [line for line in report.splitlines() if line.startswith("picobombilla")][0]


def test_the_report_is_translated(core_module):
    matches, _summary, tex_map, _cfg = _match(core_module, ambiguity_margin=WIDE_MARGIN)
    report = core_module.build_report(matches, "es", tex_map=tex_map, preview=True)
    assert "CONFLICTOS" in report and "AMBIGUOS" in report
    assert "mismo set que" in report


def test_reassigning_by_hand_resolves_the_conflict(core_module):
    matches, summary, tex_map, config = _match(core_module)
    index = [i for i, m in enumerate(matches) if m["obj"] == "picobombilla"][0]

    core_module.reassign_match(matches, index, "M_Bombilla_Pico", tex_map, config)
    summary = core_module.analyze_matches(matches, tex_map, config)

    picobombilla = _by_obj(matches)["picobombilla"]
    assert picobombilla["tex_base"] == "M_Bombilla_Pico"
    assert "conflict_with" not in picobombilla
    assert "M_Bombilla_Pico" not in summary["unused_sets"]
    # the remaining two still share M_Bombilla
    assert summary["conflicts"]["M_Bombilla"] == ["BOMBILLA", "BOMBILLA.001"]
    # and the channels of the new set are the ones loaded
    assert picobombilla["channels"]["baseColor"]["file"].endswith(
        "M_Bombilla_Pico_BaseColor.png")


def test_a_hand_picked_set_is_not_second_guessed(core_module):
    """Once the artist chooses, the tool stops calling it ambiguous and the
    suggestion works around that choice instead of proposing to undo it."""
    matches, _summary, tex_map, config = _match(core_module)
    index = [i for i, m in enumerate(matches) if m["obj"] == "Text"][0]

    core_module.reassign_match(matches, index, "M_Texto_MC", tex_map, config)
    summary = core_module.analyze_matches(matches, tex_map, config)

    text = _by_obj(matches)["Text"]
    assert text["tex_base"] == "M_Texto_MC"
    assert "ambiguous" not in text
    assert "suggestion" not in text
    assert "M_Texto_2" not in summary["conflicts"]


def test_the_duplicate_index_is_dropped_before_matching(core_module):
    """Blender's ".001" and Maya's "_001" say "another copy of that object",
    never which texture set it wants, and they used to drag the score down."""
    prefixes = core_module.DEFAULT_CONFIG["mesh_prefixes"]
    for name in ("Text.001", "Text_001", "Text1"):
        assert core_module.mesh_base_name(name, prefixes) == "Text", name
    # a name that is only digits keeps them: there would be nothing left
    assert core_module.mesh_base_name("001", prefixes) == "001"
    # and a trailing letter-digit that is part of the name is kept
    assert core_module.mesh_base_name("LOD", prefixes) == "LOD"


def test_an_exact_name_under_the_studio_prefix_scores_1(core_module):
    """"MATE" and the texture set "M_Mate" are the same asset; scoring that
    1.0 is what makes the duplicate's weaker claim visible in a conflict."""
    prefixes = core_module.DEFAULT_CONFIG["mesh_prefixes"]
    assert core_module.similarity("MATE", "M_Mate", prefixes) == 1.0
    assert core_module.similarity("MATE.001", "M_Mate", prefixes) == 1.0
    # without the prefixes it is still only a good guess, not a certainty
    assert core_module.similarity("MATE", "M_Mate") < 1.0
    # and it does not turn different assets into the same one
    assert core_module.similarity("MATE", "M_Mate_Interior", prefixes) < 1.0
