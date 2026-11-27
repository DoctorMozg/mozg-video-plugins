"""The weights cache: its own hosts, the size and sha256 pin, the disk check, the atomic publish."""

from __future__ import annotations

import hashlib
import os
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import ClassVar

import pytest
from fal_fetch_docs import FakeDisk, FakeReply, FakeTransport, ok_reply, redirect_reply
from falkit.fetch_download import SizeError
from falkit.fetch_http import TransportError
from falkit.fetch_policy import UrlRefusedError, check_download_url
from falkit.ml_packages import Weight, shipped_ml
from falkit.ml_weights import WEIGHT_HOSTS, WeightsCache, WeightsError, weights_home

BODY = b"onnx weights " * 64
TOY = Weight(
    name="toy",
    file="toy.onnx",
    url="https://huggingface.co/acme/toy/resolve/0123abcd/toy.onnx",
    sha256=hashlib.sha256(BODY).hexdigest(),
    size=len(BODY),
    module="cv2",
    purpose="a test",
    licence="MIT",
    read_on=date(2026, 11, 5),
)
CDN = "https://us.aws.cdn.hf.co/xet-bridge-us/66bf/e8b4?Signature=abc"


def sized(body: bytes) -> FakeReply:
    return ok_reply(body, headers={"Content-Length": str(len(body))})


class Rig:
    def __init__(self, home: Path, *script: FakeReply | Exception, free: int = 10**12) -> None:
        self.transport = FakeTransport(list(script))
        self.disk = FakeDisk(free)
        self.cache = WeightsCache(home, self.transport, free_space=self.disk)
        self.home = home

    def listing(self) -> list[str]:
        return sorted(os.listdir(self.home)) if self.home.exists() else []


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "cache" / "weights"


class TestTheHosts:
    @pytest.mark.parametrize(
        "url",
        [
            "https://huggingface.co/fal/AuraFace-v1/resolve/af6d/glintr100.onnx",
            CDN,
            "https://cdn-lfs.huggingface.co/repos/ab/cd/file",
            "https://media.githubusercontent.com/media/opencv/opencv_zoo/26cc/models/y.onnx",
            "https://storage.googleapis.com/mediapipe-models/face_landmarker/x/1/f.task",
        ],
    )
    def test_the_vendors_hosts_are_allowed(self, url: str) -> None:
        assert check_download_url(url, WEIGHT_HOSTS) == url

    @pytest.mark.parametrize(
        "url",
        [
            "https://v3.fal.media/files/abc/glintr100.onnx",
            "https://fal.ai/models/x.onnx",
            "https://storage.googleapis.com/falserverless/model/x.onnx",
            "https://storage.googleapis.com/mediapipe-models-copy/x.task",
            "https://storage.googleapis.com/other-bucket/mediapipe-models/x.task",
            "https://evilhf.co/x.onnx",
            "https://example.com/mediapipe-models/face_landmarker/x/1/f.task",
            "https://huggingface.co.example.com/x.onnx",
            "https://media.githubusercontent.com/raw/opencv/x.onnx",
            "https://raw.githubusercontent.com/opencv/opencv_zoo/main/y.onnx",
            "http://huggingface.co/fal/AuraFace-v1/resolve/af6d/glintr100.onnx",
        ],
    )
    def test_anything_else_is_refused(self, url: str) -> None:
        with pytest.raises(UrlRefusedError, match="is refused"):
            check_download_url(url, WEIGHT_HOSTS)

    def test_the_hugging_face_cdn_of_a_xet_file_is_allowed(self) -> None:
        url = "https://cas-bridge.xethub.hf.co/xet-bridge-us/621f/ed9d?X-Amz-Signature=abc"
        assert check_download_url(url, WEIGHT_HOSTS) == url

    def test_every_shipped_weight_comes_from_a_weight_host_and_none_from_fal(self) -> None:
        for weight in shipped_ml().weights:
            assert check_download_url(weight.url, WEIGHT_HOSTS) == weight.url
            with pytest.raises(UrlRefusedError, match="is not one of fal's download hosts"):
                check_download_url(weight.url)


