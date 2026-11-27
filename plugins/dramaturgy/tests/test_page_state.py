"""The shot cards of the review page name the state a shot shows and the plate it is sent."""

from __future__ import annotations

from jsonschema import Draft202012Validator
from page_docs import ReadSection, RunPage, shot_of
from page_docs import film as film  # the fixture
from page_docs import page_validator as page_validator  # the fixture
from page_docs import read_section as read_section  # the fixture
from page_docs import run_page as run_page  # the fixture
from page_docs import write_film as write_film  # the fixture
from review_cli_docs import put_json as put_json  # the fixture
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import review_registry as review_registry  # the fixture
from test_state_plate import with_state


class TestTheCardsOfAStateStartedInTheEpisode:
    def test_the_shot_that_starts_it_keeps_the_old_plate_and_names_the_state(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page(edits=with_state())

        card = shot_of(read_section(), "s02")
        assert card["states"] == [{"subject": "fisherman", "state": "soaked", "role": "starts"}]
        assert "fisherman-ref" in card["refs"]
        assert "fisherman-soaked" not in card["refs"]

    def test_a_later_shot_is_sent_the_state_plate_in_place_of_the_old_one(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page(edits=with_state())

        card = shot_of(read_section(), "s03")
        assert card["states"] == [
            {
                "subject": "fisherman",
                "state": "soaked",
                "role": "holds",
                "plate": "fisherman-soaked",
            }
        ]
        assert "fisherman-soaked" in card["refs"]
        assert "fisherman-ref" not in card["refs"]

    def test_a_shot_before_it_shows_no_state(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page(edits=with_state())

        assert "states" not in shot_of(read_section(), "s01")

    def test_the_section_keeps_its_contract(
        self,
        run_page: RunPage,
        read_section: ReadSection,
        page_validator: Draft202012Validator,
    ) -> None:
        run_page(edits=with_state())

        assert list(page_validator.iter_errors(read_section())) == []
