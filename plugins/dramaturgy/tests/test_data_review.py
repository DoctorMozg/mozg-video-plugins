"""`dramakit data` for the review kind: the passes of each runtime class and the rubric cut-offs."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from data_docs import Run, failing
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.data_review import review_entries
from dramakit.review_data import ReviewData
from dramakit.sources import Sources, shipped_sources
from fixtures_review import MakeExcerpts, MakeReview
from fixtures_review import make_class as make_class  # the fixture
from fixtures_review import make_excerpts as make_excerpts  # the fixture
from fixtures_review import make_review as make_review  # the fixture
from fixtures_review import make_rubric as make_rubric  # the fixture
from fixtures_review import shipped_review as shipped_review  # the fixture

MakeSources = Callable[..., Sources]

LISTING = """\
assignment  fallback general
    Who reads what.
class.30  general
    A row of the review file.
class.60  general, pacing
    A row of the review file.
class.120  general, pacing, theme-tone, continuity; audition
    A row of the review file.
rubric.ship_from  20
    A row of the review file.
rubric.revise_from  15
    A row of the review file.
rubric.guarded_criteria  1, 4
    A row of the review file.
7 entries
"""

SOURCE = """\
evidence: 1
1. definition, checked 2026-10-19 (fresh)
    source: contracts/production-package/schema.json
    population: every package
