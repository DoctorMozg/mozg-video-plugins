"""The studio fixture: a fake Resolve with a project at a frame rate and a bound session."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from conftest import Studio
from dvrkit.errors import ResolveError
from resolve_fakes import FakeProject, as_api


class TestStudio:
    def test_the_default_studio_runs_at_30_fps(self, studio: Studio) -> None:
        timeline = studio.project.pool.CreateEmptyTimeline("t")

        assert timeline.GetStartFrame() == 108000

    @pytest.mark.parametrize(("rate", "start"), [(24.0, 86400), (25.0, 90000), (23.976, 86400)])
    def test_the_frame_rate_decides_where_a_timeline_starts(
        self, make_studio: Callable[..., Studio], rate: float, start: int
    ) -> None:
        timeline = make_studio(rate).project.pool.CreateEmptyTimeline("t")

        assert timeline.GetStartFrame() == start

    def test_further_settings_replace_the_defaults_one_by_one(
        self, make_studio: Callable[..., Studio]
    ) -> None:
        settings = make_studio(timelineResolutionWidth="720").project.GetSettings()

        assert settings["timelineResolutionWidth"] == "720"
        assert settings["timelineResolutionHeight"] == "1920"
        assert settings["colorScienceMode"] == "davinciYRGBColorManagedv2"

    def test_the_session_is_bound_to_the_open_project(self, studio: Studio) -> None:
        assert studio.session.project is as_api(studio.project)
        assert studio.session.project_name == "studio"

    def test_the_session_sees_a_timeline_made_through_the_pool(self, studio: Studio) -> None:
        made = studio.project.pool.CreateEmptyTimeline("cut")

        assert studio.session.require_timeline("cut") is as_api(made)

    def test_the_session_sees_no_dialog(self, studio: Studio) -> None:
        assert studio.session.dialogs.is_open() is False

    def test_the_session_refuses_another_project_than_the_studio(self, studio: Studio) -> None:
        studio.resolve.manager.projects["other"] = FakeProject("other")
        studio.resolve.manager.LoadProject("other")

        with pytest.raises(ResolveError, match="not 'studio'"):
            _ = studio.session.project

    def test_two_studios_do_not_share_state(self, make_studio: Callable[..., Studio]) -> None:
        first, second = make_studio(), make_studio()
        first.project.pool.CreateEmptyTimeline("only here")

        assert second.session.find_timeline("only here") is None
