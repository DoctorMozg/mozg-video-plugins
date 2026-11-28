"""The plan loader: what it reads from a plan.json, and every fault it names with its place."""

from __future__ import annotations

import logging
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest
from fal_contract_docs import (
    as_list,
    as_object,
    contract_schema,
    example_files,
    load_example,
    pinned_version,
)
from fal_plan_docs import (
    ABSENT,
    FROM_IMAGES,
    Json,
    MakeFile,
    clip_from,
    parsed,
    plan,
    plate,
    request,
    write_plan,
)
from falkit.expect import Expect, Window
from falkit.plan_context import RequestContext
from falkit.plan_loader import PlanReadError, load_plan, parse_plan, read_plan
from falkit.plan_model import (
    KEYS,
    PREMISES,
    REPAIR_KINDS,
    Defaults,
    Key,
    Links,
    Plan,
    PlanSeries,
    Repair,
    RepairKind,
)
from falkit.plan_shows import RequestShows, ShownPerson, ShownPlace, ShownProp
from falkit.strict_json import StrictJsonError

VERSION = (
    "contract_version must be a 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.10, 0.11, "
    "0.12, 0.13, 0.14, 0.15, 0.16, 0.17, 0.18, 0.19 or 0.20 version such as 0.20.0, got "
)
# The first patch of every series the loader reads; a field of a later series is read in each.
EVERY_SERIES = [
    "0.1.0",
    "0.2.0",
    "0.3.0",
    "0.4.0",
    "0.5.0",
    "0.6.0",
    "0.7.0",
    "0.8.0",
    "0.9.0",
    "0.10.0",
    "0.11.0",
    "0.12.0",
    "0.13.0",
    "0.14.0",
    "0.15.0",
    "0.16.0",
    "0.17.0",
    "0.18.0",
    "0.19.0",
    "0.20.0",
]
PREMISE_WORDS = "one of reflection, one_becomes_many, strike_break, body_part_closeup"
KEY_WORDS = "one of opening, turn, ending"
ABSOLUTE = "requests[0]/out must be relative to the film folder, not an absolute path, got "
EXAMPLES = {path.stem: path for path in example_files("generation-plan")}


class TestReading:
    def test_each_request_becomes_a_step_in_file_order_with_its_place(self) -> None:
        found = parsed(plan(plate(), clip_from("plate")))

        assert [(step.index, step.id, step.kind, step.endpoint) for step in found.steps] == [
            (0, "plate", "image", "google/nano-banana-2.1"),
            (1, "shot", "video", FROM_IMAGES),
        ]
        assert found.steps[0].input == {"prompt": "a pier at dawn"}
        assert found.steps[1].input == {"duration": "4", "image_urls": ["@ref:plate"]}

    def test_a_request_with_only_the_required_fields_has_empty_optional_ones(self) -> None:
        step = parsed(plan(request())).steps[0]

        assert step.depends_on == ()
        assert step.expect == Expect()
        assert step.links == Links()
        assert (step.priority, step.est_usd) == (None, None)

    def test_every_optional_field_of_a_request_is_kept(self) -> None:
        document = plan(
            request(
                depends_on=["a", "b"],
                expect={
                    "duration_s": 4,
                    "width": 720,
                    "height": 1280,
                    "fps": 24,
                    "has_audio": True,
                },
                links={"shot_id": "s1", "asset_id": "a1", "narration_id": "n1", "cue_id": "c1"},
                priority=2,
                est_usd=1.892,
            )
        )

        step = parsed(document).steps[0]

        assert step.depends_on == ("a", "b")
        assert step.expect == Expect(4.0, 720, 1280, 24.0, True)
        assert step.links == Links("s1", "a1", "n1", "c1")
        assert (step.priority, step.est_usd) == (2, 1.892)

    def test_the_plan_level_fields_are_kept(self) -> None:
        document = plan(
            output_dir="generated",
            defaults={"resolution": "720p", "aspect_ratio": "9:16", "generate_audio": False},
        )

        found = parsed(document)

        assert (found.plan_id, found.project, found.output_dir) == ("demo", "demo", "generated")
        assert found.defaults == Defaults("720p", "9:16", False)

    def test_a_plan_without_defaults_or_output_folder_has_none(self) -> None:
        found = parsed(plan())

        assert found.output_dir is None
        assert found.defaults == Defaults()

    def test_a_defaults_object_may_be_empty(self) -> None:
        assert parsed(plan(defaults={})).defaults == Defaults()

    @pytest.mark.parametrize(
        "version",
        [
            "0.1.0",
            "0.1.7",
            "0.1.12",
            "0.2.0",
            "0.2.3",
            "0.3.0",
            "0.3.4",
            "0.4.0",
            "0.4.2",
            "0.5.0",
            "0.5.3",
            "0.6.0",
            "0.6.2",
            "0.7.0",
            "0.7.5",
            "0.8.0",
            "0.8.2",
        ],
    )
    def test_every_patch_of_the_eight_series_is_read(self, version: str) -> None:
        assert parsed(plan(contract_version=version)).plan_id == "demo"

    def test_the_version_the_shipped_schema_pins_is_read(self) -> None:
        pinned = pinned_version("generation-plan")

        assert parsed(plan(contract_version=pinned)).plan_id == "demo"

    def test_the_series_after_the_one_the_shipped_schema_pins_is_refused(self) -> None:
        major, minor, _ = pinned_version("generation-plan").split(".")

        found = parse_plan(plan(contract_version=f"{major}.{int(minor) + 1}.0"))

        assert found.plan is None
        assert found.problems[0].startswith("contract_version must be a ")

    def test_a_whole_number_written_as_a_float_counts_as_whole_for_the_priority(self) -> None:
        assert parsed(plan(request(priority=2.0))).steps[0].priority == 2

    def test_a_priority_of_zero_is_a_priority(self) -> None:
        assert parsed(plan(request(priority=0))).steps[0].priority == 0

    def test_an_est_usd_of_zero_is_a_cost_that_is_free(self) -> None:
        assert parsed(plan(request(est_usd=0))).steps[0].est_usd == 0.0

    def test_an_est_usd_given_as_a_whole_number_is_a_float(self) -> None:
        step = parsed(plan(request(est_usd=2))).steps[0]

        assert step.est_usd == 2.0
        assert isinstance(step.est_usd, float)

    def test_a_step_finds_itself_by_id_and_a_missing_id_is_none(self) -> None:
        found = parsed(plan(plate(), clip_from("plate")))

        assert found.step("shot") is found.steps[1]
        assert found.step("ghost") is None

    def test_the_first_of_two_steps_with_one_id_answers(self) -> None:
        found = parsed(plan(request(id="a"), request(id="a", endpoint=FROM_IMAGES)))

        assert found.step("a") is found.steps[0]


