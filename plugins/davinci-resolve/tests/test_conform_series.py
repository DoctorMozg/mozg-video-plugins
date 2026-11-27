"""`dvr-conform plan` of an episode of a series: the intro opens the pictures, the outro closes
them, everything of the main line moves by the intro's length, and the series' files are checked
by hash."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from conform_docs import FPS, Rig, finding_codes, finding_of, video_facts
from dvrkit.conform_files import sha256_of_file
from dvrkit.conform_model import ConformPlan, PlanFormatError
from dvrkit.conform_values import SERIES_INTRO, SERIES_OUTRO, PlannedLook
from manifest_docs import Doc, cue, manifest, write_media

LUT = b"LUT_3D_SIZE 2\n0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n"
INTRO_S = 2.0
OUTRO_S = 3.0
LEAD = round(INTRO_S * FPS)


def clip(rig: Rig, name: str, seconds: float) -> Doc:
    """A finished series clip of exactly `seconds`, with its sound."""
    frames = round(seconds * FPS)
    digest = rig.file(name, video_facts(rig.path(name), frames))
    return {"file": name, "sha256": digest, "length_s": seconds}


def series(rig: Rig, *, intro: bool = True, outro: bool = True, look: str | None = "lut") -> Doc:
    """The series block with its files written; `look` is the look's kind, or None for none."""
    block: Doc = {"series_id": "harbour-mornings", "episode": 2}
    if intro:
        block["intro"] = clip(rig, "series/intro.mov", INTRO_S)
    if outro:
        block["outro"] = clip(rig, "series/outro.mov", OUTRO_S)
    if look is not None:
        digest = write_media(rig.folder, "series/look.cube", LUT)
        block["look"] = {"file": "series/look.cube", "sha256": digest, "kind": look}
    return block


def with_series(document: Doc, block: Doc) -> Doc:
    cast("Doc", document["project"])["series"] = block
    return document


def main_line(rig: Rig) -> Doc:
    """Two shots of 4 s, a bed from frame 0 and a voice on shot b, a caption on the timeline and
    one on shot a, and a title from frame 0."""
    music = rig.ok_stem("bed", kind="music", seconds=8.0)
    voice = rig.ok_stem("line_b", shot_id="b", offset_s=0.5, seconds=2.0)
    cues = [
        cue("on_timeline", start_s=1.0, end_s=2.0),
        cue("on_a", shot_id="a", start_s=0.2, end_s=0.8),
        cue("title", kind="title", text="HARBOUR", start_s=0, end_s=1.5),
    ]
    return manifest([rig.ok_shot("a", 1), rig.ok_shot("b", 2)], [music, voice], cues)


def prepared_items(rig: Rig, document: Doc) -> list[Doc]:
    """The report items of every shot, stem and series clip, as dvr-prepare lists them."""
    items = [rig.prepared("shot", entry) for entry in cast("list[Doc]", document["shots"])]
    items += [rig.prepared("stem", entry) for entry in cast("list[Doc]", document["stems"])]
    block = cast("Doc", cast("Doc", document["project"])["series"])
    for key, part in ((SERIES_INTRO, "intro"), (SERIES_OUTRO, "outro")):
        clip_hash = cast("Doc", block[part])["sha256"]
        items.append(rig.prepared("shot", {"shot_id": key, "sha256": clip_hash}))
    return items


def episode(rig: Rig, block: Doc) -> ConformPlan:
    return rig.plan(with_series(main_line(rig), block))


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


