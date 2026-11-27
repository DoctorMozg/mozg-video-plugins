"""The series handbook: every part of the bible on one self-contained page, the log in pages."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.package import StorySpan, StoryTime
from dramakit.series_handbook import (
    EPISODES_PER_PAGE,
    HANDBOOK_FILE,
    STYLE_PATH,
    day_text,
    handbook_html,
    read_style,
    span_text,
    write_handbook,
)
from dramakit.series_loader import load_bible
from series_docs import EXAMPLES, MakeBible, WriteSeries, example_bible, typed
from series_docs import make_bible as make_bible  # the fixture
from series_docs import write_series as write_series  # the fixture
from series_gen import long_bible

SECTIONS = (
    "world",
    "cast",
    "places",
    "props",
    "library",
    "episodes",
    "story",
    "loops",
    "secrets",
    "irony",
    "payoffs",
    "window",
    "retcons",
    "rulings",
    "edits",
)


def page_of(document: Json) -> str:
    return handbook_html(typed(document), read_style())


def section(page: str, key: str) -> str:
    found = re.search(rf'<section id="{key}">(.*?)</section>', page, re.DOTALL)
    assert found is not None, f"no section {key}"
    return found.group(1)


def words(html: str) -> str:
    """The text of the page, as a reader sees it, on one line."""
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


@pytest.fixture(scope="module")
def pages() -> dict[str, str]:
    return {name: page_of(example_bible(name)) for name in EXAMPLES}


class TestEveryExample:
    @pytest.mark.parametrize("name", EXAMPLES)
    def test_every_section_renders(self, pages: dict[str, str], name: str) -> None:
        page = pages[name]
        for key in SECTIONS:
            assert section(page, key)
            assert f'href="#{key}"' in page

    @pytest.mark.parametrize("name", EXAMPLES)
    def test_the_page_runs_no_script_and_fetches_nothing(
        self, pages: dict[str, str], name: str
    ) -> None:
        page = pages[name]
        assert "<script" not in page.lower()
        assert "http" not in page.lower()
        assert "@import" not in page
        assert "url(" not in page

    def test_the_style_follows_the_readers_light_or_dark(self, pages: dict[str, str]) -> None:
        assert "@media (prefers-color-scheme: dark)" in pages["fiction"]
        assert '<meta name="color-scheme" content="light dark">' in pages["fiction"]


class TestParts:
    def test_the_world_carries_premise_format_style_and_rules(self, pages: dict[str, str]) -> None:
        world = words(section(pages["fiction"], "world"))
        assert "The last ferry of the night crosses a narrow strait" in world
        assert "Runtime 30 to 45 s" in world
        assert "Loudness -14 LUFS, true peak -1 dBTP" in world
        assert "one-crossing The ferry makes one crossing a night" in world

    def test_a_state_shows_its_plates_by_relative_path(self, pages: dict[str, str]) -> None:
        cast = section(pages["fiction"], "cast")
        assert '<img src="../library/plates/noor/oilskin/front.png"' in cast
        assert "outfit: Bo&#x27;s yellow oilskin over her torn navy coat" in cast
        assert "day 2 · 2" in words(cast)

    def test_a_character_shows_its_status_marks(self, pages: dict[str, str]) -> None:
        cast = words(section(pages["fiction"], "cast"))
        assert "exited day 2 · 3 e02 bo-leaves: Bo leaves the ferry" in cast

    def test_a_person_shows_the_consent_given(self, pages: dict[str, str]) -> None:
        cast = words(section(pages["footage"], "cast"))
        assert "Yes, use my clips and make plates of me for this series." in cast
        assert "1 files by sha256" in cast

    def test_a_shared_character_names_its_owner(self, pages: dict[str, str]) -> None:
        assert "last-ferry (noor), pinned to f525c6490014" in words(
            section(pages["shared-cast"], "cast")
        )

    def test_the_library_lists_plates_look_intro_and_outro(self, pages: dict[str, str]) -> None:
        library = words(section(pages["music"], "library"))
        assert "Look lut ../library/look/tide-songs.cube" in library
        assert "Intro ../library/look/intro.mov, 2 s" in library
        assert "singer-winter-front singer winter front singer-base-front" in library

    def test_the_library_lists_music_with_its_role_length_and_loudness(
        self, pages: dict[str, str]
    ) -> None:
        library = words(section(pages["fiction"], "library"))
        assert "ferry-theme theme 24 s -16.2 LUFS made on fal for this series" in library
        assert "ferry-sting sting 3.5 s -13.4 LUFS" in library

    def test_the_library_lists_sounds_with_their_kind_and_place(
        self, pages: dict[str, str]
    ) -> None:
        library = words(section(pages["fiction"], "library"))
        assert "bell-buoy ambience 12 s wheelhouse" in library
        assert "rope-snap sfx 1.2 s" in library

    def test_the_library_lists_footage_with_its_size_rate_sound_and_what_it_shows(
        self, pages: dict[str, str]
    ) -> None:
        library = words(section(pages["fiction"], "library"))
        assert "harbour-establishing 6 s 720x1280 24 fps silent deck" in library

    def test_footage_that_is_graded_says_so(self, make_bible: MakeBible) -> None:
        page = page_of(make_bible({"library.footage[0].graded": True}))
        assert "harbour-establishing 6 s 720x1280 24 fps silent graded deck" in words(
            section(page, "library")
        )

    def test_the_library_lists_logos_and_title_templates_with_their_slots(
        self, pages: dict[str, str]
    ) -> None:
        library = words(section(pages["fiction"], "library"))
        assert "ferry-logo logo 512x256 alpha" in library
        assert "ferry-title title template 720x1280 alpha headline, place" in library

    def test_the_library_lists_voices_with_their_origin_and_files(
        self, pages: dict[str, str]
    ) -> None:
        library = words(section(pages["fiction"], "library"))
        assert (
            "vera-voice vera qwen3_tts designed ../library/voices/vera.safetensors "
            "../library/voices/vera-line.wav"
        ) in library

    def test_a_library_without_music_shows_no_music_table(self, pages: dict[str, str]) -> None:
        assert "Music" not in words(section(pages["music"], "library"))

    def test_episodes_keep_release_order_and_story_order_apart(self, pages: dict[str, str]) -> None:
        release = words(section(pages["flashback"], "episodes"))
        story = words(section(pages["flashback"], "story"))
        assert release.index("e01 The Funeral") < release.index("e03 Forty Years Back")
        assert story.index("day -14600 : e03") < story.index("day 10 : e01")

    def test_an_episode_lists_its_events_and_facts(self, pages: dict[str, str]) -> None:
        release = words(section(pages["fiction"], "episodes"))
        assert "day 2 · 2: A storm tears Noor" in release
        assert "bo-leaves Bo exited day 2 · 3 Bo leaves the ferry" in release

    def test_a_planned_episode_has_no_story_time_yet(self, pages: dict[str, str]) -> None:
        assert "e03 The Letter planned no story time yet" in words(
            section(pages["fiction"], "episodes")
        )
        assert "1 planned episodes have no story time yet." in words(
            section(pages["fiction"], "story")
        )

    def test_a_superseded_fact_is_struck_through(self, pages: dict[str, str]) -> None:
        episodes = section(pages["flashback"], "episodes")
        assert '<span class="superseded">The lamp burns because a ship was lost' in episodes
        assert "(superseded by lamp-reason-promise)" in episodes

    def test_secrets_say_who_knows_since_when(self, pages: dict[str, str]) -> None:
        assert "line-closes The letter orders the ferry line closed" in words(
            section(pages["fiction"], "secrets")
        )
        assert "Vera since day 1 hidden" in words(section(pages["fiction"], "secrets"))

    def test_loops_irony_gaps_payoffs_and_window(self, pages: dict[str, str]) -> None:
        page = pages["fiction"]
        assert "what-the-letter-says major" in words(section(page, "loops"))
        assert "e02 to e04 open" in words(section(page, "loops"))
        assert "noor-unaware" in words(section(page, "irony"))
        assert "Noor ties the letter to the mast before she reads it. e03" in words(
            section(page, "payoffs")
        )
        assert "e05 The last crossing. Noor 5 of 5" in words(section(page, "window"))

    def test_a_retcon_quotes_the_owners_words_and_shows_both_facts(
        self, pages: dict[str, str]
    ) -> None:
        retcons = words(section(pages["flashback"], "retcons"))
        document = example_bible("flashback")
        log = document["log"][document["retcons"][0]["log"] - 1]
        assert log["words"] in retcons
        assert "lamp-reason-storm" in retcons
        assert "lamp-reason-promise" in retcons

    def test_rulings_are_counted_per_rule_and_edits_show_their_diff(
        self, pages: dict[str, str]
    ) -> None:
        assert "Rulings per rule: CAN-013: 1." in words(section(pages["music"], "rulings"))
        assert "The walk is fine, she always goes there." in words(
            section(pages["music"], "rulings")
        )
        assert "+ style.style_line: Watercolour harbour town" in section(pages["music"], "edits")


class TestSafety:
    def test_text_from_the_bible_is_escaped(self, make_bible: MakeBible) -> None:
        page = page_of(make_bible({"premise": "<script>alert(1)</script> & more"}))
        assert "<script" not in page
        assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; more" in page

    @pytest.mark.parametrize(
        "file", ["https://example.org/noor.png", "/srv/plates/noor.png", "C:/plates/noor.png"]
    )
    def test_a_plate_named_outside_the_series_is_not_drawn(
        self, make_bible: MakeBible, file: str
    ) -> None:
        page = page_of(make_bible({"library.plates[0].file": file}))
        assert f'src="{file}' not in page
        assert "(not shown: not a relative path)" in page

    def test_a_relative_path_with_spaces_is_quoted(self, make_bible: MakeBible) -> None:
        page = page_of(make_bible({"library.plates[0].file": "../library/noor base.png"}))
        assert '<img src="../library/noor%20base.png"' in page


class TestPaging:
    def test_the_log_of_200_episodes_comes_in_pages_with_the_last_open(self) -> None:
        page = page_of(long_bible(200))
        release = section(page, "episodes")
        folds = re.findall(r"<details( open)?><summary>([^<]*)</summary>", release)
        assert len(folds) == 200 // EPISODES_PER_PAGE
        assert folds[0] == ("", "Episodes e01 to e20")
        assert folds[-1] == (" open", "Episodes e181 to e200")
        assert [opened for opened, _ in folds].count(" open") == 1
        story = re.findall(r"<summary>([^<]*)</summary>", section(page, "story"))
        assert story[0] == "Story day 1 to day 20"

    def test_a_short_log_is_one_open_page(self, pages: dict[str, str]) -> None:
        assert section(pages["fiction"], "episodes").count("<details open>") == 1


class TestStoryTimeText:
    @pytest.mark.parametrize(
        ("moment", "text"),
        [
            (StoryTime(day=4), "day 4"),
            (StoryTime(day=4, order=2), "day 4 · 2"),
            (StoryTime(day=-14600), "day -14600"),
        ],
    )
    def test_a_moment_prints_as_day_n(self, moment: StoryTime, text: str) -> None:
        assert day_text(moment) == text

    def test_a_span_of_one_moment_prints_once(self) -> None:
        one = StoryTime(day=3)
        assert span_text(StorySpan(start=one, end=one)) == "day 3"
        assert span_text(StorySpan(start=one, end=StoryTime(day=5))) == "day 3 to day 5"


class TestWrite:
    def test_the_handbook_is_written_beside_the_bible(self, write_series: WriteSeries) -> None:
        bible_path = write_series(example_bible("music"))
        written = write_handbook(load_bible(bible_path), bible_path)
        assert written == bible_path.parent / HANDBOOK_FILE
        assert written.read_text(encoding="utf-8").startswith("<!doctype html>")

    def test_a_rewrite_replaces_the_page_whole(self, write_series: WriteSeries) -> None:
        bible_path = write_series(example_bible("fiction"))
        (bible_path.parent / HANDBOOK_FILE).write_text("stale", encoding="utf-8")
        write_handbook(load_bible(bible_path), bible_path)
        assert "stale" not in (bible_path.parent / HANDBOOK_FILE).read_text(encoding="utf-8")
        assert sorted(path.name for path in bible_path.parent.iterdir()) == [
            "bible.json",
            HANDBOOK_FILE,
        ]


def test_the_style_file_ships_with_the_plugin() -> None:
    assert Path(__file__).resolve().parents[1] / "data" / "series_handbook.css" == STYLE_PATH
    assert ":root" in read_style()
