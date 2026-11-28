"""The checks of a whole plan: endpoints, prices, markers, links, inputs, repeats and order."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import cast

import pytest
from fal_contract_docs import example_files, load_example
from fal_judge_docs import person, shows
from fal_plan_docs import (
    CLIP,
    EXAMPLE_NOTES,
    FILE_URL,
    FROM_IMAGES,
    IMAGE_TO_VIDEO,
    LINK,
    MUSIC,
    PLATE,
    SOUND,
    VOICE,
    Json,
    ambience,
    bed,
    linked,
    no_media,
    parsed,
    pinned_checker,
    plan,
    plan_of,
    plate,
    problems_in,
    request,
    shipped_checker,
    shipped_estimator,
    shipped_models,
    voice,
)
from fal_plan_schema_docs import MemorySchemas, object_schema, text_field
from falkit.models import Kind
from falkit.plan_checks import PlanChecker, Review
from falkit.plan_loader import parse_plan
from falkit.plan_model import Defaults
from falkit.plan_schema import PlanSchemas
from falkit.schemas_index import SchemaDataError

EXAMPLES = example_files("generation-plan")
DENIED = "the guard denies a call it cannot price"
H3_CLIP = "minimax/h3-max/image-to-video"
NULLABLE_TEXT = {"anyOf": [{"type": "string"}, {"type": "null"}]}
# Priced by the seconds of its inputs, which nothing measures for a plan's references yet.
LIP_SYNC = "fal-ai/sync-lipsync/v2/pro"
VOICE_CLONE = "fal-ai/qwen-3-tts/clone-voice/1.7b"
# The post endpoints priced by the seconds of an input, each with the field that holds it.
BY_INPUT_SECONDS = {
    "lightricks/ltx-2.5/alpha-gen": ("video", "video_url"),
    "topaz/upscale/video/precision": ("video", "video_url"),
    "fal-ai/bytedance-upscaler/upscale/video": ("video", "video_url"),
    "fal-ai/demucs": ("sound", "audio_url"),
    "fal-ai/kling-video/ai-avatar/v2/pro": ("video", "audio_url"),
    "fal-ai/sam-audio/separate": ("sound", "audio_url"),
}
MOTION_CONTROL = "fal-ai/kling-video/v3/pro/motion-control"
TEXT_INPUT: dict[str, Json] = {
    "video": {},
    "image": {"prompt": "a pier"},
    "speech": {"text": "Good morning"},
    "music": {},
    "sound": {"prompt": "rain on a tin roof"},
}


def problems_of(*requests: Json, **changes: object) -> tuple[str, ...]:
    return problems_in(plan_of(*requests, **changes))


def refs(target: str) -> Json:
    """The fields of a clip that takes the output of `target` as its reference image."""
    return {"input": {"duration": "4", "image_urls": [f"@ref:{target}"]}, "depends_on": [target]}


def pinned_review(*requests: Json, **changes: object) -> Review:
    """The review of a plan on the schemas the plugin ships."""
    return pinned_checker().review(plan_of(*requests, **changes))


def checker_on(
    documents: Mapping[str, Mapping[str, object]], broken: Mapping[str, Exception] | None = None
) -> PlanChecker:
    """The shipped prices, with the pinned schemas of only these endpoints."""
    schemas = PlanSchemas(MemorySchemas(documents, broken))
    return PlanChecker(shipped_models(), shipped_estimator(), schemas, no_media())


def clip_document(*, marker: bool) -> dict[str, object]:
    """A closed schema of a video endpoint; fal's Seedance documents have the marker field."""
    fields = {"prompt": text_field(), "duration": text_field()}
    return object_schema(
        {**fields, **({"end_user_id": NULLABLE_TEXT} if marker else {})}, required=["prompt"]
    )


class TestContractExamples:
    @pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
    def test_a_plan_that_fits_the_contract_has_no_problem(self, path: Path) -> None:
        assert problems_in(parsed(load_example(path))) == ()

    @pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
    def test_every_request_of_an_example_fits_its_pinned_schema(self, path: Path) -> None:
        found = pinned_checker().review(parsed(load_example(path)))

        assert (found.problems, found.notes, dict(found.input_problems)) == (
            (),
            EXAMPLE_NOTES.get(path.stem, ()),
            {},
        )


