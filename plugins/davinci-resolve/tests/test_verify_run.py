"""verify_file, the run behind dvr-verify, called without a command line around it."""

from __future__ import annotations

import logging
import re
from datetime import date
from pathlib import Path

import platform_docs as pdocs
import pytest
import verify_docs as vd
from dvrkit.platform_specs import PlatformSpecs
from dvrkit.probe import Rate
from dvrkit.spec_reading import PlatformSpecsError
from dvrkit.verify_claims import Claims
from dvrkit.verify_model import ClaimStatus, Level, Measures
from dvrkit.verify_readers import FileMeasures
from dvrkit.verify_run import PRESET_STALE, Services, verify_file

LOGGER = "dvrkit.verify_run"
FILE = Path("final.mp4")
PLATFORM = vd.PLATFORM
DAY = date(2026, 10, 21)
# The rows were fetched on 2026-10-19 and the preset goes stale after 90 days.
STALE_DAY = date(2027, 2, 1)
SPECS = pdocs.specs_with(vd.FPS_ROW)
NO_CLAIMS = Claims()
SLOW = vd.facts_with({"r_frame_rate": Rate(24, 1), "avg_frame_rate": Rate(24, 1)})


class Calls:
    """Services that note what is asked of them; the file is the healthy one unless told."""

    def __init__(self, today: date = DAY, measures: Measures | None = None) -> None:
        self.events: list[str] = []
        self._today = today
        self._measures = measures

    def measures_for(self, path: Path) -> Measures:
        self.events.append(f"measures {path}")
        return self._measures or vd.measures()

    def load_specs(self) -> PlatformSpecs:
        self.events.append("specs")
        return SPECS

    def today(self) -> date:
        self.events.append("today")
        return self._today

    def services(self) -> Services:
        return Services(self.measures_for, self.load_specs, self.today)


@pytest.fixture
def calls() -> Calls:
    return Calls()