class TestTheEpisodeOnTheTimeline:
    def test_the_intro_opens_the_pictures_and_the_outro_closes_them(self, rig: Rig) -> None:
        plan = episode(rig, series(rig))

        assert [(s.shot_id, s.start_frame, s.frames) for s in plan.segments] == [
            (SERIES_INTRO, 0, 48),
            ("a", 48, 96),
            ("b", 144, 96),
            (SERIES_OUTRO, 240, 72),
        ]
        assert (plan.totals.frames, plan.totals.placed, plan.blocked) == (312, 4, False)

    def test_with_a_2_s_intro_every_stem_caption_and_marker_moves_by_2_s(self, rig: Rig) -> None:
        alone = rig.plan(main_line(rig))
        plan = episode(rig, series(rig))

        assert [(s.stem_id, s.start_frame - LEAD, s.source_in) for s in plan.stems] == [
            (s.stem_id, s.start_frame, s.source_in) for s in alone.stems
        ]
        assert [(c.cue_id, c.start_frame - LEAD, c.end_frame - LEAD) for c in plan.captions] == [
            (c.cue_id, c.start_frame, c.end_frame) for c in alone.captions
        ]
        assert [replace(m, frame=m.frame - LEAD) for m in plan.markers] == list(alone.markers)
        assert len(alone.stems) == 2
        assert len(alone.captions) == 2
        assert len(alone.markers) == 1

    def test_the_series_clips_play_their_own_sound(self, rig: Rig) -> None:
        plan = episode(rig, series(rig))

        assert [(s.shot_id, s.muted) for s in (plan.segments[0], plan.segments[-1])] == [
            (SERIES_INTRO, False),
            (SERIES_OUTRO, False),
        ]

    def test_the_project_names_the_look_and_the_clips_and_media_lists_their_files(
        self, rig: Rig
    ) -> None:
        plan = episode(rig, series(rig))

        lut = rig.path("series/look.cube")
        assert (plan.project.look, plan.project.intro, plan.project.outro) == (
            PlannedLook(str(lut), sha256_of_file(lut)),
            SERIES_INTRO,
            SERIES_OUTRO,
        )
        files = {item.key: (item.path, item.sha256) for item in plan.media}
        for key, name in ((SERIES_INTRO, "intro"), (SERIES_OUTRO, "outro")):
            path = rig.path(f"series/{name}.mov")
            assert files[f"shot:{key}"] == (str(path), sha256_of_file(path))

    def test_a_series_without_library_files_leaves_the_main_line_as_it_is(self, rig: Rig) -> None:
        alone = rig.plan(main_line(rig))
        plan = episode(rig, series(rig, intro=False, outro=False, look=None))

        assert replace(plan, manifest=alone.manifest) == alone

    def test_an_outro_alone_starts_where_the_main_line_ends(self, rig: Rig) -> None:
        plan = episode(rig, series(rig, intro=False, look=None))

        assert [(s.shot_id, s.start_frame) for s in plan.segments] == [
            ("a", 0),
            ("b", 96),
            (SERIES_OUTRO, 192),
        ]
        assert (plan.project.intro, plan.project.outro) == (None, SERIES_OUTRO)

    def test_with_a_prepare_report_the_series_clips_are_the_files_it_made(self, rig: Rig) -> None:
        document = with_series(main_line(rig), series(rig))
        items = prepared_items(rig, document)

        plan = rig.plan_with_report(document, items)

        assert (plan.segments[0].kind, plan.segments[-1].kind) == ("shot", "shot")
        assert not plan.blocked
        files = {item.key: item.path for item in plan.media}
        for key in (SERIES_INTRO, SERIES_OUTRO):
            assert files[f"shot:{key}"] == str(rig.path(f"prepared/{key}.mov"))

    def test_a_report_that_holds_no_series_clip_stops_the_plan(self, rig: Rig) -> None:
        document = with_series(main_line(rig), series(rig))
        everything = prepared_items(rig, document)
        items = [item for item in everything if not str(item["key"]).startswith("series.")]

        plan = rig.plan_with_report(document, items)

        found = [f for f in plan.findings if f.code == "must_unavailable"]
        assert [f.path for f in found] == ["/project/series/intro", "/project/series/outro"]
        assert all("not_in_report" in f.message for f in found)


