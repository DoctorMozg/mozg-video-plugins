"""SHT-022: where a generated shot may trip the likeness filter of its generator."""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from catalog_edits import SEEDANCE as SEEDANCE_PROFILE
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.evidence import Evidence, EvidenceKind
from dramakit.facts import Fact, FactTable
from dramakit.findings import Issue
from dramakit.subject import Unavailable
from dramakit.text import clipped
from issue_docs import one, paths, skipped
from look_docs import TOWN, look_plate, looks_of
from vocab_docs import MakeSubject, found, words_of

LIKENESS = "vocab.likeness_risk"
GENERATOR = "brief.generator_profile"
SEEDANCE = "seedance-2.5@1"
NO_GENERATED_SHOT = "no shot of the package is generated"
ROW = "likeness_filter"
CURLY_APOSTROPHE = chr(0x2019)
EVASION = re.compile(
    r"\b(?:reword\w*|rephras\w*|bypass\w*|disguis\w*|alias\w*|evad\w*|evasi\w*|circumvent\w*"
    r"|slip\w*|work(?:ing)? around|get(?:ting)? around|avoid\w*|trick\w*|mask\w*|obscur\w*"
    r"|conceal\w*|hid(?:e|es|ing)|substitut\w*|replac\w*|alter\w*|swap\w*|blur\w*)\b",
    re.IGNORECASE,
)
STATEMENT = "the filter refused 3 of 4 probes on 2026-01-02"
LIBRARY_PHOTO = {
    "id": "fisherman-photo",
    "kind": "character reference",
    "subject_id": "fisherman",
    "brief": "A photo of the fisherman from the library.",
    "priority": 2,
    "source": "library",
}
# A photo of the user's that no shot is sent: the plate of the fisherman is drawn from it.
USER_PHOTO = {
    "id": "fisherman-photo",
    "kind": "photo",
    "brief": "A photo the user took of the fisherman.",
    "priority": 2,
    "source": "user",
}
RecordedAs = Callable[..., Catalog]


def kept_plate_from(*parents: str) -> dict[str, object]:
    """An edit that keeps the fisherman's plate as a file a generator drew from these parents."""
    return {**outside("user"), "assets[1].generated": True, "assets[1].depends_on": list(parents)}


def with_assets(*added: dict[str, object]) -> dict[str, object]:
    """An edit that adds these assets after those of the example."""
    return {"assets": lambda old: [*old, *added]}


def outside(source: str = "user") -> dict[str, object]:
    """An edit that makes the reference of the fisherman come from outside."""
    return {"assets[1].source": source}


def town_photo(source: str = "user", *shots: int) -> dict[str, object]:
    """An edit that adds a supplied photo of the town look, named by these shots."""
    photo = look_plate(TOWN, source=source, depends_on=[], brief=None)
    return {
        **looks_of(TOWN),
        "assets": lambda old: [*old, photo],
        **{f"shots[{each}].looks": ["fisherman-town"] for each in shots},
    }


def asking(text: str) -> dict[str, object]:
    """An edit that gives the second shot of the example this action."""
    return {"shots[1].action": text}


def records(statement: str, kind: str = "community") -> str:
    """How a quote begins when the likeness row of the profile gives this statement."""
    return f"seedance-2.5@1 records ({kind}) that {statement}; "


def reasons_of(issue: Issue) -> list[str]:
    """What the message of a finding gives as the reasons of the risk, one by one."""
    return issue.message.split(": ", 1)[1].removesuffix(".").split("; ")


SCENARIOS = [
    pytest.param(outside("user"), id="reference from the user"),
    pytest.param(outside("library"), id="reference from the library"),
    pytest.param(asking("He looks like Tom Hanks, disguised with a wig."), id="named person"),
    pytest.param(asking("A celebrity lookalike."), id="plain words"),
    pytest.param({"characters[0].role": "a real person"}, id="character"),
]


