"""Captions burned over a face: where each caption is drawn, and the faces found under it."""

from __future__ import annotations

from pathlib import Path

import pytest
from builders import Document, FakeProber, Write, document, facts, shot
from ffkit.assfile import StyleSheet
from ffkit.captionfaces import FaceTools, caption_face_findings, faces_under
from ffkit.captionplaces import CaptionPlaces, Place
from ffkit.errors import FfkitError
from ffkit.manifestcaptions import CaptionBand, caption_bands
from ffkit.plan import Planner
from ffkit.reframe import Frame
from ffkit.reframe_track import Detection

SHORT = "Next"
LONG = "All to practise one game, over and over, through every page of the town"


def caption(cue_id: str, text: str, start: float, end: float) -> Document:
    return {
        "cue_id": cue_id,
        "kind": "caption",
        "text": text,
        "start_s": start,
        "end_s": end,
        "timing_source": "alignment",
    }


def bands_of(
    write_manifest: Write, *cues: Document, places: CaptionPlaces | None = None
) -> list[CaptionBand]:
    doc = document([shot("a", 1, planned_s=2), shot("b", 2, planned_s=2)])
    doc["cues"] = list(cues)
    manifest = write_manifest(doc)
    known = FakeProber(facts("/media/a.mp4", seconds=2), facts("/media/b.mp4", seconds=2))
    return caption_bands(manifest, Planner(known).plan(manifest), StyleSheet.load(), places)


class TestWhereACaptionIsDrawn:
    def test_a_short_caption_is_one_row_ending_at_the_style_margin(
        self, write_manifest: Write
    ) -> None:
        [band] = bands_of(write_manifest, caption("c1", SHORT, 0.5, 1.5))

        assert (band.cue_id, band.shot_id, band.start_s, band.end_s) == ("c1", "a", 0.5, 1.5)
        assert band.bottom == pytest.approx((1920 - 600) / 1920)
        assert band.top == pytest.approx((1920 - 600 - 112 * 1.2 - 14) / 1920)

    def test_a_long_caption_takes_more_rows_upward(self, write_manifest: Write) -> None:
        short, long = bands_of(
            write_manifest, caption("c1", SHORT, 0, 1), caption("c2", LONG, 1, 2)
        )

        assert long.bottom == short.bottom
        assert long.top < short.top

    def test_a_caption_moved_to_the_top_starts_at_the_top_zone(self, write_manifest: Write) -> None:
        places = CaptionPlaces({"b": Place("top")}, {})

        [band] = bands_of(write_manifest, caption("c1", SHORT, 2.5, 3), places=places)

        assert band.shot_id == "b"
        assert band.top == pytest.approx(270 / 1920)


def head(y: float, height: float, kind: str = "face") -> Detection:
    return Detection(1.0, 360.0, y, height, kind)


class FakeFinder:
    def __init__(self, found: list[Detection], has_faces: bool = True) -> None:
        self._found = found
        self._has_faces = has_faces
        self.asked: list[float] = []

    @property
    def has_faces(self) -> bool:
        return self._has_faces

    def find_faces(self, picture: Frame, t: float, scale: float) -> list[Detection]:
        self.asked.append(t)
        return self._found


def tools(finder: FakeFinder) -> FaceTools:
    return FaceTools(finder, lambda video, moment, size: None)


# On a 1080x1920 film faces are searched in a 720x1280 picture, so 0.6 of the height is y 768.
BAND = CaptionBand("c1", "s04", 7.0, 9.0, 0.6, 0.69)


class TestAFaceUnderACaption:
    def test_a_face_reaching_into_the_band_is_flagged_at_the_middle_second(self) -> None:
        finder = FakeFinder([head(740, 80)])

        [found] = faces_under(Path("review.mp4"), (1080, 1920), [BAND], tools(finder))

        assert finder.asked == [8.0]
        assert found.code == "caption_over_face"
        assert found.message.startswith("caption c1 lies over a face at 8.00 s in shot s04")

    def test_a_face_above_the_band_is_left_alone(self) -> None:
        finder = FakeFinder([head(400, 120)])

        assert faces_under(Path("review.mp4"), (1080, 1920), [BAND], tools(finder)) == []

    def test_a_body_guess_is_not_taken_for_a_face(self) -> None:
        finder = FakeFinder([head(800, 80, kind="body")])

        assert faces_under(Path("review.mp4"), (1080, 1920), [BAND], tools(finder)) == []

    def test_no_detector_is_an_error_not_a_pass(self) -> None:
        finder = FakeFinder([], has_faces=False)

        with pytest.raises(FfkitError, match="no face detector"):
            faces_under(Path("review.mp4"), (1080, 1920), [BAND], tools(finder))

    def test_a_film_without_captions_looks_for_nothing(self) -> None:
        assert caption_face_findings(Path("review.mp4"), (1080, 1920), []) == []
