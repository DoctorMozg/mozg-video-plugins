"""The container, video, gop and colour rules of the gate against a file given as numbers."""

from __future__ import annotations

import pytest
import verify_docs as vd
from dvrkit.mp4_boxes import Mp4Layout, Problem
from dvrkit.probe import Rate
from dvrkit.verify_model import OpenGop
from dvrkit.verify_picture import keyframe_gaps
from verify_docs import COLOUR_ROWS, FPS_ROW, Rows, judged, only, row, verdicts

FPS = FPS_ROW
COLOUR = COLOUR_ROWS
NTSC = Rate(30000, 1001)


def rate_changes(rate: Rate | None) -> dict[str, object]:
    return {"r_frame_rate": rate, "avg_frame_rate": rate}


CONTAINER = [
    pytest.param([row("container_formats", ["mp4"])], {}, {"format": "pass"}, id="format"),
    pytest.param([row("container_formats", ["mov"])], {}, {"format": "fail"}, id="format-other"),
    pytest.param(
        [row("container_formats", ["mov"])], {"major_brand": "qt  "}, {"format": "pass"}, id="mov"
    ),
    pytest.param(
        [row("container_formats", ["mp4"])],
        {"major_brand": "zzzz", "compatible_brands": ()},
        {"format_unknown": "warn"},
        id="format-unknown-brand",
    ),
    pytest.param([row("moov_first", True)], {}, {"faststart": "pass"}, id="faststart"),
    pytest.param(
        [row("moov_first", True)], {"moov_offset": 900}, {"faststart": "fail"}, id="moov-last"
    ),
    pytest.param(
        [row("moov_first", True)], {"mdat_offset": None}, {"faststart": "fail"}, id="no-mdat"
    ),
    pytest.param(
        [row("moov_first", True)], {"moov_offset": None}, {"faststart": "fail"}, id="no-moov"
    ),
    pytest.param([row("edit_lists_allowed", False)], {}, {"edit_list": "pass"}, id="no-edit-list"),
    pytest.param(
        [row("edit_lists_allowed", False)],
        {"tracks": (vd.edit_track("vide"), vd.edit_track("soun", 2))},
        {"edit_list": "fail"},
        id="edit-lists",
    ),
    pytest.param([row("extra_tracks_allowed", False)], {}, {"tracks": "pass"}, id="two-tracks"),
    pytest.param(
        [row("extra_tracks_allowed", False)],
        {"tracks": (*vd.LAYOUT.tracks, vd.edit_track("tmcd"))},
        {"tracks": "fail"},
        id="three-tracks",
    ),
    pytest.param(
        [row("extra_tracks_allowed", False)],
        {"tracks": vd.LAYOUT.tracks[:1]},
        {"tracks": "fail"},
        id="video-only",
    ),
    pytest.param(
        [row("container_formats", ["mp4"])],
        {"uuid_boxes": (vd.uuid_box(),), "metadata_keys": ("AIGC",)},
        {"format": "pass", "markers": "pass"},
        id="markers-are-listed",
    ),
    pytest.param(
        [row("container_formats", ["mp4"])],
        {"problems": (Problem("truncated", "the file ends inside a box"),)},
        {"structure_truncated": "fail", "format": "pass"},
        id="damage-is-named",
    ),
    pytest.param(
        [row("container_formats", ["mp4"])],
        {"problems": tuple(Problem(code, code) for code in ("truncated", "box_overruns", "x"))},
        {
            "structure_truncated": "fail",
            "structure_box_overruns": "fail",
            "structure_x": "fail",
            "format": "pass",
        },
        id="three-problems-need-no-more-line",
    ),
    pytest.param(
        [row("container_formats", ["mp4"])],
        {
            "problems": tuple(
                Problem(code, code) for code in ("truncated", "box_overruns", "bad_payload", "x")
            )
        },
        {
            "structure_truncated": "fail",
            "structure_box_overruns": "fail",
            "structure_bad_payload": "fail",
            "structure_more": "fail",
            "format": "pass",
        },
        id="only-three-problems-are-listed",
    ),
]


