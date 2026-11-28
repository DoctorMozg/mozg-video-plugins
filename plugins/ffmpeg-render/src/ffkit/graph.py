"""Compiles a render plan into ffmpeg's filtergraph text and the inputs it reads. Pure: a plan
goes in, text comes out, and nothing is run or read from disk.

Every source is normalised first, so that the pieces can be joined: a constant frame rate, one
time base, the timeline's size with square pixels, bt709 limited range as the colour matrix of the
frames, 48 kHz stereo float sound, and silence made for a take that has none."""

from __future__ import annotations

import functools
from dataclasses import dataclass
from fractions import Fraction

from ffkit.compose import GraphicOverlay
from ffkit.effects import AppliedEffect, expand, seconds_text, sfx_source
from ffkit.grade import LUMA, Grade
from ffkit.layout import Span
from ffkit.plan import AudioPart, Captions, Overlay, Piece, Punch, RenderPlan
from ffkit.probe import MediaFacts
from ffkit.reframe_path import Reframe, crop_filter
from ffkit.texture import (
    Texture,
    glow_chains,
    grain_filter,
    letterbox_filters,
    vignette_filter,
)
from ffkit.timecode import rate_text
from ffkit.titles import drawtext, escape_option

# Source matrices as the scale filter names them; a take that states none is read as bt709, which
# is what the untagged outputs of the generators are.
MATRICES = {"bt709": "bt709", "bt470bg": "bt601", "smpte170m": "bt601", "bt2020nc": "bt2020"}
DEFAULT_MATRIX = "bt709"
# The names zscale uses for what ffprobe reports about a high dynamic range source.
ZSCALE_PRIMARIES = {"bt2020": "2020", "bt709": "709"}
ZSCALE_MATRICES = {"bt2020nc": "2020_ncl", "bt2020c": "2020_cl", "bt709": "709"}
SCALE_FLAGS = "bicubic+accurate_rnd"
GRADE_FLAGS = "bicubic+accurate_rnd+full_chroma_int"
SOUND_FORMAT = "aformat=sample_fmts=fltp:channel_layouts=stereo"
# The dip of a ducked stem, after the recipe of the Resolve route's duck-bed.
DUCK_DEPTH_DB = 8.0
DUCK_ATTACK_S = 0.15
DUCK_RELEASE_S = 0.35
# A read of this many frames beyond the stretch, so that a seek landing late leaves it whole.
READ_MARGIN_FRAMES = 2
# Samples of a gain step in the ramp that silences the take sound under an own insert.
RAMP_BLOCK = 64
# Where the first loudness trial puts the limiter under the peak target: the AAC encode of the
# review file overshoots the PCM peak by 0.1 to 2.4 dB (measured on synthetic voices and one phone
# reel), erratically, so the fit starts here and corrects from what an encoded trial measures.
AAC_HEADROOM_DB = 1.5
# The last limiter of a plan that does not normalise, as a level in dBFS (0.98 of full scale).
FINAL_CEILING_DB = -0.1755
# The picture is held this many code values inside the legal range (16 to 235 luma, 16 to 240
# chroma) before the encode: the codec rings on hard edges such as caption text and would put
# 0.1 to 0.4 % of the pixels outside it (measured on one phone reel), and nothing after the
# encoder can clamp. Three values is invisible and brings that under 0.05 %.
RANGE_MARGIN = 3
# An extra second on a generated layer, so that it never ends before its shot.
LAYER_PAD_S = 1.0


@dataclass(frozen=True)
class InputSpec:
    """One `-i`, with the options that go before it."""

    path: str
    options: tuple[str, ...] = ()

    def argv(self) -> list[str]:
        return [*self.options, "-i", self.path]


@dataclass(frozen=True)
class Graph:
    inputs: tuple[InputSpec, ...]
    script: str
    # The picture and the sound, each split in two: one for the master, one for the review file.
    videos: tuple[str, str] = ("[vmaster]", "[vreview]")
    audios: tuple[str, str] = ("[amaster]", "[areview]")
    # The mix before any gain, only in a graph that is run to find the gain (no fit yet).
    mix: str | None = None


def limiter_limit(ceiling_db: float) -> float:
    """The `limit` of alimiter for a ceiling in dBFS, inside the 0.0625 to 1 it accepts."""
    return min(1.0, max(0.0625, 10 ** (ceiling_db / 20)))


def timebase_text(rate: Fraction) -> str:
    return f"{rate.denominator}/{rate.numerator}"


def _decimal(value: float) -> str:
    return f"{value:.6f}"


def _matrix(facts: MediaFacts) -> str:
    return MATRICES.get(facts.color_space or "", DEFAULT_MATRIX)


def _range(facts: MediaFacts) -> str:
    full = facts.color_range in ("pc", "jpeg") or (facts.pix_fmt or "").startswith("yuvj")
    return "pc" if full else "tv"


