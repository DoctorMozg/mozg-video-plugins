"""dvr-manifest bind, the project block: options, the skeleton's say and the rate of the clips."""

from __future__ import annotations

import logging
import math
import re
from pathlib import Path
from typing import cast

import pytest
from bind_docs import folder_claim
from dvrkit.manifest_bind_inputs import Skeleton
from dvrkit.manifest_bind_io import ID_RULE, BindInputError, BindRefused
from dvrkit.manifest_bind_judge import Timeline, Verdict, VerdictKind
from dvrkit.manifest_bind_project import (
    FPS_TOLERANCE,
    ClipRate,
    ProjectOptions,
    ProjectSettler,
    clip_rate,
    whole_or_rounded,
)
from dvrkit.probe import MediaFacts, Rate
from dvrkit.report import quoted
from ledger_docs import Doc
from manifest_docs import manifest, shot
from probe_docs import healthy_media, healthy_video

SIZE = (1080, 1920)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


def exactly(message: str) -> str:
    return f"^{re.escape(message)}$"


def skeleton_in(folder: Path, **project: object) -> Skeleton:
    document = manifest([shot()])
    cast("Doc", document["project"]).update(project)
    return Skeleton(folder / "skeleton.json", document)


def clip(name: str = "a.mp4", rate: Rate | None = None) -> ClipRate:
    return ClipRate(name, rate or Rate(24, 1))


def settled_project(options: ProjectOptions, home: Path, *rates: ClipRate) -> dict[str, object]:
    return dict(ProjectSettler(None, options, home).settle(rates).project)


class TestOptions:
    def test_the_defaults_leave_everything_open(self) -> None:
        options = ProjectOptions()

        assert (options.size, options.fps, options.name, options.media_root) == (None,) * 4
        assert (options.language, options.platform, options.manifest_id) == (None,) * 3
        assert (options.origin, options.scene_id, options.no_ai) == ("generated", "main", False)

    def test_a_size_given_as_a_list_becomes_a_pair(self) -> None:
        assert ProjectOptions(size=[1080, 1920]).size == (1080, 1920)  # type: ignore[arg-type]

    @pytest.mark.parametrize("size", [(0, 10), (10,), (1.5, 2), "ab", (-1, 5), (5, 5, 5)])
    def test_a_size_is_two_whole_numbers(self, size: object) -> None:
        with pytest.raises(ValueError, match="size must be"):
            ProjectOptions(size=size)  # type: ignore[arg-type]

    @pytest.mark.parametrize("fps", [0, -24, math.nan, math.inf, True, "24"])
    def test_a_rate_is_positive(self, fps: object) -> None:
        with pytest.raises(ValueError, match="fps must be a positive number"):
            ProjectOptions(fps=fps)  # type: ignore[arg-type]

    @pytest.mark.parametrize("fps", [24, 23.976, 30000 / 1001])
    def test_a_rate_is_kept_as_a_float(self, fps: float) -> None:
        options = ProjectOptions(fps=fps)

        assert isinstance(options.fps, float)
        assert options.fps == fps

    @pytest.mark.parametrize("field", ["name", "language", "platform"])
    @pytest.mark.parametrize("value", ["", "   ", 5])
    def test_a_label_is_a_text_that_is_there(self, field: str, value: object) -> None:
        with pytest.raises(ValueError, match=f"{field} must be a non-empty text"):
            ProjectOptions(**{field: value})  # type: ignore[arg-type]

    def test_a_media_root_is_a_path(self) -> None:
        with pytest.raises(ValueError, match=exactly("media_root must be a Path, got '/media'")):
            ProjectOptions(media_root="/media")  # type: ignore[arg-type]

    @pytest.mark.parametrize("origin", ["title", "movie", "", None, "Generated"])
    def test_an_origin_is_one_a_file_can_have(self, origin: object) -> None:
        message = f"origin must be one of generated, footage, still, got {origin!r}"

        with pytest.raises(ValueError, match=exactly(message)):
            ProjectOptions(origin=origin)  # type: ignore[arg-type]

    @pytest.mark.parametrize("origin", ["generated", "footage", "still"])
    def test_each_origin_of_a_file_is_taken(self, origin: str) -> None:
        assert ProjectOptions(origin=origin).origin == origin  # type: ignore[arg-type]

    @pytest.mark.parametrize("ident", ["", "a b", "-x", "x" * 129, None, 5])
    def test_a_scene_id_is_an_id(self, ident: object) -> None:
        message = f"scene_id must be {ID_RULE}, got {quoted(ident)}"

        with pytest.raises(ValueError, match=exactly(message)):
            ProjectOptions(scene_id=ident)  # type: ignore[arg-type]

    @pytest.mark.parametrize("ident", ["", "a b", "-x", "x" * 129, 5])
    def test_a_manifest_id_is_an_id(self, ident: object) -> None:
        message = f"manifest_id must be {ID_RULE}, got {quoted(ident)}"

        with pytest.raises(ValueError, match=exactly(message)):
            ProjectOptions(manifest_id=ident)  # type: ignore[arg-type]

    @pytest.mark.parametrize("ident", ["x", "x" * 128, "a.b-c_d", "7"])
    def test_ids_up_to_the_limit_pass(self, ident: str) -> None:
        options = ProjectOptions(scene_id=ident, manifest_id=ident)

        assert (options.scene_id, options.manifest_id) == (ident, ident)

    @pytest.mark.parametrize("flag", [1, "yes", None])
    def test_no_ai_is_a_flag(self, flag: object) -> None:
        message = f"no_ai must be True or False, got {quoted(flag)}"

        with pytest.raises(ValueError, match=exactly(message)):
            ProjectOptions(no_ai=flag)  # type: ignore[arg-type]


