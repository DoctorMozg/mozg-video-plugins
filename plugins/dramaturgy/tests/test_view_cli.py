"""The `view` command: a part of a package shown or written to a file, and what it refuses."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.export_cli import EXIT_EXISTS
from dramakit.sources import Sources
from dramakit.view_part import ViewPart
from fixtures_package import WritePackage
from stage_docs import SKILLS, STAGE_NAMES, WRITES, drop_part
from stage_docs import write_cut as write_cut  # the fixture
from view_docs import RunView, sections
from view_docs import run_view as run_view  # the fixture

WriteCut = Callable[..., Path]
MakeSources = Callable[..., Sources]

PACKAGE_IDS = {"harbour": "harbour-morning", "kitchen": "kitchen-recap"}

SECTIONS = {
    # The tail of the harbour example holds one waiver, so its brief lists the accepted risks.
    ViewPart.BRIEF: ["Fields", "Gaps", "Accepted risks"],
    ViewPart.STORY: ["Beats"],
    ViewPart.BIBLE: ["Characters", "Locations", "Props", "Assets"],
    ViewPart.SHOTS: ["Shot list", "Speech room"],
    ViewPart.AUDIO: ["Sound plan", "Voiced lines", "Fill needs", "Cues", "Overlays"],
}

FOOTAGE_BRIEF = ["Fields", "Footage", "Gaps", "Accepted risks"]


def sections_of(part: ViewPart, base: str) -> list[str]:
    """The sections of a view; the brief of the footage example lists its clips as well."""
    return FOOTAGE_BRIEF if (part, base) == (ViewPart.BRIEF, "kitchen") else SECTIONS[part]


# The first stage that has written everything a part is made from.
FIRST_STAGE = {
    ViewPart.BRIEF: "brief",
    ViewPart.STORY: "story",
    ViewPart.BIBLE: "bible",
    ViewPart.SHOTS: "shots",
    ViewPart.AUDIO: "audio",
}

# A package cut at the first stage, the part asked for, and the stage that the refusal names.
NOT_WRITTEN = [
    ("brief", ViewPart.STORY, "story"),
    ("brief", ViewPart.BIBLE, "bible"),
    ("brief", ViewPart.SHOTS, "script"),
    ("brief", ViewPart.AUDIO, "script"),
    ("story", ViewPart.BIBLE, "bible"),
    ("bible", ViewPart.SHOTS, "script"),
    ("script", ViewPart.SHOTS, "shots"),
    ("script", ViewPart.AUDIO, "shots"),
    ("shots", ViewPart.AUDIO, "audio"),
]

WRITTEN = [
    (stage, part)
    for part, first in FIRST_STAGE.items()
    for stage in STAGE_NAMES[STAGE_NAMES.index(first) :]
]

EVERY_PART = [path for paths in WRITES.values() for path in paths]


@pytest.fixture
def target(tmp_path: Path) -> Path:
    return tmp_path / "shots.md"


class TestShowing:
    @pytest.mark.parametrize("base", PACKAGE_IDS)
    @pytest.mark.parametrize("part", ViewPart)
    def test_each_part_of_each_example_is_shown_with_its_mark_and_title(
        self, run_view: RunView, write_package: WritePackage, part: ViewPart, base: str
    ) -> None:
        status, out, err = run_view(str(write_package(base=base)), part.value)

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines()[:2] == [part.mark, f"# {PACKAGE_IDS[base]}: {part.value}"]
        assert out.endswith("\n")
        assert not out.endswith("\n\n")

    @pytest.mark.parametrize("base", PACKAGE_IDS)
    @pytest.mark.parametrize("part", ViewPart)
    def test_each_part_has_the_sections_it_is_about(
        self, run_view: RunView, write_package: WritePackage, part: ViewPart, base: str
    ) -> None:
        _, out, _ = run_view(str(write_package(base=base)), part.value)

        assert list(sections(out)) == sections_of(part, base)

    @pytest.mark.parametrize("part", ViewPart)
    def test_the_package_file_is_not_changed(
        self, run_view: RunView, write_package: WritePackage, part: ViewPart
    ) -> None:
        package = write_package()
        before = package.read_bytes()

        run_view(str(package), part.value)

        assert package.read_bytes() == before

    @pytest.mark.parametrize("base", PACKAGE_IDS)
    @pytest.mark.parametrize("part", ViewPart)
    def test_a_view_is_made_from_the_parts_it_needs_alone(
        self, run_view: RunView, write_package: WritePackage, part: ViewPart, base: str
    ) -> None:
        unneeded = [each for each in EVERY_PART if each not in part.needs]
        package = drop_part(write_package(base=base), *unneeded)

        status, out, err = run_view(str(package), part.value)

        assert (status, err) == (EXIT_OK, "")
        assert list(sections(out)) == sections_of(part, base)

    @pytest.mark.parametrize(("stage", "part"), WRITTEN)
    def test_a_package_written_as_far_as_the_part_needs_shows_it(
        self, run_view: RunView, write_cut: WriteCut, stage: str, part: ViewPart
    ) -> None:
        status, out, err = run_view(str(write_cut(stage)), part.value)

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines()[0] == part.mark

    @pytest.mark.parametrize(
        ("part", "left_out"),
        [
            (ViewPart.SHOTS, "The speech room is not shown"),
            (ViewPart.AUDIO, "The seconds and ratios are not shown"),
        ],
    )
    def test_a_voice_profile_the_data_files_lack_is_said_in_the_view_and_does_not_stop_it(
        self,
        run_view: RunView,
        write_package: WritePackage,
        make_sources: MakeSources,
        part: ViewPart,
        left_out: str,
    ) -> None:
        status, out, err = run_view(str(write_package()), part.value, data=make_sources())

        assert (status, err) == (EXIT_OK, "")
        assert f"{left_out}: there is no voice profile 'eleven_v3'" in out


class TestPartsNotWrittenYet:
    @pytest.mark.parametrize(("stage", "part", "writer"), NOT_WRITTEN)
    def test_a_part_that_a_later_stage_writes_is_refused_and_the_stage_is_named(
        self, run_view: RunView, write_cut: WriteCut, stage: str, part: ViewPart, writer: str
    ) -> None:
        package = write_cut(stage)

        status, out, err = run_view(str(package), part.value)

        assert (status, out) == (EXIT_USAGE, "")
        assert f"the stage {writer} (skill {SKILLS[writer]}) writes it" in err
        assert str(package) in err

    @pytest.mark.parametrize("mode", ["footage", "mixed"])
    def test_a_filmed_brief_without_its_clips_is_refused_and_the_stage_is_named(
        self, run_view: RunView, write_package: WritePackage, mode: str
    ) -> None:
        package = drop_part(write_package({"brief.mode": mode}, base="kitchen"), "footage")

        status, out, err = run_view(str(package), "brief")

        assert (status, out) == (EXIT_USAGE, "")
        assert f"footage is missing: the stage brief (skill {SKILLS['brief']}) writes it" in err

    @pytest.mark.parametrize("held", [None, "my own notes\n"])
    def test_the_file_asked_for_is_not_made_or_touched(
        self, run_view: RunView, write_cut: WriteCut, target: Path, held: str | None
    ) -> None:
        if held is not None:
            target.write_text(held, encoding="utf-8")

        status, out, _ = run_view(str(write_cut("brief")), "story", "--out", str(target))

        assert (status, out) == (EXIT_USAGE, "")
        assert (target.read_text(encoding="utf-8") if target.exists() else None) == held


class TestWritingToAFile:
    def test_a_file_that_is_not_there_is_made_and_the_answer_names_it(
        self, run_view: RunView, write_package: WritePackage, target: Path
    ) -> None:
        package = write_package()

        status, out, err = run_view(str(package), "shots", "--out", str(target))

        assert (status, err) == (EXIT_OK, "")
        assert out == f"wrote {target}: the shots view of harbour-morning\n"
        assert target.read_text(encoding="utf-8") == run_view(str(package), "shots")[1]

    def test_the_same_view_is_not_written_again(
        self, run_view: RunView, write_package: WritePackage, target: Path
    ) -> None:
        package = write_package()
        run_view(str(package), "shots", "--out", str(target))
        before = target.stat().st_mtime_ns

        status, out, err = run_view(str(package), "shots", "--out", str(target))

        assert (status, err) == (EXIT_OK, "")
        assert out == f"{target} already holds the shots view of harbour-morning\n"
        assert target.stat().st_mtime_ns == before

    def test_a_view_generated_before_is_kept_when_the_package_changed(
        self, run_view: RunView, write_package: WritePackage, target: Path
    ) -> None:
        run_view(str(write_package()), "shots", "--out", str(target))
        held = target.read_text(encoding="utf-8")
        changed = write_package({"shots[0].action": "A gull lands on the rail."})

        status, out, err = run_view(str(changed), "shots", "--out", str(target))

        assert (status, out) == (EXIT_EXISTS, "")
        assert f"{target} already exists and differs" in err
        assert "--replace" in err
        assert target.read_text(encoding="utf-8") == held

    def test_a_view_generated_before_is_replaced_by_the_changed_package_with_replace(
        self, run_view: RunView, write_package: WritePackage, target: Path
    ) -> None:
        run_view(str(write_package()), "shots", "--out", str(target))
        changed = write_package({"shots[0].action": "A gull lands on the rail."})

        status, out, err = run_view(str(changed), "shots", "--out", str(target), "--replace")

        assert (status, err) == (EXIT_OK, "")
        assert out == f"replaced {target}: the shots view of harbour-morning\n"
        assert "A gull lands on the rail." in target.read_text(encoding="utf-8")

    def test_the_answer_shows_a_name_with_a_control_character_made_visible(
        self, run_view: RunView, write_package: WritePackage, tmp_path: Path
    ) -> None:
        named = tmp_path / "shots\x1b[2J.md"

        status, out, _ = run_view(str(write_package()), "shots", "--out", str(named))

        assert status == EXIT_OK
        assert "\x1b" not in out
        assert named.exists()

    def test_a_folder_that_is_not_there_is_refused_and_not_made(
        self, run_view: RunView, write_package: WritePackage, tmp_path: Path
    ) -> None:
        gone = tmp_path / "gone" / "shots.md"

        status, out, err = run_view(str(write_package()), "shots", "--out", str(gone))

        assert (status, out) == (EXIT_USAGE, "")
        assert err == f"dramakit: the folder for the shots view does not exist: {gone.parent}\n"
        assert not gone.parent.exists()


class TestFilesThatAreNotViews:
    @pytest.mark.parametrize(
        "held",
        ["my own notes on the shots\n", "", ViewPart.STORY.mark + "\n# harbour-morning: story\n"],
        ids=["notes", "empty", "view of another part"],
    )
    def test_a_file_this_view_did_not_generate_is_left_as_it_is(
        self, run_view: RunView, write_package: WritePackage, target: Path, held: str
    ) -> None:
        target.write_text(held, encoding="utf-8")

        status, out, err = run_view(str(write_package()), "shots", "--out", str(target))

        assert (status, out) == (EXIT_EXISTS, "")
        assert err == (
            f"dramakit view: {target} does not begin with the line that the shots view writes, "
            "so it is not replaced\n"
        )
        assert target.read_text(encoding="utf-8") == held

    @pytest.mark.parametrize("name", ["harbour-morning.json", "harbour-morning.fountain"])
    def test_the_package_and_its_script_are_never_replaced(
        self, run_view: RunView, write_package: WritePackage, name: str
    ) -> None:
        package = write_package()
        held = package.parent / name
        before = held.read_bytes()

        status, out, _ = run_view(str(package), "shots", "--out", str(held))

        assert (status, out) == (EXIT_EXISTS, "")
        assert held.read_bytes() == before

    def test_a_folder_in_the_place_of_the_file_is_refused(
        self, run_view: RunView, write_package: WritePackage, target: Path
    ) -> None:
        target.mkdir()

        status, out, err = run_view(str(write_package()), "shots", "--out", str(target))

        assert (status, out) == (EXIT_EXISTS, "")
        assert err.endswith("so it is not replaced\n")
        assert target.is_dir()

    def test_a_name_with_a_control_character_is_shown_made_visible(
        self, run_view: RunView, write_package: WritePackage, tmp_path: Path
    ) -> None:
        notes = tmp_path / "notes\x1b[2J.md"
        notes.write_text("my notes\n", encoding="utf-8")

        status, _, err = run_view(str(write_package()), "shots", "--out", str(notes))

        assert status == EXIT_EXISTS
        assert "\x1b" not in err
        assert "notes?[2J.md" in err


class TestRefusals:
    def test_a_package_file_that_is_not_there_is_refused(
        self, run_view: RunView, tmp_path: Path
    ) -> None:
        status, out, err = run_view(str(tmp_path / "gone.json"), "brief")

        assert (status, out) == (EXIT_USAGE, "")
        assert "package file not found" in err

    def test_a_file_that_is_not_json_is_refused_and_named(
        self, run_view: RunView, tmp_path: Path
    ) -> None:
        broken = tmp_path / "broken.json"
        broken.write_text("{not json", encoding="utf-8")

        status, out, err = run_view(str(broken), "brief")

        assert (status, out) == (EXIT_USAGE, "")
        assert str(broken) in err

    @pytest.mark.parametrize("part", [ViewPart.SHOTS, ViewPart.AUDIO])
    def test_a_script_that_is_not_there_stops_the_views_that_read_it(
        self, run_view: RunView, write_package: WritePackage, part: ViewPart
    ) -> None:
        package = write_package()
        (package.parent / "harbour-morning.fountain").unlink()

        status, out, err = run_view(str(package), part.value)

        assert (status, out) == (EXIT_USAGE, "")
        assert "cannot read the script of harbour-morning" in err

    @pytest.mark.parametrize("part", [ViewPart.BRIEF, ViewPart.STORY, ViewPart.BIBLE])
    def test_a_view_that_does_not_read_the_script_does_not_need_it(
        self, run_view: RunView, write_package: WritePackage, part: ViewPart
    ) -> None:
        package = write_package()
        (package.parent / "harbour-morning.fountain").unlink()

        status, _, err = run_view(str(package), part.value)

        assert (status, err) == (EXIT_OK, "")


class TestArguments:
    def test_a_part_that_is_not_one_of_the_five_is_a_usage_error(
        self, run_view: RunView, write_package: WritePackage, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_view(str(write_package()), "scenes")

        assert stop.value.code == EXIT_USAGE
        assert "invalid choice: 'scenes'" in capsys.readouterr().err

    def test_the_part_is_required(self, run_view: RunView, write_package: WritePackage) -> None:
        with pytest.raises(SystemExit) as stop:
            run_view(str(write_package()))

        assert stop.value.code == EXIT_USAGE

    def test_the_view_has_no_json_form(
        self, run_view: RunView, write_package: WritePackage, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_view(str(write_package()), "shots", "--json")

        assert stop.value.code == EXIT_USAGE
        assert "unrecognized arguments: --json" in capsys.readouterr().err

    def test_the_help_names_the_parts_the_exit_statuses_and_the_rule_for_a_file(
        self, run_view: RunView, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_view("--help")

        shown = " ".join(capsys.readouterr().out.split())
        assert stop.value.code == EXIT_OK
        assert all(part.value in shown for part in ViewPart)
        assert "--out FILE" in shown
        assert "Exit status 0" in shown
        assert "3 when --out names a file that this view did not generate" in shown
        assert "--replace" in shown
