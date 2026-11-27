"""The Post hook keeps the prices and schemas that fal answers, and never lets that stop the rest.
Both answers are UNTESTED against a real fal server; see test_seen_capture.py for the bodies.
"""

from __future__ import annotations

import logging
import stat
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_hook_docs import TODAY, fal_payload, tool_call, toy_models, video_call
from fal_main_docs import run_hook
from fal_post_docs import (
    after,
    answered,
    as_blocks,
    as_plain,
    as_string,
    as_structured,
    failed,
    kinds,
    submit_reply,
)
from fal_seen_docs import (
    CLIP,
    MUSIC,
    PRICING,
    SCHEMA,
    BrokenKeeper,
    SpyKeeper,
    music_body,
    schema_body,
)
from falkit.estimate import Estimator
from falkit.hook_io import ToolCall
from falkit.hook_post import PostRecorder
from falkit.ledger import Ledger
from falkit.seen_capture import AnswerCapture, AnswerKeeper
from falkit.seen_store import SeenStore
from falkit.tools import ToolTable

Shape = Callable[[object], object]
SHAPES: list[Shape] = [as_blocks, as_string, as_structured, as_plain]
SHAPE_IDS = ["text blocks", "json string", "structured content", "plain object"]
LOGGER = "falkit.hook_post"


def recorder_with(ledger: Ledger, keeper: AnswerKeeper | None) -> PostRecorder:
    models = toy_models()
    return PostRecorder(ToolTable.load(), Estimator(models, today=lambda: TODAY), ledger, keeper)


def price_call(endpoint: str = MUSIC) -> ToolCall:
    return tool_call(PRICING, {"endpoint_id": endpoint})


@pytest.fixture
def capturing(ledger: Ledger, seen_store: SeenStore) -> PostRecorder:
    return recorder_with(ledger, AnswerCapture(seen_store))