class TestContractExamples:
    @pytest.mark.parametrize(
        ("name", "count"), [("harbour-morning", 8), ("minimal-clip", 1), ("night-market", 13)]
    )
    def test_an_example_plan_of_the_contract_reads_without_a_fault(
        self, name: str, count: int
    ) -> None:
        parsed = parse_plan(load_example(EXAMPLES[name]))

        assert parsed.problems == ()
        assert parsed.plan is not None
        assert len(parsed.plan.steps) == count

    def test_the_night_market_plan_keeps_its_defaults_and_its_film_folder(self) -> None:
        found = parsed(load_example(EXAMPLES["night-market"]))

        assert found.defaults == Defaults("720p", "9:16", True)
        assert found.film_folder == "../../.."
        assert [step.out for step in found.steps[:3]] == [
            "media/plates",
            "media/plates",
            "media/takes/g01",
        ]

    def test_the_harbour_plan_keeps_the_links_the_priority_and_the_promise_of_a_clip(self) -> None:
        found = parsed(load_example(EXAMPLES["harbour-morning"]))
        clip = found.step("s01")

        assert clip is not None
        assert clip.links == Links(shot_id="s01")
        assert clip.expect == Expect(
            duration_s=6.0, fps=24.0, has_audio=True, window=Window(in_s=1.0, out_s=5.0)
        )
        assert (found.steps[0].priority, clip.priority) == (1, 1)

    def test_the_harbour_plan_leaves_the_defaults_to_the_requests(self) -> None:
        found = parsed(load_example(EXAMPLES["harbour-morning"]))

        assert (found.defaults, found.output_dir) == (Defaults(), None)


def in_request(**changes: object) -> Json:
    return plan(request(**changes))


def in_film(**changes: object) -> Json:
    """A plan that names a film folder, so the `out` of its request has a base."""
    return plan(request(**changes), film_folder="..")


TOP_FAULTS = [
    pytest.param([], ["the plan must be an object, got []"], id="a list for a plan"),
    pytest.param("x", ["the plan must be an object, got 'x'"], id="text for a plan"),
    pytest.param(plan(contract_version=ABSENT), [VERSION + "None"], id="no contract_version"),
    pytest.param(plan(contract_version="0.21.0"), [VERSION + "'0.21.0'"], id="the next series"),
    pytest.param(plan(contract_version="1.0.0"), [VERSION + "'1.0.0'"], id="version one"),
    pytest.param(plan(contract_version="0.1"), [VERSION + "'0.1'"], id="no patch"),
    pytest.param(plan(contract_version="0.1."), [VERSION + "'0.1.'"], id="a dot and no patch"),
    pytest.param(plan(contract_version="0.1.x"), [VERSION + "'0.1.x'"], id="a patch of letters"),
    pytest.param(plan(contract_version="0.1.0-beta"), [VERSION + "'0.1.0-beta'"], id="suffix"),
    pytest.param(plan(contract_version="0.100.0"), [VERSION + "'0.100.0'"], id="series 0.100"),
    pytest.param(plan(contract_version="0.21.0"), [VERSION + "'0.21.0'"], id="series 0.21"),
    pytest.param(plan(contract_version="0.0.1"), [VERSION + "'0.0.1'"], id="series 0.0"),
    pytest.param(plan(contract_version=0.1), [VERSION + "0.1"], id="version as number"),
    pytest.param(
        plan(plan_id=ABSENT), ["plan_id must be a non-empty text, got None"], id="no plan_id"
    ),
    pytest.param(
        plan(plan_id=""), ["plan_id must be a non-empty text, got ''"], id="empty plan_id"
    ),
    pytest.param(
        plan(project="  "), ["project must be a non-empty text, got ' '"], id="blank project"
    ),
    pytest.param(
        plan(project=ABSENT), ["project must be a non-empty text, got None"], id="no project"
    ),
    pytest.param(
        plan(output_dir=5), ["output_dir must be a non-empty text, got 5"], id="output_dir 5"
    ),
    pytest.param(
        plan(output_dir=""), ["output_dir must be a non-empty text, got ''"], id="empty folder"
    ),
    pytest.param(
        plan(film_folder=5), ["film_folder must be a non-empty text, got 5"], id="film_folder 5"
    ),
    pytest.param(
        plan(film_folder=" "),
        ["film_folder must be a non-empty text, got ' '"],
        id="blank film_folder",
    ),
    pytest.param(
        plan(request(out="media"), film_folder=""),
        ["film_folder must be a non-empty text, got ''"],
        id="an out beside an empty film_folder names that fault alone",
    ),
    pytest.param(plan(series="s"), ["series must be an object, got 's'"], id="text for a series"),
    pytest.param(
        plan(series={"series_id": "s"}),
        ["series/bible must be a non-empty text, got None"],
        id="a series with no bible",
    ),
    pytest.param(
        plan(series={"series_id": "a b", "bible": "bible.json"}),
        [
            "series/series_id must start with a letter or digit and hold only letters, digits, _ . "
            "and -, got 'a b'"
        ],
        id="a series id with a space",
    ),
    pytest.param(
        plan(series={"series_id": "s", "bible": "bible.json", "episode": 2}),
        ["series has fields the contract does not know: episode"],
        id="a series field the plan does not carry",
    ),
    pytest.param(plan(defaults=None), ["defaults must be an object, got None"], id="null"),
    pytest.param(plan(defaults=["x"]), ["defaults must be an object, got ['x']"], id="list"),
    pytest.param(
        plan(defaults={"resolution": 720}),
        ["defaults/resolution must be a non-empty text, got 720"],
        id="number resolution",
    ),
    pytest.param(
        plan(defaults={"resolution": None}),
        ["defaults/resolution must be a non-empty text, got None"],
        id="null resolution",
    ),
    pytest.param(
        plan(defaults={"aspect_ratio": ""}),
        ["defaults/aspect_ratio must be a non-empty text, got ''"],
        id="empty ratio",
    ),
    pytest.param(
        plan(defaults={"generate_audio": "yes"}),
        ["defaults/generate_audio must be true or false, got 'yes'"],
        id="audio as text",
    ),
    pytest.param(
        plan(defaults={"generate_audio": None}),
        ["defaults/generate_audio must be true or false, got None"],
        id="audio as null",
    ),
    pytest.param(
        plan(defaults={"fps": 24, "bitrate": 1}),
        ["defaults has fields the contract does not know: bitrate, fps"],
        id="unknown defaults",
    ),
    pytest.param(
        plan(requests=ABSENT), ["requests must be a list of at least one request"], id="none"
    ),
    pytest.param(
        plan(requests=[]), ["requests must be a list of at least one request"], id="empty"
    ),
    pytest.param(
        plan(requests="x"), ["requests must be a list of at least one request"], id="text"
    ),
    pytest.param(
        plan(requests={"a": 1}), ["requests must be a list of at least one request"], id="object"
    ),
    pytest.param(
        plan(extra=1, other=2),
        ["the plan has fields the contract does not know: extra, other"],
        id="unknown top fields",
    ),
]

