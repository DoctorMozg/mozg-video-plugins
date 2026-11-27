"""The cues of a manifest: captions, texts and titles, timed from the voice, the shot or a range."""

from __future__ import annotations

import pytest
from export_docs import Json, MakeSubject, entry, manifest_of, problem_lines, problems_at

CAPTION = "line_s01"
TIMING = ("shot_id", "start_s", "end_s", "timing_source")


def cue(
    make_subject: MakeSubject, cue_id: str, edits: Json | None = None, base: str = "harbour"
) -> Json:
    return entry(manifest_of(make_subject, edits, base=base), "cues", "cue_id", cue_id)


def timing(found: Json) -> tuple[object, ...]:
    return tuple(found.get(key) for key in TIMING)


def span(first: float, last: float) -> Json:
    return {"overlays[0].range_s": {"start_s": first, "end_s": last}}


class TestCaptionOfAVoice:
    def test_a_caption_that_writes_down_a_line_follows_the_voice_of_the_line(
        self, make_subject: MakeSubject
    ) -> None:
        assert cue(make_subject, CAPTION) == {
            "cue_id": "line_s01",
            "kind": "caption",
            "text": "The harbour wakes before the town does.",
            "shot_id": "s01",
            "stem_id": "narration_s01",
            "speaker_id": "narrator",
            "start_s": 0,
            "end_s": 3.2,
            "timing_source": "estimate",
        }

    def test_a_caption_never_outlasts_its_shot(self, make_subject: MakeSubject) -> None:
        found = cue(make_subject, CAPTION, {"narration[0].est_duration_s": 6})
        assert timing(found) == ("s01", 0, 4, "estimate")

    def test_a_caption_of_the_second_line_starts_when_the_first_ends(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "narration": lambda old: [
                *old,
                {**old[0], "id": "narration_s02", "text": "Gulls answer.", "est_duration_s": 0.5},
            ],
            "overlays": lambda old: [*old, {**old[0], "id": "line_s02", "text": "Gulls answer."}],
        }
        found = cue(make_subject, "line_s02", edits)
        assert (found["stem_id"], found["start_s"], found["end_s"]) == ("narration_s02", 3.2, 3.7)

    def test_a_line_that_starts_later_in_its_shot_has_its_stem_and_caption_start_there(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"narration[0].start_s": 0.6, "narration[0].est_duration_s": 2}
        manifest = manifest_of(make_subject, edits)

        stem = entry(manifest, "stems", "stem_id", "narration_s01")
        found = entry(manifest, "cues", "cue_id", CAPTION)

        assert stem["offset_s"] == 0.6
        assert timing(found) == ("s01", 0.6, 2.6, "estimate")

    def test_the_line_after_a_late_one_follows_its_end(self, make_subject: MakeSubject) -> None:
        edits = {
            "narration[0].start_s": 0.6,
            "narration[0].est_duration_s": 2,
            "narration": lambda old: [
                *old,
                {
                    **{key: value for key, value in old[0].items() if key != "start_s"},
                    "id": "narration_s02",
                    "text": "Gulls answer.",
                    "est_duration_s": 0.5,
                },
            ],
            "overlays": lambda old: [*old, {**old[0], "id": "line_s02", "text": "Gulls answer."}],
        }

        found = cue(make_subject, "line_s02", edits)

        assert (found["start_s"], found["end_s"]) == (2.6, 3.1)

    def test_a_caption_of_a_line_without_an_estimate_keeps_the_shot_but_still_names_the_voice(
        self, make_subject: MakeSubject
    ) -> None:
        found = cue(make_subject, CAPTION, {"narration[0].est_duration_s": None})
        assert timing(found) == ("s01", 0, 4, "shot")
        assert found["stem_id"] == "narration_s01"

    def test_a_caption_with_other_words_than_the_line_is_not_its_caption(
        self, make_subject: MakeSubject
    ) -> None:
        found = cue(make_subject, CAPTION, {"overlays[0].text": "Something else entirely."})
        assert timing(found) == ("s01", 0, 4, "shot")
        assert not {"stem_id", "speaker_id"} & set(found)

    def test_the_same_words_with_other_spacing_are_still_the_line(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"overlays[0].text": "The harbour  wakes before\nthe town does."}
        assert cue(make_subject, CAPTION, edits)["stem_id"] == "narration_s01"

    def test_a_text_that_is_not_a_caption_is_not_tied_to_a_voice(
        self, make_subject: MakeSubject
    ) -> None:
        found = cue(make_subject, CAPTION, {"overlays[0].kind": "on_screen_text"})
        assert found["kind"] == "on_screen_text"
        assert "stem_id" not in found

    def test_a_line_without_a_speaker_gives_the_cue_no_speaker(
        self, make_subject: MakeSubject
    ) -> None:
        found = cue(make_subject, CAPTION, {"narration[0].speaker_ref": None})
        assert "speaker_id" not in found


