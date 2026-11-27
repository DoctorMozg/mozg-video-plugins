from __future__ import annotations

import re
from pathlib import Path

import pytest
from ffkit.errors import GraphicsError
from ffkit.graphics import DATA
from ffkit.templates import EASINGS, FONT_MOUNT, LOGO_MOUNT, TEMPLATES, resolve_template

WORDS = [{"text": "one", "start": 0.0, "end": 0.4}, {"text": "two", "start": 0.5, "end": 1.0}]
MINIMAL: dict[str, dict[str, object]] = {
    "title": {"text": "Hello"},
    "lower_third": {"name": "Anna"},
    "kinetic_caption": {"words": WORDS},
    "prop_card": {"title": "Notice"},
    "counter": {"to": 167},
    "end_card": {"brand": "Harbour Dental"},
    "legal_super": {"text": "Terms apply."},
    "slam_banner": {"text": "Call now"},
    # Any file stands for the logo here; only the page reads it.
    "logo": {"logo": __file__},
}


class TestParameters:
    @pytest.mark.parametrize("name", sorted(TEMPLATES))
    def test_every_template_has_a_page_and_defaults_for_what_is_not_required(
        self, name: str
    ) -> None:
        job = resolve_template(name, MINIMAL[name])
        assert job.page.is_file()
        assert job.params["duration"] > 0

    def test_a_misspelled_parameter_names_it_and_lists_the_valid_ones(self) -> None:
        with pytest.raises(GraphicsError, match=r"no parameter txt.*text"):
            resolve_template("title", {"text": "x", "txt": "y"})

    def test_a_missing_required_parameter_is_named(self) -> None:
        with pytest.raises(GraphicsError, match="needs the parameter name"):
            resolve_template("lower_third", {})

    @pytest.mark.parametrize(
        ("name", "given", "message"),
        [
            ("title", {"text": "x", "color": "red; background: url(x)"}, "title.color"),
            ("title", {"text": "x", "duration": -1}, "title.duration"),
            ("title", {"text": "  "}, "must not be blank"),
            ("kinetic_caption", {"words": [{"text": "a", "start": 1, "end": 0.5}]}, "end after"),
            ("kinetic_caption", {"words": [{"text": "a"}]}, "exactly text, start and end"),
            ("prop_card", {"title": "x", "kind": "poster"}, "one of document, sign"),
        ],
    )
    def test_a_bad_value_names_the_parameter(
        self, name: str, given: dict[str, object], message: str
    ) -> None:
        with pytest.raises(GraphicsError, match=message):
            resolve_template(name, given)

    def test_an_unknown_template_lists_the_known_ones(self) -> None:
        with pytest.raises(GraphicsError, match="title, lower_third"):
            resolve_template("poster", {})

    def test_a_font_file_is_mounted_and_named_by_url_not_by_path(self, tmp_path: Path) -> None:
        font = tmp_path / "Face.ttf"
        font.write_bytes(b"x")
        job = resolve_template("title", {"text": "x", "font_file": str(font)})
        assert job.mounts == {FONT_MOUNT: tmp_path}
        assert job.params["font_url"] == FONT_MOUNT + "Face.ttf"
        assert "font_file" not in job.params

    def test_a_missing_font_file_is_an_error(self, tmp_path: Path) -> None:
        with pytest.raises(GraphicsError, match="not a file"):
            resolve_template("title", {"text": "x", "font_file": str(tmp_path / "no.ttf")})

    def test_a_caption_lasts_until_its_last_word_ends_unless_told_otherwise(self) -> None:
        assert resolve_template("kinetic_caption", {"words": WORDS}).params["duration"] == 1.3
        job = resolve_template("kinetic_caption", {"words": WORDS, "duration": 5})
        assert job.params["duration"] == 5


class TestMotion:
    def test_the_curves_offered_are_the_ones_the_page_script_draws(self) -> None:
        script = (DATA / "ffkit-motion.js").read_text(encoding="utf-8")
        block = script[
            script.index("const EASINGS = {") : script.index("  };", script.index("const EASINGS"))
        ]
        drawn = re.findall(r"^    '?([a-z-]+)'?[:,]", block, re.MULTILINE)

        assert tuple(drawn) == EASINGS

    @pytest.mark.parametrize("name", ["title", "lower_third", "counter", "end_card"])
    def test_every_moving_template_takes_its_curves_and_timing(self, name: str) -> None:
        given = {**MINIMAL[name], "ease_in": "spring", "reveal": "blur", "stagger": 0.2}

        params = resolve_template(name, given).params

        assert (params["ease_in"], params["reveal"], params["stagger"]) == ("spring", "blur", 0.2)
        assert params["ease_out"] == "cubic-in"

    def test_an_unknown_curve_lists_the_curves(self) -> None:
        with pytest.raises(GraphicsError, match="one of linear, cubic-in"):
            resolve_template("title", {"text": "x", "ease_in": "bounce"})

    def test_an_entrance_that_ends_after_the_exit_starts_is_refused_with_its_seconds(self) -> None:
        given = {"text": "x", "duration": 2, "delay": 1, "enter": 0.8, "exit": 0.5}

        with pytest.raises(GraphicsError, match=r"ends at 1.8 s, after the exit starts at 1.5 s"):
            resolve_template("title", given)

    def test_a_short_page_fits_the_default_entrance_and_exit_into_thirds(self) -> None:
        params = resolve_template("title", {"text": "x", "duration": 0.6}).params

        assert (params["enter"], params["exit"]) == pytest.approx((0.2, 0.2))

    def test_timing_the_caller_gives_is_kept_as_given(self) -> None:
        params = resolve_template("title", {"text": "x", "duration": 6, "enter": 1.5}).params

        assert (params["enter"], params["exit"]) == (1.5, 0.5)

    def test_a_logo_is_mounted_and_named_by_url(self, tmp_path: Path) -> None:
        logo = tmp_path / "mark.png"
        logo.write_bytes(b"x")

        job = resolve_template("end_card", {"brand": "B", "logo": str(logo)})

        assert job.mounts == {LOGO_MOUNT: tmp_path}
        assert job.params["logo_url"] == LOGO_MOUNT + "mark.png"
        assert "logo" not in job.params

    def test_an_end_card_takes_a_link_and_shows_none_by_default(self) -> None:
        given = resolve_template("end_card", {"brand": "B", "link": "b.example"}).params

        assert (given["link"], resolve_template("end_card", {"brand": "B"}).params["link"]) == (
            "b.example",
            "",
        )

    def test_a_counter_needs_where_it_counts_to(self) -> None:
        with pytest.raises(GraphicsError, match="needs the parameter to"):
            resolve_template("counter", {"from": 1})


class TestSlamBanner:
    def test_it_lands_after_a_third_of_a_second_unless_told_otherwise(self) -> None:
        assert resolve_template("slam_banner", MINIMAL["slam_banner"]).params["slam"] == 0.3

    @pytest.mark.parametrize(
        ("given", "message"),
        [
            ({"position": "left"}, "one of top, center, bottom"),
            ({"tilt": 45}, "slam_banner.tilt"),
            ({"from_scale": 0.5}, "slam_banner.from_scale"),
            ({"text": " "}, "must not be blank"),
        ],
    )
    def test_a_bad_value_names_the_parameter(self, given: dict[str, object], message: str) -> None:
        with pytest.raises(GraphicsError, match=message):
            resolve_template("slam_banner", {"text": "x", **given})
