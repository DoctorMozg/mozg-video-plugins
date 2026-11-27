"""The package checks through the command: what is built, the examples, and one fault each."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from check_docs import not_built_in
from dramakit.check_registry import GROUPS, IMPLEMENTED
from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.rules import RuleRegistry

Json = dict[str, Any]
CheckPackage = Callable[..., tuple[int, Json, str]]

# A name leaves this set in the commit that ships its check; every package check is built now.
NOT_BUILT: frozenset[str] = frozenset()

BUILT = {
    "CHR-012": "package.bible_ids",
    "CHR-013": "package.asset_graph",
    "CHR-014": "package.asset_sources",
    "CHR-015": "package.character_voices",
    "CHR-016": "package.asset_subjects",
    "CHR-021": "package.image_profile",
    "CHR-022": "package.subjects_shown",
    "CHR-023": "package.look_plates",
    "CHR-025": "package.prop_sizes",
    "CHR-035": "package.floor_plans",
    "CHR-036": "package.product_prop",
    "PKG-001": "package.schema",
    "PKG-002": "package.references",
    "PKG-003": "package.totals",
    "PKG-004": "package.hash_chain",
    "PKG-005": "package.profile_revisions",
    "PKG-006": "package.exports",
    "PKG-011": "package.findings_quoted",
    "PKG-012": "package.song_sections",
    "PKG-013": "package.song_runtime",
    "PKG-014": "package.song_file",
    "PKG-015": "package.song_family",
    "PKG-016": "package.song_sections_asked",
    "PKG-017": "package.cue_files",
    "PKG-018": "package.early_quotes",
    "PKG-019": "package.song_bars",
    "PKG-020": "package.story_facts",
    "PKG-021": "package.call_to_action",
    "PKG-022": "package.brand_kit",
    "PKG-023": "package.legal_source",
    "SCR-035": "package.supplied_script",
    "SCR-036": "package.payoff_beats",
    "SCR-038": "package.beat_ids",
    "SHT-029": "package.shot_ids",
    "SHT-030": "package.shot_references",
    "SHT-031": "package.beats_shot",
    "SHT-032": "package.speech_refs",
    "SHT-038": "package.voice_picture",
    "SHT-040": "package.shot_looks",
    "SHT-041": "package.continued_looks",
    "SHT-042": "package.speech_lines",
    "SHT-043": "package.clip_points",
    "SHT-044": "package.clip_overlaps",
    "SHT-045": "package.continuation_source",
    "SHT-046": "package.causal_beats_listed",
    "SHT-047": "package.empty_frame_characters",
    "SHT-048": "package.empty_frame_props",
    "SHT-049": "package.replaced_outfit",
    "SHT-051": "package.take_windows",
    "SHT-052": "package.take_reuse",
    "SHT-053": "package.song_sync",
    "SHT-054": "package.insert_form",
    "SHT-055": "package.base_sync",
    "SHT-056": "package.first_frame",
    "SHT-057": "package.song_silence",
    "SHT-062": "package.last_frame",
    "SHT-081": "package.shared_setting",
    "SHT-082": "package.positions",
    "SHT-090": "package.place_colours",
    "SHT-093": "package.view_light",
    "SHT-095": "package.producibility",
    "SHT-096": "package.lip_face_size",
    "TIM-013": "package.shot_total",
}
# Rules of one family run for no other, and neither example is a music video.
FOR_MUSIC_VIDEOS = frozenset({"PKG-012", "PKG-016", "PKG-019", "SHT-057"})
# The rule on repeated stretches of a clip is for footage and mixed pieces; harbour is generated.
FOR_FOOTAGE = frozenset({"SHT-044"})
# Neither example records a script of the user, so the rule that keeps it has nothing to keep.
NO_SUPPLIED_SCRIPT = (
    "SCR-035",
    "the brief records no supplied script, so none is kept as it came",
)

# Neither example records a finding of a reviewer, so the rule that holds those to a quote is idle.
NO_REVIEWER_FINDING = (
    "PKG-011",
    "the package records no finding of a rule that a reviewer decides, "
    "so there is no quote to hold to its text",
)

# The rule on quotes before the script exists is idle for the same reason.
NO_EARLY_QUOTE = ("PKG-018", NO_REVIEWER_FINDING[1])

# Neither example records a song, so the rules that hold one to its length, file and
# family have nothing to hold.
NO_SONG = [(rule, "the brief records no song") for rule in ("PKG-013", "PKG-014", "PKG-015")]
# No cue of either example names a file, so none is held to its source or to the disk.
NO_CUE_FILE = ("PKG-017", "no audio cue names a file")
# Neither example pays anything off, so the rule that names the beats of a payoff is idle.
NO_PAYOFF = ("SCR-036", "no beat of the script map pays anything off")
# The generated example plans no lip-sync shot, so the rule on a picture beside a voice is idle.
NO_LIP_SYNC = ("SHT-038", "no generated shot of the package is a lip-sync shot")
# Neither example dresses a character in a look, so the rules that read the looks are idle.
NO_LOOK_PLATE = ("CHR-023", "no character of the package has a look")
NO_SHOT_LOOK = ("SHT-040", "no shot of the package names a look of one of its characters")
NO_JOINED_LOOK = (
    "SHT-041",
    "the continuous shots name no look, so there is nothing to compare",
)
# Neither example has a lip-sync shot that names a line, so the rule on whose line it is idles.
NO_LINE_NAMED = ("SHT-042", "no lip-sync shot names a narration line")
# The generated example continues generated clips only, so the rule on a source with none idles.
NO_FOOTAGE_TAIL = ("SHT-045", "no generated shot continues a shot that its engine did not make")
# No shot of the examples names a look, so the rule on the clothes a look replaces is idle.
NO_REPLACED_OUTFIT = (
    "SHT-049",
    "no generated shot dresses a character that has an anchor outfit in a look",
)
# No shot of the examples shows a window of another's take, so the rule on such a reuse is idle.
NO_REUSE = ("SHT-052", "no shot of the package takes its take from another shot")
# No shot of the examples is made against a song, so the rule on such a take is idle.
NO_SONG_SYNC = ("SHT-053", "no shot of the package is made against the song")
# No shot of the examples is laid over another, so the rule on the form of an insert is idle.
NO_INSERT = ("SHT-054", "no shot of the package is an insert")
# No shot of the examples is made against the sound of its anchor, so that rule is idle.
NO_BASE_SYNC = (
    "SHT-055",
    "no shot of the package is made against the sound of its anchor",
)
# No shot of the examples opens on a first frame, so the rule on such a shot is idle.
NO_FIRST_FRAME = ("SHT-056", "no generated shot of the package opens on a first frame")
# No shot of the examples ends on a last frame, so the rule on such a shot is idle.
NO_LAST_FRAME = ("SHT-062", "no generated shot of the package ends on a last frame")
# No scene of the examples has three shots on one setting plate, so that rule is idle.
NO_SHARED_SETTING = (
    "SHT-081",
    "no scene has 3 generated shots that take a setting plate of its place",
)
NO_PLACE_COLOUR = (
    "SHT-090",
    "no place gives a colour to a wall, a door or another surface",
)
NO_VIEW = ("SHT-093", "no asset of a place has a place_view")
# The generated example has no lip-sync shot over a view, so no head is measured.
NO_HEAD = ("SHT-096", "no generated lip-sync shot is staged from a view of its place")
# The footage example records no position of a subject, so that rule is idle.
NO_POSITION = ("SHT-082", "no shot of the package records a position")
# The footage example cuts each clip once, so no stretch of one overlaps another.
NO_STRETCH_TO_COMPARE = (
    "SHT-044",
    "no clip is cut by two footage shots, so no stretch can overlap another",
)
# The footage example has no voice and no picture to generate, so the rules about those idle.
NO_VOICE = (
    "CHR-015",
    "no character has a voice or speaks a narration line",
)
NO_PICTURE = [
    ("CHR-016", "no asset of the package is to be generated"),
    ("CHR-021", "no asset of the package is to be generated"),
]
# Nor does it declare a location, a prop or a character to be drawn, so none is owed a shot.
NO_BIBLE = (
    "CHR-022",
    "the bible lists no location, no prop, no look and no character with an identity anchor",
)
# The footage example draws no place, so it has no floor plan to read.
NO_FLOOR_PLAN = ("CHR-035", "no location has a floor plan and no view names a plan camera")
# A run without the option for files does not look at the files of the assets.
FILES_NOT_LOOKED_AT = ("CHR-014", "the asset files on disk were not looked at in this run")
# What both examples leave idle, in the order the report lists it.
IDLE_PACKAGE = [NO_REVIEWER_FINDING, *NO_SONG, NO_CUE_FILE, NO_EARLY_QUOTE]
IDLE_SCRIPT = [NO_SUPPLIED_SCRIPT, NO_PAYOFF]
# The harbour example writes story facts and the kitchen example none.
NO_FACT = ("PKG-020", "the script map lists no fact")
# Neither example is an ad with a call to action, so no end card is owed.
NO_ACTION = ("PKG-021", "the brief gives no call to action, and no overlay is an end card")
NO_BRAND = ("PKG-022", "the brief names no brand and no overlay shows the brand's logo")
NO_LEGAL = ("PKG-023", "the brief gives no legal line and no overlay is a legal super")
# Neither example sells a product, so the rule on the product prop is skipped.
NO_PRODUCT = ("CHR-036", "no prop is the product and no shot is a packshot")
IDLE = [*IDLE_PACKAGE, NO_ACTION, NO_BRAND, NO_LEGAL, *IDLE_SCRIPT]

REVIEWED = {
    "rule": "PKG-009",
    "tier": "craft_default",
    "severity": "warning",
    "message": "The idea needs more time than the 16 seconds there are.",
    "path": "brief.runtime_s",
    "skill": "drama-story",
    "status": "unverified",
}


def recording(**changes: object) -> Json:
    """The edit that records one more finding, written by a reviewer, after the first one that
    harbour records."""
    return {"tail.findings": lambda old: [*old[:1], {**REVIEWED, **changes}, *old[1:]]}


# The edit that breaks one thing, the rule that says so and the path it gives.
FAULTS = [
    pytest.param({"surprise": 1}, "PKG-001", "surprise", id="a member the contract lacks"),
    pytest.param(
        {"shots[1].scene_id": "sc9"}, "SHT-030", "shots[1].scene_id", id="a scene nobody defines"
    ),
    pytest.param(
        {"brief.runtime_s": 20}, "TIM-013", "brief.runtime_s", id="shots that fall short of it"
    ),
    pytest.param(
        {"tail.provenance.profile_revs.voice_profile": "eleven_v3@2"},
        "PKG-005",
        "tail.provenance.profile_revs.voice_profile",
        id="a voice the provenance does not record",
    ),
    pytest.param(
        {"brief.resolution": "4K"},
        "PKG-006",
        "brief.resolution",
        id="a resolution that is no size and no tier",
    ),
    pytest.param(
        {"brief.aspect_ratio": "5:4"},
        "PKG-006",
        "brief.aspect_ratio",
        id="a ratio the generator does not make",
    ),
    pytest.param(
        recording(), "PKG-011", "tail.findings[1].quote", id="a reviewer's finding with no quote"
    ),
    pytest.param(
        {"brief.family": "music-video"}, "PKG-012", "brief.song", id="a music video with no song"
    ),
    pytest.param(
        {"shots[1].in_s": 1, "shots[1].out_s": 5, "shots[1].planned_s": 4},
        "SHT-051",
        "shots[1].out_s",
        id="a window that runs past its take",
    ),
    pytest.param(
        {"script.facts[0].superseded_by": "f9"},
        "PKG-020",
        "script.facts[0].superseded_by",
        id="a fact replaced by one the package does not have",
    ),
]
# What a script would decide is not held to what a reviewer must do.
LET_BY = [
    pytest.param(
        recording(path="brief.idea", quote='brief.idea reads "a fisherman coils his rope"'),
        id="a quote of text that is in the package",
    ),
    pytest.param(recording(rule="PKG-003"), id="a finding of a script rule that quotes nothing"),
]


class TestTheBaseline:
    def test_the_checks_the_rules_name_and_the_code_lacks_are_those_listed_here(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert not_built_in(shipped_registry, "package") == NOT_BUILT

    @pytest.mark.parametrize(("rule_id", "check"), BUILT.items())
    def test_each_built_check_is_the_check_of_its_rule(
        self, shipped_registry: RuleRegistry, rule_id: str, check: str
    ) -> None:
        assert (shipped_registry.get(rule_id).check, check in IMPLEMENTED) == (check, True)

    def test_the_group_offers_exactly_the_built_checks(self) -> None:
        assert set(GROUPS["package"]) == set(BUILT.values())


class TestTheExamples:
    def test_the_generated_example_runs_every_check_that_applies_and_skips_the_rest(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package(argv=["--group", "package"])

        ran = [entry["rule"] for entry in report["ran"]]
        skipped = [(entry["rule"], entry["reason"]) for entry in report["skipped"]]
        idle = [
            NO_LOOK_PLATE,
            NO_PRODUCT,
            *IDLE,
            NO_LIP_SYNC,
            NO_SHOT_LOOK,
            NO_JOINED_LOOK,
            NO_LINE_NAMED,
            NO_FOOTAGE_TAIL,
            NO_REPLACED_OUTFIT,
            NO_REUSE,
            NO_SONG_SYNC,
            NO_INSERT,
            NO_BASE_SYNC,
            NO_FIRST_FRAME,
            NO_LAST_FRAME,
            NO_SHARED_SETTING,
            NO_PLACE_COLOUR,
            NO_VIEW,
            NO_HEAD,
        ]
        left_out = FOR_MUSIC_VIDEOS | FOR_FOOTAGE | {r for r, _ in idle}
        applying = [rule for rule in BUILT if rule not in left_out]
        assert (status, report["findings"], ran, skipped) == (EXIT_OK, [], applying, idle)

    def test_a_finding_of_a_reviewer_on_record_puts_the_quote_check_to_work(
        self, check_package: CheckPackage
    ) -> None:
        edits = recording(path="brief.idea", quote='brief.idea reads "a fisherman coils his rope"')

        status, report, _ = check_package(edits, argv=["--group", "package"])

        ran = [entry["rule"] for entry in report["ran"]]
        skipped = [entry["rule"] for entry in report["skipped"]]
        assert (status, NO_REVIEWER_FINDING[0] in ran, NO_REVIEWER_FINDING[0] in skipped) == (
            EXIT_OK,
            True,
            False,
        )

    def test_the_footage_example_cannot_compare_revisions_it_does_not_record_or_keep_a_script(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package(base="kitchen", argv=["--group", "package"])

        skipped = [(entry["rule"], entry["reason"]) for entry in report["skipped"]]
        assert (status, report["findings"], skipped) == (
            EXIT_OK,
            [],
            [
                FILES_NOT_LOOKED_AT,
                NO_VOICE,
                *NO_PICTURE,
                NO_BIBLE,
                NO_FLOOR_PLAN,
                NO_PRODUCT,
                (
                    "PKG-005",
                    "the provenance records no profile revisions to compare with the brief",
                ),
                *IDLE_PACKAGE,
                NO_FACT,
                NO_ACTION,
                NO_BRAND,
                NO_LEGAL,
                *IDLE_SCRIPT,
                NO_SHOT_LOOK,
                NO_LINE_NAMED,
                NO_STRETCH_TO_COMPARE,
                NO_INSERT,
                NO_POSITION,
                NO_PLACE_COLOUR,
            ],
        )


class TestAFaultInThePackage:
    @pytest.mark.parametrize(("edits", "rule", "path"), FAULTS)
    def test_it_is_one_blocking_finding_of_the_rule_at_the_path(
        self, check_package: CheckPackage, edits: Json, rule: str, path: str
    ) -> None:
        status, report, _ = check_package(edits, argv=["--group", "package"])

        found = [(each["rule"], each["path"], each["severity"]) for each in report["findings"]]
        assert (status, found) == (EXIT_FAILED, [(rule, path, "error")])

    def test_an_edited_script_no_longer_matches_what_the_package_recorded_of_it(
        self, check_package: CheckPackage, examples_dir: Path
    ) -> None:
        text = (examples_dir / "harbour-morning.fountain").read_text(encoding="utf-8")

        status, report, _ = check_package(
            script=text + "\nA gull lands.\n", argv=["--group", "package"]
        )

        found = {(each["rule"], each["path"]) for each in report["findings"]}
        assert (status, found) == (
            EXIT_FAILED,
            {
                ("PKG-003", "script.words"),
                ("PKG-004", "script.sha256"),
                ("PKG-004", "tail.provenance.input_hashes.script"),
            },
        )

    @pytest.mark.parametrize("edits", LET_BY)
    def test_a_reviewer_is_held_to_a_quote_and_a_script_is_not(
        self, check_package: CheckPackage, edits: Json
    ) -> None:
        status, report, _ = check_package(edits, argv=["--group", "package"])

        assert (status, report["findings"]) == (EXIT_OK, [])
