"""PKG-007: what the brief must name, and what it names that the plugin does not ship."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from document_edits import Json
from dramakit.catalog import Catalog
from dramakit.families import Families, FamilyParams, Template
from dramakit.findings import FixKind
from dramakit.profiles import GeneratorProfile, Profiles
from dramakit.subject import Subject, Unavailable
from stage_docs import cut, subject_at
from vocab_docs import MakeSubject, found, places

PROFILES_EXIST = "vocab.profiles_exist"
TEMPLATE = "brief.structure_template"
GENERATOR = "brief.generator_profile"
VOICE = "brief.voice_profile"
NOT_REVISIONED = "a name, @ and a revision number"


def narration_of(*modes: str) -> Callable[[list[Json]], list[Json]]:
    """An edit that gives the narration one line of the example for each delivery mode."""
    return lambda old: [
        {**old[0], "id": f"n{place}", "delivery_mode": mode} for place, mode in enumerate(modes, 1)
    ]


@pytest.fixture
def pinned_catalog(shipped_catalog: Catalog, make_catalog: Callable[..., Catalog]) -> Catalog:
    """The shipped data with one generator and one voice, so the lists in messages stay fixed."""
    shipped = shipped_catalog.profiles
    return make_catalog(
        profiles=Profiles(
            generators=(shipped.generator("seedance-2.5", 1),),
            voices=(shipped.voice("eleven_v3", 1),),
        )
    )


@pytest.fixture
def two_families_catalog(
    make_catalog: Callable[..., Catalog],
    make_families: Callable[..., Families],
    make_params: Callable[..., FamilyParams],
    make_template: Callable[..., Template],
) -> Catalog:
    """The family social, served by one-act, and the family other, served by recap alone."""
    one_act = make_template(id="one-act", families=("social",))
    recap = make_template(
        id="recap",
        families=("other",),
        stages=("teardown", "work", "result"),
        hook_stage="teardown",
        catalyst=None,
        exposition=None,
    )
    families = make_families(
        names=("social", "other"),
        params={"social": make_params(family="social"), "other": make_params(family="other")},
        templates=(one_act, recap),
    )
    return make_catalog(families=families)


class TestTheExamples:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_an_example_names_a_template_and_profiles_the_plugin_ships(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert found(PROFILES_EXIST, make_subject(base=base)) == []


class TestTheStructureTemplate:
    def test_a_brief_that_names_no_template_needs_none(self, make_subject: MakeSubject) -> None:
        assert found(PROFILES_EXIST, make_subject({TEMPLATE: None})) == []

    @pytest.mark.parametrize(
        ("named", "reason"),
        [
            ("nope@1", "the structure template nope@1 is not one the plugin ships"),
            ("one-act@9", "the structure template one-act@9 is not one the plugin ships"),
            ("one-act", "the structure template 'one-act' is not written as " + NOT_REVISIONED),
            ("one-act@", "the structure template 'one-act@' is not written as " + NOT_REVISIONED),
            (
                "one-act@1.5",
                "the structure template 'one-act@1.5' is not written as " + NOT_REVISIONED,
            ),
        ],
    )
    def test_a_template_that_is_not_shipped_at_that_revision_is_flagged_with_its_reason(
        self, make_subject: MakeSubject, named: str, reason: str
    ) -> None:
        [issue] = found(PROFILES_EXIST, make_subject({TEMPLATE: named}))

        assert (issue.path, issue.message, issue.quote) == (
            TEMPLATE,
            f"{reason[:1].upper()}{reason[1:]}.",
            f"{TEMPLATE} is {named!r}, and {reason}",
        )

    def test_the_fix_lists_only_the_templates_that_serve_the_family_of_the_brief(
        self, make_subject: MakeSubject, two_families_catalog: Catalog
    ) -> None:
        subject = make_subject({TEMPLATE: "nope@1"}, catalog=two_families_catalog)

        [issue] = found(PROFILES_EXIST, subject)

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            f"Set {TEMPLATE} to one the plugin ships: one-act@1.",
        )


class TestTheGeneratorProfile:
    @pytest.mark.parametrize("mode", ["generated", "mixed"])
    def test_a_generated_or_mixed_brief_that_names_none_is_flagged(
        self, make_subject: MakeSubject, mode: str
    ) -> None:
        subject = make_subject({GENERATOR: None, "brief.mode": mode})

        [issue] = found(PROFILES_EXIST, subject)

        assert (issue.path, issue.message, issue.quote) == (
            GENERATOR,
            "The brief names no generator profile, and a generated or mixed brief must name one.",
            f"{GENERATOR} is not set, and brief.mode is {mode}",
        )

    def test_a_footage_brief_may_name_no_generator(self, make_subject: MakeSubject) -> None:
        assert found(PROFILES_EXIST, make_subject({GENERATOR: None}, base="kitchen")) == []

    def test_a_footage_brief_that_names_a_generator_names_one_that_exists(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({GENERATOR: "ghost@1"}, base="kitchen")

        assert places(found(PROFILES_EXIST, subject)) == [GENERATOR]

    @pytest.mark.parametrize(
        ("named", "reason"),
        [
            (
                "ghost@1",
                "there is no generator profile 'ghost'; the generator profiles are "
                "['seedance-2.5@1']",
            ),
            ("seedance-2.5@7", "the generator profile seedance-2.5 is at revision 1, not 7"),
            (
                "seedance-2.5",
                "the generator profile 'seedance-2.5' is not written as " + NOT_REVISIONED,
            ),
            (
                "eleven_v3@1",
                "there is no generator profile 'eleven_v3'; the generator profiles are "
                "['seedance-2.5@1']",
            ),
        ],
    )
    def test_a_generator_that_is_not_shipped_at_that_revision_is_flagged_with_its_reason(
        self, make_subject: MakeSubject, pinned_catalog: Catalog, named: str, reason: str
    ) -> None:
        [issue] = found(PROFILES_EXIST, make_subject({GENERATOR: named}, catalog=pinned_catalog))

        assert (issue.path, issue.message, issue.quote) == (
            GENERATOR,
            f"{reason[:1].upper()}{reason[1:]}.",
            f"{GENERATOR} is {named!r}, and {reason}",
        )

    def test_the_fix_says_so_when_the_plugin_ships_no_generator_profile(
        self,
        make_subject: MakeSubject,
        make_catalog: Callable[..., Catalog],
        shipped_catalog: Catalog,
    ) -> None:
        bare = make_catalog(
            profiles=Profiles(generators=(), voices=shipped_catalog.profiles.voices)
        )

        [issue] = found(PROFILES_EXIST, make_subject({GENERATOR: None}, catalog=bare))

        assert issue.suggested_fix == f"Set {GENERATOR} to one the plugin ships: none."

    def test_the_fix_lists_every_generator_profile_the_plugin_ships_with_commas(
        self,
        make_subject: MakeSubject,
        shipped_catalog: Catalog,
        make_catalog: Callable[..., Catalog],
        make_generator: Callable[..., GeneratorProfile],
    ) -> None:
        profiles = Profiles(
            generators=(make_generator(), make_generator(name="gen-b")),
            voices=shipped_catalog.profiles.voices,
        )

        [issue] = found(
            PROFILES_EXIST, make_subject({GENERATOR: None}, catalog=make_catalog(profiles=profiles))
        )

        assert issue.suggested_fix == f"Set {GENERATOR} to one the plugin ships: gen-a@1, gen-b@1."

    def test_the_fix_lists_the_generator_profiles_the_plugin_ships(
        self, make_subject: MakeSubject, pinned_catalog: Catalog
    ) -> None:
        [issue] = found(PROFILES_EXIST, make_subject({GENERATOR: None}, catalog=pinned_catalog))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            f"Set {GENERATOR} to one the plugin ships: seedance-2.5@1.",
        )


class TestTheVoiceProfile:
    def test_a_package_with_voiced_lines_that_names_no_voice_is_flagged(
        self, make_subject: MakeSubject, pinned_catalog: Catalog
    ) -> None:
        [issue] = found(PROFILES_EXIST, make_subject({VOICE: None}, catalog=pinned_catalog))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            VOICE,
            "The brief names no voice profile, and a package with voiced lines must name one.",
            f"{VOICE} is not set, and narration[] holds 1 voice-over line",
            FixKind.CREATIVE,
            f"Set {VOICE} to one the plugin ships: eleven_v3@1.",
        )

    @pytest.mark.parametrize(
        ("modes", "holds"),
        [
            (("voice_over",) * 3, "3 voice-over lines"),
            (("lip_sync",), "1 lip-sync line"),
            (("lip_sync", "lip_sync"), "2 lip-sync lines"),
            (("voice_over", "lip_sync", "voice_over"), "2 voice-over lines and 1 lip-sync line"),
        ],
        ids=["voice-over", "one lip-sync line", "lip-sync lines", "both kinds"],
    )
    def test_the_voiced_lines_are_counted_by_kind_in_the_condition(
        self, make_subject: MakeSubject, modes: tuple[str, ...], holds: str
    ) -> None:
        subject = make_subject({VOICE: None, "narration": narration_of(*modes)})

        [issue] = found(PROFILES_EXIST, subject)

        assert (issue.path, issue.quote) == (
            VOICE,
            f"{VOICE} is not set, and narration[] holds {holds}",
        )

    def test_a_package_with_no_narration_needs_no_voice_profile(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(PROFILES_EXIST, make_subject({VOICE: None, "narration": []})) == []

    def test_a_voice_that_is_named_is_held_to_exist_though_nobody_speaks(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({VOICE: "ghost@1", "narration": []})

        assert places(found(PROFILES_EXIST, subject)) == [VOICE]

    @pytest.mark.parametrize(
        ("named", "reason"),
        [
            (
                "ghost@1",
                "there is no voice profile 'ghost'; the voice profiles are ['eleven_v3@1']",
            ),
            ("eleven_v3@4", "the voice profile eleven_v3 is at revision 1, not 4"),
            (
                "seedance-2.5@1",
                "there is no voice profile 'seedance-2.5'; the voice profiles are ['eleven_v3@1']",
            ),
        ],
    )
    def test_a_voice_that_is_not_shipped_at_that_revision_is_flagged_with_its_reason(
        self, make_subject: MakeSubject, pinned_catalog: Catalog, named: str, reason: str
    ) -> None:
        [issue] = found(PROFILES_EXIST, make_subject({VOICE: named}, catalog=pinned_catalog))

        assert (issue.path, issue.message) == (VOICE, f"{reason[:1].upper()}{reason[1:]}.")


class TestBeforeTheNarrationIsWritten:
    @pytest.fixture
    def at_brief(self, make_document: Callable[..., Json], shipped_catalog: Catalog) -> MakeSubject:
        """The subject of a run at the brief stage, with edits as the example takes them."""

        def make(edits: dict[str, object] | None = None) -> Subject:
            return subject_at(cut(make_document(edits), "brief"), "brief", shipped_catalog)

        return make

    def test_a_brief_that_names_a_voice_is_judged_without_the_narration(
        self, at_brief: MakeSubject
    ) -> None:
        assert found(PROFILES_EXIST, at_brief()) == []

    @pytest.mark.parametrize("field", [TEMPLATE, GENERATOR, VOICE])
    def test_a_name_that_is_not_shipped_is_flagged_at_once(
        self, at_brief: MakeSubject, field: str
    ) -> None:
        assert places(found(PROFILES_EXIST, at_brief({field: "ghost@1"}))) == [field]

    def test_a_brief_that_names_no_voice_cannot_be_judged_until_the_narration_is_written(
        self, at_brief: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="narration is not written yet: the stage audio"):
            found(PROFILES_EXIST, at_brief({VOICE: None}))


class TestSeveralFaults:
    def test_the_faults_come_in_the_order_template_generator_voice(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({TEMPLATE: "x@1", GENERATOR: None, VOICE: "y@1"})

        assert places(found(PROFILES_EXIST, subject)) == [TEMPLATE, GENERATOR, VOICE]

    def test_a_brief_that_names_nothing_is_flagged_only_for_what_the_package_needs(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({TEMPLATE: None, GENERATOR: None, VOICE: None})

        assert places(found(PROFILES_EXIST, subject)) == [GENERATOR, VOICE]
