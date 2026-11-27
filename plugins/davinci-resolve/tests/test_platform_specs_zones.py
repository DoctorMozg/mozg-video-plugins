"""Platform specs: safe zones, the universal zone and the QA gate rules."""

from __future__ import annotations

import re
from typing import Any

import pytest
from dvrkit.platform_specs import GATE_IDS, PLATFORMS, GateRule, PlatformSpecs, SafeZone
from platform_docs import KNOWN, load, make_doc, make_gate, make_row, make_zone, refuses, with_zones

ONE = "safe_zones.zone_one"
ALL_PLATFORMS = ", ".join(PLATFORMS)
NO_PICTURE = "the margins leave no picture inside 1080x1920"
DIFFER = "the field takes one value, but the rows differ"
SIDES = ("top", "bottom", "left", "right")


def quoted(text: object) -> str:
    return re.escape(repr(text))


def zone_of(zone: dict[str, Any] | None = None, /, **margins: object) -> SafeZone:
    return load(with_zones(zone_one=zone or make_zone(**margins))).zones["zone_one"]


def row_id(side: str, source_id: str = "S4") -> str:
    return re.escape(f"{ONE}.{side}[{source_id}]")


def damaged_zone(**changes: object) -> dict[str, Any]:
    return {**make_zone(), **changes}


def with_confidences(zone: dict[str, Any], *confidences: str) -> dict[str, Any]:
    """Sets the confidence of the first rows of the zone, in the order of its sides."""
    for row, confidence in zip(zone["rows"], confidences, strict=False):
        row["confidence"] = confidence
    return zone


def without_sides(zone: dict[str, Any], *sides: str) -> dict[str, Any]:
    return {**zone, "rows": [row for row in zone["rows"] if row["field"] not in sides]}


class TestZoneRead:
    def test_a_zone_has_a_margin_on_each_side(self) -> None:
        zone = zone_of()

        assert (zone.name, zone.applies_to) == ("zone_one", ("instagram_reels",))
        assert (zone.top, zone.bottom, zone.left, zone.right) == (200, 600, 60, 80)
        assert (zone.bottom_with_disclaimer, zone.right_below_y840) == (None, None)

    def test_the_partial_margins_are_read(self) -> None:
        zone = zone_of(bottom_with_disclaimer=700, right_below_y840=300)

        assert (zone.bottom_with_disclaimer, zone.right_below_y840) == (700, 300)

    def test_a_partial_margin_may_equal_the_full_one(self) -> None:
        zone = zone_of(bottom_with_disclaimer=600, right_below_y840=80)

        assert (zone.bottom_with_disclaimer, zone.right_below_y840) == (600, 80)

    def test_a_zone_may_cover_several_platforms(self) -> None:
        zone = zone_of(make_zone(("tiktok", "x", "linkedin")))

        assert zone.applies_to == ("tiktok", "x", "linkedin")

    def test_a_margin_of_zero_pixels_is_a_margin(self) -> None:
        assert zone_of(left=0).left == 0

    def test_the_rows_of_a_zone_are_kept_in_the_order_of_the_sides(self) -> None:
        zone = make_zone(bottom_with_disclaimer=700)
        zone["rows"].reverse()

        assert [row.id for row in zone_of(zone).rows] == [
            f"{ONE}.{side}[S4]" for side in (*SIDES, "bottom_with_disclaimer")
        ]

    def test_sources_may_repeat_a_margin_they_agree_on(self) -> None:
        zone = make_zone()
        zone["rows"].append(make_row("top", value=200, source_id="S5"))

        assert zone_of(zone).top == 200

    @pytest.mark.parametrize(
        ("confidences", "weakest"),
        [
            (("h", "h", "h", "h"), "h"),
            (("h", "m", "h", "h"), "m"),
            (("h", "m", "l", "h"), "l"),
            (("m", "m", "m", "m"), "m"),
            (("l", "h", "h", "h"), "l"),
        ],
    )
    def test_a_zone_is_as_sure_as_its_weakest_row(
        self, confidences: tuple[str, ...], weakest: str
    ) -> None:
        assert zone_of(with_confidences(make_zone(), *confidences)).confidence == weakest

    def test_zones_are_listed_by_name(self) -> None:
        zones = {"b_zone": make_zone(("tiktok",)), "a_zone": make_zone(("instagram_reels",))}

        assert list(load(with_zones(**zones)).zones) == ["a_zone", "b_zone"]


