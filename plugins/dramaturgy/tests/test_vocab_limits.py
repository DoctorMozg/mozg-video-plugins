"""SHT-014 and SHT-021: speech and crowds against what the generator profile allows."""

from __future__ import annotations

import pytest
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.subject import Unavailable
from frame_docs import ON_FRAME
from issue_docs import paths, skipped
from vocab_docs import MakeSubject, found

AUDIO = "vocab.audio_support"
CROWD = "vocab.characters_in_frame"
SPEECH = "speech_lipsync"
GENERATOR = "brief.generator_profile"
NO_GENERATED_SHOT = "no shot of the package is generated"


@pytest.fixture
def mute(shipped_catalog: Catalog) -> Catalog:
    """The shipped data with a generator that produces no speech audio."""
    return with_generator(shipped_catalog, speech_audio=False)


@pytest.fixture
def pairs_only(shipped_catalog: Catalog) -> Catalog:
    """The shipped data with a generator that keeps two characters in frame at most."""
    return with_generator(shipped_catalog, characters_in_frame_max=2)


def group_of(count: int) -> list[str]:
    return [f"c{number}" for number in range(count)]


class TestAudioSupport:
    def test_an_example_that_plans_no_speech_shot_holds_with_any_generator(
        self, make_subject: MakeSubject, mute: Catalog
    ) -> None:
        assert found(AUDIO, make_subject(catalog=mute)) == []

    def test_a_speech_shot_holds_when_the_generator_produces_speech_audio(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(AUDIO, make_subject({"shots[1].audio_content": SPEECH})) == []

    def test_a_speech_shot_is_flagged_when_the_generator_produces_none(
        self, make_subject: MakeSubject, mute: Catalog
    ) -> None:
        subject = make_subject({"shots[1].audio_content": SPEECH}, catalog=mute)

        [issue] = found(AUDIO, subject)

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].audio_content",
            "Shot 's02' plans lip-synced speech, and the generator profile seedance-2.5@1 "
            "produces no speech audio.",
            "shots[1].audio_content is speech_lipsync, and seedance-2.5@1 has speech_audio false",
            FixKind.CREATIVE,
            "Give the speech to a voice-over and set audio_content to ambience or none, "
            "or name a generator profile that produces speech audio.",
        )

    @pytest.mark.parametrize("content", ["none", "ambience"])
    def test_a_shot_with_no_speech_in_it_is_left_alone_whatever_the_generator(
        self, make_subject: MakeSubject, mute: Catalog, content: str
    ) -> None:
        subject = make_subject({"shots[1].audio_content": content}, catalog=mute)

        assert found(AUDIO, subject) == []

    def test_every_speech_shot_is_flagged_in_list_order(
        self, make_subject: MakeSubject, mute: Catalog
    ) -> None:
        subject = make_subject(
            {"shots[3].audio_content": SPEECH, "shots[0].audio_content": SPEECH}, catalog=mute
        )

        assert paths(found(AUDIO, subject)) == [
            "shots[0].audio_content",
            "shots[3].audio_content",
        ]

    @pytest.mark.parametrize("position", [0, 2, 3], ids=["footage", "still", "title"])
    def test_speech_in_a_shot_the_generator_does_not_make_is_not_held_to_the_generator(
        self, make_subject: MakeSubject, mute: Catalog, position: int
    ) -> None:
        subject = make_subject(
            {GENERATOR: "seedance-2.5@1", f"shots[{position}].audio_content": SPEECH},
            base="kitchen",
            catalog=mute,
        )

        assert skipped(lambda: found(AUDIO, subject)) == NO_GENERATED_SHOT

    def test_speech_in_a_shot_beside_a_generated_one_is_still_left_to_the_other_checks(
        self, make_subject: MakeSubject, mute: Catalog
    ) -> None:
        subject = make_subject(
            {"shots[0].origin": "footage", "shots[0].audio_content": SPEECH}, catalog=mute
        )

        assert found(AUDIO, subject) == []

    def test_a_brief_that_names_no_generator_leaves_the_check_unable_to_run(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            found(AUDIO, make_subject({GENERATOR: None}))


H3 = {"brief.generator_profile": "h3-max@1"}


class TestAudioSupportOfH3Max:
    def test_a_lip_sync_shot_is_flagged_and_the_profile_that_does_it_is_named(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**H3, "shots[1].audio_content": SPEECH})

        [issue] = found(AUDIO, subject)

        assert issue.path == "shots[1].audio_content"
        assert "the generator profile h3-max@1 produces no speech audio" in issue.message
        assert (issue.suggested_fix or "").endswith(
            "or name a generator profile that produces speech audio (seedance-2.5@1)."
        )

    def test_a_shot_with_no_reference_sends_its_voice_as_target_audio_and_holds(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**H3, "assets": [], "shots[1].audio_content": SPEECH})

        assert found(AUDIO, subject) == []

    def test_a_shot_that_opens_on_a_frame_sends_its_voice_as_target_audio_and_holds(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**H3, **ON_FRAME, "shots[1].audio_content": SPEECH})

        assert found(AUDIO, subject) == []

    def test_a_shot_with_plates_goes_to_the_endpoint_that_takes_no_target_audio(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**H3, "shots[1].audio_content": SPEECH})

        [issue] = found(AUDIO, subject)

        assert (issue.message, issue.quote, issue.fix_kind) == (
            "Shot 's02' plans lip-synced speech, and the generator profile h3-max@1 produces no "
            "speech audio and takes a voice only as target audio, which the reference to video "
            "request of the shot has no field for.",
            "shots[1].audio_content is speech_lipsync, and h3-max@1 has speech_audio false, and "
            "it names a target audio field for text to video and image to video only",
            FixKind.CREATIVE,
        )
        assert (issue.suggested_fix or "").startswith(
            "Send the shot no plates and no continuation, or open it on a first frame, so that "
            "its request takes the voice as target audio, or name a generator profile"
        )

    def test_a_generator_that_takes_no_target_audio_is_flagged_even_on_a_first_frame(
        self, make_subject: MakeSubject, mute: Catalog
    ) -> None:
        subject = make_subject({**ON_FRAME, "shots[1].audio_content": SPEECH}, catalog=mute)

        [issue] = found(AUDIO, subject)

        assert issue.message.endswith("seedance-2.5@1 produces no speech audio.")

    def test_a_shot_with_a_voice_over_or_ambience_is_left_alone(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**H3, "shots[1].audio_content": "ambience"})

        assert found(AUDIO, subject) == []

    def test_the_fix_names_no_profile_when_none_ships_that_speaks(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        silent = with_generator(shipped_catalog, "seedance-2.5", speech_audio=False)
        subject = make_subject({**H3, "shots[1].audio_content": SPEECH}, catalog=silent)

        [issue] = found(AUDIO, subject)

        assert (issue.suggested_fix or "").endswith(
            "or name a generator profile that produces speech audio."
        )


class TestCharactersInFrame:
    def test_an_example_keeps_every_shot_within_the_limit(self, make_subject: MakeSubject) -> None:
        assert found(CROWD, make_subject()) == []

    @pytest.mark.parametrize("count", [0, 1, 2])
    def test_a_shot_with_as_many_characters_as_the_limit_or_fewer_holds(
        self, make_subject: MakeSubject, pairs_only: Catalog, count: int
    ) -> None:
        subject = make_subject({"shots[2].characters": group_of(count)}, catalog=pairs_only)

        assert found(CROWD, subject) == []

    def test_a_shot_with_one_character_more_than_the_limit_is_flagged_at_its_list(
        self, make_subject: MakeSubject, pairs_only: Catalog
    ) -> None:
        subject = make_subject({"shots[2].characters": group_of(3)}, catalog=pairs_only)

        [issue] = found(CROWD, subject)

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[2].characters",
            "Shot 's03' places 3 characters, and the generator profile seedance-2.5@1 "
            "keeps at most 2 in frame.",
            "shots[2].characters lists 3 characters, and seedance-2.5@1 has "
            "characters_in_frame_max 2",
            FixKind.CREATIVE,
            "Show at most 2 characters in the shot, or split the group over two shots.",
        )

    def test_an_id_listed_twice_is_one_character(
        self, make_subject: MakeSubject, pairs_only: Catalog
    ) -> None:
        subject = make_subject({"shots[2].characters": ["a", "a", "b"]}, catalog=pairs_only)

        assert found(CROWD, subject) == []

    def test_every_crowded_shot_is_flagged_in_list_order(
        self, make_subject: MakeSubject, pairs_only: Catalog
    ) -> None:
        subject = make_subject(
            {"shots[3].characters": group_of(5), "shots[1].characters": group_of(3)},
            catalog=pairs_only,
        )

        assert paths(found(CROWD, subject)) == ["shots[1].characters", "shots[3].characters"]

    def test_a_crowd_in_footage_is_not_the_generators_to_keep_apart(
        self, make_subject: MakeSubject, pairs_only: Catalog
    ) -> None:
        subject = make_subject(
            {GENERATOR: "seedance-2.5@1", "shots[0].characters": group_of(6)},
            base="kitchen",
            catalog=pairs_only,
        )

        assert skipped(lambda: found(CROWD, subject)) == NO_GENERATED_SHOT

    def test_a_crowd_in_footage_beside_a_generated_shot_is_left_out_of_the_count(
        self, make_subject: MakeSubject, pairs_only: Catalog
    ) -> None:
        edits = {"shots[0].origin": "footage", "shots[0].characters": group_of(6)}

        assert found(CROWD, make_subject(edits, catalog=pairs_only)) == []

    def test_a_brief_that_names_no_generator_leaves_the_check_unable_to_run(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            found(CROWD, make_subject({GENERATOR: None}))
