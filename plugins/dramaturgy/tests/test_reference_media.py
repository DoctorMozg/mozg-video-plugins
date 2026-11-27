"""What a shot would send as references, told from the package, and the exporter's own word."""

from __future__ import annotations

import pytest
from dramakit.reference_media import reference_sources, request_task
from export_docs import LIP_SYNC, SUPPLIED_PLATE, Json, MakeSubject, plan_of, request
from frame_docs import FRAME_ASSET, ON_FRAME, WITH_FRAME
from look_docs import LOOKS, TOWN, with_plate

TOWN_IN_S02: Json = {**LOOKS, "shots[1].looks": [TOWN["id"]]}


def sources(make_subject: MakeSubject, shot_id: str, edits: Json | None = None) -> list[str]:
    subject = make_subject(edits)
    shot = subject.package.shot(shot_id)
    assert shot is not None
    return reference_sources(subject.package, shot, subject.generator)


class TestWhatAShotSends:
    def test_a_shot_in_a_place_with_a_plate_sends_the_plate_of_the_place(
        self, make_subject: MakeSubject
    ) -> None:
        assert sources(make_subject, "s01") == ["the plate of harbour"]

    def test_a_source_photo_of_the_place_is_no_reference(self, make_subject: MakeSubject) -> None:
        photo = {"assets[0].kind": "source photo", **SUPPLIED_PLATE}

        assert sources(make_subject, "s01", photo) == []

    def test_a_character_and_a_prop_send_their_plates_after_the_place(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"assets": lambda old: [*old, {**old[1], "id": "boat-ref", "subject_id": "boat"}]}

        assert sources(make_subject, "s03", edits)[:3] == [
            "the plate of harbour",
            "the plate of fisherman",
            "the plate of boat",
        ]

    def test_a_continuous_shot_sends_the_end_of_the_clip_before_it(
        self, make_subject: MakeSubject
    ) -> None:
        assert sources(make_subject, "s03")[-1] == "the end of the clip before it"

    def test_a_lip_sync_shot_sends_the_voice_of_its_line(self, make_subject: MakeSubject) -> None:
        assert sources(make_subject, "s02", LIP_SYNC)[-1] == "the voice of its lip-sync line"

    def test_a_shot_in_a_look_sends_the_plate_of_the_look_in_place_of_its_wearer(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**TOWN_IN_S02, **with_plate(TOWN)}

        assert sources(make_subject, "s02", edits) == [
            "the plate of harbour",
            f"the plate of {TOWN['id']}",
        ]

    def test_a_look_with_no_plate_sends_the_plate_of_its_wearer(
        self, make_subject: MakeSubject
    ) -> None:
        assert sources(make_subject, "s02", TOWN_IN_S02) == [
            "the plate of harbour",
            "the plate of fisherman",
        ]

    def test_a_plate_the_user_supplies_as_a_file_is_a_reference_too(
        self, make_subject: MakeSubject
    ) -> None:
        assert sources(make_subject, "s01", SUPPLIED_PLATE) == ["the plate of harbour"]

    def test_an_asset_the_user_names_with_no_file_is_no_picture_to_send(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"assets[0].source": "user", "assets[0].file": None}

        assert sources(make_subject, "s01", edits) == []

    def test_a_shot_whose_subjects_have_no_plate_sends_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        assert sources(make_subject, "s01", {"assets": []}) == []


H3: Json = {"brief.generator_profile": "h3-max@1", "brief.resolution": "768p"}


def task_of(make_subject: MakeSubject, shot_id: str, edits: Json | None = None) -> str:
    subject = make_subject(edits)
    shot = subject.package.shot(shot_id)
    assert shot is not None
    return request_task(subject.package, shot, subject.generator)


