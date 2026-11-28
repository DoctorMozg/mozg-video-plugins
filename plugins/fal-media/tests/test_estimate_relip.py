"""The money kept for relips: which takes keep one, its price, the chain bound, the text."""

from __future__ import annotations

import io
import json
import logging
from datetime import date
from pathlib import Path

import pytest
from fal_model_docs import document, fact_entry
from fal_plan_docs import parsed, plan, plate, request, voice
from fal_price_docs import lipsync_facts, toy_models
from falkit.cli import build_parser, execute
from falkit.estimate import Estimator
from falkit.estimate_cli import EstimateCommand
from falkit.estimate_relip import RELIP_ENDPOINT, relip_price, relip_reserve, voice_input
from falkit.estimate_render import Totals, plan_document, plan_text, relip_text, total_text
from falkit.estimate_reserve import RelipLine, RelipReserve
from falkit.models import Models
from falkit.plan_model import Plan

H3 = "minimax/h3-max/image-to-video"
LINE = "@ref:line"
# fal-ai/sync-lipsync/v2/pro: $5 a started minute, and the worst case adds 5 %.
ONE_MINUTE = 5.25
NATIVE = "shot: its speech is the take's own sound, so it cannot be relipped"


def speaker(name: str = "Mara", **changes: object) -> dict[str, object]:
    return {"name": name, "speaks": True, "voice": LINE} | changes


def take(step_id: str = "shot", *people: dict[str, object], **inputs: object) -> dict[str, object]:
    """An H3 Max take from the plate whose soundtrack is the line, unless `inputs` say otherwise."""
    body = {"prompt": "she says good morning", "image_url": "@ref:plate", "target_audio_url": LINE}
    return request(
        id=step_id,
        endpoint=H3,
        input={key: value for key, value in (body | inputs).items() if value is not None},
        depends_on=["plate", "line"],
        shows={"people": list(people) if people else [speaker()]},
    )


def redraw_of(root: str, number: int) -> dict[str, object]:
    return take(f"{root}-redraw{number}") | {"redraws": root}


def repair_of(target: str, kind: str = "relip", step_id: str | None = None) -> dict[str, object]:
    """A relip as `judge relip` writes it: the take's lips synced again to its voice."""
    return request(
        id=step_id or f"{target}-{kind}1",
        endpoint=RELIP_ENDPOINT,
        input={"video_url": f"@ref:{target}", "audio_url": LINE},
        depends_on=[target, "line"],
        shows={"people": [speaker()]},
        repairs={"kind": kind, "of": target},
    )


def plan_with(*requests: dict[str, object]) -> Plan:
    return parsed(plan(plate(), voice(id="line"), *requests, contract_version="0.8.0"))


def reserve_of(*requests: dict[str, object]) -> RelipReserve:
    return relip_reserve(plan_with(*requests), Models.load())


def kept_for(*requests: dict[str, object]) -> list[str]:
    return [line.request for line in reserve_of(*requests).lines]


def lips_models(rate: float) -> Models:
    entry = {
        "kind": "video",
        "pricing": "lipsync",
        "endpoints": {RELIP_ENDPOINT: {"sync_ok": False}},
        "facts": {"usd_per_minute": fact_entry(value=rate, verified_on="2026-11-05")},
    }
    return Models.parse(document(models={"lips": entry}))


class TestWhichTakesKeepARelip:
    def test_a_speaking_take_that_holds_its_voice_keeps_one_started_minute(self) -> None:
        reserve = reserve_of(take())

        assert reserve.lines == (RelipLine("shot", ONE_MINUTE),)
        assert (reserve.relips, reserve.usd, reserve.notes) == (1, ONE_MINUTE, ())

    def test_every_speaking_take_keeps_its_own(self) -> None:
        reserve = reserve_of(take("a"), take("b"), take("c"))

        assert [line.request for line in reserve.lines] == ["a", "b", "c"]
        assert reserve.usd == pytest.approx(3 * ONE_MINUTE)

    @pytest.mark.parametrize(
        "person",
        [speaker(speaks=False), {"name": "Mara", "voice": LINE}],
        ids=["silent", "not said"],
    )
    def test_a_take_whose_people_do_not_speak_keeps_none(self, person: dict[str, object]) -> None:
        assert reserve_of(take("shot", person)) == RelipReserve()

    def test_a_take_that_shows_nobody_keeps_none(self) -> None:
        assert reserve_of(take() | {"shows": {"people": []}}) == RelipReserve()

    def test_a_take_whose_shows_name_no_people_keeps_none(self) -> None:
        assert reserve_of(take() | {"shows": {"palette": "colour"}}) == RelipReserve()

    def test_a_take_without_shows_keeps_none(self) -> None:
        bare = take()
        del bare["shows"]

        assert reserve_of(bare) == RelipReserve()

    def test_only_a_take_is_relipped(self) -> None:
        still = plate(
            id="still",
            input={"prompt": "Mara speaks", "target_audio_url": LINE},
            shows={"people": [speaker()]},
        )

        assert kept_for(still) == []

    def test_one_speaker_among_others_is_enough(self) -> None:
        crowd = take("shot", {"name": "Ivo"}, speaker(), {"name": "Lea", "speaks": False})

        assert kept_for(crowd) == ["shot"]

    def test_a_plan_with_no_take_keeps_nothing(self) -> None:
        reserve = reserve_of()

        assert (reserve, reserve.usd, reserve.relips) == (RelipReserve(), 0, 0)


