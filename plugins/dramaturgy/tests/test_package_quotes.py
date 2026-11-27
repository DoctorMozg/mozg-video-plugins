"""PKG-011: a reviewer's findings quote text that is in the artifact, and name a place that is."""

from __future__ import annotations

import pytest
from artifact_docs import MakeArtifact
from artifact_docs import make_artifact as make_artifact  # the fixture
from document_edits import Json
from dramakit.findings import FixKind
from dramakit.package_artifact import Artifact
from dramakit.package_inputs import read_artifact
from dramakit.package_quotes import (
    STAND_IN,
    Gap,
    QuoteGap,
    findings_quoted,
    quote_gap,
    repeats_message,
)
from dramakit.subject import Unavailable
from package_docs import MakeSubject, judging, one, paths
from quote_docs import (
    IDEA,
    MESSAGE,
    NO_REVIEWER_FINDING,
    REVIEWED,
    SOUND,
    EarlySubject,
    Judged,
    recording,
)
from quote_docs import early as early  # the fixture
from quote_docs import judged as judged  # the fixture


class TestFindingsThatQuote:
    def test_a_sound_finding_of_a_reviewer_passes(self, judged: Judged) -> None:
        assert findings_quoted(judged(recording())) == []

    @pytest.mark.parametrize(
        ("path", "quote"),
        [
            pytest.param(
                "shots[3].action",
                'shots[3].action reads "the boat drifts out through the harbour mouth"',
                id="a member of a shot",
            ),
            pytest.param(
                "shots",
                'shots[0].action reads "moored fishing boats rock gently, nobody in frame"',
                id="a section that holds the text",
            ),
            pytest.param(
                "tail.provenance.profile_revs.voice_profile",
                IDEA,
                id="a place of the package that a reviewer does not read",
            ),
            pytest.param(
                "harbour-morning.fountain:8",
                'line 8 reads "coils a wet rope on the pier, slowly"',
                id="a line of the script",
            ),
        ],
    )
    def test_a_place_of_the_package_or_of_its_script_will_do(
        self, judged: Judged, path: str, quote: str
    ) -> None:
        assert findings_quoted(judged(recording(path=path, quote=quote))) == []

    def test_a_quote_that_holds_the_message_and_more_is_a_quote(self, judged: Judged) -> None:
        edits = recording(quote=f"{MESSAGE} {IDEA}")

        assert findings_quoted(judged(edits)) == []

    @pytest.mark.parametrize("rule", ["PKG-003", "XXX-001"], ids=["a script rule", "no rule"])
    def test_a_finding_of_a_rule_no_reviewer_decides_is_not_held_to_it(
        self, judged: Judged, rule: str
    ) -> None:
        edits = {
            "tail.findings": lambda old: [
                *old,
                SOUND,
                {**SOUND, "rule": rule, "quote": None, "path": None},
            ]
        }

        assert findings_quoted(judged(edits)) == []


