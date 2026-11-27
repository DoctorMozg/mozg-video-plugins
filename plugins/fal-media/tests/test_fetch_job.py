"""What a fetch job must be before anything is downloaded."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_fetch_docs import CLIP_URL, NEXT_URL
from falkit.expect import Expect
from falkit.fetch import Job, Target


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "out"


def a_target() -> Target:
    return Target(CLIP_URL, "call")


def a_job(folder: Path, **settings: object) -> Job:
    return Job((a_target(),), folder, **settings)  # type: ignore[arg-type]


class TestTheTargets:
    @pytest.mark.parametrize(
        "targets",
        [
            [a_target()],
            (),
            (a_target(), CLIP_URL),
            (CLIP_URL, "call"),
            tuple(Target(CLIP_URL, f"c{n}") for n in range(101)),
            "call",
            None,
        ],
        ids=["list", "none", "text among targets", "pair of texts", "101", "text", "null"],
    )
    def test_targets_must_be_a_tuple_of_one_to_a_hundred_targets(
        self, folder: Path, targets: object
    ) -> None:
        with pytest.raises(ValueError, match="target"):
            Job(targets, folder)  # type: ignore[arg-type]

    def test_a_hundred_targets_are_allowed(self, folder: Path) -> None:
        targets = tuple(Target(CLIP_URL, f"c{n}") for n in range(100))

        assert len(Job(targets, folder).targets) == 100

    @pytest.mark.parametrize(
        "stems",
        [("call", "call"), ("a", "a", "b"), ("b", "a", "a"), ("a", "b", "a")],
        ids=["two", "first two", "last two", "first and last"],
    )
    def test_two_files_cannot_get_the_same_name(self, folder: Path, stems: tuple[str, ...]) -> None:
        targets = tuple(
            Target(f"https://v3.fal.media/files/abc/{n}.mp4", s) for n, s in enumerate(stems)
        )

        with pytest.raises(ValueError, match="two files cannot get the same name, got"):
            Job(targets, folder)

    def test_names_that_differ_only_after_the_number_are_not_twins(self, folder: Path) -> None:
        names = (Target(CLIP_URL, "call-1"), Target(NEXT_URL, "call-10"))

        assert len(Job(names, folder).targets) == 2

    @pytest.mark.parametrize("url", [None, 5, b"https://v3.fal.media/x.mp4", ["x"]])
    def test_a_target_link_must_be_a_text(self, url: object) -> None:
        with pytest.raises(ValueError, match="url must be a text"):
            Target(url, "call")  # type: ignore[arg-type]

    @pytest.mark.parametrize("stem", ["", "../x", "a b", ".hidden", None, 5])
    def test_a_target_name_must_be_one_a_person_would_choose(self, stem: object) -> None:
        with pytest.raises(ValueError, match="name must start with a letter or digit"):
            Target(CLIP_URL, stem)  # type: ignore[arg-type]


class TestTheRest:
    @pytest.mark.parametrize("directory", [Path("out"), "/tmp/out", None])
    def test_the_folder_must_be_an_absolute_path(self, directory: object) -> None:
        with pytest.raises(ValueError, match="directory must be an absolute Path"):
            Job((a_target(),), directory)  # type: ignore[arg-type]

    @pytest.mark.parametrize("kind", ["film", "", 5])
    def test_the_kind_must_be_known_or_none(self, folder: Path, kind: object) -> None:
        with pytest.raises(ValueError, match="kind must be one of"):
            a_job(folder, kind=kind)

    @pytest.mark.parametrize("kind", ["video", "image", "speech", "music", None])
    def test_every_known_kind_is_accepted(self, folder: Path, kind: str | None) -> None:
        assert a_job(folder, kind=kind).kind == kind

    @pytest.mark.parametrize("expect", [{"width": 1}, 5, None])
    def test_the_expect_must_be_an_expect(self, folder: Path, expect: object) -> None:
        with pytest.raises(ValueError, match="expect must be an Expect"):
            a_job(folder, expect=expect)

    def test_a_plan_is_kept(self, folder: Path) -> None:
        assert a_job(folder, expect=Expect(width=128)).expect == Expect(width=128)

    def test_a_job_allows_no_overrun_unless_told(self, folder: Path) -> None:
        assert a_job(folder).overrun_s == 0.0

    @pytest.mark.parametrize("seconds", [0, 0.7, 3])
    def test_an_overrun_is_kept(self, folder: Path, seconds: float) -> None:
        assert a_job(folder, overrun_s=seconds).overrun_s == seconds

    @pytest.mark.parametrize("seconds", [-0.1, "0.7", None, True, float("nan"), float("inf")])
    def test_an_overrun_must_be_a_number_of_seconds_from_zero(
        self, folder: Path, seconds: object
    ) -> None:
        with pytest.raises(ValueError, match="overrun_s must be a number of seconds from 0"):
            a_job(folder, overrun_s=seconds)

    @pytest.mark.parametrize("flag", ["yes", 1, None])
    def test_the_frame_flag_must_be_true_or_false(self, folder: Path, flag: object) -> None:
        with pytest.raises(ValueError, match="last_frame must be true or false"):
            a_job(folder, last_frame=flag)
