"""The shots of a manifest: one entry each, in play order, with the places in the footage, the
key shots and the takes made against the song."""

from __future__ import annotations

import pytest
from budget_docs import shots_made
from dramakit.footage_ranges import RANGE_SLACK_S, ranges_inside_clips
from export_docs import (
    NO_WORDS,
    Json,
    MakeSubject,
    as_footage,
    entry,
    manifest_of,
    plan_of,
    problem_lines,
    problems_at,
    request,
    requests,
    section,
)
from take_docs import reuse_of, windowed

# The first shot of the kitchen package is planned for 5 s, from a clip that lasts 41.2 s.
UNDER_THE_SLACK = RANGE_SLACK_S / 2
OVER_THE_SLACK = RANGE_SLACK_S * 2
CUTS = [
    pytest.param(
        {"shots[0].in_s": 3.2, "shots[0].out_s": 8.2},
        True,
        id="decimals that fall short of the length in floats",
    ),
    pytest.param(
        {"shots[0].out_s": 17 - UNDER_THE_SLACK}, True, id="a stretch short by less than the slack"
    ),
    pytest.param(
        {"shots[0].in_s": 36.2, "shots[0].out_s": 41.2 + UNDER_THE_SLACK},
        True,
        id="an out point past its clip by less than the slack",
    ),
    pytest.param(
        {"shots[0].out_s": 17 - OVER_THE_SLACK}, False, id="a stretch short by more than the slack"
    ),
    pytest.param(
        {"shots[0].in_s": 36.2, "shots[0].out_s": 41.2 + OVER_THE_SLACK},
        False,
        id="an out point past its clip by more than the slack",
    ),
]


def shots_of(make_subject: MakeSubject, edits: Json | None = None, base: str = "harbour") -> Json:
    return {
        each["shot_id"]: each
        for each in section(manifest_of(make_subject, edits, base=base), "shots")
    }


class TestGeneratedShots:
    def test_a_generated_shot_is_planned_with_what_the_package_says_of_it(
        self, make_subject: MakeSubject
    ) -> None:
        assert shots_of(make_subject)["s01"] == {
            "shot_id": "s01",
            "scene_id": "sc1",
            "order": 1,
            "origin": "generated",
            "status": "planned",
            "planned_s": 4,
            "in_s": 1,
            "out_s": 5,
            "audio_content": "ambience",
            "criticality": "must",
            "fallback": "black",
        }

    def test_the_first_shot_has_no_transition_into_it(self, make_subject: MakeSubject) -> None:
        assert "transition_in" not in shots_of(make_subject)["s01"]

    @pytest.mark.parametrize(
        ("shot_id", "transition"), [("s02", "cut"), ("s03", "continuous"), ("s04", "cut")]
    )
    def test_every_other_shot_says_how_it_comes_in(
        self, make_subject: MakeSubject, shot_id: str, transition: str
    ) -> None:
        assert shots_of(make_subject)[shot_id]["transition_in"] == transition

    def test_a_shot_without_a_transition_comes_in_with_a_cut(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_of(make_subject, {"shots[1].transition": None})
        assert shots["s02"]["transition_in"] == "cut"

    def test_a_continuous_shot_names_the_shot_it_continues(self, make_subject: MakeSubject) -> None:
        assert shots_of(make_subject)["s03"]["continuity_from"] == "s02"

    def test_a_generated_shot_names_no_clip_and_no_file(self, make_subject: MakeSubject) -> None:
        shot = shots_of(make_subject)["s02"]
        assert not {"clip_id", "file", "sha256", "note"} & set(shot)

    def test_an_animated_shot_plays_its_whole_silent_take(self, make_subject: MakeSubject) -> None:
        animated = {"shots[0].engine": "animated", "shots[0].animation": {"technique": "cutout"}}
        shot = shots_of(make_subject, animated)["s01"]

        assert shot["audio_content"] == "none"
        assert not {"in_s", "out_s"} & set(shot)

    def test_shots_are_listed_in_the_order_they_play_with_their_own_order_numbers(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"shots[0].order": 2, "shots[1].order": 1})
        assert [(each["shot_id"], each["order"]) for each in section(export, "shots")] == [
            ("s02", 1),
            ("s01", 2),
            ("s03", 3),
            ("s04", 4),
        ]