class TestFaultsAgainstTheContract:
    def test_a_plan_that_breaks_the_contract_gets_the_faults_and_no_other_check(self) -> None:
        document = plan(linked("a", "ghost"), {"id": "b", "kind": "clip"})

        found = shipped_checker().check(parse_plan(document))

        assert found.problems == (
            "requests[1]/kind must be one of video, image, speech, music, sound, got 'clip'",
            "requests[1]/endpoint must be a non-empty text, got None",
            "requests[1]/input must be an object, got None",
        )
        assert (found.plan, found.notes, found.requests, found.plan_id) == (None, (), 0, None)

    def test_a_plan_that_fits_the_contract_gets_the_problems_of_the_plan(self) -> None:
        found = shipped_checker().check(parse_plan(plan(linked("a", "ghost"))))

        assert found.problems == (
            "a: depends_on names ghost, but no request has that id",
            "a: input/image_urls[0] refers to ghost, but no request has that id",
        )

    def test_a_plan_with_nothing_wrong_gets_no_problem(self) -> None:
        assert shipped_checker().check(parse_plan(plan())).problems == ()

    @pytest.mark.parametrize("given", [None, "plan.json", {"requests": []}])
    def test_what_is_no_parsed_plan_is_refused(self, given: object) -> None:
        with pytest.raises(ValueError, match="parsed must be a ParsedPlan"):
            shipped_checker().check(given)  # type: ignore[arg-type]

    @pytest.mark.parametrize("given", [None, "plan.json", {"requests": []}])
    def test_what_is_no_plan_is_refused_by_the_review(self, given: object) -> None:
        with pytest.raises(ValueError, match="plan must be a Plan"):
            shipped_checker().review(given)  # type: ignore[arg-type]

    def test_the_review_of_a_plan_names_its_id_and_counts_its_requests(self) -> None:
        found = shipped_checker().check(parse_plan(plan(plate(), voice())))

        assert (found.plan_id, found.requests) == ("demo", 2)


class TestEndpoints:
    def test_an_endpoint_without_a_price_rule_is_named_and_the_guard_denial_said(self) -> None:
        found = problems_of(request(endpoint="vendor/model"))

        assert found == (f"clip: no price rule for the endpoint 'vendor/model'; {DENIED}",)

    def test_a_sound_longer_than_one_call_makes_is_refused_by_its_price_and_its_schema(
        self,
    ) -> None:
        found = pinned_review(ambience(input={"prompt": "rain", "seconds_total": 191}))

        assert found.problems == (
            "ambience: seconds_total asks for 191 s, more than the 190 s this endpoint makes "
            f"in one call; {DENIED}",
            "ambience: input/seconds_total must be at most 190, got 191",
        )

    def test_an_endpoint_of_another_kind_than_the_request_names_both(self) -> None:
        found = problems_of(plate(kind="video"))

        assert found == (
            "plate: the endpoint google/nano-banana-2.1 makes image, "
            "but the kind of the request is video",
        )

    def test_a_request_with_the_wrong_kind_is_not_checked_further(self) -> None:
        found = problems_of(voice(kind="image", links={"shot_id": "s01"}, expect={"fps": 24}))

        assert found == (
            f"voice: the endpoint {VOICE} makes speech, but the kind of the request is image",
        )

    @pytest.mark.parametrize(
        "endpoint",
        [
            name
            for name in shipped_models().endpoints()
            if name not in (LIP_SYNC, VOICE_CLONE, *BY_INPUT_SECONDS)
            and shipped_models().model_for(name).pricing != "motion_control"
            and shipped_models().model_for(name).kind != "mesh"
        ],
    )
    def test_every_endpoint_of_the_models_data_is_accepted_with_its_own_kind(
        self, endpoint: str
    ) -> None:
        kind = cast(Kind, shipped_models().model_for(endpoint).kind)
        body = request(kind=kind, endpoint=endpoint, input=TEXT_INPUT[kind])

        assert problems_of(body) == ()

    def test_a_motion_control_request_with_a_reference_of_unmeasured_length_is_accepted(
        self,
    ) -> None:
        fields = {
            "image_url": "https://v3.fal.media/files/me.png",
            "video_url": "https://v3.fal.media/files/dance.mp4",
            "character_orientation": "image",
        }

        assert problems_of(request(endpoint=MOTION_CONTROL, input=fields)) == ()

    @pytest.mark.parametrize("endpoint", sorted(BY_INPUT_SECONDS))
    def test_a_post_endpoint_priced_by_an_input_is_refused_until_its_length_is_measured(
        self, endpoint: str
    ) -> None:
        kind, field = BY_INPUT_SECONDS[endpoint]
        fields = {field: "https://v3.fal.media/files/input", "prompt": "piano"}

        found = problems_of(request(kind=kind, endpoint=endpoint, input=fields))

        assert len(found) == 1
        assert "not known beforehand" in found[0]
        assert found[0].endswith(DENIED)

    def test_a_voice_clone_of_unmeasured_audio_is_accepted_at_the_longest_reference(self) -> None:
        reference = {"audio_url": "https://v3.fal.media/files/me.wav"}
        body = request(kind="speech", endpoint=VOICE_CLONE, input=reference)

        assert problems_of(body) == ()

    def test_a_voice_clone_without_audio_is_refused(self) -> None:
        body = request(kind="speech", endpoint=VOICE_CLONE, input=TEXT_INPUT["speech"])

        assert problems_of(body) == (
            f"clip: the request has no audio_url, so no reference to price; {DENIED}",
        )

    def test_a_lip_sync_request_is_refused_while_the_lengths_of_its_inputs_are_unknown(
        self,
    ) -> None:
        links = {"video_url": FILE_URL, "audio_url": "https://v3.fal.media/files/line.wav"}
        body = request(endpoint=LIP_SYNC, input=links)

        assert problems_of(body) == (
            "clip: the length of the video at video_url is not known beforehand, and the vendor "
            f"states no longest video to count instead; {DENIED}",
        )


