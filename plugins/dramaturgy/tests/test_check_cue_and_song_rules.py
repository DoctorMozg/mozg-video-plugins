"""The rules for audio cues, narration estimates, wordless pieces and songs, run by `check`."""

from __future__ import annotations

from pathlib import Path

import pytest
from dramakit.cli import EXIT_FAILED
from dramakit.rules import Override, RuleRegistry, Tier
from fixtures_package import WritePackage
from footage_docs import Json
from probe_docs import FakeFfprobe
from probe_docs import fake_ffprobe as fake_ffprobe  # the fixture
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

MUSIC_VIDEO: Json = {"brief.family": "music-video", "brief.structure_template": "song-map@1"}
SONG: Json = {"file": "song.wav", "length_s": 16}
CUE_FILES: Json = {"audio_cues[0].file": "sfx/crash.wav", "audio_cues[1].file": "bed.wav"}
NOT_LOOKED_AT_CUES = "the cue files on disk were not looked at in this run"
NOT_LOOKED_AT_SONG = "the song file on disk was not looked at in this run"


def found(report: Json, rule: str) -> list[Json]:
    return [finding for finding in report["findings"] if finding["rule"] == rule]


def skipped_for(report: Json, rule: str) -> list[str]:
    return [skip["reason"] for skip in report["skipped"] if skip["rule"] == rule]


def put(folder: Path, *names: str) -> None:
    for name in names:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b"sound")


class TestEveryRuleIsWiredToItsCheck:
    @pytest.mark.parametrize(
        ("rule", "base", "stage", "edits", "path"),
        [
            ("SND-010", "harbour", None, {"audio_cues[0].source": None}, "audio_cues[0].source"),
            ("SND-011", "kitchen", None, {}, "audio_cues[0].file"),
            (
                "TIM-014",
                "harbour",
                None,
                {"overlays[0].range_s": {"start_s": 5, "end_s": 6}},
                "overlays[0].range_s",
            ),
            (
                "TIM-015",
                "harbour",
                None,
                {"narration[0].est_duration_s": 0.5},
                "narration[0].est_duration_s",
            ),
            (
                "SHT-033",
                "harbour",
                None,
                {"scenes[0].location_id": "market"},
                "scenes[0].beat_ids[0]",
            ),
            (
                "PKG-013",
                "harbour",
                None,
                {"brief.song": {**SONG, "length_s": 40}},
                "brief.runtime_s",
            ),
            ("PKG-015", "harbour", None, {"brief.song": SONG}, "brief.song"),
            (
                "PKG-016",
                "harbour",
                "story",
                {**MUSIC_VIDEO, "brief.song": {"file": "song.wav", "length_s": 16}},
                "brief.song.sections",
            ),
        ],
    )
    def test_an_edit_that_breaks_the_rule_is_found_by_it_at_the_place(
        self,
        write_cut: WriteCut,
        rule: str,
        base: str,
        stage: str | None,
        edits: Json,
        path: str,
    ) -> None:
        argv = () if stage is None else ("--stage", stage)

        _, report, _ = check_at(write_cut(stage, base=base, edits=edits), *argv)

        assert path in [finding["path"] for finding in found(report, rule)]

    def test_a_wordless_order_is_found_wherever_the_piece_speaks(self, write_cut: WriteCut) -> None:
        _, report, _ = check_at(write_cut(None, edits={"brief.wordless": True}))

        assert {finding["path"] for finding in found(report, "DLG-013")} >= {
            "narration[0]",
            "harbour-morning.fountain:6",
        }


