from __future__ import annotations

import argparse
import io
import json
import subprocess
from collections.abc import Sequence
from fractions import Fraction
from pathlib import Path

import pytest
from builders import Write, document, requires_chrome, requires_ffmpeg, shot
from ffkit.cli import main
from ffkit.errors import GraphicsError, ManifestError
from ffkit.graphics import GraphicsRenderer, PageJob, PageSample
from ffkit.keepout import (
    BOXES_JS,
    Box,
    Collision,
    Item,
    KeepoutChecker,
    add_keepout_parser,
    collisions,
    items_from_probe,
    run_keepout,
    sample_times,
    stretches,
    zones_of,
)
from ffkit.manifest import Brand
from ffkit.templates import resolve_template


def element(index: int, name: str, box: Box, parent: int = -1) -> Item:
    return Item(name, box, index, parent)


class TestCollisions:
    def test_overlapping_elements_collide_by_the_shared_area(self) -> None:
        a = element(0, "card", Box(0, 0, 100, 50))
        b = element(1, "arrow", Box(80, 30, 100, 50))
        assert collisions([a, b], []) == [Collision("card", "arrow", 20, 20)]

    def test_boxes_that_only_touch_do_not_collide(self) -> None:
        a = element(0, "card", Box(0, 0, 100, 50))
        b = element(1, "arrow", Box(100, 0, 50, 50))
        assert collisions([a, b], []) == []

    def test_an_element_inside_a_tagged_one_is_not_its_collision(self) -> None:
        outer = element(0, "card", Box(0, 0, 100, 100))
        inner = element(1, "label", Box(10, 10, 20, 20), parent=0)
        deeper = element(2, "dot", Box(12, 12, 4, 4), parent=1)
        assert collisions([outer, inner, deeper], []) == []

    def test_a_zone_is_hit_by_a_tagged_element_and_zones_never_hit_each_other(self) -> None:
        card = element(0, "card", Box(0, 0, 100, 50))
        zones = [
            Item("zone logo", Box(90, 0, 40, 20)),
            Item("zone mark", Box(95, 5, 10, 10)),
        ]
        assert [(c.first, c.second) for c in collisions([card], zones)] == [
            ("card", "zone logo"),
            ("card", "zone mark"),
        ]

    def test_a_pad_widens_the_box_before_the_overlap_is_taken(self) -> None:
        found = items_from_probe(
            [
                {
                    "index": 0,
                    "parent": -1,
                    "name": "a",
                    "pad": 10,
                    "x": 0,
                    "y": 0,
                    "w": 50,
                    "h": 50,
                },
                {
                    "index": 1,
                    "parent": -1,
                    "name": "b",
                    "pad": 0,
                    "x": 55,
                    "y": 0,
                    "w": 20,
                    "h": 50,
                },
            ]
        )
        assert [(c.width, c.height) for c in collisions(found, [])] == [(5, 50)]


class TestClearZone:
    def logo(self, pad: float = 0) -> list[dict[str, object]]:
        return [
            {
                "index": 0,
                "parent": -1,
                "name": "logo",
                "pad": pad,
                "x": 100,
                "y": 100,
                "w": 80,
                "h": 40,
            }
        ]

    def test_the_logo_is_padded_by_a_fraction_of_its_drawn_height_on_every_side(self) -> None:
        (item,) = items_from_probe(self.logo(), clear_zone=0.5)
        assert item.box == Box(80, 80, 120, 80)

    def test_a_larger_own_pad_stays_and_other_elements_are_not_padded(self) -> None:
        (item,) = items_from_probe(self.logo(pad=30), clear_zone=0.5)
        assert item.box == Box(70, 70, 140, 100)
        other = [{**self.logo()[0], "name": "mark"}]
        assert items_from_probe(other, clear_zone=0.5)[0].box == Box(100, 100, 80, 40)

    def test_a_zone_a_few_pixels_off_the_logo_collides_only_with_the_clear_zone(self) -> None:
        zone = [Item("zone cta", Box(185, 100, 50, 40))]
        assert collisions(items_from_probe(self.logo()), zone) == []
        padded = collisions(items_from_probe(self.logo(), clear_zone=0.5), zone)
        assert [(c.first, c.second) for c in padded] == [("logo", "zone cta")]

    def test_the_manifest_brand_carries_the_clear_zone(self, write_manifest: Write) -> None:
        doc = document([shot("a", 1)])
        doc["project"]["brand"] = {"name": "Harbour", "clear_zone": 0.25}
        assert write_manifest(doc).brand == Brand("Harbour", None, None, (), 0.25)

    def test_a_negative_clear_zone_is_refused(self, write_manifest: Write) -> None:
        doc = document([shot("a", 1)])
        doc["project"]["brand"] = {"name": "Harbour", "clear_zone": -0.1}
        with pytest.raises(ManifestError, match="clear_zone cannot be negative"):
            write_manifest(doc)


