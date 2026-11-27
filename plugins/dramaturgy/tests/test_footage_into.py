"""`footage inventory --into`: the clips of an inventory written into the footage of a package."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.cli import EXIT_OK, EXIT_USAGE
from fixtures_package import PackageErrors, WritePackage
from footage_docs import Json, Media, PutFile, RunFootage, probe_text, unprobed
from footage_docs import put_file as put_file  # the fixture
from footage_docs import run_footage as run_footage  # the fixture
from stage_docs import drop_part

RunInto = Callable[..., tuple[int, str, str]]

FIRST = Media("/footage/A001_C003.mov")
SECOND = Media("/footage/A001_C007.mov", duration_s=12.5, audio=False)
STILL = Media("/footage/still.png", kind="image", duration_s=None, audio=False)
PROBE = probe_text(FIRST.entry(), SECOND.entry(), STILL.entry())
CLIPS = [
    {
        "id": "A001_C003",
        "file": "/footage/A001_C003.mov",
        "duration_s": 41.2,
        "fps": 30.0,
        "has_audio": True,
    },
    {
        "id": "A001_C007",
        "file": "/footage/A001_C007.mov",
        "duration_s": 12.5,
        "fps": 30.0,
        "has_audio": False,
    },
]
ANSWER = """\
inventory.json: dvr-probe inventory, 2 clips, 0 not probed, 1 not footage

clips:
  A001_C003  41.2 s  30 fps  audio     /footage/A001_C003.mov
  A001_C007  12.5 s  30 fps  no audio  /footage/A001_C007.mov

not footage, so not a clip:
  /footage/still.png: a still picture

into kitchen-recap.json:
  added A001_C003
  added A001_C007
