"""The MP4 box walker: hand-made bytes for corner cases, tiny real files for real layouts."""

from __future__ import annotations

import io
import re
import struct
import subprocess
from collections.abc import Sequence
from pathlib import Path

import mp4_docs as docs
import pytest
from dvrkit import mp4_boxes
from dvrkit.mp4_boxes import (
    BAD_PAYLOAD,
    BOX_OVERRUNS,
    BOX_TOO_SMALL,
    EMPTY_FILE,
    NOT_MP4,
    TOO_DEEP,
    TOO_MANY_BOXES,
    TRUNCATED,
    Mp4BoxWalker,
    Mp4Layout,
    Mp4ReadError,
    Track,
)
from media_files import ClipSpec, make_clip, requires_ffmpeg


def walked(data: bytes, walker: Mp4BoxWalker | None = None) -> Mp4Layout:
    return (walker or Mp4BoxWalker()).walk_stream(io.BytesIO(data))


def codes(layout: Mp4Layout) -> list[str]:
    return [problem.code for problem in layout.problems]


class TestSoundStructure:
    def test_a_good_delivery_has_no_problems(self) -> None:
        layout = walked(docs.healthy())
        assert layout.problems == ()
        assert (layout.major_brand, layout.minor_version) == ("isom", 512)
        assert layout.compatible_brands == ("isom", "mp41")
        assert layout.family == "mp4"
        assert [(t.kind, t.track_id, t.sample_format) for t in layout.tracks] == [
            ("video", 1, "avc1"),
            ("audio", 2, "mp4a"),
        ]
        assert [box.type for box in layout.top_boxes] == ["ftyp", "moov", "free", "mdat"]
        assert (layout.moov_first, layout.edit_list_count, layout.timecode_tracks) == (True, 0, ())
        assert ([t.index for t in layout.tracks], layout.fragmented) == ([0, 1], False)

    def test_the_index_after_the_media_data_is_not_first(self) -> None:
        layout = walked(docs.ftyp() + docs.media_data() + docs.moov(docs.trak()))
        assert layout.moov_first is False

    def test_the_order_is_unknown_without_media_data(self) -> None:
        assert walked(docs.ftyp() + docs.moov(docs.trak())).moov_first is None

    def test_media_start_is_where_the_first_media_payload_begins(self) -> None:
        head = docs.ftyp() + docs.moov(docs.trak())
        layout = walked(head + docs.media_data() + docs.media_data())
        assert (layout.mdat_offset, layout.media_start) == (len(head), len(head) + 8)

    def test_zero_padding_after_the_last_box_is_not_damage(self) -> None:
        assert walked(docs.healthy() + bytes(5)).problems == ()