class TestZoneMargins:
    @pytest.mark.parametrize("side", SIDES)
    @pytest.mark.parametrize(
        ("value", "message"),
        [
            (-1, "value -1 is negative"),
            (12.5, "value 12.5 must be a whole number"),
            (200.0, "value 200.0 must be a whole number"),
            ("200", "value '200' is not a finite number"),
            (True, "value True is not a finite number"),
            (None, "value None is not a finite number"),
        ],
    )
    def test_a_margin_is_a_whole_number_of_pixels(
        self, side: str, value: object, message: str
    ) -> None:
        with refuses(rf"{row_id(side)}: {message}$"):
            zone_of(**{side: value})

    @pytest.mark.parametrize("unit", ["mm", "%", "PX", None, "fps"])
    def test_a_margin_is_in_pixels(self, unit: str | None) -> None:
        zone = make_zone()
        zone["rows"][0]["unit"] = unit

        with refuses(rf"{row_id('top')}: unit {unit!r} is not one of px$"):
            zone_of(zone)

    @pytest.mark.parametrize(("top", "bottom"), [(960, 959), (0, 1919), (1919, 0), (1, 1)])
    def test_the_top_and_bottom_may_leave_a_picture_of_one_pixel(
        self, top: int, bottom: int
    ) -> None:
        assert zone_of(top=top, bottom=bottom).top == top

    @pytest.mark.parametrize(("left", "right"), [(540, 539), (0, 1079), (1079, 0)])
    def test_the_left_and_right_may_leave_a_picture_of_one_pixel(
        self, left: int, right: int
    ) -> None:
        assert zone_of(left=left, right=right).left == left

    @pytest.mark.parametrize(
        "margins",
        [
            {"top": 960, "bottom": 960},
            {"top": 0, "bottom": 1920},
            {"top": 1000, "bottom": 1000},
            {"left": 540, "right": 540},
            {"left": 0, "right": 1080},
            {"left": 600, "right": 600},
            {"bottom_with_disclaimer": 1720},
            {"right_below_y840": 1020},
        ],
    )
    def test_margins_that_leave_no_picture(self, margins: dict[str, int]) -> None:
        with refuses(rf"{ONE}: {NO_PICTURE}$"):
            zone_of(**margins)

    def test_a_partial_margin_that_just_leaves_a_picture(self) -> None:
        zone = zone_of(bottom_with_disclaimer=1719, right_below_y840=1019)

        assert (zone.bottom_with_disclaimer, zone.right_below_y840) == (1719, 1019)

    @pytest.mark.parametrize(
        ("margins", "message"),
        [
            (
                {"bottom_with_disclaimer": 599},
                "bottom_with_disclaimer 599 is smaller than bottom 600",
            ),
            ({"bottom_with_disclaimer": 0}, "bottom_with_disclaimer 0 is smaller than bottom 600"),
            ({"right_below_y840": 79}, "right_below_y840 79 is smaller than right 80"),
            ({"right_below_y840": 0}, "right_below_y840 0 is smaller than right 80"),
        ],
    )
    def test_a_partial_margin_may_not_undercut_the_full_one(
        self, margins: dict[str, int], message: str
    ) -> None:
        with refuses(rf"{ONE}: {message}$"):
            zone_of(**margins)

    @pytest.mark.parametrize("side", SIDES)
    def test_a_zone_needs_a_row_for_each_side(self, side: str) -> None:
        with refuses(rf"{ONE}: needs a row for each side, missing {side}$"):
            zone_of(without_sides(make_zone(), side))

    def test_every_missing_side_is_named_in_the_order_of_the_sides(self) -> None:
        with refuses(rf"{ONE}: needs a row for each side, missing top, right$"):
            zone_of(without_sides(make_zone(), "right", "top"))

    def test_the_partial_margins_alone_are_no_zone(self) -> None:
        zone = {**make_zone(), "rows": [make_row("bottom_with_disclaimer", source_id="S4")]}

        with refuses(rf"{ONE}: needs a row for each side, missing top, bottom, left, right$"):
            zone_of(zone)


