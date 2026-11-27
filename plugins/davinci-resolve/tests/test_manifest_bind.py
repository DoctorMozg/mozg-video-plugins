"""dvr-manifest bind: folder, ledger and skeleton to a manifest, end to end over stand-in files."""

from __future__ import annotations

import hashlib
import re
import stat
import time
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest
from bind_docs import MEASURED_S, stand_in, thirty_fps
from bind_rig import NOON, Rig
from dvrkit.manifest import CheckReport
from dvrkit.manifest_bind import STATUSES, Binder, BindRequest, BindResult
from dvrkit.manifest_bind_io import (
    BindInputError,
    BindRefused,
    StreamingHasher,
    derive_manifest_id,
)
from dvrkit.manifest_checks import Finding
from dvrkit.probe import FfprobeUnavailableError, MediaProber
from dvrkit.report import quoted
from ledger_docs import ENDPOINT, LEDGER_ID, Doc, delivered, ledger_document, ledger_entry
from manifest_docs import bundled_version, exported_lipsync_stem, manifest, shot, stem
from media_files import ClipSpec, make_clip, requires_ffmpeg
from probe_docs import healthy_media

ID_PATTERN = re.compile(r"bind-2026-10-21-[0-9a-f]{8}")
NO_PICTURE = healthy_media(kind="audio", video=None, video_streams=0)


def exactly(message: str) -> str:
    return f"^{re.escape(message)}$"


class CountingHasher:
    """The real hasher, which remembers every file it was asked to read."""

    def __init__(self) -> None:
        self.paths: list[Path] = []
        self._hasher = StreamingHasher()

    def digest(self, path: Path) -> str:
        self.paths.append(path)
        return self._hasher.digest(path)


class StubChecker:
    """A checker that gives a fixed report and remembers how it was asked."""

    def __init__(self, findings: tuple[Finding, ...] = (), *, only_for_files: bool = False) -> None:
        self.findings = findings
        self.only_for_files = only_for_files
        self.calls: list[tuple[Path | None, bool]] = []

    def lifted(self, document: Mapping[str, object]) -> Mapping[str, object]:
        return document

    def check_document(
        self, document: object, base: Path | None = None, verify_files: bool = False
    ) -> CheckReport:
        self.calls.append((base, verify_files))
        return CheckReport(None, self.findings if verify_files or not self.only_for_files else ())


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def plan(
    *shots: Doc, stems: Sequence[Doc] = (), sources: Doc | None = None, **project: object
) -> Doc:
    """A skeleton of a 1920x1080 project, which the healthy stand-in clips fit."""
    document = manifest(list(shots), stems, width=1920, height=1080)
    cast("Doc", document["project"]).update(project)
    if sources is not None:
        document["sources"] = sources
    return document