class TestPrices:
    @pytest.mark.parametrize(
        ("body", "reason"),
        [
            (
                request(input={"resolution": "8k"}),
                "clip: resolution '8k' has no price; the priced ones are 480p, 720p, 1080p",
            ),
            (
                request(input={"duration": "forever"}),
                "clip: duration must be a whole number from 1 to 1000000, got 'forever'",
            ),
            (
                voice(input={}),
                "voice: the request has neither text nor inputs[].text to count",
            ),
            (
                voice(input={"text": "x" * 20000}),
                "voice: the request has 20000 characters, more than the 5000 "
                "this endpoint takes in one call",
            ),
            (
                bed(input={"music_length_ms": 99999999}),
                "bed: music_length_ms must be a whole number from 1 to 1000000, got 99999999",
            ),
        ],
        ids=["resolution", "duration", "no text", "too much text", "music length"],
    )
    def test_an_input_that_no_rule_can_price_is_named_with_its_reason(
        self, body: Json, reason: str
    ) -> None:
        assert problems_of(body) == (f"{reason}; {DENIED}",)

    def test_a_default_of_the_plan_reaches_the_price_of_a_video_request(self) -> None:
        found = problems_of(request(), defaults={"resolution": "4k"})

        assert found == (
            f"clip: resolution '4k' has no price; the priced ones are 480p, 720p, 1080p; {DENIED}",
        )

    def test_a_default_of_the_plan_does_not_reach_an_image_request(self) -> None:
        assert problems_of(plate(), defaults={"resolution": "4k"}) == ()

    def test_references_are_priced_as_written(self) -> None:
        assert problems_of(plate(), request(endpoint=FROM_IMAGES, **refs("plate"))) == ()

    def test_the_prices_of_all_requests_are_checked_in_file_order(self) -> None:
        found = problems_of(voice(input={}), plate(), request(input={"resolution": "8k"}))

        assert [line.split(":")[0] for line in found] == ["voice", "clip"]


class TestMarker:
    @pytest.mark.parametrize("endpoint", [CLIP, FROM_IMAGES])
    def test_a_seedance_input_that_sets_the_marker_itself_is_refused(self, endpoint: str) -> None:
        found = problems_of(request(endpoint=endpoint, input={"end_user_id": "me"}))

        assert found == (
            "clip: input/end_user_id is set, but falkit sets it "
            "from the id and the take of the request",
        )

    def test_an_endpoint_without_a_marker_may_have_the_field_as_its_own(self) -> None:
        assert problems_of(plate(input={"prompt": "x", "end_user_id": "me"})) == ()

    def test_the_longest_id_that_leaves_room_for_the_take_is_fine(self) -> None:
        assert problems_of(request(id="x" * 109)) == ()

    def test_a_longer_id_leaves_no_room_for_the_take(self) -> None:
        found = problems_of(request(id="x" * 110))

        assert found == (
            f"{'x' * 110}: the id is longer than 109 characters, "
            "which leaves no room for the take in the marker",
        )

    def test_an_episode_of_a_series_leaves_room_for_its_hash_in_the_marker(self) -> None:
        tide = {"series_id": "tide", "bible": "../series/bible.json"}

        def found(length: int) -> tuple[str, ...]:
            return problems_of(request(id="x" * length), series=tide)

        assert found(109) == ()
        assert found(110) == (
            f"{'x' * 110}: the id is longer than 109 characters, "
            "which leaves no room for the take in the marker",
        )

    def test_an_endpoint_without_a_marker_takes_the_longest_id(self) -> None:
        assert problems_of(plate(id="x" * 128)) == ()

    def test_the_rules_of_the_marker_follow_the_schema_not_the_price_rule(self) -> None:
        marked = object_schema({"prompt": text_field(), "end_user_id": NULLABLE_TEXT})
        body = plate(id="x" * 110, input={"prompt": "a pier", "end_user_id": "me"})

        found = checker_on({PLATE: marked}).review(plan_of(body)).problems

        assert found == (
            f"{'x' * 110}: input/end_user_id is set, but falkit sets it "
            "from the id and the take of the request",
            f"{'x' * 110}: the id is longer than 109 characters, "
            "which leaves no room for the take in the marker",
        )

    def test_a_seedance_endpoint_whose_schema_lacks_the_field_has_no_marker_rules(self) -> None:
        checker = checker_on({CLIP: clip_document(marker=False)})

        assert checker.review(plan_of(request(id="x" * 110, input={"prompt": "a"}))).problems == ()

    def test_a_field_the_schema_does_not_have_is_left_to_the_input_check(self) -> None:
        checker = checker_on({CLIP: clip_document(marker=False)})

        found = checker.review(plan_of(request(input={"prompt": "a", "end_user_id": "me"})))

        assert found.problems == (
            "clip: input/end_user_id is not a field of bytedance/seedance-2.5/text-to-video",
        )

    @pytest.mark.parametrize(
        ("marker", "repeats"),
        [
            (True, ()),
            (
                False,
                (
                    "t2: the endpoint and input are those of t1, so the ledger "
                    "could not tell the two requests apart; change one of the inputs",
                ),
            ),
        ],
        ids=["the schema has the field", "the schema lacks it"],
    )
    def test_the_marker_tells_two_requests_apart_only_where_the_schema_has_the_field(
        self, marker: bool, repeats: tuple[str, ...]
    ) -> None:
        checker = checker_on({CLIP: clip_document(marker=marker)})
        twins = [request(id="t1", input={"prompt": "a"}), request(id="t2", input={"prompt": "a"})]

        assert checker.review(plan_of(*twins)).problems == repeats