REQUEST_FAULTS = [
    pytest.param(plan(5), ["requests[0] must be an object, got 5"], id="a number"),
    pytest.param(plan(request(), "x"), ["requests[1] must be an object, got 'x'"], id="the second"),
    pytest.param(
        in_request(id=ABSENT), ["requests[0]/id must be a non-empty text, got None"], id="no id"
    ),
    pytest.param(
        in_request(id="  "), ["requests[0]/id must be a non-empty text, got ' '"], id="blank id"
    ),
    pytest.param(
        in_request(id=5), ["requests[0]/id must be a non-empty text, got 5"], id="numeric id"
    ),
    pytest.param(
        in_request(id="a b"),
        [
            "requests[0]/id must start with a letter or digit and hold only letters, digits, _ . "
            "and -, got 'a b'"
        ],
        id="a space in the id",
    ),
    pytest.param(
        in_request(id="_a"),
        [
            "requests[0]/id must start with a letter or digit and hold only letters, digits, _ . "
            "and -, got '_a'"
        ],
        id="an id that starts with a mark",
    ),
    pytest.param(
        in_request(id="x" * 129),
        [f"requests[0]/id must be at most 128 characters, got '{'x' * 56}..."],
        id="an id over 128 characters",
    ),
    pytest.param(
        in_request(kind=ABSENT), ["requests[0]/kind must be a non-empty text, got None"], id="kind"
    ),
    pytest.param(
        in_request(kind="clip"),
        ["requests[0]/kind must be one of video, image, speech, music, sound, got 'clip'"],
        id="an unknown kind",
    ),
    pytest.param(
        in_request(kind="Video"),
        ["requests[0]/kind must be one of video, image, speech, music, sound, got 'Video'"],
        id="case matters",
    ),
    pytest.param(
        in_request(endpoint=ABSENT),
        ["requests[0]/endpoint must be a non-empty text, got None"],
        id="no endpoint",
    ),
    pytest.param(
        in_request(endpoint=["a"]),
        ["requests[0]/endpoint must be a non-empty text, got ['a']"],
        id="endpoint as list",
    ),
    pytest.param(
        in_request(input=ABSENT),
        ["requests[0]/input must be an object, got None"],
        id="no input",
    ),
    pytest.param(
        in_request(input=["a"]), ["requests[0]/input must be an object, got ['a']"], id="list"
    ),
    pytest.param(
        in_request(input="4 s"), ["requests[0]/input must be an object, got '4 s'"], id="text"
    ),
    pytest.param(
        in_request(depends_on="a"),
        ["requests[0]/depends_on must be a list of request ids, got 'a'"],
        id="depends_on as text",
    ),
    pytest.param(
        in_request(depends_on=["a", 5]),
        ["requests[0]/depends_on[1] must be a request id, got 5"],
        id="depends_on item as number",
    ),
    pytest.param(
        in_request(depends_on=["a b"]),
        [
            "requests[0]/depends_on[0] must start with a letter or digit and hold only letters, "
            "digits, _ . and -, got 'a b'"
        ],
        id="depends_on item with a space",
    ),
    pytest.param(
        in_request(depends_on=["a", "b", "a"]),
        ["requests[0]/depends_on lists 'a' twice"],
        id="depends_on twice",
    ),
    pytest.param(
        in_request(expect=5), ["requests[0]/expect must be an object, got 5"], id="expect"
    ),
    pytest.param(
        in_request(expect={"width": "wide"}),
        ["requests[0]/expect/width must be a whole number, 1 or more, got 'wide'"],
        id="expect width",
    ),
    pytest.param(
        in_request(expect={"size": 1}),
        ["requests[0]/expect has fields the contract does not know: size"],
        id="expect unknown",
    ),
    pytest.param(in_request(links=[]), ["requests[0]/links must be an object, got []"], id="links"),
    pytest.param(
        in_request(links={"shot_id": ""}),
        ["requests[0]/links/shot_id must be a non-empty text, got ''"],
        id="empty shot_id",
    ),
    pytest.param(
        in_request(links={"cue_id": None}),
        ["requests[0]/links/cue_id must be a non-empty text, got None"],
        id="null cue_id",
    ),
    pytest.param(
        in_request(links={"scene_id": "x"}),
        ["requests[0]/links has fields the contract does not know: scene_id"],
        id="unknown link",
    ),
    pytest.param(
        in_request(priority=-1),
        ["requests[0]/priority must be a whole number, 0 or more, got -1"],
        id="negative priority",
    ),
    pytest.param(
        in_request(priority=1.5),
        ["requests[0]/priority must be a whole number, 0 or more, got 1.5"],
        id="fractional priority",
    ),
    pytest.param(
        in_request(priority="1"),
        ["requests[0]/priority must be a whole number, 0 or more, got '1'"],
        id="priority as text",
    ),
    pytest.param(
        in_request(priority=True),
        ["requests[0]/priority must be a whole number, 0 or more, got True"],
        id="priority as flag",
    ),
    pytest.param(
        in_request(priority=None),
        ["requests[0]/priority must be a whole number, 0 or more, got None"],
        id="priority as null",
    ),
    pytest.param(
        in_request(est_usd=-0.5),
        ["requests[0]/est_usd must be a number, 0 or more, got -0.5"],
        id="negative est_usd",
    ),
    pytest.param(
        in_request(est_usd="1"),
        ["requests[0]/est_usd must be a number, 0 or more, got '1'"],
        id="est_usd as text",
    ),
    pytest.param(
        in_request(est_usd=False),
        ["requests[0]/est_usd must be a number, 0 or more, got False"],
        id="est_usd as flag",
    ),
    pytest.param(
        in_request(est_usd=None),
        ["requests[0]/est_usd must be a number, 0 or more, got None"],
        id="est_usd as null",
    ),
    pytest.param(
        in_request(out="media/plates"),
        ["requests[0]/out needs film_folder: it counts from the folder of the film"],
        id="an out with no film folder",
    ),
    pytest.param(
        plan(request(id="a", out="x"), request(id="b"), request(id="c", out="y")),
        [
            "requests[0]/out needs film_folder: it counts from the folder of the film",
            "requests[2]/out needs film_folder: it counts from the folder of the film",
        ],
        id="every out with no film folder",
    ),
    pytest.param(
        in_film(out="/media/plates"),
        [ABSOLUTE + "'/media/plates'"],
        id="an absolute out",
    ),
    pytest.param(
        in_film(out="C:\\media"),
        [ABSOLUTE + "'C:\\\\media'"],
        id="an out with a drive",
    ),
    pytest.param(
        in_film(out="\\media"),
        [ABSOLUTE + "'\\\\media'"],
        id="an out rooted with a backslash",
    ),
    pytest.param(
        in_film(out=".."),
        ["requests[0]/out must stay inside the film folder: no '..' part, got '..'"],
        id="an out that is the parent",
    ),
    pytest.param(
        in_film(out="media/../../x"),
        ["requests[0]/out must stay inside the film folder: no '..' part, got 'media/../../x'"],
        id="an out that climbs out in the middle",
    ),
    pytest.param(
        in_film(out="media\\..\\x"),
        ["requests[0]/out must stay inside the film folder: no '..' part, got 'media\\\\..\\\\x'"],
        id="an out that climbs out with backslashes",
    ),
    pytest.param(
        in_film(out=""), ["requests[0]/out must be a non-empty text, got ''"], id="an empty out"
    ),
    pytest.param(
        in_film(out=3), ["requests[0]/out must be a non-empty text, got 3"], id="an out as number"
    ),
    pytest.param(
        in_request(depend_on=["a"]),
        ["requests[0] has fields the contract does not know: depend_on"],
        id="a mistyped depends_on",
    ),
]


