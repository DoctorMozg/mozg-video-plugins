"""Music plan: the sectioned request for a music model, checked before any money is spent on it."""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Iterator
from dataclasses import FrozenInstanceError, replace

import numpy as np
import pytest
from dvrkit.bars import chunk_durations_ms
from dvrkit.music_plan import (
    DEFAULT_ADHERENCE,
    DEFAULT_OUTPUT_FORMAT,
    INSTRUMENTAL,
    MAX_CHUNK_MS,
    MIN_CHUNK_MS,
    Section,
    build_plan,
    request_for,
    total_minutes,
)

LOGGER = "dvrkit.music_plan"
CHUNK_KEYS = ["text", "duration_ms", "positive_styles", "negative_styles", "context_adherence"]
DEMO_BARS = [2, 3, 2, 2, 2, 2, 2]
# At 120 BPM a bar lasts exactly two seconds; at 136.5 each section is rounded on its own.
DEMO_MS_AT_120 = [4000, 6000, 4000, 4000, 4000, 4000, 4000]
DEMO_MS_AT_136_5 = [3516, 5275, 3516, 3516, 3516, 3516, 3516]
TOO_BIG = pytest.param(10**400, id="too-big-for-a-float")
NOT_COUNTS = [0, -1, 2.5, 2.0, "4", None, True, math.nan, TOO_BIG]
NOT_TEXT = [None, 5, b"x", ["a"], True, "", " ", "\t\n", "\u00a0"]
# Every character that str.splitlines() treats as the end of a line.
LINE_BREAKS = ["\n", "\r", "\r\n", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]
NOT_LISTS = [None, 5, "vocals", b"vocals", {"vocals"}, {"a": 1}, 1.5]


def lasting(length_ms: int, bars: int = 1) -> tuple[list[Section], float]:
    """One section of `bars` bars and the tempo at which it lasts exactly `length_ms`."""
    return [Section("Edge", bars, "hold steady", ("steady",))], bars * 240_000 / length_ms


class WalkedOnce(tuple[Section, ...]):
    """Sections that read out in full on the first walk and as nothing on every later one."""

    walks = 0

    def __iter__(self) -> Iterator[Section]:
        self.walks += 1
        return super().__iter__() if self.walks == 1 else iter(())


@pytest.fixture
def demo() -> tuple[Section, ...]:
    return (
        Section(
            "Intro",
            2,
            "a single deep impact on beat one, then a dark drone and sparse ticking",
            ("dark hybrid", "cinematic percussion", "instrumental"),
        ),
        Section(
            "Verse",
            3,
            "minimal and restrained: a low pulse, soft ticks and a held pad",
            ("minimal", "sparse", "tense", "instrumental"),
        ),
        Section(
            "Build",
            2,
            "a kick enters under rolling hi-hats and a rising arpeggio",
            ("driving", "rolling hi-hats", "instrumental"),
        ),
        Section(
            "Drop",
            2,
            "a massive hit on beat one, then a heavy half-time groove",
            ("half-time groove", "powerful", "instrumental"),
            adherence="medium",
        ),
        Section(
            "Break",
            2,
            "stripped back to a drone and clock-like ticking",
            ("suspenseful", "stripped back", "instrumental"),
            adherence="medium",
        ),
        Section(
            "Build 2",
            2,
            "a snare roll accelerating under a rising noise sweep",
            ("snare roll", "noise riser", "instrumental"),
        ),
        Section(
            "Final",
            2,
            "an enormous impact on beat one, then a decaying tail",
            ("cinematic impact", "reverb tail", "instrumental"),
            adherence="medium",
        ),
    )


@pytest.fixture
def section() -> Section:
    return Section("Verse", 4, "keep it low", ("minimal", "tense"))


class TestConstants:
    def test_the_chunk_limits_are_those_the_service_was_known_to_accept(self) -> None:
        assert (MIN_CHUNK_MS, MAX_CHUNK_MS) == (3_000, 120_000)

    def test_a_bed_under_speech_forbids_every_kind_of_voice(self) -> None:
        assert INSTRUMENTAL == ("vocals", "singing", "lyrics", "rap", "spoken words", "choir")

    def test_the_forbidden_voices_cannot_be_changed_by_a_caller(self) -> None:
        assert isinstance(INSTRUMENTAL, tuple)

    def test_the_defaults_are_the_known_good_format_and_adherence(self) -> None:
        assert DEFAULT_OUTPUT_FORMAT == "mp3_48000_192"
        assert DEFAULT_ADHERENCE == "high"


