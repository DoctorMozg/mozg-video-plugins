"""CHR-026: the style line names no generic place, era or object, and asks for no edit."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from dramakit.catalog import Catalog
from dramakit.check_ledger import EVALUATORS
from dramakit.check_run import Checker, CheckInputs
from dramakit.findings import FixKind, Issue, Severity
from dramakit.ledger_style_words import style_words
from dramakit.rules import RuleRegistry
from issue_docs import one, skipped
from package_docs import MakeSubject, dropping

MakeCatalog = Callable[..., Catalog]

NO_STYLE = "the brief has no style line"
SETTING = "Soft light over a rooftop and a neon sign, 1990s film grain."
EDIT = "Soft light, slow motion against hard cuts on the beat."


def judged(make_subject: MakeSubject, line: str) -> list[Issue]:
    return style_words(make_subject({"brief.style_line": line}))


class TestAStyleLineOfMediumLightAndPalette:
    def test_the_harbour_example_holds_no_style_word(self, make_subject: MakeSubject) -> None:
        assert style_words(make_subject()) == []

    @pytest.mark.parametrize(
        "line",
        [
            pytest.param("Near-monochrome, teal and orange, deep blacks.", id="colour words"),
            pytest.param("Deep forest greens and desert sand tones.", id="a palette of places"),
            pytest.param("Rooftops of light, montaged textures.", id="a longer word"),
        ],
    )
    def test_a_palette_or_a_longer_word_is_no_style_word(
        self, make_subject: MakeSubject, line: str
    ) -> None:
        assert judged(make_subject, line) == []


class TestASettingInTheStyleLine:
    def test_the_words_are_told_with_the_line_and_left_to_the_writer(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, SETTING))

        assert (issue.path, issue.message, issue.quote) == (
            "brief.style_line",
            "The style line names 'rooftop', '1990s' and 'neon sign', and the plan adds the line "
            "to every plate and shot prompt, so a video model can draw them into shots where they "
            "do not belong.",
            f"brief.style_line is '{SETTING}' and it holds 'rooftop', '1990s' and 'neon sign'",
        )
        assert (issue.fix_kind, issue.suggested_fix, issue.at_most) == (
            FixKind.CREATIVE,
            "Keep the style line to medium, light, palette and texture, and stage a place, an era "
            "or an object in the shots that show it.",
            None,
        )

    def test_one_word_is_told_in_the_singular(self, make_subject: MakeSubject) -> None:
        issue = one(judged(make_subject, "Grainy light in a CASINO."))

        assert issue.message.endswith(
            "so a video model can draw it into shots where it does not belong."
        )


class TestAnEditInTheStyleLine:
    def test_the_words_are_told_and_capped_at_a_warning(self, make_subject: MakeSubject) -> None:
        issue = one(judged(make_subject, EDIT))

        assert (issue.message, issue.quote, issue.at_most) == (
            "The style line asks for an edit with 'hard cuts' and 'cuts on the beat', while every "
            "take prompt asks for one continuous shot, so the two contradict each other in every "
            "take.",
            f"brief.style_line is '{EDIT}' and it asks for 'hard cuts' and 'cuts on the beat'",
            Severity.WARNING,
        )
        assert issue.suggested_fix == (
            "Keep the style line to medium, light, palette and texture, and leave the cuts to the "
            "shot list and the edit."
        )

    def test_a_setting_and_an_edit_are_two_issues_setting_first(
        self, make_subject: MakeSubject
    ) -> None:
        issues = judged(make_subject, "A montage of alley light, near-monochrome.")

        assert [(issue.quote.rsplit(" and it ", 1)[1], issue.at_most) for issue in issues] == [
            ("holds 'alley'", None),
            ("asks for 'montage'", Severity.WARNING),
        ]


class TestNothingToRead:
    def test_a_brief_with_no_style_line_is_skipped(self, make_subject: MakeSubject) -> None:
        subject = make_subject(dropping("brief", "style_line"))

        assert skipped(lambda: style_words(subject)) == NO_STYLE

    def test_a_style_line_of_blanks_is_no_style_line(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: judged(make_subject, "   ")) == NO_STYLE

    def test_a_family_table_without_style_words_is_skipped(
        self, make_subject: MakeSubject, shipped_catalog: Catalog, make_catalog: MakeCatalog
    ) -> None:
        catalog = make_catalog(families=replace(shipped_catalog.families, style=None))
        subject = make_subject({"brief.style_line": SETTING}, catalog=catalog)

        assert skipped(lambda: style_words(subject)) == "the family table lists no style words"

    def test_it_is_the_check_the_registry_names(self) -> None:
        assert EVALUATORS["ledger.style_words"] is style_words


class TestTheShippedRule:
    @pytest.mark.parametrize(
        ("profile", "setting"),
        [
            ("h3-max@1", Severity.ERROR),
            ("seedance-2.5@1", Severity.WARNING),
            (None, Severity.WARNING),
        ],
    )
    def test_a_setting_is_an_error_on_h3_max_and_an_edit_always_a_warning(
        self,
        make_subject: MakeSubject,
        shipped_registry: RuleRegistry,
        profile: str | None,
        setting: Severity,
    ) -> None:
        line = "A montage of alley light, near-monochrome."
        subject = make_subject({"brief.style_line": line, "brief.generator_profile": profile})
        checker = Checker(shipped_registry, subject.catalog, EVALUATORS)

        run = checker.run(subject.package, CheckInputs(script=subject.script, groups={"ledger"}))

        found = [(each.quote.rsplit(" and it ", 1)[1], each.severity) for each in run.findings]
        assert [each for each in found if each[0] in ("holds 'alley'", "asks for 'montage'")] == [
            ("holds 'alley'", setting),
            ("asks for 'montage'", Severity.WARNING),
        ]
