"""The price rules read against the pinned schemas: the fields they read, the values they price."""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from typing import ClassVar

import pytest
from fal_rule_gaps import KNOWN_GAPS
from falkit.estimate import RULES
from falkit.estimate_core import KnownLengths, NoLengths
from falkit.estimate_h3_edit import CONTINUATION, EXTENDED
from falkit.models import Model, Models, UnpricedError
from falkit.schemas import PinnedSchemas

# An injected day: the pinned documents are judged as of the day they were pinned, never today.
TODAY = date(2026, 10, 24)
MODELS = Models.load()
SCHEMAS = PinnedSchemas(today=lambda: TODAY)


class Probe(Mapping[str, object]):
    """A request stand-in that notes each key a rule reads, as a path such as inputs[].text."""

    def __init__(self, data: Mapping[str, object], reads: set[str], prefix: str = "") -> None:
        self._data = data
        self._reads = reads
        self._prefix = prefix

    def __getitem__(self, key: str) -> object:
        path = f"{self._prefix}{key}"
        self._reads.add(path)
        return self._wrap(self._data[key], path)

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def _wrap(self, value: object, path: str) -> object:
        if isinstance(value, Mapping):
            return Probe(value, self._reads, f"{path}.")
        if isinstance(value, list):
            return [self._wrap(item, f"{path}[]") for item in value]
        return value


PROBE_VIDEO = "https://v3.fal.media/a.mp4"
PROBE_AUDIO = "https://v3.fal.media/a.wav"
# Measured lengths, so a rule that refuses an unknown length reads on to its next field.
PROBE_LENGTHS = KnownLengths({PROBE_VIDEO: 5.0, PROBE_AUDIO: 5.0})

# Requests that take a rule through every branch that reads a field, for each way of pricing.
PROBES: Mapping[str, tuple[Mapping[str, object], ...]] = {
    "seedance": ({},),
    "h3": ({},),
    "recast": ({"video_url": PROBE_VIDEO},),
    "image_tiers": ({},),
    "image_table": ({}, {"image_size": {"width": 8, "height": 8}}),
    "per_1000_chars": (
        {"text": "x"},
        {"inputs": [{"text": "x"}]},
        {"text": "x", "prompt": "y"},
        {"preview_text": "x"},
    ),
    "per_minute": (
        {},
        {"composition_plan": {"sections": [{"duration_ms": 3000}]}},
        {"composition_plan": {"chunks": [{"duration_ms": 3000}]}},
    ),
    "per_request": ({},),
    "per_reference_minute": ({"audio_url": PROBE_AUDIO},),
    "lipsync": ({"video_url": PROBE_VIDEO, "audio_url": PROBE_AUDIO},),
    "h3_insert": ({}, {"reference_image_urls": ["x"]}, {"reference_video_urls": ["x"]}),
    "h3_extend": ({"video_url": PROBE_VIDEO}, {"output": CONTINUATION}),
    "image_area": ({}, {"image_size": {"width": 8, "height": 8}, "image_urls": ["x", "y"]}),
    "hunyuan_3d": ({"enable_pbr": True, "face_count": 40000},),
    "meshy_mesh": (
        {"should_texture": True, "enable_rigging": True, "enable_animation": True},
        {"geometry_resolution": "2k"},
    ),
    "meshy_rigging": ({"enable_animation": True},),
    "tripo_mesh": (
        {"texture": True, "texture_quality": "fast"},
        {"texture": False, "pbr": False},
        {"geometry_quality": "detailed", "quad": True},
    ),
    "trellis_mesh": ({"resolution": 512}, {}),
    "per_unit": ({},),
    "motion_control": ({"video_url": PROBE_VIDEO, "character_orientation": "video"},),
    "per_input_second": ({"video_url": PROBE_VIDEO, "audio_url": PROBE_AUDIO},),
    "per_output_second": ({"duration": 3, "duration_seconds": 3, "num_samples": 1}, {}),
    "audio_blocks": ({"audio_url": PROBE_AUDIO, "reranking_candidates": 2},),
    "video_upscaler": (
        {"video_url": PROBE_VIDEO, "target_resolution": "2k", "target_fps": 60},
        {"video_url": PROBE_VIDEO, "scale_ratio": 2, "enhancement_tier": "pro"},
    ),
}