class TestSection:
    def test_a_section_keeps_what_it_was_made_from(self) -> None:
        made = Section("Drop", 2, "hit hard", ("heavy", "slow"), "medium")
        assert (made.name, made.bars, made.direction) == ("Drop", 2, "hit hard")
        assert (made.styles, made.adherence) == (("heavy", "slow"), "medium")

    def test_the_adherence_is_high_unless_told_otherwise(self, section: Section) -> None:
        assert section.adherence == DEFAULT_ADHERENCE == "high"

    def test_a_section_cannot_be_changed_afterwards(self, section: Section) -> None:
        with pytest.raises(FrozenInstanceError):
            section.bars = 8  # type: ignore[misc]

    def test_sections_with_the_same_fields_are_equal_and_hash_alike(self) -> None:
        one, other = (Section("A", 2, "d", ("x",)) for _ in range(2))
        assert one == other
        assert hash(one) == hash(other)
        assert one != replace(other, bars=3)

    def test_a_copy_with_a_new_field_is_checked_again(self, section: Section) -> None:
        with pytest.raises(ValueError, match=r"Section.bars must be"):
            replace(section, bars=0)

    def test_text_is_kept_exactly_as_given(self) -> None:
        made = Section(" Pre-Drop ", 1, "  hold  ", ("  x ",))
        assert (made.name, made.direction, made.styles) == (" Pre-Drop ", "  hold  ", ("  x ",))

    @pytest.mark.parametrize("bars", [1, 2, 8, 64, 10**6])
    def test_any_whole_number_of_bars_from_one_will_do(self, bars: int) -> None:
        assert Section("A", bars, "d", ()).bars == bars

    @pytest.mark.parametrize("bars", NOT_COUNTS)
    def test_the_bars_must_be_a_whole_number_of_at_least_one(self, bars: object) -> None:
        with pytest.raises(ValueError, match=r"Section.bars (must be a whole number|is too large)"):
            Section("A", bars, "d", ())  # type: ignore[arg-type]

    @pytest.mark.parametrize("name", NOT_TEXT)
    def test_the_name_must_be_text_with_something_in_it(self, name: object) -> None:
        with pytest.raises(ValueError, match=r"Section.name must be a non-empty text"):
            Section(name, 1, "d", ())  # type: ignore[arg-type]

    @pytest.mark.parametrize("direction", NOT_TEXT)
    def test_the_direction_must_be_text_with_something_in_it(self, direction: object) -> None:
        with pytest.raises(ValueError, match=r"Section.direction must be a non-empty text"):
            Section("A", 1, direction, ())  # type: ignore[arg-type]

    @pytest.mark.parametrize("name", ["A]B", "[A", "A]", "[A]", "x[y]z", "]", "["])
    def test_a_bracket_in_the_name_would_end_the_title_early(self, name: str) -> None:
        message = f"Section.name must be one line without [ or ], got {name!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            Section(name, 1, "d", ())

    @pytest.mark.parametrize("direction", ["a}b", "{a", "a}", "{a}", "x{y}z", "}", "{"])
    def test_a_brace_in_the_direction_would_end_the_instruction_early(self, direction: str) -> None:
        message = f"Section.direction must be one line without {{ or }}, got {direction!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            Section("A", 1, direction, ())

    @pytest.mark.parametrize("mark", LINE_BREAKS, ids=repr)
    def test_a_line_break_in_the_name_would_leave_text_outside_the_title(self, mark: str) -> None:
        with pytest.raises(ValueError, match=r"Section.name must be one line"):
            Section(f"Intro{mark}Verse", 1, "d", ())

    @pytest.mark.parametrize("mark", LINE_BREAKS, ids=repr)
    def test_a_line_break_in_the_direction_would_leave_text_outside_the_braces(
        self, mark: str
    ) -> None:
        with pytest.raises(ValueError, match=r"Section.direction must be one line"):
            Section("A", 1, f"hold{mark}then drop", ())

    @pytest.mark.parametrize("edge", ["x\n", "\nx", "x\r\n"])
    def test_a_break_at_either_end_counts_too(self, edge: str) -> None:
        with pytest.raises(ValueError, match=r"must be one line"):
            Section("A", 1, edge, ())

    def test_the_name_may_hold_braces_and_the_direction_brackets(self) -> None:
        made = Section("Act {1}", 1, "see [the score] bar 4", ())
        assert (made.name, made.direction) == ("Act {1}", "see [the score] bar 4")

    @pytest.mark.parametrize(
        "text",
        [
            "Привет, мир",
            "ドロップ",
            "emoji \U0001f3b5 inside",
            "100% sure, %s and %(x)d",
            "quotes \"double\" and 'single'",
            "tab\tinside",
            "back\\slash \\n not a break",
            "<b>tags</b> & entities",
            "semi; colon: comma,",
        ],
    )
    def test_any_other_text_is_fine_in_a_name_and_a_direction(self, text: str) -> None:
        made = Section(text, 1, text, ())
        assert (made.name, made.direction) == (text, text)

    def test_the_styles_must_be_a_tuple(self) -> None:
        message = "Section.styles must be a tuple of text, got ['dark']"
        with pytest.raises(ValueError, match=re.escape(message)):
            Section("A", 1, "d", ["dark"])  # type: ignore[arg-type]

    @pytest.mark.parametrize("styles", [None, "dark", b"dark", {"dark"}, 5, iter(["dark"])])
    def test_nothing_but_a_tuple_will_do_for_styles(self, styles: object) -> None:
        with pytest.raises(ValueError, match=r"Section.styles must be a tuple of text"):
            Section("A", 1, "d", styles)  # type: ignore[arg-type]

    @pytest.mark.parametrize("style", [None, 5, b"x", "", " ", "\n", ("a",)])
    def test_every_style_must_be_text_with_something_in_it(self, style: object) -> None:
        with pytest.raises(ValueError, match=r"Section.styles\[1\] must be a non-empty text"):
            Section("A", 1, "d", ("dark", style))  # type: ignore[arg-type]

    @pytest.mark.parametrize("position", [0, 1, 2])
    def test_a_refused_style_is_named_by_its_place_in_the_tuple(self, position: int) -> None:
        styles = ["a", "b", "c"]
        styles[position] = ""
        with pytest.raises(ValueError, match=rf"Section.styles\[{position}\] must be"):
            Section("A", 1, "d", tuple(styles))

    def test_a_section_may_have_no_styles(self) -> None:
        assert Section("A", 1, "d", ()).styles == ()

    @pytest.mark.parametrize("adherence", NOT_TEXT)
    def test_the_adherence_must_be_text_with_something_in_it(self, adherence: object) -> None:
        with pytest.raises(ValueError, match=r"Section.adherence must be a non-empty text"):
            Section("A", 1, "d", (), adherence)  # type: ignore[arg-type]

    @pytest.mark.parametrize("adherence", ["low", "medium", "high", "strict", "anything at all"])
    def test_any_text_is_passed_on_as_the_adherence(self, adherence: str) -> None:
        assert Section("A", 1, "d", (), adherence).adherence == adherence