class TestContainer:
    @pytest.mark.parametrize(("rows", "changes", "expected"), CONTAINER)
    def test_each_rule_decides(
        self, rows: Rows, changes: dict[str, object], expected: dict[str, str]
    ) -> None:
        result = judged("container", *rows, on=vd.measures(layout=vd.layout(**changes)))
        assert verdicts(result) == expected

    def test_a_file_that_is_no_mp4_is_named_and_not_judged_further(self) -> None:
        empty = Mp4Layout(problems=(Problem("empty_file", "the file is empty (0 bytes)"),))
        result = judged("container", row("moov_first", True), on=vd.measures(layout=empty))
        assert verdicts(result) == {"structure_empty_file": "fail"}

    def test_the_messages_say_what_is_wrong(self) -> None:
        rows = [row("moov_first", True), row("edit_lists_allowed", False)]
        late = vd.layout(moov_offset=900, tracks=(vd.edit_track("vide"), vd.edit_track("soun", 2)))
        result = judged("container", *rows, on=vd.measures(layout=late))
        assert only(result, "faststart").message == (
            "moov at byte 900 after mdat at byte 824 (no faststart)"
        )
        assert only(result, "edit_list").message == (
            "2 edit list(s): video track: 1 entry(ies), media time 0; "
            "audio track: 2 entry(ies), media time 0"
        )

    def test_the_other_messages_say_what_is_wrong(self) -> None:
        odd = vd.layout(
            tracks=(*vd.LAYOUT.tracks, vd.edit_track("tmcd")),
            major_brand="zzzz",
            compatible_brands=(),
        )
        rows = [row("extra_tracks_allowed", False), row("container_formats", ["mp4"])]
        result = judged("container", *rows, on=vd.measures(layout=odd))
        assert only(result, "tracks").message == (
            "3 track(s): video, audio, timecode; wanted one video and one audio"
        )
        assert only(result, "format_unknown").message == (
            "brand 'zzzz' does not say mp4 or mov, wanted mp4"
        )

    def test_hidden_markers_are_listed_for_the_reader(self) -> None:
        marked = vd.layout(uuid_boxes=(vd.uuid_box(),), metadata_keys=("AIGC", "title"))
        result = judged(
            "container", row("container_formats", ["mp4"]), on=vd.measures(layout=marked)
        )
        assert only(result, "markers").message == (
            "1 uuid box(es) in moov; metadata keys AIGC, title"
        )

    @pytest.mark.parametrize(
        ("changes", "measured", "message"),
        [
            ({}, True, "moov before mdat"),
            ({"moov_offset": 900}, False, "moov at byte 900 after mdat at byte 824 (no faststart)"),
            ({"moov_offset": None}, None, "no moov box, so the order is unknown"),
            ({"mdat_offset": None}, None, "no mdat box, so the order is unknown"),
        ],
    )
    def test_faststart_says_what_it_found_and_what_it_wanted(
        self, changes: dict[str, object], measured: object, message: str
    ) -> None:
        result = judged(
            "container", row("moov_first", True), on=vd.measures(layout=vd.layout(**changes))
        )
        found = only(result, "faststart")
        assert (found.measured, found.wanted, found.message) == (measured, True, message)

    def test_markers_name_their_holders_in_alphabetical_order(self) -> None:
        # Five holders: string sets change order from run to run, so chance cannot sort them.
        holders = ("udta", "trak", "moov", "meta", "free")
        marked = vd.layout(uuid_boxes=tuple(vd.uuid_box(name) for name in holders))
        result = judged(
            "container", row("container_formats", ["mp4"]), on=vd.measures(layout=marked)
        )
        assert only(result, "markers").message == "5 uuid box(es) in free, meta, moov, trak, udta"

    def test_a_finding_names_the_page_it_rests_on(self) -> None:
        result = judged("container", row("container_formats", ["mp4"], source_id="S9"))
        assert only(result, "format").sources == ("S9",)

    def test_an_unreadable_structure_fails_with_the_reason(self) -> None:
        broken = vd.measures(layout=vd.cannot("'a.mp4' cannot be read (No such file)"))
        result = judged("container", row("moov_first", True), on=broken)
        assert verdicts(result) == {"layout_unmeasurable": "fail"}


