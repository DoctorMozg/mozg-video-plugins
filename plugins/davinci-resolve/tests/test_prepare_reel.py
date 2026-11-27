"""The round reel over fake probes: which shot shows where, the music under it, the one ffmpeg
command that cuts it, the file it writes and the command line that asks for it."""

from __future__ import annotations

import io
import itertools
import json
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from dvrkit.planned_layout import Span
from dvrkit.prepare_cli import Tools, build_parser, execute
from dvrkit.prepare_ffmpeg import FfmpegError
from dvrkit.prepare_io import PrepareInputError
from dvrkit.prepare_model import shown
from dvrkit.prepare_reel import Piece, Reel, ReelPlanner, reel_argv, reel_text, write_reel
from dvrkit.prepare_select import select_manifest
from dvrkit.probe import AudioFacts, MediaFacts, ProbeError, Rate
from manifest_docs import Doc, fake_sha256, manifest, shot, stem
from prepare_docs import fine_clip, silent_clip, sound_file
from prepare_fakes import FakeConverter, FakeHasher, FakeProber
from probe_docs import healthy_video

PIECE = tuple[str, int, int]


class Round:
    """A round of takes in a folder, probed by fakes; files are empty, their facts made up."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.prober = FakeProber()

    def file(self, name: str, facts: MediaFacts | Exception) -> str:
        path = self.root / name
        path.write_bytes(name.encode())
        self.prober.facts[path] = (
            facts if isinstance(facts, Exception) else replace(facts, path=path)
        )
        return name

    def take(
        self,
        shot_id: str,
        order: int,
        facts: MediaFacts | Exception | None = None,
        **fields: object,
    ) -> Doc:
        """A bound take of 4 s unless `fields` say otherwise; its file plays with sound."""
        name = self.file(f"{shot_id}.mp4", fine_clip() if facts is None else facts)
        return shot(shot_id, order, status="ok", file=name, sha256=fake_sha256(), **fields)

    def over(self, shot_id: str, order: int, anchor: str, at_s: float) -> Doc:
        """A bound insert of 1 s over `anchor`, `at_s` after it starts."""
        return self.take(shot_id, order, planned_s=1, insert_over=anchor, at_s=at_s)

    def music(self, stem_id: str, seconds: float = 3.0, **fields: object) -> Doc:
        sound = AudioFacts(codec="pcm_s24le", sample_rate=48000, channels=2, duration_s=seconds)
        facts = replace(sound_file(), duration_s=seconds, audio=sound)
        name = self.file(f"{stem_id}.wav", facts)
        base: Doc = {"kind": "music", "status": "ok", "file": name, "sha256": fake_sha256("b")}
        return stem(stem_id, **{**base, **fields})

    def write(self, shots: Sequence[Doc], stems: Sequence[Doc] = (), **project: object) -> Path:
        path = self.root / "assembly.json"
        path.write_text(json.dumps(manifest(list(shots), list(stems), (), **project)))
        return path

    def reel(self, shots: Sequence[Doc], stems: Sequence[Doc] = (), **project: object) -> Reel:
        return ReelPlanner(self.prober).plan(select_manifest(self.write(shots, stems, **project)))


@pytest.fixture
def round_(tmp_path: Path) -> Round:
    return Round(tmp_path)


def pieces(reel: Reel) -> list[PIECE]:
    return [(each.shot_id, each.span.start, each.span.end) for each in reel.pieces]


def piece(reel: Reel, shot_id: str, nth: int = 0) -> Piece:
    return [each for each in reel.pieces if each.shot_id == shot_id][nth]


class TestPieces:
    def test_shots_play_in_story_order_for_their_planned_length(self, round_: Round) -> None:
        reel = round_.reel([round_.take("a", 2, planned_s=2), round_.take("b", 1, planned_s=1)])

        assert pieces(reel) == [("b", 0, 24), ("a", 24, 72)]
        assert reel.length == 72

    def test_a_window_starts_its_take_at_its_in_point(self, round_: Round) -> None:
        reel = round_.reel([round_.take("a", 1, planned_s=1, in_s=0.5, out_s=1.5)])

        assert (pieces(reel), piece(reel, "a").start_s) == ([("a", 0, 24)], 0.5)

    def test_an_insert_cuts_into_the_shot_under_it_which_plays_on_after_it(
        self, round_: Round
    ) -> None:
        reel = round_.reel([round_.take("a", 1), round_.over("i", 2, "a", 1)])

        assert pieces(reel) == [("a", 0, 24), ("i", 24, 48), ("a", 48, 96)]
        assert (piece(reel, "a", 1).start_s, piece(reel, "i").start_s) == (2.0, 0.0)

    def test_a_later_insert_lies_on_top_of_an_earlier_one(self, round_: Round) -> None:
        reel = round_.reel(
            [round_.take("a", 1), round_.over("i1", 2, "a", 0.5), round_.over("i2", 3, "a", 1)]
        )

        assert pieces(reel) == [("a", 0, 12), ("i1", 12, 24), ("i2", 24, 48), ("a", 48, 96)]

    @pytest.mark.parametrize("status", ["planned", "missing", "refused"])
    @pytest.mark.parametrize("fallback", ["black", "skip", "hold"])
    def test_an_unbound_shot_is_a_slate_for_its_planned_length_and_is_never_skipped(
        self, round_: Round, status: str, fallback: str
    ) -> None:
        later = shot("b", 2, status=status, planned_s=1, fallback=fallback)

        reel = round_.reel([round_.take("a", 1), later])

        assert pieces(reel) == [("a", 0, 96), ("b", 96, 120)]
        assert (piece(reel, "b").slate, piece(reel, "b").file) == (
            f"not bound: status {status}",
            None,
        )

    @pytest.mark.parametrize(
        ("facts", "slate"),
        [
            (ProbeError("a.mp4 is damaged"), "its file cannot be read (a.mp4 is damaged)"),
            (sound_file(), "its file holds no picture (audio)"),
        ],
    )
    def test_a_bound_file_that_shows_no_picture_is_a_slate_that_says_why(
        self, round_: Round, facts: MediaFacts | Exception, slate: str
    ) -> None:
        reel = round_.reel([round_.take("a", 1, facts)])

        assert piece(reel, "a").slate == slate

    @pytest.mark.parametrize(("facts", "sound"), [(fine_clip(), True), (silent_clip(), False)])
    def test_a_take_plays_its_own_sound_when_it_has_one(
        self, round_: Round, facts: MediaFacts, sound: bool
    ) -> None:
        reel = round_.reel([round_.take("a", 1, facts)])

        assert piece(reel, "a").sound is sound

    @pytest.mark.parametrize(
        ("take_sound", "content", "heard"),
        [
            pytest.param("by_content", {"audio_content": "none"}, False, id="content-none"),
            pytest.param("by_content", {"audio_content": "ambience"}, True, id="ambience"),
            pytest.param("by_content", {}, True, id="unstated"),
            pytest.param("none", {"audio_content": "ambience"}, False, id="none"),
            pytest.param("all", {"audio_content": "none"}, True, id="all"),
        ],
    )
    def test_a_take_follows_the_take_sound_rule_of_the_conform(
        self, round_: Round, take_sound: str, content: dict[str, str], heard: bool
    ) -> None:
        reel = round_.reel([round_.take("a", 1, None, **content)], take_sound=take_sound)

        assert (piece(reel, "a").sound, piece(reel, "a").muted) == (heard, not heard)

    @pytest.mark.parametrize(("content", "heard"), [("none", False), ("ambience", True)])
    def test_footage_is_muted_only_by_its_own_audio_content_whatever_the_rule(
        self, round_: Round, content: str, heard: bool
    ) -> None:
        footage = round_.take("a", 1, origin="footage", audio_content=content)

        assert piece(round_.reel([footage], take_sound="all"), "a").sound is heard

    def test_an_insert_keeps_its_sound_where_main_line_takes_are_muted(self, round_: Round) -> None:
        reel = round_.reel([round_.take("a", 1), round_.over("i", 2, "a", 1)], take_sound="none")

        assert [(each.shot_id, each.sound) for each in reel.pieces] == [
            ("a", False),
            ("i", True),
            ("a", False),
        ]

    @pytest.mark.parametrize(
        ("facts", "said"), [(fine_clip(), "own sound muted"), (silent_clip(), "no sound")]
    )
    def test_the_text_tells_a_muted_take_from_a_silent_one(
        self, round_: Round, facts: MediaFacts, said: str
    ) -> None:
        reel = round_.reel([round_.take("a", 1, facts, audio_content="none")])

        assert f"'a.mp4' from 0.000 s, {said}\n" in reel_text(reel, round_.root / "reel.mp4")

    def test_a_muted_take_without_sound_is_silent_not_muted(self, round_: Round) -> None:
        reel = round_.reel([round_.take("a", 1, silent_clip())], take_sound="none")

        assert (piece(reel, "a").sound, piece(reel, "a").muted) == (False, False)

    def test_a_still_plays_its_picture_for_the_planned_length(self, round_: Round) -> None:
        reel = round_.reel([round_.take("a", 1, origin="still", planned_s=1)])

        found = piece(reel, "a")
        assert (found.still, found.span, found.slate) == (True, Span(0, 24), None)
        assert "-loop" in reel_argv(reel, Path("/out/reel.mp4.part"))

    def test_a_take_that_ends_before_its_piece_starts_is_a_slate(self, round_: Round) -> None:
        short = fine_clip(duration_s=0.4, video=healthy_video(duration_s=0.4))

        reel = round_.reel([round_.take("a", 1, short, planned_s=1, in_s=0.5, out_s=1.5)])

        expected = "its take ends at 0.400 s, before this piece starts at 0.500 s"
        assert piece(reel, "a").slate == expected

    def test_a_manifest_that_fails_its_checks_cuts_no_reel(self, round_: Round) -> None:
        path = round_.write([shot("a", 1, status="ok")])

        with pytest.raises(PrepareInputError, match=r"fails its checks .*so no reel is cut"):
            ReelPlanner(round_.prober).plan(select_manifest(path))


class TestMusic:
    def test_a_music_stem_of_no_shot_is_the_song_at_its_offset(self, round_: Round) -> None:
        reel = round_.reel([round_.take("a", 1)], [round_.music("m1", offset_s=1)])

        (part,) = reel.music
        assert (part.stem_id, part.span, part.with_shot, reel.has_song) == (
            "m1",
            Span(24, 96),
            None,
            True,
        )

    def test_a_music_stem_of_a_shot_goes_with_that_shot_and_is_no_song(self, round_: Round) -> None:
        shots = [round_.take("a", 1, planned_s=1), round_.take("b", 2)]

        reel = round_.reel(shots, [round_.music("m1", shot_id="b", offset_s=0.5)])

        assert ([part.span for part in reel.music], reel.has_song) == ([Span(36, 108)], False)
        said = reel_text(reel, round_.root / "reel.mp4")
        assert "no song: the manifest has no usable music stem outside a shot, so" in said

    @pytest.mark.parametrize(
        "stems",
        [
            pytest.param(lambda r: [], id="no-stems"),
            pytest.param(lambda r: [r.music("v1", kind="voice")], id="a-voice"),
            pytest.param(lambda r: [r.music("m1", status="missing")], id="unbound-music"),
        ],
    )
    def test_without_a_bound_music_stem_there_is_no_song(
        self, round_: Round, stems: Callable[[Round], list[Doc]]
    ) -> None:
        reel = round_.reel([round_.take("a", 1)], stems(round_))

        assert (reel.music, reel.has_song, reel.left_out) == ((), False, ())

    @pytest.mark.parametrize(
        ("facts", "offset", "why"),
        [
            (ProbeError("m1.wav is damaged"), 0, "its file cannot be read (m1.wav is damaged)"),
            (replace(sound_file(), audio=None), 0, "its file has no sound"),
            (sound_file(), 4, "it starts past the end of the reel"),
        ],
    )
    def test_a_music_stem_that_cannot_sound_is_named_as_left_out(
        self, round_: Round, facts: MediaFacts | Exception, offset: float, why: str
    ) -> None:
        song = round_.music("m1", offset_s=offset)
        round_.file("m1.wav", facts)

        reel = round_.reel([round_.take("a", 1)], [song])

        assert (reel.music, reel.left_out) == ((), (f"music m1: {why}",))
        assert f"  left out music m1: {why}\n" in reel_text(reel, round_.root / "r.mp4")

    @pytest.mark.parametrize(
        ("fields", "why"),
        [
            (
                {"bed_for": ["sc1"]},
                "it is laid in 2 runs of its scenes, and the reel plays it in one",
            ),
            (
                {"lead_s": 0.5},
                "its lead is cut at frame 0, and the reel plays it from the start of its file",
            ),
        ],
        ids=["a-bed-in-runs", "a-lead-cut-at-0"],
    )
    def test_a_song_the_reel_cannot_play_from_its_start_in_one_piece_is_left_out(
        self, round_: Round, fields: dict[str, object], why: str
    ) -> None:
        shots = [round_.take("a", 1), round_.take("b", 2, scene_id="sc2"), round_.take("c", 3)]

        reel = round_.reel(shots, [round_.music("m1", 12.0, **fields)])

        assert (reel.music, reel.left_out) == ((), (f"music m1: {why}",))


class TestTheCommand:
    @pytest.fixture
    def reel(self, round_: Round) -> Reel:
        shots = [round_.take("a", 1), round_.over("i", 2, "a", 1), shot("b", 3)]
        return round_.reel(shots, [round_.music("m1", offset_s=1)])

    def test_each_file_piece_and_the_song_are_one_input_each_and_a_slate_none(
        self, reel: Reel
    ) -> None:
        argv = reel_argv(reel, Path("/out/reel.mp4.part"))

        inputs = [argv[index + 1] for index, arg in enumerate(argv) if arg == "-i"]
        assert [Path(each).name for each in inputs] == ["a.mp4", "i.mp4", "a.mp4", "m1.wav"]
        graph = argv[argv.index("-filter_complex") + 1]
        assert "concat=n=4:v=1:a=1[picture][takes]" in graph
        assert "adelay=delays=48000S:all=1[m0]" in graph
        assert "amix=inputs=2:duration=first:normalize=0[mix]" in graph
        assert argv[-5:] == ["-movflags", "+faststart", "-f", "mp4", "/out/reel.mp4.part"]

    def test_the_part_of_a_take_after_an_insert_is_sought_where_it_plays_on(
        self, reel: Reel
    ) -> None:
        argv = reel_argv(reel, Path("/out/reel.mp4.part"))

        seeks = [argv[index + 1] for index, arg in enumerate(argv) if arg == "-ss"]
        assert seeks == ["0.000000", "0.000000", "2.000000"]

    def test_without_music_the_reel_plays_the_takes_and_drops_their_tags(
        self, round_: Round
    ) -> None:
        argv = reel_argv(round_.reel([round_.take("a", 1)]), Path("/out/reel.mp4.part"))

        assert (argv[argv.index("-map") + 3], "amix" in " ".join(argv)) == ("[takes]", False)
        assert argv[argv.index("-map_metadata") + 1] == "-1"

    def test_a_muted_take_plays_silence_and_its_file_gives_no_sound(self, round_: Round) -> None:
        reel = round_.reel([round_.take("a", 1, audio_content="none")])

        graph = reel_argv(reel, Path("/out/reel.mp4.part"))

        assert "anullsrc=r=48000:cl=stereo" in " ".join(graph)
        assert "[0:a:0]" not in " ".join(graph)

    @pytest.mark.parametrize("rate", [Rate(24, 1), Rate(24000, 1001), Rate(30000, 1001)])
    def test_the_sound_of_the_pieces_adds_up_to_the_picture_to_the_sample(self, rate: Rate) -> None:
        cuts = [0, 7, 31, 32, 100, 1001]
        cut = [Piece("s", Span(a, b), slate="x") for a, b in itertools.pairwise(cuts)]
        reel = Reel(round(rate.num / rate.den), rate, (64, 36), 48000, tuple(cut))

        total = sum(reel.sample(each.span.end) - reel.sample(each.span.start) for each in cut)

        assert total == round(1001 * 48000 * rate.den / rate.num)


class FakeRun:
    """Stands in for ffmpeg: writes bytes to the output it is given, or fails as told."""

    def __init__(self, fails: bool = False) -> None:
        self.fails = fails
        self.argv: list[str] = []

    def __call__(self, argv: Sequence[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        self.argv = list(argv)
        if self.fails:
            raise subprocess.CalledProcessError(1, argv, b"", b"Invalid data found")
        Path(argv[-1]).write_bytes(b"mp4")
        return subprocess.CompletedProcess(argv, 0, b"", b"")


class TestWriting:
    @pytest.fixture
    def reel(self, round_: Round) -> Reel:
        return round_.reel([round_.take("a", 1)])

    def test_the_reel_is_made_under_a_part_name_and_then_named(
        self, reel: Reel, tmp_path: Path
    ) -> None:
        run = FakeRun()

        write_reel(reel, tmp_path / "reel.mp4", run)

        assert (run.argv[-1], (tmp_path / "reel.mp4").read_bytes()) == (
            str(tmp_path / "reel.mp4.part"),
            b"mp4",
        )
        assert not (tmp_path / "reel.mp4.part").exists()

    @pytest.mark.parametrize(
        ("name", "message"),
        [("reel.mov", "its name ends in .mp4"), ("taken.mp4", "never overwrites a file")],
    )
    def test_a_wrong_or_taken_name_is_refused_before_ffmpeg_runs(
        self, reel: Reel, tmp_path: Path, name: str, message: str
    ) -> None:
        (tmp_path / "taken.mp4").write_bytes(b"old")
        run = FakeRun()

        with pytest.raises(PrepareInputError, match=message):
            write_reel(reel, tmp_path / name, run)

        assert (run.argv, (tmp_path / "taken.mp4").read_bytes()) == ([], b"old")

    def test_a_failed_cut_leaves_neither_the_reel_nor_its_part(
        self, reel: Reel, tmp_path: Path
    ) -> None:
        with pytest.raises(FfmpegError, match="ffmpeg could not cut the reel"):
            write_reel(reel, tmp_path / "reel.mp4", FakeRun(fails=True))

        assert sorted(each.name for each in tmp_path.iterdir() if "reel" in each.name) == []


class TestCommandLine:
    def run(self, round_: Round, *argv: str, run: FakeRun | None = None) -> tuple[int, str, str]:
        tools = Tools(round_.prober, FakeHasher(), FakeConverter(round_.root), run=run or FakeRun())
        out, err = io.StringIO(), io.StringIO()
        status = execute(build_parser().parse_args(argv), out, err, tools)
        return status, out.getvalue(), err.getvalue()

    def test_the_reel_is_cut_and_its_path_is_the_first_line(self, round_: Round) -> None:
        path = round_.write([round_.take("a", 1)])
        target = round_.root / "round1.mp4"

        status, out, _ = self.run(round_, "reel", str(path), "--out", str(target))

        assert (status, out.splitlines()[0], target.is_file()) == (
            0,
            f"reel: {shown(target)}",
            True,
        )

    @pytest.mark.parametrize(
        ("shots", "fails", "said"),
        [
            pytest.param(
                [shot("a", 1, status="ok")], False, "no reel: the manifest fails", id="manifest"
            ),
            pytest.param(None, True, "no reel: ffmpeg could not cut the reel", id="ffmpeg"),
        ],
    )
    def test_a_reel_that_cannot_be_cut_is_status_1_with_the_reason(
        self, round_: Round, shots: list[Doc] | None, fails: bool, said: str
    ) -> None:
        path = round_.write(shots or [round_.take("a", 1)])

        found = self.run(
            round_, "reel", str(path), "--out", str(round_.root / "r.mp4"), run=FakeRun(fails)
        )

        assert (found[0], said in found[2]) == (1, True)

    def test_without_out_the_reel_goes_into_the_resolve_folder_of_the_film(
        self, round_: Round
    ) -> None:
        film = round_.root / "Film"
        (film / "drama").mkdir(parents=True)
        document = manifest([round_.take("a", 1)], media_root=str(round_.root))
        document["film_folder"] = ".."
        path = film / "drama" / "assembly.json"
        path.write_text(json.dumps(document))
        target = film / "resolve" / "reel.mp4"

        status, out, err = self.run(round_, "reel", str(path))

        assert (status, out.splitlines()[0], target.is_file()) == (
            0,
            f"reel: {shown(target)}",
            True,
        )
        assert f"the reel goes to {target}" in err

    def test_without_out_or_a_film_folder_the_command_cannot_run(self, round_: Round) -> None:
        status, _, err = self.run(round_, "reel", str(round_.write([round_.take("a", 1)])))

        assert (status, "names no film_folder" in err) == (2, True)
