"""The seal against the package checks: they pass on a sealed package and find a change after it."""

from __future__ import annotations

import json
from pathlib import Path

from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.toolchain import SHIPPED_DATA, doctrine_hash, plugin_version
from seal_docs import (
    CUE_FILES,
    KITCHEN_FILES,
    STUB,
    WriteWhole,
    provenance_of,
    put_files,
    script_of,
    stored,
)
from seal_docs import harbour_file as harbour_file  # the fixture
from seal_docs import kitchen_file as kitchen_file  # the fixture
from seal_docs import write_whole as write_whole  # the fixture
from stage_docs import MakeDocument, check_at, run_command

# Neither example records a finding of a reviewer, so the rule that holds those to a quote is idle.
NO_REVIEWER_FINDING = (
    "skipped PKG-011 package.findings_quoted: the package records no finding of a rule "
    "that a reviewer decides, so there is no quote to hold to its text"
)
# Neither example records a song, and no cue of either names a file: three song rules and
# the cue file rule have nothing to hold.
NO_SONG = [
    f"skipped {rule} package.{check}: the brief records no song"
    for rule, check in (
        ("PKG-013", "song_runtime"),
        ("PKG-014", "song_file"),
        ("PKG-015", "song_family"),
    )
]
NO_CUE_FILE = "skipped PKG-017 package.cue_files: no audio cue names a file"
# The same finding is missing for the rule that looks at the quotes before the script exists.
NO_EARLY_QUOTE = (
    "skipped PKG-018 package.early_quotes: the package records no finding of a rule "
    "that a reviewer decides, so there is no quote to hold to its text"
)
# Neither example pays anything off, so the rule that names the beats of a payoff is skipped.
NO_PAYOFF = "skipped SCR-036 package.payoff_beats: no beat of the script map pays anything off"
# The harbour example writes story facts and the kitchen example none.
NO_FACT = "skipped PKG-020 package.story_facts: the script map lists no fact"
# Neither example sells a product, so the rule on the product prop is skipped.
NO_PRODUCT = (
    "skipped CHR-036 package.product_prop: no prop is the product and no shot is a packshot"
)
# Neither example is an ad with a call to action, so no end card is owed.
NO_ACTION = (
    "skipped PKG-021 package.call_to_action: "
    "the brief gives no call to action, and no overlay is an end card"
)
NO_BRAND = (
    "skipped PKG-022 package.brand_kit: "
    "the brief names no brand and no overlay shows the brand's logo"
)
NO_LEGAL = (
    "skipped PKG-023 package.legal_source: "
    "the brief gives no legal line and no overlay is a legal super"
)
# The harbour example plans no lip-sync shot, so the rule on a picture beside a voice is skipped.
NO_LIP_SYNC = (
    "skipped SHT-038 package.voice_picture: no generated shot of the package is a lip-sync shot"
)
# Neither example dresses a character in a look, so the rules that read the looks are skipped.
NO_LOOK_PLATE = "skipped CHR-023 package.look_plates: no character of the package has a look"
NO_SHOT_LOOK = (
    "skipped SHT-040 package.shot_looks: "
    "no shot of the package names a look of one of its characters"
)
NO_JOINED_LOOK = (
    "skipped SHT-041 package.continued_looks: "
    "the continuous shots name no look, so there is nothing to compare"
)
# Neither example has a lip-sync shot that names a line, so the rule on whose line it is is skipped.
NO_LINE_NAMED = "skipped SHT-042 package.speech_lines: no lip-sync shot names a narration line"
# The harbour example continues generated clips only, so the rule on a source with none skips.
NO_FOOTAGE_TAIL = (
    "skipped SHT-045 package.continuation_source: "
    "no generated shot continues a shot that its engine did not make"
)
# No shot of the examples names a look, so the rule on the clothes a look replaces is skipped.
NO_REPLACED_OUTFIT = (
    "skipped SHT-049 package.replaced_outfit: "
    "no generated shot dresses a character that has an anchor outfit in a look"
)
# No shot of the examples shows a window of another's take, so the rule on such a reuse is skipped.
NO_REUSE = (
    "skipped SHT-052 package.take_reuse: no shot of the package takes its take from another shot"
)
# No shot of the examples is made against a song, so the rule on such a take is skipped.
NO_SONG_SYNC = "skipped SHT-053 package.song_sync: no shot of the package is made against the song"
# No shot of the examples is laid over another, so the rule on the form of an insert is skipped.
NO_INSERT = "skipped SHT-054 package.insert_form: no shot of the package is an insert"
NO_BASE_SYNC = (
    "skipped SHT-055 package.base_sync: "
    "no shot of the package is made against the sound of its anchor"
)
NO_FIRST_FRAME = (
    "skipped SHT-056 package.first_frame: no generated shot of the package opens on a first frame"
)
NO_LAST_FRAME = (
    "skipped SHT-062 package.last_frame: no generated shot of the package ends on a last frame"
)
# No scene of the examples has three shots on one setting plate, so that rule is skipped.
NO_SHARED_SETTING = (
    "skipped SHT-081 package.shared_setting: "
    "no scene has 3 generated shots that take a setting plate of its place"
)
NO_PLACE_COLOUR = (
    "skipped SHT-090 package.place_colours: "
    "no place gives a colour to a wall, a door or another surface"
)
NO_VIEW = "skipped SHT-093 package.view_light: no asset of a place has a place_view"
NO_HEAD = (
    "skipped SHT-096 package.lip_face_size: "
    "no generated lip-sync shot is staged from a view of its place"
)
# The kitchen example records no position of a subject, so that rule is skipped.
NO_POSITION = "skipped SHT-082 package.positions: no shot of the package records a position"
# The kitchen example cuts each clip once, so no stretch of one overlaps another.
NO_STRETCH_TO_COMPARE = (
    "skipped SHT-044 package.clip_overlaps: "
    "no clip is cut by two footage shots, so no stretch can overlap another"
)
# The kitchen example has no voice and no picture to generate, so the rules about those skip.
NO_VOICE = (
    "skipped CHR-015 package.character_voices: no character has a voice or speaks a narration line"
)
NO_PICTURE = [
    "skipped CHR-016 package.asset_subjects: no asset of the package is to be generated",
    "skipped CHR-021 package.image_profile: no asset of the package is to be generated",
]
# Nor does it declare a location, a prop or a character to be drawn, so none is owed a shot.
NO_BIBLE = (
    "skipped CHR-022 package.subjects_shown: "
    "the bible lists no location, no prop, no look and no character with an identity anchor"
)
# The kitchen example draws no place, so it has no floor plan to read.
NO_FLOOR_PLAN = (
    "skipped CHR-035 package.floor_plans: "
    "no location has a floor plan and no view names a plan camera"
)
# Neither example brief records a script of the user, so the one rule that keeps it is skipped.
NO_SUPPLIED_SCRIPT = (
    "skipped SCR-035 package.supplied_script: "
    "the brief records no supplied script, so none is kept as it came"
)


