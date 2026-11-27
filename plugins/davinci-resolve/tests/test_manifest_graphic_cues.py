"""The manifest checks for the graphic cues of 1.4: a logo, and a title filled from a template."""

from __future__ import annotations

from typing import cast

import pytest
from dvrkit.conform_manifest import CueLogo, CueTemplate, read_manifest
from dvrkit.manifest import ManifestChecker
from manifest_docs import Doc, cue, fake_sha256, logo_cue, manifest, shot

LOGO: Doc = {**cast("Doc", logo_cue()["logo"]), "fade": {"in_s": 0.4}}
TEMPLATE: Doc = {
    "file": "graphics/title.setting",
    "sha256": fake_sha256("b"),
    "fields": {"place": "the quay"},
}


@pytest.fixture(scope="session")
def checker() -> ManifestChecker:
    return ManifestChecker.bundled()


def codes_of(checker: ManifestChecker, *cues: Doc) -> list[str]:
    return [f.code for f in checker.check_document(manifest([shot("s1", 1)], cues=cues)).findings]


class TestACueThatShowsAGraphic:
    def test_a_logo_cue_needs_no_text(self, checker: ManifestChecker) -> None:
        assert codes_of(checker, logo_cue()) == []

    def test_a_title_cue_may_fill_a_template(self, checker: ManifestChecker) -> None:
        assert codes_of(checker, cue("head", kind="title", template=TEMPLATE)) == []

    def test_a_template_may_name_no_other_slots(self, checker: ManifestChecker) -> None:
        template = {key: value for key, value in TEMPLATE.items() if key != "fields"}

        assert codes_of(checker, cue("head", kind="title", template=template)) == []

    @pytest.mark.parametrize("version", ["1.0.0", "1.3.0"])
    def test_a_manifest_of_an_earlier_minor_still_reads(
        self, checker: ManifestChecker, version: str
    ) -> None:
        document = manifest([shot("s1", 1)], cues=[cue("c1")])
        document["contract_version"] = version

        assert checker.check_document(document).findings == ()


class TestACueThatBreaksTheContract:
    @pytest.mark.parametrize(
        ("cues", "code"),
        [
            pytest.param([logo_cue(text="Ferry")], "schema.not", id="a logo with text"),
            pytest.param([logo_cue(template=TEMPLATE)], "schema.not", id="a logo with a template"),
            pytest.param(
                [{key: value for key, value in logo_cue().items() if key != "logo"}],
                "schema.required",
                id="a logo cue with no logo",
            ),
            pytest.param([cue("c1", logo=LOGO)], "schema.not", id="a caption with a logo"),
            pytest.param(
                [logo_cue(logo={**LOGO, "position": "middle"})],
                "schema.enum",
                id="a position the contract lacks",
            ),
            pytest.param(
                [logo_cue(logo={**LOGO, "size": 0})],
                "schema.exclusiveMinimum",
                id="a logo of no width",
            ),
            pytest.param(
                [logo_cue(logo={**LOGO, "sha256": "abc"})], "schema.pattern", id="a short hash"
            ),
        ],
    )
    def test_the_schema_names_it(
        self, checker: ManifestChecker, cues: list[Doc], code: str
    ) -> None:
        assert code in codes_of(checker, *cues)

    def test_a_caption_with_no_text_is_refused(self, checker: ManifestChecker) -> None:
        caption = cue("c1")
        del caption["text"]

        assert "schema.required" in codes_of(checker, caption)


class TestTheTypedCue:
    def test_a_logo_cue_reads_its_picture_place_width_and_fades(self) -> None:
        [read] = read_manifest(manifest([shot("s1", 1)], cues=[logo_cue(logo=LOGO)])).cues

        assert (read.kind, read.text) == ("logo", "")
        assert read.logo == CueLogo(
            file="graphics/logo.png",
            sha256=fake_sha256("a"),
            position="bottom_right",
            size=0.15,
            fade_in_s=0.4,
            fade_out_s=0.0,
        )
        assert read.template is None

    def test_a_title_cue_reads_its_template_and_the_other_slots(self) -> None:
        document = manifest([shot("s1", 1)], cues=[cue("head", kind="title", template=TEMPLATE)])

        [read] = read_manifest(document).cues

        assert read.template == CueTemplate(
            "graphics/title.setting", fake_sha256("b"), {"place": "the quay"}
        )
        assert (read.text, read.logo) == ("Hello.", None)

    def test_a_caption_has_neither(self) -> None:
        [read] = read_manifest(manifest([shot("s1", 1)], cues=[cue("c1")])).cues

        assert (read.template, read.logo) == (None, None)
