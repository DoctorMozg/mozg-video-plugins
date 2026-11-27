"""What a check reads: the package, its script and the data, and what a missing piece says."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.catalog import Catalog
from dramakit.names import NameSet
from dramakit.subject import Subject, Unavailable, profile_name

MakeSubject = Callable[..., Subject]


def read(subject: Subject, attribute: str) -> object:
    return getattr(subject, attribute)


class TestProfileName:
    @pytest.mark.parametrize(
        ("ref", "name"),
        [("seedance-2.5@1", "seedance-2.5"), ("eleven_v3@12", "eleven_v3"), (None, None)],
    )
    def test_the_name_is_what_comes_before_the_revision(
        self, ref: str | None, name: str | None
    ) -> None:
        assert profile_name(ref) == name

    def test_a_reference_without_a_revision_is_its_own_name(self) -> None:
        assert profile_name("seedance-2.5") == "seedance-2.5"


class TestWhatIsThere:
    def test_the_brief_is_the_brief_of_the_package(self, make_subject: MakeSubject) -> None:
        subject = make_subject()

        assert subject.brief is subject.package.brief

    @pytest.mark.parametrize(("base", "family"), [("harbour", "social"), ("kitchen", "social")])
    def test_the_params_are_those_of_the_family_of_the_brief(
        self, make_subject: MakeSubject, shipped_catalog: Catalog, base: str, family: str
    ) -> None:
        subject = make_subject(base=base)

        assert subject.params is shipped_catalog.families.params_of(family)

    def test_the_family_changes_with_the_brief(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        subject = make_subject({"brief.family": "narrative"})

        assert subject.params is shipped_catalog.families.params_of("narrative")

    @pytest.mark.parametrize(
        ("base", "template"), [("harbour", "one-act@1"), ("kitchen", "recap@1")]
    )
    def test_the_template_is_the_one_the_brief_names(
        self, make_subject: MakeSubject, base: str, template: str
    ) -> None:
        assert make_subject(base=base).template.ref == template

    def test_the_generator_and_the_voice_are_the_profiles_the_brief_names(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject()

        assert (subject.generator.ref, subject.voice.ref) == ("seedance-2.5@1", "eleven_v3@1")

    def test_the_picture_and_music_models_are_the_profiles_the_brief_names(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject()

        assert (subject.image.ref, subject.music.ref) == (
            "nano-banana-pro@1",
            "eleven_music_v2.5@1",
        )

    def test_the_script_is_parsed_from_its_file_and_labelled_by_its_name(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject()

        assert (subject.script.source, subject.script.words) == (
            "harbour-morning.fountain",
            subject.package.script.words,
        )

    def test_another_script_can_stand_in_for_the_one_of_the_example(
        self, make_subject: MakeSubject
    ) -> None:
        assert make_subject(script="Mara waits.").script.words == 2

    def test_other_data_can_stand_in_for_the_shipped_data(
        self,
        make_subject: MakeSubject,
        make_catalog: Callable[..., Catalog],
        small_names: NameSet,
    ) -> None:
        catalog = make_catalog(names=small_names)

        assert make_subject(catalog=catalog).catalog.names is small_names


class TestFootagePackage:
    @pytest.mark.parametrize(
        ("attribute", "message"),
        [
            ("generator", "the brief names no generator profile"),
            ("image", "the brief names no image profile"),
            ("music", "the brief names no music profile"),
        ],
    )
    def test_a_footage_package_names_no_model_to_generate_pictures_or_music_with(
        self, make_subject: MakeSubject, attribute: str, message: str
    ) -> None:
        subject = make_subject(base="kitchen")

        with pytest.raises(Unavailable) as missing:
            read(subject, attribute)

        assert str(missing.value) == message

    def test_a_footage_package_still_names_the_voice_that_speaks_its_narration(
        self, make_subject: MakeSubject
    ) -> None:
        assert make_subject(base="kitchen").voice.ref == "eleven_v3@1"


class TestWhatIsMissing:
    @pytest.mark.parametrize(
        ("attribute", "edits", "message"),
        [
            (
                "generator",
                {"brief.generator_profile": None},
                "the brief names no generator profile",
            ),
            (
                "generator",
                {"brief.generator_profile": "seedance-2.5"},
                "the generator profile 'seedance-2.5' is not written as a name, @ and a revision "
                "number",
            ),
            (
                "generator",
                {"brief.generator_profile": "seedance-2.5@2"},
                "the generator profile seedance-2.5 is at revision 1, not 2",
            ),
            (
                "generator",
                {"brief.generator_profile": "other@1"},
                "there is no generator profile 'other'; the generator profiles are "
                "['h3-max@1', 'h3@1', 'seedance-2.5@1']",
            ),
            ("voice", {"brief.voice_profile": None}, "the brief names no voice profile"),
            (
                "voice",
                {"brief.voice_profile": "eleven_v3@x"},
                "the voice profile 'eleven_v3@x' is not written as a name, @ and a revision number",
            ),
            (
                "voice",
                {"brief.voice_profile": "eleven_v3@3"},
                "the voice profile eleven_v3 is at revision 1, not 3",
            ),
            (
                "voice",
                {"brief.voice_profile": "other@1"},
                "there is no voice profile 'other'; "
                "the voice profiles are ['eleven_v3@1', 'qwen3_tts@1']",
            ),
            ("image", {"brief.image_profile": None}, "the brief names no image profile"),
            (
                "image",
                {"brief.image_profile": "nano-banana-pro@x"},
                "the image profile 'nano-banana-pro@x' is not written as a name, @ and a "
                "revision number",
            ),
            (
                "image",
                {"brief.image_profile": "nano-banana-pro@3"},
                "the image profile nano-banana-pro is at revision 1, not 3",
            ),
            (
                "image",
                {"brief.image_profile": "other@1"},
                "there is no image profile 'other'; the image profiles are "
                "['nano-banana-2.1@1', 'nano-banana-pro@1']",
            ),
            ("music", {"brief.music_profile": None}, "the brief names no music profile"),
            (
                "music",
                {"brief.music_profile": "eleven_music_v2.5"},
                "the music profile 'eleven_music_v2.5' is not written as a name, @ and a "
                "revision number",
            ),
            (
                "music",
                {"brief.music_profile": "eleven_music_v2.5@2"},
                "the music profile eleven_music_v2.5 is at revision 1, not 2",
            ),
            (
                "music",
                {"brief.music_profile": "other@1"},
                "there is no music profile 'other'; the music profiles are ['eleven_music_v2.5@1']",
            ),
            (
                "template",
                {"brief.structure_template": None},
                "the brief names no structure template",
            ),
            (
                "template",
                {"brief.structure_template": "one-act"},
                "the structure template 'one-act' is not written as a name, @ and a revision "
                "number",
            ),
            (
                "template",
                {"brief.structure_template": "one-act@9"},
                "the structure template one-act@9 is not one the plugin ships",
            ),
            (
                "params",
                {"brief.family": "opera"},
                "there is no family 'opera'; the families are "
                "['narrative', 'social', 'ad', 'explainer', 'music-video']",
            ),
        ],
    )
    def test_a_piece_of_data_that_is_not_there_says_why(
        self, make_subject: MakeSubject, attribute: str, edits: dict[str, object], message: str
    ) -> None:
        subject = make_subject(edits)

        with pytest.raises(Unavailable) as missing:
            read(subject, attribute)

        assert str(missing.value) == message

    @pytest.mark.parametrize(
        "ref", ["seed ance@1", "@1", "seedance-2.5@", "seedance-2.5@1x", "a@1@2"]
    )
    def test_a_reference_that_is_not_a_name_and_a_whole_revision_is_malformed(
        self, make_subject: MakeSubject, ref: str
    ) -> None:
        subject = make_subject({"brief.generator_profile": ref})

        with pytest.raises(Unavailable) as missing:
            read(subject, "generator")

        assert str(missing.value) == (
            f"the generator profile {ref!r} is not written as a name, @ and a revision number"
        )

    def test_a_footage_brief_has_no_generator_profile_to_read(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(base="kitchen")

        with pytest.raises(Unavailable, match="names no generator profile"):
            read(subject, "generator")

    def test_a_voice_that_the_brief_names_is_read_for_a_footage_brief(
        self, make_subject: MakeSubject
    ) -> None:
        assert make_subject(base="kitchen").voice.ref == "eleven_v3@1"
