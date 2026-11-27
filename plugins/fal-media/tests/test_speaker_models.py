"""The speaker model: its sound, its pinned files, its packages first, and the replay of it."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest
from fake_speaker import LIVE_SPEAKER_METHOD, LIVE_SPEAKER_SIMILARITY, live_speaker_models
from fal_fetch_docs import FakeTransport
from falkit.ml_packages import MissingPackageError, shipped_ml
from falkit.ml_weights import WeightsCache
from falkit.speaker_models import (
    FILES,
    SpeakerModelError,
    Speech,
    open_speaker_models,
    revision_of,
)

COMMIT = "0f99f2d0ebe89ac095bcc5903c4dd8f72b367286"
ONE_SECOND = bytes(2 * 16_000)


def digest(mark: str) -> str:
    return mark * 64


class TestTheSpeech:
    def test_its_seconds_count_16_bit_samples_at_16_khz(self) -> None:
        assert Speech(digest("a"), ONE_SECOND + bytes(16_000)).seconds == 1.5

    @pytest.mark.parametrize("samples", [b"", b"\x00\x01\x02"])
    def test_it_holds_whole_samples(self, samples: bytes) -> None:
        with pytest.raises(ValueError, match="whole 16-bit samples"):
            Speech(digest("a"), samples)

    def test_it_names_its_file_by_sha256(self) -> None:
        with pytest.raises(ValueError, match="sha256 must be 64 hex digits"):
            Speech("abc", ONE_SECOND)


class TestTheRevision:
    def test_the_shipped_files_share_one_commit(self) -> None:
        assert revision_of([shipped_ml().weight(name) for name in FILES]) == COMMIT

    def test_a_file_at_another_commit_is_refused(self) -> None:
        weights = [shipped_ml().weight(name) for name in FILES]
        weights[2] = replace(weights[2], url=weights[2].url.replace(COMMIT, "1" * 40))
        with pytest.raises(SpeakerModelError, match="must share one commit"):
            revision_of(weights)

    @pytest.mark.parametrize(
        "url",
        [
            f"https://huggingface.co/acme/spkrec-ecapa-voxceleb/resolve/{COMMIT}/hyperparams.yaml",
            f"https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb/blob/{COMMIT}/hyperparams.yaml",
            f"https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb/resolve/{COMMIT}/other.yaml",
        ],
    )
    def test_a_file_from_elsewhere_or_under_another_name_is_refused(self, url: str) -> None:
        weights = [shipped_ml().weight(name) for name in FILES]
        weights[0] = replace(weights[0], url=url)
        with pytest.raises(SpeakerModelError, match="is not pinned in speechbrain/spkrec"):
            revision_of(weights)


class TestOpening:
    def test_a_missing_package_names_one_line_for_all_three_and_fetches_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # None in sys.modules makes the import fail without loading anything.
        monkeypatch.setitem(sys.modules, "torch", None)
        home = tmp_path / "weights"
        transport = FakeTransport()

        with pytest.raises(MissingPackageError) as raised:
            open_speaker_models(WeightsCache(home, transport))

        message = str(raised.value)
        assert message.startswith("falkit measure sound --speaker needs the Python package torch")
        assert f"{sys.executable} -m pip install torch torchaudio speechbrain==1.1.1." in message
        assert transport.requests == []
        assert not home.exists()


class TestTheReplay:
    def test_it_answers_by_the_sha256_of_each_file_either_way_round(self) -> None:
        models = live_speaker_models({digest("a"): "A1", digest("b"): "A2", digest("c"): "B1"})
        take, voice, other = (Speech(digest(mark), ONE_SECOND) for mark in "abc")

        assert (
            models.model.similarity(take, voice) == LIVE_SPEAKER_SIMILARITY[frozenset({"A1", "A2"})]
        )
        assert models.model.similarity(voice, take) == models.model.similarity(take, voice)
        assert models.model.similarity(other, take) == 0.1086
        assert models.method == LIVE_SPEAKER_METHOD

    def test_one_reader_is_nearer_to_themself_than_to_the_other_reader(self) -> None:
        same = LIVE_SPEAKER_SIMILARITY[frozenset({"A1", "A2"})]
        assert same > max(
            LIVE_SPEAKER_SIMILARITY[frozenset({"A1", "B1"})],
            LIVE_SPEAKER_SIMILARITY[frozenset({"A2", "B1"})],
        )

    def test_a_file_no_clip_stands_for_was_never_measured(self) -> None:
        models = live_speaker_models({digest("a"): "A1"})
        with pytest.raises(AssertionError, match="no recorded clip stands for the file"):
            models.model.similarity(
                Speech(digest("a"), ONE_SECOND), Speech(digest("f"), ONE_SECOND)
            )
