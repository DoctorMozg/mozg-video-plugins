"""Reading a series bible: the contract, the references between its parts, and story order."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.package import StoryTime
from dramakit.package_terms import CameraSide, FactKind, Palette
from dramakit.place_view import PlaceAngle, PlaceSize, PlaceView
from dramakit.series_items import FrameSize
from dramakit.series_loader import SeriesBibleError, load_bible, read_bible
from dramakit.series_terms import (
    CastStatus,
    Continuity,
    EpisodeStatus,
    FactSource,
    GraphicKind,
    MusicRole,
    SeriesKind,
    SoundKind,
    VoiceOrigin,
)
from series_docs import EXAMPLES, MakeBible, WriteSeries, example_bible, typed
from series_docs import make_bible as make_bible  # the fixture
from series_docs import write_series as write_series  # the fixture


def refusal(document: Json) -> str:
    with pytest.raises(SeriesBibleError) as raised:
        typed(document)
    return str(raised.value)


class TestExamples:
    @pytest.mark.parametrize("name", EXAMPLES)
    def test_each_example_loads_from_a_file(self, name: str, write_series: WriteSeries) -> None:
        document = example_bible(name)
        bible = load_bible(write_series(document))
        assert bible.series_id == document["series_id"]
        assert len(bible.log) == len(document["log"])

    def test_the_fiction_example_reads_every_part(self) -> None:
        bible = typed(example_bible("fiction"))
        assert bible.kind is SeriesKind.FICTION
        assert bible.style.palette is Palette.COLOUR
        assert bible.format.loudness_target is not None
        assert bible.format.loudness_target.integrated_lufs == -14
        bo = bible.character("bo")
        assert bo is not None
        assert [mark.status for mark in bo.status] == [CastStatus.ACTIVE, CastStatus.EXITED]
        assert bo.status[1].from_story_time == StoryTime(day=2, order=3)
        assert bible.facts_by_id["bo-leaves"].kind is FactKind.EXITED
        assert bible.facts_by_id["bo-leaves"].source is FactSource.EPISODE
        assert [episode.status for episode in bible.episodes] == [
            EpisodeStatus.CLOSED,
            EpisodeStatus.CLOSED,
            EpisodeStatus.PLANNED,
        ]
        assert bible.library.plates[1].parent_plate == "noor-base-front"
        assert [slot.episode for slot in bible.window] == [3, 4, 5]

    def test_a_subject_keeps_its_package_shape(self) -> None:
        noor = typed(example_bible("fiction")).character("noor")
        assert noor is not None
        assert noor.character.height_cm == 178
        assert noor.character.identity_anchors is not None
        assert noor.character.identity_anchors.hair == "grey-streaked black hair in a low knot"

    def test_states_come_back_in_story_order_whatever_the_file_order(self) -> None:
        # The flashback example lists the later state first, as it was written.
        document = example_bible("flashback")
        assert [state["id"] for state in document["cast"][0]["states"]] == ["old", "young"]
        ida = typed(document).character("ida")
        assert ida is not None
        assert [state.id for state in ida.states] == ["young", "old"]

    def test_a_shared_entry_and_a_person_are_read(self) -> None:
        noor = typed(example_bible("shared-cast")).character("noor")
        athlete = typed(example_bible("footage")).character("athlete")
        assert noor is not None
        assert athlete is not None
        assert noor.shared is not None
        assert (noor.shared.series_id, noor.shared.id) == ("last-ferry", "noor")
        assert athlete.person is not None
        assert athlete.person.consent is not None
        assert athlete.person.sources[0].file == "../footage/day-001/clip-01.mp4"


class TestStoryTime:
    def test_moments_sort_by_day_then_by_order(self) -> None:
        moments = [StoryTime(day=2), StoryTime(day=1, order=3), StoryTime(day=1), StoryTime(day=-5)]
        assert sorted(moments) == [
            StoryTime(day=-5),
            StoryTime(day=1),
            StoryTime(day=1, order=3),
            StoryTime(day=2),
        ]

    def test_an_absent_order_counts_as_zero(self) -> None:
        assert StoryTime(day=4) == StoryTime(day=4, order=0) < StoryTime(day=4, order=1)


class TestStatesThatEndAndDrop:
    def test_a_state_reads_where_it_ends_and_what_it_drops(self) -> None:
        singer = typed(example_bible("music")).character("singer")
        assert singer is not None
        swim = next(state for state in singer.states if state.id == "swim")
        assert swim.until == StoryTime(day=121)
        assert swim.changes is not None
        assert swim.changes.drops == ("outfit",)
        assert swim.changes.marks == "a towel round her shoulders"

    def test_a_state_replaces_the_anchors_of_a_face_and_a_build(
        self, make_bible: MakeBible
    ) -> None:
        document = make_bible(
            {
                "cast[0].states[1].changes.base_expression": "grinning",
                "cast[0].states[1].changes.build": "stooped",
            }
        )
        changes = typed(document).cast[0].states[1].changes
        assert changes is not None
        assert (changes.base_expression, changes.build) == ("grinning", "stooped")

    @pytest.mark.parametrize("until", [{"day": 2, "order": 2}, {"day": 1}])
    def test_a_state_cannot_end_before_it_starts(
        self, make_bible: MakeBible, until: dict[str, int]
    ) -> None:
        message = refusal(make_bible({"cast[0].states[1].until": until}))
        assert "cast[0].states[1].until is not after its from_story_time" in message

    def test_a_state_drops_only_an_anchor_it_may_change(self, make_bible: MakeBible) -> None:
        message = refusal(make_bible({"cast[0].states[1].changes.drops": ["sex"]}))
        assert "cast[0].states[1].changes.drops[0]" in message

    def test_a_prop_carries_states_like_a_character(self, make_bible: MakeBible) -> None:
        document = make_bible(
            {
                "props[0].states": [
                    {"id": "base", "from_story_time": {"day": 1}},
                    {"id": "wet", "from_story_time": {"day": 2}, "parent": "base"},
                ]
            }
        )
        assert [state.id for state in typed(document).props[0].states] == ["base", "wet"]


class TestPendingPlates:
    def test_a_plate_waits_for_the_state_an_open_episode_starts(
        self, make_bible: MakeBible
    ) -> None:
        document = make_bible(
            {
                "library.plates[1].state": "soaked",
                "library.plates[1].pending_episode": 3,
                "episodes[2].status": "open",
                "episodes[2].story_time": {"start": {"day": 3}, "end": {"day": 3}},
                "episodes[2].folder": "../episodes/e03-the-letter",
            }
        )

        assert typed(document).library.plates[1].pending_episode == 3

    def test_a_plate_cannot_wait_for_an_episode_that_is_closed_or_planned(
        self, make_bible: MakeBible
    ) -> None:
        document = make_bible(
            {"library.plates[1].state": "soaked", "library.plates[1].pending_episode": 3}
        )

        assert "library.plates[0]" not in refusal(document)
        assert "library.plates[1].pending_episode names episode 3, which is not open" in refusal(
            document
        )


class TestVersions:
    @pytest.mark.parametrize("version", ["0.1.0", "0.2.0", "0.3.0", "0.5.0", "0.6.0"])
    @pytest.mark.parametrize("name", EXAMPLES)
    def test_a_bible_of_an_earlier_version_reads_as_it_stands(
        self, name: str, version: str
    ) -> None:
        document = example_bible(name)
        document["contract_version"] = version
        assert typed(document).series_id == document["series_id"]

    @pytest.mark.parametrize("version", ["0.8.0", "1.0.0", "0.0.1"])
    def test_a_version_the_reader_does_not_know_is_refused(
        self, make_bible: MakeBible, version: str
    ) -> None:
        message = refusal(make_bible({"contract_version": version}))
        assert "contract_version" in message
        assert "0.7.0" in message


class TestContinuityAndPlaceViews:
    def test_a_bible_that_says_nothing_is_serial(self, make_bible: MakeBible) -> None:
        document = make_bible()
        del document["format"]["continuity"]

        assert typed(document).format.continuity is Continuity.SERIAL

    def test_a_standalone_series_is_read_as_one(self, make_bible: MakeBible) -> None:
        bible = typed(make_bible({"format.continuity": "standalone"}))

        assert bible.format.continuity is Continuity.STANDALONE

    def test_another_word_for_continuity_is_refused_with_its_place(
        self, make_bible: MakeBible
    ) -> None:
        message = refusal(make_bible({"format.continuity": "episodic"}))

        assert "format.continuity 'episodic' is not one of" in message

    def test_a_bible_that_says_nothing_asks_for_no_next_card(self, make_bible: MakeBible) -> None:
        assert typed(make_bible()).format.next_card is False

    def test_a_series_that_sets_next_card_is_read_as_asking_for_one(
        self, make_bible: MakeBible
    ) -> None:
        assert typed(make_bible({"format.next_card": True})).format.next_card is True

    def test_a_next_card_that_is_no_flag_is_refused_with_its_place(
        self, make_bible: MakeBible
    ) -> None:
        assert "format.next_card" in refusal(make_bible({"format.next_card": "yes"}))

    def test_a_rule_keeps_the_exception_the_owner_recorded(self, make_bible: MakeBible) -> None:
        bible = typed(make_bible({"rules[0].exception": "Drawn from words, no real image."}))

        assert [rule.exception for rule in bible.rules] == [
            "Drawn from words, no real image.",
            None,
        ]

    def test_a_stored_answer_of_the_wrong_kind_is_refused_with_its_place(
        self, make_bible: MakeBible
    ) -> None:
        message = refusal(make_bible({"format.inserts": "lots"}))

        assert "format.inserts" in message

    def test_a_plate_of_a_place_holds_the_view_it_shows(self) -> None:
        plate = next(
            each
            for each in typed(example_bible("fiction")).library.plates
            if each.id == "deck-base-wide"
        )

        assert plate.place_view == PlaceView(
            side=CameraSide.A,
            size=PlaceSize.WIDE,
            angle=PlaceAngle.EYE,
            faces="the wheelhouse door",
        )

    def test_a_plate_without_a_view_has_none(self) -> None:
        plates = typed(example_bible("fiction")).library.plates

        assert next(each for each in plates if each.id == "noor-base-front").place_view is None

    def test_a_view_that_lacks_its_target_is_refused_with_its_place(
        self, make_bible: MakeBible
    ) -> None:
        document = make_bible()
        plate = next(p for p in document["library"]["plates"] if p["id"] == "deck-base-wide")
        del plate["place_view"]["faces"]

        assert "faces" in refusal(document)


LAPSING = (
    "names the voice model minimax, whose custom voice ids are said to lapse after 7 days "
    "(untested), so it cannot be the voice of a series; keep the voice as an embedding file"
)
REFUSED = [
    pytest.param(
        {"cast[0].voice.profile": "minimax-speech@1"},
        f"cast[0].voice.profile {LAPSING}",
        id="a minimax voice as the voice of a character",
    ),
    pytest.param(
        {"library.voices[0].profile": "minimax"},
        f"library.voices[0].profile {LAPSING}",
        id="a minimax voice in the library",
    ),
    pytest.param(
        {"places[0].id": "noor"},
        "places[0].id repeats the id 'noor' of cast[0]",
        id="a place takes a character's id",
    ),
    pytest.param(
        {"facts[1].id": "vera-holds-letter"},
        "facts[1].id repeats the id 'vera-holds-letter' of facts[0]",
        id="a repeated fact id",
    ),
    pytest.param(
        {"library.plates[1].parent_plate": "noor-side"},
        "library.plates[1].parent_plate names no plate: 'noor-side'",
        id="a missing parent plate",
    ),
    pytest.param(
        {"library.plates[1].parent_plate": "bo-base-front"},
        "library.plates[1].parent_plate names 'bo-base-front', a plate of bo, not of noor",
        id="a parent plate of another subject",
    ),
    pytest.param(
        {"facts[0].superseded_by": "vera-gives-letter"},
        "facts[0].superseded_by names no fact: 'vera-gives-letter'",
        id="a fact superseded by an unknown id",
    ),
    pytest.param(
        {"library.plates[0].subject": "nobody"},
        "library.plates[0].subject names no character, place or prop: 'nobody'",
        id="a plate of an unknown subject",
    ),
    pytest.param(
        {"library.plates[0].state": "drowned"},
        "library.plates[0].state names no state of noor: 'drowned'",
        id="a plate of an unknown state",
    ),
    pytest.param(
        {"cast[0].states[1].parent": "young"},
        "cast[0].states[1].parent names no state of noor: 'young'",
        id="a state derived from an unknown state",
    ),
    pytest.param(
        {"cast[1].status[1].fact": "bo-drowns"},
        "cast[1].status[1].fact names no fact: 'bo-drowns'",
        id="a status set by an unknown fact",
    ),
    pytest.param(
        {"cast[0].states[1].from_story_time": {"day": 1}},
        "cast[0].states[1] starts at the same story time as cast[0].states[0]",
        id="two states at one moment",
    ),
    pytest.param(
        {"events[1].facts[1]": "bo-stays"},
        "events[1].facts[1] names no fact: 'bo-stays'",
        id="an event citing an unknown fact",
    ),
    pytest.param(
        {"window[0].loops[0]": "who-sent-it"},
        "window[0].loops[0] names no loop: 'who-sent-it'",
        id="a slot naming an unknown loop",
    ),
    pytest.param(
        {"window[0].secrets[0]": "the-fare"},
        "window[0].secrets[0] names no secret: 'the-fare'",
        id="a slot naming an unknown secret",
    ),
    pytest.param(
        {"window[1].focus": "letter"},
        "window[1].focus names no character: 'letter'",
        id="a slot focused on a prop",
    ),
    pytest.param(
        {"window[2].episode": 3},
        "window[2].episode repeats the episode 3 of window[0]",
        id="two slots for one episode",
    ),
    pytest.param(
        {"secrets[0].known_by[0].who": "ghost"},
        "secrets[0].known_by[0].who names no character: 'ghost'",
        id="a secret known by nobody of the cast",
    ),
    pytest.param(
        {"irony_gaps[0].secret": "the-fare"},
        "irony_gaps[0].secret names no secret: 'the-fare'",
        id="an irony gap on an unknown secret",
    ),
    pytest.param(
        {"facts[0].object_id": "parcel"},
        "facts[0].object_id names no character, place, prop or secret: 'parcel'",
        id="a fact about an unknown object",
    ),
    pytest.param(
        {"episodes[1].story_time.end": {"day": 1}},
        "episodes[1].story_time ends before it starts",
        id="an episode that ends before it starts",
    ),
    pytest.param(
        {"loops[0].window.last": 1},
        "loops[0].window ends before it starts",
        id="a loop window that ends before it starts",
    ),
    pytest.param(
        {"format.runtime_band.max_s": 20},
        "format.runtime_band.max_s is below min_s",
        id="a runtime band upside down",
    ),
    pytest.param(
        {"episodes[2].number": 2},
        "episodes[2].number repeats the number 2 of episodes[1]",
        id="two episodes with one number",
    ),
    pytest.param(
        {"library.sounds[0].id": "ferry-theme"},
        "library.sounds[0].id repeats the id 'ferry-theme' of library.music[0]",
        id="a sound takes the id of a theme",
    ),
    pytest.param(
        {"library.sounds[0].place": "harbour"},
        "library.sounds[0].place names no place: 'harbour'",
        id="an ambience of an unknown place",
    ),
    pytest.param(
        {"library.footage[0].shows": ["deck", "pier"]},
        "library.footage[0].shows[1] names no character, place or prop: 'pier'",
        id="footage showing an unknown place",
    ),
    pytest.param(
        {"library.graphics[0].fields": ["headline"]},
        "library.graphics[0].fields lists text slots, and a logo has none",
        id="a logo with text slots",
    ),
    pytest.param(
        {"library.graphics[1].fields": []},
        "library.graphics[1].fields lists no text slot, and a title template has at least one",
        id="a title template with no text slot",
    ),
    pytest.param(
        {"library.voices[0].character": "ghost"},
        "library.voices[0].character names no character: 'ghost'",
        id="a voice of an unknown character",
    ),
    pytest.param(
        {"library.voices[0].origin": "cloned"},
        "library.voices[0].origin is cloned, and vera carries no person; a clone of a real voice "
        "needs the recorded consent of that person",
        id="a clone of a character with no person",
    ),
    pytest.param(
        {"library.voices": lambda voices: [*voices, *voices]},
        "library.voices[1].id repeats the id 'vera-voice' of library.voices[0]",
        id="a voice recorded twice",
    ),
]


class TestLibraryFiles:
    def test_the_fiction_example_keeps_the_five_kinds_typed(self) -> None:
        library = typed(example_bible("fiction")).library
        theme, sting = library.music
        assert (theme.id, theme.role, theme.length_s, theme.loudness_lufs) == (
            "ferry-theme",
            MusicRole.THEME,
            24,
            -16.2,
        )
        assert sting.role is MusicRole.STING
        assert [(each.kind, each.place) for each in library.sounds] == [
            (SoundKind.AMBIENCE, "wheelhouse"),
            (SoundKind.SFX, None),
        ]
        [footage] = library.footage
        assert (footage.size, footage.fps, footage.has_audio, footage.shows) == (
            FrameSize(width=720, height=1280),
            24,
            False,
            ("deck",),
        )
        logo, title = library.graphics
        assert (logo.kind, logo.alpha, logo.fields) == (GraphicKind.LOGO, True, ())
        assert title.fields == ("headline", "place")
        [voice] = library.voices
        assert (voice.character, voice.profile) == ("vera", "qwen3_tts")
        assert voice.embedding is not None
        assert voice.embedding.file == "../library/voices/vera.safetensors"
        assert voice.reference_line is not None

    def test_items_lists_what_an_episode_names_by_id(self) -> None:
        items = typed(example_bible("fiction")).library.items
        assert [each.id for each in items] == [
            "ferry-theme",
            "ferry-sting",
            "bell-buoy",
            "rope-snap",
            "harbour-establishing",
            "ferry-logo",
            "ferry-title",
        ]

    @pytest.mark.parametrize("name", ["music", "flashback"])
    def test_a_library_without_the_new_kinds_has_none(self, name: str) -> None:
        library = typed(example_bible(name)).library
        assert (library.items, library.voices) == ((), ())

    def test_a_clone_of_a_character_with_a_person_is_read_with_its_origin(self) -> None:
        library = typed(example_bible("footage")).library

        assert [(each.id, each.origin) for each in library.voices] == [
            ("athlete-voice", VoiceOrigin.CLONED)
        ]
        assert typed(example_bible("fiction")).library.voices[0].origin is VoiceOrigin.DESIGNED

    @pytest.mark.parametrize("origin", ["designed", "preset"])
    def test_a_voice_that_is_not_a_clone_needs_no_person(
        self, make_bible: MakeBible, origin: str
    ) -> None:
        library = typed(make_bible({"library.voices[0].origin": origin})).library

        assert library.voices[0].origin is VoiceOrigin(origin)

    @pytest.mark.parametrize(
        ("edits", "complaint"),
        [
            pytest.param(
                {"library.music[0].role": "jingle"}, "role", id="a role the contract lacks"
            ),
            pytest.param(
                {"library.music[0].loudness_lufs": None}, "loudness_lufs", id="no loudness"
            ),
            pytest.param({"library.sounds[0].length_s": 0}, "length_s", id="a sound of no length"),
            pytest.param({"library.footage[0].size": {"width": 720}}, "height", id="half a size"),
            pytest.param({"library.graphics[0].alpha": "yes"}, "alpha", id="alpha as a word"),
            pytest.param({"library.music[0].sha256": "abc"}, "sha256", id="a short hash"),
            pytest.param({"library.voices[0].origin": None}, "origin", id="a voice of no origin"),
            pytest.param(
                {"library.voices[0].origin": "stolen"}, "origin", id="an origin the contract lacks"
            ),
            pytest.param(
                {"library.voices[0].embedding": None, "library.voices[0].reference_line": None},
                "library.voices[0]",
                id="a voice with no file",
            ),
        ],
    )
    def test_the_contract_refuses_a_malformed_item(
        self, make_bible: MakeBible, edits: dict[str, object], complaint: str
    ) -> None:
        assert complaint in refusal(make_bible(edits))


class TestReferences:
    @pytest.mark.parametrize(("edits", "message"), REFUSED)
    def test_a_broken_reference_is_refused_with_its_place(
        self, make_bible: MakeBible, edits: dict[str, object], message: str
    ) -> None:
        assert message in refusal(make_bible(edits))

    def test_a_retcon_names_a_write_of_the_log(self, make_bible: MakeBible) -> None:
        document = make_bible(base="flashback")
        document["retcons"][0]["log"] = len(document["log"]) + 1
        assert f"retcons[0].log names write {len(document['log']) + 1}" in refusal(document)

    def test_a_retcon_fact_names_a_retcon(self, make_bible: MakeBible) -> None:
        message = refusal(make_bible({"facts[2].retcon": "retcon-9"}, base="flashback"))
        assert "facts[2].retcon names no retcon: 'retcon-9'" in message

    def test_many_breaks_show_the_first_three_and_count_the_rest(
        self, make_bible: MakeBible
    ) -> None:
        message = refusal(
            make_bible(
                {
                    "window[0].loops[0]": "a",
                    "window[0].secrets[0]": "b",
                    "window[0].payoffs[0]": "c",
                    "window[1].focus": "d",
                    "window[2].focus": "e",
                }
            )
        )
        assert message.startswith("the series bible the test bible does not hold together: ")
        assert message.endswith("; and 2 more")
        assert message.count("names no") == 3


class TestContract:
    def test_a_document_off_the_contract_is_refused_before_any_reference(
        self, make_bible: MakeBible
    ) -> None:
        message = refusal(make_bible({"kind": "documentary", "places[0].id": "noor"}))
        assert "breaks the series-bible contract: kind" in message
        assert "repeats" not in message

    def test_a_file_that_is_not_json_is_refused_with_its_path(self, tmp_path: Path) -> None:
        path = tmp_path / "bible.json"
        path.write_text('{"series_id": "a", "series_id": "b"}', encoding="utf-8")
        with pytest.raises(SeriesBibleError, match=re.escape("'series_id' appears twice")):
            read_bible(path)

    def test_a_missing_file_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(SeriesBibleError, match=re.escape(str(tmp_path / "bible.json"))):
            load_bible(tmp_path / "bible.json")