class TestWhereTheRulesStand:
    @pytest.mark.parametrize(
        ("rule", "tier", "override", "skill"),
        [
            ("SND-010", Tier.CRAFT, Override.WITH_REASON, "drama-audio"),
            ("SND-011", Tier.CRAFT, Override.WITH_REASON, "drama-audio"),
            ("TIM-014", Tier.CRAFT, Override.WITH_REASON, "drama-audio"),
            ("TIM-015", Tier.CRAFT, Override.WITH_REASON, "drama-audio"),
            ("DLG-013", Tier.CRAFT, Override.WITH_REASON, "drama-script"),
            ("SHT-033", Tier.CRAFT, Override.WITH_REASON, "drama-shots"),
            ("PKG-013", Tier.CRAFT, Override.WITH_REASON, "drama-brief"),
            ("PKG-014", Tier.STRUCTURAL, Override.NEVER, "drama-brief"),
            ("PKG-015", Tier.CRAFT, Override.WITH_REASON, "drama-brief"),
            ("PKG-016", Tier.STRUCTURAL, Override.NEVER, "drama-story"),
            ("PKG-017", Tier.STRUCTURAL, Override.NEVER, "drama-audio"),
        ],
    )
    def test_each_rule_has_its_tier_and_its_skill(
        self,
        shipped_registry: RuleRegistry,
        rule: str,
        tier: Tier,
        override: Override,
        skill: str,
    ) -> None:
        shipped = shipped_registry.get(rule)

        assert (shipped.tier, shipped.override, shipped.skill) == (tier, override, skill)

    def test_the_sections_of_a_song_are_asked_of_music_videos_alone(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert shipped_registry.get("PKG-016").applies_to == ("music-video",)

    def test_the_pace_of_an_estimate_is_judged_for_english_lines_of_one_voice(
        self, shipped_registry: RuleRegistry
    ) -> None:
        rule = shipped_registry.get("TIM-015")

        assert (rule.binds.language, rule.binds.voice, rule.rests_on) == (
            "en",
            "eleven_v3",
            ("rate:tempo.eleven_v3",),
        )

    def test_the_sections_are_not_asked_while_the_brief_is_written(
        self, write_cut: WriteCut
    ) -> None:
        edits: Json = {**MUSIC_VIDEO, "brief.song": SONG}

        _, report, _ = check_at(write_cut("brief", edits=edits), "--stage", "brief")

        assert ("PKG-016" in report["later"], found(report, "PKG-016")) == (True, [])

    def test_the_cue_files_are_not_asked_before_the_audio_is_written(
        self, write_cut: WriteCut
    ) -> None:
        _, report, _ = check_at(write_cut("shots", base="kitchen"), "--stage", "shots")

        assert {"SND-010", "SND-011", "TIM-014", "PKG-017"} <= set(report["later"])

    def test_the_audio_stage_asks_a_cue_from_outside_for_its_file(
        self, write_cut: WriteCut
    ) -> None:
        _, report, _ = check_at(write_cut("audio", base="kitchen"), "--stage", "audio")

        assert [(each["severity"], each["path"]) for each in found(report, "SND-011")] == [
            ("warning", "audio_cues[0].file"),
            ("warning", "audio_cues[1].file"),
        ]


class TestCueFilesAreLookedAtOnRequest:
    def test_without_the_flag_the_files_are_not_looked_at_and_the_check_says_so(
        self, write_package: WritePackage
    ) -> None:
        path = write_package(CUE_FILES, base="kitchen")

        _, report, _ = check_at(path)

        assert (found(report, "PKG-017"), skipped_for(report, "PKG-017")) == (
            [],
            [NOT_LOOKED_AT_CUES],
        )

    def test_files_that_are_not_there_are_errors_at_the_cue(
        self, write_package: WritePackage
    ) -> None:
        path = write_package(CUE_FILES, base="kitchen")

        status, report, _ = check_at(path, "--files")

        assert status == EXIT_FAILED
        assert [(each["severity"], each["path"]) for each in found(report, "PKG-017")] == [
            ("error", "audio_cues[0].file"),
            ("error", "audio_cues[1].file"),
        ]

    def test_files_beside_the_package_pass(self, write_package: WritePackage) -> None:
        path = write_package(CUE_FILES, base="kitchen")
        put(path.parent, *CUE_FILES.values())

        _, report, _ = check_at(path, "--files")

        assert found(report, "PKG-017") == []
        assert "PKG-017" in [ran["rule"] for ran in report["ran"]]

    def test_one_missing_file_is_one_error(self, write_package: WritePackage) -> None:
        path = write_package(CUE_FILES, base="kitchen")
        put(path.parent, "bed.wav")

        _, report, _ = check_at(path, "--files")

        assert [each["path"] for each in found(report, "PKG-017")] == ["audio_cues[0].file"]

    def test_a_cue_that_cannot_have_a_file_is_an_error_without_the_flag(
        self, write_package: WritePackage
    ) -> None:
        path = write_package({"audio_cues[0].file": "bed.wav"})

        _, report, _ = check_at(path)

        assert [each["path"] for each in found(report, "PKG-017")] == ["audio_cues[0].file"]

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    @pytest.mark.parametrize("stage", ["brief", "story", "bible", "script", "shots", "audio"])
    def test_a_package_cut_at_any_stage_can_have_its_files_looked_at(
        self, write_cut: WriteCut, base: str, stage: str
    ) -> None:
        _, report, err = check_at(write_cut(stage, base=base), "--stage", stage, "--files")

        assert (err, report["stage"], found(report, "PKG-017")) == ("", stage, [])


class TestTheSongFileIsMeasured:
    @pytest.fixture
    def with_song(self, write_package: WritePackage) -> Path:
        """The harbour example with a song of its own length, whose file is not yet on disk."""
        return write_package({"brief.song": SONG})

    def test_without_the_flag_the_file_is_not_looked_at_and_the_check_says_so(
        self, with_song: Path
    ) -> None:
        _, report, _ = check_at(with_song)

        assert (found(report, "PKG-014"), skipped_for(report, "PKG-014")) == (
            [],
            [NOT_LOOKED_AT_SONG],
        )

    def test_a_song_file_that_is_not_there_is_an_error_at_the_file(self, with_song: Path) -> None:
        status, report, _ = check_at(with_song, "--files")

        assert status == EXIT_FAILED
        assert [(each["severity"], each["path"]) for each in found(report, "PKG-014")] == [
            ("error", "brief.song.file")
        ]

    def test_a_song_of_the_length_the_brief_records_passes(
        self, with_song: Path, fake_ffprobe: FakeFfprobe
    ) -> None:
        put(with_song.parent, "song.wav")
        fake_ffprobe("printf '16.04\\n'")

        _, report, _ = check_at(with_song, "--files")

        assert found(report, "PKG-014") == []
        assert "PKG-014" in [ran["rule"] for ran in report["ran"]]

    def test_a_song_of_another_length_is_an_error_at_the_length(
        self, with_song: Path, fake_ffprobe: FakeFfprobe
    ) -> None:
        put(with_song.parent, "song.wav")
        fake_ffprobe("printf '20.5\\n'")

        _, report, _ = check_at(with_song, "--files")

        [finding] = found(report, "PKG-014")
        assert (finding["severity"], finding["path"]) == ("error", "brief.song.length_s")
        assert finding["message"].startswith("ffprobe measures 20.5 s for the song file 'song.wav'")

    def test_a_file_ffprobe_cannot_read_is_an_error_at_the_file(
        self, with_song: Path, fake_ffprobe: FakeFfprobe
    ) -> None:
        put(with_song.parent, "song.wav")
        fake_ffprobe("echo 'song.wav: Invalid data found' >&2\nexit 1")

        _, report, _ = check_at(with_song, "--files")

        [finding] = found(report, "PKG-014")
        assert finding["path"] == "brief.song.file"
        assert "cannot be read by ffprobe: song.wav: Invalid data found" in finding["message"]

    def test_without_ffprobe_the_check_is_skipped_and_ffprobe_is_named(
        self, with_song: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        put(with_song.parent, "song.wav")
        monkeypatch.setenv("PATH", str(tmp_path / "empty"))

        _, report, _ = check_at(with_song, "--files")

        assert (found(report, "PKG-014"), skipped_for(report, "PKG-014")) == (
            [],
            [
                "the length of the song file was not measured: "
                "ffprobe is not on the PATH of this run"
            ],
        )
