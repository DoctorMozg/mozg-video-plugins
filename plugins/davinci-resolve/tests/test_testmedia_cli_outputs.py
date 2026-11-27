"""dvr-testmedia dataset and sheet: what they print, and the checks that stop them early."""

from __future__ import annotations

from pathlib import Path

import pytest
from dvrkit import testmedia_cli
from dvrkit.testmedia_cli import PROG, main
from dvrkit.testmedia_kinds import ClipError, Scale
from dvrkit.testmedia_maker import ClipMismatchError
from dvrkit.testmedia_registry import dataset_named, dataset_names
from testmedia_cli_docs import DIGEST, MISMATCH, SHEET_BYTES, Fakes, Outcome, refusal
from testmedia_docs import leftovers

UNKNOWN_DATASET = "unknown dataset 'nope'; the datasets are: " + ", ".join(dataset_names())


@pytest.fixture
def fakes() -> Fakes:
    return Fakes.fresh()


@pytest.fixture
def recorded_logging(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Stands in for the logging set-up, so that a test does not reconfigure the real one."""
    calls: list[bool] = []
    monkeypatch.setattr(testmedia_cli, "configure_logging", calls.append)
    return calls


class TestDataset:
    @pytest.mark.parametrize(
        ("name", "extra", "scale"),
        [
            ("ai-batch", [], Scale.FULL),
            ("ai-batch", ["--scale", "small"], Scale.SMALL),
            ("footage", ["--scale", "full"], Scale.FULL),
            ("footage", ["--scale", "small"], Scale.SMALL),
        ],
    )
    def test_the_dataset_of_that_name_is_written_into_the_folder_at_that_scale(
        self, fakes: Fakes, tmp_path: Path, name: str, extra: list[str], scale: Scale
    ) -> None:
        fakes.run(["dataset", name, "--out", str(tmp_path / "set"), *extra])

        assert fakes.datasets.calls == [(dataset_named(name), tmp_path / "set", scale)]

    def test_the_folder_is_the_path_of_out_made_absolute(
        self, fakes: Fakes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        fakes.run(["dataset", "footage", "--out", "set"])

        assert [folder for _, folder, _ in fakes.datasets.calls] == [tmp_path / "set"]

    def test_it_lists_the_files_with_their_sizes_and_kinds_and_the_total(
        self, fakes: Fakes, tmp_path: Path
    ) -> None:
        folder = tmp_path / "set"

        outcome = fakes.run(["dataset", "ai-batch", "--out", str(folder)])

        assert outcome == Outcome(
            0,
            f"wrote the dataset ai-batch (full) into {folder}:\n"
            "  s01.mp4            100 bytes  plain-24n1\n"
            "  ledger.json         50 bytes\n"
            "150 bytes in all\n",
            "",
        )

    def test_a_longer_name_widens_the_column_of_the_names(
        self, fakes: Fakes, tmp_path: Path
    ) -> None:
        fakes.datasets.rows = (("s06_a1.mp4", 1234567, "damaged"), ("ledger.json", 5, None))

        out = fakes.run(["dataset", "ai-batch", "--out", str(tmp_path / "set")]).out

        assert out.splitlines()[1:3] == [
            "  s06_a1.mp4     1234567 bytes  damaged",
            "  ledger.json          5 bytes",
        ]

    def test_the_json_lists_the_files_and_the_total(self, fakes: Fakes, tmp_path: Path) -> None:
        folder = tmp_path / "set"

        document = fakes.run(["dataset", "ai-batch", "--out", str(folder), "--json"]).document()

        assert list(document) == ["ok", "dataset", "scale", "folder", "size", "files"]
        assert document == {
            "ok": True,
            "dataset": "ai-batch",
            "scale": "full",
            "folder": str(folder),
            "size": 150,
            "files": [
                {"name": "s01.mp4", "size": 100, "kind": "plain-24n1"},
                {"name": "ledger.json", "size": 50, "kind": None},
            ],
        }

    @pytest.mark.parametrize("scale", ["full", "small"])
    def test_the_scale_it_was_written_at_is_named_in_the_text_and_the_json(
        self, fakes: Fakes, tmp_path: Path, scale: str
    ) -> None:
        argv = ["dataset", "ai-batch", "--out", str(tmp_path / "set"), "--scale", scale]

        text = fakes.run(argv).out
        document = fakes.run([*argv, "--json"]).document()

        assert text.startswith(f"wrote the dataset ai-batch ({scale}) into ")
        assert document["scale"] == scale

    @pytest.mark.parametrize("name", ["Ai-Batch", "ai-batch ", "../ai-batch", "ai-batch/", ""])
    def test_a_dataset_is_found_by_its_exact_name_only(
        self, fakes: Fakes, tmp_path: Path, name: str
    ) -> None:
        outcome = fakes.run(["dataset", name, "--out", str(tmp_path / "set")])

        assert (outcome.code, outcome.out) == (2, "")
        assert outcome.err.startswith(f"{PROG}: ")
        assert fakes.untouched

    def test_an_unknown_dataset_ends_with_status_two_and_lists_the_known_ones(
        self, fakes: Fakes, tmp_path: Path
    ) -> None:
        outcome = fakes.run(["dataset", "nope", "--out", str(tmp_path / "set")])

        assert outcome == refusal(UNKNOWN_DATASET)
        assert fakes.untouched

    @pytest.mark.parametrize("flags", [[], ["--json"]], ids=["text", "json"])
    @pytest.mark.parametrize(
        "error",
        [ClipError("refusing to overwrite /work/set"), OSError("Permission denied")],
        ids=["clip error", "os error"],
    )
    def test_a_dataset_that_could_not_be_written_ends_with_status_two_and_says_why(
        self, fakes: Fakes, tmp_path: Path, error: Exception, flags: list[str]
    ) -> None:
        fakes.datasets.error = error

        outcome = fakes.run(["dataset", "ai-batch", "--out", str(tmp_path / "set"), *flags])

        assert outcome == refusal(str(error))

    def test_a_clip_that_breaks_its_claims_ends_the_dataset_with_status_one(
        self, fakes: Fakes, tmp_path: Path
    ) -> None:
        fakes.datasets.error = ClipMismatchError(MISMATCH)

        outcome = fakes.run(["dataset", "ai-batch", "--out", str(tmp_path / "set"), "--json"])

        assert (outcome.code, outcome.document()) == (1, {"ok": False, "error": MISMATCH})
        assert outcome.err == f"{PROG}: {MISMATCH}\n"


class TestSheet:
    def test_the_sheet_of_the_folder_is_drawn_to_the_target(
        self, fakes: Fakes, tmp_path: Path
    ) -> None:
        fakes.run(["sheet", str(tmp_path / "set"), "--out", str(tmp_path / "s.png")])

        assert fakes.sheets.calls == [(tmp_path / "set", tmp_path / "s.png")]

    def test_the_folder_and_the_target_are_made_absolute(
        self, fakes: Fakes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        fakes.run(["sheet", "set", "--out", "s.png"])

        assert fakes.sheets.calls == [(tmp_path / "set", tmp_path / "s.png")]

    def test_it_says_what_it_drew_and_how_big(self, fakes: Fakes, tmp_path: Path) -> None:
        sheet = tmp_path / "s.png"

        outcome = fakes.run(["sheet", str(tmp_path), "--out", str(sheet)])

        assert outcome == Outcome(0, f"drew {sheet}: 784x392, 2 clips, {SHEET_BYTES} bytes\n", "")

    def test_one_clip_is_not_called_clips(self, fakes: Fakes, tmp_path: Path) -> None:
        fakes.sheets.tiles = ("only.mp4",)

        out = fakes.run(["sheet", str(tmp_path), "--out", str(tmp_path / "s.png")]).out

        assert ": 784x392, 1 clip, " in out

    def test_the_json_has_the_size_the_tiles_and_the_hash(
        self, fakes: Fakes, tmp_path: Path
    ) -> None:
        sheet = tmp_path / "s.png"

        document = fakes.run(["sheet", str(tmp_path), "--out", str(sheet), "--json"]).document()

        assert list(document) == ["ok", "path", "width", "height", "tiles", "size", "sha256"]
        assert document == {
            "ok": True,
            "path": str(sheet),
            "width": 784,
            "height": 392,
            "tiles": ["a.mp4", "b.mp4"],
            "size": SHEET_BYTES,
            "sha256": DIGEST,
        }

    @pytest.mark.parametrize("flags", [[], ["--json"]], ids=["text", "json"])
    @pytest.mark.parametrize(
        "error",
        [ClipError("there are no .mp4 clips in /work/set to show"), OSError("Input/output error")],
        ids=["clip error", "os error"],
    )
    def test_a_sheet_that_could_not_be_drawn_ends_with_status_two_and_says_why(
        self, fakes: Fakes, tmp_path: Path, error: Exception, flags: list[str]
    ) -> None:
        fakes.sheets.error = error

        outcome = fakes.run(["sheet", str(tmp_path), "--out", str(tmp_path / "s.png"), *flags])

        assert outcome == refusal(str(error))


class TestTheRealMakersRefuseBeforeWritingAnything:
    """The standard workshop, stopped at its first check: no program is started in these."""

    @pytest.fixture(autouse=True)
    def quiet_logging(self, recorded_logging: list[bool]) -> None:
        """Keeps the real logging set-up out of these runs."""

    def run(self, capsys: pytest.CaptureFixture[str], *argv: str) -> Outcome:
        code = main(list(argv))
        shown = capsys.readouterr()
        return Outcome(code, shown.out, shown.err)

    def test_a_clip_is_not_made_over_a_file_that_is_there(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        taken = tmp_path / "a.mp4"
        taken.write_bytes(b"mine")

        outcome = self.run(capsys, "clip", "drift", "--out", str(taken))

        assert outcome == refusal(f"refusing to overwrite {taken}")
        assert (taken.read_bytes(), leftovers(tmp_path)) == (b"mine", ["a.mp4"])

    def test_nor_over_a_symbolic_link_that_leads_nowhere(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        dangling = tmp_path / "a.mp4"
        dangling.symlink_to(tmp_path / "not-there.mp4")

        outcome = self.run(capsys, "clip", "drift", "--out", str(dangling))

        assert outcome == refusal(f"refusing to overwrite {dangling}")
        assert (dangling.is_symlink(), leftovers(tmp_path)) == (True, ["a.mp4"])

    def test_nor_over_a_folder_of_that_name(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tmp_path / "a.mp4").mkdir()

        outcome = self.run(capsys, "clip", "drift", "--out", str(tmp_path / "a.mp4"))

        assert outcome == refusal(f"refusing to overwrite {tmp_path / 'a.mp4'}")

    def test_a_clip_needs_the_name_of_an_mp4_file(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        outcome = self.run(capsys, "clip", "drift", "--out", str(tmp_path / "a.mov"))

        assert outcome == refusal("a clip is an MP4 file, so its name must end in .mp4: a.mov")
        assert leftovers(tmp_path) == []

    def test_a_clip_needs_a_folder_to_go_into(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        outcome = self.run(capsys, "clip", "drift", "--out", str(tmp_path / "gone" / "a.mp4"))

        assert outcome == refusal(f"the folder of a.mp4 does not exist: {tmp_path / 'gone'}")
        assert leftovers(tmp_path) == []

    def test_a_dataset_is_not_made_in_a_folder_that_is_there(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        outcome = self.run(capsys, "dataset", "footage", "--out", str(tmp_path))

        assert outcome == refusal(f"refusing to overwrite {tmp_path}")
        assert leftovers(tmp_path) == []

    def test_a_dataset_needs_a_folder_to_go_into(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        outcome = self.run(capsys, "dataset", "footage", "--out", str(tmp_path / "gone" / "set"))

        assert outcome == refusal(f"the folder of set does not exist: {tmp_path / 'gone'}")

    def test_a_sheet_is_not_drawn_over_a_file_that_is_there(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tmp_path / "set").mkdir()
        taken = tmp_path / "s.png"
        taken.write_bytes(b"mine")

        outcome = self.run(capsys, "sheet", str(tmp_path / "set"), "--out", str(taken))

        assert outcome == refusal(f"refusing to overwrite {taken}")
        assert taken.read_bytes() == b"mine"

    def test_a_sheet_needs_the_name_of_a_png_file(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tmp_path / "set").mkdir()

        outcome = self.run(capsys, "sheet", str(tmp_path / "set"), "--out", str(tmp_path / "s.jpg"))

        assert outcome == refusal("a sheet is a PNG picture, so its name must end in .png: s.jpg")

    def test_a_sheet_needs_a_folder_to_show(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        outcome = self.run(
            capsys, "sheet", str(tmp_path / "gone"), "--out", str(tmp_path / "s.png")
        )

        assert outcome == refusal(f"{tmp_path / 'gone'} is not a folder")

    def test_a_sheet_needs_clips_in_the_folder(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tmp_path / "set").mkdir()
        (tmp_path / "set" / "notes.txt").write_text("not a clip")

        outcome = self.run(capsys, "sheet", str(tmp_path / "set"), "--out", str(tmp_path / "s.png"))

        assert outcome == refusal(f"there are no .mp4 clips in {tmp_path / 'set'} to show")
        assert leftovers(tmp_path) == ["set"]