class TestCueOfAShot:
    def test_a_text_of_a_shot_lasts_as_long_as_the_shot(self, make_subject: MakeSubject) -> None:
        found = cue(make_subject, "label_f01", base="kitchen")
        assert timing(found) == ("f01", 0, 5, "shot")
        assert found["kind"] == "on_screen_text"

    def test_a_range_that_is_exactly_one_shot_is_that_shot(self, make_subject: MakeSubject) -> None:
        found = cue(make_subject, "end_card", base="kitchen")
        assert timing(found) == ("f04", 0, 2, "shot")
        assert found["kind"] == "title"

    def test_a_range_inside_a_shot_counts_from_the_start_of_that_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**span(5, 7), "overlays[0].shot_id": "s02"}
        assert timing(cue(make_subject, CAPTION, edits)) == ("s02", 1, 3, "manual")

    def test_a_range_that_fills_the_shot_it_names_is_timed_by_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        found = cue(make_subject, CAPTION, span(0, 4))
        assert timing(found)[1:] == (0, 3.2, "estimate")

    def test_a_range_a_person_chose_inside_the_shot_keeps_its_times_and_still_names_the_voice(
        self, make_subject: MakeSubject
    ) -> None:
        found = cue(make_subject, CAPTION, span(1, 3))
        assert timing(found) == ("s01", 1, 3, "manual")
        assert found["stem_id"] == "narration_s01"

    @pytest.mark.parametrize(
        ("edits", "first", "last"),
        [
            ({**span(2, 6), "overlays[0].shot_id": "s01"}, 2, 6),
            ({"overlays[0].shot_id": None, **span(13, 14)}, 13, 14),
            ({"overlays[0].shot_id": None, **span(2, 6)}, 2, 6),
            ({"overlays[0].shot_id": None, **span(4, 12)}, 4, 12),
        ],
        ids=["leaves its shot", "no shot, inside one", "no shot, across two", "no shot, three"],
    )
    def test_a_range_that_is_no_shot_and_is_not_inside_the_shot_it_names_stays_on_the_timeline(
        self, make_subject: MakeSubject, edits: Json, first: float, last: float
    ) -> None:
        found = cue(make_subject, CAPTION, edits)
        assert timing(found) == (None, first, last, "manual")


class TestRefusals:
    def test_an_overlay_of_a_shot_the_package_lacks_is_a_problem_at_the_overlay(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"overlays[0].shot_id": "s99"})
        assert problems_at(export, "overlays[0]") == [
            "overlays[0].shot_id: names s99, which is no shot"
        ]

    def test_an_overlay_with_neither_a_shot_nor_a_range_cannot_be_placed(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"overlays[0].shot_id": None})
        assert problem_lines(export) == [
            "overlays[0]: an overlay needs a shot_id or a range_s to be placed"
        ]

    def test_a_text_that_would_last_no_time_is_a_problem_at_the_overlay(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {**span(5, 5), "overlays[0].shot_id": "s02"})
        assert problem_lines(export) == ["overlays[0]: the text would last no time at all"]

    def test_two_overlays_with_one_id_are_a_problem_at_the_second(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"overlays": lambda old: [*old, old[0]]})
        assert problem_lines(export) == [
            "overlays[1]: the id line_s01 is also the id of overlays[0], and each cue takes its own"
        ]

    def test_a_package_without_overlays_has_no_cues_section(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"overlays": []})
        assert "cues" not in export.document
        assert export.counts["cues"] == 0