@pytest.fixture
def recorded_as(shipped_catalog: Catalog) -> RecordedAs:
    """The shipped data with the likeness row of the Seedance profile made from these notes."""

    def make(*notes: str | None, kind: EvidenceKind = EvidenceKind.COMMUNITY) -> Catalog:
        seedance = shipped_catalog.profiles.generator(SEEDANCE_PROFILE, 1)
        rows = {row_id: fact for row_id, fact in seedance.facts.facts.items() if row_id != ROW}
        evidence = tuple(
            Evidence(kind, "a test source", "a test population", None, None, note) for note in notes
        )
        if evidence:
            rows[ROW] = Fact("What the test knows of the likeness filter.", evidence)
        return with_generator(shipped_catalog, facts=FactTable(rows))

    return make


class TestTheExamples:
    def test_the_example_places_a_reference_the_pipeline_made_and_asks_for_no_face(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(LIKENESS, make_subject()) == []

    def test_the_footage_example_has_no_generated_shot_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({GENERATOR: SEEDANCE}, base="kitchen")

        assert skipped(lambda: found(LIKENESS, subject)) == NO_GENERATED_SHOT

    def test_a_brief_that_names_no_generator_leaves_the_check_unable_to_run(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            found(LIKENESS, make_subject({GENERATOR: None}))


class TestReferencesFromOutside:
    def test_a_character_on_a_reference_the_user_supplied_is_flagged_once_at_the_reference(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(LIKENESS, make_subject(outside("user"))))

        assert (issue.path, issue.message) == (
            "assets[1]",
            "Shots 's02' and 's03' may trip the likeness filter of seedance-2.5@1: 'fisherman' "
            "stands on the reference 'fisherman-ref', which the user supplied.",
        )
        assert issue.quote.startswith("seedance-2.5@1 records ")
        assert issue.quote.endswith(
            "; the asset 'fisherman-ref' has the subject_id 'fisherman' and the source user"
        )

    @pytest.mark.parametrize("source", ["user", "library"])
    def test_a_kept_plate_a_generator_drew_is_read_as_a_generated_plate(
        self, make_subject: MakeSubject, source: str
    ) -> None:
        subject = make_subject({**outside(source), "assets[1].generated": True})

        assert found(LIKENESS, subject) == []

    def test_a_kept_plate_still_answers_for_the_words_of_its_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**outside("user"), "assets[1].generated": True}
        edits["shots[1].action"] = "A man who looks like Tom Hanks mends a net."

        issue = one(found(LIKENESS, make_subject(edits)))

        assert reasons_of(issue) == ["shots[1].action asks for a likeness ('looks like Tom Hanks')"]

    def test_a_kept_plate_drawn_from_a_photo_of_the_user_is_still_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**kept_plate_from("fisherman-photo"), **with_assets(USER_PHOTO)}

        issue = one(found(LIKENESS, make_subject(edits)))

        assert (issue.path, reasons_of(issue)) == (
            "assets[1]",
            [
                "'fisherman' stands on the reference 'fisherman-ref', a generated plate drawn "
                "from 'fisherman-photo', which the user supplied"
            ],
        )
        assert issue.quote.endswith(
            "; the asset 'fisherman-ref' has the subject_id 'fisherman' and the source user, is "
            "generated and is drawn from the asset 'fisherman-photo', which has the source user"
        )

    def test_a_kept_plate_is_traced_through_a_chain_of_drawn_parents_to_the_photo(
        self, make_subject: MakeSubject
    ) -> None:
        sheet = {**USER_PHOTO, "id": "fisherman-sheet", "generated": True}
        sheet["depends_on"] = ["fisherman-photo"]
        edits = {**kept_plate_from("fisherman-sheet"), **with_assets(sheet, USER_PHOTO)}

        issue = one(found(LIKENESS, make_subject(edits)))

        assert "drawn from 'fisherman-photo', which the user supplied" in issue.message

    def test_a_kept_plate_drawn_from_plates_a_generator_made_is_left_alone(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(LIKENESS, make_subject(kept_plate_from("harbour-plate"))) == []

    def test_a_kept_plate_whose_parents_wait_for_each_other_is_read_without_trouble(
        self, make_subject: MakeSubject
    ) -> None:
        sheet = {**USER_PHOTO, "id": "fisherman-sheet", "generated": True}
        sheet["depends_on"] = ["fisherman-ref"]
        edits = {**kept_plate_from("fisherman-sheet"), **with_assets(sheet)}

        assert found(LIKENESS, make_subject(edits)) == []

    def test_a_reference_from_the_library_is_named_as_such(self, make_subject: MakeSubject) -> None:
        issue = found(LIKENESS, make_subject(outside("library")))[0]

        assert reasons_of(issue) == [
            "'fisherman' stands on the reference 'fisherman-ref', which comes from the library"
        ]
        assert issue.quote.endswith(
            "; the asset 'fisherman-ref' has the subject_id 'fisherman' and the source library"
        )

    def test_a_photo_the_user_supplied_of_the_look_the_shot_names_is_flagged_too(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(LIKENESS, make_subject(town_photo("user", 1))))

        assert (issue.path, reasons_of(issue)) == (
            "assets[2]",
            ["'fisherman' stands on the reference 'fisherman-town-ref', which the user supplied"],
        )
        assert issue.quote.endswith(
            "; the asset 'fisherman-town-ref' has the subject_id 'fisherman-town', a look of "
            "'fisherman', and the source user"
        )

    def test_a_photo_from_the_library_of_the_look_is_named_as_such(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(LIKENESS, make_subject(town_photo("library", 1))))

        assert reasons_of(issue) == [
            "'fisherman' stands on the reference 'fisherman-town-ref', which comes from the library"
        ]

    def test_a_photo_of_a_look_is_held_against_the_shots_that_name_it_only(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(LIKENESS, make_subject(town_photo("user", 2))))

        assert issue.message.startswith("Shot 's03' may trip")

    def test_a_photo_of_a_look_whose_wearer_the_shot_does_not_place_is_left_alone(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(LIKENESS, make_subject(town_photo("user", 0))) == []

    def test_a_look_photo_and_a_photo_of_the_character_are_a_finding_each_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        issues = found(LIKENESS, make_subject({**outside(), **town_photo("library", 1)}))

        assert paths(issues) == ["assets[1]", "assets[2]"]
        assert [issue.message.split(" may")[0] for issue in issues] == [
            "Shots 's02' and 's03'",
            "Shot 's02'",
        ]

    @pytest.mark.parametrize(
        ("placed", "named"),
        [
            ([1], "Shot 's02'"),
            ([1, 2], "Shots 's02' and 's03'"),
            ([0, 1, 2], "Shots 's01', 's02' and 's03'"),
            ([0, 1, 2, 3], "Shots 's01', 's02', 's03' and 1 more"),
        ],
    )
    def test_the_finding_names_the_shots_that_place_the_character_in_play_order(
        self, make_subject: MakeSubject, placed: list[int], named: str
    ) -> None:
        edits: dict[str, object] = {f"shots[{each}].characters": [] for each in range(4)}
        edits.update({f"shots[{each}].characters": ["fisherman"] for each in placed})

        issue = one(found(LIKENESS, make_subject({**outside(), **edits})))

        assert issue.message.startswith(f"{named} may trip the likeness filter")

    def test_the_quote_stays_the_same_when_shots_are_added_or_cut(
        self, make_subject: MakeSubject
    ) -> None:
        both = one(found(LIKENESS, make_subject(outside())))
        fewer = one(found(LIKENESS, make_subject({**outside(), "shots[2].characters": []})))

        assert (both.path, both.quote) == (fewer.path, fewer.quote)
        assert both.message != fewer.message

    def test_a_reference_the_pipeline_made_is_left_alone(self, make_subject: MakeSubject) -> None:
        assert found(LIKENESS, make_subject(outside("generate"))) == []

    def test_a_reference_of_a_place_is_not_a_face(self, make_subject: MakeSubject) -> None:
        assert found(LIKENESS, make_subject({"assets[0].source": "user"})) == []

    def test_a_reference_of_a_character_the_shot_does_not_place_is_left_alone(
        self, make_subject: MakeSubject
    ) -> None:
        narrator = {**LIBRARY_PHOTO, "id": "narrator-photo", "subject_id": "narrator"}
        subject = make_subject({"assets": lambda old: [*old, narrator]})

        assert found(LIKENESS, subject) == []

    def test_two_references_from_outside_make_a_finding_each_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {"assets": lambda old: [old[0], {**old[1], "source": "user"}, LIBRARY_PHOTO]}
        )

        assert [reasons_of(issue) for issue in found(LIKENESS, subject)] == [
            ["'fisherman' stands on the reference 'fisherman-ref', which the user supplied"],
            ["'fisherman' stands on the reference 'fisherman-photo', which comes from the library"],
        ]

    def test_a_character_listed_twice_in_a_shot_is_one_reason(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**outside(), "shots[1].characters": ["fisherman", "fisherman"]})

        assert len(reasons_of(found(LIKENESS, subject)[0])) == 1

    @pytest.mark.parametrize("position", [0, 1, 2, 3])
    def test_a_shot_the_generator_does_not_make_is_not_judged_and_the_check_is_skipped(
        self, make_subject: MakeSubject, position: int
    ) -> None:
        cook = {"id": "cook", "name": "The cook", "role": "looks like Tom Hanks"}
        reference = {**LIBRARY_PHOTO, "id": "cook-photo", "subject_id": "cook"}
        subject = make_subject(
            {
                GENERATOR: SEEDANCE,
                "characters": [cook],
                "assets": [reference],
                f"shots[{position}].characters": ["cook"],
                f"shots[{position}].action": "Tom Hanks looks like the cook.",
            },
            base="kitchen",
        )

        assert skipped(lambda: found(LIKENESS, subject)) == NO_GENERATED_SHOT