def picture(**changes: object) -> vd.FakeMeasures:
    return vd.measures(facts=vd.facts_with(changes))


VIDEO = [
    pytest.param([row("video_codecs", ["h264", "hevc"])], {}, {"codec": "pass"}, id="codec"),
    pytest.param(
        [row("video_codecs", ["h264"])], {"codec": "vp9"}, {"codec": "fail"}, id="codec-other"
    ),
    pytest.param(
        [row("video_codecs", ["h264"])], {"codec": None}, {"codec_unknown": "warn"}, id="no-codec"
    ),
    pytest.param([row("video_profile", "high")], {}, {"profile": "pass"}, id="profile"),
    pytest.param([row("video_profile", "main")], {}, {"profile": "fail"}, id="profile-other"),
    pytest.param(
        [row("video_profile", "high")],
        {"profile": None},
        {"profile_unknown": "warn"},
        id="no-profile",
    ),
    pytest.param([row("pix_fmt", "yuv420p")], {}, {"pix_fmt": "pass"}, id="pix-fmt"),
    pytest.param(
        [row("pix_fmt", "yuv420p")], {"pix_fmt": "yuv422p"}, {"pix_fmt": "fail"}, id="pix-fmt-other"
    ),
    pytest.param([row("chroma_subsampling", "4:2:0")], {}, {"chroma": "pass"}, id="chroma"),
    pytest.param(
        [row("chroma_subsampling", "4:2:0")],
        {"pix_fmt": "yuv422p10le"},
        {"chroma": "fail"},
        id="chroma-other",
    ),
    pytest.param(
        [row("chroma_subsampling", "4:2:0")],
        {"pix_fmt": "gbrp"},
        {"chroma_unknown": "warn"},
        id="chroma-unknown-format",
    ),
    pytest.param([row("scan_type", "progressive")], {}, {"scan": "pass"}, id="scan"),
    pytest.param(
        [row("scan_type", "progressive")], {"field_order": "tt"}, {"scan": "fail"}, id="interlaced"
    ),
    pytest.param(
        [row("scan_type", "progressive")],
        {"field_order": None},
        {"scan_unknown": "warn"},
        id="no-scan",
    ),
    pytest.param([row("pixel_aspect_ratio", "1:1")], {}, {"pixel_aspect": "pass"}, id="square"),
    pytest.param(
        [row("pixel_aspect_ratio", "1:1")],
        {"sample_aspect_ratio": Rate(4, 3)},
        {"pixel_aspect": "fail"},
        id="not-square",
    ),
    pytest.param(
        [row("pixel_aspect_ratio", "1:1")],
        {"sample_aspect_ratio": None},
        {"pixel_aspect_unknown": "warn"},
        id="no-pixel-shape",
    ),
    pytest.param(
        [row("pixel_aspect_ratio", "square")],
        {},
        {"pixel_aspect_unverified": "warn"},
        id="pixel-rule-is-no-ratio",
    ),
    pytest.param([row("frame_rate_mode", "constant")], {}, {"frame_rate_mode": "pass"}, id="cfr"),
    pytest.param(
        [row("frame_rate_mode", "constant")],
        {"avg_frame_rate": Rate(59, 2)},
        {"frame_rate_mode": "fail"},
        id="vfr",
    ),
    pytest.param(
        [row("frame_rate_mode", "constant")],
        {"avg_frame_rate": NTSC},
        {"frame_rate_mode": "pass"},
        id="ntsc-is-constant",
    ),
    pytest.param(
        [row("frame_rate_mode", "constant")],
        {"r_frame_rate": Rate(1000, 1), "avg_frame_rate": Rate(999, 1)},
        {"frame_rate_mode": "pass"},
        id="a-tenth-of-a-percent-is-constant",
    ),
    pytest.param(
        [row("frame_rate_mode", "constant")],
        {"avg_frame_rate": None},
        {"frame_rate_mode_unknown": "warn"},
        id="no-average",
    ),
    pytest.param(
        [row("frame_rate_mode", "variable")], {}, {"nothing_to_check": "skip"}, id="vfr-ok"
    ),
    pytest.param([row("level_max", 4.2)], {}, {"level": "pass"}, id="level"),
    pytest.param([row("level_max", 4.2)], {"level": 42}, {"level": "pass"}, id="level-at-cap"),
    pytest.param([row("level_max", 4.2)], {"level": 52}, {"level": "fail"}, id="level-over"),
    pytest.param(
        [row("level_max", 4.2)], {"codec": "hevc", "level": 123}, {"level": "pass"}, id="hevc-level"
    ),
    pytest.param(
        [row("level_max", 4.2)],
        {"codec": "hevc", "level": 153},
        {"level": "fail"},
        id="hevc-level-over",
    ),
    pytest.param(
        [row("level_max", 4.2)], {"codec": "vp9"}, {"level_unknown": "warn"}, id="level-of-vp9"
    ),
    pytest.param(
        [row("level_max", 4.2)], {"level": None}, {"level_unknown": "warn"}, id="no-level"
    ),
    pytest.param([FPS], {}, {"fps": "pass"}, id="fps"),
    pytest.param([FPS], rate_changes(NTSC), {"fps": "pass"}, id="ntsc-counts-as-30"),
    pytest.param([FPS], rate_changes(Rate(24, 1)), {"fps": "fail"}, id="fps-low"),
    pytest.param([FPS], rate_changes(Rate(2995, 100)), {"fps": "fail"}, id="29.95-is-no-ntsc"),
    pytest.param(
        [FPS],
        {"avg_frame_rate": None, "r_frame_rate": Rate(24, 1)},
        {"fps": "fail"},
        id="fps-from-base-rate",
    ),
    pytest.param([FPS], rate_changes(None), {"fps_unknown": "warn"}, id="no-fps"),
    pytest.param(
        [row("fps_range", {"below": 30})], rate_changes(NTSC), {"fps": "pass"}, id="below-30"
    ),
    pytest.param(
        [row("fps_range", {"below": 30})], rate_changes(Rate(30, 1)), {"fps": "fail"}, id="not-30"
    ),
    pytest.param([row("size", {"width": 1080, "height": 1920})], {}, {"size": "pass"}, id="size"),
    pytest.param(
        [row("size", {"width": 1080, "height": 1920})],
        {"width": 720, "height": 1280},
        {"size": "fail"},
        id="size-other",
    ),
    pytest.param(
        [row("size", {"width": 1080, "height": 1920})],
        {"width": 1920, "height": 1080, "rotation": 90},
        {"size": "pass"},
        id="rotated-size",
    ),
    pytest.param(
        [row("size", {"width": 1080, "height": 1920})],
        {"width": None},
        {"size_unknown": "warn"},
        id="no-size",
    ),
    pytest.param(
        [row("size_min", {"width": 32, "height": 32})],
        {"width": None},
        {"size_unknown": "warn"},
        id="no-size-for-a-floor",
    ),
    pytest.param(
        [row("size_max", {"width": 1280, "height": 1024})],
        {"width": None},
        {"size_unknown": "warn"},
        id="no-size-for-a-cap",
    ),
    pytest.param(
        [row("size_max", {"width": 1280, "height": 1024})],
        {"width": 720, "height": 1280},
        {"size_max": "pass"},
        id="portrait-fits-a-landscape-cap",
    ),
    pytest.param(
        [row("size_max", {"width": 1280, "height": 1024})],
        {"width": 1280, "height": 720},
        {"size_max": "pass"},
        id="landscape-fits-a-landscape-cap",
    ),
    pytest.param(
        [row("size_max", {"width": 1280, "height": 1024})],
        {"width": 1024, "height": 1280},
        {"size_max": "pass"},
        id="both-sides-at-the-cap",
    ),
    pytest.param(
        [row("size_max", {"width": 1280, "height": 1024})],
        {"width": 1000, "height": 1400},
        {"size_max": "fail"},
        id="only-the-long-side-over",
    ),
    pytest.param(
        [row("size_max", {"width": 1280, "height": 1024})],
        {"width": 1100, "height": 1200},
        {"size_max": "fail"},
        id="only-the-short-side-over",
    ),
    pytest.param(
        [row("size_max", {"width": 1280, "height": 1024})],
        {},
        {"size_max": "fail"},
        id="size-over-cap",
    ),
    pytest.param(
        [row("size_min", {"width": 32, "height": 32})], {}, {"size_min": "pass"}, id="size-min"
    ),
    pytest.param(
        [row("size_min", {"width": 540, "height": 960})],
        {"width": 960, "height": 540},
        {"size_min": "pass"},
        id="landscape-meets-a-portrait-floor",
    ),
    pytest.param(
        [row("size_min", {"width": 540, "height": 960})],
        {"width": 720, "height": 480},
        {"size_min": "fail"},
        id="size-under-floor",
    ),
    pytest.param(
        [row("size_min", {"width": 960, "height": 540})],
        {"width": 600, "height": 1000},
        {"size_min": "pass"},
        id="portrait-meets-a-landscape-floor",
    ),
    pytest.param(
        [row("size_min", {"width": 540, "height": 960})],
        {"width": 500, "height": 1000},
        {"size_min": "fail"},
        id="only-the-short-side-under",
    ),
    pytest.param(
        [row("size_min", {"width": 540, "height": 960})],
        {"width": 600, "height": 900},
        {"size_min": "fail"},
        id="only-the-long-side-under",
    ),
    pytest.param([row("width_min", 600)], {}, {"width_min": "pass"}, id="width-min"),
    pytest.param(
        [row("width_min", 600)], {"width": 480, "height": 852}, {"width_min": "fail"}, id="narrow"
    ),
    pytest.param([row("width_max", 1080)], {}, {"width_max": "pass"}, id="width-max"),
    pytest.param(
        [row("width_max", 1080)], {"width": 1920, "height": 1080}, {"width_max": "fail"}, id="wide"
    ),
    pytest.param(
        [row("aspect_ratio_range", {"min": "9:16", "max": "16:9"})],
        {},
        {"aspect": "pass"},
        id="9x16",
    ),
    pytest.param(
        [row("aspect_ratio_range", {"max": "1:1"})],
        {"width": 1080, "height": 1080},
        {"aspect": "pass"},
        id="square-at-the-cap",
    ),
    pytest.param(
        [row("aspect_ratio_range", {"max": "1:1"})],
        {"width": 1920, "height": 1080},
        {"aspect": "fail"},
        id="landscape-over-the-cap",
    ),
    pytest.param(
        [row("aspect_ratio_range", {"max": "1:1"})],
        {"width": 1080, "height": 1080, "sample_aspect_ratio": Rate(4, 3)},
        {"aspect": "fail"},
        id="pixel-shape-counts",
    ),
    pytest.param(
        [row("aspect_ratio_range", {"max": "1:1"})],
        {"width": None},
        {"aspect_unknown": "warn"},
        id="no-aspect",
    ),
]


