"""Recording what a pass of the review kept into the tail, and what happens to earlier decisions."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from artifact_docs import MakeArtifact
from artifact_docs import make_artifact as make_artifact  # the fixture
from dramakit.review_record import Recorded, accepted_entries, record_findings, with_canon
from dramakit.rules import RuleRegistry
from fixtures_package import WritePackage
from review_cli_docs import PutJson, Run
from review_cli_docs import package as package  # the fixture
from review_cli_docs import put_json as put_json  # the fixture
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import BEAT, BEAT_AT, BEAT_QUOTE, RULES, entries_of
from review_docs import review_registry as review_registry  # the fixture
from series_docs import BIBLE_FILE, MakeBible, WriteSeries
from series_docs import make_bible as make_bible  # the fixture
from series_docs import write_series as write_series  # the fixture

Entry = dict[str, object]
MakeEntry = Callable[..., Entry]

WAIVER: Entry = {"reason": "The quiet opening is the point.", "on": "2026-10-24"}
OTHER_QUOTE = f'{BEAT} is "an empty misty harbour wakes before the town"; nobody acts in it'
GONE_QUOTE = f'{BEAT} is "a trawler leaves the quay at noon"; nobody acts in it'
SCRIPT_QUOTE = 'line 3 reads "Mist lies on flat water" and nobody acts'
SCRIPT_PATH = "harbour-morning.fountain:3"


def entry(**changes: object) -> Entry:
    """A finding of SCR-029 as the tail stores it; `changes` replace members, None removes one."""
    base: Entry = {
        "rule": "SCR-029",
        "tier": "craft_default",
        "severity": "warning",
        "message": "The first beat spends its opening on the place alone.",
        "quote": BEAT_QUOTE,
        "status": "unverified",
        "path": BEAT,
    }
    return {key: value for key, value in {**base, **changes}.items() if value is not None}


def recorded(
    earlier: list[object], new: list[Entry], artifact: MakeArtifact, rules: tuple[str, ...] = RULES
) -> Recorded:
    return record_findings(earlier, new, rules, artifact())


SCRIPTED: Entry = {"rule": "SHT-011", "message": "All four shots are planned at the same length."}

# A beat written in front of the others, so that every beat moves down one place.
FIRST_BEAT = {"id": "b0", "start_s": 0, "end_s": 1, "state_change": "the night shift ends"}
BEAT_B2 = "script.beats[b2].state_change"
BEAT_B2_AT = "script.beats[1].state_change"
B2_QUOTE = f'{BEAT_B2} is "the fisherman leaves the harbour for open water"; the boat is gone'


def with_a_first_beat() -> dict[str, object]:
    return {"script.beats": lambda old: [FIRST_BEAT, *old]}


class TestWhatIsReplaced:
    def test_the_judged_entries_of_the_rules_give_way_to_the_new_findings(
        self, make_artifact: MakeArtifact
    ) -> None:
        old = entry(message="An earlier round's wording.")

        result = recorded([SCRIPTED, old], [entry()], make_artifact)

        assert result.findings == (SCRIPTED, entry())
        assert (result.kept, result.written) == (1, 1)

    def test_the_new_findings_follow_the_entries_that_stay(
        self, make_artifact: MakeArtifact
    ) -> None:
        other = {"rule": "TIM-009", "message": "Over the window."}

        result = recorded([SCRIPTED, entry(), other], [entry(rule="SCR-033")], make_artifact)

        assert [item["rule"] for item in entries_of(result.findings)] == [
            "SHT-011",
            "TIM-009",
            "SCR-033",
        ]

    def test_entries_of_rules_that_were_not_judged_stay_as_they_are(
        self, make_artifact: MakeArtifact
    ) -> None:
        elsewhere = entry(rule="SCR-009", waiver=WAIVER)

        result = recorded([elsewhere], [entry()], make_artifact, rules=("SCR-029",))

        assert result.findings == (elsewhere, entry())

    def test_an_item_of_the_tail_that_is_no_object_is_left_alone(
        self, make_artifact: MakeArtifact
    ) -> None:
        result = recorded(["a note", 3, None], [entry()], make_artifact)

        assert result.findings == ("a note", 3, None, entry())
        assert result.kept == 3

    def test_with_nothing_earlier_the_new_findings_are_all_there_is(
        self, make_artifact: MakeArtifact
    ) -> None:
        assert recorded([], [entry()], make_artifact).findings == (entry(),)

    def test_a_pass_that_found_nothing_clears_its_undecided_entries(
        self, make_artifact: MakeArtifact
    ) -> None:
        result = recorded([SCRIPTED, entry()], [], make_artifact)

        assert result.findings == (SCRIPTED,)
        assert (result.kept, result.written) == (1, 0)

    def test_the_summary_counts_in_the_singular_and_the_plural(
        self, make_artifact: MakeArtifact
    ) -> None:
        one = recorded([SCRIPTED], [entry()], make_artifact).text()
        many = recorded(
            [SCRIPTED, SCRIPTED], [entry(), entry(rule="SCR-033")], make_artifact
        ).text()

        assert one == "record: 1 earlier finding kept, 1 judged finding written\n"
        assert many == "record: 2 earlier findings kept, 2 judged findings written\n"

    def test_each_note_is_a_line_of_its_own_before_the_summary(
        self, make_artifact: MakeArtifact
    ) -> None:
        old = entry(quote=OTHER_QUOTE, waiver=WAIVER)

        lines = recorded([old], [entry()], make_artifact).text().splitlines()

        assert lines[0].startswith("note: the waiver of 2026-10-24 for SCR-029")
        assert lines[-1] == "record: 0 earlier findings kept, 1 judged finding written"


USER_WAIVER: Entry = {**WAIVER, "by": "user"}
NOT_THE_USERS = (
    f"the waiver of 2026-10-24 for SCR-029 at {BEAT} is not the user's, and only the user waives "
    "an error, so the finding stands"
)


class TestOnlyTheUserWaivesAnError:
    def test_an_error_takes_no_agent_waiver_from_the_record_and_says_so(
        self, make_artifact: MakeArtifact
    ) -> None:
        result = recorded([entry(waiver=WAIVER)], [entry(severity="error")], make_artifact)

        assert result.findings == (entry(severity="error"),)
        assert result.notes == (NOT_THE_USERS,)

    def test_an_error_takes_the_waiver_of_the_user(self, make_artifact: MakeArtifact) -> None:
        result = recorded([entry(waiver=USER_WAIVER)], [entry(severity="error")], make_artifact)

        assert result.findings == (entry(severity="error", waiver=USER_WAIVER),)
        assert result.notes == ()

    def test_an_error_that_came_with_an_agent_waiver_of_its_own_loses_it(
        self, make_artifact: MakeArtifact
    ) -> None:
        result = recorded([], [entry(severity="error", waiver=WAIVER)], make_artifact)

        assert result.findings == (entry(severity="error"),)
        assert result.notes == (NOT_THE_USERS,)

    def test_a_dismissal_beside_the_agent_waiver_stays_without_it(
        self, make_artifact: MakeArtifact
    ) -> None:
        old = entry(waiver=WAIVER, status="contradicted")

        result = recorded([old], [entry(severity="error")], make_artifact)

        assert result.findings == (entry(severity="error", status="contradicted"),)
        assert result.notes == (NOT_THE_USERS,)

    def test_an_entry_whose_severity_cannot_be_read_counts_as_an_error(
        self, make_artifact: MakeArtifact
    ) -> None:
        result = recorded([entry(waiver=WAIVER)], [entry(severity="grave")], make_artifact)

        assert result.findings == (entry(severity="grave"),)


class TestWaiversAndDismissalsThatStay:
    def test_a_waiver_stays_with_a_finding_that_quotes_the_same_text(
        self, make_artifact: MakeArtifact
    ) -> None:
        result = recorded([entry(waiver=WAIVER)], [entry()], make_artifact)

        assert result.findings == (entry(waiver=WAIVER),)
        assert result.notes == ()

    def test_a_dismissal_stays_with_it_too(self, make_artifact: MakeArtifact) -> None:
        result = recorded([entry(status="contradicted")], [entry()], make_artifact)

        assert result.findings == (entry(status="contradicted"),)

    def test_a_finding_that_came_with_a_decision_of_its_own_keeps_it(
        self, make_artifact: MakeArtifact
    ) -> None:
        new = entry(waiver=WAIVER)

        assert recorded([entry(waiver=WAIVER)], [new], make_artifact).findings == (new,)

    def test_the_words_around_the_quoted_text_may_change(self, make_artifact: MakeArtifact) -> None:
        reworded = entry(
            quote=f'{BEAT} reads "An empty misty  harbour becomes a working morning", flat'
        )

        result = recorded([entry(waiver=WAIVER)], [reworded], make_artifact)

        assert result.findings == ({**reworded, "waiver": WAIVER},)

    def test_a_waiver_for_other_quoted_text_is_reopened_and_says_so(
        self, make_artifact: MakeArtifact
    ) -> None:
        old = entry(quote=OTHER_QUOTE, waiver=WAIVER)

        result = recorded([old], [entry()], make_artifact)

        assert result.findings == (entry(),)
        assert result.notes == (
            f"the waiver of 2026-10-24 for SCR-029 at {BEAT} was given for other quoted text, "
            "so the finding is open again",
        )

    def test_a_dismissal_for_other_quoted_text_is_reopened_and_says_so(
        self, make_artifact: MakeArtifact
    ) -> None:
        old = entry(quote=OTHER_QUOTE, status="contradicted")

        result = recorded([old], [entry()], make_artifact)

        assert result.findings == (entry(),)
        assert result.notes[0].startswith("the dismissal for SCR-029")

    def test_a_decision_the_judge_did_not_report_again_stands_while_its_text_does(
        self, make_artifact: MakeArtifact
    ) -> None:
        waived = entry(waiver=WAIVER)
        dismissed = entry(rule="SCR-033", status="contradicted")

        result = recorded([waived, dismissed], [], make_artifact)

        assert result.findings == (waived, dismissed)
        assert (result.kept, result.written) == (2, 0)
        assert result.notes == ()

    def test_a_decision_stays_beside_findings_at_other_places(
        self, make_artifact: MakeArtifact
    ) -> None:
        waived = entry(waiver=WAIVER)
        elsewhere = entry(path="script.beats")

        result = recorded([waived], [elsewhere], make_artifact)

        assert result.findings == (waived, elsewhere)

    def test_a_decision_is_dropped_with_a_note_once_its_text_is_gone_from_the_artifact(
        self, make_artifact: MakeArtifact
    ) -> None:
        stale = entry(quote=GONE_QUOTE, waiver=WAIVER)

        result = recorded([stale], [], make_artifact)

        assert result.findings == ()
        assert result.notes == (
            f"the waiver of 2026-10-24 for SCR-029 at {BEAT} is dropped: "
            "the quoted text is no longer in the artifact",
        )

    def test_a_decision_on_a_line_of_the_script_stands_while_the_line_does(
        self, make_artifact: MakeArtifact
    ) -> None:
        waived = entry(path=SCRIPT_PATH, quote=SCRIPT_QUOTE, waiver=WAIVER)

        assert recorded([waived], [], make_artifact).findings == (waived,)

    def test_a_decision_is_not_judged_out_of_date_by_a_script_that_was_not_read(
        self, make_artifact: MakeArtifact
    ) -> None:
        waived = entry(path=SCRIPT_PATH, quote=SCRIPT_QUOTE, waiver=WAIVER)

        result = record_findings([waived], [], RULES, make_artifact(script=None))

        assert result.findings == (waived,)
        assert result.notes == ()

    def test_a_waiver_that_names_no_place_or_quotes_nothing_is_replaced_with_its_reason(
        self, make_artifact: MakeArtifact
    ) -> None:
        old = entry(quote=None, waiver=WAIVER)

        result = recorded([old], [entry()], make_artifact)

        assert result.findings == (entry(),)
        assert result.notes == (f"replaced waived SCR-029 {BEAT}: The quiet opening is the point.",)

    def test_a_waiver_written_as_a_bare_text_is_reported_by_that_text(
        self, make_artifact: MakeArtifact
    ) -> None:
        old = entry(quote=None, waiver="because")

        assert recorded([old], [], make_artifact).notes == (
            f"replaced waived SCR-029 {BEAT}: because",
        )

    def test_a_decision_made_between_the_gate_and_the_record_is_not_lost(
        self, make_artifact: MakeArtifact
    ) -> None:
        # The gate ran before the waiver was written, so the new finding came without it.
        result = recorded([entry(waiver=WAIVER)], [entry()], make_artifact)

        assert entries_of(result.findings)[0]["waiver"] == WAIVER

    def test_a_judged_finding_of_another_pass_goes_with_a_note_once_its_text_is_gone(
        self, make_artifact: MakeArtifact
    ) -> None:
        stale = entry(rule="SCR-009", quote=GONE_QUOTE)
        standing = entry(rule="SCR-033")

        result = record_findings(
            [stale, standing], [], ("SCR-029",), make_artifact(), reviewer_rules=RULES
        )

        assert result.findings == (standing,)
        assert result.notes == (
            f"the finding for SCR-009 at {BEAT} is dropped: "
            "the quoted text is no longer in the artifact",
        )

    def test_a_scripted_entry_of_another_pass_stays_even_when_its_quote_is_stale(
        self, make_artifact: MakeArtifact
    ) -> None:
        stale = entry(rule="SHT-011", quote=GONE_QUOTE, waiver=WAIVER)

        result = record_findings([stale], [], ("SCR-029",), make_artifact(), reviewer_rules=RULES)

        assert result.findings == (stale,)


class TestAcceptedEntries:
    def test_the_findings_of_the_rules_are_taken_as_they_are(self) -> None:
        items: list[object] = [entry(), entry(rule="SCR-033")]

        assert accepted_entries(items, RULES) == items

    def test_a_minimal_finding_with_a_rule_and_a_message_passes(self) -> None:
        item = {"rule": "SCR-033", "message": "A motif that means the same twice."}

        assert accepted_entries([item], RULES) == [item]

    @pytest.mark.parametrize(
        "item",
        [
            pytest.param({"rule": "TIM-009", "message": "Not judged here."}, id="another rule"),
            pytest.param({"message": "No rule."}, id="no rule"),
            pytest.param({"rule": "SCR-029"}, id="no message"),
            pytest.param({"rule": "SCR-029", "message": " "}, id="a blank message"),
            pytest.param({"rule": "SCR-029", "message": ["a list"]}, id="a message that is a list"),
            pytest.param("SCR-029", id="a text"),
            pytest.param(None, id="a null"),
        ],
    )
    def test_anything_else_is_refused_and_named(self, item: object) -> None:
        with pytest.raises(ValueError, match="not a finding of SCR-009,SCR-029,SCR-033"):
            accepted_entries([entry(), item], RULES)

    def test_a_very_long_item_is_cut_in_the_refusal(self) -> None:
        with pytest.raises(ValueError, match="not a finding of") as refused:
            accepted_entries([{"rule": "X", "message": "m" * 5000}], RULES)

        assert len(str(refused.value)) < 400

    def test_two_findings_of_a_rule_at_a_place_are_refused(self) -> None:
        with pytest.raises(ValueError, match=r"two findings of SCR-029 at script\.beats"):
            accepted_entries([entry(path="script.beats"), entry(path="script.beats")], RULES)

    def test_the_same_place_for_another_rule_is_fine(self) -> None:
        assert len(accepted_entries([entry(), entry(rule="SCR-033")], RULES)) == 2


class TestPathsAreStoredByTheIdOfTheItem:
    def test_a_new_finding_is_written_with_the_id_of_the_item_its_position_names(
        self, make_artifact: MakeArtifact
    ) -> None:
        result = recorded([], [entry(path=BEAT_AT)], make_artifact)

        assert result.findings == (entry(path=BEAT),)

    def test_a_finding_whose_quote_lies_in_another_item_stays_as_written(
        self, make_artifact: MakeArtifact
    ) -> None:
        stale = entry(path=BEAT_B2_AT)

        assert recorded([], [stale], make_artifact).findings == (stale,)

    @pytest.mark.parametrize(
        "changes",
        [
            pytest.param({"path": "script.beats[7].state_change"}, id="a position past the end"),
            pytest.param({"path": "script.beats[b9].state_change"}, id="an id of no item"),
            pytest.param({"path": "script.beats"}, id="a whole list"),
            pytest.param({"path": SCRIPT_PATH, "quote": SCRIPT_QUOTE}, id="a line of the script"),
            pytest.param({"quote": "script.beats[0].state_change is empty"}, id="no excerpt"),
        ],
    )
    def test_a_path_with_no_item_to_name_by_id_stays_as_written(
        self, make_artifact: MakeArtifact, changes: dict[str, object]
    ) -> None:
        written = entry(**changes)

        assert recorded([], [written], make_artifact).findings == (written,)

    def test_an_item_with_no_id_is_named_by_its_position(self, make_artifact: MakeArtifact) -> None:
        artifact = make_artifact({"script.beats[0].id": None})
        written = entry(path=BEAT_AT)

        assert record_findings([], [written], RULES, artifact).findings == (written,)

    def test_the_entries_that_stay_are_written_with_ids_too(
        self, make_artifact: MakeArtifact
    ) -> None:
        old = entry(path=BEAT_AT, waiver=WAIVER)
        other_rule = entry(rule="SCR-009", path=BEAT_AT)
        stale = entry(rule="SCR-009", path=BEAT_B2_AT)

        result = recorded([old, other_rule, stale], [], make_artifact, rules=("SCR-029",))

        assert result.findings == (
            entry(path=BEAT, waiver=WAIVER),
            entry(rule="SCR-009", path=BEAT),
            stale,
        )

    def test_a_scripted_finding_whose_quote_has_no_excerpt_stays_as_written(
        self, make_artifact: MakeArtifact
    ) -> None:
        scripted = {**SCRIPTED, "path": "shots[1]", "quote": "shots[1].planned_s is 4"}

        assert recorded([scripted], [], make_artifact).findings == (scripted,)

    def test_a_stale_entry_that_stays_is_not_given_the_id_of_whatever_lies_there_now(
        self, make_artifact: MakeArtifact
    ) -> None:
        # Its quote is of the second beat; at position 0 it would be pinned to the first.
        stale = entry(rule="SCR-009", path=BEAT_AT, quote=B2_QUOTE)

        result = recorded([stale], [], make_artifact, rules=("SCR-029",))

        assert result.findings == (stale,)

    def test_a_tail_of_positional_paths_is_migrated_by_recording_alone(
        self, make_artifact: MakeArtifact
    ) -> None:
        tail: list[object] = [
            entry(path=BEAT_AT, waiver=WAIVER),
            entry(rule="SCR-033", path=BEAT_AT),
        ]

        result = recorded(tail, [], make_artifact, rules=("SCR-029",))

        assert result.findings == (
            entry(path=BEAT, waiver=WAIVER),
            entry(rule="SCR-033", path=BEAT),
        )


class TestADecisionAndAFindingAtOnePlaceInTwoForms:
    def test_a_waiver_given_at_the_id_stays_with_a_new_finding_written_by_position(
        self, make_artifact: MakeArtifact
    ) -> None:
        result = recorded([entry(waiver=WAIVER)], [entry(path=BEAT_AT)], make_artifact)

        assert result.findings == (entry(waiver=WAIVER),)
        assert result.notes == ()

    def test_a_waiver_given_at_the_position_stays_with_a_new_finding_written_by_id(
        self, make_artifact: MakeArtifact
    ) -> None:
        result = recorded([entry(path=BEAT_AT, waiver=WAIVER)], [entry()], make_artifact)

        assert result.findings == (entry(waiver=WAIVER),)

    def test_a_dismissal_stays_across_the_two_forms_as_well(
        self, make_artifact: MakeArtifact
    ) -> None:
        old = entry(status="contradicted")

        assert recorded([old], [entry(path=BEAT_AT)], make_artifact).findings == (old,)

    def test_a_reopened_waiver_names_the_place_by_id(self, make_artifact: MakeArtifact) -> None:
        old = entry(path=BEAT_AT, quote=OTHER_QUOTE, waiver=WAIVER)

        result = recorded([old], [entry(path=BEAT_AT)], make_artifact)

        assert result.findings == (entry(),)
        assert result.notes == (
            f"the waiver of 2026-10-24 for SCR-029 at {BEAT} was given for other quoted text, "
            "so the finding is open again",
        )


class TestAnItemWrittenInFrontOfTheOthers:
    def test_a_waiver_stored_by_id_stands_where_the_beat_has_moved(
        self, make_artifact: MakeArtifact
    ) -> None:
        waived = entry(waiver=WAIVER)

        result = record_findings([waived], [], RULES, make_artifact(with_a_first_beat()))

        assert (result.findings, result.notes) == ((waived,), ())

    def test_a_waiver_stored_by_position_is_dropped_where_the_beat_has_moved(
        self, make_artifact: MakeArtifact
    ) -> None:
        waived = entry(path=BEAT_AT, waiver=WAIVER)

        result = record_findings([waived], [], RULES, make_artifact(with_a_first_beat()))

        assert result.findings == ()
        assert result.notes == (
            f"the waiver of 2026-10-24 for SCR-029 at {BEAT_AT} is dropped: "
            "the quoted text is no longer in the artifact",
        )

    def test_a_finding_judged_again_after_the_move_keeps_its_waiver(
        self, make_artifact: MakeArtifact
    ) -> None:
        moved = make_artifact(with_a_first_beat())
        again = entry(path="script.beats[1].state_change")

        result = record_findings([entry(waiver=WAIVER)], [again], RULES, moved)

        assert result.findings == (entry(waiver=WAIVER),)


RESOLUTION: Entry = {"note": "Inserts moved to 1.5 s.", "on": "2026-11-10"}


class TestResolvedFindings:
    def test_the_findings_written_carry_the_digest_of_the_package_judged(
        self, make_artifact: MakeArtifact
    ) -> None:
        artifact = make_artifact()

        result = record_findings([], [entry()], RULES, artifact, judged_sha256=artifact.digest)

        assert result.findings == (entry(judged_sha256=artifact.digest),)

    def test_a_resolved_finding_found_again_is_open_again(
        self, make_artifact: MakeArtifact
    ) -> None:
        old = entry(resolution=RESOLUTION, judged_sha256="0" * 64)

        result = recorded([old], [entry()], make_artifact)

        assert result.findings == (entry(),)
        assert result.notes == (
            f"the resolution for SCR-029 at {BEAT} is dropped: the round found the finding "
            "again, so it is open",
        )

    def test_a_resolved_finding_no_judge_found_again_goes_with_a_note(
        self, make_artifact: MakeArtifact
    ) -> None:
        old = entry(resolution=RESOLUTION)

        result = recorded([old], [], make_artifact)

        assert result.findings == ()
        assert result.notes == (
            f"the resolved finding of SCR-029 at {BEAT} is dropped: no judge found it again",
        )

    def test_a_resolved_finding_of_a_rule_not_in_the_round_stays(
        self, make_artifact: MakeArtifact
    ) -> None:
        old = entry(resolution=RESOLUTION)

        result = recorded([old], [], make_artifact, rules=("SCR-009",))

        assert result.findings == (old,)


CANON_RULES = "CAN-012,CAN-013,CAN-014,CAN-015,CAN-016"
WriteEpisode = Callable[[], Path]


@pytest.fixture
def write_episode(
    make_bible: MakeBible, write_series: WriteSeries, write_package: WritePackage
) -> WriteEpisode:
    """The harbour example as the third episode of the fiction series, its bible beside it."""

    def write() -> Path:
        bible = write_series(make_bible(), folder="the-series")
        link = {
            "series_id": "last-ferry",
            "episode": 3,
            "bible": f"the-series/{BIBLE_FILE.as_posix()}",
            "story_time": {"start": {"day": 3}, "end": {"day": 3, "order": 2}},
            "bible_sha": sha256_of(bible),
        }
        return write_package({"brief.series": link})

    return write


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tail(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8"))
    found: dict[str, Any] = document["tail"]
    return found


class TestTheCanonRound:
    def test_it_keeps_the_bible_and_the_script_it_judged(
        self,
        run_review: Run,
        write_episode: WriteEpisode,
        put_json: PutJson,
        shipped_registry: RuleRegistry,
    ) -> None:
        episode = write_episode()
        accepted = put_json("accepted.json", [])

        status, out, err = run_review(
            "record", episode, CANON_RULES, accepted, registry=shipped_registry
        )

        bible = episode.parent / "the-series" / BIBLE_FILE
        assert (status, err) == (0, "")
        assert tail(episode)["canon"] == {
            "bible_sha": sha256_of(bible),
            "script_sha256": sha256_of(episode.parent / "harbour-morning.fountain"),
            "at": "2026-10-18T16:20:00Z",
        }
        assert out.endswith(
            f"canon: tail.canon names the bible {sha256_of(bible)[:12]} and the script "
            f"{sha256_of(episode.parent / 'harbour-morning.fountain')[:12]} that the round judged\n"
        )

    def test_a_round_of_another_pass_leaves_it_out(
        self,
        run_review: Run,
        write_episode: WriteEpisode,
        put_json: PutJson,
        shipped_registry: RuleRegistry,
    ) -> None:
        episode = write_episode()

        status, out, _ = run_review(
            "record", episode, "SCR-009", put_json("accepted.json", []), registry=shipped_registry
        )

        assert status == 0
        assert "canon" not in tail(episode)
        assert "canon:" not in out

    def test_a_canon_round_on_a_piece_that_is_no_episode_writes_nothing(
        self,
        run_review: Run,
        package: Path,
        put_json: PutJson,
        shipped_registry: RuleRegistry,
    ) -> None:
        before = package.read_bytes()

        status, _, err = run_review(
            "record", package, CANON_RULES, put_json("accepted.json", []), registry=shipped_registry
        )

        assert status == 2
        assert "CAN-012,CAN-013,CAN-014,CAN-015,CAN-016 judge an episode against its series" in err
        assert package.read_bytes() == before

    def test_the_stamp_needs_the_tail_that_recording_makes(self) -> None:
        with pytest.raises(ValueError, match="no tail to keep the canon round in"):
            with_canon({"brief": {}}, {"bible_sha": "a" * 64})


class TestTheCanonRecheckInsideARound:
    """A fix applied after a round edits the script; the canon pass runs again in the same round,
    and recording it renews the stamp. No cap counts it as a round.
    """

    def test_a_second_record_after_a_script_edit_renews_the_stamp(
        self,
        run_review: Run,
        write_episode: WriteEpisode,
        put_json: PutJson,
        shipped_registry: RuleRegistry,
    ) -> None:
        episode = write_episode()
        script = episode.parent / "harbour-morning.fountain"
        accepted = put_json("accepted.json", [])
        run_review("record", episode, CANON_RULES, accepted, registry=shipped_registry)
        first = tail(episode)["canon"]["script_sha256"]

        script.write_text(script.read_text(encoding="utf-8") + "\nMist.\n", encoding="utf-8")
        status, _, err = run_review(
            "record", episode, CANON_RULES, accepted, registry=shipped_registry
        )

        assert (status, err) == (0, "")
        assert tail(episode)["canon"]["script_sha256"] == sha256_of(script) != first