class TestPlanContent:
    def test_a_plan_holds_a_list_of_chunks_and_nothing_else(
        self, demo: tuple[Section, ...]
    ) -> None:
        plan = build_plan(demo, 120)
        assert list(plan) == ["chunks"]
        assert isinstance(plan["chunks"], list)
        assert len(plan["chunks"]) == len(demo)

    def test_every_chunk_has_exactly_the_keys_the_service_reads_in_order(
        self, demo: tuple[Section, ...]
    ) -> None:
        for chunk in build_plan(demo, 120)["chunks"]:
            assert list(chunk) == CHUNK_KEYS

    def test_a_chunk_is_the_title_the_direction_the_length_and_the_styles(
        self, section: Section
    ) -> None:
        assert build_plan([section], 120)["chunks"] == [
            {
                "text": "[Verse]\n{keep it low}",
                "duration_ms": 8000,
                "positive_styles": ["minimal", "tense"],
                "negative_styles": list(INSTRUMENTAL),
                "context_adherence": "high",
            }
        ]

    def test_the_chunks_come_in_the_order_of_the_sections(self, demo: tuple[Section, ...]) -> None:
        names = [chunk["text"].splitlines()[0] for chunk in build_plan(demo, 120)["chunks"]]
        assert names == [f"[{part.name}]" for part in demo]

    def test_the_text_is_the_name_in_brackets_then_the_direction_in_braces(
        self, demo: tuple[Section, ...]
    ) -> None:
        for part, chunk in zip(demo, build_plan(demo, 120)["chunks"], strict=True):
            assert chunk["text"] == f"[{part.name}]\n{{{part.direction}}}"

    def test_the_braces_leave_every_word_of_the_direction_inside(
        self, demo: tuple[Section, ...]
    ) -> None:
        for chunk in build_plan(demo, 120)["chunks"]:
            title, instruction = chunk["text"].split("\n")
            assert (title[0], title[-1]) == ("[", "]")
            assert (instruction[0], instruction[-1]) == ("{", "}")

    @pytest.mark.parametrize("name", ["Intro", "Build 2", "Act {1}", "Припев", "a b  c", " pad "])
    def test_the_title_can_be_read_back_from_between_the_first_brackets(self, name: str) -> None:
        chunk = build_plan([Section(name, 2, "hold", ())], 120)["chunks"][0]
        assert chunk["text"][1 : chunk["text"].index("]")] == name

    def test_each_adherence_goes_to_its_own_chunk(self, demo: tuple[Section, ...]) -> None:
        got = [chunk["context_adherence"] for chunk in build_plan(demo, 120)["chunks"]]
        assert got == ["high", "high", "high", "medium", "medium", "high", "medium"]

    def test_the_styles_go_to_their_own_chunk_in_their_own_order(
        self, demo: tuple[Section, ...]
    ) -> None:
        for part, chunk in zip(demo, build_plan(demo, 120)["chunks"], strict=True):
            assert chunk["positive_styles"] == list(part.styles)

    def test_a_section_without_styles_gives_a_chunk_without_styles(self) -> None:
        chunk = build_plan([Section("Bare", 2, "hold", ())], 120)["chunks"][0]
        assert chunk["positive_styles"] == []

    def test_every_chunk_forbids_voices_by_default(self, demo: tuple[Section, ...]) -> None:
        for chunk in build_plan(demo, 120)["chunks"]:
            assert chunk["negative_styles"] == list(INSTRUMENTAL)

    @pytest.mark.parametrize(
        ("bpm", "lengths"),
        [
            (80, [6000, 9000, 6000, 6000, 6000, 6000, 6000]),
            (90, [5333, 8000, 5333, 5333, 5333, 5333, 5333]),
            (120, DEMO_MS_AT_120),
            (136.5, DEMO_MS_AT_136_5),
            (150, [3200, 4800, 3200, 3200, 3200, 3200, 3200]),
            (160, [3000, 4500, 3000, 3000, 3000, 3000, 3000]),
        ],
    )
    def test_the_length_of_each_chunk_follows_its_bars_and_the_tempo(
        self, demo: tuple[Section, ...], bpm: float, lengths: list[int]
    ) -> None:
        assert [chunk["duration_ms"] for chunk in build_plan(demo, bpm)["chunks"]] == lengths

    def test_the_lengths_come_from_the_beat_grid_helper(self, demo: tuple[Section, ...]) -> None:
        lengths = [chunk["duration_ms"] for chunk in build_plan(demo, 136.5)["chunks"]]
        assert lengths == chunk_durations_ms(DEMO_BARS, 136.5)

    def test_the_chunks_add_up_to_whole_bars_of_the_given_tempo(
        self, demo: tuple[Section, ...]
    ) -> None:
        plan = build_plan(demo, 120)
        assert sum(chunk["duration_ms"] for chunk in plan["chunks"]) == sum(DEMO_BARS) * 2000

    def test_a_tempo_may_be_a_whole_number_or_a_numpy_number(
        self, demo: tuple[Section, ...]
    ) -> None:
        assert build_plan(demo, 120) == build_plan(demo, 120.0)
        assert build_plan(demo, np.float32(120)) == build_plan(demo, 120.0)  # type: ignore[arg-type]

    def test_the_lengths_are_plain_integers(self, demo: tuple[Section, ...]) -> None:
        durations = [
            chunk["duration_ms"] for chunk in build_plan(demo, np.float64(136.5))["chunks"]
        ]
        assert all(type(length) is int for length in durations)

    def test_a_plan_can_be_written_as_json_and_read_back_unchanged(
        self, demo: tuple[Section, ...]
    ) -> None:
        plan = build_plan(demo, 136.5)
        assert json.loads(json.dumps(plan)) == plan

    def test_the_same_sections_and_tempo_always_give_the_same_plan(
        self, demo: tuple[Section, ...]
    ) -> None:
        assert build_plan(demo, 136.5) == build_plan(list(demo), 136.5)

    def test_the_sections_given_are_not_changed(self, demo: tuple[Section, ...]) -> None:
        listed = list(demo)
        build_plan(listed, 120)
        assert listed == list(demo)


