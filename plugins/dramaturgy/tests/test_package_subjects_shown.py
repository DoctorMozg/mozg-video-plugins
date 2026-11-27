"""CHR-022: every character, look, location and prop of the bible is shown by some shot."""

from __future__ import annotations

from bare_docs import BARE
from dramakit.catalog import Catalog
from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.findings import FixKind
from dramakit.package_subjects_shown import subjects_shown
from fixtures_package import CheckPackage
from issue_docs import one, paths, skipped
from look_docs import DRY, TOWN, looks_of, with_plate
from package_docs import Json, MakeSubject
from stage_docs import MakeDocument, cut, subject_at

NO_SHOT = "the package lists no shot"
NOTHING_OWED = (
    "the bible lists no location, no prop, no look and no character with an identity anchor"
)
NOT_WRITTEN = "shots is not written yet: the stage shots (skill drama-shots) writes it"
STAGED_AT = {"screen": "left", "facing": "right"}


def declare(section: str, **fields: object) -> Json:
    """The edit that declares one more record after the ones the example has."""
    return {section: lambda old: [*old, fields]}


def drawn() -> Json:
    """The edit that declares a character with an identity anchor, so one that is to be drawn."""
    return declare("characters", id="extra", name="Extra", identity_anchors={"sex": "female"})


class TestTheExamples:
    def test_the_generated_example_shows_all_it_declares(self, make_subject: MakeSubject) -> None:
        assert subjects_shown(make_subject()) == []

    def test_a_footage_piece_that_declares_nothing_has_nothing_to_show(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: subjects_shown(make_subject(base="kitchen"))) == NOTHING_OWED


class TestWhatItWaitsFor:
    def test_a_package_with_no_shot_is_skipped_not_passed(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: subjects_shown(make_subject(BARE))) == NO_SHOT

    def test_before_the_shots_are_written_it_is_skipped_and_says_which_stage_writes_them(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        bible = subject_at(cut(make_document(), "bible"), "bible", shipped_catalog)

        assert skipped(lambda: subjects_shown(bible)) == NOT_WRITTEN

    def test_a_bible_with_nothing_to_show_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"characters": [], "locations": [], "props": []})

        assert skipped(lambda: subjects_shown(subject)) == NOTHING_OWED


