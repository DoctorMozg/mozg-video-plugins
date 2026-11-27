"""`falkit models drift`: the input schemas that fal sent, set beside the pinned ones."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fal_cmd_docs import Result, document_of, object_at, objects_at, run
from fal_drift_docs import FIELDS, OTHER, PROMPT, TODAY, TOY, pin, save_schema
from fal_inputs_docs import PRICED, SHIPPED
from fal_ledger_docs import FakeClock
from fal_schema_docs import openapi_document
from fal_seen_docs import FAL_KEY, SCHEMA, SECRETS, all_text
from falkit.cli import main
from falkit.drift_cli import ModelsCommand
from falkit.drift_render import MAX_ROWS_PER_KIND
from falkit.schemas import PinnedSchemas
from falkit.schemas_index import INDEX_NAME
from falkit.seen_schemas import SavedSchemas
from falkit.seen_store import SeenStore

HEAD = "Input schemas that fal sent, against the pinned ones:"
SAME_LINE = f"same   {TOY}: no difference (saved 2026-10-24, pinned 2026-10-01)"
NEWER_PROMPT = {**PROMPT, "minLength": 5}
REPIN = "scripts/pin_schemas.py --refresh pins the schema again."


def no_pins() -> PinnedSchemas:
    raise AssertionError("the pinned schemas must not be opened when nothing is saved")


@pytest.fixture
def pins(tmp_path: Path) -> Path:
    return tmp_path / "pins"


def command_for(seen_store: SeenStore, source: PinnedSchemas) -> ModelsCommand:
    return ModelsCommand(lambda: SavedSchemas(seen_store, lambda: TODAY), lambda: source)


@pytest.fixture
def same(seen_store: SeenStore, pins: Path) -> ModelsCommand:
    save_schema(seen_store, TOY, FIELDS)
    return command_for(seen_store, pin(pins, {TOY: FIELDS}))


@pytest.fixture
def drifted(seen_store: SeenStore, pins: Path) -> ModelsCommand:
    save_schema(seen_store, TOY, {"prompt": NEWER_PROMPT, "seed": {"type": "integer"}})
    return command_for(seen_store, pin(pins, {TOY: {"prompt": PROMPT}}))


def lines_of(result: Result) -> list[str]:
    return result.out.splitlines()


def endpoint_rows(result: Result) -> list[str]:
    """The endpoint of each row of the text, in the order printed."""
    rows = [line for line in lines_of(result) if line.startswith(("DRIFT", "same", "--"))]
    return [row.split(":")[0].split()[-1] for row in rows]


class TestNothingSaved:
    def test_it_says_how_to_get_a_schema_and_succeeds(self, seen_store: SeenStore) -> None:
        result = run(ModelsCommand(lambda: SavedSchemas(seen_store), no_pins), "drift")

        assert (result.status, result.err) == (0, "")
        assert result.out.startswith("No schema that fal sent is saved yet.")
        assert "get_model_schema" in result.out

    def test_the_json_has_no_endpoints(self, seen_store: SeenStore) -> None:
        result = run(ModelsCommand(lambda: SavedSchemas(seen_store), no_pins), "drift", "--json")

        assert result.status == 0
        assert document_of(result) == {"differing": 0, "compared": 0, "endpoints": []}


class TestTheText:
    def test_a_schema_that_is_the_same_succeeds(self, same: ModelsCommand) -> None:
        result = run(same, "drift")

        assert (result.status, result.err) == (0, "")
        assert lines_of(result) == [
            HEAD,
            SAME_LINE,
            "",
            "Every compared schema is the same as the pinned one.",
        ]

    def test_differences_come_grouped_by_kind_and_end_the_run_with_status_1(
        self, drifted: ModelsCommand
    ) -> None:
        result = run(drifted, "drift")

        assert result.status == 1
        assert lines_of(result) == [
            HEAD,
            f"DRIFT  {TOY}: 2 differences (saved 2026-10-24, pinned 2026-10-01)",
            "    field_added (1)",
            "      seed: added (integer)",
            "    limit_changed (1)",
            "      prompt: minLength changed from 1 to 5",
            "",
            f"Endpoints that differ: 1 of 1 compared. A difference is a change at fal, or a "
            f"pin that has aged: {REPIN}",
        ]

    def test_one_difference_is_not_plural(self, seen_store: SeenStore, pins: Path) -> None:
        save_schema(seen_store, TOY, {"prompt": PROMPT, "seed": {"type": "integer"}})
        command = command_for(seen_store, pin(pins, {TOY: {"prompt": PROMPT}}))

        assert f"DRIFT  {TOY}: 1 difference (" in run(command, "drift").out

    def test_the_kinds_follow_their_own_order_whatever_the_document_order_is(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        save_schema(seen_store, TOY, {"prompt": NEWER_PROMPT, "seed": {"type": "integer"}})
        command = command_for(seen_store, pin(pins, {TOY: {"prompt": PROMPT}}))

        lines = lines_of(run(command, "drift"))
        headings = [line for line in lines if line.startswith("    ") and line[4] != " "]
        kinds = [line.split()[0] for line in headings]

        assert kinds == ["field_added", "limit_changed"]

    def test_the_endpoints_are_sorted_and_the_footer_counts_the_compared_ones(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        save_schema(seen_store, OTHER, FIELDS)
        save_schema(seen_store, TOY, {"prompt": NEWER_PROMPT})
        command = command_for(seen_store, pin(pins, {TOY: {"prompt": PROMPT}}))

        result = run(command, "drift")

        assert endpoint_rows(result) == [TOY, OTHER]
        assert lines_of(result)[-1].startswith("Endpoints that differ: 1 of 1 compared.")

    def test_an_endpoint_that_is_not_pinned_is_listed_with_the_reason(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        save_schema(seen_store, OTHER, FIELDS)
        command = command_for(seen_store, pin(pins, {TOY: FIELDS}))

        result = run(command, "drift")

        assert result.status == 0
        assert f"--     {OTHER}: not compared: no schema is pinned for 'toy/other'; " in result.out
        assert "(saved 2026-10-24)" in result.out
        assert lines_of(result)[-1] == "No saved schema could be compared with a pinned one."

    def test_a_schema_that_cannot_be_read_is_listed_with_the_reason(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        seen_store.save(SCHEMA, TOY, {"title": "something else"})
        command = command_for(seen_store, pin(pins, {TOY: FIELDS}))

        result = run(command, "drift")

        assert result.status == 0
        assert (
            f"--     {TOY}: not compared: the saved answer for {TOY} has no input schema that can "
            "be read: no input schema is recognised in the answer; its keys are title"
        ) in result.out

    def test_only_the_first_rows_of_a_kind_are_listed(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        extra = MAX_ROWS_PER_KIND + 5
        added = {f"field{number:02d}": {"type": "string"} for number in range(extra)}
        save_schema(seen_store, TOY, {"prompt": PROMPT, **added})
        command = command_for(seen_store, pin(pins, {TOY: {"prompt": PROMPT}}))

        result = run(command, "drift")

        assert f"    field_added ({extra})" in result.out
        assert "field00: added" in result.out
        assert f"field{MAX_ROWS_PER_KIND:02d}: added" not in result.out
        assert "      ... and 5 more, all of them are in --json" in result.out


class TestTheJson:
    def test_a_drift_has_every_row_grouped_by_kind(self, drifted: ModelsCommand) -> None:
        result = run(drifted, "drift", "--json")

        assert result.status == 1
        document = document_of(result)
        assert (document["differing"], document["compared"]) == (1, 1)
        assert objects_at(document, "endpoints") == [
            {
                "endpoint": TOY,
                "compared": True,
                "reason": "",
                "saved": "2026-10-24",
                "pinned": "2026-10-01",
                "count": 2,
                "changes": {
                    "field_added": [
                        {
                            "path": "seed",
                            "text": "seed: added (integer)",
                            "old": [],
                            "new": ["integer"],
                            "keyword": "",
                        }
                    ],
                    "limit_changed": [
                        {
                            "path": "prompt",
                            "text": "prompt: minLength changed from 1 to 5",
                            "old": [1],
                            "new": [5],
                            "keyword": "minLength",
                        }
                    ],
                },
            }
        ]

    def test_a_schema_that_is_the_same_has_no_changes(self, same: ModelsCommand) -> None:
        result = run(same, "drift", "--json")

        assert result.status == 0
        (entry,) = objects_at(document_of(result), "endpoints")
        assert (entry["compared"], entry["count"], entry["changes"]) == (True, 0, {})

    def test_a_schema_that_was_not_compared_has_the_reason_and_no_changes(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        save_schema(seen_store, OTHER, FIELDS)
        command = command_for(seen_store, pin(pins, {TOY: FIELDS}))

        (entry,) = objects_at(document_of(run(command, "drift", "--json")), "endpoints")

        assert entry["compared"] is False
        assert str(entry["reason"]).startswith("no schema is pinned for 'toy/other'")
        assert (entry["saved"], entry["pinned"], entry["count"]) == ("2026-10-24", None, 0)

    def test_the_json_keeps_all_the_rows_the_text_cuts(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        extra = MAX_ROWS_PER_KIND + 5
        added = {f"field{number:02d}": {"type": "string"} for number in range(extra)}
        save_schema(seen_store, TOY, {"prompt": PROMPT, **added})
        command = command_for(seen_store, pin(pins, {TOY: {"prompt": PROMPT}}))

        (entry,) = objects_at(document_of(run(command, "drift", "--json")), "endpoints")

        assert entry["count"] == extra


class TestWhatIsNeverShown:
    @pytest.mark.parametrize("name", list(SECRETS))
    @pytest.mark.parametrize("flags", [[], ["--json"]], ids=["text", "json"])
    def test_a_credential_inside_a_saved_answer_is_not_printed(
        self, seen_store: SeenStore, pins: Path, name: str, flags: list[str]
    ) -> None:
        text, hidden = SECRETS[name]
        document = openapi_document(TOY, {"prompt": {**PROMPT, "description": text}})
        seen_store.save(SCHEMA, TOY, document)
        command = command_for(seen_store, pin(pins, {TOY: FIELDS}))

        result = run(command, "drift", *flags)

        assert hidden not in result.out + result.err
        assert "masked: the answer looked like a secret" in result.out

    @pytest.mark.parametrize("flags", [[], ["--json"]], ids=["text", "json"])
    def test_the_key_of_the_environment_is_never_printed(
        self, same: ModelsCommand, monkeypatch: pytest.MonkeyPatch, flags: list[str]
    ) -> None:
        monkeypatch.setenv("FAL_KEY", FAL_KEY)

        result = run(same, "drift", *flags)

        assert FAL_KEY not in result.out + result.err

    def test_control_characters_of_a_field_name_do_not_reach_the_terminal(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        name = "evil\x1b31m"
        save_schema(seen_store, TOY, {"prompt": PROMPT, name: {"type": "string"}})
        command = command_for(seen_store, pin(pins, {TOY: {"prompt": PROMPT}}))

        text, as_json = run(command, "drift"), run(command, "drift", "--json")

        assert "\x1b" not in text.out
        assert "evil?31m: added (string)" in text.out
        assert as_json.out.isascii()
        (entry,) = objects_at(document_of(as_json), "endpoints")
        added = objects_at(object_at(entry, "changes"), "field_added")
        assert [row["path"] for row in added] == [name]


class TestRunning:
    def test_it_writes_nothing_into_the_store(
        self, drifted: ModelsCommand, seen_store: SeenStore
    ) -> None:
        before = all_text(seen_store.folder)

        run(drifted, "drift")
        run(drifted, "drift", "--json")

        assert all_text(seen_store.folder) == before

    def test_the_default_command_reads_the_default_store_and_the_shipped_pins(
        self, clock: FakeClock
    ) -> None:
        endpoint = PRICED[0]
        clock.now += 365 * 86_400
        SeenStore.at_default_home().save(SCHEMA, endpoint, SHIPPED.document(endpoint))

        result = run(ModelsCommand(), "drift")

        assert result.status == 0
        assert f"same   {endpoint}: no difference" in result.out

    def test_the_command_line_runs_it_and_returns_its_status(
        self, drifted: ModelsCommand, capsys: pytest.CaptureFixture[str]
    ) -> None:
        status = main(["models", "drift", "--json"], commands=[drifted])

        assert status == 1
        assert '"differing": 1' in capsys.readouterr().out

    def test_an_action_is_required(self, drifted: ModelsCommand) -> None:
        with pytest.raises(SystemExit) as caught:
            main(["models"], commands=[drifted])

        assert caught.value.code == 2

    def test_a_pinned_index_that_is_damaged_is_refused_with_a_status_and_a_reason(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        save_schema(seen_store, TOY, FIELDS)
        pin(pins, {TOY: FIELDS})
        (pins / INDEX_NAME).write_text("not json", encoding="utf-8")
        command = ModelsCommand(lambda: SavedSchemas(seen_store), lambda: PinnedSchemas(pins))

        result = run(command, "drift")

        assert result.status == 1
        assert result.out == ""
        assert result.err.startswith("falkit: ")

    def test_a_home_that_cannot_be_found_is_refused_with_a_status_and_a_reason(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FAL_MEDIA_HOME", "relative/home")

        result = run(ModelsCommand(), "drift")

        assert result.status == 1
        assert "FAL_MEDIA_HOME must be an absolute path" in result.err

    def test_the_age_of_the_day_does_not_change_what_is_compared(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        save_schema(seen_store, TOY, FIELDS)
        source = pin(pins, {TOY: FIELDS})
        later = ModelsCommand(
            lambda: SavedSchemas(seen_store, lambda: date(2027, 1, 1)), lambda: source
        )

        assert SAME_LINE in run(later, "drift").out