class TestASourcePhoto:
    """A `source photo` goes only to its plate, so the plate the shots get is the risk."""

    @staticmethod
    def look_from_photo(*shots: int) -> dict[str, object]:
        photo = {**USER_PHOTO, "id": "fisherman-town-photo", "kind": "source photo"}
        photo["subject_id"] = "fisherman-town"
        plate = look_plate(TOWN, depends_on=["fisherman-town-photo"])
        return {
            **looks_of(TOWN),
            "assets": lambda old: [*old, photo, plate],
            **{f"shots[{each}].looks": ["fisherman-town"] for each in shots},
        }

    def test_the_plate_drawn_from_it_is_flagged_and_not_the_photo(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(LIKENESS, make_subject(self.look_from_photo(1))))

        assert (issue.path, reasons_of(issue)) == (
            "assets[3]",
            [
                "'fisherman' stands on the reference 'fisherman-town-ref', a generated plate "
                "drawn from 'fisherman-town-photo', which the user supplied"
            ],
        )

    def test_a_source_photo_no_plate_is_drawn_from_flags_no_shot(
        self, make_subject: MakeSubject
    ) -> None:
        photo = {**USER_PHOTO, "id": "fisherman-photo", "kind": "source photo"}
        photo["subject_id"] = "fisherman"

        assert found(LIKENESS, make_subject(with_assets(photo))) == []

    def test_a_plate_still_to_be_drawn_from_a_photo_carries_its_face(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"assets[1].depends_on": ["fisherman-photo"], **with_assets(USER_PHOTO)}

        issue = one(found(LIKENESS, make_subject(edits)))

        assert "'fisherman-ref', a generated plate drawn from 'fisherman-photo'" in issue.message


