"""The value types of the family table: deadlines, curves, limits, camera, face and style words."""

from __future__ import annotations

import math
import re

import pytest
from dramakit.band import Band
from dramakit.family_terms import (
    CameraVocabulary,
    Curve,
    CurvePoint,
    Deadline,
    FaceWords,
    Placement,
    SpeakerLimit,
    SpeakerLimits,
    StyleKind,
    StyleWords,
)
from fixtures_families import STYLE_PHRASES


def curve(*points: tuple[float, float, float]) -> Curve:
    return Curve(tuple(CurvePoint(runtime, Band(low, high)) for runtime, low, high in points))


class TestDeadline:
    @pytest.mark.parametrize("runtime_s", [8, 16, 300])
    def test_a_deadline_in_seconds_does_not_move_with_the_runtime(self, runtime_s: float) -> None:
        assert Deadline(seconds=3).at(runtime_s) == 3

    @pytest.mark.parametrize(("runtime_s", "second"), [(16, 1.6), (120, 12), (300, 30)])
    def test_a_deadline_as_a_share_follows_the_runtime(
        self, runtime_s: float, second: float
    ) -> None:
        assert Deadline(share=0.1).at(runtime_s) == pytest.approx(second)

    @pytest.mark.parametrize(("runtime_s", "second"), [(60, 6), (150, 15), (300, 15)])
    def test_with_both_the_earlier_one_counts(self, runtime_s: float, second: float) -> None:
        assert Deadline(seconds=15, share=0.1).at(runtime_s) == pytest.approx(second)

    def test_a_deadline_may_be_the_whole_runtime(self) -> None:
        assert Deadline(share=1).at(40) == 40

    def test_a_deadline_without_a_limit_is_refused(self) -> None:
        with pytest.raises(ValueError, match="needs seconds, a share of the runtime, or both"):
            Deadline()

    @pytest.mark.parametrize("seconds", [0, -3, math.nan, math.inf, True, "3"])
    def test_seconds_must_be_a_positive_number(self, seconds: object) -> None:
        with pytest.raises(ValueError, match="the seconds of a deadline"):
            Deadline(seconds=seconds)  # type: ignore[arg-type]

    @pytest.mark.parametrize("share", [0, -0.1, math.nan, "0.1"])
    def test_a_share_must_be_a_positive_number(self, share: object) -> None:
        with pytest.raises(ValueError, match="the share of a deadline"):
            Deadline(share=share)  # type: ignore[arg-type]

    def test_a_share_cannot_pass_the_whole_runtime(self) -> None:
        with pytest.raises(ValueError, match=r"1 at most, got 1\.5"):
            Deadline(share=1.5)

    @pytest.mark.parametrize("runtime_s", [0, -16, math.nan, "16"])
    def test_the_runtime_must_be_positive(self, runtime_s: object) -> None:
        with pytest.raises(ValueError, match="the runtime"):
            Deadline(seconds=3).at(runtime_s)  # type: ignore[arg-type]

    def test_whole_numbers_are_read_as_floats(self) -> None:
        deadline = Deadline(seconds=3, share=1)

        assert (type(deadline.seconds), type(deadline.share)) == (float, float)


