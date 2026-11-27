"""Reading a package that is still being written: what a stage insists on, and what waits."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import FrozenInstanceError, fields
from operator import attrgetter

import pytest
from document_edits import Json, edited
from dramakit.errors import PackageError
from dramakit.package import Package, Provenance, ScriptMap, Tail
from dramakit.package_loader import read_package
from dramakit.package_staged import held_back, is_written, with_stand_ins
from dramakit.stages import needs_through, stage_named
from dramakit.subject import Unavailable
from stage_docs import (
    CAST_PARTS,
    NEVER_NEEDED,
    SKILLS,
    STAGE_NAMES,
    WRITES,
    cut,
    read_at,
    without,
    written_after,
    written_through,
)

SOURCE = "the package"
BASES = ["harbour", "kitchen"]
# What a refusal adds for the one part that a command writes, by the path of the part.
FILLED_BY = {"tail.provenance": " with `dramakit package seal`"}

MakeDocument = Callable[..., Json]
MakePackage = Callable[..., Package]


def label(stage: str) -> str:
    return f"the stage {stage} (skill {SKILLS[stage]})"


def parts_of(base: str) -> list[tuple[str, str]]:
    """Each (stage, path) a package of this kind must hold for the stage to count as written."""
    skipped = {*NEVER_NEEDED, *(CAST_PARTS if base == "kitchen" else ("footage",))}
    return [
        (stage, path) for stage, paths in WRITES.items() for path in paths if path not in skipped
    ]


def written_members(section: Package | ScriptMap | Tail) -> dict[str, object]:
    """The members of a section that can be read, leaving out the sections nested in a package."""
    waiting = getattr(section, "unwritten", {})
    return {
        member.name: getattr(section, member.name)
        for member in fields(section)
        if member.name not in waiting and member.name not in {"script", "tail"}
    }


class TestACutExampleReadsAtItsStage:
    @pytest.mark.parametrize("stage", STAGE_NAMES)
    @pytest.mark.parametrize("base", BASES)
    def test_what_is_written_reads_as_in_the_whole_package(
        self, make_document: MakeDocument, make_package: MakePackage, base: str, stage: str
    ) -> None:
        whole = make_package(base=base)

        staged = read_at(cut(make_document(base=base), stage), stage)

        for read, original in (
            (staged, whole),
            (staged.script, whole.script),
            (staged.tail, whole.tail),
        ):
            assert written_members(read) == {
                name: getattr(original, name) for name in written_members(read)
            }

    @pytest.mark.parametrize("base", BASES)
    def test_the_last_stage_reads_the_whole_package_as_it_is(
        self, make_document: MakeDocument, make_package: MakePackage, base: str
    ) -> None:
        staged = read_at(make_document(base=base), "package")

        assert staged == make_package(base=base)
        assert not hasattr(staged, "unwritten")

    @pytest.mark.parametrize("base", BASES)
    def test_the_findings_of_a_reviewer_are_there_at_every_stage(
        self, make_document: MakeDocument, make_package: MakePackage, base: str
    ) -> None:
        for stage in STAGE_NAMES:
            staged = read_at(cut(make_document(base=base), stage), stage)

            assert staged.tail.findings == make_package(base=base).tail.findings


class TestWhatWaitsRefusesAReadWithTheReason:
    @pytest.mark.parametrize(
        ("stage", "read", "path", "writer"),
        [
            ("brief", "script.beats", "script.beats", "story"),
            ("story", "characters", "characters", "bible"),
            ("bible", "script.file", "script.file", "script"),
            ("script", "scenes", "scenes", "shots"),
            ("shots", "narration", "narration", "audio"),
            ("audio", "tail.provenance", "tail.provenance", "package"),
        ],
    )
    def test_a_member_of_a_later_stage_cannot_be_read(
        self, make_document: MakeDocument, stage: str, read: str, path: str, writer: str
    ) -> None:
        package = read_at(cut(make_document(), stage), stage)

        with pytest.raises(Unavailable) as caught:
            attrgetter(read)(package)

        assert str(caught.value) == f"{path} is not written yet: {label(writer)} writes it"

    def test_a_lookup_that_walks_a_member_not_written_cannot_be_made(
        self, make_document: MakeDocument
    ) -> None:
        package = read_at(cut(make_document(), "brief"), "brief")

        with pytest.raises(Unavailable, match=r"script\.beats is not written yet"):
            package.beat("B1")

    def test_a_member_of_an_earlier_stage_reads_as_it_always_does(
        self, make_document: MakeDocument, make_package: MakePackage
    ) -> None:
        package = read_at(cut(make_document(), "story"), "story")

        assert package.beat("B1") == make_package().beat("B1")

    def test_a_package_that_waits_prints_without_reading_what_waits(
        self, make_document: MakeDocument
    ) -> None:
        package = read_at(cut(make_document(), "brief"), "brief")

        assert "not written yet" in repr(package)
        assert "shots" in repr(package)


class TestWhatAStageInsistsOn:
    @pytest.mark.parametrize(
        ("base", "stage", "path"),
        [(base, stage, path) for base in BASES for stage, path in parts_of(base)],
    )
    def test_a_stage_refuses_a_package_without_one_of_its_own_parts(
        self, make_document: MakeDocument, base: str, stage: str, path: str
    ) -> None:
        document = without(cut(make_document(base=base), stage), path)

        with pytest.raises(PackageError) as caught:
            read_at(document, stage)

        assert str(caught.value) == (
            f"{SOURCE}: {path} is missing: {label(stage)} writes it{FILLED_BY.get(path, '')}"
        )

    def test_a_part_of_an_earlier_stage_names_that_stage_not_the_one_asked_for(
        self, make_document: MakeDocument
    ) -> None:
        document = without(cut(make_document(), "shots"), "script.beats")

        with pytest.raises(PackageError, match=r"script\.beats is missing: the stage story"):
            read_at(document, "shots")

    def test_a_part_that_is_null_counts_as_missing(self, make_document: MakeDocument) -> None:
        document = edited(cut(make_document(), "shots"), {"shots": None})

        with pytest.raises(PackageError, match="shots is missing: the stage shots"):
            read_at(document, "shots")

    def test_an_empty_list_is_a_part_that_is_written(self, make_document: MakeDocument) -> None:
        document = edited(cut(make_document(), "audio"), {"overlays": []})

        assert read_at(document, "audio").overlays == ()

    def test_the_word_count_may_stay_unset_once_the_script_is_written(
        self, make_document: MakeDocument
    ) -> None:
        document = without(cut(make_document(), "script"), "script.words")

        assert read_at(document, "script").script.words is None

    def test_the_word_count_waits_for_the_script_stage(self, make_document: MakeDocument) -> None:
        package = read_at(cut(make_document(), "story"), "story")

        with pytest.raises(Unavailable, match=r"script\.words is not written yet"):
            package.script.words  # noqa: B018

    def test_a_package_with_no_brief_is_refused_with_the_stage_that_writes_it(self) -> None:
        document = {"contract_version": "0.1.0", "package_id": "empty"}

        with pytest.raises(PackageError, match="brief is missing: the stage brief"):
            read_at(document, "brief")

    def test_a_brief_without_a_mode_is_refused_as_it_is_for_a_whole_package(
        self, make_document: MakeDocument
    ) -> None:
        document = edited(cut(make_document(), "brief"), {"brief.mode": None})

        with pytest.raises(PackageError, match=r"brief\.mode is missing"):
            read_at(document, "brief")

    def test_a_path_that_is_no_part_cannot_be_insisted_on(
        self, make_document: MakeDocument
    ) -> None:
        with pytest.raises(ValueError, match="'shot' is no part a stage writes"):
            read_package(make_document(), SOURCE, needs=frozenset({"shot"}))


class TestAPartThatACommandFills:
    @pytest.mark.parametrize(
        "empty",
        [
            pytest.param({}, id="an empty object"),
            pytest.param({"input_hashes": {}, "tool_versions": {}}, id="members with nothing"),
            pytest.param({"doctrine_hash": None, "profile_revs": None}, id="members that are null"),
        ],
    )
    def test_an_empty_object_is_missing_where_the_stage_needs_it(
        self, make_document: MakeDocument, empty: Json
    ) -> None:
        document = edited(make_document(), {"tail.provenance": empty})

        with pytest.raises(PackageError) as caught:
            read_at(document, "package")

        assert str(caught.value) == (
            f"{SOURCE}: tail.provenance is missing: {label('package')} writes it "
            "with `dramakit package seal`"
        )

    @pytest.mark.parametrize("stage", STAGE_NAMES[:-1])
    def test_an_empty_object_waits_at_the_stages_before_the_one_that_writes_it(
        self, make_document: MakeDocument, stage: str
    ) -> None:
        document = edited(
            cut(make_document(), stage, keep=("tail.provenance",)), {"tail.provenance": {}}
        )

        package = read_at(document, stage)

        with pytest.raises(Unavailable, match=r"tail\.provenance is not written yet"):
            package.tail.provenance  # noqa: B018

    @pytest.mark.parametrize(
        "filled",
        [
            pytest.param({"doctrine_hash": "a" * 64}, id="the doctrine hash"),
            pytest.param({"profile_revs": {"voice_profile": "v@1"}}, id="a profile revision"),
            pytest.param({"tool_versions": {"dramakit": "0.1.0"}}, id="a tool version"),
            pytest.param({"input_hashes": {"script": "a" * 64}}, id="an input hash"),
        ],
    )
    def test_one_member_with_something_in_it_is_enough(
        self, make_document: MakeDocument, filled: Json
    ) -> None:
        document = edited(make_document(), {"tail.provenance": filled})

        assert is_written(read_at(document, "package").tail, "provenance")

    def test_a_whole_package_reads_an_empty_provenance_as_before(
        self, make_document: MakeDocument
    ) -> None:
        package = read_package(edited(make_document(), {"tail.provenance": {}}), SOURCE)

        assert package.tail.provenance == Provenance()

    def test_an_empty_list_of_another_part_is_still_written(
        self, make_document: MakeDocument
    ) -> None:
        document = edited(make_document(), {"overlays": [], "narration": []})

        assert read_at(document, "package").narration == ()


class TestAPartThatIsThereIsNeverIgnored:
    def test_a_later_part_that_is_there_reads_as_usual(
        self, make_document: MakeDocument, make_package: MakePackage
    ) -> None:
        document = cut(make_document(), "brief", keep=("shots",))

        package = read_at(document, "brief")

        assert package.shots == make_package().shots
        with pytest.raises(Unavailable, match="narration is not written yet"):
            package.narration  # noqa: B018

    @pytest.mark.parametrize("stage", ["brief", "story", "bible", "script"])
    def test_a_later_part_of_the_wrong_type_fails_as_it_does_for_a_whole_package(
        self, make_document: MakeDocument, stage: str
    ) -> None:
        document = edited(cut(make_document(), stage), {"shots": "none yet"})

        with pytest.raises(PackageError, match="shots must be a list, got"):
            read_at(document, stage)

    def test_a_later_part_with_a_bad_member_fails_where_the_whole_package_does(
        self, make_document: MakeDocument
    ) -> None:
        document = cut(edited(make_document(), {"scenes[0].id": 3}), "brief", keep=("scenes",))

        with pytest.raises(PackageError, match=r"scenes\[0\]\.id must be text"):
            read_at(document, "brief")

    def test_a_script_of_the_wrong_type_fails_before_any_stage_is_judged(
        self, make_document: MakeDocument
    ) -> None:
        document = edited(cut(make_document(), "brief"), {"script": 7})

        with pytest.raises(PackageError, match="script must be an object"):
            read_at(document, "brief")


class TestTheModeDecidesWhatIsWritten:
    def test_a_footage_package_needs_no_cast_at_the_bible_stage(
        self, make_document: MakeDocument
    ) -> None:
        document = cut(make_document(base="kitchen"), "bible")

        package = read_at(document, "bible")

        assert [package.characters, package.locations, package.props] == [(), (), ()]

    def test_the_cast_of_a_footage_package_waits_for_the_bible_stage_too(
        self, make_document: MakeDocument
    ) -> None:
        # An empty cast read early would stand in for assets the stage may still write.
        package = read_at(cut(make_document(base="kitchen"), "story"), "story")

        with pytest.raises(Unavailable, match="characters is not written yet"):
            package.characters  # noqa: B018

    def test_the_cast_of_a_generated_package_waits_for_the_bible(
        self, make_document: MakeDocument
    ) -> None:
        package = read_at(cut(make_document(), "story"), "story")

        with pytest.raises(Unavailable, match="characters is not written yet"):
            package.characters  # noqa: B018

    def test_the_clips_belong_to_the_first_stage_of_a_footage_package(
        self, make_document: MakeDocument
    ) -> None:
        document = without(cut(make_document(base="kitchen"), "brief"), "footage")

        with pytest.raises(PackageError, match="footage is missing: the stage brief"):
            read_at(document, "brief")

    def test_a_generated_package_has_no_clips_to_write(self, make_document: MakeDocument) -> None:
        package = read_at(cut(make_document(), "brief"), "brief")

        assert package.footage == ()

    def test_a_mixed_package_is_written_with_both_the_cast_and_the_clips(
        self, make_document: MakeDocument
    ) -> None:
        document = edited(cut(make_document(), "brief"), {"brief.mode": "mixed"})

        with pytest.raises(PackageError, match="footage is missing: the stage brief"):
            read_at(document, "brief")


class TestAWholePackageIsReadAsBefore:
    @pytest.mark.parametrize("stage", ["brief", "story", "bible", "script", "shots", "audio"])
    def test_a_package_short_of_a_stage_is_refused_without_needs(
        self, make_document: MakeDocument, stage: str
    ) -> None:
        document = cut(make_document(), stage)

        with pytest.raises(PackageError, match=r"(script\.format|tail\.provenance) is missing"):
            read_package(document, SOURCE)

    def test_a_package_without_a_tail_is_refused_without_needs(
        self, make_document: MakeDocument
    ) -> None:
        with pytest.raises(PackageError, match="tail is missing"):
            read_package(without(make_document(), "tail"), SOURCE)


class TestStandIns:
    def test_a_list_and_a_list_of_the_script_not_written_yet_read_as_empty(
        self, make_document: MakeDocument
    ) -> None:
        staged = read_package(
            cut(make_document(), "brief"), SOURCE, needs=needs_through(stage_named("brief"))
        )

        shown = with_stand_ins(staged, ("shots", "script.beats", "brief"))

        assert (shown.shots, shown.script.beats, shown.brief) == ((), (), staged.brief)
        assert (is_written(shown, "shots"), is_written(shown.script, "beats")) == (True, True)
        with pytest.raises(Unavailable):
            _ = shown.narration

    def test_a_package_with_everything_written_is_given_back_as_it_is(
        self, make_package: MakePackage
    ) -> None:
        package = make_package()

        assert with_stand_ins(package, ("shots", "script.beats")) is package


class TestHoldingMembersBack:
    def test_a_section_with_nothing_to_hold_back_is_given_back_as_it_is(
        self, make_package: MakePackage
    ) -> None:
        package = make_package()

        assert held_back(package, {}) is package

    @pytest.mark.parametrize("section", ["script", "tail"])
    def test_the_sections_of_a_package_can_be_held_back_too(
        self, make_package: MakePackage, section: str
    ) -> None:
        part = getattr(make_package(), section)
        member = fields(part)[0].name

        held = held_back(part, {member: "not yet"})

        assert isinstance(held, ScriptMap | Tail)
        with pytest.raises(Unavailable, match="not yet"):
            getattr(held, member)

    def test_the_members_that_are_not_held_back_read_as_they_did(
        self, make_package: MakePackage
    ) -> None:
        package = make_package()

        held = held_back(package, {"shots": "later"})

        assert (held.brief, held.scenes) == (package.brief, package.scenes)

    def test_the_section_given_is_not_changed(self, make_package: MakePackage) -> None:
        package = make_package()

        held_back(package, {"shots": "later"})

        assert package.shots

    def test_a_held_back_section_is_still_a_package(self, make_package: MakePackage) -> None:
        assert isinstance(held_back(make_package(), {"shots": "later"}), Package)

    def test_a_held_back_section_cannot_be_changed(self, make_package: MakePackage) -> None:
        held = held_back(make_package(), {"shots": "later"})

        with pytest.raises(FrozenInstanceError):
            held.package_id = "other"  # type: ignore[misc]

    def test_the_lookups_of_a_package_stop_at_a_member_held_back(
        self, make_package: MakePackage
    ) -> None:
        held = held_back(make_package(), {"shots": "shots wait"})

        with pytest.raises(Unavailable, match="shots wait"):
            held.in_play_order()

    def test_a_member_the_section_does_not_have_is_refused(self, make_package: MakePackage) -> None:
        with pytest.raises(ValueError, match="Package has no member 'shot' to hold back"):
            held_back(make_package(), {"shot": "later"})

    def test_something_that_is_no_section_is_refused(self, make_package: MakePackage) -> None:
        shot = make_package().shots[0]

        with pytest.raises(ValueError, match="a Shot has no form that holds members back"):
            held_back(shot, {"action": "later"})  # type: ignore[type-var]


class TestAskingWhetherAMemberIsWritten:
    def test_every_member_of_a_whole_package_is_written(self, make_package: MakePackage) -> None:
        package = make_package()

        assert all(is_written(package, each.name) for each in fields(package))

    def test_a_member_held_back_is_not_written_and_the_others_are(
        self, make_package: MakePackage
    ) -> None:
        held = held_back(make_package(), {"shots": "later"})

        assert (is_written(held, "shots"), is_written(held, "scenes")) == (False, True)

    def test_the_question_does_not_read_the_member(self, make_package: MakePackage) -> None:
        held = held_back(make_package(), {"shots": "later"})

        assert not is_written(held, "shots")

    def test_a_section_of_a_package_is_asked_the_same_way(self, make_package: MakePackage) -> None:
        tail = held_back(make_package().tail, {"provenance": "later"})

        assert (is_written(tail, "provenance"), is_written(tail, "findings")) == (False, True)

    def test_a_member_the_section_does_not_have_is_refused(self, make_package: MakePackage) -> None:
        with pytest.raises(ValueError, match="Package has no member 'shot'"):
            is_written(make_package(), "shot")

    @pytest.mark.parametrize("thing", ["package", None, Package])
    def test_something_that_is_no_section_is_refused(self, thing: object) -> None:
        with pytest.raises(ValueError, match="is not a package or a section of one"):
            is_written(thing, "shots")


def test_the_helpers_of_these_tests_count_the_parts_of_a_stage_as_the_code_does() -> None:
    for stage in STAGE_NAMES:
        assert set(written_through(stage)) == needs_through(stage_named(stage))
        assert not set(written_after(stage)) & needs_through(stage_named(stage))
