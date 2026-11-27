"""The gate rules about the file's structure and its picture: container, video, gop and color."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from itertools import pairwise

from dvrkit.mp4_boxes import Mp4Layout, Track
from dvrkit.probe import MediaFacts, Rate, VideoFacts
from dvrkit.spec_fields import Range, Size
from dvrkit.verify_model import Level, show
from dvrkit.verify_ruling import Rule, Ruling, Slack, frame_rate_of

MAX_STRUCTURE_FINDINGS = 3
# NTSC rates run 0.1% under their nominal number, so 29.97 counts as 30 and 59.94 as 60.
NTSC_SLACK = Slack(0.001, relative=True)
EXACT_SLACK = Slack(1e-6, relative=True)
# A keyframe gap is counted in frames, so the cap gets half a frame: 15 frames at 29.97 fit 0.5 s.
GAP_SLACK_FRAMES = 0.5
# An aspect ratio is a quotient; this absorbs the rounding of the bound a page printed.
RATIO_SLACK = Slack(1e-6)
INTERLACED = frozenset({"tt", "bb", "tb", "bt"})
CHROMA_OF_PIX_FMT = (
    ("yuv420", "4:2:0"),
    ("yuvj420", "4:2:0"),
    ("yuv422", "4:2:2"),
    ("yuv444", "4:4:4"),
)
# ffprobe prints the level of H.264 as 10 times the level and the level of HEVC as 30 times.
LEVEL_SCALE = {"h264": 10, "hevc": 30}

STRUCTURE = Rule("structure", "structure")
FORMAT = Rule("format", "format", "container_formats")
FASTSTART = Rule("faststart", "moov position", "moov_first")
EDIT_LIST = Rule("edit_list", "edit list", "edit_lists_allowed")
TRACKS = Rule("tracks", "tracks", "extra_tracks_allowed")
MARKERS = Rule("markers", "markers")
CODEC = Rule("codec", "codec", "video_codecs")
PROFILE = Rule("profile", "profile", "video_profile")
PIX_FMT = Rule("pix_fmt", "pixel format", "pix_fmt")
CHROMA = Rule("chroma", "chroma subsampling", "chroma_subsampling")
SCAN = Rule("scan", "scan type", "scan_type")
PIXEL_ASPECT = Rule("pixel_aspect", "pixel aspect ratio", "pixel_aspect_ratio")
FRAME_RATE_MODE = Rule("frame_rate_mode", "frame rate mode", "frame_rate_mode")
LEVEL = Rule("level", "level", "level_max")
FPS = Rule("fps", "frame rate", "fps_range", " fps")
SIZE = Rule("size", "size", "size")
SIZE_MIN = Rule("size_min", "size", "size_min")
SIZE_MAX = Rule("size_max", "size", "size_max")
WIDTH_MIN = Rule("width_min", "width", "width_min", " px")
WIDTH_MAX = Rule("width_max", "width", "width_max", " px")
ASPECT = Rule("aspect", "aspect ratio", "aspect_ratio_range")
KEYFRAME_GAP = Rule("keyframe_gap", "largest keyframe gap", "keyframe_gap_s", " s")
CLOSED_GOP = Rule("closed_gop", "closed GOP", "closed_gop")
COLOUR_RULES = (
    ("color_range", Rule("color_range", "colour range", "color_range"), "colour_range"),
    (
        "color_primaries",
        Rule("color_primaries", "colour primaries", "color_primaries"),
        "colour_primaries",
    ),
    ("color_matrix", Rule("color_matrix", "colour matrix", "color_matrix"), "colour_space"),
    (
        "color_transfer",
        Rule("color_transfer", "colour transfer", "color_transfer"),
        "colour_transfer",
    ),
)


def chroma_of(pix_fmt: str) -> str | None:
    """The chroma subsampling a pixel format name stands for, None for one this does not know."""
    name = pix_fmt.lower()
    return next((chroma for prefix, chroma in CHROMA_OF_PIX_FMT if name.startswith(prefix)), None)


def keyframe_gaps(keyframes: Sequence[float], end: float | None) -> list[float]:
    """The distances between keyframes; the last one runs to `end` when that is known."""
    times = sorted(set(keyframes))
    gaps = [later - earlier for earlier, later in pairwise(times)]
    if times and end is not None and end > times[-1]:
        gaps.append(end - times[-1])
    return gaps


def _tracks_text(layout: Mp4Layout) -> str:
    return ", ".join(track.kind for track in layout.tracks) or "none"


def _edits_text(track: Track) -> str:
    entries = sum(len(edits) for edits in track.edit_lists)
    starts = ", ".join(show(edits[0].media_time) for edits in track.edit_lists if edits)
    return f"{track.kind} track: {entries} entry(ies), media time {starts or '-'}"


def _structure_rules(ruling: Ruling, layout: Mp4Layout) -> None:
    for problem in layout.problems[:MAX_STRUCTURE_FINDINGS]:
        ruling.failed(STRUCTURE.variant(problem.code), problem.message, problem.code, "sound")
    hidden = len(layout.problems) - MAX_STRUCTURE_FINDINGS
    if hidden > 0:
        ruling.failed(STRUCTURE.variant("more"), f"and {hidden} more structure problem(s)", hidden)


def _format_rule(ruling: Ruling, layout: Mp4Layout) -> None:
    allowed = ruling.preset.container_formats()
    if allowed is None:
        return
    family, wanted = layout.family, " or ".join(allowed)
    if family is None:
        shown = "no ftyp box" if layout.major_brand is None else f"brand {layout.major_brand!r}"
        message = f"{shown} does not say mp4 or mov, wanted {wanted}"
        ruling.warned(FORMAT.variant("unknown"), message, layout.major_brand, wanted)
    elif family in allowed:
        brand = f" (brand {layout.major_brand})" if layout.major_brand else ""
        ruling.passed(FORMAT, f"format {family}{brand}", family, wanted)
    else:
        ruling.failed(FORMAT, f"format {family}, wanted {wanted}", family, wanted)


def _faststart_rule(ruling: Ruling, layout: Mp4Layout) -> None:
    if ruling.preset.moov_first() is not True:
        return
    if layout.moov_first is True:
        ruling.passed(FASTSTART, "moov before mdat", True, True)
    elif layout.moov_first is False:
        message = f"moov at byte {layout.moov_offset} after mdat at byte {layout.mdat_offset}"
        ruling.failed(FASTSTART, f"{message} (no faststart)", False, True)
    else:
        missing = "moov" if layout.moov_offset is None else "mdat"
        ruling.failed(FASTSTART, f"no {missing} box, so the order is unknown", None, True)


def _edit_list_rule(ruling: Ruling, layout: Mp4Layout) -> None:
    if ruling.preset.edit_lists_allowed() is not False:
        return
    count = layout.edit_list_count
    if count == 0:
        ruling.passed(EDIT_LIST, "no edit list", 0, 0)
        return
    where = "; ".join(_edits_text(track) for track in layout.tracks if track.edit_list_count)
    ruling.failed(EDIT_LIST, f"{count} edit list(s): {where}", count, 0)


def _tracks_rule(ruling: Ruling, layout: Mp4Layout) -> None:
    if ruling.preset.flag("extra_tracks_allowed") is not False:
        return
    kinds, wanted = tuple(track.kind for track in layout.tracks), ("video", "audio")
    if Counter(kinds) == Counter(wanted):
        ruling.passed(TRACKS, f"{len(kinds)} tracks: {_tracks_text(layout)}", kinds, wanted)
    else:
        message = f"{len(kinds)} track(s): {_tracks_text(layout)}; wanted one video and one audio"
        ruling.failed(TRACKS, message, kinds, wanted)


def _markers_note(ruling: Ruling, layout: Mp4Layout) -> None:
    parts = []
    if layout.uuid_boxes:
        holders = ", ".join(sorted({box.parent for box in layout.uuid_boxes}))
        parts.append(f"{len(layout.uuid_boxes)} uuid box(es) in {holders}")
    if layout.metadata_keys:
        parts.append(f"metadata keys {', '.join(layout.metadata_keys)}")
    if parts:
        ruling.passed(MARKERS, "; ".join(parts), layout.metadata_keys)


def container_rules(ruling: Ruling) -> None:
    layout = ruling.measure(ruling.measures.layout, "layout")
    if layout is None:
        return
    _structure_rules(ruling, layout)
    if not layout.top_boxes:
        return
    _format_rule(ruling, layout)
    _faststart_rule(ruling, layout)
    _edit_list_rule(ruling, layout)
    _tracks_rule(ruling, layout)
    _markers_note(ruling, layout)


def _codec_rule(ruling: Ruling, video: VideoFacts) -> None:
    allowed = ruling.preset.video_codecs()
    if allowed is not None:
        ruling.one_of_rule(CODEC, video.codec, allowed)


def _profile_rule(ruling: Ruling, video: VideoFacts) -> None:
    wanted = ruling.preset.text("video_profile")
    if wanted is not None:
        ruling.text_rule(PROFILE, video.profile, wanted)


def _pixel_format_rules(ruling: Ruling, video: VideoFacts) -> None:
    wanted = ruling.preset.text("pix_fmt")
    if wanted is not None:
        ruling.text_rule(PIX_FMT, video.pix_fmt, wanted)
    chroma = ruling.preset.text("chroma_subsampling")
    if chroma is not None:
        found = None if video.pix_fmt is None else chroma_of(video.pix_fmt)
        ruling.text_rule(CHROMA, found, chroma)


def _scan_rule(ruling: Ruling, video: VideoFacts) -> None:
    wanted = ruling.preset.text("scan_type")
    if wanted is not None:
        order = video.field_order
        found = None if order is None else "interlaced" if order in INTERLACED else order
        ruling.text_rule(SCAN, found, wanted)


def _square_pixels_rule(ruling: Ruling, video: VideoFacts) -> None:
    text = ruling.preset.text("pixel_aspect_ratio")
    if text is None:
        return
    wanted = Rate.parse(text)
    if wanted is None:
        message = f"pixel aspect ratio {text!r} is not a ratio, so it cannot be compared"
        ruling.warned(PIXEL_ASPECT.variant("unverified"), message, None, text)
        return
    shape = video.sample_aspect_ratio
    found = None if shape is None else f"{shape.num}:{shape.den}"
    ruling.text_rule(PIXEL_ASPECT, found, f"{wanted.num}:{wanted.den}")


def _constant_rate_rule(ruling: Ruling, video: VideoFacts) -> None:
    if ruling.preset.text("frame_rate_mode") != "constant":
        return
    base, average = video.r_frame_rate, video.avg_frame_rate
    wanted = "r_frame_rate equal to avg_frame_rate"
    if base is None or average is None:
        ruling.unknown(FRAME_RATE_MODE, wanted)
        return
    rate = round(average.value, 3)
    if abs(base.value - average.value) <= base.value * NTSC_SLACK.amount:
        ruling.passed(FRAME_RATE_MODE, f"constant {show(rate)} fps", rate, wanted)
    else:
        message = f"variable frame rate: r_frame_rate {show(round(base.value, 3))}, "
        ruling.failed(FRAME_RATE_MODE, f"{message}avg_frame_rate {show(rate)}", rate, wanted)


def _level_rule(ruling: Ruling, video: VideoFacts) -> None:
    cap = ruling.preset.level_cap()
    if cap is None:
        return
    scale = LEVEL_SCALE.get(video.codec or "")
    if video.level is None or scale is None:
        message = f"level of {video.codec or 'the stream'} cannot be compared with {show(cap)}"
        ruling.warned(LEVEL.variant("unknown"), message, video.level, f"up to {show(cap)}")
    else:
        ruling.range_rule(LEVEL, video.level / scale, Range(None, cap))


def _frame_rate_rule(ruling: Ruling, video: VideoFacts) -> None:
    allowed = ruling.preset.fps_range()
    if allowed is not None:
        rate = frame_rate_of(video)
        # A single stated rate is exact: 29.97 is a post pass at the wrong rate, not 30.
        slack = EXACT_SLACK if allowed.low == allowed.high else NTSC_SLACK
        ruling.range_rule(FPS, None if rate is None else round(rate, 3), allowed, slack)


def _size_text(width: int, height: int) -> str:
    return f"{width}x{height}"


def _exact_size_rule(ruling: Ruling, shown: tuple[int, int], wanted: Size | None) -> None:
    if wanted is None:
        return
    expected = _size_text(wanted.width, wanted.height)
    ruling.compare(SIZE, shown == (wanted.width, wanted.height), _size_text(*shown), expected)


def _min_size_rule(ruling: Ruling, shown: tuple[int, int], bound: Size | None) -> None:
    if bound is None:
        return
    short, long = sorted(shown)
    edge_short, edge_long = sorted((bound.width, bound.height))
    wanted = f"at least {_size_text(edge_short, edge_long)}, either way round"
    holds = short >= edge_short and long >= edge_long
    ruling.compare(SIZE_MIN, holds, _size_text(*shown), wanted)


def _max_size_rule(ruling: Ruling, shown: tuple[int, int], bound: Size | None) -> None:
    if bound is None:
        return
    short, long = sorted(shown)
    edge_short, edge_long = sorted((bound.width, bound.height))
    wanted = f"at most {_size_text(edge_short, edge_long)}, either way round"
    holds = short <= edge_short and long <= edge_long
    ruling.compare(SIZE_MAX, holds, _size_text(*shown), wanted)


def _width_rules(ruling: Ruling, width: int) -> None:
    narrowest, widest = ruling.preset.number("width_min"), ruling.preset.number("width_max")
    if narrowest is not None:
        ruling.range_rule(WIDTH_MIN, width, Range(narrowest, None))
    if widest is not None:
        ruling.range_rule(WIDTH_MAX, width, Range(None, widest))


def _size_rules(ruling: Ruling, video: VideoFacts) -> None:
    preset, shown = ruling.preset, video.display_size
    exact, smallest, largest = preset.exact_size(), preset.min_size(), preset.max_size()
    if shown is None:
        if exact or smallest or largest:
            ruling.unknown(SIZE, "the stated size")
        return
    _exact_size_rule(ruling, shown, exact)
    _min_size_rule(ruling, shown, smallest)
    _max_size_rule(ruling, shown, largest)
    _width_rules(ruling, shown[0])


def _aspect_rule(ruling: Ruling, video: VideoFacts) -> None:
    allowed = ruling.preset.aspect_range()
    if allowed is not None:
        shape = video.display_aspect
        ruling.range_rule(
            ASPECT, None if shape is None else shape[0] / shape[1], allowed, RATIO_SLACK
        )


def video_rules(ruling: Ruling) -> None:
    video = ruling.picture()
    if video is None:
        return
    _codec_rule(ruling, video)
    _profile_rule(ruling, video)
    _pixel_format_rules(ruling, video)
    _scan_rule(ruling, video)
    _square_pixels_rule(ruling, video)
    _constant_rate_rule(ruling, video)
    _level_rule(ruling, video)
    _frame_rate_rule(ruling, video)
    _size_rules(ruling, video)
    _aspect_rule(ruling, video)


def _stream_end(facts: MediaFacts) -> float | None:
    video = facts.video
    return video.duration_s if video and video.duration_s else facts.duration_s


def _half_frame(facts: MediaFacts) -> float:
    rate = frame_rate_of(facts.video) if facts.video else None
    return GAP_SLACK_FRAMES / rate if rate else 0.0


def _keyframe_gap_rule(ruling: Ruling) -> None:
    cap = ruling.preset.keyframe_gap_s()
    if cap is None:
        return
    facts = ruling.facts()
    keyframes = ruling.measure(ruling.measures.keyframes, "keyframes")
    if facts is None or keyframes is None:
        return
    gaps = keyframe_gaps(keyframes, _stream_end(facts))
    if gaps:
        largest = round(max(gaps), 3)
        ruling.range_rule(KEYFRAME_GAP, largest, Range(None, cap), Slack(_half_frame(facts)))
        return
    reason = (
        "no keyframe found" if not keyframes else "no stretch of the stream follows the keyframe"
    )
    message = f"keyframe gap cannot be measured: {reason}"
    ruling.warned(KEYFRAME_GAP.variant("unknown"), message, None, f"up to {show(cap)} s")


def _closed_gop_rule(ruling: Ruling) -> None:
    if ruling.preset.closed_gop() is not True:
        return
    gop = ruling.measure(ruling.measures.open_gop, "open_gop")
    if gop is None:
        return
    if gop.open is False:
        ruling.passed(CLOSED_GOP, f"closed GOP ({gop.evidence})", True, True)
    elif gop.open is True:
        ruling.failed(CLOSED_GOP, f"open GOP ({gop.evidence})", False, True)
    else:
        message = f"closed GOP cannot be verified: {gop.evidence}"
        ruling.warned(CLOSED_GOP.variant("unverified"), message, None, True)


def gop_rules(ruling: Ruling) -> None:
    _keyframe_gap_rule(ruling)
    _closed_gop_rule(ruling)


def color_rules(ruling: Ruling) -> None:
    video = ruling.picture()
    if video is None:
        return
    for field_name, rule, attribute in COLOUR_RULES:
        wanted = ruling.preset.text(field_name)
        if wanted is not None:
            ruling.text_rule(rule, getattr(video, attribute), wanted, Level.FAIL)