def reads_of(model: Model) -> frozenset[str]:
    """Every field path the rule of a model asks a request for, over the probes of its pricing."""
    rule = RULES[model.pricing](model, PROBE_LENGTHS)
    reads: set[str] = set()
    for payload in PROBES[model.pricing]:
        # A probe a rule refuses to price still counts for what it read before it refused.
        with contextlib.suppress(UnpricedError):
            rule.quote(Probe(payload, reads))
    return frozenset(reads)


def parent_of(path: str) -> str | None:
    head, dot, _ = path.rpartition(".")
    return head if dot else None


def field_cases() -> list[tuple[str, str]]:
    """Each field a rule reads, with each endpoint it prices, where the field's parent exists."""
    cases = []
    for endpoint in MODELS.endpoints():
        schema = SCHEMAS.input_schema(endpoint)
        for path in sorted(reads_of(MODELS.model_for(endpoint))):
            parent = parent_of(path)
            # Under a missing parent only the parent is a finding; its children would repeat it.
            if parent is None or schema.has_field(parent):
                cases.append((endpoint, path))
    return cases


FIELD_CASES = field_cases()


def field_case(endpoint: str, path: str) -> object:
    reason = KNOWN_GAPS.get((endpoint, path))
    marks = [pytest.mark.xfail(strict=True, reason=reason)] if reason else []
    return pytest.param(endpoint, path, id=f"{endpoint}::{path}", marks=marks)


class TestFieldsTheRulesRead:
    @pytest.mark.parametrize(("endpoint", "path"), [field_case(*case) for case in FIELD_CASES])
    def test_the_endpoint_takes_the_field_its_rule_reads(self, endpoint: str, path: str) -> None:
        schema = SCHEMAS.input_schema(endpoint)
        model = MODELS.model_for(endpoint)

        assert schema.has_field(path), (
            f"the {model.pricing} rule of {model.id} reads {path!r}, "
            f"but the input of {endpoint} has only {', '.join(schema.properties)}"
        )

    def test_every_known_gap_names_a_field_that_is_read(self) -> None:
        assert set(KNOWN_GAPS) <= set(FIELD_CASES)

    @pytest.mark.parametrize(("endpoint", "path"), sorted(KNOWN_GAPS), ids=lambda key: str(key))
    def test_the_reason_of_a_gap_names_the_rule_that_reads_the_field_and_the_field(
        self, endpoint: str, path: str
    ) -> None:
        model = MODELS.model_for(endpoint)
        rule = type(RULES[model.pricing](model, NoLengths())).__name__

        assert rule in KNOWN_GAPS[(endpoint, path)]
        assert path in KNOWN_GAPS[(endpoint, path)]

    @pytest.mark.parametrize(
        ("pricing", "fields"),
        [
            ("seedance", {"resolution", "duration", "draft", "bitrate_mode", "video_urls"}),
            (
                "h3",
                {
                    "resolution",
                    "duration",
                    "reference_image_urls",
                    "image_url",
                    "target_audio_url",
                    "reference_video_urls",
                },
            ),
            ("recast", {"resolution", "video_url"}),
            ("image_tiers", {"resolution", "thinking_level", "enable_web_search", "num_images"}),
            ("image_table", {"image_size", "image_size.width", "quality", "num_images"}),
            ("per_1000_chars", {"text", "inputs", "inputs[].text"}),
            ("per_minute", {"music_length_ms", "composition_plan.sections[].duration_ms"}),
            ("per_request", {"seconds_total"}),
            ("lipsync", {"video_url", "audio_url"}),
            (
                "h3_insert",
                {"resolution", "duration", "reference_image_urls", "reference_video_urls"},
            ),
            (
                "h3_extend",
                {"resolution", "duration", "output", "video_url", "reference_audio_urls"},
            ),
            ("image_area", {"image_size", "image_size.width", "num_images"}),
            ("hunyuan_3d", {"enable_pbr", "face_count", "back_image_url", "left_front_image_url"}),
            ("meshy_mesh", {"should_texture", "enable_rigging", "enable_animation"}),
            ("meshy_rigging", {"enable_animation"}),
            ("tripo_mesh", {"texture", "pbr", "texture_quality"}),
            ("trellis_mesh", {"resolution"}),
            ("motion_control", {"video_url", "character_orientation"}),
            ("per_input_second", {"video_url"}),
            ("per_output_second", {"duration_seconds"}),
            ("audio_blocks", {"audio_url", "reranking_candidates"}),
            (
                "video_upscaler",
                {"video_url", "target_resolution", "target_fps", "scale_ratio", "enhancement_tier"},
            ),
        ],
    )
    def test_the_probes_see_the_fields_that_set_the_price(
        self, pricing: str, fields: set[str]
    ) -> None:
        model = next(model for model in MODELS.models.values() if model.pricing == pricing)

        assert fields <= reads_of(model)