class TestVideo:
    @pytest.mark.parametrize(("rows", "changes", "expected"), VIDEO)
    def test_each_rule_decides(
        self, rows: Rows, changes: dict[str, object], expected: dict[str, str]
    ) -> None:
        assert verdicts(judged("video", *rows, on=picture(**changes))) == expected

    def test_a_file_without_a_picture_has_nothing_to_judge(self) -> None:
        result = judged("video", FPS, on=vd.measures(facts=vd.facts(video=None)))
        assert verdicts(result) == {"no_video": "fail"}

    def test_the_messages_say_what_is_wrong(self) -> None:
        rows = [FPS, row("size_max", {"width": 1280, "height": 1024}), row("level_max", 4.2)]
        result = judged("video", *rows, on=picture(level=52, **rate_changes(Rate(24, 1))))
        assert only(result, "fps").message == "frame rate 24 fps, wanted 30 to 60 fps"
        assert only(result, "size_max").message == (
            "size 1080x1920, wanted at most 1024x1280, either way round"
        )
        assert only(result, "level").message == "level 5.2, wanted up to 4.2"

    def test_a_variable_rate_names_both_rates(self) -> None:
        result = judged(
            "video", row("frame_rate_mode", "constant"), on=picture(avg_frame_rate=Rate(59, 2))
        )
        assert only(result, "frame_rate_mode").message == (
            "variable frame rate: r_frame_rate 30, avg_frame_rate 29.5"
        )


