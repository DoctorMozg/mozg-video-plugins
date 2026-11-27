"""The end cards and legal supers an ad's manifest draws by itself, in the brand's kit."""

from __future__ import annotations

from pathlib import Path

import pytest
from builders import Document, Write, document, shot
from ffkit.adgraphics import ad_entries
from ffkit.templates import resolve_template

ACTION = "Book a table tonight"
# The builders' frame is 64x36, 16:9, which keeps the 5 % broadcast margin on every edge.
BROADCAST = [5.0, 5.0, 5.0, 5.0]


def card(**fields: object) -> Document:
    return {
        "cue_id": "end",
        "kind": "end_card",
        "text": ACTION,
        "shot_id": "b",
        "start_s": 0.5,
        "end_s": 3,
        **fields,
    }


def ad(*cues: Document, brand: Document | None = None) -> Document:
    doc = document([shot("a", 1), shot("b", 2)])
    doc["cues"] = list(cues)
    if brand is not None:
        doc["project"]["brand"] = brand
    return doc


@pytest.fixture
def kit(tmp_path: Path) -> Document:
    (tmp_path / "logo.png").write_bytes(b"logo")
    (tmp_path / "sign.ttf").write_bytes(b"font")
    return {
        "name": "Harbour Cafe",
        "logo": {"file": "logo.png", "sha256": "0" * 64},
        "font": {"file": "sign.ttf", "sha256": "1" * 64},
        "colours": ["#0B3D5C", "#F2C14E"],
    }


class TestTheEntries:
    def test_a_card_on_a_shot_starts_at_its_offset_and_lasts_its_cue(
        self, write_manifest: Write
    ) -> None:
        (entry,) = ad_entries(write_manifest(ad(card())))

        assert (entry["page"], entry["shot"], entry["offset"]) == ("template:end_card", "b", 0.5)
        assert entry["duration"] == 2.5
        assert "start" not in entry

    def test_a_card_on_no_shot_starts_on_the_timeline(self, write_manifest: Write) -> None:
        cue = card(start_s=4, end_s=6)
        del cue["shot_id"]

        (entry,) = ad_entries(write_manifest(ad(cue)))

        assert (entry["start"], "shot" in entry) == (4, False)

    def test_a_manifest_without_cues_of_an_ad_draws_nothing(self, write_manifest: Write) -> None:
        caption = card(kind="caption", cue_id="said")

        assert ad_entries(write_manifest(ad(caption))) == []

    def test_a_card_under_a_second_keeps_a_page_of_a_second_cut_to_its_length(
        self, write_manifest: Write
    ) -> None:
        (entry,) = ad_entries(write_manifest(ad(card(start_s=0, end_s=0.5))))

        assert (entry["params"]["duration"], entry["duration"]) == (1.0, 0.5)


class TestTheCardSize:
    def card_params(self, write_manifest: Write, width: int, height: int) -> dict[str, object]:
        doc = ad(card())
        doc["project"].update(width=width, height=height)
        return ad_entries(write_manifest(doc))[0]["params"]  # type: ignore[no-any-return]

    def test_a_landscape_frame_keeps_the_size_of_the_template(self, write_manifest: Write) -> None:
        assert "size" not in self.card_params(write_manifest, 64, 36)

    def test_a_portrait_frame_grows_the_type_by_its_height_to_width_ratio(
        self, write_manifest: Write
    ) -> None:
        assert self.card_params(write_manifest, 36, 64)["size"] == 16.0

    def test_a_square_frame_keeps_the_size_of_the_template(self, write_manifest: Write) -> None:
        assert "size" not in self.card_params(write_manifest, 48, 48)


class TestTheBrand:
    def test_the_brand_leads_and_the_action_and_link_follow_in_its_kit(
        self, write_manifest: Write, kit: Document, tmp_path: Path
    ) -> None:
        manifest = write_manifest(ad(card(link="harbourcafe.example"), brand=kit))

        params = ad_entries(manifest)[0]["params"]

        assert params == {
            "duration": 2.5,
            "brand": "Harbour Cafe",
            "tagline": ACTION,
            "accent": "#0B3D5C",
            "logo": str(tmp_path / "logo.png"),
            "font_file": str(tmp_path / "sign.ttf"),
            "link": "harbourcafe.example",
            "safe": BROADCAST,
        }

    def test_the_template_takes_the_parameters_and_mounts_the_logo_and_font(
        self, write_manifest: Write, kit: Document, tmp_path: Path
    ) -> None:
        manifest = write_manifest(ad(card(link="harbourcafe.example"), brand=kit))

        job = resolve_template("end_card", ad_entries(manifest)[0]["params"])

        assert job.params["link"] == "harbourcafe.example"
        assert set(job.mounts.values()) == {tmp_path.resolve()}

    def test_without_a_brand_the_action_leads_alone(self, write_manifest: Write) -> None:
        params = ad_entries(write_manifest(ad(card())))[0]["params"]

        assert params == {"duration": 2.5, "brand": ACTION, "safe": BROADCAST}


