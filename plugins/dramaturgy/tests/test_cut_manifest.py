"""The bound manifest as the cut pass reads it: play order, each shot's window, key, song sync and
speech records, and the versions it refuses."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from document_edits import edited
from dramakit.cut_manifest import CutManifestError, Window, read_cut
from dramakit.package_terms import ShotKey
from fixtures_package import SuiteExample

WriteManifest = Callable[..., Path]

SPEECH = {
    "code": "speech_words_missed",
    "category": "speech",
    "severity": "issue",
    "disposition": "open",
    "evidence": "stem v1: 60% of the scripted words heard",
    "source": "check",
    "decided_by": "none",
}


@pytest.fixture
def write_manifest(suite_example: SuiteExample, tmp_path: Path) -> WriteManifest:
    """Writes an assembly-manifest example, edited by paths as `edited` takes them."""

    def write(edits: Mapping[str, object] | None = None, example: str = "generated-short") -> Path:
        document = edited(suite_example("assembly-manifest", example), edits or {})
        path = tmp_path / "bound.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    return write


def without(name: str) -> Callable[[dict[str, object]], dict[str, object]]:
    return lambda old: {key: value for key, value in old.items() if key != name}


def refusal(path: Path) -> str:
    with pytest.raises(CutManifestError) as caught:
        read_cut(path)
    return str(caught.value)


class TestTheBoundCut:
    def test_the_example_reads_in_order_with_its_keys_and_files(
        self, write_manifest: WriteManifest, tmp_path: Path
    ) -> None:
        cut = read_cut(write_manifest())
        assert cut.manifest_id == "harbour-morning-bound-1"
        assert cut.package_id == "harbour-morning"
        assert cut.fps == 24
        assert [each.shot_id for each in cut.timeline] == ["s01", "s02", "s03", "s04"]
        assert [each.key for each in cut.shots] == [ShotKey.OPENING, None, None, ShotKey.ENDING]
        first = cut.shots[0]
        assert first.file == tmp_path / "media" / "shots" / "s01.mov"
        assert first.window == Window(0.0, 4.0)
        assert first.bound_s == 4.0
        assert not first.song_sync

    def test_order_follows_the_order_field_not_the_list(
        self, write_manifest: WriteManifest
    ) -> None:
        cut = read_cut(write_manifest({"shots[0].order": 9}))
        assert [each.shot_id for each in cut.timeline] == ["s02", "s03", "s04", "s01"]

    def test_a_window_is_the_bound_length(self, write_manifest: WriteManifest) -> None:
        cut = read_cut(write_manifest({"shots[1].in_s": 0.5, "shots[1].out_s": 2.0}))
        shot = cut.shot("s02")
        assert shot is not None
        assert shot.window == Window(0.5, 2.0)
        assert shot.bound_s == pytest.approx(1.5)

    def test_source_frames_count_at_the_timeline_rate(self, write_manifest: WriteManifest) -> None:
        cut = read_cut(
            write_manifest({"shots[2].source_in_frame": 12, "shots[2].source_out_frame": 60})
        )
        shot = cut.shot("s03")
        assert shot is not None
        assert shot.window == Window(0.5, 2.5)

    def test_song_sync_and_an_insert_that_takes_no_time(
        self, write_manifest: WriteManifest
    ) -> None:
        cut = read_cut(
            write_manifest(
                {"shots[1].song_sync": True, "shots[2].insert_over": "s02", "shots[2].at_s": 1.0}
            )
        )
        assert [each.shot_id for each in cut.timeline] == ["s01", "s02", "s04"]
        assert [each.song_sync for each in cut.shots] == [False, True, False, False]
        assert cut.shot("s03") is not None

    def test_an_insert_starts_from_its_anchor(self, write_manifest: WriteManifest) -> None:
        edits = {"shots[1].out_s": 1.5, "shots[1].in_s": 0.5, "shots[3].insert_over": "s02"}
        cut = read_cut(write_manifest({**edits, "shots[3].at_s": 0.25}))
        assert (cut.width, cut.height) == (720, 1280)
        assert cut.starts() == {"s01": 0.0, "s02": 4.0, "s03": 5.0, "s04": 4.25}

    def test_only_speech_records_are_kept(self, write_manifest: WriteManifest) -> None:
        cut = read_cut(write_manifest({"shots[1].qc": lambda old: [*old, SPEECH]}))
        shot = cut.shot("s02")
        assert shot is not None
        assert [each.code for each in shot.speech] == ["speech_words_missed"]
        assert shot.speech[0].disposition == "open"
        assert shot.speech[0].evidence == SPEECH["evidence"]


class TestShotsWithoutATake:
    def test_a_gap_plays_its_plan_and_a_skip_plays_nothing(
        self, write_manifest: WriteManifest
    ) -> None:
        cut = read_cut(write_manifest(example="partial-with-gaps"))
        played = {each.shot_id: each.bound_s for each in cut.timeline}
        assert played == {"g01": 5, "g03": 4, "g04": 5, "g05": 4, "g06": 6}
        assert [each.placed for each in cut.timeline] == [True, False, True, False, False]

    def test_a_skeleton_holds_no_cut(self, write_manifest: WriteManifest) -> None:
        assert "no shot with a bound take" in refusal(write_manifest(example="generated-skeleton"))


class TestVersionsAndBreaks:
    @pytest.mark.parametrize("version", [f"1.{minor}.0" for minor in range(7)])
    def test_every_minor_of_one_reads(self, write_manifest: WriteManifest, version: str) -> None:
        unkeyed = {"contract_version": version, "shots[0]": without("key")}
        cut = read_cut(write_manifest(unkeyed))
        assert cut.contract_version == version
        assert cut.shots[0].key is None

    def test_a_zero_x_manifest_is_refused_by_name(self, write_manifest: WriteManifest) -> None:
        message = refusal(write_manifest({"contract_version": "0.4.0"}))
        assert "assembly-manifest 0.4.0" in message
        assert "bind it again with dvr-manifest bind" in message

    @pytest.mark.parametrize("version", ["1.9.0", "2.0.0"])
    def test_a_newer_manifest_asks_for_an_update(
        self, write_manifest: WriteManifest, version: str
    ) -> None:
        assert "update the dramaturgy plugin" in refusal(
            write_manifest({"contract_version": version})
        )

    def test_a_contract_break_is_named_by_its_path(self, write_manifest: WriteManifest) -> None:
        message = refusal(write_manifest({"shots[0].planned_s": -1}))
        assert "breaks the assembly-manifest contract" in message
        assert "shots[0].planned_s" in message

    def test_two_shots_in_one_place_are_refused(self, write_manifest: WriteManifest) -> None:
        assert "the same order (2)" in refusal(write_manifest({"shots[0].order": 2}))

    def test_a_file_that_is_no_json_is_named(self, tmp_path: Path) -> None:
        path = tmp_path / "bound.json"
        path.write_text("{", encoding="utf-8")
        assert "bound manifest" in refusal(path)
