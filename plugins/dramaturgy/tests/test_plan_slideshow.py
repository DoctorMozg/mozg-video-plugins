"""SHT-028: a plan that repeats itself in most of its kinds reads as a slideshow."""

from __future__ import annotations

from collections.abc import Callable
from itertools import combinations
from typing import Any

import pytest
from dramakit.findings import FixKind
from dramakit.plan_slideshow import slideshow_score
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT
from issue_docs import one, paths
from plan_docs import (
    ACTIONS,
    KINDS,
    Edits,
    ShotSpec,
    alike,
    checks_run,
    finding_of,
    plan,
    repeating,
    rules_found,
    skipped_because,
)
from take_docs import reusing

MakeSubject = Callable[..., Subject]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]

SINGLES = [pytest.param(kind, id=kind) for kind in KINDS]
PAIRS = [pytest.param(pair, id="+".join(pair)) for pair in combinations(KINDS, 2)]
TRIPLES = [pytest.param(triple, id="+".join(triple)) for triple in combinations(KINDS, 3)]
NUMBERS = (
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
)
THREE = ("sizes", "movements", "lengths")


def flagged(subject: Subject) -> bool:
    return paths(slideshow_score(subject)) == ["shots"]


def at_limit(kind: str, count: int, total: int) -> Edits:
    """A plan where two other kinds repeat throughout, so that this kind alone decides."""
    others = [other for other in KINDS if other != kind][:2]
    return alike(total, **{other: total for other in others}, **{kind: count})


def with_sizes(*sizes: str | None) -> Edits:
    """A plan that repeats in movements and lengths, so that its sizes alone decide."""
    return plan(*(ShotSpec(size=size, movement="static", length=4) for size in sizes))


def with_movements(*movements: str | None) -> Edits:
    return plan(*(ShotSpec(size="wide", movement=movement, length=4) for movement in movements))


def with_origins(*origins: str) -> Edits:
    """A plan that repeats in sizes and movements, so that its origins alone decide."""
    return plan(
        *(
            ShotSpec(size="wide", movement="static", length=4 + position % 3, origin=origin)
            for position, origin in enumerate(origins)
        )
    )


def with_actions(total: int, *texts: str) -> Edits:
    """A plan that repeats in sizes and movements, so that its descriptions alone decide."""
    edits = repeating(total, "sizes", "movements")
    return edits | {f"shots[{position}].action": text for position, text in enumerate(texts)}


def sentence(words: int, last: str) -> str:
    """The first `words` - 1 number words, then `last`: sentences that differ in one word."""
    return " ".join([*NUMBERS[: words - 1], last])


def window(start: int) -> str:
    """Nine number words from `start`; the next window shares eight of them."""
    return " ".join(NUMBERS[start : start + 9])


class TestPlansThatVary:
    @pytest.mark.parametrize("total", [6, 7, 12])
    def test_a_plan_that_varies_in_every_kind_holds(
        self, make_subject: MakeSubject, total: int
    ) -> None:
        assert slideshow_score(make_subject(alike(total))) == []

    @pytest.mark.parametrize("kind", SINGLES)
    def test_a_plan_that_repeats_in_one_kind_only_holds(
        self, make_subject: MakeSubject, kind: str
    ) -> None:
        assert slideshow_score(make_subject(repeating(8, kind))) == []

    @pytest.mark.parametrize("pair", PAIRS)
    def test_a_plan_that_repeats_in_two_kinds_holds(
        self, make_subject: MakeSubject, pair: tuple[str, ...]
    ) -> None:
        assert slideshow_score(make_subject(repeating(8, *pair))) == []