GAP_TWO = [row("keyframe_gap_s", 2)]
GOP = [
    pytest.param(GAP_TWO, (0.0, 2.0), 3.0, {"keyframe_gap": "pass"}, id="gap"),
    pytest.param(
        [row("keyframe_gap_s", 1.5)], (0.0, 2.0), 3.0, {"keyframe_gap": "fail"}, id="over"
    ),
    pytest.param(
        [row("keyframe_gap_s", 0.5)],
        (0.0, 0.51, 1.02),
        1.53,
        {"keyframe_gap": "pass"},
        id="half-a-frame-of-slack",
    ),
    pytest.param(
        [row("keyframe_gap_s", 0.5)],
        (0.0, 0.52, 1.04),
        1.56,
        {"keyframe_gap": "fail"},
        id="more-than-half-a-frame",
    ),
    pytest.param(
        [row("keyframe_gap_s", 5)],
        (0.0,),
        3.0,
        {"keyframe_gap": "pass"},
        id="clip-shorter-than-gap",
    ),
    pytest.param(GAP_TWO, (0.0,), 3.0, {"keyframe_gap": "fail"}, id="one-keyframe-in-3-s"),
    pytest.param(GAP_TWO, (), 3.0, {"keyframe_gap_unknown": "warn"}, id="no-keyframes"),
    pytest.param(GAP_TWO, (3.0,), 3.0, {"keyframe_gap_unknown": "warn"}, id="keyframe-at-the-end"),
]


