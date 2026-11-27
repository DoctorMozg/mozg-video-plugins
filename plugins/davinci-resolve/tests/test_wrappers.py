"""The dvr-* wrapper scripts and the launcher they start: the command built, the limit, refusals."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import pytest
from dvrkit.optional import MissingPackageError, install_text, require_package

BIN = Path(__file__).resolve().parents[1] / "bin"
SRC = BIN.parent / "src"
LAUNCHER = BIN / "_dvr_run.py"
BASH = shutil.which("bash") or "/bin/bash"
# Stands in for `timeout`: records its arguments and exits with the code the test asks for.
TIMEOUT_STUB = """#!/bin/sh
printf '%s\\n' "$@" > "$STUB_ARGS"
exit "${STUB_EXIT:-0}"
"""
# Stands in for python3 in a run that has to hit the time limit.
SLEEPING_PYTHON = """#!/bin/sh
exec sleep 30
"""
DIALOG_HINT = "; a dialog may be blocking Resolve"


@dataclass(frozen=True)
class Wrapper:
    """What sets one wrapper apart; the wiring is tested on each, the shared script on a few."""

    name: str
    module: str
    limit_variable: str
    limit: int
    sample: tuple[str, ...]
    # Added after "no result within N s"; only a tool that talks to Resolve blames a dialog.
    hint: str = DIALOG_HINT

    @property
    def path(self) -> Path:
        return BIN / self.name


DOCTOR = Wrapper("dvr-doctor", "dvrkit.doctor_cli", "DVR_DOCTOR_TIMEOUT", 60, ("status", "--json"))
BACKUP = Wrapper("dvr-backup", "dvrkit.backup_cli", "DVR_BACKUP_TIMEOUT", 120, ("--label", "x"))
PROJECT = Wrapper(
    "dvr-project", "dvrkit.project_cli", "DVR_PROJECT_TIMEOUT", 180, ("open", "--project", "x")
)
INIT = Wrapper("dvr-init", "dvrkit.init_cli", "DVR_INIT_TIMEOUT", 60, ("detect", "--json"))
DELIVER = Wrapper(
    "dvr-deliver", "dvrkit.deliver_cli", "DVR_DELIVER_TIMEOUT", 6000, ("in.mov", "out.mp4"), ""
)
MUSIC_PLAN = Wrapper(
    "dvr-music-plan", "dvrkit.music_plan_cli", "DVR_MUSIC_PLAN_TIMEOUT", 30, ("--seed", "1"), ""
)
MAKE_LOOK = Wrapper(
    "dvr-make-look", "dvrkit.make_look_cli", "DVR_MAKE_LOOK_TIMEOUT", 900, ("warm.cube",), ""
)
TRANSCRIBE = Wrapper(
    "dvr-transcribe",
    "dvrkit.transcribe_cli",
    "DVR_TRANSCRIBE_TIMEOUT",
    3600,
    ("--out", "t.json"),
    "",
)
VOICE = Wrapper(
    "dvr-voice",
    "dvrkit.voice_cli",
    "DVR_VOICE_TIMEOUT",
    3600,
    ("m.json", "--reference", "anna=r.wav", "--out", "v.json"),
    "",
)
ANALYZE_MUSIC = Wrapper(
    "dvr-analyze-music",
    "dvrkit.analyze_music_cli",
    "DVR_ANALYZE_MUSIC_TIMEOUT",
    3600,
    ("s.wav", "--vocals", "--stem", "v.wav"),
    "",
)
MANIFEST = Wrapper(
    "dvr-manifest", "dvrkit.manifest_cli", "DVR_MANIFEST_TIMEOUT", 1800, ("check", "m.json"), ""
)
PROBE = Wrapper(
    "dvr-probe", "dvrkit.probe_cli", "DVR_PROBE_TIMEOUT", 600, ("clip.mp4", "--json"), ""
)
RENDER = Wrapper(
    "dvr-render",
    "dvrkit.render_cli",
    "DVR_RENDER_TIMEOUT",
    3900,
    ("run", "cut"),
    "; a dialog may be blocking Resolve, or a render may still be running (dvr-render status)",
)
TESTMEDIA = Wrapper(
    "dvr-testmedia", "dvrkit.testmedia_cli", "DVR_TESTMEDIA_TIMEOUT", 1800, ("list",), ""
)
VERIFY = Wrapper(
    "dvr-verify",
    "dvrkit.verify_cli",
    "DVR_VERIFY_TIMEOUT",
    1800,
    ("clip.mp4", "--platform", "tiktok"),
    "",
)
PREPARE = Wrapper(
    "dvr-prepare",
    "dvrkit.prepare_cli",
    "DVR_PREPARE_TIMEOUT",
    14400,
    ("plan", "--folder", "clips", "--out", "prepared"),
    "",
)
CONFORM = Wrapper(
    "dvr-conform",
    "dvrkit.conform_cli",
    "DVR_CONFORM_TIMEOUT",
    1800,
    ("show", "--plan", "p.json"),
    "; for apply, a dialog may be blocking Resolve and a half-built timeline may remain",
)
MIX = Wrapper(
    "dvr-mix",
    "dvrkit.mix_cli",
    "DVR_MIX_TIMEOUT",
    1800,
    ("plan", "--plan", "p.json"),
    "; for apply, a dialog may be blocking Resolve and sound items may already be changed",
)
TRACKS = Wrapper(
    "dvr-tracks",
    "dvrkit.tracks_cli",
    "DVR_TRACKS_TIMEOUT",
    600,
    ("plan", "--project", "p", "--timeline", "cut", "--track", "A2=stereo"),
    "; for apply, a dialog may be blocking Resolve and the copy may be part done",
)
REVIEW_PAGE = Wrapper(
    "dvr-review-page",
    "dvrkit.review_page_cli",
    "DVR_REVIEW_PAGE_TIMEOUT",
    60,
    ("--manifest", "m.json"),
    "",
)

WRAPPERS = [
    DOCTOR,
    BACKUP,
    PROJECT,
    INIT,
    DELIVER,
    MUSIC_PLAN,
    MAKE_LOOK,
    TRANSCRIBE,
    VOICE,
    ANALYZE_MUSIC,
    MANIFEST,
    PROBE,
    RENDER,
    TESTMEDIA,
    VERIFY,
    PREPARE,
    CONFORM,
    MIX,
    TRACKS,
    REVIEW_PAGE,
]


def write_stub(folder: Path, name: str, text: str) -> None:
    stub = folder / name
    stub.write_text(text)
    stub.chmod(0o755)


def run_wrapper(
    wrapper: Wrapper, *args: str, path: str | None = None, **env: str
) -> subprocess.CompletedProcess[str]:
    environment = {**os.environ, **env}
    if path is not None:
        environment["PATH"] = path
    return subprocess.run(
        [str(wrapper.path), *args],
        capture_output=True,
        encoding="utf-8",
        env=environment,
        timeout=30,
        check=False,
    )


@pytest.fixture(params=WRAPPERS, ids=lambda wrapper: wrapper.name)
def wrapper(request: pytest.FixtureRequest) -> Wrapper:
    chosen: Wrapper = request.param
    return chosen


@pytest.fixture
def stub_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "stubs"
    folder.mkdir()
    return folder


@pytest.fixture
def stubbed_timeout(stub_dir: Path, tmp_path: Path) -> Path:
    """Puts a recording `timeout` first on PATH; returns the file it writes its arguments to."""
    write_stub(stub_dir, "timeout", TIMEOUT_STUB)
    return tmp_path / "args.txt"


def with_stubs(stub_dir: Path) -> str:
    return f"{stub_dir}{os.pathsep}{os.environ['PATH']}"


class TestEveryWrapper:
    def test_it_is_executable_so_that_it_works_from_the_path(self, wrapper: Wrapper) -> None:
        assert os.access(wrapper.path, os.X_OK)

    def test_help_runs_the_real_tool_end_to_end(self, wrapper: Wrapper) -> None:
        done = run_wrapper(wrapper, "--help")

        assert done.returncode == 0
        assert done.stdout.startswith(f"usage: {wrapper.name} ")

    def test_it_finds_the_launcher_when_started_by_a_bare_name_from_its_own_folder(
        self, wrapper: Wrapper
    ) -> None:
        done = subprocess.run(
            [BASH, wrapper.name, "--help"],
            cwd=BIN,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )

        assert done.returncode == 0
        assert done.stdout.startswith(f"usage: {wrapper.name} ")

    def test_a_usage_error_comes_back_as_exit_two(self, wrapper: Wrapper) -> None:
        done = run_wrapper(wrapper, "--no-such-option")

        assert done.returncode == 2
        assert f"usage: {wrapper.name} " in done.stderr

    def test_the_command_is_the_isolated_launcher_under_the_default_limit(
        self, wrapper: Wrapper, stub_dir: Path, stubbed_timeout: Path
    ) -> None:
        done = run_wrapper(
            wrapper, *wrapper.sample, path=with_stubs(stub_dir), STUB_ARGS=str(stubbed_timeout)
        )

        assert done.returncode == 0
        assert stubbed_timeout.read_text().splitlines() == [
            "-k",
            "5",
            str(wrapper.limit),
            "python3",
            "-I",
            "-B",
            f"{BIN}/_dvr_run.py",
            wrapper.module,
            *wrapper.sample,
        ]

    def test_the_limit_can_be_changed_from_the_environment(
        self, wrapper: Wrapper, stub_dir: Path, stubbed_timeout: Path
    ) -> None:
        run_wrapper(
            wrapper,
            *wrapper.sample,
            path=with_stubs(stub_dir),
            STUB_ARGS=str(stubbed_timeout),
            **{wrapper.limit_variable: "7"},
        )

        assert stubbed_timeout.read_text().splitlines()[2] == "7"

    def test_a_run_that_hits_the_limit_names_it_and_blames_a_dialog_only_where_resolve_is_used(
        self, wrapper: Wrapper, stub_dir: Path, stubbed_timeout: Path
    ) -> None:
        done = run_wrapper(
            wrapper,
            *wrapper.sample,
            path=with_stubs(stub_dir),
            STUB_ARGS=str(stubbed_timeout),
            STUB_EXIT="124",
            **{wrapper.limit_variable: "9"},
        )

        assert done.returncode == 124
        assert done.stderr == f"{wrapper.name}: no result within 9 s{wrapper.hint}\n"


class TestTheSharedScript:
    """What `_dvr_wrap.sh` does alike for every wrapper, so one or two wrappers stand for all."""

    # dvr-render carries a hint and dvr-probe none: neither may print it unless the limit is hit.
    @pytest.mark.parametrize("wrapper", [PROBE, RENDER], ids=lambda wrapper: wrapper.name)
    @pytest.mark.parametrize("code", [0, 1, 2, 137])
    def test_the_exit_status_of_the_tool_is_passed_on_without_a_hint(
        self, wrapper: Wrapper, stub_dir: Path, stubbed_timeout: Path, code: int
    ) -> None:
        done = run_wrapper(
            wrapper,
            *wrapper.sample,
            path=with_stubs(stub_dir),
            STUB_ARGS=str(stubbed_timeout),
            STUB_EXIT=str(code),
        )

        assert done.returncode == code
        assert done.stderr == ""

    def test_a_python_that_never_finishes_is_stopped_at_the_limit(self, stub_dir: Path) -> None:
        write_stub(stub_dir, "python3", SLEEPING_PYTHON)
        started = time.monotonic()

        done = run_wrapper(
            PROBE, *PROBE.sample, path=with_stubs(stub_dir), **{PROBE.limit_variable: "1"}
        )

        assert done.returncode == 124
        assert "no result within 1 s" in done.stderr
        assert time.monotonic() - started < 10

    def test_without_python_it_says_so_and_exits_two(self, tmp_path: Path) -> None:
        bare = tmp_path / "bare"
        bare.mkdir()
        (bare / "bash").symlink_to(BASH)

        done = run_wrapper(PROBE, *PROBE.sample, path=str(bare))

        assert done.returncode == 2
        assert done.stderr == f"{PROBE.name}: python3 is not on PATH\n"

    def test_a_run_leaves_no_bytecode_beside_the_sources(self, tmp_path: Path) -> None:
        copy = tmp_path / "plugin"
        for part in ("bin", "src", "data", ".claude-plugin"):
            shutil.copytree(
                BIN.parent / part, copy / part, ignore=shutil.ignore_patterns("__pycache__")
            )
        environment = dict(os.environ)
        environment.pop("PYTHONDONTWRITEBYTECODE", None)

        done = subprocess.run(
            [str(copy / "bin" / MANIFEST.name), "--help"],
            capture_output=True,
            encoding="utf-8",
            env=environment,
            timeout=30,
            check=False,
        )

        assert done.returncode == 0
        assert sorted(copy.rglob("__pycache__")) == []


class TestDoctorLimits:
    @pytest.mark.parametrize(
        "words", [["watch"], ["-v", "watch", "--seconds", "600"], ["watch", "--until-trouble"]]
    )
    def test_a_watch_gets_a_ceiling_that_fits_its_longest_run(
        self, stub_dir: Path, stubbed_timeout: Path, words: list[str]
    ) -> None:
        run_wrapper(DOCTOR, *words, path=with_stubs(stub_dir), STUB_ARGS=str(stubbed_timeout))

        assert stubbed_timeout.read_text().splitlines()[2] == "3660"

    def test_the_limit_from_the_environment_applies_to_a_watch_too(
        self, stub_dir: Path, stubbed_timeout: Path
    ) -> None:
        run_wrapper(
            DOCTOR,
            "watch",
            path=with_stubs(stub_dir),
            STUB_ARGS=str(stubbed_timeout),
            DVR_DOCTOR_TIMEOUT="7",
        )

        assert stubbed_timeout.read_text().splitlines()[2] == "7"

    @pytest.mark.parametrize(
        "words",
        [["recover"], ["-v", "recover"], ["recover", "--project", "real"]],
        ids=["bare", "verbose", "with a project"],
    )
    def test_a_recovery_gets_a_ceiling_for_its_start_up_and_its_project_load(
        self, stub_dir: Path, stubbed_timeout: Path, words: list[str]
    ) -> None:
        run_wrapper(DOCTOR, *words, path=with_stubs(stub_dir), STUB_ARGS=str(stubbed_timeout))

        assert stubbed_timeout.read_text().splitlines()[2] == "240"

    def test_the_limit_from_the_environment_applies_to_a_recovery_too(
        self, stub_dir: Path, stubbed_timeout: Path
    ) -> None:
        run_wrapper(
            DOCTOR,
            "recover",
            path=with_stubs(stub_dir),
            STUB_ARGS=str(stubbed_timeout),
            DVR_DOCTOR_TIMEOUT="7",
        )

        assert stubbed_timeout.read_text().splitlines()[2] == "7"

    @pytest.mark.parametrize("words", [["launch"], ["-v", "launch"]], ids=["bare", "verbose"])
    def test_a_launch_gets_a_ceiling_for_its_start_up(
        self, stub_dir: Path, stubbed_timeout: Path, words: list[str]
    ) -> None:
        run_wrapper(DOCTOR, *words, path=with_stubs(stub_dir), STUB_ARGS=str(stubbed_timeout))

        assert stubbed_timeout.read_text().splitlines()[2] == "150"

    def test_the_limit_from_the_environment_applies_to_a_launch_too(
        self, stub_dir: Path, stubbed_timeout: Path
    ) -> None:
        run_wrapper(
            DOCTOR,
            "launch",
            path=with_stubs(stub_dir),
            STUB_ARGS=str(stubbed_timeout),
            DVR_DOCTOR_TIMEOUT="7",
        )

        assert stubbed_timeout.read_text().splitlines()[2] == "7"

    @pytest.mark.parametrize(
        "words", [["weights"], ["weights", "--fetch", "speech"]], ids=["list", "fetch"]
    )
    def test_the_weights_command_gets_a_ceiling_for_an_hour_long_fetch(
        self, stub_dir: Path, stubbed_timeout: Path, words: list[str]
    ) -> None:
        run_wrapper(DOCTOR, *words, path=with_stubs(stub_dir), STUB_ARGS=str(stubbed_timeout))

        assert stubbed_timeout.read_text().splitlines()[2] == "3660"

    @pytest.mark.parametrize(
        ("words", "limit"),
        [
            (["recover", "--project", "launch"], "240"),
            (["status", "launch"], "60"),
            (["recover", "--project", "watch"], "240"),
            (["recover", "--project", "recover"], "240"),
            (["probe-build", "--build", "recover"], "60"),
            (["status", "watch"], "60"),
        ],
    )
    def test_only_the_command_sets_the_ceiling_not_a_word_that_follows_it(
        self, stub_dir: Path, stubbed_timeout: Path, words: list[str], limit: str
    ) -> None:
        run_wrapper(DOCTOR, *words, path=with_stubs(stub_dir), STUB_ARGS=str(stubbed_timeout))

        assert stubbed_timeout.read_text().splitlines()[2] == limit

    @pytest.mark.parametrize(
        "words", [["status"], ["preflight", "--json"], ["probe-build", "--build", "21.1.1.10"]]
    )
    def test_the_other_commands_keep_the_short_limit(
        self, stub_dir: Path, stubbed_timeout: Path, words: list[str]
    ) -> None:
        run_wrapper(DOCTOR, *words, path=with_stubs(stub_dir), STUB_ARGS=str(stubbed_timeout))

        assert stubbed_timeout.read_text().splitlines()[2] == "60"

    def test_a_missing_subcommand_is_reported_by_the_tool(self) -> None:
        done = run_wrapper(DOCTOR)

        assert done.returncode == 2
        assert "required: command" in done.stderr


def run_launcher(*args: str, launcher: Path = LAUNCHER) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(launcher), *args],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )


@pytest.fixture
def toy_launcher(tmp_path: Path) -> Path:
    """A copy of the launcher beside a package of toy tools, so that exit codes can be chosen."""
    plugin = tmp_path / "plugin"
    package = plugin / "src" / "dvrkit"
    package.mkdir(parents=True)
    (plugin / "bin").mkdir()
    (package / "__init__.py").write_text("")
    # The launcher takes its install line from the plugin's own module.
    for shared in ("optional.py", "errors.py"):
        shutil.copy(SRC / "dvrkit" / shared, package / shared)
    (package / "echo_tool.py").write_text(
        "import sys\n\n\ndef main(argv):\n    sys.stdout.write(' '.join(argv))\n    return 7\n"
    )
    (package / "broken_tool.py").write_text("import a_module_that_does_not_exist\n")
    (package / "bad_name_tool.py").write_text("from os import a_name_os_lacks\n")
    (package / "path_tool.py").write_text(
        "import sys\n\n\ndef main(argv):\n    sys.stdout.write(sys.path[0])\n    return 0\n"
    )
    launcher = plugin / "bin" / "_dvr_run.py"
    shutil.copy(LAUNCHER, launcher)
    return launcher


class TestLauncher:
    def test_it_runs_main_of_the_real_doctor_with_the_rest_of_the_arguments(self) -> None:
        done = run_launcher("dvrkit.doctor_cli", "--help")

        assert done.returncode == 0
        assert done.stdout.startswith("usage: dvr-doctor ")

    def test_what_main_returns_is_the_exit_status_and_the_arguments_reach_it(
        self, toy_launcher: Path
    ) -> None:
        done = run_launcher("dvrkit.echo_tool", "one", "--two", launcher=toy_launcher)

        assert (done.returncode, done.stdout) == (7, "one --two")

    def test_the_plugin_sources_come_first_on_the_path_so_that_no_other_copy_wins(
        self, toy_launcher: Path
    ) -> None:
        done = run_launcher("dvrkit.path_tool", launcher=toy_launcher)

        assert done.stdout == str(toy_launcher.parents[1] / "src")

    def test_a_usage_exit_inside_main_is_passed_on(self) -> None:
        done = run_launcher("dvrkit.doctor_cli", "probe-build", "--build", "beta")

        assert done.returncode == 2
        assert "not a dotted build number" in done.stderr

    @pytest.mark.parametrize("module", ["os", "json", "dvrkit", "dvrkitx.tool", "somewhere.else"])
    def test_only_modules_of_the_plugin_package_can_be_named(self, module: str) -> None:
        done = run_launcher(module)

        assert done.returncode == 2
        assert done.stderr == "usage: _dvr_run.py dvrkit.<module> [arguments]\n"

    def test_a_module_name_is_required(self) -> None:
        done = run_launcher()

        assert done.returncode == 2
        assert done.stderr.startswith("usage: _dvr_run.py ")

    def test_a_module_that_does_not_exist_is_reported_with_the_folder_it_was_looked_for_in(
        self, toy_launcher: Path
    ) -> None:
        done = run_launcher("dvrkit.nothing_here", launcher=toy_launcher)

        assert done.returncode == 2
        assert done.stderr == (
            f"cannot load dvrkit.nothing_here from {toy_launcher.parents[1] / 'src'}: "
            "No module named 'dvrkit.nothing_here'\n"
        )

    def test_a_package_that_is_not_installed_is_named_with_the_python_to_install_it_for(
        self, toy_launcher: Path
    ) -> None:
        done = run_launcher("dvrkit.broken_tool", launcher=toy_launcher)

        assert done.returncode == 2
        assert done.stderr == (
            "dvrkit.broken_tool: the Python package 'a_module_that_does_not_exist' is not "
            f"installed for {sys.executable}; install it with: {sys.executable} -m pip install "
            "a_module_that_does_not_exist (a --user install is not seen: the tools run "
            "python3 -I)\n"
        )

    def test_an_import_error_that_is_no_missing_package_keeps_the_plain_report(
        self, toy_launcher: Path
    ) -> None:
        done = run_launcher("dvrkit.bad_name_tool", launcher=toy_launcher)

        assert done.returncode == 2
        assert done.stderr.startswith(
            f"cannot load dvrkit.bad_name_tool from {toy_launcher.parents[1] / 'src'}: "
        )
        assert "a_name_os_lacks" in done.stderr


@pytest.fixture
def launcher_module(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """The launcher loaded as a module, so that run() can be driven in this process."""
    # run() puts the plugin's sources first on sys.path; the copy keeps that out of other tests.
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec = importlib.util.spec_from_file_location("dvr_run_under_test", LAUNCHER)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def missing(module: str | None) -> ModuleNotFoundError:
    return ModuleNotFoundError(f"No module named {module!r}", name=module)


class TestMissingPackage:
    @pytest.mark.parametrize(
        ("error", "pip"),
        [
            (missing("numpy"), "numpy"),
            (missing("scipy.ndimage"), "scipy"),
            (missing("soundfile"), "soundfile"),
            (missing("PIL"), "Pillow"),
            (missing("PIL.Image"), "Pillow"),
            (missing("faster_whisper"), "faster-whisper"),
            (missing("cv2"), "opencv-contrib-python"),
        ],
    )
    def test_the_hint_gives_the_pip_name_of_the_top_level_package(
        self,
        launcher_module: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        error: ModuleNotFoundError,
        pip: str,
    ) -> None:
        def refuse(name: str) -> ModuleType:
            raise error

        monkeypatch.setattr(importlib, "import_module", refuse)

        code = launcher_module.run(["dvrkit.make_look_cli"])

        assert code == 2
        assert f"{sys.executable} -m pip install {pip} (" in capsys.readouterr().err

    def test_the_launcher_and_require_package_give_the_same_install_line(
        self,
        launcher_module: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        def refuse(name: str) -> ModuleType:
            raise missing("faster_whisper")

        monkeypatch.setattr(importlib, "import_module", refuse)
        launcher_module.run(["dvrkit.transcribe_cli"])
        from_launcher = capsys.readouterr().err.rstrip("\n")
        with pytest.raises(MissingPackageError) as caught:
            require_package("faster_whisper", "transcription")

        line = install_text("faster_whisper")
        assert from_launcher.endswith(f"; install it with: {line}")
        assert str(caught.value).endswith(f"; install it with: {line}")
        assert f"{sys.executable} -m pip install faster-whisper" in line

    @pytest.mark.parametrize(
        "error",
        [
            missing("dvrkit.other"),
            missing("dvrkit"),
            missing(None),
            ImportError("cannot import name 'x' from 'y'"),
        ],
        ids=["own-submodule", "own-package", "no-name", "plain-import-error"],
    )
    def test_what_is_not_a_third_party_package_keeps_the_plain_report(
        self,
        launcher_module: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        error: ImportError,
    ) -> None:
        def refuse(name: str) -> ModuleType:
            raise error

        monkeypatch.setattr(importlib, "import_module", refuse)

        code = launcher_module.run(["dvrkit.make_look_cli"])

        assert code == 2
        assert capsys.readouterr().err.startswith("cannot load dvrkit.make_look_cli from ")


def test_an_interpreter_older_than_3_11_is_refused_before_anything_is_imported(
    launcher_module: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "version_info", (3, 10, 4, "final", 0))

    code = launcher_module.run(["dvrkit.doctor_cli", "--help"])

    assert code == 2
    assert (
        capsys.readouterr().err == "dvrkit.doctor_cli: needs Python 3.11 or newer, found 3.10.4\n"
    )