class TestRateText:
    @pytest.mark.parametrize(
        ("value", "written"),
        [
            (24.0, 24),
            (25, 25),
            (29.97002997002997, 29.97),
            (23.976023976023978, 23.976),
            (59.94005994005994, 59.94),
            (0.5, 0.5),
            (12.3456, 12.346),
            (30.0004, 30.0),
        ],
    )
    def test_a_rate_is_written_the_way_a_person_writes_it(
        self, value: float, written: float
    ) -> None:
        assert whole_or_rounded(value) == written

    def test_a_whole_rate_is_an_integer_and_not_a_float(self) -> None:
        assert isinstance(whole_or_rounded(24.0), int)
        assert isinstance(whole_or_rounded(23.976), float)


def verdict_of(
    facts: MediaFacts | None, kind: VerdictKind = VerdictKind.USABLE, name: str = "a.mp4"
) -> Verdict:
    claim = folder_claim(Path("/clips") / name)
    return Verdict(1, kind, "", claim=claim, sha256="a" * 64, facts=facts)


class TestTheRateOfAVerdict:
    def test_a_usable_video_gives_its_name_and_its_rate(self) -> None:
        facts = healthy_media(video=healthy_video(r_frame_rate=Rate(30000, 1001)))

        assert clip_rate(verdict_of(facts, name="shot.mov")) == ClipRate(
            "shot.mov", Rate(30000, 1001)
        )

    @pytest.mark.parametrize(
        "kind",
        [
            VerdictKind.PROBE_FAILED,
            VerdictKind.UNREADABLE,
            VerdictKind.RANGE_INVALID,
            VerdictKind.AMBIGUOUS,
        ],
    )
    def test_a_clip_that_does_not_count_sets_no_rate(self, kind: VerdictKind) -> None:
        assert clip_rate(verdict_of(healthy_media(), kind)) is None

    @pytest.mark.parametrize("kind", ["image", "audio", "none"])
    def test_a_file_that_is_not_a_video_sets_no_rate(self, kind: str) -> None:
        assert clip_rate(verdict_of(healthy_media(kind=kind))) is None

    def test_a_video_that_states_no_rate_sets_none(self) -> None:
        facts = healthy_media(video=healthy_video(r_frame_rate=None))

        assert clip_rate(verdict_of(facts)) is None

    def test_a_clip_without_a_picture_sets_none(self) -> None:
        assert clip_rate(verdict_of(healthy_media(video=None))) is None

    def test_a_verdict_without_facts_or_without_a_file_sets_none(self) -> None:
        nothing = Verdict(1, VerdictKind.USABLE, "")

        assert clip_rate(verdict_of(None)) is None
        assert clip_rate(nothing) is None

    def test_the_verdict_must_be_one(self) -> None:
        with pytest.raises(ValueError, match=exactly("verdict must be a Verdict, got 'a.mp4'")):
            clip_rate("a.mp4")  # type: ignore[arg-type]


