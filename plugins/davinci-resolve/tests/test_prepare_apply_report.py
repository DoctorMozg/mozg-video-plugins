"""What the report of a run keeps of each item, and which plans the applier takes up at all."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from dvrkit.prepare_model import Duck, PlanItem, Skipped, Source
from dvrkit.prepare_plan import PlanSettings
from dvrkit.prepare_select import Candidate, Selection
from dvrkit.prepare_verify import PICTURE, TAGS_LOST
from dvrkit.probe import MediaFacts
from dvrkit.probe_rules import QcFinding
from prepare_docs import (
    CLIPS,
    aac_stem,
    item,
    made_copy,
    made_wav,
    plan_of,
    provider_clip,
    refused_item,
    sound_file,
    unchanged_item,
    wav_recipe,
)
from prepare_fakes import Run, codes, entry

RULES = ["aac_audio", "audio_rate", "audio_streams_dropped"]


@pytest.fixture
def run(tmp_path: Path) -> Run:
    return Run(tmp_path)


def tagged_clip_with_two_sounds() -> MediaFacts:
    return replace(provider_clip(path=CLIPS / "s1.mp4"), audio_streams=2, tags={"AIGC": "kling"})


class TestAPreparedItem:
    def test_it_keeps_what_was_done_what_it_was_and_the_findings_of_the_rules_then_the_check(
        self, run: Run
    ) -> None:
        facts = tagged_clip_with_two_sounds()

        found = entry(run.apply(run.shot("s1", facts)), "s1")

        assert [each.code for each in found.actions] == ["audio_rewrite", "video_copy"]
        assert found.facts_before == facts.as_dict()
        assert codes(found) == [*RULES, TAGS_LOST]


class TestAFailedItem:
    def test_it_keeps_the_findings_of_the_check_and_then_those_of_the_rules(self, run: Run) -> None:
        facts = tagged_clip_with_two_sounds()
        candidate = run.shot("s1", facts)
        run.leaves("s1", replace(made_copy(), video=None, video_streams=0))

        found = entry(run.apply(candidate), "s1")

        assert found.status == "failed"
        assert [each.code for each in found.actions] == ["audio_rewrite", "video_copy"]
        assert found.facts_before == facts.as_dict()
        assert codes(found) == [PICTURE, TAGS_LOST, *RULES]


class TestARefusedItem:
    def vp9(self, run: Run) -> Candidate:
        facts = provider_clip(path=CLIPS / "s1.webm")
        assert facts.video is not None
        return run.shot("s1", replace(facts, video=replace(facts.video, codec="vp9")), "s1.webm")

    def test_it_keeps_the_hash_and_the_facts_of_the_file_and_everything_it_was_told(
        self, run: Run
    ) -> None:
        found = entry(run.apply(self.vp9(run)), "s1")

        assert found.source_sha256 == run.hasher.hash_file(CLIPS / "s1.webm")
        assert found.facts_before is not None
        assert found.facts_before["video"]["codec"] == "vp9"  # type: ignore[index]
        assert codes(found) == ["video_codec", "aac_audio", "audio_rate"]
        assert found.actions == ()

    def test_a_reason_that_is_also_a_finding_of_the_probe_is_said_once(self, run: Run) -> None:
        picture_less = run.shot("s1", sound_file(path=CLIPS / "v1.wav"), "v1.wav")

        found = entry(run.apply(picture_less), "s1")

        assert (found.status, codes(found).count("no_video")) == ("refused", 1)

    def test_a_refusal_that_came_without_a_code_is_called_refused(self, run: Run) -> None:
        plan = plan_of(refused_item("s3", reason_code=None), out=run.out)

        found = entry(run.applier.apply(plan), "s3")

        assert codes(found) == ["refused"]


class TestABed:
    def test_it_keeps_the_dips_it_was_baked_with(self, run: Run) -> None:
        source, target = CLIPS / "v1.wav", run.out / "v1.ducked.wav"
        duck = Duck(((24, 36),), 0, 24)
        bed = item(
            "v1",
            kind="bed",
            source=Source(source, 864044, run.hasher.hash_file(source)),
            recipe=wav_recipe(duck=duck),
            target=target,
            facts=sound_file(path=source),
        )
        run.prober.facts[run.out / "v1.ducked.wav.part"] = made_wav()

        found = entry(run.applier.apply(plan_of(bed, out=run.out)), "v1")

        assert (found.kind, found.status, found.prepared, found.duck) == (
            "bed",
            "prepared",
            target,
            duck,
        )


class TestAnUnchangedItem:
    def test_it_keeps_the_findings_and_the_facts_of_the_probe(self, run: Run) -> None:
        warning = QcFinding("warn", "size_odd", "1281x720 has an odd width")
        plan = plan_of(unchanged_item("s2", findings=(warning,)), out=run.out)

        found = entry(run.applier.apply(plan), "s2")

        assert found.findings == (warning,)
        assert found.facts_before is not None
        assert found.facts_after == found.facts_before


class TestASharingItem:
    def test_it_takes_the_file_of_its_own_owner_and_not_of_another_kind_or_footage(
        self, run: Run
    ) -> None:
        stem = CLIPS / "a.m4a"
        run.prober.facts[stem] = aac_stem(path=stem)
        run.prober.facts[run.out / "a.wav.part"] = made_wav(path=run.out / "a.wav.part")

        report = run.apply(
            run.shot("s0"),
            Candidate("a", "stem", stem),
            run.shot("a", name="footage.mp4"),
            run.shot("b", name="footage.mp4"),
        )

        user = next(each for each in report.items if (each.kind, each.key) == ("shot", "b"))
        assert (user.shares, user.prepared) == ("a", run.out / "a.mov")

    def test_two_sound_entries_on_one_file_share_one_wav(self, run: Run) -> None:
        stem = CLIPS / "v.m4a"
        run.prober.facts[stem] = aac_stem(path=stem)
        run.prober.facts[run.out / "v1.wav.part"] = made_wav(path=run.out / "v1.wav.part")

        report = run.apply(Candidate("v1", "stem", stem), Candidate("v2", "stem", stem))

        second = entry(report, "v2")
        assert (second.status, second.shares, second.prepared) == (
            "prepared",
            "v1",
            run.out / "v1.wav",
        )
        assert len(run.converter.calls) == 1


class TestTheHeader:
    def test_the_report_keeps_the_silence_the_rate_and_the_entries_left_out(self, run: Run) -> None:
        selection = Selection(
            candidates=(run.shot("s1"),),
            audio_rate=44100,
            skipped=(Skipped("notes.txt", "not a media file"),),
        )
        plan = run.planner.plan(selection, PlanSettings(run.out, silence="leave"))

        report = run.applier.apply(plan)

        assert (report.silence, report.audio_rate, [each.key for each in report.skipped]) == (
            "leave",
            44100,
            ["notes.txt"],
        )


class TestAPlanThatCannotBeRunWhole:
    @pytest.mark.parametrize(
        "items",
        [
            pytest.param((item("s2", shares="s1"),), id="no owner at all"),
            pytest.param((item("s2", shares="s1"), item("s1")), id="owner comes later"),
            pytest.param((item("s1", kind="stem"), item("s2", shares="s1")), id="owner of a kind"),
            pytest.param((refused_item("s1"), item("s2", shares="s1")), id="owner refused"),
        ],
    )
    def test_a_sharer_without_an_owner_before_it_is_refused_before_anything_is_made(
        self, run: Run, items: tuple[PlanItem, ...]
    ) -> None:
        plan = plan_of(*items, out=run.out)

        with pytest.raises(ValueError, match="item 's2' shares 's1', which the plan does not make"):
            run.applier.apply(plan)

        assert not run.out.exists()

    def test_every_blocker_is_named_and_they_are_told_apart(self, run: Run) -> None:
        run.out.mkdir()
        (run.out / "s1.mov").write_bytes(b"theirs")
        (run.out / "prepare_report.json").write_text("theirs", encoding="utf-8")
        plan = run.plan(run.shot("s1"))

        with pytest.raises(ValueError, match=r"never overwrites a file; .*prepare_report\.json"):
            run.applier.apply(plan)
