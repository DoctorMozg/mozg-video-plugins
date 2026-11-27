"""A voice embedding in a plan is checked by its safetensors layout, never by ffprobe."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest
from fal_fetch_docs import FakeReply
from fal_media_check_docs import A_PICTURE, ProbeByName, faults_of, holding, plan_in
from fal_plan_docs import MakeFile, shipped_models
from fal_upload_docs import a_file, a_job, putting, uploader_for
from falkit.plan_media import MediaChecker
from falkit.upload import UploadRefusedError

FIELD = "speaker_voice_embedding_file_url"


def safetensors() -> bytes:
    header = json.dumps({"emb": {"dtype": "F32", "shape": [1, 8], "data_offsets": [0, 32]}})
    return struct.pack("<Q", len(header)) + header.encode() + bytes(32)


@pytest.fixture
def probe() -> ProbeByName:
    return ProbeByName({"plate.png": A_PICTURE})


@pytest.fixture
def checker(probe: ProbeByName) -> MediaChecker:
    return MediaChecker(shipped_models(), probe)


class TestAVoiceEmbeddingFile:
    def test_a_whole_embedding_passes_without_ffprobe(
        self, checker: MediaChecker, probe: ProbeByName, make_file: MakeFile
    ) -> None:
        folder = make_file("film/narrator.safetensors", safetensors()).parent
        plan = plan_in(folder, holding(**{FIELD: "@file:narrator.safetensors"}))

        assert faults_of(checker, plan) == ()
        assert probe.asked == []

    def test_a_file_that_is_no_safetensors_is_refused_with_the_layout_fault(
        self, checker: MediaChecker, make_file: MakeFile
    ) -> None:
        folder = make_file("film/narrator.safetensors", b"not a tensor file").parent
        plan = plan_in(folder, holding(**{FIELD: "@file:narrator.safetensors"}))

        (found,) = faults_of(checker, plan)

        assert "not a safetensors file" in found
        assert FIELD in found

    def test_an_embedding_on_a_field_that_takes_a_sound_is_refused(
        self, checker: MediaChecker, make_file: MakeFile
    ) -> None:
        folder = make_file("film/narrator.safetensors", safetensors()).parent
        plan = plan_in(folder, holding(audio_urls=["@file:narrator.safetensors"]))

        (found,) = faults_of(checker, plan)

        assert "voice embedding" in found
        assert "audio_urls takes a sound" in found

    def test_a_missing_embedding_is_told_as_missing(
        self, checker: MediaChecker, tmp_path: Path
    ) -> None:
        plan = plan_in(tmp_path, holding(**{FIELD: "@file:gone.safetensors"}))

        (found,) = faults_of(checker, plan)

        assert "does not exist" in found


class TestUploadingAnEmbedding:
    def test_a_whole_embedding_goes_up_and_ffprobe_never_runs(self, tmp_path: Path) -> None:
        body = safetensors()
        path = a_file(tmp_path, body, "narrator.safetensors")
        transport = putting(FakeReply(200))
        uploader, runner = uploader_for(transport)

        done = uploader.upload(a_job(path))

        assert transport.puts[0].body == body
        assert done.probe.duration_s is None
        assert runner.calls == []

    def test_a_broken_embedding_is_refused_and_nothing_is_sent(self, tmp_path: Path) -> None:
        path = a_file(tmp_path, b"not a tensor file", "narrator.safetensors")
        transport = putting()
        uploader, _ = uploader_for(transport)

        with pytest.raises(UploadRefusedError, match="not a safetensors file"):
            uploader.upload(a_job(path))

        assert transport.puts == []
