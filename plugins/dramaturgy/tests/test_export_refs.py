"""The references of a request: tokens by payload order, the needs they leave, and file markers."""

from __future__ import annotations

from pathlib import Path

import pytest
from dramakit.export_refs import Folders, MediaRef, MediaRefs, RefKind
from export_docs import REQUEST_SHAPE

IMAGE, VIDEO, AUDIO = RefKind.IMAGE, RefKind.VIDEO, RefKind.AUDIO


def tokens_of(*added: tuple[RefKind, str]) -> list[str]:
    refs = MediaRefs(REQUEST_SHAPE)
    return [refs.add(kind, marker).token for kind, marker in added]


class TestTokens:
    def test_a_token_is_the_position_among_the_references_of_its_kind(self) -> None:
        assert tokens_of(
            (IMAGE, "@ref:a"),
            (IMAGE, "@ref:b"),
            (VIDEO, "@tail:v:3"),
            (AUDIO, "@ref:n"),
            (IMAGE, "@ref:c"),
        ) == ["@Image1", "@Image2", "@Video1", "@Audio1", "@Image3"]

    def test_a_marker_added_twice_is_one_reference_and_leaves_no_gap(self) -> None:
        assert tokens_of(
            (IMAGE, "@ref:a"), (IMAGE, "@ref:b"), (IMAGE, "@ref:a"), (IMAGE, "@ref:c")
        ) == ["@Image1", "@Image2", "@Image1", "@Image3"]

    def test_the_same_marker_as_two_kinds_is_two_references(self) -> None:
        assert tokens_of((IMAGE, "@ref:a"), (VIDEO, "@ref:a")) == ["@Image1", "@Video1"]

    def test_the_token_of_a_reference_never_changes_once_given(self) -> None:
        refs = MediaRefs(REQUEST_SHAPE)
        first = refs.add(IMAGE, "@ref:a")
        refs.add(IMAGE, "@ref:b")
        refs.add(VIDEO, "@tail:v:3")
        assert first.token == "@Image1"
        assert refs.add(IMAGE, "@ref:a") is first

    def test_an_empty_marker_is_refused(self) -> None:
        with pytest.raises(ValueError, match="marker"):
            MediaRefs(REQUEST_SHAPE).add(IMAGE, " ")


class TestReadingTheReferences:
    def build(self) -> MediaRefs:
        refs = MediaRefs(REQUEST_SHAPE)
        refs.add(IMAGE, "@ref:plate", "plate")
        refs.add(IMAGE, "@file:photo.jpg")
        refs.add(VIDEO, "@tail:s02:3", "s02")
        refs.add(AUDIO, "@ref:line", "line")
        refs.add(IMAGE, "@ref:plate", "plate")
        return refs

    def test_markers_come_in_the_order_they_are_sent(self) -> None:
        refs = self.build()
        assert refs.markers(IMAGE) == ["@ref:plate", "@file:photo.jpg"]
        assert refs.markers(VIDEO) == ["@tail:s02:3"]
        assert refs.markers(AUDIO) == ["@ref:line"]

    def test_the_requests_waited_for_are_listed_once_in_sending_order(self) -> None:
        assert self.build().needs() == ("plate", "s02", "line")

    def test_a_local_file_waits_for_nothing(self) -> None:
        refs = MediaRefs(REQUEST_SHAPE)
        refs.add(IMAGE, "@file:photo.jpg")
        assert refs.needs() == ()

    def test_references_are_counted_by_kind_and_in_all(self) -> None:
        refs = self.build()
        assert [refs.count(kind) for kind in RefKind] == [2, 1, 1]
        assert len(refs) == 4

    def test_a_reference_remembers_its_kind_and_marker(self) -> None:
        added = MediaRefs(REQUEST_SHAPE).add(AUDIO, "@ref:line", "line")
        assert added == MediaRef(AUDIO, "@ref:line", "@Audio1", "line")