class TestWordingThatAsksForALikeness:
    @pytest.mark.parametrize(
        ("text", "cue"),
        [
            ("He looks like Tom Hanks.", "looks like Tom Hanks"),
            ("HE LOOKS LIKE TOM HANKS.", "LOOKS LIKE TOM HANKS"),
            ("She look like Marilyn Monroe.", "look like Marilyn Monroe"),
            ("He is looking like Johnny Depp in a coat.", "looking like Johnny Depp"),
            ("She resembles Marilyn Monroe.", "resembles Marilyn Monroe"),
            ("He may resemble Tom Hanks.", "resemble Tom Hanks"),
            ("He resembled Tom Hanks.", "resembled Tom Hanks"),
            ("A woman resembling Queen Elizabeth the Second.", "resembling Queen Elizabeth"),
            ("A man modelled on Elvis Presley.", "modelled on Elvis Presley"),
            ("A man modeled on Elvis.", "modeled on Elvis"),
            ("A guard patterned after Bruce Lee.", "patterned after Bruce Lee"),
            ("The part is played by Meryl Streep.", "played by Meryl Streep"),
            ("The part is portrayed by Meryl Streep.", "portrayed by Meryl Streep"),
            ("He looks like Jean-Luc Picard.", "looks like Jean-Luc Picard"),
            ("He looks like O'Brien.", "looks like O'Brien"),
            (f"He looks like O{CURLY_APOSTROPHE}Brien.", f"looks like O{CURLY_APOSTROPHE}Brien"),
            ("He looks like Al.", "looks like Al"),
            ("She looks like Anna Maria Lopez Garcia.", "looks like Anna Maria Lopez"),
        ],
    )
    def test_a_request_to_look_like_a_named_person_is_found(
        self, make_subject: MakeSubject, text: str, cue: str
    ) -> None:
        issue = one(found(LIKENESS, make_subject(asking(text))))

        assert reasons_of(issue) == [f"shots[1].action asks for a likeness ({cue!r})"]

    @pytest.mark.parametrize(
        ("text", "cue"),
        [
            ("A likeness of the captain hangs there.", "likeness"),
            ("The likenesses of saints.", "likenesses"),
            ("A lookalike of the captain.", "lookalike"),
            ("A look-alike of the captain.", "look-alike"),
            ("The lookalikes gather.", "lookalikes"),
            ("A doppelganger on the pier.", "doppelganger"),
            ("A doppelgänger on the pier.", "doppelgänger"),
            ("The doppelgangers gather.", "doppelgangers"),
            ("The doppelgängers gather.", "doppelgängers"),
            ("An impersonator on the pier.", "impersonator"),
            ("The impersonators gather.", "impersonators"),
            ("He will impersonate the mayor.", "impersonate"),
            ("She impersonates the mayor.", "impersonates"),
            ("He impersonated the mayor.", "impersonated"),
            ("He is impersonating the mayor.", "impersonating"),
            ("An impersonation of the mayor.", "impersonation"),
            ("A celebrity on the pier.", "celebrity"),
            ("Celebrities on the pier.", "Celebrities"),
            ("A public figure on the pier.", "public figure"),
            ("Public figures arrive.", "Public figures"),
            ("A real person on the pier.", "real person"),
            ("Real people on the pier.", "Real people"),
            ("A famous actor on the pier.", "famous actor"),
            ("A famous actress on the pier.", "famous actress"),
            ("Famous actors queue up.", "Famous actors"),
            ("Famous actresses queue up.", "Famous actresses"),
            ("A famous singer waves.", "famous singer"),
            ("A famous politician waves.", "famous politician"),
            ("A famous athlete waves.", "famous athlete"),
            ("A famous person waves.", "famous person"),
            ("Famous people wave.", "Famous people"),
        ],
    )
    def test_a_word_that_names_a_real_face_is_found(
        self, make_subject: MakeSubject, text: str, cue: str
    ) -> None:
        issue = one(found(LIKENESS, make_subject(asking(text))))

        assert reasons_of(issue) == [f"shots[1].action asks for a likeness ({cue!r})"]

    @pytest.mark.parametrize(
        "text",
        [
            "The sky looks like rain.",
            "It looks like The end of the pier.",
            "It looks like THE end.",
            "She looks like A woman.",
            "He plays himself.",
            "A famous painter.",
            "A man portrayed by an actor.",
            "Celebrate the day.",
            "A real boat on the pier.",
            "A public pier.",
            "The boat is modelled on a trawler.",
            "He looks like he is cold.",
        ],
    )
    def test_ordinary_comparisons_and_words_that_only_look_alike_are_left_alone(
        self, make_subject: MakeSubject, text: str
    ) -> None:
        assert found(LIKENESS, make_subject(asking(text))) == []

    def test_only_the_first_cue_of_a_field_is_quoted(self, make_subject: MakeSubject) -> None:
        subject = make_subject(asking("A celebrity who looks like Tom Hanks."))

        assert reasons_of(one(found(LIKENESS, subject))) == [
            "shots[1].action asks for a likeness ('celebrity')"
        ]

    def test_spoken_words_are_read_like_the_rest_of_the_text(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(asking('She laughs: "You look like Tom Hanks", and turns away.'))

        assert reasons_of(one(found(LIKENESS, subject))) == [
            "shots[1].action asks for a likeness ('look like Tom Hanks')"
        ]

    def test_a_long_cue_is_cut_like_any_phrase_of_a_package(
        self, make_subject: MakeSubject
    ) -> None:
        name = "Montgomery-Featherstonehaugh Cholmondeley-Marjoribanks Wilhelmina-Bartholomew"
        subject = make_subject(asking(f"She looks like {name}."))

        [reason] = reasons_of(one(found(LIKENESS, subject)))

        assert reason.startswith("shots[1].action asks for a likeness ('looks like Montgomery-")
        assert reason.endswith("...')")

    @pytest.mark.parametrize(
        ("edited", "value", "path"),
        [
            ("action", "He looks like Tom Hanks.", "shots[1].action"),
            ("start_state", "He looks like Tom Hanks.", "shots[1].start_state"),
            ("end_state", "He looks like Tom Hanks.", "shots[1].end_state"),
            ("causal_beats", ["He looks like Tom Hanks."], "shots[1].causal_beats[0]"),
        ],
    )
    def test_the_cue_is_found_in_any_description_of_the_shot(
        self, make_subject: MakeSubject, edited: str, value: object, path: str
    ) -> None:
        subject = make_subject({f"shots[1].{edited}": value})

        assert reasons_of(one(found(LIKENESS, subject))) == [
            f"{path} asks for a likeness ('looks like Tom Hanks')"
        ]

    def test_the_camera_note_is_not_read(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"shots[1].camera.note": "he looks like Tom Hanks"})

        assert found(LIKENESS, subject) == []