footage of kitchen-recap.json: 2 clips, 2 added
"""

# The members of a package in the order of the contract, each with the ones that stand before it.
MEMBERS = [
    "contract_version",
    "package_id",
    "brief",
    "script",
    "characters",
    "locations",
    "props",
    "assets",
]
NO_LENGTH = "a plain list carries no duration; probe the file with `dvr-probe --json`"
# The least a file needs to be taken for a package.
SHELL = {"contract_version": "1", "package_id": "x", "brief": {}}


@pytest.fixture
def bare(write_package: WritePackage) -> Path:
    """The kitchen example as the brief stage leaves it before the inventory is written."""
    return drop_part(write_package(base="kitchen"), "footage")


@pytest.fixture
def run_into(put_file: PutFile, run_footage: RunFootage) -> RunInto:
    """Runs `footage inventory --into` over the package file with this inventory text."""

    def run(package: Path, probe: str = PROBE, *flags: str) -> tuple[int, str, str]:
        inventory = put_file("inventory.json", probe)
        return run_footage("inventory", str(inventory), "--into", str(package), *flags)

    return run


def footage_of(package: Path) -> list[Json]:
    return list(json.loads(package.read_text(encoding="utf-8"))["footage"])


class TestWritingTheClips:
    def test_the_clips_become_the_footage_of_the_package(
        self, bare: Path, run_into: RunInto
    ) -> None:
        status, _, err = run_into(bare)

        assert (status, err) == (EXIT_OK, "")
        assert footage_of(bare) == CLIPS

    def test_the_answer_lists_the_inventory_and_what_became_of_each_clip(
        self, bare: Path, run_into: RunInto
    ) -> None:
        assert run_into(bare) == (EXIT_OK, ANSWER, "")

    def test_the_package_still_fits_its_schema(
        self, bare: Path, run_into: RunInto, package_errors: PackageErrors
    ) -> None:
        run_into(bare)

        assert package_errors(json.loads(bare.read_text(encoding="utf-8"))) == []

    def test_a_single_clip_is_counted_in_the_singular(self, bare: Path, run_into: RunInto) -> None:
        _, out, _ = run_into(bare, probe_text(FIRST.entry()))

        assert out.splitlines()[-1] == "footage of kitchen-recap.json: 1 clip, 1 added"

    @pytest.mark.parametrize("held", [None, []], ids=["null", "empty list"])
    def test_a_footage_member_with_nothing_in_it_is_filled_where_it_stands(
        self, write_package: WritePackage, run_into: RunInto, held: object
    ) -> None:
        package = write_package({"footage": held}, base="kitchen")
        order = list(json.loads(package.read_text(encoding="utf-8")))

        run_into(package)

        assert list(json.loads(package.read_text(encoding="utf-8"))) == order
        assert footage_of(package) == CLIPS

    @pytest.mark.parametrize("last", range(3, len(MEMBERS) + 1))
    def test_a_new_member_goes_where_the_contract_has_it(
        self, tmp_path: Path, run_into: RunInto, package_schema: Json, last: int
    ) -> None:
        document: Json = {name: [] for name in [*MEMBERS[:last], "scenes", "tail"]}
        package = tmp_path / "shape.json"
        package.write_text(json.dumps(document), encoding="utf-8")

        run_into(package)

        written = list(json.loads(package.read_text(encoding="utf-8")))
        assert written == [name for name in package_schema["properties"] if name in written]
        assert written.index("footage") == last

    @pytest.mark.parametrize("indent", [2, 4, "\t", None])
    def test_the_file_is_written_in_the_layout_it_had(
        self, bare: Path, run_into: RunInto, indent: int | str | None
    ) -> None:
        document = json.loads(bare.read_text(encoding="utf-8"))
        bare.write_text(
            json.dumps(document, indent=indent, ensure_ascii=False) + "\n", encoding="utf-8"
        )

        run_into(bare)

        written = bare.read_text(encoding="utf-8")
        assert written == json.dumps(json.loads(written), indent=indent, ensure_ascii=False) + "\n"

    def test_a_file_name_is_written_as_the_inventory_has_it(
        self, bare: Path, run_into: RunInto
    ) -> None:
        probe = probe_text(Media("/съёмка/кухня 01.mov").entry())

        run_into(bare, probe)

        assert footage_of(bare)[0]["file"] == "/съёмка/кухня 01.mov"
        assert "/съёмка/кухня 01.mov" in bare.read_text(encoding="utf-8")


class TestClipsThePackageHolds:
    @pytest.fixture
    def kitchen_in_folder(self, tmp_path: Path, put_file: PutFile) -> str:
        """A probe of the two clips of the kitchen example where they lie beside the package."""
        first, second = Media(f"{tmp_path}/A001_C003.mov"), Media(f"{tmp_path}/A001_C007.mov")
        return probe_text(first.entry(), second.entry(), Media(f"{tmp_path}/dough.mov").entry())

    @pytest.mark.parametrize(
        "spelled",
        [
            lambda folder: "A001_C003.mov",
            lambda folder: f"{folder}/A001_C003.mov",
            lambda folder: "./A001_C003.mov",
            lambda folder: "takes/../A001_C003.mov",
        ],
        ids=["relative", "absolute", "dot", "parent"],
    )
    def test_a_clip_declared_by_hand_stays_as_it_is_whatever_its_file_is_called(
        self,
        tmp_path: Path,
        write_package: WritePackage,
        run_into: RunInto,
        kitchen_in_folder: str,
        spelled: Callable[[Path], str],
    ) -> None:
        package = write_package({"footage[0].file": spelled(tmp_path)}, base="kitchen")
        before = footage_of(package)

        status, out, _ = run_into(package, kitchen_in_folder)

        assert status == EXIT_OK
        assert footage_of(package)[:2] == before
        assert [clip["id"] for clip in footage_of(package)] == ["A001_C003", "A001_C007", "dough"]
        assert out.splitlines()[-4:] == [
            "  kept A001_C003 (the file is in footage already)",
            "  kept A001_C007 (the file is in footage already)",
            "  added dough",
            "footage of kitchen-recap.json: 3 clips, 1 added",
        ]

    def test_a_clip_declared_under_another_id_is_kept_under_it(
        self,
        tmp_path: Path,
        write_package: WritePackage,
        run_into: RunInto,
        kitchen_in_folder: str,
    ) -> None:
        package = write_package({"footage[0].id": "wall"}, base="kitchen")

        _, out, _ = run_into(package, kitchen_in_folder)

        assert "  kept wall (the file of A001_C003 is in footage already)" in out.splitlines()
        assert [clip["id"] for clip in footage_of(package)] == ["wall", "A001_C007", "dough"]

    def test_a_file_in_another_folder_is_another_clip_and_takes_a_number(
        self, write_package: WritePackage, run_into: RunInto
    ) -> None:
        package = write_package(base="kitchen")

        _, out, _ = run_into(package, probe_text(FIRST.entry()))

        assert "  added A001_C003-2 (A001_C003 is the id of another clip)" in out.splitlines()
        assert footage_of(package)[2:] == [{**CLIPS[0], "id": "A001_C003-2"}]

    def test_the_same_file_spelled_twice_is_added_once(
        self, tmp_path: Path, bare: Path, run_into: RunInto
    ) -> None:
        probe = probe_text(Media(f"{tmp_path}/a.mov").entry(), Media(f"{tmp_path}/./a.mov").entry())

        _, out, _ = run_into(bare, probe)

        assert [clip["id"] for clip in footage_of(bare)] == ["a"]
        assert out.splitlines()[-3:] == [
            "  added a",
            "  kept a (the file of a-2 is in footage already)",
            "footage of kitchen-recap.json: 1 clip, 1 added",
        ]

    def test_a_second_run_changes_nothing(self, bare: Path, run_into: RunInto) -> None:
        run_into(bare)
        before = bare.read_bytes()

        status, out, _ = run_into(bare)

        assert status == EXIT_OK
        assert bare.read_bytes() == before
        assert out.splitlines()[-1] == (
            "footage of kitchen-recap.json: 2 clips, nothing added, the file is as it was"
        )


class TestTheJsonAnswer:
    def test_the_inventory_is_followed_by_where_each_clip_went(
        self, write_package: WritePackage, run_into: RunInto
    ) -> None:
        package = write_package(base="kitchen")

        _, out, _ = run_into(package, probe_text(FIRST.entry()), "--json")

        assert json.loads(out)["into"] == {
            "package": "kitchen-recap.json",
            "written": True,
            "clips": 3,
            "placements": [{"source_id": "A001_C003", "id": "A001_C003-2", "added": True}],
        }

    def test_a_run_that_adds_nothing_says_it_wrote_nothing(
        self, bare: Path, run_into: RunInto
    ) -> None:
        run_into(bare)

        _, out, _ = run_into(bare, PROBE, "--json")

        assert json.loads(out)["into"]["written"] is False

    def test_without_into_the_answer_has_no_such_member(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        _, out, _ = run_footage("inventory", str(put_file("inventory.json", PROBE)), "--json")

        assert "into" not in json.loads(out)


UNUSABLE = [
    pytest.param(
        probe_text(FIRST.entry(), unprobed("/footage/broken.mov", "moov atom not found")),
        "the inventory has no length for 1 file, so no clip is written: "
        "/footage/broken.mov (not probed: moov atom not found)",
        id="a file not probed",
    ),
    pytest.param(
        "/footage/a.mov\n/footage/b.mov\n",
        "the inventory has no length for 2 files, so no clip is written: "
        f"/footage/a.mov ({NO_LENGTH}); /footage/b.mov ({NO_LENGTH})",
        id="a plain list",
    ),
    pytest.param(
        probe_text(*(unprobed(f"/footage/{number}.mov", "gone") for number in range(7))),
        "the inventory has no length for 7 files, so no clip is written: "
        + "; ".join(f"/footage/{number}.mov (not probed: gone)" for number in range(5))
        + "; and 2 more",
        id="more files than a message names",
    ),
    pytest.param(
        probe_text(STILL.entry(), Media("/footage/song.wav", kind="audio", duration_s=3.0).entry()),
        "the inventory holds no clip to write: /footage/still.png (a still picture); "
        "/footage/song.wav (sound only)",
        id="nothing but stills and sound",
    ),
]


class TestRefusals:
    @pytest.mark.parametrize(("probe", "message"), UNUSABLE)
    def test_an_inventory_with_no_length_to_write_is_refused_and_the_package_left_alone(
        self, bare: Path, run_into: RunInto, probe: str, message: str
    ) -> None:
        before = bare.read_bytes()

        status, out, err = run_into(bare, probe)

        assert (status, out, err) == (EXIT_USAGE, "", f"dramakit: {message}\n")
        assert bare.read_bytes() == before

    @pytest.mark.parametrize("probe", ["", "[]", "{}", "\n# a comment only\n"])
    def test_an_inventory_that_cannot_be_read_is_refused_before_the_package_is_opened(
        self, tmp_path: Path, run_into: RunInto, probe: str
    ) -> None:
        missing = tmp_path / "nowhere.json"

        status, out, err = run_into(missing, probe)

        assert (status, out) == (EXIT_USAGE, "")
        assert err.startswith("dramakit: inventory file ")
        assert "package file" not in err


OWN_PROBLEMS = [
    pytest.param(
        {"contract_version": "1", "package_id": "x"},
        "the package file {package} has no brief, so it is not a production package",
        id="no brief",
    ),
    pytest.param(
        {"brief": {}},
        "the package file {package} has no contract_version, so it is not a production package",
        id="no contract version",
    ),
    pytest.param(
        {**SHELL, "footage": {"id": "A001_C003"}},
        "footage of the package file {package} is not a list of clips",
        id="footage is an object",
    ),
    pytest.param(
        {**SHELL, "footage": "A001_C003.mov"},
        "footage of the package file {package} is not a list of clips",
        id="footage is text",
    ),
    pytest.param(
        {**SHELL, "footage": [{"id": "a", "file": "a.mov"}, "b.mov"]},
        "footage[1] of the package file {package} is not an object",
        id="a clip is text",
    ),
    pytest.param(
        {**SHELL, "footage": [{"file": "a.mov"}]},
        "footage[0] of the package file {package} has no id as text",
        id="a clip without an id",
    ),
    pytest.param(
        {**SHELL, "footage": [{"id": "a", "file": 7}]},
        "footage[0] of the package file {package} has no file as text",
        id="a clip with a number for its file",
    ),
]


class TestPackagesThatCannotTakeTheClips:
    @pytest.mark.parametrize(("document", "message"), OWN_PROBLEMS)
    def test_the_package_is_refused_with_the_place_of_the_problem_and_left_alone(
        self, tmp_path: Path, run_into: RunInto, document: Json, message: str
    ) -> None:
        package = tmp_path / "package.json"
        package.write_text(json.dumps(document), encoding="utf-8")

        status, out, err = run_into(package)

        assert (status, out) == (EXIT_USAGE, "")
        assert err == f"dramakit: {message.format(package=package)}\n"
        assert json.loads(package.read_text(encoding="utf-8")) == document

    @pytest.mark.parametrize("held", ["", "{not json", "[1, 2]", '"a package"'])
    def test_a_file_that_is_no_package_object_is_refused_with_its_path(
        self, tmp_path: Path, run_into: RunInto, held: str
    ) -> None:
        package = tmp_path / "package.json"
        package.write_text(held, encoding="utf-8")

        status, out, err = run_into(package)

        assert (status, out) == (EXIT_USAGE, "")
        assert err.startswith("dramakit: ")
        assert str(package) in err
        assert package.read_text(encoding="utf-8") == held

    def test_a_package_file_that_is_not_there_is_refused_and_not_made(
        self, tmp_path: Path, run_into: RunInto
    ) -> None:
        package = tmp_path / "package.json"

        status, out, err = run_into(package)

        assert (status, out) == (EXIT_USAGE, "")
        assert str(package) in err
        assert not package.exists()

    def test_the_inventory_given_as_the_package_is_not_written_into(
        self, tmp_path: Path, run_into: RunInto
    ) -> None:
        inventory = tmp_path / "inventory.json"

        status, _, err = run_into(inventory)

        assert status == EXIT_USAGE
        assert err == (
            f"dramakit: the package file {inventory} has no contract_version, "
            "so it is not a production package\n"
        )
        assert inventory.read_text(encoding="utf-8") == PROBE
