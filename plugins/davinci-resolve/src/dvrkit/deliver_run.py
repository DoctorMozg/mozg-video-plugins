"""Turns a ProRes master rendered by Resolve into an H.264/AAC file, a cover and a QC report.
The scripting API has no call for a limiter or a measured gain, so ffmpeg adds them."""

from __future__ import annotations

import logging
import shlex
import uuid
from collections.abc import Sequence
from pathlib import Path

from dvrkit.cli_io import place
from dvrkit.commands import (
    BytesRunner,
    Captured,
    CommandError,
    run_captured,
    run_with_closed_stdin,
)
from dvrkit.deliver import (
    DEFAULT_TIMEOUTS,
    VERTICAL_1080X1920_30,
    DeliveryError,
    DeliverySpec,
    Loudness,
    MasterFormatError,
    MediaFacts,
    Report,
    Timeouts,
    review_spec,
)
from dvrkit.deliver_args import audio_args, colour_args, container_args, encode_filter, video_args
from dvrkit.deliver_finish import choose_finish
from dvrkit.deliver_parse import PROBE_FIELDS, parse_ebur128, parse_probe
from dvrkit.deliver_qc import check, rates_differ
from dvrkit.validate import require_non_negative, require_number, require_text

LOG = logging.getLogger(__name__)

# Part of what ffmpeg 6.1.1 prints when a -map matches no stream, within the lines an error keeps.
_MAP_REFUSED = "for option 'map'"


def check_targets(*paths: Path) -> None:
    """Refuses a target that exists, even as a dangling link, or whose folder is missing."""
    for path in paths:
        if path.exists() or path.is_symlink():
            raise DeliveryError(f"refusing to overwrite existing file: {path}")
        if not path.parent.is_dir():
            raise DeliveryError(f"the folder of {path.name} does not exist: {path.parent}")


def _place_encoded(partial: Path, out: Path) -> None:
    # Another run may have finished first, and what it delivered must stay.
    try:
        place(partial, out)
    except FileExistsError as error:
        raise DeliveryError(f"refusing to overwrite existing file: {out}") from error
    except OSError as error:
        raise DeliveryError(f"cannot place the encoded file at {out}: {error}") from error


