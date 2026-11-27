"""PKG-023: every legal line reaches every cut, and a super shows only a line of the brief."""

from __future__ import annotations

from dramakit.package_legal_source import legal_source
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped

# The harbour example plays four shots, s01 to s04.
LINES = [
    {"id": "terms", "text": "Tables subject to availability."},
    {"id": "hours", "text": "Open 7 to 11 daily."},
]


def legal(legal_id: str, **fields: object) -> dict[str, object]:
    return {"id": f"small-{legal_id}", "kind": "legal", "legal_id": legal_id, **fields}


def ad(*supers: dict[str, object], kept: tuple[str, ...] = ()) -> dict[str, object]:
    edits: dict[str, object] = {"brief.legal": LINES, "overlays": list(supers)}
    if kept:
        edits["brief.versions"] = [{"id": "v6", "runtime_s": 6}]
        edits["versions"] = [{"id": "v6", "shots": [{"shot_id": each} for each in kept]}]
    return edits


class TestEveryLineShown:
    def test_supers_over_a_shot_every_version_keeps_pass(self, make_subject: MakeSubject) -> None:
        edits = ad(legal("terms", shot_id="s04"), legal("hours", shot_id="s04"), kept=("s04",))

        assert legal_source(make_subject(edits)) == []

    def test_a_version_may_show_a_line_with_a_super_of_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        edits = ad(
            legal("terms", shot_id="s04"),
            legal("hours", shot_id="s04"),
            {**legal("hours", shot_id="s01"), "id": "small-hours-v6", "version": "v6"},
            legal("terms", id="small-terms-v6", shot_id="s01", version="v6"),
            kept=("s01",),
        )

        assert legal_source(make_subject(edits)) == []


class TestALineLeftOut:
    def test_a_line_no_super_shows_is_named_for_the_master(self, make_subject: MakeSubject) -> None:
        issue = one(legal_source(make_subject(ad(legal("terms", shot_id="s04")))))

        assert (issue.path, "'hours'" in issue.message) == ("overlays", True)

    def test_a_version_that_cuts_the_shot_of_the_supers_misses_both_lines(
        self, make_subject: MakeSubject
    ) -> None:
        edits = ad(legal("terms", shot_id="s04"), legal("hours", shot_id="s04"), kept=("s01",))

        assert paths(legal_source(make_subject(edits))) == ["versions[0]", "versions[0]"]

    def test_a_super_of_a_line_the_brief_lacks_is_named(self, make_subject: MakeSubject) -> None:
        edits = ad(
            legal("terms", shot_id="s04"),
            legal("hours", shot_id="s04"),
            legal("privacy", shot_id="s04"),
        )

        assert paths(legal_source(make_subject(edits))) == ["overlays[2].legal_id"]


class TestNoLegalLine:
    def test_a_piece_without_legal_lines_or_supers_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: legal_source(make_subject())) == (
            "the brief gives no legal line and no overlay is a legal super"
        )
