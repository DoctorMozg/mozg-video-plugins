"""The project state: what a project holds, whether it is empty and whether it was saved."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dvrkit.errors import ResolveError
from dvrkit.project_state import ProjectState, read_state
from resolve_fakes import FakeClip, FakeResolve, as_api, make_resolve
from resolve_fakes.project import UNTITLED, FakeProject, untitled_resolve


def opened(resolve: FakeResolve) -> FakeProject:
    project = resolve.manager.current
    assert project is not None
    return project


def add_timeline(project: FakeProject) -> None:
    project.pool.CreateEmptyTimeline("Timeline 1")


def add_clip(project: FakeProject) -> None:
    project.pool.root.clips.append(FakeClip("a.mov", 24))


def add_bin(project: FakeProject) -> None:
    project.pool.AddSubFolder(project.pool.root, "takes")


class TestFreshResolve:
    def test_an_empty_untitled_project_never_saved_holds_nothing(self) -> None:
        state = read_state(as_api(untitled_resolve(("Film",))))

        assert state == ProjectState(UNTITLED, False, 0, 0, 0)
        assert (state.empty, state.never_saved, state.holds) == (True, True, [])

    def test_the_new_project_measured_as_unlisted_stays_unlisted_until_saved(self) -> None:
        resolve = untitled_resolve()
        manager = resolve.manager

        assert manager.CreateProject("Film") is opened(resolve)
        assert read_state(as_api(resolve)).listed is False
        assert manager.SaveProject() is True
        assert read_state(as_api(resolve)).listed is True

    def test_a_listed_name_cannot_be_created_again(self) -> None:
        resolve = untitled_resolve(("Film",))

        assert resolve.manager.CreateProject("Film") is None
        assert opened(resolve).name == UNTITLED


class TestHolds:
    @pytest.mark.parametrize(
        ("change", "says"),
        [
            (add_timeline, ["it holds 1 timeline(s)", "its media pool holds 1 item(s)"]),
            (add_clip, ["its media pool holds 1 item(s)"]),
            (add_bin, ["its media pool holds 1 bin(s)"]),
        ],
        ids=["timeline", "clip", "bin"],
    )
    def test_one_thing_in_the_project_makes_it_not_empty(
        self, change: Callable[[FakeProject], None], says: list[str]
    ) -> None:
        resolve = untitled_resolve()
        change(opened(resolve))

        state = read_state(as_api(resolve))

        assert (state.empty, state.holds) == (False, says)

    def test_a_named_saved_project_with_nothing_in_it_is_empty(self) -> None:
        state = read_state(as_api(make_resolve("Film")))

        assert (state.empty, state.never_saved, state.holds) == (True, False, [])

    def test_everything_held_is_named_in_order(self) -> None:
        assert ProjectState("Film", True, 2, 3, 4).holds == [
            "it holds 2 timeline(s)",
            "its media pool holds 3 item(s)",
            "its media pool holds 4 bin(s)",
        ]

    def test_a_saved_project_named_untitled_was_saved(self) -> None:
        resolve = untitled_resolve()
        resolve.manager.SaveProject()

        assert read_state(as_api(resolve)).never_saved is False

    @pytest.mark.parametrize("name", ["untitled project", "Untitled Project ", ""], ids=repr)
    def test_only_the_exact_untitled_name_counts_as_never_saved(self, name: str) -> None:
        assert not ProjectState(name, False, 0, 0, 0).never_saved


def dead(*args: object) -> None:
    raise TypeError("'NoneType' object is not callable")


class TestUnreadable:
    def test_no_open_project_is_a_refusal(self) -> None:
        resolve = untitled_resolve()
        resolve.manager.current = None

        with pytest.raises(ResolveError, match=r"^no project is open in Resolve$"):
            read_state(as_api(resolve))

    @pytest.mark.parametrize(
        "owner", ["manager", "project", "pool"], ids=["list", "timelines", "root"]
    )
    def test_a_dead_handle_is_a_refusal(self, owner: str, monkeypatch: pytest.MonkeyPatch) -> None:
        resolve = untitled_resolve()
        project = opened(resolve)
        target, method = {
            "manager": (resolve.manager, "GetProjectListInCurrentFolder"),
            "project": (project, "GetTimelineCount"),
            "pool": (project.pool, "GetRootFolder"),
        }[owner]
        monkeypatch.setattr(target, method, dead)

        with pytest.raises(ResolveError, match=r"Resolve stopped answering .* \(TypeError: "):
            read_state(as_api(resolve))

    @pytest.mark.parametrize(
        ("target", "method", "answer", "says"),
        [
            ("manager", "GetProjectListInCurrentFolder", None, "for the project list"),
            ("root", "GetClipList", None, "for the clips of the media pool"),
            ("root", "GetSubFolderList", (), "for the bins of the media pool"),
            ("project", "GetName", None, "for the name and timelines"),
            ("project", "GetTimelineCount", -1, "for the name and timelines"),
            ("project", "GetTimelineCount", True, "for the name and timelines"),
        ],
        ids=["list", "clips", "bins", "name", "negative", "bool"],
    )
    def test_an_answer_of_the_wrong_kind_is_a_refusal(
        self,
        target: str,
        method: str,
        answer: object,
        says: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        resolve = untitled_resolve()
        project = opened(resolve)
        owner = {"manager": resolve.manager, "project": project, "root": project.pool.root}
        monkeypatch.setattr(owner[target], method, lambda: answer)

        with pytest.raises(ResolveError, match=says):
            read_state(as_api(resolve))


class TestState:
    @pytest.mark.parametrize(
        ("fields", "says"),
        [
            ((None, False, 0, 0, 0), "the project name must be a text"),
            ((UNTITLED, 0, 0, 0, 0), "listed must be True or False"),
            ((UNTITLED, False, -1, 0, 0), "timelines must be a whole number"),
            ((UNTITLED, False, 0, True, 0), "clips must be a whole number"),
            ((UNTITLED, False, 0, 0, 1.0), "bins must be a whole number"),
        ],
        ids=["name", "listed", "timelines", "clips", "bins"],
    )
    def test_a_bad_value_is_refused(self, fields: tuple[object, ...], says: str) -> None:
        with pytest.raises(ValueError, match=says):
            ProjectState(*fields)  # type: ignore[arg-type]
