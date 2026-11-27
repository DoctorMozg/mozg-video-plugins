"""The metrics file beside a fetched file: keyed by sha256, merged per measure, read back whole."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fal_contract_docs import CONTRACTS_DIR
from falkit.metrics_file import (
    Method,
    MetricsFileError,
    metrics_path,
    read_metrics,
    record_metrics,
)

SHA = "a" * 64
OTHER_SHA = "b" * 64
YUNET = Method("yunet", "2026may")
FFMPEG = Method("ffmpeg", "6.1.1")
FACES = [{"person": "The fisherman", "readable": True, "similarity": {"median": 0.7, "min": 0.6}}]
PREFILTER = {"exposure": 0.4, "blur": 2.5, "hash": "c3e1f0d8b4a29c71"}
LEDGER_EXAMPLE = CONTRACTS_DIR / "generation-ledger" / "examples" / "harbour-morning.json"


@pytest.fixture
def take(tmp_path: Path) -> Path:
    path = tmp_path / "s02-t1.mp4"
    path.write_bytes(b"take")
    return path


def example_metrics() -> list[dict[str, object]]:
    document = json.loads(LEDGER_EXAMPLE.read_text(encoding="utf-8"))
    return [
        file["metrics"]
        for entry in document["entries"]
        for file in entry.get("files", [])
        if "metrics" in file
    ]


class TestRecordAndRead:
    def test_the_file_sits_beside_the_take(self, take: Path) -> None:
        assert record_metrics(take, SHA, {"faces": FACES}, [YUNET]) == metrics_path(take)
        assert metrics_path(take).name == "s02-t1.mp4.metrics.json"
        assert take.read_bytes() == b"take"

    def test_what_was_recorded_is_read_back_with_its_method(self, take: Path) -> None:
        record_metrics(take, SHA, {"faces": FACES}, [YUNET])
        assert read_metrics(take, SHA) == {"faces": FACES, "method": [YUNET.as_document()]}

    def test_nothing_measured_reads_as_none(self, take: Path) -> None:
        assert read_metrics(take, SHA) is None
        record_metrics(take, SHA, {"faces": FACES}, [YUNET])
        assert read_metrics(take, OTHER_SHA) is None

    def test_no_temporary_file_is_left(self, take: Path) -> None:
        record_metrics(take, SHA, {"faces": FACES}, [YUNET])
        assert sorted(os.listdir(take.parent)) == ["s02-t1.mp4", "s02-t1.mp4.metrics.json"]

    @pytest.mark.parametrize("metrics", example_metrics(), ids=lambda found: str(len(found)))
    def test_every_measure_of_the_contract_example_round_trips(
        self, take: Path, metrics: dict[str, object]
    ) -> None:
        method = metrics["method"]
        assert isinstance(method, list)
        measures = {key: value for key, value in metrics.items() if key != "method"}
        record_metrics(
            take, SHA, measures, [Method(each["name"], each["version"]) for each in method]
        )
        assert read_metrics(take, SHA) == metrics


class TestMerging:
    def test_a_second_measure_joins_the_first(self, take: Path) -> None:
        record_metrics(take, SHA, {"faces": FACES}, [YUNET])
        record_metrics(take, SHA, {"prefilter": PREFILTER}, [FFMPEG])
        assert read_metrics(take, SHA) == {
            "faces": FACES,
            "prefilter": PREFILTER,
            "method": [YUNET.as_document(), FFMPEG.as_document()],
        }

    def test_a_measure_run_again_replaces_only_its_own_key_and_method(self, take: Path) -> None:
        record_metrics(take, SHA, {"faces": FACES, "prefilter": PREFILTER}, [YUNET, FFMPEG])
        record_metrics(take, SHA, {"faces": []}, [Method("yunet", "2027jan")])
        assert read_metrics(take, SHA) == {
            "faces": [],
            "prefilter": PREFILTER,
            "method": [FFMPEG.as_document(), {"name": "yunet", "version": "2027jan"}],
        }

    def test_the_measures_of_other_bytes_stay_as_they_were(self, take: Path) -> None:
        record_metrics(take, SHA, {"faces": FACES}, [YUNET])
        record_metrics(take, OTHER_SHA, {"prefilter": PREFILTER}, [FFMPEG])
        assert read_metrics(take, SHA) == {"faces": FACES, "method": [YUNET.as_document()]}
        assert read_metrics(take, OTHER_SHA) == {
            "prefilter": PREFILTER,
            "method": [FFMPEG.as_document()],
        }


class TestRefusals:
    def test_an_unknown_measure_is_refused(self, take: Path) -> None:
        with pytest.raises(MetricsFileError, match="'loudness' is not a measure"):
            record_metrics(take, SHA, {"loudness": {}}, [YUNET])
        assert not metrics_path(take).exists()

    @pytest.mark.parametrize(("measure", "shape"), [("faces", "list"), ("speaker", "list")])
    def test_a_measure_of_the_wrong_shape_is_refused(
        self, take: Path, measure: str, shape: str
    ) -> None:
        with pytest.raises(MetricsFileError, match=f"{measure} must be a {shape}"):
            record_metrics(take, SHA, {measure: {}}, [YUNET])

    @pytest.mark.parametrize(
        ("measures", "method"), [({}, [YUNET]), ({"faces": FACES}, [])], ids=["none", "no method"]
    )
    def test_a_record_needs_a_measure_and_a_method(
        self, take: Path, measures: dict[str, object], method: list[Method]
    ) -> None:
        with pytest.raises(ValueError, match="at least one measure"):
            record_metrics(take, SHA, measures, method)

    def test_a_short_hash_is_a_programming_error(self, take: Path) -> None:
        with pytest.raises(ValueError, match="64 hex digits"):
            read_metrics(take, "abc")

    def test_a_method_needs_a_version(self) -> None:
        with pytest.raises(ValueError, match="a name and a version"):
            Method("yunet", " ")

    @pytest.mark.parametrize(
        ("content", "problem"),
        [
            ("{", "cannot be read"),
            ('{"schema_version": 2, "measures": {}}', "not a metrics file of version 1"),
            ('{"schema_version": 1, "measures": []}', "keyed by sha256"),
            ('{"schema_version": 1, "measures": {"abc": {}}}', "is not a sha256"),
            (
                json.dumps({"schema_version": 1, "measures": {SHA: {"faces": []}}}),
                "method must list",
            ),
            (
                json.dumps(
                    {
                        "schema_version": 1,
                        "measures": {SHA: {"faces": [], "method": [{"name": "x"}]}},
                    }
                ),
                "a name and a version",
            ),
        ],
    )
    def test_a_damaged_file_is_named_and_never_written_over(
        self, take: Path, content: str, problem: str
    ) -> None:
        metrics_path(take).write_text(content, encoding="utf-8")
        with pytest.raises(MetricsFileError, match=problem):
            read_metrics(take, SHA)
        with pytest.raises(MetricsFileError, match=problem):
            record_metrics(take, SHA, {"faces": FACES}, [YUNET])
        assert metrics_path(take).read_text(encoding="utf-8") == content