class TestInputs:
    @pytest.mark.parametrize("file", [None, "final.mp4", b"final.mp4", 5])
    def test_a_file_that_is_no_path_is_a_caller_error(self, calls: Calls, file: object) -> None:
        with pytest.raises(ValueError, match=r"^file must be a Path, got "):
            verify_file(file, PLATFORM, NO_CLAIMS, calls.services())  # type: ignore[arg-type]

        assert calls.events == []

    @pytest.mark.parametrize("platform", [None, 5, b"tiktok", Path("tiktok")])
    def test_a_platform_that_is_no_text_is_a_caller_error(
        self, calls: Calls, platform: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^platform must be a str, got "):
            verify_file(FILE, platform, NO_CLAIMS, calls.services())  # type: ignore[arg-type]

        assert calls.events == []

    @pytest.mark.parametrize("claims", [None, {"fps": 30}, ["fps=30"], "fps=30", ()])
    def test_claims_that_are_not_claims_are_a_caller_error(
        self, calls: Calls, claims: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^claims must be Claims, got "):
            verify_file(FILE, PLATFORM, claims, calls.services())  # type: ignore[arg-type]

        assert calls.events == []

    @pytest.mark.parametrize("services", [None, object(), Calls(), Calls])
    def test_services_that_are_not_services_are_a_caller_error(self, services: object) -> None:
        with pytest.raises(ValueError, match=r"^services must be Services, got "):
            verify_file(FILE, PLATFORM, NO_CLAIMS, services)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("argument", "value", "message"),
        [
            ("file", "final.mp4", "file must be a Path, got 'final.mp4'"),
            ("platform", b"tiktok", "platform must be a str, got a bytes"),
            ("claims", ["fps=30"], "claims must be Claims, got a list"),
            ("services", {}, "services must be Services, got a dict"),
        ],
    )
    def test_the_message_shows_what_was_given(
        self, calls: Calls, argument: str, value: object, message: str
    ) -> None:
        arguments = {
            "file": FILE,
            "platform": PLATFORM,
            "claims": NO_CLAIMS,
            "services": calls.services(),
            argument: value,
        }

        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            verify_file(**arguments)  # type: ignore[arg-type]

    @pytest.mark.parametrize("platform", ["", " ", "tiktoc"])
    def test_a_name_that_is_no_platform_refuses_the_run_before_the_file_is_read(
        self, calls: Calls, platform: str
    ) -> None:
        shown = re.escape(f"unknown platform {platform!r}; known: ")

        with pytest.raises(PlatformSpecsError, match=f"^{shown}{pdocs.KNOWN}, delivery, master$"):
            verify_file(FILE, platform, NO_CLAIMS, calls.services())

        assert calls.events == ["specs"]


class TestServices:
    def test_a_real_run_keeps_the_real_reader_the_committed_specs_and_todays_date(self) -> None:
        services = Services()

        assert services.measures_for is FileMeasures
        assert services.load_specs == PlatformSpecs.load
        assert services.today == date.today


class TestVerdict:
    def test_it_names_the_file_the_platform_and_the_day_the_preset_was_verified(
        self, calls: Calls
    ) -> None:
        verdict = verify_file(FILE, PLATFORM, NO_CLAIMS, calls.services())

        assert (verdict.file, verdict.platform, verdict.verified_on) == (
            FILE,
            PLATFORM,
            date.fromisoformat(pdocs.VERIFIED_ON),
        )

    def test_the_specs_the_file_and_the_day_are_each_asked_for_once(self, calls: Calls) -> None:
        verify_file(FILE, PLATFORM, NO_CLAIMS, calls.services())

        assert sorted(calls.events) == ["measures final.mp4", "specs", "today"]

    def test_a_file_that_keeps_the_preset_fails_no_check(self, calls: Calls) -> None:
        verdict = verify_file(FILE, PLATFORM, NO_CLAIMS, calls.services())

        assert not verdict.failed
        assert Level.FAIL not in {check.level for check in verdict.checks}

    def test_a_file_that_breaks_the_preset_fails_a_check(self) -> None:
        slow = Calls(measures=vd.measures(facts=SLOW))

        verdict = verify_file(FILE, PLATFORM, NO_CLAIMS, slow.services())

        assert verdict.failed
        assert Level.FAIL in {check.level for check in verdict.checks}

    def test_the_claims_are_checked_against_the_file_that_was_measured(self) -> None:
        claims = Claims.read(["fps=24"], None)
        slow = Calls(measures=vd.measures(facts=SLOW))
        healthy = Calls()

        on_slow = verify_file(FILE, PLATFORM, claims, slow.services())
        on_healthy = verify_file(FILE, PLATFORM, claims, healthy.services())

        assert [item.status for item in on_slow.claims] == [ClaimStatus.VERIFIED]
        assert [item.status for item in on_healthy.claims] == [ClaimStatus.CONTRADICTED]

    def test_without_claims_none_are_reported(self, calls: Calls) -> None:
        assert verify_file(FILE, PLATFORM, NO_CLAIMS, calls.services()).claims == ()

    def test_a_fresh_preset_adds_no_warning(self, calls: Calls) -> None:
        assert verify_file(FILE, PLATFORM, NO_CLAIMS, calls.services()).warnings == ()

    def test_the_day_the_services_give_decides_whether_the_preset_is_stale(self) -> None:
        late = Calls(today=STALE_DAY)

        verdict = verify_file(FILE, PLATFORM, NO_CLAIMS, late.services())

        assert [(item.level, item.code) for item in verdict.warnings] == [
            (Level.WARN, PRESET_STALE)
        ]
        assert PRESET_STALE == "preset_stale"


class TestLogging:
    def test_the_run_is_logged_with_the_file_the_platform_and_the_claims(
        self, calls: Calls, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger=LOGGER)

        verify_file(
            FILE, PLATFORM, Claims.read(["fps=30", "closed_gop=true"], None), calls.services()
        )

        assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
            (logging.INFO, "verifying final.mp4 against instagram_reels: 2 claim(s)")
        ]