class TestAgainstTheChecks:
    def test_the_package_checks_run_in_full_and_find_nothing_after_the_seal(
        self, harbour_file: Path
    ) -> None:
        run_command("package", "seal", str(harbour_file))

        status, out, _ = run_command("check", str(harbour_file), "--group", "package")

        assert (status, out.splitlines()) == (
            EXIT_OK,
            [
                "no findings",
                "checks: 29 ran, 29 skipped; --json lists them",
                NO_LOOK_PLATE,
                NO_PRODUCT,
                NO_REVIEWER_FINDING,
                *NO_SONG,
                NO_CUE_FILE,
                NO_EARLY_QUOTE,
                NO_ACTION,
                NO_BRAND,
                NO_LEGAL,
                NO_SUPPLIED_SCRIPT,
                NO_PAYOFF,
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
            ],
        )

    def test_a_footage_package_with_its_files_is_sealed_and_passes_the_same_checks(
        self, kitchen_file: Path
    ) -> None:
        run_command("package", "seal", str(kitchen_file))

        status, out, _ = run_command("check", str(kitchen_file), "--group", "package", "--files")

        skipped = [line for line in out.splitlines() if line.startswith("skipped")]
        assert (status, skipped) == (
            EXIT_OK,
            [
                NO_VOICE,
                *NO_PICTURE,
                NO_BIBLE,
                NO_FLOOR_PLAN,
                NO_PRODUCT,
                NO_REVIEWER_FINDING,
                *NO_SONG,
                NO_CUE_FILE,
                NO_EARLY_QUOTE,
                NO_FACT,
                NO_ACTION,
                NO_BRAND,
                NO_LEGAL,
                NO_SUPPLIED_SCRIPT,
                NO_PAYOFF,
                NO_SHOT_LOOK,
                NO_LINE_NAMED,
                NO_STRETCH_TO_COMPARE,
                NO_INSERT,
                NO_POSITION,
                NO_PLACE_COLOUR,
            ],
        )

    def test_sealed_cue_files_are_held_by_the_cue_file_rule_and_pass(
        self, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document(CUE_FILES, base="kitchen"), base="kitchen")
        put_files(package.parent, *KITCHEN_FILES, *CUE_FILES.values())
        run_command("package", "seal", str(package))

        status, report, _ = check_at(package, "--group", "package", "--files")

        ran = [each["rule"] for each in report["ran"]]
        assert (status, report["findings"], "PKG-017" in ran) == (EXIT_OK, [], True)

    def test_a_cue_file_changed_after_the_seal_is_found_by_the_hash_chain(
        self, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document(CUE_FILES, base="kitchen"), base="kitchen")
        put_files(package.parent, *KITCHEN_FILES, *CUE_FILES.values())
        run_command("package", "seal", str(package))
        (package.parent / "bed.wav").write_bytes(b"another take")

        status, report, _ = check_at(package, "--group", "package", "--files")

        found = [(each["rule"], each["path"]) for each in report["findings"]]
        assert (status, found) == (
            EXIT_FAILED,
            [("PKG-004", "tail.provenance.input_hashes.bed.wav")],
        )

    def test_the_seal_records_the_tools_and_the_data_in_use(self, harbour_file: Path) -> None:
        run_command("package", "seal", str(harbour_file))

        recorded = provenance_of(harbour_file)
        assert recorded["tool_versions"] == {"dramakit": plugin_version()}
        assert recorded["doctrine_hash"] == doctrine_hash(SHIPPED_DATA)

    def test_a_profile_changed_in_the_brief_after_the_seal_is_found_by_the_check(
        self, harbour_file: Path
    ) -> None:
        run_command("package", "seal", str(harbour_file))
        document = stored(harbour_file)
        document["brief"]["voice_profile"] = "eleven_v3@2"
        harbour_file.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")

        _, out, _ = run_command("check", str(harbour_file), "--json", "--group", "package")

        paths = {finding["path"] for finding in json.loads(out)["findings"]}
        assert "tail.provenance.profile_revs.voice_profile" in paths

    def test_a_script_changed_after_the_seal_is_found_by_the_check(
        self, harbour_file: Path
    ) -> None:
        run_command("package", "seal", str(harbour_file))
        with script_of(harbour_file).open("a", encoding="utf-8") as script:
            script.write("\nOne more line.\n")

        _, out, _ = run_command("check", str(harbour_file), "--json", "--group", "package")

        paths = {finding["path"] for finding in json.loads(out)["findings"]}
        assert "tail.provenance.input_hashes.script" in paths

    def test_the_stub_toolchain_is_what_these_tests_hand_over(self) -> None:
        assert dict(STUB.versions) == {"dramakit": "9.9.9"}
