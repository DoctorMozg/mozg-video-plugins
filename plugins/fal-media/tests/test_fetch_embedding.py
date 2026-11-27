"""A cloned voice is a safetensors embedding: fetched, hashed and kept, never read as sound."""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import pytest
from fal_fetch_cli_docs import entry_of, finished, kinds
from fal_fetch_docs import (
    SOUND_ONLY,
    FakeReply,
    a_job,
    media_reply,
    names,
    only,
    rig,
)
from fal_fetch_run_docs import make_rig
from falkit.command import EXIT_OK
from falkit.fetch import Fetched, Rejected
from falkit.fetch_embedding import EMBEDDING_TYPE, EmbeddingError, read_embedding
from falkit.hook_results import read_reply
from falkit.ledger import Ledger
from falkit.models import Models

CLONE = "fal-ai/qwen-3-tts/clone-voice/1.7b"
EMBEDDING_URL = "https://v3b.fal.media/files/b/zebra/speaker-embedding.safetensors"


def safetensors(
    tensors: dict[str, object] | None = None, data_bytes: int | None = None, trailing: int = 0
) -> bytes:
    """A whole safetensors file: one tensor of 1 x 8 floats unless `tensors` says else."""
    header = (
        {"spk_embedding": {"dtype": "F32", "shape": [1, 8], "data_offsets": [0, 32]}}
        if tensors is None
        else tensors
    )
    ends = [
        entry["data_offsets"][1]
        for entry in header.values()
        if isinstance(entry, dict) and len(entry.get("data_offsets", ())) == 2
    ]
    size = max(ends, default=0) if data_bytes is None else data_bytes
    text = json.dumps(header).encode()
    return struct.pack("<Q", len(text)) + text + b"\x00" * (size + trailing)


EMBEDDING = safetensors()
SHA256 = hashlib.sha256(EMBEDDING).hexdigest()


def embedding_reply(body: bytes = EMBEDDING) -> FakeReply:
    return media_reply(body, EMBEDDING_TYPE)


def a_tensor(**changes: object) -> dict[str, object]:
    entry: dict[str, object] = {"dtype": "F32", "shape": [1, 8], "data_offsets": [0, 32]}
    entry.update(changes)
    return {"spk_embedding": entry}


