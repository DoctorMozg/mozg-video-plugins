"""The 3D price rules on the shipped price rows: each figure of the vendor pages, each option."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import ClassVar

import pytest
from fal_hook_docs import input_of, tool_call
from fal_ledger_docs import PutRows, budget_row, denied_rules
from falkit.estimate import Estimator
from falkit.estimate_core import Quote
from falkit.estimate_mesh import (
    HunyuanRule,
    MeshyRiggingRule,
    MeshyRule,
    TrellisRule,
    TripoRule,
    UnitRule,
)
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger
from falkit.models import Models
from falkit.tools import ToolTable

SHIPPED = Models.load().models
DAY = date(2026, 11, 10)
VIEWS = [
    "back_image_url",
    "left_image_url",
    "right_image_url",
    "top_image_url",
    "bottom_image_url",
    "left_front_image_url",
    "right_front_image_url",
]


def price(
    rule: HunyuanRule | MeshyRule | MeshyRiggingRule | TripoRule | TrellisRule, **payload: object
) -> Quote:
    return rule.quote(payload)


@pytest.fixture(scope="module")
def hunyuan() -> HunyuanRule:
    return HunyuanRule(SHIPPED["hunyuan-3d-v3.1-pro"])


@pytest.fixture(scope="module")
def meshy_t2() -> MeshyRule:
    return MeshyRule(SHIPPED["meshy-t2"])


@pytest.fixture(scope="module")
def meshy_multi() -> MeshyRule:
    return MeshyRule(SHIPPED["meshy-v7.1-multi"])


@pytest.fixture(scope="module")
def rigging() -> MeshyRiggingRule:
    return MeshyRiggingRule(SHIPPED["meshy-rigging"])


@pytest.fixture(scope="module")
def tripo() -> TripoRule:
    return TripoRule(SHIPPED["tripo-p2"])


@pytest.fixture(scope="module")
def trellis() -> TrellisRule:
    return TrellisRule(SHIPPED["trellis-2"])


@pytest.fixture(scope="module")
def rapid() -> HunyuanRule:
    return HunyuanRule(SHIPPED["hunyuan-3d-v3.1-rapid"])


@pytest.fixture(scope="module")
def tripo_h31() -> TripoRule:
    return TripoRule(SHIPPED["tripo-h3.1"])


class TestHunyuan:
    def test_a_plain_request_costs_the_base_price(self, hunyuan: HunyuanRule) -> None:
        quote = price(hunyuan, input_image_url="x")

        assert quote.expected_usd == pytest.approx(0.375)
        assert quote.asks == ()

    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({"enable_pbr": True}, 0.525),
            ({"enable_pbr": False}, 0.375),
            ({"face_count": 100000}, 0.525),
            ({"face_count": 500000}, 0.525),
            ({"back_image_url": "x"}, 0.525),
            ({"enable_pbr": True, "face_count": 100000}, 0.675),
            ({"enable_pbr": True, "back_image_url": "x", "face_count": 100000}, 0.825),
            ({"generate_type": "Geometry", "enable_pbr": True}, 0.525),
        ],
    )
    def test_each_billed_option_adds_its_surcharge(
        self, hunyuan: HunyuanRule, payload: dict[str, object], expected: float
    ) -> None:
        assert hunyuan.quote(payload).expected_usd == pytest.approx(expected)

    @pytest.mark.parametrize("field", VIEWS)
    def test_any_view_beyond_the_front_one_is_multi_view(
        self, hunyuan: HunyuanRule, field: str
    ) -> None:
        assert hunyuan.quote({field: "x"}).expected_usd == pytest.approx(0.525)

    def test_several_views_add_the_multi_view_surcharge_once(self, hunyuan: HunyuanRule) -> None:
        views = dict.fromkeys(VIEWS, "x")

        assert hunyuan.quote(views).expected_usd == pytest.approx(0.525)

    def test_the_single_view_pbr_custom_face_input_is_priced_at_the_derived_figure(
        self, hunyuan: HunyuanRule
    ) -> None:
        quote = price(hunyuan, input_image_url="x", enable_pbr=True, face_count=200000)

        assert quote.expected_usd == pytest.approx(0.675)
        assert quote.lines[-1] == "custom face count: + $0.15"


class TestMeshy:
    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({}, 0.60),
            ({"should_texture": True}, 0.60),
            ({"should_texture": False}, 0.20),
            ({"enable_pbr": True, "texture_model": "meshy-7"}, 0.60),
            ({"enable_rigging": True}, 0.80),
            ({"enable_rigging": True, "enable_animation": True}, 0.92),
            ({"should_texture": False, "enable_rigging": True}, 0.40),
            ({"enable_animation": True}, 0.72),
        ],
    )
    def test_text_to_3d_pages_prices(
        self, meshy_t2: MeshyRule, payload: dict[str, object], expected: float
    ) -> None:
        assert meshy_t2.quote(payload).expected_usd == pytest.approx(expected)

    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({}, 1.20),
            ({"should_texture": False}, 0.80),
            ({"enable_rigging": True}, 1.40),
            ({"enable_rigging": True, "enable_animation": True}, 1.52),
            ({"topology": "quad", "geometry_resolution": "standard"}, 1.20),
        ],
    )
    def test_multi_image_prices(
        self, meshy_multi: MeshyRule, payload: dict[str, object], expected: float
    ) -> None:
        quote = meshy_multi.quote(payload)

        assert quote.expected_usd == pytest.approx(expected)
        assert quote.asks == ()

    def test_a_2k_geometry_has_no_stated_price_and_asks(self, meshy_multi: MeshyRule) -> None:
        quote = price(meshy_multi, geometry_resolution="2k")

        assert quote.expected_usd == pytest.approx(1.20)
        assert len(quote.asks) == 1
        assert "geometry_resolution '2k'" in quote.asks[0]

    def test_an_endpoint_without_unpriced_values_never_asks(self, meshy_t2: MeshyRule) -> None:
        assert price(meshy_t2, geometry_resolution="2k").asks == ()


class TestRigging:
    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({"model_url": "x"}, 0.20),
            ({"enable_animation": False}, 0.20),
            ({"enable_animation": True, "animation_action_id": 5}, 0.32),
        ],
    )
    def test_a_request_costs_its_base_and_the_animation(
        self, rigging: MeshyRiggingRule, payload: dict[str, object], expected: float
    ) -> None:
        quote = rigging.quote(payload)

        assert quote.expected_usd == pytest.approx(expected)
        assert quote.asks == ()


class TestTripo:
    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({}, 1.10),
            ({"texture_quality": "fast"}, 1.10),
            ({"texture_quality": "standard"}, 1.10),
            ({"texture_quality": "detailed"}, 1.20),
            ({"texture_quality": "extreme"}, 1.30),
            ({"texture": False, "pbr": False}, 1.00),
            ({"texture": False, "pbr": False, "texture_quality": "extreme"}, 1.00),
            ({"texture": False}, 1.10),
            ({"pbr": False}, 1.10),
            ({"texture": False, "texture_quality": "detailed"}, 1.20),
            ({"quad": True}, 1.10),
            ({"quad": True, "face_limit": 20000, "texture_quality": "detailed"}, 1.20),
        ],
    )
    def test_the_price_follows_texture_and_its_quality(
        self, tripo: TripoRule, payload: dict[str, object], expected: float
    ) -> None:
        quote = tripo.quote(payload)

        assert quote.expected_usd == pytest.approx(expected)
        assert quote.asks == ()

    def test_a_quality_the_page_does_not_list_is_counted_at_the_highest(
        self, tripo: TripoRule
    ) -> None:
        quote = price(tripo, texture_quality="ultra")

        assert quote.expected_usd == pytest.approx(1.30)
        assert "not in the price table" in quote.lines[-1]


class TestTrellis:
    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({}, 0.30),
            ({"resolution": 512}, 0.25),
            ({"resolution": 1024}, 0.30),
            ({"resolution": 1536, "texture_size": 4096, "decimation_target": 2_000_000}, 0.35),
        ],
    )
    def test_the_price_follows_the_resolution_alone(
        self, trellis: TrellisRule, payload: dict[str, object], expected: float
    ) -> None:
        quote = trellis.quote(payload)

        assert quote.expected_usd == pytest.approx(expected)
        assert quote.asks == ()

    def test_a_resolution_the_page_does_not_list_is_counted_at_the_highest(
        self, trellis: TrellisRule
    ) -> None:
        quote = price(trellis, resolution=2048)

        assert quote.expected_usd == pytest.approx(0.35)
        assert "not in the price table" in quote.lines[-1]


class TestSetPieceModels:
    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({}, 0.225),
            ({"enable_pbr": True}, 0.375),
            ({"enable_geometry": True}, 0.225),
            # Rapid takes no views or face count; one sent anyway is not billed by the page.
            ({"back_image_url": "https://x/b.png", "face_count": 50000}, 0.225),
        ],
    )
    def test_hunyuan_rapid_bills_the_base_and_pbr_alone(
        self, rapid: HunyuanRule, payload: dict[str, object], expected: float
    ) -> None:
        assert rapid.quote(payload).expected_usd == pytest.approx(expected)

    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({}, 0.30),
            ({"texture_quality": "detailed"}, 0.40),
            ({"texture": False, "pbr": False}, 0.20),
            ({"geometry_quality": "detailed"}, 0.50),
            ({"quad": True}, 0.35),
            ({"texture_quality": "detailed", "geometry_quality": "detailed", "quad": True}, 0.65),
            ({"texture": False, "pbr": False, "geometry_quality": "detailed", "quad": True}, 0.45),
            ({"face_limit": 20000, "geometry_quality": "standard"}, 0.30),
        ],
    )
    def test_tripo_h31_adds_detailed_geometry_and_quads(
        self, tripo_h31: TripoRule, payload: dict[str, object], expected: float
    ) -> None:
        quote = tripo_h31.quote(payload)

        assert quote.expected_usd == pytest.approx(expected)
        assert quote.asks == ()

    def test_tripo_p2_still_bills_quads_and_geometry_at_nothing(self, tripo: TripoRule) -> None:
        quote = price(tripo, quad=True, geometry_quality="detailed")

        assert quote.expected_usd == pytest.approx(1.10)

    @pytest.mark.parametrize(
        ("payload", "expected"),
        [({}, 0.60), ({"should_texture": False}, 0.20), ({"enable_rigging": True}, 0.80)],
    )
    def test_meshy_t25_keeps_the_t2_prices(
        self, payload: dict[str, object], expected: float
    ) -> None:
        quote = MeshyRule(SHIPPED["meshy-t2.5"]).quote(payload)

        assert quote.expected_usd == pytest.approx(expected)

    def test_a_hunyuan_row_with_views_but_no_view_fields_is_refused(self) -> None:
        model = SHIPPED["hunyuan-3d-v3.1-pro"]
        broken = replace(
            model, facts={k: v for k, v in model.facts.items() if k != "multiview_fields"}
        )

        with pytest.raises(ValueError, match="together"):
            HunyuanRule(broken)


class TestUnits:
    def test_moge_is_counted_at_its_largest_input(self) -> None:
        quote = UnitRule(SHIPPED["moge-3"]).quote({"image_url": "https://x/a.png", "fov_x": 50})

        # The page's own figure for the largest input, 2048x2048.
        assert quote.expected_usd == pytest.approx(0.075)
        assert quote.asks == ()
        assert "input megapixel" in quote.lines[-1]

    def test_sam_3d_bills_one_unit_and_asks_what_a_unit_is(self) -> None:
        quote = UnitRule(SHIPPED["sam-3-3d-objects"]).quote({"prompt": "lamp"})

        assert quote.expected_usd == pytest.approx(0.02)
        assert len(quote.asks) == 1
        assert "does not say what one is" in quote.asks[0]

    def test_a_maximum_below_one_unit_is_refused(self) -> None:
        model = SHIPPED["moge-3"]
        most = replace(model.facts["max_units"], value=0)

        with pytest.raises(ValueError, match="at least 1"):
            UnitRule(replace(model, facts={**model.facts, "max_units": most}))


class TestSubmitIsNotDenied:
    ENDPOINTS: ClassVar[list[str]] = [
        "fal-ai/hunyuan-3d/v3.1/pro/image-to-3d",
        "fal-ai/hunyuan-3d/v3.1/rapid/image-to-3d",
        "meshy/t2/image-to-3d",
        "meshy/t2.5/image-to-3d",
        "tripo3d/h3.1/image-to-3d",
        "meshy/v7.1/multi-image-to-3d",
        "tripo3d/p2/image-to-3d",
        "fal-ai/trellis-2",
        "fal-ai/moge-3",
        "fal-ai/meshy/rigging",
        "bytedance/seedream/v5/pro/edit",
        "bytedance/seedream/v5/pro/text-to-image",
    ]

    @pytest.fixture
    def shipped_guard(self, ledger: Ledger) -> PreGuard:
        return PreGuard(ToolTable.load(), Estimator(Models.load(), today=lambda: DAY), ledger)

    @pytest.mark.parametrize("endpoint", ENDPOINTS)
    def test_a_submit_is_priced_and_allowed(
        self, shipped_guard: PreGuard, ledger: Ledger, put_rows: PutRows, endpoint: str
    ) -> None:
        put_rows(budget_row())
        call = tool_call("submit_job", {"endpoint_id": endpoint, "input": {"prompt": "x"}})

        verdict = shipped_guard.judge(call)

        assert verdict.decision == "allow"
        assert "unknown_endpoint" not in denied_rules(ledger.path)
        assert input_of(call)

    @pytest.mark.parametrize("endpoint", ENDPOINTS)
    def test_run_model_waits_too_little_for_a_slow_endpoint(
        self, shipped_guard: PreGuard, put_rows: PutRows, endpoint: str
    ) -> None:
        put_rows(budget_row())
        call = tool_call("run_model", {"endpoint_id": endpoint, "input": {"prompt": "x"}})

        assert shipped_guard.judge(call).rule == "async_only"