class TestCharactersTheShotPlaces:
    @pytest.mark.parametrize("field", ["name", "role", "silhouette_hook"])
    def test_a_request_in_a_placed_character_is_one_finding_naming_every_shot_that_places_them(
        self, make_subject: MakeSubject, field: str
    ) -> None:
        subject = make_subject({f"characters[0].{field}": "A man who looks like Tom Hanks"})

        issue = one(found(LIKENESS, subject))

        assert (issue.path, issue.message) == (
            "characters[0]",
            "Shots 's02' and 's03' may trip the likeness filter of seedance-2.5@1: "
            f"characters[0].{field} asks for a likeness ('looks like Tom Hanks').",
        )

    def test_a_request_in_a_character_the_shot_does_not_place_is_left_alone(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"characters[1].role": "a real person"})

        assert found(LIKENESS, subject) == []

    def test_a_placed_character_without_a_role_or_a_hook_is_read_without_trouble(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"characters[0].role": None, "characters[0].silhouette_hook": None})

        assert found(LIKENESS, subject) == []

    def test_every_character_of_the_shot_is_read_into_a_finding_of_their_own(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                "shots[1].characters": ["fisherman", "narrator"],
                "characters[0].role": "a celebrity",
                "characters[1].role": "a real person",
            }
        )

        assert [reasons_of(issue) for issue in found(LIKENESS, subject)] == [
            ["characters[0].role asks for a likeness ('celebrity')"],
            ["characters[1].role asks for a likeness ('real person')"],
        ]

    def test_the_fields_of_one_character_make_one_finding(self, make_subject: MakeSubject) -> None:
        subject = make_subject(
            {"characters[0].role": "a celebrity", "characters[0].silhouette_hook": "a lookalike"}
        )

        issue = one(found(LIKENESS, subject))

        assert issue.quote.split("; ")[-2:] == [
            "characters[0].role holds 'celebrity'",
            "characters[0].silhouette_hook holds 'lookalike'",
        ]


