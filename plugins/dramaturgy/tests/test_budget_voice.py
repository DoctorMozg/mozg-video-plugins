"""The lip-sync cap: the voice of a generated lip-sync shot against the shot and the cap."""

from __future__ import annotations

import pytest
from budget_docs import MakeSubject, Run, lines_made, lip_sync, runner
from catalog_edits import with_generator, with_tempo
from dramakit.catalog import Catalog
from dramakit.findings import FixKind, Issue
from dramakit.subject import Unavailable
from dramakit.tolerance import EPSILON
from issue_docs import one, paths, skipped

NO_LIP_SYNC = "no lip-sync line sits in a generated shot of the package, so no voice can be judged"
# The example shot s02 is planned at 4 s; its index in the package is 1.
S02 = "shots[1].planned_s"


@pytest.fixture
def cap(make_subject: MakeSubject) -> Run:
    return runner("budget.lipsync_cap", make_subject)


def speech(*lines: dict[str, object]) -> dict[str, object]:
    """Edits that replace the narration of the example with these lines."""
    return {"narration": lines_made(*lines)}


class TestAMeasuredLine:
    def test_the_measured_length_is_judged_in_place_of_the_estimate(self, cap: Run) -> None:
        entry = {**lip_sync("s02", 3), "measured_duration_s": 5.5}

        (issue,) = cap(speech(entry))

        assert "narration[0] 5.5 s (measured_duration_s)" in issue.quote

    def test_a_measured_length_that_fits_clears_an_estimate_that_did_not(self, cap: Run) -> None:
        entry = {**lip_sync("s02", 9), "measured_duration_s": 3}

        assert cap(speech(entry)) == []


class TestWhatIsChecked:
    def test_the_example_has_no_lip_sync_voice_so_the_check_is_skipped_not_passed(
        self, cap: Run
    ) -> None:
        assert skipped(lambda: cap()) == NO_LIP_SYNC

    def test_a_voice_over_line_runs_beside_the_shot_and_is_not_held_to_it(self, cap: Run) -> None:
        edits = speech({"shot_id": "s02", "delivery_mode": "voice_over", "est_duration_s": 10})

        assert skipped(lambda: cap(edits)) == NO_LIP_SYNC

    def test_a_voice_over_line_beside_a_lip_sync_one_is_left_out_of_the_judgement(
        self, cap: Run
    ) -> None:
        edits = speech(
            {"shot_id": "s02", "delivery_mode": "voice_over", "est_duration_s": 10},
            lip_sync("s02", 3),
        )

        assert cap(edits) == []

    @pytest.mark.parametrize("origin", ["footage", "still", "title"])
    def test_a_shot_that_is_not_generated_has_no_generator_to_cap_its_voice(
        self, cap: Run, origin: str
    ) -> None:
        edits = {"shots[1].origin": origin, **speech(lip_sync("s02", 9))}

        assert skipped(lambda: cap(edits)) == NO_LIP_SYNC

    def test_a_line_of_a_shot_the_package_lacks_is_left_to_the_reference_checks(
        self, cap: Run
    ) -> None:
        assert skipped(lambda: cap(speech(lip_sync("s99", 99)))) == NO_LIP_SYNC

    def test_the_check_needs_the_generator_profile_of_the_brief(self, cap: Run) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            cap(base="kitchen")