class TestZoneRows:
    def test_a_zone_row_cannot_use_a_field_of_a_platform(self) -> None:
        zone = make_zone()
        zone["rows"].append(make_row("fps_range", source_id="S4"))

        with refuses(rf"{re.escape(ONE)}\[4\]: field 'fps_range' is not in the catalog of {ONE}$"):
            zone_of(zone)

    def test_a_platform_row_cannot_use_a_margin(self) -> None:
        doc = make_doc()
        doc["platforms"]["tiktok"].append(make_row("top", source_id="S12"))

        with refuses(r"tiktok\[2\]: field 'top' is not in the catalog of tiktok$"):
            load(doc)

    def test_a_margin_from_one_source_twice(self) -> None:
        zone = make_zone()
        zone["rows"].append(make_row("top", value=210, source_id="S4"))

        with refuses(rf"{row_id('top')}: the row appears twice$"):
            zone_of(zone)

    def test_sources_that_disagree_on_a_margin(self) -> None:
        zone = make_zone()
        zone["rows"].append(make_row("top", value=210, source_id="S5"))

        with refuses(rf"{re.escape(ONE)}\.top: rows S4, S5 cannot be merged: {DIFFER}$"):
            zone_of(zone)

    def test_the_disagreeing_sources_come_in_source_order(self) -> None:
        zone = make_zone()
        zone["rows"] += [make_row("top", value=n, source_id=f"S{n}") for n in (10, 6)]

        with refuses(rf"{re.escape(ONE)}\.top: rows S4, S6, S10 cannot be merged: {DIFFER}$"):
            zone_of(zone)

    def test_a_zone_needs_a_row(self) -> None:
        with refuses(rf"{ONE}: needs at least one row$"):
            zone_of(damaged_zone(rows=[]))

    @pytest.mark.parametrize("rows", ["rows", None, {}, 5])
    def test_the_rows_of_a_zone_are_a_list(self, rows: object) -> None:
        with refuses(rf"{ONE}: rows must be a list$"):
            zone_of(damaged_zone(rows=rows))


ZONE_DAMAGE = [
    pytest.param(
        {"applies_to": []}, "applies_to must name at least one platform, each once", id="none"
    ),
    pytest.param(
        {"applies_to": ["tiktok", "tiktok"]},
        "applies_to must name at least one platform, each once",
        id="twice",
    ),
    pytest.param({"applies_to": "tiktok"}, "applies_to must be a list", id="text"),
    pytest.param({"applies_to": None}, "applies_to must be a list", id="null"),
    pytest.param(
        {"applies_to": ["Tiktok"]},
        f"applies_to item 'Tiktok' is not one of {ALL_PLATFORMS}",
        id="wrong-case",
    ),
    pytest.param(
        {"applies_to": ["tiktok", "nope"]},
        f"applies_to item 'nope' is not one of {ALL_PLATFORMS}",
        id="unknown",
    ),
    pytest.param(
        {"applies_to": [5]}, f"applies_to item 5 is not one of {ALL_PLATFORMS}", id="number"
    ),
    pytest.param(
        {"extra": 1},
        "keys differ from the schema: missing [], unexpected ['extra']",
        id="extra-key",
    ),
]


