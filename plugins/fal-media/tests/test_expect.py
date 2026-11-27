"""What a plan request promises about its file, read from the contract's `expect` object."""

from __future__ import annotations

import pytest
from falkit.expect import Expect, ExpectError

WHERE = "requests[2]/expect"
FULL = {"duration_s": 5.0, "width": 1280, "height": 720, "fps": 24, "has_audio": True}


class TestReadingAnExpect:
    def test_every_field_comes_from_its_own_key(self) -> None:
        assert Expect.read(FULL, WHERE) == Expect(
            duration_s=5.0, width=1280, height=720, fps=24.0, has_audio=True
        )

    def test_an_empty_object_promises_nothing(self) -> None:
        assert Expect.read({}, WHERE) == Expect()

    @pytest.mark.parametrize("key", ["duration_s", "width", "height", "fps", "has_audio"])
    def test_a_field_left_out_is_none(self, key: str) -> None:
        raw: dict[str, object] = dict(FULL)
        del raw[key]

        assert getattr(Expect.read(raw, WHERE), key) is None

    @pytest.mark.parametrize(("stated", "read"), [(1920.0, 1920), (1, 1)])
    def test_a_size_written_as_a_whole_float_is_a_whole_number(
        self, stated: float, read: int
    ) -> None:
        found = Expect.read({"width": stated, "height": stated}, WHERE)

        assert (found.width, found.height) == (read, read)
        assert isinstance(found.width, int)

    def test_a_whole_number_rate_and_length_read_as_floats(self) -> None:
        found = Expect.read({"duration_s": 4, "fps": 30}, WHERE)

        assert (found.duration_s, found.fps) == (4.0, 30.0)
        assert isinstance(found.fps, float)

    def test_has_audio_false_is_kept_and_not_taken_for_unstated(self) -> None:
        assert Expect.read({"has_audio": False}, WHERE).has_audio is False


class TestRefusedExpects:
    @pytest.mark.parametrize("raw", [[], "5 s", None, 5])
    def test_anything_but_an_object_is_refused_naming_the_place(self, raw: object) -> None:
        with pytest.raises(ExpectError, match=r"^requests\[2\]/expect must be an object, got "):
            Expect.read(raw, WHERE)

    def test_fields_the_contract_does_not_know_are_named_in_order(self) -> None:
        with pytest.raises(ExpectError) as caught:
            Expect.read({"width": 1, "sound": True, "codec": "h264"}, WHERE)

        assert str(caught.value) == (
            "requests[2]/expect has fields the contract does not know: codec, sound"
        )

    @pytest.mark.parametrize(
        ("key", "value", "wanted"),
        [
            ("duration_s", 0, "a number above 0"),
            ("duration_s", -1.5, "a number above 0"),
            ("duration_s", "5", "a number above 0"),
            ("duration_s", True, "a number above 0"),
            ("duration_s", float("nan"), "a number above 0"),
            ("duration_s", float("inf"), "a number above 0"),
            ("fps", 0.0, "a number above 0"),
            ("width", 0, "a whole number, 1 or more"),
            ("width", -1280, "a whole number, 1 or more"),
            ("width", 1280.5, "a whole number, 1 or more"),
            ("width", "1280", "a whole number, 1 or more"),
            ("width", True, "a whole number, 1 or more"),
            ("height", 0.0, "a whole number, 1 or more"),
            ("height", float("inf"), "a whole number, 1 or more"),
            ("has_audio", 1, "true or false"),
            ("has_audio", "true", "true or false"),
        ],
    )
    def test_a_value_the_contract_does_not_allow_is_refused_naming_the_field(
        self, key: str, value: object, wanted: str
    ) -> None:
        with pytest.raises(
            ExpectError, match=rf"^requests\[2\]/expect/{key} must be {wanted}, got "
        ):
            Expect.read({key: value}, WHERE)

    @pytest.mark.parametrize("key", ["duration_s", "width", "height", "fps", "has_audio"])
    def test_a_json_null_is_refused_since_the_contract_has_no_null(self, key: str) -> None:
        with pytest.raises(
            ExpectError, match=rf"^requests\[2\]/expect/{key} must be .*, got null$"
        ):
            Expect.read({key: None}, WHERE)


class TestBuildingAnExpect:
    @pytest.mark.parametrize(
        "changes",
        [
            {"width": 0},
            {"width": 1.0},
            {"height": True},
            {"duration_s": -1.0},
            {"duration_s": True},
            {"fps": 0},
            {"fps": "24"},
            {"has_audio": 1},
        ],
    )
    def test_the_same_rules_hold_for_a_value_built_in_code(
        self, changes: dict[str, object]
    ) -> None:
        with pytest.raises(ExpectError, match=r" must be "):
            Expect(**changes)  # type: ignore[arg-type]

    def test_a_built_value_without_fields_is_the_empty_promise(self) -> None:
        assert Expect() == Expect.read({}, WHERE)


class TestWindow:
    def test_a_window_is_the_part_of_the_take_the_shot_plans_to_use(self) -> None:
        found = Expect.read({"duration_s": 5, "window": {"in_s": 1, "out_s": 4}}, WHERE)

        assert found.window is not None
        assert (found.window.in_s, found.window.out_s, found.window.length_s) == (1.0, 4.0, 3.0)

    def test_a_window_left_out_is_none(self) -> None:
        assert Expect.read({"duration_s": 5}, WHERE).window is None

    @pytest.mark.parametrize(
        ("raw", "message"),
        [
            ({"in_s": 1}, "must hold in_s and out_s and nothing else, got out_s"),
            ({"in_s": 1, "out_s": 2, "mid_s": 1}, "got mid_s"),
            ({"in_s": 3, "out_s": 3}, "window/out_s must be after in_s (3 s)"),
            ({"in_s": -1, "out_s": 3}, "window/in_s must be seconds, 0 or more"),
            ({"in_s": "1", "out_s": 3}, "window/in_s and window/out_s must be numbers"),
            ("1-4", "window must be an object with in_s and out_s"),
            (None, "window must be an object with in_s and out_s, got null"),
        ],
    )
    def test_a_window_that_is_no_stretch_is_refused_by_name(
        self, raw: object, message: str
    ) -> None:
        with pytest.raises(ExpectError, match=r"^requests\[2\]/expect/") as caught:
            Expect.read({"window": raw}, WHERE)

        assert message in str(caught.value)
