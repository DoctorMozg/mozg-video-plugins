"""The timeline of the review page when there is no plan: the shots of the manifest, laid out."""

from __future__ import annotations

from pathlib import Path

from dvrkit.review_page_build import Section
from manifest_docs import shot, write_media
from review_page_docs import (
    Film,
    document_of,
    make_film,
    needs_of,
    ready,
    ready_insert,
    section_of,
    track_names,
    track_of,
)


def spans(section: Section, track: str = "V1") -> list[tuple[str, float, float]]:
    return [(c["shot"], c["start_s"], c["end_s"]) for c in track_of(section, track)["clips"]]


class TestShotsInOrder:
    def test_the_shots_follow_each_other_by_their_planned_lengths(self, tmp_path: Path) -> None:
        film = make_film(tmp_path, [ready("a", 1), ready("b", 2, planned_s=2.5), ready("c", 3)])

        section = section_of(film)

        assert spans(section) == [("a", 0, 4), ("b", 4, 6.5), ("c", 6.5, 10.5)]
        assert document_of(section)["timeline"]["duration_s"] == 10.5

    def test_the_order_field_and_not_the_place_in_the_list_sets_the_order_in_time(
        self, tmp_path: Path
    ) -> None:
        film = make_film(tmp_path, [ready("late", 2), ready("early", 1)])

        assert spans(section_of(film)) == [("early", 0, 4), ("late", 4, 8)]

    def test_the_timeline_has_the_id_and_rate_of_the_manifest_and_only_picture_tracks(
        self, review_film: Film
    ) -> None:
        section = section_of(review_film)

        timeline = document_of(section)["timeline"]
        assert (timeline["name"], timeline["fps"]) == ("demo", 24)
        assert track_names(section) == ["V1"]

    def test_a_shot_with_its_take_is_a_clip_that_links_the_file_and_starts_at_the_window(
        self, tmp_path: Path
    ) -> None:
        film = make_film(tmp_path, [ready("a", 1, in_s=1.5, out_s=3.5, planned_s=2)])

        (clip,) = track_of(section_of(film), "V1")["clips"]

        assert clip == {
            "label": "a",
            "shot": "a",
            "start_s": 0,
            "end_s": 2,
            "file": "../media/a.mov",
            "in_s": 1.5,
            "state": "placed",
        }

    def test_a_footage_shot_starts_at_its_source_frame(self, tmp_path: Path) -> None:
        film = make_film(
            tmp_path,
            [ready("a", 1, origin="footage", source_in_frame=48, source_out_frame=96)],
        )

        (clip,) = track_of(section_of(film), "V1")["clips"]

        assert clip["in_s"] == 2


class TestShotsWithoutAPicture:
    def test_a_shot_not_made_yet_is_a_gap_and_a_warning(self, review_film: Film) -> None:
        section = section_of(review_film)

        assert spans(section) == [("s01", 0, 4), ("s02", 4, 8)]
        assert track_of(section, "V1")["clips"][1] == {
            "label": "s02 gap",
            "shot": "s02",
            "start_s": 4,
            "end_s": 8,
            "state": "gap",
        }
        (need,) = needs_of(section)
        assert (need["level"], need["rule"], need["shot"], need["where"]) == (
            "warning",
            "status_planned",
            "s02",
            "/shots/1",
        )

    def test_a_shot_that_must_be_in_the_film_is_an_error(self, tmp_path: Path) -> None:
        film = make_film(tmp_path, [ready("a", 1), shot("b", 2, criticality="must")])

        (need,) = needs_of(section_of(film))

        assert need["level"] == "error"
        assert "must be in the film" in need["text"]

    def test_a_take_gone_from_the_disk_is_a_gap_with_its_own_reason(self, tmp_path: Path) -> None:
        film = make_film(tmp_path, [ready("a", 1), ready("b", 2)])
        film.media("b.mov").unlink()

        section = section_of(film)

        assert track_of(section, "V1")["clips"][1]["state"] == "gap"
        (need,) = needs_of(section)
        assert need["rule"] == "file_unreadable"
        assert "b.mov" in need["text"]

    def test_a_shot_that_is_ok_with_no_file_named_is_a_gap_too(self, tmp_path: Path) -> None:
        film = make_film(tmp_path, [ready("a", 1), shot("b", 2, status="ok")])

        (need,) = needs_of(section_of(film))

        assert need["rule"] == "no_file"

    def test_a_shot_that_may_be_skipped_leaves_the_later_shots_to_move_up(
        self, tmp_path: Path
    ) -> None:
        film = make_film(tmp_path, [ready("a", 1), shot("b", 2, fallback="skip"), ready("c", 3)])

        section = section_of(film)

        assert spans(section) == [("a", 0, 4), ("c", 4, 8)]
        (need,) = needs_of(section)
        assert need["shot"] == "b"
        assert "skipped" in need["text"]

    def test_a_shot_that_must_stay_is_not_skipped_whatever_its_fallback_says(
        self, tmp_path: Path
    ) -> None:
        film = make_film(
            tmp_path, [ready("a", 1), shot("b", 2, fallback="skip", criticality="must")]
        )

        assert spans(section_of(film)) == [("a", 0, 4), ("b", 4, 8)]

    def test_a_film_with_every_take_in_place_has_no_needs(self, tmp_path: Path) -> None:
        film = make_film(tmp_path, [ready("a", 1), ready("b", 2)])

        assert needs_of(section_of(film)) == []


