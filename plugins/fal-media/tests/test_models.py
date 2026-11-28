"""The price data: typed reading, endpoint lookup, loading, the stale rule and the shipped file."""

from __future__ import annotations

import copy
import dataclasses
import json
import logging
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fal_contract_docs import as_list, as_object, contract_schema
from fal_model_docs import (
    DAY,
    MISSING,
    document,
    fact_entry,
    model_entry,
    with_fact,
    with_facts,
)
from falkit.config import MODELS_PATH, STALE_AFTER_DAYS
from falkit.errors import FalError
from falkit.models import (
    BASES,
    KINDS,
    MODEL_KINDS,
    PRICINGS,
    Endpoint,
    Fact,
    ModelDataError,
    Models,
    UnknownEndpointError,
    UnpricedError,
)

WriteFile = Callable[[str, bytes | str], Path]


@pytest.fixture
def toy() -> Models:
    return Models.parse(document())


class TestFact:
    def make(self, **changes: object) -> Fact:
        values: dict[str, object] = {
            "id": "toy:f",
            "value": 0.5,
            "unit": "usd",
            "population": "one call",
            "basis": "page",
            "source_url": "https://fal.ai/x",
            "verified_on": DAY,
            "quote": "q",
        }
        values.update(changes)
        return Fact(**values)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("days", "age", "stale"),
        [
            (0, 0, False),
            (1, 1, False),
            (STALE_AFTER_DAYS - 1, 89, False),
            (STALE_AFTER_DAYS, 90, False),
            (STALE_AFTER_DAYS + 1, 91, True),
            (400, 400, True),
            (-1, -1, False),
        ],
        ids=["same day", "next day", "89 days", "90 days", "91 days", "400 days", "dated ahead"],
    )
    def test_a_fact_goes_stale_after_ninety_days(self, days: int, age: int, stale: bool) -> None:
        fact = self.make()
        today = DAY + timedelta(days=days)

        assert (fact.age_days(today), fact.is_stale(today)) == (age, stale)

    @pytest.mark.parametrize(
        "today",
        [datetime(2026, 10, 24, 12, 0), "2026-10-24", 20261024, None],
        ids=["datetime", "text", "number", "none"],
    )
    def test_today_must_be_a_plain_date(self, today: object) -> None:
        with pytest.raises(ValueError, match="today must be a date without a time"):
            self.make().age_days(today)  # type: ignore[arg-type]

    def test_the_accessors_give_the_value_in_the_shape_asked_for(self) -> None:
        assert self.make(value=3).number() == 3.0
        assert self.make(value="720p").text() == "720p"
        assert self.make(value={"a": 1, "b": 2.5}).numbers() == {"a": 1.0, "b": 2.5}
        assert self.make(value={"a": {"x": 1}, "b": {"x": 2}}).number_tables() == {
            "a": {"x": 1.0},
            "b": {"x": 2.0},
        }
        assert self.make(value={"a": "one", "b": "two"}).texts() == {"a": "one", "b": "two"}

    @pytest.mark.parametrize(
        ("accessor", "value", "wanted"),
        [
            ("number", "720p", "a number"),
            ("number", {"a": 1}, "a number"),
            ("number", True, "a number"),
            ("text", 5, "a text"),
            ("text", {"a": "b"}, "a text"),
            ("numbers", 5, "a table of numbers"),
            ("numbers", {"a": "x"}, "a table of numbers"),
            ("numbers", {"a": {"b": 1}}, "a table of numbers"),
            ("number_tables", {"a": 1}, "a table of numbers"),
            ("number_tables", 5, "a table of tables of numbers"),
            ("texts", {"a": 1}, "a table of texts"),
            ("texts", "plain", "a table of texts"),
        ],
    )
    def test_a_value_of_another_shape_is_refused_with_the_fact_id(
        self, accessor: str, value: object, wanted: str
    ) -> None:
        fact = self.make(value=value)

        with pytest.raises(ModelDataError, match=f"the fact toy:f must hold {wanted}, not "):
            getattr(fact, accessor)()

    def test_a_fact_cannot_be_changed(self) -> None:
        with pytest.raises(dataclasses.FrozenInstanceError):
            self.make().unit = "eur"  # type: ignore[misc]


