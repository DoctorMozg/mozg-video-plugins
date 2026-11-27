"""Corrections, windows, card cutting and the ASS the cards become."""

from __future__ import annotations

import json
import re
from itertools import pairwise
from pathlib import Path

import pytest
from builders import FakeProber, facts
from ffkit.assfile import (
    UNSPACED,
    AssWriter,
    StyleError,
    StyleSheet,
    ass_colour,
    ass_time,
)
from ffkit.captionwords import Corrections, Word, WordsError
from ffkit.cards import (
    CardCutter,
    CardWriter,
    Window,
    WindowError,
    load_no_end,
    load_windows,
    place,
)
from ffkit.reel import ReelEdit, ReelPlanner, load_reel
from ffkit.reelwindows import ReelWindows


def spoken(text: str, start: float = 0.0, step: float = 0.4) -> list[Word]:
    """One word every `step` seconds, each lasting 0.3 s."""
    return [
        Word(each, start + i * step, start + i * step + 0.3) for i, each in enumerate(text.split())
    ]


def card_texts(words: list[Word], windows_file: Path | None = None) -> list[str]:
    windows = load_windows(windows_file) if windows_file else None
    return [" ".join(card.texts) for card in CardCutter().cut(place(words, windows))]


@pytest.fixture
def windows_file(tmp_path: Path) -> Path:
    path = tmp_path / "windows.json"
    path.write_text(json.dumps([[10.0, 12.0], [20.0, 21.0]]), encoding="utf-8")
    return path


class TestCards:
    def test_cards_hold_at_most_four_words_and_fourteen_characters(self) -> None:
        texts = card_texts(spoken("we plan to unwrap everything tomorrow from this store"))
        assert texts == ["WE PLAN TO", "UNWRAP", "EVERYTHING", "TOMORROW FROM", "THIS STORE"]
        assert all(len(each) <= 14 and len(each.split()) <= 4 for each in texts)

    def test_a_word_longer_than_the_limit_gets_a_card_of_its_own(self) -> None:
        assert card_texts(spoken("a internationalization ok")) == [
            "A",
            "INTERNATIONALIZATION",
            "OK",
        ]

    def test_four_short_words_fill_one_card(self) -> None:
        assert card_texts(spoken("a i we go on")) == ["A I WE GO", "ON"]

    def test_trailing_punctuation_is_stripped_and_ends_the_card(self) -> None:
        assert card_texts(spoken("hello, world. how are you?")) == ["HELLO WORLD", "HOW ARE YOU"]

    def test_a_number_keeps_its_percent_and_currency_signs(self) -> None:
        assert card_texts(spoken("up 96%. only $5!")) == ["UP 96%", "ONLY $5"]

    def test_a_long_pause_starts_a_new_card(self) -> None:
        words = [*spoken("one two"), *spoken("three four", start=3.0)]
        assert card_texts(words) == ["ONE TWO", "THREE FOUR"]

    def test_a_dash_alone_is_not_a_word(self) -> None:
        assert card_texts(spoken("one - two")) == ["ONE TWO"]

    def test_a_card_ends_when_the_next_one_starts(self) -> None:
        cards = CardCutter().cut(place(spoken("one two three four five six"), None))
        assert cards[0].end == pytest.approx(cards[1].start)