class TestSeedMarker:
    """An endpoint with a whole-number seed and no end_user_id has its takes marked by the seed."""

    SEEDED = object_schema({"prompt": text_field(), "seed": {"type": "integer"}})

    def review(self, *requests: Json) -> tuple[str, ...]:
        return checker_on({PLATE: self.SEEDED}).review(plan_of(*requests)).problems

    def test_a_seed_the_author_wrote_is_refused(self) -> None:
        assert self.review(plate(input={"prompt": "a pier", "seed": 42})) == (
            "plate: input/seed is set, but falkit sets it from the id and the take of the "
            "request, as the endpoint has no end_user_id to mark it by",
        )

    def test_the_id_must_leave_room_for_the_take(self) -> None:
        assert self.review(plate(id="x" * 110)) == (
            f"{'x' * 110}: the id is longer than 109 characters, "
            "which leaves no room for the take in the marker",
        )

    def test_two_requests_with_one_input_differ_by_their_seed(self) -> None:
        assert self.review(plate(id="p1"), plate(id="p2")) == ()

    def test_a_seed_that_is_no_whole_number_marks_nothing_and_stays_the_authors(self) -> None:
        loose = object_schema({"prompt": text_field(), "seed": {"type": "number"}})
        body = plate(input={"prompt": "a pier", "seed": 4.5})

        assert checker_on({PLATE: loose}).review(plan_of(body)).problems == ()

    def test_the_shipped_plate_and_h3_schemas_refuse_a_written_seed(self) -> None:
        shot = request(
            id="shot",
            endpoint=H3_CLIP,
            input={"image_url": LINK, "prompt": "waves", "seed": 7},
        )
        found = pinned_review(plate(input={"prompt": "a pier", "seed": 7}), shot).problems

        assert [line.split(":")[0] for line in found if "input/seed is set" in line] == [
            "plate",
            "shot",
        ]


class TestShotLinks:
    @pytest.mark.parametrize(
        ("body", "kind"),
        [(plate(), "image"), (voice(), "speech"), (bed(), "music")],
        ids=["image", "speech", "music"],
    )
    def test_only_a_video_request_may_name_a_shot(self, body: Json, kind: str) -> None:
        found = problems_of(body | {"links": {"shot_id": "s01"}})

        assert found == (
            f"{body['id']}: links.shot_id is set, but only a video request makes a take of a shot",
        )

    def test_a_video_request_names_its_shot(self) -> None:
        assert problems_of(request(links={"shot_id": "s01", "asset_id": "a1"})) == ()

    @pytest.mark.parametrize(
        "links",
        [{"asset_id": "a1"}, {"narration_id": "n1"}, {"cue_id": "c1"}],
    )
    def test_the_other_links_belong_to_any_kind(self, links: Json) -> None:
        assert problems_of(plate(links=links), voice(links=links), bed(links=links)) == ()


class TestPromises:
    def test_a_promise_the_input_contradicts_is_reported_with_the_other_problems(self) -> None:
        found = problems_of(request(expect={"duration_s": 9}, input={"duration": "4"}))

        assert found == ("clip: expect/duration_s is 9, but duration asks for 4 s",)

    def test_a_default_of_the_plan_is_what_a_promise_is_held_against(self) -> None:
        found = problems_of(request(expect={"has_audio": True}), defaults={"generate_audio": False})

        assert found == ("clip: expect/has_audio is true, but generate_audio is false",)

    def test_a_kind_that_cannot_keep_a_promise_is_reported(self) -> None:
        found = problems_of(plate(expect={"duration_s": 4}))

        assert found == ("plate: expect/duration_s is 4, but an image has no length",)


