"""How an upload is shown: text for a person, one JSON document for a script, and the notice."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_fetch_docs import CLIP_PROBE, SOUND_PROBE, STILL_PROBE
from falkit.report_json import to_json
from falkit.upload import Uploaded
from falkit.upload_render import (
    NOT_GIVEN,
    Recording,
    public_notice,
    uploaded_document,
    uploaded_text,
)

SHA = "0123456789abcdef" * 4
PUBLIC = "the file is public: anyone who has its address can download it"
FILE_URL = "https://v3.fal.media/files/zebra/clip.mp4"


def an_upload(**changes: object) -> Uploaded:
    fields: dict[str, object] = {
        "path": Path("/work/in/clip.mp4"),
        "size": 20480,
        "sha256": SHA,
        "status": 200,
        "host": "v3.fal.media",
        "probe": CLIP_PROBE,
    }
    return Uploaded(**(fields | changes))  # type: ignore[arg-type]


class TestTheText:
    def test_a_clip_is_shown_with_what_it_holds_and_where_it_went(self) -> None:
        assert uploaded_text(an_upload()) == (
            "uploaded  /work/in/clip.mp4\n"
            f"          1.00 s, 128x72, 24 fps, with sound, 20480 bytes, sha256 {SHA}\n"
            "          sent to v3.fal.media; the server answered 200\n"
        )

    @pytest.mark.parametrize(
        ("probe", "described"),
        [
            (SOUND_PROBE, "1.00 s, with sound"),
            (STILL_PROBE, "64x48, no sound"),
        ],
    )
    def test_a_sound_and_a_picture_are_described_by_what_they_have(
        self, probe: object, described: str
    ) -> None:
        second = uploaded_text(an_upload(probe=probe)).splitlines()[1]

        assert second == f"          {described}, 20480 bytes, sha256 {SHA}"

    def test_the_whole_digest_is_shown_so_that_a_file_can_be_told_from_another(self) -> None:
        assert f"sha256 {SHA}\n" in uploaded_text(an_upload())

    def test_an_address_that_was_recorded_is_shown_under_the_answer(self) -> None:
        text = uploaded_text(an_upload(), Recording(FILE_URL, recorded=True))

        assert text.splitlines()[-1] == f"recorded  {FILE_URL}"
        assert len(text.splitlines()) == 4

    @pytest.mark.parametrize("recording", [NOT_GIVEN, Recording(FILE_URL)], ids=["none", "failed"])
    def test_an_address_that_was_not_recorded_is_not_shown_as_recorded(
        self, recording: Recording
    ) -> None:
        assert "recorded" not in uploaded_text(an_upload(), recording)

    @pytest.mark.parametrize("status", [200, 201, 204])
    def test_the_answer_of_the_server_is_shown_as_it_was(self, status: int) -> None:
        assert f"the server answered {status}\n" in uploaded_text(an_upload(status=status))

    def test_a_path_cannot_steer_the_terminal(self) -> None:
        text = uploaded_text(an_upload(path=Path("/work/evil\n\x1b[31mred.mp4")))

        assert text.splitlines()[0] == "uploaded  /work/evil ?[31mred.mp4"
        assert len(text.splitlines()) == 3

    @pytest.mark.parametrize(
        ("junk", "shown"), [(None, "None"), ("clip.mp4", "'clip.mp4'"), (5, "5")]
    )
    def test_only_an_upload_is_shown(self, junk: object, shown: str) -> None:
        with pytest.raises(ValueError, match=rf"^uploaded must be an Uploaded, got {shown}$"):
            uploaded_text(junk)  # type: ignore[arg-type]


class TestTheDocument:
    def test_it_holds_everything_a_script_needs(self) -> None:
        assert uploaded_document(an_upload(), None) == {
            "path": "/work/in/clip.mp4",
            "bytes": 20480,
            "sha256": SHA,
            "host": "v3.fal.media",
            "status": 200,
            "probe": {
                "duration_s": 1.0,
                "frames": 24,
                "width": 128,
                "height": 72,
                "fps": 24.0,
                "has_audio": True,
                "video_codec": "h264",
                "audio_codec": "aac",
            },
            "public": True,
            "expires_in_s": None,
            "notice": f"{PUBLIC}, and fal documents no expiry for a prepared upload",
            "file_url": None,
            "recorded": False,
        }

    @pytest.mark.parametrize(
        ("recording", "recorded"),
        [(Recording(FILE_URL, recorded=True), True), (Recording(FILE_URL), False)],
        ids=["recorded", "failed"],
    )
    def test_the_address_that_was_given_is_carried_with_whether_it_was_recorded(
        self, recording: Recording, recorded: bool
    ) -> None:
        document = uploaded_document(an_upload(), None, recording)

        assert (document["file_url"], document["recorded"]) == (FILE_URL, recorded)

    def test_the_whole_digest_is_kept(self) -> None:
        assert uploaded_document(an_upload(), None)["sha256"] == SHA

    def test_the_expiry_the_caller_stated_is_carried_and_named_in_the_notice(self) -> None:
        document = uploaded_document(an_upload(), 86400)

        assert document["expires_in_s"] == 86400
        assert document["notice"] == (
            f"{PUBLIC}, until it expires 86400 s after the upload (as stated with --expires-in)"
        )

    def test_it_is_valid_json_that_reads_back_the_same(self) -> None:
        document = uploaded_document(an_upload(), 60)

        assert json.loads(to_json(document)) == document

    @pytest.mark.parametrize("expires_in", [0, -1, 1.5, "86400", True])
    def test_an_expiry_is_a_whole_number_of_seconds_above_zero(self, expires_in: object) -> None:
        with pytest.raises(ValueError, match="expires_in must be a whole number, 1 or more"):
            uploaded_document(an_upload(), expires_in)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("junk", "shown"), [(None, "None"), ("clip.mp4", "'clip.mp4'"), (5, "5")]
    )
    def test_only_an_upload_is_described(self, junk: object, shown: str) -> None:
        with pytest.raises(ValueError, match=rf"^uploaded must be an Uploaded, got {shown}$"):
            uploaded_document(junk, None)  # type: ignore[arg-type]

    @pytest.mark.parametrize("status", [200, 201, 204])
    def test_the_answer_of_the_server_is_carried_as_it_was(self, status: int) -> None:
        assert uploaded_document(an_upload(status=status), None)["status"] == status


class TestWhatCameOfTheAddress:
    def test_no_address_was_given_by_default(self) -> None:
        assert (NOT_GIVEN.file_url, NOT_GIVEN.recorded_url, NOT_GIVEN.failed) == (None, None, False)

    def test_an_address_that_was_recorded_is_its_own_recorded_address(self) -> None:
        recording = Recording(FILE_URL, recorded=True)

        assert (recording.recorded_url, recording.failed) == (FILE_URL, False)

    def test_an_address_that_was_given_and_not_recorded_is_a_failure(self) -> None:
        recording = Recording(FILE_URL)

        assert (recording.recorded_url, recording.failed) == (None, True)

    def test_an_address_cannot_be_recorded_without_being_given(self) -> None:
        with pytest.raises(ValueError, match=r"^an address that was recorded must be given$"):
            Recording(None, recorded=True)


class TestTheNotice:
    def test_without_an_expiry_it_says_that_fal_documents_none(self) -> None:
        assert public_notice(None) == (
            f"{PUBLIC}, and fal documents no expiry for a prepared upload"
        )

    def test_with_an_expiry_it_names_the_seconds_and_who_said_so(self) -> None:
        assert public_notice(3600) == (
            f"{PUBLIC}, until it expires 3600 s after the upload (as stated with --expires-in)"
        )

    def test_one_second_is_the_least_that_can_be_stated(self) -> None:
        assert "expires 1 s after" in public_notice(1)
        with pytest.raises(ValueError, match="expires_in must be a whole number"):
            public_notice(0)

    @pytest.mark.parametrize("expires_in", [None, 1, 86400])
    def test_it_is_one_line(self, expires_in: int | None) -> None:
        assert "\n" not in public_notice(expires_in)
