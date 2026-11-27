"""mix.json: what one apply set and read back, in strict JSON under a name no record holds yet."""

from __future__ import annotations

import math
import os
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import Any

import pytest
from dvrkit.audio_items import Fades
from dvrkit.conform_report import PlanRef
from dvrkit.mix_gains import Targets
from dvrkit.mix_record import MixEntry, MixRecord, record_path, write_record
from dvrkit.strict_json import loads_strict

STAMP = "2026-11-04T10:00:00Z"
PLAN = PlanRef("/film/resolve/conform_plan.json", "ab" * 32)


def entry(**changes: Any) -> MixEntry:  # noqa: ANN401
    fields: dict[str, Any] = {
        "label": "A1@0:s01",
        "role": "sound",
        "file": "/film/media/takes/s01.mov",
        "track": 1,
        "start_frame": 0,
        "source_in": 12,
        "frames": 96,
        "decision": "target",
        "gain_set_db": -3.0,
        "gain_read_db": -3.0,
        "fades_set": Fades(6, 2),
        "fades_read": (6.0, 2.0),
    }
    return MixEntry(**{**fields, **changes})


def bed() -> MixEntry:
    return entry(
        label="A2@0:bed",
        role="stem",
        file="/film/media/music/bed.wav",
        track=2,
        source_in=0,
        frames=192,
        decision="planned",
        gain_set_db=None,
        gain_read_db=-14.0,
        fades_set=None,
        fades_read=None,
    )


def record(**changes: Any) -> MixRecord:  # noqa: ANN401
    fields: dict[str, Any] = {
        "written_at": STAMP,
        "plan": PLAN,
        "project": "Harbour",
        "timeline": "Harbour conform",
        "targets": Targets({"takes": -23.0}),
        "items": (entry(), bed()),
        "untested": ("SetFades with two lengths on an audio item",),
    }
    return MixRecord(**{**fields, **changes})


class TestDocument:
    def test_the_record_reads_back_as_strict_json_version_1(self) -> None:
        assert loads_strict(record().to_json()) == {
            "version": 1,
            "written_at": STAMP,
            "plan": {"path": "/film/resolve/conform_plan.json", "sha256": "ab" * 32},
            "project": "Harbour",
            "timeline": "Harbour conform",
            "targets": {"takes": -23.0},
            "items": {
                "A1@0:s01": {
                    "role": "sound",
                    "file": "/film/media/takes/s01.mov",
                    "track": 1,
                    "start_frame": 0,
                    "source_in": 12,
                    "source_out": 108,
                    "gain": {"decision": "target", "set_db": -3.0, "read_db": -3.0},
                    "fades": {"set": {"in": 6, "out": 2}, "read": {"in": 6.0, "out": 2.0}},
                },
                "A2@0:bed": {
                    "role": "stem",
                    "file": "/film/media/music/bed.wav",
                    "track": 2,
                    "start_frame": 0,
                    "source_in": 0,
                    "source_out": 192,
                    "gain": {"decision": "planned", "set_db": None, "read_db": -14.0},
                    "fades": {"set": None, "read": None},
                },
            },
            "untested": ["SetFades with two lengths on an audio item"],
        }

    def test_a_record_without_targets_or_items_is_still_a_record(self) -> None:
        document = loads_strict(record(targets=Targets({}), items=(), untested=()).to_json())

        assert isinstance(document, dict)
        assert (document["targets"], document["items"], document["untested"]) == ({}, {}, [])


class TestEntry:
    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"label": ""}, "the item label"),
            ({"role": "picture"}, "role must be one of sound, lane, stem"),
            ({"file": ""}, "file must be"),
            ({"track": 0}, "track must be a whole number, 1 or more"),
            ({"start_frame": -1}, "start_frame must be a whole number"),
            ({"frames": 0}, "frames must be a whole number, 1 or more"),
            ({"decision": "guess"}, "no gain decision 'guess'"),
            ({"gain_set_db": math.inf}, "gain_set_db must be a finite number or None"),
            ({"gain_read_db": "-3"}, "gain_read_db must be a finite number or None"),
            ({"fades_set": (6, 2)}, "fades_set must be Fades or None"),
            ({"fades_read": (6.0,)}, "fades_read must be two numbers or None"),
            ({"fades_read": (6.0, math.nan)}, "fades_read must be two numbers or None"),
        ],
    )
    def test_an_entry_that_says_nothing_true_is_refused(
        self, changes: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            entry(**changes)

    def test_an_entry_cannot_be_changed_afterwards(self) -> None:
        with pytest.raises(FrozenInstanceError):
            entry().gain_set_db = 1.0  # type: ignore[misc]


class TestRecord:
    def test_an_item_recorded_twice_is_refused(self) -> None:
        with pytest.raises(ValueError, match="an item is recorded twice: A1@0:s01"):
            record(items=(entry(), entry(gain_set_db=-2.0)))

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"written_at": ""}, "written_at"),
            ({"plan": ("/p", "ab")}, "a mix record needs a PlanRef and Targets"),
            ({"targets": {"takes": -23.0}}, "a mix record needs a PlanRef and Targets"),
            ({"project": ""}, "project"),
            ({"timeline": ""}, "timeline"),
            ({"items": ("A1@0:s01",)}, "items must be MixEntry values"),
            ({"untested": ("",)}, "an untested note"),
        ],
    )
    def test_a_record_that_cannot_be_written_is_refused(
        self, changes: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            record(**changes)


class TestWrite:
    def test_the_first_record_is_mix_json_next_to_the_plan(self, tmp_path: Path) -> None:
        path = write_record(record(), tmp_path)

        assert path == tmp_path / "mix.json"
        assert loads_strict(path.read_text(encoding="utf-8")) == loads_strict(record().to_json())

    def test_a_second_apply_never_writes_over_the_first(self, tmp_path: Path) -> None:
        first = write_record(record(), tmp_path)
        before = first.read_bytes()

        second = write_record(record(timeline="Harbour conform 2"), tmp_path)

        assert (first.read_bytes(), second.name) == (before, "mix_v2.json")

    def test_a_dangling_link_holds_its_name(self, tmp_path: Path) -> None:
        os.symlink(tmp_path / "gone.json", tmp_path / "mix.json")

        assert record_path(tmp_path).name == "mix_v2.json"

    def test_a_file_that_appears_at_the_name_stops_the_write(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        taken = tmp_path / "mix.json"
        monkeypatch.setattr("dvrkit.mix_record.record_path", lambda folder: taken)
        taken.write_text("earlier", encoding="utf-8")

        with pytest.raises(FileExistsError):
            write_record(record(), tmp_path)
        assert (taken.read_text(encoding="utf-8"), sorted(p.name for p in tmp_path.iterdir())) == (
            "earlier",
            ["mix.json"],
        )

    def test_only_a_record_is_written(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="record must be a MixRecord"):
            write_record("{}", tmp_path)  # type: ignore[arg-type]
        assert list(tmp_path.iterdir()) == []

    def test_the_folder_must_exist(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="the record goes into an existing folder"):
            write_record(record(), tmp_path / "missing")
