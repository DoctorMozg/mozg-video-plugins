"""CAN-008, CAN-009 and CAN-010: real people, borrowed characters and the day count of a footage
series, held to the canon of the episode's series."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from canon_docs import MakeEpisode, harbour_bible
from canon_docs import make_episode as make_episode  # the fixture
from document_edits import Json, edited
from dramakit.canon_people import footage_counter, person_consent, shared_identity
from dramakit.findings import Issue
from dramakit.series_write import bible_text
from dramakit.subject import Subject, Unavailable

# The harbour's fisherman is cast[3] of the bible; the package casts him, and its asset 1 and
# shots s02 and s03 show him.
NO_CONSENT: dict[str, object] = {"cast[3].person": {"sources": []}}
CONSENT = {
    "words": "Yes, make plates and takes of me for this series.",
    "recorded_at": "2026-11-05T10:00:00Z",
    "scope": "plates and takes of this series",
}
FOOTAGE = {"kind": "footage"}

Lend = Callable[..., Subject]


def paths(issues: list[Issue]) -> list[str]:
    return [issue.path for issue in issues]


class TestPersonConsent:
    def test_a_person_without_consent_is_found_where_first_pictured(
        self, make_episode: MakeEpisode
    ) -> None:
        issues = person_consent(make_episode(bible=NO_CONSENT))

        assert paths(issues) == ["assets[1]"]
        assert issues[0].message == (
            "'The fisherman' is a real person with no consent recorded in the bible of "
            "last-ferry, and episode 3 makes pictures of them: 1 asset and 2 generated shots."
        )

    def test_a_person_with_consent_may_be_pictured(self, make_episode: MakeEpisode) -> None:
        bible = {"cast[3].person": {"consent": CONSENT}}

        assert person_consent(make_episode(bible=bible)) == []

    @pytest.mark.parametrize("origin", ["generated", "still"])
    def test_a_shot_alone_is_a_picture(self, make_episode: MakeEpisode, origin: str) -> None:
        edits = {"assets[1].subject_id": None, "shots[1].origin": origin}

        issues = person_consent(make_episode(edits, bible=NO_CONSENT))

        assert paths(issues) == ["shots[1]"]
        assert issues[0].message.endswith("of them: 2 generated shots.")

    def test_a_shot_that_is_not_drawn_makes_no_picture(self, make_episode: MakeEpisode) -> None:
        edits = {"assets[1].subject_id": None, "shots[1].origin": "title"}

        issues = person_consent(make_episode(edits, bible=NO_CONSENT))

        assert paths(issues) == ["shots[2]"]
        assert issues[0].message.endswith("of them: 1 generated shot.")

    def test_a_library_plate_of_the_person_is_a_picture(self, make_episode: MakeEpisode) -> None:
        plate = {"id": "noor-ref", "kind": "character reference", "source": "library"}
        edits = {"assets": lambda assets: [*assets, plate | {"plate_id": "noor-base-front"}]}

        issues = person_consent(make_episode(edits, bible={"cast[0].person": {"sources": []}}))

        assert paths(issues) == ["assets[2]"]

    def test_a_person_the_episode_does_not_picture_passes(self, make_episode: MakeEpisode) -> None:
        assert person_consent(make_episode(bible={"cast[0].person": {"sources": []}})) == []

    def test_a_series_of_no_real_person_is_not_checked(self, make_episode: MakeEpisode) -> None:
        with pytest.raises(Unavailable, match="no character of the bible is a real person"):
            person_consent(make_episode())


@pytest.fixture
def lend(make_episode: MakeEpisode, tmp_path: Path) -> Lend:
    """The episode, its fisherman borrowed from the series `harbour-tales`, whose bible `owner`
    (the harbour bible renamed, then `edits`) is written beside the episode's bible; `pin` is the
    sha256 the borrowing bible pins, the owner's own when None."""

    def make(
        owner: Mapping[str, object] | None = None,
        *,
        pin: str | None = None,
        borrower: Mapping[str, object] | None = None,
        write: bool = True,
    ) -> Subject:
        lender = edited(harbour_bible({"series_id": "harbour-tales"}), owner or {})
        text = bible_text(lender)
        if write:
            (tmp_path / "harbour-tales.json").write_text(text, encoding="utf-8")
        shared: Json = {
            "series_id": "harbour-tales",
            "bible": "harbour-tales.json",
            "id": "fisherman",
            "bible_sha": pin or hashlib.sha256(text.encode()).hexdigest(),
        }
        subject = make_episode(bible={"cast[3].shared": shared, **(borrower or {})})
        assert subject.canon is not None
        return replace(subject, canon=replace(subject.canon, path=tmp_path / "bible.json"))

    return make