class TestPlanIndependence:
    def test_changing_one_chunk_leaves_the_others_alone(self, demo: tuple[Section, ...]) -> None:
        chunks = build_plan(demo, 120)["chunks"]
        chunks[0]["negative_styles"].append("whistling")
        chunks[0]["positive_styles"].clear()
        assert chunks[1]["negative_styles"] == list(INSTRUMENTAL)
        assert chunks[1]["positive_styles"] == list(demo[1].styles)

    def test_changing_a_plan_leaves_the_forbidden_voices_and_the_sections_alone(
        self, demo: tuple[Section, ...]
    ) -> None:
        chunks = build_plan(demo, 120)["chunks"]
        chunks[0]["negative_styles"].append("whistling")
        chunks[0]["positive_styles"].append("extra")
        assert INSTRUMENTAL == ("vocals", "singing", "lyrics", "rap", "spoken words", "choir")
        assert demo[0].styles == ("dark hybrid", "cinematic percussion", "instrumental")
        assert build_plan(demo, 120)["chunks"][0]["negative_styles"] == list(INSTRUMENTAL)

    def test_two_plans_share_nothing(self, demo: tuple[Section, ...]) -> None:
        first, second = build_plan(demo, 120), build_plan(demo, 120)
        first["chunks"].pop()
        first["chunks"][0]["positive_styles"].append("extra")
        assert len(second["chunks"]) == len(demo)
        assert second == build_plan(demo, 120)

    def test_the_sections_are_read_once_so_every_part_of_a_chunk_comes_from_the_same_reading(
        self, demo: tuple[Section, ...]
    ) -> None:
        walked = WalkedOnce(demo)
        assert build_plan(walked, 120) == build_plan(demo, 120)
        assert walked.walks == 1

    def test_the_styles_given_for_avoiding_are_copied_into_every_chunk(self) -> None:
        avoided = ["whistling"]
        chunks = build_plan([Section("A", 2, "d", ()), Section("B", 2, "d", ())], 120, avoided)[
            "chunks"
        ]
        chunks[0]["negative_styles"].append("humming")
        assert chunks[1]["negative_styles"] == ["whistling"]
        assert avoided == ["whistling"]


