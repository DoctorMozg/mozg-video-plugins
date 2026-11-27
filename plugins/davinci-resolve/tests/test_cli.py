"""The pieces every dvr-* command line shares: exit statuses, log set-up and refusals."""

from __future__ import annotations

import io
import logging
import sys
from typing import Any

import pytest
from dvrkit.cli import EXIT_FAILED, EXIT_USAGE, configure_logging, refuse


class TestExitStatuses:
    def test_a_failed_run_and_an_unusable_command_are_told_apart(self) -> None:
        assert (EXIT_FAILED, EXIT_USAGE) == (1, 2)


class TestConfigureLogging:
    @pytest.fixture
    def calls(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        recorded: list[dict[str, Any]] = []
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: recorded.append(kwargs))
        return recorded

    def test_only_errors_reach_stderr_unless_asked_otherwise(
        self, calls: list[dict[str, Any]]
    ) -> None:
        configure_logging(verbose=False)

        assert calls == [
            {
                "level": logging.ERROR,
                "format": "%(levelname)s %(name)s: %(message)s",
                "stream": sys.stderr,
            }
        ]

    def test_verbose_shows_every_step(self, calls: list[dict[str, Any]]) -> None:
        configure_logging(verbose=True)

        assert [call["level"] for call in calls] == [logging.DEBUG]


class TestRefuse:
    def test_the_reason_goes_to_the_error_stream_under_the_program_name(self) -> None:
        err = io.StringIO()

        status = refuse("dvr-x", err, ValueError("seconds must be positive"))

        assert status == EXIT_USAGE
        assert err.getvalue() == "dvr-x: seconds must be positive\n"

    def test_an_error_without_a_message_still_names_the_program(self) -> None:
        err = io.StringIO()

        refuse("dvr-x", err, RuntimeError())

        assert err.getvalue() == "dvr-x: \n"
