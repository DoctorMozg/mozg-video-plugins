"""The questions of the brief that have no answer yet, for the family and mode of the brief."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import fields
from typing import cast

import pytest
from document_edits import Json
from dramakit.brief_missing import EXEMPTIONS, Completeness, brief_member, completeness, is_blank
from dramakit.errors import PackageError
from dramakit.package import Brief
from dramakit.package_terms import Palette
from dramakit.rules import Mode
from fixtures_package import MakeDocument, MakePackage

Complete = Callable[..., Completeness]

# The four answers that the harbour example leaves out.
LEFT_OPEN: Json = {
    "brief.wordless": False,
    "brief.youngest_viewer_age": 18,
    "brief.palette": "colour",
    "brief.style_family": "live_action",
}
INPUTS = ["source_script", "song"]
REASONS = {each.field: each.reason for each in EXEMPTIONS}


@pytest.fixture
def complete(make_document: MakeDocument, make_package: MakePackage) -> Complete:
    """The completeness of the example brief after edits to the document, harbour or kitchen."""

    def run(edits: Mapping[str, object] | None = None, *, base: str = "harbour") -> Completeness:
        document = make_document(edits, base=base)
        package = make_package(edits, base=base)
        return completeness(package.package_id, package.brief, document["brief"])

    return run


class TestTheAskOfAnAd:
    def test_an_ad_is_asked_its_call_to_action_and_brand(self, complete: Complete) -> None:
        report = complete({"brief.family": "ad"})

        assert {"call_to_action", "brand"} <= set(report.missing)
        assert {"legal", "versions", "aspects"} <= {each.field for each in report.not_asked}

    def test_an_ad_that_names_them_has_them_answered(self, complete: Complete) -> None:
        edits = {
            "brief.family": "ad",
            "brief.call_to_action": {"text": "Book a table"},
            "brief.brand": {"name": "Harbour Cafe"},
        }

        assert {"call_to_action", "brand"} <= set(complete(edits).answered)


class TestAnswers:
    def test_a_brief_with_every_answer_has_nothing_missing(self, complete: Complete) -> None:
        report = complete(LEFT_OPEN)

        assert report.missing == ()
        assert report.explained == ()

    def test_the_questions_the_example_leaves_open_are_named(self, complete: Complete) -> None:
        assert complete().missing == ("youngest_viewer_age", "palette", "style_family", "wordless")

    @pytest.mark.parametrize("family", ["narrative", "social", "ad", "explainer", "music-video"])
    def test_the_inserts_question_is_asked_of_every_family(
        self, complete: Complete, family: str
    ) -> None:
        report = complete({"brief.family": family, "brief.inserts": None})

        assert "inserts" in report.missing

    def test_the_inserts_question_is_asked_of_footage_too(self, complete: Complete) -> None:
        assert "inserts" in complete({"brief.inserts": None}, base="kitchen").missing

    def test_the_fields_come_in_the_order_of_the_contract(self, complete: Complete) -> None:
        report = complete({"brief.audience": None, "brief.tone": None})

        assert report.missing == (
            "audience",
            "youngest_viewer_age",
            "tone",
            "palette",
            "style_family",
            "wordless",
        )

    @pytest.mark.parametrize(
        ("name", "blank"),
        [("audience", None), ("audience", ""), ("audience", "   "), ("claims", [])],
    )
    def test_nothing_written_is_no_answer(
        self, complete: Complete, name: str, blank: object
    ) -> None:
        assert name in complete({f"brief.{name}": blank}).missing

    @pytest.mark.parametrize(
        ("name", "value"),
        [("wordless", False), ("youngest_viewer_age", 0), ("runtime_s", 30)],
    )
    def test_false_and_zero_are_answers(self, complete: Complete, name: str, value: object) -> None:
        assert name in complete({f"brief.{name}": value}).answered

    def test_a_field_missing_from_the_file_is_missing_though_the_model_has_a_default(
        self, complete: Complete
    ) -> None:
        assert "wordless" in complete().missing
        assert "wordless" not in complete({"brief.wordless": True}).missing

    def test_the_questions_asked_are_all_the_fields_but_the_ones_not_asked(
        self, complete: Complete
    ) -> None:
        report = complete(LEFT_OPEN)

        assert report.asked == len(fields(Brief)) - len(report.not_asked)
        assert report.asked == len(report.answered) + len(report.explained) + len(report.missing)


class TestRecordedReasons:
    @pytest.mark.parametrize(
        "entry",
        [
            "audience: [BRIEF GAP: the user named none]",
            "audience: left out, the user named none",
            " audience : spaced",
            "audience:no space after the colon",
        ],
    )
    def test_an_assumption_that_starts_with_the_name_and_a_colon_explains_the_field(
        self, complete: Complete, entry: str
    ) -> None:
        report = complete({"brief.audience": None, "brief.assumptions": [entry]})

        assert "audience" in report.explained
        assert "audience" not in report.missing

    @pytest.mark.parametrize(
        "entry",
        [
            "audience unknown",
            "audiences: plural",
            "audience_size: a number",
            "the audience: later",
            "tone: audience is named here",
        ],
    )
    def test_an_assumption_that_does_not_start_with_exactly_the_name_explains_nothing(
        self, complete: Complete, entry: str
    ) -> None:
        report = complete({"brief.audience": None, "brief.assumptions": [entry]})

        assert "audience" in report.missing

    def test_a_value_counts_before_a_reason(self, complete: Complete) -> None:
        report = complete({"brief.assumptions": ["audience: also written here"]})

        assert "audience" in report.answered
        assert "audience" not in report.explained

    def test_the_assumptions_field_itself_is_missing_when_there_are_none(
        self, complete: Complete
    ) -> None:
        assert "assumptions" in complete({"brief.assumptions": []}).missing


class TestFamilyAndMode:
    def test_a_generated_brief_is_asked_about_its_look_and_its_generator(
        self, complete: Complete
    ) -> None:
        report = complete({"brief.style_line": None, "brief.generator_profile": None})

        assert {"style_line", "palette", "style_family", "generator_profile"} <= set(report.missing)

    @pytest.mark.parametrize(
        "name", ["style_line", "palette", "style_family", "generator_profile", "image_profile"]
    )
    def test_a_footage_brief_is_not_asked_what_only_a_generated_piece_has(
        self, complete: Complete, name: str
    ) -> None:
        report = complete(base="kitchen")

        assert name not in report.missing
        assert name in {each.field for each in report.not_asked}

    def test_a_footage_brief_is_still_asked_what_every_brief_is_asked(
        self, complete: Complete
    ) -> None:
        assert {"audience", "youngest_viewer_age", "wordless", "disclosure"} <= set(
            complete(base="kitchen").missing
        )

    def test_a_mixed_brief_is_asked_like_a_generated_one(
        self, complete: Complete, make_package: MakePackage
    ) -> None:
        report = complete({"brief.mode": "mixed", "brief.style_line": None})

        assert report.mode is Mode.MIXED
        assert {"style_line", "palette", "style_family"} <= set(report.missing)

    def test_a_wordless_piece_is_not_asked_for_a_voice(self, complete: Complete) -> None:
        report = complete({"brief.wordless": True, "brief.voice_profile": None})

        assert "voice_profile" not in report.missing
        assert "voice_profile" in {each.field for each in report.not_asked}

    @pytest.mark.parametrize("wordless", [False, None])
    def test_a_piece_that_may_speak_is_asked_for_a_voice(
        self, complete: Complete, wordless: bool | None
    ) -> None:
        report = complete({"brief.wordless": wordless, "brief.voice_profile": None})

        assert "voice_profile" in report.missing

    @pytest.mark.parametrize("name", INPUTS)
    @pytest.mark.parametrize("family", ["social", "music-video"])
    def test_the_script_and_the_song_a_user_brings_are_never_questions(
        self, complete: Complete, name: str, family: str
    ) -> None:
        report = complete({"brief.family": family})

        assert name not in report.missing
        assert name in {each.field for each in report.not_asked}

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("song", {"file": "song.mp3", "length_s": 16}),
            ("source_script", {"file": "s.fountain", "sha256": "a" * 64}),
        ],
    )
    def test_an_input_the_user_did_bring_is_an_answer_and_not_a_skipped_question(
        self, complete: Complete, name: str, value: Json
    ) -> None:
        report = complete({f"brief.{name}": value})

        assert name in report.answered
        assert name not in {each.field for each in report.not_asked}

    def test_the_palette_is_asked_though_the_model_reads_colour_when_it_is_left_out(
        self, complete: Complete, make_package: MakePackage
    ) -> None:
        assert make_package().brief.palette is Palette.COLOUR
        assert "palette" in complete().missing

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    @pytest.mark.parametrize("palette", ["colour", "monochrome"])
    def test_a_palette_the_brief_does_state_is_an_answer_and_not_a_skipped_question(
        self, complete: Complete, palette: str, base: str
    ) -> None:
        report = complete({"brief.palette": palette}, base=base)

        assert "palette" in report.answered
        assert "palette" not in {each.field for each in report.not_asked}

    def test_a_reason_recorded_for_an_unasked_field_still_counts_as_one(
        self, complete: Complete
    ) -> None:
        report = complete({"brief.assumptions": ["song: none, the piece is not a music video"]})

        assert "song" in report.explained
        assert "song" not in {each.field for each in report.not_asked}

    @pytest.mark.parametrize("family", ["social", "music-video"])
    def test_the_register_is_never_a_question_but_a_stated_one_is_an_answer(
        self, complete: Complete, family: str
    ) -> None:
        unstated = complete({"brief.family": family})
        stated = complete({"brief.family": family, "brief.register": "wry"})

        assert "register" in {each.field for each in unstated.not_asked}
        assert ("register" in stated.answered, unstated.missing) == (True, stated.missing)

    def test_every_exemption_names_a_field_of_the_brief(self) -> None:
        assert {each.field for each in EXEMPTIONS} <= {field.name for field in fields(Brief)}

    def test_every_exemption_gives_its_reason(self) -> None:
        assert all(each.reason.strip() for each in EXEMPTIONS)


class TestAnswer:
    def test_the_text_names_the_brief_and_each_open_question(self, complete: Complete) -> None:
        assert complete().text().splitlines() == [
            "harbour-morning (social, generated): 24 of 28 questions answered",
            "missing: youngest_viewer_age",
            "missing: palette",
            "missing: style_family",
            "missing: wordless",
            "answer each in brief, or add an assumptions entry that starts with its name "
            "and a colon",
            "not asked: keywords (the user names search words only when they want the upload "
            "text to use any)",
            "not asked: register (chosen only when the tone fits one of the five registers)",
            "not asked: source_script (an input the user brings, read by SCR-035 when it is there)",
            "not asked: song (an input the user brings, which PKG-012 asks of a music video)",
            "not asked: allowances (the user's words ask for a brand, a likeness, a vehicle "
            "or a lyric image only sometimes)",
            "not asked: series (written by dramakit series open on an episode of a series)",
            "not asked: call_to_action (only an ad asks the viewer for an action)",
            "not asked: legal (the user brings legal lines only when the ad needs them)",
            "not asked: brand (only an ad shows a brand kit)",
            "not asked: versions (the user asks for cut-downs only sometimes)",
            "not asked: aspects (the user asks for other aspect ratios only sometimes)",
        ]

    def test_a_brief_with_nothing_open_says_so_and_gives_no_advice(
        self, complete: Complete
    ) -> None:
        lines = complete(LEFT_OPEN).text().splitlines()

        assert lines[0] == "harbour-morning (social, generated): 28 of 28 questions answered"
        assert not any(line.startswith(("missing", "answer each")) for line in lines)

    def test_the_document_lists_every_field_by_how_it_is_answered(self, complete: Complete) -> None:
        report = complete({"brief.audience": None, "brief.assumptions": ["audience: none named"]})

        told = report.as_dict()
        assert told["package_id"] == "harbour-morning"
        assert (told["family"], told["mode"], told["asked"]) == ("social", "generated", 28)
        assert told["explained"] == ["audience"]
        assert told["missing"] == ["youngest_viewer_age", "palette", "style_family", "wordless"]
        assert told["not_asked"] == [
            {"field": name, "reason": REASONS[name]}
            for name in (
                "keywords",
                "register",
                "source_script",
                "song",
                "allowances",
                "series",
                "call_to_action",
                "legal",
                "brand",
                "versions",
                "aspects",
            )
        ]
        assert "audience" not in cast(list[str], told["answered"])


class TestBlank:
    @pytest.mark.parametrize("value", [None, "", "  \t", [], {}])
    def test_nothing_written_is_blank(self, value: object) -> None:
        assert is_blank(value)

    @pytest.mark.parametrize("value", [False, 0, "0", ["x"], {"file": "x"}])
    def test_an_answer_is_not_blank_even_when_it_says_no_or_zero(self, value: object) -> None:
        assert not is_blank(value)


class TestBriefMember:
    def test_the_member_is_the_object_of_the_document(self, make_document: MakeDocument) -> None:
        document = make_document()

        assert brief_member(document, "harbour.json") is document["brief"]

    @pytest.mark.parametrize("document", [[], "text", {}, {"brief": []}, {"brief": None}])
    def test_a_document_without_a_brief_object_is_refused_with_its_source(
        self, document: object
    ) -> None:
        with pytest.raises(PackageError, match=r"^harbour\.json: the brief of the package file"):
            brief_member(document, "harbour.json")