class TestTheVoiceInput:
    def test_native_speech_keeps_none_and_says_why(self) -> None:
        reserve = reserve_of(take(target_audio_url=None))

        assert (reserve.lines, reserve.notes) == ((), (NATIVE,))

    def test_a_speaker_without_a_voice_has_none_to_sync_to(self) -> None:
        reserve = reserve_of(take("shot", {"name": "Mara", "speaks": True}))

        assert reserve.notes == (NATIVE,)

    def test_the_voice_of_someone_who_does_not_speak_is_not_theirs(self) -> None:
        quiet = take("shot", speaker(voice="@ref:other"), {"name": "Ivo", "voice": LINE})

        assert reserve_of(quiet).notes == (NATIVE,)

    def test_a_voice_in_a_field_that_takes_no_sound_is_no_voice_input(self) -> None:
        pictured = take(target_audio_url=None, end_image_url=LINE)

        assert reserve_of(pictured).notes == (NATIVE,)

    def test_a_voice_among_references_is_not_the_take_s_sound(self) -> None:
        referenced = take(target_audio_url=None, reference_audio_urls=[LINE])

        assert reserve_of(referenced).notes == (NATIVE,)

    def test_the_voice_input_is_the_text_the_take_holds(self) -> None:
        [_, _, step] = plan_with(take(target_audio_url=LINE)).steps

        assert voice_input(step) == LINE

    def test_a_trimmed_file_of_the_line_is_the_voice_the_take_holds(self) -> None:
        cut = "@file:voice/trimmed/line_a_1-t1.wav"
        [_, _, step] = plan_with(take(target_audio_url=cut)).steps

        assert voice_input(step) == cut
        assert reserve_of(take(target_audio_url=cut)).lines == (RelipLine("shot", ONE_MINUTE),)

    def test_a_file_in_a_voice_field_is_no_voice_when_nobody_with_a_voice_speaks(self) -> None:
        mute = take("shot", {"name": "Mara", "speaks": True}, target_audio_url="@file:cut.wav")

        assert reserve_of(mute).notes == (NATIVE,)

    def test_a_file_in_a_field_that_takes_no_sound_is_no_voice_input(self) -> None:
        pictured = take(target_audio_url=None, end_image_url="@file:end.png")

        assert reserve_of(pictured).notes == (NATIVE,)

    def test_a_take_without_one_has_none(self) -> None:
        [_, _, step] = plan_with(take(target_audio_url=None)).steps

        assert voice_input(step) is None

    def test_native_speech_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="falkit.estimate_relip")

        reserve_of(take(target_audio_url=None))

        assert [record.getMessage() for record in caplog.records] == [
            "no relip is kept for shot: its speech is the take's own sound"
        ]


class TestChains:
    def test_a_redraw_shares_the_relip_of_its_root(self) -> None:
        assert kept_for(take(), redraw_of("shot", 1)) == ["shot"]

    def test_a_relip_already_in_the_plan_is_priced_as_a_request_and_keeps_none(self) -> None:
        assert reserve_of(take(), repair_of("shot")) == RelipReserve()

    def test_a_relip_of_a_redraw_counts_for_the_whole_chain(self) -> None:
        assert kept_for(take(), redraw_of("shot", 1), repair_of("shot-redraw1")) == []

    def test_a_relip_of_another_take_takes_nothing_from_this_one(self) -> None:
        assert kept_for(take("a"), take("b"), repair_of("a")) == ["b"]

    @pytest.mark.parametrize("kind", ["insert", "extend"])
    def test_an_insert_or_extension_leaves_the_relip_kept(self, kind: str) -> None:
        assert kept_for(take(), repair_of("shot", kind)) == ["shot"]


