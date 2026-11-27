"""The caption cues of a bound manifest, written as the ASS file the render burns in."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from builders import Document, FakeProber, Write, document, facts, shot
from ffkit.assfile import StyleSheet
from ffkit.captionplaces import PlacesError, load_places
from ffkit.errors import FfkitError, ManifestError
from ffkit.fonts import FONTS_DIR
from ffkit.manifest import Manifest
from ffkit.manifestcaptions import burned_captions, caption_script
from ffkit.plan import Planner, RenderPlan

LINE = "Deep in the server's paper town,"


def caption(cue_id: str, text: str, start: float, end: float, **fields: object) -> Document:
    return {
        "cue_id": cue_id,
        "kind": "caption",
        "text": text,
        "start_s": start,
        "end_s": end,
        "timing_source": "alignment",
        **fields,
    }


def film(*cues: Document) -> Document:
    doc = document([shot("a", 1, planned_s=2), shot("b", 2, planned_s=2)])
    doc["cues"] = list(cues)
    return doc


def planned(write_manifest: Write, doc: Document) -> tuple[RenderPlan, Manifest]:
    manifest = write_manifest(doc)
    known = FakeProber(facts("/media/a.mp4", seconds=2), facts("/media/b.mp4", seconds=2))
    return Planner(known).plan(manifest), manifest


def events(script: str) -> list[str]:
    return [line for line in script.splitlines() if line.startswith("Dialogue:")]


class TestTheScript:
    def test_each_cue_is_one_event_in_the_caption_style_on_the_timeline(
        self, write_manifest: Write
    ) -> None:
        plan, manifest = planned(write_manifest, film(caption("c1", LINE, 0.5, 1.75)))

        script = caption_script(manifest, plan, StyleSheet.load())

        assert script is not None
        assert events(script) == [
            "Dialogue: 0,0:00:00.50,0:00:01.75,caption,,0,0,0,,DEEP IN THE SERVER'S PAPER TOWN"
        ]

    def test_a_cue_on_a_shot_counts_from_the_start_of_that_shot(
        self, write_manifest: Write
    ) -> None:
        doc = film(caption("c1", "Later", 0.25, 1.0, shot_id="b"))
        plan, manifest = planned(write_manifest, doc)

        script = caption_script(manifest, plan, StyleSheet.load())

        assert script is not None
        assert events(script)[0].startswith("Dialogue: 0,0:00:02.25,0:00:03.00,caption")

    def test_braces_and_backslashes_cannot_open_an_override(self, write_manifest: Write) -> None:
        doc = film(caption("c1", r"a {b} c\N d", 0, 1))
        plan, manifest = planned(write_manifest, doc)

        script = caption_script(manifest, plan, StyleSheet.load())

        assert script is not None
        assert events(script)[0].endswith(",A (B) C/N D")

    @pytest.mark.parametrize(
        ("text", "burned"),
        [
            ('not "saying the same thing".', 'NOT "SAYING THE SAME THING"'),
            ('"about the same thing",', "ABOUT THE SAME THING"),
            ("say (twice).", "SAY (TWICE)"),
            ('say "(twice)".', 'SAY "(TWICE)"'),
            ("\u201cthe map\u201d, she said.", "\u201cTHE MAP\u201d, SHE SAID"),
            ('"here", she said.', '"HERE", SHE SAID'),
            ("it's mine.", "IT'S MINE"),
            ("100%.", "100%"),
            ("Billing, 96%.", "BILLING, 96%"),
            ("($5 off)", "$5 OFF"),
            ("50 per cent!", "50 PER CENT"),
        ],
        ids=[
            "closing-quote",
            "whole-line-quoted",
            "bracket",
            "nested",
            "curly-opening",
            "straight-opening",
            "apostrophe",
            "percent",
            "percent-after-words",
            "currency-in-whole-line-brackets",
            "no-number-sign",
        ],
    )
    def test_edge_punctuation_goes_but_a_quote_or_bracket_keeps_its_partner(
        self, write_manifest: Write, text: str, burned: str
    ) -> None:
        plan, manifest = planned(write_manifest, film(caption("c1", text, 0, 1)))

        script = caption_script(manifest, plan, StyleSheet.load())

        assert script is not None
        assert events(script)[0].endswith("," + burned)

    def test_a_manifest_without_captions_has_no_script(self, write_manifest: Write) -> None:
        plan, manifest = planned(write_manifest, film())

        assert caption_script(manifest, plan, StyleSheet.load()) is None

    def test_a_cue_that_ends_before_it_starts_is_refused_naming_it(
        self, write_manifest: Write
    ) -> None:
        with pytest.raises(ManifestError, match=r"cues\[0\].*end_s 1 must come after start_s 2"):
            write_manifest(film(caption("c1", LINE, 2, 1)))


class TestTheFile:
    def test_it_is_written_once_and_a_second_render_uses_the_same_file(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        plan, manifest = planned(write_manifest, film(caption("c1", LINE, 0, 1)))
        folder = tmp_path / "cache"

        first = burned_captions(manifest, plan, folder)
        second = burned_captions(manifest, plan, folder)

        assert first is not None
        assert first == second
        assert first.fonts_dir == FONTS_DIR
        assert [each.name for each in folder.iterdir()] == [first.file.name]

    def test_other_words_get_a_file_of_their_own(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        plan, manifest = planned(write_manifest, film(caption("c1", LINE, 0, 1)))
        other_plan, other = planned(write_manifest, film(caption("c1", "Other words", 0, 1)))

        first = burned_captions(manifest, plan, tmp_path)
        second = burned_captions(other, other_plan, tmp_path)

        assert first is not None
        assert second is not None
        assert first.file != second.file


def places_file(tmp_path: Path, document: object) -> Path:
    path = tmp_path / "places.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


class TestTheirPlaces:
    def test_a_shot_entry_moves_the_cues_on_screen_in_that_shot_to_the_top_zone(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        plan, manifest = planned(
            write_manifest, film(caption("c1", "Early", 0, 1), caption("c2", "Late", 2.5, 3))
        )
        places = load_places(places_file(tmp_path, {"shots": {"b": {"position": "top"}}}), manifest)

        script = caption_script(manifest, plan, StyleSheet.load(), places)

        assert script is not None
        early, late = events(script)
        assert early.endswith(",caption,,0,0,0,,EARLY")
        top = StyleSheet.load().safe_zones["title_top_third"].margin_v
        assert late.endswith(f",caption,,0,0,{top},,{{\\an8}}LATE")

    def test_a_cue_entry_wins_over_its_shot_and_keeps_its_own_margin(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        plan, manifest = planned(write_manifest, film(caption("c1", "Moved", 0.25, 1, shot_id="b")))
        document = {
            "shots": {"b": {"position": "top"}},
            "cues": {"c1": {"position": "bottom", "margin_v": 900}},
        }
        places = load_places(places_file(tmp_path, document), manifest)

        script = caption_script(manifest, plan, StyleSheet.load(), places)

        assert script is not None
        assert events(script)[0].endswith(",caption,,0,0,900,,{\\an2}MOVED")

    def test_a_margin_off_the_frame_is_refused(self, write_manifest: Write, tmp_path: Path) -> None:
        plan, manifest = planned(write_manifest, film(caption("c1", LINE, 0, 1)))
        path = places_file(tmp_path, {"cues": {"c1": {"position": "top", "margin_v": 5000}}})

        with pytest.raises(FfkitError, match="margin_v of 5000 is off a frame 1920 high"):
            caption_script(manifest, plan, StyleSheet.load(), load_places(path, manifest))

    @pytest.mark.parametrize(
        ("document", "message"),
        [
            ({"shots": {"zz": {"position": "top"}}}, "the manifest has no shot zz"),
            ({"cues": {"c9": {"position": "top"}}}, "the manifest has no cue c9"),
            ({"cues": {"c1": {"position": "middle"}}}, "position must be top or bottom"),
            ({"cues": {"c1": {"margin_v": 1.5}}}, "margin_v must be whole pixels"),
            ({"cues": {"c1": {"margin_v": -1}}}, "margin_v must be 0 or more"),
            ({"cues": {"c1": {"pos": "top"}}}, "unknown field"),
            ({"shot": {}}, "unknown key"),
        ],
    )
    def test_a_file_that_names_what_is_not_there_is_refused(
        self, write_manifest: Write, tmp_path: Path, document: object, message: str
    ) -> None:
        manifest = write_manifest(film(caption("c1", LINE, 0, 1)))

        with pytest.raises(PlacesError, match=message):
            load_places(places_file(tmp_path, document), manifest)

    def test_a_manifest_without_captions_has_nothing_to_place(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        manifest = write_manifest(film())

        with pytest.raises(PlacesError, match="no caption cues to place"):
            load_places(places_file(tmp_path, {}), manifest)