class TestZones:
    def test_zones_are_read_from_params(self) -> None:
        (zone,) = zones_of({"keepout": [{"name": "logo", "x": 1, "y": 2, "w": 3, "h": 4}]})
        assert (zone.label, zone.box) == ("zone logo", Box(1, 2, 3, 4))

    @pytest.mark.parametrize(
        "bad",
        [[{"name": "a", "x": 0, "y": 0, "w": 0, "h": 5}], [{"x": 0}], "no", [{"name": "a"}]],
    )
    def test_a_malformed_zone_is_refused_with_its_place(self, bad: object) -> None:
        with pytest.raises(GraphicsError, match=r"params\.keepout"):
            zones_of({"keepout": bad})


class TestStretches:
    def hit(self, w: float = 10, h: float = 10) -> list[Collision]:
        return [Collision("card-2", "arrow-1", w, h)]

    def test_consecutive_samples_of_a_pair_become_one_stretch_with_the_deepest_overlap(
        self,
    ) -> None:
        samples = [
            (3.0, []),
            (3.25, self.hit(5, 5)),
            (3.5, self.hit(18, 40)),
            (3.75, self.hit(9, 9)),
        ]
        (found,) = stretches(samples, 0.25)
        assert (found.start_s, found.end_s, found.width, found.height) == (3.25, 3.75, 18, 40)
        assert found.text() == "card-2 x arrow-1, 3.25 to 3.75 s, deepest 18x40 px"

    def test_a_gap_of_samples_splits_a_pair_into_two_stretches(self) -> None:
        samples = [(1.0, self.hit()), (1.25, []), (1.5, []), (1.75, self.hit())]
        assert [(s.start_s, s.end_s) for s in stretches(samples, 0.25)] == [
            (1.0, 1.0),
            (1.75, 1.75),
        ]


class TestSampleTimes:
    def test_the_duration_itself_is_included(self) -> None:
        assert sample_times(1.0, 0.25) == [0.0, 0.25, 0.5, 0.75, 1.0]

    def test_a_step_that_does_not_divide_stops_before_the_end(self) -> None:
        assert sample_times(1.0, 0.4) == [0.0, 0.4, 0.8]

    def test_a_step_of_zero_is_refused(self) -> None:
        with pytest.raises(GraphicsError, match="--every"):
            sample_times(1.0, 0)


class BoxRenderer(GraphicsRenderer):
    """Reports two boxes that overlap from 0.5 s on, without a browser."""

    def __init__(self) -> None:
        self.asked: list[Sequence[float]] = []

    def sample(
        self,
        job: PageJob,
        moments: Sequence[float],
        probe: str | None = None,
        screenshot: bool = True,
    ) -> list[PageSample]:
        self.asked.append(moments)
        if probe == "window.__duration":
            return [PageSample(0.0, None, 1.0)]
        return [
            PageSample(
                t,
                None,
                [
                    {
                        "index": 0,
                        "parent": -1,
                        "name": "card",
                        "pad": 0,
                        "x": 0,
                        "y": 0,
                        "w": 50,
                        "h": 50,
                    },
                    {
                        "index": 1,
                        "parent": -1,
                        "name": "arrow",
                        "pad": 0,
                        "x": 40,
                        "y": 0,
                        "w": 60,
                        "h": 50,
                    },
                ]
                if t >= 0.5
                else [],
            )
            for t in moments
        ]


class LogoRenderer(GraphicsRenderer):
    """A logo at x 100 to 180, y 100 to 140, on a page of 1 s, with no browser."""

    def __init__(self) -> None:
        self.params: list[object] = []

    def sample(
        self,
        job: PageJob,
        moments: Sequence[float],
        probe: str | None = None,
        screenshot: bool = True,
    ) -> list[PageSample]:
        self.params.append(dict(job.params))
        logo = {"index": 0, "parent": -1, "name": "logo", "pad": 0}
        box = {"x": 100, "y": 100, "w": 80, "h": 40}
        return [PageSample(each, None, [{**logo, **box}]) for each in moments]


class TestRunKeepoutWithManifest:
    def run(self, tmp_path: Path, write_manifest: Write, clear_zone: float | None) -> int:
        doc = document([shot("a", 1)])
        doc["project"]["brand"] = {"name": "Harbour"}
        if clear_zone is not None:
            doc["project"]["brand"]["clear_zone"] = clear_zone
        write_manifest(doc)
        (tmp_path / "p.html").write_text("<p>x</p>", encoding="utf-8")
        params = tmp_path / "params.json"
        zone = {"name": "cta", "x": 185, "y": 100, "w": 50, "h": 40}
        params.write_text(json.dumps({"keepout": [zone]}), encoding="utf-8")
        argv = [
            *("graphics", "keepout", str(tmp_path / "p.html"), "--size", "270x480"),
            *("--params", str(params), "--at", "0", "--manifest", str(tmp_path / "manifest.json")),
        ]
        parser = argparse.ArgumentParser()
        add_keepout_parser(parser.add_subparsers(), lambda text: (270, 480))
        args = parser.parse_args(argv[1:])
        return run_keepout(args, io.StringIO(), KeepoutChecker(LogoRenderer()))

    def test_the_clear_zone_of_the_brand_turns_a_near_miss_into_a_collision(
        self, tmp_path: Path, write_manifest: Write
    ) -> None:
        assert self.run(tmp_path, write_manifest, None) == 0
        assert self.run(tmp_path, write_manifest, 0.5) == 1