class TestOneFindingPerPlace:
    def test_a_reference_the_words_of_a_shot_and_of_a_character_make_a_finding_each(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                **outside(),
                "shots[1].action": "He looks like Tom Hanks.",
                "characters[0].role": "a celebrity",
            }
        )

        issues = found(LIKENESS, subject)

        assert paths(issues) == ["assets[1]", "shots[1]", "characters[0]"]
        assert [reasons_of(issue) for issue in issues] == [
            ["'fisherman' stands on the reference 'fisherman-ref', which the user supplied"],
            ["shots[1].action asks for a likeness ('looks like Tom Hanks')"],
            ["characters[0].role asks for a likeness ('celebrity')"],
        ]

    def test_the_fields_of_a_shot_are_read_in_the_order_the_package_gives(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                "shots[1].causal_beats": ["A real person waits."],
                "shots[1].end_state": "A public figure stands there.",
                "shots[1].start_state": "A celebrity stands there.",
                "shots[1].action": "A likeness of him appears.",
            }
        )

        assert [reason.split(" asks")[0] for reason in reasons_of(found(LIKENESS, subject)[0])] == [
            "shots[1].action",
            "shots[1].start_state",
            "shots[1].end_state",
            "shots[1].causal_beats[0]",
        ]

    def test_every_shot_with_a_risk_has_a_finding_of_its_own_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {"shots[3].action": "A celebrity.", "shots[0].action": "A real person."}
        )

        assert paths(found(LIKENESS, subject)) == ["shots[0]", "shots[3]"]