class TestCurve:
    @pytest.fixture
    def shots(self) -> Curve:
        return curve((30, 8, 20), (60, 15, 30), (120, 24, 40))

    @pytest.mark.parametrize(
        ("runtime_s", "band"), [(30, Band(8, 20)), (60, Band(15, 30)), (120, Band(24, 40))]
    )
    def test_a_runtime_of_a_point_gets_the_band_of_the_point(
        self, shots: Curve, runtime_s: float, band: Band
    ) -> None:
        assert shots.at(runtime_s) == band

    def test_between_two_points_both_ends_are_interpolated(self, shots: Curve) -> None:
        assert shots.at(45) == Band(11.5, 25)

    def test_each_segment_has_its_own_slope(self, shots: Curve) -> None:
        assert shots.at(90) == Band(19.5, 35)

    def test_below_the_first_point_the_band_shrinks_in_proportion(self, shots: Curve) -> None:
        assert shots.at(15) == Band(4, 10)

    def test_above_the_last_point_the_band_grows_in_proportion(self, shots: Curve) -> None:
        assert shots.at(240) == Band(48, 80)

    def test_a_single_point_scales_in_both_directions(self) -> None:
        single = curve((60, 10, 30))

        assert (single.at(30), single.at(60), single.at(120)) == (
            Band(5, 15),
            Band(10, 30),
            Band(20, 60),
        )

    def test_a_point_with_awkward_decimals_is_hit_exactly(self) -> None:
        awkward = curve((30, 10.1, 12.3), (60, 12.3, 30.7), (90, 13.7, 31.1))

        assert awkward.at(60) == Band(12.3, 30.7)

    def test_a_curve_may_be_flat_between_its_points(self) -> None:
        flat = curve((30, 10, 30), (60, 10, 30))

        assert flat.at(45) == Band(10, 30)

    @pytest.mark.parametrize("runtime_s", [0, -1, math.nan, "60"])
    def test_the_runtime_must_be_positive(self, shots: Curve, runtime_s: object) -> None:
        with pytest.raises(ValueError, match="the runtime"):
            shots.at(runtime_s)  # type: ignore[arg-type]

    def test_points_are_kept_as_a_tuple(self) -> None:
        listed = Curve([CurvePoint(30, Band(1, 2))])  # type: ignore[arg-type]

        assert isinstance(listed.points, tuple)

    def test_a_curve_without_points_is_refused(self) -> None:
        with pytest.raises(ValueError, match="at least one point"):
            Curve(())

    @pytest.mark.parametrize(
        "points",
        [
            [(60, 1, 2), (30, 1, 2)],
            [(30, 1, 2), (30, 1, 2)],
            [(30, 1, 2), (60, 1, 2), (45, 1, 2)],
        ],
    )
    def test_the_points_must_rise_in_runtime(
        self, points: list[tuple[float, float, float]]
    ) -> None:
        with pytest.raises(ValueError, match="from the shortest runtime to the longest"):
            curve(*points)

    def test_the_refusal_names_the_two_points_that_are_out_of_order(self) -> None:
        with pytest.raises(ValueError, match=r"longest; 30 s comes after 60 s$"):
            curve((60, 1, 2), (30, 1, 2))

    @pytest.mark.parametrize("runtime_s", [0, -30, math.inf])
    def test_a_point_needs_a_positive_runtime(self, runtime_s: float) -> None:
        with pytest.raises(ValueError, match="the runtime of a point"):
            CurvePoint(runtime_s, Band(1, 2))


class TestSpeakerLimits:
    @pytest.fixture
    def limits(self) -> SpeakerLimits:
        return SpeakerLimits((SpeakerLimit(120, 2), SpeakerLimit(300, 3)))

    @pytest.mark.parametrize(
        ("runtime_s", "speakers"),
        [(16, 2), (120, 2), (120.5, 3), (300, 3), (301, 3), (900, 3)],
    )
    def test_the_first_row_that_covers_the_runtime_decides(
        self, limits: SpeakerLimits, runtime_s: float, speakers: int
    ) -> None:
        assert limits.at(runtime_s) == speakers

    def test_a_single_row_covers_every_runtime(self) -> None:
        assert SpeakerLimits((SpeakerLimit(60, 2),)).at(600) == 2

    @pytest.mark.parametrize("runtime_s", [0, -1, math.nan])
    def test_the_runtime_must_be_positive(self, limits: SpeakerLimits, runtime_s: float) -> None:
        with pytest.raises(ValueError, match="the runtime"):
            limits.at(runtime_s)

    def test_no_rows_are_refused(self) -> None:
        with pytest.raises(ValueError, match="at least one row"):
            SpeakerLimits(())

    @pytest.mark.parametrize("rows", [[(300, 3), (120, 2)], [(120, 2), (120, 3)]])
    def test_the_rows_must_rise_in_runtime(self, rows: list[tuple[float, int]]) -> None:
        with pytest.raises(ValueError, match="from the shortest runtime to the longest"):
            SpeakerLimits(tuple(SpeakerLimit(*row) for row in rows))

    @pytest.mark.parametrize("speakers", [0, -1, 2.5, True])
    def test_a_limit_needs_a_whole_number_of_speakers(self, speakers: object) -> None:
        with pytest.raises(ValueError, match="the speakers of a limit"):
            SpeakerLimit(120, speakers)  # type: ignore[arg-type]

    @pytest.mark.parametrize("up_to_s", [0, -120])
    def test_a_limit_needs_a_positive_runtime(self, up_to_s: float) -> None:
        with pytest.raises(ValueError, match="the runtime of a limit"):
            SpeakerLimit(up_to_s, 2)


class TestPlacement:
    def test_a_share_of_the_runtime_is_kept_with_its_stage(self) -> None:
        placement = Placement("catalyst", Band(0.1, 0.2))

        assert (placement.stage, placement.share) == ("catalyst", Band(0.1, 0.2))

    @pytest.mark.parametrize("share", [Band(0, 1), Band(0.25, 0.25)])
    def test_the_whole_runtime_is_a_share(self, share: Band) -> None:
        assert Placement("hook", share).share == share

    @pytest.mark.parametrize("share", [Band(-0.1, 0.2), Band(0.5, 1.2)])
    def test_a_share_outside_the_runtime_is_refused(self, share: Band) -> None:
        with pytest.raises(ValueError, match="lies between 0 and 1"):
            Placement("catalyst", share)

    def test_a_stage_needs_a_name(self) -> None:
        with pytest.raises(ValueError, match="the stage of a placement"):
            Placement(" ", Band(0.1, 0.2))


