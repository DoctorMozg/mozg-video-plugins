"""The order of a plan: unique ids, and dependencies and references to earlier requests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_contract_docs import example_files, load_example
from fal_plan_docs import Json, linked, parsed, plan_of, request
from falkit.plan_order import Need, needs_of, order_problems, waits_for

EXAMPLES = example_files("generation-plan")
ID_RULE = "must start with a letter or digit and hold only letters, digits, _ . and -"


def problems_of(*requests: Json) -> tuple[str, ...]:
    return order_problems(plan_of(*requests))


class TestContractExamples:
    @pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
    def test_a_plan_that_fits_the_contract_is_in_order(self, path: Path) -> None:
        assert order_problems(parsed(load_example(path))) == ()


class TestRepeatedIds:
    def test_two_requests_with_one_id_are_named_with_their_places(self) -> None:
        found = problems_of(linked("a"), linked("b"), linked("a"))

        assert found == ("a: the id is used by requests[0] and requests[2]",)

    def test_three_requests_with_one_id_are_all_named(self) -> None:
        found = problems_of(linked("a"), linked("a"), linked("a"))

        assert found == ("a: the id is used by requests[0], requests[1] and requests[2]",)

    def test_each_repeated_id_has_its_own_line_in_the_order_of_its_first_use(self) -> None:
        found = problems_of(linked("b"), linked("a"), linked("a"), linked("b"))

        assert found == (
            "b: the id is used by requests[0] and requests[3]",
            "a: the id is used by requests[1] and requests[2]",
        )

    def test_a_request_that_waits_for_a_repeated_id_is_judged_by_its_first_use(self) -> None:
        found = problems_of(linked("a"), linked("b", "a"), linked("a"))

        assert found == ("a: the id is used by requests[0] and requests[2]",)

    def test_distinct_ids_are_no_problem(self) -> None:
        assert problems_of(linked("a"), linked("A"), linked("a-1")) == ()


class TestTargetsThatDoNotExist:
    def test_a_dependency_on_no_request_names_both(self) -> None:
        found = problems_of(linked("a"), linked("b", "ghost", by="depends_on"))

        assert found == ("b: depends_on names ghost, but no request has that id",)

    def test_a_reference_to_no_request_names_both_and_the_place(self) -> None:
        listed = request(id="b", depends_on=["a"], input={"image_urls": ["@ref:a", "@ref:ghost"]})

        assert problems_of(linked("a"), listed) == (
            "b: input/image_urls[1] refers to ghost, but no request has that id",
        )

    def test_a_dependency_and_a_reference_to_the_same_ghost_are_two_places_to_fix(self) -> None:
        found = problems_of(linked("b", "ghost"))

        assert found == (
            "b: depends_on names ghost, but no request has that id",
            "b: input/image_urls[0] refers to ghost, but no request has that id",
        )

    def test_a_reference_deep_in_the_input_is_found(self) -> None:
        deep = request(id="b", input={"extra": {"deep": [{"url": "@ref:ghost"}]}})

        assert problems_of(linked("a"), deep) == (
            "b: input/extra/deep[0]/url refers to ghost, but no request has that id",
        )

    @pytest.mark.parametrize(
        ("target", "shown"),
        [("", "''"), ("not an id", "'not an id'"), ("-a", "'-a'"), ("a/b", "'a/b'")],
    )
    def test_text_after_the_mark_that_is_no_id_is_said_so(self, target: str, shown: str) -> None:
        found = problems_of(request(id="b", input={"image_url": f"@ref:{target}"}))

        assert found == (
            f"b: input/image_url refers to {shown}, which is no request id: it {ID_RULE}",
        )

    def test_a_target_longer_than_an_id_may_be_is_no_id(self) -> None:
        found = problems_of(request(id="b", input={"image_url": "@ref:" + "x" * 129}))

        assert found == (
            f"b: input/image_url refers to '{'x' * 56}..., "
            "which is no request id: it must be at most 128 characters",
        )


class TestNumberedPictures:
    @staticmethod
    def two_pictures() -> Json:
        return request(id="a", input={"prompt": "a", "num_images": 2})

    @staticmethod
    def taker(number: str) -> Json:
        return request(id="b", depends_on=["a"], input={"image_urls": [f"@ref:a#{number}"]})

    def test_a_picture_the_call_makes_is_in_order(self) -> None:
        assert problems_of(self.two_pictures(), self.taker("2")) == ()

    def test_the_first_picture_of_a_call_that_makes_one_is_in_order(self) -> None:
        assert problems_of(linked("a"), self.taker("1")) == ()

    def test_a_picture_past_the_number_the_call_makes_is_said_so(self) -> None:
        found = problems_of(self.two_pictures(), self.taker("3"))

        assert found == ("b: input/image_urls[0] refers to picture 3 of a, which makes 2 pictures",)

    def test_a_request_that_sets_no_count_makes_one_picture(self) -> None:
        found = problems_of(linked("a"), self.taker("2"))

        assert found == ("b: input/image_urls[0] refers to picture 2 of a, which makes 1 picture",)

    @pytest.mark.parametrize("number", ["0", "x", ""])
    def test_a_number_that_is_not_a_place_is_no_request_id(self, number: str) -> None:
        found = problems_of(self.two_pictures(), self.taker(number))

        assert len(found) == 1
        assert f"which is no request id: it {ID_RULE}" in found[0]


class TestTargetsListedLater:
    def test_a_dependency_on_a_later_request_says_where_to_move_it(self) -> None:
        found = problems_of(linked("a", "b", by="depends_on"), linked("b"))

        assert found == ("a: depends_on names b, which comes later in the plan; move b before a",)

    def test_a_reference_to_a_later_request_says_where_to_move_it(self) -> None:
        found = problems_of(linked("a", "b", by="ref"), linked("b"))

        assert found == (
            "a: input/image_urls[0] refers to b, which comes later in the plan; move b before a",
        )

    def test_the_same_later_request_by_both_ways_is_said_in_both_places(self) -> None:
        found = problems_of(linked("a", "b"), linked("b"))

        assert found == (
            "a: depends_on names b, which comes later in the plan; move b before a",
            "a: input/image_urls[0] refers to b, which comes later in the plan; move b before a",
        )

    def test_a_request_far_ahead_of_its_target_is_still_only_late(self) -> None:
        found = problems_of(
            linked("a", "d", by="depends_on"), linked("b"), linked("c"), linked("d")
        )

        assert found == ("a: depends_on names d, which comes later in the plan; move d before a",)

    def test_an_earlier_target_is_in_order(self) -> None:
        assert problems_of(linked("a"), linked("b", "a"), linked("c", "a", "b")) == ()


class TestReferencesNeedTheirDependency:
    def test_a_reference_to_an_earlier_request_that_depends_on_does_not_list_is_said(self) -> None:
        found = problems_of(linked("a"), linked("b", "a", by="ref"))

        assert found == ("b: input/image_urls[0] refers to a, but depends_on does not list a",)

    def test_only_the_reference_that_is_not_listed_is_named(self) -> None:
        listed = request(
            id="c",
            depends_on=["a"],
            input={"image_urls": ["@ref:a", "@ref:b"]},
        )

        assert problems_of(linked("a"), linked("b"), listed) == (
            "c: input/image_urls[1] refers to b, but depends_on does not list b",
        )

    def test_a_dependency_without_a_reference_is_no_problem(self) -> None:
        assert problems_of(linked("a"), linked("b", "a", by="depends_on")) == ()


class TestTails:
    @staticmethod
    def tail_of(name: str, source: str, *, depends: bool = True, seconds: str = "3") -> Json:
        listed = {"depends_on": [source]} if depends else {}
        return request(id=name, input={"video_urls": [f"@tail:{source}:{seconds}"]}, **listed)

    def test_a_tail_of_an_earlier_request_that_depends_on_lists_is_in_order(self) -> None:
        assert problems_of(request(id="a"), self.tail_of("b", "a")) == ()

    def test_a_tail_of_an_earlier_request_that_depends_on_does_not_list_is_said(self) -> None:
        found = problems_of(request(id="a"), self.tail_of("b", "a", depends=False))

        assert found == ("b: input/video_urls[0] refers to a, but depends_on does not list a",)

    def test_a_tail_of_a_later_request_says_where_to_move_it(self) -> None:
        found = problems_of(self.tail_of("a", "b"), request(id="b"))

        assert found == (
            "a: depends_on names b, which comes later in the plan; move b before a",
            "a: input/video_urls[0] refers to b, which comes later in the plan; move b before a",
        )

    def test_a_tail_of_no_request_names_both_and_the_place(self) -> None:
        found = problems_of(request(id="a"), self.tail_of("b", "ghost", depends=False))

        assert found == ("b: input/video_urls[0] refers to ghost, but no request has that id",)

    def test_a_tail_of_a_name_that_is_no_id_is_told_so(self) -> None:
        found = problems_of(request(id="a"), self.tail_of("b", "not an id", depends=False))

        assert found == (
            f"b: input/video_urls[0] refers to 'not an id', which is no request id: it {ID_RULE}",
        )

    def test_a_tail_of_its_own_request_is_a_cycle_of_one(self) -> None:
        assert problems_of(self.tail_of("a", "a")) == ("dependency cycle: a depends on a",)

    def test_a_tail_makes_a_loop_with_a_reference(self) -> None:
        first = request(id="a", depends_on=["b"], input={"video_urls": ["@tail:b:3"]})
        second = request(id="b", depends_on=["a"], input={"image_urls": ["@ref:a"]})

        assert problems_of(first, second) == ("dependency cycle: a depends on b, b depends on a",)

    @pytest.mark.parametrize("text", ["@tail:a", "@tail:a:zero", "@tail:a:0", "@file:a.png"])
    def test_a_string_that_is_no_tail_waits_for_nothing(self, text: str) -> None:
        listed = request(id="b", input={"video_urls": [text]})

        assert problems_of(request(id="a"), listed) == ()


class TestParts:
    @staticmethod
    def part_of(name: str, source: str, *, depends: bool = True, window: str = "0:3") -> Json:
        listed = {"depends_on": [source]} if depends else {}
        return request(id=name, input={"target_audio_url": f"@part:{source}:{window}"}, **listed)

    def test_a_part_of_an_earlier_request_that_depends_on_lists_is_in_order(self) -> None:
        assert problems_of(request(id="a"), self.part_of("b", "a")) == ()

    def test_a_part_of_an_earlier_request_that_depends_on_does_not_list_is_said(self) -> None:
        found = problems_of(request(id="a"), self.part_of("b", "a", depends=False))

        assert found == ("b: input/target_audio_url refers to a, but depends_on does not list a",)

    def test_a_part_of_a_later_request_says_where_to_move_it(self) -> None:
        found = problems_of(self.part_of("a", "b"), request(id="b"))

        assert found == (
            "a: depends_on names b, which comes later in the plan; move b before a",
            "a: input/target_audio_url refers to b, which comes later in the plan; move b before a",
        )

    def test_a_part_of_no_request_names_both_and_the_place(self) -> None:
        found = problems_of(request(id="a"), self.part_of("b", "ghost", depends=False))

        assert found == ("b: input/target_audio_url refers to ghost, but no request has that id",)

    def test_a_part_of_a_name_that_is_no_id_is_told_so(self) -> None:
        found = problems_of(request(id="a"), self.part_of("b", "not an id", depends=False))

        assert found == (
            "b: input/target_audio_url refers to 'not an id', "
            f"which is no request id: it {ID_RULE}",
        )

    def test_a_part_of_its_own_request_is_a_cycle_of_one(self) -> None:
        assert problems_of(self.part_of("a", "a")) == ("dependency cycle: a depends on a",)

    def test_a_part_makes_a_loop_with_a_tail(self) -> None:
        first = request(id="a", depends_on=["b"], input={"target_audio_url": "@part:b:0:3"})
        second = request(id="b", depends_on=["a"], input={"video_urls": ["@tail:a:3"]})

        assert problems_of(first, second) == ("dependency cycle: a depends on b, b depends on a",)

    @pytest.mark.parametrize("window", ["", "0", "x:3", "3:1", "2:2"])
    def test_a_string_that_is_no_part_waits_for_nothing(self, window: str) -> None:
        listed = request(id="b", input={"target_audio_url": f"@part:a:{window}"})

        assert problems_of(request(id="a"), listed) == ()


class TestCycles:
    def test_a_request_that_waits_for_itself_is_a_cycle_of_one(self) -> None:
        assert problems_of(linked("a", "a")) == ("dependency cycle: a depends on a",)

    @pytest.mark.parametrize("by", ["depends_on", "both"])
    def test_a_loop_of_two_is_named_once_however_it_is_written(self, by: str) -> None:
        found = problems_of(linked("a", "b", by=by), linked("b", "a", by=by))

        assert found == ("dependency cycle: a depends on b, b depends on a",)

    def test_a_loop_made_of_references_alone_also_lacks_its_dependencies(self) -> None:
        found = problems_of(linked("a", "b", by="ref"), linked("b", "a", by="ref"))

        assert found == (
            "dependency cycle: a depends on b, b depends on a",
            "b: input/image_urls[0] refers to a, but depends_on does not list a",
        )

    def test_a_loop_of_three_is_named_in_order_of_waiting(self) -> None:
        found = problems_of(linked("a", "b"), linked("b", "c"), linked("c", "a"))

        assert found == ("dependency cycle: a depends on b, b depends on c, c depends on a",)

    def test_a_loop_is_named_from_the_first_request_that_breaks_the_order(self) -> None:
        found = problems_of(linked("a"), linked("b", "c"), linked("c", "b"))

        assert found == ("dependency cycle: b depends on c, c depends on b",)

    def test_a_request_that_only_waits_for_a_loop_is_not_part_of_it(self) -> None:
        found = problems_of(linked("a", "b"), linked("b", "a"), linked("c", "a"))

        assert found == ("dependency cycle: a depends on b, b depends on a",)

    def test_two_separate_loops_have_a_line_each(self) -> None:
        found = problems_of(linked("a", "b"), linked("b", "a"), linked("c", "d"), linked("d", "c"))

        assert found == (
            "dependency cycle: a depends on b, b depends on a",
            "dependency cycle: c depends on d, d depends on c",
        )

    def test_two_loops_that_share_a_request_are_both_named(self) -> None:
        found = problems_of(linked("a", "b", "c"), linked("b", "c"), linked("c", "a"))

        assert found == (
            "dependency cycle: a depends on b, b depends on c, c depends on a",
            "dependency cycle: a depends on c, c depends on a",
        )

    def test_the_shortest_way_back_is_the_loop_that_is_named(self) -> None:
        found = problems_of(
            linked("a", "b", by="depends_on"),
            linked("b", "c", "d", by="depends_on"),
            linked("c", "a", by="depends_on"),
            linked("d", "e", by="depends_on"),
            linked("e", "a", by="depends_on"),
        )

        assert found == (
            "dependency cycle: a depends on b, b depends on c, c depends on a",
            "dependency cycle: b depends on d, d depends on e, e depends on a, a depends on b",
        )

    def test_a_late_request_outside_any_loop_is_still_only_late(self) -> None:
        found = problems_of(linked("a", "b"), linked("b", "a"), linked("c", "d"), linked("d"))

        assert found == (
            "dependency cycle: a depends on b, b depends on a",
            "c: depends_on names d, which comes later in the plan; move d before c",
            "c: input/image_urls[0] refers to d, which comes later in the plan; move d before c",
        )

    def test_a_loop_through_a_request_that_does_not_exist_is_no_loop(self) -> None:
        found = problems_of(linked("a", "ghost", by="depends_on"), linked("b", "a"))

        assert found == ("a: depends_on names ghost, but no request has that id",)


class TestNeeds:
    def test_the_dependencies_come_first_then_the_references_with_their_places(self) -> None:
        step = plan_of(
            request(
                id="x", depends_on=["a", "b"], input={"urls": ["@ref:b", "@ref:c"], "u": "@ref:a"}
            )
        ).steps[0]

        assert needs_of(step) == (
            Need("a", "depends_on", False),
            Need("b", "depends_on", False),
            Need("b", "input/urls[0]", True),
            Need("c", "input/urls[1]", True),
            Need("a", "input/u", True),
        )

    def test_a_tail_is_a_need_in_the_place_of_the_document_where_it_stands(self) -> None:
        step = plan_of(
            request(
                id="x",
                depends_on=["a", "b"],
                input={"urls": ["@ref:a", "@tail:b:2.5"], "v": "@tail:c:3", "w": "@part:d:1:2"},
            )
        ).steps[0]

        assert needs_of(step) == (
            Need("a", "depends_on", False),
            Need("b", "depends_on", False),
            Need("a", "input/urls[0]", True),
            Need("b", "input/urls[1]", True),
            Need("c", "input/v", True),
            Need("d", "input/w", True),
        )
        assert waits_for(step) == ("a", "b", "c", "d")

    def test_a_request_is_waited_for_once_however_often_it_is_named(self) -> None:
        step = plan_of(
            request(
                id="x", depends_on=["a", "b"], input={"urls": ["@ref:b", "@ref:c"], "u": "@ref:a"}
            )
        ).steps[0]

        assert waits_for(step) == ("a", "b", "c")

    def test_the_requests_are_waited_for_in_the_order_they_are_named(self) -> None:
        step = plan_of(request(id="x", depends_on=["c", "a"], input={"u": "@ref:b"})).steps[0]

        assert waits_for(step) == ("c", "a", "b")

    def test_a_request_that_waits_for_nothing_has_no_needs(self) -> None:
        step = plan_of(request(id="x")).steps[0]

        assert needs_of(step) == ()
        assert waits_for(step) == ()

    @pytest.mark.parametrize(
        ("need", "said"),
        [
            (Need("a", "depends_on", False), "depends_on names a"),
            (Need("a", "input/image_urls[0]", True), "input/image_urls[0] refers to a"),
            (Need("a", "input/video_urls[0]", True), "input/video_urls[0] refers to a"),
        ],
    )
    def test_a_need_says_how_it_was_written(self, need: Need, said: str) -> None:
        assert need.says == said