class TestZoneShape:
    @pytest.mark.parametrize(("changes", "message"), ZONE_DAMAGE)
    def test_each_damage_names_the_zone(self, changes: dict[str, object], message: str) -> None:
        with refuses(rf"{ONE}: {re.escape(message)}$"):
            zone_of(damaged_zone(**changes))

    @pytest.mark.parametrize("key", ["applies_to", "rows"])
    def test_a_zone_needs_both_keys(self, key: str) -> None:
        zone = make_zone()
        del zone[key]

        with refuses(rf"{ONE}: keys differ from the schema: missing \['{key}'\], unexpected \[\]$"):
            zone_of(zone)

    @pytest.mark.parametrize("zone", [[], None, "zone", 5])
    def test_a_zone_is_an_object(self, zone: object) -> None:
        with refuses(rf"{ONE}: must be an object$"):
            load(with_zones(zone_one=zone))

    @pytest.mark.parametrize("name", ["z", "zone_1", "a1_b2", "9", "meta_reels_ads", "a_b_c_d"])
    def test_zone_ids_are_words_joined_by_underscores(self, name: str) -> None:
        assert load(with_zones(**{name: make_zone()})).zones[name].name == name

    @pytest.mark.parametrize(
        "name",
        [
            "Zone",
            "zone one",
            "zone-one",
            "_zone",
            "zone_",
            "zone__one",
            "",
            "ZONE",
            "zone.one",
            "zone/one",
            "z" + chr(0xE9),
            " zone",
            "zone\n",
        ],
    )
    def test_a_zone_id_that_is_not(self, name: str) -> None:
        with refuses(rf"safe_zones: zone id {quoted(name)} must be lower-case words joined by _$"):
            load(with_zones(**{name: make_zone()}))


class TestZoneSet:
    @pytest.mark.parametrize("zones", [{}, [], None, "zone_one", 5])
    def test_the_file_needs_a_set_of_zones(self, zones: object) -> None:
        with refuses(r"safe_zones: must be an object with at least one zone$"):
            load(make_doc(safe_zones=zones))

    @pytest.mark.parametrize("order", [("a_zone", "b_zone"), ("b_zone", "a_zone")])
    def test_a_platform_in_two_zones_is_named_with_both(self, order: tuple[str, str]) -> None:
        zones = {
            "a_zone": make_zone(("instagram_reels", "tiktok")),
            "b_zone": make_zone(("tiktok",)),
        }

        with refuses(r"safe_zones: tiktok is in two zones: a_zone and b_zone$"):
            load(with_zones(**{name: zones[name] for name in order}))

    def test_every_platform_may_have_its_own_zone(self) -> None:
        zones = {f"{name}_zone": make_zone((name,)) for name in PLATFORMS}

        specs = load(with_zones(**zones))

        assert [zone_name(specs, name) for name in PLATFORMS] == [f"{n}_zone" for n in PLATFORMS]

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            pytest.param({"top": 1000, "bottom": 100}, {"top": 100, "bottom": 1000}, id="height"),
            pytest.param({"left": 600, "right": 100}, {"left": 100, "right": 600}, id="width"),
            pytest.param({"left": 600}, {"right_below_y840": 500}, id="lower-right"),
        ],
    )
    def test_zones_that_leave_no_picture_once_combined(
        self, first: dict[str, int], second: dict[str, int]
    ) -> None:
        doc = with_zones(
            a_zone=make_zone(("instagram_reels",), **first), b_zone=make_zone(("tiktok",), **second)
        )

        with refuses(r"safe_zones: the margins of all zones leave no picture inside 1080x1920$"):
            load(doc)

    def test_zones_that_just_leave_a_picture_once_combined(self) -> None:
        doc = with_zones(
            a_zone=make_zone(("instagram_reels",), top=960, bottom=100),
            b_zone=make_zone(("tiktok",), top=100, bottom=959),
        )

        assert load(doc).universal_safe_zone().top == 960

    def test_the_disclaimer_margin_is_not_combined(self) -> None:
        doc = with_zones(
            a_zone=make_zone(("instagram_reels",), top=960, bottom_with_disclaimer=900),
            b_zone=make_zone(("tiktok",), bottom=959),
        )

        assert load(doc).universal_safe_zone().bottom == 959