class TestPrice:
    def test_one_relip_costs_a_started_minute_and_the_margin(self) -> None:
        assert relip_price(Models.load()) == pytest.approx(ONE_MINUTE)

    def test_the_rate_comes_from_the_data(self) -> None:
        assert relip_price(lips_models(3.0)) == pytest.approx(3.15)

    def test_the_reserve_holds_the_price_of_the_data(self) -> None:
        reserve = relip_reserve(plan_with(take("a"), take("b")), lips_models(3.0))

        assert reserve.lines == (RelipLine("a", 3.15), RelipLine("b", 3.15))

    def test_without_a_lip_sync_price_each_take_says_so(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate_relip")
        models = toy_models("video", "lipsync", lipsync_facts())

        reserve = relip_reserve(plan_with(take("a"), take("b", target_audio_url=None)), models)

        assert reserve.lines == ()
        assert reserve.notes[0] == "b: its speech is the take's own sound, so it cannot be relipped"
        assert reserve.notes[1].startswith("a: its relip cannot be priced (")
        assert RELIP_ENDPOINT in reserve.notes[1]
        assert [record.getMessage() for record in caplog.records][-1].startswith(
            "the relips of 1 takes cannot be priced: "
        )


class TestText:
    def test_the_line_names_the_relips_and_their_price(self) -> None:
        assert relip_text(RelipReserve((RelipLine("shot", ONE_MINUTE),))) == (
            "relips       up to 1 relip, one a speaking take: $5.25 in the worst case\n"
        )

    def test_several_relips_are_counted_in_the_plural(self) -> None:
        reserve = RelipReserve((RelipLine("a", ONE_MINUTE), RelipLine("b", ONE_MINUTE)))

        assert relip_text(reserve).startswith("relips       up to 2 relips, one a speaking take: ")
        assert "$10.50 in the worst case" in relip_text(reserve)

    def test_the_notes_follow_the_line(self) -> None:
        assert relip_text(RelipReserve((), (NATIVE,))) == f"  note: {NATIVE}\n"

    def test_nothing_kept_prints_nothing(self) -> None:
        assert relip_text(RelipReserve()) == ""

    def test_the_relips_count_in_the_worst_case_of_the_total(self) -> None:
        totals = Totals(requests=2, priced=2, expected_usd=1.0, worst_case_usd=1.05)

        assert total_text(totals, relip_usd=ONE_MINUTE) == (
            "total of 2 requests: expected $1.00, worst case $6.30 (relips included)\n"
        )

    def test_every_reserve_is_named_in_the_total(self) -> None:
        totals = Totals(requests=1, priced=1, expected_usd=1.0, worst_case_usd=1.05)

        assert total_text(totals, 0.5, 0.25, ONE_MINUTE).endswith(
            "worst case $7.05 (judge fixes, redraws and relips included)\n"
        )

    def test_the_plan_text_shows_the_relips_before_the_total(self) -> None:
        shown = plan_text([], relips=RelipReserve((RelipLine("shot", ONE_MINUTE),)))

        assert shown == (
            "relips       up to 1 relip, one a speaking take: $5.25 in the worst case\n"
            "\n"
            "total of 0 requests: expected $0.00, worst case $5.25 (relips included)\n"
        )


class TestDocument:
    def test_the_relips_are_listed_and_counted_in_the_reserves(self) -> None:
        reserve = RelipReserve((RelipLine("shot", ONE_MINUTE),), (NATIVE,))

        found = plan_document("plan.json", [], relips=reserve)

        assert found["relips"] == {
            "relips": 1,
            "usd": ONE_MINUTE,
            "takes": [{"request": "shot", "relip_usd": ONE_MINUTE}],
            "notes": [NATIVE],
        }
        total = found["total"]
        assert isinstance(total, dict)
        assert total["relips_usd"] == ONE_MINUTE
        assert total["worst_case_with_reserves_usd"] == ONE_MINUTE

    def test_no_relip_reserve_leaves_its_keys_out(self) -> None:
        found = plan_document("plan.json", [])

        assert "relips" not in found
        assert found["total"] == {
            "requests": 0,
            "priced": 0,
            "unpriced": 0,
            "expected_usd": 0.0,
            "worst_case_usd": 0.0,
        }


class TestTheCommand:
    def test_estimating_a_plan_keeps_a_relip_for_its_speaking_take(self, tmp_path: Path) -> None:
        path = tmp_path / "plan.json"
        path.write_text(
            json.dumps(plan(plate(), voice(id="line"), take(), contract_version="0.8.0"))
        )
        command = EstimateCommand(lambda: Estimator(Models.load(), lambda: date(2026, 11, 5)))
        args = build_parser([command]).parse_args(["estimate", "--plan", str(path), "--json"])
        out, err = io.StringIO(), io.StringIO()

        execute(command, args, out, err)

        document = json.loads(out.getvalue())
        assert document["relips"]["takes"] == [{"request": "shot", "relip_usd": ONE_MINUTE}]
        total = document["total"]
        assert total["worst_case_with_reserves_usd"] == pytest.approx(
            total["worst_case_usd"] + total["judge_fixes_usd"] + total["redraws_usd"] + ONE_MINUTE
        )
