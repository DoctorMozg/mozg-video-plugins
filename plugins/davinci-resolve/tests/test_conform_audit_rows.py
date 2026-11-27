"""The rows the audit reads after the save beside the items: the fit, the length, the take sound
switched off and the file each clip plays."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from audit_docs import Built, answer_none
from conform_apply_docs import PlanSpec, ShotSpec, StemSpec, World
from dvrkit.audio_items import ExpectedItem
from dvrkit.conform_model import SCALING_SETTING
from dvrkit.conform_values import Fit
from dvrkit.manifest_checks import Finding
from resolve_fakes import FakeClip, FakeItem

# A shot of 24 frames, then a gap of 12 at the end of the plan.
ENDS_IN_A_GAP = PlanSpec(shots=(ShotSpec("a"), ShotSpec("g", 12, missing=True)))
MUTED_FIRST = PlanSpec(shots=(ShotSpec("a", muted=True), ShotSpec("b")))


def built_from(tmp_path: Path, spec: PlanSpec) -> Built:
    return Built(World(tmp_path), spec)


def with_code(built: Built, code: str) -> list[Finding]:
    return [finding for finding in built.audit() if finding.code == code]


def pool_clip(built: Built, name: str) -> FakeClip:
    clips = built.timeline.project.pool.root.clips
    return next(clip for clip in clips if isinstance(clip, FakeClip) and clip.name == name)


def drop_the_pool_clip(built: Built) -> None:
    built.timeline.project.pool.root.clips.remove(pool_clip(built, "a.mov"))


def blank_the_path(built: Built) -> None:
    vars(pool_clip(built, "a.mov"))["GetClipProperty"] = lambda key: ""


def media_marks(built: Built) -> list[tuple[str, str, str]]:
    return [
        (item.level, item.code, item.message)
        for item in built.audit()
        if item.code.startswith("media_")
    ]


class TestFit:
    @pytest.mark.parametrize(
        ("fit", "set_as", "read"),
        [("fill", "scaleToCrop", "scaleToFit"), ("fit", "scaleToFit", "centerCrop")],
    )
    def test_a_scaling_the_save_changed_fails_and_names_the_fit(
        self, tmp_path: Path, fit: Fit, set_as: str, read: str
    ) -> None:
        built = built_from(tmp_path, PlanSpec(fit=fit))
        built.timeline.format[SCALING_SETTING] = read

        (found,) = with_code(built, "fit_differs")

        assert (found.level, found.path, found.message) == (
            "fail",
            "/project/fit",
            f"the timeline reads {SCALING_SETTING}={read!r}, the fit {fit} sets {set_as!r}",
        )

    def test_a_scaling_resolve_does_not_report_fails(self, tmp_path: Path) -> None:
        built = built_from(tmp_path, PlanSpec(fit="crop"))
        vars(built.timeline)["GetSetting"] = lambda key: None

        assert [finding.code for finding in built.audit()] == ["fit_differs"]

    def test_a_plan_written_before_the_fit_never_reads_the_scaling(self, tmp_path: Path) -> None:
        built = built_from(tmp_path, PlanSpec(fit=None))

        # The fake refuses to read a scaling nobody set, so a read would raise here.
        assert built.audit() == ()


class TestLength:
    def test_a_plan_that_ends_in_a_gap_warns_that_a_render_stops_early(
        self, tmp_path: Path
    ) -> None:
        built = built_from(tmp_path, ENDS_IN_A_GAP)

        assert [(item.level, item.code, item.message) for item in built.audit()] == [
            (
                "warn",
                "timeline_length",
                "the timeline runs 24 frames, the plan 36: the gap g at its end holds no clip, "
                "so a render stops at frame 24",
            )
        ]

    def test_every_gap_of_the_tail_is_named_in_order(self, tmp_path: Path) -> None:
        spec = PlanSpec(
            shots=(ShotSpec("a"), ShotSpec("g", 12, missing=True), ShotSpec("h", missing=True))
        )

        (found,) = with_code(built_from(tmp_path, spec), "timeline_length")

        assert "the gap g, h at its end holds no clip" in found.message

    def test_a_stem_under_the_tail_gap_carries_the_timeline_to_the_end(
        self, tmp_path: Path
    ) -> None:
        spec = PlanSpec(shots=ENDS_IN_A_GAP.shots, stems=(StemSpec("m", 0, 36, 2, "music"),))

        assert with_code(built_from(tmp_path, spec), "timeline_length") == []

    @pytest.mark.parametrize(
        ("spec", "at", "message"),
        [
            (PlanSpec(), 48, "the timeline runs 54 frames, the plan 48"),
            (ENDS_IN_A_GAP, 24, "the timeline runs 30 frames, the plan 36"),
        ],
        ids=["past-the-end", "into-the-tail-gap"],
    )
    def test_a_stray_clip_changes_the_length_and_no_gap_is_blamed(
        self, tmp_path: Path, spec: PlanSpec, at: int, message: str
    ) -> None:
        built = built_from(tmp_path, spec)
        end = built.origin + at
        built.timeline.add(FakeItem(built.timeline, "audio", 1, end, end + 6, (0, 6), "stray"))

        (found,) = with_code(built, "timeline_length")

        assert (found.level, found.message) == ("warn", message)

    def test_a_timeline_that_reports_no_end_warns(self, tmp_path: Path) -> None:
        built = built_from(tmp_path, PlanSpec())
        answer_none(built.timeline, "GetEndFrame")

        assert [(item.code, item.message) for item in built.audit()] == [
            ("timeline_length", "the timeline reports no end frame")
        ]


class TestTakeSound:
    def test_a_muted_take_laid_out_switched_off_is_clean(self, tmp_path: Path) -> None:
        assert built_from(tmp_path, MUTED_FIRST).audit() == ()

    @pytest.mark.parametrize("answer", [True, None], ids=["switched-on", "no-answer"])
    def test_a_muted_take_that_does_not_read_off_fails(
        self, tmp_path: Path, answer: bool | None
    ) -> None:
        built = built_from(tmp_path, MUTED_FIRST)
        vars(built.item("audio", 1))["GetClipEnabled"] = lambda: answer

        assert [(item.level, item.code, item.path, item.message) for item in built.audit()] == [
            (
                "fail",
                "audio_mismatch",
                "/segments",
                "A1 (sound of the pictures) item at 0 plays, the plan mutes it",
            )
        ]

    @pytest.mark.parametrize(
        ("answer", "found"),
        [
            pytest.param(True, [], id="switched-on"),
            pytest.param(None, [], id="no-answer-proves-nothing"),
            pytest.param(
                False,
                ["A1 (sound of the pictures) item at 24 is switched off, the plan plays it"],
                id="switched-off",
            ),
        ],
    )
    def test_a_take_that_plays_fails_only_when_it_reads_off(
        self, tmp_path: Path, answer: bool | None, found: list[str]
    ) -> None:
        built = built_from(tmp_path, MUTED_FIRST)
        vars(built.item("audio", 1, 1))["GetClipEnabled"] = lambda: answer

        assert [item.message for item in built.audit()] == found

    @pytest.mark.parametrize("muted", [1, None, "yes"])
    def test_a_mute_that_is_not_true_or_false_is_refused(self, muted: object) -> None:
        with pytest.raises(ValueError, match=r"ExpectedItem\.muted must be true or false"):
            ExpectedItem(0, 24, muted=muted)  # type: ignore[arg-type]


class TestMediaIdentity:
    def test_both_clips_of_a_take_that_plays_another_file_fail(self, tmp_path: Path) -> None:
        built = built_from(tmp_path, PlanSpec())
        planned = pool_clip(built, "a.mov").path
        pool_clip(built, "a.mov").path = "/elsewhere/a.mov"

        said = f"plays '/elsewhere/a.mov', the plan says {planned!r}"
        assert media_marks(built) == [
            ("fail", "media_identity", f"A1@0:a {said}"),
            ("fail", "media_identity", f"V1@0:a {said}"),
        ]

    def test_a_path_spelt_another_way_is_the_same_file(self, tmp_path: Path) -> None:
        built = built_from(tmp_path, PlanSpec())
        planned = Path(str(pool_clip(built, "b.mov").path))
        pool_clip(built, "b.mov").path = f"{planned.parent}/./{planned.name}"

        assert media_marks(built) == []

    @pytest.mark.parametrize("forget", [drop_the_pool_clip, blank_the_path])
    def test_a_clip_whose_file_resolve_does_not_name_warns(
        self, tmp_path: Path, forget: Callable[[Built], None]
    ) -> None:
        built = built_from(tmp_path, PlanSpec(shots=(ShotSpec("a", sound=False),)))
        forget(built)

        assert media_marks(built) == [
            (
                "warn",
                "media_unread",
                "V1@0:a: Resolve names no file for the clip, so its file is unchecked",
            )
        ]
