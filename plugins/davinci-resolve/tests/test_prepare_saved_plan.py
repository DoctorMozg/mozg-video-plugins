"""Saved plans: reading one back, and naming what differs between it and a new run."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from pathlib import Path

import pytest
from dvrkit.prepare_io import PrepareInputError
from dvrkit.prepare_model import ManifestRef, Plan, Skipped
from dvrkit.prepare_plan import PlanSettings, load_saved_plan, plan_differences
from dvrkit.prepare_select import Selection
from dvrkit.sizes import GIB
from prepare_docs import provider_clip, silent_clip
from prepare_fakes import Rig, clip_at, shot_of


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path / "out")


class TestSavedPlan:
    def planned(self, rig: Rig, *keys: str) -> Plan:
        for key in keys:
            rig.add(clip_at(key), provider_clip(path=clip_at(key)))
        return rig.plan(*(shot_of(key) for key in keys))

    def save(self, tmp_path: Path, plan: Plan, name: str = "plan.json") -> Path:
        path = tmp_path / name
        path.write_text(json.dumps(plan.as_dict()), encoding="utf-8")
        return path

    def test_a_plan_saved_and_read_back_differs_from_itself_in_nothing(
        self, tmp_path: Path, rig: Rig
    ) -> None:
        plan = self.planned(rig, "s1", "s2")

        saved = load_saved_plan(self.save(tmp_path, plan))

        assert plan_differences(saved, plan) == []

    def test_the_clock_and_the_room_may_change_between_plan_and_apply(
        self, tmp_path: Path, rig: Rig
    ) -> None:
        plan = self.planned(rig, "s1")
        saved = load_saved_plan(self.save(tmp_path, plan))
        rig.free = 5 * GIB

        later = rig.plan(shot_of("s1"))

        assert plan_differences(saved, replace(later, created_at="2030-01-01T00:00:00Z")) == []

    def test_a_source_whose_bytes_changed_is_named(self, tmp_path: Path, rig: Rig) -> None:
        plan = self.planned(rig, "s1")
        saved = load_saved_plan(self.save(tmp_path, plan))
        rig.hasher.changed[clip_at("s1")] = "f" * 64

        assert plan_differences(saved, rig.plan(shot_of("s1"))) == [
            "shot 's1': the file changed since the plan: its SHA-256 differs"
        ]

    def test_a_source_whose_size_changed_is_named_with_both_sizes(
        self, tmp_path: Path, rig: Rig
    ) -> None:
        plan = self.planned(rig, "s1")
        saved = load_saved_plan(self.save(tmp_path, plan))
        rig.add(clip_at("s1"), provider_clip(path=clip_at("s1"), size_bytes=4321))

        assert plan_differences(saved, rig.plan(shot_of("s1"))) == [
            "shot 's1': the file changed since the plan: 1000 bytes then, 4321 now"
        ]

    def test_a_key_that_points_at_another_file_is_named(self, tmp_path: Path, rig: Rig) -> None:
        plan = self.planned(rig, "s1")
        saved = load_saved_plan(self.save(tmp_path, plan))
        other = clip_at("s1", "other.mp4")
        rig.add(other, provider_clip(path=other))

        found = plan_differences(saved, rig.plan(shot_of("s1", "other.mp4")))

        assert found[0].startswith(
            "shot 's1': the file is another one: '/clips/s1.mp4', now '/clips/other.mp4'"
        )

    def test_items_that_came_or_went_are_named(self, tmp_path: Path, rig: Rig) -> None:
        saved = load_saved_plan(self.save(tmp_path, self.planned(rig, "s1", "s2")))
        rig.add(clip_at("s3"), provider_clip(path=clip_at("s3")))

        found = plan_differences(saved, rig.plan(shot_of("s1"), shot_of("s3")))

        assert found == [
            "shot 's2' is in the saved plan but not in this run",
            "shot 's3' is in this run but not in the saved plan",
        ]

    def test_a_changed_decision_is_named_by_its_part(self, tmp_path: Path, rig: Rig) -> None:
        rig.add(clip_at("s1"), silent_clip(path=clip_at("s1")))
        saved = load_saved_plan(self.save(tmp_path, rig.plan(shot_of("s1"))))

        left = rig.planner.plan(
            Selection(candidates=(shot_of("s1"),)), PlanSettings(rig.out, silence="leave")
        )

        assert plan_differences(saved, left) == [
            "silence differs: 'add' in the saved plan, 'leave' now",
            "shot 's1': outcome changed",
            "shot 's1': actions changed",
            "shot 's1': recipe changed",
            "shot 's1': target changed",
        ]

    def test_the_folder_the_rate_and_the_manifest_are_compared_too(
        self, tmp_path: Path, rig: Rig
    ) -> None:
        saved = load_saved_plan(self.save(tmp_path, rig.plan()))
        elsewhere = Rig(tmp_path / "other")

        found = plan_differences(saved, elsewhere.plan(audio_rate=44100))

        assert found == [
            f"out differs: {str(rig.out)!r} in the saved plan, {str(tmp_path / 'other')!r} now",
            "audio_rate differs: 48000 in the saved plan, 44100 now",
        ]

    def test_a_manifest_that_changed_is_named_by_its_file_and_the_start_of_its_hash(
        self, tmp_path: Path, rig: Rig
    ) -> None:
        was = ManifestRef(Path("/m/manifest.json"), "a" * 64)
        saved = load_saved_plan(self.save(tmp_path, rig.plan(manifest=was)))

        found = plan_differences(saved, rig.plan(manifest=replace(was, sha256="b" * 64)))

        assert found == [
            "manifest differs: '/m/manifest.json' (SHA-256 aaaaaaaaaaaa) in the saved plan, "
            "'/m/manifest.json' (SHA-256 bbbbbbbbbbbb) now"
        ]

    def test_the_entries_left_out_are_compared(self, tmp_path: Path, rig: Rig) -> None:
        saved = load_saved_plan(self.save(tmp_path, rig.plan()))

        found = plan_differences(saved, rig.plan(skipped=(Skipped("x", "y"),)))

        assert found == ["the entries left out of the plan differ"]

    def test_a_long_list_of_differences_is_cut_after_ten(self, tmp_path: Path, rig: Rig) -> None:
        keys = [f"s{number}" for number in range(12)]
        saved = load_saved_plan(self.save(tmp_path, self.planned(rig, *keys)))
        for key in keys:
            rig.hasher.changed[clip_at(key)] = "e" * 64

        found = plan_differences(saved, rig.plan(*(shot_of(key) for key in keys)))

        assert len(found) == 11
        assert found[-1] == "and 2 more differences"

    @pytest.mark.parametrize(
        ("items", "why"),
        [
            ("none", "items must be a list"),
            ({}, "items must be a list"),
            ([7], "an item needs a kind and a key"),
            ([{"kind": "shot"}], "an item needs a kind and a key"),
            ([{"kind": "shot", "key": []}], "an item needs a kind and a key"),
        ],
    )
    def test_items_in_an_unknown_form_are_one_difference_and_the_log_says_why(
        self, rig: Rig, caplog: pytest.LogCaptureFixture, items: object, why: str
    ) -> None:
        caplog.set_level(logging.WARNING, logger="dvrkit.prepare_plan")
        plan = self.planned(rig, "s1")
        document = {**plan.as_dict(), "items": items}

        assert plan_differences(document, plan) == [
            "the items of the saved plan are not in a form this tool knows"
        ]
        assert f"cannot be compared: {why}" in caplog.text

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("outcome", "unchanged"),
            ("actions", []),
            ("recipe", None),
            ("target", "/elsewhere/s1.mov"),
            ("shares", "s0"),
            ("reason_code", "video_codec"),
        ],
    )
    def test_each_decided_part_of_an_item_is_compared_and_named(
        self, rig: Rig, field: str, value: object
    ) -> None:
        plan = self.planned(rig, "s1")
        document = json.loads(json.dumps(plan.as_dict()))
        document["items"][0][field] = value

        assert plan_differences(document, plan) == [f"shot 's1': {field} changed"]

    def test_a_source_that_is_not_an_object_is_one_difference(self, rig: Rig) -> None:
        plan = self.planned(rig, "s1")
        document = json.loads(json.dumps(plan.as_dict()))
        document["items"][0]["source"] = None

        assert plan_differences(document, plan) == ["shot 's1': the file differs"]

    def test_ten_differences_are_all_listed(self, tmp_path: Path, rig: Rig) -> None:
        keys = [f"s{number}" for number in range(10)]
        saved = load_saved_plan(self.save(tmp_path, self.planned(rig, *keys)))
        for key in keys:
            rig.hasher.changed[clip_at(key)] = "e" * 64

        found = plan_differences(saved, rig.plan(*(shot_of(key) for key in keys)))

        assert len(found) == 10
        assert not any("more differences" in line for line in found)

    def test_a_hostile_key_is_shown_on_one_clipped_line(self, tmp_path: Path, rig: Rig) -> None:
        plan = self.planned(rig, "s1")
        document = json.loads(json.dumps(plan.as_dict()))
        document["items"][0]["key"] = "a\nb\x1b" + "x" * 300

        found = plan_differences(document, plan)

        assert all("\n" not in line and "\x1b" not in line and len(line) < 200 for line in found)
        assert len(found) == 2


class TestLoadingASavedPlan:
    def write(self, tmp_path: Path, text: str | bytes) -> Path:
        path = tmp_path / "plan.json"
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        return path

    def test_a_plan_made_by_this_tool_is_read(self, tmp_path: Path, rig: Rig) -> None:
        text = json.dumps(rig.plan().as_dict())

        assert load_saved_plan(self.write(tmp_path, text))["mode"] == "plan"

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            (b"\xff\xfe", "is not UTF-8 text"),
            ("{not json", "is not JSON"),
            ('{"a": 1, "a": 2}', "is not JSON: the key 'a' appears twice"),
            ("[]", "was not made by 'dvr-prepare plan --json'"),
            ('{"tool": "dvr-prepare", "mode": "apply", "prepare_version": 1}', "was not made by"),
            ('{"tool": "other", "mode": "plan", "prepare_version": 1}', "was not made by"),
            (
                '{"tool": "dvr-prepare", "mode": "plan", "prepare_version": 2}',
                "is version 2; this tool reads version 1",
            ),
            (
                '{"tool": "dvr-prepare", "mode": "plan"}',
                "is version None; this tool reads version 1",
            ),
        ],
    )
    def test_anything_else_is_an_input_error_saying_why(
        self, tmp_path: Path, text: str | bytes, message: str
    ) -> None:
        with pytest.raises(PrepareInputError, match=message):
            load_saved_plan(self.write(tmp_path, text))

    def test_a_plan_that_is_not_there_is_an_input_error(self, tmp_path: Path) -> None:
        with pytest.raises(PrepareInputError, match=r"the saved plan .* does not exist"):
            load_saved_plan(tmp_path / "missing.json")
