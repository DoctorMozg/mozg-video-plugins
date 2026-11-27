"""Sorting the ledger by build: what is confirmed here, gone here, known elsewhere or never run."""

from __future__ import annotations

import pytest
from dvrkit.build_probe import BuildView, classify
from dvrkit.traps import is_build_number, load_traps
from ledger_factory import make_trap as trap

HERE = "21.1.1.10"
OTHER = "21.2.0.4"


class TestClassify:
    def test_every_trap_lands_in_exactly_one_group(self) -> None:
        traps = [
            trap("kept", (HERE, "confirmed")),
            trap("fixed", (HERE, "gone")),
            trap("older", (OTHER, "confirmed")),
            trap("never"),
        ]

        view = classify(traps, HERE)

        assert [t.id for t in view.confirmed] == ["kept"]
        assert [t.id for t in view.gone] == ["fixed"]
        assert [t.id for t in view.elsewhere] == ["older"]
        assert [t.id for t in view.unchecked] == ["never"]

    def test_a_note_for_this_build_wins_over_notes_for_others(self) -> None:
        both = trap("both", (OTHER, "gone"), (HERE, "confirmed"))

        view = classify([both], HERE)

        assert view.confirmed == (both,)
        assert view.elsewhere == ()

    def test_a_trap_with_notes_only_for_other_builds_is_unknown_here(self) -> None:
        view = classify([trap("older", (OTHER, "confirmed"), ("20.3.1.6", "gone"))], HERE)

        assert [t.id for t in view.elsewhere] == ["older"]

    def test_the_ledger_order_is_kept_inside_a_group(self) -> None:
        traps = [trap(name, (HERE, "confirmed")) for name in ("c", "a", "b")]

        assert [t.id for t in classify(traps, HERE).confirmed] == ["c", "a", "b"]

    def test_nothing_in_gives_empty_groups(self) -> None:
        view = classify([], HERE)

        assert view == BuildView(HERE, (), (), (), ())
        assert view.checked_here == 0

    def test_checked_here_counts_confirmed_and_gone_only(self) -> None:
        # Group sizes 1, 1, 3 and 4, so a sum over the wrong groups cannot come out as 2.
        traps = [
            trap("kept", (HERE, "confirmed")),
            trap("fixed", (HERE, "gone")),
            *(trap(f"older{i}", (OTHER, "confirmed")) for i in range(3)),
            *(trap(f"never{i}") for i in range(4)),
        ]

        assert classify(traps, HERE).checked_here == 2

    def test_a_generator_of_traps_is_accepted(self) -> None:
        view = classify((trap(name) for name in ("x", "y")), HERE)

        assert len(view.unchecked) == 2

    @pytest.mark.parametrize("build", ["", "abc", "21", "21.1.1.10.2", "21.1.1b", " 21.1.1.10"])
    def test_a_build_that_is_not_dotted_numbers_is_refused(self, build: str) -> None:
        with pytest.raises(ValueError, match="not a dotted build number"):
            classify([], build)


class TestBuildNumber:
    @pytest.mark.parametrize("text", ["21.1", "21.1.1", "21.1.1.10", "9.0.0.0"])
    def test_two_to_four_dotted_numbers_are_builds(self, text: str) -> None:
        assert is_build_number(text)

    @pytest.mark.parametrize(
        "text",
        ["", "21", "21.", ".1", "21.1.1.10.1", "21.1.1b.10", "v21.1", "21..1", "1" * 19 + ".1"],
    )
    def test_anything_else_is_not(self, text: str) -> None:
        assert not is_build_number(text)

    def test_digits_of_other_scripts_do_not_count(self) -> None:
        arabic_indic = "".join(chr(0x660 + digit) for digit in (2, 1)) + ".1"

        assert not is_build_number(arabic_indic)


class TestRender:
    def test_the_first_line_counts_every_group(self) -> None:
        traps = [trap("a", (HERE, "confirmed")), trap("b", (OTHER, "confirmed")), trap("c")]

        first = classify(traps, HERE).render().splitlines()[0]

        assert first == (
            "Resolve build 21.1.1.10: 1 confirmed, 0 gone, "
            "1 checked only on other builds, 1 unchecked"
        )

    def test_gone_and_elsewhere_entries_are_listed_with_their_symbols(self) -> None:
        traps = [trap("fixed", (HERE, "gone")), trap("older", (OTHER, "confirmed"))]

        text = classify(traps, HERE).render()

        assert "Gone on this build, the trap may be fixed:\n  fixed: Symfixed" in text
        assert "verify before relying on them:\n  older: Symolder" in text

    def test_unchecked_entries_are_listed_only_when_asked_for(self) -> None:
        view = classify([trap("never")], HERE)

        assert "never" not in view.render()
        assert "Never checked on any build:\n  never: Symnever" in view.render(everything=True)

    def test_confirmed_entries_are_counted_not_listed(self) -> None:
        text = classify([trap("kept", (HERE, "confirmed"))], HERE).render(everything=True)

        assert "kept" not in text

    def test_empty_sections_leave_no_heading(self) -> None:
        text = classify([trap("kept", (HERE, "confirmed"))], HERE).render(everything=True)

        assert text.count("\n") == 0


class TestShippedLedger:
    def test_the_ledger_has_entries_checked_on_the_build_it_was_measured_on(self) -> None:
        view = classify(load_traps(), HERE)

        assert len(view.confirmed) > 0