class TestCountedFields:
    COUNTING: ClassVar[list[Model]] = [
        model for model in MODELS.models.values() if model.optional_fact("counted_fields")
    ]

    def test_the_shipped_data_names_the_fields_of_the_two_voice_design_models(self) -> None:
        counted = {model.id: model.fact("counted_fields").text() for model in self.COUNTING}

        assert counted == {
            "qwen-3-tts-voice-design": "text,prompt",
            "minimax-voice-design": "preview_text",
        }

    @pytest.mark.parametrize("model", COUNTING, ids=lambda model: model.id)
    def test_the_probes_see_each_field_a_rule_counts(self, model: Model) -> None:
        names = model.fact("counted_fields").text().split(",")

        assert set(names) <= reads_of(model)

    def test_the_preview_text_limit_is_the_one_the_schema_takes(self) -> None:
        model = MODELS.models["minimax-voice-design"]
        [endpoint] = model.endpoints

        stated = SCHEMAS.input_schema(endpoint).limits("preview_text", "maxLength")

        assert stated == (model.fact("max_chars").number(),)


class TestProbe:
    def test_a_key_is_noted_whether_it_is_there_or_not(self) -> None:
        reads: set[str] = set()
        probe = Probe({"a": 1}, reads)

        assert (probe.get("a"), probe.get("b", "none")) == (1, "none")
        assert reads == {"a", "b"}

    def test_nested_objects_and_list_items_are_noted_by_path(self) -> None:
        reads: set[str] = set()
        probe = Probe({"plan": {"parts": [{"ms": 1}, {"ms": 2}]}}, reads)

        parts = probe["plan"]["parts"]  # type: ignore[index]
        parts[1].get("ms")

        assert reads == {"plan", "plan.parts", "plan.parts[].ms"}

    def test_it_looks_like_the_request_it_stands_for(self) -> None:
        probe = Probe({"a": 1, "b": 2}, set())

        assert (len(probe), list(probe), dict(probe)) == (2, ["a", "b"], {"a": 1, "b": 2})

    @pytest.mark.parametrize(
        ("path", "parent"),
        [("a", None), ("a.b", "a"), ("inputs[].text", "inputs[]"), ("a.b[].c", "a.b[]")],
    )
    def test_the_parent_of_a_path_is_all_but_its_last_step(
        self, path: str, parent: str | None
    ) -> None:
        assert parent_of(path) == parent


@dataclass(frozen=True)
class Claim:
    """Values a rule prices or assumes for a field of one endpoint, and where they come from."""

    endpoint: str
    field: str
    values: tuple[object, ...]
    source: str


def seedance_claims(model: Model, endpoint: str) -> list[Claim]:
    longest = str(int(model.fact("auto_duration_seconds").number()))
    default = model.fact("default_resolution").text()
    draft = model.fact("draft_resolution").text()
    rates = tuple(model.facts_under("usd_per_second."))
    return [
        Claim(endpoint, "resolution", rates, "the usd_per_second rows"),
        Claim(endpoint, "resolution", (default,), "default_resolution"),
        Claim(endpoint, "resolution", (draft,), "draft_resolution"),
        Claim(endpoint, "duration", ("auto", longest), "the word auto and auto_duration_seconds"),
        Claim(endpoint, "bitrate_mode", ("standard",), "the mode counted as the standard one"),
    ]


def h3_claims(model: Model, endpoint: str) -> list[Claim]:
    rates = tuple(model.facts_under("usd_per_second."))
    default = model.fact("default_resolution").text()
    return [
        Claim(endpoint, "resolution", rates, "the usd_per_second rows"),
        Claim(endpoint, "resolution", (default,), "default_resolution"),
    ]


def recast_claims(model: Model, endpoint: str) -> list[Claim]:
    return h3_claims(model, endpoint)


def extend_claims(model: Model, endpoint: str) -> list[Claim]:
    default = model.fact("default_output").text()
    return [
        *h3_claims(model, endpoint),
        Claim(endpoint, "output", (EXTENDED, CONTINUATION), "the outputs ExtendRule prices"),
        Claim(endpoint, "output", (default,), "default_output"),
    ]