class TestCameraVocabulary:
    def words(self, **changes: object) -> CameraVocabulary:
        fields: dict[str, object] = {
            "sizes": ("wide", "medium", "close-up"),
            "angles": ("eye level", "low angle"),
            "movements": ("static", "push in"),
            "close_sizes": frozenset({"close-up"}),
            "still_movements": frozenset({"static"}),
            "people_first_sizes": frozenset({"medium", "close-up"}),
        }
        return CameraVocabulary(**{**fields, **changes})  # type: ignore[arg-type]

    def test_the_words_are_kept_in_order(self) -> None:
        vocabulary = self.words()

        assert vocabulary.sizes == ("wide", "medium", "close-up")

    def test_lists_are_kept_as_tuples(self) -> None:
        assert isinstance(self.words(angles=["eye level"]).angles, tuple)

    @pytest.mark.parametrize("axis", ["sizes", "angles", "movements"])
    def test_an_axis_without_words_is_refused(self, axis: str) -> None:
        with pytest.raises(ValueError, match=f"at least one word in {axis}"):
            self.words(**{axis: ()})

    @pytest.mark.parametrize("axis", ["sizes", "angles", "movements"])
    def test_a_word_twice_in_an_axis_is_refused(self, axis: str) -> None:
        with pytest.raises(ValueError, match=f"camera {axis} list a word twice"):
            self.words(**{axis: ("a", "a")})

    def test_a_close_size_must_be_a_size(self) -> None:
        with pytest.raises(
            ValueError, match=r"close_sizes \['macro'\] are not all among the sizes"
        ):
            self.words(close_sizes=frozenset({"macro"}))

    def test_a_still_movement_must_be_a_movement(self) -> None:
        with pytest.raises(ValueError, match=r"still_movements \['freeze'\] are not all among"):
            self.words(still_movements=frozenset({"freeze"}))

    @pytest.mark.parametrize("movement", ["static", "Static", " STATIC "])
    def test_a_still_movement_is_still_however_it_is_spelled(self, movement: str) -> None:
        assert self.words().is_still(movement)

    @pytest.mark.parametrize("movement", ["push in", "", None])
    def test_any_other_movement_and_none_at_all_is_not_still(self, movement: str | None) -> None:
        assert not self.words().is_still(movement)

    def test_a_size_that_puts_people_first_must_be_a_size(self) -> None:
        with pytest.raises(
            ValueError, match=r"people_first_sizes \['macro'\] are not all among the sizes"
        ):
            self.words(people_first_sizes=frozenset({"macro"}))

    @pytest.mark.parametrize("size", ["close-up", "Close-Up", " close  up ", "medium", "MEDIUM"])
    def test_a_size_that_puts_people_first_does_so_however_it_is_spelled(self, size: str) -> None:
        assert self.words().puts_people_first(size)

    @pytest.mark.parametrize("size", ["wide", "", None])
    def test_any_other_size_and_none_at_all_puts_nobody_first(self, size: str | None) -> None:
        assert not self.words().puts_people_first(size)

    def test_the_sizes_that_put_people_first_do_not_follow_the_close_sizes(self) -> None:
        words = self.words()

        assert words.puts_people_first("medium")
        assert "medium" not in words.close_sizes


class TestFaceWords:
    def words(self, **changes: object) -> FaceWords:
        fields: dict[str, object] = {
            "wide_sizes": frozenset({"wide"}),
            "open_mouth": ("mouth open", "mid-word"),
        }
        return FaceWords(**{**fields, **changes})  # type: ignore[arg-type]

    def test_the_phrases_are_kept_in_order(self) -> None:
        assert self.words().open_mouth == ("mouth open", "mid-word")

    def test_lists_are_kept_as_a_tuple_and_a_set(self) -> None:
        words = self.words(wide_sizes=["wide", "wide"], open_mouth=["mouth open"])

        assert words.wide_sizes == {"wide"}
        assert words.open_mouth == ("mouth open",)

    def test_no_wide_size_is_refused(self) -> None:
        with pytest.raises(ValueError, match="at least one wide size"):
            self.words(wide_sizes=frozenset())

    def test_no_phrase_is_refused(self) -> None:
        with pytest.raises(ValueError, match="at least one phrase that opens the mouth"):
            self.words(open_mouth=())

    def test_a_phrase_without_words_is_refused(self) -> None:
        with pytest.raises(ValueError, match="holds no words"):
            self.words(open_mouth=("mouth open", "--"))

    def test_a_blank_phrase_is_refused(self) -> None:
        with pytest.raises(ValueError, match="a phrase"):
            self.words(open_mouth=("mouth open", "  "))

    @pytest.mark.parametrize("twin", ["Mouth  Open", "mouth-open", "MOUTH OPEN"])
    def test_a_phrase_that_differs_only_in_spelling_is_a_phrase_twice(self, twin: str) -> None:
        with pytest.raises(ValueError, match="list one twice"):
            self.words(open_mouth=("mouth open", twin))


