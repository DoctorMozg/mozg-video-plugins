"""What `falkit fetch` prints: a few lines for each file and the charge, or one JSON document."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_fetch_cli_docs import OTHER_SHA, SHA
from fal_fetch_docs import CLIP_PROBE, CLIP_URL, NEXT_URL, SOUND_PROBE, STILL_PROBE, a_probe
from falkit.estimate_render import JsonObject
from falkit.fetch import Failed, Fetched, Outcome, Rejected
from falkit.fetch_render import Report, probe_text, report_document, report_text
from falkit.report_json import to_json
from falkit.settle import Settlement

OUT = Path("/work/out")
PRICED = Settlement(0.75, "estimated from the files: 3 s x $0.25 per second = $0.75")
UNPRICED = Settlement(None, "the worst case stays: speech is not priced from a file")


def a_clip(**changes: object) -> Fetched:
    base = Fetched(CLIP_URL, OUT / "call.mp4", 1234, SHA, "video/mp4", CLIP_PROBE)
    return Fetched(**{**base.__dict__, **changes})


def a_rejection(**changes: object) -> Rejected:
    base = Rejected(
        CLIP_URL,
        OUT / "call.mp4.rejected",
        99,
        OTHER_SHA,
        "video/mp4",
        ("length is 1.00 s, the plan expects 8 s", "width is 128, the plan expects 1280"),
        CLIP_PROBE,
    )
    return Rejected(**{**base.__dict__, **changes})


def a_failure(**changes: object) -> Failed:
    base = Failed(NEXT_URL, "the link has probably expired", refused=False)
    return Failed(**{**base.__dict__, **changes})


def reported(*outcomes: Outcome, **changes: object) -> Report:
    return Report("toolu_1", OUT, outcomes, **changes)  # type: ignore[arg-type]


def only_file(report: Report) -> JsonObject:
    files = report_document(report)["files"]
    assert isinstance(files, list)
    (entry,) = files
    assert isinstance(entry, dict)
    return entry


class TestWhatAFileLooksLike:
    @pytest.mark.parametrize(
        ("probe", "shown"),
        [
            (CLIP_PROBE, "1.00 s, 128x72, 24 fps, with sound"),
            (a_probe(has_audio=False), "1.00 s, 128x72, 24 fps, no sound"),
            (a_probe(fps=23.976, duration_s=8.0), "8.00 s, 128x72, 23.976 fps, with sound"),
            (STILL_PROBE, "64x48, no sound"),
            (SOUND_PROBE, "1.00 s, with sound"),
            (a_probe(width=None), "1.00 s, 24 fps, with sound"),
            (a_probe(height=None), "1.00 s, 24 fps, with sound"),
            (a_probe(duration_s=0.0), "0.00 s, 128x72, 24 fps, with sound"),
        ],
        ids=["clip", "silent", "ntsc", "picture", "tone", "no-width", "no-height", "empty"],
    )
    def test_the_probe_is_told_in_one_line(self, probe: object, shown: str) -> None:
        assert probe_text(probe) == shown  # type: ignore[arg-type]


class TestTheText:
    def test_a_good_file_shows_where_it_is_and_what_it_is(self) -> None:
        shown = report_text(reported(a_clip()))

        assert shown == (
            "fetched   /work/out/call.mp4\n"
            "          1.00 s, 128x72, 24 fps, with sound, 1234 bytes, sha256 aaaaaaaaaaaa\n"
        )

    def test_the_last_frame_is_a_line_of_its_own(self) -> None:
        shown = report_text(reported(a_clip(frame=OUT / "call.last.png")))

        assert shown.splitlines()[-1] == "          last frame /work/out/call.last.png"

    def test_a_frame_that_could_not_be_made_says_why(self) -> None:
        shown = report_text(reported(a_clip(frame_problem="ffmpeg made no picture")))

        assert shown.splitlines()[-1] == "          no last frame: ffmpeg made no picture"

    def test_a_set_aside_file_names_its_link_its_copy_and_every_problem(self) -> None:
        shown = report_text(reported(a_rejection()))

        assert shown == (
            f"rejected  {CLIP_URL}\n"
            f"          kept as /work/out/call.mp4.rejected (99 bytes, sha256 {OTHER_SHA[:12]})\n"
            "          length is 1.00 s, the plan expects 8 s\n"
            "          width is 128, the plan expects 1280\n"
        )

    def test_a_failure_names_its_link_and_reason(self) -> None:
        shown = report_text(reported(a_failure()))

        assert shown == f"failed    {NEXT_URL}\n          the link has probably expired\n"

    def test_a_failure_that_left_a_file_says_where(self) -> None:
        shown = report_text(reported(a_failure(kept=OUT / "call-2.mp4.part")))

        assert shown.splitlines()[-1] == "          the file stays as /work/out/call-2.mp4.part"

    def test_several_files_come_in_the_order_they_were_fetched(self) -> None:
        shown = report_text(reported(a_clip(), a_failure(), a_rejection()))

        assert [line.split()[0] for line in shown.splitlines() if not line.startswith(" ")] == [
            "fetched",
            "failed",
            "rejected",
        ]

    @pytest.mark.parametrize(
        ("earlier", "shown"),
        [(1, "1 file fetched by an earlier run"), (3, "3 files fetched by an earlier run")],
    )
    def test_files_of_an_earlier_run_are_counted_first(self, earlier: int, shown: str) -> None:
        text = report_text(reported(a_clip(), earlier=earlier))

        assert text.splitlines()[0] == shown
        assert text.splitlines()[1].startswith("fetched")

    def test_no_earlier_file_adds_no_line(self) -> None:
        assert "earlier" not in report_text(reported(a_clip(), earlier=0))

    def test_text_that_came_from_data_cannot_break_a_line(self) -> None:
        hostile = reported(
            a_failure(problem="gone\nfor\x1b[2Jgood"), a_rejection(problems=("a\r\nb",))
        )
        calm = reported(a_failure(), a_rejection(problems=("a b",)))

        shown = report_text(hostile)

        assert len(shown.splitlines()) == len(report_text(calm).splitlines())
        assert "\x1b" not in shown
        assert "gone for?[2Jgood" in shown
        assert "          a b\n" in shown

    def test_a_path_or_a_link_with_a_line_break_stays_on_its_line(self) -> None:
        hostile = reported(
            a_clip(path=Path("/work/out/a\nb.mp4")), a_failure(url="https://x.example/a\nb")
        )
        calm = reported(
            a_clip(path=Path("/work/out/a b.mp4")), a_failure(url="https://x.example/a b")
        )

        assert report_text(hostile) == report_text(calm)


class TestTheClosingLine:
    def test_a_priced_call_shows_its_charge_and_the_working(self) -> None:
        shown = report_text(reported(a_clip(), settlement=PRICED))

        assert shown.splitlines()[-1] == (
            "verified; the charge is $0.75 "
            "(estimated from the files: 3 s x $0.25 per second = $0.75)"
        )

    def test_a_call_that_stays_at_its_worst_case_says_why(self) -> None:
        shown = report_text(reported(a_clip(), settlement=UNPRICED))

        assert shown.splitlines()[-1] == (
            "verified; the worst case stays: speech is not priced from a file"
        )

    @pytest.mark.parametrize("amount", [0.5, None])
    def test_an_explanation_with_a_line_break_stays_on_its_line(self, amount: float | None) -> None:
        text = report_text(reported(settlement=Settlement(amount, "first\nsecond")))

        assert text.count("\n") == 1
        assert "first second" in text

    @pytest.mark.parametrize(
        ("missing", "shown"),
        [
            (1, "not verified: 1 file still without a good file"),
            (2, "not verified: 2 files still without a good file"),
        ],
    )
    def test_a_call_with_files_missing_is_not_verified(self, missing: int, shown: str) -> None:
        text = report_text(reported(a_clip(), a_failure(), missing=missing))

        assert text.splitlines()[-1] == shown

    def test_links_given_by_hand_have_no_call_to_verify(self) -> None:
        text = report_text(Report(None, OUT, (a_failure(),), missing=1))

        assert "verified" not in text

    def test_a_call_with_nothing_missing_and_no_charge_says_nothing_more(self) -> None:
        text = report_text(reported(a_clip(), missing=0))

        assert text.count("\n") == 2

    def test_nothing_to_show_is_an_empty_text(self) -> None:
        assert report_text(reported()) == ""


class TestTheDocument:
    def test_a_good_file(self) -> None:
        document = report_document(reported(a_clip(frame=OUT / "call.last.png"), settlement=PRICED))

        assert document == {
            "call": "toolu_1",
            "directory": "/work/out",
            "files": [
                {
                    "status": "fetched",
                    "url": CLIP_URL,
                    "path": "/work/out/call.mp4",
                    "bytes": 1234,
                    "sha256": SHA,
                    "content_type": "video/mp4",
                    "probe": CLIP_PROBE.as_record(),
                    "last_frame": "/work/out/call.last.png",
                    "last_frame_problem": None,
                    "notes": [],
                }
            ],
            "earlier": 0,
            "missing": 0,
            "settlement": {"usd": 0.75, "explanation": PRICED.explanation},
        }

    def test_a_file_without_a_frame_has_nulls(self) -> None:
        entry = only_file(reported(a_clip(frame_problem="no luck")))

        assert (entry["last_frame"], entry["last_frame_problem"]) == (None, "no luck")

    def test_a_set_aside_file(self) -> None:
        entry = only_file(reported(a_rejection()))

        assert entry == {
            "status": "rejected",
            "url": CLIP_URL,
            "path": "/work/out/call.mp4.rejected",
            "bytes": 99,
            "sha256": OTHER_SHA,
            "content_type": "video/mp4",
            "problems": [
                "length is 1.00 s, the plan expects 8 s",
                "width is 128, the plan expects 1280",
            ],
            "probe": CLIP_PROBE.as_record(),
        }

    def test_a_set_aside_file_that_ffprobe_could_not_read_has_no_probe(self) -> None:
        entry = only_file(reported(a_rejection(probe=None)))

        assert entry["probe"] is None

    def test_a_failure(self) -> None:
        entry = only_file(reported(a_failure(kept=OUT / "x.part", refused=True)))

        assert entry == {
            "status": "failed",
            "url": NEXT_URL,
            "problem": "the link has probably expired",
            "refused": True,
            "kept": "/work/out/x.part",
        }

    def test_a_failure_that_kept_nothing_has_a_null(self) -> None:
        entry = only_file(reported(a_failure()))

        assert entry["kept"] is None

    def test_a_charge_that_stays_is_a_null_with_its_reason(self) -> None:
        document = report_document(reported(settlement=UNPRICED))

        assert document["settlement"] == {"usd": None, "explanation": UNPRICED.explanation}

    def test_links_by_hand_have_no_call_and_no_settlement(self) -> None:
        document = report_document(Report(None, OUT, ()))

        assert (document["call"], document["settlement"]) == (None, None)

    def test_the_counts_are_kept(self) -> None:
        document = report_document(reported(earlier=2, missing=3))

        assert (document["earlier"], document["missing"]) == (2, 3)

    def test_it_is_plain_json_with_the_files_in_order(self) -> None:
        document = report_document(reported(a_clip(), a_failure(), a_rejection()))

        shown = json.loads(to_json(document))

        assert [file["status"] for file in shown["files"]] == ["fetched", "failed", "rejected"]
