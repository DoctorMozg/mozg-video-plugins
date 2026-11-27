"""Placing shots on the timeline in seconds: a main line by order, inserts over it."""

from __future__ import annotations

from dvrkit.manifest_timeline import ShotTiming, Span, place


def main(shot_id: str, order: float, seconds: float) -> ShotTiming:
    return ShotTiming(shot_id, order, seconds)


def over(shot_id: str, order: float, anchor: str, at_s: float, seconds: float) -> ShotTiming:
    return ShotTiming(shot_id, order, seconds, anchor, at_s)


class TestMainLine:
    def test_shots_follow_each_other_by_order(self) -> None:
        placed = place([main("b", 2, 3), main("a", 1, 2), main("c", 3, 1)])

        assert placed.spans == (Span(2, 5), Span(0, 2), Span(5, 6))
        assert placed.length_s == 6

    def test_a_list_without_shots_is_empty(self) -> None:
        placed = place([])

        assert (placed.spans, placed.length_s) == ((), 0.0)

    def test_the_list_place_breaks_a_tie_in_order(self) -> None:
        placed = place([main("a", 1, 2), main("b", 1, 3)])

        assert placed.spans == (Span(0, 2), Span(2, 5))


class TestInserts:
    def test_an_insert_starts_after_the_start_of_its_anchor_and_adds_no_time(self) -> None:
        placed = place([main("a", 1, 4), over("i", 2, "a", 1.5, 2), main("b", 3, 4)])

        assert placed.spans == (Span(0, 4), Span(1.5, 3.5), Span(4, 8))
        assert placed.length_s == 8

    def test_an_insert_may_run_past_the_end_of_its_anchor(self) -> None:
        placed = place([main("a", 1, 4), over("i", 2, "a", 3, 3), main("b", 3, 4)])

        assert placed.spans[1] == Span(3, 6)

    def test_an_insert_anchored_late_in_the_main_line_starts_late(self) -> None:
        placed = place([main("a", 1, 4), main("b", 2, 4), over("i", 3, "b", 1, 1)])

        assert placed.spans[2] == Span(5, 6)

    def test_an_insert_listed_before_its_anchor_is_placed_all_the_same(self) -> None:
        placed = place([over("i", 2, "a", 1, 1), main("a", 1, 4)])

        assert placed.spans == (Span(1, 2), Span(0, 4))

    def test_overlapping_inserts_keep_their_own_spans(self) -> None:
        placed = place(
            [main("a", 1, 4), over("i", 2, "a", 1, 2), over("j", 3, "a", 2, 2)],
        )

        assert placed.spans[1:] == (Span(1, 3), Span(2, 4))

    def test_an_insert_with_a_missing_anchor_has_no_span(self) -> None:
        placed = place([main("a", 1, 4), over("i", 2, "zz", 1, 1)])

        assert placed.spans == (Span(0, 4), None)

    def test_an_insert_over_an_insert_has_no_span(self) -> None:
        placed = place([main("a", 1, 4), over("i", 2, "a", 1, 1), over("j", 3, "i", 0, 1)])

        assert placed.spans == (Span(0, 4), Span(1, 2), None)

    def test_an_insert_over_itself_has_no_span(self) -> None:
        placed = place([main("a", 1, 4), over("i", 2, "i", 0, 1)])

        assert placed.spans == (Span(0, 4), None)

    def test_a_repeated_shot_id_anchors_to_its_first_place(self) -> None:
        placed = place([main("a", 1, 2), main("a", 2, 5), over("i", 3, "a", 0.5, 1)])

        assert placed.spans[2] == Span(0.5, 1.5)
