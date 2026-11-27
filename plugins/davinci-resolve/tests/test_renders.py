"""Rendering through Resolve's queue: the checks before a start and what a bad render leaves."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import FrozenInstanceError, dataclass, replace
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any

import pytest
from conftest import ManualTime, ScriptedProbe, Studio
from dvrkit import session as session_module
from dvrkit.errors import ResolveError
from dvrkit.renders import RENDERER_RECORD, Renderer, RenderSpec, job_problems, prores_master
from dvrkit.session import ResolveSession
from resolve_fakes import FakeItem, FakeProject, FakeResolve, FakeTimeline, as_api, project_at

FRAMES = 250
# What Resolve answered for a 1080x1920 ProRes 422 HQ master at 30 fps, as measured.
MEASURED_SETTINGS: dict[str, Any] = {
    "SelectAllFrames": True,
    "UseUniqueFilenames": False,
    "ExportVideo": True,
    "ExportAudio": True,
    "FormatWidth": 1080,
    "FormatHeight": 1920,
    "FrameRate": 30.0,
    "PixelAspectRatio": "square",
    "AudioCodec": "lpcm",
    "AudioBitDepth": 24,
    "AudioSampleRate": 48000,
    "ColorSpaceTag": "Same as Project",
    "GammaTag": "Same as Project",
}
MEASURED_RECORD: dict[str, Any] = {
    "IsExportVideo": True,
    "IsExportAudio": True,
    "FormatWidth": 1080,
    "FormatHeight": 1920,
    "FrameRate": "30",
    "PixelAspectRatio": 1.0,
    "VideoFormat": "QuickTime",
    "VideoCodec": "Apple ProRes 422 HQ",
    "AudioCodec": "lpcm",
    "AudioBitDepth": 24,
    "AudioSampleRate": 48000,
}
# One wrong value for every field a queued job is held to.
WRONG_RECORD: dict[str, Any] = {
    "IsExportVideo": False,
    "IsExportAudio": False,
    "FormatWidth": 1920,
    "FormatHeight": 1080,
    "FrameRate": "29.97",
    "PixelAspectRatio": 1.33,
    "VideoFormat": "MP4",
    "VideoCodec": "Apple ProRes 422",
    "AudioCodec": "aac",
    "AudioBitDepth": 16,
    "AudioSampleRate": 44100,
    "TimelineName": "another",
    "TargetDir": "/somewhere/else",
    "OutputFilename": "other.mov",
}
INVALID_NAMES = [
    "",
    " ",
    "two words",
    ".",
    "..",
    "a/b",
    "a\\b",
    "../x",
    "with.dot",
    ".hidden",
    "a:b",
    "x" * 101,
    "render_a\n",
    "tab\there",
    "a\x00b",
    "\u043a\u043b\u044e\u0447",
    "caf\u00e9",
    "\uff57\uff49\uff44\uff45",
]


def add_timeline(project: FakeProject, name: str, frames: int = FRAMES) -> FakeTimeline:
    """A timeline with one video clip of `frames` frames."""
    timeline = project.pool.CreateEmptyTimeline(name)
    start = timeline.GetStartFrame()
    timeline.add(FakeItem(timeline, "video", 1, start, start + frames, (0, frames), "clip"))
    return timeline


@dataclass(frozen=True)
class Rig:
    """A studio with a cut, a render folder under a mounted volume and a renderer over them."""

    studio: Studio
    directory: Path
    timeline: FakeTimeline
    spec: RenderSpec
    renderer: Renderer

    @property
    def project(self) -> FakeProject:
        return self.studio.project

    @property
    def resolve(self) -> FakeResolve:
        return self.studio.resolve

    def render(self, name: str = "master_a") -> Path:
        return self.renderer.render(as_api(self.timeline), name, self.spec)

    def render_in(self, directory: Path) -> Path:
        return Renderer(self.studio.session, directory).render(
            as_api(self.timeline), "master_a", self.spec
        )

    def records(self) -> list[dict[str, Any]]:
        return self.project.GetRenderJobList()


@pytest.fixture(autouse=True)
def waits(manual_time: ManualTime, monkeypatch: pytest.MonkeyPatch) -> ManualTime:
    """Waits inside the session move a counter instead of the wall clock."""
    fake_time = SimpleNamespace(monotonic=manual_time.monotonic, sleep=manual_time.sleep)
    monkeypatch.setattr(session_module, "time", fake_time)
    return manual_time


@pytest.fixture
def make_rig(make_studio: Callable[..., Studio], tmp_path: Path) -> Callable[..., Rig]:
    def make(rate: float = 30.0, width: int = 1080, height: int = 1920) -> Rig:
        studio = make_studio(
            rate, timelineResolutionWidth=str(width), timelineResolutionHeight=str(height)
        )
        directory = tmp_path / "volume" / "renders"
        directory.mkdir(parents=True, exist_ok=True)
        studio.resolve.storage.volumes = [str(tmp_path / "volume")]
        timeline = add_timeline(studio.project, "cut")
        renderer = Renderer(studio.session, directory)
        return Rig(studio, directory, timeline, prores_master(width, height, rate), renderer)

    return make


@pytest.fixture
def rig(make_rig: Callable[..., Rig]) -> Rig:
    return make_rig()


def tamper_with_the_queued_job(
    project: FakeProject,
    monkeypatch: pytest.MonkeyPatch,
    changes: Mapping[str, object],
    missing: Sequence[str] = (),
) -> None:
    """Makes the next AddRenderJob queue a job that differs from the settings it was given."""
    queue = project.AddRenderJob

    def tampered() -> str:
        job = queue()
        project.render_jobs[job].record.update(changes)
        for key in missing:
            del project.render_jobs[job].record[key]
        return job

    monkeypatch.setattr(project, "AddRenderJob", tampered)


def errors_logged(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The messages logged as an error or worse, in order."""
    return [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR]


def write_nothing(timeline: FakeTimeline, settings: dict[str, Any], target: Path) -> None:
    """A render that Resolve calls done and that left no file."""


def write_empty(timeline: FakeTimeline, settings: dict[str, Any], target: Path) -> None:
    target.write_bytes(b"")


def write_a_folder(timeline: FakeTimeline, settings: dict[str, Any], target: Path) -> None:
    target.mkdir()


