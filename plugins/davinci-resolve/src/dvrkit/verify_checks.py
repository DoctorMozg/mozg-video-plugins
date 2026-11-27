"""The eight checks of the delivery gate: one file measured against the rows of one preset."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Sequence
from dataclasses import replace

from dvrkit.platform_specs import GATE_IDS, GateRule, PlatformPreset
from dvrkit.probe import AudioFacts, MediaFacts
from dvrkit.spec_fields import Range
from dvrkit.validate import require_number, require_text
from dvrkit.verify_model import CheckResult, Level, Measures, has_loudness, show
from dvrkit.verify_picture import color_rules, container_rules, gop_rules, video_rules
from dvrkit.verify_ruling import (
    Rule,
    Ruling,
    Slack,
    Subject,
    bytes_text,
    frame_rate_of,
    soften_warn_only,
)

LOG = logging.getLogger(__name__)

NOT_STATED = Rule("not_stated", "gate")
NOTHING_TO_CHECK = Rule("nothing_to_check", "gate")
# Stated limits that the gate's field lists leave out; they are checked when a preset states them.
EXTRA_FIELDS = {"video": ("chroma_subsampling", "width_min", "width_max")}
# AAC rate control lands a percent or two off its target, so the bit rate floor gets this slack.
BITRATE_SLACK = Slack(0.02, relative=True)
# The meter prints one decimal, so a reading on the edge of the window is not pushed out by noise.
LOUDNESS_SLACK = Slack(1e-6)
# A target the caller gives is judged with the preset's tolerance, else with the ±1 LU of EBU R128
# that the master recipe cites; UNTESTED as the line for a platform that states no loudness.
ASKED_TOLERANCE_LU = 1.0

AUDIO_CODEC = Rule("audio_codec", "audio codec", "audio_codecs")
AUDIO_PROFILE = Rule("audio_profile", "audio profile", "audio_profile")
AUDIO_RATE = Rule("audio_rate", "sample rate", "audio_sample_rates")
AUDIO_CHANNELS = Rule("audio_channels", "channels", "audio_channels")
AUDIO_BITRATE = Rule("audio_bitrate", "audio bit rate", "audio_bitrate_min", " kbps")
AV_SYNC = Rule("av_sync", "audio and video durations")
NO_AUDIO = Rule("no_audio", "audio")
DECODE = Rule("decode", "decode")
LOUDNESS = Rule("loudness", "integrated loudness", "loudness_target_lufs", " LUFS")
# No page states the caller's target, so only the tolerance row is cited.
ASKED_LOUDNESS = replace(LOUDNESS, field_name="loudness_tolerance_lu")
TRUE_PEAK = Rule("true_peak", "true peak", "true_peak_max_dbtp", " dBTP")
FILE_SIZE_MAX = Rule("file_size_max", "file size", "file_size_max", fmt=bytes_text)
FILE_SIZE_MIN = Rule("file_size_min", "file size", "file_size_min", fmt=bytes_text)
DURATION = Rule("duration", "duration", "duration_s", " s")

RuleSet = Callable[[Ruling], None]


def _sound(ruling: Ruling) -> tuple[MediaFacts, AudioFacts | None] | None:
    facts = ruling.facts()
    return None if facts is None else (facts, facts.audio)


def _bit_rate_rule(ruling: Ruling, audio: AudioFacts) -> None:
    floor = ruling.preset.audio_bitrate_floor()
    if floor is not None:
        found = None if audio.bit_rate is None else round(audio.bit_rate / 1000, 1)
        ruling.range_rule(AUDIO_BITRATE, found, Range(floor / 1000, None), BITRATE_SLACK)


def _sync_rule(ruling: Ruling, facts: MediaFacts, audio: AudioFacts) -> None:
    video = facts.video
    if video is None:
        return
    rate = frame_rate_of(video)
    wanted = "within one frame"
    if video.duration_s is None or audio.duration_s is None or not rate:
        message = "audio and video durations cannot be compared"
        ruling.warned(AV_SYNC.variant("unknown"), message, None, wanted)
        return
    gap = round(abs(video.duration_s - audio.duration_s), 3)
    message = f"audio and video durations differ by {show(gap)} s"
    if gap <= 1 / rate:
        ruling.passed(AV_SYNC, message, gap, wanted)
    else:
        one_frame = show(round(1 / rate, 3))
        ruling.failed(AV_SYNC, f"{message}, over one frame ({one_frame} s)", gap, wanted)


def audio_rules(ruling: Ruling) -> None:
    found = _sound(ruling)
    if found is None:
        return
    facts, audio = found
    if audio is None:
        ruling.failed(NO_AUDIO, "no audio stream")
        return
    preset = ruling.preset
    if (codecs := preset.audio_codecs()) is not None:
        ruling.one_of_rule(AUDIO_CODEC, audio.codec, codecs)
    if (profile := preset.text("audio_profile")) is not None:
        ruling.text_rule(AUDIO_PROFILE, audio.profile, profile)
    if (rates := preset.audio_sample_rates()) is not None:
        ruling.one_of_rule(AUDIO_RATE, audio.sample_rate, rates)
    if (counts := preset.audio_channels()) is not None:
        ruling.one_of_rule(AUDIO_CHANNELS, audio.channels, counts)
    _bit_rate_rule(ruling, audio)
    _sync_rule(ruling, facts, audio)


def decode_rules(ruling: Ruling) -> None:
    result = ruling.measure(ruling.measures.decode, "decode")
    if result is None:
        return
    if result.clean:
        ruling.passed(DECODE, "decodes without a message", 0, 0)
    elif result.complaint_count:
        first = "; ".join(result.complaints)
        message = f"ffmpeg printed {result.complaint_count} line(s), the first: {first}"
        ruling.failed(DECODE, message, result.complaint_count, 0)
    else:
        message = f"ffmpeg exited with status {result.exit_status}"
        ruling.failed(DECODE, message, result.exit_status, 0)


def _loudness_target_rule(ruling: Ruling, integrated: float, metered: bool) -> None:
    asked = ruling.subject.loudness_target
    tolerance = ruling.preset.loudness_tolerance()
    if asked is None:
        rule, target = LOUDNESS, ruling.preset.loudness_target()
    else:
        rule, target = ASKED_LOUDNESS, asked
        tolerance = ASKED_TOLERANCE_LU if tolerance is None else tolerance
    if target is None:
        return
    wanted = f"{show(target)} LUFS"
    if not metered:
        message = "no loudness reading: the audio is silent or shorter than 0.4 s"
        ruling.failed(
            rule.variant("silent"), f"{message} (meter floor -70 LUFS)", -math.inf, wanted
        )
    elif tolerance is None:
        message = f"integrated loudness {show(integrated)} LUFS, but no tolerance is stated"
        ruling.warned(rule.variant("tolerance_unknown"), message, integrated, wanted)
    else:
        window = Range(target - tolerance, target + tolerance)
        ruling.range_rule(rule, integrated, window, LOUDNESS_SLACK)


def _true_peak_rule(ruling: Ruling, peak: float) -> None:
    cap = ruling.preset.true_peak_cap()
    if cap is None:
        return
    if peak == -math.inf:
        wanted = f"up to {show(cap)} dBTP"
        ruling.passed(TRUE_PEAK.variant("silent"), "silent audio has no peak", peak, wanted)
    else:
        ruling.range_rule(TRUE_PEAK, peak, Range(None, cap))


def loudness_rules(ruling: Ruling) -> None:
    found = _sound(ruling)
    if found is None:
        return
    if found[1] is None:
        ruling.failed(NO_AUDIO, "no audio stream, so there is no loudness to measure")
        return
    reading = ruling.measure(ruling.measures.loudness, "loudness")
    if reading is None:
        return
    _loudness_target_rule(ruling, reading.integrated, has_loudness(reading))
    _true_peak_rule(ruling, reading.true_peak)


def size_rules(ruling: Ruling) -> None:
    facts = ruling.facts()
    if facts is None:
        return
    preset = ruling.preset
    if (cap := preset.byte_cap()) is not None:
        ruling.range_rule(FILE_SIZE_MAX, facts.size_bytes, Range(None, cap))
    if (floor := preset.number("file_size_min")) is not None:
        ruling.range_rule(FILE_SIZE_MIN, facts.size_bytes, Range(floor, None))
    if (allowed := preset.duration_range()) is not None:
        ruling.range_rule(DURATION, facts.duration_s, allowed)


CHECKS: dict[str, RuleSet] = {
    "container": container_rules,
    "video": video_rules,
    "gop": gop_rules,
    "color": color_rules,
    "audio": audio_rules,
    "decode": decode_rules,
    "loudness": loudness_rules,
    "size": size_rules,
}


class QualityGate:
    """Runs the eight checks of the gate on one measured file, against one platform's preset;
    a loudness target given here replaces the preset's."""

    def __init__(
        self,
        platform: str,
        preset: PlatformPreset,
        gate: Sequence[GateRule],
        measures: Measures,
        *,
        loudness_target: float | None = None,
    ) -> None:
        require_text(platform, "platform")
        if loudness_target is not None:
            loudness_target = require_number(loudness_target, "the loudness target")
        if not isinstance(preset, PlatformPreset):
            raise ValueError(f"preset must be a PlatformPreset, got {preset!r}")
        fields: dict[str, tuple[str, ...]] = {rule.id: rule.fields for rule in gate}
        missing = [gate_id for gate_id in GATE_IDS if gate_id not in fields]
        if missing:
            raise ValueError(f"the gate rules lack {', '.join(missing)}")
        self._subject = Subject(platform, preset, fields, measures, loudness_target)

    def run(self) -> tuple[CheckResult, ...]:
        """All eight results, in the gate's order."""
        return tuple(self.check(gate_id) for gate_id in GATE_IDS)

    def check(self, gate_id: str) -> CheckResult:
        """One check: unstated rules are left out, and a check left with none is skipped.
        A failure that only warn-only rows ask for is reported as a warning."""
        rules = CHECKS.get(gate_id)
        if rules is None:
            raise ValueError(f"gate_id must be one of {', '.join(GATE_IDS)}, got {gate_id!r}")
        subject = self._subject
        listed = (*subject.gate[gate_id], *EXTRA_FIELDS.get(gate_id, ()))
        fields = tuple(dict.fromkeys(listed))
        absent = subject.preset.absent(fields)
        if gate_id == "loudness" and subject.loudness_target is not None:
            # The caller's target is a stated rule, whatever the preset says of loudness.
            absent = tuple(name for name in absent if name != LOUDNESS.field_name)
        ruling = Ruling(subject, gate_id)
        if fields and len(absent) == len(fields):
            ruling.add(Level.SKIP, NOT_STATED, f"not stated for {subject.platform}")
        else:
            rules(ruling)
            soften_warn_only(ruling, rules, fields)
            if not ruling.findings:
                message = f"the rules stated for {subject.platform} ask nothing of this file"
                ruling.add(Level.SKIP, NOTHING_TO_CHECK, message)
        result = ruling.result(absent)
        LOG.info("check %s on %s: %s", gate_id, subject.platform, result.level.value)
        return result