def tier_claims(model: Model, endpoint: str) -> list[Claim]:
    tiers = tuple(model.fact("usd_per_image").numbers())
    default = model.fact("default_resolution").text()
    return [
        Claim(endpoint, "resolution", tiers, "the usd_per_image tiers"),
        Claim(endpoint, "resolution", (default,), "default_resolution"),
        Claim(
            endpoint, "thinking_level", ("high",), "the level that ImageTierRule adds a price for"
        ),
    ]


def table_claims(model: Model, endpoint: str) -> list[Claim]:
    rows = model.fact("usd_per_image").number_tables().values()
    qualities = tuple(dict.fromkeys(quality for row in rows for quality in row))
    presets = tuple(model.fact("image_size_presets").texts())
    return [
        Claim(endpoint, "quality", qualities, "the qualities of the usd_per_image table"),
        Claim(endpoint, "quality", (model.fact("default_quality").text(),), "default_quality"),
        Claim(endpoint, "image_size", presets, "image_size_presets"),
        Claim(
            endpoint, "image_size", (model.fact("default_image_size").text(),), "default_image_size"
        ),
    ]


def tripo_claims(model: Model, endpoint: str) -> list[Claim]:
    qualities = tuple(name for name in model.fact("usd_per_model").numbers() if name != "none")
    default = model.fact("default_texture_quality").text()
    return [
        Claim(endpoint, "texture_quality", qualities, "the usd_per_model rows"),
        Claim(endpoint, "texture_quality", (default,), "default_texture_quality"),
    ]


def trellis_claims(model: Model, endpoint: str) -> list[Claim]:
    resolutions = tuple(int(name) for name in model.fact("usd_by_resolution").numbers())
    default = int(model.fact("default_resolution").text())
    return [
        Claim(endpoint, "resolution", resolutions, "the usd_by_resolution rows"),
        Claim(endpoint, "resolution", (default,), "default_resolution"),
    ]


def meshy_claims(model: Model, endpoint: str) -> list[Claim]:
    fact = model.optional_fact("unpriced_values")
    unpriced = {} if fact is None else fact.texts()
    return [
        Claim(endpoint, field, (value,), "the unpriced_values row")
        for field, value in unpriced.items()
    ]


def motion_claims(model: Model, endpoint: str) -> list[Claim]:
    orientations = tuple(model.facts_under("reference_max_seconds."))
    return [
        Claim(endpoint, "character_orientation", orientations, "the reference_max_seconds rows")
    ]


def upscaler_claims(model: Model, endpoint: str) -> list[Claim]:
    rates = tuple(model.facts_under("usd_per_second."))
    return [
        Claim(endpoint, "target_resolution", rates, "the usd_per_second rows"),
        Claim(endpoint, "target_resolution", (model.fact("default_resolution").text(),), "default"),
        Claim(endpoint, "enhancement_tier", ("pro",), "the tier that pro_factor prices"),
    ]


CLAIMS: Mapping[str, Callable[[Model, str], list[Claim]]] = {
    "motion_control": motion_claims,
    "video_upscaler": upscaler_claims,
    "seedance": seedance_claims,
    "h3": h3_claims,
    "recast": recast_claims,
    "h3_insert": h3_claims,
    "h3_extend": extend_claims,
    "image_tiers": tier_claims,
    "image_table": table_claims,
    "tripo_mesh": tripo_claims,
    "trellis_mesh": trellis_claims,
}


def value_claims() -> list[Claim]:
    claims = []
    for model in MODELS.models.values():
        build = CLAIMS.get(model.pricing)
        if build is not None:
            for endpoint in model.endpoints:
                claims += build(model, endpoint)
    return claims


VALUE_CLAIMS = value_claims()