def style_with(kind: StyleKind, phrases: tuple[str, ...]) -> StyleWords:
    return StyleWords({**STYLE_PHRASES, kind: phrases})


class TestStyleWords:
    def test_the_phrases_of_each_kind_are_kept_in_order(self) -> None:
        assert dict(StyleWords(STYLE_PHRASES).phrases) == STYLE_PHRASES

    def test_lists_are_kept_as_tuples(self) -> None:
        lists = {kind: list(phrases) for kind, phrases in STYLE_PHRASES.items()}

        words = StyleWords(lists)  # type: ignore[arg-type]

        assert words.phrases[StyleKind.EDIT] == ("hard cuts", "montage")

    @pytest.mark.parametrize(
        ("text", "said"),
        [
            (
                "A 1990s basketball court under a neon sign",
                ("basketball court", "1990s", "neon sign"),
            ),
            ("Basketball-Court at dusk", ("basketball court",)),
            ("neon sign, then 1990s", ("1990s", "neon sign")),
            ("a basketball by the court", ()),
            ("the 1990", ()),
        ],
    )
    def test_a_phrase_is_said_as_whole_words_in_a_row_however_spelled(
        self, text: str, said: tuple[str, ...]
    ) -> None:
        assert StyleWords(STYLE_PHRASES).said(StyleKind.SETTING, text) == said

    def test_a_word_inside_a_longer_word_is_not_said(self) -> None:
        assert StyleWords(STYLE_PHRASES).said(StyleKind.EDIT, "montages and hard-cutting") == ()

    def test_only_the_kind_asked_for_is_read(self) -> None:
        line = "Near-Monochrome, hard cuts on the beat, a neon sign"

        words = StyleWords(STYLE_PHRASES)

        assert [words.said(kind, line) for kind in StyleKind] == [
            ("neon sign",),
            ("hard cuts",),
            ("near-monochrome",),
        ]

    @pytest.mark.parametrize("text", [None, "", "   "])
    def test_no_text_says_nothing(self, text: str | None) -> None:
        assert StyleWords(STYLE_PHRASES).said(StyleKind.COLOUR, text) == ()

    def test_a_kind_left_out_is_refused(self) -> None:
        phrases = {StyleKind.SETTING: ("1990s",), StyleKind.EDIT: ("montage",)}

        with pytest.raises(ValueError, match=re.escape("missing ['colour'], unknown []")):
            StyleWords(phrases)

    def test_a_kind_that_is_not_one_is_refused(self) -> None:
        phrases = {kind.value: words for kind, words in STYLE_PHRASES.items()} | {
            "mood": ("eerie",)
        }

        with pytest.raises(ValueError, match=re.escape("missing [], unknown ['mood']")):
            StyleWords(phrases)  # type: ignore[arg-type]

    def test_a_kind_without_phrases_is_refused(self) -> None:
        with pytest.raises(ValueError, match="the edit words of a style line need at least one"):
            style_with(StyleKind.EDIT, ())

    def test_a_blank_phrase_is_refused(self) -> None:
        with pytest.raises(ValueError, match="a colour word must be a non-empty text"):
            style_with(StyleKind.COLOUR, ("teal", "  "))

    def test_a_phrase_without_words_is_refused(self) -> None:
        with pytest.raises(ValueError, match="the colour word '--' holds no words"):
            style_with(StyleKind.COLOUR, ("teal", "--"))

    @pytest.mark.parametrize("twin", ["Neon  Sign", "neon-sign", "NEON SIGN"])
    def test_a_phrase_that_differs_only_in_spelling_is_a_phrase_twice(self, twin: str) -> None:
        with pytest.raises(
            ValueError, match=f"the setting words list {re.escape(repr(twin))} twice"
        ):
            style_with(StyleKind.SETTING, ("neon sign", twin))

    def test_a_phrase_of_two_kinds_is_refused(self) -> None:
        message = "'montage' is listed among the setting words and again among the edit words"

        with pytest.raises(ValueError, match=re.escape(message)):
            style_with(StyleKind.SETTING, ("montage",))