class TestThePlanFile:
    def test_an_episode_reads_back_whole_with_its_series_keys(self, rig: Rig) -> None:
        plan = episode(rig, series(rig))

        written = json.loads(plan.to_json())["project"]

        assert (written["intro"], written["outro"]) == (SERIES_INTRO, SERIES_OUTRO)
        assert set(written["look"]) == {"path", "sha256"}
        assert ConformPlan.from_json(plan.to_json()) == plan

    def test_a_piece_that_is_no_episode_writes_none_of_them(self, rig: Rig) -> None:
        written = json.loads(rig.plan(main_line(rig)).to_json())["project"]

        assert {"look", "intro", "outro"} & set(written) == set()

    def test_a_look_with_a_key_it_does_not_know_is_refused(self, rig: Rig) -> None:
        document = json.loads(episode(rig, series(rig)).to_json())
        document["project"]["look"]["kind"] = "lut"

        with pytest.raises(PlanFormatError, match=r"/project/look has unknown 'kind'"):
            ConformPlan.from_json(json.dumps(document))

    @pytest.mark.parametrize(("part", "named"), [("intro", "b"), ("outro", "a")])
    def test_a_series_clip_named_out_of_its_place_is_refused(
        self, rig: Rig, part: str, named: str
    ) -> None:
        plan = episode(rig, series(rig))

        project = (
            replace(plan.project, intro=named)
            if part == "intro"
            else replace(plan.project, outro=named)
        )

        with pytest.raises(ValueError, match=f"the {part} '{named}' must be the"):
            replace(plan, project=project)


class TestGradedFootage:
    @staticmethod
    def graded_episode(rig: Rig) -> ConformPlan:
        document = with_series(main_line(rig), series(rig))
        cast("list[Doc]", document["shots"])[1]["graded"] = True
        return rig.plan(document)

    def test_a_shot_marked_graded_is_named_in_the_project(self, rig: Rig) -> None:
        plan = self.graded_episode(rig)

        assert plan.project.graded == ("b",)
        assert json.loads(plan.to_json())["project"]["graded"] == ["b"]
        assert ConformPlan.from_json(plan.to_json()) == plan

    def test_a_plan_with_no_graded_shot_writes_no_graded_key(self, rig: Rig) -> None:
        plan = episode(rig, series(rig))

        assert plan.project.graded == ()
        assert "graded" not in json.loads(plan.to_json())["project"]

    def test_a_graded_shot_that_is_not_a_shot_of_the_plan_is_refused(self, rig: Rig) -> None:
        document = json.loads(self.graded_episode(rig).to_json())
        document["project"]["graded"] = ["not a shot id"]

        with pytest.raises(PlanFormatError, match="/project"):
            ConformPlan.from_json(json.dumps(document))


class TestFilesOfTheSeriesCheckedByHash:
    def test_an_intro_whose_bytes_changed_stops_the_plan(self, rig: Rig) -> None:
        block = series(rig)
        rig.path("series/intro.mov").write_bytes(b"another intro")

        plan = episode(rig, block)

        found = finding_of(plan, "must_unavailable")
        assert (found.level, found.path) == ("fail", "/project/series/intro")
        assert "hash_changed" in found.message
        assert (plan.segments[0].shot_id, plan.segments[0].kind) == (SERIES_INTRO, "gap")

    @pytest.mark.parametrize(
        ("spoil", "code"),
        [
            (lambda path: path.write_bytes(b"another grade"), "look_changed"),
            (lambda path: path.unlink(), "look_missing"),
        ],
        ids=["changed", "missing"],
    )
    def test_a_lut_that_changed_or_went_stops_the_plan(
        self, rig: Rig, spoil: object, code: str
    ) -> None:
        block = series(rig)
        spoil(rig.path("series/look.cube"))  # type: ignore[operator]

        plan = episode(rig, block)

        found = finding_of(plan, code)
        assert (found.level, found.path, plan.project.look) == (
            "fail",
            "/project/series/look",
            None,
        )
        assert "look.cube" in found.message

    def test_a_grade_still_is_not_applied_and_said_so(self, rig: Rig) -> None:
        plan = episode(rig, series(rig, look="drx"))

        assert (finding_codes(plan, "warn"), plan.project.look, plan.blocked) == (
            ["look_not_applied"],
            None,
            False,
        )

    def test_a_shot_that_takes_the_intros_id_stops_the_plan_and_nothing_moves(
        self, rig: Rig
    ) -> None:
        document = main_line(rig)
        cast("list[Doc]", document["shots"]).append(rig.ok_shot(SERIES_INTRO, 3))

        plan = rig.plan(with_series(document, series(rig, outro=False, look=None)))

        found = finding_of(plan, "series_shot_taken")
        assert (found.level, found.path, plan.project.intro) == (
            "fail",
            "/project/series/intro",
            None,
        )
        assert [s.start_frame for s in plan.segments] == [0, 96, 192]