class TestFootageShots:
    def test_a_footage_shot_names_its_clip_and_the_stretch_of_it(
        self, make_subject: MakeSubject
    ) -> None:
        shot = shots_of(make_subject, base="kitchen")["f01"]
        assert (shot["clip_id"], shot["in_s"], shot["out_s"]) == ("A001_C003", 12, 17)
        assert shot["origin"] == "footage"

    def test_a_still_or_a_title_carries_a_note_for_the_editor_and_no_clip(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_of(make_subject, base="kitchen")
        assert shots["f03"]["note"] == "The after photo; the file is chosen by the editor."
        assert shots["f04"]["note"] == "End card over black."
        assert not {"clip_id", "in_s", "out_s"} & (set(shots["f03"]) | set(shots["f04"]))

    @pytest.mark.parametrize(
        ("shot_id", "place"), [("f03", 2), ("f04", 3)], ids=["a still", "a title"]
    )
    def test_a_range_given_to_a_still_or_a_title_is_not_written_into_the_manifest(
        self, make_subject: MakeSubject, shot_id: str, place: int
    ) -> None:
        edits = {
            f"shots[{place}].clip_id": "A001_C003",
            f"shots[{place}].in_s": 12,
            f"shots[{place}].out_s": 17,
        }

        shot = shots_of(make_subject, edits, base="kitchen")[shot_id]

        assert not {"clip_id", "in_s", "out_s"} & set(shot)

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_still_without_an_action_has_no_note(
        self, make_subject: MakeSubject, nothing: str | None
    ) -> None:
        shots = shots_of(make_subject, {"shots[2].action": nothing}, base="kitchen")
        assert "note" not in shots["f03"]

    def test_a_stretch_longer_than_the_shot_is_allowed_for_the_editor_to_trim(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_of(make_subject, {"shots[0].out_s": 20}, base="kitchen")
        assert shots["f01"]["out_s"] == 20

    @pytest.mark.parametrize(
        ("edits", "message"),
        [
            (
                {"shots[0].clip_id": None},
                "shots[0]: a footage shot names its clip_id, in_s and out_s",
            ),
            (
                {"shots[0].in_s": None},
                "shots[0]: a footage shot names its clip_id, in_s and out_s",
            ),
            (
                {"shots[0].clip_id": "A009"},
                "shots[0].clip_id: names A009, which is no clip of the footage",
            ),
            (
                {"shots[0].out_s": 45},
                "shots[0].out_s: out_s 45 is past the end of A001_C003, which lasts 41.2 s",
            ),
            (
                {"shots[0].in_s": 17},
                "shots[0].out_s: out_s 17 is not after in_s 17",
            ),
            (
                {"shots[0].out_s": 15},
                "shots[0].out_s: the stretch 12 to 15 s lasts 3 s, and the shot is planned for 5 s",
            ),
        ],
        ids=[
            "no clip",
            "no start",
            "unknown clip",
            "past the end of the clip",
            "empty stretch",
            "stretch shorter than the shot",
        ],
    )
    def test_a_footage_shot_that_cannot_be_cut_from_its_clip_is_a_problem_at_the_shot(
        self, make_subject: MakeSubject, edits: Json, message: str
    ) -> None:
        export = manifest_of(make_subject, edits, base="kitchen")
        assert problems_at(export, "shots[0]") == [message]


class TestTheSlackOfACut:
    """PKG-006 reads the cuts that SHT-023 judges, so both give a cut the same slack."""

    @pytest.mark.parametrize(("edits", "fits"), CUTS)
    def test_the_export_refuses_a_cut_exactly_when_sht_023_does(
        self, make_subject: MakeSubject, edits: Json, fits: bool
    ) -> None:
        export = manifest_of(make_subject, edits, base="kitchen")
        assert (problems_at(export, "shots[0]") == []) is fits
        assert (ranges_inside_clips(make_subject(edits, base="kitchen")) == []) is fits

    def test_a_cut_within_the_slack_is_written_as_it_is_given(
        self, make_subject: MakeSubject
    ) -> None:
        shot = shots_of(
            make_subject, {"shots[0].in_s": 3.2, "shots[0].out_s": 8.2}, base="kitchen"
        )["f01"]
        assert (shot["in_s"], shot["out_s"]) == (3.2, 8.2)


class TestRefusals:
    def test_two_shots_with_one_id_are_a_problem_at_the_second(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"shots[1].id": "s01"})
        assert problem_lines(export)[0] == (
            "shots[1]: the id s01 is also the id of shots[0], and each shot takes its own"
        )

    def test_two_shots_with_one_order_are_a_problem_at_the_second(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"shots[1].order": 1})
        assert problems_at(export, "shots[1]") == [
            "shots[1].order: order 1 is also the order of shots[0]"
        ]

    @pytest.mark.parametrize(
        ("continuity", "message"),
        [
            ("s99", "names s99, which is no shot"),
            ("s04", "continues from s04, which does not play before it"),
            ("s03", "a shot cannot continue from itself"),
        ],
        ids=["no such shot", "a later shot", "itself"],
    )
    def test_a_continuation_that_cannot_be_conformed_is_a_problem_at_the_shot(
        self, make_subject: MakeSubject, continuity: str, message: str
    ) -> None:
        export = manifest_of(make_subject, {"shots[2].continuity_from": continuity})
        assert problems_at(export, "shots[2]") == [f"shots[2].continuity_from: {message}"]

    def test_a_shot_with_a_problem_is_left_out_and_the_others_stay(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"shots[2].continuity_from": "s99"})
        assert [each["shot_id"] for each in section(export, "shots")] == ["s01", "s02", "s04"]

    def test_the_package_without_shots_has_nothing_to_put_in_a_manifest(
        self, make_subject: MakeSubject
    ) -> None:
        edits: Json = {"shots": [], "narration": [], "audio_cues": [], "overlays": []}
        export = manifest_of(make_subject, edits)
        assert problem_lines(export) == ["shots: the package has no shot to put in a manifest"]


