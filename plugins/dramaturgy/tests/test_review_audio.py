"""What the judges of the sound plan read: the facts, voices, beats, shots and sound items."""

from __future__ import annotations

import json
from collections.abc import Mapping

import pytest
from dramakit.review_audio import audio_text
from fixtures_package import MakeDocument


def lines_of(document: Mapping[str, object]) -> list[str]:
    return audio_text(document).splitlines()


class TestTheExamplePackage:
    def test_it_gives_one_line_to_each_fact_voice_beat_shot_and_sound_item(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document()

        assert lines_of(document) == [
            "mode: generated",
            "runtime_s: 16",
            "tone: calm, warm, unhurried",
            "text_mode: visual_first",
            'claims: ["The harbour is generic; no real place is named."]',
            "voice narrator warm, low and unhurried",
            "beat b1 0 8 visual an empty misty harbour becomes a working morning",
            "beat b2 8 16 visual the fisherman leaves the harbour for open water",
            "shot s01 4 ambience",
            "shot s02 4 ambience",
            "shot s03 4 none",
            "shot s04 4 ambience",
            f"narration {json.dumps(document['narration'][0])}",
            f"audio_cues {json.dumps(document['audio_cues'][0])}",
            f"overlays {json.dumps(document['overlays'][0])}",
        ]

    def test_the_text_ends_with_a_line_break(self, make_document: MakeDocument) -> None:
        assert audio_text(make_document()).endswith("\n")


class TestTheBrief:
    def test_a_fact_the_brief_holds_is_a_line_and_one_it_lacks_is_not(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({"brief.wordless": True, "brief.youngest_viewer_age": 9})

        found = lines_of(document)

        assert "wordless: true" in found
        assert "youngest_viewer_age: 9" in found
        assert not any(line.startswith("wordless:") for line in lines_of(make_document()))

    def test_a_list_is_written_as_json_and_a_text_as_it_is(
        self, make_document: MakeDocument
    ) -> None:
        found = lines_of(make_document({"brief.claims": ["Open 8 to 5", "Free parking"]}))

        assert 'claims: ["Open 8 to 5", "Free parking"]' in found

    def test_characters_beyond_ascii_are_not_escaped(self, make_document: MakeDocument) -> None:
        text = "calm \N{EM DASH} not slow"

        assert f"tone: {text}" in lines_of(make_document({"brief.tone": text}))


class TestTheVoices:
    def test_a_character_without_a_voice_has_no_line(self, make_document: MakeDocument) -> None:
        voices = [line for line in lines_of(make_document()) if line.startswith("voice ")]

        assert voices == ["voice narrator warm, low and unhurried"]

    def test_a_voice_without_a_description_says_so(self, make_document: MakeDocument) -> None:
        document = make_document({"characters[1].voice": {"profile": "eleven_v3@1"}})

        assert "voice narrator no description" in lines_of(document)


class TestAPackageStillBeingWritten:
    def test_a_part_that_is_not_there_yet_leaves_no_line(self, make_document: MakeDocument) -> None:
        document = make_document()
        for part in ("characters", "shots", "narration", "audio_cues", "overlays"):
            del document[part]

        assert [line.split()[0] for line in lines_of(document)] == [
            "mode:",
            "runtime_s:",
            "tone:",
            "text_mode:",
            "claims:",
            "beat",
            "beat",
        ]

    def test_a_package_with_nothing_to_read_gives_an_empty_text(self) -> None:
        assert audio_text({}) == ""

    @pytest.mark.parametrize(
        "document",
        [
            pytest.param(
                {"brief": "text", "script": 3, "shots": "none"}, id="parts of other types"
            ),
            pytest.param(
                {"shots": ["s01", 4, None], "narration": {"id": "n"}}, id="items of other types"
            ),
        ],
    )
    def test_a_part_of_the_wrong_type_is_passed_over(self, document: dict[str, object]) -> None:
        assert audio_text(document) == ""

    def test_a_field_an_item_lacks_is_shown_as_a_dash(self) -> None:
        document = {"shots": [{"id": "s01"}], "script": {"beats": [{"id": "b1", "start_s": 0}]}}

        assert lines_of(document) == ["beat b1 0 - - -", "shot s01 - -"]
