"""The number of a try at a request and the name of its files: `<request>-t<N>`."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_ledger_docs import make_entry
from falkit.fetch_attempt import Taken, attempt_of, attempt_stem, rank_of, taken_before
from falkit.fetch_files import MAX_STEM_CHARS, NUMBER_CHARS, numbered_stems
from falkit.ledger_entry import Entry

FOLDER = Path("/film/media/takes/shot")


def call(tool_use_id: str, started: float, *paths: object) -> Entry:
    """A call that began at `started` and wrote down these file paths."""
    return make_entry(
        tool_use_id=tool_use_id,
        started_at=started,
        files=tuple(
            {"path": path, "url": "https://v3.fal.media/files/abc/out.mp4"} for path in paths
        ),
    )


class TestTheNameOfATry:
    @pytest.mark.parametrize(
        ("step_id", "attempt", "stem"),
        [
            pytest.param("s01", 1, "s01-t1", id="the first try"),
            pytest.param("s01", 12, "s01-t12", id="two digits"),
            pytest.param("harbour-plate", 3, "harbour-plate-t3", id="a dash in the id"),
            pytest.param("fisherman.ref", 2, "fisherman.ref-t2", id="a dot in the id"),
            pytest.param("shot 3", 1, "shot_3-t1", id="a space the name cannot hold"),
        ],
    )
    def test_it_is_the_id_of_the_request_and_the_number_of_the_try(
        self, step_id: str, attempt: int, stem: str
    ) -> None:
        assert attempt_stem(step_id, attempt) == stem

    @pytest.mark.parametrize("attempt", [1, 9, 10, 99, 100, 12345])
    def test_a_long_id_is_cut_so_that_the_try_and_the_number_of_a_file_both_fit(
        self, attempt: int
    ) -> None:
        stem = attempt_stem("x" * 200, attempt)

        assert stem.endswith(f"-t{attempt}")
        assert len(stem) <= MAX_STEM_CHARS - NUMBER_CHARS
        assert numbered_stems(stem, 100)[-1] == f"{stem}-100"

    def test_an_id_that_is_cut_at_a_separator_does_not_leave_it_before_the_try(self) -> None:
        # The 73rd character of this id is a dash: the cut must not leave "x-" before "-t1".
        stem = attempt_stem("x" * 72 + "-" + "y" * 20, 1)

        assert stem == "x" * 72 + "-t1"

    @pytest.mark.parametrize("attempt", [0, -1])
    def test_a_try_below_the_first_is_refused(self, attempt: int) -> None:
        with pytest.raises(ValueError, match=r"attempt must be a whole number, 1 or more"):
            attempt_stem("s01", attempt)

    @pytest.mark.parametrize("step_id", ["", "   "])
    def test_a_blank_id_is_refused(self, step_id: str) -> None:
        with pytest.raises(ValueError, match=r"step_id must be a non-empty text"):
            attempt_stem(step_id, 1)


class TestThePlaceOfACall:
    def test_the_oldest_call_is_the_first(self) -> None:
        only = call("toolu_a", 100.0)

        assert rank_of(only, [only]) == 1

    def test_calls_are_ranked_by_when_they_began(self) -> None:
        early, middle, late = call("toolu_z", 100.0), call("toolu_y", 200.0), call("toolu_x", 300.0)

        assert [rank_of(each, [late, early, middle]) for each in (early, middle, late)] == [1, 2, 3]

    def test_calls_that_began_together_are_ranked_by_their_ids_so_that_the_order_is_stable(
        self,
    ) -> None:
        first, second = call("toolu_a", 100.0), call("toolu_b", 100.0)

        assert [rank_of(each, [second, first]) for each in (first, second)] == [1, 2]

    def test_a_call_listed_twice_is_counted_once(self) -> None:
        first, second = call("toolu_a", 100.0), call("toolu_b", 200.0)

        assert rank_of(second, [first, second, second]) == 2

    def test_a_call_that_is_not_among_the_calls_is_refused(self) -> None:
        with pytest.raises(ValueError, match=r"toolu_lost is not one of the calls of its request"):
            rank_of(call("toolu_lost", 100.0), [call("toolu_a", 50.0)])


class TestTheNumbersOlderCallsHold:
    def test_a_file_of_an_older_call_holds_its_number_in_its_folder(self) -> None:
        older = call("toolu_a", 100.0, str(FOLDER / "shot-t1.mp4"))

        found = taken_before("shot", call("toolu_b", 200.0), [older])

        assert found == (Taken(FOLDER, 1),)

    @pytest.mark.parametrize(
        "name",
        [
            pytest.param("shot-t4.mp4", id="a clip"),
            pytest.param("shot-t4.last.png", id="its last frame"),
            pytest.param("shot-t4-2.png", id="the second of several files"),
            pytest.param("shot-t4-12.last.png", id="the last frame of the twelfth"),
        ],
    )
    def test_every_file_a_try_makes_holds_the_number_of_that_try(self, name: str) -> None:
        older = call("toolu_a", 100.0, str(FOLDER / name))

        assert taken_before("shot", call("toolu_b", 200.0), [older]) == (Taken(FOLDER, 4),)

    @pytest.mark.parametrize(
        "name",
        [
            pytest.param("toolu_a.mp4", id="the old name of a call"),
            pytest.param("shot_03.mp4", id="a name chosen by hand"),
            pytest.param("shot-t0.mp4", id="a zeroth try"),
            pytest.param("shot-t04.mp4", id="a number with a leading zero"),
            pytest.param("shot-tx.mp4", id="a try that is not a number"),
            pytest.param("shot-t1", id="no suffix"),
            pytest.param("other-t1.mp4", id="another request"),
            pytest.param("shot2-t1.mp4", id="another request whose id starts alike"),
            pytest.param("big-shot-t1.mp4", id="another request whose id ends alike"),
        ],
    )
    def test_a_file_the_naming_did_not_make_for_this_request_holds_no_number(
        self, name: str
    ) -> None:
        older = call("toolu_a", 100.0, str(FOLDER / name))

        assert taken_before("shot", call("toolu_b", 200.0), [older]) == ()

    def test_a_call_that_began_later_holds_nothing_against_this_one(self) -> None:
        later = call("toolu_c", 300.0, str(FOLDER / "shot-t3.mp4"))

        assert taken_before("shot", call("toolu_b", 200.0), [later]) == ()

    def test_a_call_holds_nothing_against_itself(self) -> None:
        itself = call("toolu_b", 200.0, str(FOLDER / "shot-t1.mp4"))

        assert taken_before("shot", itself, [itself]) == ()

    def test_every_older_file_of_every_older_call_is_listed(self) -> None:
        one = call("toolu_a", 100.0, str(FOLDER / "shot-t1.mp4"), str(FOLDER / "shot-t1.last.png"))
        two = call("toolu_b", 150.0, str(FOLDER / "shot-t2.mp4"))

        found = taken_before("shot", call("toolu_c", 200.0), [one, two])

        assert [each.attempt for each in found] == [1, 1, 2]

    @pytest.mark.parametrize(
        "recorded",
        [
            pytest.param(None, id="no path"),
            pytest.param("", id="an empty path"),
            pytest.param("   ", id="a blank path"),
            pytest.param(42, id="a number"),
            pytest.param(["shot-t1.mp4"], id="a list"),
        ],
    )
    def test_a_record_with_no_usable_path_holds_nothing(self, recorded: object) -> None:
        older = call("toolu_a", 100.0, recorded)

        assert taken_before("shot", call("toolu_b", 200.0), [older]) == ()

    def test_a_path_with_dots_in_it_is_read_where_it_leads(self) -> None:
        older = call("toolu_a", 100.0, f"{FOLDER}/../shot/./shot-t2.mp4")

        assert taken_before("shot", call("toolu_b", 200.0), [older]) == (Taken(FOLDER, 2),)

    def test_a_blank_id_is_refused(self) -> None:
        with pytest.raises(ValueError, match=r"step_id must be a non-empty text"):
            taken_before("", call("toolu_b", 200.0), [])


class TestTheNumberOfACall:
    def test_the_number_in_the_name_of_its_file_is_the_number_of_the_try(self) -> None:
        second = call("b", 2.0, "/film/media/takes/shot/shot-t2.mp4")

        assert attempt_of("shot", second, [second]) == 2

    def test_a_name_that_skips_numbers_is_believed_over_the_place_among_the_calls(self) -> None:
        only = call("a", 1.0, "/film/media/takes/shot/shot-t5.mp4")

        assert attempt_of("shot", only, [only]) == 5

    def test_a_call_with_no_file_is_numbered_by_its_place(self) -> None:
        first, second = call("a", 1.0), call("b", 2.0)

        assert attempt_of("shot", second, [first, second]) == 2

    def test_a_file_named_for_another_request_does_not_count(self) -> None:
        first = call("a", 1.0, "/film/media/takes/shot/other-t4.mp4")

        assert attempt_of("shot", first, [first]) == 1

    def test_the_file_of_a_call_that_made_several_gives_the_same_number(self) -> None:
        both = call("a", 1.0, "/f/shot-t3-1.mp4", "/f/shot-t3-2.mp4")

        assert attempt_of("shot", both, [both]) == 3

    def test_a_blank_request_id_is_refused(self) -> None:
        with pytest.raises(ValueError, match="step_id"):
            attempt_of(" ", call("a", 1.0), [])