class TestFaults:
    @pytest.mark.parametrize(("document", "problems"), TOP_FAULTS)
    def test_a_plan_that_breaks_its_contract_is_named_with_the_place(
        self, document: object, problems: list[str]
    ) -> None:
        assert list(parse_plan(document).problems) == problems

    @pytest.mark.parametrize(("document", "problems"), REQUEST_FAULTS)
    def test_a_request_that_breaks_its_contract_is_named_with_the_place(
        self, document: object, problems: list[str]
    ) -> None:
        assert list(parse_plan(document).problems) == problems

    def test_a_plan_with_a_fault_has_no_plan(self) -> None:
        parsed = parse_plan(in_request(kind="clip"))

        assert parsed.plan is None
        assert len(parsed.problems) == 1

    def test_every_fault_of_every_request_is_listed_in_file_order(self) -> None:
        document = plan(
            request(id="a", kind="clip", est_usd=-1),
            request(id="b"),
            request(id=ABSENT, input=5),
            contract_version="2",
            extra=1,
        )

        assert parse_plan(document).problems == (
            f"{VERSION}'2'",
            "requests[0]/kind must be one of video, image, speech, music, sound, got 'clip'",
            "requests[0]/est_usd must be a number, 0 or more, got -1",
            "requests[2]/id must be a non-empty text, got None",
            "requests[2]/input must be an object, got 5",
            "the plan has fields the contract does not know: extra",
        )

    def test_a_request_with_no_id_does_not_stop_the_check_of_the_next_one(self) -> None:
        document = plan(request(id=ABSENT), request(id="b", endpoint=ABSENT))

        assert parse_plan(document).problems == (
            "requests[0]/id must be a non-empty text, got None",
            "requests[1]/endpoint must be a non-empty text, got None",
        )

    def test_the_first_fault_of_a_request_is_the_id_then_kind_endpoint_and_input(self) -> None:
        document = plan({"extra": 1})

        assert parse_plan(document).problems == (
            "requests[0]/id must be a non-empty text, got None",
            "requests[0]/kind must be a non-empty text, got None",
            "requests[0]/endpoint must be a non-empty text, got None",
            "requests[0]/input must be an object, got None",
            "requests[0] has fields the contract does not know: extra",
        )

    def test_a_long_value_in_a_message_is_cut(self) -> None:
        problems = parse_plan(in_request(kind="k" * 500)).problems

        assert len(problems[0]) < 160
        assert problems[0].endswith("...")


class TestFilmFolder:
    def test_the_film_folder_and_the_out_of_a_request_are_kept(self) -> None:
        found = parsed(plan(plate(out="media/plates"), request(), film_folder="../../.."))

        assert found.film_folder == "../../.."
        assert [step.out for step in found.steps] == ["media/plates", None]

    @pytest.mark.parametrize("version", EVERY_SERIES)
    def test_a_plan_without_them_has_none_whatever_its_version(self, version: str) -> None:
        found = parsed(plan(plate(), contract_version=version))

        assert found.film_folder is None
        assert found.steps[0].out is None

    def test_a_plan_of_the_first_series_that_carries_them_is_read_as_it_says(self) -> None:
        found = parsed(plan(plate(out="media/plates"), contract_version="0.1.0", film_folder=".."))

        assert (found.film_folder, found.steps[0].out) == ("..", "media/plates")

    @pytest.mark.parametrize("out", ["media", "media/takes/s01", "./media//plates", "..."])
    def test_an_out_inside_the_film_folder_is_taken(self, out: str) -> None:
        assert parsed(in_film(out=out)).steps[0].out == out

    def test_an_absolute_film_folder_is_taken(self) -> None:
        assert parsed(plan(request(out="media"), film_folder="/films/one")).film_folder == (
            "/films/one"
        )


class TestSeries:
    def test_the_series_of_an_episode_is_kept_as_written(self) -> None:
        found = parsed(plan(series={"series_id": "tide-songs", "bible": "../series/bible.json"}))

        assert found.series == PlanSeries("tide-songs", "../series/bible.json")

    @pytest.mark.parametrize("version", EVERY_SERIES)
    def test_a_plan_without_it_stands_alone_whatever_its_version(self, version: str) -> None:
        assert parsed(plan(contract_version=version)).series is None

    def test_a_plan_of_an_earlier_series_that_carries_it_is_read_as_it_says(self) -> None:
        found = parsed(plan(contract_version="0.9.0", series={"series_id": "s", "bible": "b"}))

        assert found.series == PlanSeries("s", "b")

    def test_the_night_market_example_names_its_series_and_bible(self) -> None:
        assert parsed(load_example(EXAMPLES["night-market"])).series == PlanSeries(
            "night-markets", "../../../../../series/bible.json"
        )


FULL_CONTEXT: Json = {
    "size": "wide",
    "angle": "low angle",
    "movement": "static",
    "on_frame": True,
    "last_frame": "next_shot",
    "prompt_parts": ["start state", "action", "camera"],
    "prompt_words": 41,
    "prompt_literals": ["One continuous take.", "The camera is locked off."],
}