class TestAFirstFrameAndAVoiceSentAsTargetAudio:
    def test_a_shot_that_opens_on_a_frame_sends_no_reference_at_all(
        self, make_subject: MakeSubject
    ) -> None:
        assert sources(make_subject, "s02", ON_FRAME) == []

    def test_a_frame_is_no_plate_of_the_subject_it_names(self, make_subject: MakeSubject) -> None:
        frame = {**FRAME_ASSET, "subject_id": "harbour"}
        edits = {"assets": lambda old: [*old, frame]}

        assert sources(make_subject, "s03", edits) == [
            "the plate of harbour",
            "the plate of fisherman",
            "the end of the clip before it",
        ]

    def test_a_voice_is_a_reference_where_the_generator_speaks(
        self, make_subject: MakeSubject
    ) -> None:
        assert "the voice of its lip-sync line" in sources(make_subject, "s02", LIP_SYNC)

    def test_a_voice_is_no_reference_where_it_goes_as_target_audio(
        self, make_subject: MakeSubject
    ) -> None:
        assert sources(make_subject, "s02", {**LIP_SYNC, **H3}) == [
            "the plate of harbour",
            "the plate of fisherman",
        ]

    @pytest.mark.parametrize(
        ("shot_id", "edits", "task"),
        [
            pytest.param("s02", {}, "reference_to_video", id="a shot with plates"),
            pytest.param("s02", {"assets": []}, "text_to_video", id="a shot with none"),
            pytest.param("s02", ON_FRAME, "image_to_video", id="a shot on a frame"),
            pytest.param("s03", ON_FRAME, "reference_to_video", id="another shot, not on it"),
        ],
    )
    def test_the_task_follows_the_first_frame_then_the_references(
        self, make_subject: MakeSubject, shot_id: str, edits: Json, task: str
    ) -> None:
        assert task_of(make_subject, shot_id, edits) == task


# The harbour example under edits that change what its shots send; every shot is compared.
EXPORTS: dict[str, Json] = {
    "as it is": {},
    "no plates": {"assets": []},
    "only the place is drawn": {"assets": lambda old: old[:1]},
    "a plate the user supplies": SUPPLIED_PLATE,
    "a lip-sync shot": LIP_SYNC,
    "a look with a plate": {**TOWN_IN_S02, **with_plate(TOWN)},
    "a look with none": TOWN_IN_S02,
    "a shot on a frame": ON_FRAME,
    "a frame beside a continuation": {**WITH_FRAME, "shots[3].first_frame": "frame-1"},
}
# The same shots on a generator that takes the voice as target audio and writes its own seconds.
H3_EXPORTS: dict[str, Json] = {
    "as it is": H3,
    "no plates": {**H3, "assets": []},
    "a lip-sync shot with no plate": {**H3, **LIP_SYNC, "assets": []},
    "a lip-sync shot on a frame": {**H3, **ON_FRAME, **LIP_SYNC},
}


class TestTheExporterAgrees:
    @pytest.mark.parametrize("edits", EXPORTS.values(), ids=list(EXPORTS))
    @pytest.mark.parametrize("shot_id", ["s01", "s02", "s03", "s04"])
    def test_a_shot_has_sources_exactly_when_the_exporter_sends_it_to_the_reference_endpoint(
        self, make_subject: MakeSubject, edits: Json, shot_id: str
    ) -> None:
        endpoint = str(request(plan_of(make_subject, edits), shot_id)["endpoint"])

        assert bool(sources(make_subject, shot_id, edits)) == endpoint.endswith(
            "reference-to-video"
        )

    @pytest.mark.parametrize("edits", H3_EXPORTS.values(), ids=list(H3_EXPORTS))
    @pytest.mark.parametrize("shot_id", ["s01", "s02", "s03", "s04"])
    def test_the_task_of_a_shot_is_the_endpoint_the_exporter_sends_it_to(
        self, make_subject: MakeSubject, edits: Json, shot_id: str
    ) -> None:
        sent = request(plan_of(make_subject, edits), shot_id)

        endpoint = make_subject(edits).generator.endpoints.of(task_of(make_subject, shot_id, edits))
        assert sent["endpoint"] == endpoint