class TestInputs:
    def test_a_misspelt_field_is_a_problem_that_names_the_closest_real_one(self) -> None:
        found = pinned_review(request(input={"prompt": "a pier", "aspect_raito": "9:16"}))

        assert found.problems == (
            "clip: input/aspect_raito is not a field of bytedance/seedance-2.5/text-to-video; "
            "did you mean 'aspect_ratio'?",
        )

    @pytest.mark.parametrize(
        ("body", "line"),
        [
            (
                request(input={"prompt": "a pier", "aspect_ratio": "5:4"}),
                'clip: input/aspect_ratio must be one of "auto", "21:9", "16:9", "4:3", '
                '"1:1", "3:4", "9:16", got "5:4"',
            ),
            (request(input={"duration": "4"}), "clip: input/prompt is required, but missing"),
            (request(input={"prompt": 5}), "clip: input/prompt must be a string, got 5"),
            (
                request(
                    endpoint=IMAGE_TO_VIDEO,
                    input={"image_url": "https://v3.fal.media/files/p.png", "aspect_ratio": "9:16"},
                ),
                'clip: input/aspect_ratio must be "auto", got "9:16"',
            ),
        ],
        ids=["a value not allowed", "a field missing", "the wrong type", "a ratio set by hand"],
    )
    def test_each_problem_comes_with_the_request_and_the_path_of_the_field(
        self, body: Json, line: str
    ) -> None:
        assert pinned_review(body).problems == (line,)

    def test_a_reference_in_a_url_field_is_no_problem(self) -> None:
        found = pinned_review(plate(), request(id="shot", endpoint=FROM_IMAGES, **refs("plate")))

        assert found.problems == ()

    def test_every_problem_of_a_request_is_listed_in_the_order_the_input_check_finds_them(
        self,
    ) -> None:
        found = pinned_review(request(input={"prompt": 5, "aspect_raito": "x", "duration": "4"}))

        assert found.problems == (
            "clip: input/prompt must be a string, got 5",
            "clip: input/aspect_raito is not a field of bytedance/seedance-2.5/text-to-video; "
            "did you mean 'aspect_ratio'?",
        )

    def test_the_input_problems_of_a_request_follow_its_other_problems(self) -> None:
        found = pinned_review(voice(input={}), request(id="c", input={"duration": "4"}))

        assert found.problems == (
            f"voice: the request has neither text nor inputs[].text to count; {DENIED}",
            "voice: input/text is required, but missing",
            "c: input/prompt is required, but missing",
        )

    def test_the_review_keeps_the_input_problems_by_request(self) -> None:
        found = pinned_review(
            plate(), request(id="c", input={"duration": "4"}), voice(input={}), bed()
        )

        assert dict(found.input_problems) == {
            "c": ("input/prompt is required, but missing",),
            "voice": ("input/text is required, but missing",),
        }

    def test_a_request_with_other_problems_only_has_no_input_problems(self) -> None:
        found = pinned_review(plate(links={"shot_id": "s01"}))

        assert (len(found.problems), dict(found.input_problems)) == (1, {})

    def test_the_plan_problems_are_those_that_are_not_about_one_input(self) -> None:
        unpriced = request(id="u", endpoint="vendor/model")

        found = pinned_review(voice(input={}), unpriced, request(id="c", input={"duration": "4"}))

        assert found.plan_problems == (
            f"voice: the request has neither text nor inputs[].text to count; {DENIED}",
            f"u: no price rule for the endpoint 'vendor/model'; {DENIED}",
        )
        assert len(found.problems) == 4

    def test_a_plan_with_only_input_problems_has_no_plan_problem(self) -> None:
        found = pinned_review(plate(), request(id="c", input={"duration": "4"}))

        assert (len(found.problems), found.plan_problems) == (1, ())

    def test_the_faults_against_the_contract_are_all_plan_problems(self) -> None:
        found = shipped_checker().check(parse_plan(plan({"id": "b", "kind": "clip"})))

        assert found.plan_problems == found.problems != ()

    @pytest.mark.parametrize(
        "requests",
        [
            [linked("p0", "ghost", by="depends_on")],
            [request(id="c", endpoint="vendor/model")],
            [request(id="c", endpoint=PLATE)],
            [request(input={"end_user_id": "me"})],
            [plate(links={"shot_id": "s01"})],
            [request(expect={"duration_s": 9}, input={"duration": "4"})],
            [plate(id="p1"), plate(id="p2")],
        ],
        ids=["order", "no price rule", "wrong kind", "marker", "link", "promise", "repeat"],
    )
    def test_every_other_kind_of_problem_stops_all_the_requests(self, requests: list[Json]) -> None:
        found = shipped_checker().review(plan_of(*requests))

        assert found.problems != ()
        assert found.plan_problems == found.problems
        assert dict(found.input_problems) == {}

    def test_the_problems_are_the_plan_problems_and_the_input_problems_of_the_requests(
        self,
    ) -> None:
        found = pinned_review(
            plate(),
            plate(id="again"),
            voice(input={}),
            request(id="u", endpoint="vendor/model"),
            request(id="c", input={"duration": "4"}),
        )

        listed = Counter(
            f"{step_id}: {problem}"
            for step_id, items in found.input_problems.items()
            for problem in items
        )
        assert found.plan_problems != ()
        assert listed
        assert Counter(found.problems) == Counter(found.plan_problems) + listed


ONE_TAKE = "One continuous take."
LOCKED = "The camera is locked off."
SAID = '"Keep the lamp lit."'
KEPT = f"Mara at the window. {ONE_TAKE} {LOCKED} She says {SAID}"