class TestRequestContext:
    def test_a_request_that_carries_none_has_none(self) -> None:
        assert parsed(plan(request())).steps[0].context is None

    def test_every_key_of_a_context_is_kept_as_a_typed_value(self) -> None:
        context = parsed(plan(request(context=FULL_CONTEXT))).steps[0].context

        assert context == RequestContext(
            size="wide",
            angle="low angle",
            movement="static",
            on_frame=True,
            last_frame="next_shot",
            prompt_parts=("start state", "action", "camera"),
            prompt_words=41,
            prompt_literals=("One continuous take.", "The camera is locked off."),
        )

    def test_a_context_with_one_key_leaves_the_others_unset(self) -> None:
        context = parsed(plan(request(context={"prompt_words": 0}))).steps[0].context

        assert context == RequestContext(prompt_words=0)

    def test_an_empty_context_is_a_context_with_nothing_set(self) -> None:
        context = parsed(plan(request(context={}))).steps[0].context

        assert context == RequestContext()
        assert context is not None
        assert context.as_dict() == {}

    def test_the_context_is_kept_on_its_own_request_only(self) -> None:
        found = parsed(plan(plate(), request(context={"on_frame": False})))

        assert [step.context for step in found.steps] == [None, RequestContext(on_frame=False)]

    def test_the_context_cannot_be_changed_once_read(self) -> None:
        context = parsed(plan(request(context=FULL_CONTEXT))).steps[0].context

        assert context is not None
        with pytest.raises(FrozenInstanceError):
            context.size = "close"  # type: ignore[misc]
        assert isinstance(context.prompt_parts, tuple)

    @pytest.mark.parametrize("version", EVERY_SERIES)
    def test_a_plan_of_any_series_that_carries_one_is_read_as_it_says(self, version: str) -> None:
        found = parsed(plan(request(context=FULL_CONTEXT), contract_version=version))

        assert found.steps[0].context is not None
        assert found.steps[0].context.as_dict() == FULL_CONTEXT

    @pytest.mark.parametrize(
        ("context", "problem"),
        [
            pytest.param([], "requests[0]/context must be an object, got []", id="a list"),
            pytest.param("wide", "requests[0]/context must be an object, got 'wide'", id="text"),
            pytest.param(None, "requests[0]/context must be an object, got None", id="null"),
            pytest.param(
                {"shot_id": "s01"},
                "requests[0]/context has fields the contract does not know: shot_id",
                id="a shot id, which links holds",
            ),
            pytest.param(
                {"prompt_words": 5, "tone": "dry", "mood": "calm"},
                "requests[0]/context has fields the contract does not know: mood, tone",
                id="two unknown keys, in order",
            ),
            pytest.param(
                {"last_frame": "none"},
                "requests[0]/context/last_frame must be one of edit, next_shot, plates, got 'none'",
                id="a last frame that is no word of the contract",
            ),
            pytest.param(
                {"prompt_words": -1},
                "requests[0]/context/prompt_words must be a whole number, 0 or more, got -1",
                id="negative words",
            ),
            pytest.param(
                {"size": ""},
                "requests[0]/context/size must be a non-empty text, got ''",
                id="an empty size",
            ),
            pytest.param(
                {"on_frame": None},
                "requests[0]/context/on_frame must be true or false, got null",
                id="null is no value",
            ),
            pytest.param(
                {"prompt_literals": ["One continuous take.", ""]},
                "requests[0]/context/prompt_literals must be a list of non-empty texts, "
                "got ['One continuous take.', '']",
                id="a blank literal",
            ),
        ],
    )
    def test_a_malformed_context_is_named_with_its_place_and_there_is_no_plan(
        self, context: object, problem: str
    ) -> None:
        result = parse_plan(plan(request(context=context)))

        assert result.problems == (problem,)
        assert result.plan is None

    def test_a_request_with_a_bad_context_does_not_hide_the_faults_of_the_others(self) -> None:
        document = plan(request(id="a", context={"size": 3}), request(id="b", est_usd=-1))

        assert parse_plan(document).problems == (
            "requests[0]/context/size must be a non-empty text, got 3",
            "requests[1]/est_usd must be a number, 0 or more, got -1",
        )

    def test_the_context_of_a_second_request_is_named_by_its_own_place(self) -> None:
        document = plan(request(id="a", context={}), request(id="b", context={"prompt_words": 1.5}))

        assert parse_plan(document).problems == (
            "requests[1]/context/prompt_words must be a whole number, 0 or more, got 1.5",
        )


FULL_SHOWS: Json = {
    "people": [
        {"name": "The fisherman", "height_cm": 178, "wears": "an oilskin", "face": "hidden"}
    ],
    "props": [{"name": "The boat hook", "size_cm": 210, "size_axis": "length"}],
    "place": {"name": "Harbour wall", "time_of_day": "dawn"},
    "palette": "monochrome",
}


class TestRequestShows:
    def test_a_request_that_carries_none_has_none(self) -> None:
        assert parsed(plan(request())).steps[0].shows is None

    def test_every_part_of_the_shows_is_kept_as_a_typed_value(self) -> None:
        shows = parsed(plan(request(shows=FULL_SHOWS))).steps[0].shows

        assert shows == RequestShows(
            people=(ShownPerson("The fisherman", 178, "an oilskin", "hidden"),),
            props=(ShownProp("The boat hook", 210, "length"),),
            place=ShownPlace("Harbour wall", time_of_day="dawn"),
            palette="monochrome",
        )

    def test_an_empty_shows_is_shows_with_nothing_set(self) -> None:
        shows = parsed(plan(request(shows={}))).steps[0].shows

        assert shows == RequestShows()
        assert shows is not None
        assert shows.as_dict() == {}

    def test_the_shows_are_kept_on_their_own_request_only(self) -> None:
        found = parsed(plan(plate(), request(shows={"people": []})))

        assert [step.shows for step in found.steps] == [None, RequestShows(people=())]

    def test_the_shows_cannot_be_changed_once_read(self) -> None:
        shows = parsed(plan(request(shows=FULL_SHOWS))).steps[0].shows

        assert shows is not None
        with pytest.raises(FrozenInstanceError):
            shows.place = None  # type: ignore[misc]
        assert isinstance(shows.people, tuple)

    @pytest.mark.parametrize("version", EVERY_SERIES)
    def test_a_plan_of_any_series_that_carries_them_is_read_as_it_says(self, version: str) -> None:
        found = parsed(plan(request(shows=FULL_SHOWS), contract_version=version))

        assert found.steps[0].shows is not None
        assert found.steps[0].shows.as_dict() == FULL_SHOWS

    @pytest.mark.parametrize(
        ("shows", "problem"),
        [
            pytest.param([], "requests[0]/shows must be an object, got []", id="a list"),
            pytest.param(None, "requests[0]/shows must be an object, got null", id="null"),
            pytest.param(
                {"mood": "calm"},
                "requests[0]/shows has fields the contract does not know: mood",
                id="an unknown key",
            ),
            pytest.param(
                {"palette": "sepia"},
                "requests[0]/shows/palette must be one of colour, monochrome, got 'sepia'",
                id="a palette that is no word of the contract",
            ),
            pytest.param(
                {"people": [{"name": "A", "face": "blurred"}]},
                "requests[0]/shows/people[0]/face must be one of out_of_frame, hidden, "
                "in_frame, got 'blurred'",
                id="a ruling that is no word of the contract",
            ),
            pytest.param(
                {"props": [{"name": "A", "size_cm": 5}]},
                "requests[0]/shows/props[0] must state size_cm and size_axis together, or neither",
                id="a size with no axis",
            ),
        ],
    )
    def test_malformed_shows_are_named_with_their_place_and_there_is_no_plan(
        self, shows: object, problem: str
    ) -> None:
        result = parse_plan(plan(request(shows=shows)))

        assert result.problems == (problem,)
        assert result.plan is None

    def test_a_request_with_bad_shows_does_not_hide_the_faults_of_the_others(self) -> None:
        document = plan(request(id="a", shows={"people": 3}), request(id="b", est_usd=-1))

        assert parse_plan(document).problems == (
            "requests[0]/shows/people must be a list, got 3",
            "requests[1]/est_usd must be a number, 0 or more, got -1",
        )


