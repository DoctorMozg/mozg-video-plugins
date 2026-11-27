"""The ffmpeg words a delivery spec turns into: picture, colour tags, sound and container."""

from __future__ import annotations

import shlex

from dvrkit.deliver import DeliverySpec, gop_frames

# The native aac encoder puts this many samples of priming before the sound.
AAC_PRIMING_SAMPLES = 1024
# Without an edit list the priming delays the sound; cutting it from the input lines it up again.
PRIMING_TRIM = f"atrim=start_sample={AAC_PRIMING_SAMPLES},asetpts=PTS-STARTPTS"
# ffmpeg's options and ffprobe's output spell two transfers differently: gamma22 is read back as
# bt470m.
_FFMPEG_TRANSFER = {"bt470m": "gamma22", "bt470bg": "gamma28"}


# The spec validates every value as one plain word, so splitting the text never cuts a value apart.
def video_args(spec: DeliverySpec) -> list[str]:
    video = spec.video
    args = shlex.split(
        f"-c:v libx264 -preset {video.preset} -profile:v {video.profile} -pix_fmt {video.pix_fmt} "
        f"-b:v {video.bitrate} -maxrate {video.max_rate} -bufsize {video.buffer_size} "
        f"-fps_mode {video.fps_mode}"
    )
    if spec.level is not None:
        args += ["-level:v", spec.level]
    frames = gop_frames(spec)
    if frames is not None:
        # Two B-frames: the value the recipe without edit lists was measured with.
        args += ["-g", str(frames), "-keyint_min", str(frames), "-sc_threshold", "0", "-bf", "2"]
    if spec.closed_gop:
        # libx264 closes GOPs by default; saying so keeps open_gop=0 in the stream for the gate.
        args += ["-x264-params", "open-gop=none"]
    return args


def colour_args(spec: DeliverySpec) -> list[str]:
    colour = spec.colour
    transfer = _FFMPEG_TRANSFER.get(colour.transfer, colour.transfer)
    return shlex.split(
        f"-colorspace {colour.matrix} -color_primaries {colour.primaries} "
        f"-color_trc {transfer} -color_range {colour.range}"
    )


def audio_args(spec: DeliverySpec) -> list[str]:
    return shlex.split(
        f"-c:a aac -b:a {spec.audio_bitrate} -ar {spec.sample_rate} -ac {spec.channels}"
    )


def encode_filter(spec: DeliverySpec, audio_filter: str) -> str:
    return f"{audio_filter},{PRIMING_TRIM}" if spec.plain_container else audio_filter


def container_args(spec: DeliverySpec) -> list[str]:
    # Resolve's 01:00:00:00 start would ride along as a timecode data track nobody needs.
    if not spec.plain_container:
        return ["-movflags", "+faststart", "-write_tmcd", "0"]
    # Without the edit list the first B-frame starts below zero; the offset flag stores that.
    return shlex.split(
        "-movflags +faststart+negative_cts_offsets -use_editlist 0 -write_tmcd 0 "
        "-map_metadata -1 -map_chapters -1"
    )
