"""`falkit plan cover`: the request that makes a cover from a frame of a key shot, priced, and
written into the plan on the user's word."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from fal_plan_cli_docs import command as command
from fal_plan_cli_docs import document_of, run
from fal_plan_cli_docs import ledgers as ledgers
from fal_plan_cli_docs import models as models
from fal_plan_docs import MakeFile, parsed, plan, plate, request, shipped_estimator, write_plan
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED
from falkit.cover_art import COVER_ENDPOINT, CoverSpec, build_cover, plates_of, title_problem
from falkit.estimate import Estimate, Estimator
from falkit.models import UnpricedError
from falkit.plan_cli import PlanCommand
from falkit.plan_loader import load_plan

MARA = {"name": "Mara", "speaks": True, "voice": "@ref:line-1"}
MASTER = {
    "id": "g02",
    "input": {"duration": "6"},
    "expect": {"duration_s": 6},
    "shows": {"people": [MARA]},
}
MARA_PLATE = plate(
    id="mara-plate",
    input={"prompt": "Mara on the pier"},
    shows={"people": [{"name": "Mara"}], "place": {"name": "the pier"}},
)
NO_ONE = plate(id="pier-plate", input={"prompt": "the pier"}, shows={"people": []})


@pytest.fixture
def made(make_file: MakeFile) -> Path:
    return write_plan(make_file, plan(MARA_PLATE, NO_ONE, request(**MASTER)))


def cover(command: PlanCommand, made: Path, *more: str) -> dict[str, Any]:
    result = run(command, "cover", str(made), "--from", "g02", "--at", "2.5", "--json", *more)
    assert result.status == EXIT_OK, result.err
    return document_of(result)


class TestTheRequest:
    def test_one_edit_of_a_frame_with_the_plate_of_who_it_shows(
        self, command: PlanCommand, made: Path
    ) -> None:
        found = cover(command, made)["cover"]

        assert (found["id"], found["kind"]) == ("cover-1", "image")
        assert found["endpoint"] == COVER_ENDPOINT
        assert found["input"]["image_urls"] == ["@frame:g02:2.50", "@ref:mara-plate"]
        assert found["input"]["aspect_ratio"] == "9:16"
        assert found["depends_on"] == ["g02", "mara-plate"]

    def test_the_camera_comes_first_and_the_subject_is_held_in_the_band(
        self, command: PlanCommand, made: Path
    ) -> None:
        prompt = cover(command, made)["cover"]["input"]["prompt"]

        assert prompt.startswith("Medium close shot at eye level")
        assert "central 3:4 band" in prompt
        assert "Image 1 is the frame to work from, used only for its place" in prompt
        assert (
            "Image 2 is Mara, used only for their face, facial features, hair and build" in prompt
        )
        assert "exactly" not in prompt.split("Image 2")[0]

    def test_the_frame_and_a_plate_are_weighed_with_high_thinking(
        self, command: PlanCommand, made: Path
    ) -> None:
        # Research (Nano Banana 2.1): `thinking_level: high` for multi-reference work.
        assert cover(command, made)["cover"]["input"]["thinking_level"] == "high"

    def test_a_frame_alone_keeps_the_default_thinking(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        alone = write_plan(make_file, plan(request(**(MASTER | {"shows": {"people": []}}))))

        assert "thinking_level" not in cover(command, alone)["cover"]["input"]

    def test_no_title_means_no_text_at_all(self, command: PlanCommand, made: Path) -> None:
        found = cover(command, made)["cover"]

        prompt = found["input"]["prompt"]
        # Research (Nano Banana): a ban on text does not work; the surfaces are written blank.
        assert prompt.endswith("Every surface in the picture is blank, plain and unlabelled.")
        assert "no text" not in prompt.lower()
        assert found["shows"]["cover"] == {}

    def test_a_title_is_quoted_exactly_and_kept_for_the_judge(
        self, command: PlanCommand, made: Path
    ) -> None:
        found = cover(command, made, "--title", "Night Market")["cover"]

        assert 'spelled exactly "Night Market"' in found["input"]["prompt"]
        assert "every other surface in the picture is blank" in found["input"]["prompt"]
        assert found["shows"]["cover"] == {"title": "Night Market"}

    def test_the_judge_is_told_the_plate_each_person_is_drawn_from(
        self, command: PlanCommand, made: Path
    ) -> None:
        shows = cover(command, made)["cover"]["shows"]

        assert shows["people"] == [{"name": "Mara", "references": ["@ref:mara-plate"]}]

    def test_a_person_with_no_plate_is_named_and_drawn_from_the_frame_alone(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(request(**MASTER)))

        document = cover(command, path)

        assert document["without_plate"] == ["Mara"]
        assert document["cover"]["input"]["image_urls"] == ["@frame:g02:2.50"]

    def test_a_second_cover_takes_the_next_id(self, command: PlanCommand, made: Path) -> None:
        run(command, "cover", str(made), "--from", "g02", "--at", "1", "--add")

        assert cover(command, made)["cover"]["id"] == "cover-2"


class TestWhereItGoes:
    def test_a_plan_with_a_film_folder_gets_the_cover_in_its_covers_folder(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        document = plan(MARA_PLATE, request(**MASTER, out="media/takes"), film_folder="film")

        found = cover(command, write_plan(make_file, document))["cover"]

        assert found["out"] == "media/covers"

    def test_a_plan_with_no_film_folder_leaves_it_out(
        self, command: PlanCommand, made: Path
    ) -> None:
        assert "out" not in cover(command, made)["cover"]


class TestThePrice:
    def test_it_is_the_edit_price_of_the_data_one_output_and_every_picture_sent(
        self, command: PlanCommand, made: Path
    ) -> None:
        document = cover(command, made)

        by_hand = shipped_estimator().estimate(
            COVER_ENDPOINT,
            {"resolution": "1K", "num_images": 1, "image_urls": ["a", "b"]},
        )
        assert document["expected_usd"] == by_hand.expected_usd
        assert 0.04 < document["expected_usd"] < 0.06

    def test_the_text_says_it_prices_and_nothing_runs(
        self, command: PlanCommand, made: Path
    ) -> None:
        result = run(command, "cover", str(made), "--from", "g02", "--at", "2.5")

        assert "expected $" in result.out
        assert "nothing runs" in result.out


class TestWritingIt:
    def test_add_writes_the_request_and_raises_the_contract(
        self, command: PlanCommand, made: Path
    ) -> None:
        result = run(command, "cover", str(made), "--from", "g02", "--at", "2.5", "--add")

        assert result.status == EXIT_OK, result.err
        written = json.loads(made.read_text(encoding="utf-8"))
        assert written["contract_version"] == "0.15.0"
        assert written["requests"][-1]["id"] == "cover-1"
        assert load_plan(made).plan is not None

    def test_without_add_the_file_is_left_as_it_was(self, command: PlanCommand, made: Path) -> None:
        before = made.read_text(encoding="utf-8")

        cover(command, made)

        assert made.read_text(encoding="utf-8") == before


class TestRefusals:
    @pytest.mark.parametrize(
        ("arguments", "said"),
        [
            (["--from", "nope", "--at", "1"], "the plan has no request nope"),
            (["--from", "mara-plate", "--at", "1"], "gives no frame"),
            (["--from", "g02", "--at", "6"], "past the end of g02"),
            (["--from", "g02", "--at", "-1"], "--at must be 0 or more"),
            (["--from", "g02", "--at", "1", "--title", 'say "hi"'], "double quote"),
            (["--from", "g02", "--at", "1", "--title", "a\nb"], "one line"),
        ],
    )
    def test_each_is_named_and_nothing_is_written(
        self, command: PlanCommand, made: Path, arguments: list[str], said: str
    ) -> None:
        before = made.read_text(encoding="utf-8")

        result = run(command, "cover", str(made), *arguments, "--add")

        assert result.status == EXIT_REFUSED
        assert said in result.err
        assert made.read_text(encoding="utf-8") == before


def test_a_blank_title_is_no_title() -> None:
    assert title_problem("  ") == "must hold some text"


class TestTheBuilder:
    def test_the_estimate_written_on_the_request_is_the_expected_price(
        self, command: PlanCommand, made: Path
    ) -> None:
        document = cover(command, made)

        assert document["cover"]["est_usd"] == round(document["expected_usd"], 4)

    def test_a_request_the_data_cannot_price_says_so_and_carries_no_estimate(self) -> None:
        class Unpriced(Estimator):
            def __init__(self) -> None:
                pass

            def estimate(self, endpoint: str, body: Mapping[str, object]) -> Estimate:
                raise UnpricedError("no price")

        spec = CoverSpec("cover-1", parsed(plan(request(**MASTER))).steps[0], 1.0)

        built = build_cover(spec, parsed(plan(request(**MASTER))), Unpriced())

        assert built.price is None
        assert built.note == "cannot be priced: no price"
        assert "est_usd" not in built.request

    def test_the_plate_a_person_names_wins_over_the_first_picture_of_them(self) -> None:
        second = plate(
            id="mara-later", input={"prompt": "Mara, later"}, shows={"people": [{"name": "Mara"}]}
        )
        master = request(
            **{**MASTER, "shows": {"people": [{**MARA, "references": ["@ref:mara-later"]}]}}
        )
        document = plan(MARA_PLATE, second, master)

        found, missing = plates_of(parsed(document), parsed(document).steps[2])

        assert (found, missing) == ([("Mara", "mara-later")], [])

    def test_more_people_than_an_edit_takes_are_refused(self) -> None:
        names = [f"P{number}" for number in range(14)]
        plates = [
            plate(
                id=f"plate-{name}",
                input={"prompt": name},
                shows={"people": [{"name": name}]},
            )
            for name in names
        ]
        master = request(**{**MASTER, "shows": {"people": [{"name": name} for name in names]}})
        document = plan(*plates, master)
        spec = CoverSpec("cover-1", parsed(document).steps[-1], 1.0)

        with pytest.raises(ValueError, match="at most 14 pictures"):
            build_cover(spec, parsed(document), shipped_estimator())


class TestOnlyAPictureIsACover:
    def test_a_take_marked_as_a_cover_stops_the_plan(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        marked = request(id="g02", input={"duration": "6"}, shows={"cover": {}})

        result = run(command, "check", str(write_plan(make_file, plan(marked))))

        assert result.status == EXIT_FAILED
        assert "g02: shows.cover is set, but the request makes video" in result.out + result.err


class TestFilesInPlaceOfTheTakes:
    """A film whose takes ran in another ledger: the frame and the plates are files already."""

    @pytest.fixture
    def files(self, make_file: MakeFile) -> tuple[Path, Path]:
        return make_file("media/frame.png", b"png"), make_file("media/plate.png", b"png")

    def test_the_frame_and_the_plate_are_file_tokens_and_nothing_is_waited_for(
        self, command: PlanCommand, made: Path, files: tuple[Path, Path]
    ) -> None:
        frame, plate_file = files

        result = run(
            command,
            "cover",
            str(made),
            "--from",
            "g02",
            "--frame",
            str(frame),
            "--plate",
            str(plate_file),
            "--json",
        )

        found: Any = document_of(result)["cover"]
        assert result.status == EXIT_OK, result.err
        assert found["input"]["image_urls"] == ["@file:media/frame.png", "@file:media/plate.png"]
        assert found["depends_on"] == []
        assert found["shows"]["people"][0]["references"] == ["@file:media/plate.png"]

    def test_the_written_plan_checks_clean(
        self, command: PlanCommand, made: Path, files: tuple[Path, Path]
    ) -> None:
        frame, plate_file = files

        run(
            command,
            "cover",
            str(made),
            "--from",
            "g02",
            "--frame",
            str(frame),
            "--plate",
            str(plate_file),
            "--add",
        )

        assert load_plan(made).problems == ()

    def test_a_frame_alone_keeps_the_plan_plate(
        self, command: PlanCommand, made: Path, files: tuple[Path, Path]
    ) -> None:
        result = run(
            command, "cover", str(made), "--from", "g02", "--frame", str(files[0]), "--json"
        )

        found: Any = document_of(result)["cover"]
        assert found["input"]["image_urls"] == ["@file:media/frame.png", "@ref:mara-plate"]
        assert found["depends_on"] == ["mara-plate"]

    @pytest.mark.parametrize(
        ("arguments", "said"),
        [
            (["--from", "g02"], "give --at"),
            (["--from", "g02", "--at", "1", "--frame", "FRAME"], "name the frame twice"),
            (["--from", "g02", "--frame", "missing.png"], "is not a file that exists"),
            (
                ["--from", "g02", "--frame", "FRAME", "--plate", "FRAME", "--plate", "FRAME"],
                "needs 1",
            ),
        ],
    )
    def test_each_is_named(
        self,
        command: PlanCommand,
        made: Path,
        files: tuple[Path, Path],
        arguments: list[str],
        said: str,
    ) -> None:
        shown = [str(files[0]) if each == "FRAME" else each for each in arguments]

        result = run(command, "cover", str(made), *shown)

        assert result.status == EXIT_REFUSED
        assert said in result.err
