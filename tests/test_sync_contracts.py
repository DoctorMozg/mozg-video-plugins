"""Contract sync: each consumer holds a byte-identical copy, and any drift is reported."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Self

import pytest
import sync_contracts
from sync_contracts import PAGE_WRITERS, TREES, VENDORED, ContractSync, SyncError

RUNNER_USERS = "mediarun users"
PROBE_USERS = "mediaprobe users"

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_A = '{"title": "alpha-contract"}\n'
SCHEMA_B = '{"title": "beta-contract"}\n'
# Where a plugin's commands, hooks and skills live; tests and data do not count as readers.
READER_DIRS = ("src", "skills", "hooks", "bin", "scripts")
# dramakit names a copy by its contract alone, and bundled_contract() builds the file name.
NAMED_LOADER = b"def bundled_contract("
SHELL = "<style>\n/*@review.css*/\n</style>\n<script>\n/*@review.js*/\n</script>\n"
HELPER_TEXT = (
    '"""Writes a section.\n\nThe source lives in contracts/review-page/ and is copied."""\n'
)


class PluginText:
    """The files of one plugin, read once, to find which contract copies the plugin reads."""

    def __init__(self, folder: Path) -> None:
        shipped = [path for name in READER_DIRS for path in self._files(folder / name)]
        self._shipped = b"\n".join(path.read_bytes() for path in shipped)
        self._code = b"\n".join(path.read_bytes() for path in self._files(folder / "src"))

    @staticmethod
    def _files(folder: Path) -> list[Path]:
        # A compiled file keeps the literals of a line that is gone from the source.
        return [
            path
            for path in sorted(folder.rglob("*"))
            if path.is_file() and "__pycache__" not in path.parts
        ]

    def ships_a_reader_of(self, contract: str) -> bool:
        if f"{contract}.schema.json".encode() in self._shipped:
            return True
        return NAMED_LOADER in self._code and f'"{contract}"'.encode() in self._code


class SuiteBuilder:
    """Lays out a throwaway suite: contract sources, plugin folders and consumers.json."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.consumers: dict[str, object] = {}

    def contract(self, name: str, text: str, consumers: list[str] | None = None) -> Self:
        folder = self.root / "contracts" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "schema.json").write_text(text, encoding="utf-8")
        if consumers is not None:
            self.consumers[name] = consumers
        return self

    def plugins(self, *names: str) -> Self:
        for name in names:
            (self.root / "plugins" / name).mkdir(parents=True, exist_ok=True)
        return self

    def write_consumers(self, raw: str | None = None) -> ContractSync:
        path = self.root / "contracts" / "consumers.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(raw if raw is not None else json.dumps(self.consumers), encoding="utf-8")
        return ContractSync(self.root)

    def copy_path(self, plugin: str, contract: str) -> Path:
        return self.root / "plugins" / plugin / "data" / "contracts" / f"{contract}.schema.json"


class PageSuite(SuiteBuilder):
    """A suite whose plugins write sections of the review page."""

    def page(self, shell: str = SHELL, css: str = "body{}\n", js: str = "go();\n") -> Self:
        folder = self.root / "contracts" / "review-page"
        folder.mkdir(parents=True, exist_ok=True)
        for name, text in (("shell.html", shell), ("review.css", css), ("review.js", js)):
            (folder / name).write_text(text, encoding="utf-8")
        (folder / "review_page_io.py").write_text(HELPER_TEXT, encoding="utf-8")
        self.consumers[PAGE_WRITERS] = ["one", "two"]
        return self.contract("review-page", SCHEMA_A, ["one", "two"])

    def package(self, plugin: str, name: str) -> Path:
        folder = self.root / "plugins" / plugin / "src" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "__init__.py").write_text("", encoding="utf-8")
        return folder

    def page_copy(self, plugin: str) -> Path:
        return self.root / "plugins" / plugin / "data" / "review-page" / "index.html"


