"""An insert in the generation plan: its request names what it covers, from when and for how long,
and the manifest row of the same shot says the same, since both are written from the shot.
"""

from __future__ import annotations

from export_docs import MakeSubject, manifest_of, plan_of, problem_lines, request, section
from insert_docs import insert_of, with_inserts

# Seedance makes clips of 4 s and more, so an insert here plays 4 s.
LONG = {"planned_s": 4}


class TestTheRequestOfAnInsert:
    def test_it_names_its_anchor_where_it_starts_and_for_how_long(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, with_inserts(insert_of("s02", 1.5, **LONG)))

        assert problem_lines(export) == []
        assert request(export, "i1")["insert"] == {"over": "s02", "at_s": 1.5, "seconds": 4}

    def test_an_insert_at_the_start_of_its_anchor_writes_the_zero(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, with_inserts(insert_of("s02", 0, **LONG))), "i1")

        assert sent["insert"]["at_s"] == 0

    def test_the_seconds_are_what_the_insert_shows_not_what_the_take_is_asked_for(
        self, make_subject: MakeSubject
    ) -> None:
        windowed = insert_of("s02", 1, take_s=5, planned_s=3, in_s=0.5, out_s=3.5)
        sent = request(plan_of(make_subject, with_inserts(windowed)), "i1")

        assert (sent["insert"]["seconds"], sent["expect"]["duration_s"]) == (3, 5)

    def test_a_shot_that_is_no_insert_carries_none(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, with_inserts(insert_of("s02", 1, **LONG)))

        assert "insert" not in request(export, "s02")


class TestTheRowOfTheSameInsert:
    def test_the_manifest_row_and_the_request_agree(self, make_subject: MakeSubject) -> None:
        edits = with_inserts(insert_of("s02", 1.5, **LONG))
        sent = request(plan_of(make_subject, edits), "i1")["insert"]
        manifest = manifest_of(make_subject, edits)
        assert problem_lines(manifest) == []
        row = next(each for each in section(manifest, "shots") if each["shot_id"] == "i1")

        assert (row["insert_over"], row["at_s"], row["planned_s"]) == (
            sent["over"],
            sent["at_s"],
            sent["seconds"],
        )