class TestProresMaster:
    def test_a_30_fps_vertical_master_asks_for_exactly_what_was_measured(self) -> None:
        spec = prores_master(1080, 1920, 30)

        assert (spec.format, spec.codec, spec.extension) == ("mov", "ProRes422HQ", ".mov")
        assert dict(spec.settings) == MEASURED_SETTINGS
        assert dict(spec.record) == MEASURED_RECORD

    @pytest.mark.parametrize(
        ("width", "height", "fps"),
        [(1920, 1080, 24), (3840, 2160, 25), (720, 720, 30), (1, 1, 1), (1080, 1920, 24.0)],
    )
    def test_the_size_and_the_rate_are_all_that_changes(
        self, width: int, height: int, fps: float
    ) -> None:
        spec = prores_master(width, height, fps)

        assert dict(spec.settings) == {
            **MEASURED_SETTINGS,
            "FormatWidth": width,
            "FormatHeight": height,
            "FrameRate": float(fps),
        }
        assert dict(spec.record) == {
            **MEASURED_RECORD,
            "FormatWidth": width,
            "FormatHeight": height,
            "FrameRate": f"{fps:g}",
        }

    def test_the_rate_goes_to_resolve_as_a_float_whatever_type_was_given(self) -> None:
        assert type(prores_master(1080, 1920, 24).settings["FrameRate"]) is float

    @pytest.mark.parametrize(
        ("fps", "spelled"),
        [(30, "30"), (30.0, "30"), (25, "25"), (24.0, "24"), (23.976, "23.976"), (29.97, "29.97")],
    )
    def test_the_record_spells_the_rate_the_way_resolve_does_at_30_and_by_guess_elsewhere(
        self, fps: float, spelled: str
    ) -> None:
        assert prores_master(1080, 1920, fps).record["FrameRate"] == spelled

    @pytest.mark.parametrize("fps", [0.001, 1, 0.5, 120])
    def test_any_positive_rate_is_accepted(self, fps: float) -> None:
        assert prores_master(1080, 1920, fps).settings["FrameRate"] == fps

    @pytest.mark.parametrize(
        "pixels", [0, -1, -1080, 1080.0, 1.5, True, "1080", None, float("nan")]
    )
    @pytest.mark.parametrize("axis", ["width", "height"])
    def test_a_size_that_is_not_a_positive_whole_number_is_refused(
        self, axis: str, pixels: object
    ) -> None:
        sizes: dict[str, Any] = {"width": 1080, "height": 1920, axis: pixels}

        with pytest.raises(ValueError, match=rf"{axis} must be a positive whole number"):
            prores_master(sizes["width"], sizes["height"], 30)

    @pytest.mark.parametrize(
        "fps", [0, 0.0, -1, -0.5, float("nan"), float("inf"), -float("inf"), True, "30", None]
    )
    def test_a_rate_that_is_not_a_positive_number_is_refused(self, fps: object) -> None:
        with pytest.raises(ValueError, match="fps must be a positive number"):
            prores_master(1080, 1920, fps)  # type: ignore[arg-type]

    def test_the_offending_value_is_in_the_message(self) -> None:
        with pytest.raises(ValueError, match=r"got -3"):
            prores_master(-3, 1920, 30)


class TestRenderSpec:
    def test_a_spec_cannot_be_changed(self) -> None:
        spec = prores_master(1080, 1920, 30)

        with pytest.raises(FrozenInstanceError):
            spec.codec = "H264"  # type: ignore[misc]

    @pytest.mark.parametrize("field", ["settings", "record"])
    def test_its_mappings_cannot_be_changed_either(self, field: str) -> None:
        mapping = getattr(prores_master(1080, 1920, 30), field)

        with pytest.raises(TypeError, match="does not support item assignment"):
            mapping["FrameRate"] = 1

    def test_later_edits_of_the_dicts_it_was_built_from_do_not_reach_it(self) -> None:
        settings: dict[str, Any] = {"SelectAllFrames": True}
        record: dict[str, Any] = {"IsExportVideo": True}
        spec = RenderSpec("mov", "ProRes422HQ", ".mov", settings, record)

        settings["TargetDir"] = "/elsewhere"
        record.clear()

        assert dict(spec.settings) == {"SelectAllFrames": True}
        assert dict(spec.record) == {"IsExportVideo": True}

    def test_two_specs_of_the_same_render_are_equal(self) -> None:
        assert prores_master(1080, 1920, 30) == prores_master(1080, 1920, 30)
        assert prores_master(1080, 1920, 30) != prores_master(1080, 1920, 24)

    def test_a_spec_may_ask_for_nothing_beyond_its_format(self) -> None:
        spec = RenderSpec("mov", "ProRes422HQ", ".mov", {}, {})

        assert (dict(spec.settings), dict(spec.record)) == ({}, {})

    @pytest.mark.parametrize("field", ["format", "codec"])
    @pytest.mark.parametrize("value", ["", "   ", "\n", None, 5])
    def test_a_format_or_codec_that_names_nothing_is_refused(
        self, field: str, value: object
    ) -> None:
        with pytest.raises(ValueError, match=f"render {field} must be a non-empty string"):
            replace(prores_master(1080, 1920, 30), **{field: value})  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "extension", [".mov", ".MOV", ".mp4", ".x", ".abcdefghij", ".mp4a", ".AZaz09"]
    )
    def test_an_extension_is_a_dot_and_up_to_ten_letters_or_digits(self, extension: str) -> None:
        spec = replace(prores_master(1080, 1920, 30), extension=extension)

        assert spec.extension == extension

    @pytest.mark.parametrize(
        "extension",
        [
            "",
            "mov",
            ".",
            "..mov",
            ".mo v",
            ".mov\n",
            ".a/b",
            "./mov",
            ".mo-v",
            ".abcdefghijk",
            None,
        ],
    )
    def test_an_extension_that_could_change_the_file_name_is_refused(
        self, extension: object
    ) -> None:
        with pytest.raises(ValueError, match="render extension must look like"):
            replace(prores_master(1080, 1920, 30), extension=extension)  # type: ignore[arg-type]

    @pytest.mark.parametrize("key", ["TargetDir", "CustomName"])
    def test_settings_may_not_name_what_the_renderer_sets(self, key: str) -> None:
        base = prores_master(1080, 1920, 30)

        with pytest.raises(ValueError, match=rf"settings must not name {key}"):
            replace(base, settings={**base.settings, key: "x"})

    @pytest.mark.parametrize("key", ["TimelineName", "TargetDir", "OutputFilename"])
    def test_the_record_may_not_name_what_the_renderer_computes(self, key: str) -> None:
        base = prores_master(1080, 1920, 30)

        with pytest.raises(ValueError, match=rf"record must not name {key}"):
            replace(base, record={**base.record, key: "x"})

    def test_every_reserved_key_is_named_at_once(self) -> None:
        base = prores_master(1080, 1920, 30)

        with pytest.raises(ValueError, match="TargetDir, CustomName"):
            replace(base, settings={**base.settings, "TargetDir": "x", "CustomName": "y"})
        with pytest.raises(ValueError, match="TimelineName, TargetDir, OutputFilename"):
            replace(
                base,
                record={
                    **base.record,
                    "TimelineName": "t",
                    "TargetDir": "d",
                    "OutputFilename": "o",
                },
            )

    @pytest.mark.parametrize("field", ["settings", "record"])
    @pytest.mark.parametrize("value", [None, [("a", 1)], "a=1"])
    def test_settings_and_record_must_be_mappings(self, field: str, value: object) -> None:
        with pytest.raises(ValueError, match=f"render {field} must be a mapping"):
            replace(prores_master(1080, 1920, 30), **{field: value})  # type: ignore[arg-type]