class TestReadEmbedding:
    def test_a_whole_file_is_read_as_its_tensors(self, tmp_path: Path) -> None:
        path = tmp_path / "voice.safetensors"
        path.write_bytes(
            safetensors(
                {
                    "__metadata__": {"format": "pt"},
                    "a": {"dtype": "F32", "shape": [2], "data_offsets": [0, 8]},
                    "b": {"dtype": "BF16", "shape": [4], "data_offsets": [8, 16]},
                }
            )
        )

        assert read_embedding(path).tensors == ("a", "b")

    @pytest.mark.parametrize(
        ("body", "problem"),
        [
            pytest.param(b"", "shorter than the 8 bytes", id="empty"),
            pytest.param(b"RIFF\x00\x00\x00\x00WAVEfmt ", "header of", id="a wav"),
            pytest.param(struct.pack("<Q", 0), "header of 0 bytes", id="empty header"),
            pytest.param(struct.pack("<Q", 10**9) + b"{}", "header of 1000000000 bytes", id="huge"),
            pytest.param(struct.pack("<Q", 5) + b"{oops", "not JSON", id="not json"),
            pytest.param(struct.pack("<Q", 2) + b"[]", "must be an object", id="a list"),
            pytest.param(
                struct.pack("<Q", 40) + b"{}" * 5, "header of 40 bytes", id="past the end"
            ),
            pytest.param(struct.pack("<Q", 3) + b"{}", "header of 3 bytes", id="one byte past"),
            pytest.param(
                struct.pack("<Q", 1_000_002) + b"{" + b" " * 1_000_000 + b"}",
                "header of 1000002 bytes",
                id="over the cap",
            ),
            pytest.param(safetensors({}), "holds no tensor", id="no tensor"),
            pytest.param(safetensors({"a": 5}), "must be an object", id="tensor not an object"),
            pytest.param(safetensors(a_tensor(dtype="")), "dtype", id="empty dtype"),
            pytest.param(safetensors(a_tensor(shape=[True])), "shape", id="a flag as a size"),
            pytest.param(safetensors(a_tensor(dtype=3)), "dtype", id="dtype"),
            pytest.param(safetensors(a_tensor(shape="1x8")), "shape", id="shape"),
            pytest.param(safetensors(a_tensor(shape=[1, -8])), "shape", id="negative shape"),
            pytest.param(safetensors(a_tensor(data_offsets=[0])), "data_offsets", id="one offset"),
            pytest.param(
                safetensors(a_tensor(data_offsets=[8, 4])), "data_offsets", id="backwards"
            ),
            pytest.param(
                safetensors(a_tensor(data_offsets=[-4, 28])), "data_offsets", id="negative"
            ),
            pytest.param(safetensors(data_bytes=16), "end at 32", id="cut short"),
            pytest.param(safetensors(trailing=4), "4 bytes", id="bytes nobody describes"),
        ],
    )
    def test_a_file_that_is_no_safetensors_is_refused_with_what_is_wrong(
        self, tmp_path: Path, body: bytes, problem: str
    ) -> None:
        path = tmp_path / "voice.safetensors"
        path.write_bytes(body)

        with pytest.raises(EmbeddingError, match=problem):
            read_embedding(path)

    def test_tensors_listed_out_of_order_are_read_by_their_positions(self, tmp_path: Path) -> None:
        path = tmp_path / "voice.safetensors"
        path.write_bytes(
            safetensors(
                {
                    "b": {"dtype": "F32", "shape": [2], "data_offsets": [8, 16]},
                    "a": {"dtype": "F32", "shape": [2], "data_offsets": [0, 8]},
                }
            )
        )

        assert read_embedding(path).tensors == ("b", "a")

    def test_two_tensors_over_the_same_bytes_are_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "voice.safetensors"
        path.write_bytes(
            safetensors(
                {
                    "a": {"dtype": "F32", "shape": [2], "data_offsets": [0, 8]},
                    "b": {"dtype": "F32", "shape": [2], "data_offsets": [4, 12]},
                }
            )
        )

        with pytest.raises(EmbeddingError, match="gap or overlap"):
            read_embedding(path)

    def test_a_gap_between_two_tensors_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "voice.safetensors"
        path.write_bytes(
            safetensors(
                {
                    "a": {"dtype": "F32", "shape": [2], "data_offsets": [0, 8]},
                    "b": {"dtype": "F32", "shape": [2], "data_offsets": [16, 24]},
                }
            )
        )

        with pytest.raises(EmbeddingError, match="gap"):
            read_embedding(path)