class TestChunkLimits:
    @pytest.mark.parametrize(
        ("length_ms", "bars"),
        [
            *[(3000, 1), (3001, 1), (59_999, 1), (119_999, 1), (120_000, 1)],
            *[(3000, 8), (3001, 8), (119_999, 30), (120_000, 30)],
        ],
    )
    def test_a_chunk_within_the_limits_is_planned(self, length_ms: int, bars: int) -> None:
        assert build_plan(*lasting(length_ms, bars))["chunks"][0]["duration_ms"] == length_ms

    @pytest.mark.parametrize(
        ("length_ms", "bars"),
        [(2999, 1), (2000, 1), (1, 1), (120_001, 1), (200_000, 1), (2999, 8), (120_001, 30)],
    )
    def test_a_chunk_beyond_either_limit_is_refused(self, length_ms: int, bars: int) -> None:
        sections, bpm = lasting(length_ms, bars)
        message = (
            f"sections[0] ('Edge') would last {length_ms} ms at {bpm} bpm, "
            "outside 3000-120000 ms; change its bars or the tempo"
        )
        with pytest.raises(ValueError, match=re.escape(message)):
            build_plan(sections, bpm)

    def test_the_limit_is_checked_on_the_rounded_length(self) -> None:
        # 2999.4 ms rounds down to 2999, which is out; 2999.6 rounds up to 3000, which is in.
        sections, _ = lasting(3000)
        with pytest.raises(ValueError, match=r"would last 2999 ms"):
            build_plan(sections, 240_000 / 2999.4)
        assert build_plan(sections, 240_000 / 2999.6)["chunks"][0]["duration_ms"] == 3000

    def test_the_refusal_names_the_section_by_place_and_title(
        self, demo: tuple[Section, ...]
    ) -> None:
        sections = [*demo[:2], Section("Short", 1, "d", ()), demo[2]]
        with pytest.raises(ValueError, match=re.escape("sections[2] ('Short') would last 2000 ms")):
            build_plan(sections, 120)

    def test_the_first_chunk_out_of_bounds_is_the_one_reported(self) -> None:
        sections = [
            Section("Fine", 2, "d", ()),
            Section("Tiny", 1, "d", ()),
            Section("Huge", 99, "d", ()),
        ]
        with pytest.raises(ValueError, match=re.escape("sections[1] ('Tiny')")):
            build_plan(sections, 120)

    def test_a_tempo_that_makes_the_demo_too_fast_is_refused(
        self, demo: tuple[Section, ...]
    ) -> None:
        build_plan(demo, 160)
        with pytest.raises(ValueError, match=r"would last 2981 ms"):
            build_plan(demo, 161)

    def test_a_tempo_far_beyond_the_limits_is_refused(self, demo: tuple[Section, ...]) -> None:
        message = (
            "sections[0] ('Intro') would last 1200 ms at 400.0 bpm, "
            "outside 3000-120000 ms; change its bars or the tempo"
        )
        with pytest.raises(ValueError, match=re.escape(message)):
            build_plan(demo, 400)

    def test_a_tempo_that_makes_a_section_too_long_is_refused(self) -> None:
        with pytest.raises(ValueError, match=r"would last 240000 ms"):
            build_plan([Section("Long", 60, "d", ())], 60)

    def test_a_slow_tempo_pushes_the_longest_section_over_the_upper_limit_first(
        self, demo: tuple[Section, ...]
    ) -> None:
        build_plan(demo, 6)
        with pytest.raises(ValueError, match=re.escape("sections[1] ('Verse') would last 122034")):
            build_plan(demo, 5.9)

    def test_a_section_too_long_to_count_is_refused_not_crashed_on(self) -> None:
        with pytest.raises(ValueError, match=r"is too long to count in ms"):
            build_plan([Section("Endless", 10**300, "d", ())], 1e-20)


