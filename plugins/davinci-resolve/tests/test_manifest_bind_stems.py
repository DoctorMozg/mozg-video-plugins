"""dvr-manifest bind, the stems: the join to the ledger, the take that counts, what is written."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path

import pytest
from bind_docs import MEASURED_S, entry_of
from bind_stems import StemBench, Take
from dvrkit.manifest import SCHEMA_PATH
from dvrkit.manifest_bind_judge import Evidence
from dvrkit.manifest_bind_shot import STALE_REASON
from dvrkit.manifest_bind_stems import STEM_KEYS, BuiltStem, StemJoin, StemWriter
from dvrkit.probe import AudioFacts
from ledger_docs import Doc
from manifest_docs import fake_sha256, stem
from probe_docs import healthy_audio, healthy_media

SKELETON_STEMS = [
    stem("narration_s01"),
    stem("bed", kind="music"),
    stem("door", kind="sfx"),
    stem("rain", kind="ambience"),
    stem("sound", kind="native"),
]


def exactly(message: str) -> str:
    return f"^{re.escape(message)}$"


def sha_of(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


@pytest.fixture
def bench(tmp_path: Path) -> StemBench:
    folder = tmp_path / "out"
    folder.mkdir()
    return StemBench(folder)


@pytest.fixture
def join() -> StemJoin:
    return StemJoin.of(SKELETON_STEMS)


class TestTheJoin:
    def test_a_narration_line_joins_the_voice_stem_of_its_id(self, join: StemJoin) -> None:
        entry = entry_of(shot_id=None, narration_id="narration_s01")

        assert join.stems_of(entry) == ("narration_s01",)

    @pytest.mark.parametrize("cue_id", ["bed", "door", "rain"])
    def test_a_cue_joins_the_music_sfx_or_ambience_stem_of_its_id(
        self, join: StemJoin, cue_id: str
    ) -> None:
        assert join.stems_of(entry_of(shot_id=None, cue_id=cue_id)) == (cue_id,)

    def test_a_narration_id_and_a_cue_id_are_not_the_same_key(self, join: StemJoin) -> None:
        assert join.stems_of(entry_of(shot_id=None, narration_id="bed")) == ()
        assert join.stems_of(entry_of(shot_id=None, cue_id="narration_s01")) == ()

    def test_a_native_stem_is_made_by_no_request_and_joins_nothing(self, join: StemJoin) -> None:
        assert join.stems_of(entry_of(shot_id=None, cue_id="sound")) == ()
        assert join.stems_of(entry_of(shot_id=None, narration_id="sound")) == ()

    def test_an_entry_that_names_a_line_and_a_cue_belongs_to_both_stems(
        self, join: StemJoin
    ) -> None:
        entry = entry_of(shot_id=None, narration_id="narration_s01", cue_id="bed")

        assert join.stems_of(entry) == ("narration_s01", "bed")

    def test_an_entry_that_names_nothing_the_skeleton_has_belongs_to_no_stem(
        self, join: StemJoin
    ) -> None:
        assert join.stems_of(entry_of(shot_id=None, narration_id="ghost")) == ()
        assert join.stems_of(entry_of(shot_id="s1")) == ()

    def test_a_skeleton_without_stems_joins_nothing(self) -> None:
        entry = entry_of(shot_id=None, narration_id="narration_s01")

        assert StemJoin.of(()).stems_of(entry) == ()

    @pytest.mark.parametrize(
        ("narration_id", "cue_id", "reason"),
        [
            ("n1", None, "names narration 'n1', which the skeleton has no voice stem for"),
            (
                None,
                "c1",
                "names cue 'c1', which the skeleton has no music, sfx or ambience stem for",
            ),
            (
                "n1",
                "c1",
                "names narration 'n1', which the skeleton has no voice stem for; "
                "names cue 'c1', which the skeleton has no music, sfx or ambience stem for",
            ),
        ],
        ids=["a line", "a cue", "both"],
    )
    def test_the_reason_names_what_the_entry_asked_for(
        self, narration_id: str | None, cue_id: str | None, reason: str
    ) -> None:
        entry = entry_of(shot_id=None, narration_id=narration_id, cue_id=cue_id)

        assert StemJoin.of(()).why_none(entry) == reason


class TestADeliveredStem:
    def test_a_voice_takes_the_file_its_hash_its_status_and_its_measured_length(
        self, bench: StemBench
    ) -> None:
        planned = stem("v1", shot_id="s1", offset_s=0.4, duration_s=3.2, voice={"text": "Hi."})

        built = bench.write(planned, Take("v1.wav"))

        assert (built.status, built.reason) == ("ok", None)
        assert built.over(planned) == {
            "stem_id": "v1",
            "kind": "voice",
            "status": "ok",
            "file": "v1.wav",
            "sha256": sha_of("v1.wav"),
            "shot_id": "s1",
            "offset_s": 0.4,
            "duration_s": MEASURED_S,
            "voice": {"text": "Hi."},
        }

    def test_the_members_come_in_the_order_the_schema_lists_them(self, bench: StemBench) -> None:
        planned = stem("v1", voice={"text": "Hi."}, lip_sync=True, shot_id="s1", note="n")

        document = bench.written(planned, Take("v1.wav"))

        assert list(document) == [
            "stem_id",
            "kind",
            "status",
            "file",
            "sha256",
            "shot_id",
            "duration_s",
            "lip_sync",
            "voice",
            "note",
        ]

    def test_the_order_is_the_one_of_the_schema(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

        assert list(STEM_KEYS) == list(schema["$defs"]["stem"]["properties"])

    def test_every_other_member_of_the_skeleton_is_kept(self, bench: StemBench) -> None:
        planned = stem(
            "v1",
            shot_id="s1",
            offset_s=1.5,
            gain_db=-3,
            duck_priority=0,
            lip_sync=True,
            voice={"speaker_id": "anna", "text": "Hi.", "alignment_file": "v1.json"},
            note="lip-synced",
        )

        document = bench.written(planned, Take("v1.wav"))

        found = ("status", "file", "sha256", "duration_s")
        assert {k: v for k, v in document.items() if k not in found} == {
            k: v for k, v in planned.items() if k != "status"
        }

    def test_a_voice_whose_plan_was_a_guess_takes_the_length_it_really_has(
        self, bench: StemBench
    ) -> None:
        longer = healthy_media(audio=healthy_audio(duration_s=4.1), duration_s=4.1)

        document = bench.written(stem("v1", duration_s=3.2), Take("v1.wav", facts=longer))

        assert document["duration_s"] == 4.1

    @pytest.mark.parametrize("kind", ["music", "sfx", "ambience"])
    def test_a_cue_keeps_the_length_the_edit_asked_for(self, bench: StemBench, kind: str) -> None:
        document = bench.written(stem("c1", kind=kind, duration_s=16), Take("c1.wav"))

        assert document["duration_s"] == 16

    @pytest.mark.parametrize("kind", ["voice", "music", "sfx", "ambience"])
    def test_a_stem_with_no_planned_length_takes_the_measured_one(
        self, bench: StemBench, kind: str
    ) -> None:
        document = bench.written(stem("c1", kind=kind), Take("c1.wav"))

        assert document["duration_s"] == MEASURED_S

    def test_a_length_the_file_does_not_state_leaves_the_plan_alone(self, bench: StemBench) -> None:
        unstated = healthy_media(audio=healthy_audio(duration_s=None), duration_s=None)

        document = bench.written(stem("v1", duration_s=3.2), Take("v1.wav", facts=unstated))

        assert document["duration_s"] == 3.2

    def test_the_container_says_how_long_when_the_sound_stream_does_not(
        self, bench: StemBench
    ) -> None:
        facts = healthy_media(audio=AudioFacts(codec="mp3", sample_rate=44100), duration_s=7.25)

        document = bench.written(stem("v1"), Take("v1.mp3", facts=facts))

        assert document["duration_s"] == 7.25

    def test_a_path_below_the_manifest_folder_is_written_relative_to_it(
        self, bench: StemBench
    ) -> None:
        document = bench.written(stem("v1"), Take("audio/v1.wav"))

        assert document["file"] == "audio/v1.wav"

    def test_a_file_that_the_skeleton_already_named_is_replaced_by_the_delivered_one(
        self, bench: StemBench
    ) -> None:
        old = stem("v1", status="ok", file="old.wav", sha256=fake_sha256("9"))

        document = bench.written(old, Take("new.wav"))

        assert (document["file"], document["sha256"]) == ("new.wav", sha_of("new.wav"))

    def test_a_fetched_file_counts_and_the_log_says_nobody_verified_it(
        self, bench: StemBench, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="dvrkit.manifest_bind_stems"):
            built = bench.write(stem("v1"), Take("v1.wav", state="fetched"))

        assert built.status == "ok"
        (record,) = caplog.records
        assert record.getMessage().startswith("stem 'v1': the ledger says fetched, not verified")

    def test_a_stem_the_skeleton_calls_stale_stays_stale(self, bench: StemBench) -> None:
        built = bench.write(stem("v1", status="stale"), Take("v1.wav"))

        assert (built.status, built.reason) == ("stale", STALE_REASON)
        assert built.found is not None
        assert built.found["status"] == "stale"


class TestTheTakeThatCounts:
    def test_the_newest_attempt_that_plays_counts(self, bench: StemBench) -> None:
        document = bench.written(stem("v1"), Take("a1.wav", attempt=1), Take("a2.wav", attempt=2))

        assert document["file"] == "a2.wav"

    def test_a_newer_attempt_without_sound_yields_to_an_older_one_that_has_it(
        self, bench: StemBench
    ) -> None:
        silent = healthy_media(audio=None, audio_streams=0)

        built = bench.write(
            stem("v1"), Take("a1.wav", attempt=1), Take("a2.mp4", attempt=2, facts=silent)
        )

        assert built.status == "ok"
        assert built.found is not None
        assert built.found["file"] == "a1.wav"

    def test_a_newer_attempt_that_failed_yields_to_an_older_one_that_was_delivered(
        self, bench: StemBench
    ) -> None:
        built = bench.write(
            stem("v1"), Take("a1.wav", attempt=1), Take(None, state="failed", attempt=2)
        )

        assert built.found is not None
        assert built.found["file"] == "a1.wav"

    def test_two_files_for_one_attempt_refuse_the_stem_and_name_them(
        self, bench: StemBench
    ) -> None:
        built = bench.write(stem("v1"), Take("a.wav"), Take("b.wav"))

        assert built.status == "refused"
        assert built.reason == "two files bind to attempt 1: 'a.wav' and 'b.wav'"


class TestAStemThatIsNotInOrder:
    @pytest.mark.parametrize(
        ("take", "status", "reason"),
        [
            (Take(None, state="pending"), "missing", "the ledger says pending, not fetched yet"),
            (Take(None, state="failed"), "missing", "the ledger says failed"),
            (Take(None, state="verified"), "missing", "the ledger says verified but lists no file"),
            (
                Take(None, state="refused", error_kind="content_policy"),
                "refused",
                "the provider refused the request, with error kind 'content_policy' in the ledger",
            ),
        ],
        ids=["waiting", "ended", "delivered without a file", "refused by the provider"],
    )
    def test_the_ledger_alone_gives_the_status_and_the_reason(
        self, bench: StemBench, take: Take, status: str, reason: str
    ) -> None:
        built = bench.write(stem("v1"), take)

        assert (built.status, built.reason) == (status, reason)

    def test_a_file_without_a_sound_stream_is_refused_and_still_named(
        self, bench: StemBench
    ) -> None:
        silent = healthy_media(audio=None, audio_streams=0)

        built = bench.write(stem("v1", duration_s=3.2), Take("v1.mp4", facts=silent))

        assert built.status == "refused"
        assert built.reason == (
            "the probe fails the file (audio_missing): the file has no sound stream"
        )
        assert built.found == {"status": "refused", "file": "v1.mp4", "sha256": sha_of("v1.mp4")}

    def test_a_file_a_picture_only_holds_gets_no_length(self, bench: StemBench) -> None:
        silent = healthy_media(audio=None, audio_streams=0, duration_s=9.0)

        document = bench.written(stem("v1", duration_s=3.2), Take("v1.mp4", facts=silent))

        assert document["duration_s"] == 3.2

    def test_a_stem_the_ledger_failed_loses_the_file_the_skeleton_had_named(
        self, bench: StemBench
    ) -> None:
        old = stem("v1", status="ok", file="old.wav", sha256=fake_sha256("9"))

        document = bench.written(old, Take(None, state="failed"))

        assert document["status"] == "missing"
        assert "file" not in document
        assert "sha256" not in document


class TestAStemNothingWasFoundFor:
    @pytest.mark.parametrize("status", ["planned", "ok"])
    def test_a_planned_or_bound_stem_stays_as_it_is_and_needs_no_attention(
        self, bench: StemBench, status: str
    ) -> None:
        planned = stem("v1", status=status, file="v1.wav", sha256=fake_sha256("9"))

        built = bench.write(planned)

        assert (built.status, built.reason, built.found) == (status, None, None)
        assert built.over(planned) == planned

    @pytest.mark.parametrize("status", ["missing", "refused", "stale"])
    def test_any_other_status_is_reported_as_the_skeleton_has_it(
        self, bench: StemBench, status: str
    ) -> None:
        built = bench.write(stem("v1", status=status))

        assert built.status == status
        assert built.reason == f"the skeleton says {status}, and nothing was found to change that"

    def test_the_stem_of_the_skeleton_is_copied_and_not_changed(self, bench: StemBench) -> None:
        planned = stem("v1", voice={"text": "Hi."})

        copy = bench.write(planned).over(planned)
        copy["status"] = "ok"

        assert planned["status"] == "planned"


class TestTheCalls:
    def test_the_writer_wants_a_judge_and_a_book(self, bench: StemBench) -> None:
        with pytest.raises(ValueError, match=exactly("judge must be a ShotJudge, got 'j'")):
            StemWriter("j", bench.book)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=exactly("book must be a PathBook, got 'b'")):
            StemWriter(bench.judge, "b")  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("args", "message"),
        [
            (("x", Evidence()), "stem must be an object, got 'x'"),
            (({"kind": "voice"}, Evidence()), "stem_id must be a non-empty text, got None"),
            (({"stem_id": "v1"}, None), "evidence must be an Evidence, got None"),
        ],
    )
    def test_wrong_arguments_are_refused_by_name(
        self, bench: StemBench, args: tuple[object, ...], message: str
    ) -> None:
        with pytest.raises(ValueError, match=exactly(message)):
            bench.writer.write(*args)  # type: ignore[arg-type]

    def test_a_built_stem_needs_an_id_and_a_status(self) -> None:
        with pytest.raises(ValueError, match="stem_id"):
            BuiltStem("", "ok")
        with pytest.raises(ValueError, match="status"):
            BuiltStem("v1", " ")

    def test_what_bind_found_is_laid_over_a_stem_whatever_its_members(self) -> None:
        found: Doc = {"status": "ok", "file": "v1.wav", "sha256": fake_sha256("1")}

        document = BuiltStem("v1", "ok", found).over({"stem_id": "v1", "kind": "music"})

        assert document == {"stem_id": "v1", "kind": "music", **found}
