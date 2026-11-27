"""CAN-001, CAN-006 and CAN-011: an episode's cast and brief held to the canon of its series."""

from __future__ import annotations

import pytest
from canon_docs import FISHERMAN_DIES, MakeEpisode
from canon_docs import make_episode as make_episode  # the fixture
from dramakit.canon_cast import cast_fields, gone_cast, series_format
from dramakit.check_canon import EVALUATORS
from dramakit.findings import Issue
from dramakit.subject import Unavailable
from fixtures_package import MakeSubject

# A cue for Bo, who left the ferry on day 2, order 3.
BO_SPEAKS = """EXT. HARBOUR PIER - DAWN

Mist lies on flat water.

BO
Ropes first.
"""
DEAD = {"cast[3].status[1].status": "dead"}
FISHERMAN_LIVES = {
    **FISHERMAN_DIES,
    "id": "fisherman-lives",
    "value": "The fisherman swims ashore.",
    "source": "retcon",
    "retcon": "retcon-1",
}
RETCON = {
    "id": "retcon-1",
    "log": 4,
    "reason": "The owner wants the fisherman back.",
    "from_story_time": {"day": 2, "order": 1},
    "episodes": [],
}
RETCON_WORDS = {
    "at": "2026-11-05T16:00:00Z",
    "command": "dramakit series retcon record proposal.json",
    "words": "He swims ashore; he never drowned.",
}
EXITED = {"cast[3].status[1].status": "exited"}
LEAVES = {"series_delta": {"exits": [{"subject": "fisherman", "status": "dead", "at": "s02"}]}}
RETURNS = {"series_delta": {"returns": [{"subject": "fisherman", "at": "s02"}]}}


def paths(issues: list[Issue]) -> list[str]:
    return [issue.path for issue in issues]


class TestEveryCanonCheckNeedsASeries:
    @pytest.mark.parametrize("name", sorted(EVALUATORS))
    def test_a_package_that_names_no_series_is_not_checked(
        self, make_subject: MakeSubject, name: str
    ) -> None:
        with pytest.raises(Unavailable, match="the brief names no series"):
            EVALUATORS[name](make_subject())


