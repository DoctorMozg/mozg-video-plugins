"""The weights cache: pins, hosts, disk room, partial files, no replacing, refusals set aside."""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path

import pytest
from dvrkit.weights import (
    FREE_SPACE_MARGIN_BYTES,
    MAX_REDIRECTS,
    PINS_PATH,
    Model,
    PinnedFile,
    WeightsCache,
    WeightsError,
    load_models,
    pinned_model,
    url_problem,
    weights_dir,
)

BODY = b"model bytes " * 100
OTHER = b"other bytes " * 100
URL = "https://huggingface.co/vendor/model/resolve/abc/model.bin"
CDN = "https://cas-bridge.xethub.hf.co/xet/model.bin?signature=secret"
PLENTY = 10 * FREE_SPACE_MARGIN_BYTES


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pin(name: str = "model.bin", body: bytes = BODY, url: str = URL) -> PinnedFile:
    return PinnedFile(name, url, sha(body), len(body))


def model(*files: PinnedFile) -> Model:
    return Model("toy", "a test", "MIT", "https://example.org/licence", "2026-11-05", files)


@dataclass
class FakeReply:
    status: int
    location: str | None = None
    body: bytes = b""
    closed: bool = False

    def __post_init__(self) -> None:
        self._stream = io.BytesIO(self.body)

    def read(self, size: int) -> bytes:
        return self._stream.read(size)

    def close(self) -> None:
        self.closed = True


@dataclass
class FakeOpener:
    routes: Mapping[str, FakeReply]
    calls: list[str] = field(default_factory=list)

    def __call__(self, url: str) -> FakeReply:
        self.calls.append(url)
        return self.routes[url]


@dataclass
class Rig:
    root: Path
    opener: FakeOpener
    free: int = PLENTY
    times: list[float] = field(default_factory=list)

    def cache(self) -> WeightsCache:
        def clock() -> float:
            return self.times.pop(0) if self.times else 0.0

        return WeightsCache(self.root, self.opener, lambda _: self.free, clock)

    def files(self) -> list[str]:
        folder = self.root / "toy"
        return sorted(path.name for path in folder.iterdir()) if folder.exists() else []


@pytest.fixture
def make_rig(tmp_path: Path) -> Callable[..., Rig]:
    def make(**routes: FakeReply) -> Rig:
        return Rig(tmp_path / "cache", FakeOpener({URL: FakeReply(200, body=BODY), **routes}))

    return make


def served(*pairs: tuple[str, FakeReply]) -> FakeOpener:
    return FakeOpener(dict(pairs))