"""

SHOWN = [
    pytest.param(
        "assignment",
        "assignment\n    Who reads what.\nfallback: general\n" + SOURCE,
        id="assignment",
    ),
    pytest.param(
        "class.120",
        "class.120\n    A row of the review file.\n"
        "seconds: 120\njoins: theme-tone, continuity\n"
        "passes: general, pacing, theme-tone, continuity\naudition: yes\nquestions: G1\n" + SOURCE,
        id="a class with an audition",
    ),
    pytest.param(
        "class.30",
        "class.30\n    A row of the review file.\n"
        "seconds: 30\njoins: general\npasses: general\naudition: no\nquestions: G1\n" + SOURCE,
        id="the shortest class",
    ),
    pytest.param(
        "rubric.ship_from",
        "rubric.ship_from\n    A row of the review file.\nvalue: 20\n" + SOURCE,
        id="a cut-off",
    ),
    pytest.param(
        "rubric.guarded_criteria",
        "rubric.guarded_criteria\n    A row of the review file.\nvalue: 1, 4\n" + SOURCE,
        id="the guarded criteria",
    ),
]

# Ids that name no entry: the kind is right and the id is not.
NOT_FOUND = [
    pytest.param("class.45", id="a length that is no class"),
    pytest.param("class.", id="a class without its length"),
    pytest.param("120", id="a bare length"),
    pytest.param("Class.120", id="another case"),
    pytest.param(" class.120", id="a leading space"),
    pytest.param("rubric", id="the rubric without a cut-off"),
    pytest.param("rubric.verdict", id="a cut-off the rubric lacks"),
    pytest.param("label.scene", id="a label kind the review lacks"),
    pytest.param("excerpts.SCR-040", id="a rule the review gives no excerpts"),
    pytest.param("", id="no id at all"),
    pytest.param("runtime_s", id="the id of another kind"),
]


class TestList:
    def test_the_classes_and_the_cut_offs_are_listed_with_what_each_says(
        self, run_dramakit: Run
    ) -> None:
        assert run_dramakit("data", "list", "review") == (EXIT_OK, LISTING, "")

    def test_the_json_gives_the_values_of_a_class_without_its_sources(
        self, run_dramakit: Run
    ) -> None:
        _, out, _ = run_dramakit("data", "list", "review", "--json")

        listing = json.loads(out)
        assert listing["kind"] == "review"
        assert listing["entries"][3] == {
            "id": "class.120",
            "what": "A row of the review file.",
            "values": {
                "seconds": 120,
                "joins": ["theme-tone", "continuity"],
                "passes": ["general", "pacing", "theme-tone", "continuity"],
                "audition": True,
                "questions": ["G1"],
            },
        }

    def test_the_ids_are_those_the_evidence_checks_of_the_review_file_use(
        self, small_review: ReviewData
    ) -> None:
        assert [entry.id for entry in review_entries(small_review)] == [
            row for row, _ in small_review.rows()
        ]

    def test_the_ids_of_the_shipped_file_are_those_of_its_evidence_checks(
        self, shipped_review: ReviewData
    ) -> None:
        assert [entry.id for entry in review_entries(shipped_review)] == [
            row for row, _ in shipped_review.rows()
        ]

    def test_a_review_file_that_does_not_load_is_a_refusal(
        self, run_dramakit: Run, make_sources: MakeSources
    ) -> None:
        sources = make_sources(
            review=failing("the review file is broken: classes[0] has no seconds")
        )

        status, out, err = run_dramakit("data", "list", "review", sources=sources)

        assert (status, out) == (EXIT_USAGE, "")
        assert err == "dramakit: the review file is broken: classes[0] has no seconds\n"


class TestShow:
    @pytest.mark.parametrize(("entry_id", "text"), SHOWN)
    def test_an_entry_shows_its_values_and_every_source_behind_them(
        self, run_dramakit: Run, entry_id: str, text: str
    ) -> None:
        assert run_dramakit("data", "show", "review", entry_id) == (EXIT_OK, text, "")

    def test_the_json_of_a_cut_off_gives_its_value_and_its_sources_with_their_age(
        self, run_dramakit: Run
    ) -> None:
        _, out, _ = run_dramakit("data", "show", "review", "rubric.revise_from", "--json")

        expected = {
            "kind": "review",
            "id": "rubric.revise_from",
            "what": "A row of the review file.",
            "values": {"value": 15},
            "evidence": [
                {
                    "kind": "definition",
                    "source": "contracts/production-package/schema.json",
                    "population": "every package",
                    "n": None,
                    "verified_on": "2026-10-19",
                    "freshness": "fresh",
                }
            ],
        }
        assert out == json.dumps(expected, indent=2) + "\n"

    def test_a_label_kind_shows_what_it_labels_and_its_values(
        self, run_dramakit: Run, make_sources: MakeSources, shipped_review: ReviewData
    ) -> None:
        sources = make_sources(review=lambda: shipped_review)

        _, out, _ = run_dramakit("data", "show", "review", "label.fact", sources=sources)

        assert out.splitlines()[:4] == [
            "label.fact",
            "    Each story fact of the script map, kept by the script or broken by it.",
            "of: fact",
            "values: kept, broken",
        ]

    def test_an_excerpt_rule_shows_how_many_excerpts_a_finding_of_it_needs(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        make_review: MakeReview,
        make_excerpts: MakeExcerpts,
    ) -> None:
        review = make_review(excerpts=(make_excerpts(),))
        sources = make_sources(review=lambda: review)

        _, listed, _ = run_dramakit("data", "list", "review", sources=sources)
        _, out, _ = run_dramakit("data", "show", "review", "excerpts.SCR-039", sources=sources)

        assert "excerpts.SCR-039  2 excerpts" in listed.splitlines()
        assert out.splitlines()[:3] == ["excerpts.SCR-039", "    Two lines.", "least: 2"]

    @pytest.mark.parametrize("entry_id", NOT_FOUND)
    def test_an_id_that_names_nothing_is_refused_with_the_ids_there_are(
        self, run_dramakit: Run, entry_id: str
    ) -> None:
        status, out, err = run_dramakit("data", "show", "review", entry_id)

        assert (status, out) == (EXIT_USAGE, "")
        assert err == (
            f"dramakit: there is no review entry {entry_id!r}; the ids are assignment, class.30, "
            "class.60, class.120, rubric.ship_from, rubric.revise_from, rubric.guarded_criteria\n"
        )

    def test_a_review_file_that_does_not_load_is_a_refusal(
        self, run_dramakit: Run, make_sources: MakeSources
    ) -> None:
        sources = make_sources(review=failing("the review file cannot be read"))

        status, out, err = run_dramakit("data", "show", "review", "class.30", sources=sources)

        assert (status, out, err) == (EXIT_USAGE, "", "dramakit: the review file cannot be read\n")


class TestShippedData:
    @pytest.mark.parametrize("seconds", [30, 60, 120, 300])
    def test_each_class_names_the_passes_that_run_at_its_length(
        self, run_dramakit: Run, shipped_review: ReviewData, seconds: int
    ) -> None:
        level = shipped_review.runtime_class(seconds)

        _, out, _ = run_dramakit(
            "data", "show", "review", f"class.{seconds}", "--json", sources=shipped_sources()
        )

        assert json.loads(out)["values"]["passes"] == list(shipped_review.passes_at(level))

    def test_the_cut_offs_are_the_ones_the_rubric_applies(
        self, run_dramakit: Run, shipped_review: ReviewData
    ) -> None:
        shown = {
            name: json.loads(
                run_dramakit(
                    "data", "show", "review", f"rubric.{name}", "--json", sources=shipped_sources()
                )[1]
            )["values"]["value"]
            for name in ("ship_from", "revise_from", "guarded_criteria")
        }

        assert shown == {
            "ship_from": shipped_review.rubric.ship_from,
            "revise_from": shipped_review.rubric.revise_from,
            "guarded_criteria": list(shipped_review.rubric.guarded),
        }