class TestPlanInputs:
    def test_there_is_no_default_tempo(self, demo: tuple[Section, ...]) -> None:
        with pytest.raises(TypeError):
            build_plan(demo)  # type: ignore[call-arg]

    @pytest.mark.parametrize("bpm", [0, -120, -0.5, None, "120", True, math.nan, math.inf, TOO_BIG])
    def test_a_tempo_that_is_no_positive_number_is_refused(
        self, demo: tuple[Section, ...], bpm: object
    ) -> None:
        with pytest.raises(ValueError, match=r"bpm must be a positive number"):
            build_plan(demo, bpm)  # type: ignore[arg-type]

    @pytest.mark.parametrize("sections", [None, 5, "Intro", b"Intro", {"a": 1}, {1}, Section])
    def test_sections_must_come_in_a_list(self, sections: object) -> None:
        with pytest.raises(ValueError, match=r"sections must be a list or tuple"):
            build_plan(sections, 120)  # type: ignore[arg-type]

    def test_a_single_section_is_no_list_of_sections(self, section: Section) -> None:
        with pytest.raises(ValueError, match=r"sections must be a list or tuple"):
            build_plan(section, 120)  # type: ignore[arg-type]

    @pytest.mark.parametrize("sections", [[], ()])
    def test_a_plan_needs_at_least_one_section(self, sections: list[Section]) -> None:
        with pytest.raises(ValueError, match=r"a music plan needs at least one section"):
            build_plan(sections, 120)

    @pytest.mark.parametrize(
        "entry", [None, 5, "Intro", {"name": "Intro", "bars": 2}, ("Intro", 2, "d", ())]
    )
    def test_every_section_must_be_a_section(self, section: Section, entry: object) -> None:
        message = f"sections[1] must be a Section, got {entry!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            build_plan([section, entry], 120)  # type: ignore[list-item]

    @pytest.mark.parametrize("position", [0, 1, 2])
    def test_a_refused_section_is_named_by_its_place_in_the_list(
        self, section: Section, position: int
    ) -> None:
        sections: list[object] = [section, section, section]
        sections[position] = None
        with pytest.raises(ValueError, match=rf"sections\[{position}\] must be a Section"):
            build_plan(sections, 120)  # type: ignore[arg-type]

    def test_a_tuple_of_sections_does_as_well_as_a_list(self, section: Section) -> None:
        assert build_plan((section,), 120) == build_plan([section], 120)

    @pytest.mark.parametrize("avoided", [["whistling", "humming"], ("whistling", "humming")])
    def test_the_styles_to_avoid_may_be_a_list_or_a_tuple(
        self, section: Section, avoided: list[str] | tuple[str, ...]
    ) -> None:
        chunk = build_plan([section], 120, avoided)["chunks"][0]
        assert chunk["negative_styles"] == ["whistling", "humming"]

    def test_the_styles_to_avoid_replace_the_forbidden_voices(self, section: Section) -> None:
        chunk = build_plan([section], 120, ["whistling"])["chunks"][0]
        assert chunk["negative_styles"] == ["whistling"]

    def test_the_styles_to_avoid_reach_every_chunk(self, demo: tuple[Section, ...]) -> None:
        for chunk in build_plan(demo, 120, ("whistling",))["chunks"]:
            assert chunk["negative_styles"] == ["whistling"]

    def test_nothing_need_be_avoided(self, section: Section) -> None:
        assert build_plan([section], 120, [])["chunks"][0]["negative_styles"] == []

    @pytest.mark.parametrize("avoided", NOT_LISTS)
    def test_the_styles_to_avoid_must_come_in_a_list(
        self, section: Section, avoided: object
    ) -> None:
        with pytest.raises(ValueError, match=r"negative_styles must be a list or tuple"):
            build_plan([section], 120, avoided)  # type: ignore[arg-type]

    @pytest.mark.parametrize("style", [None, 5, b"x", "", " ", "\n", ["a"]])
    def test_every_style_to_avoid_must_be_text_with_something_in_it(
        self, section: Section, style: object
    ) -> None:
        with pytest.raises(ValueError, match=r"negative_styles\[1\] must be a non-empty text"):
            build_plan([section], 120, ["vocals", style])  # type: ignore[list-item]

    @pytest.mark.parametrize("position", [0, 1, 2])
    def test_a_refused_style_to_avoid_is_named_by_its_place(
        self, section: Section, position: int
    ) -> None:
        avoided = ["a", "b", "c"]
        avoided[position] = ""
        with pytest.raises(ValueError, match=rf"negative_styles\[{position}\] must be"):
            build_plan([section], 120, avoided)

    def test_the_inputs_are_checked_before_a_tempo_makes_a_chunk_too_short(self) -> None:
        sections = [Section("Tiny", 1, "d", ())]
        with pytest.raises(ValueError, match=r"negative_styles must be"):
            build_plan(sections, 400, "vocals")
        with pytest.raises(ValueError, match=r"bpm must be"):
            build_plan(sections, 0)


