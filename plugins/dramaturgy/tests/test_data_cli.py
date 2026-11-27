"""The `data` command: what a skill reads to get a number, and what shows the sources behind it."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pytest
from data_docs import (
    Run,
    data_references,
    failing,
    unshowable_entries,
    unshowable_references,
    with_two_recaps,
)
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.data_cli import KINDS
from dramakit.families import Families
from dramakit.families_loader import parse_families
from dramakit.profiles import Profiles
from dramakit.rates import RatePack
from dramakit.rules import RuleRegistry
from dramakit.sources import Sources, shipped_sources

MakeSources = Callable[..., Sources]
FamiliesJson = Callable[[], dict[str, Any]]

NAMES_LISTING = """\
llm_defaults.en  2 lists
    Names that models choose again and again.
llm_defaults.en/story_prompts  2 given, 1 family, 1 full
    Names found in many stories.
llm_defaults.en/app_runs  1 given
    Names that an app kept returning.
3 entries
"""

TEMPLATE_LISTING = """\
one-act@1  narrative, social
    A piece of one idea from a hook to an ending.
recap@2  social
    A recap of work shown in footage.
2 entries
"""

FAMILY_ROW = """\
hook_deadline
    A number the checks need.
narrative: share 0.1
social: seconds 3
evidence: 1
1. definition, checked 2026-10-19 (fresh)
    source: the design
    population: every piece
"""

TEMPLATE_ROW = """\
recap@2
    A recap of work shown in footage.
families: social
stages: teardown, work, result
hook_stage: none
catalyst: none
exposition: none
evidence: 1
1. definition, checked 2026-10-19 (fresh)
    source: the design
    population: every piece
"""

VOICE_GROUP = """\
voice-a@1
    A speech model.
kind: voice
ssml_breaks: no
tags_per_segment: 1 to 3
endpoint: vendor/voice-a/tts
default_voice: Rachel
takes_speed: yes
speech_request: voice_field voice, language_field language_code
tempo: rate tempo.eleven_v3, unit words per second, value 2.5
speed: rate speed.elevenlabs_setting, unit times the natural tempo, value 1, band 0.7 to 1.2
rows: 6
    voice-a/ssml_breaks
    voice-a/tags_per_segment
    voice-a/endpoint
    voice-a/default_voice
    voice-a/takes_speed
    voice-a/speech_request
"""

PROFILE_ROW = """\
gen-a/internal_cut_min_s
    A value the checks need.
value: 13
evidence: 1
1. definition, checked 2026-10-19 (fresh)
    source: the design
    population: every piece
"""

NOTE_ROW = """\
gen-a/reference_limits
    What a reference may be.
evidence: 1
1. definition, checked 2026-10-19 (fresh)
    source: the design
    population: every piece
"""

NAMES_GROUP = """\
llm_defaults.en
    Names that models choose again and again.
story_prompts: given Elias, Mara; family Voss; full Elara Voss
app_runs: given Lyra
rows: 2
    llm_defaults.en/story_prompts
    llm_defaults.en/app_runs