@pytest.fixture
def page_suite(tmp_path: Path) -> PageSuite:
    suite = PageSuite(tmp_path)
    suite.plugins("one", "two")
    suite.package("one", "onekit")
    suite.package("two", "twokit")
    return suite


@pytest.fixture
def suite(tmp_path: Path) -> SuiteBuilder:
    return SuiteBuilder(tmp_path)


@pytest.fixture
def two_plugin_suite(suite: SuiteBuilder) -> SuiteBuilder:
    suite.plugins("one", "two")
    suite.contract("alpha", SCHEMA_A, ["one", "two"]).contract("beta", SCHEMA_B, ["two"])
    return suite


@pytest.fixture(scope="module")
def schema_consumers() -> dict[str, list[str]]:
    found: dict[str, list[str]] = json.loads(
        (REPO_ROOT / "contracts" / "consumers.json").read_text(encoding="utf-8")
    )
    del found[PAGE_WRITERS]
    for group in (*VENDORED, *TREES):
        del found[group.users_key]
    return found


@pytest.fixture(scope="module")
def plugin_text(schema_consumers: dict[str, list[str]]) -> dict[str, PluginText]:
    plugins = sorted({plugin for listed in schema_consumers.values() for plugin in listed})
    return {plugin: PluginText(REPO_ROOT / "plugins" / plugin) for plugin in plugins}


class TestApply:
    def test_every_consumer_gets_a_byte_identical_copy(
        self, two_plugin_suite: SuiteBuilder
    ) -> None:
        sync = two_plugin_suite.write_consumers()
        written = sync.apply()
        assert len(written) == 3
        assert two_plugin_suite.copy_path("one", "alpha").read_text(encoding="utf-8") == SCHEMA_A
        assert two_plugin_suite.copy_path("two", "alpha").read_text(encoding="utf-8") == SCHEMA_A
        assert two_plugin_suite.copy_path("two", "beta").read_text(encoding="utf-8") == SCHEMA_B

    def test_plugin_gets_only_the_contracts_it_consumes(
        self, two_plugin_suite: SuiteBuilder
    ) -> None:
        two_plugin_suite.write_consumers().apply()
        assert not two_plugin_suite.copy_path("one", "beta").exists()

    def test_second_run_writes_nothing(self, two_plugin_suite: SuiteBuilder) -> None:
        sync = two_plugin_suite.write_consumers()
        sync.apply()
        assert sync.apply() == []

    def test_edited_copy_is_overwritten_from_the_source(
        self, two_plugin_suite: SuiteBuilder
    ) -> None:
        sync = two_plugin_suite.write_consumers()
        sync.apply()
        edited = two_plugin_suite.copy_path("one", "alpha")
        edited.write_text("hand edit", encoding="utf-8")
        assert sync.apply() == [edited]
        assert edited.read_text(encoding="utf-8") == SCHEMA_A

    def test_source_change_reaches_every_copy(self, two_plugin_suite: SuiteBuilder) -> None:
        sync = two_plugin_suite.write_consumers()
        sync.apply()
        two_plugin_suite.contract("alpha", '{"title": "alpha-v2"}\n')
        assert len(sync.apply()) == 2
        assert "alpha-v2" in two_plugin_suite.copy_path("two", "alpha").read_text(encoding="utf-8")

    def test_unrelated_files_in_the_copy_folder_are_left_alone(
        self, two_plugin_suite: SuiteBuilder
    ) -> None:
        sync = two_plugin_suite.write_consumers()
        sync.apply()
        own = two_plugin_suite.copy_path("one", "alpha").with_name("notes.txt")
        own.write_text("keep", encoding="utf-8")
        sync.apply()
        assert own.read_text(encoding="utf-8") == "keep"


