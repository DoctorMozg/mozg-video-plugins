"""The 3D price rules: a price for one generation plus a surcharge for each billed option."""

from __future__ import annotations

from collections.abc import Mapping

from falkit.estimate_core import Fields, Quote, QuoteBuilder, usd
from falkit.models import Fact, Model
from falkit.text import quoted


def _on(fields: Fields, key: str, default: bool) -> bool:
    """A flag the endpoint treats as `default` when the request leaves it out."""
    return default if fields.value(key) is None else fields.flag(key)


def _surcharge(fact: Fact, what: str, notes: QuoteBuilder) -> float:
    notes.use(fact)
    notes.line(f"{what}: + {usd(fact.number())}")
    return fact.number()


class HunyuanRule:
    """Prices Hunyuan 3D: a base price plus PBR, and on Pro extra views and a custom face count."""

    def __init__(self, model: Model) -> None:
        self._base = model.fact("usd_per_generation")
        self._pbr = model.fact("usd_pbr")
        # Rapid takes neither extra views nor a face count, so its rows leave these out.
        self._views = model.optional_fact("usd_multiview")
        self._faces = model.optional_fact("usd_custom_face_count")
        fields = model.optional_fact("multiview_fields")
        self._view_fields = () if fields is None else tuple(fields.text().split(","))
        if (self._views is None) != (fields is None):
            raise ValueError(f"{model.id} must give usd_multiview and multiview_fields together")
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        for fact in (self._base, self._pbr, self._views, self._faces):
            if fact is not None:
                fact.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        notes.use(self._base)
        expected = self._base.number()
        notes.line(f"one generation: {usd(expected)}")
        if fields.flag("enable_pbr"):
            expected += _surcharge(self._pbr, "PBR materials", notes)
        if self._views is not None and any(fields.text(name) for name in self._view_fields):
            expected += _surcharge(self._views, "multi-view images", notes)
        if self._faces is not None and fields.value("face_count") is not None:
            expected += _surcharge(self._faces, "custom face count", notes)
        return notes.build(expected)


class MeshyRule:
    """Prices a Meshy mesh: untextured or textured, plus rigging and animation."""

    def __init__(self, model: Model) -> None:
        self._untextured = model.fact("usd_untextured")
        self._textured = model.fact("usd_textured")
        self._rigging = model.fact("usd_rigging")
        self._animation = model.fact("usd_animation")
        self._unpriced_fact = model.optional_fact("unpriced_values")
        self._unpriced = {} if self._unpriced_fact is None else self._unpriced_fact.texts()
        for fact in (self._untextured, self._textured, self._rigging, self._animation):
            fact.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        textured = _on(fields, "should_texture", True)
        base = self._textured if textured else self._untextured
        notes.use(base)
        expected = base.number()
        notes.line(f"{'textured' if textured else 'untextured'} mesh: {usd(expected)}")
        if fields.flag("enable_rigging"):
            expected += _surcharge(self._rigging, "auto-rigging", notes)
        if fields.flag("enable_animation"):
            expected += _surcharge(self._animation, "animation", notes)
        self._ask_for_unpriced(fields, notes)
        return notes.build(expected)

    def _ask_for_unpriced(self, fields: Fields, notes: QuoteBuilder) -> None:
        if self._unpriced_fact is None:
            return
        for name, value in self._unpriced.items():
            if fields.text(name) == value:
                notes.use(self._unpriced_fact)
                notes.ask(f"{name} {quoted(value)}: the vendor states no price for it")


class MeshyRiggingRule:
    """Prices Meshy rigging of a model: a price per request plus animation."""

    def __init__(self, model: Model) -> None:
        self._request = model.fact("usd_per_request")
        self._animation = model.fact("usd_animation")
        self._request.number()
        self._animation.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        notes.use(self._request)
        expected = self._request.number()
        notes.line(f"one rigging request: {usd(expected)}")
        if fields.flag("enable_animation"):
            expected += _surcharge(self._animation, "animation", notes)
        return notes.build(expected)