class TestShotsOfFiles:
    def test_clips_become_shots_in_natural_order(self, rig: Rig) -> None:
        rig.add("s10.mp4", "s2.mp4", "s1.mp4", "s100.mp4")

        result = rig.bind()

        assert result.written
        assert list(rig.shots()) == ["s1", "s2", "s10", "s100"]
        assert [item["order"] for item in rig.shots().values()] == [1, 2, 3, 4]
        assert dict(result.counts) == {
            "planned": 0,
            "ok": 4,
            "missing": 0,
            "refused": 0,
            "stale": 0,
        }
        assert rig.check_written() == []

    def test_the_project_is_what_the_options_say(self, rig: Rig) -> None:
        rig.add("s1.mp4")

        rig.bind(name="Demo", language="en")

        assert rig.manifest()["project"] == {
            "name": "Demo",
            "timeline_fps": 24,
            "fps_reason": "given with --fps",
            "width": 1920,
            "height": 1080,
            "language": "en",
            "disclosure": {"ai_generated": True},
        }
        assert rig.manifest()["created_at"] == "2026-10-21T12:00:00Z"
        assert ID_PATTERN.fullmatch(str(rig.manifest()["manifest_id"]))

    def test_the_rate_that_all_clips_share_is_the_timeline_rate(self, rig: Rig) -> None:
        rig.add("s1.mp4", "s2.mp4")

        rig.bind(fps=None)

        project = cast("Doc", rig.manifest()["project"])
        assert (project["timeline_fps"], project["fps_reason"]) == (
            24,
            "every probed clip has r_frame_rate 24/1",
        )

    def test_clips_that_disagree_on_the_rate_stop_the_run(self, rig: Rig) -> None:
        rig.add("s1.mp4", "s2.mp4")
        rig.prober.answer("s2.mp4", thirty_fps())

        with pytest.raises(BindRefused, match="the clips run at 2 different frame rates"):
            rig.bind(fps=None)

        assert not rig.out.exists()

    def test_a_size_is_needed_without_a_skeleton(self, rig: Rig) -> None:
        rig.add("s1.mp4")

        with pytest.raises(BindInputError, match="--size is required without --skeleton"):
            rig.bind(size=None)

    def test_the_highest_take_that_works_counts_and_the_others_are_named(self, rig: Rig) -> None:
        rig.add("s1_a1.mp4", "s1_a2.mp4", "s1_a3.mp4")
        rig.prober.answer("s1_a3.mp4", NO_PICTURE)

        rig.bind()

        first = rig.shots()["s1"]
        assert (first["status"], first["attempt"], first["file"]) == ("ok", 2, "clips/s1_a2.mp4")
        assert str(first["note"]).startswith(
            "Attempt 3 was passed over: the probe fails the file (no_video)"
        )
        assert rig.check_written() == []

    def test_two_files_for_one_take_refuse_the_shot(self, rig: Rig) -> None:
        rig.add("s1.mp4", "s1_a1.mp4", "s2.mp4")

        result = rig.bind()

        refused = rig.shots()["s1"]
        assert refused["status"] == "refused"
        assert "file" not in refused
        assert cast("list[Doc]", refused["qc"])[0]["code"] == "ambiguous_files"
        assert [item.shot_id for item in result.attention] == ["s1"]
        assert rig.check_written() == []

    def test_a_file_the_probe_fails_is_refused_and_the_manifest_is_still_written(
        self, rig: Rig
    ) -> None:
        rig.add("s1.mp4", "s2.mp4")
        rig.prober.answer("s2.mp4", NO_PICTURE)

        result = rig.bind()

        assert result.written
        assert result.counts["refused"] == 1
        assert rig.shots()["s2"]["status"] == "refused"
        assert rig.shots()["s2"]["file"] == "clips/s2.mp4"
        assert rig.check_written() == []

    def test_files_that_are_no_clips_or_no_shot_names_are_listed(self, rig: Rig) -> None:
        rig.add("s1.mp4", "кадр 1.mp4", "s 2.mp4")
        (rig.clips / "notes.txt").write_text("x", encoding="utf-8")

        result = rig.bind()

        assert list(rig.shots()) == ["s1"]
        assert sorted(item.name for item in result.ignored) == [
            "notes.txt",
            "s 2.mp4",
            "кадр 1.mp4",
        ]
        assert rig.check_written() == []

    def test_an_empty_folder_writes_nothing(self, rig: Rig) -> None:
        rig.clips.mkdir()

        result = rig.bind()

        assert not result.written
        assert result.reason == "nothing binds to a shot: no file and no ledger entry names one"
        assert not rig.out.exists()

    def test_a_folder_with_a_space_and_letters_of_any_script_works(self, tmp_path: Path) -> None:
        root = tmp_path / "Мой проект 2"
        root.mkdir()
        spaced = Rig(root)
        spaced.add("s1.mp4")

        spaced.bind()

        assert spaced.shots()["s1"]["file"] == "clips/s1.mp4"
        assert spaced.check_written() == []

    def test_a_clip_that_is_a_link_is_named_by_the_file_it_leads_to(
        self, rig: Rig, tmp_path: Path
    ) -> None:
        real = stand_in(tmp_path / "elsewhere", "real.mp4")
        rig.clips.mkdir()
        (rig.clips / "s1.mp4").symlink_to(real)

        rig.bind()

        assert rig.shots()["s1"]["file"] == str(real.resolve())
        assert rig.check_written() == []

    def test_a_link_into_the_media_root_is_named_from_it(self, rig: Rig, tmp_path: Path) -> None:
        elsewhere = tmp_path / "elsewhere"
        real = stand_in(elsewhere, "real.mp4")
        rig.clips.mkdir()
        (rig.clips / "s1.mp4").symlink_to(real)

        rig.bind(media_root=elsewhere)

        assert rig.shots()["s1"]["file"] == "real.mp4"
        assert cast("Doc", rig.manifest()["project"])["media_root"] == str(elsewhere.resolve())
        assert rig.check_written() == []