def zone_name(specs: PlatformSpecs, platform: str) -> str | None:
    zone = specs.safe_zone_for(platform)
    return None if zone is None else zone.name


def two_zones() -> PlatformSpecs:
    zones = {"b_zone": make_zone(("tiktok", "x")), "a_zone": make_zone(("instagram_reels",))}
    return load(with_zones(**zones))


class TestZoneLookups:
    @pytest.mark.parametrize(
        ("platform", "zone"),
        [("instagram_reels", "a_zone"), ("tiktok", "b_zone"), ("x", "b_zone"), ("linkedin", None)],
    )
    def test_the_zone_that_covers_a_platform(self, platform: str, zone: str | None) -> None:
        assert zone_name(two_zones(), platform) == zone

    def test_a_platform_without_a_zone_gets_none_not_the_universal_one(self) -> None:
        assert two_zones().safe_zone_for("youtube_shorts") is None

    def test_an_unknown_platform_has_no_zone(self) -> None:
        with refuses(rf"unknown platform 'nope'; known: {KNOWN}$"):
            two_zones().safe_zone_for("nope")

    @pytest.mark.parametrize("platform", [5, None, ["x"]])
    def test_the_platform_must_be_a_string(self, platform: object) -> None:
        shown = quoted(platform)

        with pytest.raises(ValueError, match=rf"^a platform name must be a str, got {shown}$"):
            two_zones().safe_zone_for(platform)  # type: ignore[arg-type]


def two_zone_doc(**second: object) -> dict[str, Any]:
    margins = {"top": 250, "bottom": 700, "left": 120, "right": 60, **second}
    return with_zones(
        a_zone=make_zone(("instagram_reels",), top=300, bottom=500, left=50, right=90),
        b_zone=make_zone(("tiktok",), **margins),
    )


class TestUniversalZone:
    def test_it_is_the_widest_margin_of_each_side(self) -> None:
        zone = load(two_zone_doc()).universal_safe_zone()

        assert (zone.top, zone.bottom, zone.left, zone.right) == (300, 700, 120, 90)

    def test_it_is_a_derived_zone_and_has_no_rows_or_platforms(self) -> None:
        zone = load(two_zone_doc()).universal_safe_zone()

        assert (zone.name, zone.applies_to, zone.rows) == ("universal", (), ())

    def test_a_single_zone_is_its_own_universal_zone(self) -> None:
        zone = load(make_doc()).universal_safe_zone()

        assert (zone.top, zone.bottom, zone.left, zone.right) == (200, 600, 60, 80)

    def test_the_lower_right_margin_counts_for_the_right_side(self) -> None:
        assert load(two_zone_doc(right_below_y840=400)).universal_safe_zone().right == 400

    def test_a_lower_right_margin_below_another_right_margin_changes_nothing(self) -> None:
        zone = load(two_zone_doc(right_below_y840=80)).universal_safe_zone()

        assert zone.right == 90

    def test_the_disclaimer_margin_is_left_out(self) -> None:
        zone = load(two_zone_doc(bottom_with_disclaimer=1000)).universal_safe_zone()

        assert zone.bottom == 700

    def test_the_partial_margins_of_the_universal_zone_are_empty(self) -> None:
        doc = two_zone_doc(right_below_y840=400, bottom_with_disclaimer=1000)

        zone = load(doc).universal_safe_zone()

        assert (zone.bottom_with_disclaimer, zone.right_below_y840) == (None, None)

    @pytest.mark.parametrize(
        ("first", "second", "weakest"),
        [("h", "h", "h"), ("h", "m", "m"), ("m", "h", "m"), ("l", "m", "l"), ("m", "l", "l")],
    )
    def test_it_is_as_sure_as_the_weakest_zone(self, first: str, second: str, weakest: str) -> None:
        doc = with_zones(
            a_zone=with_confidences(make_zone(("instagram_reels",)), first),
            b_zone=with_confidences(make_zone(("tiktok",)), second),
        )

        assert load(doc).universal_safe_zone().confidence == weakest

    def test_asking_twice_gives_the_same_zone(self) -> None:
        specs = load(two_zone_doc())

        assert specs.universal_safe_zone() == specs.universal_safe_zone()

    def test_it_is_not_added_to_the_zones_of_the_file(self) -> None:
        specs = load(two_zone_doc())
        specs.universal_safe_zone()

        assert list(specs.zones) == ["a_zone", "b_zone"]


