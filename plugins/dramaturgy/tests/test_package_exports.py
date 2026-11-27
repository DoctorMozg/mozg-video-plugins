"""PKG-006: the package makes a generation plan and an assembly manifest that fit their schemas."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from dramakit.export_manifest import build_manifest
from dramakit.export_plan import build_plan
from dramakit.export_report import NOTHING_TO_GENERATE
from dramakit.package_exports import CHECKED_AT, EARLIER, exports
from dramakit.subject import Subject, Unavailable
from export_docs import LIP_SYNC, Json, MakeSubject
from footage_docs import cut
from lipsync_docs import FISHERMAN_SPEAKS, lines_added, lip_sync_shot, spoken
from package_docs import music_video, paths, song_of

InRun = Callable[..., Subject]

PLAN = "The generation plan cannot be made from the package: "
MANIFEST = "The assembly manifest cannot be made from the package: "


class TestAPackageThatExports:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_of_the_contract_have_nothing_in_the_way(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert exports(make_subject(base=base)) == []

    def test_a_footage_package_that_generates_nothing_has_no_plan_to_validate(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable) as skipped:
            exports(make_subject({"narration": []}, base="kitchen"))

        assert str(skipped.value) == NOTHING_TO_GENERATE.message

    def test_the_manifest_of_a_package_that_generates_nothing_is_still_judged(
        self, make_subject: MakeSubject
    ) -> None:
        edits: Json = {"narration": [], "overlays[0].shot_id": "s98"}

        (issue,) = exports(make_subject(edits, base="kitchen"))

        assert issue.path == "overlays[0].shot_id"

    def test_a_lip_sync_package_has_nothing_in_the_way(self, make_subject: MakeSubject) -> None:
        assert exports(make_subject(LIP_SYNC)) == []

    def test_the_answer_is_the_same_every_time(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"shots[0].planned_s": 40})
        assert exports(subject) == exports(subject)


class TestAPackageThatDoesNot:
    def test_a_plan_problem_is_a_finding_at_the_place_in_the_package_that_has_to_change(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = exports(make_subject({"brief.music_profile": None}))
        assert issue.path == "brief.music_profile"
        assert issue.message == (
            PLAN + "the brief names no music profile, so the plan cannot compose 1 music cue."
        )

    def test_a_manifest_problem_is_a_finding_at_its_place_too(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = exports(make_subject({"narration[0].shot_id": "s99"}))
        assert issue.path == "narration[0].shot_id"
        assert issue.message == MANIFEST + "names s99, which is no shot."

    def test_a_problem_that_both_documents_have_is_told_once(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"brief.resolution": "4K"})
        assert (
            len(build_plan(subject).problems)
            == len(build_manifest(subject, CHECKED_AT, True).problems)
            == 1
        )
        (issue,) = exports(subject)
        assert issue.message.startswith(PLAN)

    def test_every_fault_is_told_not_only_the_first_and_the_plan_comes_first(
        self, make_subject: MakeSubject
    ) -> None:
        issues = exports(
            make_subject(
                {
                    "narration[0].shot_id": "s99",
                    "brief.music_profile": None,
                    "shots[0].planned_s": 40,
                    "overlays[0].shot_id": "s98",
                }
            )
        )
        assert paths(issues) == [
            "brief.music_profile",
            "shots[0].planned_s",
            "narration[0].shot_id",
            "overlays[0].shot_id",
        ]
        assert [issue.message.startswith(PLAN) for issue in issues] == [True, True, False, False]

    def test_the_quote_says_which_document_failed_and_where(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = exports(make_subject({"narration[0].shot_id": "s99"}))
        assert issue.quote == (
            "the assembly manifest made from the package fails at narration[0].shot_id: "
            "names s99, which is no shot"
        )

    def test_a_package_with_no_shot_cannot_make_a_manifest(self, make_subject: MakeSubject) -> None:
        edits: Json = {"shots": [], "narration": [], "audio_cues": [], "overlays": []}
        issues = exports(make_subject(edits, base="kitchen"))
        assert [(issue.path, issue.message) for issue in issues] == [
            ("shots", MANIFEST + "the package has no shot to put in a manifest.")
        ]

    def test_a_message_that_ends_with_a_full_stop_does_not_get_a_second(
        self, make_subject: MakeSubject
    ) -> None:
        issues = exports(make_subject({"brief.resolution": "4K", "shots[0].planned_s": 40}))
        assert all(not issue.message.endswith("..") for issue in issues)


class TestTheCheckedTime:
    def test_it_is_a_time_the_manifest_contract_takes(self, make_subject: MakeSubject) -> None:
        assert build_manifest(make_subject(), CHECKED_AT, True).ok


EVERY_EARLIER = frozenset(check for check, _ in EARLIER)

# A fault of the package and the place where an export stumbles on it; an earlier check tells it.
VOICELESS: Json = {
    "narration[0].speaker_ref": "fisherman",
    "characters[0].voice": {"profile": "eleven_v3@1"},
}
OTHER_VOICE: Json = {
    "narration[0].speaker_ref": "fisherman",
    "characters[0].voice": {"profile": "other@1", "voice_id": "Rachel"},
}
CYCLE: Json = {
    "assets[0].depends_on": ["fisherman-ref"],
    "assets[1].depends_on": ["harbour-plate"],
}
# A lip-sync shot with no line to speak, in a package where the next shot continues from it.
NO_LINE: Json = {"shots[1].audio_content": "speech_lipsync"}
# The same shot, naming a line that the narrator says in voice-over and that is no line of its own.
LINE_NOT_ITS_OWN: Json = {**NO_LINE, "shots[1].speech_ref": "narration_s01"}
# The same shot with a line of its own that is too short a voice for the generator.
SHORT_LINE: Json = {
    **FISHERMAN_SPEAKS,
    **lip_sync_shot(1, "line_fisherman"),
    **lines_added(spoken("s02", seconds=1.2)),
}
TOLD_EARLIER = [
    pytest.param(
        {"assets[1].depends_on": ["ghost"]}, "harbour", "assets[1].depends_on[0]", id="parent"
    ),
    pytest.param(CYCLE, "harbour", "assets[0].depends_on", id="cycle"),
    pytest.param({"assets": lambda old: [*old, old[0]]}, "harbour", "assets[2]", id="asset id"),
    pytest.param({"assets[0].source": "user"}, "harbour", "assets[0].file", id="no file"),
    pytest.param({"brief.image_profile": None}, "harbour", "brief.image_profile", id="no profile"),
    pytest.param({"brief.image_profile": "nope@1"}, "harbour", "brief.image_profile", id="profile"),
    pytest.param(VOICELESS, "harbour", "characters[0].voice.voice_id", id="voice_id"),
    pytest.param(OTHER_VOICE, "harbour", "characters[0].voice.profile", id="voice profile"),
    pytest.param({"shots[3].id": "s02"}, "harbour", "shots[3]", id="shot id"),
    pytest.param(NO_LINE, "harbour", "shots[1].audio_content", id="line of a lip-sync shot"),
    pytest.param(SHORT_LINE, "harbour", "narration[1].est_duration_s", id="voice too short"),
    pytest.param({"shots[1].order": 1}, "harbour", "shots[1].order", id="order"),
    pytest.param(
        {"shots[2].continuity_from": "s99"}, "harbour", "shots[2].continuity_from", id="continuity"
    ),
    pytest.param({"shots[0].clip_id": "A001_C099"}, "kitchen", "shots[0].clip_id", id="clip"),
    pytest.param({"shots[0].clip_id": None}, "kitchen", "shots[0]", id="footage without a clip"),
    pytest.param({"shots[0].in_s": None}, "kitchen", "shots[0]", id="footage without an in point"),
    pytest.param(
        {"shots[0].out_s": None}, "kitchen", "shots[0]", id="footage without an out point"
    ),
    pytest.param({"narration[0].shot_id": "s99"}, "harbour", "narration[0].shot_id", id="line"),
    pytest.param({"audio_cues[0].shot_id": "s99"}, "harbour", "audio_cues[0].shot_id", id="cue"),
    pytest.param({"overlays[0].shot_id": "s99"}, "harbour", "overlays[0].shot_id", id="overlay"),
    pytest.param(cut(0, 12, 45), "kitchen", "shots[0].out_s", id="out point past the clip"),
    pytest.param(cut(0, 12, 15), "kitchen", "shots[0].out_s", id="stretch shorter than planned"),
    pytest.param(
        {"shots[1].in_s": 1, "shots[1].out_s": 5},
        "harbour",
        "shots[1].out_s",
        id="window past its take",
    ),
    pytest.param(
        {"shots[1].take_from": "s99", "shots[1].in_s": 0, "shots[1].out_s": 4},
        "harbour",
        "shots[1].take_from",
        id="take of no shot",
    ),
    pytest.param(
        {**music_video(song_of(16)), "shots[0].song_sync": True},
        "harbour",
        "shots[0].song_sync",
        id="song to a generator with none",
    ),
]


@pytest.fixture
def in_run(make_subject: MakeSubject) -> InRun:
    def build(edits: Json, base: str, scheduled: frozenset[str] = EVERY_EARLIER) -> Subject:
        return replace(make_subject(edits, base=base), scheduled=scheduled)

    return build


class TestWhatAnEarlierCheckTells:
    @pytest.mark.parametrize(("edits", "base", "path"), TOLD_EARLIER)
    def test_the_export_alone_stumbles_on_the_fault_at_the_place(
        self, make_subject: MakeSubject, edits: Json, base: str, path: str
    ) -> None:
        assert path in paths(exports(make_subject(edits, base=base)))

    @pytest.mark.parametrize(("edits", "base", "path"), TOLD_EARLIER)
    def test_in_a_run_with_the_earlier_checks_the_export_leaves_it_to_them(
        self, in_run: InRun, edits: Json, base: str, path: str
    ) -> None:
        assert path not in paths(exports(in_run(edits, base)))

    @pytest.mark.parametrize(("edits", "base", "path"), TOLD_EARLIER)
    def test_a_run_without_the_earlier_checks_leaves_it_to_the_export(
        self, in_run: InRun, edits: Json, base: str, path: str
    ) -> None:
        assert path in paths(exports(in_run(edits, base, scheduled=frozenset())))

    def test_a_fault_the_earlier_checks_do_not_tell_is_still_the_exports(
        self, in_run: InRun
    ) -> None:
        edits: Json = {"assets[1].depends_on": ["ghost"], "brief.resolution": "4K"}

        assert paths(exports(in_run(edits, "harbour"))) == ["brief.resolution"]

    def test_only_the_earlier_checks_of_the_run_are_left_the_fault(self, in_run: InRun) -> None:
        edits: Json = {"assets[1].depends_on": ["ghost"], "brief.image_profile": "nope@1"}

        issues = exports(in_run(edits, "harbour", frozenset({"package.asset_graph"})))

        assert paths(issues) == ["brief.image_profile"]

    def test_a_package_whose_every_fault_is_told_earlier_still_counts_as_judged(
        self, in_run: InRun
    ) -> None:
        edits: Json = {"narration": [], "overlays[0].shot_id": "s98"}

        assert exports(in_run(edits, "kitchen")) == []

    def test_a_package_that_asks_for_nothing_to_generate_is_still_skipped_in_a_run(
        self, in_run: InRun
    ) -> None:
        with pytest.raises(Unavailable) as skipped:
            exports(in_run({"narration": []}, "kitchen"))

        assert str(skipped.value) == NOTHING_TO_GENERATE.message

    def test_a_fault_at_the_id_of_a_record_covers_the_record_the_export_names(
        self, in_run: InRun
    ) -> None:
        issues = exports(in_run({"shots[3].id": "s02"}, "harbour"))

        assert "shots[3]" not in paths(issues)


class TestWhatAFaultToldEarlierLeavesBehind:
    @pytest.mark.parametrize(
        "edits", [{"shots[3].id": "s02"}, NO_LINE, SHORT_LINE], ids=["id", "line", "short voice"]
    )
    def test_the_shot_given_up_on_is_not_told_again_where_another_shot_continues_from_it(
        self, make_subject: MakeSubject, in_run: InRun, edits: Json
    ) -> None:
        assert "shots[2].continuity_from" in paths(exports(make_subject(edits)))
        assert paths(exports(in_run(edits, "harbour"))) == []

    def test_a_run_without_the_earlier_checks_tells_the_loss_of_the_shot_with_the_fault(
        self, in_run: InRun
    ) -> None:
        issues = exports(in_run(NO_LINE, "harbour", scheduled=frozenset()))

        assert paths(issues) == ["shots[1].audio_content", "shots[2].continuity_from"]

    def test_a_shot_with_a_fault_nobody_told_earlier_is_told_with_the_loss_of_it(
        self, in_run: InRun
    ) -> None:
        issues = exports(in_run(LINE_NOT_ITS_OWN, "harbour"))

        assert paths(issues) == ["shots[1].audio_content", "shots[2].continuity_from"]

    def test_a_line_that_a_second_shot_names_again_is_told_by_the_check_for_that_shot_only(
        self, in_run: InRun
    ) -> None:
        edits: Json = {
            **LINE_NOT_ITS_OWN,
            "shots[2].audio_content": "speech_lipsync",
            "shots[2].speech_ref": "narration_s01",
        }

        issues = exports(in_run(edits, "harbour"))

        assert paths(issues) == ["shots[1].audio_content", "shots[2].continuity_from"]


A_CUT_DOWN: Json = {
    "brief.versions": [{"id": "v6", "runtime_s": 6}],
    "brief.aspects": ["16:9"],
    "versions": [{"id": "v6", "shots": [{"shot_id": "s01"}, {"shot_id": "s04", "out_s": 2}]}],
}


class TestTheVersions:
    def test_every_version_at_every_aspect_is_made(self, make_subject: MakeSubject) -> None:
        assert exports(make_subject(A_CUT_DOWN)) == []

    def test_a_version_s_own_card_without_an_action_is_told_at_the_version(
        self, make_subject: MakeSubject
    ) -> None:
        card = {
            "id": "end6",
            "kind": "end_card",
            "shot_id": "s04",
            "rendered_in": "post",
            "version": "v6",
        }

        issues = exports(make_subject({**A_CUT_DOWN, "overlays": [card]}))

        assert paths(issues) == ["versions[0]", "versions[0]"]
        assert issues[0].message.startswith("The assembly manifest of v6 at 9:16 cannot be made")
