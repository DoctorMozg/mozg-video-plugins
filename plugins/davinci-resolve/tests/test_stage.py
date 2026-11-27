"""Stage plumbing: the settings check, the run bin, parking a failed timeline."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any, cast

import pytest
from conftest import Studio
from dvrkit.errors import ResolveError
from dvrkit.names import RunNames
from dvrkit.stage import RunStage, same_setting
from resolve_fakes import FakeFolder, FakePool, FakeProject, FakeTimeline, as_api

EXPECTED = (
    ("timelineResolutionWidth", "1080"),
    ("timelineResolutionHeight", "1920"),
    ("timelineFrameRate", "30"),
    ("colorScienceMode", "davinciYRGBColorManagedv2"),
)


def bin_names(project: FakeProject) -> list[str]:
    return [folder.name for folder in project.pool.root.children]


def enter(stage: RunStage, create: bool) -> None:
    """Opens and leaves the run bin at once, for tests where the opening is what fails."""
    with stage.run_bin(create):
        pass


def switch_project(studio: Studio) -> None:
    """Makes another project the open one, as a click in Resolve would."""
    studio.resolve.manager.projects["other"] = FakeProject("other")
    studio.resolve.manager.LoadProject("other")


def fail_after_a_switch(stage: RunStage, studio: Studio) -> None:
    """A block that fails after another project was opened in Resolve."""
    with stage.run_bin(create=True):
        switch_project(studio)
        raise RuntimeError("the real reason")


@pytest.fixture
def names() -> RunNames:
    return RunNames("t1")


@pytest.fixture
def stage(studio: Studio, names: RunNames) -> RunStage:
    return RunStage(studio.session, names, EXPECTED)


@pytest.fixture
def footage(studio: Studio) -> FakeFolder:
    """A bin that was there before any run."""
    return studio.project.pool.AddSubFolder(studio.project.pool.root, "Footage")


class TestSameSetting:
    @pytest.mark.parametrize(
        ("actual", "expected", "same"),
        [
            (30.0, "30", True),
            ("1080", "1080", True),
            (24.0, "30", False),
            ("Rec.709 Gamma 2.2", "Rec.2100 HLG", False),
            ("Rec.709 Gamma 2.2", "Rec.709 Gamma 2.2", True),
            ("", "30", False),
            ("30.0", "30", True),
            (30, "30.0", True),
            ("abc", "abc", True),
            ("abc", "30", False),
            ("30", "abc", False),
            (None, "None", False),
            (None, "", False),
            ("", "", True),
            ("nan", "nan", True),
            ("nan", "1", False),
            ("inf", "inf", True),
            ("1e3", "1000", True),
            (29.97, "29.97", True),
            (29.97, "30", False),
        ],
    )
    def test_numbers_are_compared_as_numbers_and_the_rest_as_text(
        self, actual: object, expected: str, same: bool
    ) -> None:
        assert same_setting(actual, expected) is same

    @pytest.mark.parametrize("expected", [30, None, 30.0])
    def test_an_expected_value_that_is_not_text_is_refused(self, expected: object) -> None:
        with pytest.raises(ValueError, match="the expected setting is given as text"):
            same_setting(30.0, cast("str", expected))


class TestExpectedSettings:
    def test_a_stage_with_nothing_expected_passes_on_a_project_with_no_settings(
        self, studio: Studio, names: RunNames
    ) -> None:
        studio.project.settings.clear()

        RunStage(studio.session, names, ()).check_project_settings()

    def test_run_names_are_required(self, studio: Studio) -> None:
        with pytest.raises(ValueError, match="names must be a RunNames"):
            RunStage(studio.session, cast("RunNames", "t1"), EXPECTED)

    @pytest.mark.parametrize(
        "pairs",
        [(("a",),), (("a", "b", "c"),), (("a", 1),), ((1, "a"),), ("ab",), (["a", "b"],), (None,)],
    )
    def test_a_setting_that_is_not_a_key_and_text_pair_is_refused(
        self, studio: Studio, names: RunNames, pairs: object
    ) -> None:
        with pytest.raises(ValueError, match=r"an expected setting is a \(key, text\) pair"):
            RunStage(studio.session, names, cast("Any", pairs))

    @pytest.mark.parametrize("key", ["", " ", "\t"])
    def test_a_blank_key_is_refused(self, studio: Studio, names: RunNames, key: str) -> None:
        with pytest.raises(ValueError, match="setting keys must be non-empty and listed once"):
            RunStage(studio.session, names, ((key, "x"),))

    def test_a_key_listed_twice_is_refused(self, studio: Studio, names: RunNames) -> None:
        with pytest.raises(ValueError, match="listed once, got 'a'"):
            RunStage(studio.session, names, (("a", "1"), ("b", "2"), ("a", "3")))

    def test_a_list_of_pairs_is_as_good_as_a_tuple(self, studio: Studio, names: RunNames) -> None:
        RunStage(studio.session, names, list(EXPECTED)).check_project_settings()


class TestProjectSettings:
    def test_a_project_set_up_as_expected_passes(self, stage: RunStage) -> None:
        stage.check_project_settings()

    def test_every_wrong_setting_is_listed_with_the_project(
        self, stage: RunStage, studio: Studio
    ) -> None:
        studio.project.settings["timelineFrameRate"] = 24.0
        studio.project.settings["colorScienceMode"] = "None"

        with pytest.raises(ResolveError) as raised:
            stage.check_project_settings()

        assert str(raised.value) == (
            "project 'studio' is not set up as expected: "
            "timelineFrameRate is 24.0, expected '30'; "
            "colorScienceMode is 'None', expected 'davinciYRGBColorManagedv2'"
        )

    def test_the_wrong_settings_come_in_the_order_they_were_expected(
        self, stage: RunStage, studio: Studio
    ) -> None:
        studio.project.settings["timelineFrameRate"] = 24.0
        studio.project.settings["timelineResolutionWidth"] = "720"

        with pytest.raises(ResolveError) as raised:
            stage.check_project_settings()

        message = str(raised.value)
        assert message.index("timelineResolutionWidth") < message.index("timelineFrameRate")

    def test_a_setting_the_project_does_not_have_is_reported_as_missing(
        self, stage: RunStage, studio: Studio
    ) -> None:
        del studio.project.settings["colorScienceMode"]

        with pytest.raises(ResolveError, match="colorScienceMode is missing, expected 'davinci"):
            stage.check_project_settings()

    def test_a_missing_setting_never_matches_the_text_none(
        self, studio: Studio, names: RunNames
    ) -> None:
        expecting_none = RunStage(studio.session, names, (("noSuchSetting", "None"),))

        with pytest.raises(ResolveError, match="noSuchSetting is missing, expected 'None'"):
            expecting_none.check_project_settings()

    def test_a_setting_that_exists_with_no_value_is_wrong(
        self, studio: Studio, names: RunNames
    ) -> None:
        studio.project.settings["outputDRT"] = None
        expecting_drt = RunStage(studio.session, names, (("outputDRT", "DaVinci"),))

        with pytest.raises(ResolveError, match="outputDRT is None, expected 'DaVinci'"):
            expecting_drt.check_project_settings()

    @pytest.mark.parametrize(
        ("rate", "text"), [(23.976, "23.976"), (24.0, "24"), (25.0, "25"), (30.0, "30")]
    )
    def test_the_frame_rate_the_caller_expects_is_the_one_checked(
        self, make_studio: Callable[..., Studio], names: RunNames, rate: float, text: str
    ) -> None:
        studio = make_studio(rate)

        RunStage(studio.session, names, (("timelineFrameRate", text),)).check_project_settings()
        with pytest.raises(ResolveError, match="timelineFrameRate is"):
            RunStage(studio.session, names, (("timelineFrameRate", "60"),)).check_project_settings()

    def test_settings_that_resolve_refuses_to_give_are_an_error(
        self, stage: RunStage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(FakeProject, "GetSettings", lambda self: None)

        with pytest.raises(ResolveError, match="refused to read the project settings"):
            stage.check_project_settings()

    def test_settings_of_another_open_project_are_never_checked(
        self, stage: RunStage, studio: Studio
    ) -> None:
        switch_project(studio)

        with pytest.raises(ResolveError, match="not 'studio'"):
            stage.check_project_settings()

    def test_a_passing_check_is_logged_with_the_count(
        self, stage: RunStage, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level("INFO", logger="dvrkit.stage"):
            stage.check_project_settings()

        assert "project 'studio' has all 4 expected settings" in caplog.text


class TestRunBin:
    def test_a_new_run_gets_its_bin_and_works_inside_it(
        self, stage: RunStage, studio: Studio, footage: FakeFolder
    ) -> None:
        with stage.run_bin(create=True) as folder:
            assert folder.GetName() == "dvr t1"
            assert studio.project.pool.current.name == "dvr t1"

        assert bin_names(studio.project) == ["Footage", "dvr t1"]

    def test_the_bin_carries_the_prefix_of_the_run_names(
        self, studio: Studio, footage: FakeFolder
    ) -> None:
        stage = RunStage(studio.session, RunNames("t1", prefix="cut"), EXPECTED)

        with stage.run_bin(create=True) as folder:
            assert folder.GetName() == "cut t1"

    def test_the_bin_that_was_open_before_comes_back(
        self, stage: RunStage, studio: Studio, footage: FakeFolder
    ) -> None:
        studio.project.pool.SetCurrentFolder(footage)

        with stage.run_bin(create=True):
            pass

        assert studio.project.pool.current is footage

    def test_the_bin_that_was_open_comes_back_even_when_the_block_fails(
        self, stage: RunStage, studio: Studio, footage: FakeFolder
    ) -> None:
        studio.project.pool.SetCurrentFolder(footage)

        with pytest.raises(RuntimeError, match="boom"), stage.run_bin(create=True):
            raise RuntimeError("boom")

        assert studio.project.pool.current is footage

    def test_a_second_run_under_one_name_is_refused(
        self, stage: RunStage, studio: Studio, footage: FakeFolder
    ) -> None:
        enter(stage, create=True)

        with pytest.raises(ResolveError, match="bin 'dvr t1' already exists: pick a new run name"):
            enter(stage, create=True)

        assert bin_names(studio.project) == ["Footage", "dvr t1"]

    def test_a_later_stage_reuses_the_bin_the_first_one_made(
        self, stage: RunStage, studio: Studio, footage: FakeFolder
    ) -> None:
        with stage.run_bin(create=True) as made:
            pass

        with stage.run_bin(create=False) as found:
            assert found is made
            assert studio.project.pool.current is as_api(made)

        assert bin_names(studio.project) == ["Footage", "dvr t1"]

    def test_a_later_stage_without_a_first_one_is_refused_and_creates_nothing(
        self, stage: RunStage, studio: Studio, footage: FakeFolder
    ) -> None:
        with pytest.raises(ResolveError, match="run the stage that creates it first"):
            enter(stage, create=False)

        assert bin_names(studio.project) == ["Footage"]

    def test_bins_with_similar_names_do_not_count(self, stage: RunStage, studio: Studio) -> None:
        for similar in ("dvr t1 extra", "DVR T1", "dvr t", "dvr  t1", " dvr t1"):
            studio.project.pool.AddSubFolder(studio.project.pool.root, similar)

        with stage.run_bin(create=True) as folder:
            assert folder.GetName() == "dvr t1"

    def test_a_bin_of_the_same_name_inside_another_bin_does_not_count(
        self, stage: RunStage, studio: Studio, footage: FakeFolder
    ) -> None:
        studio.project.pool.AddSubFolder(footage, "dvr t1")

        with stage.run_bin(create=True) as folder:
            assert as_api(folder) is not footage.children[0]

        assert bin_names(studio.project) == ["Footage", "dvr t1"]

    def test_two_runs_have_two_bins(self, studio: Studio, footage: FakeFolder) -> None:
        for run in ("t1", "t2"):
            enter(RunStage(studio.session, RunNames(run), EXPECTED), create=True)

        assert bin_names(studio.project) == ["Footage", "dvr t1", "dvr t2"]

    @pytest.mark.parametrize("create", [1, 0, None, "yes"])
    def test_create_must_be_true_or_false(self, stage: RunStage, create: object) -> None:
        with pytest.raises(ValueError, match="create must be True or False"):
            enter(stage, cast("bool", create))

    def test_a_bin_resolve_refuses_to_create_is_an_error_and_the_open_bin_stays(
        self,
        stage: RunStage,
        studio: Studio,
        footage: FakeFolder,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        studio.project.pool.SetCurrentFolder(footage)
        monkeypatch.setattr(FakePool, "AddSubFolder", lambda pool, parent, name: None)

        with pytest.raises(ResolveError, match="Resolve refused to create bin 'dvr t1'"):
            enter(stage, create=True)

        assert studio.project.pool.current is footage

    def test_a_bin_resolve_refuses_to_open_is_an_error_and_the_open_bin_stays(
        self,
        stage: RunStage,
        studio: Studio,
        footage: FakeFolder,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        studio.project.pool.SetCurrentFolder(footage)
        monkeypatch.setattr(FakePool, "SetCurrentFolder", lambda pool, folder: False)

        with pytest.raises(ResolveError, match="Resolve refused to open bin 'dvr t1'"):
            enter(stage, create=True)

        assert studio.project.pool.current is footage

    def test_a_bin_that_cannot_be_left_is_a_warning_not_a_second_error(
        self,
        stage: RunStage,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        opened: list[FakeFolder] = []

        def set_current(pool: FakePool, folder: FakeFolder) -> bool:
            opened.append(folder)
            if len(opened) > 1:
                return False
            pool.current = folder
            return True

        monkeypatch.setattr(FakePool, "SetCurrentFolder", set_current)

        with caplog.at_level("WARNING", logger="dvrkit.stage"):
            enter(stage, create=True)

        assert "could not go back to the bin that was open before the run" in caplog.text

    def test_the_error_of_the_block_is_not_hidden_by_a_bin_that_cannot_be_left(
        self, stage: RunStage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        opened: list[FakeFolder] = []

        def set_current(pool: FakePool, folder: FakeFolder) -> bool:
            opened.append(folder)
            return len(opened) == 1

        monkeypatch.setattr(FakePool, "SetCurrentFolder", set_current)

        with pytest.raises(RuntimeError, match="the real reason"), stage.run_bin(create=True):
            raise RuntimeError("the real reason")

    def test_a_project_switched_during_the_block_is_a_warning_and_nothing_is_touched(
        self, stage: RunStage, studio: Studio, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level("WARNING", logger="dvrkit.stage"), stage.run_bin(create=True):
            switch_project(studio)

        assert "the open project is 'other', not 'studio'" in caplog.text

    def test_the_error_of_the_block_is_not_hidden_by_a_project_switched_meanwhile(
        self, stage: RunStage, studio: Studio
    ) -> None:
        with pytest.raises(RuntimeError, match="the real reason"):
            fail_after_a_switch(stage, studio)

    def test_another_open_project_is_refused_before_a_bin_is_made(
        self, stage: RunStage, studio: Studio
    ) -> None:
        switch_project(studio)

        with pytest.raises(ResolveError, match="not 'studio'"):
            enter(stage, create=True)

    def test_a_created_bin_is_logged(
        self, stage: RunStage, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level("INFO", logger="dvrkit.stage"):
            enter(stage, create=True)

        assert "run bin 'dvr t1' created" in caplog.text

    def test_going_back_to_the_bin_that_was_open_raises_no_warning(
        self,
        stage: RunStage,
        studio: Studio,
        footage: FakeFolder,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        studio.project.pool.SetCurrentFolder(footage)

        with caplog.at_level("INFO", logger="dvrkit.stage"):
            enter(stage, create=True)

        assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


class TestPark:
    @pytest.fixture
    def failed(self, studio: Studio) -> FakeTimeline:
        return studio.project.pool.CreateEmptyTimeline("dvr t1 cut")

    def test_a_failed_timeline_is_renamed_so_its_name_is_free_again(
        self, stage: RunStage, studio: Studio, failed: FakeTimeline
    ) -> None:
        stage.park(as_api(failed))

        assert re.fullmatch(r"dvr t1 cut \(failed \d{6}\)", failed.GetName())
        studio.project.pool.CreateEmptyTimeline("dvr t1 cut")

    def test_the_stamp_can_be_given(self, stage: RunStage, failed: FakeTimeline) -> None:
        stage.park(as_api(failed), stamp="120000")

        assert failed.GetName() == "dvr t1 cut (failed 120000)"

    def test_a_timeline_parked_twice_keeps_both_marks(
        self, stage: RunStage, failed: FakeTimeline
    ) -> None:
        stage.park(as_api(failed), stamp="1")
        stage.park(as_api(failed), stamp="2")

        assert failed.GetName() == "dvr t1 cut (failed 1) (failed 2)"

    def test_the_parking_is_logged_with_the_new_name(
        self, stage: RunStage, failed: FakeTimeline, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level("WARNING", logger="dvrkit.stage"):
            stage.park(as_api(failed), stamp="120000")

        assert "renamed to 'dvr t1 cut (failed 120000)'" in caplog.text

    def test_a_refused_rename_is_logged_for_clean_up_by_hand(
        self,
        stage: RunStage,
        failed: FakeTimeline,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        monkeypatch.setattr(FakeTimeline, "SetName", lambda *_: False)

        with caplog.at_level("ERROR", logger="dvrkit.stage"):
            stage.park(as_api(failed), stamp="120000")

        assert "could not rename the failed timeline to 'dvr t1 cut (failed 120000)'" in caplog.text
        assert "remove it by hand" in caplog.text
        assert failed.GetName() == "dvr t1 cut"

    @pytest.mark.parametrize("stamp", ["", " ", "\n"])
    def test_a_blank_stamp_is_refused_and_the_name_is_kept(
        self, stage: RunStage, failed: FakeTimeline, stamp: str
    ) -> None:
        with pytest.raises(ValueError, match="the stamp must not be blank"):
            stage.park(as_api(failed), stamp=stamp)

        assert failed.GetName() == "dvr t1 cut"

    def test_no_timeline_is_refused(self, stage: RunStage) -> None:
        with pytest.raises(ValueError, match="park needs the timeline that failed, got None"):
            stage.park(cast("Any", None))