class TestFileMarkers:
    @pytest.mark.parametrize(
        ("package", "output", "file", "marker"),
        [
            (None, None, "after-photo.jpg", "@file:after-photo.jpg"),
            (Path("/work/pack"), None, "after-photo.jpg", "@file:after-photo.jpg"),
            (Path("/work/pack"), Path("/work/pack"), "after-photo.jpg", "@file:after-photo.jpg"),
            (
                Path("/work/pack"),
                Path("/work/out"),
                "after-photo.jpg",
                "@file:../pack/after-photo.jpg",
            ),
            (Path("/work/pack"), Path("/work/pack/plans"), "stills/a.jpg", "@file:../stills/a.jpg"),
            (Path("/work/pack"), Path("/work/out"), "/data/a.jpg", "@file:/data/a.jpg"),
        ],
        ids=[
            "no folders",
            "no output folder",
            "same folder",
            "sibling folder",
            "plan below the package",
            "absolute path",
        ],
    )
    def test_a_file_is_restated_from_the_folder_of_the_plan(
        self, package: Path | None, output: Path | None, file: str, marker: str
    ) -> None:
        assert Folders(package, output).file_marker(file) == marker

    def test_an_empty_file_name_is_refused(self) -> None:
        with pytest.raises(ValueError, match="file"):
            Folders().file_marker("")


class TestSliceMarkers:
    @pytest.mark.parametrize(
        ("package", "output", "file", "marker"),
        [
            (None, None, "song.wav", "@slice:song.wav:12:20"),
            (
                Path("/work/pack"),
                Path("/work/pack"),
                "audio/song.wav",
                "@slice:audio/song.wav:12:20",
            ),
            (Path("/work/pack"), Path("/work/out"), "song.wav", "@slice:../pack/song.wav:12:20"),
            (
                Path("/work/pack"),
                Path("/work/out"),
                "/data/song.wav",
                "@slice:/data/song.wav:12:20",
            ),
        ],
        ids=["no folders", "same folder", "sibling folder", "absolute path"],
    )
    def test_the_song_is_restated_as_a_file_is(
        self, package: Path | None, output: Path | None, file: str, marker: str
    ) -> None:
        assert Folders(package, output).slice_marker(file, 12, 20) == marker

    @pytest.mark.parametrize(
        ("start", "end", "written"),
        [
            (0, 8, "0:8"),
            (12.0, 20.0, "12:20"),
            (2.5, 10.5, "2.5:10.5"),
            (1 / 3, 8 + 1 / 3, "0.333:8.333"),
            (0.0004, 0.0016, "0:0.002"),
            (1234.5678, 1240, "1234.568:1240"),
        ],
    )
    def test_seconds_are_written_to_the_millisecond_without_trailing_zeros(
        self, start: float, end: float, written: str
    ) -> None:
        assert Folders().slice_marker("song.wav", start, end) == f"@slice:song.wav:{written}"

    @pytest.mark.parametrize(
        ("start", "end", "complaint"),
        [
            (-1, 4, "the start of a slice"),
            (float("nan"), 4, "the start of a slice"),
            (0, float("inf"), "the end of a slice"),
            (4, 4, "must end after it starts"),
            (6, 4, "must end after it starts"),
        ],
    )
    def test_a_slice_that_is_no_stretch_of_a_song_is_refused(
        self, start: float, end: float, complaint: str
    ) -> None:
        with pytest.raises(ValueError, match=complaint):
            Folders().slice_marker("song.wav", start, end)

    def test_an_empty_file_name_is_refused(self) -> None:
        with pytest.raises(ValueError, match="file of a song"):
            Folders().slice_marker(" ", 0, 4)


class TestPartOfARequest:
    @pytest.mark.parametrize(
        ("start", "end", "written"),
        [
            (0, 2, "0:2"),
            (1.5, 3.5, "1.5:3.5"),
            (1 / 3, 2 + 1 / 3, "0.333:2.333"),
            (0.0004, 0.0016, "0:0.002"),
        ],
    )
    def test_the_seconds_are_written_as_those_of_a_slice_are(
        self, start: float, end: float, written: str
    ) -> None:
        assert (
            Folders().part_marker("narration_s01", start, end) == f"@part:narration_s01:{written}"
        )

    def test_the_id_of_the_request_is_written_as_it_is(self) -> None:
        marker = Folders(Path("/work/pack"), Path("/work/out")).part_marker("s02", 1, 3)

        assert marker == "@part:s02:1:3"

    @pytest.mark.parametrize(
        ("start", "end", "complaint"),
        [
            (-1, 4, "the start of a part"),
            (float("nan"), 4, "the start of a part"),
            (0, float("inf"), "the end of a part"),
            (4, 4, "must end after it starts"),
            (6, 4, "must end after it starts"),
        ],
    )
    def test_a_part_that_is_no_stretch_of_a_sound_is_refused(
        self, start: float, end: float, complaint: str
    ) -> None:
        with pytest.raises(ValueError, match=complaint):
            Folders().part_marker("s02", start, end)

    def test_an_empty_request_id_is_refused(self) -> None:
        with pytest.raises(ValueError, match="id of a request"):
            Folders().part_marker(" ", 0, 4)


