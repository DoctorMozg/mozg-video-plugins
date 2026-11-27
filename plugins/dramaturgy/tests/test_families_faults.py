"""Loading the family table: how each fault of the file is reported."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.rates import RatePack
from dramakit.rates_loader import parse_rates
from family_docs import SOURCE, Json, parameter, refused, template
from fixtures_families import style_words_json

MakeJson = Callable[[], Json]
Edit = Callable[[Json], object]


TOP_LEVEL_FAULTS = [
    pytest.param(
        lambda d: d.pop("families"), "the file is missing ['families']", id="missing families"
    ),
    pytest.param(
        lambda d: d.pop("parameters"), "the file is missing ['parameters']", id="no parameters"
    ),
    pytest.param(
        lambda d: d.pop("templates"), "the file is missing ['templates']", id="no templates"
    ),
    pytest.param(lambda d: d.pop("camera"), "the file is missing ['camera']", id="no camera"),
    pytest.param(lambda d: d.pop("faces"), "the file is missing ['faces']", id="no faces"),
    pytest.param(
        lambda d: d.update(extra=1), "the file has unknown keys ['extra']", id="unknown key"
    ),
    pytest.param(
        lambda d: d.update(families="narrative"),
        "families must be a list, got text",
        id="families text",
    ),
    pytest.param(
        lambda d: d.update(families=["narrative", 3]),
        "families[1] must be text, got a number",
        id="family number",
    ),
    pytest.param(
        lambda d: d.update(families=["narrative", "Social"]),
        "the family names are lower case words joined by dashes; got 'Social'",
        id="family spelling",
    ),
    pytest.param(
        lambda d: d.update(templates="none"), "templates must be a list, got text", id="templates"
    ),
    pytest.param(
        lambda d: d.update(parameters=[]),
        "parameters must be an object, got a list",
        id="parameters list",
    ),
]

PARAMETER_FAULTS = [
    pytest.param(
        lambda p: p.pop("dialogue_only_share"),
        "parameters is missing ['dialogue_only_share']",
        id="missing",
    ),
    pytest.param(lambda p: p.update(mood=1), "parameters has unknown keys ['mood']", id="unknown"),
    pytest.param(
        lambda p: p["runtime_s"].pop("evidence"),
        "parameters.runtime_s is missing ['evidence']",
        id="no evidence",
    ),
    pytest.param(
        lambda p: p["runtime_s"]["evidence"].clear(),
        "needs at least one evidence entry",
        id="empty evidence",
    ),
    pytest.param(
        lambda p: p["runtime_s"]["evidence"][0].update(kind="rumour"),
        "parameters.runtime_s.evidence[0].kind must be one of",
        id="evidence kind",
    ),
    pytest.param(
        lambda p: p["runtime_s"].pop("what"),
        "parameters.runtime_s is missing ['what']",
        id="no statement",
    ),
    pytest.param(
        lambda p: p["runtime_s"].update(what="two\nlines"),
        "what a data row says must be a single clean line",
        id="statement lines",
    ),
    pytest.param(
        lambda p: p["runtime_s"].pop("default"),
        "parameters.runtime_s is missing ['default']",
        id="no default",
    ),
    pytest.param(
        lambda p: p["runtime_s"].update(shots=1),
        "parameters.runtime_s has unknown keys ['shots']",
        id="unknown key",
    ),
    pytest.param(
        lambda p: p["runtime_s"]["by_family"].update(nowhere={"low": 1, "high": 2}),
        "parameters.runtime_s.by_family has unknown keys ['nowhere']",
        id="unknown family",
    ),
    pytest.param(
        lambda p: p["runtime_s"].update(default={"low": 300, "high": 30}),
        "parameters.runtime_s.default: a band cannot have its low end 300 above its high end 30",
        id="band upside down",
    ),
    pytest.param(
        lambda p: p["runtime_s"].update(default={"low": 30}),
        "parameters.runtime_s.default is missing ['high']",
        id="band without high",
    ),
    pytest.param(
        lambda p: p["runtime_s"]["by_family"].update(social="long"),
        "parameters.runtime_s.by_family.social must be an object, got text",
        id="value of a family",
    ),
    pytest.param(
        lambda p: p["hook_deadline"].update(default={}),
        "parameters.hook_deadline.default: a deadline needs seconds, a share of the runtime",
        id="empty deadline",
    ),
    pytest.param(
        lambda p: p["hook_deadline"].update(default={"share": 2}),
        "parameters.hook_deadline.default: the share of a deadline is 1 at most",
        id="deadline share",
    ),
    pytest.param(
        lambda p: p["hook_deadline"].update(default={"minutes": 1}),
        "parameters.hook_deadline.default has unknown keys ['minutes']",
        id="deadline key",
    ),
    pytest.param(
        lambda p: p["speech_band"]["default"].pop("balanced"),
        "parameters.speech_band.default is missing ['balanced']",
        id="speech band mode",
    ),
    pytest.param(
        lambda p: p["speech_band"]["default"].update(loud={"low": 1, "high": 2}),
        "parameters.speech_band.default has unknown keys ['loud']",
        id="speech band unknown mode",
    ),
    pytest.param(
        lambda p: p["speech_band"]["default"].update(balanced={"rate": "density.nowhere"}),
        "parameters.speech_band.default.balanced: there is no rate 'density.nowhere'",
        id="unknown rate",
    ),
    pytest.param(
        lambda p: p["speech_band"]["default"].update(balanced={"rate": 7}),
        "parameters.speech_band.default.balanced.rate must be text, got a number",
        id="rate id number",
    ),
    pytest.param(
        lambda p: p["speech_band"]["default"].update(balanced={"rate": "density.doctrine", "x": 1}),
        "parameters.speech_band.default.balanced has unknown keys ['x']",
        id="rate with another key",
    ),
    pytest.param(
        lambda p: p["speaker_limits"].update(default=[]),
        "parameters.speaker_limits.default: the speaker limits need at least one row",
        id="no rows",
    ),
    pytest.param(
        lambda p: p["speaker_limits"].update(
            default=[{"up_to_s": 300, "speakers": 3}, {"up_to_s": 120, "speakers": 2}]
        ),
        "parameters.speaker_limits.default: the rows of the speaker limits run from",
        id="rows out of order",
    ),
    pytest.param(
        lambda p: p["speaker_limits"].update(default=[{"up_to_s": 120, "speakers": 0}]),
        "parameters.speaker_limits.default[0]: the speakers of a limit must be a whole number",
        id="no speakers",
    ),
    pytest.param(
        lambda p: p["speaker_limits"].update(default={"up_to_s": 120}),
        "parameters.speaker_limits.default must be a list, got an object",
        id="rows object",
    ),
    pytest.param(
        lambda p: p["shot_count_generated"].update(default=[]),
        "parameters.shot_count_generated.default: a curve needs at least one point",
        id="no points",
    ),
    pytest.param(
        lambda p: p["shot_count_generated"].update(
            default=[
                {"runtime_s": 60, "low": 4, "high": 15},
                {"runtime_s": 30, "low": 2, "high": 7},
            ]
        ),
        "parameters.shot_count_generated.default: the points of a curve run from",
        id="points out of order",
    ),
    pytest.param(
        lambda p: p["shot_count_footage"]["default"][0].update(low=99),
        "parameters.shot_count_footage.default[0]: a band cannot have its low end 99 above",
        id="point band",
    ),
    pytest.param(
        lambda p: p["shot_count_footage"]["default"][0].pop("runtime_s"),
        "parameters.shot_count_footage.default[0] is missing ['runtime_s']",
        id="point runtime",
    ),
    pytest.param(
        lambda p: p["same_size_run"].update(default=2.5),
        "parameters.same_size_run.default must be a whole number, got 2.5",
        id="fractional run",
    ),
    pytest.param(
        lambda p: p["same_size_run"].update(default=0),
        "the same-size run must be a whole number, 1 or more, got 0",
        id="zero run",
    ),
    pytest.param(
        lambda p: p["close_up_run"].update(default="2"),
        "parameters.close_up_run.default must be a whole number, got text",
        id="text run",
    ),
    pytest.param(
        lambda p: p["location_changes_per_minute"].update(default="1"),
        "parameters.location_changes_per_minute.default must be a finite number, got text",
        id="text number",
    ),
    pytest.param(
        lambda p: p["location_changes_per_minute"].update(default=0),
        "the location changes per minute must be a positive number",
        id="zero changes",
    ),
    pytest.param(
        lambda p: p["dialogue_only_share"].update(
            default={"visual_first": 0.3, "balanced": 1.5, "speech_first": 1}
        ),
        "the dialogue-only share of narrative for balanced lies between 0 and 1",
        id="share above one",
    ),
    pytest.param(
        lambda p: p["dialogue_only_share"]["default"].pop("speech_first"),
        "parameters.dialogue_only_share.default is missing ['speech_first']",
        id="share mode",
    ),
    pytest.param(
        lambda p: p["dialogue_only_share"]["default"].update(balanced="most"),
        "parameters.dialogue_only_share.default.balanced must be a finite number, got text",
        id="share text",
    ),
    pytest.param(
        lambda p: p["speaker_limits"]["default"][0].update(extra=1),
        "parameters.speaker_limits.default[0] has unknown keys ['extra']",
        id="limit key",
    ),
    pytest.param(
        lambda p: p["speaker_limits"]["default"][0].pop("speakers"),
        "parameters.speaker_limits.default[0] is missing ['speakers']",
        id="limit without speakers",
    ),
    pytest.param(
        lambda p: p["speaker_limits"]["default"][0].update(up_to_s="long"),
        "parameters.speaker_limits.default[0].up_to_s must be a finite number, got text",
        id="limit runtime",
    ),
    pytest.param(
        lambda p: p["speaker_limits"]["default"][0].update(speakers="two"),
        "parameters.speaker_limits.default[0].speakers must be a whole number, got text",
        id="limit speakers text",
    ),
    pytest.param(
        lambda p: p["speaker_limits"]["default"][0].update(speakers=2.5),
        "parameters.speaker_limits.default[0].speakers must be a whole number, got 2.5",
        id="limit speakers fraction",
    ),
    pytest.param(
        lambda p: p["speaker_limits"]["default"][1].update(speakers=0),
        "parameters.speaker_limits.default[1]: the speakers of a limit must be a whole number",
        id="second limit",
    ),
    pytest.param(
        lambda p: p["shot_count_footage"]["default"][0].update(runtime_s="thirty"),
        "parameters.shot_count_footage.default[0].runtime_s must be a finite number, got text",
        id="point runtime text",
    ),
    pytest.param(
        lambda p: p["shot_count_footage"]["default"][1].update(runtime_s=-5),
        "parameters.shot_count_footage.default[1]: the runtime of a point must be a positive",
        id="point runtime negative",
    ),
]

TEMPLATE_FAULTS = [
    pytest.param(lambda t: t.pop("id"), "the template is missing ['id']", id="no id"),
    pytest.param(lambda t: t.pop("stages"), "the template is missing ['stages']", id="no stages"),
    pytest.param(lambda t: t.pop("what"), "the template is missing ['what']", id="no statement"),
    pytest.param(
        lambda t: t.pop("evidence"), "the template is missing ['evidence']", id="no evidence"
    ),
    pytest.param(
        lambda t: t["evidence"].clear(), "needs at least one evidence entry", id="empty evidence"
    ),
    pytest.param(
        lambda t: t.update(act=1), "the template has unknown keys ['act']", id="unknown key"
    ),
    pytest.param(
        lambda t: t.update(id="One"), "a template id is a lower case word", id="id spelling"
    ),
    pytest.param(
        lambda t: t.update(revision=0), "the revision of one-act must be a whole number", id="zero"
    ),
    pytest.param(
        lambda t: t.update(revision="1"), "revision must be a whole number, got text", id="text"
    ),
    pytest.param(
        lambda t: t.update(families=[]), "one-act must serve at least one family", id="no family"
    ),
    pytest.param(
        lambda t: t.update(stages=["hook"], hook_stage=None, catalyst=None),
        "one-act needs at least two stages",
        id="one stage",
    ),
    pytest.param(
        lambda t: t.update(hook_stage="nowhere"),
        "the hook stage of one-act is 'nowhere', not one of its stages",
        id="hook stage",
    ),
    pytest.param(
        lambda t: t.update(hook_stage=3), "the template.hook_stage must be text", id="hook number"
    ),
    pytest.param(
        lambda t: t["catalyst"].update(stage="nowhere"),
        "the catalyst stage of one-act is 'nowhere'",
        id="catalyst stage",
    ),
    pytest.param(
        lambda t: t["catalyst"].update(share={"low": 0.1, "high": 1.5}),
        "catalyst: the share of a placement lies between 0 and 1",
        id="catalyst share",
    ),
    pytest.param(
        lambda t: t["catalyst"].update(stage=3),
        "catalyst.stage must be text, got a number",
        id="catalyst stage number",
    ),
    pytest.param(
        lambda t: t["catalyst"].update(share={"low": 0.1}),
        "catalyst.share is missing ['high']",
        id="catalyst share high",
    ),
    pytest.param(
        lambda t: t.update(what=3), "the template.what must be text, got a number", id="what"
    ),
    pytest.param(
        lambda t: t["evidence"][0].update(kind="rumour"),
        "the template.evidence[0].kind must be one of",
        id="evidence kind",
    ),
    pytest.param(
        lambda t: t["catalyst"].pop("share"),
        "catalyst is missing ['share']",
        id="catalyst without share",
    ),
    pytest.param(
        lambda t: t.update(exposition={"stage": "nowhere", "share": {"low": 0, "high": 0.2}}),
        "the exposition stage of one-act is 'nowhere'",
        id="exposition stage",
    ),
]


class TestParseFaults:
    def test_the_top_level_must_be_an_object(self, small_pack: RatePack) -> None:
        assert refused([], small_pack) == (
            f"{SOURCE} breaks its own rules (1 problem(s)): the file must be an object, got a list"
        )

    @pytest.mark.parametrize(("edit", "fragment"), TOP_LEVEL_FAULTS)
    def test_a_fault_of_the_top_level_is_named(
        self, families_json: MakeJson, small_pack: RatePack, edit: Edit, fragment: str
    ) -> None:
        data = families_json()
        edit(data)

        assert fragment in refused(data, small_pack)

    @pytest.mark.parametrize(("edit", "fragment"), PARAMETER_FAULTS)
    def test_a_fault_of_a_parameter_is_named_with_its_place(
        self, families_json: MakeJson, small_pack: RatePack, edit: Edit, fragment: str
    ) -> None:
        data = families_json()
        edit(data["parameters"])

        assert fragment in refused(data, small_pack)

    @pytest.mark.parametrize(("edit", "fragment"), TEMPLATE_FAULTS)
    def test_a_fault_of_a_template_is_named_with_the_template(
        self, families_json: MakeJson, small_pack: RatePack, edit: Edit, fragment: str
    ) -> None:
        data = families_json()
        edit(template(data))

        message = refused(data, small_pack)

        assert fragment in message
        assert "templates[0]" in message

    def test_a_bad_family_name_does_not_make_every_override_look_stray(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = families_json()
        data["families"] = ["narrative", "Social"]

        assert "(1 problem(s))" in refused(data, small_pack)

    def test_the_template_is_named_by_place_alone_when_the_id_is_not_text(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = families_json()
        template(data, 1)["id"] = 7

        assert "templates[1]: id must be text, got a number" in refused(data, small_pack)

    def test_a_faulty_template_does_not_hide_the_good_one(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = families_json()
        template(data, 1).pop("stages")

        message = refused(data, small_pack)

        assert "templates[1] (recap)" in message
        assert "templates[0]" not in message

    def test_a_rate_that_is_a_single_value_has_no_band_to_lend(
        self, families_json: MakeJson, rates_json: MakeJson
    ) -> None:
        rates = rates_json()
        del rates["rates"][1]["low"], rates["rates"][1]["high"]
        data = families_json()
        parameter(data, "speech_band")["default"]["balanced"] = {"rate": "tempo.eleven_v3"}

        message = refused(data, parse_rates(rates, "the pack"))

        assert (
            "parameters.speech_band.default.balanced: tempo.eleven_v3 is the single value"
            in message
        )

    def test_every_faulty_part_is_reported_not_only_the_first(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = families_json()
        parameter(data, "runtime_s")["default"] = {"low": 9, "high": 1}
        parameter(data, "close_up_run")["default"] = "2"
        template(data).pop("stages")
        data["camera"].pop("sizes")

        message = refused(data, small_pack)

        assert "(4 problem(s))" in message
        assert "parameters.runtime_s.default" in message
        assert "parameters.close_up_run.default" in message
        assert "templates[0] (one-act)" in message
        assert "camera is missing ['sizes']" in message


CAMERA_FAULTS = [
    pytest.param(lambda c: c.pop("evidence"), "camera is missing ['evidence']", id="no evidence"),
    pytest.param(lambda c: c.update(lenses=1), "camera has unknown keys ['lenses']", id="unknown"),
    pytest.param(
        lambda c: c.update(sizes=[]),
        "camera: the camera vocabulary needs at least one word in sizes",
        id="no sizes",
    ),
    pytest.param(
        lambda c: c.update(angles=["eye level", "eye level"]),
        "camera: the camera angles list a word twice",
        id="doubled angle",
    ),
    pytest.param(
        lambda c: c.update(close_sizes=["tight"]),
        "camera: close_sizes ['tight'] are not all among the sizes",
        id="close size",
    ),
    pytest.param(
        lambda c: c.update(still_movements=["freeze"]),
        "camera: still_movements ['freeze'] are not all among the movements",
        id="still movement",
    ),
    pytest.param(
        lambda c: c.update(people_first_sizes=["tight"]),
        "camera: people_first_sizes ['tight'] are not all among the sizes",
        id="people first size",
    ),
    pytest.param(
        lambda c: c.pop("people_first_sizes"),
        "camera is missing ['people_first_sizes']",
        id="no people first sizes",
    ),
    pytest.param(
        lambda c: c.update(movements="static"), "camera.movements must be a list", id="text list"
    ),
]


class TestCameraFaults:
    @pytest.mark.parametrize(("edit", "fragment"), CAMERA_FAULTS)
    def test_a_fault_of_the_camera_words_is_named(
        self, families_json: MakeJson, small_pack: RatePack, edit: Edit, fragment: str
    ) -> None:
        data = families_json()
        edit(data["camera"])

        assert fragment in refused(data, small_pack)


FACES_FAULTS = [
    pytest.param(lambda f: f.pop("evidence"), "faces is missing ['evidence']", id="no evidence"),
    pytest.param(lambda f: f.update(eyes=1), "faces has unknown keys ['eyes']", id="unknown"),
    pytest.param(
        lambda f: f.update(wide_sizes=[]),
        "faces: the face words need at least one wide size",
        id="no wide size",
    ),
    pytest.param(
        lambda f: f.update(open_mouth=[]),
        "faces: the face words need at least one phrase that opens the mouth",
        id="no phrase",
    ),
    pytest.param(
        lambda f: f.update(open_mouth=["mouth open", "Mouth-Open"]),
        "faces: the phrases that open the mouth list one twice",
        id="doubled phrase",
    ),
    pytest.param(
        lambda f: f.update(wide_sizes=["panoramic"]),
        "the wide sizes ['panoramic'] are not all among the camera sizes",
        id="size outside the camera words",
    ),
    pytest.param(
        lambda f: f.update(open_mouth="mouth open"), "faces.open_mouth must be a list", id="text"
    ),
]


class TestFacesFaults:
    @pytest.mark.parametrize(("edit", "fragment"), FACES_FAULTS)
    def test_a_fault_of_the_face_words_is_named(
        self, families_json: MakeJson, small_pack: RatePack, edit: Edit, fragment: str
    ) -> None:
        data = families_json()
        edit(data["faces"])

        assert fragment in refused(data, small_pack)


STYLE_FAULTS = [
    pytest.param(
        lambda s: s.pop("colour"), "style_words is missing ['colour']", id="kind left out"
    ),
    pytest.param(
        lambda s: s.update(mood={}), "style_words has unknown keys ['mood']", id="unknown kind"
    ),
    pytest.param(
        lambda s: s["edit"].pop("evidence"),
        "style_words.edit is missing ['evidence']",
        id="no evidence",
    ),
    pytest.param(
        lambda s: s["edit"].update(words="montage"),
        "style_words.edit.words must be a list, got text",
        id="words text",
    ),
    pytest.param(
        lambda s: s["setting"].update(words=[]),
        "style_words: the setting words of a style line need at least one phrase",
        id="no words",
    ),
    pytest.param(
        lambda s: s["colour"].update(words=["teal", "Montage"]),
        "style_words: 'Montage' is listed among the edit words and again among the colour words",
        id="word of two kinds",
    ),
    pytest.param(
        lambda s: s["setting"].update(what="two\nlines"),
        "what a data row says must be a single clean line",
        id="what on two lines",
    ),
]


class TestStyleFaults:
    @pytest.mark.parametrize(("edit", "fragment"), STYLE_FAULTS)
    def test_a_fault_of_the_style_words_is_named(
        self, families_json: MakeJson, small_pack: RatePack, edit: Edit, fragment: str
    ) -> None:
        data = families_json()
        data["style_words"] = style_words_json()
        edit(data["style_words"])

        assert fragment in refused(data, small_pack)

    def test_a_style_section_that_is_not_an_object_is_refused(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = families_json()
        data["style_words"] = ["montage"]

        assert "style_words must be an object, got a list" in refused(data, small_pack)


class TestTableFaults:
    def test_a_template_for_a_family_that_is_not_listed_is_refused(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = families_json()
        template(data, 1)["families"] = ["social", "music-video"]

        assert "recap@2 serves unknown families ['music-video']" in refused(data, small_pack)

    def test_a_family_that_no_template_serves_is_refused(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = families_json()
        template(data)["families"] = ["narrative"]
        data["templates"].pop(1)

        assert "no template serves the family 'social'" in refused(data, small_pack)

    def test_a_revision_listed_twice_is_refused(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = families_json()
        template(data, 1).update(id="one-act", revision=1, families=["narrative"])

        assert "the templates list one twice" in refused(data, small_pack)

    def test_a_parameter_for_a_listed_family_only(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = families_json()
        data["families"] = ["narrative"]
        template(data)["families"] = ["narrative"]
        data["templates"].pop(1)

        assert "parameters.runtime_s.by_family has unknown keys ['social']" in refused(
            data, small_pack
        )