class TestWindows:
    def test_words_move_to_output_time(self, windows_file: Path) -> None:
        placed = place([Word("yes", 11.0, 11.5)], load_windows(windows_file))
        assert (placed[0].word.start, placed[0].word.end) == (1.0, 1.5)

    def test_the_second_window_starts_where_the_first_ends(self, windows_file: Path) -> None:
        placed = place([Word("yes", 20.2, 20.6)], load_windows(windows_file))
        assert placed[0].word.start == pytest.approx(2.2)

    def test_windows_in_another_order_than_the_source_give_output_order(
        self, tmp_path: Path
    ) -> None:
        path = tmp_path / "w.json"
        path.write_text("[[20, 21], [10, 11]]", encoding="utf-8")
        placed = place([Word("a", 10.2, 10.5), Word("b", 20.2, 20.5)], load_windows(path))
        assert [each.word.text for each in placed] == ["b", "a"]

    def test_words_outside_every_window_are_dropped(self, windows_file: Path) -> None:
        assert place([Word("a", 5.0, 5.4), Word("b", 15.0, 15.4)], load_windows(windows_file)) == []

    def test_a_word_across_the_edge_is_clipped_to_its_window(self, windows_file: Path) -> None:
        placed = place([Word("yes", 11.5, 12.1)], load_windows(windows_file))
        assert placed[0].word.end == pytest.approx(2.0)

    def test_a_card_never_spans_two_windows(self, windows_file: Path) -> None:
        words = [Word("one", 11.0, 11.4), Word("two", 11.5, 11.9), Word("three", 20.1, 20.4)]
        assert card_texts(words, windows_file) == ["ONE TWO", "THREE"]

    def test_a_card_is_shown_no_longer_than_its_window(self, windows_file: Path) -> None:
        windows = load_windows(windows_file)
        cards = CardCutter().cut(
            place([Word("yes", 11.5, 11.9)], windows), {0: windows[0].output_end}
        )
        assert cards[0].end == pytest.approx(windows[0].output_end)

    @pytest.mark.parametrize("content", ["[[3, 3]]", "[[1]]", '{"a": 1}', "nope"])
    def test_a_bad_windows_file_is_named(self, tmp_path: Path, content: str) -> None:
        path = tmp_path / "w.json"
        path.write_text(content, encoding="utf-8")
        with pytest.raises(WindowError, match=r"w\.json"):
            load_windows(path)


SHOTS = [
    {"id": "a1", "source": "a", "in_s": 10.0, "out_s": 12.0},
    {"id": "gap", "source": "a", "in_s": 3.0, "out_s": 4.0, "voice": False},
    {"id": "b1", "source": "b", "in_s": 5.0, "out_s": 6.0},
    {"id": "a2", "source": "a", "in_s": 20.0, "out_s": 21.0},
]


def reel_of(tmp_path: Path, sources: list[str], voice: bool = True) -> ReelWindows:
    document = {
        "schema": "ffkit-reel/1",
        "size": [64, 36],
        "fps": 24,
        "sources": {name: f"{name}.mov" for name in sources},
        "shots": [
            {**shot, "voice": shot.get("voice", True) and voice}
            for shot in SHOTS
            if shot["source"] in sources
        ],
    }
    path = tmp_path / "reel.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    prober = FakeProber(*(facts(tmp_path / f"{name}.mov", seconds=30) for name in sources))
    edit = load_reel(path)
    return ReelWindows(edit, ReelPlanner(prober).plan(edit))


def reel_windows(
    tmp_path: Path,
    sources: list[str],
    tag: str | None,
    pick: str | None = None,
    voice: bool = True,
) -> list[Window]:
    return reel_of(tmp_path, sources, voice).for_words(tag, pick)


def spans(windows: list[Window]) -> list[tuple[float, float, float]]:
    return [(each.source_in, each.source_out, each.offset) for each in windows]