class TestRequestFixes:
    def test_a_request_that_fixes_nothing_has_none(self) -> None:
        assert parsed(plan(request())).steps[0].fixes is None

    def test_the_id_of_the_fixed_request_is_kept(self) -> None:
        found = parsed(plan(plate(), plate(id="plate-fix", fixes="plate")))

        assert [step.fixes for step in found.steps] == [None, "plate"]

    @pytest.mark.parametrize("version", EVERY_SERIES)
    def test_a_plan_of_any_series_that_carries_one_is_read_as_it_says(self, version: str) -> None:
        found = parsed(plan(plate(fixes="other"), contract_version=version))

        assert found.steps[0].fixes == "other"

    @pytest.mark.parametrize(
        ("fixes", "problem"),
        [
            pytest.param(
                "",
                "requests[0]/fixes must be a non-empty text, got ''",
                id="an empty id",
            ),
            pytest.param(
                7,
                "requests[0]/fixes must be a non-empty text, got 7",
                id="a number",
            ),
            pytest.param(
                None,
                "requests[0]/fixes must be a non-empty text, got None",
                id="null",
            ),
            pytest.param(
                ["plate"],
                "requests[0]/fixes must be a non-empty text, got ['plate']",
                id="a list",
            ),
            pytest.param(
                "a b",
                "requests[0]/fixes must start with a letter or digit and hold only letters, "
                "digits, _ . and -, got 'a b'",
                id="a space in the id",
            ),
            pytest.param(
                "x" * 129,
                f"requests[0]/fixes must be at most 128 characters, got '{'x' * 56}...",
                id="an id that is too long",
            ),
        ],
    )
    def test_a_fixes_that_is_no_request_id_is_named_with_its_place(
        self, fixes: object, problem: str
    ) -> None:
        result = parse_plan(plan(request(fixes=fixes)))

        assert result.problems == (problem,)
        assert result.plan is None


REPAIRS = "requests[0]/repairs"


class TestRequestRepairs:
    def test_a_request_that_carries_none_mends_nothing(self) -> None:
        assert parsed(plan(request())).steps[0].repairs is None

    @pytest.mark.parametrize("kind", REPAIR_KINDS)
    def test_each_way_of_mending_a_take_is_read_with_the_take(self, kind: RepairKind) -> None:
        found = parsed(plan(request(id="take"), request(repairs={"kind": kind, "of": "take"})))

        assert [step.repairs for step in found.steps] == [None, Repair(kind, "take")]

    def test_the_ways_are_those_of_the_shipped_schema(self) -> None:
        definitions = as_object(contract_schema("generation-plan")["$defs"], "$defs")
        request_fields = as_object(as_object(definitions["request"], "request")["properties"], "")
        repairs = as_object(as_object(request_fields["repairs"], "repairs")["properties"], "")
        kinds = as_object(repairs["kind"], "kind")

        assert tuple(as_list(kinds["enum"], "repair kinds")) == REPAIR_KINDS

    @pytest.mark.parametrize("version", EVERY_SERIES)
    def test_a_plan_of_any_series_that_carries_one_is_read_as_it_says(self, version: str) -> None:
        document = plan(request(repairs={"kind": "relip", "of": "t"}), contract_version=version)

        found = parsed(document)

        assert found.steps[0].repairs == Repair("relip", "t")

    @pytest.mark.parametrize(
        ("changes", "problems"),
        [
            pytest.param(
                {"repairs": "relip"},
                [f"{REPAIRS} must be an object, got 'relip'"],
                id="no object",
            ),
            pytest.param(
                {"repairs": {"kind": "relip", "of": "t", "by": "user"}},
                [f"{REPAIRS} has fields the contract does not know: by"],
                id="an unknown field",
            ),
            pytest.param(
                {"repairs": {"kind": "redo", "of": "t"}},
                [f"{REPAIRS}/kind must be one of relip, insert, extend, got 'redo'"],
                id="a way that is no word of the contract",
            ),
            pytest.param(
                {"repairs": {"kind": "relip"}},
                [f"{REPAIRS}/of must name the video request whose take is mended"],
                id="no take named",
            ),
            pytest.param(
                {"repairs": {"kind": "extend", "of": "a b"}},
                [
                    f"{REPAIRS}/of must start with a letter or digit and hold only letters, "
                    "digits, _ . and -, got 'a b'"
                ],
                id="no request id",
            ),
            pytest.param(
                {"kind": "image", "repairs": {"kind": "insert", "of": "t"}},
                [f"{REPAIRS} is on a request of kind image; only a video request mends a take"],
                id="on a picture",
            ),
        ],
    )
    def test_a_repair_the_contract_does_not_allow_is_named_with_its_place(
        self, changes: Json, problems: list[str]
    ) -> None:
        result = parse_plan(plan(request(**changes)))

        assert list(result.problems) == problems
        assert result.plan is None


