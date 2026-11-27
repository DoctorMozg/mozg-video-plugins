"""SHT-084 and SHT-085: a package holds the inserts its brief asks for, and each insert starts on a
moment the piece marks."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from catalog_edits import with_params
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.plan_inserts import insert_anchors, insert_floor
from dramakit.subject import Subject
from insert_docs import covered, insert_of
from issue_docs import one, paths, skipped
from package_docs import music_video, song_of
from plan_docs import ShotSpec, checks_run, finding_of, plan, rules_found, skipped_because

MakeSubject = Callable[..., Subject]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]
Edits = dict[str, object]

# The shape of a music video read on 2026-11-07, as seconds of main line for each scene in play
# order: 21 scenes, 15 of them 6 s or more, and no insert.
SONG_SCENES = (2, 18.3, 16.7, 8.3, 13.6, 7.3, 4.2, 8.4, 7.3, 9.4, 23, 6.3, 4.2, 12.5)
SECTION_STARTS = (20.3, 28.6, 45.3, 70.4, 78.7, 95.4, 120.5)
# The harbour example speaks one line of 3.2 s from the start of its first shot.
LINE_END_S = 3.2


def scenes_of(*lengths: float, speaking: bool = True) -> Edits:
    """A plan of one shot for each scene, `lengths` long, the scenes named sc1, sc2 and so on; the
    voice line of the example stays on the first shot unless `speaking` is off.
    """
    edits = plan(*(ShotSpec(length=length, beat=None) for length in lengths))  # type: ignore[arg-type]
    shots = edits["shots"]
    assert isinstance(shots, list)
    for number, shot in enumerate(shots, 1):
        shot["scene_id"] = f"sc{number}"
    return edits if speaking else {**edits, "narration": []}


def marked(edits: Edits, place: int, **fields: object) -> Edits:
    """The plan with these fields set on its shot at `place`, before any insert shifts the list."""
    shots = edits["shots"]
    assert isinstance(shots, list)
    return {**edits, "shots": [{**s, **fields} if n == place else s for n, s in enumerate(shots)]}


def asking(kind: str) -> Edits:
    return {"brief.inserts": kind}


def songs(*lengths: float, hits: list[float] | None = None) -> Edits:
    """A music video of these scenes whose song starts a section at each of `SECTION_STARTS`."""
    sections = [{"name": "head", "start_s": 0, "silent": True}] + [
        {"name": f"part {place}", "start_s": start} for place, start in enumerate(SECTION_STARTS)
    ]
    song = song_of(sum(lengths), sections)
    if hits is not None:
        song["hits_s"] = hits
    return music_video(song) | scenes_of(*lengths, speaking=False)


def with_floors(catalog: Catalog, **changes: object) -> Catalog:
    floors = catalog.families.params_of("social").inserts
    assert floors is not None
    return with_params(catalog, "social", inserts=replace(floors, **changes))  # type: ignore[arg-type]


class TestInsertFloor:
    def test_a_brief_that_asks_for_none_asks_nothing(self, make_subject: MakeSubject) -> None:
        assert insert_floor(make_subject(scenes_of(8, 9) | asking("none"))) == []

    @pytest.mark.parametrize(
        ("lengths", "over", "found"),
        [
            pytest.param((6,), (), ["sc1"], id="a scene of exactly 6 s is asked"),
            pytest.param((5.9,), (), [], id="a shorter one is not"),
            pytest.param((6, 4, 7), (), ["sc1", "sc3"], id="each long scene on its own"),
            pytest.param((6, 7), ("s01", "s02"), [], id="one over each holds"),
            pytest.param((6, 7), ("s01", "s01"), ["sc2"], id="two over one scene leave the other"),
        ],
    )
    def test_key_moments_ask_an_insert_over_each_scene_of_six_seconds(
        self,
        make_subject: MakeSubject,
        lengths: tuple[float, ...],
        over: tuple[str, ...],
        found: list[str],
    ) -> None:
        edits = covered(scenes_of(*lengths), *(insert_of(anchor, 1) for anchor in over))

        issues = insert_floor(make_subject(edits | asking("key_moments")))

        assert [issue.message.split()[1] for issue in issues] == [f"'{scene}'" for scene in found]

    def test_a_scene_of_many_shots_is_flagged_at_its_first(self, make_subject: MakeSubject) -> None:
        edits = scenes_of(4, 4, 7)
        shots = edits["shots"]
        assert isinstance(shots, list)
        shots[1]["scene_id"] = "sc1"

        issues = insert_floor(make_subject(edits | asking("key_moments")))

        assert [(issue.path, issue.message.split()[1]) for issue in issues] == [
            ("shots[0]", "'sc1'"),
            ("shots[2]", "'sc3'"),
        ]

    def test_an_insert_counts_for_the_scene_of_its_anchor_not_the_one_it_copies(
        self, make_subject: MakeSubject
    ) -> None:
        # The insert is a copy of the first shot, so it names the first scene, yet lies over s02.
        edits = covered(scenes_of(8, 8), insert_of("s02", 1)) | asking("key_moments")

        assert one(insert_floor(make_subject(edits))).message.startswith("Scene 'sc1'")

    def test_the_brief_that_says_nothing_asks_for_key_moments(
        self, make_subject: MakeSubject
    ) -> None:
        edits = scenes_of(8) | {"brief.inserts": lambda _: "key_moments"}

        assert len(insert_floor(make_subject(edits))) == 1

    @pytest.mark.parametrize(
        ("seconds", "held", "needed"),
        [(20, 3, 4), (20, 4, 4), (19.9, 2, 3), (4.9, 0, 0), (5, 0, 1), (20, 2, 4), (10, 1, 2)],
    )
    def test_dense_asks_an_insert_for_every_five_seconds_of_the_main_line(
        self, make_subject: MakeSubject, seconds: float, held: int, needed: int
    ) -> None:
        edits = covered(scenes_of(seconds), *(insert_of("s01", n) for n in range(held)))

        issues = insert_floor(make_subject(edits | asking("dense")))

        assert (len(issues) == 1) is (held < needed)
        if issues:
            assert issues[0].path == "brief.inserts"
            noun = "insert" if held == 1 else "inserts"
            assert f"holds {held} {noun};" in issues[0].message
            assert f"{needed} here" in issues[0].message
            assert f"Add {needed - held} " in (issues[0].suggested_fix or "")

    def test_the_issue_tells_the_scene_the_seconds_and_the_fix(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(insert_floor(make_subject(scenes_of(7.5) | asking("key_moments"))))

        assert issue.message == (
            "Scene 'sc1' plays 7.5 s of the main line and holds no insert; the brief asks "
            "for key moments, one over each scene of 6 s or more."
        )
        assert issue.quote == (
            "brief.inserts is 'key_moments'; the main line of scene 'sc1' lasts 7.5 s and "
            "no shot has insert_over on a shot of it"
        )
        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Add an insert over a shot of 'sc1' at a break of the voice, a hit of the song or "
            "the key action, or ask for none in the brief."
        )

    def test_the_numbers_are_those_of_the_family(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        longer = with_floors(shipped_catalog, scene_s=10, every_s=9)

        assert (
            insert_floor(make_subject(scenes_of(8) | asking("key_moments"), catalog=longer)) == []
        )
        assert insert_floor(make_subject(scenes_of(8) | asking("dense"), catalog=longer)) == []

    @pytest.mark.parametrize("family", ["narrative", "social", "ad", "explainer", "music-video"])
    def test_every_family_is_asked(self, make_subject: MakeSubject, family: str) -> None:
        edits = scenes_of(8) | asking("key_moments") | {"brief.family": family}

        assert len(insert_floor(make_subject(edits))) == 1

    def test_a_table_without_the_row_cannot_be_checked(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        bare = with_params(shipped_catalog, "social", inserts=None)

        reason = skipped(lambda: insert_floor(make_subject(scenes_of(8), catalog=bare)))

        assert reason == "the family table holds no insert row"

    def test_a_package_without_a_main_line_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: insert_floor(make_subject({"shots": []})))

        assert reason == "the package holds no shot on the main line"

    def test_a_music_video_without_an_insert_is_asked_one_for_each_long_scene(
        self, make_subject: MakeSubject
    ) -> None:
        issues = insert_floor(make_subject(songs(*SONG_SCENES) | asking("key_moments")))

        assert len(issues) == sum(length >= 6 for length in SONG_SCENES)

    def test_inserts_on_hits_keep_the_floor_of_a_music_video(
        self, make_subject: MakeSubject
    ) -> None:
        long_scenes = [place for place, length in enumerate(SONG_SCENES, 1) if length >= 6]
        edits = covered(
            songs(*SONG_SCENES, hits=[SECTION_STARTS[0]]),
            *(insert_of(f"s{place:02d}", 1) for place in long_scenes),
        )

        assert insert_floor(make_subject(edits | asking("key_moments"))) == []


class TestInsertAnchors:
    def test_a_package_without_inserts_has_nothing_to_check(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: insert_anchors(make_subject(scenes_of(8))))

        assert reason == "the package holds no insert"

    def test_a_package_that_marks_nothing_has_every_insert_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(scenes_of(8, speaking=False), insert_of("s01", 2))

        issue = one(insert_anchors(make_subject(edits)))

        assert issue.quote.endswith(
            "the piece marks no break of the voice, hit of the song or key action"
        )
        assert (issue.suggested_fix or "").startswith("Give 'i1' a moment to land on")

    @pytest.mark.parametrize(
        ("at_s", "lands"),
        [(LINE_END_S, True), (LINE_END_S + 0.5, True), (LINE_END_S + 0.6, False), (6, False)],
    )
    def test_an_insert_at_the_end_of_a_voice_line_lands_within_half_a_second(
        self, make_subject: MakeSubject, at_s: float, lands: bool
    ) -> None:
        issues = insert_anchors(make_subject(covered(scenes_of(8), insert_of("s01", at_s))))

        assert (issues == []) is lands

    def test_the_sentence_breaks_inside_a_line_are_anchors_too(
        self, make_subject: MakeSubject
    ) -> None:
        two = lambda old: [{**old[0], "text": "Gulls wake. The town sleeps.", "est_duration_s": 4}]  # noqa: E731
        base = scenes_of(12) | {"narration": two}

        # Half the letters are spoken at the first stop, which falls at 2 s of the line.
        assert insert_anchors(make_subject(covered(base, insert_of("s01", 2)))) == []
        assert paths(insert_anchors(make_subject(covered(base, insert_of("s01", 3))))) == [
            "shots[1].at_s"
        ]

    def test_a_measured_line_breaks_where_its_voiced_file_does(
        self, make_subject: MakeSubject
    ) -> None:
        text = "Gulls wake. The town sleeps."
        two = lambda old: [{**old[0], "text": text, "est_duration_s": 4, "measured_duration_s": 6}]  # noqa: E731
        base = scenes_of(12) | {"narration": two}

        # The stop follows 11 of 27 letters: 2.44 s into the 6 s voiced file, not 1.63 s estimated.
        assert insert_anchors(make_subject(covered(base, insert_of("s01", 2.5)))) == []
        assert paths(insert_anchors(make_subject(covered(base, insert_of("s01", 1.6))))) == [
            "shots[1].at_s"
        ]

    def test_a_line_plays_from_the_start_of_its_shot_not_from_the_start_of_the_piece(
        self, make_subject: MakeSubject
    ) -> None:
        shots = scenes_of(4, 8)
        moved = shots | {"narration": lambda old: [{**old[0], "shot_id": "s02"}]}

        on_the_line = covered(moved, insert_of("s02", LINE_END_S))
        on_the_start = covered(moved, insert_of("s01", LINE_END_S))

        assert insert_anchors(make_subject(on_the_line)) == []
        assert paths(insert_anchors(make_subject(on_the_start))) == ["shots[1].at_s"]

    def test_a_second_line_of_a_shot_plays_after_the_first_as_the_export_places_it(
        self, make_subject: MakeSubject
    ) -> None:
        both = lambda old: [  # noqa: E731
            old[0],
            {**old[0], "id": "n2", "text": "The town sleeps.", "est_duration_s": 3},
        ]
        base = scenes_of(12) | {"narration": both}

        # The first line ends at 3.2 s and the second 3 s later, so a stop at 6.2 s is a line end.
        assert insert_anchors(make_subject(covered(base, insert_of("s01", LINE_END_S + 3)))) == []

    def test_a_line_after_one_of_unknown_length_marks_no_anchor(
        self, make_subject: MakeSubject
    ) -> None:
        both = lambda old: [  # noqa: E731
            {**old[0], "est_duration_s": None},
            {**old[0], "id": "n2", "text": "The town sleeps.", "est_duration_s": 3},
        ]
        base = scenes_of(12) | {"narration": both}

        assert paths(insert_anchors(make_subject(covered(base, insert_of("s01", 3))))) == [
            "shots[1].at_s"
        ]

    def test_an_insert_on_a_hit_of_the_song_lands(self, make_subject: MakeSubject) -> None:
        edits = covered(songs(30, hits=[6.0, 14.0]), insert_of("s01", 6), insert_of("s01", 9))

        assert paths(insert_anchors(make_subject(edits))) == ["shots[2].at_s"]

    def test_without_hits_the_starts_of_the_sections_with_music_stand_in(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(
            songs(40), insert_of("s01", SECTION_STARTS[1]), insert_of("s01", SECTION_STARTS[1] + 3)
        )

        assert paths(insert_anchors(make_subject(edits))) == ["shots[2].at_s"]

    def test_a_silent_section_and_the_start_of_the_song_mark_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(songs(40), insert_of("s01", 0), insert_of("s01", 0.2))

        assert paths(insert_anchors(make_subject(edits))) == ["shots[1].at_s", "shots[2].at_s"]

    def test_an_insert_over_a_key_shot_lands_anywhere_in_it(
        self, make_subject: MakeSubject
    ) -> None:
        base = marked(scenes_of(8, 8, speaking=False), 1, key="turn")

        assert insert_anchors(make_subject(covered(base, insert_of("s02", 5)))) == []
        assert paths(insert_anchors(make_subject(covered(base, insert_of("s01", 5))))) == [
            "shots[1].at_s"
        ]

    def test_an_insert_on_a_causal_beat_of_the_shot_under_it_lands(
        self, make_subject: MakeSubject
    ) -> None:
        base = marked(scenes_of(8, 8, speaking=False), 0, causal_beats=["b1"])

        assert insert_anchors(make_subject(covered(base, insert_of("s01", 6)))) == []

    def test_an_insert_on_the_event_of_a_shot_lands(self, make_subject: MakeSubject) -> None:
        base = marked(scenes_of(8, speaking=False), 0, audio_content="sync_sfx", event_s=6)

        assert insert_anchors(make_subject(covered(base, insert_of("s01", 6.4)))) == []
        assert paths(insert_anchors(make_subject(covered(base, insert_of("s01", 2))))) == [
            "shots[1].at_s"
        ]

    def test_the_event_of_a_later_shot_is_counted_from_its_start_on_the_timeline(
        self, make_subject: MakeSubject
    ) -> None:
        base = marked(scenes_of(8, 8, speaking=False), 1, audio_content="sync_sfx", event_s=6)

        assert insert_anchors(make_subject(covered(base, insert_of("s02", 6)))) == []
        assert paths(insert_anchors(make_subject(covered(base, insert_of("s01", 6))))) == [
            "shots[1].at_s"
        ]

    def test_an_insert_is_no_anchor_for_another(self, make_subject: MakeSubject) -> None:
        edits = covered(scenes_of(12, speaking=False), insert_of("s01", 5, key="turn"))

        assert paths(insert_anchors(make_subject(edits))) == ["shots[1].at_s"]

    def test_a_line_with_no_estimated_length_marks_nothing(self, make_subject: MakeSubject) -> None:
        unmeasured = scenes_of(8) | {"narration": lambda old: [{**old[0], "est_duration_s": None}]}

        issue = one(insert_anchors(make_subject(covered(unmeasured, insert_of("s01", 3)))))

        assert "marks no break of the voice" in issue.quote

    def test_a_silent_stretch_of_the_song_marks_nothing(self, make_subject: MakeSubject) -> None:
        sections = [
            {"name": "verse", "start_s": 0},
            {"name": "ring", "start_s": 30, "silent": True},
        ]
        edits = music_video(song_of(36, sections)) | scenes_of(36, speaking=False)

        issues = insert_anchors(
            make_subject(covered(edits, insert_of("s01", 30), insert_of("s01", 0)))
        )

        assert paths(issues) == ["shots[1].at_s", "shots[2].at_s"]

    def test_the_fix_moves_an_insert_to_the_start_of_the_stretch_it_nears(
        self, make_subject: MakeSubject
    ) -> None:
        base = marked(scenes_of(4, 8, speaking=False), 1, key="turn")

        issue = one(insert_anchors(make_subject(covered(base, insert_of("s01", 0)))))

        assert issue.suggested_fix == "Move 'i1' to 4 s of the piece, or give the moment a reason."

    def test_an_insert_is_placed_by_its_anchor_on_the_timeline(
        self, make_subject: MakeSubject
    ) -> None:
        base = marked(scenes_of(4, 8, speaking=False), 1, key="turn")

        # 1 s after the start of s02 is 5 s into the piece, inside the key shot that spans 4 to 12.
        assert insert_anchors(make_subject(covered(base, insert_of("s02", 1)))) == []

    def test_the_issue_says_where_the_insert_starts_and_where_the_nearest_anchor_lies(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(insert_anchors(make_subject(covered(scenes_of(8), insert_of("s01", 5.5)))))

        assert issue.path == "shots[1].at_s"
        assert issue.message == (
            "Insert 'i1' starts at 5.5 s, on no break of the voice, hit of the song or key action."
        )
        assert issue.quote == (
            "shots[].at_s is 5.5 over 's01', so the insert starts at 5.5 s of the piece; the "
            "nearest anchor lies at 3.2 s (a break of the voice), more than 0.5 s away"
        )
        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Move 'i1' to 3.2 s of the piece, or give the moment a reason."
        )

    def test_the_reach_is_that_of_the_family(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        wide = with_floors(shipped_catalog, anchor_s=3)
        edits = covered(scenes_of(8), insert_of("s01", 5.5))

        assert insert_anchors(make_subject(edits, catalog=wide)) == []

    def test_an_insert_with_no_anchor_shot_is_left_to_the_form_rule(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(scenes_of(8), insert_of("nowhere", 5))

        reason = skipped(lambda: insert_anchors(make_subject(edits)))

        assert reason == "the package holds no insert"


class TestThroughTheCommand:
    def test_an_unmet_floor_is_an_error_and_a_stray_insert_a_warning(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(scenes_of(8) | asking("key_moments"))
        _, stray, _ = check_package(covered(scenes_of(8), insert_of("s01", 5.5)) | asking("none"))

        floor = finding_of(report, "SHT-084")
        assert (floor["severity"], floor["tier"], floor["path"]) == (
            "error",
            "reviewed_invariant",
            "shots[0]",
        )
        anchor = finding_of(stray, "SHT-085")
        assert (anchor["severity"], anchor["tier"]) == ("warning", "craft_default")

    def test_a_package_that_meets_its_brief_has_neither_finding(
        self, check_package: CheckPackage
    ) -> None:
        edits = covered(scenes_of(8), insert_of("s01", LINE_END_S)) | asking("key_moments")

        _, report, _ = check_package(edits)

        assert rules_found(report).isdisjoint({"SHT-084", "SHT-085"})
        assert {"plan.insert_floor", "plan.insert_anchors"} <= checks_run(report)

    def test_a_package_without_inserts_skips_the_anchor_check(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(scenes_of(8) | asking("none"))

        assert skipped_because(report)["plan.insert_anchors"] == "the package holds no insert"
