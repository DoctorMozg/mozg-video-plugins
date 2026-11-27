"""dvr-voice: the arguments it takes, the report it prints and the exit status it ends with."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from dvrkit import voice_cli
from dvrkit.voice_cli import build_parser, execute
from dvrkit.voice_identity import SIMILARITY_MIN, VOICE_DRIFT, VoiceJudge
from manifest_docs import fake_sha256, manifest, shot, stem
from test_voice_identity import ANNA, OTHER, FakeVoices

LINE = "We leave the harbour at dawn, all of us together."


@pytest.fixture
def job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """A manifest with one voice-over, a reference file and a fake model that knows both."""
    voices = FakeVoices({"ref.wav": (ANNA, 6.0), "vo1.wav": (ANNA, 5.0)})
    monkeypatch.setattr(voice_cli, "_judge", lambda: VoiceJudge(voices, voices))
    line = stem(
        "vo1",
        status="ok",
        file="audio/vo1.wav",
        sha256=fake_sha256("2"),
        shot_id="b",
        voice={"text": LINE, "speaker_id": "anna"},
    )
    document = manifest([shot("b", 1)], [line])
    (tmp_path / "manifest.json").write_text(json.dumps(document), encoding="utf-8")
    (tmp_path / "ref.wav").write_bytes(b"RIFF")
    return {
        "manifest": tmp_path / "manifest.json",
        "ref": tmp_path / "ref.wav",
        "out": tmp_path / "v.json",
    }


def run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = execute(build_parser().parse_args(argv), out, err)
    return code, out.getvalue(), err.getvalue()


def argv(job: dict[str, Path], *extra: str) -> list[str]:
    return [
        str(job["manifest"]),
        "--reference",
        f"anna={job['ref']}",
        "--out",
        str(job["out"]),
        *extra,
    ]


def test_a_line_in_its_speakers_voice_is_reported_and_the_exit_is_zero(
    job: dict[str, Path],
) -> None:
    code, out, err = run(argv(job))

    assert (code, err) == (0, "")
    assert "vo1 (over shot b) as anna" in out
    assert "same voice" in out
    assert json.loads(job["out"].read_text(encoding="utf-8"))["lines"][0]["finding"] is None


def test_a_drifting_line_is_a_warning_and_not_a_failure(
    job: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    voices = FakeVoices({"ref.wav": (ANNA, 6.0), "vo1.wav": (OTHER, 5.0)})
    monkeypatch.setattr(voice_cli, "_judge", lambda: VoiceJudge(voices, voices))

    code, out, _ = run(argv(job))

    assert code == 0
    assert VOICE_DRIFT in out
    assert f"1 {VOICE_DRIFT}" in out
    assert str(SIMILARITY_MIN) in out


def test_a_line_that_could_not_be_compared_ends_with_one(job: dict[str, Path]) -> None:
    code, out, _ = run(
        [str(job["manifest"]), "--reference", f"bo={job['ref']}", "--out", str(job["out"])]
    )

    assert code == 1
    assert "not compared: stem vo1 names no speaker_id" not in out
    assert "has no reference line for speaker anna" in out


def test_an_existing_report_is_refused_with_status_two(job: dict[str, Path]) -> None:
    job["out"].write_text("mine", encoding="utf-8")

    code, out, err = run(argv(job))

    assert (code, out) == (2, "")
    assert "v.json" in err
    assert job["out"].read_text(encoding="utf-8") == "mine"


class TestArguments:
    @pytest.mark.parametrize("text", ["anna", "=ref.wav", "anna="])
    def test_a_reference_needs_a_speaker_and_a_file(self, text: str) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args(["m.json", "--reference", text, "--out", "o.json"])

    def test_a_reference_file_must_exist(self, tmp_path: Path) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args(
                ["m.json", "--reference", f"anna={tmp_path / 'gone.wav'}", "--out", "o.json"]
            )

    def test_repeated_references_of_one_speaker_are_all_kept(self, job: dict[str, Path]) -> None:
        second = job["ref"].with_name("ref2.wav")
        second.write_bytes(b"RIFF")
        args = build_parser().parse_args(argv(job, "--reference", f"anna={second}"))

        assert [path.name for _, path in args.reference] == ["ref.wav", "ref2.wav"]