class TestTheShot:
    @pytest.mark.parametrize(
        ("voice", "faults"),
        [
            (1.8, 0),
            (4.0, 0),
            (4.0 + EPSILON / 2, 0),
            (4.0 + EPSILON, 0),
            (4.0 + 2 * EPSILON, 1),
            (4.5, 1),
            (12.0, 1),
        ],
    )
    def test_the_voice_may_fill_the_shot_but_not_run_past_it(
        self, cap: Run, voice: float, faults: int
    ) -> None:
        assert len(cap(speech(lip_sync("s02", voice)))) == faults

    @pytest.mark.parametrize(("voice", "faults"), [(9.5, 0), (10.0, 0), (10.5, 1)])
    def test_a_longer_shot_holds_a_longer_voice(self, cap: Run, voice: float, faults: int) -> None:
        edits = {"shots[1].planned_s": 10, **speech(lip_sync("s02", voice))}

        assert len(cap(edits)) == faults

    def test_a_voice_past_the_shot_is_named_with_both_lengths_and_what_to_do(
        self, cap: Run
    ) -> None:
        issue = one(cap(speech(lip_sync("s02", 6.4))))

        assert issue == Issue(
            S02,
            "The lip-sync voice of shot s02 runs 6.4 s, past the 4 s of the shot",
            "shots[1].planned_s is 4 and the lip-sync cap of seedance-2.5@1 is 30.2; the "
            "lip-sync lines of s02 run 6.4 s: narration[0] 6.4 s (est_duration_s)",
            FixKind.CREATIVE,
            "Cut the lip-sync voice of s02 to 4 s or less, or plan the shot at 7 s.",
        )

    def test_the_lines_of_one_shot_add_up_and_are_listed(self, cap: Run) -> None:
        edits = speech(lip_sync("s02", 2.5), lip_sync("s02", 2.5))

        issue = one(cap(edits))

        assert (issue.message, issue.quote.split(": ", 1)[1]) == (
            "The lip-sync voice of shot s02 runs 5 s, past the 4 s of the shot",
            "narration[0] 2.5 s (est_duration_s); narration[1] 2.5 s (est_duration_s)",
        )

    def test_the_lines_of_different_shots_are_not_added_together(self, cap: Run) -> None:
        assert cap(speech(lip_sync("s02", 3), lip_sync("s03", 3))) == []

    def test_each_shot_at_fault_is_a_finding_in_the_order_of_the_package(self, cap: Run) -> None:
        issues = cap(speech(lip_sync("s03", 5), lip_sync("s01", 5), lip_sync("s02", 3)))

        assert paths(issues) == ["shots[0].planned_s", "shots[2].planned_s"]

    def test_a_voice_over_line_on_the_same_shot_does_not_count_against_the_lip_sync_voice(
        self, cap: Run
    ) -> None:
        voice_over = {"shot_id": "s02", "delivery_mode": "voice_over", "est_duration_s": 3}

        assert cap(speech(lip_sync("s02", 3), voice_over)) == []

    @pytest.mark.parametrize(
        ("planned", "voice", "advice"),
        [
            (28, 29.5, "or plan the shot at 30 s."),
            (28, 30.0, "or plan the shot at 30 s."),
            (28, 30.1, "or give part of it to another shot."),
            (4, 4.1, "or plan the shot at 5 s."),
            (4, 6, "or plan the shot at 6 s."),
        ],
    )
    def test_a_longer_shot_is_advised_only_when_the_generator_can_make_one(
        self, cap: Run, planned: int, voice: float, advice: str
    ) -> None:
        edits = {"shots[1].planned_s": planned, **speech(lip_sync("s02", voice))}

        assert (one(cap(edits)).suggested_fix or "").endswith(advice)

    @pytest.mark.parametrize(
        ("voice", "advice"),
        [
            (10.2, "or plan the shot at 11 s."),
            (10.5 + EPSILON, "or plan the shot at 11 s."),
            (10.5 + 2 * EPSILON, "or give part of it to another shot."),
            (10.6, "or give part of it to another shot."),
        ],
    )
    def test_a_longer_shot_may_pass_the_cap_as_long_as_the_voice_does_not(
        self, cap: Run, shipped_catalog: Catalog, voice: float, advice: str
    ) -> None:
        catalog = with_generator(shipped_catalog, lipsync_cap_s=10.5)
        edits = {"shots[1].planned_s": 10, **speech(lip_sync("s02", voice))}

        assert (one(cap(edits, catalog=catalog)).suggested_fix or "").endswith(advice)


class TestTheCap:
    @pytest.mark.parametrize(
        ("voice", "faults"),
        [
            (30.2, 0),
            (30.2 + EPSILON / 2, 0),
            (30.2 + EPSILON, 0),
            (30.2 + 2 * EPSILON, 1),
            (40, 1),
        ],
    )
    def test_a_shot_longer_than_the_cap_still_holds_the_voice_only_up_to_the_cap(
        self, cap: Run, voice: float, faults: int
    ) -> None:
        edits = {"shots[1].planned_s": 45, **speech(lip_sync("s02", voice))}

        assert len(cap(edits)) == faults

    def test_the_cap_is_named_when_it_is_the_tighter_limit(self, cap: Run) -> None:
        edits = {"shots[1].planned_s": 45, **speech(lip_sync("s02", 33.5))}

        issue = one(cap(edits))

        assert (issue.message, issue.suggested_fix) == (
            "The lip-sync voice of shot s02 runs 33.5 s, past the 30.2 s lip-sync cap of "
            "seedance-2.5@1",
            "Cut the lip-sync voice of s02 to 30.2 s or less, or give part of it to another shot.",
        )

    def test_the_cap_comes_from_the_profile_not_from_the_code(
        self, cap: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, lipsync_cap_s=3.5)

        issue = one(cap(speech(lip_sync("s02", 3.6)), catalog=catalog))

        assert issue.message == (
            "The lip-sync voice of shot s02 runs 3.6 s, past the 3.5 s lip-sync cap of "
            "seedance-2.5@1"
        )

    def test_a_cap_equal_to_the_shot_is_blamed_on_the_shot(
        self, cap: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, lipsync_cap_s=4)

        issue = one(cap(speech(lip_sync("s02", 4.5)), catalog=catalog))

        assert issue.message.endswith("past the 4 s of the shot")

    @pytest.mark.parametrize(("shot", "transition"), [("s02", "cut"), ("s03", "continuous")])
    def test_the_continuation_tail_does_not_shorten_the_voice(
        self, cap: Run, shot: str, transition: str
    ) -> None:
        # The tail rides in the video references and the voice in the audio ones, each with a cap.
        index = {"s02": 1, "s03": 2}[shot]
        edits = {
            f"shots[{index}].planned_s": 30,
            f"shots[{index}].transition": transition,
            **speech(lip_sync(shot, 29.5)),
        }

        assert cap(edits) == []