class Deliverer:
    """Delivers masters to one spec; `run` stands in for subprocess.run so tests need no ffmpeg."""

    def __init__(
        self,
        spec: DeliverySpec,
        run: BytesRunner = run_with_closed_stdin,
        timeouts: Timeouts = DEFAULT_TIMEOUTS,
    ) -> None:
        self.spec = spec
        self._run = run
        self._timeouts = timeouts

    def _execute(self, command: Sequence[str], timeout: float) -> Captured:
        LOG.debug("running %s", shlex.join(command))
        return run_captured(command, timeout, self._run)

    def probe(self, path: Path) -> MediaFacts:
        """What ffprobe reports about the first picture and the first sound of a file."""
        command = ["ffprobe", "-v", "error", "-show_entries", PROBE_FIELDS]
        output = self._execute([*command, "-of", "json", str(path)], self._timeouts.probe).stdout
        return parse_probe(output, path)

    def measure_loudness(self, path: Path, audio_filter: str | None = None) -> Loudness:
        """The EBU R128 loudness of the first sound, as it would be after an optional filter."""
        meter = "ebur128=peak=true:framelog=quiet"
        command = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(path)]
        command += ["-map", "0:a:0", "-af", f"{audio_filter},{meter}" if audio_filter else meter]
        try:
            done = self._execute([*command, "-f", "null", "-"], self._timeouts.loudness)
        except CommandError as error:
            # Only the last lines of ffmpeg's complaint reach the message, and "-map 0:a:0" is the
            # only map here: if it cannot be set, the file has no sound.
            if error.ran and _MAP_REFUSED in str(error):
                raise DeliveryError(
                    f"{path.name} has no audio stream, so there is no loudness to measure"
                ) from error
            raise
        return parse_ebur128(done.stderr)

    def encode(self, master: Path, out: Path, audio_filter: str) -> None:
        """Encodes the master to `out`, which must not exist and is never replaced.
        The audio filter is an ffmpeg chain; `anull` leaves the sound as it is."""
        require_text(audio_filter, "audio filter")
        check_targets(out)
        # A name of its own, so a failed or parallel encode never leaves or shares a half file.
        partial = out.with_name(f"{out.name}.{uuid.uuid4().hex}.part")
        command = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-i", str(master)]
        command += ["-map", "0:v:0", "-map", "0:a:0", *video_args(self.spec)]
        command += colour_args(self.spec)
        command += ["-af", encode_filter(self.spec, audio_filter), *audio_args(self.spec)]
        command += [*container_args(self.spec), "-f", "mp4", str(partial)]
        try:
            self._execute(command, self._timeouts.encode)
            _place_encoded(partial, out)
        finally:
            partial.unlink(missing_ok=True)

    def grab_cover(self, master: Path, at: float, out: Path) -> None:
        """Writes one frame of the master, `at` seconds in, as an image that must not exist yet."""
        at = require_non_negative(at, "cover time")
        check_targets(out)
        colour = self.spec.colour
        # Matrix and range are named explicitly: an untagged still would be decoded with the SD
        # matrix and shift the colours.
        convert = (
            f"scale=in_color_matrix={colour.matrix}:in_range={colour.range}:out_range=pc,"
            "format=rgb24"
        )
        command = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-ss", f"{at:.3f}", "-i", str(master)]
        # A film named with a percent sign must not be read as a frame-number pattern.
        command += ["-map", "0:v:0", "-frames:v", "1", "-update", "1", "-vf", convert, str(out)]
        self._execute(command, self._timeouts.cover)
        # A time past the last frame, which starts before the file's end, gets exit 0 and no file.
        if not out.is_file():
            raise DeliveryError(
                f"ffmpeg wrote no cover for {at:.3f} s of {master.name}: pick an earlier time"
            )

    def require_master(self, path: Path, facts: MediaFacts | None = None) -> MediaFacts:
        """The facts of a master that has the size, rate and sound this spec delivers.
        Facts the caller probed already are judged as they are; the file is not probed again."""
        if facts is not None and not isinstance(facts, MediaFacts):
            raise ValueError(f"facts must be MediaFacts, got {facts!r}")
        if not path.is_file():
            raise DeliveryError(f"master not found: {path}")
        spec = self.spec
        facts = self.probe(path) if facts is None else facts
        wrong_size = (facts.width, facts.height) != (spec.width, spec.height)
        if wrong_size or rates_differ(facts.fps, spec.fps):
            raise MasterFormatError(
                f"master is {facts.width}x{facts.height} at {facts.fps:.2f} fps, "
                f"expected {spec.width}x{spec.height} at {spec.fps:g}: "
                "check the timeline and render settings in Resolve"
            )
        # The encode forces these values, so a master that differs would be converted silently.
        if (facts.sample_rate, facts.channels) != (spec.sample_rate, spec.channels):
            raise MasterFormatError(
                f"master sound is {facts.sample_rate} Hz with {facts.channels} channels, "
                f"expected {spec.sample_rate} Hz with {spec.channels}: "
                "check the audio render settings in Resolve"
            )
        return facts

    def deliver(
        self,
        master: Path,
        out: Path,
        cover: Path,
        cover_at: float | None = None,
        *,
        facts: MediaFacts | None = None,
    ) -> Report:
        """Writes the cover, encodes the master to `out` and returns the QC report.
        `facts` are the master's, when the caller has probed it already: it is not probed again."""
        at = require_number(self.spec.cover_at if cover_at is None else cover_at, "cover time")
        if out.resolve() == cover.resolve():
            raise ValueError(f"the video and its cover must be different files, got {out} for both")
        LOG.info("delivering %s as %s", master, out)
        master_facts = self.require_master(master, facts)
        check_targets(out, cover)
        if not 0 <= at < master_facts.duration:
            raise DeliveryError(
                f"cover time {at} s is outside the master's {master_facts.duration:.2f} s"
            )
        master_loudness = self.measure_loudness(master)
        LOG.info(
            "master: %.1f LUFS, true peak %.1f dBTP",
            master_loudness.integrated,
            master_loudness.true_peak,
        )
        finish = choose_finish(self.spec, master, master_loudness, self.measure_loudness)
        # A time past the last frame passes the check above; failing here leaves no unchecked MP4.
        self.grab_cover(master, at, cover)
        self.encode(master, out, finish.chain)
        LOG.info("encoded %s", out)
        delivered = self.probe(out)
        loudness = self.measure_loudness(out)
        problems = check(self.spec, delivered, loudness, master_facts)
        LOG.info("QC found %d problem(s)", len(problems))
        return Report(
            spec=self.spec,
            master=master_facts,
            master_loudness=master_loudness,
            finish=finish,
            delivered=delivered,
            delivered_loudness=loudness,
            size_bytes=out.stat().st_size,
            cover=cover,
            problems=problems,
        )


class ReviewDeliverer:
    """The review profile: the spec is read off the master, so any size and rate is delivered."""

    def __init__(
        self, run: BytesRunner = run_with_closed_stdin, timeouts: Timeouts = DEFAULT_TIMEOUTS
    ) -> None:
        self._run = run
        self._timeouts = timeouts

    def deliver(
        self, master: Path, out: Path, cover: Path, cover_at: float | None = None
    ) -> Report:
        if not master.is_file():
            raise DeliveryError(f"master not found: {master}")
        # Probing needs no spec; the preset only lends the deliverer its programs and limits.
        facts = Deliverer(VERTICAL_1080X1920_30, self._run, self._timeouts).probe(master)
        spec = review_spec(facts)
        LOG.info("review profile: %dx%d at %.3f fps", spec.width, spec.height, spec.fps)
        deliverer = Deliverer(spec, self._run, self._timeouts)
        return deliverer.deliver(master, out, cover, cover_at, facts=facts)