class TestBoxSizes:
    def test_a_64_bit_size_is_read(self) -> None:
        layout = walked(docs.ftyp() + docs.large_box("mdat", bytes(10)))
        assert (layout.problems, layout.top_boxes[1].size) == ((), 26)

    def test_size_zero_runs_to_the_end_of_the_file(self) -> None:
        layout = walked(docs.ftyp() + docs.open_ended_box("mdat", bytes(50)))
        assert (layout.problems, layout.top_boxes[1].size) == ((), 58)

    def test_size_zero_runs_to_the_end_of_the_holder(self) -> None:
        inner = docs.open_ended_box("udta", docs.mdta_meta("AIGC"))
        layout = walked(docs.ftyp() + docs.moov(inner) + docs.media_data())
        assert (layout.problems, layout.metadata_keys) == ((), ("AIGC",))

    def test_a_64_bit_box_with_nothing_after_its_header_is_complete(self) -> None:
        assert walked(docs.ftyp() + docs.large_box("free")).problems == ()

    def test_a_box_longer_than_the_file_is_still_walked_up_to_the_end(self) -> None:
        index = docs.moov(docs.trak())
        longer = struct.pack(">I", len(index) + 100) + index[4:]
        layout = walked(docs.ftyp() + longer)
        assert (codes(layout), [t.kind for t in layout.tracks]) == ([TRUNCATED], ["video"])

    def test_uuid_boxes_are_listed_with_their_holder(self) -> None:
        marked = docs.healthy(docs.uuid_box(payload=b"abcd")) + docs.uuid_box()
        found = [(u.parent, u.extended_type, u.size) for u in walked(marked).uuid_boxes]
        assert found == [("moov", docs.UUID.hex(), 28), ("root", docs.UUID.hex(), 24)]

    def test_boxes_listed_by_the_layout_are_capped_but_counted(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(mp4_boxes, "MAX_LISTED_TOP_BOXES", 2)
        layout = walked(docs.healthy())
        assert (len(layout.top_boxes), layout.top_box_count) == (2, 4)


DAMAGED = [
    pytest.param(b"", EMPTY_FILE, "is empty", id="empty"),
    pytest.param(b"\x00\x00\x00", TRUNCATED, "less than one 8-byte box header", id="tiny"),
    pytest.param(b"Plain text, no video.\n", NOT_MP4, "first box is 'n te'", id="text"),
    pytest.param(
        docs.ftyp() + docs.media_data(100)[:60],
        TRUNCATED,
        "but the file holds only 60",
        id="media-cut-short",
    ),
    pytest.param(
        docs.ftyp() + docs.moov(b"\x00\x00\x01\xf4trak" + bytes(8)),
        BOX_OVERRUNS,
        "its parent 'moov' holds only 16",
        id="child-longer-than-parent",
    ),
    pytest.param(
        docs.ftyp() + b"\x00\x00\x00\x04free",
        BOX_TOO_SMALL,
        "declares 4 byte(s), less than its header",
        id="size-below-header",
    ),
    pytest.param(
        docs.ftyp() + b"\x00\x00\x00\x01mdat\x00\x00",
        BOX_TOO_SMALL,
        "cut short inside its 64-bit size",
        id="large-size-cut",
    ),
    pytest.param(
        docs.ftyp() + b"\x00\x00\x00\x0cuuid" + bytes(4),
        BOX_TOO_SMALL,
        "cut short inside its extended type",
        id="uuid-cut",
    ),
    pytest.param(
        docs.ftyp() + struct.pack(">I", 20) + b"uuid" + bytes(16),
        BOX_TOO_SMALL,
        "declares 20 byte(s), less than its header",
        id="uuid-size-below-header",
    ),
    pytest.param(
        docs.healthy() + b"\x01\x00\x03",
        TRUNCATED,
        "3 stray byte(s)",
        id="stray-bytes",
    ),
]


class TestDamagedFiles:
    @pytest.mark.parametrize(("data", "code", "words"), DAMAGED)
    def test_each_damage_is_named_once(self, data: bytes, code: str, words: str) -> None:
        layout = walked(data)
        assert codes(layout) == [code]
        assert words in layout.problems[0].message

    def test_a_cut_media_box_is_still_found(self) -> None:
        layout = walked(docs.ftyp() + docs.media_data(100)[:60])
        assert (layout.mdat_offset, layout.problems[0].offset) == (
            len(docs.ftyp()),
            len(docs.ftyp()),
        )

    def test_a_text_file_is_not_walked_further(self) -> None:
        layout = walked(b"Plain text, no video.\n")
        assert (layout.tracks, layout.top_boxes, layout.family) == ((), (), None)


def broken(path: Sequence[str], payload: bytes) -> bytes:
    return docs.ftyp() + docs.nested(path, payload) + docs.media_data()


SHORT_PAYLOADS = [
    pytest.param(docs.box("ftyp", b"abc") + docs.media_data(), "a major brand", id="ftyp"),
    pytest.param(broken(("moov", "trak", "tkhd"), b"abcd"), "a track id", id="tkhd"),
    pytest.param(broken(("moov", "trak", "edts", "elst"), b"abcd"), "an edit list of v", id="elst"),
    pytest.param(
        broken(("moov", "trak", "edts", "elst"), b"\x02" + bytes(10)),
        "an edit list of v",
        id="elst-version",
    ),
    pytest.param(broken(("moov", "trak", "mdia", "hdlr"), bytes(8)), "a handler type", id="hdlr"),
    pytest.param(
        broken(("moov", "trak", "mdia", "minf", "stbl", "stsd"), bytes(5)),
        "an entry count",
        id="stsd",
    ),
    pytest.param(
        docs.ftyp() + docs.moov(docs.full_box("meta", docs.box("keys", bytes(6)))),
        "a key count",
        id="keys",
    ),
]


class TestPayloads:
    @pytest.mark.parametrize(("data", "words"), SHORT_PAYLOADS)
    def test_a_box_too_short_for_its_content_is_named(self, data: bytes, words: str) -> None:
        layout = walked(data)
        assert codes(layout) == [BAD_PAYLOAD]
        assert words in layout.problems[0].message

    def test_edit_list_entries_are_read(self) -> None:
        edits = [(1000, 0), (2000, -1)]
        layout = walked(docs.healthy(docs.trak(edits=edits)))
        found = [
            (e.segment_duration, e.media_time, e.media_rate) for e in layout.tracks[2].edit_lists[0]
        ]
        assert found == [(1000, 0, 1.0), (2000, -1, 1.0)]
        assert layout.edit_list_count == 1

    def test_a_64_bit_edit_list_and_a_fractional_rate_are_read(self) -> None:
        body = docs.elst([(5, 7)], version=1, rate=(1, 16384))
        layout = walked(docs.ftyp() + docs.moov(docs.nested(("trak", "edts"), body)))
        assert [
            (e.segment_duration, e.media_time, e.media_rate) for e in layout.tracks[0].edit_lists[0]
        ] == [(5, 7, 1.25)]

    def test_an_edit_list_that_declares_more_than_it_holds_keeps_what_it_holds(self) -> None:
        entry = docs.elst([(9, 3)])[16:]
        # The eight trailing bytes are the start of an entry that was cut off.
        declared = docs.full_box("elst", b"\x00\x00\x00\x05" + entry + bytes(8))
        layout = walked(docs.ftyp() + docs.moov(docs.nested(("trak", "edts"), declared)))
        assert codes(layout) == [BAD_PAYLOAD]
        assert "declares 5 entries but holds 1" in layout.problems[0].message
        assert len(layout.tracks[0].edit_lists[0]) == 1

    def test_a_version_1_track_header_gives_its_id(self) -> None:
        track = docs.box("trak", docs.tkhd(77, version=1))
        assert walked(docs.ftyp() + docs.moov(track)).tracks[0].track_id == 77

    def test_a_payload_over_the_limit_is_read_in_part(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(mp4_boxes, "MAX_PAYLOAD", 16)
        layout = walked(docs.ftyp(brands=["abcd"] * 6) + docs.media_data())
        assert codes(layout) == [BAD_PAYLOAD]
        assert "holds 32 bytes; 16 are read" in layout.problems[0].message
        assert layout.compatible_brands == ("abcd", "abcd")

    def test_a_payload_exactly_at_the_limit_is_read_whole(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(mp4_boxes, "MAX_PAYLOAD", 16)
        layout = walked(docs.ftyp(brands=["abcd"] * 2) + docs.media_data())
        assert (layout.problems, layout.compatible_brands) == ((), ("abcd", "abcd"))


class TestSmallestValidBoxes:
    def test_the_first_index_and_media_box_are_the_ones_reported(self) -> None:
        head = docs.ftyp() + docs.moov(docs.trak())
        layout = walked(head + docs.media_data() + docs.moov() + docs.media_data())
        assert (layout.moov_offset, layout.mdat_offset) == (len(docs.ftyp()), len(head))

    def test_a_brand_box_without_compatible_brands_is_complete(self) -> None:
        layout = walked(docs.ftyp(brands=()))
        assert (layout.problems, layout.major_brand, layout.compatible_brands) == ((), "isom", ())

    def test_the_first_brand_box_wins(self) -> None:
        assert walked(docs.ftyp("isom") + docs.ftyp("qt  ")).major_brand == "isom"

    def test_a_trailing_part_of_a_brand_is_ignored(self) -> None:
        stretched = docs.box("ftyp", b"isom" + bytes(4) + b"mp41" + b"ab")
        assert walked(stretched).compatible_brands == ("mp41",)

    def test_an_empty_edit_list_is_still_an_edit_list(self) -> None:
        layout = walked(docs.ftyp() + docs.moov(docs.trak(edits=[])))
        assert (layout.problems, layout.edit_list_count, layout.tracks[0].edit_lists) == (
            (),
            1,
            ((),),
        )

    def test_a_handler_and_a_sample_entry_with_nothing_after_them_are_read(self) -> None:
        handler = docs.box("hdlr", bytes(8) + b"vide")
        entry = docs.full_box("stsd", struct.pack(">I", 1) + docs.box("avc1"))
        track = docs.box("trak", docs.box("mdia", handler + docs.nested(("minf", "stbl"), entry)))
        layout = walked(docs.ftyp() + docs.moov(track))
        assert (layout.problems, layout.tracks[0].handler, layout.tracks[0].sample_format) == (
            (),
            "vide",
            "avc1",
        )

    def test_a_sample_table_with_no_entries_is_complete(self) -> None:
        empty = docs.full_box("stsd", struct.pack(">I", 0))
        track = docs.box("trak", docs.nested(("mdia", "minf", "stbl"), empty))
        layout = walked(docs.ftyp() + docs.moov(track))
        assert (layout.problems, layout.tracks[0].sample_format) == ((), None)

    def test_an_mvex_box_marks_a_fragmented_file(self) -> None:
        assert walked(docs.ftyp() + docs.moov(docs.trak(), docs.box("mvex"))).fragmented is True

    def test_a_movie_fragment_marks_a_fragmented_file(self) -> None:
        layout = walked(docs.ftyp() + docs.moov(docs.trak()) + docs.box("moof") + docs.media_data())
        assert layout.fragmented is True

    def test_only_a_trak_directly_in_moov_is_a_track(self) -> None:
        assert walked(docs.ftyp() + docs.moov(docs.box("udta", docs.trak()))).tracks == ()

    def test_twelve_levels_of_boxes_are_followed_and_a_thirteenth_is_not(self) -> None:
        twelve = docs.moov(docs.nested(["udta"] * 11, b""))
        thirteen = docs.moov(docs.nested(["udta"] * 12, b""))
        assert (codes(walked(docs.ftyp() + twelve)), codes(walked(docs.ftyp() + thirteen))) == (
            [],
            [TOO_DEEP],
        )


class TestMetadata:
    @pytest.mark.parametrize(
        "holder", [("moov", "udta"), ("moov",)], ids=["inside-udta", "inside-moov"]
    )
    def test_keys_of_a_key_table_are_listed_without_the_numbered_items(
        self, holder: Sequence[str]
    ) -> None:
        data = docs.ftyp() + docs.nested(holder, docs.mdta_meta("AIGC", "title"))
        assert walked(data).metadata_keys == ("AIGC", "title")

    @pytest.mark.parametrize("quicktime", [False, True], ids=["full-box", "quicktime"])
    def test_named_items_are_keys_with_or_without_the_version_field(self, quicktime: bool) -> None:
        meta = docs.itunes_meta("\xa9too", "\xa9nam", "\xa9too", quicktime=quicktime)
        assert walked(docs.ftyp() + docs.moov(docs.box("udta", meta))).metadata_keys == (
            "\xa9too",
            "\xa9nam",
        )

    def test_a_key_entry_that_overruns_its_box_is_named(self) -> None:
        bad = docs.full_box("keys", b"\x00\x00\x00\x02" + b"\x00\x00\x00\x40mdtaAIGC")
        layout = walked(docs.ftyp() + docs.nested(("moov", "meta"), docs.hdlr("mdta") + bad))
        assert (codes(layout), layout.metadata_keys) == ([BAD_PAYLOAD], ())

    def test_listed_keys_are_capped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(mp4_boxes, "MAX_KEYS", 2)
        layout = walked(docs.ftyp() + docs.nested(("moov",), docs.mdta_meta("a", "b", "c")))
        assert layout.metadata_keys == ("a", "b")

    def test_a_long_key_is_cut_short(self) -> None:
        [key] = walked(docs.ftyp() + docs.moov(docs.mdta_meta("k" * 500))).metadata_keys
        assert (len(key), key[-1]) == (mp4_boxes.KEY_LIMIT, "…")

    def test_a_blank_key_is_not_listed(self) -> None:
        assert walked(docs.ftyp() + docs.moov(docs.mdta_meta("", "AIGC", ""))).metadata_keys == (
            "AIGC",
        )


class TestLimits:
    def test_boxes_nested_deeper_than_the_limit_are_not_followed(self) -> None:
        layout = walked(docs.healthy(), Mp4BoxWalker(max_depth=3))
        assert codes(layout) == [TOO_DEEP, TOO_DEEP]
        assert [t.sample_format for t in layout.tracks] == [None, None]

    def test_a_hostile_chain_of_containers_ends_at_the_default_limit(self) -> None:
        chain = docs.nested(["udta"] * 40, b"")
        layout = walked(docs.ftyp() + docs.moov(chain))
        assert codes(layout) == [TOO_DEEP]

    def test_more_boxes_than_the_limit_end_the_walk(self) -> None:
        layout = walked(docs.ftyp() + docs.box("free") * 1000, Mp4BoxWalker(max_boxes=100))
        assert codes(layout) == [TOO_MANY_BOXES]
        assert layout.top_box_count == 100

    def test_the_walk_ends_for_good_when_a_nested_holder_runs_over_the_limit(self) -> None:
        crowded = docs.moov(docs.box("free") * 30)
        layout = walked(docs.ftyp() + crowded + docs.media_data() * 2, Mp4BoxWalker(max_boxes=20))
        assert codes(layout) == [TOO_MANY_BOXES]

    @pytest.mark.parametrize("name", ["max_depth", "max_boxes"])
    @pytest.mark.parametrize("value", [0, -1, 1.5, True, "3"])
    def test_a_limit_must_be_a_whole_number_of_at_least_one(self, name: str, value: object) -> None:
        with pytest.raises(ValueError, match=name):
            Mp4BoxWalker(**{name: value})  # type: ignore[arg-type]


class TestFiles:
    def test_a_path_and_a_text_give_the_layout_of_the_bytes(self, tmp_path: Path) -> None:
        target = tmp_path / "clip.mp4"
        target.write_bytes(docs.healthy())
        walker = Mp4BoxWalker()
        assert walker.walk(target) == walker.walk(str(target)) == walked(docs.healthy())

    def test_a_missing_file_is_a_read_error_naming_it(self, tmp_path: Path) -> None:
        with pytest.raises(Mp4ReadError, match=r"'nothing.mp4' cannot be read \(No such file"):
            Mp4BoxWalker().walk(tmp_path / "nothing.mp4")

    def test_a_folder_is_not_a_regular_file(self, tmp_path: Path) -> None:
        with pytest.raises(Mp4ReadError, match="is not a regular file"):
            Mp4BoxWalker().walk(tmp_path)

    @pytest.mark.parametrize("path", ["", 7, None])
    def test_a_path_must_be_text_or_a_path(self, path: object) -> None:
        with pytest.raises(ValueError, match="path must be a non-empty text or a path"):
            Mp4BoxWalker().walk(path)  # type: ignore[arg-type]


class TestFamily:
    @pytest.mark.parametrize(
        ("major", "compatible", "family"),
        [
            ("isom", (), "mp4"),
            ("qt  ", (), "mov"),
            ("3gp4", (), "3gp"),
            ("3g2a", (), "3gp"),
            ("zzzz", ("mp42",), "mp4"),
            ("zzzz", (), None),
            (None, (), None),
        ],
    )
    def test_the_brands_decide(
        self, major: str | None, compatible: tuple[str, ...], family: str | None
    ) -> None:
        assert Mp4Layout(major_brand=major, compatible_brands=compatible).family == family

    @pytest.mark.parametrize(
        ("handler", "sample", "kind"),
        [
            ("vide", None, "video"),
            ("soun", None, "audio"),
            ("tmcd", None, "timecode"),
            (None, "tmcd", "timecode"),
            ("text", "tx3g", "other"),
            (None, None, "other"),
        ],
    )
    def test_a_track_is_what_its_handler_or_sample_format_says(
        self, handler: str | None, sample: str | None, kind: str
    ) -> None:
        assert Track(0, handler=handler, sample_format=sample).kind == kind


def ffprobe_edit_lists(path: Path) -> int:
    """How many edit lists ffprobe itself reads, counted in its trace output."""
    done = subprocess.run(
        ["ffprobe", "-v", "trace", str(path)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return len(re.findall(r"type:'elst'", done.stderr))


REAL_FILES = {
    "plain": ClipSpec(name="plain.mp4", audio_codec="aac"),
    "no-edits": ClipSpec(
        name="no_edits.mp4", audio_codec="aac", output_args=("-use_editlist", "0")
    ),
    "faststart": ClipSpec(
        name="fast.mp4", audio_codec="aac", output_args=("-movflags", "+faststart")
    ),
    "negative-cts": ClipSpec(
        name="neg.mp4", audio_codec="aac", output_args=("-movflags", "+negative_cts_offsets")
    ),
    "negative-cts-no-edits": ClipSpec(
        name="neg_none.mp4",
        audio_codec="aac",
        output_args=("-movflags", "+negative_cts_offsets", "-use_editlist", "0"),
    ),
    "timecode": ClipSpec(
        name="tc.mp4", audio_codec="aac", output_args=("-timecode", "01:00:00:00")
    ),
    "tagged": ClipSpec(
        name="tagged.mp4",
        audio_codec="aac",
        output_args=("-movflags", "+use_metadata_tags", "-metadata", "AIGC=yes"),
    ),
    "fragmented": ClipSpec(
        name="frag.mp4",
        audio_codec="aac",
        output_args=("-movflags", "+frag_keyframe+empty_moov+default_base_moof"),
    ),
    "silent": ClipSpec(name="silent.mp4"),
}


@pytest.fixture(scope="module")
def real(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("mp4_real")
    return {name: make_clip(folder, spec) for name, spec in REAL_FILES.items()}


@requires_ffmpeg
class TestRealFiles:
    def test_ffmpeg_writes_an_edit_list_per_track_and_the_index_last(
        self, real: dict[str, Path]
    ) -> None:
        layout = Mp4BoxWalker().walk(real["plain"])
        assert (layout.edit_list_count, layout.moov_first, layout.problems) == (2, False, ())
        assert [t.kind for t in layout.tracks] == ["video", "audio"]
        assert layout.family == "mp4"

    @pytest.mark.parametrize("name", list(REAL_FILES))
    def test_the_edit_lists_found_are_the_ones_ffprobe_reads(
        self, real: dict[str, Path], name: str
    ) -> None:
        assert Mp4BoxWalker().walk(real[name]).edit_list_count == ffprobe_edit_lists(real[name])

    @pytest.mark.parametrize(
        ("name", "count"),
        [("plain", 2), ("negative-cts", 2), ("no-edits", 0), ("negative-cts-no-edits", 0)],
    )
    def test_only_use_editlist_0_removes_the_edit_lists(
        self, real: dict[str, Path], name: str, count: int
    ) -> None:
        assert Mp4BoxWalker().walk(real[name]).edit_list_count == count

    def test_faststart_moves_the_index_first(self, real: dict[str, Path]) -> None:
        assert Mp4BoxWalker().walk(real["faststart"]).moov_first is True

    def test_a_timecode_track_is_a_third_track(self, real: dict[str, Path]) -> None:
        layout = Mp4BoxWalker().walk(real["timecode"])
        assert [t.kind for t in layout.tracks] == ["video", "audio", "timecode"]

    def test_a_silent_clip_has_one_track(self, real: dict[str, Path]) -> None:
        assert [t.kind for t in Mp4BoxWalker().walk(real["silent"]).tracks] == ["video"]

    def test_a_metadata_key_is_listed(self, real: dict[str, Path]) -> None:
        assert "AIGC" in Mp4BoxWalker().walk(real["tagged"]).metadata_keys

    def test_fragments_are_noticed(self, real: dict[str, Path]) -> None:
        layout = Mp4BoxWalker().walk(real["fragmented"])
        assert (layout.fragmented, layout.moov_first) == (True, True)
        assert layout.problems == ()