class TestGop:
    @pytest.mark.parametrize(("rows", "keyframes", "duration", "expected"), GOP)
    def test_the_keyframe_gap_decides(
        self, rows: Rows, keyframes: tuple[float, ...], duration: float, expected: dict[str, str]
    ) -> None:
        facts = vd.facts_with({"duration_s": duration}, duration_s=duration)
        on = vd.measures(facts=facts, keyframes=keyframes)
        assert verdicts(judged("gop", *rows, on=on)) == expected

    @pytest.mark.parametrize(
        ("open_gop", "expected"),
        [
            (OpenGop(False, "x264 wrote open_gop=0"), {"closed_gop": "pass"}),
            (OpenGop(True, "x264 wrote open_gop=1"), {"closed_gop": "fail"}),
            (OpenGop(None, "no encoder settings in the stream"), {"closed_gop_unverified": "warn"}),
        ],
    )
    def test_a_closed_gop_is_proven_by_the_encoders_own_words(
        self, open_gop: OpenGop, expected: dict[str, str]
    ) -> None:
        result = judged("gop", row("closed_gop", True), on=vd.measures(open_gop=open_gop))
        assert verdicts(result) == expected

    @pytest.mark.parametrize(
        ("keyframes", "reason"),
        [((), "no keyframe found"), ((3.0,), "no stretch of the stream follows the keyframe")],
    )
    def test_a_gap_that_cannot_be_measured_says_why(
        self, keyframes: tuple[float, ...], reason: str
    ) -> None:
        on = vd.measures(keyframes=keyframes)
        result = judged("gop", *GAP_TWO, on=on)
        assert only(result, "keyframe_gap_unknown").message == (
            f"keyframe gap cannot be measured: {reason}"
        )

    def test_the_container_duration_ends_the_last_gap_when_the_picture_has_none(self) -> None:
        facts = vd.facts_with({"duration_s": None}, duration_s=3.0)
        result = judged("gop", *GAP_TWO, on=vd.measures(facts=facts, keyframes=(0.0,)))
        assert verdicts(result) == {"keyframe_gap": "fail"}

    @pytest.mark.parametrize(
        ("open_gop", "measured"),
        [
            (OpenGop(False, "x264 wrote open_gop=0"), (True, True)),
            (OpenGop(True, "x264 wrote open_gop=1"), (False, True)),
            (OpenGop(None, "no settings"), (None, True)),
        ],
    )
    def test_the_gop_finding_carries_what_was_found_and_wanted(
        self, open_gop: OpenGop, measured: tuple[bool | None, bool]
    ) -> None:
        result = judged("gop", row("closed_gop", True), on=vd.measures(open_gop=open_gop))
        found = result.findings[0]
        assert (found.measured, found.wanted) == measured

    def test_open_gops_that_are_allowed_ask_nothing(self) -> None:
        assert verdicts(judged("gop", row("closed_gop", False))) == {"nothing_to_check": "skip"}

    def test_the_messages_name_the_gap_and_the_evidence(self) -> None:
        rows = [row("keyframe_gap_s", 1.5), row("closed_gop", True)]
        open_gop = OpenGop(True, "x264 wrote open_gop=1")
        result = judged("gop", *rows, on=vd.measures(open_gop=open_gop))
        assert only(result, "keyframe_gap").message == (
            "largest keyframe gap 2 s, wanted up to 1.5 s"
        )
        assert only(result, "closed_gop").message == "open GOP (x264 wrote open_gop=1)"

    @pytest.mark.parametrize(
        ("what", "rows"),
        [("keyframes", [row("keyframe_gap_s", 2)]), ("open_gop", [row("closed_gop", True)])],
    )
    def test_a_measurement_that_cannot_be_made_fails_with_its_reason(
        self, what: str, rows: Rows
    ) -> None:
        result = judged("gop", *rows, on=vd.measures(**{what: vd.cannot("ffprobe failed")}))
        assert verdicts(result) == {f"{what}_unmeasurable": "fail"}