class TestValuesTheRulesPrice:
    @pytest.mark.parametrize(
        "claim", VALUE_CLAIMS, ids=lambda claim: f"{claim.endpoint}::{claim.field}::{claim.source}"
    )
    def test_the_schema_lists_every_value_the_rules_price_or_assume(self, claim: Claim) -> None:
        allowed = SCHEMAS.input_schema(claim.endpoint).values(claim.field)

        missing = [value for value in claim.values if value not in allowed]
        assert not missing, (
            f"{claim.source} names {missing} for {claim.field} of {claim.endpoint}, "
            f"which the schema does not list; it lists {list(allowed)}"
        )

    def test_only_the_audio_and_lip_sync_ways_of_pricing_name_no_values(self) -> None:
        ways = {model.pricing for model in MODELS.models.values()}

        assert ways - set(CLAIMS) == {
            "per_1000_chars",
            "per_minute",
            "per_request",
            "per_reference_minute",
            "lipsync",
            "image_area",
            "hunyuan_3d",
            "meshy_mesh",
            "meshy_rigging",
            "per_unit",
            "per_input_second",
            "per_output_second",
            "audio_blocks",
        }

    def test_every_endpoint_of_the_other_ways_has_claims(self) -> None:
        wanted = {
            endpoint
            for model in MODELS.models.values()
            if model.pricing in CLAIMS
            for endpoint in model.endpoints
        }

        assert {claim.endpoint for claim in VALUE_CLAIMS} == wanted


@dataclass(frozen=True)
class DefaultClaim:
    endpoint: str
    field: str
    expected: object
    source: str


def seedance_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    return [
        DefaultClaim(
            endpoint, "resolution", model.fact("default_resolution").text(), "default_resolution"
        ),
        DefaultClaim(endpoint, "bitrate_mode", "standard", "the mode counted as the standard one"),
        DefaultClaim(endpoint, "duration", "auto", "a missing duration, counted as auto"),
    ]


def h3_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    return [
        DefaultClaim(
            endpoint, "resolution", model.fact("default_resolution").text(), "default_resolution"
        ),
        DefaultClaim(
            endpoint,
            "duration",
            model.fact("default_duration_seconds").number(),
            "default_duration_seconds",
        ),
    ]


def extend_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    default = model.fact("default_output").text()
    return [
        *h3_defaults(model, endpoint),
        DefaultClaim(endpoint, "output", default, "default_output"),
    ]


def recast_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    default = model.fact("default_resolution").text()
    return [DefaultClaim(endpoint, "resolution", default, "default_resolution")]


def tier_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    default = model.fact("default_resolution").text()
    return [DefaultClaim(endpoint, "resolution", default, "default_resolution")]


def table_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    return [
        DefaultClaim(endpoint, "quality", model.fact("default_quality").text(), "default_quality"),
        DefaultClaim(
            endpoint, "image_size", model.fact("default_image_size").text(), "default_image_size"
        ),
    ]


def area_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    size = model.fact("default_image_size")
    return [DefaultClaim(endpoint, "image_size", size.text(), "default_image_size")]


def hunyuan_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    return [DefaultClaim(endpoint, "enable_pbr", False, "a missing enable_pbr, counted as off")]


def meshy_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    return [
        DefaultClaim(endpoint, "should_texture", True, "a missing should_texture, counted as on"),
        DefaultClaim(endpoint, "enable_rigging", False, "a missing enable_rigging, counted as off"),
        DefaultClaim(
            endpoint, "enable_animation", False, "a missing enable_animation, counted as off"
        ),
    ]


def rigging_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    return [
        DefaultClaim(endpoint, "enable_animation", False, "a missing enable_animation, counted off")
    ]


def tripo_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    quality = model.fact("default_texture_quality")
    return [
        DefaultClaim(endpoint, "texture", True, "a missing texture, counted as on"),
        DefaultClaim(endpoint, "pbr", True, "a missing pbr, counted as on"),
        DefaultClaim(endpoint, "texture_quality", quality.text(), "default_texture_quality"),
    ]


def trellis_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    default = int(model.fact("default_resolution").text())
    return [DefaultClaim(endpoint, "resolution", default, "default_resolution")]


def upscaler_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    return [
        DefaultClaim(
            endpoint, "target_resolution", model.fact("default_resolution").text(), "default"
        ),
        DefaultClaim(endpoint, "target_fps", model.fact("default_fps").number(), "default_fps"),
    ]


def output_second_defaults(model: Model, endpoint: str) -> list[DefaultClaim]:
    claims = []
    seconds = model.optional_fact("default_seconds")
    samples = model.optional_fact("default_samples")
    if seconds is not None:
        name = model.fact("seconds_field").text()
        claims.append(DefaultClaim(endpoint, name, seconds.number(), "default_seconds"))
    if samples is not None:
        name = model.fact("samples_field").text()
        claims.append(DefaultClaim(endpoint, name, samples.number(), "default_samples"))
    return claims


