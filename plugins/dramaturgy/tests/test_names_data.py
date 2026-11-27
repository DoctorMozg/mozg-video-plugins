"""The shipped data/names.json: what every release of the name lists has to keep true."""

from __future__ import annotations

from pathlib import Path

import pytest
from data_hygiene import EvidenceHygiene, FileHygiene, Rows
from dramakit.evidence import EvidenceKind
from dramakit.names import NameSet
from dramakit.names_loader import DEFAULT_PATH

LIST_IDS = [
    "story_prompts",
    "science_fiction_stories",
    "gemini_story_app",
    "claude_name_requests",
    "llama_story_requests",
    "fictional_researchers",
]

# Names that several reports attest and that a source re-read on 2026-10-25 states, each in the
# list built from that source.
FROM_A_SOURCE = [
    ("story_prompts", "given", "Clara"),
    ("story_prompts", "given", "Sarah"),
    ("science_fiction_stories", "given", "Kael"),
    ("llama_story_requests", "given", "Luna"),
    ("fictional_researchers", "family", "Vasquez"),
    ("fictional_researchers", "full", "Sarah Chen"),
]


class TestShape:
    def test_the_set_holds_the_defaults_of_models_in_english(self, shipped_names: NameSet) -> None:
        assert (shipped_names.name, shipped_names.language) == ("llm_defaults", "en")

    def test_the_lists_are_the_ones_the_rules_and_the_skills_name(
        self, shipped_names: NameSet
    ) -> None:
        assert [item.id for item in shipped_names.lists] == LIST_IDS

    def test_a_full_name_is_made_of_a_given_and_a_family_name_of_its_own_list(
        self, shipped_names: NameSet
    ) -> None:
        broken = [
            (item.id, name)
            for item in shipped_names.lists
            for name in item.full
            if name.split()[0] not in item.given or name.split()[-1] not in item.family
        ]
        assert broken == []

    def test_a_list_is_not_a_copy_of_another(self, shipped_names: NameSet) -> None:
        sets = [(item.given, item.family, item.full) for item in shipped_names.lists]
        assert len(set(sets)) == len(sets)

    def test_the_three_names_of_the_cross_model_study_are_listed(
        self, shipped_names: NameSet
    ) -> None:
        assert shipped_names.get("story_prompts").given[:3] == ("Elias", "Mara", "Elara")

    @pytest.mark.parametrize(("list_id", "kind", "name"), FROM_A_SOURCE)
    def test_a_name_that_a_source_states_is_in_the_list_built_from_it(
        self, shipped_names: NameSet, list_id: str, kind: str, name: str
    ) -> None:
        assert name in getattr(shipped_names.get(list_id), kind)


class TestEvidence(EvidenceHygiene):
    @pytest.fixture
    def rows(self, shipped_names: NameSet) -> Rows:
        return list(shipped_names.rows())

    @pytest.fixture
    def statements(self, shipped_names: NameSet) -> list[str]:
        return [shipped_names.what] + [item.what for item in shipped_names.lists]

    def test_a_measured_list_gives_its_sample_size_and_the_sources_are_pages(
        self, shipped_names: NameSet
    ) -> None:
        entries = [entry for item in shipped_names.lists for entry in item.evidence]
        assert [e.source for e in entries if not e.source.startswith("https://")] == []
        assert [e.source for e in entries if e.kind is EvidenceKind.MEASURED and e.n is None] == []

    def test_every_entry_names_the_day_its_source_was_fetched_as_the_day_it_was_checked(
        self, shipped_names: NameSet
    ) -> None:
        entries = [entry for item in shipped_names.lists for entry in item.evidence]
        assert [e.source for e in entries if f"fetched {e.verified_on}" not in e.population] == []

    def test_a_list_of_measurements_is_not_backed_by_hearsay_alone(
        self, shipped_names: NameSet
    ) -> None:
        kinds = {item.id: {e.kind for e in item.evidence} for item in shipped_names.lists}
        assert kinds["story_prompts"] >= {EvidenceKind.MEASURED}
        assert kinds["claude_name_requests"] == {EvidenceKind.MEASURED}
        assert kinds["fictional_researchers"] == {EvidenceKind.MEASURED}

    def test_a_list_of_users_reports_claims_no_measurement(self, shipped_names: NameSet) -> None:
        kinds = {e.kind for e in shipped_names.get("llama_story_requests").evidence}

        assert kinds == {EvidenceKind.COMMUNITY}


class TestFile(FileHygiene):
    @pytest.fixture
    def data_file(self) -> Path:
        return DEFAULT_PATH