class TestFetching:
    def test_a_missing_file_is_fetched_checked_and_named_without_a_partial_left(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig()

        folder = rig.cache().ensure(model(pin()))

        assert folder == rig.root / "toy"
        assert (folder / "model.bin").read_bytes() == BODY
        assert rig.files() == ["model.bin"]
        assert rig.opener.routes[URL].closed

    def test_a_file_already_in_the_cache_is_hashed_and_not_fetched_again(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig()
        rig.cache().ensure(model(pin()))

        rig.cache().ensure(model(pin()))

        assert rig.opener.calls == [URL]

    def test_only_the_missing_files_of_a_model_are_fetched(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        second = "https://huggingface.co/vendor/model/resolve/abc/config.json"
        rig = make_rig()
        rig.opener = served((URL, FakeReply(200, body=BODY)), (second, FakeReply(200, body=OTHER)))
        rig.root.joinpath("toy").mkdir(parents=True)
        rig.root.joinpath("toy", "model.bin").write_bytes(BODY)

        rig.cache().ensure(model(pin(), pin("config.json", OTHER, second)))

        assert rig.opener.calls == [second]
        assert rig.files() == ["config.json", "model.bin"]

    def test_a_redirect_to_the_cdn_is_followed_and_the_signature_is_never_logged(
        self, make_rig: Callable[..., Rig], caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level("INFO", logger="dvrkit.weights")
        rig = make_rig()
        rig.opener = served((URL, FakeReply(302, CDN)), (CDN, FakeReply(200, body=BODY)))

        rig.cache().ensure(model(pin()))

        assert rig.opener.calls == [URL, CDN]
        assert "secret" not in caplog.text

    def test_a_relative_redirect_stays_on_its_host(self, make_rig: Callable[..., Rig]) -> None:
        moved = "https://huggingface.co/elsewhere/model.bin"
        rig = make_rig()
        rig.opener = served(
            (URL, FakeReply(307, "/elsewhere/model.bin")), (moved, FakeReply(200, body=BODY))
        )

        rig.cache().ensure(model(pin()))

        assert rig.opener.calls == [URL, moved]


class TestRefusals:
    def test_a_short_file_is_refused_and_leaves_nothing(self, make_rig: Callable[..., Rig]) -> None:
        rig = make_rig(**{URL: FakeReply(200, body=BODY[:-5])})

        with pytest.raises(WeightsError, match=f"ended after {len(BODY) - 5} of the {len(BODY)}"):
            rig.cache().ensure(model(pin()))

        assert rig.files() == []

    def test_a_body_longer_than_the_pin_is_cut_off_and_leaves_nothing(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(**{URL: FakeReply(200, body=BODY + b"x")})

        with pytest.raises(WeightsError, match=f"more than the {len(BODY)} bytes pinned"):
            rig.cache().ensure(model(pin()))

        assert rig.files() == []

    def test_bytes_of_the_right_size_but_another_sha256_are_set_aside_and_not_used(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(**{URL: FakeReply(200, body=OTHER)})

        with pytest.raises(WeightsError, match=r"set aside as .*model\.bin\.rejected"):
            rig.cache().ensure(model(pin("model.bin", BODY)))

        assert rig.files() == ["model.bin.rejected"]
        assert (rig.root / "toy" / "model.bin.rejected").read_bytes() == OTHER

    def test_a_second_refusal_is_set_aside_beside_the_first(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig()
        for _ in range(2):
            rig.opener.routes = {URL: FakeReply(200, body=OTHER)}
            with pytest.raises(WeightsError):
                rig.cache().ensure(model(pin("model.bin", BODY)))

        assert rig.files() == ["model.bin.rejected", "model.bin.rejected-2"]

    def test_a_full_disk_is_refused_before_any_request(self, make_rig: Callable[..., Rig]) -> None:
        rig = make_rig()
        rig.free = len(BODY) + FREE_SPACE_MARGIN_BYTES - 1

        with pytest.raises(WeightsError, match="a margin of"):
            rig.cache().ensure(model(pin()))

        assert rig.opener.calls == []

    def test_exactly_the_file_and_the_margin_is_room_enough(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig()
        rig.free = len(BODY) + FREE_SPACE_MARGIN_BYTES

        rig.cache().ensure(model(pin()))

        assert rig.files() == ["model.bin"]

    def test_the_room_needed_is_the_sum_of_the_missing_files(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        second = "https://huggingface.co/vendor/model/resolve/abc/config.json"
        rig = make_rig()
        rig.free = 2 * len(BODY) + FREE_SPACE_MARGIN_BYTES - 1

        with pytest.raises(WeightsError, match="free"):
            rig.cache().ensure(model(pin(), pin("config.json", BODY, second)))

        assert rig.opener.calls == []

    @pytest.mark.parametrize(
        "where",
        [
            "https://example.com/model.bin",
            "https://huggingface.co.example.com/model.bin",
            "https://evilhf.co/model.bin",
            "http://huggingface.co/model.bin",
            "https://user@huggingface.co/model.bin",
        ],
        ids=["other-host", "lookalike-suffix", "lookalike-prefix", "plain-http", "user-name"],
    )
    def test_a_redirect_off_the_host_list_is_refused_before_it_is_requested(
        self, make_rig: Callable[..., Rig], where: str
    ) -> None:
        rig = make_rig(**{URL: FakeReply(302, where)})

        with pytest.raises(WeightsError, match="refused to fetch from"):
            rig.cache().ensure(model(pin()))

        assert rig.opener.calls == [URL]
        assert rig.files() == []

    def test_a_pinned_url_off_the_host_list_is_never_requested(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        elsewhere = "https://example.com/model.bin"
        rig = make_rig()

        with pytest.raises(WeightsError, match="not a host that model files are fetched from"):
            rig.cache().ensure(model(pin(url=elsewhere)))

        assert rig.opener.calls == []

    def test_more_redirects_than_allowed_are_refused(self, make_rig: Callable[..., Rig]) -> None:
        hops = [f"https://huggingface.co/hop{n}" for n in range(MAX_REDIRECTS + 1)]
        chain = [URL, *hops]
        rig = make_rig()
        rig.opener = FakeOpener({here: FakeReply(302, there) for here, there in pairwise(chain)})

        with pytest.raises(WeightsError, match=f"more than {MAX_REDIRECTS} redirects"):
            rig.cache().ensure(model(pin()))

        assert rig.opener.calls == chain[:-1]

    def test_the_last_allowed_redirect_is_followed(self, make_rig: Callable[..., Rig]) -> None:
        hops = [f"https://huggingface.co/hop{n}" for n in range(MAX_REDIRECTS)]
        chain = [URL, *hops]
        routes = {here: FakeReply(302, there) for here, there in pairwise(chain)}
        rig = make_rig()
        rig.opener = FakeOpener({**routes, hops[-1]: FakeReply(200, body=BODY)})

        rig.cache().ensure(model(pin()))

        assert rig.files() == ["model.bin"]

    @pytest.mark.parametrize("reply", [FakeReply(404), FakeReply(302)], ids=["404", "no-location"])
    def test_an_answer_that_is_neither_a_file_nor_a_redirect_is_refused(
        self, make_rig: Callable[..., Rig], reply: FakeReply
    ) -> None:
        rig = make_rig(**{URL: reply})

        with pytest.raises(WeightsError, match=f"answered HTTP {reply.status}"):
            rig.cache().ensure(model(pin()))

        assert rig.files() == []

    def test_a_download_past_its_deadline_is_refused(self, make_rig: Callable[..., Rig]) -> None:
        rig = make_rig()
        rig.times = [0.0, 3600.5]

        with pytest.raises(WeightsError, match="did not arrive within 3600 s"):
            rig.cache().ensure(model(pin()))

        assert rig.files() == []

    def test_a_partial_file_from_another_fetch_is_left_alone(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig()
        rig.root.joinpath("toy").mkdir(parents=True)
        rig.root.joinpath("toy", "model.bin.part").write_bytes(b"half")

        with pytest.raises(WeightsError, match="another fetch may be running"):
            rig.cache().ensure(model(pin()))

        assert rig.root.joinpath("toy", "model.bin.part").read_bytes() == b"half"
        assert rig.opener.calls == []


class TestNeverReplaced:
    @pytest.mark.parametrize(
        ("content", "reason"),
        [(BODY[:-1], f"{len(BODY) - 1} bytes where {len(BODY)}"), (OTHER, "sha256 differs")],
        ids=["wrong-size", "wrong-sha256"],
    )
    def test_a_file_in_the_cache_that_is_not_the_pin_is_refused_and_kept(
        self, make_rig: Callable[..., Rig], content: bytes, reason: str
    ) -> None:
        rig = make_rig()
        rig.root.joinpath("toy").mkdir(parents=True)
        rig.root.joinpath("toy", "model.bin").write_bytes(content)

        with pytest.raises(WeightsError, match=reason):
            rig.cache().ensure(model(pin()))

        assert rig.root.joinpath("toy", "model.bin").read_bytes() == content
        assert rig.opener.calls == []

    def test_a_folder_in_place_of_the_file_is_not_a_file(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig()
        rig.root.joinpath("toy", "model.bin").mkdir(parents=True)

        with pytest.raises(WeightsError, match="not a regular file"):
            rig.cache().ensure(model(pin()))

    def test_a_file_that_appears_during_the_fetch_is_kept(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig()
        final = rig.root / "toy" / "model.bin"

        def racing(url: str) -> FakeReply:
            final.write_bytes(b"theirs")
            return FakeReply(200, body=BODY)

        cache = WeightsCache(rig.root, racing, lambda _: PLENTY)

        with pytest.raises(WeightsError, match="appeared during the fetch"):
            cache.ensure(model(pin()))

        assert final.read_bytes() == b"theirs"
        assert rig.files() == ["model.bin"]


class TestLook:
    def test_each_file_reads_present_absent_or_wrong(self, make_rig: Callable[..., Rig]) -> None:
        second = "https://huggingface.co/vendor/model/resolve/abc/config.json"
        rig = make_rig()
        rig.root.joinpath("toy").mkdir(parents=True)
        rig.root.joinpath("toy", "model.bin").write_bytes(BODY)
        rig.root.joinpath("toy", "tokens.json").write_bytes(b"short")

        looks = rig.cache().look(
            model(pin(), pin("config.json", OTHER, second), pin("tokens.json", OTHER, second))
        )

        assert [(look.pinned.file, look.state, look.size) for look in looks] == [
            ("model.bin", "present", len(BODY)),
            ("config.json", "absent", None),
            ("tokens.json", "wrong size", 5),
        ]
        assert rig.opener.calls == []

    def test_a_relative_cache_folder_is_refused(self) -> None:
        with pytest.raises(ValueError, match="absolute Path"):
            WeightsCache(Path("weights"))


class TestUrlProblem:
    @pytest.mark.parametrize(
        "url",
        [
            URL,
            CDN,
            "https://hf.co/x",
            "https://HuggingFace.co/x",
            "https://cdn-lfs.hf.co/x",
            "https://cloud.cp.jku.at/public.php/dav/files/x/final0.ckpt",
        ],
    )
    def test_https_on_a_listed_domain_or_its_subdomain_passes(self, url: str) -> None:
        assert url_problem(url) is None

    def test_the_problem_never_shows_the_query(self) -> None:
        problem = url_problem("http://huggingface.co/x?token=secret")

        assert problem == "http://huggingface.co/x is not https"


def write_pins(folder: Path, document: object) -> Path:
    path = folder / "weights.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def pins_document(**changes: object) -> dict[str, object]:
    entry: dict[str, object] = {
        "file": "model.bin",
        "url": URL,
        "sha256": sha(BODY),
        "bytes": len(BODY),
    }
    entry.update(changes)
    return {
        "schema_version": 1,
        "models": [
            {
                "name": "toy",
                "for": "a test",
                "licence": "MIT",
                "licence_url": "https://example.org/licence",
                "read_on": "2026-11-05",
                "files": [entry],
            }
        ],
    }


class TestPins:
    def test_the_shipped_pins_load_and_each_url_is_on_the_host_list(self) -> None:
        models = load_models()

        assert "whisper-large-v3-turbo" in models
        for each in models.values():
            assert all(url_problem(pinned.url) is None for pinned in each.files)

    def test_the_speech_model_is_a_folder_of_five_files_of_about_1_6_gb(self) -> None:
        whisper = pinned_model("whisper-large-v3-turbo")

        assert {pinned.file for pinned in whisper.files} == {
            "config.json",
            "model.bin",
            "preprocessor_config.json",
            "tokenizer.json",
            "vocabulary.json",
        }
        assert 1_600_000_000 < whisper.total_bytes < 1_700_000_000

    def test_a_valid_file_gives_its_models(self, tmp_path: Path) -> None:
        models = load_models(write_pins(tmp_path, pins_document()))

        assert models == {"toy": model(pin())}

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            ({"url": "http://huggingface.co/x"}, "is not https"),
            ({"url": "https://example.com/x"}, "not a host that model files"),
            ({"sha256": "ABC"}, "64 lower-case hex"),
            ({"bytes": 0}, "positive whole number"),
            ({"bytes": True}, "positive whole number"),
            ({"file": "../escape.bin"}, "one plain file name"),
            ({"file": ".hidden"}, "one plain file name"),
        ],
        ids=["http", "host", "sha", "zero", "bool", "parent", "dot"],
    )
    def test_a_pin_that_breaks_a_rule_refuses_the_file(
        self, tmp_path: Path, change: dict[str, object], message: str
    ) -> None:
        with pytest.raises(WeightsError, match=message):
            load_models(write_pins(tmp_path, pins_document(**change)))

    def test_another_schema_version_is_refused(self, tmp_path: Path) -> None:
        document = pins_document()
        document["schema_version"] = 2

        with pytest.raises(WeightsError, match="version 1"):
            load_models(write_pins(tmp_path, document))

    def test_a_model_pinned_twice_is_refused(self, tmp_path: Path) -> None:
        document = pins_document()
        models = document["models"]
        assert isinstance(models, list)
        document["models"] = [*models, *models]

        with pytest.raises(WeightsError, match="pinned twice"):
            load_models(write_pins(tmp_path, document))

    def test_an_unknown_model_names_the_pinned_ones(self, tmp_path: Path) -> None:
        with pytest.raises(WeightsError, match="no model named 'other' is pinned; pinned: toy"):
            pinned_model("other", write_pins(tmp_path, pins_document()))

    def test_the_shipped_file_is_the_default(self) -> None:
        assert PINS_PATH.name == "weights.json"
        assert PINS_PATH.is_file()


class TestWeightsDir:
    def test_the_xdg_cache_folder_is_used_when_it_is_absolute(self) -> None:
        assert weights_dir({"XDG_CACHE_HOME": "/c", "HOME": "/h"}) == Path(
            "/c/mozg-video/davinci-resolve/weights"
        )

    @pytest.mark.parametrize("cache", ["", "relative/cache"])
    def test_without_an_absolute_xdg_cache_folder_it_is_under_home(self, cache: str) -> None:
        assert weights_dir({"XDG_CACHE_HOME": cache, "HOME": "/h"}) == Path(
            "/h/.cache/mozg-video/davinci-resolve/weights"
        )