class TripoRule:
    """Prices Tripo: untextured, or at the price of the texture quality, plus H3.1's options."""

    def __init__(self, model: Model) -> None:
        self._table_fact = model.fact("usd_per_model")
        self._table = self._table_fact.numbers()
        self._default = model.fact("default_texture_quality")
        for name in ("none", self._default.text()):
            if name not in self._table:
                raise ValueError(f"the fact {self._table_fact.id} has no price for {name!r}")
        # P2 bills quads and geometry at no extra charge, so its rows leave these out.
        self._geometry = model.optional_fact("usd_detailed_geometry")
        self._quad = model.optional_fact("usd_quad")
        for fact in (self._geometry, self._quad):
            if fact is not None:
                fact.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        notes.use(self._table_fact)
        # PBR enables textures, and both default to on, so only both off leaves a bare mesh.
        extra = self._options(fields, notes)
        if not (_on(fields, "texture", True) or _on(fields, "pbr", True)):
            notes.line(f"no texture and no pbr: {usd(self._table['none'])}")
            return notes.build(self._table["none"] + extra)
        asked = fields.text("texture_quality")
        quality = self._default.text() if asked is None else asked
        if asked is None:
            notes.use(self._default)
        if quality in self._table and quality != "none":
            price = self._table[quality]
            notes.line(f"textures at {quality} quality: {usd(price)}")
        else:
            price = max(self._table.values())
            notes.line(
                f"texture quality {quoted(quality)} is not in the price table; counted at the "
                f"highest, {usd(price)}"
            )
        return notes.build(price + extra)

    def _options(self, fields: Fields, notes: QuoteBuilder) -> float:
        extra = 0.0
        if self._geometry is not None and fields.text("geometry_quality") == "detailed":
            extra += _surcharge(self._geometry, "detailed geometry", notes)
        if self._quad is not None and fields.flag("quad"):
            extra += _surcharge(self._quad, "quad mesh", notes)
        return extra


class TrellisRule:
    """Prices Trellis 2: one price by the output resolution the request asks for."""

    def __init__(self, model: Model) -> None:
        self._table_fact = model.fact("usd_by_resolution")
        self._table = self._table_fact.numbers()
        self._default = model.fact("default_resolution")
        if self._default.text() not in self._table:
            raise ValueError(f"the fact {self._table_fact.id} has no price for the default")

    def quote(self, payload: Mapping[str, object]) -> Quote:
        notes = QuoteBuilder()
        notes.use(self._table_fact)
        asked = Fields(payload).value("resolution")
        if asked is None:
            notes.use(self._default)
            resolution = self._default.text()
        else:
            resolution = str(asked)
        if resolution in self._table:
            price = self._table[resolution]
            notes.line(f"one model at {resolution}p: {usd(price)}")
        else:
            price = max(self._table.values())
            notes.line(
                f"resolution {quoted(resolution)} is not in the price table; counted at the "
                f"highest, {usd(price)}"
            )
        return notes.build(price)


class UnitRule:
    """Prices by a rate per billed unit that the request does not show, at the most a call bills."""

    def __init__(self, model: Model) -> None:
        self._rate = model.fact("usd_per_unit")
        self._name = model.fact("unit_name").text()
        # Without a stated maximum the count is unknown, so the guard has to ask.
        self._most = model.optional_fact("max_units")
        self._rate.number()
        if self._most is not None and not self._most.number() >= 1:
            raise ValueError(f"the fact {self._most.id} must be at least 1")

    def quote(self, payload: Mapping[str, object]) -> Quote:
        notes = QuoteBuilder()
        notes.use(self._rate)
        rate = self._rate.number()
        if self._most is None:
            notes.line(f"one {self._name}: {usd(rate)}")
            notes.ask(
                f"billed at {usd(rate)} per {self._name}; the vendor does not say what one is"
            )
            return notes.build(rate)
        notes.use(self._most)
        most = self._most.number()
        notes.line(
            f"billed per {self._name}, which the request does not show; counted at the most a "
            f"call bills, {most:g} at {usd(rate)}: {usd(rate * most)}"
        )
        return notes.build(rate * most)