class TestRequestPremise:
    def test_a_request_that_carries_none_has_no_class(self) -> None:
        assert parsed(plan(request())).steps[0].premise == ()

    def test_the_classes_are_kept_in_the_order_written(self) -> None:
        found = parsed(plan(request(premise=["strike_break", "body_part_closeup"])))

        assert found.steps[0].premise == ("strike_break", "body_part_closeup")

    @pytest.mark.parametrize("premise", PREMISES)
    def test_each_class_of_the_contract_is_read(self, premise: str) -> None:
        assert parsed(plan(request(premise=[premise]))).steps[0].premise == (premise,)

    def test_the_premise_is_kept_on_its_own_request_only(self) -> None:
        found = parsed(plan(plate(), request(premise=["reflection"])))

        assert [step.premise for step in found.steps] == [(), ("reflection",)]

    def test_the_classes_are_those_of_the_shipped_schema(self) -> None:
        definitions = as_object(contract_schema("generation-plan")["$defs"], "$defs")
        request_fields = as_object(as_object(definitions["request"], "request")["properties"], "")
        items = as_object(as_object(request_fields["premise"], "premise")["items"], "items")

        assert tuple(as_list(items["enum"], "premise classes")) == PREMISES

    @pytest.mark.parametrize("version", EVERY_SERIES)
    def test_a_plan_of_any_series_that_carries_one_is_read_as_it_says(self, version: str) -> None:
        found = parsed(plan(request(premise=["one_becomes_many"]), contract_version=version))

        assert found.steps[0].premise == ("one_becomes_many",)

    @pytest.mark.parametrize(
        ("premise", "problems"),
        [
            pytest.param(
                [],
                ["requests[0]/premise must be a list of at least one premise class, got []"],
                id="an empty list",
            ),
            pytest.param(
                "strike_break",
                [
                    "requests[0]/premise must be a list of at least one premise class, "
                    "got 'strike_break'"
                ],
                id="one class not in a list",
            ),
            pytest.param(
                None,
                ["requests[0]/premise must be a list of at least one premise class, got None"],
                id="null",
            ),
            pytest.param(
                ["mirror"],
                [f"requests[0]/premise[0] must be {PREMISE_WORDS}, got 'mirror'"],
                id="a class that is no word of the contract",
            ),
            pytest.param(
                ["strike_break", "Body_part_closeup"],
                [f"requests[0]/premise[1] must be {PREMISE_WORDS}, got 'Body_part_closeup'"],
                id="a capital letter",
            ),
            pytest.param(
                [3, None],
                [
                    f"requests[0]/premise[0] must be {PREMISE_WORDS}, got 3",
                    f"requests[0]/premise[1] must be {PREMISE_WORDS}, got None",
                ],
                id="each item that is no text is named",
            ),
            pytest.param(
                ["strike_break", "strike_break"],
                ["requests[0]/premise lists 'strike_break' twice"],
                id="the same class twice",
            ),
        ],
    )
    def test_a_premise_the_contract_does_not_allow_is_named_with_its_place(
        self, premise: object, problems: list[str]
    ) -> None:
        result = parse_plan(plan(request(premise=premise)))

        assert list(result.problems) == problems
        assert result.plan is None

    def test_a_request_with_a_bad_premise_does_not_hide_the_faults_of_the_others(self) -> None:
        document = plan(request(id="a", premise=["x"]), request(id="b", est_usd=-1))

        assert parse_plan(document).problems == (
            f"requests[0]/premise[0] must be {PREMISE_WORDS}, got 'x'",
            "requests[1]/est_usd must be a number, 0 or more, got -1",
        )


class TestRequestKey:
    def test_a_request_that_carries_none_is_no_key_shot(self) -> None:
        assert parsed(plan(request())).steps[0].key is None

    @pytest.mark.parametrize("key", KEYS)
    def test_each_key_of_the_contract_is_read(self, key: Key) -> None:
        assert parsed(plan(request(key=key))).steps[0].key == key

    def test_the_keys_are_those_of_the_shipped_schema(self) -> None:
        definitions = as_object(contract_schema("generation-plan")["$defs"], "$defs")
        request_fields = as_object(as_object(definitions["request"], "request")["properties"], "")
        key = as_object(request_fields["key"], "key")

        assert tuple(as_list(key["enum"], "keys")) == KEYS

    @pytest.mark.parametrize("version", EVERY_SERIES)
    def test_a_plan_of_any_series_that_carries_one_is_read_as_it_says(self, version: str) -> None:
        found = parsed(plan(plate(), request(key="turn"), contract_version=version))

        assert [step.key for step in found.steps] == [None, "turn"]

    def test_the_night_market_plan_keys_its_opening_take_alone(self) -> None:
        found = parsed(load_example(EXAMPLES["night-market"]))

        assert [(step.id, step.key) for step in found.steps if step.key] == [("g01", "opening")]

    @pytest.mark.parametrize(
        ("changes", "problems"),
        [
            pytest.param(
                {"key": "climax"},
                [f"requests[0]/key must be {KEY_WORDS}, got 'climax'"],
                id="a word that is no key",
            ),
            pytest.param(
                {"key": "Opening"},
                [f"requests[0]/key must be {KEY_WORDS}, got 'Opening'"],
                id="a capital letter",
            ),
            pytest.param(
                {"key": None}, [f"requests[0]/key must be {KEY_WORDS}, got None"], id="null"
            ),
            pytest.param(
                {"kind": "image", "key": "ending"},
                [
                    "requests[0]/key is on a request of kind image; only a video request is "
                    "a key shot's take"
                ],
                id="on a picture",
            ),
        ],
    )
    def test_a_key_the_contract_does_not_allow_is_named_with_its_place(
        self, changes: Json, problems: list[str]
    ) -> None:
        result = parse_plan(plan(request(**changes)))

        assert list(result.problems) == problems
        assert result.plan is None


class TestWhereTheFilesGo:
    FILM = "drama/export/r1/plan.json"

    def planned(self, make_file: MakeFile, *, film: str | None, **changes: object) -> Plan:
        extra: Json = {} if film is None else {"film_folder": film}
        return read_plan(write_plan(make_file, plan(request(**changes), **extra), self.FILM))

    def test_a_folder_counts_from_the_folder_of_the_plan_file(
        self, make_file: MakeFile, tmp_path: Path
    ) -> None:
        found = self.planned(make_file, film="../../..", out="media/takes/clip")

        assert found.folder_of(found.steps[0]) == tmp_path / "media" / "takes" / "clip"

    def test_an_absolute_film_folder_does_not_depend_on_the_plan_file(
        self, make_file: MakeFile, tmp_path: Path
    ) -> None:
        film = tmp_path / "elsewhere"
        found = self.planned(make_file, film=str(film), out="media/plates")

        assert found.folder_of(found.steps[0]) == film / "media" / "plates"

    def test_dots_and_double_slashes_of_the_out_are_settled(
        self, make_file: MakeFile, tmp_path: Path
    ) -> None:
        found = self.planned(make_file, film="../../..", out="./media//plates/./")

        assert found.folder_of(found.steps[0]) == tmp_path / "media" / "plates"

    @pytest.mark.parametrize(
        ("film", "changes"),
        [(None, {}), ("..", {}), ("..", {"links": {"shot_id": "s"}})],
        ids=["neither", "a film folder only", "a film folder and no out"],
    )
    def test_a_request_with_no_out_has_no_folder(
        self, make_file: MakeFile, film: str | None, changes: dict[str, object]
    ) -> None:
        found = self.planned(make_file, film=film, **changes)

        assert found.folder_of(found.steps[0]) is None

    def test_a_plan_that_was_not_read_from_a_file_has_no_folder_to_count_from(self) -> None:
        found = parsed(in_film(out="media"))

        assert found.folder_of(found.steps[0]) is None