class TestDrift:
    def test_fresh_copies_report_no_drift(self, two_plugin_suite: SuiteBuilder) -> None:
        sync = two_plugin_suite.write_consumers()
        sync.apply()
        assert sync.drift() == []

    def test_missing_copy_is_reported(self, two_plugin_suite: SuiteBuilder) -> None:
        problems = two_plugin_suite.write_consumers().drift()
        assert len(problems) == 3
        assert all("is missing" in problem for problem in problems)

    def test_edited_copy_is_reported_as_different(self, two_plugin_suite: SuiteBuilder) -> None:
        sync = two_plugin_suite.write_consumers()
        sync.apply()
        two_plugin_suite.copy_path("two", "beta").write_text("{}", encoding="utf-8")
        assert sync.drift() == [
            "plugins/two/data/contracts/beta.schema.json is different (run tools/sync_contracts.py)"
        ]

    def test_copy_nobody_consumes_is_reported_as_stale(
        self, two_plugin_suite: SuiteBuilder
    ) -> None:
        sync = two_plugin_suite.write_consumers()
        sync.apply()
        stale = two_plugin_suite.copy_path("one", "beta")
        stale.write_text(SCHEMA_B, encoding="utf-8")
        assert sync.drift() == [
            "plugins/one/data/contracts/beta.schema.json is not listed in "
            "contracts/consumers.json; remove it by hand"
        ]
        assert stale.exists()


class TestConfigErrors:
    def test_missing_consumers_file(self, suite: SuiteBuilder) -> None:
        with pytest.raises(SyncError, match=r"consumers\.json is missing"):
            ContractSync(suite.root).copies()

    def test_malformed_consumers_file(self, suite: SuiteBuilder) -> None:
        with pytest.raises(SyncError, match="cannot be read"):
            suite.write_consumers("{not json").copies()

    @pytest.mark.parametrize(
        ("raw", "message"),
        [
            ("[]", "must hold a JSON object"),
            ('{"alpha": "one"}', "non-empty list"),
            ('{"alpha": []}', "non-empty list"),
            ('{"alpha": ["one", 3]}', "not text"),
            ('{"alpha": [""]}', "not text"),
            ('{"alpha": ["one", "one"]}', "lists a plugin twice"),
            ('{"alpha": ["one"], "review-page writers": []}', "non-empty list"),
        ],
    )
    def test_bad_consumers_shape(self, suite: SuiteBuilder, raw: str, message: str) -> None:
        suite.plugins("one").contract("alpha", SCHEMA_A)
        with pytest.raises(SyncError, match=message):
            suite.write_consumers(raw).copies()

    def test_unknown_plugin_is_rejected(self, suite: SuiteBuilder) -> None:
        suite.contract("alpha", SCHEMA_A, ["ghost"])
        with pytest.raises(SyncError, match="unknown plugin ghost"):
            suite.write_consumers().copies()

    def test_listed_contract_without_a_schema_is_rejected(self, suite: SuiteBuilder) -> None:
        suite.plugins("one")
        suite.consumers["alpha"] = ["one"]
        with pytest.raises(SyncError, match=r"alpha, but .* does not exist"):
            suite.write_consumers().copies()

    def test_contract_missing_from_consumers_is_rejected(self, suite: SuiteBuilder) -> None:
        suite.plugins("one").contract("alpha", SCHEMA_A, ["one"]).contract("beta", SCHEMA_B)
        with pytest.raises(SyncError, match="does not list contract beta"):
            suite.write_consumers().copies()

    def test_root_must_be_a_directory(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="not a directory"):
            ContractSync(tmp_path / "absent")