class TestReelWindows:
    def test_voice_off_shots_carry_no_caption_but_keep_their_place_in_time(
        self, tmp_path: Path
    ) -> None:
        found = reel_windows(tmp_path, ["a"], None)
        assert spans(found) == [(10.0, 12.0, 0.0), (20.0, 21.0, 3.0)]

    def test_a_reel_of_several_sources_maps_the_words_of_the_tagged_one(
        self, tmp_path: Path
    ) -> None:
        assert spans(reel_windows(tmp_path, ["a", "b"], "b.mov")) == [(5.0, 6.0, 3.0)]
        assert spans(reel_windows(tmp_path, ["a", "b"], "a.mov")) == [
            (10.0, 12.0, 0.0),
            (20.0, 21.0, 4.0),
        ]

    def test_a_source_id_chooses_when_the_words_carry_no_tag(self, tmp_path: Path) -> None:
        assert spans(reel_windows(tmp_path, ["a", "b"], None, "b")) == [(5.0, 6.0, 3.0)]

    @pytest.mark.parametrize(("tag", "pick"), [(None, None), ("c.mov", None), (None, "zzz")])
    def test_several_sources_without_a_match_are_refused(
        self, tmp_path: Path, tag: str | None, pick: str | None
    ) -> None:
        with pytest.raises(WindowError, match="--source"):
            reel_windows(tmp_path, ["a", "b"], tag, pick)

    def test_a_reel_with_no_speech_shot_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(WindowError, match="voice"):
            reel_windows(tmp_path, ["a"], None, voice=False)


class TestOutputTimeWords:
    def test_words_heard_under_a_voice_off_shot_or_past_the_end_are_dropped(
        self, tmp_path: Path
    ) -> None:
        words = [*spoken("hello", 0.5), *spoken("to be continued", 2.1, 0.3), *spoken("end", 3.2)]
        words.append(Word("ghost", 4.5, 4.8))

        kept, dropped = reel_of(tmp_path, ["a"]).in_voice(words)

        assert [word.text for word in kept] == ["hello", "end"]
        assert [word.text for word in dropped] == ["to", "be", "continued", "ghost"]

    def test_voiced_shots_of_every_source_keep_their_words(self, tmp_path: Path) -> None:
        kept, dropped = reel_of(tmp_path, ["a", "b"]).in_voice(spoken("b says", 3.1))

        assert [word.text for word in kept] == ["b", "says"]
        assert dropped == []


