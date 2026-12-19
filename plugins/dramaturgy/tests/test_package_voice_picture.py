"""SHT-038: a lip-sync shot sends a picture or a video with its voice where the generator asks."""

from __future__ import annotations

from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.package_voice_picture import voice_picture
from fixtures_package import CheckPackage
from issue_docs import one, paths, skipped
from look_docs import TOWN, look_plate, looks_of
from package_docs import Json, MakeSubject

LIP_SYNC = "speech_lipsync"
NO_LIP_SYNC_SHOT = "no generated shot of the package is a lip-sync shot"
NO_GENERATED_SHOT = "no shot of the package is generated"

# The fisherman speaks to the camera in s02, which cuts in; s03 then continues from the end of s02.
FISHERMAN_SPEAKS: Json = {"shots[1].audio_content": LIP_SYNC}
NO_PLATES: Json = {"assets": []}
CONTINUING_SHOT_SPEAKS: Json = {"shots[2].audio_content": LIP_SYNC}


def wearing_town(*shots: int) -> Json:
    """The edit that has the fisherman wear the town look in these shots, and no plate but its."""
    return {
        **looks_of(TOWN),
        "assets": lambda _: [look_plate(TOWN, depends_on=[])],
        **{f"shots[{each}].looks": ["fisherman-town"] for each in shots},
    }


def only_plates_of(*subjects: str) -> Json:
    """The edit that leaves the assets showing these subjects and none other."""
    return {
        "assets": lambda old: [
            {**asset, "depends_on": []} for asset in old if asset["subject_id"] in subjects
        ]
    }


class TestTheExamples:
    def test_the_generated_example_plans_no_lip_sync_shot_so_it_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: voice_picture(make_subject())) == NO_LIP_SYNC_SHOT

    def test_a_footage_piece_has_no_generated_shot_to_judge(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: voice_picture(make_subject(base="kitchen"))) == NO_GENERATED_SHOT

    def test_a_lip_sync_shot_the_generator_does_not_make_is_not_judged(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {"shots[1].origin": "footage", **FISHERMAN_SPEAKS, **NO_PLATES},
        )

        assert skipped(lambda: voice_picture(subject)) == NO_LIP_SYNC_SHOT


class TestWhatGoesWithTheVoice:
    def test_the_plate_of_the_speaker_goes_with_it(self, make_subject: MakeSubject) -> None:
        assert voice_picture(make_subject(FISHERMAN_SPEAKS)) == []

    def test_the_plate_of_the_speaker_alone_is_enough(self, make_subject: MakeSubject) -> None:
        subject = make_subject({**FISHERMAN_SPEAKS, **only_plates_of("fisherman")})

        assert voice_picture(subject) == []

    def test_the_plate_of_the_place_alone_is_a_picture_too(self, make_subject: MakeSubject) -> None:
        subject = make_subject({**FISHERMAN_SPEAKS, **only_plates_of("harbour")})

        assert voice_picture(subject) == []

    def test_a_plate_of_nobody_in_the_shot_is_no_picture_to_send(
        self, make_subject: MakeSubject
    ) -> None:
        edits: Json = {**FISHERMAN_SPEAKS, "shots[1].characters": [], "scenes[0].location_id": None}

        assert paths(voice_picture(make_subject(edits))) == ["shots[1].audio_content"]

    def test_a_speaker_the_shot_does_not_list_has_no_plate_to_send(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**FISHERMAN_SPEAKS, **only_plates_of("fisherman"), "shots[1].characters": []}

        assert paths(voice_picture(make_subject(edits))) == ["shots[1].audio_content"]

    def test_the_end_of_the_generated_shot_before_goes_with_it(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**CONTINUING_SHOT_SPEAKS, **NO_PLATES})

        assert voice_picture(subject) == []