class TestGoneCast:
    def test_a_dead_character_who_is_cast_and_seen_is_found_once_at_the_cast_entry(
        self, make_episode: MakeEpisode
    ) -> None:
        issues = gone_cast(make_episode())

        assert paths(issues) == ["characters[0]"]
        assert issues[0].message == (
            "'The fisherman' is dead as of day 3 in the bible of last-ferry, and episode 3, "
            "which starts then, casts them and names them in 2 shots."
        )

    @pytest.mark.parametrize(
        ("start", "found"),
        [((2, 0), []), ((2, 1), ["characters[0]"]), ((1, 0), []), ((-5, 0), [])],
        ids=["the day before", "the moment of death", "day one", "long before"],
    )
    def test_an_episode_set_before_the_death_may_show_him(
        self, make_episode: MakeEpisode, start: tuple[int, int], found: list[str]
    ) -> None:
        assert paths(gone_cast(make_episode(start=start))) == found

    def test_an_episode_in_which_he_dies_may_show_him(self, make_episode: MakeEpisode) -> None:
        assert gone_cast(make_episode(start=(2, 0), end=(3, 0))) == []

    def test_an_episode_that_records_his_death_on_its_own_start_day_may_show_him(
        self, make_episode: MakeEpisode
    ) -> None:
        assert gone_cast(make_episode(LEAVES, start=(2, 1))) == []

    def test_a_death_recorded_before_the_episode_still_counts_against_it(
        self, make_episode: MakeEpisode
    ) -> None:
        assert paths(gone_cast(make_episode(LEAVES, start=(3, 0)))) == ["characters[0]"]

    def test_a_character_who_has_exited_is_found_too(self, make_episode: MakeEpisode) -> None:
        issues = gone_cast(make_episode(bible=EXITED))

        assert paths(issues) == ["characters[0]"]
        assert "'The fisherman' has left the story as of day 3" in issues[0].message

    def test_an_exited_character_the_delta_brings_back_may_appear(
        self, make_episode: MakeEpisode
    ) -> None:
        assert gone_cast(make_episode(RETURNS, bible=EXITED)) == []

    def test_a_dead_character_comes_back_only_by_a_retcon(self, make_episode: MakeEpisode) -> None:
        assert paths(gone_cast(make_episode(RETURNS, bible=DEAD))) == ["characters[0]"]

    def test_a_retcon_that_takes_the_death_back_lifts_the_finding(
        self, make_episode: MakeEpisode
    ) -> None:
        bible = {
            "facts[4].superseded_by": "fisherman-lives",
            "facts": lambda facts: [*facts, FISHERMAN_LIVES],
            "retcons": [RETCON],
            "log": lambda log: [*log, RETCON_WORDS],
        }

        assert gone_cast(make_episode(bible=bible)) == []

    def test_a_gone_character_who_is_only_cast_is_found(self, make_episode: MakeEpisode) -> None:
        issues = gone_cast(make_episode({"shots[1].characters": [], "shots[2].characters": []}))

        assert paths(issues) == ["characters[0]"]
        assert issues[0].message.endswith("which starts then, casts them.")

    def test_a_gone_character_who_is_not_cast_but_speaks_is_found_at_the_cue(
        self, make_episode: MakeEpisode
    ) -> None:
        speaking = gone_cast(make_episode(script=BO_SPEAKS))

        # Bo comes before the fisherman in the bible's cast.
        assert paths(speaking) == ["harbour-morning.fountain:5", "characters[0]"]
        assert speaking[0].message.endswith("names them in 1 speaker cue.")
        assert "'Bo' has left the story as of day 3" in speaking[0].message

    @pytest.mark.parametrize("cue", ["TOM HALE", "FISHERMAN"], ids=["by name", "by id"])
    def test_a_cue_finds_the_character_by_name_or_by_id(
        self, make_episode: MakeEpisode, cue: str
    ) -> None:
        script = BO_SPEAKS.replace("BO\n", f"{cue}\n")

        issues = gone_cast(make_episode(script=script, bible={"cast[3].name": "Tom Hale"}))

        assert paths(issues) == ["characters[0]"]
        assert issues[0].message.endswith("2 shots and names them in 1 speaker cue.")

    def test_a_gone_character_who_speaks_a_narration_line_is_found(
        self, make_episode: MakeEpisode
    ) -> None:
        subject = make_episode({"narration[0].speaker_ref": "bo"})

        assert paths(gone_cast(subject)) == ["narration[0].speaker_ref", "characters[0]"]

    def test_a_character_the_bible_does_not_hold_is_the_episodes_own(
        self, make_episode: MakeEpisode
    ) -> None:
        subject = make_episode(bible={"cast[3].id": "keeper", "facts[4].subject_id": "keeper"})

        assert gone_cast(subject) == []