def changed_gate(
    gate: list[dict[str, Any]], gate_id: str, **changes: object
) -> list[dict[str, Any]]:
    return [{**rule, **changes} if rule["id"] == gate_id else rule for rule in gate]


def gate_with(gate_id: str, **changes: object) -> list[dict[str, Any]]:
    return changed_gate(make_gate(), gate_id, **changes)


def gate_rule(gate_id: str) -> GateRule:
    return next(rule for rule in load(make_doc()).qa_gate() if rule.id == gate_id)


class TestQaGate:
    def test_the_gate_has_eight_rules_in_a_fixed_order(self) -> None:
        gate = load(make_doc()).qa_gate()

        assert [rule.id for rule in gate] == [
            "container",
            "video",
            "gop",
            "color",
            "audio",
            "decode",
            "loudness",
            "size",
        ]
        assert tuple(rule.id for rule in gate) == GATE_IDS

    def test_a_rule_keeps_its_text_and_its_fields(self) -> None:
        assert gate_rule("video") == GateRule(
            "video", "The video rule.", ("video_codecs", "fps_range", "size")
        )

    def test_a_rule_may_name_no_fields(self) -> None:
        assert gate_rule("decode").fields == ()

    def test_the_order_of_the_file_does_not_matter(self) -> None:
        gate = load(make_doc(qa_gate=list(reversed(make_gate())))).qa_gate()

        assert [rule.id for rule in gate] == list(GATE_IDS)

    def test_the_fields_of_a_rule_keep_the_order_of_the_file(self) -> None:
        gate = load(make_doc(qa_gate=gate_with("video", fields=["size", "video_codecs"]))).qa_gate()

        assert gate[1].fields == ("size", "video_codecs")

    def test_the_gate_is_a_tuple_so_nobody_edits_it(self) -> None:
        assert isinstance(load(make_doc()).qa_gate(), tuple)

    @pytest.mark.parametrize("gate", [{}, "gate", None, 5])
    def test_the_gate_is_a_list(self, gate: object) -> None:
        with refuses(r"qa_gate: qa_gate must be a list$"):
            load(make_doc(qa_gate=gate))

    @pytest.mark.parametrize("entry", [[], "video", None, 5])
    def test_a_rule_is_an_object(self, entry: object) -> None:
        with refuses(r"qa_gate\[0\]: must be an object$"):
            load(make_doc(qa_gate=[entry, *make_gate()[1:]]))

    @pytest.mark.parametrize("key", ["id", "rule", "fields"])
    def test_a_rule_needs_all_three_keys(self, key: str) -> None:
        gate = make_gate()
        del gate[0][key]

        with refuses(
            rf"qa_gate\[0\]: keys differ from the schema: missing \['{key}'\], unexpected \[\]$"
        ):
            load(make_doc(qa_gate=gate))

    def test_a_rule_with_a_key_too_many(self) -> None:
        with refuses(
            r"qa_gate\[0\]: keys differ from the schema: missing \[\], unexpected \['why'\]$"
        ):
            load(make_doc(qa_gate=gate_with("container", why="because")))

    @pytest.mark.parametrize("gate_id", ["bogus", "Video", "", 5, None])
    def test_an_unknown_rule_id(self, gate_id: object) -> None:
        with refuses(rf"qa_gate\[0\]: id {quoted(gate_id)} is not one of {', '.join(GATE_IDS)}$"):
            load(make_doc(qa_gate=gate_with("container", id=gate_id)))

    def test_a_rule_twice(self) -> None:
        with refuses(r"qa_gate\.container: the rule appears twice$"):
            load(make_doc(qa_gate=[*make_gate(), make_gate()[0]]))

    @pytest.mark.parametrize(
        "missing", [("size",), ("decode", "size"), ("container", "gop", "color", "audio")]
    )
    def test_every_missing_rule_is_named_in_the_canonical_order(
        self, missing: tuple[str, ...]
    ) -> None:
        gate = [rule for rule in make_gate() if rule["id"] not in missing]

        with refuses(rf"qa_gate: missing rules: {', '.join(missing)}$"):
            load(make_doc(qa_gate=list(reversed(gate))))

    def test_no_rules_at_all(self) -> None:
        with refuses(rf"qa_gate: missing rules: {', '.join(GATE_IDS)}$"):
            load(make_doc(qa_gate=[]))

    @pytest.mark.parametrize("fields", ["video_codecs", None, {}, 5])
    def test_the_fields_are_a_list(self, fields: object) -> None:
        with refuses(r"qa_gate\.video: fields must be a list$"):
            load(make_doc(qa_gate=gate_with("video", fields=fields)))

    @pytest.mark.parametrize(
        ("item", "message"),
        [
            (5, "fields item must be a string, got 5"),
            (None, "fields item must be a string, got None"),
            ("", "fields item is empty"),
            (" size", "fields item must be one trimmed line of printable characters"),
            ("a" * 81, "fields item is 81 characters, the limit is 80"),
        ],
    )
    def test_a_field_name_is_a_text(self, item: object, message: str) -> None:
        with refuses(rf"qa_gate\.video: {message}$"):
            load(make_doc(qa_gate=gate_with("video", fields=["size", item])))

    @pytest.mark.parametrize(
        ("fields", "named"),
        [
            (["bogus"], "bogus"),
            (["size", "bogus", "other"], "bogus, other"),
            (["top"], "top"),
            (["Size"], "Size"),
        ],
    )
    def test_only_catalog_fields_can_be_gated(self, fields: list[str], named: str) -> None:
        with refuses(rf"qa_gate\.video: fields {named} are not in the catalog$"):
            load(make_doc(qa_gate=gate_with("video", fields=fields)))

    def test_a_field_named_twice(self) -> None:
        with refuses(r"qa_gate\.video: fields names a field twice$"):
            load(make_doc(qa_gate=gate_with("video", fields=["size", "fps_range", "size"])))

    @pytest.mark.parametrize(
        ("rule", "message"),
        [
            (5, "rule must be a string, got 5"),
            (None, "rule must be a string, got None"),
            ("", "rule is empty"),
            ("   ", "rule is empty"),
            (" rule", "rule must be one trimmed line of printable characters"),
            ("two\nlines", "rule must be one trimmed line of printable characters"),
            ("a" * 241, "rule is 241 characters, the limit is 240"),
            ("caf" + chr(0xE9), "rule must be ASCII"),
            ("use `ffprobe`", "rule must not contain a backtick"),
        ],
    )
    def test_a_rule_is_one_short_line(self, rule: object, message: str) -> None:
        with refuses(rf"qa_gate\.video: {message}$"):
            load(make_doc(qa_gate=gate_with("video", rule=rule)))

    def test_a_rule_of_240_characters_is_fine(self) -> None:
        gate = load(make_doc(qa_gate=gate_with("video", rule="a" * 240))).qa_gate()

        assert len(gate[1].rule) == 240

    def test_the_first_broken_rule_of_the_file_is_the_one_named(self) -> None:
        gate = changed_gate(gate_with("size", rule=""), "gop", rule="a" * 241)

        with refuses(r"qa_gate\.gop: rule is 241 characters, the limit is 240$"):
            load(make_doc(qa_gate=gate))
