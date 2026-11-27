"""The doctor's look at what ages: price facts, pinned schemas, tool rows and saved answers."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import pytest
from fal_doctor_docs import TODAY, ago, damage, pin_on_days, raising
from fal_drift_docs import OTHER, TOY, save_schema
from fal_model_docs import fact_entry, with_facts
from fal_seen_docs import CLIP, FAL_KEY, MUSIC, PRICING, SCHEMA, clip_body, music_body
from fal_tool_docs import document, row, with_tool
from falkit.config import MODELS_PATH, STALE_AFTER_DAYS, TOOLS_PATH
from falkit.doctor_data import (
    prices_finding,
    schemas_finding,
    seen_finding,
    tools_finding,
)
from falkit.doctor_finding import MAX_NAMED, Finding
from falkit.models import ModelDataError, Models
from falkit.schemas import PinnedSchemas
from falkit.seen_store import SeenAudit, SeenStorageError, SeenStore
from falkit.tools import ToolDataError, ToolTable

LIMIT = timedelta(days=STALE_AFTER_DAYS)


def models_verified(*days: date) -> Callable[[], Models]:
    """Price data with one fact for each day, named f0, f1 and so on."""
    facts = {f"f{n}": fact_entry(verified_on=day.isoformat()) for n, day in enumerate(days)}
    return lambda: Models.parse(with_facts(facts))


def tools_verified(*days: date) -> Callable[[], ToolTable]:
    """A tools table with a row for each day, named t0, t1 and so on."""
    rows = {f"t{n}": row(verified_on=day.isoformat()) for n, day in enumerate(days)}
    return lambda: ToolTable.parse(document(tools=rows))


class TestPrices:
    def test_the_shipped_facts_are_fresh_on_the_day_they_were_read(self) -> None:
        found = prices_finding(Models.load, TODAY)

        assert (found.check, found.status, found.fix) == ("prices", "ok", "")
        assert found.detail == f"{len(Models.load().facts())} price facts, none older than 90 days"

    def test_the_shipped_facts_all_go_stale_once_the_newest_is_past_the_limit(self) -> None:
        facts = Models.load().facts()
        newest = max(fact.verified_on for fact in facts)

        found = prices_finding(Models.load, newest + LIMIT + timedelta(days=1))

        assert found.status == "warn"
        assert found.detail.startswith(f"{len(facts)} of {len(facts)}")

    def test_a_fact_of_exactly_90_days_is_still_fresh_and_one_day_more_is_not(self) -> None:
        fresh = prices_finding(models_verified(ago(TODAY, 90)), TODAY)
        stale = prices_finding(models_verified(ago(TODAY, 91)), TODAY)

        assert (fresh.status, stale.status) == ("ok", "warn")

    def test_a_stale_fact_is_named_with_its_day_and_age(self) -> None:
        found = prices_finding(models_verified(ago(TODAY, 3), ago(TODAY, 145)), TODAY)

        assert found.status == "warn"
        assert found.detail == (
            "1 of 2 price facts are older than 90 days, so what they say may have changed: "
            f"toy:f1 ({ago(TODAY, 145).isoformat()}, 145 days old)"
        )

    def test_the_fix_says_where_to_read_and_what_to_set(self) -> None:
        found = prices_finding(models_verified(ago(TODAY, 200)), TODAY)

        assert "source_url" in found.fix
        assert "verified_on" in found.fix
        assert str(MODELS_PATH) in found.fix

    def test_the_oldest_come_first_and_only_a_few_are_named(self) -> None:
        count = MAX_NAMED + 3
        found = prices_finding(models_verified(*[ago(TODAY, 100 + n) for n in range(count)]), TODAY)

        oldest = [f"toy:f{count - 1 - n} (" for n in range(MAX_NAMED)]
        places = [found.detail.index(name) for name in oldest]
        assert f"{count} of {count} price facts" in found.detail
        assert places == sorted(places)
        assert f"toy:f{count - MAX_NAMED - 1} (" not in found.detail
        assert found.detail.endswith(" and 3 more")

    def test_a_fact_from_the_future_is_not_stale(self) -> None:
        assert prices_finding(models_verified(TODAY + timedelta(days=30)), TODAY).status == "ok"

    def test_data_that_cannot_be_read_fails_and_says_how_to_restore_it(self) -> None:
        found = prices_finding(
            raising(ModelDataError("price data x: bad JSON\nline 2\x1b[0m")), TODAY
        )

        assert found.status == "fail"
        assert found.detail == "the price facts cannot be read: price data x: bad JSON line 2?[0m"
        assert str(MODELS_PATH) in found.fix
        assert "reinstall the plugin" in found.fix


class TestSchemas:
    def pinned(self, tmp_path: Path, **days: date) -> Callable[[], PinnedSchemas]:
        """Pins the toy endpoints named by the keywords (toy, other) on the days given."""
        names = {"toy": TOY, "other": OTHER}
        return lambda: pin_on_days(
            tmp_path / "pins", {names[key]: day for key, day in days.items()}
        )

    def test_the_shipped_pins_are_fresh_on_the_day_they_were_fetched(self) -> None:
        found = schemas_finding(PinnedSchemas, TODAY)

        assert (found.check, found.status, found.fix) == ("schemas", "ok", "")
        assert found.detail == (
            f"{len(PinnedSchemas().endpoints())} pinned schemas, none older than 90 days"
        )

    def test_a_pin_is_named_with_its_day_and_the_fix_runs_the_pin_script(
        self, tmp_path: Path
    ) -> None:
        found = schemas_finding(self.pinned(tmp_path, toy=ago(TODAY, 120)), TODAY)

        assert found.status == "warn"
        assert found.detail == (
            "1 of 1 pinned schemas are older than 90 days, so what they say may have changed: "
            f"{TOY} ({ago(TODAY, 120).isoformat()}, 120 days old)"
        )
        assert "pin_schemas.py --refresh" in found.fix
        assert "no key" in found.fix

    def test_only_the_old_pins_are_named(self, tmp_path: Path) -> None:
        load = self.pinned(tmp_path, toy=ago(TODAY, 5), other=ago(TODAY, 100))

        found = schemas_finding(load, TODAY)

        assert found.detail.startswith("1 of 2 pinned schemas")
        assert OTHER in found.detail
        assert f"{TOY} (" not in found.detail

    def test_the_day_of_the_doctor_decides(self, tmp_path: Path) -> None:
        load = self.pinned(tmp_path, toy=ago(TODAY, 10))

        assert schemas_finding(load, TODAY).status == "ok"
        assert schemas_finding(load, TODAY + timedelta(days=200)).status == "warn"

    def test_a_pin_of_exactly_90_days_is_still_fresh_and_one_day_more_is_not(
        self, tmp_path: Path
    ) -> None:
        fresh = schemas_finding(self.pinned(tmp_path, toy=ago(TODAY, 90)), TODAY)
        stale = schemas_finding(self.pinned(tmp_path, toy=ago(TODAY, 91)), TODAY)

        assert (fresh.status, stale.status) == ("ok", "warn")

    def test_a_folder_without_an_index_fails_and_says_how_to_restore_it(
        self, tmp_path: Path
    ) -> None:
        found = schemas_finding(lambda: PinnedSchemas(tmp_path / "nowhere"), TODAY)

        assert found.status == "fail"
        assert found.detail.startswith("the pinned schemas cannot be read: schema index")
        assert "pin_schemas.py --refresh" in found.fix
        assert "reinstall the plugin" in found.fix


class TestTools:
    def test_the_shipped_rows_are_fresh_on_the_day_they_were_read(self) -> None:
        found = tools_finding(ToolTable.load, TODAY)

        assert (found.check, found.status, found.fix) == ("tools", "ok", "")
        assert found.detail == f"{len(ToolTable.load().rows())} tool rows, none older than 90 days"

    def test_a_stale_row_is_named_and_the_fix_points_at_the_file(self) -> None:
        found = tools_finding(tools_verified(ago(TODAY, 1), ago(TODAY, 91)), TODAY)

        assert found.status == "warn"
        assert found.detail == (
            "1 of 2 tool rows are older than 90 days, so what they say may have changed: "
            f"t1 ({ago(TODAY, 91).isoformat()}, 91 days old)"
        )
        assert str(TOOLS_PATH) in found.fix

    def test_a_row_of_exactly_90_days_is_still_fresh(self) -> None:
        assert tools_finding(tools_verified(ago(TODAY, 90)), TODAY).status == "ok"

    def test_a_table_with_one_more_row_counts_it(self) -> None:
        load = lambda: ToolTable.parse(with_tool("extra", row(verified_on="2026-01-01")))  # noqa: E731

        assert tools_finding(load, TODAY).detail.startswith("1 of 3 tool rows")

    def test_data_that_cannot_be_read_fails(self) -> None:
        found = tools_finding(raising(ToolDataError("tools data x is not valid JSON")), TODAY)

        assert found.status == "fail"
        assert found.detail == "the tool rows cannot be read: tools data x is not valid JSON"
        assert str(TOOLS_PATH) in found.fix


class TestAnswers:
    def test_a_store_that_does_not_exist_is_ok_and_stays_absent(
        self, seen_store: SeenStore
    ) -> None:
        found = seen_finding(seen_store)

        assert (found.check, found.status, found.fix) == ("answers", "ok", "")
        assert found.detail == "no answer of get_pricing or get_model_schema is saved yet"
        assert not seen_store.folder.exists()

    def test_the_answers_of_both_tools_are_counted(self, seen_store: SeenStore) -> None:
        seen_store.save(PRICING, MUSIC, music_body())
        seen_store.save(PRICING, CLIP, clip_body())
        save_schema(seen_store, CLIP)

        assert seen_finding(seen_store).detail == "3 saved answers, all of them can be read"

    def test_a_file_that_cannot_be_read_back_is_named_with_its_tool(
        self, seen_store: SeenStore
    ) -> None:
        seen_store.save(PRICING, MUSIC, music_body())
        (name,) = damage(seen_store, PRICING, MUSIC, text="{not json")

        found = seen_finding(seen_store)

        assert found.status == "warn"
        assert found.detail.startswith(
            f"1 of 2 saved answers cannot be read: {PRICING}/{MUSIC}/{name}: "
        )
        assert str(seen_store.folder) in found.fix
        assert "delete those files" in found.fix

    def test_the_same_endpoint_under_two_tools_is_told_apart(self, seen_store: SeenStore) -> None:
        seen_store.save(PRICING, MUSIC, music_body())
        seen_store.save(SCHEMA, MUSIC, music_body())
        damage(seen_store, PRICING, MUSIC)
        damage(seen_store, SCHEMA, MUSIC)

        found = seen_finding(seen_store)

        assert f"{PRICING}/{MUSIC}/" in found.detail
        assert f"{SCHEMA}/{MUSIC}/" in found.detail

    def test_only_the_first_few_files_are_named(self, seen_store: SeenStore) -> None:
        seen_store.save(PRICING, MUSIC, music_body())
        damage(seen_store, PRICING, MUSIC, count=MAX_NAMED + 2)

        found = seen_finding(seen_store)

        assert found.detail.startswith(f"{MAX_NAMED + 2} of {MAX_NAMED + 3} saved answers")
        assert found.detail.endswith(" and 2 more")

    def test_a_secret_in_what_the_store_reports_is_masked(self, fal_home: Path) -> None:
        class Leaky(SeenStore):
            def audit(self, tool: str) -> SeenAudit:
                return SeenAudit(1, 0, (f"{MUSIC}/x.json: rejected {FAL_KEY}",))

        found = seen_finding(Leaky(fal_home / "seen"))

        assert FAL_KEY not in found.detail
        assert FAL_KEY not in found.fix

    @pytest.mark.parametrize(
        "error", [SeenStorageError("the folder is a file"), PermissionError("denied")]
    )
    def test_a_store_that_cannot_be_looked_through_is_a_warning(
        self, fal_home: Path, error: Exception
    ) -> None:
        class Broken(SeenStore):
            def audit(self, tool: str) -> SeenAudit:
                raise error

        found = seen_finding(Broken(fal_home / "seen"))

        assert found.status == "warn"
        assert found.detail.startswith("the saved answers cannot be looked through: ")
        assert str(fal_home / "seen") in found.fix


def test_every_finding_of_this_module_names_its_check() -> None:
    findings: list[Finding] = [
        prices_finding(Models.load, TODAY),
        schemas_finding(PinnedSchemas, TODAY),
        tools_finding(ToolTable.load, TODAY),
    ]

    assert [f.check for f in findings] == ["prices", "schemas", "tools"]
