"""`falkit plan fill`: a generated shot that fills the gap a trim left, written into the plan."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from fal_cmd_docs import Result
from fal_journal_docs import JournalRig
from fal_ledger_docs import event, state_of
from fal_plan_cli_docs import PutRows, document_of, run
from fal_plan_cli_docs import command as command
from fal_plan_cli_docs import ledgers as ledgers
from fal_plan_cli_docs import models as models
from fal_plan_cli_docs import pinned as pinned
from fal_plan_docs import (
    ABSENT,
    CLIP,
    CLIP_A1,
    CLIP_A2,
    Call,
    MakeFile,
    plan,
    plate,
    request,
    rows_of,
    shipped_schemas,
    write_plan,
)
from fal_qc_docs import Fault, lay, record_of
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED
from falkit.fill_request import UNTOUCHED, FillSpec, fill_request
from falkit.ledger_pick import PICK_TOPIC, TakePick, pick_fields
from falkit.metrics_file import Method, record_metrics
from falkit.plan_cli import PlanCommand
from falkit.plan_loader import read_plan
from falkit.plan_model import Step
from falkit.plan_schema import PlanSchemas
from falkit.plan_status import status_as_sent

SHA = "f" * 64
ACTION = "The vendor bags the oranges and hands them over."
I2V = "bytedance/seedance-2.5/image-to-video"


@pytest.fixture
def made(make_file: MakeFile, put_rows: PutRows) -> Path:
    """One video request of 4 s whose take is verified and cut by the measure to 2.2 s."""
    take = make_file("generated/clip-t1.mp4", b"a take; only its metrics are read")
    window = {"window": {"from_s": 0.0, "to_s": 2.2}}
    record_metrics(take, SHA, {"window": window}, [Method("window", "1")])
    put_rows(*rows_of(Call("t1", CLIP, CLIP_A1, file_path=str(take), file_sha256=SHA)))
    return write_plan(make_file, plan(request(links={"shot_id": "g01"})))


def fill(command: PlanCommand, path: Path, *more: str) -> Result:
    return run(command, "fill", str(path), "--after", "clip", "--action", ACTION, *more)


def requests_in(path: Path) -> list[dict[str, object]]:
    found: list[dict[str, object]] = json.loads(path.read_text(encoding="utf-8"))["requests"]
    return found


class TestAContinue:
    def test_it_adds_the_request_right_after_the_shot(
        self, command: PlanCommand, made: Path
    ) -> None:
        result = fill(command, made, "--seconds", "1.8")

        assert result.status == EXIT_OK, result.err
        assert [each["id"] for each in requests_in(made)] == ["clip", "g01-fill"]

    def test_the_request_opens_on_the_last_kept_frame_and_asks_the_margin_on_top(
        self, command: PlanCommand, made: Path
    ) -> None:
        fill(command, made, "--seconds", "1.8")

        added = requests_in(made)[1]
        assert added["endpoint"] == I2V
        assert added["input"] == {
            "prompt": f"{ACTION} {UNTOUCHED}",
            "image_url": "@frame:clip:2.2",
            "duration": "3",
            "generate_audio": False,
        }
        assert added["depends_on"] == ["clip"]
        assert added["fills"] == {"after": "clip", "kind": "continue", "seconds": 1.8}
        assert added["links"] == {"shot_id": "g01-fill"}
        assert added["expect"] == {"duration_s": 3, "window": {"in_s": 0, "out_s": 1.8}}

    def test_the_plan_is_raised_to_the_contract_that_has_fills(
        self, command: PlanCommand, made: Path
    ) -> None:
        result = fill(command, made, "--seconds", "1.8")

        assert json.loads(made.read_text(encoding="utf-8"))["contract_version"] == "0.11.0"
        assert "contract_version was 0.1.0" in result.out

    def test_the_text_says_what_was_added_and_what_it_costs_and_that_nothing_was_sent(
        self, command: PlanCommand, made: Path
    ) -> None:
        out = fill(command, made, "--seconds", "1.8").out

        assert "added g01-fill after clip: a continue that opens on the last kept frame" in out
        assert "covers 1.8 s and asks 3 s with the trim margin" in out
        assert "expected $" in out
        assert "nothing was sent to fal" in out

    def test_the_json_carries_the_same(self, command: PlanCommand, made: Path) -> None:
        document = document_of(fill(command, made, "--seconds", "1.8", "--json"))

        assert (document["request"], document["after"], document["kind"]) == (
            "g01-fill",
            "clip",
            "continue",
        )
        assert (document["from"], document["asked_s"]) == ("@frame:clip:2.2", 3)
        assert document["expected_usd"] > 0  # type: ignore[operator]

    def test_the_plan_still_checks_clean_afterwards(self, command: PlanCommand, made: Path) -> None:
        fill(command, made, "--seconds", "1.8")

        assert run(command, "check", str(made)).status == EXIT_OK

    def test_a_second_fill_gets_the_next_number(self, command: PlanCommand, made: Path) -> None:
        fill(command, made, "--seconds", "1.8")
        fill(command, made, "--seconds", "1")

        assert [each["id"] for each in requests_in(made)] == ["clip", "g01-fill-2", "g01-fill"]

    def test_the_real_schema_raises_the_seconds_to_what_the_endpoint_takes(
        self, pinned: PlanCommand, made: Path
    ) -> None:
        fill(pinned, made, "--seconds", "1.8")

        assert requests_in(made)[1]["input"]["duration"] == "4"  # type: ignore[index]


class TestRefusals:
    def refused(self, result: Result, message: str, path: Path, before: str) -> None:
        assert result.status == EXIT_REFUSED, result.err
        assert message in result.err
        assert path.read_text(encoding="utf-8") == before

    def test_a_take_with_no_kept_part_has_no_frame_to_continue_from(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(request()))
        before = path.read_text(encoding="utf-8")

        self.refused(fill(command, path, "--seconds", "2"), "has no kept part", path, before)

    def test_no_such_request(self, command: PlanCommand, made: Path) -> None:
        before = made.read_text(encoding="utf-8")

        result = run(
            command, "fill", str(made), "--after", "ghost", "--seconds", "2", "--action", ACTION
        )

        self.refused(result, "the plan has no request 'ghost'", made, before)

    def test_a_picture_has_no_kept_frame_to_fill_after(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate(), request()))
        before = path.read_text(encoding="utf-8")

        result = run(
            command, "fill", str(path), "--after", "plate", "--seconds", "2", "--action", ACTION
        )

        self.refused(result, "plate makes image; only a take", path, before)

    def test_a_fill_is_not_filled_after(self, command: PlanCommand, made: Path) -> None:
        fill(command, made, "--seconds", "1.8")
        before = made.read_text(encoding="utf-8")

        result = run(
            command,
            "fill",
            str(made),
            "--after",
            "g01-fill",
            "--seconds",
            "1",
            "--action",
            ACTION,
        )

        self.refused(result, "is a fill itself", made, before)

    @pytest.mark.parametrize("seconds", ["0", "-1"])
    def test_seconds_above_zero(self, command: PlanCommand, made: Path, seconds: str) -> None:
        before = made.read_text(encoding="utf-8")

        self.refused(
            fill(command, made, "--seconds", seconds), "--seconds must be above 0", made, before
        )

    def test_an_action_is_needed(self, command: PlanCommand, made: Path) -> None:
        before = made.read_text(encoding="utf-8")

        result = run(
            command, "fill", str(made), "--after", "clip", "--seconds", "2", "--action", " "
        )

        self.refused(result, "needs the action", made, before)

    def test_at_goes_with_a_cutback_only(self, command: PlanCommand, made: Path) -> None:
        before = made.read_text(encoding="utf-8")

        self.refused(
            fill(command, made, "--seconds", "2", "--at", "1"),
            "--at goes with --cutback",
            made,
            before,
        )

    def test_a_plan_with_problems_is_not_edited(self, command: PlanCommand, made: Path) -> None:
        broken = made.with_name("broken.json")
        broken.write_text(json.dumps({"contract_version": "0.11.0"}), encoding="utf-8")

        result = fill(command, broken, "--seconds", "2")

        assert result.status == EXIT_FAILED
        assert json.loads(broken.read_text(encoding="utf-8")) == {"contract_version": "0.11.0"}


class TestWhatTheCheckSays:
    def test_a_fill_that_breaks_the_check_of_the_plan_is_not_written(
        self, pinned: PlanCommand, make_file: MakeFile, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = write_plan(make_file, plan(request(id="a"), request(id="b")))
        before = path.read_text(encoding="utf-8")
        made = fill_request

        def broken(
            parent: Mapping[str, object],
            step: Step,
            new_id: str,
            endpoint: str,
            spec: FillSpec,
            asked: int,
            schemas: PlanSchemas,
        ) -> dict[str, Any]:
            found: dict[str, Any] = made(parent, step, new_id, endpoint, spec, asked, schemas)
            found["input"]["resolution"] = "9999p"
            return found

        monkeypatch.setattr("falkit.plan_fill_cli.fill_request", broken)

        result = run(
            pinned,
            "fill",
            str(path),
            "--after",
            "b",
            "--cutback",
            "a",
            "--at",
            "1",
            "--seconds",
            "2",
            "--action",
            ACTION,
        )

        assert result.status == EXIT_REFUSED, result.err
        assert "the fill would not pass the plan check: b-fill: " in result.err
        assert "input/resolution must be one of" in result.err
        assert path.read_text(encoding="utf-8") == before


class TestACutback:
    @pytest.fixture
    def two(self, make_file: MakeFile) -> Path:
        return write_plan(make_file, plan(request(id="a"), request(id="b")))

    def cutback(self, command: PlanCommand, path: Path, *more: str) -> Result:
        return run(
            command,
            "fill",
            str(path),
            "--after",
            "b",
            "--cutback",
            "a",
            "--seconds",
            "2",
            "--action",
            ACTION,
            *more,
        )

    def test_it_opens_on_the_second_given_of_the_earlier_shot(
        self, command: PlanCommand, two: Path
    ) -> None:
        result = self.cutback(command, two, "--at", "1.5")

        assert result.status == EXIT_OK, result.err
        added = requests_in(two)[2]
        assert added["input"]["image_url"] == "@frame:a:1.5"  # type: ignore[index]
        assert added["depends_on"] == ["a"]
        assert added["fills"] == {"after": "b", "kind": "cutback", "seconds": 2}

    def test_it_needs_no_kept_part_of_the_shot_it_follows(
        self, command: PlanCommand, two: Path
    ) -> None:
        assert self.cutback(command, two, "--at", "0").status == EXIT_OK

    def test_it_needs_the_second(self, command: PlanCommand, two: Path) -> None:
        result = self.cutback(command, two)

        assert result.status == EXIT_REFUSED
        assert "--cutback needs --at" in result.err

    def test_the_shot_must_come_before(self, command: PlanCommand, two: Path) -> None:
        result = run(
            command,
            "fill",
            str(two),
            "--after",
            "a",
            "--cutback",
            "b",
            "--at",
            "1",
            "--seconds",
            "2",
            "--action",
            ACTION,
        )

        assert result.status == EXIT_REFUSED
        assert "does not come before a" in result.err

    def test_it_is_not_the_shot_it_follows(self, command: PlanCommand, two: Path) -> None:
        result = run(
            command,
            "fill",
            str(two),
            "--after",
            "b",
            "--cutback",
            "b",
            "--at",
            "1",
            "--seconds",
            "2",
            "--action",
            ACTION,
        )

        assert result.status == EXIT_REFUSED
        assert "does not come before b" in result.err

    def test_the_second_is_not_before_the_start(self, command: PlanCommand, two: Path) -> None:
        result = self.cutback(command, two, "--at", "-1")

        assert result.status == EXIT_REFUSED
        assert "--cutback needs --at" in result.err

    def test_it_must_be_a_take(self, command: PlanCommand, make_file: MakeFile) -> None:
        path = write_plan(make_file, plan(plate(), request()))

        result = run(
            command,
            "fill",
            str(path),
            "--after",
            "clip",
            "--cutback",
            "plate",
            "--at",
            "1",
            "--seconds",
            "2",
            "--action",
            ACTION,
        )

        assert result.status == EXIT_REFUSED
        assert "is no video request" in result.err


H3 = "minimax/h3-max/image-to-video"
H3_INPUT = {
    "prompt": "the vendor weighs the fruit",
    "image_url": "https://example.test/first.png",
    "duration": 5,
    "resolution": "768P",
    "prompt_expansion_mode": "balanced",
    "enable_safety_checker": False,
    "end_image_url": "https://example.test/last.png",
}


def h3_plan(make_file: MakeFile, put_rows: PutRows, **input_changes: object) -> Path:
    """A verified, cut take of a master that sends the fields of its model, not only the basics."""
    body = {key: value for key, value in (H3_INPUT | input_changes).items() if value is not ABSENT}
    path = write_plan(make_file, plan(request(endpoint=H3, input=body, links={"shot_id": "g01"})))
    item = status_as_sent(read_plan(path), state_of(), shipped_schemas()).steps[0]
    assert item.slot is not None
    sent = body | {item.slot.field: item.next_marker}
    take = make_file("generated/clip-t1.mp4", b"a take; only its metrics are read")
    window = {"window": {"from_s": 0.0, "to_s": 2.2}}
    record_metrics(take, SHA, {"window": window}, [Method("window", "1")])
    put_rows(*rows_of(Call("t1", H3, sent, file_path=str(take), file_sha256=SHA)))
    return path


class TestTheFieldsOfTheMaster:
    def test_the_fill_carries_what_the_target_offers_and_leaves_what_it_sets_itself(
        self, pinned: PlanCommand, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        path = h3_plan(make_file, put_rows)

        result = fill(pinned, path, "--seconds", "1.8")

        assert result.status == EXIT_OK, result.err
        assert requests_in(path)[1]["input"] == {
            "prompt": f"{ACTION} {UNTOUCHED}",
            "image_url": "@frame:clip:2.2",
            "resolution": "768P",
            "prompt_expansion_mode": "balanced",
            "enable_safety_checker": False,
            "duration": 3,
        }

    def test_a_field_the_target_requires_and_nothing_gives_is_still_refused(
        self, pinned: PlanCommand, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        path = h3_plan(make_file, put_rows, prompt_expansion_mode=ABSENT)

        result = fill(pinned, path, "--seconds", "1.8")

        assert result.status == EXIT_REFUSED
        assert "input/prompt_expansion_mode is required, but missing" in result.err


class TestSet:
    def test_a_value_set_on_the_command_line_goes_over_the_carried_one(
        self, pinned: PlanCommand, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        path = h3_plan(make_file, put_rows)

        result = fill(
            pinned,
            path,
            "--seconds",
            "1.8",
            "--set",
            "prompt_expansion_mode=disabled",
            "--set",
            "enable_safety_checker=true",
            "--set",
            "sync_mode=true",
        )

        assert result.status == EXIT_OK, result.err
        body = requests_in(path)[1]["input"]
        assert body["prompt_expansion_mode"] == "disabled"  # type: ignore[index]
        assert body["enable_safety_checker"] is True  # type: ignore[index]
        assert body["sync_mode"] is True  # type: ignore[index]

    def test_an_unknown_field_is_refused_by_the_check_and_nothing_is_written(
        self, pinned: PlanCommand, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        path = h3_plan(make_file, put_rows)
        before = path.read_text(encoding="utf-8")

        result = fill(pinned, path, "--seconds", "1.8", "--set", "no_such_field=1")

        assert result.status == EXIT_REFUSED
        assert "no_such_field" in result.err
        assert path.read_text(encoding="utf-8") == before

    def test_a_bad_value_is_refused_by_the_check(
        self, pinned: PlanCommand, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        path = h3_plan(make_file, put_rows)

        result = fill(pinned, path, "--seconds", "1.8", "--set", "resolution=4K")

        assert result.status == EXIT_REFUSED
        assert "resolution" in result.err

    def test_a_setting_without_a_name_or_an_equals_sign_is_a_usage_error(
        self, pinned: PlanCommand, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        path = h3_plan(make_file, put_rows)

        with pytest.raises(SystemExit):
            fill(pinned, path, "--seconds", "1.8", "--set", "sync_mode")


class TestRelativeMedia:
    def test_a_plan_with_a_relative_file_token_is_filled_from_its_own_folder(
        self, command: PlanCommand, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        make_file("film/refs/photo.png", b"a picture")
        take = make_file("film/generated/clip-t1.mp4", b"a take; only its metrics are read")
        record_metrics(
            take, SHA, {"window": {"window": {"from_s": 0.0, "to_s": 2.2}}}, [Method("window", "1")]
        )
        put_rows(*rows_of(Call("t1", CLIP, CLIP_A1, file_path=str(take), file_sha256=SHA)))
        edit = plate(
            id="ref",
            endpoint="google/nano-banana-2.1/edit",
            input={"prompt": "a vendor", "image_urls": ["@file:refs/photo.png"]},
        )
        path = write_plan(make_file, plan(edit, request()), "film/plan.json")

        result = fill(command, path, "--seconds", "1.8")

        assert result.status == EXIT_OK, result.err


class TestTheTakeTheUserKept:
    def two_takes(self, make_file: MakeFile, put_rows: PutRows) -> Path:
        """The older take is the user's pick; the newer one passed its review and ends later."""
        sha_a, sha_b = "a" * 64, "b" * 64
        older = make_file("generated/clip-t1.mp4", b"first take")
        newer = make_file("generated/clip-t2.mp4", b"second take")
        for file, sha, span in ((older, sha_a, (0.0, 3.333)), (newer, sha_b, (1.25, 4.417))):
            window = {"window": {"from_s": span[0], "to_s": span[1]}}
            record_metrics(file, sha, {"window": window}, [Method("window", "1")])
        pick = TakePick("demo", "clip", ("s1", "s2"), "t1", sha_a, ("t2",), True, True, "x", "user")
        put_rows(
            *rows_of(
                Call("t1", CLIP, CLIP_A1, file_path=str(older), file_sha256=sha_a, started=100.0),
                Call("t2", CLIP, CLIP_A2, file_path=str(newer), file_sha256=sha_b, started=200.0),
            ),
            event("reviewed", 300.0, tool_use_id="t2", file_sha256=sha_b, verdict="pass"),
            event("note", 400.0, topic=PICK_TOPIC, **pick_fields(pick)),
        )
        return write_plan(make_file, plan(request(links={"shot_id": "g01"})))

    def test_a_continue_opens_on_the_last_kept_second_of_the_take_the_user_kept(
        self, command: PlanCommand, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        path = self.two_takes(make_file, put_rows)

        result = fill(command, path, "--seconds", "1.8")

        assert result.status == EXIT_OK, result.err
        assert requests_in(path)[1]["input"]["image_url"] == "@frame:clip:3.333"  # type: ignore[index]


class TestTheFolderOfTheFill:
    def test_a_continue_after_a_request_with_the_folder_of_its_shot_gets_a_folder_of_its_own(
        self, command: PlanCommand, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        take = make_file("generated/clip-t1.mp4", b"a take; only its metrics are read")
        window = {"window": {"from_s": 0.0, "to_s": 2.2}}
        record_metrics(take, SHA, {"window": window}, [Method("window", "1")])
        put_rows(*rows_of(Call("t1", CLIP, CLIP_A1, file_path=str(take), file_sha256=SHA)))
        document = plan(request(links={"shot_id": "g01"}, out="media/takes/g01"), film_folder=".")
        path = write_plan(make_file, document)

        result = fill(command, path, "--seconds", "1.8")

        assert result.status == EXIT_OK, result.err
        assert requests_in(path)[1]["out"] == "media/takes/g01-fill"

    def test_a_cutback_after_a_redraw_gets_a_folder_beside_the_redraws_own(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        document = plan(
            request(id="a", out="media/takes/a"),
            request(id="b-redraw1", out="media/takes/b"),
            film_folder=".",
        )
        path = write_plan(make_file, document)

        result = run(
            command,
            "fill",
            str(path),
            "--after",
            "b-redraw1",
            "--cutback",
            "a",
            "--at",
            "1",
            "--seconds",
            "2",
            "--action",
            ACTION,
        )

        assert result.status == EXIT_OK, result.err
        assert requests_in(path)[2]["out"] == "media/takes/b-redraw1-fill"

    def test_a_request_with_no_folder_gives_the_fill_none(
        self, command: PlanCommand, made: Path
    ) -> None:
        fill(command, made, "--seconds", "1.8")

        assert "out" not in requests_in(made)[1]


class TestTheTakeNoFindingHolds:
    def test_a_continue_opens_on_the_take_the_cut_uses_when_the_newer_one_is_held(
        self,
        command: PlanCommand,
        make_file: MakeFile,
        put_rows: PutRows,
        journal_rig: JournalRig,
    ) -> None:
        """No pick and no review in the ledger: only a judge verdict and a blocker on the newer."""
        sha_a, sha_b = "a" * 64, "b" * 64
        older = make_file("generated/clip-t1.mp4", b"first take")
        newer = make_file("generated/clip-t2.mp4", b"second take")
        for file, sha, span in ((older, sha_a, (0.0, 3.333)), (newer, sha_b, (1.25, 4.417))):
            window = {"window": {"from_s": span[0], "to_s": span[1]}}
            record_metrics(file, sha, {"window": window}, [Method("window", "1")])
        put_rows(
            *rows_of(
                Call("t1", CLIP, CLIP_A1, file_path=str(older), file_sha256=sha_a, started=100.0),
                Call("t2", CLIP, CLIP_A2, file_path=str(newer), file_sha256=sha_b, started=200.0),
            )
        )
        lay(newer, record_of("flag", Fault("support"), sha256=sha_b))
        journal_rig.verdict("t2", "redo", by="judge", sha=sha_b, endpoint=CLIP)
        path = write_plan(make_file, plan(request(links={"shot_id": "g01"})))

        result = fill(command, path, "--seconds", "1.8")

        assert result.status == EXIT_OK, result.err
        assert requests_in(path)[1]["input"]["image_url"] == "@frame:clip:3.333"  # type: ignore[index]