class TestInserts:
    def test_an_insert_is_a_clip_on_v2_from_its_offset_into_the_shot_it_covers(
        self, tmp_path: Path
    ) -> None:
        film = make_film(tmp_path, [ready("a", 1), ready("b", 2), ready_insert("i", 3, "b", 1)])

        section = section_of(film)

        assert track_names(section) == ["V2", "V1"]
        assert spans(section, "V2") == [("i", 5, 6)]
        # An insert adds no time.
        assert document_of(section)["timeline"]["duration_s"] == 8

    def test_inserts_that_overlap_stack_and_inserts_that_touch_do_not(self, tmp_path: Path) -> None:
        film = make_film(
            tmp_path,
            [
                ready("a", 1),
                ready_insert("p", 2, "a", 0.1, planned_s=0.2),
                ready_insert("q", 3, "a", 0.3, planned_s=1),
                ready_insert("r", 4, "a", 1, planned_s=1),
            ],
        )

        section = section_of(film)

        assert track_names(section) == ["V3", "V2", "V1"]
        assert [s[0] for s in spans(section, "V2")] == ["p", "q"]
        assert [s[0] for s in spans(section, "V3")] == ["r"]

    def test_an_insert_over_a_shot_that_was_skipped_is_left_out_with_a_need(
        self, tmp_path: Path
    ) -> None:
        film = make_film(
            tmp_path,
            [ready("a", 1), shot("b", 2, fallback="skip"), ready_insert("i", 3, "b", 0)],
        )

        section = section_of(film)

        assert track_names(section) == ["V1"]
        assert any(
            need["shot"] == "i" and need["rule"] == "anchor_skipped" for need in needs_of(section)
        )

    def test_an_insert_with_no_take_is_left_out_with_a_need(self, tmp_path: Path) -> None:
        film = make_film(tmp_path, [ready("a", 1), ready_insert("i", 2, "a", 0)])
        film.media("i.mov").unlink()

        section = section_of(film)

        assert track_names(section) == ["V1"]
        (need,) = needs_of(section)
        assert (need["shot"], need["rule"]) == ("i", "file_unreadable")

    def test_an_insert_over_an_unknown_shot_is_left_out(self, tmp_path: Path) -> None:
        film = make_film(tmp_path, [ready("a", 1), ready_insert("i", 2, "ghost", 0)])

        section = section_of(film)

        assert track_names(section) == ["V1"]
        (need,) = needs_of(section)
        assert need["rule"] == "anchor_skipped"


class TestARefusedShotFilledFromACleanWindow:
    def film_with(self, root: Path, *shots: dict[str, object]) -> Film:
        film = make_film(root, list(shots))
        write_media(film.folder / "drama", "../media/b.mov")
        return film

    def refused(self, **fields: object) -> dict[str, object]:
        window = {
            "code": "clean_window",
            "category": "technical",
            "severity": "fyi",
            "disposition": "best_possible",
            "from_s": 1,
            "to_s": 6,
            "source": "check",
            "decided_by": "agent",
        }
        return ready(
            "b", 2, status="refused", sha256="a" * 64, in_s=1, out_s=5, qc=[window], **fields
        )

    def test_the_shot_is_a_clip_of_its_window_and_not_a_gap(self, tmp_path: Path) -> None:
        film = self.film_with(tmp_path, ready("a", 1), self.refused())

        clip = track_of(section_of(film), "V1")["clips"][1]

        assert (clip["state"], clip["file"], clip["in_s"]) == ("placed", "../media/b.mov", 1)

    def test_the_page_says_that_the_place_is_filled_from_a_refused_take(
        self, tmp_path: Path
    ) -> None:
        film = self.film_with(tmp_path, ready("a", 1), self.refused())

        (need,) = needs_of(section_of(film))

        assert (need["level"], need["rule"], need["shot"]) == ("warning", "clean_window_fill", "b")
        assert "refused" in need["text"]
        assert "1 to 5 s" in need["text"]

    def test_a_must_shot_with_a_window_is_a_warning_and_not_an_error(self, tmp_path: Path) -> None:
        film = self.film_with(tmp_path, ready("a", 1), self.refused(criticality="must"))

        (need,) = needs_of(section_of(film))

        assert need["level"] == "warning"