class TestMixedShots:
    def test_generated_and_footage_shots_share_one_list_in_play_order(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"brief.mode": "mixed", **as_footage(1)})
        found = [(each["shot_id"], each["origin"]) for each in section(export, "shots")]
        assert found == [
            ("s01", "generated"),
            ("s02", "footage"),
            ("s03", "generated"),
            ("s04", "generated"),
        ]
        assert entry(export, "shots", "shot_id", "s02")["clip_id"] == "A001_C001"


KEYED: Json = {"shots[0].key": "opening", "shots[1].key": "turn", "shots[3].key": "ending"}


class TestKeyShots:
    def test_a_key_shot_carries_its_key_into_the_manifest_and_others_carry_none(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_of(make_subject, KEYED)

        assert {shot_id: each.get("key") for shot_id, each in shots.items()} == {
            "s01": "opening",
            "s02": "turn",
            "s03": None,
            "s04": "ending",
        }

    def test_the_request_of_a_key_shot_carries_its_key_and_the_other_requests_none(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, KEYED)

        assert problem_lines(export) == []
        assert {each["id"]: each["key"] for each in requests(export) if "key" in each} == {
            "s01": "opening",
            "s02": "turn",
            "s04": "ending",
        }

    def test_a_key_on_a_shot_that_reuses_a_take_makes_no_request_of_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots": shots_made(windowed(0, 4, take_s=8), reuse_of("s01", 4, 8, key="ending"))}

        export = plan_of(make_subject, edits)

        assert (
            "key" not in request(export, "s01"),
            shots_of(make_subject, edits)["s02"]["key"],
        ) == (
            True,
            "ending",
        )


class TestTakesMadeAgainstTheSong:
    def test_a_take_made_against_the_song_says_so_and_the_others_do_not(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_of(make_subject, {"shots[1].song_sync": True})

        assert {shot_id: each.get("song_sync") for shot_id, each in shots.items()} == {
            "s01": None,
            "s02": True,
            "s03": None,
            "s04": None,
        }

    def test_a_window_of_a_take_made_against_the_song_is_made_against_it_too(
        self, make_subject: MakeSubject
    ) -> None:
        owner = windowed(0, 4, take_s=8, song_sync=True)
        edits = {"shots": shots_made(owner, reuse_of("s01", 4, 8))}

        assert [each.get("song_sync") for each in shots_of(make_subject, edits).values()] == [
            True,
            True,
        ]

    def test_a_footage_shot_is_never_made_against_the_song(self, make_subject: MakeSubject) -> None:
        edits = {"brief.mode": "mixed", **as_footage(1), "shots[1].song_sync": True}

        assert "song_sync" not in shots_of(make_subject, edits)["s02"]
