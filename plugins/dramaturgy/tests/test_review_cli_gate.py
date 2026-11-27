"""`dramakit review gate` and `review record`: a judge's answer into the tail of the package."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dramakit.review_data import ReviewData
from fixtures_review import MakeReview, MakeRubric
from fixtures_review import make_class as make_class  # the fixture
from fixtures_review import make_review as make_review  # the fixture
from fixtures_review import make_rubric as make_rubric  # the fixture
from review_cli_docs import PutAnswer, PutJson, Rewrite, Run, accepted_at, tail_of
from review_cli_docs import package as package  # the fixture
from review_cli_docs import put_answer as put_answer  # the fixture
from review_cli_docs import put_json as put_json  # the fixture
from review_cli_docs import rewrite as rewrite  # the fixture
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import BEAT, IDS, SCRIPT_QUOTE, checked, good
from review_docs import review_registry as review_registry  # the fixture

OLD = {"rule": "SCR-029", "message": "An earlier round's wording."}
WAIVER = {"reason": "The quiet opening is the point.", "on": "2026-10-24"}
SCORES = [
    {"criterion": number, "score": score, "evidence": f"read field {number}"}
    for number, score in enumerate([2] * 9 + [1, 1, 1], 1)
]


@pytest.fixture
def accepted(tmp_path: Path) -> Path:
    return tmp_path / "accepted.json"


class TestGate:
    def test_a_confirmed_finding_is_written_with_the_fields_of_the_registry(
        self, run_review: Run, package: Path, put_answer: PutAnswer, accepted: Path
    ) -> None:
        status, out, err = run_review("gate", package, IDS, put_answer([good()]), accepted)

        kept = accepted_at(accepted)
        assert (status, err) == (0, "")
        assert out.splitlines()[0] == f"kept SCR-029 {BEAT}"
        assert out.splitlines()[-1] == "gate: 1 kept, 0 withdrawn, 0 unjudged"
        assert [(each["tier"], each["skill"], each["status"]) for each in kept] == [
            ("craft_default", "drama-story", "unverified")
        ]
        assert kept[0]["refs"] == ["b1", "s01"]

    def test_the_package_is_left_as_it_was(
        self, run_review: Run, package: Path, put_answer: PutAnswer, accepted: Path
    ) -> None:
        before = package.read_bytes()

        run_review("gate", package, IDS, put_answer([good()]), accepted)

        assert package.read_bytes() == before

    def test_a_clean_answer_passes_and_writes_an_empty_list(
        self, run_review: Run, package: Path, put_answer: PutAnswer, accepted: Path
    ) -> None:
        status, out, _ = run_review("gate", package, IDS, put_answer(), accepted)

        assert status == 0
        assert out.splitlines()[-1] == "gate: 0 kept, 0 withdrawn, 0 unjudged"
        assert accepted_at(accepted) == []

    def test_a_withdrawn_finding_fails_the_gate_and_the_good_one_is_still_written(
        self, run_review: Run, package: Path, put_answer: PutAnswer, accepted: Path
    ) -> None:
        wrong = good(rule="SCR-033", quote=f'{BEAT} is "a trawler leaves the quay at noon"')

        status, out, _ = run_review("gate", package, IDS, put_answer([wrong, good()]), accepted)

        assert status == 1
        assert [each["rule"] for each in accepted_at(accepted)] == ["SCR-029"]
        assert "withdrawn SCR-033" in out
        assert out.splitlines()[-1] == "gate: 1 kept, 1 withdrawn, 0 unjudged"

    def test_a_rule_the_judge_did_not_go_through_fails_the_gate(
        self, run_review: Run, package: Path, put_answer: PutAnswer, accepted: Path
    ) -> None:
        answer = put_answer(entries=[checked("SCR-009")])

        status, out, _ = run_review("gate", package, IDS, answer, accepted)

        assert status == 1
        assert "unjudged: SCR-029,SCR-033" in out

    def test_a_finding_on_a_script_line_is_held_to_the_script_beside_the_package(
        self, run_review: Run, package: Path, put_answer: PutAnswer, accepted: Path
    ) -> None:
        line = good(path="harbour-morning.fountain:3", quote=SCRIPT_QUOTE)

        status, _, _ = run_review("gate", package, IDS, put_answer([line]), accepted)

        assert status == 0
        assert [each["path"] for each in accepted_at(accepted)] == ["harbour-morning.fountain:3"]

    def test_the_same_finding_is_withdrawn_when_the_script_is_not_there(
        self,
        run_review: Run,
        package: Path,
        put_answer: PutAnswer,
        accepted: Path,
        tmp_path: Path,
    ) -> None:
        (tmp_path / "harbour-morning.fountain").unlink()
        line = good(path="harbour-morning.fountain:3", quote=SCRIPT_QUOTE)

        status, out, _ = run_review("gate", package, IDS, put_answer([line]), accepted)

        assert status == 1
        assert "withdrawn SCR-029" in out

    def test_an_answer_wrapped_in_prose_and_a_fence_is_read(
        self, run_review: Run, package: Path, put_json: PutJson, accepted: Path
    ) -> None:
        body = json.dumps({"checked": [checked(rule) for rule in IDS.split(",")], "findings": []})
        answer = put_json("answer.json", f"Here is the answer.\n```json\n{body}\n```\nDone.")

        status, out, _ = run_review("gate", package, IDS, answer, accepted)

        assert status == 0
        assert out.splitlines()[-1] == "gate: 0 kept, 0 withdrawn, 0 unjudged"

    def test_an_answer_that_is_no_json_object_stops_the_gate(
        self, run_review: Run, package: Path, put_json: PutJson, accepted: Path
    ) -> None:
        status, out, err = run_review(
            "gate", package, IDS, put_json("answer.json", "no idea"), accepted
        )

        assert (status, out) == (2, "")
        assert "needs a JSON object with a checked list and a findings list" in err
        assert not accepted.exists()

    def test_an_answer_that_is_not_there_stops_the_gate(
        self, run_review: Run, package: Path, tmp_path: Path, accepted: Path
    ) -> None:
        status, _, err = run_review("gate", package, IDS, tmp_path / "nowhere.json", accepted)

        assert status == 2
        assert "not found" in err

    def test_a_rule_the_registry_does_not_have_stops_the_gate(
        self, run_review: Run, package: Path, put_answer: PutAnswer, accepted: Path
    ) -> None:
        status, _, err = run_review("gate", package, "SCR-029,SCR-999", put_answer(), accepted)

        assert status == 2
        assert "SCR-999" in err
        assert not accepted.exists()

    def test_a_package_that_is_not_there_stops_the_gate(
        self, run_review: Run, put_answer: PutAnswer, accepted: Path, tmp_path: Path
    ) -> None:
        status, _, err = run_review("gate", tmp_path / "nowhere.json", IDS, put_answer(), accepted)

        assert status == 2
        assert "not found" in err

    def test_an_accepted_file_that_cannot_be_written_is_a_plain_message(
        self, run_review: Run, package: Path, put_answer: PutAnswer, tmp_path: Path
    ) -> None:
        nowhere = tmp_path / "missing" / "accepted.json"

        status, _, err = run_review("gate", package, IDS, put_answer(), nowhere)

        assert status == 2
        assert f"cannot write {nowhere}" in err


class TestTheRubricOfTheGate:
    def test_the_band_follows_the_cut_offs_of_the_review_data_given_to_the_command(
        self,
        run_review: Run,
        package: Path,
        put_answer: PutAnswer,
        accepted: Path,
        make_review: MakeReview,
        make_rubric: MakeRubric,
        shipped_review: ReviewData,
    ) -> None:
        answer = put_answer(rubric=SCORES)
        stricter = make_review(rubric=make_rubric(ship_from=22, revise_from=15))

        _, shipped, _ = run_review("gate", package, IDS, answer, accepted, review=shipped_review)
        _, strict, _ = run_review("gate", package, IDS, answer, accepted, review=stricter)

        assert "rubric: 21 of 24; zero on none; band ship" in shipped
        assert "band revise (total below 22)" in strict


class TestRecord:
    def test_judged_entries_of_the_rules_are_replaced_and_scripted_ones_stay(
        self,
        run_review: Run,
        package: Path,
        put_answer: PutAnswer,
        accepted: Path,
        rewrite: Rewrite,
    ) -> None:
        rewrite(package, lambda document: document["tail"]["findings"].append(OLD))
        run_review("gate", package, IDS, put_answer([good()]), accepted)

        status, out, err = run_review("record", package, "SCR-029", accepted)

        entries = tail_of(package)
        assert (status, err) == (0, "")
        assert [each["rule"] for each in entries] == ["SHT-011", "SCR-029"]
        assert entries[-1]["message"] == good()["message"]
        assert out == "record: 1 earlier finding kept, 1 judged finding written\n"

    def test_the_package_keeps_the_layout_it_had(
        self, run_review: Run, package: Path, put_answer: PutAnswer, accepted: Path
    ) -> None:
        run_review("gate", package, IDS, put_answer([good()]), accepted)

        run_review("record", package, "SCR-029", accepted)

        text = package.read_text(encoding="utf-8")
        assert text == json.dumps(json.loads(text), indent=2)

    def test_a_final_line_break_is_kept_too(
        self, run_review: Run, package: Path, put_answer: PutAnswer, accepted: Path
    ) -> None:
        package.write_text(package.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        run_review("gate", package, IDS, put_answer([good()]), accepted)

        run_review("record", package, "SCR-029", accepted)

        text = package.read_text(encoding="utf-8")
        assert text == json.dumps(json.loads(text), indent=2) + "\n"

    def test_a_missing_tail_is_made_with_empty_provenance(
        self,
        run_review: Run,
        package: Path,
        put_answer: PutAnswer,
        accepted: Path,
        rewrite: Rewrite,
    ) -> None:
        rewrite(package, lambda document: document.pop("tail"))
        run_review("gate", package, IDS, put_answer([good()]), accepted)

        status, _, _ = run_review("record", package, "SCR-029", accepted)

        document = json.loads(package.read_text(encoding="utf-8"))
        assert status == 0
        assert document["tail"]["provenance"] == {}
        assert len(document["tail"]["findings"]) == 1

    def test_findings_of_other_rules_are_refused_and_nothing_changes(
        self, run_review: Run, package: Path, put_json: PutJson
    ) -> None:
        before = package.read_bytes()
        stray = put_json("stray.json", [{"rule": "TIM-009", "message": "Not judged here."}])

        status, out, err = run_review("record", package, "SCR-029", stray)

        assert (status, out) == (2, "")
        assert "not a finding of SCR-029" in err
        assert package.read_bytes() == before

    def test_a_rule_a_script_decides_cannot_be_recorded(
        self, run_review: Run, package: Path, put_json: PutJson
    ) -> None:
        before = package.read_bytes()

        status, _, err = run_review("record", package, "TIM-009", put_json("none.json", []))

        assert status == 2
        assert "budget.script_length" in err
        assert package.read_bytes() == before

    def test_several_accepted_files_are_joined(
        self,
        run_review: Run,
        package: Path,
        put_answer: PutAnswer,
        put_json: PutJson,
        accepted: Path,
    ) -> None:
        run_review("gate", package, IDS, put_answer([good()]), accepted)
        second = put_json("second.json", [{"rule": "SCR-033", "message": "A motif twice."}])

        run_review("record", package, "SCR-029,SCR-033", accepted, second)

        assert [each["rule"] for each in tail_of(package)] == ["SHT-011", "SCR-029", "SCR-033"]

    def test_an_accepted_file_that_is_no_list_is_refused(
        self, run_review: Run, package: Path, put_json: PutJson
    ) -> None:
        status, _, err = run_review("record", package, "SCR-029", put_json("bad.json", {"a": 1}))

        assert status == 2
        assert "must hold a JSON list of findings" in err

    def test_an_accepted_file_that_is_not_there_is_refused(
        self, run_review: Run, package: Path, tmp_path: Path
    ) -> None:
        status, _, err = run_review("record", package, "SCR-029", tmp_path / "nowhere.json")

        assert status == 2
        assert "not found" in err

    def test_a_replaced_waiver_is_reported_with_its_reason(
        self,
        run_review: Run,
        package: Path,
        put_answer: PutAnswer,
        accepted: Path,
        rewrite: Rewrite,
    ) -> None:
        keyless = {**OLD, "path": BEAT, "waiver": WAIVER}
        rewrite(package, lambda document: document["tail"]["findings"].append(keyless))
        run_review("gate", package, IDS, put_answer([good()]), accepted)

        status, out, _ = run_review("record", package, "SCR-029", accepted)

        assert status == 0
        assert f"note: replaced waived SCR-029 {BEAT}: The quiet opening is the point." in out
        assert "waiver" not in tail_of(package)[-1]