class _Compiler:
    def __init__(self, plan: RenderPlan, graphics: tuple[GraphicOverlay, ...] = ()) -> None:
        self._plan = plan
        self._graphics = graphics
        self._inputs: list[InputSpec] = []
        self._chains: list[str] = []
        # The input each piece was added as, by the identity of the piece.
        self._numbers: dict[int, int] = {}

    def seconds(self, frames: int) -> float:
        return float(frames / self._plan.rate)

    def _add_input(self, path: object, *options: str) -> int:
        self._inputs.append(InputSpec(str(path), options))
        return len(self._inputs) - 1

    @staticmethod
    def _tonemap(facts: MediaFacts) -> list[str]:
        """HLG or PQ to SDR bt709: linear light, gamut to bt709, a highlight roll-off, then the
        bt709 curve, matrix and limited range. The source's own tags are stated, not trusted."""
        assert facts.color_transfer is not None
        source = (
            f"zscale=tin={facts.color_transfer}"
            f":pin={ZSCALE_PRIMARIES.get(facts.color_primaries or '', '2020')}"
            f":min={ZSCALE_MATRICES.get(facts.color_space or '', '2020_ncl')}"
            f":rin={'full' if _range(facts) == 'pc' else 'limited'}:t=linear:npl=100"
        )
        return [
            source,
            "format=gbrpf32le",
            "zscale=p=709",
            "tonemap=tonemap=hable:desat=0",
            "zscale=t=709:m=709:r=limited:dither=error_diffusion",
            "format=yuv420p",
        ]

    def _fit(self, facts: MediaFacts) -> str:
        plan = self._plan
        width, height = plan.width, plan.height
        scale = (
            f"in_color_matrix={_matrix(facts)}:in_range={_range(facts)}"
            f":out_color_matrix=bt709:out_range=tv:flags={SCALE_FLAGS}"
        )
        if facts.is_hdr:
            # Geometry first, in the source's own colour; the conversion follows on the smaller
            # picture and is the only step that changes colour.
            scale = f"flags={SCALE_FLAGS}"
        if plan.fit == "fill":
            steps = [
                f"scale={width}:{height}:force_original_aspect_ratio=increase:{scale}",
                f"crop={width}:{height}",
            ]
        elif plan.fit == "fit":
            steps = [
                f"scale={width}:{height}:force_original_aspect_ratio=decrease:{scale}",
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black",
            ]
        else:
            steps = [
                f"scale=iw:ih:{scale}",
                f"pad=w='max(iw,{width})':h='max(ih,{height})':x='(ow-iw)/2':y='(oh-ih)/2'",
                f"crop={width}:{height}",
            ]
        if facts.is_hdr:
            steps += self._tonemap(facts)
        return ",".join([*steps, "setsar=1"])

    @staticmethod
    def _grade_filters(grade: Grade) -> list[str]:
        filters = [
            f"lut3d=file={escape_option(str(cube))}:interp=tetrahedral" for cube in grade.cubes
        ]
        cdl = grade.cdl
        if cdl is None:
            return filters
        channels = zip("rgb", cdl.slope, cdl.offset, cdl.power, strict=True)
        curve = ":".join(
            f"{name}='maxval*pow(clip(val/maxval*{slope:g}+{offset:g}\\,0\\,1)\\,{power:g})'"
            for name, slope, offset, power in channels
        )
        filters.append(f"lutrgb={curve}")
        if cdl.saturation != 1.0:
            keep, sat = 1 - cdl.saturation, cdl.saturation
            rows = [
                tuple(
                    keep * weight + (sat if column == row else 0)
                    for column, weight in enumerate(LUMA)
                )
                for row in range(3)
            ]
            names = ("rr", "rg", "rb", "gr", "gg", "gb", "br", "bg", "bb")
            values = [value for row in rows for value in row]
            filters.append(
                "colorchannelmixer="
                + ":".join(f"{n}={v:.6f}" for n, v in zip(names, values, strict=True))
            )
        return filters

    def _graded(
        self, head: list[str], filters: list[str], texture: Texture | None, uid: str
    ) -> list[str]:
        """The chain that grades `head` in 16-bit RGB, textures it, and returns it to bt709
        limited range 4:2:0, with the grain last because `noise` is only right at 8 bit. The chain
        returned goes on from there; a glow is split off into chains added on the way."""
        to_rgb = (
            f"scale=in_color_matrix=bt709:in_range=tv:out_range=pc:flags={GRADE_FLAGS},"
            "format=gbrp16le"
        )
        back = f"scale=out_color_matrix=bt709:out_range=tv:flags={GRADE_FLAGS},format=yuv420p"
        rgb = [to_rgb, *filters]
        shaping: list[str] = []
        grain: list[str] = []
        if texture:
            if texture.vignette:
                shaping.append(vignette_filter(texture.vignette))
            if texture.letterbox:
                shaping += letterbox_filters(texture.letterbox)
            if texture.grain:
                grain.append(grain_filter(texture.grain))
        glows = bool(texture and texture.glows)
        if grain and not (filters or shaping or glows):
            # Only grain: the picture stays in 8-bit YUV rather than making a round trip.
            return [*head, *grain]
        tail = [*shaping, back, *grain]
        if texture and glows:
            self._chains.append(f"{','.join([*head, *rgb])}[{uid}a]")
            glow, last = glow_chains(uid, f"[{uid}a]", texture, self._plan.width, self._plan.height)
            self._chains += glow
            return [f"{last}{tail[0]}", *tail[1:]]
        return [*head, *rgb, *tail]

    def _rgb_in(self) -> str:
        return (
            f"scale=in_color_matrix=bt709:in_range=tv:out_range=pc:flags={GRADE_FLAGS},format=gbrp"
        )

    def _rgb_out(self) -> str:
        return f"scale=out_color_matrix=bt709:out_range=tv:flags={GRADE_FLAGS},format=yuv420p"

    def _template_values(
        self, piece: Piece, applied: AppliedEffect, lead: int, trail: int
    ) -> dict[str, object]:
        """What the templates of a shot effect may name, for a piece read with `lead` frames
        before and `trail` after its window."""
        plan = self._plan
        total = lead + piece.frames + trail
        values: dict[str, object] = dict(applied.params)
        values.update(
            W=plan.width,
            H=plan.height,
            FPS=rate_text(plan.rate),
            FRAMES=piece.frames,
            LEAD=lead,
            EXT=total,
            DUR=self.seconds(total),
            T0=self.seconds(lead),
            LAYER_S=self.seconds(total) + LAYER_PAD_S,
            RGB_IN=self._rgb_in(),
            RGB_OUT=self._rgb_out(),
        )
        if "at" in applied.params:
            held = lead + int(applied.params["at"] * float(plan.rate)) + 1
            values["AT_FRAME"] = min(held, total)
            values["REST_S"] = self.seconds(total - min(held, total))
        return values

    def _shot_effects(
        self, chain: list[str], piece: Piece, label: str, lead: int, trail: int
    ) -> list[str]:
        """The chain with the filters of the piece's shot effects on its end; a layer effect
        closes the chain it is on and starts the next."""
        for number, applied in enumerate(
            each for each in piece.effects if each.effect.video or each.effect.layer
        ):
            effect = applied.effect
            where = f"effect {effect.effect_id}"
            values = self._template_values(piece, applied, lead, trail)
            chain += [expand(template, values, where) for template in effect.video]
            layer = effect.layer
            if layer is None:
                continue
            mid = f"{label}_e{number}"
            filters = [expand(each, values, where) for each in layer.chain]
            if layer.source == "self":
                chain += [self._rgb_in(), "split=2"]
                self._chains.append(f"{','.join(chain)}[{mid}m][{mid}s]")
                self._chains.append(f"[{mid}s]{','.join(filters)}[{mid}l]")
            else:
                self._chains.append(f"{','.join([*chain, self._rgb_in()])}[{mid}m]")
                source = expand(layer.source, values, where)
                self._chains.append(f"{','.join([source, *filters])}[{mid}l]")
            opacity = applied.params[layer.opacity]
            blend = f"all_mode={layer.mode}:all_opacity={seconds_text(opacity)}:shortest=1"
            chain = [f"[{mid}m][{mid}l]blend={blend}", self._rgb_out()]
        return chain

    def _segments(self, piece: Piece) -> list[tuple[float, float]]:
        """The segments of the piece's retime as (seconds of source, speed): each plays for its
        share of the piece's length, so `speed` times that much source is read."""
        applied = next(each for each in piece.effects if each.retime)
        total = sum(share for share, _ in applied.retime)
        out = self.seconds(piece.frames)
        return [(share / total * out * speed, speed) for share, speed in applied.retime]

    def _source_span(self, piece: Piece) -> float:
        return sum(source for source, _ in self._segments(piece))

    def _retimed_picture(self, chain: list[str], piece: Piece, label: str) -> list[str]:
        """The chain split at the retime's segments, each cut from the source and sped, then
        joined and set to the timeline's frame rate again."""
        segments = self._segments(piece)
        count = len(segments)
        outputs = "".join(f"[{label}_r{i}]" for i in range(count))
        self._chains.append(f"{','.join([*chain, f'split={count}'])}{outputs}")
        cursor = 0.0
        for index, (source, speed) in enumerate(segments):
            cut = f"trim=start={_decimal(cursor)}:end={_decimal(cursor + source)}"
            self._chains.append(
                f"[{label}_r{index}]{cut},setpts=(PTS-STARTPTS)/{speed:.6f}[{label}_s{index}]"
            )
            cursor += source
        joined = "".join(f"[{label}_s{i}]" for i in range(count))
        return [f"{joined}concat=n={count}:v=1:a=0", f"fps={rate_text(self._plan.rate)}"]

    def _reframed(
        self, chain: list[str], reframe: Reframe, label: str, window: tuple[float, float]
    ) -> list[str]:
        """The chain with the crop of `reframe` on its end. `window` is the source time the stream
        starts at and how long it is read; a stretch that crosses the start of a crop shot is cut
        there and each part cropped by its own shot, then joined."""
        seek, reading = window
        parts = reframe.split(seek, seek + reading)
        if len(parts) == 1:
            return [*chain, crop_filter(parts[0][0], seek)]
        outputs = "".join(f"[{label}_c{i}]" for i in range(len(parts)))
        self._chains.append(f"{','.join([*chain, f'split={len(parts)}'])}{outputs}")
        for index, (shot, low, high) in enumerate(parts):
            cut = f"trim=start={_decimal(low - seek)}:end={_decimal(high - seek)}"
            crop = crop_filter(shot, low)
            self._chains.append(
                f"[{label}_c{index}]{cut},setpts=PTS-STARTPTS,{crop}[{label}_k{index}]"
            )
        joined = "".join(f"[{label}_k{i}]" for i in range(len(parts)))
        return [f"{joined}concat=n={len(parts)}:v=1:a=0"]

    @staticmethod
    def _punch(punch: Punch) -> str:
        """The crop of a punch-in, its window centred on the point and held inside the frame."""
        zoom = f"{punch.zoom:.6f}"

        def corner(at: float, size: str) -> str:
            return f"clip({at:.6f}*{size}-{size}/{zoom}/2\\,0\\,{size}-{size}/{zoom})"

        return f"crop=iw/{zoom}:ih/{zoom}:x='{corner(punch.cx, 'iw')}':y='{corner(punch.cy, 'ih')}'"

    def _picture(self, piece: Piece, label: str, lead: int = 0, trail: int = 0) -> None:
        """The chain from a piece's source to exactly its frames in the timeline's format, with
        `lead` frames more before the window and `trail` after it for a transition."""
        plan = self._plan
        rate = rate_text(plan.rate)
        frames = lead + piece.frames + trail
        size = f"{plan.width}x{plan.height}"
        span = _decimal(self.seconds(frames + READ_MARGIN_FRAMES))
        hold = f"tpad=stop_mode=clone:stop_duration={_decimal(self.seconds(frames))}"
        exact = f"trim=end_frame={frames},setpts=PTS-STARTPTS"
        tail = [f"settb={timebase_text(plan.rate)}", "setsar=1"]
        if piece.kind in ("black", "title"):
            source = f"color=c=black:s={size}:r={rate}:d={span}"
            drawn = [drawtext(line, plan.font) for line in piece.lines]
            chain = [source, *drawn, exact, *tail, "format=yuv420p"]
            self._chains.append(f"{','.join(chain)}[{label}]")
            return
        assert piece.source is not None
        facts = piece.source
        if piece.kind == "still":
            number = self._add_input(facts.path, "-loop", "1", "-framerate", rate, "-t", span)
            head = ["setpts=PTS-STARTPTS", f"fps={rate}"]
        else:
            reading = self.seconds(2 if piece.freeze else frames + READ_MARGIN_FRAMES)
            seek = piece.seek_s - lead / float(plan.rate)
            if piece.retimed:
                reading = self._source_span(piece) + self.seconds(READ_MARGIN_FRAMES)
            number = self._add_input(facts.path, "-ss", _decimal(seek), "-t", _decimal(reading))
            head = ["setpts=PTS-STARTPTS", f"fps={rate}"]
            if piece.freeze:
                head.append("trim=end_frame=1")
        chain = [f"[{number}:v:0]" + ",".join(head)]
        if piece.reframe is not None and piece.kind == "take":
            chain = self._reframed(chain, piece.reframe, label, (seek, reading))
        if piece.punch is not None and piece.kind == "take":
            chain.append(self._punch(piece.punch))
        chain.append(self._fit(facts))
        if piece.retimed:
            chain = self._retimed_picture(chain, piece, label)
        chain += [hold, exact, *tail]
        if piece.grade is not None:
            grade = piece.grade
            chain = self._graded(chain, self._grade_filters(grade), grade.texture, f"g{label}")
        chain.append("format=yuv420p")
        if piece.effects:
            chain = self._shot_effects(chain, piece, label, lead, trail)
            chain += [exact, "format=yuv420p"]
        self._chains.append(f"{','.join(chain)}[{label}]")
        self._numbers[id(piece)] = number

    def _fade_samples(self) -> int:
        return round(self._plan.cut_fade_s * self._plan.audio_rate)

    def _cut_fades_of(self, seconds: float, samples: int) -> list[str]:
        size = min(round(seconds * self._plan.audio_rate), samples // 2)
        if not size:
            return []
        return [f"afade=t=in:ss=0:ns={size}", f"afade=t=out:ss={samples - size}:ns={size}"]

    def _cut_fades(
        self, samples: int, fade_in: bool, fade_out: bool, out_s: float = 0.0
    ) -> list[str]:
        """Short fades that bring the sound of a take to zero at a hard cut, so the cut cannot
        click; each fade is half the sound at most. `out_s` lengthens the fade out."""
        size = min(self._fade_samples(), samples // 2)
        long = min(round(out_s * self._plan.audio_rate), samples // 2) if out_s else size
        fades = []
        if size and fade_in:
            fades.append(f"afade=t=in:ss=0:ns={size}")
        if long and fade_out:
            fades.append(f"afade=t=out:ss={samples - long}:ns={long}")
        return fades

    def _sound_of(
        self,
        piece: Piece,
        number: int,
        start: int,
        frames: int,
        label: str,
        fades: tuple[bool, bool] = (False, False),
    ) -> None:
        """The own sound of a piece as `frames` of the timeline from `start`, read from input,
        faded in and out when the cut before or after it is a hard one."""
        samples = self._plan.sample(start + frames) - self._plan.sample(start)
        rate = self._plan.audio_rate
        if piece.retimed:
            self._retimed_sound(piece, number, samples, label)
            return
        chain = [
            f"[{number}:a:0]aresample={rate}",
            SOUND_FORMAT,
            "asetpts=PTS-STARTPTS",
            *self._plan.voice_filters,
            *self._take_gain(piece),
            f"apad=whole_len={samples}",
            f"atrim=end_sample={samples}",
            "asetpts=PTS-STARTPTS",
            *self._cut_fades(samples, *fades, out_s=0.0 if piece.audio_tail else piece.end_fade_s),
        ]
        self._chains.append(f"{','.join(chain)}[{label}]")

    @staticmethod
    def _take_gain(piece: Piece) -> list[str]:
        return [f"volume={piece.sound_gain_db:g}dB"] if piece.sound_gain_db else []

    @staticmethod
    def _tempo(speed: float) -> str:
        """atempo takes 0.5 to 100 in one step: a slower speed is chained."""
        steps = []
        while speed < 0.5:
            steps.append("atempo=0.5")
            speed /= 0.5
        steps.append(f"atempo={speed:.6f}")
        return ",".join(steps)

    def _retimed_sound(self, piece: Piece, number: int, samples: int, label: str) -> None:
        """The own sound of a retimed piece: each segment cut from the source and sped to match
        its picture, then joined to the length of the piece."""
        segments = self._segments(piece)
        count = len(segments)
        rate = self._plan.audio_rate
        outputs = "".join(f"[{label}_r{i}]" for i in range(count))
        head = f"[{number}:a:0]aresample={rate},{SOUND_FORMAT},asetpts=PTS-STARTPTS,asplit={count}"
        self._chains.append(head + outputs)
        cursor = 0.0
        for index, (source, speed) in enumerate(segments):
            cut = f"atrim=start={_decimal(cursor)}:end={_decimal(cursor + source)}"
            self._chains.append(
                f"[{label}_r{index}]{cut},asetpts=PTS-STARTPTS,{self._tempo(speed)}[{label}_s{index}]"
            )
            cursor += source
        joined = "".join(f"[{label}_s{i}]" for i in range(count))
        tail = f"apad=whole_len={samples},atrim=end_sample={samples},asetpts=PTS-STARTPTS"
        gain = "".join(f",{each}" for each in self._take_gain(piece))
        self._chains.append(f"{joined}concat=n={count}:v=0:a=1{gain},{tail}[{label}]")

    def _silence(self, frames: int, start: int, label: str) -> None:
        samples = self._plan.sample(start + frames) - self._plan.sample(start)
        rate = self._plan.audio_rate
        self._chains.append(
            f"anullsrc=r={rate}:cl=stereo,atrim=end_sample={samples},asetpts=PTS-STARTPTS,"
            f"{SOUND_FORMAT}[{label}]"
        )

    def _windows(self, spans: tuple[Span, ...]) -> str:
        rate = self._plan.rate
        return "+".join(
            f"between(t\\,{_decimal(float(s.start / rate))}\\,{_decimal(float(s.end / rate))})"
            for s in spans
        )

    def _duck(self, dips: tuple[Span, ...]) -> str:
        rate = self._plan.rate
        parts = []
        for span in dips:
            first, last = float(span.start / rate), float(span.end / rate)
            parts.append(
                f"clip(cos(PI*clip((t-{last:.6f})/{DUCK_RELEASE_S},0,1))/2"
                f"-cos(PI*clip((t-{first - DUCK_ATTACK_S:.6f})/{DUCK_ATTACK_S},0,1))/2,0,1)"
            )
        depth = functools.reduce(lambda done, dip: f"max({done},{dip})", parts)
        floor = 10 ** (-DUCK_DEPTH_DB / 20)
        expression = f"1-{1 - floor:.6f}*{depth}"
        # Commas inside the expression are escaped for the filter parser.
        return f"asetnsamples=n=256:p=0,volume=volume='{expression}':eval=frame"

    def _lead_trail(self, index: int) -> tuple[int, int]:
        """Frames a piece plays before and after its window, inside the transitions at its
        two ends."""
        pieces = self._plan.pieces
        joint = pieces[index].joint
        following = pieces[index + 1].joint if index + 1 < len(pieces) else None
        return (joint.head if joint else 0, following.tail if following else 0)

    def _cut_ramp(self, spans: tuple[Span, ...]) -> str:
        """The take sound's gain under an own insert: down over the fade before the insert, off
        for its span and up over the fade after it."""
        rate = self._plan.rate
        fade = self._plan.cut_fade_s
        parts = []
        for span in spans:
            first, last = float(span.start / rate), float(span.end / rate)
            parts.append(
                f"clip((t-{first - fade:.6f})/{fade:.6f},0,1)-clip((t-{last:.6f})/{fade:.6f},0,1)"
            )
        depth = functools.reduce(lambda done, dip: f"max({done},{dip})", parts)
        return f"asetnsamples=n={RAMP_BLOCK}:p=0,volume=volume='1-clip({depth},0,1)':eval=frame"

    def _main_line(self) -> tuple[str, str]:
        plan = self._plan
        pieces = plan.pieces
        for index, piece in enumerate(pieces):
            lead, trail = self._lead_trail(index)
            self._picture(piece, f"v{index}", lead, trail)
            number = self._numbers.get(id(piece))
            start, frames = piece.start - lead, lead + piece.frames + trail
            if piece.sound == "own" and number is not None:
                hard_in = index > 0 and piece.joint is None
                hard_out = index + 1 < len(pieces) and pieces[index + 1].joint is None
                self._sound_of(piece, number, start, frames, f"a{index}", (hard_in, hard_out))
            else:
                self._silence(frames, start, f"a{index}")
        runs: list[list[int]] = []
        for index, piece in enumerate(pieces):
            if piece.joint is None or not runs:
                runs.append([])
            runs[-1].append(index)
        names = [self._join(number, run) for number, run in enumerate(runs)]
        pairs = "".join(f"[{video}][{audio}]" for video, audio in names)
        self._chains.append(f"{pairs}concat=n={len(runs)}:v=1:a=1[vbase][takes]")
        sound = "[takes]"
        if plan.cut_sound:
            if plan.cut_fade_s > 0:
                self._chains.append(f"[takes]{self._cut_ramp(plan.cut_sound)}[cut]")
            else:
                self._chains.append(
                    f"[takes]volume=volume=0:enable='{self._windows(plan.cut_sound)}'[cut]"
                )
            sound = "[cut]"
        return "[vbase]", sound

    def _join(self, number: int, run: list[int]) -> tuple[str, str]:
        """The labels of one run of pieces joined by transitions: xfade for the pictures and
        acrossfade for the sound, over the same frames; a run of one piece is the piece."""
        plan = self._plan
        if len(run) == 1:
            return f"v{run[0]}", f"a{run[0]}"
        video, audio = f"v{run[0]}", f"a{run[0]}"
        length = sum(self._lead_trail(run[0])) + plan.pieces[run[0]].frames
        for step, index in enumerate(run[1:], 1):
            piece = plan.pieces[index]
            joint = piece.joint
            assert joint is not None
            effect = joint.applied.effect
            begin = self.seconds(length - joint.frames)
            post = [
                expand(
                    template,
                    {
                        **joint.applied.params,
                        "T0": begin,
                        "T1": begin + self.seconds(joint.frames),
                    },
                    f"effect {effect.effect_id}",
                )
                for template in effect.video_post
            ]
            fade = (
                f"xfade=transition={effect.transition}:duration={_decimal(self.seconds(joint.frames))}"
                f":offset={_decimal(begin)}"
            )
            if effect.expr is not None:
                written = expand(effect.expr, joint.applied.params, f"effect {effect.effect_id}")
                fade += f":expr='{written}'"
            into = f"x{number}_{step}"
            self._chains.append(f"[{video}][v{index}]{','.join([fade, *post])}[{into}]")
            overlap = plan.sample(piece.start + joint.tail) - plan.sample(piece.start - joint.head)
            mixed = f"y{number}_{step}"
            self._chains.append(
                f"[{audio}][a{index}]acrossfade=d={overlap / plan.audio_rate:.8f}"
                f":c1=qsin:c2=qsin[{mixed}]"
            )
            video, audio = into, mixed
            length += sum(self._lead_trail(index)) + piece.frames - joint.frames
        first, last = plan.pieces[run[0]], plan.pieces[run[-1]]
        samples = plan.sample(last.end) - plan.sample(first.start)
        exact = f"apad=whole_len={samples},atrim=end_sample={samples},asetpts=PTS-STARTPTS"
        self._chains.append(f"[{audio}]{exact}[ya{number}]")
        return video, f"ya{number}"

    def _edge_sounds(self) -> list[str]:
        """The voice of a piece read past its window: before the picture for a J cut, after it for
        an L cut, laid on the timeline over the neighbour whose own sound steps aside there."""
        plan = self._plan
        rate = float(plan.rate)
        labels: list[str] = []
        for index, piece in enumerate(plan.pieces):
            assert piece.source is not None or not (piece.audio_lead or piece.audio_tail)
            if piece.audio_lead:
                start = piece.start - piece.audio_lead
                seek = piece.seek_s - piece.audio_lead / rate
                labels.append(self._edge_sound(piece, f"jl{index}", start, piece.audio_lead, seek))
            if piece.audio_tail:
                seek = piece.seek_s + piece.frames / rate
                labels.append(
                    self._edge_sound(
                        piece, f"lt{index}", piece.end, piece.audio_tail, seek, piece.end_fade_s
                    )
                )
        return labels

    def _edge_sound(
        self, piece: Piece, label: str, start: int, frames: int, seek_s: float, out_s: float = 0.0
    ) -> str:
        plan = self._plan
        assert piece.source is not None
        number = self._add_input(
            piece.source.path,
            "-ss",
            _decimal(max(seek_s, 0.0)),
            "-t",
            _decimal(self.seconds(frames + READ_MARGIN_FRAMES)),
        )
        samples = plan.sample(start + frames) - plan.sample(start)
        chain = [
            f"[{number}:a:0]aresample={plan.audio_rate}",
            SOUND_FORMAT,
            "asetpts=PTS-STARTPTS",
            *plan.voice_filters,
            f"apad=whole_len={samples}",
            f"atrim=end_sample={samples}",
            "asetpts=PTS-STARTPTS",
            *self._cut_fades(samples, True, True, out_s=out_s),
            f"adelay=delays={plan.sample(start)}S:all=1",
        ]
        self._chains.append(f"{','.join(chain)}[{label}]")
        return f"[{label}]"

    def _effect_sounds(self) -> list[str]:
        """Sounds the effects bring: a whoosh ahead of a whip, a hit on a shot, each placed on
        the timeline by its lead."""
        plan = self._plan
        labels: list[str] = []
        for index, piece in enumerate(plan.pieces):
            uses = [(each, piece.start) for each in piece.effects if each.effect.sound]
            if piece.joint is not None and piece.joint.applied.effect.sound:
                uses.append((piece.joint.applied, piece.start - piece.joint.head))
            for applied, frame in uses:
                spec = applied.effect.sound
                assert spec is not None
                at = max(0, plan.sample(frame) - round(spec.lead_s * plan.audio_rate))
                label = f"fx{index}_{len(labels)}"
                source = sfx_source(spec.sfx, spec.duration_s, plan.audio_rate)
                gain = f"volume={spec.gain_db:g}dB"
                delay = f"adelay=delays={at}S:all=1"
                self._chains.append(f"{source},{SOUND_FORMAT},{gain},{delay}[{label}]")
                labels.append(f"[{label}]")
        return labels

    def _overlays(self, video: str) -> tuple[str, list[str]]:
        plan = self._plan
        labels: list[str] = []
        rate = plan.rate
        for index, overlay in enumerate(plan.overlays):
            piece = overlay.piece
            self._picture(piece, f"o{index}")
            start = _decimal(float(piece.start / rate))
            end = _decimal(float(piece.end / rate))
            self._chains.append(
                f"[o{index}]setpts=PTS-STARTPTS+{start}/TB,format=yuv420p[os{index}]"
            )
            self._chains.append(
                f"{video}[os{index}]overlay=eof_action=pass:repeatlast=0:"
                f"enable='between(t\\,{start}\\,{end})':format=yuv420[ov{index}]"
            )
            video = f"[ov{index}]"
            labels += self._overlay_sound(index, overlay)
        return video, labels

    @staticmethod
    def _graphic_scale(graphic: GraphicOverlay, matrix: str) -> str:
        """The scale of a graphic's own chain, into its box when it has one, keeping alpha."""
        flags = f"flags={SCALE_FLAGS}"
        if graphic.w is None or graphic.h is None:
            return f"{matrix}:{flags},format=yuva444p"
        box = f"{graphic.w}:{graphic.h}"
        aspect = {"contain": "decrease", "cover": "increase"}.get(graphic.fit)
        keep = f":force_original_aspect_ratio={aspect}" if aspect else ""
        scaled = f"{matrix.replace('scale=', f'scale={box}{keep}:', 1)}:{flags},format=yuva444p"
        if graphic.fit == "contain":
            return f"{scaled},pad={box}:(ow-iw)/2:(oh-ih)/2:color=black@0"
        if graphic.fit == "cover":
            return f"{scaled},crop={box}"
        return scaled

    def _graphic_overlays(self, video: str) -> str:
        """Graphics with alpha over the picture, blended in bt709 4:4:4 with straight alpha (what
        a browser screenshot holds), and back to 4:2:0. The matrices are named at each step. The
        chroma is repeated going up and averaged coming down, which gives back every pixel that
        no graphic touched exactly."""
        if not self._graphics:
            return video
        rate = rate_text(self._plan.rate)
        matrix = "scale=in_color_matrix=bt709:in_range=tv:out_color_matrix=bt709:out_range=tv"
        self._chains.append(f"{video}{matrix}:flags=neighbor,format=yuv444p[gbase]")
        current = "[gbase]"
        for index, graphic in enumerate(self._graphics):
            options = ("-c:v", "libvpx-vp9") if graphic.path.suffix == ".webm" else ()
            number = self._add_input(graphic.path, *options)
            start = _decimal(graphic.start_s)
            self._chains.append(
                f"[{number}:v:0]fps={rate},setpts=PTS-STARTPTS+{start}/TB,"
                f"{self._graphic_scale(graphic, matrix)}[gf{index}]"
            )
            window = f"gte(t\\,{start})"
            if graphic.duration_s is not None:
                end = _decimal(graphic.start_s + graphic.duration_s)
                window = f"between(t\\,{start}\\,{end})"
            self._chains.append(
                f"{current}[gf{index}]overlay=x={graphic.x}:y={graphic.y}:eof_action=pass:"
                f"repeatlast=0:enable='{window}':format=yuv444:alpha=straight[gv{index}]"
            )
            current = f"[gv{index}]"
        self._chains.append(f"{current}{matrix}:flags=area,format=yuv420p[vgfx]")
        return "[vgfx]"

    def _overlay_sound(self, index: int, overlay: Overlay) -> list[str]:
        plan = self._plan
        number = self._numbers.get(id(overlay.piece))
        labels: list[str] = []
        if number is None:
            return labels
        for step, span in enumerate(overlay.audible):
            into = plan.sample(span.start) - plan.sample(overlay.piece.start)
            length = plan.sample(span.end) - plan.sample(span.start)
            label = f"is{index}_{step}"
            chain = [
                f"[{number}:a:0]aresample={plan.audio_rate}",
                SOUND_FORMAT,
                "asetpts=PTS-STARTPTS",
                f"atrim=start_sample={into}:end_sample={into + length}",
                "asetpts=PTS-STARTPTS",
                *self._cut_fades(length, True, True),
                f"adelay=delays={plan.sample(span.start)}S:all=1",
            ]
            self._chains.append(f"{','.join(chain)}[{label}]")
            labels.append(f"[{label}]")
        return labels

    def _part(self, index: int, part: AudioPart) -> str:
        plan = self._plan
        samples = plan.sample(part.start + part.frames) - plan.sample(part.start)
        reading = self.seconds(part.frames + READ_MARGIN_FRAMES)
        # A looped part is read to the end of its file: the loop needs all of it to repeat.
        reads: tuple[str, ...] = ("-ss", _decimal(part.seek_s))
        if not part.loop_s:
            reads += ("-t", _decimal(reading))
        number = self._add_input(part.source.path, *reads)
        chain = [
            f"[{number}:a:0]aresample={plan.audio_rate}",
            SOUND_FORMAT,
            "asetpts=PTS-STARTPTS",
            *part.filters,
            *self._window_of(part, samples),
        ]
        if part.gain_db:
            chain.append(f"volume={part.gain_db:g}dB")
        chain += self._cut_fades_of(part.fade_s, samples)
        chain += self._stem_fades(part, samples)
        chain.append(f"adelay=delays={plan.sample(part.start)}S:all=1")
        if part.dips:
            chain.append(self._duck(part.dips))
        label = f"p{index}"
        self._chains.append(f"{','.join(chain)}[{label}]")
        return f"[{label}]"

    def _window_of(self, part: AudioPart, samples: int) -> list[str]:
        """Cuts the `samples` of a run from its file, repeating the file first for a loop."""
        if not part.loop_s:
            return [f"atrim=end_sample={samples}"]
        rate = self._plan.audio_rate
        size, into = round(part.loop_s * rate), round(part.into_s * rate)
        return [
            f"atrim=end_sample={size}",
            "asetpts=PTS-STARTPTS",
            f"aloop=loop=-1:size={size}:start=0",
            f"atrim=start_sample={into}:end_sample={into + samples}",
            "asetpts=PTS-STARTPTS",
        ]

    def _stem_fades(self, part: AudioPart, samples: int) -> list[str]:
        rate = self._plan.audio_rate
        fades = []
        if size := min(round(part.fade_in_s * rate), samples):
            fades.append(f"afade=t=in:ss=0:ns={size}")
        if size := min(round(part.fade_out_s * rate), samples):
            fades.append(f"afade=t=out:ss={samples - size}:ns={size}")
        return fades

    def _fade_out_picture(self, video: str) -> str:
        plan = self._plan
        frames = round(plan.fade_out_s * float(plan.rate))
        if not frames:
            return video
        first = plan.length - frames
        self._chains.append(f"{video}fade=t=out:start_frame={first}:nb_frames={frames}[vfade]")
        return "[vfade]"

    def _captions(self, video: str) -> str:
        video = self._burn(video, self._plan.captions, "vcap")
        return self._burn(video, self._plan.titles, "vtit")

    def _burn(self, video: str, burned: Captions | None, label: str) -> str:
        if burned is None:
            return video
        option = f"filename={escape_option(str(burned.file))}"
        if burned.fonts_dir is not None:
            option += f":fontsdir={escape_option(str(burned.fonts_dir))}"
        # Complex shaping forms Devanagari conjuncts, which `subtitles` (simple shaping) never did.
        self._chains.append(f"{video}format=yuv420p,ass={option}:shaping=complex[{label}]")
        return f"[{label}]"

    @staticmethod
    def _limiter(ceiling_db: float) -> str:
        return f"alimiter=limit={limiter_limit(ceiling_db):.4g}:level=disabled:latency=1"

    def _fade_out_sound(self, sound: str) -> str:
        plan = self._plan
        if not plan.fade_out_s:
            return sound
        start = self.seconds(plan.length) - plan.fade_out_s
        fade = f"afade=t=out:st={_decimal(start)}:d={_decimal(plan.fade_out_s)}"
        self._chains.append(f"{sound}{fade}[sfade]")
        return "[sfade]"

    def _finish_sound(self, sound: str) -> str | None:
        """Ends the sound chain at [amaster] and [areview] after the fade out, the gain and the
        limiter of the loudness goal; returns the label of the ungained mix when the graph is
        there to measure it."""
        goal = self._plan.loudnorm
        sound = self._fade_out_sound(sound)
        gain, mix = "", None
        ceiling_db = FINAL_CEILING_DB
        if goal is not None:
            ceiling_db = goal.true_peak - AAC_HEADROOM_DB
            if goal.fit is not None:
                gain = f"volume={goal.fit.gain_db:.3f}dB,"
                ceiling_db = goal.fit.ceiling_db
            else:
                self._chains.append(f"{sound}asplit=2[smain][smix]")
                self._chains.append(f"[smix]{SOUND_FORMAT}[amix]")
                sound, mix = "[smain]", "[amix]"
        self._chains.append(
            f"{sound}{gain}{self._limiter(ceiling_db)},{SOUND_FORMAT},asplit=2[amaster][areview]"
        )
        return mix

    @staticmethod
    def _keep_legal() -> str:
        low, high = 16 + RANGE_MARGIN, 235 - RANGE_MARGIN
        chroma_high = 240 - RANGE_MARGIN
        return (
            f"lutyuv=y=clip(val\\,{low}\\,{high}):u=clip(val\\,{low}\\,{chroma_high})"
            f":v=clip(val\\,{low}\\,{chroma_high})"
        )

    def compile(self) -> Graph:
        video, sound = self._main_line()
        video, extra = self._overlays(video)
        extra += self._effect_sounds()
        extra += self._edge_sounds()
        if self._plan.texture:
            tail = self._graded([f"{video}format=yuv420p"], [], self._plan.texture, "tex")
            self._chains.append(f"{','.join([*tail, 'format=yuv420p'])}[vtex]")
            video = "[vtex]"
        video = self._graphic_overlays(video)
        video = self._captions(self._fade_out_picture(video))
        extra += [self._part(index, part) for index, part in enumerate(self._plan.parts)]
        if extra:
            mixed = f"{sound}{''.join(extra)}"
            self._chains.append(
                f"{mixed}amix=inputs={len(extra) + 1}:duration=first:normalize=0"
                ":dropout_transition=0[mix]"
            )
            sound = "[mix]"
        mix = self._finish_sound(sound)
        self._chains.append(
            f"{video}setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv,"
            f"format=yuv420p,{self._keep_legal()},split=2[vmaster][vreview]"
        )
        return Graph(tuple(self._inputs), ";\n".join(self._chains) + "\n", mix=mix)


def compile_plan(plan: RenderPlan, graphics: tuple[GraphicOverlay, ...] = ()) -> Graph:
    """The filtergraph and the inputs that cut `plan` into one picture and one sound, with
    `graphics` laid over the picture."""
    return _Compiler(plan, graphics).compile()