class TestKeyframeGaps:
    def test_gaps_are_taken_between_sorted_distinct_times(self) -> None:
        assert keyframe_gaps([8.0, 1.0, 1.0, 4.0], None) == [3.0, 4.0]

    def test_the_last_gap_runs_to_the_end_when_there_is_one_after_it(self) -> None:
        assert keyframe_gaps([0.0, 2.0], 5.0) == [2.0, 3.0]
        assert keyframe_gaps([0.0, 2.0], 2.0) == [2.0]
        assert keyframe_gaps([0.0, 2.0], 1.0) == [2.0]

    def test_no_keyframes_leave_no_gap_even_with_an_end(self) -> None:
        assert keyframe_gaps([], 5.0) == []


class TestColour:
    def test_matching_tags_pass(self) -> None:
        assert verdicts(judged("color", *COLOUR)) == {
            "color_range": "pass",
            "color_primaries": "pass",
            "color_matrix": "pass",
            "color_transfer": "pass",
        }

    def test_each_tag_is_read_from_its_own_property(self) -> None:
        changes = {
            "colour_range": "pc",
            "colour_primaries": "bt2020",
            "colour_space": "bt470bg",
            "colour_transfer": "smpte2084",
        }
        result = judged("color", *COLOUR, on=picture(**changes))
        assert set(verdicts(result).values()) == {"fail"}
        assert only(result, "color_matrix").message == "colour matrix bt470bg, wanted bt709"

    def test_a_missing_tag_fails_because_a_platform_would_guess(self) -> None:
        result = judged("color", COLOUR[0], on=picture(colour_range=None))
        assert verdicts(result) == {"color_range_unknown": "fail"}
        assert result.findings[0].message == "colour range is not reported, wanted tv"

    def test_a_file_without_a_picture_has_no_tags(self) -> None:
        result = judged("color", COLOUR[0], on=vd.measures(facts=vd.facts(video=None)))
        assert verdicts(result) == {"no_video": "fail"}