DEFAULTS: Mapping[str, Callable[[Model, str], list[DefaultClaim]]] = {
    "video_upscaler": upscaler_defaults,
    "per_output_second": output_second_defaults,
    "seedance": seedance_defaults,
    "h3": h3_defaults,
    "recast": recast_defaults,
    "h3_insert": h3_defaults,
    "h3_extend": extend_defaults,
    "image_tiers": tier_defaults,
    "image_table": table_defaults,
    "image_area": area_defaults,
    "hunyuan_3d": hunyuan_defaults,
    "meshy_mesh": meshy_defaults,
    "meshy_rigging": rigging_defaults,
    "tripo_mesh": tripo_defaults,
    "trellis_mesh": trellis_defaults,
}


def default_claims() -> list[DefaultClaim]:
    claims = []
    for model in MODELS.models.values():
        build = DEFAULTS.get(model.pricing)
        if build is not None:
            for endpoint in model.endpoints:
                claims += build(model, endpoint)
    return claims


DEFAULT_CLAIMS = default_claims()


class TestDefaultsTheRulesAssume:
    @pytest.mark.parametrize(
        "claim", DEFAULT_CLAIMS, ids=lambda claim: f"{claim.endpoint}::{claim.field}"
    )
    def test_a_field_left_out_is_priced_as_the_endpoint_would_run_it(
        self, claim: DefaultClaim
    ) -> None:
        stated = SCHEMAS.input_schema(claim.endpoint).defaults(claim.field)

        assert stated == (claim.expected,), (
            f"{claim.source} says {claim.expected!r} for {claim.field} of {claim.endpoint}, "
            f"but the default in the schema is {list(stated)}"
        )


def endpoint_cases(pricing: str) -> list[object]:
    return [
        pytest.param(model, endpoint, id=endpoint)
        for model in MODELS.models.values()
        if model.pricing == pricing
        for endpoint in model.endpoints
    ]


def data_max_chars(model: Model) -> tuple[float, ...]:
    """The text limit of the price data in the shape `limits` answers: empty if it states none."""
    fact = model.optional_fact("max_chars")
    return () if fact is None else (fact.number(),)


def listed_seconds(values: tuple[object, ...]) -> list[int]:
    """The clip lengths a duration lists, leaving out words such as auto."""
    return [int(value) for value in values if isinstance(value, str) and value.isdecimal()]


class TestLimitsTheRulesAssume:
    @pytest.mark.parametrize(("model", "endpoint"), endpoint_cases("per_minute"))
    def test_the_longest_piece_is_the_longest_the_schema_takes(
        self, model: Model, endpoint: str
    ) -> None:
        stated = SCHEMAS.input_schema(endpoint).limits("music_length_ms", "maximum")

        assert stated == (model.fact("max_length_ms").number(),)

    @pytest.mark.parametrize(("model", "endpoint"), endpoint_cases("per_request"))
    def test_the_longest_sound_is_the_longest_the_schema_takes(
        self, model: Model, endpoint: str
    ) -> None:
        stated = SCHEMAS.input_schema(endpoint).limits("seconds_total", "maximum")

        assert stated == (model.fact("max_seconds_total").number(),)

    @pytest.mark.parametrize(("model", "endpoint"), endpoint_cases("per_1000_chars"))
    def test_a_text_limit_the_schema_states_is_the_limit_of_the_data(
        self, model: Model, endpoint: str
    ) -> None:
        stated = SCHEMAS.input_schema(endpoint).limits("text", "maxLength")

        assert stated in ((), data_max_chars(model))

    @pytest.mark.parametrize(
        ("model", "endpoint"),
        endpoint_cases("h3") + endpoint_cases("h3_insert") + endpoint_cases("h3_extend"),
    )
    def test_the_duration_window_is_the_one_the_schema_takes(
        self, model: Model, endpoint: str
    ) -> None:
        schema = SCHEMAS.input_schema(endpoint)

        assert schema.limits("duration", "minimum") == (
            model.fact("duration_min_seconds").number(),
        )
        assert schema.limits("duration", "maximum") == (
            model.fact("duration_max_seconds").number(),
        )

    @pytest.mark.parametrize(("model", "endpoint"), endpoint_cases("seedance"))
    def test_auto_duration_is_the_longest_clip_the_endpoint_takes(
        self, model: Model, endpoint: str
    ) -> None:
        listed = SCHEMAS.input_schema(endpoint).values("duration")

        assert max(listed_seconds(listed)) == model.fact("auto_duration_seconds").number()