class TestRender:
    def test_writes_a_mov_in_the_render_folder(self, rig: Rig) -> None:
        path = rig.render("master_a")

        assert path == rig.directory / "master_a.mov"
        assert path.stat().st_size > 0

    def test_queues_one_job_that_says_what_was_asked(self, rig: Rig) -> None:
        rig.render("master_a")

        (record,) = rig.records()
        assert record["TimelineName"] == "cut"
        assert record["OutputFilename"] == "master_a.mov"
        assert record["TargetDir"] == str(rig.directory)
        assert (record["AudioBitDepth"], record["AudioSampleRate"]) == (24, 48000)
        assert (record["VideoFormat"], record["VideoCodec"]) == ("QuickTime", "Apple ProRes 422 HQ")
        assert record["IsExportVideo"] is True

    @pytest.mark.parametrize(
        ("rate", "start", "width", "height"),
        [
            (24.0, 86400, 1080, 1920),
            (25.0, 90000, 1920, 1080),
            (30.0, 108000, 1080, 1920),
            (30.0, 108000, 720, 720),
        ],
    )
    def test_the_size_the_rate_and_the_range_follow_the_timeline(
        self, make_rig: Callable[..., Rig], rate: float, start: int, width: int, height: int
    ) -> None:
        rig = make_rig(rate, width, height)

        rig.render()

        (record,) = rig.records()
        (job,) = rig.project.render_jobs.values()
        assert rig.timeline.GetStartFrame() == start
        assert (record["MarkIn"], record["MarkOut"]) == (start, start + FRAMES - 1)
        assert (record["FormatWidth"], record["FormatHeight"]) == (width, height)
        assert record["FrameRate"] == f"{rate:g}"
        assert (job.settings["FormatWidth"], job.settings["FormatHeight"]) == (width, height)
        assert job.settings["FrameRate"] == rate

    def test_sends_exactly_these_settings(self, rig: Rig) -> None:
        rig.render("master_a")

        (job,) = rig.project.render_jobs.values()
        assert job.settings == {
            **MEASURED_SETTINGS,
            "TargetDir": str(rig.directory),
            "CustomName": "master_a",
        }

    def test_asks_for_the_whole_timeline_and_never_overwrites(self, rig: Rig) -> None:
        rig.render()

        assert rig.project.render_settings["SelectAllFrames"] is True
        assert rig.project.render_settings["UseUniqueFilenames"] is False

    def test_asks_for_video_even_when_the_project_was_left_on_sound_only(self, rig: Rig) -> None:
        rig.project.SetRenderSettings({"ExportVideo": False})

        rig.render()

        assert rig.project.render_settings["ExportVideo"] is True
        assert rig.records()[0]["IsExportVideo"] is True

    def test_renders_the_timeline_it_is_given_not_the_open_one(self, rig: Rig) -> None:
        other = add_timeline(rig.project, "other")
        assert rig.project.current is other

        rig.render()

        assert rig.records()[0]["TimelineName"] == "cut"
        assert rig.project.current is rig.timeline

    def test_holds_the_job_to_the_name_of_the_timeline_it_is_given(self, rig: Rig) -> None:
        another = add_timeline(rig.project, "another cut")

        rig.renderer.render(as_api(another), "master_a", rig.spec)

        assert rig.records()[0]["TimelineName"] == "another cut"

    def test_leaves_resolve_on_the_deliver_page(self, rig: Rig) -> None:
        rig.render()

        assert rig.resolve.GetCurrentPage() == "deliver"

    def test_renders_one_file_after_another_with_the_same_renderer(self, rig: Rig) -> None:
        first, second = rig.render("first"), rig.render("second")

        assert (first.name, second.name) == ("first.mov", "second.mov")
        assert [record["OutputFilename"] for record in rig.records()] == ["first.mov", "second.mov"]

    def test_the_file_name_carries_the_extension_of_the_spec(self, rig: Rig) -> None:
        spec = replace(rig.spec, extension=".mp4")

        with pytest.raises(
            ResolveError, match=re.escape("OutputFilename is 'master_a.mov', not 'master_a.mp4'")
        ):
            rig.renderer.render(as_api(rig.timeline), "master_a", spec)

    def test_only_the_settings_of_the_spec_are_sent_besides_the_folder_and_the_name(
        self, rig: Rig
    ) -> None:
        settings = {
            "SelectAllFrames": True,
            "ExportVideo": True,
            "ExportAudio": True,
            "AudioCodec": "lpcm",
            "AudioBitDepth": 16,
            "AudioSampleRate": 44100,
        }
        spec = replace(rig.spec, settings=settings, record={"AudioBitDepth": 16})

        rig.renderer.render(as_api(rig.timeline), "master_a", spec)

        assert rig.project.render_settings == {
            **settings,
            "TargetDir": str(rig.directory),
            "CustomName": "master_a",
        }

    def test_the_job_is_held_to_the_record_of_the_spec(self, rig: Rig) -> None:
        spec = replace(rig.spec, record={**rig.spec.record, "AudioBitDepth": 16})

        with pytest.raises(ResolveError, match="AudioBitDepth is 24, not 16"):
            rig.renderer.render(as_api(rig.timeline), "master_a", spec)

    def test_the_format_and_codec_of_the_spec_are_what_resolve_is_asked_for(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[tuple[str, str]] = []

        def choose(format: str, codec: str) -> bool:
            asked.append((format, codec))
            return True

        monkeypatch.setattr(rig.project, "SetCurrentRenderFormatAndCodec", choose)
        monkeypatch.setattr(
            rig.project,
            "GetCurrentRenderFormatAndCodec",
            lambda: {"format": "mxf", "codec": "XDCAM"},
        )
        rig.project.refuse_add_job = True
        spec = replace(rig.spec, format="mxf", codec="XDCAM", extension=".mxf")

        with pytest.raises(ResolveError, match="refused to queue a render job"):
            rig.renderer.render(as_api(rig.timeline), "master_a", spec)

        assert asked == [("mxf", "XDCAM")]

    @pytest.mark.parametrize("spec", [None, "mov", {"format": "mov"}])
    def test_refuses_something_that_is_not_a_spec(self, rig: Rig, spec: object) -> None:
        with pytest.raises(ValueError, match="must be a RenderSpec"):
            rig.renderer.render(as_api(rig.timeline), "master_a", spec)  # type: ignore[arg-type]

        assert rig.project.render_settings == {}


class TestFractionalRates:
    def test_a_job_whose_rate_is_spelled_unlike_the_guess_is_refused_not_started(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(23.976)

        with pytest.raises(ResolveError, match=re.escape("FrameRate is '24', not '23.976'")):
            rig.render()

        (job,) = rig.project.render_jobs.values()
        assert job.status == "Ready"

    def test_a_spec_with_the_spelling_resolve_uses_renders(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(23.976)
        spec = replace(rig.spec, record={**rig.spec.record, "FrameRate": "24"})

        path = rig.renderer.render(as_api(rig.timeline), "master_a", spec)

        assert path.is_file()
        assert rig.project.render_jobs[rig.records()[0]["JobId"]].settings["FrameRate"] == 23.976


class TestNames:
    @pytest.mark.parametrize("name", INVALID_NAMES)
    def test_refuses_a_name_that_is_not_plain(self, rig: Rig, name: str) -> None:
        with pytest.raises(ValueError, match="must be 1 to 100 letters"):
            rig.render(name)

        assert rig.project.render_settings == {}
        assert list(rig.directory.iterdir()) == []

    @pytest.mark.parametrize("name", [None, 5, b"name"])
    def test_refuses_a_name_that_is_not_text(self, rig: Rig, name: object) -> None:
        with pytest.raises(ValueError, match=r"render name .* must be 1 to 100"):
            rig.render(name)  # type: ignore[arg-type]

    @pytest.mark.parametrize("name", ["a", "Z", "0", "-", "_", "Master-A_1", "AZaz09-_", "x" * 100])
    def test_takes_names_made_of_letters_digits_hyphens_and_underscores(
        self, rig: Rig, name: str
    ) -> None:
        assert rig.render(name).name == f"{name}.mov"

    def test_the_longest_plain_name_is_100_characters(self, rig: Rig) -> None:
        with pytest.raises(ValueError, match="must be 1 to 100"):
            rig.render("x" * 101)

        assert rig.render("x" * 100).is_file()


class TestExistingFiles:
    def test_refuses_a_file_that_exists_and_leaves_it_alone(self, rig: Rig) -> None:
        existing = rig.directory / "master_a.mov"
        existing.write_bytes(b"precious")

        with pytest.raises(ResolveError, match="already exists"):
            rig.render()

        assert existing.read_bytes() == b"precious"
        assert not rig.records()

    def test_an_empty_file_is_in_the_way_too(self, rig: Rig) -> None:
        (rig.directory / "master_a.mov").write_bytes(b"")

        with pytest.raises(ResolveError, match="already exists"):
            rig.render()

    def test_a_folder_of_that_name_is_in_the_way(self, rig: Rig) -> None:
        (rig.directory / "master_a.mov").mkdir()

        with pytest.raises(ResolveError, match="already exists"):
            rig.render()

    def test_a_link_to_nowhere_is_in_the_way(self, rig: Rig) -> None:
        link = rig.directory / "master_a.mov"
        link.symlink_to(rig.directory / "nowhere.mov")

        with pytest.raises(ResolveError, match="already exists"):
            rig.render()

        assert link.is_symlink()
        assert not rig.records()

    def test_a_link_to_a_file_is_in_the_way(self, rig: Rig, tmp_path: Path) -> None:
        other = tmp_path / "other.mov"
        other.write_bytes(b"precious")
        (rig.directory / "master_a.mov").symlink_to(other)

        with pytest.raises(ResolveError, match="already exists"):
            rig.render()

        assert other.read_bytes() == b"precious"

    def test_a_file_of_another_type_with_the_same_name_is_not_in_the_way(self, rig: Rig) -> None:
        (rig.directory / "same.wav").write_bytes(b"x")

        assert rig.render("same").name == "same.mov"

    def test_the_second_render_of_a_name_is_refused(self, rig: Rig) -> None:
        first = rig.render("again")

        with pytest.raises(ResolveError, match="already exists"):
            rig.render("again")

        assert first.stat().st_size > 0
        assert len(rig.records()) == 1


class TestTheFolder:
    def test_refuses_a_relative_folder(self, rig: Rig) -> None:
        with pytest.raises(ValueError, match="absolute"):
            Renderer(rig.studio.session, Path("renders"))

    def test_refuses_a_folder_given_as_text(self, rig: Rig) -> None:
        with pytest.raises(ValueError, match="absolute path"):
            Renderer(rig.studio.session, str(rig.directory))  # type: ignore[arg-type]

    def test_refuses_a_folder_that_is_missing(self, rig: Rig, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="not an existing folder"):
            Renderer(rig.studio.session, tmp_path / "volume" / "nowhere")

    def test_refuses_a_file_in_place_of_the_folder(self, rig: Rig, tmp_path: Path) -> None:
        plain = tmp_path / "volume" / "plain"
        plain.write_bytes(b"x")

        with pytest.raises(ValueError, match="not an existing folder"):
            Renderer(rig.studio.session, plain)

    def test_a_folder_that_disappears_after_the_renderer_was_made_is_named(self, rig: Rig) -> None:
        rig.directory.rmdir()

        with pytest.raises(ResolveError, match="does not exist"):
            rig.render()

        assert not rig.records()

    def test_refuses_a_folder_outside_every_volume(self, rig: Rig, tmp_path: Path) -> None:
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()

        with pytest.raises(
            ResolveError,
            match=r"under a Media Storage volume \(.*\); Resolve would open a blocking dialog",
        ):
            rig.render_in(elsewhere)

        assert not rig.records()
        assert rig.project.render_settings == {}

    def test_the_message_lists_the_volumes_there_are(self, rig: Rig, tmp_path: Path) -> None:
        rig.resolve.storage.volumes = [str(tmp_path / "volume"), "/mnt/other"]
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        listing = re.escape(f"({tmp_path}/volume, /mnt/other)")

        with pytest.raises(ResolveError, match=listing):
            rig.render_in(elsewhere)

    def test_a_folder_named_like_a_volume_with_more_letters_is_outside_it(
        self, rig: Rig, tmp_path: Path
    ) -> None:
        sibling = tmp_path / "volume2"
        sibling.mkdir()

        with pytest.raises(ResolveError, match="not under a Media Storage volume"):
            rig.render_in(sibling)

    def test_takes_a_folder_deep_inside_a_volume(self, rig: Rig, tmp_path: Path) -> None:
        deep = tmp_path / "volume" / "a" / "b"
        deep.mkdir(parents=True)

        assert rig.render_in(deep).is_file()

    def test_takes_the_volume_itself(self, rig: Rig, tmp_path: Path) -> None:
        assert rig.render_in(tmp_path / "volume").is_file()

    def test_takes_a_folder_under_any_of_several_volumes(self, rig: Rig, tmp_path: Path) -> None:
        second = tmp_path / "second"
        second.mkdir()
        rig.resolve.storage.volumes = ["/mnt/none", str(second)]

        assert rig.render_in(second).is_file()

    def test_a_volume_listed_with_a_trailing_slash_still_holds_its_folders(
        self, rig: Rig, tmp_path: Path
    ) -> None:
        rig.resolve.storage.volumes = [f"{tmp_path / 'volume'}/"]

        assert rig.render().is_file()

    def test_says_so_when_no_volume_is_mounted(self, rig: Rig) -> None:
        rig.resolve.storage.volumes = []

        with pytest.raises(ResolveError, match="none mounted"):
            rig.render()

    @pytest.mark.parametrize("answer", [None, False])
    def test_a_volume_list_that_resolve_does_not_give_counts_as_none_mounted(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch, answer: object
    ) -> None:
        monkeypatch.setattr(rig.resolve.storage, "GetMountedVolumeList", lambda: answer)

        with pytest.raises(ResolveError, match="none mounted"):
            rig.render()

    def test_a_media_storage_that_resolve_does_not_give_counts_as_none_mounted(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rig.resolve, "GetMediaStorage", lambda: None)

        with pytest.raises(ResolveError, match="none mounted"):
            rig.render()

    def test_a_way_out_of_the_volume_by_dots_is_refused(self, rig: Rig, tmp_path: Path) -> None:
        (tmp_path / "elsewhere").mkdir()
        sneaky = tmp_path / "volume" / ".." / "elsewhere"

        with pytest.raises(ResolveError, match="not under a Media Storage volume"):
            rig.render_in(sneaky)

    def test_a_way_in_and_out_again_by_dots_stays_inside(self, rig: Rig, tmp_path: Path) -> None:
        roundabout = tmp_path / "volume" / "renders" / ".." / "renders"

        assert rig.render_in(roundabout).is_file()


class TestLinksToTheFolder:
    def test_a_link_inside_the_volume_that_leads_outside_is_refused(
        self, rig: Rig, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        link = tmp_path / "volume" / "link"
        link.symlink_to(elsewhere)

        with pytest.raises(ResolveError, match="not under a Media Storage volume") as raised:
            rig.render_in(link)

        assert f"which leads to {elsewhere}" in str(raised.value)
        assert list(elsewhere.iterdir()) == []

    def test_a_link_outside_the_volume_that_leads_inside_is_refused_too(
        self, rig: Rig, tmp_path: Path
    ) -> None:
        # Resolve may judge the path as written, so only a path that is right both ways passes.
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        link = elsewhere / "link"
        link.symlink_to(rig.directory)

        with pytest.raises(ResolveError, match="not under a Media Storage volume"):
            rig.render_in(link)

        assert not rig.records()

    def test_a_link_that_stays_inside_the_volume_is_taken(self, rig: Rig, tmp_path: Path) -> None:
        link = tmp_path / "volume" / "alias"
        link.symlink_to(rig.directory)

        assert rig.render_in(link).parent == link

    def test_a_volume_that_is_itself_a_link_holds_its_folders_by_either_path(
        self, rig: Rig, tmp_path: Path
    ) -> None:
        alias = tmp_path / "alias"
        alias.symlink_to(tmp_path / "volume")
        rig.resolve.storage.volumes = [str(alias)]

        assert rig.render_in(alias / "renders").is_file()

    def test_a_plain_folder_is_named_without_a_link_to_follow(
        self, rig: Rig, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()

        with pytest.raises(ResolveError) as raised:
            rig.render_in(elsewhere)

        assert "which leads to" not in str(raised.value)


class TestRendererArguments:
    @pytest.mark.parametrize("poll_s", [-1, -0.001, float("nan"), float("inf"), "1", None, True])
    def test_refuses_a_poll_interval_that_is_not_a_number_of_seconds(
        self, rig: Rig, poll_s: object
    ) -> None:
        with pytest.raises(ValueError, match="poll interval must be 0 or more"):
            Renderer(rig.studio.session, rig.directory, poll_s=poll_s)  # type: ignore[arg-type]

    @pytest.mark.parametrize("poll_s", [0, 0.0, 0.001, 5])
    def test_takes_a_poll_interval_from_nothing_up(self, rig: Rig, poll_s: float) -> None:
        Renderer(rig.studio.session, rig.directory, poll_s=poll_s)

    @pytest.mark.parametrize(
        "timeout_s", [0, 0.0, -5, float("nan"), float("inf"), -float("inf"), "300", None, True]
    )
    def test_refuses_a_timeout_that_is_not_positive(self, rig: Rig, timeout_s: object) -> None:
        with pytest.raises(ValueError, match="timeout must be a positive number"):
            Renderer(rig.studio.session, rig.directory, timeout_s=timeout_s)  # type: ignore[arg-type]

    def test_takes_the_smallest_timeout_that_waits_at_all(self, rig: Rig) -> None:
        Renderer(rig.studio.session, rig.directory, timeout_s=0.001)

    def test_refuses_a_missing_timeline_before_touching_resolve(self, rig: Rig) -> None:
        other = add_timeline(rig.project, "other")

        with pytest.raises(ValueError, match="a timeline is needed to render, got None"):
            rig.renderer.render(None, "master_a", rig.spec)  # type: ignore[arg-type]

        assert rig.project.current is other
        assert rig.project.render_settings == {}
        assert not rig.records()


class TestSettersAreReadBack:
    @pytest.mark.parametrize(
        ("setter", "answer", "fragment"),
        [
            ("SetCurrentRenderFormatAndCodec", False, "refused to choose mov/ProRes422HQ"),
            ("SetCurrentRenderFormatAndCodec", None, "refused to choose mov/ProRes422HQ"),
            (
                "GetCurrentRenderFormatAndCodec",
                {"format": "mp4", "codec": "H264"},
                "chose the render format",
            ),
            (
                "GetCurrentRenderFormatAndCodec",
                {"format": "mov", "codec": ""},
                "chose the render format",
            ),
            ("GetCurrentRenderFormatAndCodec", None, "chose the render format None"),
            ("SetCurrentRenderMode", False, "refused to render as a single clip"),
            ("SetCurrentRenderMode", None, "refused to render as a single clip"),
            ("GetCurrentRenderMode", 0, "did not switch to single-clip"),
            ("SetRenderSettings", False, "refused to apply the render settings"),
            ("SetRenderSettings", None, "refused to apply the render settings"),
        ],
    )
    def test_names_the_call_that_did_not_take(
        self,
        rig: Rig,
        monkeypatch: pytest.MonkeyPatch,
        setter: str,
        answer: object,
        fragment: str,
    ) -> None:
        monkeypatch.setattr(rig.project, setter, lambda *args, **kwargs: answer)

        with pytest.raises(ResolveError, match=fragment):
            rig.render()

        assert not rig.records()

    def test_the_message_names_the_format_that_was_wanted(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            rig.project,
            "GetCurrentRenderFormatAndCodec",
            lambda: {"format": "mp4", "codec": "H264"},
        )

        with pytest.raises(ResolveError, match="not mov/ProRes422HQ"):
            rig.render()


class TestTheQueuedJobIsChecked:
    def test_the_list_of_wrong_values_covers_every_field_a_job_is_held_to(self) -> None:
        held_to = set(prores_master(1080, 1920, 30).record) | RENDERER_RECORD

        assert set(WRONG_RECORD) == held_to

    @pytest.mark.parametrize("key", sorted(WRONG_RECORD))
    def test_a_job_that_differs_in_any_field_is_never_started(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch, key: str
    ) -> None:
        tamper_with_the_queued_job(rig.project, monkeypatch, {key: WRONG_RECORD[key]})

        with pytest.raises(ResolveError, match="not what was asked for") as raised:
            rig.render()

        assert f"{key} is {WRONG_RECORD[key]!r}" in str(raised.value)
        assert "stays in the queue" in str(raised.value)
        (job,) = rig.project.render_jobs.values()
        assert job.status == "Ready"
        assert list(rig.directory.iterdir()) == []

    @pytest.mark.parametrize("key", sorted(MEASURED_RECORD))
    def test_a_job_whose_record_lacks_a_field_is_never_started(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch, key: str
    ) -> None:
        tamper_with_the_queued_job(rig.project, monkeypatch, {}, missing=[key])

        with pytest.raises(ResolveError, match=rf"{key} is None, not ") as raised:
            rig.render()

        assert "stays in the queue" in str(raised.value)

    @pytest.mark.parametrize(
        ("mark_in", "mark_out"),
        [
            (108000, 108000 + FRAMES - 2),
            (108000, 108000 + FRAMES),
            (108000, 108000 + 100),
            (108000 + 5, 108000 + FRAMES - 1),
            (108000 - 1, 108000 + FRAMES - 1),
            (108000 + FRAMES - 1, 108000),
            (None, 108000 + FRAMES - 1),
            (108000, None),
        ],
    )
    def test_a_job_that_covers_only_part_of_the_timeline_is_never_started(
        self,
        rig: Rig,
        monkeypatch: pytest.MonkeyPatch,
        mark_in: int | None,
        mark_out: int | None,
    ) -> None:
        tamper_with_the_queued_job(
            rig.project, monkeypatch, {"MarkIn": mark_in, "MarkOut": mark_out}
        )
        covered = f"it covers frames {mark_in} to {mark_out}, not the whole timeline"

        with pytest.raises(ResolveError, match=covered):
            rig.render()

        (job,) = rig.project.render_jobs.values()
        assert job.status == "Ready"

    def test_names_every_difference_at_once_with_where_it_lands_first(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        changes = {
            "FormatWidth": 1,
            "OutputFilename": "y.mov",
            "TargetDir": "/x",
            "TimelineName": "z",
            "MarkOut": 1,
        }
        tamper_with_the_queued_job(rig.project, monkeypatch, changes)

        with pytest.raises(ResolveError) as raised:
            rig.render()

        assert (
            "(TimelineName is 'z', not 'cut'; "
            f"TargetDir is '/x', not '{rig.directory}'; "
            "OutputFilename is 'y.mov', not 'master_a.mov'; "
            "FormatWidth is 1, not 1080; "
            "it covers frames 108000 to 1, not the whole timeline)"
        ) in str(raised.value)

    def test_a_job_missing_from_the_list_is_an_error(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rig.project, "GetRenderJobList", list)

        with pytest.raises(ResolveError, match="no record of render job"):
            rig.render()

    def test_a_list_that_resolve_does_not_give_is_the_same_error(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rig.project, "GetRenderJobList", lambda: None)

        with pytest.raises(ResolveError, match="no record of render job"):
            rig.render()

    def test_each_render_is_read_from_its_own_record_beside_jobs_left_in_the_queue(
        self, rig: Rig
    ) -> None:
        rig.project.SetCurrentRenderFormatAndCodec("mov", "ProRes422HQ")
        stale = {**rig.spec.settings, "TargetDir": str(rig.directory), "CustomName": "stale"}
        rig.project.SetRenderSettings(stale)
        rig.project.AddRenderJob()

        assert rig.render("master_a").name == "master_a.mov"
        assert rig.render("master_b").name == "master_b.mov"

        queued = [record["OutputFilename"] for record in rig.records()]
        assert queued == ["stale.mov", "master_a.mov", "master_b.mov"]


class TestJobProblems:
    @pytest.fixture
    def timeline(self) -> FakeTimeline:
        return add_timeline(project_at(30.0), "t")

    @pytest.fixture
    def marks(self, timeline: FakeTimeline) -> dict[str, int]:
        return {"MarkIn": timeline.GetStartFrame(), "MarkOut": timeline.GetEndFrame() - 1}

    def test_a_record_that_matches_has_no_problem(
        self, timeline: FakeTimeline, marks: dict[str, int]
    ) -> None:
        assert job_problems({"A": 1, **marks}, {"A": 1}, as_api(timeline)) == []

    def test_fields_nobody_asked_about_are_ignored(
        self, timeline: FakeTimeline, marks: dict[str, int]
    ) -> None:
        record = {"A": 1, "PresetName": "Audio Only", **marks}

        assert job_problems(record, {"A": 1}, as_api(timeline)) == []

    def test_a_field_that_differs_is_named_with_both_values(
        self, timeline: FakeTimeline, marks: dict[str, int]
    ) -> None:
        assert job_problems({"A": 1, **marks}, {"A": 2}, as_api(timeline)) == ["A is 1, not 2"]

    def test_a_field_the_record_lacks_reads_as_none(
        self, timeline: FakeTimeline, marks: dict[str, int]
    ) -> None:
        assert job_problems(marks, {"A": 2}, as_api(timeline)) == ["A is None, not 2"]

    def test_the_fields_come_in_the_order_they_were_asked_in_and_the_range_last(
        self, timeline: FakeTimeline
    ) -> None:
        record = {"A": 0, "B": 0, "MarkIn": 0, "MarkOut": 0}

        problems = job_problems(record, {"B": 1, "A": 1}, as_api(timeline))

        assert problems == [
            "B is 0, not 1",
            "A is 0, not 1",
            "it covers frames 0 to 0, not the whole timeline",
        ]

    def test_the_whole_timeline_runs_from_its_start_to_the_frame_before_its_end(
        self, timeline: FakeTimeline, marks: dict[str, int]
    ) -> None:
        assert marks == {"MarkIn": 108000, "MarkOut": 108000 + FRAMES - 1}
        assert job_problems(marks, {}, as_api(timeline)) == []

    @pytest.mark.parametrize(
        ("in_offset", "out_offset"), [(1, 0), (-1, 0), (0, 1), (0, -1), (FRAMES - 1, 1 - FRAMES)]
    )
    def test_any_other_range_is_named(
        self, timeline: FakeTimeline, marks: dict[str, int], in_offset: int, out_offset: int
    ) -> None:
        first, last = marks["MarkIn"] + in_offset, marks["MarkOut"] + out_offset
        record = {"MarkIn": first, "MarkOut": last}

        problems = job_problems(record, {}, as_api(timeline))

        assert problems == [f"it covers frames {first} to {last}, not the whole timeline"]

    def test_a_record_without_a_range_is_named_with_nones(self, timeline: FakeTimeline) -> None:
        problems = job_problems({}, {}, as_api(timeline))

        assert problems == ["it covers frames None to None, not the whole timeline"]

    def test_read_only_mappings_are_as_good_as_dicts(
        self, timeline: FakeTimeline, marks: dict[str, int]
    ) -> None:
        record, wanted = MappingProxyType({"A": 1, **marks}), MappingProxyType({"A": 2})

        assert job_problems(record, wanted, as_api(timeline)) == ["A is 1, not 2"]

    @pytest.mark.parametrize("bad", [None, [], "A", 5, ("A", 1)])
    def test_refuses_a_job_record_that_is_no_mapping(
        self, timeline: FakeTimeline, bad: object
    ) -> None:
        with pytest.raises(
            ValueError, match=rf"the job record must be a mapping, got {re.escape(repr(bad))}"
        ):
            job_problems(bad, {}, as_api(timeline))  # type: ignore[arg-type]

    @pytest.mark.parametrize("bad", [None, [], "A", 5, ("A", 1)])
    def test_refuses_wanted_fields_that_are_no_mapping(
        self, timeline: FakeTimeline, bad: object
    ) -> None:
        with pytest.raises(
            ValueError, match=rf"the wanted fields must be a mapping, got {re.escape(repr(bad))}"
        ):
            job_problems({}, bad, as_api(timeline))  # type: ignore[arg-type]

    def test_refuses_a_missing_timeline(self) -> None:
        with pytest.raises(ValueError, match="a timeline is needed to check the job's range"):
            job_problems({}, {}, None)  # type: ignore[arg-type]


class TestStarting:
    def test_names_a_job_resolve_will_not_queue(self, rig: Rig) -> None:
        rig.project.refuse_add_job = True

        with pytest.raises(ResolveError, match="refused to queue a render job for timeline 'cut'"):
            rig.render()

    @pytest.mark.parametrize("answer", [True, False])
    def test_a_start_that_leaves_the_job_ready_is_an_error_whatever_resolve_answered(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch, answer: bool
    ) -> None:
        monkeypatch.setattr(rig.project, "StartRendering", lambda ids, interactive=False: answer)

        with pytest.raises(ResolveError, match="would not start render job") as raised:
            rig.render()

        assert "stays in the queue" in str(raised.value)
        (job,) = rig.project.render_jobs.values()
        assert job.status == "Ready"

    def test_a_start_answered_false_for_a_job_that_began_is_followed(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        start = rig.project.StartRendering

        def began_but_denied(job_ids: list[str], interactive: bool = False) -> bool:
            start(job_ids, interactive)
            return False

        monkeypatch.setattr(rig.project, "StartRendering", began_but_denied)

        assert rig.render().is_file()
        assert len(rig.records()) == 1

    def test_the_start_is_for_the_one_job_and_not_interactive(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[tuple[list[str], bool]] = []
        start = rig.project.StartRendering

        def spy(job_ids: list[str], interactive: bool = False) -> bool:
            asked.append((list(job_ids), interactive))
            return start(job_ids, interactive)

        monkeypatch.setattr(rig.project, "StartRendering", spy)

        rig.render()

        (job_id,) = rig.project.render_jobs
        assert asked == [([job_id], False)]

    @pytest.mark.parametrize("status", [None, {}])
    def test_a_status_resolve_does_not_give_after_the_start_is_an_error(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch, status: object
    ) -> None:
        monkeypatch.setattr(rig.project, "GetRenderJobStatus", lambda job: status)

        with pytest.raises(ResolveError, match="no status for render job"):
            rig.render()

    def test_does_not_start_beside_a_render_in_progress(self, rig: Rig) -> None:
        other = add_timeline(rig.project, "other")
        rig.project.render_polls = 10
        rig.project.SetCurrentRenderFormatAndCodec("mov", "ProRes422HQ")
        rig.project.SetRenderSettings(
            {**rig.spec.settings, "TargetDir": "/x", "CustomName": "busy"}
        )
        busy = rig.project.AddRenderJob()
        rig.project.StartRendering([busy])

        with pytest.raises(ResolveError, match="rendering something else"):
            rig.render()

        assert len(rig.records()) == 1
        assert rig.project.current is other


class TestWaiting:
    def test_waits_through_the_polls_until_the_job_completes(self, rig: Rig) -> None:
        rig.project.render_polls = 6

        assert rig.render().is_file()

    @pytest.mark.parametrize(("given", "pause"), [(None, 0.5), (0.25, 0.25), (0, 0)])
    def test_pauses_between_polls_for_the_interval_it_was_given(
        self, rig: Rig, waits: ManualTime, given: float | None, pause: float
    ) -> None:
        rig.project.render_polls = 6
        renderer = (
            rig.renderer
            if given is None
            else Renderer(rig.studio.session, rig.directory, poll_s=given)
        )

        renderer.render(as_api(rig.timeline), "master_a", rig.spec)

        assert waits.sleeps == [pause] * 4

    @pytest.mark.parametrize(("timeout", "seconds"), [({}, 300), ({"timeout_s": 45.0}, 45)])
    def test_gives_up_after_the_timeout_and_by_default_after_five_minutes(
        self, rig: Rig, waits: ManualTime, timeout: dict[str, float], seconds: int
    ) -> None:
        rig.project.render_polls = 10**9
        renderer = Renderer(rig.studio.session, rig.directory, **timeout)

        with pytest.raises(
            ResolveError,
            match=f"timed out after {seconds} s waiting for the render of timeline 'cut'",
        ):
            renderer.render(as_api(rig.timeline), "master_a", rig.spec)

        assert seconds < waits.now <= seconds + 0.5

    def test_a_job_left_unfinished_leaves_no_file_behind_the_error(self, rig: Rig) -> None:
        rig.project.render_polls = 10**9
        renderer = Renderer(rig.studio.session, rig.directory, timeout_s=3)

        with pytest.raises(ResolveError, match="timed out"):
            renderer.render(as_api(rig.timeline), "master_a", rig.spec)

        assert list(rig.directory.iterdir()) == []

    def test_reports_the_reason_a_job_failed(self, rig: Rig) -> None:
        rig.project.render_error = "disk full"

        with pytest.raises(
            ResolveError, match="the render of timeline 'cut' ended as Failed: disk full"
        ):
            rig.render()

        assert list(rig.directory.iterdir()) == []

    @pytest.mark.parametrize("state", ["Failed", "Cancelled"])
    def test_says_so_when_resolve_gives_no_reason(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch, state: str
    ) -> None:
        start = rig.project.StartRendering

        def start_then_end(job_ids: list[str], interactive: bool = False) -> bool:
            started = start(job_ids, interactive)
            monkeypatch.setattr(rig.project, "GetRenderJobStatus", lambda job: {"JobStatus": state})
            return started

        monkeypatch.setattr(rig.project, "StartRendering", start_then_end)

        with pytest.raises(ResolveError, match=f"ended as {state}: Resolve gave no reason"):
            rig.render()

    def test_a_job_that_resolve_stops_describing_mid_render_is_an_error(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        rig.project.render_polls = 10**9
        real = rig.project.GetRenderJobStatus
        asked: list[str] = []

        def vanishing(job: str) -> Mapping[str, Any] | None:
            asked.append(job)
            return real(job) if len(asked) == 1 else None

        monkeypatch.setattr(rig.project, "GetRenderJobStatus", vanishing)

        with pytest.raises(ResolveError, match="no status for render job"):
            rig.render()

    def test_stops_when_a_dialog_blocks_resolve(self, rig: Rig) -> None:
        rig.project.render_polls = 10**9
        blocked = ResolveSession(
            as_api(rig.resolve),
            rig.studio.session.project_name,
            dialogs=ScriptedProbe(default=True),
        )

        with pytest.raises(ResolveError, match="a dialog is open in Resolve"):
            Renderer(blocked, rig.directory).render(as_api(rig.timeline), "master_a", rig.spec)

    def test_stops_when_the_dialog_check_cannot_run(self, rig: Rig) -> None:
        rig.project.render_polls = 10**9
        blind = ScriptedProbe(default=ResolveError("cannot look for dialogs: no display"))
        session = ResolveSession(
            as_api(rig.resolve), rig.studio.session.project_name, dialogs=blind
        )

        with pytest.raises(ResolveError, match="cannot look for dialogs"):
            Renderer(session, rig.directory).render(as_api(rig.timeline), "master_a", rig.spec)

    def test_a_done_job_whose_file_is_missing_is_an_error(self, rig: Rig) -> None:
        rig.project.render_output = write_nothing

        with pytest.raises(
            ResolveError,
            match=r"render of timeline 'cut' done, but .*master_a\.mov is missing or empty",
        ):
            rig.render()

    def test_a_done_job_whose_file_is_empty_is_an_error(self, rig: Rig) -> None:
        rig.project.render_output = write_empty

        with pytest.raises(ResolveError, match="missing or empty"):
            rig.render()

    def test_a_done_job_whose_output_is_a_folder_is_an_error(self, rig: Rig) -> None:
        rig.project.render_output = write_a_folder

        with pytest.raises(ResolveError, match="missing or empty"):
            rig.render()


class TestWhatIsLogged:
    @pytest.fixture(autouse=True)
    def capture_info(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.renders")

    def test_a_render_logs_where_it_starts_and_how_big_the_file_is(
        self, rig: Rig, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = rig.render()

        assert f"rendering timeline 'cut' to {path}" in caplog.text
        assert "rendered timeline 'cut' in " in caplog.text
        assert "6 bytes" in caplog.text
        assert errors_logged(caplog) == []

    def test_a_refused_job_is_logged_as_an_error_with_its_differences(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        tamper_with_the_queued_job(rig.project, monkeypatch, {"FormatWidth": 1})

        with pytest.raises(ResolveError):
            rig.render()

        (job_id,) = rig.project.render_jobs
        assert errors_logged(caplog) == [
            f"render 'master_a' failed: render job {job_id} for timeline 'cut' is not what was "
            "asked for (FormatWidth is 1, not 1080); it was not started and stays in the queue"
        ]

    def test_a_start_that_did_not_take_is_logged_as_an_error(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        monkeypatch.setattr(rig.project, "StartRendering", lambda ids, interactive=False: True)

        with pytest.raises(ResolveError):
            rig.render()

        (job_id,) = rig.project.render_jobs
        assert errors_logged(caplog) == [
            f"render 'master_a' failed: Resolve would not start render job {job_id} "
            "for timeline 'cut'; it stays in the queue"
        ]

    def test_a_failed_render_is_logged_with_its_reason(
        self, rig: Rig, caplog: pytest.LogCaptureFixture
    ) -> None:
        rig.project.render_error = "disk full"

        with pytest.raises(ResolveError):
            rig.render()

        assert errors_logged(caplog) == [
            "render 'master_a' failed: the render of timeline 'cut' ended as Failed: disk full"
        ]

    def test_a_file_that_is_not_there_is_logged_as_an_error(
        self, rig: Rig, caplog: pytest.LogCaptureFixture
    ) -> None:
        rig.project.render_output = write_nothing

        with pytest.raises(ResolveError):
            rig.render()

        assert errors_logged(caplog) == [
            "render 'master_a' failed: Resolve reports the render of timeline 'cut' done, "
            f"but {rig.directory / 'master_a.mov'} is missing or empty"
        ]

    def test_a_refusal_before_resolve_is_touched_is_logged_too(
        self, rig: Rig, caplog: pytest.LogCaptureFixture
    ) -> None:
        taken = rig.render()
        caplog.clear()

        with pytest.raises(ResolveError):
            rig.render()

        assert errors_logged(caplog) == [
            f"render 'master_a' failed: {taken} already exists: pick a new render name"
        ]

    @pytest.mark.parametrize("name", ["two words", None])
    def test_a_bad_argument_is_the_callers_to_fix_and_not_logged_as_a_failure(
        self, rig: Rig, caplog: pytest.LogCaptureFixture, name: str | None
    ) -> None:
        with pytest.raises(ValueError, match="render name"):
            rig.render(name)  # type: ignore[arg-type]

        assert errors_logged(caplog) == []


class TestTheProjectIsChecked:
    def test_refuses_when_another_project_is_open(self, rig: Rig) -> None:
        rig.resolve.manager.projects["other"] = FakeProject("other")
        rig.resolve.manager.LoadProject("other")

        with pytest.raises(ResolveError, match="not 'studio'"):
            rig.render()

    def test_a_timeline_resolve_will_not_open_is_named(self, rig: Rig) -> None:
        rig.project.accepts_timeline = False

        with pytest.raises(ResolveError, match="could not open timeline 'cut'"):
            rig.render()

        assert not rig.records()
