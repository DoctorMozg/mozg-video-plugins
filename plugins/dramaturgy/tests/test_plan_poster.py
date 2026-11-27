"""TIM-025: an explainer opens on a finished title card, so its poster frame is not blank."""

from __future__ import annotations

from dramakit.plan_poster import poster_frame
from fixtures_package import MakeSubject
from issue_docs import one, paths

# The harbour example plays four shots of 4 s, s01 to s04.
BRAND = {"brief.brand": {"name": "Harbour Cafe", "logo": "brand/logo.png"}}


def title(**fields: object) -> dict[str, object]:
    return {"id": "t", "kind": "title", "text": "How tides work", "rendered_in": "post", **fields}


def logo(fade_in_s: float | None = None, **fields: object) -> dict[str, object]:
    mark: dict[str, object] = {"brand": True, "position": "top_right", "size": 0.12}
    if fade_in_s is not None:
        mark["fade"] = {"in_s": fade_in_s}
    return {"id": "mark", "kind": "logo", "logo": mark, **fields}


class TestTheOpeningTitle:
    def test_a_title_on_the_first_shot_holds(self, make_subject: MakeSubject) -> None:
        assert poster_frame(make_subject({"overlays": [title(shot_id="s01")]})) == []

    def test_a_title_with_a_range_from_zero_holds(self, make_subject: MakeSubject) -> None:
        edits = {"overlays": [title(range_s={"start_s": 0, "end_s": 3})]}

        assert poster_frame(make_subject(edits)) == []

    def test_a_title_on_a_later_shot_leaves_the_poster_blank(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(poster_frame(make_subject({"overlays": [title(shot_id="s02")]})))

        assert paths([issue]) == ["overlays"]
        assert "no title card on screen from its first frame" in issue.message

    def test_a_title_that_starts_after_zero_in_the_first_shot_is_late(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"overlays": [title(range_s={"start_s": 1, "end_s": 3})]}

        assert paths(poster_frame(make_subject(edits))) == ["overlays"]

    def test_no_overlay_at_all_is_a_blank_poster(self, make_subject: MakeSubject) -> None:
        assert paths(poster_frame(make_subject({"overlays": []}))) == ["overlays"]


class TestTheBrandLogo:
    def test_a_brief_with_a_logo_needs_the_logo_at_zero_too(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**BRAND, "overlays": [title(shot_id="s01")]}

        issue = one(poster_frame(make_subject(edits)))

        assert "no logo of brief.brand on screen" in issue.message

    def test_the_logo_and_the_title_at_zero_hold(self, make_subject: MakeSubject) -> None:
        edits = {**BRAND, "overlays": [title(shot_id="s01"), logo(shot_id="s01")]}

        assert poster_frame(make_subject(edits)) == []

    def test_a_logo_that_fades_in_from_blank_is_named(self, make_subject: MakeSubject) -> None:
        edits = {**BRAND, "overlays": [title(shot_id="s01"), logo(0.5, shot_id="s01")]}

        issue = one(poster_frame(make_subject(edits)))

        assert paths([issue]) == ["overlays[1].logo.fade.in_s"]

    def test_a_logo_that_comes_in_later_may_fade(self, make_subject: MakeSubject) -> None:
        edits = {
            **BRAND,
            "overlays": [title(shot_id="s01"), logo(shot_id="s01"), logo(0.5, shot_id="s03")],
        }

        assert poster_frame(make_subject(edits)) == []

    def test_a_brief_without_a_logo_asks_for_none(self, make_subject: MakeSubject) -> None:
        assert poster_frame(make_subject({"overlays": [title(shot_id="s01")]})) == []
