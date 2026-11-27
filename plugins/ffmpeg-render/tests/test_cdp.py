from __future__ import annotations

import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import ClassVar

import pytest
from ffkit import graphics
from ffkit.cdp import CHROME_ENV, GL_ENV, ChromeSession, find_chrome, gl_mode, is_software
from ffkit.errors import GraphicsError


class TestFindChrome:
    def test_the_environment_names_the_chrome_to_run(self, tmp_path: Path) -> None:
        chrome = tmp_path / "chrome"
        chrome.write_text("#!/bin/sh\n")
        chrome.chmod(0o755)
        assert find_chrome({CHROME_ENV: str(chrome)}) == str(chrome)

    def test_a_named_chrome_that_is_not_there_is_an_error_not_a_fallback(self) -> None:
        with pytest.raises(GraphicsError, match="FFKIT_CHROME=/no/such/chrome"):
            find_chrome({CHROME_ENV: "/no/such/chrome"})


class TestGlMode:
    def test_auto_when_unset(self) -> None:
        assert gl_mode({}) == "auto"

    @pytest.mark.parametrize("mode", ["auto", "gpu", "software"])
    def test_each_named_mode_is_taken(self, mode: str) -> None:
        assert gl_mode({GL_ENV: mode}) == mode

    def test_an_unknown_mode_is_an_error_naming_the_choices(self) -> None:
        with pytest.raises(GraphicsError, match="FFKIT_GL='vulkan' is not a GL mode; use auto"):
            gl_mode({GL_ENV: "vulkan"})

    def test_a_session_refuses_a_backend_it_has_no_flags_for(self) -> None:
        with pytest.raises(GraphicsError, match="no GL backend 'vulkan'"):
            ChromeSession("chrome", "vulkan")  # type: ignore[arg-type]


class TestIsSoftware:
    @pytest.mark.parametrize(
        "renderer",
        [
            None,
            "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)), SwiftShader driver)",
            "llvmpipe (LLVM 19.1.7, 256 bits)",
        ],
    )
    def test_a_cpu_rasteriser_or_no_webgl_is_software(self, renderer: str | None) -> None:
        assert is_software(renderer)

    def test_a_graphics_card_is_not(self) -> None:
        assert not is_software(
            "ANGLE (NVIDIA Corporation, NVIDIA GeForce RTX 4090/PCIe/SSE2, OpenGL 4.5.0)"
        )


class FakeSession:
    """Stands in for Chrome: reports a WebGL renderer per backend and records each launch."""

    launched: ClassVar[list[str]] = []
    renderers: ClassVar[dict[str, str | None]] = {}

    def __init__(self, chrome: str | None, backend: str) -> None:
        self.backend = backend
        FakeSession.launched.append(backend)

    def __enter__(self) -> FakeSession:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def webgl_renderer(self) -> str | None:
        return FakeSession.renderers[self.backend]


CARD_GL = "ANGLE (NVIDIA Corporation, NVIDIA GeForce RTX 4090/PCIe/SSE2, OpenGL 4.5.0)"
SWIFT_GL = "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)), SwiftShader driver)"


class TestRendererBackend:
    @pytest.fixture
    def fake(self, monkeypatch: pytest.MonkeyPatch) -> type[FakeSession]:
        FakeSession.launched = []
        monkeypatch.setattr(graphics, "ChromeSession", FakeSession)
        monkeypatch.delenv(GL_ENV, raising=False)
        return FakeSession

    def test_auto_takes_the_graphics_card_when_chrome_finds_one(
        self, fake: type[FakeSession]
    ) -> None:
        fake.renderers = {"gpu": CARD_GL, "software": SWIFT_GL}
        renderer = graphics.GraphicsRenderer("chrome")
        assert renderer.backend() == ("gpu", CARD_GL)
        assert renderer.backend() == ("gpu", CARD_GL)
        assert fake.launched == ["gpu"]

    def test_auto_falls_back_to_swiftshader_named_outright(self, fake: type[FakeSession]) -> None:
        fake.renderers = {"gpu": None, "software": SWIFT_GL}
        assert graphics.GraphicsRenderer("chrome").backend() == ("software", SWIFT_GL)
        assert fake.launched == ["gpu", "software"]

    def test_gpu_refuses_a_cpu_rasteriser_instead_of_falling_back(
        self, fake: type[FakeSession], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(GL_ENV, "gpu")
        fake.renderers = {"gpu": SWIFT_GL, "software": SWIFT_GL}
        with pytest.raises(GraphicsError, match="FFKIT_GL=gpu, but Chrome draws WebGL on ANGLE"):
            graphics.GraphicsRenderer("chrome").backend()

    def test_software_never_starts_the_graphics_card_gl(
        self, fake: type[FakeSession], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(GL_ENV, "software")
        fake.renderers = {"gpu": CARD_GL, "software": SWIFT_GL}
        assert graphics.GraphicsRenderer("chrome").backend() == ("software", SWIFT_GL)
        assert fake.launched == ["software"]


class TestStallGuard:
    @pytest.fixture
    def sleeper(self) -> Iterator[subprocess.Popen[bytes]]:
        process = subprocess.Popen(["sleep", "30"], stdin=subprocess.PIPE)
        yield process
        process.kill()
        process.wait()

    def test_a_kicked_process_is_left_running(self, sleeper: subprocess.Popen[bytes]) -> None:
        with graphics._StallGuard(sleeper, 0.4) as guard:
            for _ in range(6):
                time.sleep(0.1)
                guard.kick()
        assert (guard.fired, sleeper.poll()) == (False, None)

    def test_a_process_left_unkicked_past_the_limit_is_killed(
        self, sleeper: subprocess.Popen[bytes]
    ) -> None:
        with graphics._StallGuard(sleeper, 0.2) as guard:
            sleeper.wait(timeout=5)
        assert guard.fired
        assert sleeper.returncode == -9

    def test_a_limit_of_zero_is_refused(self, sleeper: subprocess.Popen[bytes]) -> None:
        with pytest.raises(GraphicsError, match="above 0 s, got 0"):
            graphics._StallGuard(sleeper, 0)