class TestThePlateOfALook:
    def test_the_plate_of_a_look_the_shot_names_goes_with_the_voice(
        self, make_subject: MakeSubject
    ) -> None:
        assert voice_picture(make_subject({**FISHERMAN_SPEAKS, **wearing_town(1)})) == []

    def test_a_photo_of_the_look_that_was_supplied_goes_with_it_too(
        self, make_subject: MakeSubject
    ) -> None:
        photo = {"assets": lambda _: [look_plate(TOWN, source="user", depends_on=[], brief=None)]}

        assert voice_picture(make_subject({**FISHERMAN_SPEAKS, **wearing_town(1), **photo})) == []

    def test_a_look_the_shot_does_not_name_is_no_picture_to_send(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**FISHERMAN_SPEAKS, **wearing_town(2)}

        assert paths(voice_picture(make_subject(edits))) == ["shots[1].audio_content"]

    def test_a_look_that_has_no_plate_sends_nothing(self, make_subject: MakeSubject) -> None:
        edits = {**FISHERMAN_SPEAKS, **wearing_town(1), **NO_PLATES}

        assert paths(voice_picture(make_subject(edits))) == ["shots[1].audio_content"]

    def test_the_look_of_a_wearer_the_shot_does_not_place_still_goes_with_the_voice(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**FISHERMAN_SPEAKS, **wearing_town(1), "shots[1].characters": []}

        assert voice_picture(make_subject(edits)) == []


class TestAClipThatIsNotThere:
    def test_a_continuous_shot_that_names_no_shot_has_no_clip_to_continue(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**CONTINUING_SHOT_SPEAKS, **NO_PLATES, "shots[2].continuity_from": None}

        assert paths(voice_picture(make_subject(edits))) == ["shots[2].audio_content"]

    def test_a_continuous_shot_that_names_a_shot_the_package_lacks(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**CONTINUING_SHOT_SPEAKS, **NO_PLATES, "shots[2].continuity_from": "s99"}

        assert paths(voice_picture(make_subject(edits))) == ["shots[2].audio_content"]

    def test_the_shot_before_is_no_clip_when_the_generator_does_not_make_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**CONTINUING_SHOT_SPEAKS, **NO_PLATES, "shots[1].origin": "footage"}

        assert paths(voice_picture(make_subject(edits))) == ["shots[2].audio_content"]

    def test_a_shot_that_cuts_takes_no_end_of_the_shot_it_names(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**CONTINUING_SHOT_SPEAKS, **NO_PLATES, "shots[2].transition": "cut"}

        assert paths(voice_picture(make_subject(edits))) == ["shots[2].audio_content"]


class TestWhatItFinds:
    def test_a_voice_alone_is_a_finding_that_names_the_guide_the_fix_and_the_waiver(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(voice_picture(make_subject({**FISHERMAN_SPEAKS, **NO_PLATES})))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind) == (
            "shots[1].audio_content",
            "Shot 's02' is a lip-sync shot that sends its voice with no picture or video beside "
            "it; the guide of seedance-2.5@1 asks for one and later vendor pages no longer say so.",
            "shots[1].audio_content is speech_lipsync, no asset shows a subject of the shot, and "
            "the shot continues no generated clip; seedance-2.5@1 has audio_needs_reference true",
            FixKind.CREATIVE,
        )
        assert issue.suggested_fix == (
            "Send the plate of the speaker: list the speaker in the characters of the shot and "
            "give the speaker an asset, or continue the shot from a generated one. "
            "If the voice renders well alone, waive this with a reason."
        )

    def test_each_shot_with_a_voice_alone_is_one_finding_in_the_order_of_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**FISHERMAN_SPEAKS, "shots[3].audio_content": LIP_SYNC, **NO_PLATES}

        assert paths(voice_picture(make_subject(edits))) == [
            "shots[1].audio_content",
            "shots[3].audio_content",
        ]

    def test_only_the_shot_with_no_picture_is_a_finding(self, make_subject: MakeSubject) -> None:
        edits = {
            **FISHERMAN_SPEAKS,
            "shots[3].audio_content": LIP_SYNC,
            **only_plates_of("fisherman"),
        }

        assert paths(voice_picture(make_subject(edits))) == ["shots[3].audio_content"]


class TestWhenTheGeneratorNeedsNoPicture:
    def test_a_generator_that_takes_a_voice_alone_holds_every_shot(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        alone = with_generator(shipped_catalog, audio_needs_reference=False)
        subject = make_subject({**FISHERMAN_SPEAKS, **NO_PLATES}, catalog=alone)

        assert voice_picture(subject) == []


class TestThroughTheCommand:
    def test_a_voice_alone_is_a_warning_of_the_shots_skill(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package({**FISHERMAN_SPEAKS, **NO_PLATES}, argv=["--group", "package"])

        found = [
            (each["rule"], each["path"], each["severity"], each["skill"])
            for each in report["findings"]
            if each["rule"] == "SHT-038"
        ]
        assert found == [("SHT-038", "shots[1].audio_content", "warning", "drama-shots")]