class TestJAndLCuts:
    """s2 starts its voice 0.5 s early (J) and runs it 0.5 s past its picture (L)."""

    @pytest.fixture
    def reel(self, tmp_path: Path) -> ReelWindows:
        shots = [
            {"id": "s1", "source": "a", "in_s": 10.0, "out_s": 12.0},
            {
                "id": "s2",
                "source": "a",
                "in_s": 20.0,
                "out_s": 22.0,
                "audio_lead_s": 0.5,
                "audio_tail_s": 0.5,
            },
            {"id": "s3", "source": "a", "in_s": 30.0, "out_s": 32.0},
        ]
        document = {
            "schema": "ffkit-reel/1",
            "size": [64, 36],
            "fps": 24,
            "sources": {"a": "a.mov"},
            "shots": shots,
        }
        path = tmp_path / "reel.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        edit = load_reel(path)
        prober = FakeProber(facts(tmp_path / "a.mov", seconds=40))
        return ReelWindows(edit, ReelPlanner(prober).plan(edit))

    def test_the_window_of_a_shot_follows_its_voice_not_its_picture(
        self, reel: ReelWindows
    ) -> None:
        assert spans(reel.for_words(None)) == [
            (10.0, 11.5, 0.0),
            (19.5, 22.5, 1.5),
            (30.5, 32.0, 4.5),
        ]
        assert reel.cuts() == []

    def test_a_cut_that_carries_the_voice_is_no_place_to_end_a_card(
        self, reel: ReelWindows
    ) -> None:
        assert reel.cuts() == []

    def test_the_words_a_lead_or_a_tail_silences_are_named_with_their_shot(
        self, reel: ReelWindows
    ) -> None:
        said = [
            ("gone", 11.6, 11.8),
            ("kept", 11.0, 11.3),
            ("lost", 30.1, 30.3),
            ("heard", 30.6, 30.9),
        ]
        words = [Word(text, start, end) for text, start, end in said]
        found = reel.silenced(words, None)
        by_word = {word: line for line in found for word in ("gone", "lost") if word in line}
        assert len(found) == 2
        assert "shot s1" in by_word["gone"]
        assert "audio_lead_s" in by_word["gone"]
        assert "shot s3" in by_word["lost"]
        assert "audio_tail_s" in by_word["lost"]
        assert not any("kept" in line or "heard" in line for line in found)

    def test_the_last_card_of_a_shot_lives_as_long_as_the_voice_of_its_tail(
        self, reel: ReelWindows
    ) -> None:
        said = [
            ("gone", 11.6, 11.8),
            ("lead", 19.6, 19.9),
            ("stay", 19.95, 20.3),
            ("kept", 21.8, 22.0),
            ("tail", 22.05, 22.3),
            ("next", 30.6, 30.9),
        ]
        words = [Word(text, start, end) for text, start, end in said]
        windows = reel.for_words(None)
        ends = {number: each.output_end for number, each in enumerate(windows)}
        cards = CardCutter(cuts=reel.cuts()).cut(place(words, windows), ends)
        assert [" ".join(card.texts) for card in cards] == ["LEAD STAY", "KEPT TAIL", "NEXT"]
        assert cards[1].end == pytest.approx(4.5)
        for card, following in pairwise(cards):
            assert card.end <= following.start

    def test_a_plain_cut_next_to_a_tail_still_ends_cards(self, tmp_path: Path) -> None:
        shots = [
            {"id": "s1", "source": "a", "in_s": 10.0, "out_s": 12.0, "audio_tail_s": 0.4},
            {"id": "s2", "source": "a", "in_s": 20.0, "out_s": 22.0},
            {"id": "s3", "source": "a", "in_s": 30.0, "out_s": 32.0},
        ]
        path = tmp_path / "reel.json"
        path.write_text(
            json.dumps(
                {
                    "schema": "ffkit-reel/1",
                    "size": [64, 36],
                    "fps": 24,
                    "sources": {"a": "a.mov"},
                    "shots": shots,
                }
            ),
            encoding="utf-8",
        )
        edit = load_reel(path)
        prober = FakeProber(facts(tmp_path / "a.mov", seconds=40))
        found = ReelWindows(edit, ReelPlanner(prober).plan(edit))
        assert found.cuts() == [4.0]

    def test_a_card_is_cut_short_where_the_picture_cuts(self) -> None:
        words = [Word("long", 3.6, 3.9)]
        card = CardCutter(cuts=[4.0]).cut(place(words, None))[0]
        assert card.end == 4.0


class TestCorrections:
    @staticmethod
    def corrections(tmp_path: Path, text: str) -> Corrections:
        path = tmp_path / "fix.txt"
        path.write_text(text, encoding="utf-8")
        return Corrections.read(path)

    def test_a_wrong_word_is_replaced_keeping_its_punctuation_and_time(
        self, tmp_path: Path
    ) -> None:
        fixes = self.corrections(tmp_path, "# a comment\nteh -> the\n")
        words, unmatched = fixes.apply([Word("Teh.", 1.0, 1.5, 0.4)])
        assert (words[0].text, words[0].start, words[0].end) == ("the.", 1.0, 1.5)
        assert unmatched == []

    def test_a_rule_that_matches_nothing_is_reported_with_its_line(self, tmp_path: Path) -> None:
        fixes = self.corrections(tmp_path, "a -> b\nno such -> yes\n")
        _, unmatched = fixes.apply(spoken("a"))
        assert [(rule.line, rule.wrong) for rule in unmatched] == [(2, ("no", "such"))]

    def test_several_words_become_several_words_sharing_the_span(self, tmp_path: Path) -> None:
        fixes = self.corrections(tmp_path, "web site -> web-site now\n")
        words, _ = fixes.apply(
            [Word("web", 1.0, 1.2), Word("site", 1.2, 2.0), Word("yes", 2.0, 2.1)]
        )
        assert [each.text for each in words] == ["web-site", "now", "yes"]
        assert (words[0].end, words[1].start, words[1].end) == (1.5, 1.5, 2.0)

    def test_accents_and_case_are_ignored_when_matching(self, tmp_path: Path) -> None:
        fixes = self.corrections(tmp_path, "cafe -> bar\n")
        words, _ = fixes.apply([Word("CAF\u00c9,", 1.0, 1.5)])
        assert words[0].text == "bar,"

    def test_a_line_without_an_arrow_is_an_error(self, tmp_path: Path) -> None:
        with pytest.raises(WordsError, match="line 1"):
            self.corrections(tmp_path, "just words\n")

    def test_corrections_apply_before_cards_are_cut(self, tmp_path: Path) -> None:
        fixes = self.corrections(tmp_path, "i -> we all\n")
        words, _ = fixes.apply(spoken("i want"))
        assert card_texts(words) == ["WE ALL WANT"]


