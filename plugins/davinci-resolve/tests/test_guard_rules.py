"""Rule data: which texts count as Resolve scripts, and how they stay in step with the API table."""

from __future__ import annotations

import pytest
from dvrkit.api_classes import ApiClassTable
from dvrkit.guard_rules import BANNED_CALLS, ENTRY_CALLS, is_resolve_script

# Banned names that other programs call too: seeing one is no sign of a Resolve script.
SHARED_BANNED = frozenset(
    {"Quit", "Fusion", "CloseProject", "DeleteFolder", "DeleteProject", "DeleteTrack"}
)


class TestWhatIsAResolveScript:
    @pytest.mark.parametrize(
        "text",
        [
            "import DaVinciResolveScript as dvr",
            "resolve = bmd.scriptapp('Resolve')",
            "import fusionscript",
            "manager = resolve.GetProjectManager()",
            "def purge(project):\n    project.GetMediaPool().DeleteClips([])\n",
            "def add(timeline):\n    return timeline.GetItemListInTrack('video', 1)\n",
            "job = project.AddRenderJob()",
            "media_pool.DeleteTimelines(timelines)",
        ],
    )
    def test_texts_that_work_with_resolve(self, text: str) -> None:
        assert is_resolve_script(text)

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "print('hello')",
            "bucket.DeleteBucket()",
            "fs.DeleteFolder(path)",
            "queue.DeleteTrack(3)",
            "app.Quit()",
            "# export for Fusion 360",
            "service.DeleteProject(project_id)",
            "name = item.GetName()\ncount = item.GetCount()",
            "client.GetMediaLibrary()",
        ],
    )
    def test_texts_that_do_not(self, text: str) -> None:
        assert not is_resolve_script(text)


class TestAgainstTheApiTable:
    def test_every_entry_call_is_a_method_of_the_api(self, table: ApiClassTable) -> None:
        unknown = [name for name in ENTRY_CALLS if table.class_of(name) is None]
        assert unknown == []

    def test_every_listed_banned_call_is_banned_in_the_table(self, table: ApiClassTable) -> None:
        not_banned = [name for name in BANNED_CALLS if table.class_of(name) != "banned"]
        assert not_banned == []

    def test_every_banned_name_is_listed_or_known_to_be_shared(self, table: ApiClassTable) -> None:
        banned = {name for name, api_class in table.names.items() if api_class == "banned"}
        assert banned - set(BANNED_CALLS) == SHARED_BANNED

    def test_shared_names_do_not_mark_a_script(self) -> None:
        marked = [name for name in SHARED_BANNED if is_resolve_script(f"x.{name}()")]
        assert marked == []