class TestAProjectWithoutASkeleton:
    def test_the_block_holds_what_the_options_say_in_a_fixed_order(self, home: Path) -> None:
        options = ProjectOptions(
            size=SIZE, fps=30, name="Demo", language="en", platform="tiktok", media_root=home
        )

        project = settled_project(options, home)

        assert list(project) == [
            "name",
            "timeline_fps",
            "fps_reason",
            "width",
            "height",
            "language",
            "platform",
            "disclosure",
            "media_root",
        ]
        assert project == {
            "name": "Demo",
            "timeline_fps": 30,
            "fps_reason": "given with --fps",
            "width": 1080,
            "height": 1920,
            "language": "en",
            "platform": "tiktok",
            "disclosure": {"ai_generated": True},
            "media_root": ".",
        }

    def test_what_the_options_leave_out_is_left_out(self, home: Path) -> None:
        project = settled_project(ProjectOptions(size=SIZE, fps=24), home)

        assert sorted(project) == ["disclosure", "fps_reason", "height", "timeline_fps", "width"]

    def test_a_rate_that_was_given_is_used_whatever_the_clips_run_at(self, home: Path) -> None:
        project = settled_project(
            ProjectOptions(size=SIZE, fps=23.976), home, clip(rate=Rate(30, 1))
        )

        assert (project["timeline_fps"], project["fps_reason"]) == (23.976, "given with --fps")

    @pytest.mark.parametrize(
        ("rate", "written"),
        [
            (Rate(24, 1), 24),
            (Rate(30000, 1001), 29.97),
            (Rate(24000, 1001), 23.976),
            (Rate(60, 1), 60),
        ],
    )
    def test_the_rate_all_clips_share_is_the_rate_of_the_timeline(
        self, home: Path, rate: Rate, written: float
    ) -> None:
        clips = [clip("a.mp4", rate), clip("b.mp4", rate), clip("c.mov", rate)]

        project = settled_project(ProjectOptions(size=SIZE), home, *clips)

        assert project["timeline_fps"] == written
        assert project["fps_reason"] == f"every probed clip has r_frame_rate {rate.text}"

    def test_a_single_clip_is_enough(self, home: Path) -> None:
        project = settled_project(ProjectOptions(size=SIZE), home, clip(rate=Rate(25, 1)))

        assert project["timeline_fps"] == 25

    def test_clips_that_disagree_are_named_with_their_rates(self, home: Path) -> None:
        clips = [clip("a.mp4", Rate(24, 1)), clip("b.mp4", Rate(30, 1)), clip("c.mp4", Rate(24, 1))]
        settler = ProjectSettler(None, ProjectOptions(size=SIZE), home)

        with pytest.raises(BindRefused) as raised:
            settler.settle(clips)

        assert str(raised.value) == (
            "the clips run at 2 different frame rates ('a.mp4' 24/1, 'b.mp4' 30/1, 'c.mp4' 24/1), "
            "so none is picked for the timeline; pass --fps"
        )

    @pytest.mark.parametrize(("count", "more"), [(8, ""), (9, " and 1 more"), (12, " and 4 more")])
    def test_a_long_list_of_clips_is_cut(self, home: Path, count: int, more: str) -> None:
        clips = [clip(f"c{n}.mp4", Rate(24 + (n == 0), 1)) for n in range(count)]
        settler = ProjectSettler(None, ProjectOptions(size=SIZE), home)

        with pytest.raises(BindRefused) as raised:
            settler.settle(clips)

        assert f"'c7.mp4' 24/1{more}), so none is picked" in str(raised.value)
        assert ("'c8.mp4'" in str(raised.value)) is False

    def test_one_rate_written_two_ways_is_one_rate(self, home: Path) -> None:
        clips = [clip("a.mp4", Rate(24, 1)), clip("b.mp4", Rate(48, 2))]

        project = settled_project(ProjectOptions(size=SIZE), home, *clips)

        assert (project["timeline_fps"], project["fps_reason"]) == (
            24,
            "every probed clip has r_frame_rate 24/1",
        )

    def test_rates_that_agree_to_six_places_are_one_rate(self, home: Path) -> None:
        clips = [clip("a.mp4", Rate(30, 1)), clip("b.mp4", Rate(300000001, 10000000))]

        project = settled_project(ProjectOptions(size=SIZE), home, *clips)

        assert project["fps_reason"] == "every probed clip has r_frame_rate 30/1"

    def test_a_rate_that_is_given_ends_the_disagreement(self, home: Path) -> None:
        clips = [clip("a.mp4", Rate(24, 1)), clip("b.mp4", Rate(30, 1))]

        project = settled_project(ProjectOptions(size=SIZE, fps=25), home, *clips)

        assert project["timeline_fps"] == 25

    def test_no_clip_and_no_rate_is_a_refusal(self, home: Path) -> None:
        settler = ProjectSettler(None, ProjectOptions(size=SIZE), home)

        with pytest.raises(BindRefused) as raised:
            settler.settle([])

        assert str(raised.value) == (
            "no clip states a frame rate to take the timeline's from; pass --fps"
        )

    def test_no_size_and_no_skeleton_is_an_input_error(self, home: Path) -> None:
        with pytest.raises(BindInputError) as raised:
            ProjectSettler(None, ProjectOptions(fps=24), home)

        assert str(raised.value) == "--size is required without --skeleton: bind does not guess it"

    @pytest.mark.parametrize(
        ("origin", "no_ai", "flag"),
        [
            ("generated", False, True),
            ("generated", True, False),
            ("footage", False, False),
            ("still", False, False),
            ("footage", True, False),
        ],
    )
    def test_the_disclosure_follows_the_origin_and_the_flag(
        self, home: Path, origin: str, no_ai: bool, flag: bool
    ) -> None:
        options = ProjectOptions(size=SIZE, fps=24, origin=origin, no_ai=no_ai)  # type: ignore[arg-type]

        assert settled_project(options, home)["disclosure"] == {"ai_generated": flag}

    def test_a_media_root_below_the_folder_is_written_relative(self, home: Path) -> None:
        options = ProjectOptions(size=SIZE, fps=24, media_root=home / "clips" / "final")

        project = settled_project(options, home)

        assert project["media_root"] == "clips/final"

    def test_a_media_root_beside_the_folder_is_written_absolute(
        self, home: Path, tmp_path: Path
    ) -> None:
        options = ProjectOptions(size=SIZE, fps=24, media_root=tmp_path / "other")

        assert settled_project(options, home)["media_root"] == str(tmp_path.resolve() / "other")

    def test_the_book_resolves_files_against_the_media_root_or_the_folder(
        self, home: Path, tmp_path: Path
    ) -> None:
        plain = ProjectSettler(None, ProjectOptions(size=SIZE), home)
        rooted = ProjectSettler(None, ProjectOptions(size=SIZE, media_root=tmp_path), home)

        assert plain.book.base == home.resolve()
        assert rooted.book.base == tmp_path.resolve()

    def test_the_timeline_holds_the_rate_and_size_clips_are_judged_by(self, home: Path) -> None:
        settled = ProjectSettler(None, ProjectOptions(size=SIZE, fps=29.97), home).settle([])

        assert settled.timeline == Timeline(29.97, SIZE)
        assert settled.book.folder == home.resolve()

    def test_the_options_are_not_touched(self, home: Path) -> None:
        options = ProjectOptions(size=SIZE, fps=24)

        settled_project(options, home)

        assert options == ProjectOptions(size=SIZE, fps=24)