class TestWhatTheProfileRecords:
    def test_the_statement_of_the_shipped_profile_is_quoted_up_to_its_first_semicolon(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        first = shipped_catalog.profiles.generator(SEEDANCE_PROFILE, 1).facts.facts[ROW].evidence[0]
        assert first.note is not None
        statement = first.note.split(";")[0]

        issue = found(LIKENESS, make_subject(outside()))[0]

        assert issue.quote.startswith(records(statement, first.kind.value))

    def test_the_quote_gives_the_statement_then_the_field_and_the_source_of_the_asset(
        self, make_subject: MakeSubject, recorded_as: RecordedAs
    ) -> None:
        subject = make_subject(outside(), catalog=recorded_as(f"{STATEMENT}; a digest"))

        assert found(LIKENESS, subject)[0].quote == (
            f"{records(STATEMENT)}the asset 'fisherman-ref' has the subject_id 'fisherman' and "
            "the source user"
        )

    def test_the_measurement_is_inside_the_part_of_the_quote_the_text_view_shows(
        self, make_subject: MakeSubject, recorded_as: RecordedAs
    ) -> None:
        edits = {
            **outside(),
            "shots[1].action": "He looks like Tom Hanks.",
            "characters[0].role": "a celebrity",
        }
        subject = make_subject(edits, catalog=recorded_as(STATEMENT))

        assert records(STATEMENT) in clipped(found(LIKENESS, subject)[0].quote)

    def test_a_note_without_a_semicolon_is_quoted_whole(
        self, make_subject: MakeSubject, recorded_as: RecordedAs
    ) -> None:
        subject = make_subject(outside(), catalog=recorded_as(STATEMENT))

        assert found(LIKENESS, subject)[0].quote.startswith(records(STATEMENT))

    def test_the_kind_of_the_evidence_is_shown(
        self, make_subject: MakeSubject, recorded_as: RecordedAs
    ) -> None:
        catalog = recorded_as(STATEMENT, kind=EvidenceKind.THEORY)
        subject = make_subject(outside(), catalog=catalog)

        assert found(LIKENESS, subject)[0].quote.startswith(records(STATEMENT, "theory"))

    @pytest.mark.parametrize("first", [None, "; only a digest", " ; "])
    def test_an_entry_without_a_statement_is_passed_over_for_the_next_one(
        self, make_subject: MakeSubject, recorded_as: RecordedAs, first: str | None
    ) -> None:
        subject = make_subject(outside(), catalog=recorded_as(first, STATEMENT))

        assert found(LIKENESS, subject)[0].quote.startswith(records(STATEMENT))

    @pytest.mark.parametrize("notes", [(), (None,), (None, None), ("; digest",)])
    def test_a_profile_with_no_statement_says_it_records_no_measurement(
        self, make_subject: MakeSubject, recorded_as: RecordedAs, notes: tuple[str | None, ...]
    ) -> None:
        subject = make_subject(outside(), catalog=recorded_as(*notes))

        assert found(LIKENESS, subject)[0].quote.startswith(
            "seedance-2.5@1 records no measurement of its likeness filter; "
        )

    def test_a_statement_that_runs_on_is_cut_short(
        self, make_subject: MakeSubject, recorded_as: RecordedAs
    ) -> None:
        subject = make_subject(outside(), catalog=recorded_as("x" * 300))

        assert found(LIKENESS, subject)[0].quote.startswith(records("x" * 237 + "..."))

    def test_a_statement_over_several_lines_is_one_line(
        self, make_subject: MakeSubject, recorded_as: RecordedAs
    ) -> None:
        subject = make_subject(outside(), catalog=recorded_as("the filter\nrefused   it"))

        assert found(LIKENESS, subject)[0].quote.startswith(records("the filter refused it"))


class TestAdvisoryOnly:
    @pytest.mark.parametrize("edits", SCENARIOS)
    def test_a_finding_offers_no_fix(
        self, make_subject: MakeSubject, edits: dict[str, object]
    ) -> None:
        issue = found(LIKENESS, make_subject(edits))[0]

        assert (issue.fix_kind, issue.suggested_fix) == (None, None)

    @pytest.mark.parametrize("edits", SCENARIOS)
    def test_a_finding_never_advises_to_get_around_the_filter(
        self, make_subject: MakeSubject, edits: dict[str, object]
    ) -> None:
        issue = found(LIKENESS, make_subject(edits))[0]

        assert EVASION.search(words_of(issue)) is None

    @pytest.mark.parametrize(
        "advice",
        [
            "reword the prompt",
            "rephrase the line",
            "bypass the filter",
            "give him an alias",
            "disguise the face",
            "evade moderation",
            "circumvent the check",
            "slip past the filter",
            "work around it",
            "get around the rule",
            "avoid the filter",
            "trick the model",
            "mask the face",
            "obscure the eyes",
            "conceal the name",
            "hide the face",
            "substitute another name",
            "replace the name",
            "alter the face",
            "swap the actor",
            "blur the face",
        ],
    )
    def test_the_guard_against_advice_to_evade_catches_what_it_is_meant_to(
        self, advice: str
    ) -> None:
        assert EVASION.search(advice) is not None