class TestTimingALineByItsWords:
    @pytest.mark.parametrize(("words", "faults"), [(7, 0), (8, 0), (9, 1)])
    def test_a_line_without_a_duration_takes_its_words_at_the_tempo_of_the_voice(
        self, cap: Run, shipped_catalog: Catalog, words: int, faults: int
    ) -> None:
        catalog = with_tempo(shipped_catalog, 2.0)
        line = lip_sync("s02", None, text=" ".join(["word"] * words), tts_text=None)

        assert len(cap(speech(line), catalog=catalog)) == faults

    def test_the_duration_is_named_with_the_words_and_the_tempo_it_comes_from(
        self, cap: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_tempo(shipped_catalog, 2.0)
        ten = "one two three four five six seven eight nine ten"
        line = lip_sync("s02", None, text=ten, tts_text=None)

        issue = one(cap(speech(line), catalog=catalog))

        assert issue.quote.endswith("narration[0] 5 s (10 words at 2 words per second)")

    def test_the_text_sent_to_the_voice_counts_and_its_audio_tags_do_not(
        self, cap: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_tempo(shipped_catalog, 2.0)
        tagged = "[whispers] one two three four [pause] five six seven eight"
        line = lip_sync("s02", None, text=" ".join(["word"] * 20), tts_text=tagged)

        assert cap(speech(line), catalog=catalog) == []

    def test_a_line_without_a_voice_text_falls_back_on_its_shown_text(
        self, cap: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_tempo(shipped_catalog, 2.0)
        nine = "one two three four five six seven eight nine"
        line = lip_sync("s02", None, text=nine, tts_text=None)

        assert len(cap(speech(line), catalog=catalog)) == 1

    def test_the_duration_in_the_package_is_taken_over_the_words(self, cap: Run) -> None:
        line = lip_sync("s02", 1, text=" ".join(["word"] * 100))

        assert cap(speech(line)) == []

    def test_the_tempo_of_the_shipped_voice_decides_when_the_package_names_it(
        self, cap: Run
    ) -> None:
        eleven_words = lip_sync("s02", None, text=" ".join(["word"] * 11), tts_text=None)
        ten_words = lip_sync("s02", None, text=" ".join(["word"] * 10), tts_text=None)

        assert (len(cap(speech(eleven_words))), len(cap(speech(ten_words)))) == (1, 0)

    def test_a_line_by_words_and_a_line_by_duration_add_up_in_one_shot(
        self, cap: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_tempo(shipped_catalog, 2.0)
        by_words = lip_sync("s02", None, text="one two three four", tts_text=None)

        issue = one(cap(speech(lip_sync("s02", 2.5), by_words), catalog=catalog))

        assert issue.message == (
            "The lip-sync voice of shot s02 runs 4.5 s, past the 4 s of the shot"
        )

    def test_a_line_by_words_without_a_voice_profile_cannot_be_timed(self, cap: Run) -> None:
        edits = {"brief.voice_profile": None, **speech(lip_sync("s02", None))}

        with pytest.raises(
            Unavailable,
            match=r"narration\[0\] has no est_duration_s, and the brief names no voice profile",
        ):
            cap(edits)

    def test_a_line_with_a_duration_needs_no_voice_profile(self, cap: Run) -> None:
        edits = {"brief.voice_profile": None, **speech(lip_sync("s02", 5))}

        assert len(cap(edits)) == 1


class TestAQuoteThatWouldRunLong:
    def test_a_long_list_of_lines_is_cut_in_the_quote(self, cap: Run) -> None:
        many = [lip_sync("s02", 1) for _ in range(12)]

        issue = one(cap(speech(*many)))

        assert (len(issue.quote.split(": ", 1)[1]), issue.quote.endswith("...")) == (120, True)
