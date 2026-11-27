"""`dramakit series cast`: the series subjects and their plates, as of the episode's story time."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.app import build_command_line
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.errors import PackageError
from dramakit.package import StorySpan, StoryTime
from dramakit.series_cast import CANON_ONLY, Casting, cast_episode
from dramakit.series_loader import SeriesBibleError
from dramakit.series_open import Opening, open_episode
from dramakit.series_write import Approval
from series_docs import WriteSeries, example_bible
from series_docs import write_series as write_series  # the fixture
from stage_docs import check_at

APPROVAL = Approval(
    command="dramakit series open", words="Open it.", at=datetime(2026, 11, 6, tzinfo=UTC)
)


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


def write(path: Path, document: Json) -> None:
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")


def opened(bible_path: Path, number: int, start: StoryTime, end: StoryTime | None = None) -> Path:
    """The package of a newly opened episode."""
    span = StorySpan(start=start, end=end or start)
    return open_episode(bible_path, Opening(number=number, span=span), APPROVAL).package


def plate_ids(package: Path) -> list[str]:
    return [asset["plate_id"] for asset in read(package)["assets"] if "plate_id" in asset]


class TestStoryTime:
    def test_a_flashback_day_copies_the_earlier_state(self, write_series: WriteSeries) -> None:
        bible_path = write_series(example_bible("flashback"))

        package = opened(bible_path, 4, StoryTime(day=-14600))
        cast_episode(package)

        assert "ida-young-front" in plate_ids(package)
        assert "ida-old-front" not in plate_ids(package)

    def test_a_later_day_copies_the_later_state(self, write_series: WriteSeries) -> None:
        bible_path = write_series(example_bible("flashback"))

        package = opened(bible_path, 4, StoryTime(day=5))
        cast_episode(package)

        assert "ida-old-front" in plate_ids(package)
        assert "ida-young-front" not in plate_ids(package)

    def test_a_state_entered_within_the_story_time_comes_with_the_one_before(
        self, write_series: WriteSeries
    ) -> None:
        bible_path = write_series(example_bible("fiction"))

        package = opened(bible_path, 4, StoryTime(day=2, order=1), StoryTime(day=2, order=3))
        cast_episode(package)

        assert plate_ids(package)[:2] == ["noor-base-front", "noor-oilskin-front"]

    def test_a_state_that_ended_leaves_its_plates_out_of_a_later_episode(
        self, write_series: WriteSeries
    ) -> None:
        bible_path = write_series(example_bible("music"))

        package = opened(bible_path, 4, StoryTime(day=400))
        cast_episode(package)

        assert [each for each in plate_ids(package) if each.startswith("singer")] == [
            "singer-base-front"
        ]

    def test_a_state_enters_and_ends_within_the_story_time_with_the_one_before(
        self, write_series: WriteSeries
    ) -> None:
        bible_path = write_series(example_bible("music"))

        package = opened(bible_path, 4, StoryTime(day=269), StoryTime(day=331))
        cast_episode(package)

        assert [each for each in plate_ids(package) if each.startswith("singer")] == [
            "singer-base-front",
            "singer-winter-front",
        ]

    def test_a_plate_of_a_prop_that_lists_no_state_is_copied_as_its_base(
        self, write_series: WriteSeries
    ) -> None:
        document = example_bible("fiction")
        document["library"]["plates"].append(
            {
                "id": "letter-base-front",
                "subject": "letter",
                "state": "base",
                "view": "front",
                "file": "../library/plates/letter/front.png",
                "sha256": "a" * 64,
            }
        )
        package = opened(write_series(document), 4, StoryTime(day=5))

        cast_episode(package)

        assert "letter-base-front" in plate_ids(package)


class TestGoneCast:
    """Bo exits on day 2 in the fiction example; Ida is dead from day 10 in the flashback one."""

    def cast(self, bible_path: Path, start: StoryTime) -> tuple[Path, Casting]:
        package = opened(bible_path, 4, start)
        return package, cast_episode(package)

    def ids(self, package: Path) -> list[str]:
        return [each["id"] for each in read(package)["characters"]]

    def test_a_character_who_exited_is_left_out_of_a_later_episode_with_his_plates(
        self, write_series: WriteSeries
    ) -> None:
        package, casting = self.cast(write_series(example_bible("fiction")), StoryTime(day=3))

        assert self.ids(package) == ["noor", "vera"]
        assert "bo-base-front" not in plate_ids(package)
        assert casting.left_out == ("left out bo: exited as of day 3",)

    def test_an_episode_before_the_exit_keeps_him(self, write_series: WriteSeries) -> None:
        package, casting = self.cast(write_series(example_bible("fiction")), StoryTime(day=1))

        assert self.ids(package) == ["noor", "bo", "vera"]
        assert "bo-base-front" in plate_ids(package)
        assert casting.left_out == ()

    def test_a_character_who_died_is_left_out_too(self, write_series: WriteSeries) -> None:
        package, casting = self.cast(write_series(example_bible("flashback")), StoryTime(day=12))

        assert self.ids(package) == ["pim"]
        assert casting.left_out == ("left out ida: dead as of day 12",)

    def test_an_exit_the_episodes_own_delta_reverses_is_kept(
        self, write_series: WriteSeries
    ) -> None:
        bible_path = write_series(example_bible("fiction"))
        package = opened(bible_path, 4, StoryTime(day=3))
        back = {"returns": [{"subject": "bo", "at": "s01"}]}
        write(package, read(package) | {"series_delta": back})

        casting = cast_episode(package)

        assert self.ids(package) == ["noor", "bo", "vera"]
        assert casting.left_out == ()

    def test_an_earlier_copy_of_him_goes_when_he_is_left_out(
        self, write_series: WriteSeries
    ) -> None:
        bible_path = write_series(example_bible("fiction"))
        package = opened(bible_path, 4, StoryTime(day=3))
        write(package, read(package) | {"characters": [{"id": "bo", "name": "Bo"}]})

        cast_episode(package)

        assert self.ids(package) == ["noor", "vera"]


class TestCopy:
    @pytest.fixture
    def package(self, write_series: WriteSeries) -> Path:
        return opened(write_series(example_bible("fiction")), 3, StoryTime(day=3))

    def test_subjects_are_copied_word_for_word_without_their_canon(self, package: Path) -> None:
        cast_episode(package)

        bible = example_bible("fiction")
        document = read(package)
        for bible_list, package_list in (
            ("cast", "characters"),
            ("places", "locations"),
            ("props", "props"),
        ):
            expected = [
                {key: value for key, value in each.items() if key not in CANON_ONLY}
                for each in bible[bible_list]
                if each["id"] != "bo"
            ]
            assert document[package_list] == expected

    def test_a_plate_is_a_library_asset_beside_the_package(self, package: Path) -> None:
        cast_episode(package)

        asset = read(package)["assets"][0]
        assert asset == {
            "id": "noor-oilskin-front",
            "kind": "character reference",
            "subject_id": "noor",
            "source": "library",
            "file": "../../../library/plates/noor/oilskin/front.png",
            "generated": True,
            "view": "front",
            "plate_id": "noor-oilskin-front",
        }
        place = next(each for each in read(package)["assets"] if each["subject_id"] == "deck")
        assert place["kind"] == "location reference"
        assert "view" not in place
        assert place["place_view"] == {
            "side": "a",
            "size": "wide",
            "angle": "eye",
            "faces": "the wheelhouse door",
        }

    def test_the_episodes_own_subjects_and_assets_stay(self, package: Path) -> None:
        document = read(package)
        guest = {"id": "inspector", "name": "the inspector"}
        own = {"id": "ticket", "kind": "photo", "source": "user", "file": "ticket.jpg"}
        write(package, document | {"characters": [guest], "assets": [own]})

        cast_episode(package)

        after = read(package)
        assert after["characters"][-1] == guest
        assert after["assets"][-1] == own
        assert [each["id"] for each in after["characters"]] == ["noor", "vera", "inspector"]

    def test_a_second_run_replaces_the_first_copy(self, package: Path) -> None:
        cast_episode(package)
        first = package.read_bytes()

        cast_episode(package)

        assert package.read_bytes() == first

    def test_the_package_keeps_the_order_of_the_contract(self, package: Path) -> None:
        write(package, read(package) | {"script": {"beats": []}})

        cast_episode(package)

        assert list(read(package)) == [
            "contract_version",
            "package_id",
            "brief",
            "script",
            "characters",
            "locations",
            "props",
            "assets",
        ]

    def test_the_plate_of_a_real_person_is_not_marked_generated(
        self, write_series: WriteSeries
    ) -> None:
        bible_path = write_series(example_bible("footage"))
        package = opened(bible_path, 4, StoryTime(day=120))

        cast_episode(package)

        person = next(each["id"] for each in example_bible("footage")["cast"] if "person" in each)
        plates = [each for each in read(package)["assets"] if each["subject_id"] == person]
        assert plates
        assert all("generated" not in each for each in plates)


class TestRefusals:
    @pytest.fixture
    def package(self, write_series: WriteSeries) -> Path:
        return opened(write_series(example_bible("fiction")), 3, StoryTime(day=3))

    def test_a_package_that_names_no_series_is_refused(self, package: Path) -> None:
        document = read(package)
        del document["brief"]["series"]
        write(package, document)

        with pytest.raises(PackageError, match=r"is no episode of a series: brief\.series"):
            cast_episode(package)

    def test_a_bible_of_another_series_is_refused(self, package: Path) -> None:
        document = read(package)
        document["brief"]["series"]["series_id"] = "other-series"
        write(package, document)

        with pytest.raises(SeriesBibleError, match="is an episode of other-series, and"):
            cast_episode(package)

    def test_an_own_asset_with_the_id_of_a_plate_is_refused(self, package: Path) -> None:
        own = {"id": "vera-base-front", "kind": "photo", "source": "user", "file": "vera.jpg"}
        write(package, read(package) | {"assets": [own]})
        before = package.read_bytes()

        with pytest.raises(
            PackageError, match="own assets with the ids of library plates: vera-base"
        ):
            cast_episode(package)

        assert package.read_bytes() == before


class TestCommand:
    def test_the_command_says_what_it_copied(self, write_series: WriteSeries) -> None:
        package = opened(write_series(example_bible("fiction")), 3, StoryTime(day=3))
        out, err = io.StringIO(), io.StringIO()

        status = build_command_line(only="series").run(["series", "cast", str(package)], out, err)

        assert (status, err.getvalue()) == (EXIT_OK, "")
        assert out.getvalue() == (
            f"copied 2 characters, 2 locations, 1 prop and 4 plates as of day 3 into {package}\n"
            "left out bo: exited as of day 3\n"
        )

    def test_a_package_that_is_no_file_cannot_be_cast(self, tmp_path: Path) -> None:
        out, err = io.StringIO(), io.StringIO()

        status = build_command_line(only="series").run(
            ["series", "cast", str(tmp_path / "package.json")], out, err
        )

        assert status == EXIT_USAGE


class TestBibleStage:
    def test_the_bible_check_finds_the_plate_files(self, write_series: WriteSeries) -> None:
        bible_path = write_series(example_bible("fiction"))
        package = opened(bible_path, 3, StoryTime(day=3))
        cast_episode(package)
        document = read(package)
        document["brief"] |= {"mode": "generated", "runtime_s": 40, "text_mode": "visual_first"}
        beat = {
            "id": "b1",
            "start_s": 0,
            "end_s": 40,
            "function": "hook",
            "state_change": "the letter is opened",
            "carried_by": "visual",
            "anchor": "Vera breaks the seal",
            "location_id": "deck",
        }
        write(package, document | {"script": {"beats": [beat]}})
        for asset in document["assets"]:
            (package.parent / asset["file"]).parent.mkdir(parents=True, exist_ok=True)
            (package.parent / asset["file"]).write_bytes(b"plate")

        _, whole, _ = check_at(package, "--stage", "bible", "--files")
        (package.parent / document["assets"][1]["file"]).unlink()
        _, one_gone, _ = check_at(package, "--stage", "bible", "--files")

        assert "CHR-014" not in [each["rule"] for each in whole["findings"]]
        assert "CHR-014" not in [each["rule"] for each in whole["skipped"]]
        gone = [each["path"] for each in one_gone["findings"] if each["rule"] == "CHR-014"]
        assert gone == ["assets[1].file"]