class TestParse:
    def test_models_endpoints_and_facts_are_read_into_typed_objects(self, toy: Models) -> None:
        model = toy.models["toy"]

        assert (model.id, model.kind, model.pricing) == ("toy", "image", "image_tiers")
        assert dict(model.endpoints) == {
            "vendor/model": Endpoint("vendor/model", True),
            "vendor/model/edit": Endpoint("vendor/model/edit", False),
        }
        assert sorted(model.facts) == ["default_resolution", "usd_per_image"]

    def test_a_fact_carries_everything_the_file_says_about_it(self, toy: Models) -> None:
        fact = toy.models["toy"].fact("default_resolution")

        assert fact == Fact(
            id="toy:default_resolution",
            value="1K",
            unit="usd",
            population="one call",
            basis="page",
            source_url="https://fal.ai/models/vendor/model",
            verified_on=date(2026, 10, 24),
            quote="costs $0.5",
            note="",
        )

    def test_a_note_and_a_derived_basis_are_kept(self) -> None:
        loaded = Models.parse(with_fact(basis="derived", quote="from", note="0.2 x 2"))

        fact = loaded.models["toy"].fact("f")
        assert (fact.basis, fact.quote, fact.note) == ("derived", "from", "0.2 x 2")

    @pytest.mark.parametrize("basis", ["derived", "assumed"])
    def test_a_fact_that_is_not_read_from_a_page_needs_no_quote(self, basis: str) -> None:
        loaded = Models.parse(with_fact(basis=basis, quote=MISSING, note="how"))

        assert loaded.models["toy"].fact("f").quote == ""

    def test_tables_up_to_two_levels_are_values(self) -> None:
        value = {"1024x768": {"low": 0.005, "high": 0.145}}

        loaded = Models.parse(with_fact(value=value))

        assert loaded.models["toy"].fact("f").number_tables() == value

    @pytest.mark.parametrize("value", [0, 0.0, 12, 1e-6, "a", {"a": 0}, {"a": "b"}])
    def test_numbers_of_zero_or_more_and_texts_are_values(self, value: object) -> None:
        loaded = Models.parse(with_fact(value=value))

        assert loaded.models["toy"].fact("f").value == value

    def test_facts_are_found_by_name_or_by_prefix(self) -> None:
        loaded = Models.parse(
            with_facts(
                {
                    "usd.480p": fact_entry(value=0.2),
                    "usd.720p": fact_entry(value=0.5),
                    "other": fact_entry(value=1),
                }
            )
        )
        model = loaded.models["toy"]

        assert {key: fact.number() for key, fact in model.facts_under("usd.").items()} == {
            "480p": 0.2,
            "720p": 0.5,
        }
        assert model.facts_under("none.") == {}
        assert model.optional_fact("other") is not None
        assert model.optional_fact("absent") is None

    def test_a_missing_fact_is_named_with_its_model(self, toy: Models) -> None:
        with pytest.raises(ModelDataError, match="the model toy has no fact 'absent'"):
            toy.models["toy"].fact("absent")

    def test_the_maps_cannot_be_changed_from_outside(self, toy: Models) -> None:
        model = toy.models["toy"]

        with pytest.raises(TypeError):
            model.facts["x"] = model.facts["usd_per_image"]  # type: ignore[index]
        with pytest.raises(TypeError):
            model.endpoints["x"] = Endpoint("x", True)  # type: ignore[index]
        with pytest.raises(TypeError):
            toy.models["x"] = model  # type: ignore[index]

    def test_a_document_is_not_changed_by_reading_it(self) -> None:
        source = document()
        snapshot = copy.deepcopy(source)

        Models.parse(source)

        assert source == snapshot

    def test_the_vocabularies_match_the_design(self) -> None:
        assert KINDS == ("video", "image", "speech", "music", "sound")
        assert (*KINDS, "mesh") == MODEL_KINDS
        assert PRICINGS == (
            "seedance",
            "h3",
            "recast",
            "image_tiers",
            "image_table",
            "per_1000_chars",
            "per_minute",
            "per_request",
            "per_reference_minute",
            "lipsync",
            "h3_insert",
            "h3_extend",
            "image_area",
            "hunyuan_3d",
            "meshy_mesh",
            "meshy_rigging",
            "tripo_mesh",
            "trellis_mesh",
            "per_unit",
            "motion_control",
            "per_input_second",
            "per_output_second",
            "audio_blocks",
            "video_upscaler",
        )
        assert BASES == ("page", "derived", "assumed")