class TestACharacter:
    def test_one_to_be_drawn_that_no_shot_shows_is_a_finding(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(subjects_shown(make_subject(drawn())))

        assert (issue.path, issue.message, issue.fix_kind) == (
            "characters[2].id",
            "Character 'extra' is in the bible and no shot shows it.",
            FixKind.CREATIVE,
        )
        assert issue.quote == (
            "characters[2].id is 'extra'; "
            "no shots[].characters or shots[].staging.subjects[].id is 'extra'"
        )
        assert issue.suggested_fix == "Place the character in a shot, or take it out of the bible."

    def test_one_that_a_shot_lists_passes(self, make_subject: MakeSubject) -> None:
        subject = make_subject({**drawn(), "shots[0].characters": ["extra"]})

        assert subjects_shown(subject) == []

    def test_one_that_a_shot_only_stages_is_shown_and_the_slip_is_left_to_the_reference_check(
        self, make_subject: MakeSubject
    ) -> None:
        staging = [{"id": "extra", **STAGED_AT}]
        subject = make_subject({**drawn(), "shots[0].staging.subjects": staging})

        assert subjects_shown(subject) == []

    def test_one_that_is_only_heard_is_not_owed_a_shot(self, make_subject: MakeSubject) -> None:
        voice = declare("characters", id="extra", name="Extra", role="heard only")

        assert subjects_shown(make_subject(voice)) == []

    def test_anchors_of_blanks_do_not_make_a_character_to_be_drawn(
        self, make_subject: MakeSubject
    ) -> None:
        blank = declare("characters", id="extra", name="Extra", identity_anchors={"sex": "  "})

        assert subjects_shown(make_subject(blank)) == []

    def test_a_shot_of_any_origin_shows_the_character_it_lists(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {**drawn(), "shots[0].origin": "footage", "shots[0].characters": ["extra"]}
        )

        assert subjects_shown(subject) == []


class TestALook:
    def test_one_that_no_shot_names_is_a_finding(self, make_subject: MakeSubject) -> None:
        issue = one(subjects_shown(make_subject(looks_of(TOWN))))

        assert (issue.path, issue.message, issue.fix_kind) == (
            "characters[0].looks[0].id",
            "Look 'fisherman-town' is in the bible and no shot shows it.",
            FixKind.CREATIVE,
        )
        assert issue.quote == (
            "characters[0].looks[0].id is 'fisherman-town'; no shots[].looks is 'fisherman-town'"
        )
        assert issue.suggested_fix == "Name the look in a shot, or take it out of the bible."

    def test_one_that_a_shot_names_passes(self, make_subject: MakeSubject) -> None:
        subject = make_subject(looks_of(TOWN) | {"shots[1].looks": ["fisherman-town"]})

        assert subjects_shown(subject) == []

    def test_each_look_is_held_on_its_own(self, make_subject: MakeSubject) -> None:
        subject = make_subject(looks_of(DRY, TOWN) | {"shots[1].looks": ["fisherman-town"]})

        assert paths(subjects_shown(subject)) == ["characters[0].looks[0].id"]

    def test_one_that_a_shot_names_passes_though_the_shot_does_not_place_its_wearer(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(looks_of(TOWN) | {"shots[0].looks": ["fisherman-town"]})

        assert subjects_shown(subject) == []

    def test_a_shot_of_any_origin_shows_the_look_it_names(self, make_subject: MakeSubject) -> None:
        edits = {"shots[1].origin": "footage", "shots[1].looks": ["fisherman-town"]}

        assert subjects_shown(make_subject(looks_of(TOWN) | edits)) == []

    def test_the_look_of_a_character_that_is_only_heard_is_owed_a_shot_all_the_same(
        self, make_subject: MakeSubject
    ) -> None:
        coat = {"id": "narrator-coat", "outfit": "a long coat"}

        issue = one(subjects_shown(make_subject(looks_of(coat, character=1))))

        assert issue.path == "characters[1].looks[0].id"

    def test_looks_alone_make_a_bible_to_hold(self, make_subject: MakeSubject) -> None:
        edits = looks_of(TOWN) | {
            "locations": [],
            "props": [],
            "characters[0].identity_anchors": None,
        }

        assert paths(subjects_shown(make_subject(edits))) == ["characters[0].looks[0].id"]

    def test_the_plate_of_a_look_is_no_shot(self, make_subject: MakeSubject) -> None:
        subject = make_subject(looks_of(TOWN) | with_plate(TOWN))

        assert paths(subjects_shown(subject)) == ["characters[0].looks[0].id"]


class TestAProp:
    def test_one_that_no_shot_lists_is_a_finding(self, make_subject: MakeSubject) -> None:
        issue = one(subjects_shown(make_subject(declare("props", id="net", name="Net"))))

        assert (issue.path, issue.message, issue.quote, issue.suggested_fix) == (
            "props[1].id",
            "Prop 'net' is in the bible and no shot shows it.",
            "props[1].id is 'net'; no shots[].props or shots[].staging.subjects[].id is 'net'",
            "Show the prop in a shot, or take it out of the bible.",
        )

    def test_one_that_a_shot_lists_passes(self, make_subject: MakeSubject) -> None:
        subject = make_subject(
            {**declare("props", id="net", name="Net"), "shots[0].props": ["net"]}
        )

        assert subjects_shown(subject) == []

    def test_one_that_two_shots_list_passes(self, make_subject: MakeSubject) -> None:
        subject = make_subject(
            {
                **declare("props", id="net", name="Net"),
                "shots[0].props": ["net"],
                "shots[1].props": ["net"],
            }
        )

        assert subjects_shown(subject) == []

    def test_one_that_only_a_staging_places_passes(self, make_subject: MakeSubject) -> None:
        staging = [{"id": "net", **STAGED_AT}]
        subject = make_subject(
            {**declare("props", id="net", name="Net"), "shots[0].staging.subjects": staging}
        )

        assert subjects_shown(subject) == []


class TestALocation:
    def test_one_that_no_scene_is_set_in_is_a_finding(self, make_subject: MakeSubject) -> None:
        issue = one(subjects_shown(make_subject(declare("locations", id="quay", name="Quay"))))

        assert (issue.path, issue.message, issue.quote, issue.suggested_fix) == (
            "locations[1].id",
            "Location 'quay' is in the bible and no shot shows it.",
            "locations[1].id is 'quay'; "
            "no scenes[].location_id of a scene that holds a shot is 'quay'",
            "Set the location on a scene that holds a shot, or take it out of the bible.",
        )

    def test_one_that_only_a_scene_with_no_shot_is_set_in_is_a_finding(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                **declare("locations", id="quay", name="Quay"),
                **declare("scenes", id="sc3", location_id="quay", beat_ids=[]),
            }
        )

        assert paths(subjects_shown(subject)) == ["locations[1].id"]

    def test_one_that_a_scene_with_a_shot_is_set_in_passes(self, make_subject: MakeSubject) -> None:
        subject = make_subject(
            {**declare("locations", id="quay", name="Quay"), "scenes[1].location_id": "quay"}
        )

        assert subjects_shown(subject) == []

    def test_one_that_only_a_beat_names_is_a_finding_as_the_plates_follow_the_scene(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {**declare("locations", id="quay", name="Quay"), "script.beats[1].location_id": "quay"}
        )

        assert paths(subjects_shown(subject)) == ["locations[1].id"]


class TestSeveralRecords:
    def test_each_unshown_record_is_one_finding_in_the_order_of_the_bible(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                **drawn(),
                **declare("locations", id="quay", name="Quay"),
                **declare("props", id="net", name="Net"),
            }
        )

        assert paths(subjects_shown(subject)) == [
            "characters[2].id",
            "locations[1].id",
            "props[1].id",
        ]

    def test_the_looks_of_a_character_come_right_after_it(self, make_subject: MakeSubject) -> None:
        coat = [{"id": "extra-coat", "outfit": "a coat"}, {"id": "extra-hat", "outfit": "a hat"}]
        subject = make_subject(
            {
                **declare(
                    "characters",
                    id="extra",
                    name="Extra",
                    identity_anchors={"sex": "female"},
                    looks=coat,
                ),
                **declare("props", id="net", name="Net"),
            }
        )

        assert paths(subjects_shown(subject)) == [
            "characters[2].id",
            "characters[2].looks[0].id",
            "characters[2].looks[1].id",
            "props[1].id",
        ]


class TestThroughTheCommand:
    def test_a_record_no_shot_shows_is_a_warning_of_the_bible_skill(
        self, check_package: CheckPackage
    ) -> None:
        edits = declare("props", id="net", name="Net")

        status, report, _ = check_package(edits, argv=["--group", "package"])

        found = [(each["rule"], each["path"], each["severity"]) for each in report["findings"]]
        assert (status, found) == (EXIT_OK, [("CHR-022", "props[1].id", "warning")])

    def test_a_look_no_shot_names_is_a_warning_too(self, check_package: CheckPackage) -> None:
        edits = {**looks_of(TOWN), **with_plate(TOWN)}

        status, report, _ = check_package(edits, argv=["--group", "package"])

        found = [(each["rule"], each["path"], each["severity"]) for each in report["findings"]]
        assert (status, found) == (EXIT_OK, [("CHR-022", "characters[0].looks[0].id", "warning")])

    def test_it_stops_the_run_only_where_warnings_do(self, check_package: CheckPackage) -> None:
        edits = declare("props", id="net", name="Net")

        status, _, _ = check_package(edits, argv=["--group", "package", "--strict"])

        assert status == EXIT_FAILED