class TestWherePreparedFilesGo:
    FILM = "drama/export/r1/plan.json"

    def planned(self, make_file: MakeFile, *, film: str | None) -> Plan:
        extra: Json = {} if film is None else {"film_folder": film}
        return read_plan(write_plan(make_file, plan(request(), **extra), self.FILM))

    def test_a_plan_with_a_film_folder_prepares_in_media_prepared_of_the_film(
        self, make_file: MakeFile, tmp_path: Path
    ) -> None:
        found = self.planned(make_file, film="../../..")

        assert found.prepared_folder() == tmp_path / "media" / "prepared"

    def test_an_absolute_film_folder_does_not_depend_on_the_plan_file(
        self, make_file: MakeFile, tmp_path: Path
    ) -> None:
        found = self.planned(make_file, film=str(tmp_path / "elsewhere"))

        assert found.prepared_folder() == tmp_path / "elsewhere" / "media" / "prepared"

    def test_a_plan_without_a_film_folder_prepares_in_prepared_beside_the_plan(
        self, make_file: MakeFile, tmp_path: Path
    ) -> None:
        found = self.planned(make_file, film=None)

        assert found.prepared_folder() == tmp_path / "drama" / "export" / "r1" / "prepared"

    def test_a_plan_that_was_not_read_from_a_file_has_no_folder_to_prepare_in(self) -> None:
        with pytest.raises(ValueError, match=r"was not read from a file"):
            parsed(plan()).prepared_folder()


class TestFiles:
    def test_a_file_is_read_like_a_document(self, make_file: MakeFile) -> None:
        path = write_plan(make_file, plan(plate()))

        parsed = load_plan(path)

        assert parsed.problems == ()
        assert parsed.plan is not None
        assert parsed.plan.steps[0].id == "plate"

    def test_a_file_with_faults_is_loaded_with_them(self, make_file: MakeFile) -> None:
        parsed = load_plan(write_plan(make_file, in_request(kind="clip")))

        assert parsed.plan is None
        assert parsed.problems == (
            "requests[0]/kind must be one of video, image, speech, music, sound, got 'clip'",
        )

    def test_a_file_that_is_not_there_is_reported(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="plan not found"):
            load_plan(tmp_path / "missing.json")

    @pytest.mark.parametrize(
        "text",
        ["{not json", "", '{"requests": [], "requests": []}', '{"requests": [NaN]}'],
        ids=["broken", "empty", "repeated key", "not a number"],
    )
    def test_a_file_that_is_no_strict_json_is_refused(self, make_file: MakeFile, text: str) -> None:
        with pytest.raises(StrictJsonError, match=r"^plan "):
            load_plan(make_file("plan.json", text))

    def test_the_plan_of_a_good_file_is_returned_by_read_plan(self, make_file: MakeFile) -> None:
        found = read_plan(write_plan(make_file, plan(plate())))

        assert found.steps[0].endpoint == "google/nano-banana-2.1"

    def test_a_fault_is_raised_with_the_file_and_the_place(self, make_file: MakeFile) -> None:
        path = write_plan(make_file, in_request(kind="clip"))

        with pytest.raises(PlanReadError) as raised:
            read_plan(path)

        assert str(raised.value) == (
            f"plan {path}: requests[0]/kind must be one of video, image, speech, music, sound, "
            "got 'clip'"
        )

    def test_more_faults_are_counted_and_the_check_command_is_named(
        self, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(request(kind="x", endpoint=ABSENT, input=1)))

        with pytest.raises(PlanReadError) as raised:
            read_plan(path)

        assert str(raised.value) == (
            f"plan {path}: requests[0]/kind must be one of video, image, speech, music, sound, "
            "got 'x' (and 2 more; `falkit plan check` lists them)"
        )
        assert len(raised.value.problems) == 3

    def test_a_fault_is_a_value_error_so_a_command_ends_as_a_bad_call(self) -> None:
        assert issubclass(PlanReadError, ValueError)

    def test_the_number_of_requests_is_logged(
        self, make_file: MakeFile, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit.plan_loader")
        path = write_plan(make_file, plan(request(id="a"), request(id="b")))

        read_plan(path)

        assert f"plan {path}: 2 requests read" in [record.getMessage() for record in caplog.records]

    def test_a_refused_plan_is_logged_with_its_number_of_faults(
        self, make_file: MakeFile, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.plan_loader")
        path = write_plan(make_file, in_request(kind="clip"))

        with pytest.raises(PlanReadError):
            read_plan(path)

        assert [record.getMessage() for record in caplog.records] == [
            f"plan {path} has 1 fault(s) against the contract"
        ]


class TestFolder:
    def test_a_plan_read_from_a_file_knows_the_folder_of_the_file(
        self, make_file: MakeFile, tmp_path: Path
    ) -> None:
        path = write_plan(make_file, plan(plate()), "work/plans/plan.json")

        loaded = load_plan(path).plan

        assert read_plan(path).folder == tmp_path / "work" / "plans"
        assert loaded is not None
        assert loaded.folder == tmp_path / "work" / "plans"

    def test_the_same_plan_in_another_folder_has_that_folder_and_nothing_else_differs(
        self, make_file: MakeFile, tmp_path: Path
    ) -> None:
        first = read_plan(write_plan(make_file, plan(plate()), "one/plan.json"))
        second = read_plan(write_plan(make_file, plan(plate()), "two/plan.json"))

        assert (first.folder, second.folder) == (tmp_path / "one", tmp_path / "two")
        assert replace(first, folder=None) == replace(second, folder=None)

    def test_a_path_relative_to_the_working_folder_gives_an_absolute_folder(
        self, make_file: MakeFile, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_plan(make_file, plan(plate()), "work/plan.json")
        monkeypatch.chdir(tmp_path)

        assert read_plan(Path("work/plan.json")).folder == tmp_path / "work"

    def test_a_plan_named_without_a_folder_lies_in_the_working_folder(
        self, make_file: MakeFile, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_plan(make_file, plan(plate()))
        monkeypatch.chdir(tmp_path)

        assert read_plan(Path("plan.json")).folder == tmp_path

    def test_a_path_with_dots_leads_to_the_folder_it_names(
        self, make_file: MakeFile, tmp_path: Path
    ) -> None:
        write_plan(make_file, plan(plate()), "work/plan.json")
        (tmp_path / "other").mkdir()

        found = read_plan(tmp_path / "other" / ".." / "work" / "plan.json")

        assert found.folder == tmp_path / "work"

    def test_a_link_to_a_plan_counts_from_the_folder_of_the_link(
        self, make_file: MakeFile, tmp_path: Path
    ) -> None:
        target = write_plan(make_file, plan(plate()), "store/plan.json")
        link = tmp_path / "mine" / "plan.json"
        link.parent.mkdir()
        link.symlink_to(target)

        assert read_plan(link).folder == tmp_path / "mine"

    def test_a_document_that_was_not_read_from_a_file_has_no_folder(self) -> None:
        assert parsed(plan(plate())).folder is None

    def test_the_folder_is_no_part_of_what_a_document_says(self, make_file: MakeFile) -> None:
        document = plan(plate())
        path = write_plan(make_file, document)

        assert replace(read_plan(path), folder=None) == parsed(document)