class TestPlansThatReadAsSlideshows:
    @pytest.mark.parametrize("triple", TRIPLES)
    def test_a_plan_that_repeats_in_three_kinds_is_flagged_on_the_whole_list_of_shots(
        self, make_subject: MakeSubject, triple: tuple[str, ...]
    ) -> None:
        issues = slideshow_score(make_subject(repeating(8, *triple)))

        assert paths(issues) == ["shots"]

    @pytest.mark.parametrize("kinds", [KINDS[:4], KINDS], ids=["four kinds", "five kinds"])
    def test_a_plan_that_repeats_in_more_kinds_is_flagged_once(
        self, make_subject: MakeSubject, kinds: tuple[str, ...]
    ) -> None:
        issues = slideshow_score(make_subject(repeating(8, *kinds)))

        assert paths(issues) == ["shots"]

    def test_six_shots_are_enough_to_be_scored(self, make_subject: MakeSubject) -> None:
        assert flagged(make_subject(repeating(6, *THREE)))

    @pytest.mark.parametrize(("total", "words"), [(0, "0 shots"), (1, "1 shot"), (5, "5 shots")])
    def test_a_plan_too_short_to_repeat_cannot_be_scored(
        self, make_subject: MakeSubject, total: int, words: str
    ) -> None:
        reason = f"the plan has {words}; a slideshow needs at least 6 of them to repeat"

        with pytest.raises(Unavailable, match=reason):
            slideshow_score(make_subject(repeating(total, *THREE)))

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_are_too_short_to_be_scored(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        with pytest.raises(Unavailable, match="the plan has 4 shots"):
            slideshow_score(make_subject(base=base))


class TestTheLimitOfEachKind:
    @pytest.mark.parametrize("kind", SINGLES)
    @pytest.mark.parametrize(
        ("total", "count", "reads_as_slideshow"),
        [(6, 3, False), (6, 4, True), (7, 3, False), (7, 4, True), (9, 4, False), (9, 5, True)],
    )
    def test_a_kind_counts_from_more_than_half_of_the_shots(
        self,
        make_subject: MakeSubject,
        kind: str,
        total: int,
        count: int,
        reads_as_slideshow: bool,
    ) -> None:
        subject = make_subject(at_limit(kind, count, total))

        assert flagged(subject) is reads_as_slideshow


class TestSizes:
    def test_a_size_counts_however_it_is_written(self, make_subject: MakeSubject) -> None:
        edits = with_sizes(" Wide ", "WIDE", "wide", "wide", "medium", "close-up")

        assert flagged(make_subject(edits))

    @pytest.mark.parametrize(
        ("sizes", "reads_as_slideshow"),
        [
            pytest.param(("wide", "wide", "wide", None, None, None), False, id="3 of 6 name it"),
            pytest.param(("wide", "wide", "wide", "wide", None, None), True, id="4 of 6 name it"),
        ],
    )
    def test_shots_that_name_no_size_count_against_the_sign(
        self, make_subject: MakeSubject, sizes: tuple[str | None, ...], reads_as_slideshow: bool
    ) -> None:
        assert flagged(make_subject(with_sizes(*sizes))) is reads_as_slideshow


class TestMovements:
    def test_a_movement_counts_however_it_is_written(self, make_subject: MakeSubject) -> None:
        edits = with_movements(" Static ", "STATIC", "static", "static", "pan", "orbit")

        assert flagged(make_subject(edits))

    @pytest.mark.parametrize(
        ("movements", "reads_as_slideshow"),
        [
            pytest.param(("pan", "pan", "pan", None, None, None), False, id="3 of 6 name it"),
            pytest.param(("pan", "pan", "pan", "pan", None, None), True, id="4 of 6 name it"),
        ],
    )
    def test_shots_that_name_no_movement_count_against_the_sign(
        self,
        make_subject: MakeSubject,
        movements: tuple[str | None, ...],
        reads_as_slideshow: bool,
    ) -> None:
        assert flagged(make_subject(with_movements(*movements))) is reads_as_slideshow


class TestShotsThatShowAWindow:
    def test_a_window_of_a_take_repeats_the_size_and_the_movement_of_the_take(
        self, make_subject: MakeSubject
    ) -> None:
        plain = repeating(6, *THREE)
        edits = plain
        for position in (3, 4, 5):
            edits = reusing(edits, position, "s01", 0, 4)

        assert (flagged(make_subject(plain)), flagged(make_subject(edits))) == (True, True)

    def test_a_window_of_a_varied_take_does_not_add_to_the_sameness(
        self, make_subject: MakeSubject
    ) -> None:
        edits = alike(6, sizes=3, movements=3, lengths=6)
        for position in (3, 4, 5):
            edits = reusing(edits, position, "s04", 0, 4)

        assert not flagged(make_subject(edits))

    def test_the_lengths_counted_are_the_seconds_the_shots_play(
        self, make_subject: MakeSubject
    ) -> None:
        edits = repeating(6, "sizes", "movements")
        for position in (3, 4, 5):
            edits = reusing(edits, position, "s01", position - 3, position - 2)

        assert flagged(make_subject(edits)) is False


class TestPlansWithoutCameraWords:
    @pytest.mark.parametrize(
        ("kinds", "reads_as_slideshow"),
        [
            pytest.param(("lengths", "descriptions"), False, id="two kinds are left to repeat"),
            pytest.param(("lengths", "descriptions", "stills"), True, id="three kinds repeat"),
        ],
    )
    def test_a_plan_that_names_no_camera_word_is_judged_on_the_other_kinds(
        self, make_subject: MakeSubject, kinds: tuple[str, ...], reads_as_slideshow: bool
    ) -> None:
        bare = {f"shots[{position}].camera": None for position in range(8)}

        assert flagged(make_subject(repeating(8, *kinds) | bare)) is reads_as_slideshow


class TestStills:
    @pytest.mark.parametrize(
        ("origins", "reads_as_slideshow"),
        [
            pytest.param(("still",) * 3 + ("title",) * 3, False, id="3 of 6 are stills"),
            pytest.param(("still",) * 4 + ("title",) * 2, True, id="4 of 6 are stills"),
            pytest.param(("title",) * 6, False, id="titles are no stills"),
            pytest.param(("generated",) * 6, False, id="generated shots are no stills"),
        ],
    )
    def test_only_shots_of_the_still_origin_count(
        self, make_subject: MakeSubject, origins: tuple[str, ...], reads_as_slideshow: bool
    ) -> None:
        assert flagged(make_subject(with_origins(*origins))) is reads_as_slideshow


class TestDescriptions:
    def test_a_description_at_the_share_of_shared_words_repeats_an_earlier_one(
        self, make_subject: MakeSubject
    ) -> None:
        last = ("ten", "eleven", "twelve", "thirteen")
        edits = with_actions(6, sentence(9, "nine"), *(sentence(9, word) for word in last))

        assert flagged(make_subject(edits))

    def test_a_description_below_that_share_does_not(self, make_subject: MakeSubject) -> None:
        last = ("nine", "ten", "eleven", "twelve")
        edits = with_actions(6, sentence(8, "eight"), *(sentence(8, word) for word in last))

        assert not flagged(make_subject(edits))

    def test_case_and_punctuation_make_no_difference(self, make_subject: MakeSubject) -> None:
        edits = with_actions(
            6,
            "Ferry at the quay.",
            "ferry AT the quay",
            "FERRY, at the quay!",
            "Ferry at the quay?",
            "ferry at the QUAY",
        )

        assert flagged(make_subject(edits))

    def test_words_of_any_script_are_compared(self, make_subject: MakeSubject) -> None:
        boat = "лодка уходит в туман"
        edits = with_actions(6, boat, boat.upper(), boat.capitalize(), f"{boat}!", f"{boat}?")

        assert flagged(make_subject(edits))

    @pytest.mark.parametrize("missing", [5, 6])
    def test_shots_with_no_description_repeat_nothing(
        self, make_subject: MakeSubject, missing: int
    ) -> None:
        gone = {f"shots[{position}].action": None for position in range(missing)}

        assert not flagged(make_subject(repeating(6, "sizes", "movements") | gone))

    def test_a_plan_with_hardly_any_description_is_still_scored_on_the_other_kinds(
        self, make_subject: MakeSubject
    ) -> None:
        gone = {f"shots[{position}].action": None for position in range(5)}

        assert flagged(make_subject(repeating(6, *THREE) | gone))

    def test_a_repeat_is_a_repeat_of_an_earlier_shot_in_play_order(
        self, make_subject: MakeSubject
    ) -> None:
        chain = [window(start) for start in range(5)]
        edits = with_actions(6, *chain, ACTIONS[5])
        later = {"shots[1].order": 4, "shots[2].order": 2, "shots[3].order": 5, "shots[4].order": 3}

        assert (flagged(make_subject(edits)), flagged(make_subject(edits | later))) == (True, False)


class TestTheIssue:
    def test_it_names_the_kinds_and_the_shots_they_cover(self, make_subject: MakeSubject) -> None:
        issue = one(slideshow_score(make_subject(repeating(6, *THREE))))

        assert (issue.message, issue.quote) == (
            "The plan reads as a slideshow: 3 of 5 kinds of sameness cover more than half "
            "of its 6 shots (shot sizes, camera movements, shot lengths).",
            "more than half of the 6 shots: shots[].camera.size is 'wide' (6); "
            "shots[].camera.movement is 'static' (6); shots[].planned_s is 4 (6)",
        )

    def test_the_fix_is_a_creative_one_that_says_how_many_shots_to_change_in_each_kind(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(slideshow_score(make_subject(repeating(6, *THREE))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Undo at least 1 sign: "
            "give 3 of 6 'wide' shots another size; "
            "give 3 of 6 'static' shots another movement; "
            "give 3 of 6 shots planned at 4 s another length.",
        )

    def test_all_five_kinds_are_told_in_the_same_order(self, make_subject: MakeSubject) -> None:
        issue = one(slideshow_score(make_subject(repeating(8, *KINDS))))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "The plan reads as a slideshow: 5 of 5 kinds of sameness cover more than half "
            "of its 8 shots (shot sizes, camera movements, shot lengths, shot descriptions, "
            "still images).",
            "more than half of the 8 shots: shots[].camera.size is 'wide' (8); "
            "shots[].camera.movement is 'static' (8); shots[].planned_s is 4 (8); "
            "shots[].action repeats an earlier action (7); shots[].origin is still (8)",
            "Undo at least 3 signs: "
            "give 4 of 8 'wide' shots another size; "
            "give 4 of 8 'static' shots another movement; "
            "give 4 of 8 shots planned at 4 s another length; "
            "rewrite 3 of 7 repeated descriptions; "
            "replace 4 of 8 stills by moving shots.",
        )

    def test_only_the_kinds_over_the_limit_are_told(self, make_subject: MakeSubject) -> None:
        edits = alike(8, sizes=8, movements=8, lengths=8, descriptions=4, stills=4)

        issue = one(slideshow_score(make_subject(edits)))

        assert issue.message.endswith("(shot sizes, camera movements, shot lengths).")

    def test_a_size_is_told_as_the_checks_compare_it(self, make_subject: MakeSubject) -> None:
        issue = one(slideshow_score(make_subject(with_sizes(*[" WIDE\n"] * 6))))

        assert "shots[].camera.size is 'wide' (6)" in issue.quote

    def test_a_size_that_is_not_a_word_is_cut_short_in_the_text(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(slideshow_score(make_subject(with_sizes(*["x" * 100] * 6))))

        assert f"camera.size is '{'x' * (SHOWN_LIMIT - 3)}...' (6)" in issue.quote


class TestThroughTheCommand:
    def test_a_slideshow_is_a_warning_on_the_list_of_shots(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(repeating(8, *THREE))

        finding = finding_of(report, "SHT-028")
        assert (finding["severity"], finding["tier"], finding["path"], "waiver" in finding) == (
            "warning",
            "craft_default",
            "shots",
            False,
        )

    def test_a_waiver_on_the_list_of_shots_covers_it_while_it_quotes_the_same_text(
        self, check_package: CheckPackage
    ) -> None:
        plan = repeating(8, *THREE)
        _, found, _ = check_package(plan)
        quote = finding_of(found, "SHT-028")["quote"]
        waiver: Edits = {
            "tail.findings": lambda old: [*old, {**old[0], "rule": "SHT-028", "quote": quote}]
        }

        _, report, _ = check_package(plan | waiver)

        assert "waiver" in finding_of(report, "SHT-028")

    def test_a_waiver_given_for_other_quoted_text_does_not_cover_it(
        self, check_package: CheckPackage
    ) -> None:
        waiver: Edits = {"tail.findings": lambda old: [*old, {**old[0], "rule": "SHT-028"}]}

        _, report, _ = check_package(repeating(8, *THREE) | waiver)

        assert "waiver" not in finding_of(report, "SHT-028")

    def test_a_plan_that_varies_has_no_finding(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(alike(8))

        assert ("SHT-028" in rules_found(report), "plan.slideshow_score" in checks_run(report)) == (
            False,
            True,
        )

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_are_skipped_with_the_reason(
        self, check_package: CheckPackage, base: str
    ) -> None:
        _, report, _ = check_package(base=base)

        assert "a slideshow needs at least 6" in skipped_because(report)["plan.slideshow_score"]