class TestAss:
    def test_the_caption_style_sits_on_the_safe_zone_default(self) -> None:
        line = StyleSheet.load().get("caption").line()
        assert line == (
            "Style: caption,Montserrat Black,112,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,"
            "0,0,0,0,100,100,1,0,1,7,5,2,90,90,600,1"
        )

    def test_colours_are_written_blue_first_with_transparency(self) -> None:
        assert ass_colour("#FF4FA3") == "&H00A34FFF"
        assert ass_colour("#00000080") == "&H7F000000"
        with pytest.raises(StyleError, match="#12"):
            ass_colour("#12")

    def test_times_round_to_centiseconds(self) -> None:
        assert ass_time(3725.456) == "1:02:05.46"

    def test_an_unknown_style_is_named(self) -> None:
        with pytest.raises(StyleError, match="nope"):
            AssWriter(StyleSheet.load()).add(0, 1, "nope", "x")

    def test_each_word_of_a_card_gets_an_event_with_the_highlight_moving(self) -> None:
        sheet = StyleSheet.load()
        cards = CardCutter().cut(place(spoken("i want things"), None))
        ass = CardWriter(sheet, sheet.get("caption")).write(cards).render()
        events = [line for line in ass.splitlines() if line.startswith("Dialogue")]
        assert len(events) == 3
        assert re.search(
            r"\{\\fscx88\\fscy88\\t\(0,90,\\fscx100\\fscy100\)\}\{\\c&HA34FFF&\}I", events[0]
        )
        assert "{\\fscx88" not in events[1]
        assert "I {\\c&HA34FFF&}WANT" in events[1]
        assert "PlayResX: 1080" in ass
        assert "PlayResY: 1920" in ass

    def test_the_highlight_colour_can_be_chosen(self) -> None:
        sheet = StyleSheet.load()
        cards = CardCutter().cut(place(spoken("yes"), None))
        ass = CardWriter(sheet, sheet.get("caption"), "#00FF00").write(cards).render()
        assert "\\c&H00FF00&" in ass

    @pytest.mark.parametrize("text", ["مرحبا بالعالم", "नमस्ते दुनिया"], ids=["arabic", "devanagari"])
    def test_a_spaced_style_drops_its_spacing_for_text_that_needs_shaping(self, text: str) -> None:
        sheet = StyleSheet.load()
        cards = CardCutter().cut(place(spoken(text), None))
        ass = CardWriter(sheet, sheet.get("caption")).write(cards).render()
        events = [line for line in ass.splitlines() if line.startswith("Dialogue")]
        assert events
        assert all(line.split(",", 9)[9].startswith(UNSPACED) for line in events)

    @pytest.mark.parametrize(
        ("style", "text"),
        [("caption", "i want things"), ("caption", "ЖДУ"), ("caption_clean", "مرحبا")],
        ids=["latin", "cyrillic", "unspaced style"],
    )
    def test_other_text_and_unspaced_styles_are_left_as_they_are(
        self, style: str, text: str
    ) -> None:
        writer = AssWriter(StyleSheet.load())
        writer.add(0, 1, style, text)
        (event,) = [line for line in writer.render().splitlines() if line.startswith("Dialogue")]
        assert event.split(",", 9)[9] == text

    def test_an_existing_file_is_never_overwritten(self, tmp_path: Path) -> None:
        path = tmp_path / "c.ass"
        path.write_text("keep", encoding="utf-8")
        with pytest.raises(Exception, match="never overwrites"):
            AssWriter(StyleSheet.load()).write_new(path)
        assert path.read_text(encoding="utf-8") == "keep"


