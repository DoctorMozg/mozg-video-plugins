"""`ffkit doctor weights`: the shared cache is listed, filled on request and read by beats."""

from __future__ import annotations

import argparse
import hashlib
import io
from pathlib import Path

import pytest
from ffkit import beats, doctor_cli, reframe
from ffkit.cli import main
from ffkit.errors import DependencyError
from ffkit.weights import (
    FREE_SPACE_MARGIN_BYTES,
    Model,
    PinnedFile,
    WeightsCache,
    pinned_model,
    weights_dir,
)

BODY = b"checkpoint bytes " * 50
FILE = "beat_this-final0.ckpt"
URL = "https://huggingface.co/vendor/model/resolve/abc/final0.ckpt"
MODEL = Model(
    "beat-this-final0",
    "a test",
    "MIT",
    "https://example.org/licence",
    "2026-11-12",
    (PinnedFile(FILE, URL, hashlib.sha256(BODY).hexdigest(), len(BODY)),),
)


class FakeReply:
    status = 200
    location = None

    def __init__(self, body: bytes) -> None:
        self._stream = io.BytesIO(body)

    def read(self, size: int) -> bytes:
        return self._stream.read(size)

    def close(self) -> None:
        pass


def cache_at(root: Path, body: bytes = BODY) -> WeightsCache:
    return WeightsCache(root, opener=lambda url: FakeReply(body), free_space=lambda _: 10**13)


@pytest.fixture
def home_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setattr(doctor_cli, "pinned_model", lambda name: MODEL)
    return weights_dir()


def weights_args(fetch: str | None = None) -> argparse.Namespace:
    return argparse.Namespace(fetch=fetch)


class TestListing:
    def test_an_empty_cache_is_listed_as_absent_and_is_not_a_failure(
        self, home_cache: Path
    ) -> None:
        out = io.StringIO()

        assert doctor_cli.run_weights(weights_args(), out) == 0
        assert out.getvalue().startswith("beat-this-final0: absent")
        assert str(home_cache / "beat-this-final0") in out.getvalue()

    def test_a_file_that_is_not_the_pinned_one_fails_the_listing(self, home_cache: Path) -> None:
        folder = home_cache / "beat-this-final0"
        folder.mkdir(parents=True)
        (folder / FILE).write_bytes(b"short")
        out = io.StringIO()

        assert doctor_cli.run_weights(weights_args(), out) == 1
        assert "wrong size" in out.getvalue()


class TestFetch:
    def test_the_pinned_file_lands_where_beats_looks_for_it(self, home_cache: Path) -> None:
        assert beats.weights_file() is None
        out = io.StringIO()

        status = doctor_cli.run_weights(
            weights_args("beat-this-final0"), out, lambda: cache_at(home_cache)
        )

        assert status == 0
        assert beats.weights_file() == home_cache / "beat-this-final0" / FILE
        assert (home_cache / "beat-this-final0" / FILE).read_bytes() == BODY
        assert (
            beats.beat_this_gap()
            != "its checkpoint is not cached: ffkit doctor weights --fetch beat-this-final0"
        )

    def test_bytes_that_do_not_match_the_pin_are_never_kept(self, home_cache: Path) -> None:
        forged = b"X" * len(BODY)
        with pytest.raises(DependencyError, match="not the pinned file"):
            doctor_cli.run_weights(
                weights_args("beat-this-final0"),
                io.StringIO(),
                lambda: cache_at(home_cache, forged),
            )

        assert beats.weights_file() is None

    def test_a_model_ffkit_does_not_read_is_refused_by_name(
        self, home_cache: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["doctor", "weights", "--fetch", "htdemucs"]) == 1
        message = capsys.readouterr().err
        assert "ffkit reads beat-this-final0, yunet-2023mar, not 'htdemucs'" in message

    def test_a_full_disk_stops_before_any_download(self, home_cache: Path) -> None:
        tight = WeightsCache(home_cache, opener=lambda url: FakeReply(BODY), free_space=lambda _: 1)
        with pytest.raises(DependencyError, match="a margin of"):
            doctor_cli.run_weights(weights_args("beat-this-final0"), io.StringIO(), lambda: tight)

        assert FREE_SPACE_MARGIN_BYTES > 1
        assert not (home_cache / "beat-this-final0").exists()


FACE_BODY = b"onnx bytes " * 30
FACE_FILE = "face_detection_yunet_2023mar.onnx"
FACE_MODEL = Model(
    "yunet-2023mar",
    "faces",
    "MIT",
    "https://example.org/licence",
    "2026-11-12",
    (
        PinnedFile(
            FACE_FILE,
            "https://huggingface.co/opencv/face_detection_yunet/resolve/abc/f.onnx",
            hashlib.sha256(FACE_BODY).hexdigest(),
            len(FACE_BODY),
        ),
    ),
)


class TestYunet:
    @pytest.fixture
    def face_cache(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        monkeypatch.setattr(doctor_cli, "pinned_model", lambda name: FACE_MODEL)
        monkeypatch.setattr(reframe, "pinned_model", lambda name: FACE_MODEL)
        return weights_dir()

    def test_the_face_model_is_listed(self, face_cache: Path) -> None:
        out = io.StringIO()

        assert doctor_cli.run_weights(weights_args(), out) == 0
        assert f"yunet-2023mar: absent, 0 MB in {face_cache / 'yunet-2023mar'}" in out.getvalue()

    def test_a_fetched_face_model_is_the_one_reframe_uses(self, face_cache: Path) -> None:
        assert reframe.yunet_model() is None

        doctor_cli.run_weights(
            weights_args("yunet-2023mar"),
            io.StringIO(),
            lambda: cache_at(face_cache, FACE_BODY),
        )

        assert reframe.yunet_model() == face_cache / "yunet-2023mar" / FACE_FILE

    def test_a_face_file_that_is_not_the_pinned_one_is_an_error_for_reframe(
        self, face_cache: Path
    ) -> None:
        folder = face_cache / "yunet-2023mar"
        folder.mkdir(parents=True)
        (folder / FACE_FILE).write_bytes(b"x" * len(FACE_BODY))

        with pytest.raises(DependencyError, match="wrong sha256"):
            reframe.yunet_model()

    def test_the_cache_follows_xdg_cache_home_like_the_rest_of_the_plugin(
        self, face_cache: Path, tmp_path: Path
    ) -> None:
        assert face_cache == tmp_path / "mozg-video" / "davinci-resolve" / "weights"
        assert not hasattr(reframe, "YUNET_SHA256")


class TestSharedPin:
    def test_the_vendored_pin_names_the_checkpoint_beats_reads(self) -> None:
        pinned = pinned_model("beat-this-final0")

        assert [item.file for item in pinned.files] == [FILE]
        assert pinned.files[0].url.startswith("https://")

    def test_the_cache_folder_is_the_one_the_davinci_resolve_plugin_uses(self) -> None:
        folder = weights_dir({"XDG_CACHE_HOME": "/c", "HOME": "/h"})

        assert folder == Path("/c/mozg-video/davinci-resolve/weights")
