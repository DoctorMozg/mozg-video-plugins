"""`pubkit listing check`: the lint of an upload listing, with the film at hand if given."""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from fixtures_package import WritePackage
from listing_cuts_docs import WriteBound, write_bound
from listing_docs import WriteListing, make_listing, make_listing_document, write_listing
from pubkit.app import main
from pubkit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE

__all__ = ["make_listing", "make_listing_document", "write_bound", "write_listing"]

Answer = tuple[int, str, str]
Check = Callable[..., Answer]

SHORT_TITLE = "targets.youtube_short.title"


@pytest.fixture
def check(write_listing: WriteListing, write_package: WritePackage) -> Check:
    """Runs the command on the harbour listing, edited, with the harbour package unless
    `package=False`; more arguments follow."""

    def run(
        edits: Mapping[str, object] | None = None,
        *argv: str,
        whole: bool = False,
        package: bool = True,
    ) -> Answer:
        out, err = io.StringIO(), io.StringIO()
        path = write_listing(edits, whole=whole)
        given = ["--package", str(write_package())] if package else []
        status = main(["listing", "check", str(path), *given, *argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


class TestAListingThatHolds:
    def test_the_example_passes_against_its_package(self, check: Check) -> None:
        status, out, err = check()

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines()[0] == "no findings"
        assert "checks: " in out

    def test_the_whole_example_passes_with_a_long_video(self, check: Check) -> None:
        status, out, _ = check(None, whole=True)

        assert (status, out.splitlines()[0]) == (EXIT_OK, "no findings")


class TestFindings:
    def test_an_error_is_printed_with_its_rule_and_ends_the_run_with_one(
        self, check: Check
    ) -> None:
        status, out, _ = check({SHORT_TITLE: "a" * 101})

        assert status == EXIT_FAILED
        assert f"{SHORT_TITLE}  error  LST-001" in out

    def test_a_warning_ends_the_run_with_one_only_when_strict(self, check: Check) -> None:
        edits = {
            "targets.tiktok.hashtags": ["#harbour", "#morning"],
            "targets.tiktok.caption": "A quiet morning. #harbour #morning",
        }

        lenient, out, _ = check(edits)
        strict, _, _ = check(edits, "--strict")

        assert (lenient, strict) == (EXIT_OK, EXIT_FAILED)
        assert "warning  LST-005" in out

    def test_a_craft_rule_gives_a_warning_and_never_an_error(self, check: Check) -> None:
        status, out, _ = check(
            {"targets.tiktok.caption": "Like and subscribe. #harbour #morning #shortfilm"}
        )

        assert status == EXIT_OK
        assert "warning  LST-009" in out

    def test_a_fault_of_the_text_is_quoted(self, check: Check) -> None:
        _, out, _ = check(
            {"targets.tiktok.caption": "A harbour of 40 boats #harbour #morning #shortfilm"}
        )

        assert "checked: A harbour of 40 boats" in out


class TestWhatIsLeftOut:
    def test_without_a_package_the_grounding_is_skipped_with_its_reason(self, check: Check) -> None:
        status, out, _ = check(None, package=False)

        assert status == EXIT_OK
        assert "skipped LST-012 listing.grounding: no package was given" in out

    def test_without_a_link_in_the_brief_the_call_to_action_is_skipped(self, check: Check) -> None:
        _, out, _ = check()

        assert (
            "skipped LST-016 listing.call_to_action: the brief gives no call to action with a link"
            in out
        )

    def test_without_a_cut_the_targets_are_skipped_with_their_reason(self, check: Check) -> None:
        _, out, _ = check()

        assert "skipped LST-007 listing.targets: no delivered cut was named" in out

    def test_a_named_cut_holds_the_targets_to_it(
        self, check: Check, write_bound: WriteBound
    ) -> None:
        status, out, _ = check(None, "--cut", str(write_bound()))

        assert status == EXIT_OK
        assert "LST-007" not in out

    def test_a_listing_for_a_target_no_cut_calls_for_fails(
        self, check: Check, write_bound: WriteBound
    ) -> None:
        status, out, _ = check(None, "--cut", str(write_bound()), whole=True)

        assert status == EXIT_FAILED
        assert "targets.youtube_video  error  LST-007" in out


class TestEarlierEpisodes:
    def test_an_earlier_listing_is_compared(
        self, check: Check, write_listing: WriteListing, tmp_path: Path
    ) -> None:
        earlier = tmp_path / "earlier.json"
        earlier.write_text(write_listing({"listing_id": "episode-1"}).read_text(encoding="utf-8"))

        _, out, _ = check(None, "--earlier", str(earlier))

        assert "LST-014" in out
        assert "episode-1" in out

    def test_several_files_follow_one_earlier_flag(
        self, check: Check, write_listing: WriteListing, tmp_path: Path
    ) -> None:
        different = write_listing({SHORT_TITLE: "Gulls over the quay at noon"}).read_text(
            encoding="utf-8"
        )
        same = write_listing({"listing_id": "episode-2"}).read_text(encoding="utf-8")
        first, second = tmp_path / "e1.json", tmp_path / "e2.json"
        first.write_text(different)
        second.write_text(same)

        _, out, _ = check(None, "--earlier", str(first), str(second))

        assert "episode-2" in out


class TestAnotherScript:
    def test_a_number_only_the_given_script_holds_is_grounded(
        self, check: Check, tmp_path: Path
    ) -> None:
        script = tmp_path / "script.ar.txt"
        script.write_text("A harbour of 4321 boats.", encoding="utf-8")
        edits = {"targets.tiktok.caption": "A harbour of 4321 boats"}

        _, without, _ = check(edits)
        _, given, _ = check(edits, "--script", str(script))

        assert "4321" in without
        assert "4321" not in given

    def test_a_script_without_a_package_is_a_usage_error(
        self, check: Check, tmp_path: Path
    ) -> None:
        script = tmp_path / "script.txt"
        script.write_text("A heron.", encoding="utf-8")

        status, _, err = check(None, "--script", str(script), package=False)

        assert status == EXIT_USAGE
        assert "--script needs --package" in err


class TestJson:
    def test_the_report_lists_findings_and_checks(self, check: Check) -> None:
        _, out, _ = check({SHORT_TITLE: "a" * 101}, "--json")

        report = json.loads(out)
        assert report["listing_id"] == "harbour-morning-l1"
        assert [each["rule"] for each in report["findings"]] == ["LST-001"]
        assert "listing.title_limit" in {each["check"] for each in report["ran"]}
        assert [each["rule"] for each in report["skipped"]] == ["LST-007", "LST-016"]


class TestRefusing:
    def test_a_listing_that_breaks_its_contract_is_a_usage_error(self, tmp_path: Path) -> None:
        path = tmp_path / "listing.json"
        path.write_text("{}", encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()

        status = main(["listing", "check", str(path)], out, err)

        assert (status, out.getvalue()) == (EXIT_USAGE, "")
        assert "upload-listing contract" in err.getvalue()

    def test_a_missing_file_is_a_usage_error(self, tmp_path: Path) -> None:
        out, err = io.StringIO(), io.StringIO()

        status = main(["listing", "check", str(tmp_path / "none.json")], out, err)

        assert status == EXIT_USAGE