class TestFetchOfAnEmbedding:
    def test_it_is_kept_hashed_and_never_given_to_ffprobe(self, tmp_path: Path) -> None:
        folder = tmp_path / "out"
        fetching = rig([embedding_reply()])

        outcome = only(fetching, a_job(folder, EMBEDDING_URL, kind="speech"))

        assert isinstance(outcome, Fetched)
        assert (outcome.path, outcome.size, outcome.sha256) == (
            folder / "call.safetensors",
            len(EMBEDDING),
            SHA256,
        )
        assert (outcome.probe.format_name, outcome.probe.has_audio, outcome.probe.has_video) == (
            "safetensors",
            False,
            False,
        )
        assert (folder / "call.safetensors").read_bytes() == EMBEDDING
        assert names(folder) == ["call.safetensors"]
        assert [args[:2] for args, _ in fetching.runner.calls] == [("ffprobe", "-version")]

    def test_a_link_with_no_suffix_is_named_by_the_type_the_server_sent(
        self, tmp_path: Path
    ) -> None:
        folder = tmp_path / "out"
        fetching = rig([embedding_reply()])

        outcome = only(fetching, a_job(folder, "https://v3.fal.media/files/a/out", kind="speech"))

        assert isinstance(outcome, Fetched)
        assert outcome.path == folder / "call.safetensors"

    def test_a_link_to_a_safetensors_file_is_fetched_when_no_kind_is_given(
        self, tmp_path: Path
    ) -> None:
        fetching = rig([media_reply(EMBEDDING, None)])

        outcome = only(fetching, a_job(tmp_path / "out", EMBEDDING_URL))

        assert isinstance(outcome, Fetched)
        assert outcome.path.suffix == ".safetensors"

    @pytest.mark.parametrize("kind", ["video", "image", "music", "sound"])
    def test_a_request_for_another_kind_does_not_take_it_for_its_file(
        self, tmp_path: Path, kind: str
    ) -> None:
        folder = tmp_path / "out"
        fetching = rig([embedding_reply()])

        outcome = only(fetching, a_job(folder, EMBEDDING_URL, kind=kind))

        assert isinstance(outcome, Rejected)
        assert outcome.problems == (f"it is a voice embedding, but a {kind} file was asked for",)
        assert names(folder) == ["call.safetensors.rejected"]

    def test_a_body_that_is_no_safetensors_is_set_aside_with_the_reason(
        self, tmp_path: Path
    ) -> None:
        folder = tmp_path / "out"
        fetching = rig([embedding_reply(b"RIFF....WAVEfmt " * 4)])

        outcome = only(fetching, a_job(folder, EMBEDDING_URL, kind="speech"))

        assert isinstance(outcome, Rejected)
        assert "not a safetensors file" in outcome.problems[0]
        assert names(folder) == ["call.safetensors.rejected"]

    def test_a_file_cut_off_in_the_middle_is_not_kept(self, tmp_path: Path) -> None:
        fetching = rig([embedding_reply(EMBEDDING[:-8])])

        outcome = only(fetching, a_job(tmp_path / "out", EMBEDDING_URL, kind="speech"))

        assert isinstance(outcome, Rejected)

    def test_a_sound_is_still_checked_as_sound(self, tmp_path: Path) -> None:
        fetching = rig([media_reply(b"a tone", "audio/mpeg")], SOUND_ONLY)

        outcome = only(
            fetching, a_job(tmp_path / "out", "https://v3.fal.media/a.mp3", kind="speech")
        )

        assert isinstance(outcome, Fetched)
        assert (outcome.probe.has_audio, outcome.probe.has_video) == (True, False)
        assert "-show_streams" in fetching.runner.calls[-1][0]


class TestTheCloneInTheLedger:
    def wait_for_jobs_reply(self) -> dict[str, object]:
        """The shape `wait_for_jobs` replied with for a voice design, carrying a clone's file."""
        return {
            "status": "resolved",
            "all_terminal": True,
            "jobs": [
                {
                    "index": 0,
                    "endpoint_id": CLONE,
                    "request_id": "01a1b07f-acd5-72b1-9493-d5ae9d4d306f",
                    "queue_status": "COMPLETED",
                    "status": "completed",
                    "terminal": True,
                    "result": {
                        "speaker_embedding": {
                            "url": EMBEDDING_URL,
                            "content_type": EMBEDDING_TYPE,
                            "file_name": "speaker-embedding.safetensors",
                            "file_size": len(EMBEDDING),
                        }
                    },
                    "has_result": True,
                }
            ],
        }

    def test_the_link_of_the_reply_is_fetched_recorded_and_the_call_verified(
        self, ledger: Ledger, put_rows: object, tmp_path: Path
    ) -> None:
        links = read_reply(self.wait_for_jobs_reply()).links
        assert [link.url for link in links] == [EMBEDDING_URL]
        put_rows(*finished(EMBEDDING_URL, endpoint=CLONE))  # type: ignore[operator]
        folder = tmp_path / "out"
        fetching = make_rig(ledger, folder, [embedding_reply()], models=Models.load)

        result = fetching.fetch("toolu_1")

        assert result.status == EXIT_OK
        assert f"fetched   {folder / 'toolu_1.safetensors'}" in result.out
        assert f"voice embedding, {len(EMBEDDING)} bytes, sha256 {SHA256[:12]}" in result.out
        recorded = entry_of(ledger).files
        assert list(recorded) == [
            {
                "path": str(folder / "toolu_1.safetensors"),
                "name": "toolu_1.safetensors",
                "bytes": len(EMBEDDING),
                "sha256": SHA256,
                "url": EMBEDDING_URL,
                "probe": {"has_audio": False},
            }
        ]
        assert "verified" in kinds(ledger)
        assert "the worst case stays" in result.out