class TestALegalSuper:
    LINE = "Tables subject to availability."

    def test_it_is_drawn_by_its_template_with_its_line(self, write_manifest: Write) -> None:
        cue = card(kind="legal", cue_id="small", text=self.LINE)

        (entry,) = ad_entries(write_manifest(ad(cue)))

        assert entry["page"] == "template:legal_super"
        assert entry["params"] == {"text": self.LINE, "duration": 2.5, "safe": BROADCAST}

    def test_it_takes_the_brand_s_font_and_no_colour(
        self, write_manifest: Write, kit: Document, tmp_path: Path
    ) -> None:
        cue = card(kind="legal", cue_id="small", text=self.LINE)

        params = ad_entries(write_manifest(ad(cue, brand=kit)))[0]["params"]

        assert params == {
            "text": self.LINE,
            "duration": 2.5,
            "font_file": str(tmp_path / "sign.ttf"),
            "safe": BROADCAST,
        }

    def test_the_template_takes_the_parameters(self, write_manifest: Write) -> None:
        cue = card(kind="legal", cue_id="small", text=self.LINE)

        job = resolve_template("legal_super", ad_entries(write_manifest(ad(cue)))[0]["params"])

        assert (job.params["x_height"], job.params["safe"]) == (2.78, BROADCAST)


class TestTheSafeArea:
    def test_a_vertical_frame_keeps_the_widest_margin_of_every_placement(
        self, write_manifest: Write
    ) -> None:
        doc = ad(card())
        doc["project"].update(width=1080, height=1920)

        params = ad_entries(write_manifest(doc))[0]["params"]

        # Top and right of YouTube, bottom of YouTube and Meta, left of the TikTok template.
        assert params["safe"] == [15.0, 17.78, 35.0, 11.11]


def watermark(**logo: object) -> Document:
    return {
        "cue_id": "watermark",
        "kind": "logo",
        "logo": {
            "file": "logo.png",
            "sha256": "0" * 64,
            "position": "top_left",
            "size": 0.12,
            **logo,
        },
        "start_s": 0,
        "end_s": 51.9,
    }


class TestALogoCue:
    def test_it_is_drawn_by_the_logo_template_for_its_whole_range(
        self, write_manifest: Write, kit: Document, tmp_path: Path
    ) -> None:
        (entry,) = ad_entries(write_manifest(ad(watermark(), brand=kit)))

        assert (entry["page"], entry["start"], entry["duration"]) == ("template:logo", 0, 51.9)
        assert entry["params"] == {
            "logo": str(tmp_path / "logo.png"),
            "position": "top_left",
            "size": 0.12,
            "duration": 51.9,
            "fade_in": 0.0,
            "fade_out": 0.0,
            "safe": BROADCAST,
        }

    def test_its_fades_come_from_the_cue(self, write_manifest: Write, kit: Document) -> None:
        cue = watermark(fade={"in_s": 0.5, "out_s": 1})

        params = ad_entries(write_manifest(ad(cue, brand=kit)))[0]["params"]

        assert (params["fade_in"], params["fade_out"]) == (0.5, 1)

    def test_on_a_shot_it_starts_at_its_offset(self, write_manifest: Write, kit: Document) -> None:
        cue = {**watermark(), "shot_id": "b", "start_s": 0.5, "end_s": 1.5}

        (entry,) = ad_entries(write_manifest(ad(cue, brand=kit)))

        assert (entry["shot"], entry["offset"], entry["duration"]) == ("b", 0.5, 1.0)

    def test_the_template_takes_the_parameters_and_mounts_the_logo(
        self, write_manifest: Write, kit: Document, tmp_path: Path
    ) -> None:
        manifest = write_manifest(ad(watermark(), brand=kit))

        job = resolve_template("logo", ad_entries(manifest)[0]["params"])

        assert job.params["logo_url"] == "/__logo/logo.png"
        assert set(job.mounts.values()) == {tmp_path.resolve()}

    def test_it_is_drawn_beside_the_cards_of_an_ad(
        self, write_manifest: Write, kit: Document
    ) -> None:
        entries = ad_entries(write_manifest(ad(card(), watermark(), brand=kit)))

        assert [each["page"] for each in entries] == ["template:end_card", "template:logo"]
