"""A series makes each library item once: a plan that remakes one is stopped by the plan check."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from fal_plan_docs import MUSIC, SOUND, Json, plan_of, plate, shipped_checker
from falkit.plan_model import Plan

SERIES: Json = {"series_id": "harbour", "bible": "../series/bible.json"}
THEME: Json = {
    "id": "harbour-theme",
    "file": "../library/theme.mp3",
    "sha256": "ab" * 32,
    "role": "theme",
    "length_s": 30,
    "loudness_lufs": -16,
    "rights": "made for the series",
}
AMBIENCE: Json = {
    "id": "quay-ambience",
    "file": "../library/quay.mp3",
    "sha256": "cd" * 32,
    "kind": "ambience",
    "length_s": 30,
}


def music_request(request_id: str, item: str | None, **links: object) -> Json:
    body: Json = {
        "id": request_id,
        "kind": "music",
        "endpoint": MUSIC,
        "input": {
            "prompt": f"{request_id} cue",
            "music_length_ms": 30000,
            "force_instrumental": True,
        },
    }
    if item is not None:
        body["links"] = {"asset_id": item, **links}
    return body


def sound_request(request_id: str, item: str | None) -> Json:
    body: Json = {
        "id": request_id,
        "kind": "sound",
        "endpoint": SOUND,
        "input": {"prompt": f"{request_id} sound", "seconds_total": 30},
    }
    if item is not None:
        body["links"] = {"asset_id": item}
    return body


def an_episode(folder: Path | None, *requests: Json, series: Json | None = SERIES) -> Plan:
    changes = {} if series is None else {"series": series}
    return replace(plan_of(*requests, **changes), folder=folder)


def write_bible(root: Path, library: object) -> None:
    path = root / "series" / "bible.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"series_id": "harbour", "library": library}), encoding="utf-8")


@pytest.fixture
def episodes(tmp_path: Path) -> Path:
    """The folder of a plan file whose bible sits at ../series/bible.json."""
    folder = tmp_path / "episodes"
    folder.mkdir()
    return folder


def problems(plan_to_check: Plan) -> tuple[str, ...]:
    return shipped_checker().review(plan_to_check).problems


class TestARemadeItem:
    def test_a_theme_the_library_holds_is_not_made_again(self, episodes: Path) -> None:
        write_bible(episodes.parent, {"music": [THEME]})

        found = problems(an_episode(episodes, music_request("opening", "harbour-theme")))

        assert found == (
            "opening: links.asset_id harbour-theme names the theme harbour-theme of the series "
            "library, which is made once and used by every episode by its id; use it, do not "
            "make it again",
        )

    def test_a_sound_the_library_holds_is_not_made_again(self, episodes: Path) -> None:
        write_bible(episodes.parent, {"sounds": [AMBIENCE]})

        found = problems(an_episode(episodes, sound_request("quay", "quay-ambience")))

        assert len(found) == 1
        assert "names the ambience quay-ambience of the series library" in found[0]

    def test_the_problem_stops_every_request_of_the_plan(self, episodes: Path) -> None:
        write_bible(episodes.parent, {"music": [THEME]})

        review = shipped_checker().review(
            an_episode(
                episodes, music_request("opening", "harbour-theme"), music_request("bed", None)
            )
        )

        assert review.plan_problems == review.problems
        assert len(review.plan_problems) == 1

    def test_one_item_made_by_two_requests_of_the_plan_is_made_twice(self, episodes: Path) -> None:
        write_bible(episodes.parent, {"music": [THEME]})

        found = problems(
            an_episode(
                episodes,
                music_request("sting-a", "new-sting"),
                music_request("sting-b", "new-sting"),
            )
        )

        assert found == (
            "sting-b: links.asset_id new-sting is also the asset of the request sting-a; "
            "one library item is made once",
        )


class TestWhatIsLeftAlone:
    def test_a_new_library_item_is_made(self, episodes: Path) -> None:
        write_bible(episodes.parent, {"music": [THEME], "sounds": [AMBIENCE]})

        found = problems(
            an_episode(
                episodes,
                music_request("sting", "harbour-sting"),
                sound_request("wind", "harbour-wind"),
            )
        )

        assert found == ()

    def test_a_music_id_is_not_a_sound_id(self, episodes: Path) -> None:
        write_bible(episodes.parent, {"music": [THEME]})

        assert problems(an_episode(episodes, sound_request("wind", "harbour-theme"))) == ()

    def test_a_request_with_no_asset_id_is_left_alone(self, episodes: Path) -> None:
        write_bible(episodes.parent, {"music": [THEME]})

        assert problems(an_episode(episodes, music_request("bed", None))) == ()

    def test_requests_with_no_asset_id_are_not_taken_for_one_item(self, episodes: Path) -> None:
        write_bible(episodes.parent, {"music": [THEME]})

        found = problems(
            an_episode(episodes, music_request("bed-a", None), music_request("bed-b", None))
        )

        assert found == ()

    def test_two_pictures_of_one_asset_are_not_a_library_item_made_twice(
        self, episodes: Path
    ) -> None:
        write_bible(episodes.parent, {"music": [THEME]})
        front = plate(id="front", links={"asset_id": "diver"})
        side = plate(id="side", input={"prompt": "the diver"}, links={"asset_id": "diver"})

        assert problems(an_episode(episodes, front, side)) == ()

    def test_a_plan_outside_a_series_is_left_alone(self, episodes: Path) -> None:
        write_bible(episodes.parent, {"music": [THEME]})

        assert (
            problems(an_episode(episodes, music_request("opening", "harbour-theme"), series=None))
            == ()
        )

    def test_a_series_with_no_bible_file_yet_is_left_alone(self, episodes: Path) -> None:
        assert problems(an_episode(episodes, music_request("opening", "harbour-theme"))) == ()

    def test_a_plan_with_no_folder_is_left_alone(self) -> None:
        assert problems(an_episode(None, music_request("opening", "harbour-theme"))) == ()

    def test_a_bible_without_a_library_holds_nothing(self, episodes: Path) -> None:
        path = episodes.parent / "series" / "bible.json"
        path.parent.mkdir()
        path.write_text(json.dumps({"series_id": "harbour"}), encoding="utf-8")

        assert problems(an_episode(episodes, music_request("opening", "harbour-theme"))) == ()


class TestABibleThatCannotBeRead:
    @pytest.mark.parametrize(
        "library",
        [[], {"music": {}}, {"music": [5]}, {"sounds": [{"file": "a.mp3"}]}],
        ids=["library", "list", "item", "item id"],
    )
    def test_a_library_in_the_wrong_shape_is_a_problem_of_the_plan(
        self, episodes: Path, library: object
    ) -> None:
        write_bible(episodes.parent, library)

        review = shipped_checker().review(
            an_episode(episodes, music_request("opening", "harbour-theme"))
        )

        (problem,) = review.plan_problems
        assert "cannot be read" in problem
        assert "held against the series library" in problem

    def test_a_bible_that_is_no_json_is_a_problem_of_the_plan(self, episodes: Path) -> None:
        path = episodes.parent / "series" / "bible.json"
        path.parent.mkdir()
        path.write_text("{", encoding="utf-8")

        (problem,) = (
            shipped_checker()
            .review(an_episode(episodes, music_request("opening", "harbour-theme")))
            .plan_problems
        )

        assert "is not valid JSON" in problem