class TestEndpoints:
    def test_an_endpoint_finds_the_model_that_prices_it(self, toy: Models) -> None:
        assert toy.model_for("vendor/model/edit").id == "toy"

    def test_the_priced_endpoints_come_sorted(self) -> None:
        loaded = Models.parse(
            document(
                models={
                    "b": model_entry(endpoints={"z/last": {"sync_ok": True}}),
                    "a": model_entry(endpoints={"a/first": {"sync_ok": False}}),
                }
            )
        )

        assert loaded.endpoints() == ("a/first", "z/last")

    @pytest.mark.parametrize(
        "endpoint", ["other/model", "", "VENDOR/MODEL", "vendor/model/", " vendor/model", None]
    )
    def test_an_endpoint_with_no_rule_is_unknown_and_logged(
        self, toy: Models, endpoint: object, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.models")

        with pytest.raises(UnknownEndpointError, match="no price rule for the endpoint") as caught:
            toy.model_for(endpoint)  # type: ignore[arg-type]

        assert isinstance(caught.value, UnpricedError)
        assert isinstance(caught.value, FalError)
        assert [record.levelno for record in caplog.records] == [logging.WARNING]

    @pytest.mark.parametrize(
        ("asked", "priced"),
        [
            ("fal-ai/elevenlabs/sound-effects/v3", "elevenlabs/sound-effects/v3"),
            ("elevenlabs/sound-effects/v2", "fal-ai/elevenlabs/sound-effects/v2"),
        ],
    )
    def test_an_id_off_by_the_fal_prefix_names_the_priced_one(
        self, shipped: Models, asked: str, priced: str
    ) -> None:
        with pytest.raises(UnknownEndpointError) as caught:
            shipped.model_for(asked)

        assert str(caught.value).endswith(f"; the priced endpoint is '{priced}'")

    def test_a_long_endpoint_is_cut_in_the_message(self, toy: Models) -> None:
        with pytest.raises(UnknownEndpointError) as caught:
            toy.model_for("x" * 500)

        assert str(caught.value) == "no price rule for the endpoint '" + "x" * 56 + "..."


class TestLoad:
    def test_the_file_is_read_from_the_path_given(self, make_file: WriteFile) -> None:
        path = make_file("models.json", json.dumps(document()))

        assert Models.load(path).endpoints() == ("vendor/model", "vendor/model/edit")

    def test_a_refusal_names_the_file(self, make_file: WriteFile) -> None:
        path = make_file("models.json", json.dumps(document(currency="EUR")))

        with pytest.raises(
            ModelDataError, match=f"^{re.escape(str(path))}: currency: must be 'USD'"
        ):
            Models.load(path)

    def test_a_missing_file_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="price data not found"):
            Models.load(tmp_path / "absent.json")

    @pytest.mark.parametrize(
        ("text", "problem"),
        [
            ("{", "is not valid JSON"),
            ('{"models": {}, "models": {}}', "the key 'models' appears twice"),
            ('{"schema_version": NaN}', "NaN is not a finite JSON number"),
            (b"\xff\xfe", "is not UTF-8 text"),
        ],
        ids=["syntax", "repeated key", "nan", "not utf-8"],
    )
    def test_a_file_that_is_no_strict_json_is_a_data_error_and_logged(
        self,
        make_file: WriteFile,
        caplog: pytest.LogCaptureFixture,
        text: str | bytes,
        problem: str,
    ) -> None:
        path = make_file("models.json", text)
        caplog.set_level(logging.WARNING, logger="falkit.models")

        with pytest.raises(ModelDataError, match=problem):
            Models.load(path)

        ours = [record for record in caplog.records if record.name == "falkit.models"]
        assert [record.levelno for record in ours] == [logging.WARNING]

    def test_a_good_file_is_reported_at_debug_level(
        self, make_file: WriteFile, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = make_file("models.json", json.dumps(document()))
        caplog.set_level(logging.DEBUG, logger="falkit.models")

        Models.load(path)

        assert [record.getMessage() for record in caplog.records] == [
            f"price data {path}: 1 models, 2 endpoints, 2 facts"
        ]

    def test_the_default_is_the_file_the_plugin_ships(self) -> None:
        assert MODELS_PATH.is_file()
        assert Models.load().endpoints() == Models.load(MODELS_PATH).endpoints()


class TestStaleFacts:
    def two_ages(self) -> Models:
        return Models.parse(
            with_facts(
                {
                    "old": fact_entry(verified_on="2026-07-26"),
                    "young": fact_entry(verified_on="2026-07-27"),
                }
            )
        )

    @pytest.mark.parametrize(
        ("today", "stale"),
        [
            (date(2026, 10, 23), []),
            (date(2026, 10, 24), []),
            (date(2026, 10, 25), ["toy:old"]),
            (date(2026, 10, 26), ["toy:old", "toy:young"]),
            (date(2025, 1, 1), []),
        ],
        ids=["before", "old at 90", "old at 91", "young at 91", "far before"],
    )
    def test_only_facts_older_than_ninety_days_are_stale(
        self, today: date, stale: list[str]
    ) -> None:
        assert [fact.id for fact in self.two_ages().stale_facts(today)] == stale

    def test_all_facts_are_listed_in_file_order(self) -> None:
        assert [fact.id for fact in self.two_ages().facts()] == ["toy:old", "toy:young"]

    def test_a_datetime_is_refused_as_today(self) -> None:
        with pytest.raises(ValueError, match="today must be a date"):
            self.two_ages().stale_facts(datetime(2026, 10, 24, 1, 0))


EXPECTED_KINDS = {
    "bytedance/seedance-2.5/text-to-video": "video",
    "bytedance/seedance-2.5/image-to-video": "video",
    "bytedance/seedance-2.5/reference-to-video": "video",
    "google/nano-banana-2.1": "image",
    "google/nano-banana-2.1/edit": "image",
    "fal-ai/nano-banana-2": "image",
    "fal-ai/nano-banana-2/edit": "image",
    "fal-ai/nano-banana-pro": "image",
    "fal-ai/nano-banana-pro/edit": "image",
    "openai/gpt-image-2": "image",
    "openai/gpt-image-2/edit": "image",
    "fal-ai/elevenlabs/tts/eleven-v4": "speech",
    "fal-ai/elevenlabs/tts/eleven-v3": "speech",
    "fal-ai/elevenlabs/tts/multilingual-v2": "speech",
    "fal-ai/elevenlabs/tts/turbo-v2.5": "speech",
    "fal-ai/elevenlabs/text-to-dialogue/eleven-v3": "speech",
    "fal-ai/qwen-3-tts/text-to-speech/1.7b": "speech",
    "fal-ai/qwen-3-tts/voice-design/1.7b": "speech",
    "fal-ai/qwen-3-tts/clone-voice/1.7b": "speech",
    "fal-ai/minimax/voice-design": "speech",
    "fal-ai/elevenlabs/music": "music",
    "elevenlabs/music/v2.5": "music",
    "fal-ai/stable-audio-25/text-to-audio": "sound",
    "minimax/h3-max/text-to-video": "video",
    "minimax/h3-max/image-to-video": "video",
    "minimax/h3-max/reference-to-video": "video",
    "minimax/h3-max/recast": "video",
    "minimax/h3-max/insert-video": "video",
    "minimax/h3-max/extend-video": "video",
    "fal-ai/sync-lipsync/v2/pro": "video",
    "minimax/h3/text-to-video": "video",
    "minimax/h3/image-to-video": "video",
    "minimax/h3/reference-to-video": "video",
    "bytedance/seedream/v5/pro/text-to-image": "image",
    "bytedance/seedream/v5/pro/edit": "image",
    "fal-ai/hunyuan-3d/v3.1/pro/image-to-3d": "mesh",
    "fal-ai/hunyuan-3d/v3.1/rapid/image-to-3d": "mesh",
    "meshy/t2/image-to-3d": "mesh",
    "meshy/t2.5/image-to-3d": "mesh",
    "meshy/v7.1/multi-image-to-3d": "mesh",
    "tripo3d/p2/image-to-3d": "mesh",
    "tripo3d/h3.1/image-to-3d": "mesh",
    "fal-ai/trellis-2": "mesh",
    "fal-ai/sam-3/3d-objects": "mesh",
    "fal-ai/moge-3": "mesh",
    "fal-ai/meshy/rigging": "mesh",
    "fal-ai/kling-video/v3/pro/motion-control": "video",
    "fal-ai/kling-video/v3/standard/motion-control": "video",
    "fal-ai/kling-video/v2.6/pro/motion-control": "video",
    "fal-ai/kling-video/v2.6/standard/motion-control": "video",
    "fal-ai/kling-video/ai-avatar/v2/pro": "video",
    "lightricks/ltx-2.5/alpha-gen": "video",
    "topaz/upscale/video/precision": "video",
    "fal-ai/bytedance-upscaler/upscale/video": "video",
    "elevenlabs/sound-effects/v3": "sound",
    "fal-ai/elevenlabs/sound-effects/v2": "sound",
    "mirelo-ai/sfx2.0/video-to-audio": "sound",
    "fal-ai/sam-audio/separate": "sound",
    "fal-ai/demucs": "sound",
}
SYNC_OK = {
    "google/nano-banana-2.1",
    "fal-ai/elevenlabs/tts/eleven-v4",
    "fal-ai/elevenlabs/tts/eleven-v3",
    "fal-ai/elevenlabs/tts/multilingual-v2",
    "fal-ai/elevenlabs/tts/turbo-v2.5",
    "fal-ai/elevenlabs/text-to-dialogue/eleven-v3",
}
# Where the numbers may come from: fal's own pages, and ElevenLabs for the text limits.
SOURCE_HOSTS = {"fal.ai", "elevenlabs.io"}


@pytest.fixture(scope="module")
def shipped() -> Models:
    return Models.load()


class TestShippedData:
    def test_exactly_the_endpoints_of_the_design_are_priced(self, shipped: Models) -> None:
        assert shipped.endpoints() == tuple(sorted(EXPECTED_KINDS))

    def test_the_readme_counts_the_shipped_models_and_endpoints(self, shipped: Models) -> None:
        readme = (MODELS_PATH.parents[1] / "README.md").read_text(encoding="utf-8")
        stated = f"{len(shipped.models)} models on {len(shipped.endpoints())} endpoints"

        assert stated in readme

    def test_every_endpoint_has_the_kind_of_its_family(self, shipped: Models) -> None:
        kinds = {endpoint: shipped.model_for(endpoint).kind for endpoint in shipped.endpoints()}

        assert kinds == EXPECTED_KINDS

    def test_synchronous_runs_are_allowed_for_speech_and_nano_banana_2_1_only(
        self, shipped: Models
    ) -> None:
        allowed = {
            endpoint
            for endpoint in shipped.endpoints()
            if shipped.model_for(endpoint).endpoints[endpoint].sync_ok
        }

        assert allowed == SYNC_OK

    def test_the_kinds_are_the_request_kinds_of_the_plan_contract(self) -> None:
        schema = contract_schema("generation-plan")
        request = as_object(as_object(schema["$defs"], "$defs")["request"], "the request schema")
        kind = as_object(as_object(request["properties"], "properties")["kind"], "the kind schema")

        assert set(as_list(kind["enum"], "the kinds")) == set(KINDS)
        assert set(MODEL_KINDS) - set(KINDS) == {"mesh"}

    def test_every_source_is_a_page_of_the_vendor_or_of_elevenlabs(self, shipped: Models) -> None:
        strangers = [
            fact.id
            for fact in shipped.facts()
            if urlsplit(fact.source_url).netloc not in SOURCE_HOSTS
        ]

        assert strangers == []

    def test_no_fact_is_dated_in_the_future_or_older_than_the_day_it_was_fetched(
        self, shipped: Models
    ) -> None:
        dates = {fact.verified_on for fact in shipped.facts()}

        assert date(2026, 10, 24) <= min(dates)
        assert max(dates) <= date.today()

    def test_the_stale_rule_starts_after_ninety_days_for_the_shipped_data(
        self, shipped: Models
    ) -> None:
        oldest = min(fact.verified_on for fact in shipped.facts())

        assert shipped.stale_facts(oldest + timedelta(days=90)) == ()
        assert shipped.stale_facts(oldest + timedelta(days=91)) != ()

    def test_every_guess_and_conflict_is_marked_untested(self, shipped: Models) -> None:
        unmarked = [
            fact.id
            for fact in shipped.facts()
            if (fact.basis == "assumed" or "CONFLICT" in fact.note) and "UNTESTED" not in fact.note
        ]

        assert unmarked == []

    def test_a_number_read_from_a_page_is_quoted_from_that_page(self, shipped: Models) -> None:
        unquoted = [fact.id for fact in shipped.facts() if fact.basis == "page" and not fact.quote]

        assert unquoted == []

    def test_the_two_music_prices_name_the_conflict_with_the_model_page(
        self, shipped: Models
    ) -> None:
        notes = {
            model_id: shipped.models[model_id].fact("usd_per_minute").note
            for model_id in ("music-v1", "music-v2.5")
        }

        assert all("$0.6 per output audio minute" in note for note in notes.values())
        assert all("CONFLICT" in note for note in notes.values())

    def test_the_unpriced_1080p_availability_is_flagged(self, shipped: Models) -> None:
        fact = shipped.models["seedance-2.5"].fact("usd_per_second.1080p")

        assert "UNTESTED" in fact.note

    def test_the_shortest_video_reference_comes_from_the_page_that_gives_the_longest(
        self, shipped: Models
    ) -> None:
        model = shipped.models["seedance-2.5"]
        shortest = model.fact("video_reference_min_seconds")
        longest = model.fact("video_reference_seconds")

        assert (shortest.number(), longest.number()) == (1.8, 30.2)
        assert shortest.source_url == longest.source_url
        assert "1.8 to 30.2 seconds" in shortest.quote
