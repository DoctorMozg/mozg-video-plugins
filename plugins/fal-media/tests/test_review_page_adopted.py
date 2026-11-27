"""A take that stands for a request by adoption is shown on the review page, with its origin."""

from __future__ import annotations

from dataclasses import replace

from fal_adopt_docs import adopted_row
from fal_ledger_docs import PutRows
from fal_page_docs import Film, PageRig, harbour_film, harbour_requests
from fal_plan_docs import Json, MakeFile, request
from falkit.command import EXIT_OK

WAVES: Json = {"duration": "4", "prompt": "waves lap at the posts"}


def reworded_film(make_file: MakeFile) -> Film:
    """The harbour film whose first shot now carries a prompt that its old take was made without."""
    shot = request(id="s01", out="media/takes/s01", links={"shot_id": "s01"}, input=WAVES)
    requests = [shot if each["id"] == "s01" else each for each in harbour_requests()]
    return harbour_film(make_file, requests)


def written(page: PageRig, film: Film) -> None:
    result = page.write(film)
    assert (result.status, result.err) == (EXIT_OK, "")


class TestAnAdoptedTake:
    def test_it_is_the_chosen_verified_attempt_of_the_request(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        film = reworded_film(make_file)
        call = film.call("s01", 1)
        put_rows(*call.rows(), adopted_row(call.tool_use_id, "s01", WAVES))

        written(page, film)

        attempt = film.attempt("s01", 1)
        assert (attempt["state"], attempt["chosen"]) == ("verified", True)

    def test_a_note_names_the_file_it_was_adopted_from_and_the_reason(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        film = reworded_film(make_file)
        call = film.call("s01", 1)
        put_rows(*call.rows(), adopted_row(call.tool_use_id, "s01", WAVES))

        written(page, film)

        [need] = film.needs()
        assert (need["level"], need["shot"]) == ("note", "s01")
        assert "adoption from plan.json (wording only)" in str(need["text"])

    def test_a_note_names_the_fix_whose_call_stands_for_the_take(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        film = reworded_film(make_file)
        call = film.call("s01", 1)
        put_rows(*call.rows(), adopted_row(call.tool_use_id, "s01", WAVES, fix_step="s01-fix1"))

        written(page, film)

        [need] = film.needs()
        assert "adoption from plan.json, fix s01-fix1 (wording only)" in str(need["text"])

    def test_a_note_names_the_redraw_whose_call_stands_for_the_take(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        film = reworded_film(make_file)
        call = film.call("s01", 1)
        put_rows(
            *call.rows(), adopted_row(call.tool_use_id, "s01", WAVES, redraw_step="s01-redraw1")
        )

        written(page, film)

        [need] = film.needs()
        assert "adoption from plan.json, redraw s01-redraw1 (wording only)" in str(need["text"])

    def test_a_retake_made_for_the_plan_as_it_stands_has_no_note_beside_it(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        film = reworded_film(make_file)
        adopted = film.call("s01", 1, minute=1)
        retake = replace(film.call("s01", 2, minute=2), payload={**WAVES, "end_user_id": "s01-a2"})
        put_rows(*adopted.rows(), adopted_row(adopted.tool_use_id, "s01", WAVES), *retake.rows())

        written(page, film)

        [need] = film.needs()
        assert "s01 t1" in str(need["text"])
        assert film.attempt("s01", 2)["chosen"] is True

    def test_a_take_made_for_the_plan_as_it_stands_has_no_such_note(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        film = harbour_film(make_file)
        put_rows(*film.call("s01", 1).rows())

        written(page, film)

        assert film.needs() == []

    def test_an_adoption_whose_input_has_changed_since_stands_for_nothing(
        self, page: PageRig, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        film = reworded_film(make_file)
        call = film.call("s01", 1)
        put_rows(*call.rows(), adopted_row(call.tool_use_id, "s01", {**WAVES, "prompt": "calm"}))

        written(page, film)

        assert film.needs() == []
        assert film.attempt("s01", 1)["chosen"] is False