def literal_clip(prompt: str | None, *literals: str, step_id: str = "clip") -> Json:
    """A clip whose context lists the sentences its prompt must keep."""
    fields: Json = {"duration": "4"} if prompt is None else {"duration": "4", "prompt": prompt}
    return request(id=step_id, input=fields, context={"prompt_literals": list(literals)})


H3_REFERENCES = "minimax/h3-max/reference-to-video"
MARAS_LINE = "@ref:line1"


def line(step_id: str, speaker: str) -> Json:
    """A voice line of the plan, spoken in the voice of `speaker`."""
    return voice(id=step_id, input={"text": "Good morning", "voice": speaker})


def speaking_take(*sounds: object, **mara: object) -> Json:
    """An H3 Max take from a reference picture with audio references, Mara in it saying a line."""
    said: Json = {"speaks": True, "voice": MARAS_LINE} | mara
    # None leaves the field out, as a package does for a person with no line.
    said = {key: value for key, value in said.items() if value is not None}
    return request(
        id="take",
        endpoint=H3_REFERENCES,
        input={
            "prompt": "Image 1 says good morning",
            "prompt_expansion_mode": "balanced",
            "duration": 5,
            "reference_image_urls": [LINK],
            "reference_audio_urls": list(sounds),
        },
        depends_on=["line1", "line2", "line3", "bed"],
        shows=shows(people=[person("Mara", **said)]),
    )


class TestAudioReferences:
    def audio_problems(self, take: Json) -> tuple[str, ...]:
        lines = (line("line1", "Rachel"), line("line2", "Rachel"), line("line3", "Adam"))
        found = pinned_review(*lines, bed(), take).input_problems.get("take", ())
        return tuple(each for each in found if "reference_audio_urls" in each)

    def test_the_voice_of_a_person_shown_speaking_is_no_problem(self) -> None:
        assert self.audio_problems(speaking_take(MARAS_LINE)) == ()

    def test_another_line_spoken_in_that_voice_is_no_problem(self) -> None:
        # The line of the shot first, then the person's voice as a sample of its timbre.
        assert self.audio_problems(speaking_take("@ref:line2", MARAS_LINE)) == ()

    @pytest.mark.parametrize(
        ("take", "stray"),
        [
            (speaking_take(MARAS_LINE, "@ref:bed"), (1, '"@ref:bed"')),
            (speaking_take("@ref:line3"), (0, '"@ref:line3"')),
            (speaking_take(MARAS_LINE, speaks=False), (0, '"@ref:line1"')),
            (speaking_take("@ref:line2", voice=None), (0, '"@ref:line2"')),
            (speaking_take(5), (0, "5")),
        ],
        ids=[
            "a music bed",
            "a line in another voice",
            "a person who does not speak",
            "a speaker with no voice",
            "no text",
        ],
    )
    def test_any_other_sound_is_refused_by_its_place_in_the_list(
        self, take: Json, stray: tuple[int, str]
    ) -> None:
        index, shown = stray

        assert (
            f"input/reference_audio_urls[{index}] holds {shown}, which is the voice of no person "
            "the request shows speaking; an audio reference carries only the `voice` of a person "
            "in shows.people with speaks true, or another line of the plan spoken in it"
        ) in self.audio_problems(take)

    def test_a_request_without_people_shown_takes_no_audio_reference(self) -> None:
        take = speaking_take(MARAS_LINE)
        del take["shows"]

        assert len(self.audio_problems(take)) == 1


class TestPromptLiterals:
    def test_a_prompt_that_keeps_every_literal_has_no_problem(self) -> None:
        assert problems_of(literal_clip(KEPT, ONE_TAKE, LOCKED, SAID)) == ()

    def test_a_lost_literal_refuses_that_request_alone_and_names_the_sentence(self) -> None:
        review = pinned_review(
            literal_clip(KEPT.replace(f" {LOCKED}", ""), ONE_TAKE, LOCKED, SAID),
            literal_clip(KEPT, ONE_TAKE, step_id="other"),
        )

        assert review.problems == (
            "clip: input/prompt no longer holds 'The camera is locked off.' of "
            "context.prompt_literals; the prompt must keep each of them word for word, "
            "so put it back or export the request again",
        )
        assert list(review.input_problems) == ["clip"]
        assert review.plan_problems == ()

    def test_a_spoken_line_that_lost_its_quotes_is_lost(self) -> None:
        found = problems_of(literal_clip(KEPT.replace(SAID, SAID.strip('"')), SAID))

        assert len(found) == 1
        assert "no longer holds '\"Keep the lamp lit.\"'" in found[0]

    def test_more_than_three_lost_are_counted_after_the_first_three(self) -> None:
        literals = ("A one.", "A two.", "A three.", "A four.")

        [found] = problems_of(literal_clip("Waves.", *literals))

        assert "'A one.', 'A two.', 'A three.' and 1 more of context.prompt_literals" in found

    def test_a_request_without_a_prompt_has_lost_them_all(self) -> None:
        [found] = problems_of(literal_clip(None, ONE_TAKE), plate())

        assert found.startswith("clip: input/prompt no longer holds 'One continuous take.'")

    def test_a_request_without_literals_is_not_asked_about_them(self) -> None:
        assert problems_of(request(input={"duration": "4", "prompt": "waves"})) == ()