class TestFreshReel:
    @staticmethod
    def edit_with_missing_captions(tmp_path: Path) -> tuple[ReelEdit, FakeProber]:
        document = {
            "schema": "ffkit-reel/1",
            "size": [64, 36],
            "fps": 24,
            "sources": {"a": "a.mov"},
            "shots": [{"id": "s1", "source": "a", "in_s": 1.0, "out_s": 3.0}],
            "captions": {"file": "not_yet.ass"},
        }
        path = tmp_path / "reel.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        prober = FakeProber(facts(tmp_path / "a.mov", seconds=10))
        return load_reel(path), prober

    def test_cards_can_plan_a_reel_whose_caption_file_is_their_output(self, tmp_path: Path) -> None:
        edit, prober = self.edit_with_missing_captions(tmp_path)
        plan = ReelPlanner(prober, with_captions=False).plan(edit)
        assert plan.captions is None
        assert [each.source_in for each in ReelWindows(edit, plan).for_words(None)] == [1.0]

    def test_a_render_plan_still_needs_the_caption_file(self, tmp_path: Path) -> None:
        edit, prober = self.edit_with_missing_captions(tmp_path)
        with pytest.raises(Exception, match=r"captions\.file is not there"):
            ReelPlanner(prober).plan(edit)


class TestNoEndWords:
    @staticmethod
    def texts(
        text: str, language: str | None, max_words: int = 4, max_chars: int = 14
    ) -> list[str]:
        cutter = CardCutter(max_words, max_chars, no_end=load_no_end(language))
        return [" ".join(card.texts) for card in cutter.cut(place(spoken(text), None))]

    def test_an_english_preposition_moves_to_the_next_card(self) -> None:
        assert self.texts("we went to the store", "en", max_chars=12) == ["WE WENT", "TO THE STORE"]
        assert self.texts("we went to the store", None, max_chars=12) == ["WE WENT TO", "THE STORE"]

    def test_a_russian_preposition_moves_to_the_next_card(self) -> None:
        assert self.texts("мы пошли на рынок", "ru", max_chars=11) == [
            "мы пошли".upper(),
            "на рынок".upper(),
        ]

    def test_a_region_in_the_language_code_is_ignored(self) -> None:
        assert load_no_end("ru-RU") == load_no_end("ru")

    def test_an_unknown_language_changes_nothing(self) -> None:
        assert load_no_end("xx") == frozenset()
        assert self.texts("мы пошли на рынок", "xx", max_chars=11) == [
            "мы пошли на".upper(),
            "рынок".upper(),
        ]
        assert self.texts("мы пошли на рынок", None, max_chars=11) == [
            "мы пошли на".upper(),
            "рынок".upper(),
        ]

    def test_the_word_stays_when_the_next_card_has_no_room(self) -> None:
        assert self.texts("big red sofa to", "en", max_words=3) == ["BIG RED SOFA", "TO"]

    def test_the_word_stays_before_a_pause(self) -> None:
        words = [*spoken("we went to"), *spoken("store", start=4.0)]
        cutter = CardCutter(no_end=load_no_end("en"))
        cards = cutter.cut(place(words, None))
        assert [" ".join(card.texts) for card in cards] == ["WE WENT TO", "STORE"]

    def test_a_card_made_only_of_the_moved_word_disappears(self) -> None:
        assert self.texts("we went. to store", "en", max_chars=10) == ["WE WENT", "TO STORE"]