class TestRunKeepout:
    def args(self, source: Path, **fields: object) -> argparse.Namespace:
        base = {
            "page": str(source),
            "graphics": None,
            "shot": None,
            "size": (96, 54),
            "params": None,
            "every": 0.25,
            "at": None,
            "manifest": None,
            "json": False,
        }
        return argparse.Namespace(**{**base, **fields})

    def test_a_collision_prints_its_stretch_and_exits_1(self, tmp_path: Path) -> None:
        page = tmp_path / "p.html"
        page.write_text("<p>x</p>", encoding="utf-8")
        out = io.StringIO()
        status = run_keepout(self.args(page), out, KeepoutChecker(BoxRenderer()))
        assert status == 1
        assert out.getvalue().strip() == "p: card x arrow, 0.50 to 1.00 s, deepest 10x50 px"

    def test_without_a_collision_it_says_how_many_samples_were_clear(self, tmp_path: Path) -> None:
        page = tmp_path / "p.html"
        page.write_text("<p>x</p>", encoding="utf-8")
        out = io.StringIO()
        status = run_keepout(self.args(page, at="0,0.25"), out, KeepoutChecker(BoxRenderer()))
        assert status == 0
        assert out.getvalue().strip() == "p: no collision in 2 sample(s)"

    def test_an_entry_names_its_shot_and_json_carries_the_numbers(self, tmp_path: Path) -> None:
        (tmp_path / "p.html").write_text("<p>x</p>", encoding="utf-8")
        spec = tmp_path / "g.json"
        spec.write_text(json.dumps({"overlays": [{"page": "p.html", "shot": "s07"}]}), "utf-8")
        out = io.StringIO()
        args = self.args(tmp_path / "p.html", page=None, graphics=spec, json=True)
        assert run_keepout(args, out, KeepoutChecker(BoxRenderer())) == 1
        (row,) = json.loads(out.getvalue())
        assert (row["where"], row["start_s"], row["end_s"]) == ("shot s07", 0.5, 1.0)

    def test_a_page_and_a_graphics_file_together_are_refused(self, tmp_path: Path) -> None:
        with pytest.raises(GraphicsError, match="PAGE, or --graphics"):
            run_keepout(self.args(tmp_path / "p.html", graphics=tmp_path / "g.json"), io.StringIO())


KEEPOUT_PAGE = """<!doctype html><script src="/__ffkit/ffkit-page.js"></script>
<body style="margin:0">
<div data-keepout="card" style="position:absolute;left:0;top:0;width:40px;height:20px"></div>
<div id="arrow" data-keepout="arrow" data-keepout-pad="5"
 style="position:absolute;top:0;width:20px;height:20px;left:60px"></div>
<script>window.__duration = 1; window.__seek = async (t) => {
  document.getElementById('arrow').style.left = (60 - 40 * t) + 'px';
};</script>"""


@requires_chrome
@requires_ffmpeg
class TestKeepoutReal:
    def test_a_moving_element_meets_a_static_one_at_the_time_the_boxes_overlap(
        self, tmp_path: Path
    ) -> None:
        page = tmp_path / "keep.html"
        page.write_text(KEEPOUT_PAGE, encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        argv = ["graphics", "keepout", str(page), "--size", "96x54", "--every", "0.25"]
        status = main(argv, out, err)
        # card: x 0 to 40; arrow with pad 5 starts at x 55 - 40 t, so they meet after 0.39 s
        assert status == 1, err.getvalue()
        assert out.getvalue().strip() == "keep: card x arrow, 0.50 to 1.00 s, deepest 25x20 px"

    def test_the_page_alone_is_clear_when_the_samples_stop_before_the_meeting(
        self, tmp_path: Path
    ) -> None:
        page = tmp_path / "keep.html"
        page.write_text(KEEPOUT_PAGE, encoding="utf-8")
        out = io.StringIO()
        argv = ["graphics", "keepout", str(page), "--size", "96x54", "--at", "0,0.25"]
        assert main(argv, out, io.StringIO()) == 0
        assert "no collision in 2 sample(s)" in out.getvalue()


@requires_chrome
@requires_ffmpeg
class TestEndCardLogo:
    def test_the_logo_of_the_end_card_is_tagged_and_measured(self, tmp_path: Path) -> None:
        logo = tmp_path / "logo.png"
        subprocess.run(
            [
                *("ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=40x20"),
                *("-frames:v", "1", str(logo)),
            ],
            check=True,
        )
        made = resolve_template("end_card", {"brand": "Harbour", "logo": str(logo), "duration": 1})
        job = PageJob(made.page, (270, 480), Fraction(25), None, made.params, made.mounts)
        (sample,) = GraphicsRenderer().sample(job, [0.9], probe=BOXES_JS, screenshot=False)
        (found,) = [each for each in sample.probe if each["name"] == "logo"]
        assert found["w"] > 0
        assert found["h"] > 0
