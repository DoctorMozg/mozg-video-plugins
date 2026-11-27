"""The two prompt writer agents and the profiles that say which one writes for a model."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_judge_rig import JudgeRig
from fal_write_docs import chain, run_write
from falkit.write_profiles import (
    WRITERS,
    WriterProfileError,
    load_profiles,
    profile_for,
    shipped_profiles,
)

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "agents"
COLOURS = {"red", "blue", "green", "yellow", "purple", "orange", "pink", "cyan"}
FIRST_PERSON = re.compile(r"\b(?:I|I'm|I'll|my|me|we|our)\b")
FIELD = re.compile(r"`((?:keep|profile)\.[a-z_]+)`")


def split_agent(name: str) -> tuple[dict[str, str], str]:
    text = (AGENTS / f"{name}.md").read_text(encoding="utf-8")
    assert text.startswith("---\n")
    head, _, body = text[4:].partition("\n---\n")
    return dict(line.split(": ", 1) for line in head.splitlines()), body


@pytest.mark.parametrize("name", WRITERS)
class TestEachWriter:
    def test_it_is_pinned_to_opus_and_reads_only(self, name: str) -> None:
        front, _ = split_agent(name)

        assert (front["name"], front["model"], front["tools"]) == (name, "opus", "Read")
        assert front["color"] in COLOURS

    def test_the_description_says_who_dispatches_it_and_when_not_to(self, name: str) -> None:
        description = split_agent(name)[0]["description"]

        assert description[0] == description[-1] == "'"
        assert description[1:].startswith("Pipeline-only writer")
        assert "Dispatched by fal-run" in description
        assert "Not for" in description
        assert len(description) <= 460

    def test_the_body_has_no_first_person_and_ends_with_red_flags(self, name: str) -> None:
        body = split_agent(name)[1]

        assert FIRST_PERSON.search(body) is None
        assert re.findall(r"^## .+$", body, re.MULTILINE)[-1] == "## Red Flags"

    def test_it_asks_for_the_prompt_alone_and_never_an_append(self, name: str) -> None:
        body = split_agent(name)[1]

        assert "The prompt text alone" in body
        assert "never the old one with sentences added" in body

    def test_the_brief_fields_it_names_are_fields_the_brief_has(
        self, name: str, make_judge: Callable[..., JudgeRig]
    ) -> None:
        rig = make_judge(*chain())
        done = run_write(rig, "brief", str(rig.plan_path), "--step", "scene-redraw2")
        brief = json.loads(done.out)
        for field in FIELD.findall(split_agent(name)[1]):
            group, key = field.split(".")
            assert key in brief[group], field


class TestTheProfiles:
    def test_every_model_with_a_profile_has_an_agent_file(self) -> None:
        for profile in shipped_profiles():
            assert (AGENTS / f"{profile.writer}.md").is_file()

    def test_stills_and_takes_go_to_their_own_writer(self) -> None:
        assert profile_for("google/nano-banana-2.1/edit").writer == "stills-writer"  # type: ignore[union-attr]
        assert profile_for("fal-ai/nano-banana-pro/edit").writer == "stills-writer"  # type: ignore[union-attr]
        for endpoint in (
            "bytedance/seedance-2.5/reference-to-video",
            "minimax/h3/image-to-video",
            "minimax/h3-max/text-to-video",
        ):
            assert profile_for(endpoint).writer == "takes-writer"  # type: ignore[union-attr]

    def test_plain_h3_and_h3_max_do_not_share_a_prefix(self) -> None:
        assert profile_for("minimax/h3/text-to-video").model == "h3"  # type: ignore[union-attr]
        assert profile_for("minimax/h3-max/text-to-video").model == "h3-max"  # type: ignore[union-attr]

    def test_a_model_without_a_profile_has_no_writer(self) -> None:
        assert profile_for("openai/gpt-image-2") is None

    def test_an_unmeasured_cap_says_so(self) -> None:
        for profile in shipped_profiles():
            if profile.writer == "takes-writer":
                assert "UNTESTED" in profile.max_chars_note

    def test_a_profile_file_with_a_missing_notes_file_is_refused(self, tmp_path: Path) -> None:
        text = (ROOT / "data" / "writer_profiles.json").read_text(encoding="utf-8")
        broken = tmp_path / "profiles.json"
        broken.write_text(text.replace("plates.md", "nowhere.md"), encoding="utf-8")

        with pytest.raises(WriterProfileError, match=r"nowhere\.md"):
            load_profiles(broken)
