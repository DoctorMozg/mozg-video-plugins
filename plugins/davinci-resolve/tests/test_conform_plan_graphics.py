"""Logo and title-template cues: where they go, what blocks the plan and what is left out."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from conform_docs import (
    TITLE_SETTING,
    Rig,
    film,
    finding_codes,
    finding_of,
    findings_with,
    missing_shot,
    video_facts,
)
from dvrkit.conform_model import ConformPlan, PlanFormatError
from manifest_docs import Doc, cue, fake_sha256, logo_cue, write_media


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def logo_file(rig: Rig, name: str = "logo.png", size: tuple[int, int] = (640, 320)) -> str:
    """A picture of the logo, probed as one frame of `size` without sound."""
    return rig.file(name, video_facts(rig.path(name), 1, size=size, sound=False))


def logo_of(rig: Rig, cue_id: str = "mark", **fields: object) -> Doc:
    sha = logo_file(rig)
    block = {**cast("Doc", logo_cue(cue_id)["logo"]), "file": "logo.png", "sha256": sha}
    return {**logo_cue(cue_id), "logo": block, **fields}


def template_file(rig: Rig, text: str = TITLE_SETTING, name: str = "title.setting") -> str:
    return write_media(rig.folder, name, text.encode())


def title_of(rig: Rig, cue_id: str = "ttl", text: str = TITLE_SETTING, **fields: object) -> Doc:
    block = {
        "file": "title.setting",
        "sha256": template_file(rig, text),
        "fields": {"Subtitle": "Ep 3"},
    }
    return {**cue(cue_id, kind="title", text="THE ROAD"), "template": block, **fields}


class TestLogo:
    def test_a_logo_cue_becomes_a_logo_over_the_pictures_with_its_fades_in_frames(
        self, rig: Rig
    ) -> None:
        plan = film(rig, cues=[logo_of(rig, start_s=0.5, end_s=3)])

        (logo,) = plan.logos
        assert (logo.cue_id, logo.start_frame, logo.frames, logo.track) == ("mark", 12, 60, 2)
        assert (logo.position, logo.size, logo.width, logo.height) == (
            "bottom_right",
            0.15,
            640,
            320,
        )
        # 0.4 s at 24 fps is 10 frames (9.6, rounded half up).
        assert (logo.fade_in, logo.fade_out) == (10, 10)
        assert logo.file == str(rig.path("logo.png"))

    def test_a_logo_is_no_marker_and_no_caption(self, rig: Rig) -> None:
        plan = film(rig, cues=[logo_of(rig)])

        assert plan.markers == ()
        assert plan.captions == ()

    def test_a_fade_that_is_not_there_is_no_fade(self, rig: Rig) -> None:
        block = {**cast("Doc", logo_of(rig)["logo"])}
        del block["fade"]

        (logo,) = film(rig, cues=[logo_of(rig, logo=block)]).logos

        assert (logo.fade_in, logo.fade_out) == (0, 0)

    def test_fades_longer_than_the_logo_are_shortened_with_a_warning(self, rig: Rig) -> None:
        plan = film(rig, cues=[logo_of(rig, start_s=0, end_s=0.5)])

        (logo,) = plan.logos
        assert logo.fade_in + logo.fade_out <= logo.frames
        assert finding_of(plan, "fade_trimmed").level == "warn"

    def test_two_logos_that_overlap_take_two_tracks_and_a_later_one_reuses_the_first(
        self, rig: Rig
    ) -> None:
        cues = [
            logo_of(rig, "a", start_s=0, end_s=2),
            logo_of(rig, "b", start_s=1, end_s=3),
            logo_of(rig, "c", start_s=2.5, end_s=4),
        ]

        plan = film(rig, cues=cues)

        assert {logo.cue_id: logo.track for logo in plan.logos} == {"a": 2, "b": 3, "c": 2}

    @pytest.mark.parametrize(("fit", "warned"), [("fit", False), ("fill", False), ("crop", True)])
    def test_only_the_fit_that_was_not_measured_warns(
        self, rig: Rig, fit: str, warned: bool
    ) -> None:
        plan = film(rig, cues=[logo_of(rig)], fit=fit)

        assert bool(findings_with(plan, "logo_fit_unmeasured")) is warned

    def test_a_logo_goes_above_the_inserts(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), rig.ok_insert("i", 2, "a")]

        plan = film(rig, cues=[logo_of(rig)], shots=shots)

        assert [insert.track for insert in plan.inserts] == [2]
        assert plan.logos[0].track == 3

    def test_a_logo_file_that_changed_is_left_out_with_a_warning(self, rig: Rig) -> None:
        cues = [logo_of(rig)]
        cues[0]["logo"]["sha256"] = fake_sha256("b")  # type: ignore[index]

        plan = film(rig, cues=cues)

        assert plan.logos == ()
        warning = finding_of(plan, "graphic_dropped")
        assert (warning.level, warning.path) == ("warn", "/cues/0")
        assert "hash_changed" not in warning.message
        assert "logo file cannot be used" in warning.message

    def test_a_logo_past_the_pictures_is_left_out(self, rig: Rig) -> None:
        plan = film(rig, cues=[logo_of(rig, start_s=9, end_s=10)])

        assert plan.logos == ()
        assert "cue_dropped" in finding_codes(plan)

    def test_a_logo_of_a_skipped_shot_is_left_out(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2, fallback="skip")]
        plan = film(rig, cues=[logo_of(rig, shot_id="b")], shots=shots)

        assert plan.logos == ()


class TestTitle:
    def test_a_cue_with_a_template_becomes_a_title_with_its_text_and_fields(self, rig: Rig) -> None:
        plan = film(rig, cues=[title_of(rig, start_s=1, end_s=3)])

        (title,) = plan.titles
        assert (title.cue_id, title.text, title.fields) == ("ttl", "THE ROAD", {"Subtitle": "Ep 3"})
        assert (title.start_frame, title.frames, title.track) == (24, 48, 2)
        assert plan.markers == ()

    def test_a_template_with_a_field_that_runs_code_blocks_the_plan(self, rig: Rig) -> None:
        hostile = TITLE_SETTING.replace(
            'Name = "Title",', 'Name = "Title", StartRenderScript = "x",'
        )

        plan = film(rig, cues=[title_of(rig, text=hostile)])

        assert plan.blocked
        assert "can run code" in finding_of(plan, "template_unusable").message
        assert plan.titles == ()

    def test_a_field_the_template_does_not_have_blocks_the_plan(self, rig: Rig) -> None:
        cues = [title_of(rig)]
        cues[0]["template"]["fields"] = {"Date": "1 May"}  # type: ignore[index]

        plan = film(rig, cues=cues)

        assert plan.blocked
        assert "no slot named" in finding_of(plan, "template_unusable").message

    def test_a_template_file_that_changed_is_left_out_with_a_warning(self, rig: Rig) -> None:
        cues = [title_of(rig)]
        cues[0]["template"]["sha256"] = fake_sha256("c")  # type: ignore[index]

        plan = film(rig, cues=cues)

        assert plan.titles == ()
        assert "template file cannot be used" in finding_of(plan, "graphic_dropped").message


class TestPlanFile:
    def test_a_plan_with_graphics_reads_back_equal(self, rig: Rig) -> None:
        plan = film(rig, cues=[logo_of(rig), title_of(rig, start_s=2, end_s=4)])

        again = ConformPlan.from_json(plan.to_json())

        assert again == plan
        assert len(again.logos) == len(again.titles) == 1

    def test_a_plan_without_graphics_does_not_name_them(self, rig: Rig) -> None:
        plan = film(rig, cues=[cue("c1")])

        assert '"logos"' not in plan.to_json()
        assert '"titles"' not in plan.to_json()

    def test_the_plan_text_lists_the_graphics(self, rig: Rig) -> None:
        text = film(rig, cues=[logo_of(rig), title_of(rig, start_s=2, end_s=4)]).describe()

        assert "Graphics: 1 logo(s), 1 title(s)" in text
        assert "bottom_right, 15% of the width" in text
        assert "title ttl: THE ROAD" in text

    def test_an_empty_graphics_key_is_refused_on_reading(self, rig: Rig) -> None:
        import json

        document = json.loads(film(rig, cues=[logo_of(rig)]).to_json())
        document["titles"] = []

        with pytest.raises(PlanFormatError, match="written only when it lists something"):
            ConformPlan.from_json(json.dumps(document))


def test_a_series_intro_moves_the_graphics_with_everything_else(rig: Rig) -> None:
    from dvrkit.conform_series import shifted

    plan = film(rig, cues=[logo_of(rig, start_s=1, end_s=2), title_of(rig, start_s=2, end_s=3)])

    moved = shifted(plan, 48)

    assert [logo.start_frame for logo in moved.logos] == [24 + 48]
    assert [title.start_frame for title in moved.titles] == [48 + 48]