class TestDefaultsOfThePlan:
    def test_a_default_the_endpoint_does_not_allow_is_a_note_and_no_problem(self) -> None:
        shot = request(
            id="shot",
            endpoint=IMAGE_TO_VIDEO,
            input={"image_url": "@ref:plate", "prompt": "waves"},
            depends_on=["plate"],
        )
        wide = request(id="wide", input={"prompt": "a harbour"})

        found = pinned_review(plate(), shot, wide, defaults={"aspect_ratio": "9:16"})

        assert found.problems == ()
        assert found.notes == (
            'shot: the plan default aspect_ratio "9:16" is left out; '
            'bytedance/seedance-2.5/image-to-video allows only "auto"',
        )

    def test_the_review_holds_the_plan_as_it_will_be_sent_with_the_defaults_in_place(self) -> None:
        shot = request(
            id="shot",
            endpoint=IMAGE_TO_VIDEO,
            input={"image_url": "@ref:plate", "prompt": "waves"},
            depends_on=["plate"],
        )
        wide = request(id="wide", input={"prompt": "a harbour"})

        found = pinned_review(plate(), shot, wide, defaults={"aspect_ratio": "9:16"})

        assert found.plan is not None
        assert found.plan.defaults == Defaults()
        assert {step.id: dict(step.input) for step in found.plan.steps} == {
            "plate": {"prompt": "a pier at dawn"},
            "shot": {"image_url": "@ref:plate", "prompt": "waves"},
            "wide": {"prompt": "a harbour", "aspect_ratio": "9:16"},
        }

    def test_a_value_the_request_sets_itself_is_judged_as_a_problem_not_replaced(self) -> None:
        body = request(
            endpoint=IMAGE_TO_VIDEO,
            input={"image_url": "https://v3.fal.media/files/p.png", "aspect_ratio": "9:16"},
        )

        found = pinned_review(body, defaults={"aspect_ratio": "auto"})

        assert found.problems == ('clip: input/aspect_ratio must be "auto", got "9:16"',)
        assert found.notes == ()

    def test_a_plan_without_defaults_has_no_note(self) -> None:
        assert pinned_review(request(input={"prompt": "a harbour"})).notes == ()


class TestEndpointsWithoutASchema:
    @pytest.mark.parametrize(
        ("broken", "said"),
        [
            ({}, "no schema is pinned for 'google/nano-banana-2.1'"),
            ({PLATE: SchemaDataError("the pinned file is damaged")}, "the pinned file is damaged"),
        ],
        ids=["not pinned", "damaged"],
    )
    def test_an_input_nobody_can_check_is_a_problem(
        self, broken: Mapping[str, Exception], said: str
    ) -> None:
        found = checker_on({}, broken).review(plan_of(plate()))

        assert found.problems == (f"plate: {said}; the input cannot be checked",)
        assert dict(found.input_problems) == {"plate": (f"{said}; the input cannot be checked",)}

    def test_the_other_checks_still_run_for_it(self) -> None:
        found = checker_on({}).review(plan_of(voice(input={}), linked("a", "ghost")))

        assert [line.split(";")[0] for line in found.problems] == [
            "a: depends_on names ghost, but no request has that id",
            "a: input/image_urls[0] refers to ghost, but no request has that id",
            "voice: the request has neither text nor inputs[].text to count",
            "voice: no schema is pinned for 'fal-ai/elevenlabs/tts/eleven-v3'",
            "a: no schema is pinned for 'google/nano-banana-2.1'",
        ]

    def test_it_takes_neither_the_marker_nor_a_default(self) -> None:
        body = request(input={"prompt": "a", "end_user_id": "me"})

        found = checker_on({}).review(plan_of(body, defaults={"resolution": "720p"}))

        assert found.plan is not None
        assert dict(found.plan.steps[0].input) == {"prompt": "a", "end_user_id": "me"}
        assert found.notes == ()
        assert len(found.problems) == 1

    def test_an_endpoint_the_price_data_does_not_know_is_not_checked_against_a_schema(self) -> None:
        found = checker_on({}).review(plan_of(request(endpoint="vendor/model")))

        assert found.problems == (f"clip: no price rule for the endpoint 'vendor/model'; {DENIED}",)