class TestCli:
    def test_sync_copies_and_exits_zero(
        self, two_plugin_suite: SuiteBuilder, capsys: pytest.CaptureFixture[str]
    ) -> None:
        two_plugin_suite.write_consumers()
        assert sync_contracts.main(["--root", str(two_plugin_suite.root)]) == 0
        assert capsys.readouterr().out.count("copied plugins/") == 3

    def test_check_passes_after_sync(self, two_plugin_suite: SuiteBuilder) -> None:
        two_plugin_suite.write_consumers()
        sync_contracts.main(["--root", str(two_plugin_suite.root)])
        assert sync_contracts.main(["--check", "--root", str(two_plugin_suite.root)]) == 0

    def test_check_fails_on_drift_and_writes_nothing(
        self, two_plugin_suite: SuiteBuilder, capsys: pytest.CaptureFixture[str]
    ) -> None:
        two_plugin_suite.write_consumers()
        assert sync_contracts.main(["--check", "--root", str(two_plugin_suite.root)]) == 1
        assert "contract drift: plugins/one/data/contracts/alpha.schema.json is missing" in (
            capsys.readouterr().err
        )
        assert not two_plugin_suite.copy_path("one", "alpha").exists()

    def test_sync_still_fails_when_a_stale_copy_needs_a_person(
        self, two_plugin_suite: SuiteBuilder
    ) -> None:
        two_plugin_suite.write_consumers()
        sync_contracts.main(["--root", str(two_plugin_suite.root)])
        two_plugin_suite.copy_path("one", "beta").write_text(SCHEMA_B, encoding="utf-8")
        assert sync_contracts.main(["--root", str(two_plugin_suite.root)]) == 1

    def test_config_error_exits_two(
        self, suite: SuiteBuilder, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert sync_contracts.main(["--root", str(suite.root)]) == 2
        assert "sync_contracts: " in capsys.readouterr().err

    def test_missing_root_exits_two(self, tmp_path: Path) -> None:
        assert sync_contracts.main(["--root", str(tmp_path / "absent")]) == 2


class TestReviewPage:
    def test_each_writer_gets_the_built_page_and_the_helper_in_its_package(
        self, page_suite: PageSuite
    ) -> None:
        sync = page_suite.page().write_consumers()
        sync.apply()
        built = page_suite.page_copy("one").read_text(encoding="utf-8")
        assert built == "<style>\nbody{}\n</style>\n<script>\ngo();\n</script>\n"
        assert page_suite.page_copy("two").read_text(encoding="utf-8") == built
        helper = page_suite.root / "plugins" / "two" / "src" / "twokit" / "review_page_io.py"
        assert helper.read_text(encoding="utf-8") == HELPER_TEXT
        assert sync.drift() == []

    def test_an_edited_page_copy_is_drift(self, page_suite: PageSuite) -> None:
        sync = page_suite.page().write_consumers()
        sync.apply()
        page_suite.page_copy("one").write_text("edited", encoding="utf-8")
        assert sync.drift() == [
            "plugins/one/data/review-page/index.html is different (run tools/sync_contracts.py)"
        ]

    def test_a_page_copy_in_a_plugin_that_writes_no_section_is_stale(
        self, page_suite: PageSuite
    ) -> None:
        sync = page_suite.page().write_consumers()
        stray = page_suite.root / "plugins" / "three" / "data" / "review-page" / "index.html"
        stray.parent.mkdir(parents=True)
        stray.write_text("old", encoding="utf-8")
        sync.apply()
        assert sync.drift() == [
            "plugins/three/data/review-page/index.html is not listed in "
            "contracts/consumers.json; remove it by hand"
        ]

    def test_a_writer_that_skips_the_schema_gets_the_page_and_the_helper_alone(
        self, page_suite: PageSuite
    ) -> None:
        page_suite.page().consumers["review-page"] = ["one"]
        sync = page_suite.write_consumers()
        sync.apply()
        assert page_suite.page_copy("two").is_file()
        helper = page_suite.root / "plugins" / "two" / "src" / "twokit" / "review_page_io.py"
        assert helper.read_text(encoding="utf-8") == HELPER_TEXT
        assert not page_suite.copy_path("two", "review-page").exists()
        assert page_suite.copy_path("one", "review-page").is_file()
        assert sync.drift() == []

    def test_a_schema_copy_left_in_a_writer_that_skips_the_schema_is_stale(
        self, page_suite: PageSuite
    ) -> None:
        page_suite.page().consumers["review-page"] = ["one"]
        sync = page_suite.write_consumers()
        sync.apply()
        left = page_suite.copy_path("two", "review-page")
        left.parent.mkdir(parents=True)
        left.write_text(SCHEMA_A, encoding="utf-8")
        assert sync.apply() == []
        assert sync.drift() == [
            "plugins/two/data/contracts/review-page.schema.json is not listed in "
            "contracts/consumers.json; remove it by hand"
        ]
        assert left.exists()

    @pytest.mark.parametrize(
        "writers", [{PAGE_WRITERS: ["one"]}, {}], ids=["a writer missing", "no writers listed"]
    )
    def test_a_plugin_that_takes_the_schema_but_writes_no_section_is_refused(
        self, page_suite: PageSuite, writers: dict[str, list[str]]
    ) -> None:
        page_suite.page().consumers.pop(PAGE_WRITERS)
        page_suite.consumers.update(writers)
        with pytest.raises(SyncError, match='two takes the review-page schema but is not among "'):
            page_suite.write_consumers().copies()

    def test_an_unknown_writer_is_rejected(self, page_suite: PageSuite) -> None:
        page_suite.page().consumers[PAGE_WRITERS] = ["one", "two", "ghost"]
        with pytest.raises(SyncError, match='"review-page writers" lists unknown plugin ghost'):
            page_suite.write_consumers().copies()

    def test_a_module_of_the_plugin_under_the_helpers_name_is_never_replaced(
        self, page_suite: PageSuite
    ) -> None:
        sync = page_suite.page().write_consumers()
        own = page_suite.root / "plugins" / "one" / "src" / "onekit" / "review_page_io.py"
        own.write_text('"""A module of the plugin itself."""\n', encoding="utf-8")
        with pytest.raises(SyncError, match="is a module of the plugin, not a copy"):
            sync.apply()
        assert own.read_text(encoding="utf-8") == '"""A module of the plugin itself."""\n'

    @pytest.mark.parametrize(
        ("part", "text"),
        [("css", "a{}</style><b>"), ("js", "x = '</script>';")],
        ids=["style", "script"],
    )
    def test_a_part_that_closes_its_own_tag_is_refused(
        self, page_suite: PageSuite, part: str, text: str
    ) -> None:
        sync = page_suite.page(**{part: text}).write_consumers()
        with pytest.raises(SyncError, match="closes its own tag"):
            sync.copies()

    @pytest.mark.parametrize(
        "shell",
        ["<script>/*@review.js*/</script>", SHELL + "/*@review.css*/"],
        ids=["a marker missing", "a marker twice"],
    )
    def test_the_frame_holds_each_marker_once(self, page_suite: PageSuite, shell: str) -> None:
        sync = page_suite.page(shell=shell).write_consumers()
        with pytest.raises(SyncError, match="exactly once"):
            sync.copies()

    def test_a_plugin_with_two_packages_cannot_take_the_helper(self, page_suite: PageSuite) -> None:
        page_suite.package("one", "otherkit")
        sync = page_suite.page().write_consumers()
        with pytest.raises(SyncError, match="must hold exactly one package; it holds 2"):
            sync.copies()

    def test_a_helper_that_does_not_name_its_source_is_refused(self, page_suite: PageSuite) -> None:
        sync = page_suite.page().write_consumers()
        (page_suite.root / "contracts" / "review-page" / "review_page_io.py").write_text(
            '"""Writes a section."""\n', encoding="utf-8"
        )
        with pytest.raises(SyncError, match="must say where its source lives"):
            sync.copies()


RUNNER_TEXT = '"""Runs a tool.\n\nThe source lives in contracts/mediarun/ and is copied."""\n'


class TestRunnerCopies:
    @pytest.fixture
    def runner_suite(self, page_suite: PageSuite) -> PageSuite:
        folder = page_suite.root / "contracts" / "mediarun"
        folder.mkdir(parents=True)
        (folder / "mediarun.py").write_text(RUNNER_TEXT, encoding="utf-8")
        page_suite.consumers[RUNNER_USERS] = ["one", "two"]
        return page_suite

    def copy_of(self, suite: PageSuite, plugin: str, package: str) -> Path:
        return suite.root / "plugins" / plugin / "src" / package / "mediarun.py"

    def test_each_user_gets_an_identical_copy_in_its_package(self, runner_suite: PageSuite) -> None:
        sync = runner_suite.write_consumers()
        sync.apply()
        assert self.copy_of(runner_suite, "one", "onekit").read_text() == RUNNER_TEXT
        assert self.copy_of(runner_suite, "two", "twokit").read_text() == RUNNER_TEXT
        assert sync.drift() == []

    def test_a_hand_edited_copy_fails_the_check_and_fix_restores_it(
        self, runner_suite: PageSuite
    ) -> None:
        runner_suite.write_consumers().apply()
        edited = self.copy_of(runner_suite, "one", "onekit")
        edited.write_text(RUNNER_TEXT + "TIMEOUT = 1\n", encoding="utf-8")
        assert sync_contracts.main(["--root", str(runner_suite.root), "--check"]) == 1
        assert sync_contracts.main(["--root", str(runner_suite.root)]) == 0
        assert edited.read_text() == RUNNER_TEXT

    def test_a_copy_in_a_plugin_that_is_not_listed_is_stale(self, runner_suite: PageSuite) -> None:
        runner_suite.consumers[RUNNER_USERS] = ["one"]
        sync = runner_suite.write_consumers()
        sync.apply()
        stray = self.copy_of(runner_suite, "two", "twokit")
        stray.write_text(RUNNER_TEXT, encoding="utf-8")
        assert sync.drift() == [
            "plugins/two/src/twokit/mediarun.py is not listed in contracts/consumers.json; "
            "remove it by hand"
        ]

    def test_a_module_of_the_plugin_under_the_runners_name_is_never_replaced(
        self, runner_suite: PageSuite
    ) -> None:
        sync = runner_suite.write_consumers()
        own = self.copy_of(runner_suite, "one", "onekit")
        own.write_text('"""A module of the plugin itself."""\n', encoding="utf-8")
        with pytest.raises(SyncError, match="is a module of the plugin, not a copy"):
            sync.apply()

    def test_a_module_of_a_plugin_that_is_not_a_user_is_not_drift(
        self, runner_suite: PageSuite
    ) -> None:
        runner_suite.consumers[RUNNER_USERS] = ["one"]
        sync = runner_suite.write_consumers()
        sync.apply()
        self.copy_of(runner_suite, "two", "twokit").write_text(
            '"""A module of the plugin itself."""\n', encoding="utf-8"
        )
        assert sync.drift() == []


PROBE_MARK = "The source lives in contracts/mediaprobe/ and is copied."
PROBE_TEXTS = {
    "media_probe.py": f'"""Measures.\n\n{PROBE_MARK}"""\n',
    "video_probe.py": f'"""Sizes.\n\n{PROBE_MARK}"""\n',
}


class TestProbeCopies:
    @pytest.fixture
    def probe_suite(self, page_suite: PageSuite) -> PageSuite:
        folder = page_suite.root / "contracts" / "mediaprobe"
        folder.mkdir(parents=True)
        for name, text in PROBE_TEXTS.items():
            (folder / name).write_text(text, encoding="utf-8")
        page_suite.consumers[PROBE_USERS] = ["one", "two"]
        return page_suite

    def copy_of(self, suite: PageSuite, plugin: str, package: str, name: str) -> Path:
        return suite.root / "plugins" / plugin / "src" / package / name

    def test_each_user_gets_identical_copies_of_both_modules(self, probe_suite: PageSuite) -> None:
        sync = probe_suite.write_consumers()
        sync.apply()
        for plugin, package in (("one", "onekit"), ("two", "twokit")):
            for name, text in PROBE_TEXTS.items():
                assert self.copy_of(probe_suite, plugin, package, name).read_text() == text
        assert sync.drift() == []

    def test_a_hand_edited_copy_fails_the_check_and_fix_restores_it(
        self, probe_suite: PageSuite
    ) -> None:
        probe_suite.write_consumers().apply()
        edited = self.copy_of(probe_suite, "one", "onekit", "video_probe.py")
        edited.write_text(PROBE_TEXTS["video_probe.py"] + "X = 1\n", encoding="utf-8")
        assert sync_contracts.main(["--root", str(probe_suite.root), "--check"]) == 1
        assert sync_contracts.main(["--root", str(probe_suite.root)]) == 0
        assert edited.read_text() == PROBE_TEXTS["video_probe.py"]

    def test_a_copy_in_a_plugin_that_is_not_listed_is_stale(self, probe_suite: PageSuite) -> None:
        probe_suite.consumers[PROBE_USERS] = ["one"]
        sync = probe_suite.write_consumers()
        sync.apply()
        stray = self.copy_of(probe_suite, "two", "twokit", "media_probe.py")
        stray.write_text(PROBE_TEXTS["media_probe.py"], encoding="utf-8")
        assert sync.drift() == [
            "plugins/two/src/twokit/media_probe.py is not listed in contracts/consumers.json; "
            "remove it by hand"
        ]

    def test_a_module_of_the_plugin_under_a_probe_name_is_never_replaced(
        self, probe_suite: PageSuite
    ) -> None:
        sync = probe_suite.write_consumers()
        own = self.copy_of(probe_suite, "one", "onekit", "media_probe.py")
        own.write_text('"""A module of the plugin itself."""\n', encoding="utf-8")
        with pytest.raises(SyncError, match="is a module of the plugin, not a copy"):
            sync.apply()


WEIGHTS_USERS = "weights users"
WEIGHTS_TEXT = '"""Fetches.\n\nThe source lives in contracts/weights/ and is copied."""\n'
PINS_TEXT = '{"schema_version": 1, "models": []}\n'


class TestWeightsCopies:
    @pytest.fixture
    def weights_suite(self, page_suite: PageSuite) -> PageSuite:
        folder = page_suite.root / "contracts" / "weights"
        folder.mkdir(parents=True)
        (folder / "weights.py").write_text(WEIGHTS_TEXT, encoding="utf-8")
        (folder / "weights.json").write_text(PINS_TEXT, encoding="utf-8")
        page_suite.consumers[WEIGHTS_USERS] = ["one", "two"]
        return page_suite

    def test_each_user_gets_the_module_in_its_package_and_the_pins_in_data(
        self, weights_suite: PageSuite
    ) -> None:
        sync = weights_suite.write_consumers()
        sync.apply()
        plugin = weights_suite.root / "plugins" / "two"
        assert (plugin / "src" / "twokit" / "weights.py").read_text() == WEIGHTS_TEXT
        assert (plugin / "data" / "weights.json").read_text() == PINS_TEXT
        assert sync.drift() == []

    def test_a_hand_edited_pin_fails_the_check_and_fix_restores_it(
        self, weights_suite: PageSuite
    ) -> None:
        weights_suite.write_consumers().apply()
        pins = weights_suite.root / "plugins" / "one" / "data" / "weights.json"
        pins.write_text('{"schema_version": 1, "models": [{"name": "x"}]}\n', encoding="utf-8")
        assert sync_contracts.main(["--root", str(weights_suite.root), "--check"]) == 1
        assert sync_contracts.main(["--root", str(weights_suite.root)]) == 0
        assert pins.read_text() == PINS_TEXT

    def test_pins_in_a_plugin_that_is_not_listed_are_stale(self, weights_suite: PageSuite) -> None:
        weights_suite.consumers[WEIGHTS_USERS] = ["one"]
        sync = weights_suite.write_consumers()
        sync.apply()
        stray = weights_suite.root / "plugins" / "two" / "data" / "weights.json"
        stray.parent.mkdir(parents=True, exist_ok=True)
        stray.write_text(PINS_TEXT, encoding="utf-8")
        assert sync.drift() == [
            "plugins/two/data/weights.json is not listed in contracts/consumers.json; "
            "remove it by hand"
        ]


THREE_USERS = "three users"


class TestTreeCopies:
    @pytest.fixture
    def tree_suite(self, suite: SuiteBuilder) -> SuiteBuilder:
        suite.plugins("one", "two")
        source = suite.root / "contracts" / "three"
        (source / "three" / "addons").mkdir(parents=True)
        (source / "three.json").write_text('{"files": {}}\n', encoding="utf-8")
        (source / "three" / "three.module.js").write_text("export {};  \n", encoding="utf-8")
        (source / "three" / "addons" / "Pass.js").write_bytes(b"no final newline")
        suite.consumers[THREE_USERS] = ["one", "two"]
        return suite

    def test_each_user_gets_every_file_byte_for_byte_under_data_vendor(
        self, tree_suite: SuiteBuilder
    ) -> None:
        sync = tree_suite.write_consumers()
        sync.apply()
        vendor = tree_suite.root / "plugins" / "two" / "data" / "vendor"
        assert (vendor / "three" / "three.module.js").read_text() == "export {};  \n"
        assert (vendor / "three" / "addons" / "Pass.js").read_bytes() == b"no final newline"
        assert (vendor / "three.json").is_file()
        assert sync.drift() == []

    def test_a_file_dropped_from_the_source_is_stale_in_every_copy(
        self, tree_suite: SuiteBuilder
    ) -> None:
        sync = tree_suite.write_consumers()
        sync.apply()
        (tree_suite.root / "contracts" / "three" / "three" / "addons" / "Pass.js").unlink()
        assert sync.drift() == [
            f"plugins/{plugin}/data/vendor/three/addons/Pass.js is not listed in "
            "contracts/consumers.json; remove it by hand"
            for plugin in ("one", "two")
        ]

    def test_another_library_beside_the_tree_is_left_alone(self, tree_suite: SuiteBuilder) -> None:
        other = tree_suite.root / "plugins" / "one" / "data" / "vendor" / "flubber" / "f.js"
        other.parent.mkdir(parents=True)
        other.write_text("x\n", encoding="utf-8")
        sync = tree_suite.write_consumers()
        sync.apply()
        assert sync.drift() == []
        assert other.read_text() == "x\n"

    def test_a_hand_edited_copy_fails_the_check_and_fix_restores_it(
        self, tree_suite: SuiteBuilder
    ) -> None:
        tree_suite.write_consumers().apply()
        copy = tree_suite.root / "plugins" / "one" / "data" / "vendor" / "three" / "three.module.js"
        copy.write_text("export {};\n", encoding="utf-8")
        assert sync_contracts.main(["--root", str(tree_suite.root), "--check"]) == 1
        assert sync_contracts.main(["--root", str(tree_suite.root)]) == 0
        assert copy.read_text() == "export {};  \n"

    def test_users_without_a_source_folder_are_refused(self, suite: SuiteBuilder) -> None:
        suite.plugins("one")
        suite.consumers[THREE_USERS] = ["one"]
        with pytest.raises(SyncError, match="contracts/three is missing"):
            suite.write_consumers().copies()


class TestRealSuite:
    def test_plugin_copies_match_the_contract_sources(self) -> None:
        assert ContractSync(REPO_ROOT).drift() == []

    def test_every_listed_consumer_reads_its_copy(
        self, schema_consumers: dict[str, list[str]], plugin_text: dict[str, PluginText]
    ) -> None:
        unread = [
            f"{plugin}: nothing in {', '.join(READER_DIRS)} reads {contract}.schema.json"
            for contract, plugins in schema_consumers.items()
            for plugin in plugins
            if not plugin_text[plugin].ships_a_reader_of(contract)
        ]
        assert unread == []