class TestFilesOfTheManifest:
    PACK, OUT = Path("/work/pack"), Path("/work/out")

    @pytest.mark.parametrize(
        ("package", "output", "file", "written"),
        [
            (None, None, "audio/song.wav", "audio/song.wav"),
            (PACK, None, "audio/song.wav", "audio/song.wav"),
            (None, OUT, "audio/song.wav", "audio/song.wav"),
            (PACK, PACK, "song.wav", "song.wav"),
            (PACK, PACK, "audio/song.wav", "audio/song.wav"),
            (PACK, PACK, "./audio/../audio/song.wav", "audio/song.wav"),
            (PACK, PACK, "/work/pack/audio/song.wav", "audio/song.wav"),
            (PACK, OUT, "song.wav", "/work/pack/song.wav"),
            (PACK, PACK / "plans", "song.wav", "/work/pack/song.wav"),
            (PACK, PACK, "../shared/song.wav", "/work/shared/song.wav"),
            (PACK, PACK, "/data/song.wav", "/data/song.wav"),
            (PACK, Path("/"), "song.wav", "work/pack/song.wav"),
        ],
        ids=[
            "no folders",
            "no output folder",
            "no package folder",
            "beside the manifest",
            "below the manifest",
            "a path that wanders and returns",
            "an absolute path below the manifest",
            "above the manifest",
            "above a manifest below the package",
            "a sibling folder of the package",
            "an absolute path elsewhere",
            "the root folder holds everything",
        ],
    )
    def test_a_file_is_written_relative_while_it_lies_below_the_manifest_else_absolute(
        self, package: Path | None, output: Path | None, file: str, written: str
    ) -> None:
        assert Folders(package, output).manifest_file(file) == written

    def test_an_empty_file_name_is_refused(self) -> None:
        with pytest.raises(ValueError, match="file of a stem"):
            Folders(self.PACK, self.PACK).manifest_file(" ")


class TestTheFilmFolder:
    FILM = Path("/work/MyFilm")

    @pytest.mark.parametrize(
        ("output", "written"),
        [
            pytest.param(FILM / "drama/export/r1", "../../..", id="a plan in the export folder"),
            pytest.param(FILM / "drama", "..", id="a document beside the package"),
            pytest.param(Path("/elsewhere/out"), "../../work/MyFilm", id="a document elsewhere"),
        ],
    )
    def test_it_is_named_from_the_folder_of_the_document(self, output: Path, written: str) -> None:
        assert Folders(self.FILM / "drama", output).film_folder("..") == written

    @pytest.mark.parametrize(
        "folders",
        [Folders(), Folders(Path("/work/MyFilm/drama"), None)],
        ids=["no folder known", "no output folder"],
    )
    def test_without_both_folders_it_stays_as_the_package_says(self, folders: Folders) -> None:
        assert folders.film_folder("..") == ".."

    def test_an_absolute_folder_stays_absolute(self) -> None:
        folders = Folders(self.FILM / "drama", self.FILM / "drama/export/r1")
        assert folders.film_folder("/films/MyFilm") == "/films/MyFilm"

    def test_an_empty_folder_is_refused(self) -> None:
        with pytest.raises(ValueError, match="the folder of the film"):
            Folders().film_folder(" ")


class TestWhereAFileLies:
    def test_a_file_lies_in_the_folder_of_the_package(self) -> None:
        assert Folders(Path("/work/pack")).located("audio/song.wav") == Path(
            "/work/pack/audio/song.wav"
        )

    def test_an_absolute_file_lies_where_it_says(self) -> None:
        assert Folders(Path("/work/pack")).located("/data/song.wav") == Path("/data/song.wav")

    @pytest.mark.parametrize("output", [None, Path("/work/out")], ids=["alone", "with an output"])
    def test_no_package_folder_means_the_file_is_not_looked_for(self, output: Path | None) -> None:
        assert Folders(output=output).located("audio/song.wav") is None

    def test_an_empty_file_name_is_refused(self) -> None:
        with pytest.raises(ValueError, match="file of a stem"):
            Folders(Path("/work/pack")).located("")


class TestFoldersAreAbsolute:
    @pytest.mark.parametrize("name", ["package", "output"])
    def test_a_folder_that_is_not_absolute_is_refused(self, name: str) -> None:
        with pytest.raises(ValueError, match=f"the {name} folder must be an absolute path"):
            Folders(**{name: Path("pack")})