class TestKeepingWhatFalAnswers:
    @pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
    def test_a_price_is_kept_under_its_endpoint_and_the_ledger_is_left_alone(
        self, capturing: PostRecorder, seen_store: SeenStore, ledger: Ledger, shape: Shape
    ) -> None:
        capturing.record_result(after(price_call(), shape(music_body())))

        (found,) = seen_store.answers(PRICING, MUSIC)
        assert found.body == music_body()
        assert not ledger.path.exists()

    @pytest.mark.parametrize("shape", SHAPES, ids=SHAPE_IDS)
    def test_a_schema_is_kept_under_its_endpoint_and_the_ledger_is_left_alone(
        self, capturing: PostRecorder, seen_store: SeenStore, ledger: Ledger, shape: Shape
    ) -> None:
        call = tool_call(SCHEMA, {"endpoint_id": CLIP})

        capturing.record_result(after(call, shape(schema_body())))

        (found,) = seen_store.answers(SCHEMA, CLIP)
        assert found.body == schema_body()
        assert not ledger.path.exists()

    @pytest.mark.parametrize("name", ["mcp__fal__get_pricing", "mcp__fal-ai__get_pricing"])
    def test_the_name_of_the_server_does_not_matter(
        self, capturing: PostRecorder, seen_store: SeenStore, name: str
    ) -> None:
        call = ToolCall(name, "toolu_9", {"endpoint_id": MUSIC})

        capturing.record_result(answered(call, music_body()))

        assert len(list(seen_store.answers(PRICING, MUSIC))) == 1

    def test_without_a_capture_nothing_is_kept_and_nothing_is_said_about_it(
        self, ledger: Ledger, fal_home: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        recorder = recorder_with(ledger, None)

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            recorder.record_result(answered(price_call(), music_body()))
        recorder.record_result(answered(video_call(), submit_reply()))

        assert "could not be kept" not in caplog.text
        assert not (fal_home / "seen").exists()
        assert kinds(ledger.path) == ["reserved", "pending"]

    def test_the_hook_offers_the_call_as_it_came(self, ledger: Ledger) -> None:
        spy = SpyKeeper()
        call = price_call()
        payload = answered(call, music_body())

        recorder_with(ledger, spy).record_result(payload)

        assert spy.offered == [(PRICING, call.tool_input, payload.response)]


class TestWhatIsNotOffered:
    @pytest.mark.parametrize(
        "name",
        [
            "search_models",
            "search_docs",
            "recommend_model",
            "upload_file",
            "select_account",
            "wait_for_jobs",
            "a_new_tool",
            "check_job",
            "get_job_result",
            "cancel_job",
        ],
    )
    def test_no_other_tool_is_offered_to_the_capture(self, ledger: Ledger, name: str) -> None:
        spy = SpyKeeper()

        recorder_with(ledger, spy).record_result(
            answered(tool_call(name, {"endpoint_id": MUSIC}), music_body())
        )

        assert spy.offered == []

    @pytest.mark.parametrize("name", ["submit_job", "run_model"])
    def test_a_billable_answer_is_recorded_as_before_and_not_offered(
        self, ledger: Ledger, name: str
    ) -> None:
        spy = SpyKeeper()

        recorder_with(ledger, spy).record_result(answered(video_call(name), submit_reply()))

        assert spy.offered == []
        assert kinds(ledger.path) == ["reserved", "pending"]

    def test_an_error_of_the_tool_is_not_offered(self, ledger: Ledger) -> None:
        spy = SpyKeeper()

        recorder_with(ledger, spy).record_failure(failed(price_call(), "the server said no"))

        assert spy.offered == []

    def test_a_tool_that_is_not_in_the_table_is_not_offered(self, ledger: Ledger) -> None:
        spy = SpyKeeper()
        call = ToolCall("mcp__fal__a_new_tool", "toolu_9", {"endpoint_id": MUSIC})

        recorder_with(ledger, spy).record_result(answered(call, music_body()))

        assert spy.offered == []


class TestTheCaptureNeverBreaksTheHook:
    def test_a_capture_that_fails_is_a_warning_with_the_trace_and_not_an_error(
        self, ledger: Ledger, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            recorder_with(ledger, BrokenKeeper()).record_result(
                answered(price_call(), music_body())
            )

        assert [r.getMessage() for r in caplog.records] == [
            "the get_pricing answer could not be kept"
        ]
        assert caplog.records[0].exc_info is not None
        assert "the store is gone" in caplog.text

    def test_the_next_billable_call_is_recorded_all_the_same(self, ledger: Ledger) -> None:
        recorder = recorder_with(ledger, BrokenKeeper())
        recorder.record_result(answered(price_call(), music_body()))

        recorder.record_result(answered(video_call(), submit_reply()))

        assert kinds(ledger.path) == ["reserved", "pending"]

    def test_a_home_that_cannot_be_written_is_said_by_the_capture_and_the_hook_goes_on(
        self, ledger: Ledger, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        blocker = tmp_path / "a-file"
        blocker.write_text("not a folder")
        capture = AnswerCapture(SeenStore(blocker / "home"))

        with caplog.at_level(logging.WARNING):
            recorder_with(ledger, capture).record_result(answered(price_call(), music_body()))

        assert "could not be saved: cannot save the answer" in caplog.text
        assert not ledger.path.exists()


class TestThroughTheHookCommand:
    def test_a_price_answer_is_kept_and_the_hook_says_nothing(self, fal_home: Path) -> None:
        payload = fal_payload(
            "post", PRICING, {"endpoint_id": MUSIC}, tool_response=as_blocks(music_body())
        )

        ran = run_hook(payload, "post")

        assert (ran.code, ran.out, ran.err) == (0, "", "")
        assert [p.parent.name for p in (fal_home / "seen").rglob("*.json")] == [
            "fal-ai__elevenlabs__music"
        ]

    def test_the_answer_is_kept_in_the_home_the_environment_names_and_in_no_other(
        self, fal_home: Path, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere"
        payload = fal_payload(
            "post", PRICING, {"endpoint_id": MUSIC}, tool_response=as_blocks(music_body())
        )

        ran = run_hook(payload, "post", env={"FAL_MEDIA_HOME": str(elsewhere)})

        assert (ran.code, ran.out, ran.err) == (0, "", "")
        assert [p.parent.name for p in (elsewhere / "seen").rglob("*.json")] == [
            "fal-ai__elevenlabs__music"
        ]
        assert not (fal_home / "seen").exists()

    def test_what_is_kept_is_the_user_s_alone_under_the_umask_of_the_hook(
        self, fal_home: Path, open_umask: None
    ) -> None:
        payload = fal_payload(
            "post", PRICING, {"endpoint_id": MUSIC}, tool_response=as_blocks(music_body())
        )

        run_hook(payload, "post")

        (path,) = (fal_home / "seen").rglob("*.json")
        modes = [stat.S_IMODE(p.stat().st_mode) for p in (path, *path.parents[:3])]
        assert modes == [0o600, 0o700, 0o700, 0o700]

    def test_an_error_of_the_tool_keeps_nothing(self, fal_home: Path) -> None:
        payload = fal_payload("fail", PRICING, {"endpoint_id": MUSIC}, error="rate limited")

        ran = run_hook(payload, "fail")

        assert ran.code == 0
        assert not (fal_home / "seen").exists()

    def test_the_answer_of_a_server_that_is_not_fal_s_keeps_nothing(self, fal_home: Path) -> None:
        payload = fal_payload(
            "post",
            PRICING,
            {"endpoint_id": MUSIC},
            tool_name="mcp__github__get_pricing",
            mcp_server={"name": "github", "source": "user"},
            tool_response=as_blocks(music_body()),
        )

        ran = run_hook(payload, "post")

        assert ran.code == 0
        assert not (fal_home / "seen").exists()

    def test_a_store_that_cannot_be_written_does_not_make_the_hook_fail(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        blocker = tmp_path / "a-file"
        blocker.write_text("not a folder")
        monkeypatch.setenv("FAL_MEDIA_HOME", str(blocker / "home"))
        payload = fal_payload(
            "post", PRICING, {"endpoint_id": MUSIC}, tool_response=as_blocks(music_body())
        )

        ran = run_hook(payload, "post")

        assert (ran.code, ran.out) == (0, "")