"""

SHOWN = [
    pytest.param(("family", "hook_deadline"), FAMILY_ROW, id="a family row"),
    pytest.param(("template", "recap@2"), TEMPLATE_ROW, id="a template"),
    pytest.param(("template", "recap"), TEMPLATE_ROW, id="a template by its bare name"),
    pytest.param(("profile", "voice-a@1"), VOICE_GROUP, id="a profile"),
    pytest.param(("profile", "voice-a"), VOICE_GROUP, id="a profile by its bare name"),
    pytest.param(("profile", "gen-a/internal_cut_min_s"), PROFILE_ROW, id="a profile row"),
    pytest.param(
        ("profile", "gen-a@1/internal_cut_min_s"), PROFILE_ROW, id="a row, with the revision"
    ),
    pytest.param(("profile", "gen-a/reference_limits"), NOTE_ROW, id="a note"),
    pytest.param(("names", "llm_defaults.en"), NAMES_GROUP, id="a set of names"),
]

# Ids that name nothing among the names: the kind and the id.
NOT_FOUND = [
    pytest.param("llm_defaults", id="a set without its language"),
    pytest.param("llm_defaults.de", id="a language the data lacks"),
    pytest.param("LLM_defaults.en", id="another case"),
    pytest.param(" llm_defaults.en", id="a leading space"),
    pytest.param("llm_defaults.en/", id="a slash and nothing after it"),
    pytest.param("llm_defaults.en/missing", id="a list the set lacks"),
    pytest.param("", id="no id at all"),
    pytest.param("runtime_s", id="the id of another kind"),
]


def listed_ids(output: str) -> list[str]:
    return [entry["id"] for entry in json.loads(output)["entries"]]


def one_template_only(families_json: FamiliesJson, pack: RatePack) -> Families:
    data = families_json()
    data["templates"].pop()
    return parse_families(data, "families.json", pack)


class TestList:
    def test_the_names_are_listed_with_what_each_list_holds(self, run_dramakit: Run) -> None:
        assert run_dramakit("data", "list", "names") == (EXIT_OK, NAMES_LISTING, "")

    def test_the_templates_are_listed_with_the_families_they_serve(self, run_dramakit: Run) -> None:
        assert run_dramakit("data", "list", "template") == (EXIT_OK, TEMPLATE_LISTING, "")

    @pytest.mark.parametrize("kind", sorted(KINDS))
    def test_the_json_names_the_kind_and_gives_each_entry_its_values_without_sources(
        self, run_dramakit: Run, kind: str
    ) -> None:
        status, out, err = run_dramakit("data", "list", kind, "--json")

        listing = json.loads(out)
        assert (status, err, listing["kind"]) == (EXIT_OK, "", kind)
        assert {tuple(entry) for entry in listing["entries"]} == {("id", "what", "values")}

    def test_the_json_of_the_names_gives_the_names_of_every_list(self, run_dramakit: Run) -> None:
        _, out, _ = run_dramakit("data", "list", "names", "--json")

        expected = {
            "kind": "names",
            "entries": [
                {
                    "id": "llm_defaults.en",
                    "what": "Names that models choose again and again.",
                    "values": {
                        "story_prompts": {
                            "given": ["Elias", "Mara"],
                            "family": ["Voss"],
                            "full": ["Elara Voss"],
                        },
                        "app_runs": {"given": ["Lyra"]},
                    },
                },
                {
                    "id": "llm_defaults.en/story_prompts",
                    "what": "Names found in many stories.",
                    "values": {
                        "given": ["Elias", "Mara"],
                        "family": ["Voss"],
                        "full": ["Elara Voss"],
                    },
                },
                {
                    "id": "llm_defaults.en/app_runs",
                    "what": "Names that an app kept returning.",
                    "values": {"given": ["Lyra"]},
                },
            ],
        }
        assert out == json.dumps(expected, indent=2) + "\n"

    def test_the_family_listing_gives_every_row_of_the_file_for_the_rules_to_name(
        self, run_dramakit: Run, small_families: Families
    ) -> None:
        _, out, _ = run_dramakit("data", "list", "family", "--json")

        assert listed_ids(out) == [row for row, _ in small_families.rows()]

    def test_the_profile_listing_gives_each_profile_before_its_rows(
        self, run_dramakit: Run, small_profiles: Profiles
    ) -> None:
        _, out, _ = run_dramakit("data", "list", "profile", "--json")

        assert listed_ids(out)[:2] == ["gen-a@1", "gen-a/clip_window"]
        assert {row for row, _ in small_profiles.rows()} <= set(listed_ids(out))

    def test_a_kind_without_entries_is_an_empty_listing_and_not_an_error(
        self, run_dramakit: Run, make_sources: MakeSources
    ) -> None:
        sources = make_sources(profiles=lambda pack: Profiles((), ()))

        text = run_dramakit("data", "list", "profile", sources=sources)
        as_json = run_dramakit("data", "list", "profile", "--json", sources=sources)

        assert text == (EXIT_OK, "0 entries\n", "")
        assert json.loads(as_json[1]) == {"kind": "profile", "entries": []}

    def test_one_entry_is_counted_in_the_singular(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        families_json: FamiliesJson,
        small_pack: RatePack,
    ) -> None:
        families = one_template_only(families_json, small_pack)

        _, out, _ = run_dramakit(
            "data", "list", "template", sources=make_sources(families=lambda pack: families)
        )

        assert out.endswith("\n1 entry\n")

    def test_a_kind_outside_the_known_ones_is_a_usage_error(
        self, run_dramakit: Run, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_dramakit("data", "list", "rates")

        assert stop.value.code == EXIT_USAGE
        assert "invalid choice: 'rates'" in capsys.readouterr().err

    def test_a_listing_without_a_kind_is_a_usage_error(
        self, run_dramakit: Run, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_dramakit("data", "list")

        assert stop.value.code == EXIT_USAGE
        assert "the following arguments are required: kind" in capsys.readouterr().err

    def test_a_file_that_does_not_load_is_a_refusal(
        self, run_dramakit: Run, make_sources: MakeSources
    ) -> None:
        sources = make_sources(names=failing("the names file is broken: lists[0] has no id"))

        status, out, err = run_dramakit("data", "list", "names", sources=sources)

        assert (status, out) == (EXIT_USAGE, "")
        assert err == "dramakit: the names file is broken: lists[0] has no id\n"


class TestShow:
    @pytest.mark.parametrize(("argv", "text"), SHOWN)
    def test_an_entry_shows_its_values_and_every_source_behind_them(
        self, run_dramakit: Run, argv: tuple[str, str], text: str
    ) -> None:
        assert run_dramakit("data", "show", *argv) == (EXIT_OK, text, "")

    def test_the_json_of_a_row_gives_its_values_and_its_sources_with_their_age(
        self, run_dramakit: Run
    ) -> None:
        _, out, _ = run_dramakit("data", "show", "names", "llm_defaults.en/app_runs", "--json")

        expected = {
            "kind": "names",
            "id": "llm_defaults.en/app_runs",
            "what": "Names that an app kept returning.",
            "values": {"given": ["Lyra"]},
            "evidence": [
                {
                    "kind": "community",
                    "source": "https://example.org/names",
                    "population": "one essay",
                    "n": None,
                    "verified_on": "2026-10-19",
                    "freshness": "fresh",
                }
            ],
        }
        assert out == json.dumps(expected, indent=2) + "\n"

    def test_the_json_of_a_group_names_its_rows_and_has_no_sources(self, run_dramakit: Run) -> None:
        _, out, _ = run_dramakit("data", "show", "profile", "voice-a", "--json")

        shown = json.loads(out)
        assert list(shown) == ["kind", "id", "what", "values", "rows"]
        assert shown["rows"] == [
            "voice-a/ssml_breaks",
            "voice-a/tags_per_segment",
            "voice-a/endpoint",
            "voice-a/default_voice",
            "voice-a/takes_speed",
            "voice-a/speech_request",
        ]

    def test_the_json_of_a_template_is_the_same_under_either_name(self, run_dramakit: Run) -> None:
        by_name = run_dramakit("data", "show", "template", "recap", "--json")
        by_ref = run_dramakit("data", "show", "template", "recap@2", "--json")

        assert by_name == by_ref

    @pytest.mark.parametrize(
        ("days_later", "word"), [(0, "fresh"), (90, "fresh"), (91, "stale"), (-1, "future")]
    )
    def test_the_age_of_a_check_is_judged_on_the_day_of_the_run(
        self, run_dramakit: Run, today: date, days_later: int, word: str
    ) -> None:
        later = today + timedelta(days_later)

        _, out, _ = run_dramakit("data", "show", "family", "hook_deadline", today=later)

        assert f"checked 2026-10-19 ({word})" in out

    def test_a_check_never_made_is_untested_in_the_text_and_in_the_json(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        families_json: FamiliesJson,
    ) -> None:
        data = families_json()
        data["parameters"]["runtime_s"]["evidence"][0]["verified_on"] = None
        sources = make_sources(families=lambda pack: parse_families(data, "families.json", pack))

        _, text, _ = run_dramakit("data", "show", "family", "runtime_s", sources=sources)
        _, as_json, _ = run_dramakit(
            "data", "show", "family", "runtime_s", "--json", sources=sources
        )

        assert "1. definition, not checked (UNTESTED)" in text
        assert json.loads(as_json)["evidence"][0]["freshness"] == "UNTESTED"

    @pytest.mark.parametrize("entry_id", NOT_FOUND)
    def test_an_id_that_names_nothing_is_refused_with_the_ids_there_are(
        self, run_dramakit: Run, entry_id: str
    ) -> None:
        status, out, err = run_dramakit("data", "show", "names", entry_id)

        assert (status, out) == (EXIT_USAGE, "")
        assert err == (
            f"dramakit: there is no names entry {entry_id!r}; the ids are llm_defaults.en, "
            "llm_defaults.en/story_prompts, llm_defaults.en/app_runs\n"
        )

    def test_a_long_list_of_ids_is_cut_and_the_listing_is_named(self, run_dramakit: Run) -> None:
        status, _, err = run_dramakit("data", "show", "family", "runtime")

        assert status == EXIT_USAGE
        assert err.endswith(
            "template.one-act.1 and 3 more (`dramakit data list family` prints them all)\n"
        )

    def test_a_revision_the_data_lacks_is_refused(self, run_dramakit: Run) -> None:
        status, _, err = run_dramakit("data", "show", "profile", "gen-a@2")

        assert (status, err.startswith("dramakit: there is no profile entry 'gen-a@2'")) == (
            EXIT_USAGE,
            True,
        )

    def test_a_bare_name_of_two_revisions_is_refused_with_both(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        families_json: FamiliesJson,
        small_pack: RatePack,
    ) -> None:
        families = with_two_recaps(families_json, small_pack)
        sources = make_sources(families=lambda pack: families)

        status, out, err = run_dramakit("data", "show", "template", "recap", sources=sources)

        assert (status, out) == (EXIT_USAGE, "")
        assert err == (
            "dramakit: 'recap' fits several template entries, recap@2, recap@1; name one of them\n"
        )

    def test_a_file_that_does_not_load_is_a_refusal(
        self, run_dramakit: Run, make_sources: MakeSources
    ) -> None:
        sources = make_sources(profiles=failing("the profiles folder cannot be read"))

        status, out, err = run_dramakit("data", "show", "profile", "gen-a", sources=sources)

        assert (status, out, err) == (
            EXIT_USAGE,
            "",
            "dramakit: the profiles folder cannot be read\n",
        )

    def test_a_show_without_an_id_is_a_usage_error(
        self, run_dramakit: Run, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_dramakit("data", "show", "names")

        assert stop.value.code == EXIT_USAGE
        assert "the following arguments are required: id" in capsys.readouterr().err


class TestShippedData:
    def test_every_row_a_rule_rests_on_can_be_shown_under_the_name_the_rule_gives_it(
        self, run_dramakit: Run, shipped_registry: RuleRegistry
    ) -> None:
        assert unshowable_references(run_dramakit, shipped_registry, shipped_sources()) == []

    def test_the_rules_rest_on_at_least_one_row_of_each_kind_of_data(
        self, shipped_registry: RuleRegistry
    ) -> None:
        kinds = {kind for kind, _ in data_references(shipped_registry)}

        assert kinds == {"family", "profile", "names"}

    def test_every_entry_a_listing_gives_can_be_shown_under_its_id(self, run_dramakit: Run) -> None:
        assert unshowable_entries(run_dramakit, sorted(KINDS), shipped_sources()) == []