class TestCastFields:
    def test_a_character_copied_from_the_bible_keeps_every_field(
        self, make_episode: MakeEpisode
    ) -> None:
        assert cast_fields(make_episode()) == []

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("name", "The old fisherman"),
            ("height_cm", 170),
            ("identity_anchors.sex", "female"),
            ("identity_anchors.hair", "long red hair"),
            ("identity_anchors.outfit", "a green raincoat"),
        ],
    )
    def test_a_field_the_episode_changes_is_found(
        self, make_episode: MakeEpisode, field: str, value: object
    ) -> None:
        issues = cast_fields(make_episode({f"characters[0].{field}": value}))

        assert paths(issues) == [f"characters[0].{field}"]

    def test_a_field_the_episode_leaves_out_is_found(self, make_episode: MakeEpisode) -> None:
        issues = cast_fields(make_episode({"characters[0].height_cm": None}))

        assert paths(issues) == ["characters[0].height_cm"]
        assert issues[0].quote == "characters[0].height_cm is nothing; the bible has 178"

    def test_an_outfit_left_out_is_found_though_no_state_sets_one(
        self, make_episode: MakeEpisode
    ) -> None:
        issues = cast_fields(make_episode({"characters[0].identity_anchors.outfit": None}))

        assert paths(issues) == ["characters[0].identity_anchors.outfit"]

    def test_states_whose_parents_run_in_a_ring_are_read_once_each(
        self, make_episode: MakeEpisode
    ) -> None:
        ring = {"cast[3].states": [{**BASE[0], "parent": "soaked"}, SOAKED]}
        edits = {"characters[0].identity_anchors.outfit": "a soaked jumper"}

        assert cast_fields(make_episode(edits, bible=ring)) == []

    def test_a_field_the_bible_leaves_unset_is_the_episodes_to_fill(
        self, make_episode: MakeEpisode
    ) -> None:
        subject = make_episode({"characters[0].identity_anchors.build": "broad and stooped"})

        assert cast_fields(subject) == []

    def test_a_voice_the_bible_gives_is_kept(self, make_episode: MakeEpisode) -> None:
        voiced = {"cast[3].voice": {"description": "slow and hoarse"}}
        same = {"characters[0].voice": {"description": "slow and hoarse"}}
        other = {"characters[0].voice": {"description": "quick and bright"}}

        assert cast_fields(make_episode(same, bible=voiced)) == []
        assert paths(cast_fields(make_episode(other, bible=voiced))) == [
            "characters[0].voice.description"
        ]
        assert paths(cast_fields(make_episode(bible=voiced))) == ["characters[0].voice.description"]

    def test_an_outfit_of_the_state_the_character_is_in_is_kept(
        self, make_episode: MakeEpisode
    ) -> None:
        bible = {"cast[3].states": [*BASE, SOAKED]}

        subject = make_episode(
            {"characters[0].identity_anchors.outfit": "a soaked jumper"}, bible=bible
        )

        assert cast_fields(subject) == []

    @pytest.mark.parametrize(
        ("start", "end"), [((3, 0), (3, 0)), ((3, 0), (4, 0))], ids=["after", "during"]
    )
    def test_an_outfit_of_a_state_not_begun_as_the_episode_starts_is_found(
        self, make_episode: MakeEpisode, start: tuple[int, int], end: tuple[int, int]
    ) -> None:
        bible = {"cast[3].states": [*BASE, {**SOAKED, "from_story_time": {"day": 4}}]}
        edits = {"characters[0].identity_anchors.outfit": "a soaked jumper"}

        subject = make_episode(edits, bible=bible, start=start, end=end)

        assert paths(cast_fields(subject)) == ["characters[0].identity_anchors.outfit"]

    def test_a_state_passes_on_what_its_parents_change(self, make_episode: MakeEpisode) -> None:
        bible = {"cast[3].states": [*BASE, SOAKED, BANDAGED]}
        edits = {
            "characters[0].identity_anchors.outfit": "a soaked jumper",
            "characters[0].identity_anchors.hair": "a bandage over grey hair",
        }

        other_parent = {"cast[3].states": [*BASE, SOAKED, {**BANDAGED, "parent": "base"}]}

        assert cast_fields(make_episode(edits, bible=bible)) == []
        assert paths(cast_fields(make_episode(edits, bible=other_parent))) == [
            "characters[0].identity_anchors.outfit"
        ]

    def test_a_state_overrides_what_its_parent_sets(self, make_episode: MakeEpisode) -> None:
        bible = {"cast[3].states": [*BASE, SOAKED, DRIED]}
        dry = {"characters[0].identity_anchors.outfit": "a dry jumper"}
        soaked = {"characters[0].identity_anchors.outfit": "a soaked jumper"}

        assert cast_fields(make_episode(dry, bible=bible)) == []
        assert paths(cast_fields(make_episode(soaked, bible=bible))) == [
            "characters[0].identity_anchors.outfit"
        ]

    def test_a_state_changes_no_anchor_it_may_not(self, make_episode: MakeEpisode) -> None:
        bible = {"cast[3].states": [*BASE, SOAKED]}
        edits = {"characters[0].identity_anchors.sex": "a soaked jumper"}

        assert paths(cast_fields(make_episode(edits, bible=bible))) == [
            "characters[0].identity_anchors.sex"
        ]

    @pytest.mark.parametrize("anchor", ["base_expression", "build"])
    def test_a_state_replaces_a_face_and_a_build_as_well(
        self, make_episode: MakeEpisode, anchor: str
    ) -> None:
        state = {**SOAKED, "changes": {anchor: "gasping"}}
        bible = {"cast[3].states": [*BASE, state], f"cast[3].identity_anchors.{anchor}": "calm"}

        said = {f"characters[0].identity_anchors.{anchor}": "gasping"}
        other = {f"characters[0].identity_anchors.{anchor}": "steady"}

        assert cast_fields(make_episode(said, bible=bible)) == []
        assert paths(cast_fields(make_episode(other, bible=bible))) == [
            f"characters[0].identity_anchors.{anchor}"
        ]


