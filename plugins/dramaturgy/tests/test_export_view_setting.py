"""A take staged from a view of its place names that view in its Setting line, and not the whole
place, so that it does not describe a room its picture does not show.
"""

from __future__ import annotations

from export_docs import Json, MakeSubject, adding, plan_of, request

WHOLE = "small stone harbour with a wooden pier, moored fishing boats and a narrow harbour mouth"
APRON: Json = {
    "id": "harbour-apron",
    "kind": "location view",
    "subject_id": "harbour",
    "brief": "The harbour mouth from the open water.",
    "depends_on": ["harbour-plate"],
    "source": "generate",
    "place_view": {"side": "a", "size": "medium", "angle": "eye", "faces": "the harbour mouth"},
}
STAGED_FROM_APRON: Json = {**adding("assets", APRON), "shots[1].place_view": "harbour-apron"}


def prompt_of(make_subject: MakeSubject, edits: Json) -> str:
    return str(request(plan_of(make_subject, edits), "s02")["input"]["prompt"])


def setting_of(prompt: str) -> str:
    return prompt.split("Setting: ")[1].split(". The setting comes")[0]


class TestTheSettingLine:
    def test_without_a_view_it_is_the_whole_place(self, make_subject: MakeSubject) -> None:
        assert WHOLE in prompt_of(make_subject, {})

    def test_with_a_view_it_names_what_the_view_shows_and_not_the_whole_place(
        self, make_subject: MakeSubject
    ) -> None:
        setting = setting_of(prompt_of(make_subject, STAGED_FROM_APRON))

        assert "wooden pier" not in setting
        assert "moored fishing boats" not in setting
        assert "the harbour mouth" in setting

    def test_it_says_the_size_and_the_angle_of_the_view(self, make_subject: MakeSubject) -> None:
        setting = setting_of(prompt_of(make_subject, STAGED_FROM_APRON))

        assert "medium view at eye level" in setting

    def test_the_time_and_the_light_of_the_place_stay(self, make_subject: MakeSubject) -> None:
        setting = setting_of(prompt_of(make_subject, STAGED_FROM_APRON))

        assert "dawn, low sun through thin mist" in setting

    def test_the_view_is_still_named_as_the_only_source_of_the_setting(
        self, make_subject: MakeSubject
    ) -> None:
        assert "a view of the place from the camera of this shot" in prompt_of(
            make_subject, STAGED_FROM_APRON
        )
