"""One proposed change of dvr-init and the plan that holds them: invariants, text and JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from dvrkit.init_files import DIGEST_LENGTH, digest
from dvrkit.init_items import Item, Plan, State

CONFIG_FILE = Path("/home/user/.config/davinci-resolve/config.json")
SETTINGS_FILE = Path("/work/reel/.claude/settings.local.json")
PROJECT = Path("/work/reel")


def created(**changes: Any) -> Item:  # noqa: ANN401
    fields: dict[str, Any] = {
        "id": "config",
        "title": "Render folders the guard allows",
        "path": CONFIG_FILE,
        "state": State.CREATE,
        "after": '{\n  "render_roots": [\n    "/mnt/render"\n  ]\n}\n',
    }
    return Item(**{**fields, **changes})


def updated(**changes: Any) -> Item:  # noqa: ANN401
    fields: dict[str, Any] = {
        "id": "permissions",
        "title": "Read-only tools run without a prompt",
        "path": SETTINGS_FILE,
        "state": State.UPDATE,
        "before": '{\n  "model": "x"\n}\n',
        "after": '{\n  "model": "x",\n  "permissions": {}\n}\n',
    }
    return Item(**{**fields, **changes})


def unchanged(**changes: Any) -> Item:  # noqa: ANN401
    fields: dict[str, Any] = {
        "id": "permissions",
        "title": "Read-only tools run without a prompt",
        "path": SETTINGS_FILE,
        "state": State.SAME,
        "before": "{}\n",
        "after": "{}\n",
        "note": "every rule is in place already",
    }
    return Item(**{**fields, **changes})


def blocked(**changes: Any) -> Item:  # noqa: ANN401
    fields: dict[str, Any] = {
        "id": "permissions",
        "title": "Read-only tools run without a prompt",
        "path": SETTINGS_FILE,
        "state": State.BLOCKED,
        "note": f"{SETTINGS_FILE} is not valid JSON: Expecting value",
    }
    return Item(**{**fields, **changes})


def plan_of(*items: Item) -> Plan:
    return Plan("local", PROJECT, items)


class TestInvariants:
    def test_a_created_file_has_no_earlier_text(self) -> None:
        with pytest.raises(ValueError, match=r"^a create item has no text before"):
            created(before="{}\n")

    def test_a_created_file_needs_the_text_to_write(self) -> None:
        with pytest.raises(ValueError, match=r"^a create item needs the text to write"):
            created(after=None)

    def test_an_update_needs_the_old_and_a_different_new_text(self) -> None:
        with pytest.raises(ValueError, match=r"^an update item needs the text before"):
            updated(before=None)
        with pytest.raises(ValueError, match=r"^an update item must change the text"):
            updated(after="same\n", before="same\n")

    def test_an_unchanged_item_keeps_the_text_as_it_is(self) -> None:
        with pytest.raises(ValueError, match=r"^a same item must keep the text"):
            unchanged(after="{\n}\n")

    def test_an_unchanged_item_may_have_no_file_at_all(self) -> None:
        assert unchanged(before=None, after=None).digest is None

    def test_a_blocked_item_has_nothing_to_write_and_says_why(self) -> None:
        with pytest.raises(ValueError, match=r"^a blocked item has no text to write"):
            blocked(after="{}\n")
        with pytest.raises(ValueError, match=r"^a blocked item must say why"):
            blocked(note="")

    @pytest.mark.parametrize("item_id", ["", "  "])
    def test_an_item_needs_an_id(self, item_id: str) -> None:
        with pytest.raises(ValueError, match=r"^an item needs an id"):
            created(id=item_id)

    def test_a_note_is_one_line_without_control_characters(self) -> None:
        item = blocked(note="line one\nline\x1b[31m two")
        assert item.note == "line one line?[31m two"


class TestToWrite:
    def test_a_create_and_an_update_have_the_text_they_would_write(self) -> None:
        assert created().to_write == created().after
        assert updated().to_write == updated().after

    def test_an_item_that_changes_nothing_has_no_text_to_write(self) -> None:
        assert unchanged().to_write is None
        assert unchanged(before=None, after=None).to_write is None
        assert blocked().to_write is None


class TestDigestAndDiff:
    def test_a_change_is_named_by_the_digest_of_its_text(self) -> None:
        item = updated()
        assert item.digest == digest("permissions", SETTINGS_FILE, item.after or "")
        assert len(item.digest or "") == DIGEST_LENGTH

    def test_nothing_to_write_has_no_digest_to_approve(self) -> None:
        assert unchanged().digest is None
        assert blocked().digest is None

    def test_a_created_file_is_shown_against_nothing(self) -> None:
        shown = created().diff.splitlines()
        assert shown[0] == "--- /dev/null"
        assert shown[1] == f"+++ {CONFIG_FILE} (proposed)"

    def test_an_update_shows_what_is_added(self) -> None:
        assert '+  "permissions": {}' in updated().diff.splitlines()

    def test_an_unchanged_or_blocked_item_has_no_diff(self) -> None:
        assert unchanged().diff == ""
        assert blocked().diff == ""


class TestPlan:
    def test_an_item_is_found_by_its_id(self) -> None:
        plan = plan_of(created(), updated())
        assert plan.item("permissions") == updated()
        assert plan.item("nothing") is None

    def test_it_fails_only_when_an_item_is_blocked(self) -> None:
        assert plan_of(created(), updated(), unchanged(id="other")).exit_code == 0
        assert plan_of(created(), blocked()).exit_code == 1

    def test_an_empty_plan_is_valid(self) -> None:
        plan = plan_of()
        assert plan.exit_code == 0
        assert plan.render().splitlines()[-1] == "plan: 0 create, 0 update, 0 same, 0 blocked"

    def test_two_items_cannot_share_an_id(self) -> None:
        with pytest.raises(ValueError, match=r"^item ids must be unique, got 'config' twice"):
            plan_of(created(), created())

    def test_the_scope_must_be_named(self) -> None:
        with pytest.raises(ValueError, match=r"^a plan needs a scope"):
            Plan(" ", PROJECT, ())

    def test_the_project_folder_must_be_absolute(self) -> None:
        with pytest.raises(ValueError, match=r"^project_dir must be an absolute path"):
            Plan("local", Path("reel"), ())


class TestText:
    def test_every_item_is_a_block_with_its_tag_title_and_the_way_to_approve_it(self) -> None:
        lines = plan_of(created()).render().splitlines()
        assert lines[0] == "plan: scope local, project /work/reel"
        assert lines[1] == ""
        assert lines[2] == f"[create ] config: {CONFIG_FILE}"
        assert lines[3] == "          Render folders the guard allows"
        assert lines[4] == f"          approve with: config={created().digest}"
        assert lines[5] == "--- /dev/null"

    def test_the_summary_counts_every_state(self) -> None:
        plan = plan_of(created(), updated(), unchanged(id="a"), blocked(id="b"), blocked(id="c"))
        assert plan.render().splitlines()[-1] == "plan: 1 create, 1 update, 1 same, 2 blocked"

    def test_an_unchanged_item_says_why_nothing_changes_and_has_nothing_to_approve(self) -> None:
        text = plan_of(unchanged()).render()
        assert "[same   ] permissions:" in text
        assert "          every rule is in place already" in text
        assert "approve with" not in text

    def test_a_blocked_item_says_what_stops_it(self) -> None:
        text = plan_of(blocked()).render()
        assert "[BLOCKED] permissions:" in text
        assert f"          {SETTINGS_FILE} is not valid JSON: Expecting value" in text
        assert "approve with" not in text

    def test_the_diff_follows_the_block_unindented_so_that_it_can_be_copied(self) -> None:
        lines = plan_of(updated()).render().splitlines()
        assert f"--- {SETTINGS_FILE} (current)" in lines
        assert '+  "permissions": {}' in lines

    def test_items_are_separated_by_a_blank_line(self) -> None:
        text = plan_of(unchanged(id="a"), unchanged(id="b")).render()
        assert "\n\n[same   ] b:" in text

    def test_a_long_path_is_cut_in_the_header_of_a_block(self) -> None:
        item = created(path=Path("/" + "x" * 500 + "/config.json"))
        header = plan_of(item).render().splitlines()[2]
        assert len(header) < 300
        assert "…" in header

    def test_a_long_title_is_cut(self) -> None:
        item = created(title="t" * 500)
        line = plan_of(item).render().splitlines()[3]
        assert len(line) < 300
        assert line.endswith("…")

    def test_a_long_project_folder_is_cut_in_the_header(self) -> None:
        header = Plan("local", Path("/" + "p" * 500), ()).render().splitlines()[0]
        assert len(header) < 300
        assert "…" in header

    def test_a_path_with_control_characters_is_shown_safely(self) -> None:
        item = created(path=Path("/home/user/\x1b[31mconfig.json"))
        assert "\x1b" not in plan_of(item).render().splitlines()[2]


class TestJson:
    def test_it_carries_the_scope_the_project_and_every_item(self) -> None:
        data = json.loads(plan_of(created(), unchanged(id="a")).as_json())
        assert (data["scope"], data["project_dir"]) == ("local", "/work/reel")
        assert [item["id"] for item in data["items"]] == ["config", "a"]
        assert data["ok"] is True

    def test_an_item_carries_what_a_reader_needs_to_approve_it(self) -> None:
        (item,) = json.loads(plan_of(created()).as_json())["items"]
        assert item == {
            "id": "config",
            "title": "Render folders the guard allows",
            "path": str(CONFIG_FILE),
            "state": "create",
            "digest": created().digest,
            "note": "",
            "diff": created().diff,
        }

    def test_items_without_a_digest_say_so(self) -> None:
        items = json.loads(plan_of(unchanged(id="a"), blocked(id="b")).as_json())["items"]
        assert [item["digest"] for item in items] == [None, None]

    def test_a_blocked_plan_is_not_ok(self) -> None:
        assert json.loads(plan_of(blocked()).as_json())["ok"] is False

    def test_a_name_with_control_characters_stays_exact(self) -> None:
        path = Path("/home/user/\x1b[31mconfig.json")
        (item,) = json.loads(plan_of(created(path=path)).as_json())["items"]
        assert item["path"] == str(path)
