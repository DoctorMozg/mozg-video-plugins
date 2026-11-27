"""The package schema this plugin ships: its first fields and the findings it stores."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from enum import StrEnum
from typing import Any

import pytest
from dramakit.findings import Finding, FixKind, Severity, Status, Waiver, WaiverBy
from dramakit.package_terms import Palette
from jsonschema import Draft202012Validator

Json = dict[str, Any]
Change = Callable[[Json], object]
PackageErrors = Callable[[object], list[str]]

WAIVER = Waiver("The client approved a 7 second scene.", "2026-10-24")
USER_WAIVER = Waiver("The client approved a 7 second scene.", "2026-10-24", WaiverBy.USER)
LOOK = {"id": "fisherman-dry", "outfit": "grey wool jumper, dark trousers"}

FULL = Finding(
    rule="TIM-001",
    tier="structural_invariant",
    severity=Severity.ERROR,
    message="Scene sc1 lasts 7 s but its shots add up to 8 s.",
    quote="scenes[0].duration_s is 7, shots in sc1 add up to 8",
    skill="drama-shots",
    path="scenes[0].duration_s",
    fix_kind=FixKind.MECHANICAL,
    suggested_fix="Set scenes[0].duration_s to 8.",
    status=Status.VERIFIED,
    refs=("sc1", "s01", "s02"),
    waiver=WAIVER,
)

FINDINGS = [
    pytest.param(
        Finding(
            rule="SHT-011",
            tier="craft_default",
            severity=Severity.INFO,
            message="Every shot is planned at the same length.",
            quote="shots[].planned_s is 4, 4, 4, 4",
        ),
        id="only the fields every finding has",
    ),
    pytest.param(FULL, id="every field set"),
    pytest.param(replace(FULL, waiver=USER_WAIVER), id="a waiver of the user"),
    pytest.param(
        Finding(
            rule="SHT-007",
            tier="craft_default",
            severity=Severity.WARNING,
            message="Shot s03 shows two actions.",
            quote="shots[2].action names a step and a push",
            fix_kind=FixKind.CREATIVE,
            status=Status.CONTRADICTED,
        ),
        id="contradicted by the writer",
    ),
]

BAD_FINDINGS = [
    pytest.param(lambda f: f.pop("message"), "tail/findings/0:required", id="no message"),
    pytest.param(lambda f: f.pop("rule"), "tail/findings/0:required", id="no rule"),
    pytest.param(
        lambda f: f.update(color="red"), "tail/findings/0:additionalProperties", id="unknown field"
    ),
    pytest.param(
        lambda f: f.update(severity="fatal"), "tail/findings/0/severity:enum", id="severity"
    ),
    pytest.param(lambda f: f.update(status="maybe"), "tail/findings/0/status:enum", id="status"),
    pytest.param(
        lambda f: f.update(fix_kind="manual"), "tail/findings/0/fix_kind:enum", id="fix kind"
    ),
    pytest.param(lambda f: f.update(refs="s01"), "tail/findings/0/refs:type", id="refs, no list"),
    pytest.param(lambda f: f.update(quote=""), "tail/findings/0/quote:minLength", id="empty quote"),
    pytest.param(
        lambda f: f["waiver"].pop("on"), "tail/findings/0/waiver:required", id="waiver, no day"
    ),
    pytest.param(
        lambda f: f["waiver"].update(on="24 October 2026"),
        "tail/findings/0/waiver/on:pattern",
        id="waiver, day written out",
    ),
    pytest.param(
        lambda f: f["waiver"].update(reason=""),
        "tail/findings/0/waiver/reason:minLength",
        id="waiver, empty reason",
    ),
    pytest.param(
        lambda f: f["waiver"].update(by="the client"),
        "tail/findings/0/waiver/by:enum",
        id="waiver, unknown decider",
    ),
    pytest.param(
        lambda f: f["waiver"].update(reviewer="the client"),
        "tail/findings/0/waiver:additionalProperties",
        id="waiver, unknown field",
    ),
]


class TestSchema:
    def test_it_is_a_valid_draft_2020_12_schema(self, package_schema: Json) -> None:
        assert Draft202012Validator.check_schema(package_schema) is None


class TestSubjectId:
    @pytest.mark.parametrize("subject", ["fisherman", "harbour", "A1", "a.b-c_d", "x" * 128])
    def test_an_asset_may_name_its_subject_by_any_id(
        self, harbour: Json, package_errors: PackageErrors, subject: str
    ) -> None:
        harbour["assets"][0]["subject_id"] = subject

        assert package_errors(harbour) == []

    def test_an_asset_may_show_no_one_in_particular(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        del harbour["assets"][0]["subject_id"]

        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("subject", "keyword"),
        [
            pytest.param("", "pattern", id="empty"),
            pytest.param("two words", "pattern", id="a space"),
            pytest.param("-lead", "pattern", id="starts with a dash"),
            pytest.param("x" * 129, "maxLength", id="too long"),
            pytest.param(7, "type", id="a number"),
            pytest.param(None, "type", id="null"),
        ],
    )
    def test_anything_that_is_no_id_is_refused(
        self, harbour: Json, package_errors: PackageErrors, subject: object, keyword: str
    ) -> None:
        harbour["assets"][0]["subject_id"] = subject

        assert package_errors(harbour) == [f"assets/0/subject_id:{keyword}"]


class TestCausalBeats:
    @pytest.mark.parametrize(
        "beats",
        [
            pytest.param([], id="none declared"),
            pytest.param(["he sets the net"], id="one"),
            pytest.param(["a", "b", "c"], id="three"),
        ],
    )
    def test_a_shot_lists_its_beats_as_phrases(
        self, harbour: Json, package_errors: PackageErrors, beats: list[str]
    ) -> None:
        harbour["shots"][0]["causal_beats"] = beats

        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("beats", "problem"),
        [
            pytest.param("one phrase", "shots/0/causal_beats:type", id="a text, no list"),
            pytest.param(None, "shots/0/causal_beats:type", id="null"),
            pytest.param([""], "shots/0/causal_beats/0:minLength", id="an empty phrase"),
            pytest.param([3], "shots/0/causal_beats/0:type", id="a number"),
        ],
    )
    def test_anything_else_is_refused(
        self, harbour: Json, package_errors: PackageErrors, beats: object, problem: str
    ) -> None:
        harbour["shots"][0]["causal_beats"] = beats

        assert package_errors(harbour) == [problem]


class TestWordless:
    @pytest.mark.parametrize("text_mode", ["visual_first", "balanced"])
    def test_a_wordless_brief_leads_with_the_picture_or_balances_it(
        self, harbour: Json, package_errors: PackageErrors, text_mode: str
    ) -> None:
        harbour["brief"].update(wordless=True, text_mode=text_mode)

        assert package_errors(harbour) == []

    def test_a_wordless_brief_cannot_lead_with_speech(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        harbour["brief"].update(wordless=True, text_mode="speech_first")

        assert package_errors(harbour) == ["brief/text_mode:not"]

    @pytest.mark.parametrize("flag", [{"wordless": False}, {}], ids=["false", "not said"])
    @pytest.mark.parametrize("text_mode", ["visual_first", "balanced", "speech_first"])
    def test_a_brief_that_is_not_wordless_may_use_any_text_mode(
        self, harbour: Json, package_errors: PackageErrors, flag: Json, text_mode: str
    ) -> None:
        harbour["brief"].update(flag, text_mode=text_mode)

        assert package_errors(harbour) == []

    @pytest.mark.parametrize("value", ["yes", "true", 1, 0, None, [], {}])
    def test_the_flag_is_true_or_false_and_nothing_else(
        self, harbour: Json, package_errors: PackageErrors, value: object
    ) -> None:
        harbour["brief"]["wordless"] = value

        assert package_errors(harbour) == ["brief/wordless:type"]


class TestPalette:
    @pytest.mark.parametrize("palette", ["colour", "monochrome"])
    def test_a_brief_may_say_how_coloured_its_pictures_are(
        self, harbour: Json, package_errors: PackageErrors, palette: str
    ) -> None:
        harbour["brief"]["palette"] = palette

        assert package_errors(harbour) == []

    def test_the_schema_lists_the_words_the_package_module_reads(
        self, package_schema: Json
    ) -> None:
        listed = package_schema["$defs"]["brief"]["properties"]["palette"]["enum"]

        assert listed == [member.value for member in Palette]

    def test_a_brief_may_leave_it_out(self, harbour: Json, package_errors: PackageErrors) -> None:
        assert "palette" not in harbour["brief"]
        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        "palette", ["color", "Monochrome", "black and white", "", None, 1, True]
    )
    def test_any_other_word_is_refused(
        self, harbour: Json, package_errors: PackageErrors, palette: object
    ) -> None:
        harbour["brief"]["palette"] = palette

        assert package_errors(harbour) == ["brief/palette:enum"]


class TestInsertSound:
    @pytest.mark.parametrize("sound", ["under", "add", "own", "duck"])
    def test_an_insert_says_what_it_does_to_the_sound_under_it(
        self, harbour: Json, package_errors: PackageErrors, sound: str
    ) -> None:
        harbour["shots"][1].update(insert_over="s01", at_s=0.5, insert_sound=sound)

        assert package_errors(harbour) == []

    @pytest.mark.parametrize("sound", ["mute", "Duck", "lower", "", None, 1])
    def test_any_other_word_is_refused(
        self, harbour: Json, package_errors: PackageErrors, sound: object
    ) -> None:
        harbour["shots"][1].update(insert_over="s01", at_s=0.5, insert_sound=sound)

        assert package_errors(harbour) == ["shots/1/insert_sound:enum"]

    def test_a_shot_that_is_no_insert_cannot_duck_anything(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        harbour["shots"][1]["insert_sound"] = "duck"

        assert package_errors(harbour) == ["shots/1:dependentRequired"]


class TestYoungestViewerAge:
    @pytest.mark.parametrize("age", [0, 1, 12, 99, 4.0], ids=str)
    def test_an_age_in_whole_years_from_zero_is_accepted(
        self, harbour: Json, package_errors: PackageErrors, age: float
    ) -> None:
        harbour["brief"]["youngest_viewer_age"] = age

        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("age", "keyword"),
        [
            pytest.param(-1, "minimum", id="below zero"),
            pytest.param(8.5, "type", id="a fraction"),
            pytest.param("8", "type", id="text"),
            pytest.param(True, "type", id="true"),
            pytest.param(None, "type", id="null"),
            pytest.param([8], "type", id="a list"),
        ],
    )
    def test_anything_else_is_refused(
        self, harbour: Json, package_errors: PackageErrors, age: object, keyword: str
    ) -> None:
        harbour["brief"]["youngest_viewer_age"] = age

        assert package_errors(harbour) == [f"brief/youngest_viewer_age:{keyword}"]


class TestMediaProfiles:
    @pytest.mark.parametrize("member", ["image_profile", "music_profile"])
    @pytest.mark.parametrize("ref", ["nano-banana-pro@1", "eleven_music_v2.5@12", "a@b"])
    def test_a_profile_is_a_name_an_at_sign_and_a_revision(
        self, harbour: Json, package_errors: PackageErrors, member: str, ref: str
    ) -> None:
        harbour["brief"][member] = ref

        assert package_errors(harbour) == []

    @pytest.mark.parametrize("member", ["image_profile", "music_profile"])
    def test_a_brief_may_leave_a_profile_out(
        self, harbour: Json, package_errors: PackageErrors, member: str
    ) -> None:
        del harbour["brief"][member]

        assert package_errors(harbour) == []

    @pytest.mark.parametrize("member", ["image_profile", "music_profile"])
    @pytest.mark.parametrize(
        ("ref", "keyword"),
        [
            pytest.param("nano-banana-pro", "pattern", id="no revision"),
            pytest.param("@1", "pattern", id="no name"),
            pytest.param("name@", "pattern", id="empty revision"),
            pytest.param("name@1@2", "pattern", id="two revisions"),
            pytest.param("na me@1", "pattern", id="a space in the name"),
            pytest.param("", "pattern", id="empty"),
            pytest.param(1, "type", id="a number"),
            pytest.param(None, "type", id="null"),
        ],
    )
    def test_anything_else_is_refused(
        self,
        harbour: Json,
        package_errors: PackageErrors,
        member: str,
        ref: object,
        keyword: str,
    ) -> None:
        harbour["brief"][member] = ref

        assert package_errors(harbour) == [f"brief/{member}:{keyword}"]


class TestAssetFile:
    @pytest.mark.parametrize("file", ["after-photo.jpg", "plates/hero.png", "my photo 2.jpg"])
    def test_a_file_is_a_non_empty_path(
        self, harbour: Json, package_errors: PackageErrors, file: str
    ) -> None:
        harbour["assets"][0]["file"] = file

        assert package_errors(harbour) == []

    def test_an_asset_may_have_no_file(self, harbour: Json, package_errors: PackageErrors) -> None:
        assert "file" not in harbour["assets"][0]
        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("file", "keyword"),
        [
            pytest.param("", "minLength", id="empty"),
            pytest.param(7, "type", id="a number"),
            pytest.param(None, "type", id="null"),
            pytest.param(["a.jpg"], "type", id="a list"),
        ],
    )
    def test_anything_else_is_refused(
        self, harbour: Json, package_errors: PackageErrors, file: object, keyword: str
    ) -> None:
        harbour["assets"][0]["file"] = file

        assert package_errors(harbour) == [f"assets/0/file:{keyword}"]


class TestCueFile:
    @pytest.mark.parametrize("file", ["bed.wav", "audio/morning bed.mp3", "../shared/bed.flac"])
    def test_a_file_is_a_non_empty_path(
        self, harbour: Json, package_errors: PackageErrors, file: str
    ) -> None:
        harbour["audio_cues"][0].update(source="library", file=file)

        assert package_errors(harbour) == []

    def test_a_cue_may_have_no_file(self, harbour: Json, package_errors: PackageErrors) -> None:
        assert "file" not in harbour["audio_cues"][0]
        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("file", "keyword"),
        [
            pytest.param("", "minLength", id="empty"),
            pytest.param(7, "type", id="a number"),
            pytest.param(None, "type", id="null"),
            pytest.param(["bed.wav"], "type", id="a list"),
        ],
    )
    def test_anything_else_is_refused(
        self, harbour: Json, package_errors: PackageErrors, file: object, keyword: str
    ) -> None:
        harbour["audio_cues"][0]["file"] = file

        assert package_errors(harbour) == [f"audio_cues/0/file:{keyword}"]


class TestBuild:
    def test_a_character_may_carry_a_build_anchor(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        harbour["characters"][0]["identity_anchors"]["build"] = "a head taller than the bollards"

        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("build", "keyword"),
        [pytest.param("", "minLength", id="empty"), pytest.param(180, "type", id="a number")],
    )
    def test_anything_but_text_is_refused(
        self, harbour: Json, package_errors: PackageErrors, build: object, keyword: str
    ) -> None:
        harbour["characters"][0]["identity_anchors"]["build"] = build

        assert package_errors(harbour) == [f"characters/0/identity_anchors/build:{keyword}"]


class TestLooks:
    def test_a_character_may_list_looks_and_a_shot_may_name_one(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        town = {**LOOK, "id": "fisherman-town", "hair": "combed back, no cap"}
        harbour["characters"][0]["looks"] = [LOOK, town]
        harbour["shots"][1]["looks"] = ["fisherman-dry"]

        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("change", "problem"),
        [
            pytest.param(lambda look: look.pop("outfit"), "0:required", id="no outfit"),
            pytest.param(lambda look: look.pop("id"), "0:required", id="no id"),
            pytest.param(
                lambda look: look.update(name="dry"), "0:additionalProperties", id="unknown field"
            ),
            pytest.param(lambda look: look.update(hair=""), "0/hair:minLength", id="empty hair"),
            pytest.param(lambda look: look.update(id="dry look"), "0/id:pattern", id="not an id"),
        ],
    )
    def test_a_malformed_look_is_refused(
        self, harbour: Json, package_errors: PackageErrors, change: Change, problem: str
    ) -> None:
        look = dict(LOOK)
        change(look)
        harbour["characters"][0]["looks"] = [look]

        assert package_errors(harbour) == [f"characters/0/looks/{problem}"]

    @pytest.mark.parametrize(
        ("looks", "keyword"),
        [
            pytest.param(["fisherman-dry", "fisherman-dry"], "uniqueItems", id="named twice"),
            pytest.param("fisherman-dry", "type", id="not a list"),
        ],
    )
    def test_a_shot_names_each_look_once_in_a_list(
        self, harbour: Json, package_errors: PackageErrors, looks: object, keyword: str
    ) -> None:
        harbour["shots"][1]["looks"] = looks

        assert package_errors(harbour) == [f"shots/1/looks:{keyword}"]


class TestSceneHasNoTransition:
    @pytest.mark.parametrize("transition", ["cut", "continuous"])
    def test_a_scene_that_names_one_is_refused(
        self, harbour: Json, package_errors: PackageErrors, transition: str
    ) -> None:
        harbour["scenes"][1]["transition"] = transition

        assert package_errors(harbour) == ["scenes/1:additionalProperties"]

    def test_the_first_shot_of_a_scene_may_carry_the_joint(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        assert harbour["shots"][2]["transition"] == "continuous"
        assert package_errors(harbour) == []


class TestFindingFields:
    @pytest.mark.parametrize(
        ("field", "members"),
        [("severity", Severity), ("status", Status), ("fix_kind", FixKind)],
    )
    def test_the_schema_lists_the_words_the_findings_module_writes(
        self, package_schema: Json, field: str, members: type[StrEnum]
    ) -> None:
        listed = package_schema["$defs"]["finding"]["properties"][field]["enum"]

        assert set(listed) == {member.value for member in members}

    @pytest.mark.parametrize("finding", FINDINGS)
    def test_a_finding_the_findings_module_writes_fits_the_package(
        self, harbour: Json, package_errors: PackageErrors, finding: Finding
    ) -> None:
        harbour["tail"]["findings"] = [finding.as_dict()]

        assert package_errors(harbour) == []

    def test_a_finding_needs_only_a_rule_and_a_message(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        harbour["tail"]["findings"] = [{"rule": "SHT-011", "message": "Lengths do not vary."}]

        assert package_errors(harbour) == []

    @pytest.mark.parametrize(("change", "problem"), BAD_FINDINGS)
    def test_a_malformed_finding_is_refused(
        self, harbour: Json, package_errors: PackageErrors, change: Change, problem: str
    ) -> None:
        finding = FULL.as_dict()
        change(finding)
        harbour["tail"]["findings"] = [finding]

        assert package_errors(harbour) == [problem]


class TestWaiverDecider:
    def test_the_schema_lists_the_words_the_findings_module_writes(
        self, package_schema: Json
    ) -> None:
        listed = package_schema["$defs"]["finding"]["properties"]["waiver"]["properties"]["by"][
            "enum"
        ]

        assert listed == [member.value for member in WaiverBy]

    def test_a_waiver_the_findings_module_writes_names_its_decider_unless_it_is_an_agent(
        self,
    ) -> None:
        assert (WAIVER.as_dict(), USER_WAIVER.as_dict()) == (
            {"reason": WAIVER.reason, "on": "2026-10-24"},
            {"reason": WAIVER.reason, "on": "2026-10-24", "by": "user"},
        )

    def test_a_waiver_that_names_nobody_is_the_waiver_of_an_agent(self) -> None:
        assert WAIVER.by is WaiverBy.AGENT

    @pytest.mark.parametrize("by", ["user", "agent", None, 3])
    def test_a_decider_that_is_no_member_is_refused(self, by: object) -> None:
        with pytest.raises(ValueError, match=r"the decider of a waiver must be WaiverBy\.USER"):
            Waiver("The client approved it.", "2026-10-24", by)  # type: ignore[arg-type]

    @pytest.mark.parametrize("by", ["user", "agent"])
    def test_a_waiver_says_who_took_the_decision(
        self, harbour: Json, package_errors: PackageErrors, by: str
    ) -> None:
        harbour["tail"]["findings"][0]["waiver"]["by"] = by

        assert package_errors(harbour) == []

    def test_a_waiver_of_a_package_from_before_it_has_none(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        assert "by" not in harbour["tail"]["findings"][0]["waiver"]
        assert package_errors(harbour) == []

    @pytest.mark.parametrize("by", ["User", "reviewer", "", None, 1])
    def test_anyone_else_is_refused(
        self, harbour: Json, package_errors: PackageErrors, by: object
    ) -> None:
        harbour["tail"]["findings"][0]["waiver"]["by"] = by

        assert package_errors(harbour) == ["tail/findings/0/waiver/by:enum"]