class TestPlanLogging:
    def test_a_built_plan_is_logged_once_as_information(
        self, demo: tuple[Section, ...], caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        build_plan(demo, 136.5)
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.INFO, "music plan of 7 chunks, 26371 ms in all, at 136.5 bpm")
        ]

    def test_a_whole_number_tempo_is_logged_as_the_float_it_was_planned_with(
        self, demo: tuple[Section, ...], caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger=LOGGER)
        build_plan(demo, 120)
        assert caplog.messages == ["music plan of 7 chunks, 30000 ms in all, at 120.0 bpm"]

    def test_a_refused_plan_is_not_logged_as_built(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        with pytest.raises(ValueError, match=r"outside"):
            build_plan([Section("Tiny", 1, "d", ())], 400)
        assert caplog.records == []

    def test_a_plan_refused_on_its_inputs_is_not_logged_either(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        with pytest.raises(ValueError, match=r"at least one section"):
            build_plan([], 120)
        assert caplog.records == []


class TestRequestFor:
    def test_a_request_is_the_plan_the_seed_and_the_format_in_that_order(
        self, demo: tuple[Section, ...]
    ) -> None:
        request = request_for(demo, 7, 136.5)
        assert list(request) == ["composition_plan", "seed", "output_format"]
        assert request["composition_plan"] == build_plan(demo, 136.5)
        assert (request["seed"], request["output_format"]) == (7, "mp3_48000_192")

    def test_the_request_asks_for_a_composition_plan_and_not_for_a_prompt(
        self, demo: tuple[Section, ...]
    ) -> None:
        assert "prompt" not in request_for(demo, 7, 136.5)

    def test_a_format_given_is_passed_on_exactly(self, demo: tuple[Section, ...]) -> None:
        assert request_for(demo, 1, 120, "pcm_44100")["output_format"] == "pcm_44100"
        assert request_for(demo, 1, 120, output_format="mp3_44100_128")["output_format"] == (
            "mp3_44100_128"
        )

    @pytest.mark.parametrize("seed", [0, 1, 7, 2**31 - 1, 2**32, 2**63 - 1])
    def test_any_whole_number_from_zero_is_a_seed(
        self, demo: tuple[Section, ...], seed: int
    ) -> None:
        assert request_for(demo, seed, 120)["seed"] == seed

    def test_a_numpy_seed_becomes_a_plain_integer_that_json_can_write(
        self, demo: tuple[Section, ...]
    ) -> None:
        request = request_for(demo, np.int64(12), 120)  # type: ignore[arg-type]
        assert type(request["seed"]) is int
        assert json.loads(json.dumps(request))["seed"] == 12

    def test_a_seed_of_any_size_is_passed_on_for_the_service_to_judge(
        self, demo: tuple[Section, ...]
    ) -> None:
        assert request_for(demo, 10**30, 120)["seed"] == 10**30

    @pytest.mark.parametrize("seed", [-1, -(2**40), 1.5, 3.0, "3", None, True, math.nan, math.inf])
    def test_a_seed_must_be_a_whole_number_from_zero(
        self, demo: tuple[Section, ...], seed: object
    ) -> None:
        message = f"seed must be a whole number, 0 or more, got {seed!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            request_for(demo, seed, 120)  # type: ignore[arg-type]

    @pytest.mark.parametrize("output_format", NOT_TEXT)
    def test_the_format_must_be_text_with_something_in_it(
        self, demo: tuple[Section, ...], output_format: object
    ) -> None:
        with pytest.raises(ValueError, match=r"output_format must be a non-empty text"):
            request_for(demo, 1, 120, output_format)  # type: ignore[arg-type]

    def test_there_is_no_default_tempo(self, demo: tuple[Section, ...]) -> None:
        with pytest.raises(TypeError):
            request_for(demo, 1)  # type: ignore[call-arg]

    def test_the_plan_is_refused_the_way_build_plan_refuses_it(
        self, demo: tuple[Section, ...]
    ) -> None:
        with pytest.raises(ValueError, match=r"sections\[0\] \('Intro'\) would last 2400 ms"):
            request_for(demo, 1, 200)
        with pytest.raises(ValueError, match=r"a music plan needs at least one section"):
            request_for([], 1, 120)
        with pytest.raises(ValueError, match=r"bpm must be a positive number"):
            request_for(demo, 1, 0)

    def test_a_request_can_be_written_as_json_and_read_back_unchanged(
        self, demo: tuple[Section, ...]
    ) -> None:
        request = request_for(demo, 5, 136.5)
        assert json.loads(json.dumps(request)) == request

    def test_a_bad_seed_is_refused_before_anything_is_planned(
        self, demo: tuple[Section, ...], caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        with pytest.raises(ValueError, match=r"seed must be"):
            request_for(demo, -1, 120)
        assert caplog.records == []

    def test_a_bad_format_is_refused_before_anything_is_planned(
        self, demo: tuple[Section, ...], caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        with pytest.raises(ValueError, match=r"output_format must be"):
            request_for(demo, 1, 120, " ")
        assert caplog.records == []

    def test_a_bad_seed_is_reported_even_when_the_plan_is_bad_too(self) -> None:
        with pytest.raises(ValueError, match=r"seed must be"):
            request_for([], -1, 0)


class TestTotalMinutes:
    def test_the_plan_is_billed_by_the_minute(self, demo: tuple[Section, ...]) -> None:
        assert total_minutes(build_plan(demo, 120)) == pytest.approx(0.5)

    def test_each_section_counts_as_the_rounded_length_it_was_planned_with(
        self, demo: tuple[Section, ...]
    ) -> None:
        assert total_minutes(build_plan(demo, 136.5)) == pytest.approx(26371 / 60000)
        assert total_minutes(build_plan(demo, 136.5)) == pytest.approx(0.43952, abs=1e-5)

    @pytest.mark.parametrize(
        ("durations", "minutes"),
        [
            ([60_000], 1.0),
            ([90_000], 1.5),
            ([1_500, 4_500], 0.1),
            ([20_000] * 3, 1.0),
            ([1], 1 / 60000),
        ],
    )
    def test_the_lengths_of_the_chunks_are_added_and_divided_by_a_minute(
        self, durations: list[int], minutes: float
    ) -> None:
        plan = {"chunks": [{"duration_ms": length} for length in durations]}
        assert total_minutes(plan) == minutes

    def test_a_tuple_of_chunks_will_do_and_other_keys_are_ignored(self) -> None:
        plan = {"chunks": ({"duration_ms": 30_000, "text": "x"},) * 2, "note": "ignored"}
        assert total_minutes(plan) == 1.0

    def test_numpy_lengths_are_counted_like_any_others(self) -> None:
        plan = {"chunks": [{"duration_ms": np.int64(30_000)}, {"duration_ms": np.int32(30_000)}]}
        assert total_minutes(plan) == 1.0

    def test_the_lengths_are_added_as_integers_before_dividing(self) -> None:
        plan = {"chunks": [{"duration_ms": 1}] * 60_000}
        assert total_minutes(plan) == 1.0

    @pytest.mark.parametrize("plan", [None, [], (), "chunks", 5, [{"duration_ms": 1}]])
    def test_a_plan_must_be_a_mapping_with_chunks(self, plan: object) -> None:
        message = f"plan must hold a list of chunks under 'chunks', got {plan!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            total_minutes(plan)  # type: ignore[arg-type]

    @pytest.mark.parametrize("chunks", [None, "abc", 5, {"duration_ms": 1}, [], ()])
    def test_the_chunks_must_be_a_list_with_something_in_it(self, chunks: object) -> None:
        with pytest.raises(ValueError, match=r"plan must hold a list of chunks under 'chunks'"):
            total_minutes({"chunks": chunks})

    def test_a_plan_without_chunks_is_refused(self) -> None:
        with pytest.raises(ValueError, match=r"plan must hold a list of chunks under 'chunks'"):
            total_minutes({"composition_plan": []})

    @pytest.mark.parametrize("chunk", [None, 5, "30000", [30_000], (30_000,)])
    def test_every_chunk_must_be_a_mapping(self, chunk: object) -> None:
        message = f"chunks[1] must be a chunk with a duration_ms, got {chunk!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            total_minutes({"chunks": [{"duration_ms": 1}, chunk]})

    @pytest.mark.parametrize("length", [None, 0, -5, 1.5, 30_000.0, "30000", True, math.nan])
    def test_every_chunk_needs_a_whole_number_of_milliseconds(self, length: object) -> None:
        message = f"chunks[1].duration_ms must be a whole number, 1 or more, got {length!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            total_minutes({"chunks": [{"duration_ms": 1}, {"duration_ms": length}]})

    def test_a_chunk_without_a_length_is_refused_by_its_place(self) -> None:
        with pytest.raises(ValueError, match=r"chunks\[0\].duration_ms must be a whole number"):
            total_minutes({"chunks": [{"text": "x"}]})

    @pytest.mark.parametrize("position", [0, 1, 2])
    def test_a_refused_chunk_is_named_by_its_place_in_the_list(self, position: int) -> None:
        chunks: list[object] = [{"duration_ms": 1}] * 3
        chunks[position] = None
        with pytest.raises(ValueError, match=rf"chunks\[{position}\] must be a chunk"):
            total_minutes({"chunks": chunks})