class TestTheQuote:
    @pytest.mark.parametrize(
        "quote",
        [
            pytest.param(None, id="none at all"),
            pytest.param("", id="empty"),
            pytest.param("   \n ", id="only white space"),
        ],
    )
    def test_a_finding_that_quotes_nothing_is_a_finding(
        self, judged: Judged, quote: str | None
    ) -> None:
        issue = one(findings_quoted(judged(recording(quote=quote))))

        assert (issue.path, issue.message) == (
            "tail.findings[1].quote",
            "The finding of PKG-009 quotes nothing, "
            "so it does not say which field and condition were checked.",
        )

    @pytest.mark.parametrize(
        "quote",
        [
            pytest.param(MESSAGE, id="the message itself"),
            pytest.param(MESSAGE.upper(), id="the message in capitals"),
            pytest.param(
                "  The idea needs   more time than the 16 seconds there are.\n", id="spaced"
            ),
        ],
    )
    def test_a_finding_that_quotes_its_own_message_is_a_finding(
        self, judged: Judged, quote: str
    ) -> None:
        issue = one(findings_quoted(judged(recording(quote=quote))))

        assert (issue.path, issue.message) == (
            "tail.findings[1].quote",
            "The finding of PKG-009 quotes its own message, "
            "so it does not say which field and condition were checked.",
        )

    def test_the_quote_of_the_finding_says_what_the_check_holds_it_to(self, judged: Judged) -> None:
        issue = one(findings_quoted(judged(recording(quote=None))))

        assert issue.quote == f"tail.findings[1].quote is empty; {STAND_IN}"

    def test_the_stand_in_is_said_in_words(self) -> None:
        assert STAND_IN == (
            "as a stand-in for quoting the field and the condition, a reviewer's finding needs "
            "a path that exists in the package or the script, and a quote that is not empty, "
            "is not its message and holds, in double quotes, text that lies under that path"
        )

    def test_the_fix_is_for_the_reviewer_to_make(self, judged: Judged) -> None:
        issue = one(findings_quoted(judged(recording(quote=None))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Quote the field and the condition that were checked, "
            "such as `shots[2].planned_s is 4, and the beat needs 6`.",
        )


class TestTheQuotedText:
    def test_a_quote_with_no_double_quoted_text_is_a_finding(self, judged: Judged) -> None:
        quote = "brief.runtime_s is 16, and the three beats ask for 25 seconds of action"

        issue = one(findings_quoted(judged(recording(quote=quote, path="brief.runtime_s"))))

        assert (issue.path, issue.message, issue.quote) == (
            "tail.findings[1].quote",
            "The finding of PKG-009 quotes no text of the package or the script in double "
            "quotes, so what it checked cannot be found.",
            "tail.findings[1].quote holds no double-quoted text of 3 characters or more, "
            "nor the whole value at its path; "
            f"{STAND_IN}",
        )

    def test_the_fix_for_a_quote_with_no_text_shows_how_to_quote_it(self, judged: Judged) -> None:
        issue = one(findings_quoted(judged(recording(quote="brief.runtime_s is 16"))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Quote the text that was checked in double quotes, "
            'such as `shots[2].action reads "moored fishing boats rock"`.',
        )

    def test_a_piece_too_short_to_prove_anything_is_no_text(self, judged: Judged) -> None:
        quote = 'brief.runtime_s is "16"'

        issue = one(findings_quoted(judged(recording(quote=quote, path="brief.runtime_s"))))

        assert "quotes no text of the package or the script in double quotes" in issue.message

    def test_text_the_package_and_the_script_lack_is_a_finding(self, judged: Judged) -> None:
        quote = 'brief.idea reads "a trawler leaves the quay at noon"'

        issue = one(findings_quoted(judged(recording(quote=quote))))

        assert (issue.path, issue.message, issue.quote) == (
            "tail.findings[1].quote",
            "The finding of PKG-009 quotes 'a trawler leaves the quay at noon', "
            "which is no text of the package or the script.",
            "tail.findings[1].quote quotes 'a trawler leaves the quay at noon', "
            f"which neither the package nor the script holds; {STAND_IN}",
        )

    def test_the_fix_for_text_that_is_not_there_names_the_remedy(self, judged: Judged) -> None:
        quote = 'brief.idea reads "a trawler leaves the quay at noon"'

        issue = one(findings_quoted(judged(recording(quote=quote))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Quote the text as the package or the script has it, "
            "or judge the rule again if the text has changed since.",
        )

    def test_text_of_the_package_that_has_changed_since_the_review_is_a_finding(
        self, judged: Judged
    ) -> None:
        edits = {**recording(), "brief.idea": "A trawler leaves the quay at noon."}

        issue = one(findings_quoted(judged(edits)))

        assert "which is no text of the package or the script" in issue.message

    def test_a_finding_judged_on_an_older_package_is_called_stale_with_its_fix(
        self, judged: Judged
    ) -> None:
        edits = {**recording(judged_sha256="0" * 64), "brief.idea": "A trawler leaves at noon."}

        issue = one(findings_quoted(judged(edits)))

        assert "is stale" in issue.message
        assert "the package changed since the round that judged it" in issue.message
        assert "dramakit shots set" in (issue.suggested_fix or "")

    def test_a_finding_judged_on_this_package_with_a_lost_quote_is_not_called_stale(
        self, judged: Judged
    ) -> None:
        digest = read_artifact(judged()).digest

        issue = one(
            findings_quoted(
                judged(recording(judged_sha256=digest, quote='brief.idea reads "no such idea"'))
            )
        )

        assert "is stale" not in issue.message
        assert "which is no text of the package or the script" in issue.message

    def test_what_an_earlier_finding_said_is_no_text_of_the_package(self, judged: Judged) -> None:
        quote = 'tail.findings[0].message reads "all four shots are planned at the same length"'

        issue = one(findings_quoted(judged(recording(quote=quote))))

        assert "which is no text of the package or the script" in issue.message

    def test_text_that_lies_elsewhere_than_the_path_is_a_finding(self, judged: Judged) -> None:
        issue = one(findings_quoted(judged(recording(path="shots[1].action"))))

        assert (issue.path, issue.message, issue.quote) == (
            "tail.findings[1].quote",
            "The finding of PKG-009 quotes text that does not lie under 'shots[1].action'.",
            f"tail.findings[1].quote quotes text that is not below 'shots[1].action'; {STAND_IN}",
        )

    def test_the_fix_for_text_under_another_path_names_both_remedies(self, judged: Judged) -> None:
        issue = one(findings_quoted(judged(recording(path="shots[1].action"))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give the place that holds the quoted text, or quote text from 'shots[1].action'.",
        )

    def test_a_line_of_the_script_must_hold_the_text(self, judged: Judged) -> None:
        quote = 'line 3 reads "coils a wet rope on the pier"'
        edits = recording(path="harbour-morning.fountain:3", quote=quote)

        issue = one(findings_quoted(judged(edits)))

        assert "does not lie under 'harbour-morning.fountain:3'" in issue.message

    @pytest.mark.parametrize(
        "quote",
        [
            pytest.param('brief.idea reads "A Fisherman   COILS his rope"', id="case and spacing"),
            pytest.param(
                'brief.idea reads "a fisherman coils ... into his blue boat"', id="an ellipsis"
            ),
            pytest.param(
                'brief.idea reads "a fisherman coils his rope" and "slips out through the mist"',
                id="two pieces",
            ),
        ],
    )
    def test_the_text_is_found_however_the_reviewer_cut_and_cased_it(
        self, judged: Judged, quote: str
    ) -> None:
        assert findings_quoted(judged(recording(quote=quote))) == []

    def test_a_quote_with_a_fault_of_shape_is_not_looked_up_as_well(self, judged: Judged) -> None:
        edits = recording(quote=MESSAGE, path="shots[9].action")

        assert paths(findings_quoted(judged(edits))) == [
            "tail.findings[1].quote",
            "tail.findings[1].path",
        ]


class TestThePlace:
    @pytest.mark.parametrize(
        "path",
        [
            pytest.param(None, id="none at all"),
            pytest.param(" ", id="only white space"),
        ],
    )
    def test_a_finding_with_no_path_is_a_finding(self, judged: Judged, path: str | None) -> None:
        issue = one(findings_quoted(judged(recording(path=path))))

        assert (issue.path, issue.message, issue.quote) == (
            "tail.findings[1].path",
            "The finding of PKG-009 names no place in the package or the script.",
            f"tail.findings[1].path is missing; {STAND_IN}",
        )

    @pytest.mark.parametrize(
        "path",
        [
            pytest.param("shots[9].action", id="a shot there is not"),
            pytest.param("brief.mood", id="a member the contract lacks"),
            pytest.param("shots[s99]", id="an id no shot has"),
            pytest.param("harbour-morning.fountain:0", id="line 0 of the script"),
            pytest.param("other.fountain:3", id="a line of another file"),
            pytest.param("the whole package", id="words"),
        ],
    )
    def test_a_path_that_is_no_place_is_a_finding(self, judged: Judged, path: str) -> None:
        issue = one(findings_quoted(judged(recording(path=path))))

        assert (issue.path, issue.message) == (
            "tail.findings[1].path",
            f"The finding of PKG-009 names {path!r}, "
            "which is no place in the package or the script.",
        )

    def test_the_fix_names_a_place_to_give(self, judged: Judged) -> None:
        issue = one(findings_quoted(judged(recording(path="shots[9]"))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give a place the package has, such as `shots[2].action`, "
            "or a line of the script, such as `harbour.fountain:12`.",
        )


BEAT_TEXT = "an empty misty harbour becomes a working morning"
BEAT_QUOTE = f'script.beats[0].state_change reads "{BEAT_TEXT}"'
# A beat written in front of the others, so that every beat moves down one place.
NEW_BEAT = {"id": "b0", "start_s": 0, "end_s": 1, "state_change": "the night shift ends"}


def inserting_a_first_beat(**changes: object) -> Json:
    """The edits that record a finding and then write a new beat before all the others."""
    return {**recording(**changes), "script.beats": lambda old: [NEW_BEAT, *old]}


class TestPlacesNamedByTheIdOfAnItem:
    @pytest.mark.parametrize(
        ("path", "quote"),
        [
            pytest.param(
                "shots[s04].action",
                'shots[3].action reads "the boat drifts out through the harbour mouth"',
                id="a member of a shot",
            ),
            pytest.param("script.beats[b1].state_change", BEAT_QUOTE, id="a member of a beat"),
            pytest.param("script.beats[b1]", BEAT_QUOTE, id="a whole beat"),
            pytest.param("shots[s01].camera", 'shots[s01].camera.size is "wide"', id="no text"),
        ],
    )
    def test_the_item_with_the_id_is_looked_in(self, judged: Judged, path: str, quote: str) -> None:
        assert findings_quoted(judged(recording(path=path, quote=quote))) == []

    def test_text_that_lies_in_another_item_is_a_finding(self, judged: Judged) -> None:
        edits = recording(path="script.beats[b2].state_change", quote=BEAT_QUOTE)

        issue = one(findings_quoted(judged(edits)))

        assert issue.message == (
            "The finding of PKG-009 quotes text that does not lie under "
            "'script.beats[b2].state_change'."
        )

    def test_an_id_that_names_no_item_is_no_place(self, judged: Judged) -> None:
        issue = one(findings_quoted(judged(recording(path="shots[s99].action"))))

        assert issue.message == (
            "The finding of PKG-009 names 'shots[s99].action', "
            "which is no place in the package or the script."
        )

    @pytest.mark.parametrize(
        "path", ["script.beats[0].state_change", "script.beats[b1].state_change"]
    )
    def test_a_position_and_an_id_are_one_place(self, judged: Judged, path: str) -> None:
        assert findings_quoted(judged(recording(path=path, quote=BEAT_QUOTE))) == []

    def test_an_id_holds_when_a_beat_is_written_in_front_of_the_others(
        self, judged: Judged
    ) -> None:
        edits = inserting_a_first_beat(path="script.beats[b1].state_change", quote=BEAT_QUOTE)

        assert findings_quoted(judged(edits)) == []

    def test_a_position_does_not_hold_when_a_beat_is_written_in_front_of_the_others(
        self, judged: Judged
    ) -> None:
        edits = inserting_a_first_beat(path="script.beats[0].state_change", quote=BEAT_QUOTE)

        issue = one(findings_quoted(judged(edits)))

        assert "does not lie under 'script.beats[0].state_change'" in issue.message


class TestWithoutAReviewerFinding:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_of_the_contract_hold_none_and_the_check_is_skipped(
        self, judged: Judged, base: str
    ) -> None:
        with pytest.raises(Unavailable, match=NO_REVIEWER_FINDING):
            findings_quoted(judged(base=base))

    @pytest.mark.parametrize("rule", ["PKG-003", "XXX-001"], ids=["a script rule", "no rule"])
    def test_findings_of_rules_no_reviewer_decides_leave_nothing_to_hold_to_a_quote(
        self, judged: Judged, rule: str
    ) -> None:
        with pytest.raises(Unavailable, match=NO_REVIEWER_FINDING):
            findings_quoted(judged(recording(rule=rule, quote=None, path=None)))

    def test_the_run_that_does_not_name_the_reviewer_rules_is_told_so_first(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="did not say which rules a reviewer decides"):
            findings_quoted(make_subject())


class TestSeveralFindings:
    def test_a_finding_with_two_faults_is_two_findings(self, judged: Judged) -> None:
        issues = findings_quoted(judged(recording(quote=None, path=None)))

        assert paths(issues) == ["tail.findings[1].quote", "tail.findings[1].path"]

    def test_every_reviewer_finding_is_looked_at_by_its_place_in_the_list(
        self, judged: Judged
    ) -> None:
        edits = {
            "tail.findings": lambda old: [
                *old[:1],
                {**SOUND, "quote": None},
                SOUND,
                {**SOUND, "rule": "PKG-010", "path": "shots[9]"},
                {**SOUND, "quote": 'brief.idea reads "a trawler leaves the quay at noon"'},
                *old[1:],
            ]
        }

        assert paths(findings_quoted(judged(edits))) == [
            "tail.findings[1].quote",
            "tail.findings[3].path",
            "tail.findings[4].quote",
        ]

    def test_a_rule_the_run_does_not_have_a_reviewer_decide_is_left_alone(
        self, judged: Judged
    ) -> None:
        edits = {
            "tail.findings": lambda old: [
                *old,
                {**SOUND, "quote": None},
                {**SOUND, "rule": "PKG-010"},
            ]
        }

        assert findings_quoted(judging(judged(edits), "PKG-010")) == []


class TestBeforeTheScriptAndThePartsAreThere:
    def test_a_sound_finding_passes_at_the_first_stage(self, early: EarlySubject) -> None:
        assert findings_quoted(early("brief")) == []

    def test_a_finding_that_quotes_nothing_is_found_at_the_first_stage(
        self, early: EarlySubject
    ) -> None:
        issue = one(findings_quoted(early("brief", quote=None)))

        assert issue.path == "tail.findings[1].quote"

    def test_a_place_of_a_part_that_is_written_is_judged(self, early: EarlySubject) -> None:
        quote = 'script.beats[0].anchor reads "Mist lies on flat water"'
        sound = findings_quoted(early("story", path="script.beats[0].anchor", quote=quote))
        bad = findings_quoted(early("story", path="script.beats[9].anchor", quote=quote))

        assert (sound, paths(bad)) == ([], ["tail.findings[1].path"])

    def test_a_line_of_the_script_cannot_be_judged_before_the_script_is_read(
        self, early: EarlySubject
    ) -> None:
        with pytest.raises(Unavailable, match="the Fountain script is not read yet"):
            findings_quoted(early("story", path="harbour-morning.fountain:7"))

    def test_text_that_only_the_script_could_hold_cannot_be_judged_before_it_is_read(
        self, early: EarlySubject
    ) -> None:
        quote = 'script.beats[0].anchor reads "nothing else moves"'

        with pytest.raises(Unavailable, match="the Fountain script is not read yet"):
            findings_quoted(early("story", path="script.beats[0].anchor", quote=quote))

    def test_a_place_of_a_part_not_written_cannot_be_judged_yet(self, early: EarlySubject) -> None:
        with pytest.raises(Unavailable, match="shots is not written yet"):
            findings_quoted(early("brief", path="shots[3].action"))


class TestWithoutWhatTheRunShouldHand:
    def test_a_run_that_did_not_say_which_rules_a_reviewer_decides_cannot_tell(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="did not say which rules a reviewer decides"):
            findings_quoted(make_subject(recording(quote=None)))

    def test_a_run_that_did_not_hand_the_artifact_cannot_look_the_text_up(
        self, make_subject: MakeSubject
    ) -> None:
        subject = judging(make_subject(recording()), *REVIEWED)

        with pytest.raises(Unavailable, match="did not hand the checks what a reviewer reads"):
            findings_quoted(subject)

    def test_a_run_with_no_text_to_look_up_needs_no_artifact(
        self, make_subject: MakeSubject
    ) -> None:
        subject = judging(make_subject(recording(quote=None)), *REVIEWED)

        assert paths(findings_quoted(subject)) == ["tail.findings[1].quote"]

    def test_a_run_with_no_reviewer_finding_needs_no_artifact(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match=NO_REVIEWER_FINDING):
            findings_quoted(judging(make_subject(), *REVIEWED))


class TestTheOneCheck:
    """`quote_gap` is what `review gate` and the check hold a quote to; both read it from here."""

    def test_text_in_the_artifact_and_under_the_path_leaves_no_gap(
        self, make_artifact: MakeArtifact
    ) -> None:
        assert quote_gap(IDEA, "brief.idea", make_artifact()) is None

    def test_a_quote_with_no_double_quoted_text_has_a_gap_of_that_kind(
        self, make_artifact: MakeArtifact
    ) -> None:
        gap = quote_gap("brief.idea is a sentence", "brief.idea", make_artifact())

        assert gap == QuoteGap(Gap.NO_EXCERPT, "")
        assert gap.reason == "the quote holds no double-quoted excerpt of the artifact"

    def test_the_first_text_the_artifact_lacks_is_named(self, make_artifact: MakeArtifact) -> None:
        quote = 'reads "a fisherman coils his rope" and "a gull lands" and "a crab waves"'

        gap = quote_gap(quote, "brief.idea", make_artifact())

        assert gap == QuoteGap(Gap.NOT_FOUND, "a gull lands")
        assert gap.reason == "quoted text is not in the artifact: 'a gull lands'"

    def test_text_under_another_place_names_the_place(self, make_artifact: MakeArtifact) -> None:
        gap = quote_gap(IDEA, "shots[1].action", make_artifact())

        assert gap == QuoteGap(Gap.NOT_UNDER_PATH, "shots[1].action")
        assert gap.reason == "no quoted text lies under shots[1].action"

    def test_one_of_several_texts_under_the_path_is_enough(
        self, make_artifact: MakeArtifact
    ) -> None:
        quote = 'reads "a fisherman coils his rope" and "a wet rope on the pier"'

        assert quote_gap(quote, "shots[1].action", make_artifact()) is None

    def test_a_path_that_is_no_place_is_left_to_the_caller(
        self, make_artifact: MakeArtifact
    ) -> None:
        assert quote_gap(IDEA, "shots[9].action", make_artifact()) is None

    def test_a_place_with_no_text_below_it_holds_no_text_against_the_quote(
        self, make_artifact: MakeArtifact
    ) -> None:
        assert quote_gap(IDEA, "brief.runtime_s", make_artifact()) is None

    def test_a_quote_that_says_what_the_message_says_repeats_it(self) -> None:
        assert repeats_message("  THE  idea\nneeds more", "The idea needs more") is True
        assert repeats_message(f"{MESSAGE} {IDEA}", MESSAGE) is False


class TestShortValueQuotes:
    """A piece under `MIN_EXCERPT` counts only as the whole value at the quoted path."""

    FACT = "series_delta.facts_established[0].fact"

    def artifact(self, value: str) -> Artifact:
        return Artifact.of({"series_delta": {"facts_established": [{"fact": value}]}}, None)

    def test_a_short_quote_equal_to_the_value_at_the_path_leaves_no_gap(self) -> None:
        quote = f'{self.FACT} is "f1"'

        assert quote_gap(quote, self.FACT, self.artifact("f1")) is None

    def test_the_whole_value_is_compared_in_quote_form(self) -> None:
        assert quote_gap(f'{self.FACT} is "F1"', self.FACT, self.artifact("f1")) is None

    def test_a_short_quote_is_found_under_a_section_that_holds_the_value(self) -> None:
        assert quote_gap('is "f1"', "series_delta", self.artifact("f1")) is None

    @pytest.mark.parametrize("value", ["f12", "the f1 fact of the episode"])
    def test_a_short_quote_that_is_only_part_of_the_value_is_no_excerpt(self, value: str) -> None:
        gap = quote_gap(f'{self.FACT} is "f1"', self.FACT, self.artifact(value))

        assert gap == QuoteGap(Gap.NO_EXCERPT, "")

    def test_a_short_quote_equal_to_a_value_elsewhere_is_no_excerpt(self) -> None:
        artifact = Artifact.of({"a": {"fact": "f1"}, "b": {"fact": "f2"}}, None)

        assert quote_gap('is "f1"', "b.fact", artifact) == QuoteGap(Gap.NO_EXCERPT, "")

    def test_a_fragment_of_two_characters_at_no_matching_value_is_no_excerpt(
        self, make_artifact: MakeArtifact
    ) -> None:
        gap = quote_gap('brief.idea reads "ab"', "brief.idea", make_artifact())

        assert gap == QuoteGap(Gap.NO_EXCERPT, "")
