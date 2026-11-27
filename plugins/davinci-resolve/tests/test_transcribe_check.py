"""`dvr-transcribe --check`: which voice lines are heard where, and what the copy of the manifest
records about them."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from dvrkit.manifest import ManifestChecker
from dvrkit.transcribe import Transcriber
from dvrkit.transcribe_check import (
    PUNCTUATION_READ,
    TAG_SPOKEN,
    WORDS_MISSED,
    CheckRefused,
    Ears,
    Outcome,
    SpeechCheck,
    TakeSeparation,
    WhisperEars,
)
from dvrkit.vocals import RATE
from manifest_docs import Doc, exported_lipsync_stem, fake_sha256, manifest, shot, stem
from test_transcribe import FakeModel, FakePackage, heard

LINE = "We leave the harbour at dawn, all of us together."
MISSING_TWO = "we leave the harbour at all of us"


class FakeEars:
    """Gives a transcript per file name and notes what it was asked to hear."""

    def __init__(self, said: dict[str, str] | None = None, default: str = LINE) -> None:
        self.said = said or {}
        self.default = default
        self.asked: list[tuple[str, tuple[float, float] | None, str]] = []

    def hear(self, media: Path, window: tuple[float, float] | None, language: str) -> str:
        self.asked.append((media.name, window, language))
        return self.said.get(media.name, self.default)


def take(shot_id: str = "b", order: int = 1, **fields: object) -> Doc:
    """A bound lip-sync take of 4 s."""
    base: Doc = {
        "status": "ok",
        "file": f"takes/{shot_id}.mp4",
        "sha256": fake_sha256("1"),
        "audio_content": "speech_lipsync",
    }
    return shot(shot_id, order, **{**base, **fields})


def voice_over(stem_id: str = "vo1", shot_id: str | None = "b", **fields: object) -> Doc:
    """A made voice-over line, laid over a shot unless `shot_id` is None."""
    base: Doc = {
        "status": "ok",
        "file": f"audio/{stem_id}.wav",
        "sha256": fake_sha256("2"),
        "voice": {"text": LINE},
    }
    if shot_id is not None:
        base["shot_id"] = shot_id
    return stem(stem_id, **{**base, **fields})


def made(stem_id: str = "line_b") -> Doc:
    """The fields of a voice stem whose voice was made."""
    return {"status": "ok", "file": f"audio/{stem_id}.wav", "sha256": fake_sha256("5")}


def lip_line(text: str = LINE, **fields: object) -> Doc:
    """A spoken lip-sync line of the take b whose voice was made."""
    return exported_lipsync_stem("line_b", "b", voice={"text": text}, **{**made(), **fields})


def exported_line() -> Doc:
    """A lip-sync line of the take b as exported: its voice stem planned, with no file, as a take
    that speaks its own line leaves it."""
    return exported_lipsync_stem("line_b", "b", voice={"text": LINE})


class FakeSeparation:
    """Gives a quarter second of stereo voice and notes the windows it was asked to separate."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, tuple[float, float] | None]] = []

    def vocal(self, media: Path, window: tuple[float, float] | None) -> np.ndarray:
        self.asked.append((media.name, window))
        return np.zeros((RATE // 4, 2), dtype=np.float32)


class Rig:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.manifest = folder / "manifest.json"
        self.out = folder / "checked.json"
        self.ears = FakeEars()
        self.ears_made = 0

    def write(self, document: Doc) -> bytes:
        data = json.dumps(document, indent=2).encode()
        self.manifest.write_bytes(data)
        return data

    def make_ears(self) -> Ears:
        self.ears_made += 1
        return self.ears

    def run(
        self, document: Doc, language: str = "en", separation: FakeSeparation | None = None
    ) -> Outcome:
        self.write(document)
        made = None if separation is None else lambda: separation
        check = SpeechCheck(ManifestChecker.bundled(), self.make_ears, language, made)
        return check.run(self.manifest, self.out)

    def song(self, data: bytes = b"the voice of the song") -> Doc:
        """The vocal stem written into the folder, recorded with the hash of its bytes."""
        path = self.folder / SONG_NOT_ON_DISK["file"]
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        return {**SONG_NOT_ON_DISK, "sha256": hashlib.sha256(data).hexdigest()}

    def written(self) -> Doc:
        result: Doc = json.loads(self.out.read_text(encoding="utf-8"))
        return result

    def qc(self, index: int = 0) -> list[Doc]:
        shots: list[Doc] = self.written()["shots"]  # type: ignore[assignment]
        records: list[Doc] = shots[index].get("qc", [])  # type: ignore[assignment]
        return records


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


class TestALineThatMissesWords:
    def test_two_missed_words_write_a_valid_qc_record_and_leave_the_old_file_alone(
        self, rig: Rig
    ) -> None:
        rig.ears.default = MISSING_TWO
        document = manifest([take()], [lip_line()])
        before = rig.write(document)

        outcome = rig.run(document)

        assert rig.manifest.read_bytes() == before
        assert not ManifestChecker.bundled().check_document(rig.written()).failed
        (record,) = rig.qc()
        assert record == {
            "code": WORDS_MISSED,
            "category": "speech",
            "severity": "issue",
            "disposition": "open",
            "evidence": "stem line_b: 80% of the scripted words heard, under 90% (UNTESTED); "
            f"missed: dawn, together; heard: {MISSING_TWO}",
            "source": "check",
            "decided_by": "none",
        }
        assert (outcome.records, outcome.passed) == (1, False)

    def test_the_rest_of_the_manifest_is_copied_as_it_was(self, rig: Rig) -> None:
        rig.ears.default = MISSING_TWO
        document = manifest([take(), shot("c", 2)], [lip_line()])

        rig.run(document)

        written = rig.written()
        written["shots"][0].pop("qc")  # type: ignore[index]
        assert written == document

    def test_a_line_said_as_written_records_nothing_and_passes(self, rig: Rig) -> None:
        outcome = rig.run(manifest([take()], [lip_line()]))

        assert rig.qc() == []
        assert (outcome.records, outcome.passed) == (0, True)
        assert outcome.heard[0].line.label == "line_b (lip-sync in shot b)"


class TestOtherFailures:
    def test_a_spoken_audio_tag_is_its_own_record(self, rig: Rig) -> None:
        rig.ears.default = f"whispers {LINE}"

        rig.run(manifest([take()], [lip_line(f"[whispers] {LINE}")]))

        assert [record["code"] for record in rig.qc()] == [TAG_SPOKEN]
        assert str(rig.qc()[0]["evidence"]).startswith(
            "stem line_b: the audio tag [whispers] was said; heard: whispers"
        )

    def test_read_punctuation_and_missed_words_give_two_records(self, rig: Rig) -> None:
        rig.ears.default = "we leave the harbour comma all of us"

        rig.run(manifest([take()], [lip_line()]))

        assert [record["code"] for record in rig.qc()] == [WORDS_MISSED, PUNCTUATION_READ]


class TestWhereEachLineIsHeard:
    def test_a_lip_sync_line_is_heard_in_the_window_of_its_take_that_plays(self, rig: Rig) -> None:
        rig.run(manifest([take(in_s=1.5, out_s=4.0)], [lip_line()]))

        assert rig.ears.asked == [("b.mp4", (1.5, 4.0), "en")]

    def test_a_generated_take_without_a_window_is_heard_for_its_planned_length(
        self, rig: Rig
    ) -> None:
        rig.run(manifest([take(planned_s=3.5)], [lip_line()]))

        assert rig.ears.asked == [("b.mp4", (0.0, 3.5), "en")]

    def test_footage_cut_by_frames_is_heard_whole(self, rig: Rig) -> None:
        clip = take(origin="footage", source_in_frame=10, source_out_frame=90)

        rig.run(manifest([clip], [lip_line()]))

        assert rig.ears.asked == [("b.mp4", None, "en")]

    def test_a_voice_over_is_heard_whole_from_its_own_file_and_recorded_on_its_shot(
        self, rig: Rig
    ) -> None:
        rig.ears.said = {"vo1.wav": MISSING_TWO}

        rig.run(
            manifest([shot("b", status="ok", file="b.mp4", sha256=fake_sha256())], [voice_over()])
        )

        assert rig.ears.asked == [("vo1.wav", None, "en")]
        assert [record["code"] for record in rig.qc()] == [WORDS_MISSED]

    def test_a_voice_over_without_a_shot_is_heard_but_recorded_nowhere(self, rig: Rig) -> None:
        rig.ears.default = MISSING_TWO

        outcome = rig.run(manifest([shot()], [voice_over(shot_id=None)]))

        assert (outcome.records, outcome.passed) == (0, False)
        assert outcome.heard[0].line.label == "vo1 (voice-over without a shot)"
        assert "qc" not in rig.written()["shots"][0]  # type: ignore[index]

    def test_the_lines_own_language_comes_first_and_the_default_last(self, rig: Rig) -> None:
        stems = [
            voice_over("v1", None, voice={"text": LINE, "language": "ru"}),
            voice_over("v2", None),
        ]

        rig.run(manifest([shot()], stems), language="fr")

        assert [asked[2] for asked in rig.ears.asked] == ["ru", "fr"]

    def test_the_project_language_is_used_when_the_line_has_none(self, rig: Rig) -> None:
        rig.run(manifest([shot()], [voice_over(shot_id=None)], language="de"), language="fr")

        assert rig.ears.asked[0][2] == "de"

    def test_takes_that_speak_their_own_lines_are_heard_in_them_with_no_voice_file(
        self, rig: Rig
    ) -> None:
        takes = ["s02", "s08", "s11"]
        lines = [
            exported_lipsync_stem(
                f"line_{shot_id}{part}", shot_id, voice={"text": LINE}, offset_s=at, duration_s=1.0
            )
            for shot_id in takes
            for part, at in (("a", 0.5), ("b", 2.0))
        ]

        outcome = rig.run(manifest([take(s, n) for n, s in enumerate(takes, 1)], lines))

        assert (len(outcome.heard), outcome.unheard, outcome.passed) == (6, (), True)
        assert rig.ears.asked == [
            (f"{shot_id}.mp4", window, "en")
            for shot_id in takes
            for window in [(0.0, 2.0), (1.5, 4.0)]
        ]
        assert outcome.heard[0].line.label == "line_s02a (lip-sync in shot s02)"


def two_lines(first: Doc | None = None, second: Doc | None = None) -> list[Doc]:
    """Two lines of the take b, planned at 0.5 to 1.5 s and 2.0 to 3.0 s of the shot."""
    voice = {"text": LINE}
    lines = [
        exported_lipsync_stem("line_b1", "b", voice=voice, offset_s=0.5, **made("line_b1")),
        exported_lipsync_stem("line_b2", "b", voice=voice, offset_s=2.0, **made("line_b2")),
    ]
    lines = [{**line, "duration_s": 1.0} for line in lines]
    return [{**lines[0], **(first or {})}, {**lines[1], **(second or {})}]


class TestTwoLinesOfOneTake:
    def test_each_is_heard_from_the_end_of_the_line_before_to_the_start_of_the_next(
        self, rig: Rig
    ) -> None:
        outcome = rig.run(manifest([take(in_s=1.0, out_s=5.0)], two_lines()))

        assert rig.ears.asked == [("b.mp4", (1.0, 3.0), "en"), ("b.mp4", (2.5, 5.0), "en")]
        assert [item.window for item in outcome.heard] == [(1.0, 3.0), (2.5, 5.0)]

    @pytest.mark.parametrize(
        "second",
        [{"duration_s": None}, {"offset_s": 1.0}],
        ids=["a-length-not-stated", "the-places-overlap"],
    )
    def test_without_a_place_for_each_both_share_the_whole_window(
        self, rig: Rig, second: Doc
    ) -> None:
        lines = two_lines(second={**second})
        lines = [{k: v for k, v in line.items() if v is not None} for line in lines]

        rig.run(manifest([take(in_s=1.0, out_s=5.0)], lines))

        assert rig.ears.asked == [("b.mp4", (1.0, 5.0), "en")] * 2

    def test_a_line_short_of_words_in_its_part_is_heard_whole_and_the_better_count_kept(
        self, rig: Rig
    ) -> None:
        rig.ears = WindowEars({(0.0, 2.0): MISSING_TWO, (0.0, 4.0): LINE})

        outcome = rig.run(manifest([take()], two_lines()))

        first = outcome.heard[0]
        assert rig.ears.asked[:2] == [("b.mp4", (0.0, 2.0), "en"), ("b.mp4", (0.0, 4.0), "en")]
        assert (first.score.accuracy, first.window, outcome.passed) == (1.0, (0.0, 4.0), True)

    def test_a_line_heard_no_better_whole_keeps_its_own_part(self, rig: Rig) -> None:
        rig.ears = WindowEars({(0.0, 2.0): MISSING_TWO, (0.0, 4.0): "nothing like it"})

        outcome = rig.run(manifest([take()], two_lines()))

        assert (outcome.heard[0].window, outcome.records) == ((0.0, 2.0), 1)

    def test_a_planned_place_past_the_window_is_heard_in_the_whole_window(self, rig: Rig) -> None:
        rig.run(manifest([take(in_s=0.0, out_s=1.0)], two_lines()))

        assert [asked[1] for asked in rig.ears.asked] == [(0.0, 1.0), (0.0, 1.0)]

    def test_a_separation_is_made_of_each_lines_own_part(self, rig: Rig) -> None:
        separation = FakeSeparation()
        document = under_music(music(), line=two_lines()[0])
        document["stems"].append(two_lines()[1])  # type: ignore[attr-defined]

        rig.run(document, separation=separation)

        assert separation.asked == [("b.mp4", (1.5, 3.5)), ("b.mp4", (3.0, 4.0))]

    def test_sung_lines_are_cut_out_of_the_vocal_stem_where_the_shot_lies_under_the_song(
        self, rig: Rig
    ) -> None:
        document = under_music(music(), line=two_lines()[0], vocal_stem=rig.song())
        document["stems"].append(two_lines()[1])  # type: ignore[attr-defined]

        rig.run(document)

        assert [asked[1] for asked in rig.ears.asked] == [(4.0, 6.0), (5.5, 6.5)]


class WindowEars(FakeEars):
    """Gives a transcript per window heard."""

    def __init__(self, said: dict[tuple[float, float], str]) -> None:
        super().__init__()
        self.by_window = said

    def hear(self, media: Path, window: tuple[float, float] | None, language: str) -> str:
        super().hear(media, window, language)
        return self.by_window.get(window or (0.0, 0.0), LINE)


class TestLinesThatCannotBeHeard:
    @pytest.mark.parametrize(
        ("shots", "stems", "subject", "reason"),
        [
            (
                [shot()],
                [stem("v1", voice={"text": LINE})],
                "stem v1",
                "has no file to hear (status planned)",
            ),
            (
                [shot()],
                [voice_over(shot_id=None, voice={"speaker_id": "anna"})],
                "stem vo1",
                "has no scripted text in voice.text",
            ),
            ([shot("b")], [lip_line()], "stem line_b", "is lip-sync, and shot b has no take yet"),
            ([take()], [], "shot b", "is speech_lipsync, but no lip-sync voice stem names it"),
        ],
        ids=["no-file", "no-text", "no-take", "no-line"],
    )
    def test_each_is_named_with_its_reason_and_the_model_is_never_loaded(
        self, rig: Rig, shots: list[Doc], stems: list[Doc], subject: str, reason: str
    ) -> None:
        outcome = rig.run(manifest(shots, stems))

        assert [(item.subject, item.reason) for item in outcome.unheard] == [(subject, reason)]
        assert (rig.ears_made, outcome.passed) == (0, False)
        assert rig.out.exists()

    def test_music_and_sound_stems_are_not_lines(self, rig: Rig) -> None:
        music = stem("m1", kind="music", status="ok", file="m.wav", sha256=fake_sha256())

        outcome = rig.run(manifest([shot()], [music]))

        assert (outcome.heard, outcome.unheard, outcome.passed) == ((), (), True)


# A vocal stem whose file is not there: a test that passes it hears no line sung in it.
SONG_NOT_ON_DISK = {"file": "audio/vocals.wav", "sha256": fake_sha256("4")}


def music(**fields: object) -> Doc:
    """The song as a made music stem from the start of the timeline, unless `fields` move it."""
    base: Doc = {"kind": "music", "status": "ok", "file": "audio/song.wav"}
    return stem("song", **{**base, "sha256": fake_sha256("3"), **fields})


def under_music(*stems: Doc, line: Doc | None = None, sings: bool = True, **project: object) -> Doc:
    """A planned shot of 4 s, then the lip-sync take b, which plays 1.5 to 4.0 s of its file and is
    made against the song unless `sings` is false; its line is the one exported unless `line` is
    given."""
    said = exported_line() if line is None else line
    fields: Doc = {"in_s": 1.5, "out_s": 4.0, **({"song_sync": True} if sings else {})}
    document = manifest([shot("a", 1), take("b", 2, **fields)], [said, *stems])
    document["project"].update(project)  # type: ignore[attr-defined]
    return document


class TestASungLineUnderMusic:
    def test_it_is_heard_in_the_vocal_stem_where_the_shot_lies_under_the_song(
        self, rig: Rig
    ) -> None:
        outcome = rig.run(under_music(music(), vocal_stem=rig.song()))

        assert rig.ears.asked == [("vocals.wav", (4.0, 6.5), "en")]
        assert outcome.heard[0].line.label == "line_b (lip-sync in shot b, heard in the vocal stem)"

    def test_the_vocal_stem_window_follows_where_the_song_starts(self, rig: Rig) -> None:
        rig.run(under_music(music(offset_s=1.0), vocal_stem=rig.song()))

        assert rig.ears.asked == [("vocals.wav", (3.0, 5.5), "en")]

    def test_a_song_led_in_before_the_first_frame_is_heard_that_much_later(self, rig: Rig) -> None:
        rig.run(under_music(music(lead_s=1.0), vocal_stem=rig.song()))

        assert rig.ears.asked == [("vocals.wav", (5.0, 7.5), "en")]

    def test_a_vocal_stem_whose_bytes_changed_is_refused_with_its_path(self, rig: Rig) -> None:
        recorded = rig.song()
        (rig.folder / "audio" / "vocals.wav").write_bytes(b"another take of the song")

        with pytest.raises(CheckRefused, match=r"the vocal stem \S+/audio/vocals\.wav has changed"):
            rig.run(under_music(music(), vocal_stem=recorded))

        assert (rig.ears_made, rig.out.exists()) == (0, False)

    def test_a_vocal_stem_that_is_gone_is_refused_with_its_path(self, rig: Rig) -> None:
        with pytest.raises(
            CheckRefused, match=r"the vocal stem \S+/audio/vocals\.wav .* is missing"
        ):
            rig.run(under_music(music(), vocal_stem=SONG_NOT_ON_DISK))

        assert (rig.ears_made, rig.out.exists()) == (0, False)

    def test_without_a_vocal_stem_it_is_separated_from_its_take_only_when_asked(
        self, rig: Rig
    ) -> None:
        separation = FakeSeparation()

        outcome = rig.run(under_music(music()), separation=separation)

        assert separation.asked == [("b.mp4", (1.5, 4.0))]
        assert rig.ears.asked == [("voice-0.wav", None, "en")]
        assert outcome.heard[0].line.label == "line_b (lip-sync in shot b, heard in the separation)"

    def test_with_neither_it_cannot_tell_and_nothing_is_heard(self, rig: Rig) -> None:
        outcome = rig.run(under_music(music()))

        assert [(item.subject, item.reason) for item in outcome.unheard] == [
            (
                "stem line_b",
                "is sung lip-sync under the music stem song: cannot tell what was sung without "
                "project.vocal_stem or --separate",
            )
        ]
        assert (rig.ears_made, outcome.passed) == (0, False)

    @pytest.mark.parametrize(
        "song",
        [music(shot_id="a", duration_s=2.0), music(status="planned", file=None, sha256=None)],
        ids=["music-ends-before-the-shot", "music-not-made"],
    )
    def test_music_that_does_not_sound_under_the_shot_leaves_it_to_its_take(
        self, rig: Rig, song: Doc
    ) -> None:
        separation = FakeSeparation()

        rig.run(
            under_music(
                {k: v for k, v in song.items() if v is not None}, vocal_stem=SONG_NOT_ON_DISK
            ),
            separation=separation,
        )

        assert (rig.ears.asked, separation.asked) == ([("b.mp4", (1.5, 4.0), "en")], [])


class TestASpokenLineUnderMusic:
    @pytest.mark.parametrize(
        "line",
        [
            lip_line(),
            exported_lipsync_stem("line_b", "b", voice={"text": LINE}, status="missing"),
            exported_line(),
        ],
        ids=["voice-made", "voice-asked-not-fetched", "take-speaks-its-own-line"],
    )
    def test_a_line_on_a_shot_not_made_to_the_song_is_heard_in_its_take_under_a_bed(
        self, rig: Rig, line: Doc
    ) -> None:
        separation = FakeSeparation()
        rig.ears.default = MISSING_TWO
        document = under_music(music(), line=line, sings=False, vocal_stem=SONG_NOT_ON_DISK)

        outcome = rig.run(document, separation=separation)

        assert (rig.ears.asked, separation.asked) == ([("b.mp4", (1.5, 4.0), "en")], [])
        assert outcome.heard[0].line.label == "line_b (lip-sync in shot b)"
        assert [record["code"] for record in rig.qc(1)] == [WORDS_MISSED]

    def test_on_a_song_sync_shot_a_line_with_a_voice_made_is_still_sung(self, rig: Rig) -> None:
        outcome = rig.run(under_music(music(), line=lip_line(), vocal_stem=rig.song()))

        assert rig.ears.asked == [("vocals.wav", (4.0, 6.5), "en")]
        assert outcome.heard[0].line.route == "vocal stem"


class TestTakeSeparation:
    class Decoder:
        def decode(self, path: Path) -> np.ndarray:
            return np.arange(4 * RATE * 2, dtype=np.float32).reshape(-1, 2)

    class Separator:
        tool = None

        def __init__(self) -> None:
            self.heard: list[np.ndarray] = []

        def vocals(self, song: np.ndarray) -> np.ndarray:
            self.heard.append(song)
            return song[:10]

    def test_the_window_of_the_take_is_cut_before_it_is_separated(self) -> None:
        separator = self.Separator()

        vocal = TakeSeparation(separator, self.Decoder()).vocal(Path("b.mp4"), (1.5, 4.0))  # type: ignore[arg-type]

        (heard,) = separator.heard
        assert (len(heard), heard[0, 0]) == (round(2.5 * RATE), 1.5 * RATE * 2)
        assert np.array_equal(vocal, heard[:10])

    def test_a_window_past_the_sound_is_refused(self) -> None:
        separation = TakeSeparation(self.Separator(), self.Decoder())  # type: ignore[arg-type]

        with pytest.raises(
            CheckRefused, match=r"the window \(5\.0, 6\.0\) of b\.mp4 holds no sound"
        ):
            separation.vocal(Path("b.mp4"), (5.0, 6.0))


class TestAnEarlierRun:
    def earlier(self, disposition: str, decided_by: str) -> Doc:
        return {
            "code": WORDS_MISSED,
            "category": "speech",
            "severity": "issue",
            "disposition": disposition,
            "evidence": "stem line_b: an earlier run",
            "source": "check",
            "decided_by": decided_by,
        }

    def test_its_undecided_record_is_replaced(self, rig: Rig) -> None:
        document = manifest([take(qc=[self.earlier("open", "none")])], [lip_line()])

        rig.run(document)

        assert rig.qc() == []

    def test_a_decided_record_and_other_findings_stay(self, rig: Rig) -> None:
        decided = self.earlier("best_possible", "user")
        judged = {**self.earlier("open", "none"), "code": "face_drift", "source": "judge"}
        rig.ears.default = MISSING_TWO

        rig.run(manifest([take(qc=[decided, judged])], [lip_line()]))

        assert [record["code"] for record in rig.qc()] == [WORDS_MISSED, "face_drift", WORDS_MISSED]
        assert rig.qc()[:2] == [decided, judged]


class TestRefusals:
    def test_an_existing_output_is_refused_before_the_manifest_is_read(self, rig: Rig) -> None:
        rig.out.write_text("mine")

        with pytest.raises(FileExistsError):
            SpeechCheck(ManifestChecker.bundled(), rig.make_ears, "en").run(
                rig.folder / "absent.json", rig.out
            )

        assert rig.out.read_text() == "mine"

    def test_a_manifest_that_fails_its_checks_is_not_heard(self, rig: Rig) -> None:
        document = manifest([take()], [lip_line()])
        document.pop("manifest_id")

        with pytest.raises(CheckRefused, match="fails its checks, so its lines are not heard"):
            rig.run(document)

        assert (rig.ears_made, rig.out.exists()) == (0, False)


class TestWhisperEars:
    def test_a_window_two_lines_share_is_heard_once_as_the_text_of_its_segments(
        self, tmp_path: Path
    ) -> None:
        media = tmp_path / "b.mp4"
        media.write_bytes(b"take")
        model = FakeModel([heard(text=" Hello"), heard(1.0, 2.0, " there.", None)])
        ears = WhisperEars(Transcriber(model, FakePackage(model).decode_audio))

        first = ears.hear(media, (0.0, 2.0), "en")
        second = ears.hear(media, (0.0, 2.0), "en")

        assert (first, second, len(model.calls)) == ("Hello there.", "Hello there.", 1)

    def test_another_window_is_heard_again(self, tmp_path: Path) -> None:
        media = tmp_path / "b.mp4"
        media.write_bytes(b"take")
        model = FakeModel(())
        ears = WhisperEars(Transcriber(model, FakePackage(model).decode_audio))

        ears.hear(media, (0.0, 2.0), "en")
        ears.hear(media, (2.0, 4.0), "en")

        assert len(model.calls) == 2
