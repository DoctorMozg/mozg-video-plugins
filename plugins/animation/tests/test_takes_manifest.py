"""A film of takes alone as a bound assembly manifest: the contract, the checks, the command."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from anim_rig import requires_tools
from animkit import app
from animkit.errors import AnimError
from animkit.takes import TakeRecord
from animkit.takes_manifest import (
    MANIFEST_VERSION,
    ManifestWriter,
    Series,
    StemRecord,
    read_stems,
)
from jsonschema import Draft202012Validator
from PIL import Image
from test_takes import CONTRACTS, listed, matching, matching_shape

SCHEMA = CONTRACTS / "assembly-manifest" / "schema.json"
NOON = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


@pytest.fixture
def takes(pendulum: dict[str, Any], tmp_path: Path) -> list[TakeRecord]:
    """Two shots of the pendulum, one second each, with stand-in files for their takes."""
    records = []
    for shot in ("s1", "s2"):
        scene = tmp_path / f"{shot}.scene.json"
        scene.write_text(json.dumps(pendulum))
        take = tmp_path / f"{shot}.mp4"
        take.write_bytes(shot.encode())
        records.append(TakeRecord(shot, scene, take))
    return records


@pytest.fixture
def voice(tmp_path: Path) -> StemRecord:
    line = tmp_path / "voice.wav"
    line.write_bytes(b"voice")
    return StemRecord("voice", line, 0.5)


def writer(takes: list[TakeRecord]) -> ManifestWriter:
    return ManifestWriter(probe=lambda _: matching(takes[0].scene), now=lambda: NOON)


class TestDocument:
    @pytest.mark.parametrize(
        ("fps", "duration", "count"),
        [(24, 0.10417, 2), (30, 0.15, 4), ("24000/1001", 120.0, 2877)],
    )
    def test_manifest_uses_the_encoded_duration(
        self,
        takes: list[TakeRecord],
        pendulum: dict[str, Any],
        fps: int | str,
        duration: float,
        count: int,
    ) -> None:
        [take, _] = takes
        take.scene.write_text(
            json.dumps({**pendulum, "fps": fps, "duration_s": duration, "tracks": []})
        )
        rate = Fraction(fps)
        probe = matching_shape((320, 180), rate, count)
        document = ManifestWriter(probe=lambda _: probe).document([take], [], "film-1")

        shots: list[dict[str, Any]] = document["shots"]  # type: ignore[assignment]
        assert shots[0]["planned_s"] == float(count / rate)

    def test_the_manifest_fits_the_assembly_contract(
        self, takes: list[TakeRecord], voice: StemRecord
    ) -> None:
        document = writer(takes).document(takes, [voice], "film-1")

        schema = json.loads(SCHEMA.read_text())
        assert list(Draft202012Validator(schema).iter_errors(document)) == []
        assert schema["properties"]["contract_version"]["const"] == MANIFEST_VERSION

    def test_takes_play_in_order_cut_together_and_silent(
        self, takes: list[TakeRecord], voice: StemRecord
    ) -> None:
        document = writer(takes).document(takes, [voice], "film-1")

        assert document["project"] == {"timeline_fps": 24.0, "width": 320, "height": 180}
        shots: list[dict[str, Any]] = document["shots"]  # type: ignore[assignment]
        assert [(s["shot_id"], s["order"], s["planned_s"]) for s in shots] == [
            ("s1", 1, 1.0),
            ("s2", 2, 1.0),
        ]
        assert "transition_in" not in shots[0]
        assert shots[1]["transition_in"] == "cut"
        assert {s["audio_content"] for s in shots} == {"none"}
        assert shots[0]["file"] == str(takes[0].take.resolve())
        stems: list[dict[str, Any]] = document["stems"]  # type: ignore[assignment]
        assert [(s["stem_id"], s["kind"], s["offset_s"]) for s in stems] == [
            ("voice-1", "voice", 0.5)
        ]


class TestRefusals:
    def test_a_shot_named_twice_is_refused(self, takes: list[TakeRecord]) -> None:
        with pytest.raises(AnimError, match="named twice: s1"):
            writer(takes).document([takes[0], takes[0]], [], "film-1")

    def test_takes_of_two_frame_sizes_are_refused(
        self, takes: list[TakeRecord], pendulum: dict[str, Any]
    ) -> None:
        pendulum["size"] = [640, 360]
        takes[1].scene.write_text(json.dumps(pendulum))
        probes = {take.take: matching(take.scene) for take in takes}
        mixed = ManifestWriter(probe=lambda path: probes[path], now=lambda: NOON)
        with pytest.raises(AnimError, match="one frame size and rate"):
            mixed.document(takes, [], "film-1")

    @pytest.mark.parametrize(
        ("kind", "name", "at", "message"),
        [
            ("song", "voice.wav", 0.0, "a stem is one of voice, music, sfx, ambience"),
            ("music", "missing.wav", 0.0, "is not a file"),
            ("voice", "voice.wav", -1.0, "starts at 0 s or later"),
        ],
        ids=["kind", "missing", "negative"],
    )
    def test_a_bad_stem_is_refused(
        self,
        takes: list[TakeRecord],
        voice: StemRecord,
        kind: str,
        name: str,
        at: float,
        message: str,
    ) -> None:
        stem = StemRecord(kind, voice.file.with_name(name), at)
        with pytest.raises(AnimError, match=message):
            writer(takes).document(takes, [stem], "film-1")


class TestCommand:
    def argv(self, takes: list[TakeRecord], out: Path, *extra: str) -> list[str]:
        named = [part for t in takes for part in ("--take", t.shot_id, str(t.scene), str(t.take))]
        return ["takes", "manifest", *named, "--manifest-id", "film-1", "--out", str(out), *extra]

    def test_the_manifest_is_written_once_and_names_the_render(
        self, takes: list[TakeRecord], voice: StemRecord, tmp_path: Path
    ) -> None:
        out = tmp_path / "film.manifest.json"
        argv = self.argv(takes, out, "--stem", "voice", str(voice.file), "0.5")
        printed = io.StringIO()
        handler = app.build_parser().parse_args(argv)
        assert app.run_takes_manifest(handler, printed, writer(takes)) == app.EXIT_OK
        assert json.loads(out.read_text())["stems"][0]["offset_s"] == 0.5
        assert "2 take(s) and 1 stem(s), 2 s; render it with `ffkit render" in printed.getvalue()
        err = io.StringIO()
        assert app.main(argv, io.StringIO(), err) == app.EXIT_FAILED
        assert "never overwrites" in err.getvalue()

    def test_a_stem_needs_a_kind_and_a_file(self, takes: list[TakeRecord], tmp_path: Path) -> None:
        err = io.StringIO()
        argv = self.argv(takes, tmp_path / "f.json", "--stem", "voice")
        assert app.main(argv, io.StringIO(), err) == app.EXIT_FAILED
        assert "--stem takes KIND FILE" in err.getvalue()


class TestNewestTake:
    @staticmethod
    def picked(takes: list[TakeRecord], folder: Path, shot: str) -> Path:
        record = TakeRecord(shot, takes[0].scene, folder)
        doc = writer(takes).document([record], [], "film-1")
        return Path(listed(doc, "shots")[0]["file"])

    @pytest.mark.parametrize(
        ("names", "newest"),
        [(["s01-v2.mp4", "s01-v14.mp4", "s01-v9.mp4"], "s01-v14.mp4"),
         (["s12_outro_t2.mov", "s12_outro_t3.mov", "s1-v99.mp4"], "s12_outro_t3.mov"),
         (["s01-v3.mp4", "s01-v4.mp4.rejected", "s01-v5.png"], "s01-v3.mp4")],
        ids=["dash-v", "underscore-t", "other-files"],
    )  # fmt: skip
    def test_the_highest_retake_of_the_shot_is_picked(
        self, takes: list[TakeRecord], tmp_path: Path, names: list[str], newest: str
    ) -> None:
        for name in names:
            (tmp_path / name).write_bytes(b"take")
        shot = newest.split("-")[0].split("_")[0]
        assert self.picked(takes, tmp_path, shot) == tmp_path / newest

    def test_another_shot_with_the_same_prefix_is_not_taken(
        self, takes: list[TakeRecord], tmp_path: Path
    ) -> None:
        (tmp_path / "s1-v1.mp4").write_bytes(b"take")
        (tmp_path / "s10-v7.mp4").write_bytes(b"take")
        assert self.picked(takes, tmp_path, "s1") == tmp_path / "s1-v1.mp4"

    def test_no_numbered_take_and_a_tie_are_refused(
        self, takes: list[TakeRecord], tmp_path: Path
    ) -> None:
        (tmp_path / "s1.mp4").write_bytes(b"take")
        with pytest.raises(AnimError, match="holds no take of s1"):
            self.picked(takes, tmp_path, "s1")
        (tmp_path / "s1-v2.mp4").write_bytes(b"take")
        (tmp_path / "s1-v2.mov").write_bytes(b"take")
        with pytest.raises(AnimError, match="two takes numbered 2 for s1"):
            self.picked(takes, tmp_path, "s1")


STEM_IDENTITY = {"stem_id", "kind", "status", "file", "sha256", "offset_s"}


class TestStemsFileAndSeries:
    def test_stems_are_read_from_a_list_beside_their_files(self, tmp_path: Path) -> None:
        (tmp_path / "stems.json").write_text(json.dumps([
            {"kind": "voice", "file": "vo/line1.wav", "at_s": 1.5, "duck_priority": 2},
            {"kind": "music", "file": "bed.wav", "gain_db": -18},
        ]))  # fmt: skip
        assert read_stems(tmp_path / "stems.json") == [
            StemRecord("voice", tmp_path / "vo/line1.wav", 1.5, None, 2),
            StemRecord("music", tmp_path / "bed.wav", 0.0, -18.0, None),
        ]

    @pytest.mark.parametrize(
        ("entries", "message"),
        [({"kind": "voice"}, "holds a list"), ([{"kind": "voice"}], "with a file"),
         ([{"kind": "voice", "file": "a.wav", "volume": 1}], "with a file"),
         ([{"kind": "voice", "file": "a.wav", "at_s": "1"}], "at_s is seconds"),
         ([{"kind": "voice", "file": "a.wav", "duck_priority": -1}], "duck_priority"),
         ([{"kind": "voice", "file": "a.wav", "target_lufs": 3}], "target_lufs is a loudness"),
         ([{"kind": "voice", "file": "a.wav", "filter": "radio"}], "filter is one of phone"),
         ([{"kind": "voice", "file": "a.wav", "loop": 1}], "loop is true or false"),
         ([{"kind": "voice", "file": "a.wav", "fade_in_s": -1}], "fade_in_s is seconds")],
        ids=["not-a-list", "no-file", "unknown-field", "text-time", "negative-duck",
             "positive-target", "unknown-filter", "number-loop", "negative-fade"],
    )  # fmt: skip
    def test_a_bad_stems_file_names_the_stem(
        self, tmp_path: Path, entries: object, message: str
    ) -> None:
        (tmp_path / "stems.json").write_text(json.dumps(entries))
        with pytest.raises(AnimError, match=message):
            read_stems(tmp_path / "stems.json")

    def test_gain_duck_and_series_reach_the_manifest_and_fit_the_contract(
        self, takes: list[TakeRecord], voice: StemRecord
    ) -> None:
        loud = StemRecord("voice", voice.file, 0.5, -3.0, 2)
        document = writer(takes).document(takes, [loud], "ep-3", Series("harbour-tales", 3))

        assert document["project"]["series"] == {"series_id": "harbour-tales", "episode": 3}  # type: ignore[index]
        stem = document["stems"][0]  # type: ignore[index]
        assert (stem["gain_db"], stem["duck_priority"]) == (-3.0, 2)
        schema = json.loads(SCHEMA.read_text())
        assert list(Draft202012Validator(schema).iter_errors(document)) == []

    def test_stem_processing_is_read_written_and_fits_the_contract(
        self, takes: list[TakeRecord], voice: StemRecord, tmp_path: Path
    ) -> None:
        (tmp_path / "stems.json").write_text(json.dumps([{
            "kind": "voice", "file": str(voice.file), "target_lufs": -20, "filter": "phone",
            "trim_from_s": 0.5, "fade_in_s": 0.1, "fade_out_s": 0.2, "loop": True,
        }]))  # fmt: skip
        stems = read_stems(tmp_path / "stems.json")
        document = writer(takes).document(takes, stems, "ep-4")

        stem = document["stems"][0]  # type: ignore[index]
        assert {k: stem[k] for k in stem if k not in STEM_IDENTITY} == {
            "target_lufs": -20.0, "filter": "phone", "trim_from_s": 0.5,
            "fade_in_s": 0.1, "fade_out_s": 0.2, "loop": True,
        }  # fmt: skip
        schema = json.loads(SCHEMA.read_text())
        assert list(Draft202012Validator(schema).iter_errors(document)) == []

    @pytest.mark.parametrize(("series", "episode"), [("Harbour Tales", 1), ("harbour", 0)])
    def test_a_bad_series_is_refused(
        self, takes: list[TakeRecord], series: str, episode: int
    ) -> None:
        with pytest.raises(AnimError, match="--series is a lower-case id"):
            writer(takes).document(takes, [], "ep", Series(series, episode))


class TestCommandWithFolders:
    def test_a_folder_gives_the_newest_take_and_series_needs_its_episode(
        self, takes: list[TakeRecord], tmp_path: Path
    ) -> None:
        retakes = tmp_path / "takes"
        retakes.mkdir()
        for name in ("s1-v1.mp4", "s1-v3.mp4"):
            (retakes / name).write_bytes(name.encode())

        def argv(out: Path, *series: str) -> list[str]:
            take = ["--take", "s1", str(takes[0].scene), str(retakes)]
            return ["takes", "manifest", *take, "--manifest-id", "ep-1", "--out", str(out), *series]

        out = tmp_path / "ep.manifest.json"
        args = app.build_parser().parse_args(argv(out, "--series", "harbour", "--episode", "1"))
        assert app.run_takes_manifest(args, io.StringIO(), writer(takes)) == app.EXIT_OK
        document = json.loads(out.read_text())
        assert document["shots"][0]["file"] == str((retakes / "s1-v3.mp4").resolve())
        assert document["project"]["series"]["series_id"] == "harbour"

        lone = app.build_parser().parse_args(argv(tmp_path / "b.json", "--series", "harbour"))
        with pytest.raises(AnimError, match="--series and --episode go together"):
            app.run_takes_manifest(lone, io.StringIO(), writer(takes))


@requires_tools
def test_a_take_receipt_tracks_scene_assets_and_picks_a_current_render(tmp_path: Path) -> None:
    source = tmp_path / "scene.json"
    asset = tmp_path / "card.png"
    source.write_text(json.dumps({
        "scene_version": 2, "size": [72, 128], "fps": 24, "duration_s": 0.125,
        "background": "#f4efe6",
        "parts": [{"id": "card", "image": "card.png", "position": [36, 64]}],
    }))  # fmt: skip
    older, newer, untracked = (tmp_path / f"s1-v{n}.mp4" for n in (1, 2, 3))
    for path, colour in ((newer, "red"), (older, "blue")):
        Image.new("RGBA", (24, 24), colour).save(asset)
        err = io.StringIO()
        assert app.main(["render", str(source), "--out", str(path)], io.StringIO(), err) == 0, (
            err.getvalue()
        )
    untracked.write_bytes(older.read_bytes())

    def manifest(take: Path, name: str) -> tuple[int, str, Path]:
        out = tmp_path / f"{name}.json"
        stdout, stderr = io.StringIO(), io.StringIO()
        status = app.main([
            "takes", "manifest", "--take", "s1", str(source), str(take),
            "--manifest-id", name, "--out", str(out),
        ], stdout, stderr)  # fmt: skip
        return status, stdout.getvalue() + stderr.getvalue(), out

    status, explanation, out = manifest(tmp_path, "folder")
    assert status == 0, explanation
    assert json.loads(out.read_text())["shots"][0]["file"] == str(older)
    assert "card.png" in explanation
    assert untracked.name in explanation

    status, explanation, out = manifest(newer, "stale")
    assert status == 1
    assert "card.png" in explanation
    assert not out.exists()
    status, explanation, _ = manifest(untracked, "legacy")
    assert status == 0
    assert "untracked" in explanation

    older.write_bytes(newer.read_bytes())
    status, explanation, _ = manifest(older, "replaced")
    assert status == 1
    assert "take bytes changed" in explanation

    # A folder must not silently downgrade to untracked when all tracked candidates are stale.
    status, explanation, _ = manifest(tmp_path, "all-stale")
    assert status == 1
    assert "no matching render receipt" in explanation