BASE = [{"id": "base", "from_story_time": {"day": 1}, "reason": "As designed."}]
SOAKED = {
    "id": "soaked",
    "from_story_time": {"day": 1, "order": 5},
    "parent": "base",
    "changes": {"outfit": "a soaked jumper"},
    "reason": "He fell in.",
}
BANDAGED = {
    "id": "bandaged",
    "from_story_time": {"day": 1, "order": 6},
    "parent": "soaked",
    "changes": {"hair": "a bandage over grey hair"},
    "reason": "He hit his head.",
}
DRIED = {
    "id": "dried",
    "from_story_time": {"day": 1, "order": 7},
    "parent": "soaked",
    "changes": {"outfit": "a dry jumper"},
    "reason": "He changed.",
}


class TestSeriesFormat:
    def test_a_brief_that_keeps_the_bibles_style_and_format_passes(
        self, make_episode: MakeEpisode
    ) -> None:
        assert series_format(make_episode()) == []

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("style_line", "Hard noon light."),
            ("palette", "monochrome"),
            ("style_family", "animation_3d"),
            ("family", "narrative"),
            ("structure_template", "micro-drama@1"),
            ("platform", "tiktok"),
            ("aspect_ratio", "16:9"),
            ("resolution", "1080p"),
        ],
    )
    def test_each_field_the_brief_changes_is_found(
        self, make_episode: MakeEpisode, field: str, value: str
    ) -> None:
        bible = {"style.style_family": "painterly"} if field == "style_family" else {}

        issues = series_format(make_episode({f"brief.{field}": value}, bible=bible))

        assert paths(issues) == [f"brief.{field}"]

    @pytest.mark.parametrize("field", ["family", "structure_template", "resolution"])
    def test_a_format_the_bible_leaves_unset_is_the_episodes_to_choose(
        self, make_episode: MakeEpisode, field: str
    ) -> None:
        changed = {"family": "narrative", "structure_template": "micro-drama@1"}
        bible = {"format": lambda form: {key: form[key] for key in form if key != field}}

        subject = make_episode({f"brief.{field}": changed.get(field, "1080p")}, bible=bible)

        assert series_format(subject) == []

    @pytest.mark.parametrize(
        ("runtime", "found"),
        [(10, []), (20, []), (9.5, ["brief.runtime_s"]), (20.5, ["brief.runtime_s"])],
    )
    def test_the_runtime_stays_in_the_series_band(
        self, make_episode: MakeEpisode, runtime: float, found: list[str]
    ) -> None:
        assert paths(series_format(make_episode({"brief.runtime_s": runtime}))) == found