class TestAProjectWithASkeleton:
    def test_the_project_of_the_skeleton_stands(self, home: Path) -> None:
        skeleton = skeleton_in(home, name="Film", fps_reason="the plan says so", language="de")

        settled = ProjectSettler(skeleton, ProjectOptions(), home).settle([clip(rate=Rate(30, 1))])

        assert settled.project == {
            "timeline_fps": 24,
            "width": 1080,
            "height": 1920,
            "name": "Film",
            "fps_reason": "the plan says so",
            "language": "de",
        }
        assert settled.project is not skeleton.project
        assert settled.timeline == Timeline(24, SIZE)

    def test_the_options_fill_what_the_skeleton_lacks(self, home: Path) -> None:
        options = ProjectOptions(name="Film", language="en", platform="tiktok")

        project = ProjectSettler(skeleton_in(home), options, home).settle([]).project

        assert (project["name"], project["language"], project["platform"]) == (
            "Film",
            "en",
            "tiktok",
        )

    def test_options_that_agree_with_the_skeleton_are_welcome(self, home: Path) -> None:
        skeleton = skeleton_in(home, name="Film", language="en", platform="tiktok")
        options = ProjectOptions(size=SIZE, fps=24, name="Film", language="en", platform="tiktok")

        project = ProjectSettler(skeleton, options, home).settle([]).project

        assert project["name"] == "Film"

    def test_a_rate_that_is_the_same_rate_written_differently_agrees(self, home: Path) -> None:
        skeleton = skeleton_in(home, timeline_fps=23.976)

        settled = ProjectSettler(skeleton, ProjectOptions(fps=24000 / 1001), home).settle([])

        assert settled.timeline.fps == 23.976

    def test_a_rate_off_by_exactly_the_tolerance_still_agrees(self, home: Path) -> None:
        skeleton = skeleton_in(home, timeline_fps=FPS_TOLERANCE)

        settled = ProjectSettler(skeleton, ProjectOptions(fps=2 * FPS_TOLERANCE), home).settle([])

        assert settled.timeline.fps == FPS_TOLERANCE

    def test_a_skeleton_rate_that_is_no_number_is_no_rate(self, home: Path) -> None:
        settler = ProjectSettler(skeleton_in(home, timeline_fps="24"), ProjectOptions(), home)

        with pytest.raises(
            ValueError, match=exactly("the project has no usable timeline_fps: '24'")
        ):
            settler.settle([])

    @pytest.mark.parametrize(
        ("options", "message"),
        [
            (
                {"size": (1920, 1080)},
                "--size 1920x1080 contradicts the skeleton, which is 1080x1920",
            ),
            ({"fps": 30}, "--fps 30 contradicts the skeleton, which runs at 24 fps"),
            ({"fps": 23.976}, "--fps 23.976 contradicts the skeleton, which runs at 24 fps"),
            ({"name": "Other"}, "--name 'Other' contradicts the skeleton, which says 'Film'"),
            ({"language": "fr"}, "--language 'fr' contradicts the skeleton, which says 'en'"),
            ({"platform": "yt"}, "--platform 'yt' contradicts the skeleton, which says 'tiktok'"),
        ],
    )
    def test_an_option_that_contradicts_the_skeleton_is_refused(
        self, home: Path, options: dict[str, object], message: str
    ) -> None:
        skeleton = skeleton_in(home, name="Film", language="en", platform="tiktok")

        with pytest.raises(BindRefused) as raised:
            ProjectSettler(skeleton, ProjectOptions(**options), home)  # type: ignore[arg-type]

        assert str(raised.value) == f"the options contradict the skeleton: {message}"

    def test_every_contradiction_is_named_in_one_message(self, home: Path) -> None:
        skeleton = skeleton_in(home, name="Film", disclosure={"ai_generated": True})
        options = ProjectOptions(size=(1, 1), fps=30, name="Other", no_ai=True)

        with pytest.raises(BindRefused) as raised:
            ProjectSettler(skeleton, options, home)

        assert str(raised.value) == (
            "the options contradict the skeleton: --size 1x1 contradicts the skeleton, which is "
            "1080x1920; --fps 30 contradicts the skeleton, which runs at 24 fps; --name 'Other' "
            "contradicts the skeleton, which says 'Film'; --no-ai contradicts the skeleton, "
            "which says ai_generated is true"
        )

    def test_a_contradiction_is_logged(self, home: Path, caplog: pytest.LogCaptureFixture) -> None:
        with (
            caplog.at_level(logging.WARNING, logger="dvrkit.manifest_bind_project"),
            pytest.raises(BindRefused),
        ):
            ProjectSettler(skeleton_in(home), ProjectOptions(fps=60), home)

        assert [r.getMessage() for r in caplog.records] == [
            "the options contradict the skeleton: "
            "['--fps 60 contradicts the skeleton, which runs at 24 fps']"
        ]

    def test_the_media_root_of_the_skeleton_is_rebased_to_the_new_folder(self, home: Path) -> None:
        skeleton = skeleton_in(home, media_root="media")

        settled = ProjectSettler(skeleton, ProjectOptions(), home).settle([])

        assert settled.project["media_root"] == "media"
        assert settled.book.base == home.resolve() / "media"

    def test_a_skeleton_in_another_folder_gets_an_absolute_media_root(
        self, home: Path, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "plans"
        elsewhere.mkdir()
        skeleton = skeleton_in(elsewhere, media_root="media")

        settled = ProjectSettler(skeleton, ProjectOptions(), home).settle([])

        assert settled.project["media_root"] == str(elsewhere.resolve() / "media")

    def test_a_media_root_option_that_is_the_same_place_agrees(self, home: Path) -> None:
        skeleton = skeleton_in(home, media_root="media")

        settled = ProjectSettler(
            skeleton, ProjectOptions(media_root=home / "media" / ".." / "media"), home
        ).settle([])

        assert settled.project["media_root"] == "media"

    def test_a_media_root_option_that_is_another_place_is_refused(self, home: Path) -> None:
        skeleton = skeleton_in(home, media_root="media")

        with pytest.raises(BindRefused) as raised:
            ProjectSettler(skeleton, ProjectOptions(media_root=home / "other"), home)

        assert str(raised.value) == (
            f"the options contradict the skeleton: --media-root {home / 'other'} contradicts "
            "the skeleton, whose media_root is 'media'"
        )

    def test_a_media_root_option_fills_a_skeleton_that_has_none(self, home: Path) -> None:
        settled = ProjectSettler(
            skeleton_in(home), ProjectOptions(media_root=home / "clips"), home
        ).settle([])

        assert settled.project["media_root"] == "clips"

    def test_an_empty_media_root_of_a_skeleton_is_not_carried_over(self, home: Path) -> None:
        # The checker fails an empty media_root, so bind must not copy one into the manifest.
        skeleton = skeleton_in(home, media_root="")

        settled = ProjectSettler(skeleton, ProjectOptions(), home).settle([])

        assert "media_root" not in settled.project
        assert settled.book.base == home.resolve()

    def test_a_skeleton_without_a_media_root_and_an_option_without_one_have_none(
        self, home: Path
    ) -> None:
        settled = ProjectSettler(skeleton_in(home), ProjectOptions(), home).settle([])

        assert "media_root" not in settled.project
        assert settled.book.base == home.resolve()

    def test_the_disclosure_of_the_skeleton_stands(self, home: Path) -> None:
        skeleton = skeleton_in(home, disclosure={"ai_generated": True, "markers": True})

        project = ProjectSettler(skeleton, ProjectOptions(), home).settle([]).project

        assert project["disclosure"] == {"ai_generated": True, "markers": True}

    def test_a_skeleton_without_a_disclosure_gets_none_unless_the_flag_asks(
        self, home: Path
    ) -> None:
        plain = ProjectSettler(skeleton_in(home), ProjectOptions(), home).settle([])
        flagged = ProjectSettler(skeleton_in(home), ProjectOptions(no_ai=True), home).settle([])

        assert "disclosure" not in plain.project
        assert flagged.project["disclosure"] == {"ai_generated": False}

    def test_the_flag_agrees_with_a_skeleton_that_says_the_same(self, home: Path) -> None:
        skeleton = skeleton_in(home, disclosure={"ai_generated": False, "markers": True})

        project = ProjectSettler(skeleton, ProjectOptions(no_ai=True), home).settle([]).project

        assert project["disclosure"] == {"ai_generated": False, "markers": True}


class TestTheCallsOfTheSettler:
    @pytest.mark.parametrize("skeleton", ["sk", 5])
    def test_a_skeleton_must_be_one(self, home: Path, skeleton: object) -> None:
        message = f"skeleton must be a Skeleton or None, got {quoted(skeleton)}"

        with pytest.raises(ValueError, match=exactly(message)):
            ProjectSettler(skeleton, ProjectOptions(size=SIZE), home)  # type: ignore[arg-type]

    @pytest.mark.parametrize("options", [None, {}, "x"])
    def test_options_must_be_options(self, home: Path, options: object) -> None:
        message = f"options must be ProjectOptions, got {quoted(options)}"

        with pytest.raises(ValueError, match=exactly(message)):
            ProjectSettler(None, options, home)  # type: ignore[arg-type]

    @pytest.mark.parametrize("folder", ["work", None])
    def test_the_folder_must_be_a_path(self, folder: object) -> None:
        message = f"folder must be a Path, got {quoted(folder)}"

        with pytest.raises(ValueError, match=exactly(message)):
            ProjectSettler(None, ProjectOptions(size=SIZE), folder)  # type: ignore[arg-type]
