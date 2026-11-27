"""The render of the review page and its QC table, read from the report of the delivery or of
the master."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import ManualTime, Studio
from deliver_platform_world import build_world
from dvrkit.errors import ResolveError
from dvrkit.probe_rules import QcFinding
from dvrkit.render_review import ReviewOutcome
from dvrkit.render_view import review_payload
from dvrkit.review_page_build import Section, SectionBuilder, SectionSources
from dvrkit.review_page_io import ReviewFolder
from dvrkit.review_page_qc import QcReportError
from render_cli_world import Cli, build_cli, job_args, report_of
from render_live import build_live, give_timelines_settings, use_manual_time
from review_page_docs import (
    NOW,
    PLATFORM_CHECKS,
    Film,
    document_of,
    qc_report,
    section_of,
    write_json,
    write_render,
)


def rows_of(section: Section) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = document_of(section)["render"]["qc"]
    return rows


def verdicts(section: Section) -> dict[str, bool | None]:
    return {row["name"]: row["ok"] for row in rows_of(section)}


def qc_needs(section: Section) -> list[tuple[str, str]]:
    needs = document_of(section)["needs"]
    return [(n["rule"], n["level"]) for n in needs if n["text"].startswith("QC ")]


def about_warnings(section: Section) -> list[str]:
    return [n["text"] for n in document_of(section)["needs"] if "QC report is about" in n["text"]]


STEREO_LOST = QcFinding("fail", "stereo_lost", "the master is mono over song (25-175 s)")
CLIPPING = QcFinding("warn", "clipping", "the true peak is +0.4 dBTP, above 0 dBTP")


def master_report(film: Film, *findings: QcFinding) -> dict[str, Any]:
    """The members of `<master>.render.json` that the page reads: the master and the findings."""
    return {
        "target": str(film.folder / "renders" / "m.mov"),
        "findings": [finding.as_dict() for finding in findings],
        "ok": not any(finding.level == "fail" for finding in findings),
    }


class TestRender:
    def test_the_render_is_linked_from_review_with_a_row_for_each_check_and_the_delivery(
        self, review_film: Film
    ) -> None:
        render = write_render(review_film)

        section = section_of(review_film, render=render, qc=qc_report(render))

        assert document_of(section)["render"]["file"] == "../delivery/cut.mp4"
        assert [row["name"] for row in rows_of(section)] == [*PLATFORM_CHECKS, "delivery"]

    def test_passing_checks_are_true_failing_ones_false_and_the_rest_are_null(
        self, review_film: Film
    ) -> None:
        render = write_render(review_film)
        levels = {"gop": "fail", "loudness": "warn", "decode": "skip"}

        section = section_of(review_film, render=render, qc=qc_report(render, levels))

        found = verdicts(section)
        assert found["container"] is True
        assert found["gop"] is False
        assert found["loudness"] is None
        assert found["decode"] is None

    def test_a_row_says_in_words_what_decided_its_check(self, review_film: Film) -> None:
        render = write_render(review_film)
        report = qc_report(render)
        report["checks"][2] = {  # type: ignore[index]
            "id": "gop",
            "level": "fail",
            "not_stated": [],
            "findings": [
                {"level": "fail", "code": "gop.keyframe_gap", "message": "keyframes 4 s apart"}
            ],
        }

        section = section_of(review_film, render=render, qc=report)

        (row,) = [row for row in rows_of(section) if row["name"] == "gop"]
        assert row == {"name": "gop", "value": "keyframes 4 s apart", "ok": False}

    def test_the_problems_of_the_delivery_are_one_row_that_is_false(
        self, review_film: Film
    ) -> None:
        render = write_render(review_film)
        report = qc_report(render, problems=["audio is silent", "cover is empty"])

        section = section_of(review_film, render=render, qc=report)

        assert rows_of(section)[-1] == {
            "name": "delivery",
            "value": "audio is silent; cover is empty",
            "ok": False,
        }

    def test_a_report_with_no_problems_list_has_no_delivery_row(self, review_film: Film) -> None:
        render = write_render(review_film)
        report = qc_report(render)
        del report["problems"]

        section = section_of(review_film, render=render, qc=report)

        assert "delivery" not in verdicts(section)

    def test_a_failed_check_is_an_error_need_and_a_warning_is_a_warning(
        self, review_film: Film
    ) -> None:
        render = write_render(review_film)
        levels = {"gop": "fail", "size": "warn"}

        section = section_of(review_film, render=render, qc=qc_report(render, levels))

        qc_needs = [n for n in document_of(section)["needs"] if n["rule"] in levels]
        assert [(n["rule"], n["level"]) for n in qc_needs] == [
            ("gop", "error"),
            ("size", "warning"),
        ]

    def test_a_clean_report_raises_no_need(self, review_film: Film) -> None:
        render = write_render(review_film)

        section = section_of(review_film, render=render, qc=qc_report(render))

        rules = {need.get("rule") for need in document_of(section)["needs"]}
        assert rules.isdisjoint({*PLATFORM_CHECKS, "delivery"})

    def test_without_a_render_the_section_has_no_render(self, review_film: Film) -> None:
        assert "render" not in document_of(section_of(review_film))


class TestRenderThatIsGone:
    def test_the_section_has_no_render_and_says_why_but_keeps_the_qc_findings(
        self, review_film: Film
    ) -> None:
        render = write_render(review_film)
        report = qc_report(render, {"gop": "fail"})
        render.unlink()

        section = section_of(review_film, render=render, qc=report)

        assert "render" not in document_of(section)
        texts = [(n["level"], n["text"]) for n in document_of(section)["needs"]]
        assert any(level == "error" and "cut.mp4 is missing" in text for level, text in texts)
        assert any("gop" in text for _, text in texts)

    def test_a_report_about_another_file_is_a_warning(self, review_film: Film) -> None:
        render = write_render(review_film)
        other = write_render(review_film, "older.mp4")

        section = section_of(review_film, render=render, qc=qc_report(other))

        assert any(
            n["level"] == "warning" and "older.mp4" in n["text"] and "cut.mp4" in n["text"]
            for n in document_of(section)["needs"]
        )


class TestReportsOfAnotherShape:
    def build(self, film: Film, render: Path, report: Path) -> None:
        folder = ReviewFolder.of_film(film.folder)
        SectionBuilder(folder, lambda: NOW).build(
            SectionSources(film.manifest, None, render, report)
        )

    def test_a_text_report_is_refused_and_the_json_one_named(self, review_film: Film) -> None:
        render = write_render(review_film)
        report = review_film.folder / "delivery" / "cut_qc.txt"
        report.write_text("PASS container\n", encoding="utf-8")

        with pytest.raises(ResolveError, match=r"cut_qc\.txt"):
            self.build(review_film, render, report)

    @pytest.mark.parametrize(
        "document",
        [
            [],
            {"checks": "none"},
            {"checks": [5]},
            {"checks": [{"id": "gop"}]},
            {"checks": [{"id": "gop", "findings": []}]},
            {
                "checks": [
                    {"id": "nope", "findings": [{"level": "pass", "code": "c", "message": "m"}]}
                ]
            },
            {
                "checks": [
                    {"id": "gop", "findings": [{"level": "great", "code": "c", "message": "m"}]}
                ]
            },
            {"checks": [{"id": "gop", "findings": [{"level": "pass"}]}]},
            {"checks": [], "problems": "loud"},
            {"checks": [], "problems": [1]},
            {"ok": True},
            {"target": "/r/m.mov", "findings": "none"},
            {"target": "/r/m.mov", "findings": [5]},
            {"target": "/r/m.mov", "findings": [{"level": "pass", "code": "c", "message": "m"}]},
            {"target": "/r/m.mov", "findings": [{"level": "fail", "code": "c"}]},
            {"target": "/r/m.mov", "findings": [{"level": "fail", "code": "", "message": "m"}]},
            {"findings": []},
            {"target": 5, "findings": []},
        ],
        ids=[
            "a list",
            "checks not a list",
            "check not an object",
            "check with no findings member",
            "check with no findings",
            "unknown check",
            "unknown level",
            "finding with no code",
            "problems a text",
            "problems not texts",
            "neither checks nor findings",
            "findings not a list",
            "finding not an object",
            "finding of no known level",
            "finding with no message",
            "finding with an empty code",
            "findings about no file",
            "target not a text",
        ],
    )
    def test_a_document_of_another_shape_is_refused_with_a_qc_report_error(
        self, review_film: Film, document: object
    ) -> None:
        render = write_render(review_film)
        report = write_json(review_film.folder / "delivery" / "cut_qc.json", document)

        with pytest.raises(QcReportError):
            self.build(review_film, render, report)

    def test_the_refusal_names_the_reports_the_page_reads(self, review_film: Film) -> None:
        render = write_render(review_film)
        report = write_json(review_film.folder / "delivery" / "cut_qc.json", {"ok": True})

        with pytest.raises(QcReportError, match=r"dvr-render run \(<master>\.render\.json\)"):
            self.build(review_film, render, report)


class TestMasterReport:
    def test_a_clean_master_is_one_row_that_passes(self, review_film: Film) -> None:
        render = write_render(review_film, "m_review.mp4")

        section = section_of(review_film, render=render, qc=master_report(review_film))

        assert rows_of(section) == [{"name": "master", "value": "no findings", "ok": True}]
        assert (qc_needs(section), about_warnings(section)) == ([], [])

    def test_each_finding_is_a_row_and_a_need_then_one_row_sums_them_up(
        self, review_film: Film
    ) -> None:
        render = write_render(review_film, "m_review.mp4")
        report = master_report(review_film, STEREO_LOST, CLIPPING)

        section = section_of(review_film, render=render, qc=report)

        assert [(row["name"], row["ok"]) for row in rows_of(section)] == [
            ("stereo_lost", False),
            ("clipping", None),
            ("master", False),
        ]
        assert rows_of(section)[-1]["value"] == "1 fail, 1 warn"
        assert qc_needs(section) == [
            ("stereo_lost", "error"),
            ("clipping", "warning"),
        ]

    def test_warnings_alone_leave_the_master_passing(self, review_film: Film) -> None:
        render = write_render(review_film, "m_review.mp4")

        section = section_of(review_film, render=render, qc=master_report(review_film, CLIPPING))

        assert rows_of(section)[-1] == {"name": "master", "value": "0 fail, 1 warn", "ok": True}

    @pytest.mark.parametrize("name", ["m.mov", "m_review.mp4"])
    def test_the_master_or_its_review_copy_is_what_the_report_is_about(
        self, review_film: Film, name: str
    ) -> None:
        render = write_render(review_film, name)

        section = section_of(review_film, render=render, qc=master_report(review_film))

        assert about_warnings(section) == []

    def test_another_file_is_a_warning_that_names_the_master(self, review_film: Film) -> None:
        render = write_render(review_film, "film.mp4")

        section = section_of(review_film, render=render, qc=master_report(review_film))

        assert about_warnings(section) == ["The QC report is about m.mov, not film.mp4."]


class TestReviewCopyReport:
    def outcome(self, film: Film, *findings: QcFinding) -> dict[str, object]:
        renders = film.folder / "renders"
        copy = ReviewOutcome(
            renders / "m.mov", renders / "m_review.mp4", -14.0, -14.2, True, findings
        )
        return review_payload(copy)

    def test_the_copy_is_named_by_its_own_row(self, review_film: Film) -> None:
        render = write_render(review_film, "m_review.mp4")
        mute = QcFinding("fail", "gstreamer_no_audio", "GStreamer finds no sound in m_review.mp4")

        section = section_of(review_film, render=render, qc=self.outcome(review_film, mute))

        assert [(row["name"], row["value"], row["ok"]) for row in rows_of(section)] == [
            ("gstreamer_no_audio", "GStreamer finds no sound in m_review.mp4", False),
            ("review copy", "1 fail, 0 warn", False),
        ]
        assert about_warnings(section) == []

    def test_the_master_itself_is_not_the_copy(self, review_film: Film) -> None:
        render = write_render(review_film, "m.mov")

        section = section_of(review_film, render=render, qc=self.outcome(review_film))

        assert about_warnings(section) == ["The QC report is about m_review.mp4, not m.mov."]


@pytest.fixture
def render_cli(
    make_studio: Callable[..., Studio],
    tmp_path: Path,
    backup_folder: Path,
    add_backup: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
    manual_time: ManualTime,
) -> Cli:
    """`dvr-render` over the fake Resolve, so a test gets a report the command really wrote."""
    give_timelines_settings(monkeypatch)
    use_manual_time(monkeypatch, manual_time)
    return build_cli(build_live(make_studio, tmp_path, backup_folder, add_backup))


class TestRealMasterReport:
    def test_the_render_json_of_a_clean_run_is_one_passing_row(
        self, review_film: Film, render_cli: Cli
    ) -> None:
        assert render_cli("run", *job_args(render_cli)).code == 0
        render = write_render(review_film, "m_review.mp4")

        section = section_of(review_film, render=render, qc=report_of(render_cli))

        assert rows_of(section) == [{"name": "master", "value": "no findings", "ok": True}]
        assert about_warnings(section) == []

    def test_a_failed_check_of_a_run_is_a_failing_row(
        self, review_film: Film, render_cli: Cli
    ) -> None:
        render_cli.probe.answer = ResolveError("m.mov has no audio stream")
        assert render_cli("run", *job_args(render_cli)).code == 1
        render = write_render(review_film, "m_review.mp4")

        section = section_of(review_film, render=render, qc=report_of(render_cli))

        assert verdicts(section) == {"master_no_sound": False, "master": False}


class TestRealReport:
    def test_each_row_has_the_verdict_that_the_delivery_gave_its_check(
        self, review_film: Film, tmp_path: Path
    ) -> None:
        (tmp_path / "delivery_world").mkdir()
        world = build_world(tmp_path / "delivery_world")
        delivered = world.deliverer().deliver(world.request(world.master()))
        render = write_render(review_film, "out.mp4")
        report = json.loads(delivered.as_json())

        section = section_of(review_film, render=render, qc=report)

        by_level = {"pass": True, "fail": False}
        assert [(row["name"], row["ok"]) for row in rows_of(section)] == [
            *((check["id"], by_level.get(check["level"])) for check in report["checks"]),
            ("delivery", True),
        ]
        assert all(row["value"] for row in rows_of(section))

    def test_a_clean_real_report_adds_no_need_of_its_own(
        self, review_film: Film, tmp_path: Path
    ) -> None:
        (tmp_path / "delivery_world").mkdir()
        world = build_world(tmp_path / "delivery_world")
        delivered = world.deliverer().deliver(world.request(world.master()))
        render = write_render(review_film, "out.mp4")

        section = section_of(review_film, render=render, qc=json.loads(delivered.as_json()))

        rules = {need.get("rule") for need in document_of(section)["needs"]}
        assert rules.isdisjoint({*PLATFORM_CHECKS, "delivery"})
        assert not any(
            "QC report is about" in need["text"] for need in document_of(section)["needs"]
        )