class TestSharedIdentity:
    def test_a_borrowed_character_as_the_owner_holds_them_passes(self, lend: Lend) -> None:
        assert shared_identity(lend()) == []

    def test_an_identity_that_differs_is_found_with_the_fields(self, lend: Lend) -> None:
        owner = {"cast[3].name": "Old Tom", "cast[3].identity_anchors.hair": "bald"}

        issues = shared_identity(lend(owner))

        assert paths(issues) == ["characters[0]"]
        assert issues[0].message == (
            "The episode casts a borrowed character, and fisherman differs from fisherman of "
            "harbour-tales in name and identity_anchors.hair."
        )

    def test_a_field_the_owner_leaves_unset_is_the_borrowers(self, lend: Lend) -> None:
        owner = {"cast[3]": lambda held: {key: held[key] for key in held if key != "height_cm"}}

        assert shared_identity(lend(owner, borrower={"cast[3].height_cm": 181})) == []

    def test_an_owner_changed_since_the_pin_is_found(self, lend: Lend) -> None:
        issues = shared_identity(lend(pin="b" * 64))

        assert paths(issues) == ["characters[0]"]
        assert (
            "the bible of harbour-tales changed since fisherman was borrowed" in issues[0].message
        )
        assert issues[0].quote.endswith(f"the shared entry pins {'b' * 64}")

    def test_an_owner_that_cannot_be_read_is_found(self, lend: Lend) -> None:
        issues = shared_identity(lend(write=False))

        assert paths(issues) == ["characters[0]"]
        assert "the bible that lends fisherman cannot be read" in issues[0].message

    def test_an_owner_of_another_series_is_found(self, lend: Lend) -> None:
        issues = shared_identity(lend({"series_id": "other-tales"}))

        assert "is the bible of other-tales, not of harbour-tales" in issues[0].message

    def test_an_owner_without_the_character_is_found(self, lend: Lend) -> None:
        issues = shared_identity(lend({"cast[3].id": "skipper", "facts[4].subject_id": "skipper"}))

        assert "the bible of harbour-tales has no character fisherman" in issues[0].message

    def test_an_episode_that_borrows_no_one_is_not_checked(self, make_episode: MakeEpisode) -> None:
        with pytest.raises(Unavailable, match="casts no character borrowed"):
            shared_identity(make_episode())


class TestFootageCounter:
    @pytest.mark.parametrize(
        ("start", "end", "found"),
        [
            ((3, 0), (3, 0), []),
            ((2, 3), (2, 3), []),
            ((2, 2), (2, 2), ["brief.series.story_time.start"]),
            ((2, 2), (3, 0), ["brief.series.story_time.start"]),
        ],
        ids=["a later day", "where the last ended", "before it ended", "ending after it"],
    )
    def test_an_episode_starts_no_earlier_than_the_last_one_ended(
        self,
        make_episode: MakeEpisode,
        start: tuple[int, int],
        end: tuple[int, int],
        found: list[str],
    ) -> None:
        subject = make_episode(bible=FOOTAGE, start=start, end=end)

        assert paths(footage_counter(subject)) == found

    def test_the_finding_names_the_episode_it_goes_back_behind(
        self, make_episode: MakeEpisode
    ) -> None:
        issues = footage_counter(make_episode(bible=FOOTAGE, start=(1, 5)))

        assert issues[0].message == (
            "Episode 3 of the footage series last-ferry starts at day 1, order 5, before "
            "episode 2 ends at day 2, order 3; the day count of filmed days only goes forward."
        )

    def test_only_episodes_released_before_count(self, make_episode: MakeEpisode) -> None:
        later = {**FOOTAGE, "episodes[2].story_time": {"start": {"day": 9}, "end": {"day": 9}}}

        assert footage_counter(make_episode(bible=later, start=(3, 0))) == []

    def test_a_series_that_is_not_footage_is_not_checked(self, make_episode: MakeEpisode) -> None:
        with pytest.raises(Unavailable, match="is not a footage series"):
            footage_counter(make_episode())

    def test_a_first_episode_is_not_checked(self, make_episode: MakeEpisode) -> None:
        # Only planned episodes have no story time; here the first two are planned too.
        unset = {
            **FOOTAGE,
            "episodes": lambda episodes: [
                {"number": each["number"], "status": "planned"} for each in episodes
            ],
        }

        with pytest.raises(Unavailable, match="no episode before episode 3 has a story time"):
            footage_counter(make_episode(bible=unset))
