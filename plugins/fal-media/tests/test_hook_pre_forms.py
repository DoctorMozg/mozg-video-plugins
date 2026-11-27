"""The guard refuses a billable call whose input still holds a plan form (plain text to fal)."""

from __future__ import annotations

import pytest
from fal_hook_docs import VIDEO, input_of, speech_call, tool_call, video_call
from fal_ledger_docs import (
    NOON,
    PutRaw,
    PutRows,
    budget_row,
    denied_rules,
    failed_call,
    readable_rows,
    rows_of,
)
from falkit.hook_io import ToolCall
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger
from falkit.request_hash import input_sha256

FORMS = [
    "@ref:s01",
    "@tail:s01:3",
    "@file:plates/hero.png",
    "@slice:songs/song.wav:12.5:20.5",
    "@part:s01:0.5:4",
    "@frame:s01:2.5",
    "@frame:s01:0",
    "@frame:s01",
]


def with_value(value: object, field: str = "image_url", tool: str = "submit_job") -> ToolCall:
    """The standard clip call with one more field in its input."""
    call = video_call(tool)
    input_of(call)[field] = value
    return call


@pytest.fixture
def funded(put_rows: PutRows) -> None:
    put_rows(budget_row())


@pytest.fixture
def five_denials(guard: PreGuard) -> list[str]:
    """The rules of five calls in a row that each held a form: more than the breaker's strikes."""
    calls = [video_call(tool_use_id=f"toolu_f{n}", image_url="@ref:s01") for n in range(5)]
    return [guard.judge(call).rule for call in calls]


class TestAFormThatNeverResolved:
    @pytest.mark.usefixtures("funded")
    @pytest.mark.parametrize("tool", ["run_model", "submit_job"])
    @pytest.mark.parametrize("form", FORMS)
    def test_a_value_that_starts_with_a_mark_is_denied_by_either_billable_tool(
        self, guard: PreGuard, tool: str, form: str
    ) -> None:
        verdict = guard.judge(with_value(form, tool=tool))

        assert (verdict.decision, verdict.rule) == ("deny", "unresolved_form")

    @pytest.mark.usefixtures("funded")
    @pytest.mark.parametrize("form", FORMS)
    def test_an_element_of_a_list_is_denied_too(self, guard: PreGuard, form: str) -> None:
        verdict = guard.judge(with_value(["https://v3.fal.media/files/a.png", form], "image_urls"))

        assert verdict.rule == "unresolved_form"
        assert f"input/image_urls[1] ('{form}')" in verdict.reason

    @pytest.mark.usefixtures("funded")
    def test_a_value_deep_in_an_object_is_denied(self, guard: PreGuard) -> None:
        verdict = guard.judge(with_value({"frames": [{"url": "@ref:s01"}]}, "extra"))

        assert "input/extra/frames[0]/url ('@ref:s01')" in verdict.reason

    @pytest.mark.usefixtures("funded")
    def test_a_form_in_a_text_field_is_denied_when_it_starts_the_text(
        self, guard: PreGuard
    ) -> None:
        verdict = guard.judge(video_call(prompt="@ref:s01 sits on a chair"))

        assert (verdict.decision, verdict.rule) == ("deny", "unresolved_form")

    @pytest.mark.usefixtures("funded")
    def test_a_form_in_other_letters_is_denied_and_named_as_written(self, guard: PreGuard) -> None:
        verdict = guard.judge(with_value("@file:кадры/ключ.png"))

        assert verdict.rule == "unresolved_form"
        assert "('@file:кадры/ключ.png')" in verdict.reason

    @pytest.mark.usefixtures("funded")
    def test_the_speech_endpoint_is_guarded_the_same_way(self, guard: PreGuard) -> None:
        verdict = guard.judge(speech_call(text="@ref:s01"))

        assert (verdict.decision, verdict.rule) == ("deny", "unresolved_form")


class TestWhatTheDenialSays:
    @pytest.mark.usefixtures("funded")
    def test_it_names_the_place_the_text_and_the_command_that_resolves_the_plan(
        self, guard: PreGuard
    ) -> None:
        verdict = guard.judge(with_value("@ref:s01"))

        assert verdict.reason == (
            "The input holds a plan form that was never resolved, so fal would get it as plain "
            "text: input/image_url ('@ref:s01'). A plan form is resolved by falkit, never by "
            "hand: run `falkit plan next PLAN` and send the input it prints, unchanged (for a "
            "local file it names the upload to make first). Nothing was reserved."
        )

    @pytest.mark.usefixtures("funded")
    def test_several_forms_are_counted_and_the_first_three_listed(self, guard: PreGuard) -> None:
        call = video_call(image_urls=["@ref:a", "@ref:b", "@ref:c", "@ref:d", "@file:e.png"])

        verdict = guard.judge(call)

        assert verdict.reason.startswith("The input holds 5 plan forms that were never resolved")
        assert "input/image_urls[2] ('@ref:c') and 2 more." in verdict.reason
        assert "@ref:d" not in verdict.reason


