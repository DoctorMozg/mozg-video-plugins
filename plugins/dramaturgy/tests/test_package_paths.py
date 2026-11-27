"""The places a finding can name: sections and members of the package, lines of its script."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from document_edits import Json
from dramakit.package_paths import names_a_place
from dramakit.subject import Subject, Unavailable
from stage_docs import cut, read_at

MakeSubject = Callable[..., Subject]

# The harbour example has 4 generated shots with a camera and no clip, 2 beats and 3 profiles.
PLACES = [
    pytest.param("brief", id="a section"),
    pytest.param("shots", id="a list section"),
    pytest.param("brief.runtime_s", id="a member of a section"),
    pytest.param("shots[0]", id="the first item"),
    pytest.param("shots[3].planned_s", id="the last item and a member of it"),
    pytest.param("script.beats[1].start_s", id="a list inside a section"),
    pytest.param("shots[0].camera.size", id="a member of a member"),
    pytest.param("shots[0].clip_id", id="a member that is defined and unset"),
    pytest.param("tail.provenance.profile_revs.generator_profile", id="a key of a mapping"),
    pytest.param("tail.findings[0].quote", id="a member of a recorded finding"),
    pytest.param("shots[s04]", id="an item by its id"),
    pytest.param("shots[s03].planned_s", id="a member of an item by its id"),
    pytest.param("script.beats[b2].start_s", id="a list inside a section by id"),
    pytest.param("shots[s01].clip_id", id="a member that is defined and unset, by id"),
    pytest.param("shots[s01].camera.size", id="a member of a member, by id"),
]

NO_PLACES = [
    pytest.param("shots[4]", id="an index one past the end"),
    pytest.param("shots[99].planned_s", id="an index far past the end"),
    pytest.param("shots[-1]", id="a negative index"),
    pytest.param("shots[s99]", id="an id no shot has"),
    pytest.param("shots[0", id="an unclosed index"),
    pytest.param("shots[0]]", id="a stray bracket"),
    pytest.param("shots[0][0]", id="an index into an item that is no list"),
    pytest.param("brief.nonsense", id="a member the section does not define"),
    pytest.param("nothing", id="a section the contract does not define"),
    pytest.param("shots[0].clip_id.value", id="a member below one that is unset"),
    pytest.param("tail.findings[2]", id="a recorded finding there is not"),
    pytest.param("brief.runtime_s.units", id="a member below a number"),
    pytest.param("tail.provenance.profile_revs.nothing", id="a key the mapping lacks"),
    pytest.param("shots..planned_s", id="an empty step"),
    pytest.param(".shots", id="a leading dot"),
    pytest.param("shots.", id="a trailing dot"),
    pytest.param("shot", id="a section name that is almost one"),
    pytest.param("shots.count", id="a method of a list, not a member"),
    pytest.param("package.shots", id="a method of the package, not a member"),
    pytest.param("shots[s99].planned_s", id="an id no item has"),
    pytest.param("shots[S01]", id="an id in another case"),
    pytest.param("shots[b1]", id="the id of an item of another list"),
    pytest.param("shots[s01].clip_id.value", id="a member below one that is unset, by id"),
    pytest.param("shots[s 01]", id="a bracket that is no id"),
]

LINES = [
    pytest.param("harbour-morning.fountain:1", True, id="the first line of the script"),
    pytest.param("harbour-morning.fountain:12", True, id="a line of the script"),
    pytest.param("harbour-morning.fountain:0", False, id="line 0, which no script has"),
    pytest.param("harbour-morning.fountain:", False, id="no line number"),
    pytest.param("harbour-morning.fountain:-3", False, id="a negative line"),
    pytest.param("harbour-morning.fountain:two", False, id="a line written in words"),
    pytest.param("other.fountain:3", False, id="a line of another file"),
    pytest.param(":3", False, id="no file"),
    pytest.param("harbour-morning.fountain", False, id="the file with no line"),
]


@pytest.fixture
def subject(make_subject: MakeSubject) -> Subject:
    return make_subject()


class TestPackagePlaces:
    @pytest.mark.parametrize("path", PLACES)
    def test_a_place_the_package_has_is_found(self, subject: Subject, path: str) -> None:
        assert names_a_place(path, subject.package, subject.script) is True

    @pytest.mark.parametrize("path", NO_PLACES)
    def test_a_path_that_is_no_place_is_refused(self, subject: Subject, path: str) -> None:
        assert names_a_place(path, subject.package, subject.script) is False

    def test_an_item_that_exists_in_a_longer_package_is_found_there_only(
        self, make_subject: MakeSubject
    ) -> None:
        shorter, longer = make_subject(), make_subject(base="kitchen")

        assert (
            names_a_place("narration[0]", shorter.package, shorter.script),
            names_a_place("overlays[1]", shorter.package, shorter.script),
            names_a_place("overlays[1]", longer.package, longer.script),
        ) == (True, False, True)


class TestScriptPlaces:
    @pytest.mark.parametrize(("path", "found"), LINES)
    def test_a_line_is_a_place_of_the_script_the_package_names(
        self, subject: Subject, path: str, found: bool
    ) -> None:
        assert names_a_place(path, subject.package, subject.script) is found

    @pytest.mark.parametrize(
        ("path", "found"),
        [
            pytest.param(
                "drafts/harbour-morning.fountain:4", True, id="the name the package gives"
            ),
            pytest.param("harbour-morning.fountain:4", True, id="the name of the file alone"),
            pytest.param("elsewhere/harbour-morning.fountain:4", False, id="another folder"),
        ],
    )
    def test_a_script_in_a_folder_is_named_by_its_path_or_by_its_file(
        self, make_subject: MakeSubject, path: str, found: bool
    ) -> None:
        subject = make_subject(
            {"script.file": "drafts/harbour-morning.fountain"}, script="INT. HARBOUR - DAWN\n"
        )

        assert names_a_place(path, subject.package, subject.script) is found


class TestBeforeTheScriptAndThePartsAreThere:
    def test_a_place_of_the_package_is_found_without_the_script(self, subject: Subject) -> None:
        assert names_a_place("brief.runtime_s", subject.package, None) is True

    def test_a_path_that_is_no_place_is_refused_without_the_script_too(
        self, subject: Subject
    ) -> None:
        assert names_a_place("brief.nonsense", subject.package, None) is False

    def test_a_line_of_the_script_cannot_be_told_while_the_script_is_not_read(
        self, subject: Subject
    ) -> None:
        with pytest.raises(Unavailable, match="the Fountain script is not read yet"):
            names_a_place("harbour-morning.fountain:3", subject.package, None)

    def test_a_place_in_a_part_not_written_yet_cannot_be_told(self, harbour: Json) -> None:
        package = read_at(cut(harbour, "story"), "story")

        with pytest.raises(Unavailable, match="shots is not written yet"):
            names_a_place("shots[0].action", package, None)

    def test_an_item_in_a_part_not_written_yet_cannot_be_told_by_its_id_either(
        self, harbour: Json
    ) -> None:
        package = read_at(cut(harbour, "story"), "story")

        with pytest.raises(Unavailable, match="shots is not written yet"):
            names_a_place("shots[s01].action", package, None)

    def test_a_place_in_a_part_that_is_written_is_found_in_a_package_that_waits(
        self, harbour: Json
    ) -> None:
        package = read_at(cut(harbour, "story"), "story")

        assert names_a_place("script.beats[1].start_s", package, None) is True

    def test_an_item_of_a_part_that_is_written_is_found_by_its_id_in_a_package_that_waits(
        self, harbour: Json
    ) -> None:
        package = read_at(cut(harbour, "story"), "story")

        assert names_a_place("script.beats[b2].start_s", package, None) is True


class TestInput:
    @pytest.mark.parametrize("path", ["", "   "])
    def test_a_blank_path_is_refused_with_its_name(self, subject: Subject, path: str) -> None:
        with pytest.raises(ValueError, match="the path to look up must be a non-empty text"):
            names_a_place(path, subject.package, subject.script)