class TestTheSpeakerModel:
    """The five files of speechbrain/spkrec-ecapa-voxceleb, as its file listing gives them."""

    COMMIT = "0f99f2d0ebe89ac095bcc5903c4dd8f72b367286"
    SIZES: ClassVar[dict[str, int]] = {
        "hyperparams.yaml": 1_919,
        "embedding_model.ckpt": 83_316_686,
        "mean_var_norm_emb.ckpt": 1_921,
        "classifier.ckpt": 5_534_328,
        "label_encoder.txt": 128_619,
    }

    def ecapa(self) -> list[Weight]:
        return [weight for weight in shipped_ml().weights if weight.module == "speechbrain"]

    def test_the_sizes_are_the_listing_s(self) -> None:
        assert {weight.file: weight.size for weight in self.ecapa()} == self.SIZES

    def test_all_five_come_from_one_commit_of_the_model_s_repository(self) -> None:
        repository = (
            f"https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb/resolve/{self.COMMIT}"
        )
        assert {weight.url for weight in self.ecapa()} == {
            f"{repository}/{file}" for file in self.SIZES
        }

    def test_the_network_s_pin_is_the_listing_s_lfs_hash(self) -> None:
        embedding = shipped_ml().weight("ecapa_embedding")
        assert embedding.sha256 == (
            "0575cb64845e6b9a10db9bcb74d5ac32b326b8dc90352671d345e2ee3d0126a2"
        )
        assert embedding.licence == "Apache-2.0"


class TestTheHome:
    def test_it_lives_under_the_xdg_cache(self) -> None:
        found = weights_home({"XDG_CACHE_HOME": "/c", "HOME": "/u"})
        assert found == Path("/c/mozg-video/fal-media/weights")

    @pytest.mark.parametrize("cache", ["", "relative/cache"])
    def test_without_an_absolute_cache_it_falls_back_to_the_home(self, cache: str) -> None:
        found = weights_home({"XDG_CACHE_HOME": cache, "HOME": "/u"})
        assert found == Path("/u/.cache/mozg-video/fal-media/weights")

    def test_it_ignores_the_per_film_data_home(self) -> None:
        env = {"FAL_MEDIA_HOME": "/films/one", "XDG_CACHE_HOME": "/c", "HOME": "/u"}
        assert weights_home(env) == weights_home({"XDG_CACHE_HOME": "/c", "HOME": "/u"})

    def test_the_cache_must_be_absolute(self) -> None:
        with pytest.raises(ValueError, match="absolute Path"):
            WeightsCache(Path("weights"), FakeTransport())