class TestRepeats:
    def test_two_requests_with_one_endpoint_and_input_are_named_with_the_first(self) -> None:
        found = problems_of(plate(id="p1"), plate(id="p2"))

        assert found == (
            "p2: the endpoint and input are those of p1, so the ledger "
            "could not tell the two requests apart; change one of the inputs",
        )

    def test_every_later_copy_is_named_against_the_first(self) -> None:
        found = problems_of(plate(id="p1"), plate(id="p2"), plate(id="p3"))

        assert [line.split(":")[0] for line in found] == ["p2", "p3"]
        assert all("are those of p1" in line for line in found)

    def test_a_different_prompt_is_a_different_request(self) -> None:
        other = plate(id="p2", input={"prompt": "a harbour at dusk"})

        assert problems_of(plate(id="p1"), other) == ()

    def test_the_same_input_on_another_endpoint_is_a_different_request(self) -> None:
        other = plate(id="p2", endpoint="fal-ai/nano-banana-2")

        assert problems_of(plate(id="p1"), other) == ()

    def test_two_references_to_different_requests_are_different_inputs(self) -> None:
        found = problems_of(
            plate(id="p1"),
            plate(id="p2", input={"prompt": "other"}),
            request(id="c1", endpoint=FROM_IMAGES, **refs("p1")),
            request(id="c2", endpoint=FROM_IMAGES, **refs("p2")),
        )

        assert found == ()

    def test_two_seedance_requests_with_one_input_differ_by_their_marker(self) -> None:
        assert problems_of(request(id="t1"), request(id="t2")) == ()

    def test_the_defaults_of_the_plan_count_when_two_requests_are_compared(self) -> None:
        stated = request(
            id="a", kind="video", endpoint=PLATE, input={"prompt": "x", "resolution": "1K"}
        )
        left_out = request(id="b", kind="video", endpoint=PLATE, input={"prompt": "x"})

        found = problems_of(stated, left_out, defaults={"resolution": "1K"})

        assert (
            "b: the endpoint and input are those of a, so the ledger "
            "could not tell the two requests apart; change one of the inputs"
        ) in found

    def test_a_repeated_id_with_the_same_input_is_only_a_repeated_id(self) -> None:
        found = problems_of(plate(), plate())

        assert found == ("plate: the id is used by requests[0] and requests[1]",)

    def test_speech_and_music_with_one_input_are_repeats_as_well(self) -> None:
        found = problems_of(voice(id="v1"), voice(id="v2"), bed(id="m1"), bed(id="m2"))

        assert [line.split(":")[0] for line in found] == ["v2", "m2"]


class TestOrderOfTheLines:
    def test_the_order_problems_come_first_then_each_request_then_the_repeats(self) -> None:
        found = problems_of(
            plate(id="p1"),
            plate(id="p2"),
            request(id="c", endpoint="vendor/model"),
            linked("p0", "ghost", by="depends_on"),
        )

        assert found == (
            "p0: depends_on names ghost, but no request has that id",
            f"c: no price rule for the endpoint 'vendor/model'; {DENIED}",
            "p2: the endpoint and input are those of p1, so the ledger "
            "could not tell the two requests apart; change one of the inputs",
        )

    def test_the_run_is_logged_with_its_numbers(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.plan_checks"):
            problems_of(plate(id="p1"), plate(id="p2"))

        assert "plan demo checked: 2 request(s), 1 problem(s)" in caplog.messages


class TestKnownKinds:
    def test_the_fixture_inputs_cover_every_kind_of_the_models_data(self) -> None:
        kinds = {model.kind for model in shipped_models().models.values()}

        assert kinds - {"mesh"} == set(TEXT_INPUT)

    def test_a_mesh_endpoint_cannot_be_the_endpoint_of_a_plan_request(self) -> None:
        endpoint = "tripo3d/p2/image-to-3d"

        found = problems_of(request(kind="image", endpoint=endpoint, input={"image_url": "x"}))

        assert found == (
            f"clip: the endpoint {endpoint} makes mesh, but the kind of the request is image",
        )

    def test_the_constants_of_the_helpers_are_endpoints_of_the_models_data(self) -> None:
        known = set(shipped_models().endpoints())

        assert {CLIP, FROM_IMAGES, PLATE, VOICE, MUSIC, SOUND} <= known


class TestRedrawCapNote:
    def test_a_chain_over_the_cap_is_a_note_and_no_problem(self) -> None:
        body = {"prompt": "a harbour"}
        shot = request(id="shot", input=body)
        chain = [request(id=f"again{n}", redraws="shot", input=body) for n in (1, 2, 3)]

        found = pinned_review(shot, *chain)

        assert found.problems == ()
        assert [note.split(":")[0] for note in found.notes if "redraws" in note] == ["shot"]


class TestMusicChunkLines:
    V25 = "elevenlabs/music/v2.5"

    @staticmethod
    def song(text: str) -> Json:
        chunk = {"text": text, "duration_ms": 8000, "positive_styles": ["synthwave"]}
        plan = {"chunks": [chunk]}
        return bed(endpoint=TestMusicChunkLines.V25, input={"composition_plan": plan})

    def test_a_chunk_line_over_the_limit_is_named_with_its_place(self) -> None:
        review = pinned_review(self.song("[Verse 1]\nshort line\n" + "x" * 201))

        assert review.input_problems["bed"] == (
            "input/composition_plan.chunks[0].text line 3 has 201 characters, and "
            f"{self.V25} takes at most 200 in a line of a chunk",
        )

    def test_lines_of_exactly_the_limit_pass(self) -> None:
        review = pinned_review(self.song("[Verse 1]\n" + "x" * 200 + "\n" + "y" * 200))

        assert dict(review.input_problems) == {}
