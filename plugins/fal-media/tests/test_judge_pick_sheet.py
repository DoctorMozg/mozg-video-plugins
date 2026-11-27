"""`falkit judge pick`: two passed takes of a key shot written out in both orders."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_judge_docs import a_clip_request
from fal_judge_rig import digest_of
from fal_pair_docs import Drawing
from fal_pick_docs import KEYED, MakeRig, pick, sheets_of
from fal_pick_docs import make_rig as make_rig  # the fixture
from fal_plan_docs import Json
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.judge_pick_sheet import ASK, PICK_ANSWER_EXAMPLE


def side(sheet: Json, name: str) -> Json:
    found = sheet[name]
    assert isinstance(found, dict)
    return found


def tries(sheet: Json) -> tuple[object, object]:
    return side(sheet, "first")["attempt"], side(sheet, "second")["attempt"]


def pictures_of(sheet: Json, name: str) -> list[object]:
    found = side(sheet, name)["pictures"]
    assert isinstance(found, list)
    return found


def without(document: Json, *names: str) -> Json:
    return {key: value for key, value in document.items() if key not in names}


class TestTheTwoOrders:
    def test_the_two_sheets_differ_only_in_order(self, make_rig: MakeRig) -> None:
        one, two = sheets_of(make_rig("pass", "pass"))

        assert (two["first"], two["second"]) == (one["second"], one["first"])
        assert without(two, "sheet", "order", "first", "second", "file") == without(
            one, "sheet", "order", "first", "second", "file"
        )

    def test_the_earlier_try_comes_first_in_sheet_one(self, make_rig: MakeRig) -> None:
        one, two = sheets_of(make_rig("pass", "pass"))

        assert (one["order"], *tries(one)) == (1, 1, 2)
        assert (two["order"], *tries(two)) == (2, 2, 1)

    def test_each_order_has_a_code_of_its_own(self, make_rig: MakeRig) -> None:
        one, two = sheets_of(make_rig("pass", "pass"))

        assert one["sheet"] != two["sheet"]
        assert len(str(one["sheet"])) == len(str(two["sheet"])) == 12

    def test_a_retake_that_passed_stands_in_for_a_candidate_sent_back(
        self, make_rig: MakeRig
    ) -> None:
        one, _ = sheets_of(make_rig("pass", "redo", "pass"))

        assert tries(one) == (1, 3)


class TestTheSheetFile:
    def test_it_holds_the_shots_premise_both_takes_and_the_question(
        self, make_rig: MakeRig
    ) -> None:
        one, _ = sheets_of(make_rig("pass", "pass"))

        text = Path(str(one["file"])).read_text(encoding="utf-8")

        assert text.startswith("pick sheet 1 of 2: shot s1, request shot, plan demo\n")
        assert f"sheet code: {one['sheet']}\n" in text
        assert "  key: opening, the shot that opens the piece\n" in text
        assert "  prompt: waves\n" in text
        pictures = [*pictures_of(one, "first"), *pictures_of(one, "second")]
        assert pictures
        assert all(f"  {path}\n" in text for path in pictures)
        assert f"question: {ASK}\n" in text
        assert PICK_ANSWER_EXAMPLE in text

    def test_it_tells_no_try_apart(self, make_rig: MakeRig) -> None:
        one, two = sheets_of(make_rig("pass", "pass"))

        for sheet in (one, two):
            text = Path(str(sheet["file"])).read_text(encoding="utf-8")
            assert "try" not in text
            assert "shot-t1" not in text
            assert "shot-t2" not in text

    def test_the_premise_classes_of_the_shot_are_named(self, make_rig: MakeRig) -> None:
        rig = make_rig("pass", "pass", requests=(KEYED | {"premise": ["reflection"]},))
        one, _ = sheets_of(rig)

        text = Path(str(one["file"])).read_text(encoding="utf-8")

        assert "  what generators get wrong in it: reflection\n" in text


class TestThePictures:
    def test_each_take_is_drawn_once_into_a_folder_named_by_its_bytes(
        self, make_rig: MakeRig, tmp_path: Path
    ) -> None:
        rig = make_rig("pass", "pass")
        folder = tmp_path / "pick-s1"

        one, _ = sheets_of(rig, "--frames", str(folder))

        shas = [digest_of(rig.files[f"shot#{n}"].read_bytes())[:12] for n in (1, 2)]
        assert sorted(path.name for path in folder.iterdir()) == sorted(
            ["pick-sheet-1.txt", "pick-sheet-2.txt", *(f"take-{sha}" for sha in shas)]
        )
        drawing = rig.sources.runner()
        assert isinstance(drawing, Drawing)
        assert drawing.decoded == ["shot-t1.mp4", "shot-t2.mp4"]
        assert pictures_of(one, "first")[-1] == str(
            folder / f"take-{shas[0]}" / "last-frame-large.png"
        )

    def test_the_report_names_both_sheets_and_who_answers_them(self, make_rig: MakeRig) -> None:
        rig = make_rig("pass", "pass")

        done = pick(rig)

        assert done.status == EXIT_OK, done.err
        lines = done.out.splitlines()
        assert (
            lines[0]
            == "pick sheets of shot s1 (request shot, key opening), plan demo: tries 1 and 2"
        )
        assert lines[1].startswith("  sheet 1 (try 1 first): ")
        assert lines[2].startswith("  sheet 2 (try 2 first): ")
        assert lines[-2:] == [
            "next: give each sheet to its own take-pick agent, one call for each sheet, then "
            "file both answers:",
            f"  falkit judge pick {rig.plan_path} --shot s1 --answer FILE --answer FILE",
        ]


class TestWhatIsRefused:
    def test_a_shot_with_no_key_request_names_the_key_shots(self, make_rig: MakeRig) -> None:
        rig = make_rig("pass", "pass")

        done = rig.run("pick", str(rig.plan_path), "--shot", "s9")

        assert done.status == EXIT_REFUSED
        assert "plan demo has no key request of shot 's9'; its key shots: s1" in done.err

    def test_one_passed_take_is_no_pick(self, make_rig: MakeRig) -> None:
        done = pick(make_rig("pass", "redo"))

        assert done.status == EXIT_REFUSED
        assert "shot has 1 passed take(s) (tries 1); a pick needs two" in done.err

    def test_three_passed_takes_need_two_named(self, make_rig: MakeRig) -> None:
        done = pick(make_rig("pass", "pass", "pass"))

        assert done.status == EXIT_REFUSED
        assert "shot has 3 passed takes (tries 1, 2, 3); name the two" in done.err

    def test_two_named_tries_are_set_out(self, make_rig: MakeRig) -> None:
        one, _ = sheets_of(make_rig("pass", "pass", "pass"), "--attempts", "3,1")

        assert tries(one) == (1, 3)

    def test_a_named_try_that_did_not_pass_is_refused(self, make_rig: MakeRig) -> None:
        done = pick(make_rig("pass", "redo", "pass"), "--attempts", "1,2")

        assert done.status == EXIT_REFUSED
        assert "try 2 of shot is no passed take; its passed tries: 1, 3" in done.err

    @pytest.mark.parametrize("asked", ["1", "1,1", "0,2", "a,b", "1,2,3"])
    def test_attempts_that_are_not_two_tries_are_a_usage_error(
        self, make_rig: MakeRig, asked: str
    ) -> None:
        done = pick(make_rig("pass", "pass"), "--attempts", asked)

        assert done.status != EXIT_OK

    def test_a_take_without_its_kept_scan_needs_its_own_sheet_first(
        self, make_rig: MakeRig
    ) -> None:
        rig = make_rig("pass", "pass")
        rig.files["shot#2"].with_name("shot-t2.mp4.motion.json").unlink()

        done = pick(rig)

        assert done.status == EXIT_REFUSED
        assert "run `falkit judge sheet` for shot-t2.mp4 first" in done.err

    def test_two_key_requests_of_one_shot_are_refused(self, make_rig: MakeRig) -> None:
        twin = a_clip_request("twin", key="opening", links={"shot_id": "s1"})

        done = pick(make_rig("pass", "pass", requests=(KEYED, twin)))

        assert done.status == EXIT_REFUSED
        assert "shot s1 has 2 key requests (shot, twin); a pick needs one" in done.err

    def test_a_folder_that_exists_is_not_drawn_into(
        self, make_rig: MakeRig, tmp_path: Path
    ) -> None:
        done = pick(make_rig("pass", "pass"), "--frames", str(tmp_path))

        assert done.status == EXIT_REFUSED
        assert "already exists; the pictures go into a new folder" in done.err