class TestShotsOfALedger:
    def entry(self, rig: Rig, state: str, **fields: object) -> Doc:
        entry = ledger_entry(state=state, files=[delivered(rig.clip("g1.mp4"))])
        entry.update(fields)
        return entry

    @pytest.mark.parametrize(
        ("state", "status", "extra"),
        [
            ("verified", "ok", {}),
            ("fetched", "ok", {}),
            ("refused", "refused", {"error": {"kind": "policy", "message_redacted": "no"}}),
            ("failed", "missing", {}),
            ("cancelled", "missing", {}),
            ("orphaned", "missing", {}),
            ("released", "missing", {}),
            ("reserved", "missing", {}),
            ("pending", "missing", {}),
            ("completed", "missing", {}),
        ],
    )
    def test_every_state_of_the_ledger_has_its_status(
        self, rig: Rig, state: str, status: str, extra: Doc
    ) -> None:
        document = ledger_document([self.entry(rig, state, **extra)])

        result = rig.bind(ledger=document, folder=False)

        assert result.written
        assert rig.shots()["s1"]["status"] == status
        assert rig.check_written() == []

    def test_a_delivered_file_brings_the_request_that_made_it(self, rig: Rig) -> None:
        rig.bind(ledger=ledger_document([self.entry(rig, "verified")]), folder=False)

        shot_s1 = rig.shots()["s1"]
        assert shot_s1["generation"] == {
            "provider": "fal",
            "model": ENDPOINT,
            "ledger_tool_use_id": "toolu_1",
        }
        assert rig.manifest()["sources"] == {"ledger_ids": [LEDGER_ID]}

    def test_an_animated_take_names_the_animation_plugin_as_its_maker(self, rig: Rig) -> None:
        entry = self.entry(rig, "verified", provider="animation")
        rig.bind(ledger=ledger_document([entry]), folder=False)

        assert cast("Doc", rig.shots()["s1"]["generation"])["provider"] == "animation"

    def test_a_fetched_file_is_ok_with_a_warning_that_it_was_not_verified(self, rig: Rig) -> None:
        result = rig.bind(ledger=ledger_document([self.entry(rig, "fetched")]), folder=False)

        qc = cast("list[Doc]", rig.shots()["s1"]["qc"])
        assert [(item["severity"], item["code"]) for item in qc] == [
            ("issue", "not_verified_upstream")
        ]
        assert result.counts["ok"] == 1

    def test_an_entry_without_a_shot_is_listed_and_makes_no_shot(self, rig: Rig) -> None:
        rig.clip("g1.mp4")
        document = ledger_document(
            [
                ledger_entry("toolu_1", "verified", shot_id=None),
                ledger_entry("toolu_2", "verified", files=[delivered(rig.clips / "g1.mp4")]),
            ]
        )

        result = rig.bind(ledger=document, folder=False)

        assert list(rig.shots()) == ["s1"]
        assert [(item.source, item.name) for item in result.ignored] == [
            ("ledger", f"toolu_1 ({ENDPOINT})")
        ]

    def test_relative_paths_start_at_the_folder_of_the_ledger(self, rig: Rig) -> None:
        media = stand_in(rig.inputs / "media", "g1.mp4")
        document = ledger_document([ledger_entry(files=[delivered(media, "media/g1.mp4")])])

        rig.bind(ledger=document, folder=False)

        assert rig.shots()["s1"]["file"] == str(media.resolve())
        assert rig.check_written() == []

    def test_a_media_root_moves_the_start_of_relative_paths(self, rig: Rig) -> None:
        media = stand_in(rig.inputs / "media", "g1.mp4")
        document = ledger_document([ledger_entry(files=[delivered(media, "g1.mp4")])])

        rig.bind(ledger=document, folder=False, media_root=rig.inputs / "media")

        assert rig.shots()["s1"]["file"] == "g1.mp4"
        assert rig.check_written() == []

    def test_a_hash_the_ledger_has_wrong_is_a_warning_and_the_files_own_hash_is_written(
        self, rig: Rig
    ) -> None:
        path = rig.clip("g1.mp4")
        wrong = {"path": str(path), "bytes": 1, "sha256": "b" * 64}
        document = ledger_document([ledger_entry(files=[wrong])])

        rig.bind(ledger=document, folder=False)

        written = rig.shots()["s1"]
        assert written["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        qc = cast("list[Doc]", written["qc"])
        assert [item["code"] for item in qc] == ["ledger_hash_mismatch"]
        assert rig.check_written() == []

    def test_a_later_failed_attempt_does_not_hide_an_earlier_file(self, rig: Rig) -> None:
        rig.add("s1_a1.mp4")
        document = ledger_document([ledger_entry(state="failed", attempt=2, files=[])])

        rig.bind(ledger=document)

        written = rig.shots()["s1"]
        assert (written["status"], written["attempt"]) == ("ok", 1)
        assert written["note"] == "Attempt 2 was passed over: the ledger says failed."

    def test_a_delivered_file_that_is_gone_is_missing(self, rig: Rig) -> None:
        document = ledger_document([ledger_entry(files=[str(rig.clips / "gone.mp4")])])

        result = rig.bind(ledger=document, folder=False)

        written = rig.shots()["s1"]
        assert written["status"] == "missing"
        assert cast("list[Doc]", written["qc"])[0]["code"] == "file_not_found"
        assert result.attention[0].reason.endswith("is listed but not there")


def derived(how: str, source: Doc) -> Doc:
    return {"sha256": source["sha256"], "how": how}


class TestStems:
    LINE = "narration_s01"

    def request(self, rig: Rig, kind: str, name: str, **fields: object) -> Doc:
        """A ledger entry for a voice line or a cue, whose file is made in the clips folder."""
        link = {"narration_id" if kind == "voice" else "cue_id": name}
        entry = ledger_entry(
            f"toolu_{name}", shot_id=None, files=[delivered(rig.clip(f"{name}.wav"))], **link
        )
        entry.update(fields)
        return entry

    @staticmethod
    def digest(name: str) -> str:
        """The hash of the stand-in file the request made, whose bytes are its own name."""
        return hashlib.sha256(f"{name}.wav".encode()).hexdigest()

    def bind(self, rig: Rig, stems: Sequence[Doc], *entries: Doc) -> BindResult:
        skeleton = plan(shot("s1", 1, planned_s=6), stems=stems)
        return rig.bind(skeleton=skeleton, ledger=ledger_document(entries), folder=False)

    def test_a_voice_stem_takes_the_speech_of_its_narration_line(self, rig: Rig) -> None:
        voice = stem(self.LINE, shot_id="s1", duration_s=3.2, voice={"text": "Hi."})

        result = self.bind(rig, [voice], self.request(rig, "voice", self.LINE))

        assert rig.stems()[self.LINE] == {
            "stem_id": self.LINE,
            "kind": "voice",
            "status": "ok",
            "file": f"clips/{self.LINE}.wav",
            "sha256": self.digest(self.LINE),
            "shot_id": "s1",
            "duration_s": MEASURED_S,
            "voice": {"text": "Hi."},
        }
        assert (dict(result.stem_counts)["ok"], result.stem_attention) == (1, ())
        assert rig.check_written() == []

    def test_one_call_cut_for_two_lines_gives_each_stem_the_cut_meant_for_it(
        self, rig: Rig
    ) -> None:
        # The export writes the call once for each request it stands for, with that request's cut.
        whole = delivered(rig.clip("whole.wav"))
        first_cut = {**delivered(rig.clip("first.wav")), "derived_from": derived("trim", whole)}
        second_cut = {**delivered(rig.clip("second.wav")), "derived_from": derived("trim", whole)}
        first = ledger_entry(
            "toolu_call", shot_id=None, files=[whole, first_cut], narration_id="line_3"
        )
        second = ledger_entry(
            "toolu_call", shot_id=None, files=[whole, second_cut], narration_id="line_3b"
        )
        stems = [stem("line_3", shot_id="s1"), stem("line_3b", shot_id="s1", offset_s=0.5)]

        result = self.bind(rig, stems, first, second)

        bound = rig.stems()
        assert [(bound[each]["status"], bound[each]["file"]) for each in ("line_3", "line_3b")] == [
            ("ok", "clips/first.wav"),
            ("ok", "clips/second.wav"),
        ]
        assert (dict(result.stem_counts)["ok"], result.stem_attention) == (2, ())

    def test_a_lip_sync_line_is_bound_like_any_voice_and_keeps_what_it_says(self, rig: Rig) -> None:
        line = exported_lipsync_stem("line_s1", "s1")

        self.bind(rig, [line], self.request(rig, "voice", "line_s1"))

        assert rig.stems()["line_s1"] == {
            **line,
            "status": "ok",
            "file": "clips/line_s1.wav",
            "sha256": self.digest("line_s1"),
            "duration_s": MEASURED_S,
        }
        assert rig.check_written() == []

    @pytest.mark.parametrize("kind", ["music", "sfx", "ambience"])
    def test_a_cue_stem_takes_the_sound_of_its_cue(self, rig: Rig, kind: str) -> None:
        cue_stem = stem("cue_bed", kind=kind, duck_priority=2, note="under the street")

        result = self.bind(rig, [cue_stem], self.request(rig, kind, "cue_bed"))

        bound = rig.stems()["cue_bed"]
        assert (bound["status"], bound["file"]) == ("ok", "clips/cue_bed.wav")
        assert (bound["duck_priority"], bound["note"]) == (2, "under the street")
        assert bound["duration_s"] == MEASURED_S
        assert result.stem_counts["ok"] == 1
        assert rig.check_written() == []

    def test_a_stem_joins_only_the_key_of_its_own_kind(self, rig: Rig) -> None:
        by_cue = self.request(rig, "music", self.LINE)
        by_line = self.request(rig, "voice", "cue_bed")
        stems = [stem(self.LINE), stem("cue_bed", kind="music")]

        result = self.bind(rig, stems, by_cue, by_line)

        assert [item["status"] for item in rig.stems().values()] == ["planned", "planned"]
        assert [item.reason for item in result.ignored] == [
            f"names cue '{self.LINE}', which the skeleton has no music, sfx or ambience stem for",
            "names narration 'cue_bed', which the skeleton has no voice stem for",
        ]

    def test_the_newest_attempt_that_plays_counts(self, rig: Rig) -> None:
        first = self.request(rig, "voice", self.LINE, attempt=1)
        second = self.request(rig, "voice", self.LINE, attempt=2, tool_use_id="toolu_2")
        second["files"] = [delivered(rig.clip("second.wav"))]

        self.bind(rig, [stem(self.LINE)], first, second)

        assert rig.stems()[self.LINE]["file"] == "clips/second.wav"

    def test_a_newer_attempt_that_failed_leaves_the_older_one_that_was_delivered(
        self, rig: Rig
    ) -> None:
        delivered_first = self.request(rig, "voice", self.LINE, attempt=1)
        failed = ledger_entry("toolu_2", "failed", shot_id=None, narration_id=self.LINE, attempt=2)

        result = self.bind(rig, [stem(self.LINE)], delivered_first, failed)

        assert rig.stems()[self.LINE]["file"] == f"clips/{self.LINE}.wav"
        assert result.stem_attention == ()

    def test_a_file_without_sound_is_refused_and_reported(self, rig: Rig) -> None:
        entry = self.request(rig, "voice", self.LINE)
        rig.prober.answer(f"{self.LINE}.wav", healthy_media(audio=None, audio_streams=0))

        result = self.bind(rig, [stem(self.LINE)], entry)

        assert rig.stems()[self.LINE]["status"] == "refused"
        assert [(item.stem_id, item.status) for item in result.stem_attention] == [
            (self.LINE, "refused")
        ]
        assert rig.check_written() == []

    def test_a_request_that_failed_leaves_the_stem_missing_without_the_file_of_the_plan(
        self, rig: Rig
    ) -> None:
        old = stem(self.LINE, status="ok", file="old.wav", sha256="b" * 64)
        failed = ledger_entry("toolu_1", "failed", shot_id=None, narration_id=self.LINE)

        result = self.bind(rig, [old], failed)

        assert rig.stems()[self.LINE] == {
            "stem_id": self.LINE,
            "kind": "voice",
            "status": "missing",
        }
        assert [(item.stem_id, item.reason) for item in result.stem_attention] == [
            (self.LINE, "the ledger says failed")
        ]

    def test_a_stem_without_an_entry_stays_as_planned_and_needs_no_attention(
        self, rig: Rig
    ) -> None:
        voice = stem(self.LINE, duration_s=3.2)

        result = self.bind(rig, [voice])

        assert rig.stems()[self.LINE] == voice
        assert (dict(result.stem_counts)["planned"], result.stem_attention) == (1, ())

    def test_a_stem_the_skeleton_calls_missing_is_still_reported(self, rig: Rig) -> None:
        result = self.bind(rig, [stem(self.LINE, status="missing")])

        assert [(item.stem_id, item.status) for item in result.stem_attention] == [
            (self.LINE, "missing")
        ]

    def test_an_entry_for_a_line_the_skeleton_lacks_is_listed_and_binds_nothing(
        self, rig: Rig
    ) -> None:
        stray = self.request(rig, "voice", "ghost")

        result = self.bind(rig, [stem(self.LINE)], stray)

        assert rig.stems()[self.LINE]["status"] == "planned"
        assert [(item.source, item.reason) for item in result.ignored] == [
            ("ledger", "names narration 'ghost', which the skeleton has no voice stem for")
        ]

    def test_a_request_for_speech_is_no_take_of_the_shot_it_links(self, rig: Rig) -> None:
        entry = self.request(
            rig, "voice", self.LINE, links={"shot_id": "s1", "narration_id": self.LINE}
        )

        result = self.bind(rig, [stem(self.LINE)], entry)

        assert rig.shots()["s1"]["status"] == "planned"
        assert rig.stems()[self.LINE]["status"] == "ok"
        assert result.ignored == ()

    def test_without_a_skeleton_the_sound_of_a_ledger_has_no_stem_to_go_to(self, rig: Rig) -> None:
        rig.add("s1.mp4")
        entry = self.request(rig, "voice", self.LINE)

        result = rig.bind(ledger=ledger_document([entry]))

        assert "stems" not in rig.manifest()
        assert [item.reason for item in result.ignored if item.source == "ledger"] == [
            "names a narration line or a cue, and only a skeleton has stems to give it to"
        ]

    def test_a_manifest_that_is_not_written_still_says_what_became_of_its_stems(
        self, rig: Rig
    ) -> None:
        boom = Finding("fail", "file_missing", "/stems/0/file", "gone")
        rig.tools = replace(rig.tools, checker=StubChecker((boom,), only_for_files=True))

        result = self.bind(rig, [stem(self.LINE)], self.request(rig, "voice", self.LINE))

        assert not result.written
        assert (result.stem_counts["ok"], result.stem_attention) == (1, ())
        assert not rig.out.exists()

    def test_another_voice_file_gives_another_id(self, rig: Rig) -> None:
        first = self.bind(rig, [stem(self.LINE)], self.request(rig, "voice", self.LINE))
        rig.out.unlink()
        again = self.request(rig, "voice", self.LINE)
        again["files"] = [delivered(rig.clip(f"{self.LINE}.wav", b"another voice"))]

        second = self.bind(rig, [stem(self.LINE)], again)

        assert first.manifest_id != second.manifest_id

    def test_the_id_of_a_manifest_without_stems_comes_from_its_shots_alone(self, rig: Rig) -> None:
        rig.add("s1.mp4")

        result = rig.bind()

        hashed = [(name, str(item["sha256"])) for name, item in rig.shots().items()]
        assert result.manifest_id == derive_manifest_id(hashed, NOON)

    def test_a_skeleton_without_stems_writes_none(self, rig: Rig) -> None:
        rig.bind(skeleton=plan(shot("s1", 1)), folder=False)

        assert "stems" not in rig.manifest()


class TestShotsOfASkeleton:
    def test_every_planned_shot_stays_in_the_skeletons_order(self, rig: Rig) -> None:
        rig.add("s2.mp4")
        skeleton = plan(shot("s10", 1, planned_s=5), shot("s2", 2, planned_s=5), shot("s1", 3))

        result = rig.bind(skeleton=skeleton)

        assert list(rig.shots()) == ["s10", "s2", "s1"]
        assert [rig.shots()[name]["status"] for name in ("s10", "s2", "s1")] == [
            "planned",
            "ok",
            "planned",
        ]
        assert (result.counts["ok"], result.counts["planned"]) == (1, 2)
        assert result.attention == ()
        assert rig.check_written() == []

    def test_a_skeleton_a_folder_and_a_ledger_together_give_one_shot_each(self, rig: Rig) -> None:
        rig.add("s1.mp4")
        made = stand_in(rig.inputs / "generated", "g2.mp4")
        ledger = ledger_document([ledger_entry(shot_id="s2", files=[delivered(made)])])
        skeleton = plan(
            shot("s1", 1, planned_s=5),
            shot("s2", 2, planned_s=5),
            shot("s3", 3),
            sources={"plan_id": "plan-9"},
        )

        result = rig.bind(skeleton=skeleton, ledger=ledger)

        assert [rig.shots()[name]["status"] for name in ("s1", "s2", "s3")] == [
            "ok",
            "ok",
            "planned",
        ]
        assert rig.shots()["s2"]["generation"]["model"] == ENDPOINT  # type: ignore[index]
        assert rig.manifest()["sources"] == {"plan_id": "plan-9", "ledger_ids": [LEDGER_ID]}
        assert result.ignored == ()
        assert rig.check_written() == []

    def test_the_project_and_the_sources_of_the_skeleton_stand(self, rig: Rig) -> None:
        skeleton = plan(shot("s1", 1), name="Film", sources={"plan_id": "plan-9"})

        rig.bind(skeleton=skeleton, folder=False)

        assert cast("Doc", rig.manifest()["project"])["name"] == "Film"
        assert rig.manifest()["sources"] == {"plan_id": "plan-9"}

    def test_the_film_folder_of_the_skeleton_is_restated_for_the_new_manifest(
        self, rig: Rig
    ) -> None:
        skeleton = plan(shot("s1", 1))
        skeleton["film_folder"] = "."

        rig.bind(skeleton=skeleton, folder=False)

        assert rig.manifest()["film_folder"] == "../inputs"
        assert rig.check_written() == []

    def test_a_skeleton_of_an_earlier_minor_with_no_folder_is_bound_as_the_current_one(
        self, rig: Rig
    ) -> None:
        skeleton = plan(shot("s1", 1))
        skeleton["contract_version"] = "0.3.0"

        rig.bind(skeleton=skeleton, folder=False)

        assert rig.manifest()["contract_version"] == bundled_version()
        assert "film_folder" not in rig.manifest()
        assert rig.check_written() == []

    def test_a_skeleton_that_breaks_the_checker_is_refused(self, rig: Rig) -> None:
        skeleton = plan(shot("s1", 1), shot("s1", 2))

        with pytest.raises(BindRefused) as raised:
            rig.bind(skeleton=skeleton)

        assert [finding.code for finding in raised.value.findings] == ["duplicate_id"]
        assert not rig.out.exists()

    def test_an_option_that_contradicts_the_skeleton_is_refused_before_any_probe(
        self, rig: Rig
    ) -> None:
        rig.add("s1.mp4")

        with pytest.raises(BindRefused, match="--size 1x1 contradicts the skeleton"):
            rig.bind(skeleton=plan(shot("s1", 1)), size=(1, 1))

        assert rig.prober.calls == []

    def test_footage_is_cut_by_its_range_and_a_wrong_range_refuses_only_its_shot(
        self, rig: Rig
    ) -> None:
        rig.add("cam1.mov")
        footage = {"origin": "footage", "clip_id": "cam1", "planned_s": 2}
        skeleton = plan(
            shot("f1", 1, in_s=1, out_s=3, **footage),
            shot("f2", 2, in_s=5, out_s=2, **footage),
            shot("f3", 3, in_s=4, out_s=6, **footage),
        )

        result = rig.bind(skeleton=skeleton)

        shots = rig.shots()
        assert [shots[name]["status"] for name in ("f1", "f2", "f3")] == [
            "ok",
            "refused",
            "refused",
        ]
        assert (shots["f1"]["source_in_frame"], shots["f1"]["source_out_frame"]) == (24, 72)
        assert "in_s" not in shots["f2"]
        assert (shots["f3"]["in_s"], shots["f3"]["out_s"]) == (4, 6)
        assert "source_in_frame" not in shots["f3"]
        assert [item.shot_id for item in result.attention] == ["f2", "f3"]
        assert rig.prober.names == ["cam1.mov"]
        assert rig.check_written() == []

    def test_a_file_the_skeleton_lists_is_found_by_its_unicode_name(self, rig: Rig) -> None:
        stand_in(rig.inputs / "plates", "Кадр 1.mp4")
        skeleton = plan(shot("s1", 1, planned_s=5, file="plates/Кадр 1.mp4"))

        rig.bind(skeleton=skeleton, folder=False)

        written = rig.shots()["s1"]
        assert written["status"] == "ok"
        assert written["file"] == str((rig.inputs / "plates" / "Кадр 1.mp4").resolve())
        assert rig.check_written() == []


class TestTheCall:
    def test_a_name_that_is_taken_is_never_overwritten(self, rig: Rig) -> None:
        rig.add("s1.mp4")
        rig.out.write_text("mine", encoding="utf-8")

        with pytest.raises(BindInputError, match="already exists; bind never overwrites a file"):
            rig.bind()

        assert rig.out.read_text(encoding="utf-8") == "mine"

    def test_a_missing_folder_for_the_manifest_is_an_input_error(self, rig: Rig) -> None:
        rig.add("s1.mp4")
        request = replace(rig.request(), out=rig.out_dir / "gone" / "m.json")

        gone = rig.out_dir / "gone"
        with pytest.raises(
            BindInputError, match=exactly(f"the folder for the manifest does not exist: {gone}")
        ):
            Binder(rig.tools).bind(request)

    def test_a_skeleton_that_is_not_there_is_an_input_error(self, rig: Rig) -> None:
        request = replace(
            rig.request(folder=False, ledger=ledger_document()), skeleton=rig.inputs / "no.json"
        )

        with pytest.raises(BindInputError, match="skeleton not found"):
            Binder(rig.tools).bind(request)

    def test_a_request_needs_a_source(self, rig: Rig) -> None:
        message = "give at least one of --skeleton, --folder and --ledger"

        with pytest.raises(BindInputError, match=exactly(message)):
            BindRequest(rig.out)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("out", "m.json"),
            ("out", None),
            ("skeleton", "plan.json"),
            ("folder", "clips"),
        ],
    )
    def test_every_path_of_a_request_is_a_path(self, rig: Rig, field: str, value: object) -> None:
        arguments = {"out": rig.out, "folder": rig.clips, field: value}

        with pytest.raises(
            ValueError, match=exactly(f"{field} must be a Path, got {quoted(value)}")
        ):
            BindRequest(**cast("dict[str, Any]", arguments))

    @pytest.mark.parametrize(
        "ledgers",
        [
            pytest.param(Path("ledger.json"), id="one path"),
            pytest.param([Path("ledger.json")], id="a list"),
            pytest.param((Path("a.json"), "b.json"), id="text among paths"),
        ],
    )
    def test_the_ledgers_of_a_request_are_a_tuple_of_paths(self, rig: Rig, ledgers: object) -> None:
        message = f"ledgers must be a tuple of paths, got {quoted(ledgers)}"

        with pytest.raises(ValueError, match=exactly(message)):
            BindRequest(rig.out, ledgers=ledgers)  # type: ignore[arg-type]

    def test_the_other_arguments_are_checked(self, rig: Rig) -> None:
        with pytest.raises(ValueError, match=exactly("project must be ProjectOptions, got 'x'")):
            BindRequest(rig.out, folder=rig.clips, project="x")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=exactly("tools must be BindTools, got 'tools'")):
            Binder("tools")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=exactly("request must be a BindRequest, got 'r'")):
            Binder(rig.tools).bind("r")  # type: ignore[arg-type]

    def test_an_ffprobe_that_cannot_run_ends_the_run_and_writes_nothing(self, rig: Rig) -> None:
        rig.add("s1.mp4")
        rig.prober.answer("s1.mp4", FfprobeUnavailableError("ffprobe is not installed"))

        with pytest.raises(FfprobeUnavailableError):
            rig.bind()

        assert not rig.out.exists()

    def test_the_statuses_are_the_five_of_the_schema(self) -> None:
        assert STATUSES == ("planned", "ok", "missing", "refused", "stale")


