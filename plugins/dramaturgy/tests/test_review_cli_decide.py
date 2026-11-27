"""`dramakit review decide`, and how a decision made there stays through the next rounds."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from review_cli_docs import PutAnswer, PutJson, Rewrite, Run, accepted_at, tail_of
from review_cli_docs import package as package  # the fixture
from review_cli_docs import put_answer as put_answer  # the fixture
from review_cli_docs import put_json as put_json  # the fixture
from review_cli_docs import rewrite as rewrite  # the fixture
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import BEAT, IDS, good
from review_docs import review_registry as review_registry  # the fixture

DAY = date(2026, 10, 27)
LIVE_QUOTE = "the script body holds 81 words, the file 81 (script.words)"
LIVE = {
    "rule": "TIM-009",
    "tier": "craft_default",
    "severity": "warning",
    "message": "The script has 81 words in 16 s.",
    "quote": LIVE_QUOTE,
    "status": "verified",
    "skill": "drama-script",
    "path": "script.words",
    "fix_kind": "creative",
}
RELOADED = f'{BEAT} is "an empty misty harbour"; nobody acts in it'


def reword_the_beat(document: dict[str, Any]) -> None:
    """Rewrites the first beat, so that the text a finding of it quotes is gone."""
    document["script"]["beats"][0]["state_change"] = "an empty misty harbour becomes a busy morning"


def waive(rule: str = "SCR-029", path: str = BEAT, **changes: object) -> dict[str, object]:
    return {"rule": rule, "path": path, "decision": "waive", "reason": " The point. ", **changes}


def dismiss(rule: str = "SCR-029", path: str = BEAT) -> dict[str, object]:
    return {"rule": rule, "path": path, "decision": "dismiss"}


def resolve(**changes: object) -> dict[str, object]:
    note = "The beat's neighbour was moved."
    return {"rule": "SCR-029", "path": BEAT, "decision": "resolve", "note": note, **changes}


def move_a_shot(document: dict[str, Any]) -> None:
    """A fix elsewhere in the package: the text the finding quotes stays as it is."""
    document["shots"][0]["planned_s"] = document["shots"][0]["planned_s"] + 0.5


def keep(**changes: object) -> dict[str, object]:
    """A decision to keep the finding `good()` describes."""
    body = {name: good()[name] for name in ("rule", "severity", "message", "quote", "path")}
    return {**body, "decision": "keep", "reason": "Kept as it is.", **changes}


@pytest.fixture
def accepted(tmp_path: Path) -> Path:
    return tmp_path / "accepted.json"


@pytest.fixture
def judged(run_review: Run, package: Path, put_answer: PutAnswer, accepted: Path) -> Path:
    """The package after a pass found SCR-029 at the first beat and recorded it."""
    run_review("gate", package, IDS, put_answer([good()]), accepted)
    run_review("record", package, "SCR-029", accepted)
    return package


class TestDecide:
    def test_a_waiver_gets_the_reason_of_the_user_and_the_day_of_the_command(
        self, run_review: Run, judged: Path, put_json: PutJson
    ) -> None:
        file = put_json("decisions.json", [waive()])

        status, out, err = run_review("decide", judged, file, today=DAY)

        assert (status, err) == (0, "")
        assert out == f"waived SCR-029 {BEAT} on 2026-10-27\ndecide: 1 written\n"
        assert tail_of(judged)[-1]["waiver"] == {"reason": "The point.", "on": "2026-10-27"}

    def test_the_users_waiver_is_written_with_who_gave_it(
        self, run_review: Run, judged: Path, put_json: PutJson
    ) -> None:
        file = put_json("decisions.json", [waive(by="user")])

        status, _, err = run_review("decide", judged, file, today=DAY)

        assert (status, err) == (0, "")
        assert tail_of(judged)[-1]["waiver"] == {
            "reason": "The point.",
            "on": "2026-10-27",
            "by": "user",
        }

    def test_a_dismissal_marks_the_finding_as_shown_false(
        self, run_review: Run, judged: Path, put_json: PutJson
    ) -> None:
        status, out, _ = run_review("decide", judged, put_json("decisions.json", [dismiss()]))

        assert status == 0
        assert out.startswith(f"dismissed SCR-029 {BEAT}\n")
        assert tail_of(judged)[-1]["status"] == "contradicted"

    def test_the_package_keeps_the_layout_it_had(
        self, run_review: Run, judged: Path, put_json: PutJson
    ) -> None:
        run_review("decide", judged, put_json("decisions.json", [waive()]))

        text = judged.read_text(encoding="utf-8")
        assert text == json.dumps(json.loads(text), indent=2)

    @pytest.mark.parametrize(
        ("decision", "reason"),
        [
            pytest.param(waive("SHT-001", "shots"), "the override of SHT-001 is never", id="never"),
            pytest.param(waive(reason=" "), "a waiver needs the reason", id="no reason"),
            pytest.param({**waive(), "decision": "forgive"}, "decision must be one of", id="kind"),
            pytest.param(waive("SCR-999"), "needs a rule of the registry", id="unknown rule"),
            pytest.param(waive(path=""), "needs a path", id="no path"),
            pytest.param(dismiss(path="elsewhere"), "no such finding", id="not in the tail"),
            pytest.param(dismiss("TIM-009", "script.words"), "a script is right", id="a script"),
            pytest.param(waive("TIM-009", "script.words"), "--live", id="scripted, no output"),
            pytest.param("waive everything", "must be a JSON object", id="not an object"),
        ],
    )
    def test_a_refusal_names_the_reason_and_writes_nothing(
        self, run_review: Run, judged: Path, put_json: PutJson, decision: object, reason: str
    ) -> None:
        before = judged.read_bytes()

        status, out, err = run_review("decide", judged, put_json("decisions.json", [decision]))

        assert (status, err) == (1, "")
        assert reason in out
        assert out.splitlines()[-1] == "decide: 1 refused, nothing written"
        assert judged.read_bytes() == before

    def test_one_refused_decision_refuses_the_whole_file(
        self, run_review: Run, judged: Path, put_json: PutJson
    ) -> None:
        before = judged.read_bytes()
        file = put_json("decisions.json", [dismiss(), waive("SHT-001", "shots")])

        status, out, _ = run_review("decide", judged, file)

        assert status == 1
        assert "dismissed" not in out
        assert judged.read_bytes() == before

    def test_a_second_waiver_does_not_overwrite_the_first(
        self, run_review: Run, judged: Path, put_json: PutJson
    ) -> None:
        run_review("decide", judged, put_json("first.json", [waive(reason="First.")]))

        status, out, _ = run_review(
            "decide", judged, put_json("second.json", [waive(reason="Second.")])
        )

        assert status == 1
        assert "already waived on 2026-10-19" in out
        assert tail_of(judged)[-1]["waiver"] == {"reason": "First.", "on": "2026-10-19"}

    def test_a_finding_of_a_script_is_copied_from_the_check_output(
        self, run_review: Run, judged: Path, put_json: PutJson
    ) -> None:
        live = put_json("live.json", {"findings": [LIVE]})
        file = put_json("decisions.json", [waive("TIM-009", "script.words", reason="Kept.")])

        status, out, _ = run_review("decide", judged, file, "--live", live)

        entry = tail_of(judged)[-1]
        assert status == 0
        assert {name: value for name, value in entry.items() if name != "waiver"} == LIVE
        assert entry["waiver"] == {"reason": "Kept.", "on": "2026-10-19"}
        assert out.startswith("waived TIM-009 script.words on 2026-10-19\n")

    def test_a_finding_the_check_output_does_not_hold_is_refused(
        self, run_review: Run, judged: Path, put_json: PutJson
    ) -> None:
        live = put_json("live.json", {"findings": []})
        file = put_json("decisions.json", [waive("TIM-009", "script.words")])

        status, out, _ = run_review("decide", judged, file, "--live", live)

        assert status == 1
        assert "not a finding of the check output given with --live" in out

    @pytest.mark.parametrize(
        ("content", "reason"),
        [
            pytest.param([], "must hold the JSON object", id="a list"),
            pytest.param({"findings": "none"}, "findings member that is no list", id="not a list"),
            pytest.param("no idea", "is not valid JSON", id="not json"),
        ],
    )
    def test_a_check_output_that_cannot_be_read_stops_the_command(
        self, run_review: Run, judged: Path, put_json: PutJson, content: object, reason: str
    ) -> None:
        live = put_json("live.json", content)

        status, out, err = run_review(
            "decide", judged, put_json("decisions.json", [waive()]), "--live", live
        )

        assert (status, out) == (2, "")
        assert reason in err

    def test_a_check_output_that_is_not_there_stops_the_command(
        self, run_review: Run, judged: Path, put_json: PutJson, tmp_path: Path
    ) -> None:
        file = put_json("decisions.json", [waive()])

        status, _, err = run_review("decide", judged, file, "--live", tmp_path / "nowhere.json")

        assert status == 2
        assert "not found" in err

    def test_a_dismissal_takes_out_a_finding_whose_text_was_rewritten(
        self, run_review: Run, judged: Path, put_json: PutJson, rewrite: Rewrite
    ) -> None:
        rewrite(judged, reword_the_beat)

        status, out, err = run_review("decide", judged, put_json("decisions.json", [dismiss()]))

        assert (status, err) == (0, "")
        assert out == (
            f"dismissed SCR-029 {BEAT}\n"
            f"note: the finding for SCR-029 at {BEAT} is dropped: "
            "the quoted text is no longer in the artifact\n"
            "decide: 1 written\n"
        )
        assert [each["rule"] for each in tail_of(judged)] == ["SHT-011"]

    @pytest.mark.parametrize(
        ("flags", "hint"),
        [
            pytest.param(("--role", "writer"), "is kept with the decision keep", id="writer"),
            pytest.param(("--role", "reviewer"), "so record the round first", id="reviewer"),
            pytest.param((), "and the skill that writes the part keeps one", id="no role"),
        ],
    )
    def test_a_finding_the_tail_does_not_hold_is_answered_in_the_words_of_the_role(
        self, run_review: Run, package: Path, put_json: PutJson, flags: tuple[str, ...], hint: str
    ) -> None:
        file = put_json("decisions.json", [waive()])

        status, out, _ = run_review("decide", package, file, *flags)

        assert status == 1
        assert "no such finding in tail.findings; " in out
        assert hint in out

    def test_a_role_nobody_has_is_a_usage_error(
        self,
        run_review: Run,
        package: Path,
        put_json: PutJson,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        file = put_json("decisions.json", [waive()])

        with pytest.raises(SystemExit) as stop:
            run_review("decide", package, file, "--role", "judge")

        assert stop.value.code == 2
        assert "invalid choice: 'judge'" in capsys.readouterr().err

    def test_a_judged_finding_the_tail_does_not_hold_is_kept_as_the_user_wrote_it(
        self, run_review: Run, package: Path, put_json: PutJson
    ) -> None:
        status, out, err = run_review("decide", package, put_json("decisions.json", [keep()]))

        entry = tail_of(package)[-1]
        assert (status, err) == (0, "")
        assert out.startswith(f"kept SCR-029 {BEAT} on 2026-10-19\n")
        assert entry["message"] == good()["message"]
        assert entry["waiver"] == {"reason": "Kept as it is.", "on": "2026-10-19"}
        assert entry["status"] == "unverified"

    def test_a_kept_finding_the_package_does_not_back_is_refused(
        self, run_review: Run, package: Path, put_json: PutJson
    ) -> None:
        before = package.read_bytes()
        lost = keep(quote=f'{BEAT} is "a trawler leaves the quay at noon"')

        status, out, _ = run_review("decide", package, put_json("decisions.json", [lost]))

        assert status == 1
        assert "not in the artifact" in out
        assert package.read_bytes() == before

    @pytest.mark.parametrize(
        ("content", "reason"),
        [
            pytest.param([], "must hold a non-empty list of decisions", id="empty"),
            pytest.param({"rule": "SCR-029"}, "must hold a JSON list of decisions", id="object"),
            pytest.param("[", "is not valid JSON", id="broken"),
        ],
    )
    def test_a_file_of_decisions_that_cannot_be_used_stops_the_command(
        self, run_review: Run, judged: Path, put_json: PutJson, content: object, reason: str
    ) -> None:
        before = judged.read_bytes()

        status, out, err = run_review("decide", judged, put_json("decisions.json", content))

        assert (status, out) == (2, "")
        assert reason in err
        assert judged.read_bytes() == before

    def test_a_package_that_is_not_there_stops_the_command(
        self, run_review: Run, put_json: PutJson, tmp_path: Path
    ) -> None:
        status, _, err = run_review(
            "decide", tmp_path / "nowhere.json", put_json("decisions.json", [waive()])
        )

        assert status == 2
        assert "not found" in err


class TestResolve:
    def test_a_package_unchanged_since_the_round_cannot_resolve(
        self, run_review: Run, judged: Path, put_json: PutJson
    ) -> None:
        before = judged.read_bytes()

        status, out, _ = run_review("decide", judged, put_json("decisions.json", [resolve()]))

        assert status == 1
        assert "the package is unchanged since the round that judged the finding" in out
        assert judged.read_bytes() == before

    def test_a_fix_elsewhere_lets_the_finding_be_resolved_with_its_note(
        self, run_review: Run, judged: Path, put_json: PutJson, rewrite: Rewrite
    ) -> None:
        rewrite(judged, move_a_shot)

        status, out, _ = run_review("decide", judged, put_json("decisions.json", [resolve()]))

        assert status == 0
        assert out.startswith(f"resolved SCR-029 {BEAT}\n")
        assert tail_of(judged)[-1]["resolution"] == {
            "note": "The beat's neighbour was moved.",
            "on": "2026-10-19",
        }

    def test_a_round_that_finds_it_again_opens_it_again(
        self,
        run_review: Run,
        judged: Path,
        put_json: PutJson,
        rewrite: Rewrite,
        put_answer: PutAnswer,
        accepted: Path,
    ) -> None:
        rewrite(judged, move_a_shot)
        run_review("decide", judged, put_json("decisions.json", [resolve()]))

        run_review("gate", judged, IDS, put_answer([good()]), accepted)
        status, out, _ = run_review("record", judged, "SCR-029", accepted)

        assert status == 0
        assert "the resolution for SCR-029" in out
        assert "resolution" not in tail_of(judged)[-1]


class TestDecisionsThatStayDecided:
    @staticmethod
    def next_round(
        run_review: Run,
        package: Path,
        put_answer: PutAnswer,
        accepted: Path,
        *findings: dict[str, object],
    ) -> tuple[str, str]:
        """Gates the answer of a judge who reports `findings` and records what the gate kept."""
        _, gated, _ = run_review("gate", package, IDS, put_answer(list(findings)), accepted)
        _, recorded, _ = run_review("record", package, "SCR-029", accepted)
        return gated, recorded

    def test_a_waiver_is_carried_onto_the_same_finding_of_the_next_round(
        self,
        run_review: Run,
        judged: Path,
        put_json: PutJson,
        put_answer: PutAnswer,
        accepted: Path,
    ) -> None:
        run_review("decide", judged, put_json("decisions.json", [waive()]), today=DAY)

        gated, _ = self.next_round(run_review, judged, put_answer, accepted, good())

        assert f"kept SCR-029 {BEAT} (earlier decision carried)" in gated
        assert accepted_at(accepted)[0]["waiver"] == {"reason": "The point.", "on": "2026-10-27"}
        assert tail_of(judged)[-1]["waiver"] == {"reason": "The point.", "on": "2026-10-27"}

    def test_the_user_stays_named_on_a_waiver_carried_to_the_next_round(
        self,
        run_review: Run,
        judged: Path,
        put_json: PutJson,
        put_answer: PutAnswer,
        accepted: Path,
    ) -> None:
        run_review("decide", judged, put_json("decisions.json", [waive(by="user")]), today=DAY)

        self.next_round(run_review, judged, put_answer, accepted, good())

        assert tail_of(judged)[-1]["waiver"] == {
            "reason": "The point.",
            "on": "2026-10-27",
            "by": "user",
        }

    def test_a_waiver_stays_when_the_judge_does_not_report_the_finding_again(
        self,
        run_review: Run,
        judged: Path,
        put_json: PutJson,
        put_answer: PutAnswer,
        accepted: Path,
    ) -> None:
        run_review("decide", judged, put_json("decisions.json", [waive()]), today=DAY)

        self.next_round(run_review, judged, put_answer, accepted)

        assert [each["rule"] for each in tail_of(judged)] == ["SHT-011", "SCR-029"]
        assert tail_of(judged)[-1]["waiver"] == {"reason": "The point.", "on": "2026-10-27"}

    def test_a_finding_nobody_decided_goes_when_the_judge_does_not_report_it_again(
        self, run_review: Run, judged: Path, put_answer: PutAnswer, accepted: Path
    ) -> None:
        self.next_round(run_review, judged, put_answer, accepted)

        assert [each["rule"] for each in tail_of(judged)] == ["SHT-011"]

    def test_other_quoted_text_opens_the_finding_again_and_the_user_is_told(
        self,
        run_review: Run,
        judged: Path,
        put_json: PutJson,
        put_answer: PutAnswer,
        accepted: Path,
    ) -> None:
        run_review("decide", judged, put_json("decisions.json", [waive()]), today=DAY)
        reworded = good(quote=RELOADED)

        gated, recorded = self.next_round(run_review, judged, put_answer, accepted, reworded)

        reopened = (
            f"the waiver of 2026-10-27 for SCR-029 at {BEAT} was given for other quoted text, "
            "so the finding is open again"
        )
        assert f"note: {reopened}" in gated
        assert f"note: {reopened}" in recorded
        assert "waiver" not in accepted_at(accepted)[0]
        assert [each["rule"] for each in tail_of(judged)] == ["SHT-011", "SCR-029"]
        assert "waiver" not in tail_of(judged)[-1]

    def test_a_dismissal_is_carried_too(
        self,
        run_review: Run,
        judged: Path,
        put_json: PutJson,
        put_answer: PutAnswer,
        accepted: Path,
    ) -> None:
        run_review("decide", judged, put_json("decisions.json", [dismiss()]))

        self.next_round(run_review, judged, put_answer, accepted, good())

        assert accepted_at(accepted)[0]["status"] == "contradicted"
        assert tail_of(judged)[-1]["status"] == "contradicted"

    def test_a_finding_the_user_kept_is_carried_like_a_waived_one(
        self,
        run_review: Run,
        package: Path,
        put_json: PutJson,
        put_answer: PutAnswer,
        accepted: Path,
    ) -> None:
        run_review("decide", package, put_json("decisions.json", [keep()]), today=DAY)

        gated, _ = self.next_round(run_review, package, put_answer, accepted, good())

        assert "(earlier decision carried)" in gated
        assert [each["rule"] for each in tail_of(package)] == ["SHT-011", "SCR-029"]
        assert tail_of(package)[-1]["waiver"] == {"reason": "Kept as it is.", "on": "2026-10-27"}

    def test_a_waiver_goes_when_the_text_it_was_given_for_is_gone_from_the_package(
        self,
        run_review: Run,
        judged: Path,
        put_json: PutJson,
        put_answer: PutAnswer,
        accepted: Path,
        rewrite: Rewrite,
    ) -> None:
        run_review("decide", judged, put_json("decisions.json", [waive()]), today=DAY)
        rewrite(judged, reword_the_beat)

        _, recorded = self.next_round(run_review, judged, put_answer, accepted)

        assert "is dropped: the quoted text is no longer in the artifact" in recorded
        assert [each["rule"] for each in tail_of(judged)] == ["SHT-011"]
