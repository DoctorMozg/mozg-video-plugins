"""The canon a check of an episode reads: the bible its brief names, and whether it changed."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.package import StoryTime
from dramakit.package_loader import read_document, read_package
from dramakit.series_loader import SeriesBibleError
from dramakit.series_subject import CanonFacts, read_canon
from dramakit.series_terms import CastStatus
from dramakit.subject import Unavailable
from fixtures_package import CheckPackage, MakeSubject, WritePackage
from series_docs import BIBLE_FILE, MakeBible, WriteSeries
from series_docs import make_bible as make_bible  # the fixture
from series_docs import write_series as write_series  # the fixture

# The fiction example's third episode: Bo left the ferry on day 2, so on day 3 he is gone.
SERIES_FOLDER = "the-series"
BIBLE = f"{SERIES_FOLDER}/{BIBLE_FILE.as_posix()}"
DAY_3 = {"start": {"day": 3}, "end": {"day": 3, "order": 2}}

LinkTo = Callable[..., dict[str, object]]
ReadEpisode = Callable[[Mapping[str, object]], CanonFacts | None]


def series_link(sha256: str, **changes: object) -> Json:
    link: Json = {
        "series_id": "last-ferry",
        "episode": 3,
        "bible": BIBLE,
        "story_time": DAY_3,
        "bible_sha": sha256,
    }
    return link | changes


@pytest.fixture
def link_to(make_bible: MakeBible, write_series: WriteSeries) -> LinkTo:
    """Writes the fiction bible, with `edits`, into the series folder and gives the brief edit
    that makes the example package its third episode, pinned to the bytes written."""

    def link(edits: Mapping[str, object] | None = None, **changes: object) -> dict[str, object]:
        path = write_series(make_bible(edits), folder=SERIES_FOLDER)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        return {"brief.series": series_link(sha, **changes)}

    return link


@pytest.fixture
def read_episode(write_package: WritePackage) -> ReadEpisode:
    """Writes the example package with `edits` and reads the canon its brief names."""

    def read(edits: Mapping[str, object]) -> CanonFacts | None:
        path = write_package(edits)
        package = read_package(read_document(path), str(path))
        return read_canon(path, package.brief)

    return read


def bible_path(tmp_path: Path) -> Path:
    return tmp_path / BIBLE


class TestTheSubject:
    def test_a_package_that_names_no_series_has_no_canon(self, make_subject: MakeSubject) -> None:
        subject = make_subject()

        with pytest.raises(Unavailable, match="the brief names no series"):
            _ = subject.series

    def test_an_episode_whose_bible_was_not_read_names_the_bible(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"brief.series": series_link("a" * 64)})

        with pytest.raises(Unavailable, match=f"the series bible {BIBLE} is not read in this run"):
            _ = subject.series


class TestReadingTheBible:
    def test_a_brief_that_names_no_series_reads_nothing(self, read_episode: ReadEpisode) -> None:
        assert read_episode({}) is None

    def test_the_bible_is_read_from_beside_the_package_and_indexed(
        self, link_to: LinkTo, read_episode: ReadEpisode, tmp_path: Path
    ) -> None:
        canon = read_episode(link_to())

        assert canon is not None
        assert canon.path == bible_path(tmp_path)
        assert (canon.episode, canon.start, canon.end) == (
            3,
            StoryTime(day=3),
            StoryTime(day=3, order=2),
        )
        assert canon.index.status_of("bo", canon.start) is CastStatus.EXITED
        assert (canon.changed, canon.drift()) == (False, None)

    def test_a_missing_bible_is_refused_with_its_path(
        self, read_episode: ReadEpisode, tmp_path: Path
    ) -> None:
        with pytest.raises(SeriesBibleError) as refused:
            read_episode({"brief.series": series_link("a" * 64)})

        assert f"({BIBLE}) cannot be read" in str(refused.value)
        assert str(bible_path(tmp_path)) in str(refused.value)

    def test_a_bible_that_breaks_its_contract_is_refused_with_its_path(
        self, link_to: LinkTo, read_episode: ReadEpisode, tmp_path: Path
    ) -> None:
        edits = link_to({"kind": "opera"})

        with pytest.raises(
            SeriesBibleError, match=re.escape(f"the series bible {bible_path(tmp_path)}")
        ):
            read_episode(edits)

    def test_the_bible_of_another_series_is_refused(
        self, link_to: LinkTo, read_episode: ReadEpisode
    ) -> None:
        edits = link_to(series_id="harbour-tales")

        with pytest.raises(
            SeriesBibleError,
            match=r"of 'last-ferry', but brief\.series names the series 'harbour-tales'",
        ):
            read_episode(edits)

    def test_a_bible_changed_since_the_episode_opened_is_read_and_the_difference_told(
        self, link_to: LinkTo, read_episode: ReadEpisode, tmp_path: Path
    ) -> None:
        edits = link_to(bible_sha="b" * 64)
        now = hashlib.sha256(bible_path(tmp_path).read_bytes()).hexdigest()

        canon = read_episode(edits)

        assert canon is not None
        assert canon.changed
        assert canon.drift() == (
            f"the series bible {BIBLE} changed since episode 3 opened: its sha256 is {now}, "
            f"brief.series.bible_sha is {'b' * 64}; canon is read as the bible stands now"
        )
        assert canon.index.status_of("bo", canon.start) is CastStatus.EXITED


class TestTheCheckCommand:
    def test_a_check_of_an_episode_tells_that_its_bible_changed(
        self, link_to: LinkTo, check_package: CheckPackage
    ) -> None:
        pinned = link_to()
        moved = {"brief.series": series_link("b" * 64)}
        status, report, _ = check_package(moved)

        assert report["notes"][0].startswith(f"the series bible {BIBLE} changed since episode 3")
        # The harbour example breaks the canon of the fiction bible; the note adds nothing to that.
        assert status == check_package(pinned)[0]

    def test_a_check_of_an_episode_whose_bible_is_where_it_was_opened_adds_no_note(
        self, link_to: LinkTo, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(link_to())

        assert report["notes"] == check_package({})[1]["notes"]

    def test_a_check_of_an_episode_without_its_bible_names_the_missing_file(
        self, check_package: CheckPackage
    ) -> None:
        status, report, err = check_package({"brief.series": series_link("a" * 64)})

        assert (status, report) == (2, {})
        assert f"({BIBLE}) cannot be read" in err
