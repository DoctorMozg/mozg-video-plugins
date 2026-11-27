"""SND-019: a legal super holds its words at the BCAP rate plus the time to notice it."""

from __future__ import annotations

from dramakit.plan_super_hold import super_hold
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped

# The harbour example plays four shots of 4 s, s01 to s04, from 0 s to 16 s. The short line
# needs 4 x 0.2 + 2 = 2.8 s, the long one 12 x 0.2 + 3 = 5.4 s.
SHORT_LINE: dict[str, object] = {"id": "terms", "text": "Tables subject to availability."}
LONG_LINE: dict[str, object] = {
    "id": "terms",
    "text": "Offer ends Sunday; one table per booking, while tables last, see harbourcafe.example",
}


def legal(**fields: object) -> dict[str, object]:
    return {"id": "small", "kind": "legal", "legal_id": "terms", **fields}


def ad(line: dict[str, object], *supers: dict[str, object]) -> dict[str, object]:
    return {"brief.legal": [line], "overlays": list(supers)}


class TestLongEnough:
    def test_a_short_line_over_a_whole_shot_passes(self, make_subject: MakeSubject) -> None:
        assert super_hold(make_subject(ad(SHORT_LINE, legal(shot_id="s04")))) == []

    def test_a_short_line_over_exactly_its_reading_time_passes(
        self, make_subject: MakeSubject
    ) -> None:
        span = {"start_s": 13.2, "end_s": 16}

        assert super_hold(make_subject(ad(SHORT_LINE, legal(range_s=span)))) == []


class TestTooShort:
    def test_a_long_line_over_a_four_second_shot_is_named(self, make_subject: MakeSubject) -> None:
        issue = one(super_hold(make_subject(ad(LONG_LINE, legal(shot_id="s04")))))

        assert issue.message == (
            "The legal super 'small' holds 4 s in the master, and its 12 words need 5.4 s to be "
            "read."
        )

    def test_a_version_that_keeps_one_second_of_the_shot_is_named(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **ad(SHORT_LINE, legal(shot_id="s04")),
            "brief.versions": [{"id": "v6", "runtime_s": 6}],
            "versions": [
                {"id": "v6", "shots": [{"shot_id": "s01"}, {"shot_id": "s04", "out_s": 1}]}
            ],
        }

        issues = super_hold(make_subject(edits))

        assert paths(issues) == ["overlays[0]"]
        assert "holds 1 s in the version 'v6'" in issues[0].message


class TestNoSuper:
    def test_a_piece_without_a_legal_super_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: super_hold(make_subject())) == (
            "no legal super names a line of the brief and sits on a shot"
        )
