"""The render queue as the reader gives it: records, jobs with their statuses, and hostile words."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import Studio
from dvrkit.errors import ResolveError
from dvrkit.render_reader import JobList, JobView, SessionReader, plain
from render_live import Live, build_live, give_timelines_settings, queue_job, queue_jobs


@pytest.fixture
def live(
    make_studio: Callable[..., Studio],
    tmp_path: Path,
    backup_folder: Path,
    add_backup: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> Live:
    give_timelines_settings(monkeypatch)
    return build_live(make_studio, tmp_path, backup_folder, add_backup)


@pytest.fixture
def reader(live: Live) -> SessionReader:
    return SessionReader(live.api)


class TestQueue:
    def test_an_empty_queue_has_no_records_and_no_jobs(self, reader: SessionReader) -> None:
        assert reader.records() == []
        assert reader.jobs() == JobList(0, ())

    def test_a_queued_job_is_a_record_with_its_target(
        self, live: Live, reader: SessionReader
    ) -> None:
        job = queue_job(live, "m1")

        (record,) = reader.records()

        assert record["JobId"] == job
        assert record["OutputFilename"] == "m1.mov"
        assert record["TargetDir"] == str(live.renders)
        assert record["TimelineName"] == "cut"

    def test_a_queued_job_reads_as_ready_at_nothing_done(
        self, live: Live, reader: SessionReader
    ) -> None:
        job = queue_job(live, "m1")

        assert reader.jobs() == JobList(
            1, (JobView(job, "Ready", 0.0, "cut", str(live.renders), "m1.mov", ""),)
        )

    def test_a_job_that_started_reads_as_it_is_and_then_as_done(
        self, live: Live, reader: SessionReader
    ) -> None:
        queue_job(live, start=True)

        (running,) = reader.jobs().jobs
        (done,) = reader.jobs().jobs

        assert (running.status, running.percent) == ("Rendering", 0.0)
        assert (done.status, done.percent) == ("Complete", 100.0)

    def test_a_failed_job_carries_the_reason_resolve_gave(
        self, live: Live, reader: SessionReader
    ) -> None:
        live.project.render_error = "disk full"
        queue_job(live, start=True)

        reader.jobs()
        (failed,) = reader.jobs().jobs

        assert (failed.status, failed.error) == ("Failed", "disk full")

    def test_the_status_of_one_job_is_what_resolve_says(
        self, live: Live, reader: SessionReader
    ) -> None:
        job = queue_job(live)

        assert reader.status_of(job) == {"JobStatus": "Ready", "CompletionPercentage": 0}

    def test_a_value_json_cannot_hold_is_text_in_a_record_and_in_a_status(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(live.project, "GetRenderJobList", lambda: [{"JobId": "j", "X": [1]}])
        monkeypatch.setattr(live.project, "GetRenderJobStatus", lambda job: {"Y": float("nan")})

        assert reader.records() == [{"JobId": "j", "X": "[1]"}]
        assert reader.status_of("j") == {"Y": "nan"}

    @pytest.mark.parametrize("answer", [None, {}, ""])
    def test_a_status_that_says_nothing_is_empty(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch, answer: object
    ) -> None:
        monkeypatch.setattr(live.project, "GetRenderJobStatus", lambda job: answer)

        assert reader.status_of("any") == {}

    @pytest.mark.parametrize("job", ["", "  ", None])
    def test_a_job_with_no_id_cannot_be_asked_about(
        self, reader: SessionReader, job: object
    ) -> None:
        with pytest.raises(ValueError, match="the job id"):
            reader.status_of(job)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("answer", "expected"),
        [
            ("55", 55.0),
            (55, 55.0),
            (55.5, 55.5),
            (None, None),
            ("abc", None),
            (True, None),
            (float("nan"), None),
            ("inf", None),
            ("", None),
        ],
    )
    def test_a_percentage_is_a_finite_number_or_nothing(
        self,
        live: Live,
        reader: SessionReader,
        monkeypatch: pytest.MonkeyPatch,
        answer: object,
        expected: float | None,
    ) -> None:
        queue_job(live)
        status = {"JobStatus": "Rendering", "CompletionPercentage": answer}
        monkeypatch.setattr(live.project, "GetRenderJobStatus", lambda job: status)

        assert reader.jobs().jobs[0].percent == expected

    def test_a_status_word_in_another_language_is_kept_as_it_is(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        queue_job(live)
        status = {"JobStatus": "Concluso", "CompletionPercentage": 100}
        monkeypatch.setattr(live.project, "GetRenderJobStatus", lambda job: status)

        assert reader.jobs().jobs[0].status == "Concluso"

    def test_a_record_without_an_id_is_listed_without_asking_for_its_status(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(live.project, "GetRenderJobList", lambda: [{"TimelineName": "x"}])
        monkeypatch.setattr(live.project, "GetRenderJobStatus", pytest.fail)

        (job,) = reader.jobs().jobs

        assert (job.job_id, job.status, job.percent, job.timeline) == ("", "", None, "x")

    def test_a_queue_that_resolve_answers_with_none_is_empty(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(live.project, "GetRenderJobList", lambda: None)

        assert reader.jobs() == JobList(0, ())


class TestQueueLength:
    @pytest.mark.parametrize("count", [1, 19, 20])
    def test_a_queue_up_to_the_limit_is_listed_whole(
        self, live: Live, reader: SessionReader, count: int
    ) -> None:
        ids = queue_jobs(live, count)

        listed = reader.jobs()

        assert listed.total == count
        assert [job.job_id for job in listed.jobs] == ids

    @pytest.mark.parametrize("count", [21, 43])
    def test_a_longer_queue_lists_the_newest_jobs_and_counts_them_all(
        self, live: Live, reader: SessionReader, count: int
    ) -> None:
        ids = queue_jobs(live, count)

        listed = reader.jobs()

        assert listed.total == count
        assert [job.job_id for job in listed.jobs] == ids[-20:]

    def test_every_record_stays_in_the_queue_view_of_records(
        self, live: Live, reader: SessionReader
    ) -> None:
        ids = queue_jobs(live, 25)

        assert [record["JobId"] for record in reader.records()] == ids


class TestHostileWords:
    def test_a_job_page_holds_no_control_characters_and_no_endless_line(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        queue_job(live)
        hostile = "x\x1b[31m\nFAKE: ok\r" + "pad " * 500
        record = {
            "JobId": "j",
            "TimelineName": hostile,
            "TargetDir": hostile,
            "OutputFilename": hostile,
        }
        status = {"JobStatus": hostile, "CompletionPercentage": 1, "Error": hostile}
        monkeypatch.setattr(live.project, "GetRenderJobList", lambda: [record])
        monkeypatch.setattr(live.project, "GetRenderJobStatus", lambda job: status)

        (job,) = reader.jobs().jobs

        words = (job.status, job.timeline, job.directory, job.output, job.error)
        assert all(len(word) <= 240 for word in words)
        assert not any(char in word for word in words for char in "\x1b\n\r")

    def test_a_record_for_a_report_keeps_its_words_whole_up_to_a_limit(self) -> None:
        kept = plain({"a": "two  spaces\tand tab", "b": "x" * 1010, "c": [["x" * 1010]]})

        assert kept["a"] == "two  spaces\tand tab"
        assert isinstance(kept["b"], str)
        assert len(kept["b"]) == 1000
        assert kept["b"].endswith("…")
        assert isinstance(kept["c"], str)
        assert len(kept["c"]) == 1000

    @pytest.mark.parametrize("length", [999, 1000])
    def test_a_word_up_to_the_limit_is_not_cut(self, length: int) -> None:
        assert plain({"a": "x" * length}) == {"a": "x" * length}


class TestPlain:
    @pytest.mark.parametrize("value", [None, True, False, 0, -3, 2**70, 1.5, "text", ""])
    def test_what_json_holds_stays_as_it_is(self, value: object) -> None:
        assert plain({"k": value}) == {"k": value}

    @pytest.mark.parametrize(
        ("value", "text"),
        [
            (float("nan"), "nan"),
            (float("inf"), "inf"),
            (-float("inf"), "-inf"),
            ([1, 2], "[1, 2]"),
            ({"a": 1}, "{'a': 1}"),
            (Path("/x"), "/x"),
            (b"raw", "b'raw'"),
        ],
    )
    def test_anything_else_is_kept_as_text(self, value: object, text: str) -> None:
        assert plain({"k": value}) == {"k": text}

    def test_a_key_that_is_no_text_is_made_text(self) -> None:
        kept = plain({1: "a", None: "b", 2: 5, 3: [1]})  # type: ignore[dict-item]

        assert kept == {"1": "a", "None": "b", "2": 5, "3": "[1]"}

    def test_the_input_is_not_changed(self) -> None:
        record = {"k": float("nan"), "j": [1]}

        plain(record)

        assert repr(record) == repr({"k": float("nan"), "j": [1]})

    @pytest.mark.parametrize("record", [None, [("a", 1)], "text", 5])
    def test_a_record_that_is_no_mapping_is_refused(self, record: object) -> None:
        with pytest.raises(ResolveError, match="a record that is no mapping"):
            plain(record)  # type: ignore[arg-type]