class TestNothingIsReserved:
    @pytest.mark.usefixtures("funded")
    def test_the_ledger_gets_one_denied_row_and_no_reservation(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        guard.judge(with_value("@ref:s01"))

        assert [row.kind for row in readable_rows(ledger.path)] == ["budget", "denied"]
        assert ledger.snapshot().entries == {}

    @pytest.mark.usefixtures("funded")
    def test_the_denied_row_names_the_rule_the_endpoint_and_the_input(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        call = with_value("@ref:s01")

        guard.judge(call)

        denied = rows_of(ledger.path)[-1]
        assert denied.text("rule") == "unresolved_form"
        assert denied.text("endpoint") == VIDEO
        assert denied.text("input_sha256") == input_sha256(input_of(call))
        assert denied.text("tool_use_id") == "toolu_1"

    @pytest.mark.usefixtures("funded")
    def test_a_denial_is_no_breaker_strike_and_the_resolved_call_goes_through(
        self, guard: PreGuard, five_denials: list[str]
    ) -> None:
        resolved = video_call(tool_use_id="toolu_ok", image_url="https://v3.fal.media/files/a.png")

        assert five_denials == ["unresolved_form"] * 5
        assert guard.judge(resolved).decision == "allow"


class TestWhatIsNoForm:
    @pytest.mark.usefixtures("funded")
    @pytest.mark.parametrize(
        "text",
        [
            "a street as @ref:s01 shows it",
            "see @file:a.png",
            "mail me @tail:3",
            "cut @slice:song.wav:1:2 from the song",
            "@SLICE:song.wav:1:2",
            "@slice",
            "open on @frame:s01:2",
            "@FRAME:s01:2",
            "@frame",
            " @ref:s01",
            "@REF:s01",
            "@ref",
            "ref:s01",
            "@@ref:s01",
            "https://example.com/@ref:s01",
            "",
        ],
    )
    def test_a_text_that_only_contains_or_resembles_a_mark_goes_through(
        self, guard: PreGuard, text: str
    ) -> None:
        verdict = guard.judge(video_call(prompt=text))

        assert (verdict.decision, verdict.rule) == ("allow", "reserved")

    @pytest.mark.usefixtures("funded")
    def test_a_key_that_looks_like_a_mark_is_not_a_value(self, guard: PreGuard) -> None:
        verdict = guard.judge(video_call(**{"@ref:s01": "x"}))

        assert (verdict.decision, verdict.rule) == ("allow", "reserved")

    @pytest.mark.usefixtures("funded")
    @pytest.mark.parametrize("value", [5, 2.5, True, None, [1, [2]], {"a": [None]}])
    def test_a_value_that_is_no_text_is_not_looked_at(self, guard: PreGuard, value: object) -> None:
        verdict = guard.judge(with_value(value, "extra"))

        assert (verdict.decision, verdict.rule) == ("allow", "reserved")

    @pytest.mark.parametrize(
        "tool", ["get_pricing", "search_models", "check_job", "get_job_result"]
    )
    def test_a_free_tool_is_not_asked_about_forms(self, guard: PreGuard, tool: str) -> None:
        verdict = guard.judge(tool_call(tool, {"query": "@ref:s01", "request_id": "@file:a"}))

        assert (verdict.decision, verdict.rule) == (None, "free")


class TestTheOrderOfTheChecks:
    def test_a_damaged_ledger_is_told_first(
        self, guard: PreGuard, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row())
        put_raw(b"garbage\n")

        assert guard.judge(with_value("@ref:s01")).rule == "ledger_damaged"

    @pytest.mark.parametrize(
        "arguments",
        [
            {"endpoint_id": VIDEO, "input": "@ref:s01"},
            {"endpoint_id": VIDEO, "input": ["@ref:s01"]},
            {"input": {"image_url": "@ref:s01"}},
        ],
    )
    def test_a_call_that_cannot_be_read_as_a_request_is_bad_input_first(
        self, guard: PreGuard, put_rows: PutRows, arguments: dict[str, object]
    ) -> None:
        put_rows(budget_row())

        assert guard.judge(tool_call("submit_job", arguments)).rule == "bad_input"

    def test_the_forms_are_told_before_a_missing_budget(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        verdict = guard.judge(with_value("@ref:s01"))

        assert verdict.rule == "unresolved_form"
        assert denied_rules(ledger.path) == ["unresolved_form"]

    def test_the_forms_are_told_before_the_caps(self, guard: PreGuard, put_rows: PutRows) -> None:
        put_rows(budget_row(0.01))

        assert guard.judge(with_value("@ref:s01")).rule == "unresolved_form"

    def test_the_forms_are_told_before_an_open_breaker(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        strikes = [row for n in range(3) for row in failed_call(f"toolu_f{n}", NOON - 600 + n * 10)]
        put_rows(budget_row(), *strikes)
        assert guard.judge(video_call(tool_use_id="toolu_new")).rule == "breaker"

        assert guard.judge(with_value("@ref:s01")).rule == "unresolved_form"

    def test_a_form_is_told_before_the_reuse_of_a_call_id(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        guard.judge(video_call(image_url="https://v3.fal.media/files/a.png"))

        verdict = guard.judge(video_call(image_url="@ref:s01"))

        assert verdict.rule == "unresolved_form"