class TestWriting:
    def test_a_manifest_that_fails_the_checker_is_not_written_and_leaves_nothing_behind(
        self, rig: Rig
    ) -> None:
        rig.add("s1.mp4")
        boom = Finding("fail", "file_missing", "/shots/0/file", "gone")
        rig.tools = replace(rig.tools, checker=StubChecker((boom,)))

        result = rig.bind()

        assert not result.written
        assert result.reason == (
            "the manifest would fail the checker, so nothing was written: "
            "file_missing at /shots/0/file: gone"
        )
        assert result.findings == (boom,)
        assert result.manifest_id is None
        assert result.counts["ok"] == 1
        assert [path.name for path in rig.out_dir.iterdir()] == ["clips"]

    def test_more_failures_than_one_are_counted_after_the_first(self, rig: Rig) -> None:
        rig.add("s1.mp4")
        fails = tuple(Finding("fail", "file_missing", f"/shots/{n}/file", "gone") for n in range(3))
        rig.tools = replace(rig.tools, checker=StubChecker(fails))

        result = rig.bind()

        assert result.reason == (
            "the manifest would fail the checker, so nothing was written: "
            "file_missing at /shots/0/file: gone and 2 more"
        )
        assert result.findings == fails

    def test_the_checker_looks_at_the_files_from_the_folder_of_the_manifest(self, rig: Rig) -> None:
        rig.add("s1.mp4")
        checker = StubChecker()
        rig.tools = replace(rig.tools, checker=checker)

        rig.bind()

        assert checker.calls == [(rig.out_dir.resolve(), True)]

    def test_the_file_is_readable_by_others_and_ends_with_a_line_end(self, rig: Rig) -> None:
        rig.add("s1.mp4")

        rig.bind()

        assert stat.S_IMODE(rig.out.stat().st_mode) == 0o644
        assert rig.out.read_text(encoding="utf-8").endswith("}\n")

    def test_the_same_inputs_on_the_same_day_give_the_same_id(self, rig: Rig) -> None:
        rig.add("s1.mp4", "s2.mp4")
        first = rig.bind().manifest_id
        rig.out.unlink()

        second = rig.bind().manifest_id

        assert first == second
        assert first is not None
        assert ID_PATTERN.fullmatch(first)

    def test_a_changed_file_or_another_day_gives_another_id(self, rig: Rig) -> None:
        rig.add("s1.mp4")
        first = rig.bind().manifest_id
        rig.out.unlink()
        rig.clip("s1.mp4", b"another take")
        changed = rig.bind().manifest_id
        rig.out.unlink()
        rig.tools = replace(rig.tools, clock=lambda: NOON.replace(day=22))

        later = rig.bind().manifest_id

        assert len({first, changed, later}) == 3
        assert str(later).startswith("bind-2026-10-22-")

    def test_an_id_given_is_used(self, rig: Rig) -> None:
        rig.add("s1.mp4")

        result = rig.bind(manifest_id="reel-7")

        assert result.manifest_id == "reel-7"
        assert rig.manifest()["manifest_id"] == "reel-7"

    def test_a_clip_that_several_shots_cut_from_is_hashed_and_probed_once(self, rig: Rig) -> None:
        hasher = CountingHasher()
        rig.tools = replace(rig.tools, hasher=hasher)
        clip = rig.clip("cam1.mov")
        footage = {"origin": "footage", "clip_id": "cam1", "planned_s": 1}
        skeleton = plan(
            shot("f1", 1, in_s=0, out_s=1, **footage), shot("f2", 2, in_s=1, out_s=2, **footage)
        )

        rig.bind(skeleton=skeleton)

        assert hasher.paths == [clip.resolve()]
        assert rig.prober.names == ["cam1.mov"]

    def test_two_thousand_shots_are_bound_in_good_time(self, rig: Rig) -> None:
        count = 2000
        shots = [shot(f"s{n}", n, planned_s=5) for n in range(1, count + 1)]
        for n in range(1, count + 1, 2):
            rig.clip(f"s{n}.mp4")

        started = time.perf_counter()
        result = rig.bind(skeleton=plan(*shots))
        elapsed = time.perf_counter() - started

        assert (result.counts["ok"], result.counts["planned"]) == (count // 2, count // 2)
        assert elapsed < 30


@requires_ffmpeg
class TestRealClips:
    @pytest.fixture
    def real(self, rig: Rig) -> Rig:
        rig.tools = replace(rig.tools, prober=MediaProber(), hasher=StreamingHasher())
        rig.clips.mkdir()
        return rig

    def test_clips_made_by_ffmpeg_are_bound_with_the_rate_and_length_they_have(
        self, real: Rig
    ) -> None:
        make_clip(real.clips, ClipSpec(name="s1.mp4", frames=24))
        make_clip(real.clips, ClipSpec(name="s2.mp4", frames=48))

        result = real.bind(size=(64, 36), fps=None)

        project = cast("Doc", real.manifest()["project"])
        assert (project["timeline_fps"], result.counts["ok"]) == (24, 2)
        assert [real.shots()[name]["planned_s"] for name in ("s1", "s2")] == [1.0, 2.0]
        assert real.check_written() == []

    def test_a_range_of_footage_becomes_the_frames_of_the_real_clip(self, real: Rig) -> None:
        make_clip(real.clips, ClipSpec(name="cam1.mp4", frames=48))
        footage = {"origin": "footage", "clip_id": "cam1", "planned_s": 0.5}
        skeleton = manifest([shot("f1", 1, in_s=0.25, out_s=0.75, **footage)], width=64, height=36)

        real.bind(skeleton=skeleton)

        written = real.shots()["f1"]
        assert (written["status"], written["source_in_frame"], written["source_out_frame"]) == (
            "ok",
            6,
            18,
        )
        assert real.check_written() == []