class TestAFetch:
    def test_a_missing_weight_is_fetched_checked_and_published(self, home: Path) -> None:
        rig = Rig(home, sized(BODY))
        path = rig.cache.ensure(TOY)
        assert path == home / "toy.onnx"
        assert path.read_bytes() == BODY
        assert rig.listing() == ["toy.onnx"]
        assert [request.url for request in rig.transport.requests] == [TOY.url]
        assert rig.disk.asked == [home]

    def test_a_ready_weight_is_not_fetched_again(self, home: Path) -> None:
        rig = Rig(home, sized(BODY))
        rig.cache.ensure(TOY)
        assert rig.cache.ensure(TOY) == home / "toy.onnx"
        assert len(rig.transport.requests) == 1

    def test_the_redirect_to_the_hugging_face_cdn_is_followed(self, home: Path) -> None:
        rig = Rig(home, redirect_reply(CDN), sized(BODY))
        assert rig.cache.ensure(TOY).read_bytes() == BODY
        assert [request.url for request in rig.transport.requests] == [TOY.url, CDN]

    def test_a_redirect_to_a_fal_host_is_refused_and_nothing_is_kept(self, home: Path) -> None:
        rig = Rig(home, redirect_reply("https://v3.fal.media/files/abc/toy.onnx"))
        with pytest.raises(UrlRefusedError, match="is not a host that model weights"):
            rig.cache.ensure(TOY)
        assert len(rig.transport.requests) == 1
        assert rig.listing() == []

    def test_a_weight_pinned_to_a_fal_host_is_refused_before_any_request(self, home: Path) -> None:
        rig = Rig(home)
        on_fal = replace(TOY, url="https://v3.fal.media/files/abc/toy.onnx")
        with pytest.raises(UrlRefusedError):
            rig.cache.ensure(on_fal)
        assert rig.transport.requests == []

    def test_other_bytes_of_the_pinned_size_are_refused_and_removed(self, home: Path) -> None:
        other = bytes(reversed(BODY))
        rig = Rig(home, sized(other))
        with pytest.raises(WeightsError, match=r"not the pinned file.*nothing was kept"):
            rig.cache.ensure(TOY)
        assert rig.listing() == []

    def test_a_shorter_body_than_pinned_is_refused(self, home: Path) -> None:
        rig = Rig(home, ok_reply(BODY[:-1]))
        with pytest.raises(WeightsError, match=f"{len(BODY) - 1} bytes"):
            rig.cache.ensure(TOY)
        assert rig.listing() == []

    def test_a_server_announcing_more_than_the_pin_is_stopped_before_the_body(
        self, home: Path
    ) -> None:
        reply = ok_reply(BODY + b"x", headers={"Content-Length": str(len(BODY) + 1)})
        rig = Rig(home, reply)
        with pytest.raises(SizeError, match="over the cap"):
            rig.cache.ensure(TOY)
        assert rig.listing() == []

    def test_a_body_longer_than_the_pin_is_cut_off(self, home: Path) -> None:
        rig = Rig(home, ok_reply(BODY + b"x"))
        with pytest.raises(SizeError, match="over the cap"):
            rig.cache.ensure(TOY)
        assert rig.listing() == []

    def test_a_full_disk_stops_the_fetch_before_any_byte(self, home: Path) -> None:
        rig = Rig(home, sized(BODY), free=len(BODY))
        with pytest.raises(SizeError, match="free in"):
            rig.cache.ensure(TOY)
        assert rig.listing() == []

    def test_a_broken_connection_leaves_no_part(self, home: Path) -> None:
        broken = TransportError("the body broke off: reset by peer")
        rig = Rig(home, FakeReply(200, {"Content-Length": str(len(BODY))}, BODY[:10], broken))
        with pytest.raises(TransportError, match="reset by peer"):
            rig.cache.ensure(TOY)
        assert rig.listing() == []


class TestWhatIsThere:
    def test_a_file_that_does_not_match_its_pin_is_never_replaced(self, home: Path) -> None:
        home.mkdir(parents=True)
        (home / "toy.onnx").write_bytes(b"something else")
        rig = Rig(home)
        with pytest.raises(WeightsError, match=r"14 bytes where .* are pinned.*remove it"):
            rig.cache.ensure(TOY)
        assert rig.transport.requests == []
        assert (home / "toy.onnx").read_bytes() == b"something else"

    def test_a_file_of_the_pinned_size_with_other_bytes_is_never_replaced(self, home: Path) -> None:
        home.mkdir(parents=True)
        (home / "toy.onnx").write_bytes(bytes(reversed(BODY)))
        rig = Rig(home)
        with pytest.raises(WeightsError, match="its sha256 differs"):
            rig.cache.ensure(TOY)
        assert rig.transport.requests == []

    def test_a_left_over_part_is_named_and_kept(self, home: Path) -> None:
        home.mkdir(parents=True)
        (home / "toy.onnx.part").write_bytes(b"half")
        rig = Rig(home)
        with pytest.raises(
            WeightsError, match=r"toy\.onnx\.part already exists.*remove the \.part"
        ):
            rig.cache.ensure(TOY)
        assert rig.transport.requests == []
        assert rig.listing() == ["toy.onnx.part"]

    @pytest.mark.parametrize(
        ("content", "found"),
        [
            (None, "missing"),
            (BODY, "ready"),
            (BODY[:-1], "wrong size"),
            (bytes(reversed(BODY)), "wrong sha256"),
        ],
    )
    def test_look_tells_what_the_cache_holds(
        self, home: Path, content: bytes | None, found: str
    ) -> None:
        home.mkdir(parents=True)
        if content is not None:
            (home / "toy.onnx").write_bytes(content)
        state = Rig(home).cache.look(TOY)
        assert state.found == found
        assert state.size == (None if content is None else len(content))

    def test_a_folder_in_the_place_of_the_weight_is_not_a_file(self, home: Path) -> None:
        (home / "toy.onnx").mkdir(parents=True)
        assert Rig(home).cache.look(TOY).found == "not a file"
        with pytest.raises(WeightsError, match="not a regular file"):
            Rig(home).cache.ensure(TOY)
