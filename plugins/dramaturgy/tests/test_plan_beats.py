"""What carries the beats: a beat for sound (SND-007) and a limit on dialogue alone (SCR-027)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from catalog_edits import with_params
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.package_terms import TextMode
from dramakit.plan_beats import dialogue_only_turns, sound_carried_beat
from dramakit.subject import Subject, Unavailable
from issue_docs import one, paths
from plan_docs import BeatSpec, carried, checks_run, finding_of, rules_found, script_beats

MakeSubject = Callable[..., Subject]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]

VISUAL_FIRST = {"brief.text_mode": "visual_first"}
BALANCED = {"brief.text_mode": "balanced"}
SPEECH_FIRST = {"brief.text_mode": "speech_first"}
NO_CARRIER = "no beat of the script map says what carries it"


def shares(allowed: float, catalog: Catalog) -> Catalog:
    """The catalog whose social family lets dialogue alone carry this share in every text mode."""
    return with_params(catalog, "social", dialogue_only_share={mode: allowed for mode in TextMode})


class TestSoundCarriedBeat:
    @pytest.mark.parametrize(
        "carriers",
        [
            pytest.param(("visual", "sound", "visual"), id="one in the middle"),
            pytest.param(("sound",), id="the only beat"),
            pytest.param(("dialogue", "sound"), id="the last"),
            pytest.param(("sound", "sound", "sound"), id="all of them"),
            pytest.param(("visual", None, "sound"), id="a beat that names no carrier"),
        ],
    )
    def test_a_piece_with_a_beat_carried_by_sound_holds(
        self, make_subject: MakeSubject, carriers: tuple[str | None, ...]
    ) -> None:
        assert sound_carried_beat(make_subject(carried(*carriers))) == []

    @pytest.mark.parametrize(
        "carriers",
        [
            pytest.param(("visual", "visual"), id="the picture only"),
            pytest.param(("dialogue", "narration", "visual"), id="every other carrier"),
            pytest.param(("visual",), id="a single beat"),
            pytest.param(("visual", None, "dialogue"), id="a beat that names no carrier"),
        ],
    )
    @pytest.mark.parametrize("mode", [VISUAL_FIRST, BALANCED], ids=["visual first", "balanced"])
    def test_a_piece_without_one_is_flagged_on_the_whole_list_of_beats(
        self, make_subject: MakeSubject, carriers: tuple[str | None, ...], mode: dict[str, str]
    ) -> None:
        issues = sound_carried_beat(make_subject(carried(*carriers) | mode))

        assert paths(issues) == ["script.beats"]

    def test_a_speech_first_piece_needs_no_sound_beat(self, make_subject: MakeSubject) -> None:
        edits = carried("dialogue", "dialogue") | SPEECH_FIRST

        assert sound_carried_beat(make_subject(edits)) == []

    def test_a_speech_first_piece_is_exempt_even_when_no_beat_names_a_carrier(
        self, make_subject: MakeSubject
    ) -> None:
        edits = carried(None, None) | SPEECH_FIRST

        assert sound_carried_beat(make_subject(edits)) == []

    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param(carried(None, None), id="no beat names a carrier"),
            pytest.param({"script.beats": []}, id="no beat at all"),
        ],
    )
    def test_a_script_map_that_says_nothing_about_carriers_cannot_be_checked(
        self, make_subject: MakeSubject, edits: dict[str, object]
    ) -> None:
        with pytest.raises(Unavailable, match=NO_CARRIER):
            sound_carried_beat(make_subject(edits))

    def test_the_issue_lists_the_carriers_and_the_text_mode(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(sound_carried_beat(make_subject(carried("visual", "dialogue", "visual"))))

        assert (issue.message, issue.quote) == (
            "No beat is carried by sound, and the text mode is visual_first.",
            "script.beats[].carried_by is visual, dialogue, visual, "
            "and none is sound while brief.text_mode is visual_first",
        )

    def test_the_fix_is_a_creative_one_naming_the_three_ways_for_sound_to_carry(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(sound_carried_beat(make_subject()))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Let sound carry one beat: an event the ear and the eye catch together, "
            "a silent event answered by a sound off screen, or a sound that decides what follows.",
        )

    def test_the_text_mode_of_the_brief_is_named(self, make_subject: MakeSubject) -> None:
        issue = one(sound_carried_beat(make_subject(base="kitchen")))

        assert issue.message.endswith("the text mode is balanced.")


class TestDialogueOnlyTurns:
    @pytest.mark.parametrize(
        ("mode", "carriers"),
        [
            pytest.param(VISUAL_FIRST, ("visual", "visual", "visual"), id="no dialogue"),
            pytest.param(VISUAL_FIRST, ("dialogue", "visual", "visual"), id="a third is 0.33"),
            pytest.param(VISUAL_FIRST, ("dialogue", "sound", "narration"), id="one in three"),
            pytest.param(BALANCED, ("dialogue", "dialogue", "visual"), id="two thirds is 0.67"),
            pytest.param(BALANCED, ("dialogue", "visual"), id="a half"),
            pytest.param(SPEECH_FIRST, ("dialogue", "dialogue"), id="all dialogue, speech first"),
            pytest.param(VISUAL_FIRST, ("narration", "narration"), id="narration is no dialogue"),
            pytest.param(VISUAL_FIRST, ("sound", "sound"), id="sound is no dialogue"),
        ],
    )
    def test_a_share_inside_the_text_mode_holds(
        self, make_subject: MakeSubject, mode: dict[str, str], carriers: tuple[str, ...]
    ) -> None:
        assert dialogue_only_turns(make_subject(carried(*carriers) | mode)) == []

    @pytest.mark.parametrize(
        ("mode", "carriers"),
        [
            pytest.param(VISUAL_FIRST, ("dialogue", "dialogue", "visual"), id="two thirds"),
            pytest.param(VISUAL_FIRST, ("dialogue", "visual"), id="a half"),
            pytest.param(VISUAL_FIRST, ("dialogue",), id="a single beat of dialogue"),
            pytest.param(
                VISUAL_FIRST,
                ("dialogue", "dialogue", "visual", "visual", "visual"),
                id="two in five",
            ),
            pytest.param(
                BALANCED, ("dialogue", "dialogue", "dialogue", "visual"), id="three in four"
            ),
            pytest.param(BALANCED, ("dialogue", "dialogue"), id="all dialogue, balanced"),
        ],
    )
    def test_a_share_above_the_text_mode_is_flagged_on_the_whole_list_of_beats(
        self, make_subject: MakeSubject, mode: dict[str, str], carriers: tuple[str, ...]
    ) -> None:
        issues = dialogue_only_turns(make_subject(carried(*carriers) | mode))

        assert paths(issues) == ["script.beats"]

    def test_beats_that_name_no_carrier_are_left_out_of_the_share(
        self, make_subject: MakeSubject
    ) -> None:
        edits = carried("dialogue", "visual", None, None) | VISUAL_FIRST

        assert paths(dialogue_only_turns(make_subject(edits))) == ["script.beats"]

    @pytest.mark.parametrize(
        ("allowed", "dialogue", "holds"),
        [
            (0.29, 29, True),
            (0.29, 30, False),
            (0.5, 50, True),
            (0.5, 51, False),
            (0.0, 0, True),
            (0.0, 1, False),
        ],
    )
    def test_a_share_exactly_at_the_limit_holds_however_the_limit_is_written(
        self,
        make_subject: MakeSubject,
        shipped_catalog: Catalog,
        allowed: float,
        dialogue: int,
        holds: bool,
    ) -> None:
        carriers = ("dialogue",) * dialogue + ("visual",) * (100 - dialogue)

        issues = dialogue_only_turns(
            make_subject(carried(*carriers), catalog=shares(allowed, shipped_catalog))
        )

        assert (issues == []) is holds

    def test_the_issue_counts_the_beats_and_names_the_share_the_text_mode_allows(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(dialogue_only_turns(make_subject(carried("dialogue", "dialogue", "visual"))))

        assert (issue.message, issue.quote) == (
            "2 of 3 beats are carried by dialogue alone; a visual_first piece allows 34%.",
            "script.beats[].carried_by is dialogue in 2 of 3 beats, "
            "and brief.text_mode visual_first allows a share of 0.34",
        )

    def test_a_single_beat_is_counted_in_the_singular(self, make_subject: MakeSubject) -> None:
        issue = one(dialogue_only_turns(make_subject(carried("dialogue"))))

        assert issue.message.startswith("1 of 1 beat are carried")

    @pytest.mark.parametrize(
        ("allowed", "total", "most"),
        [(0.34, 5, 1), (0.34, 3, 1), (0.34, 2, 0), (0.67, 4, 2), (0.29, 100, 29)],
    )
    def test_the_fix_names_how_many_beats_dialogue_alone_may_carry(
        self,
        make_subject: MakeSubject,
        shipped_catalog: Catalog,
        allowed: float,
        total: int,
        most: int,
    ) -> None:
        catalog = shares(allowed, shipped_catalog)

        issue = one(
            dialogue_only_turns(make_subject(carried(*("dialogue",) * total), catalog=catalog))
        )

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Carry some of these turns by an action, a look or a sound, so that "
            f"at most {most} of the {total} beats are carried by dialogue alone.",
        )

    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param(carried(None, None), id="no beat names a carrier"),
            pytest.param({"script.beats": []}, id="no beat at all"),
        ],
    )
    def test_a_script_map_that_says_nothing_about_carriers_cannot_be_checked(
        self, make_subject: MakeSubject, edits: dict[str, object]
    ) -> None:
        with pytest.raises(Unavailable, match=NO_CARRIER):
            dialogue_only_turns(make_subject(edits))

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_hold(self, make_subject: MakeSubject, base: str) -> None:
        assert dialogue_only_turns(make_subject(base=base)) == []


class TestThroughTheCommand:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_a_piece_without_a_sound_beat_gets_information(
        self, check_package: CheckPackage, base: str
    ) -> None:
        _, report, _ = check_package(base=base)

        finding = finding_of(report, "SND-007")
        assert (finding["severity"], finding["tier"], finding["path"]) == (
            "info",
            "taste_option",
            "script.beats",
        )

    def test_a_share_of_dialogue_that_is_too_large_is_information_too(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(carried("dialogue", "dialogue"))

        finding = finding_of(report, "SCR-027")
        assert (finding["severity"], finding["path"]) == ("info", "script.beats")

    def test_a_sound_beat_removes_the_finding(self, check_package: CheckPackage) -> None:
        edits = script_beats(BeatSpec(carried_by="visual"), BeatSpec(carried_by="sound"))

        _, report, _ = check_package(edits)

        assert "SND-007" not in rules_found(report)

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_both_checks_run_on_both_examples(self, check_package: CheckPackage, base: str) -> None:
        _, report, _ = check_package(base=base)

        assert {"plan.sound_carried_beat", "plan.dialogue_only_turns"} <= checks_run(report)
