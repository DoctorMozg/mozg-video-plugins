"""Reads a production package into the typed model, taking the fields the checks read."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import TypeVar

from dramakit.allowance import read_allowance
from dramakit.errors import PackageError
from dramakit.fields import Fields
from dramakit.findings import FixKind, Resolution, Severity, Status, Waiver, WaiverBy
from dramakit.floor_plan import read_floor_plan
from dramakit.keep_out import KeepOut
from dramakit.list_words import and_list
from dramakit.package import (
    DEFAULT_BEATS_PER_BAR,
    Animation,
    Asset,
    AudioCue,
    Beat,
    Brand,
    Brief,
    CallToAction,
    Camera,
    CanonStamp,
    Character,
    CharacterVoice,
    Clip,
    EpisodeRange,
    FactEstablished,
    FactSuperseded,
    IdentityAnchors,
    KeptFile,
    LegalLine,
    Light,
    Location,
    LogoFade,
    Look,
    LoopClosed,
    LoopOpened,
    LyricsFile,
    NarrationLine,
    Overlay,
    OverlayLogo,
    OverlayTemplate,
    OwnerNote,
    Package,
    Position,
    Prop,
    Provenance,
    RecordedFinding,
    Rig,
    Scene,
    ScriptMap,
    SecretRevealed,
    SeriesDelta,
    SeriesExit,
    SeriesLink,
    SeriesReturn,
    Shot,
    ShotFill,
    Song,
    SongSection,
    SourceScript,
    StagedSubject,
    Staging,
    StateChanges,
    StateStarted,
    StorySpan,
    StoryTime,
    Tail,
    TimeRange,
    TrackedState,
    VersionAsk,
    VersionCut,
    VersionShot,
    VocalSpan,
    VocalStem,
)
from dramakit.package_facts import read_fact
from dramakit.package_series import CITED_PARTS, require_cited
from dramakit.package_staged import held_back
from dramakit.package_terms import (
    AudioContent,
    CameraSide,
    CarriedBy,
    Criticality,
    CueKind,
    DeliveryMode,
    Engine,
    ExitStatus,
    Eyes,
    Face,
    Facing,
    Fallback,
    FillKind,
    FirstFrameSource,
    Inserts,
    InsertSound,
    LightSide,
    LogoPosition,
    LoopWeight,
    MouthChart,
    Origin,
    OverlayKind,
    Palette,
    Premise,
    Provision,
    Register,
    Screen,
    ShotKey,
    SizeAxis,
    StateScope,
    StyleFamily,
    Technique,
    TextMode,
    Transition,
    Turn,
    View,
)
from dramakit.place_view import read_place_view
from dramakit.rules import Mode
from dramakit.stages import Needs, Part, Stage, absent_parts, part_at, require_parts, writer_of
from dramakit.strict_json import read_json_file
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

# Before 1.0 the minor of the contract plays the part of the major. 0.2 to 0.27 only added fields
# and widened planned_s to any length, so every older package is read as it stands.
SUPPORTED_CONTRACTS: tuple[tuple[int, int], ...] = tuple((0, minor) for minor in range(1, 28))

_VERSION = re.compile(r"(?P<major>[0-9]+)\.(?P<minor>[0-9]+)\.(?P<patch>[0-9]+)")

S = TypeVar("S", ScriptMap, Tail)


def read_document(path: Path) -> object:
    """The decoded JSON of the package file at `path`; a file that cannot be read is refused."""
    try:
        return read_json_file(path, "the package file")
    except (OSError, ValueError) as error:
        raise PackageError(str(error)) from error


def load_package(path: Path, *, needs: Needs | None = None) -> Package:
    """Reads the package file at `path`; one that is no package raises PackageError.
    `needs` is explained at `read_package`.
    """
    return read_package(read_document(path), str(path), needs=needs)


def read_package(document: object, source: str, *, needs: Needs | None = None) -> Package:
    """Builds the package from decoded JSON; members this reader does not know are ignored.
    With `needs`, a package still being written is read: the parts named there must be in the
    document and the other parts of the stages may be missing, and then refuse to be read.
    """
    try:
        package = _package(Fields(document, ""), needs)
    except PackageError as error:
        raise PackageError(f"{source}: {error}") from error
    if needs is None:
        LOG.info(
            "read package %s: %d beats, %d scenes, %d shots",
            package.package_id,
            len(package.script.beats),
            len(package.scenes),
            len(package.shots),
        )
    return package


def _package(top: Fields, needs: Needs | None) -> Package:
    version = top.text("contract_version")
    _require_supported(version)
    gaps = _gaps(top, needs)
    package = Package(
        contract_version=version,
        package_id=top.text("package_id"),
        brief=top.item("brief", _brief),
        script=_section(top, "script", _script, gaps),
        characters=top.items("characters", read_character),
        locations=top.items("locations", read_location),
        props=top.items("props", read_prop),
        assets=top.items("assets", _asset),
        footage=top.items("footage", _clip),
        scenes=top.items("scenes", _scene),
        shots=_shots(top),
        narration=top.items("narration", _narration_line),
        audio_cues=top.items("audio_cues", _audio_cue),
        overlays=top.items("overlays", _overlay),
        versions=top.items("versions", _version_cut),
        series_delta=top.maybe_item("series_delta", _series_delta),
        owner_notes=top.items("owner_notes", _owner_note),
        tail=_section(top, "tail", _tail, gaps),
    )
    if not gaps.keys() & CITED_PARTS:
        require_cited(package)
    return held_back(package, _within(gaps, None))


def _owner_note(fields: Fields) -> OwnerNote:
    return OwnerNote(
        id=fields.text("id"),
        at=fields.text("at"),
        text=fields.text("text"),
        place_id=fields.maybe_text("place_id"),
        scene_id=fields.maybe_text("scene_id"),
        shot_id=fields.maybe_text("shot_id"),
    )


def _gaps(top: Fields, needs: Needs | None) -> dict[str, str]:
    """Why each part not written yet cannot be read, by its path; a part in `needs` that is
    missing is refused with the stage that writes it. A read of the whole package has no gaps.
    """
    if needs is None:
        return {}
    # A path that is no part would otherwise never be insisted on, and a typo would go unseen.
    require_parts(*needs)
    mode = top.maybe_item("brief", _mode)
    if mode is None:
        raise PackageError(f"brief is missing: {writer_of('brief').label} writes it")
    gaps: dict[str, str] = {}
    for stage, part in absent_parts(lambda path: _holds(top, path)):
        if part.path not in needs:
            gaps[part.path] = f"{part.path} is not written yet: {stage.label} writes it"
        elif part.is_needed_in(mode):
            raise PackageError(_missing(stage, part))
    LOG.info("staged read: %d parts not written yet (%s)", len(gaps), ", ".join(gaps) or "none")
    return gaps


def _missing(stage: Stage, part: Part) -> str:
    text = f"{part.path} is missing: {stage.label} writes it"
    return text if part.filled_by is None else f"{text} with `{part.filled_by}`"


def _holds(top: Fields, path: str) -> bool:
    """Whether the document has the member at `path`; null counts as absent, as everywhere.
    A part that a command fills in is absent while its object is empty.
    """
    *sections, member = path.split(".")
    owner: Fields | None = top
    for name in sections:
        owner = None if owner is None else owner.maybe_item(name, _itself)
    if owner is None or not owner.has(member):
        return False
    return part_at(path).filled_by is None or not owner.item(member, _is_blank)


def _itself(fields: Fields) -> Fields:
    return fields


def _is_blank(fields: Fields) -> bool:
    return fields.is_blank()


def _mode(fields: Fields) -> Mode:
    return fields.choice("mode", Mode)


def _within(gaps: Mapping[str, str], section: str | None) -> dict[str, str]:
    """The members of one section (the top level when None) that are not written yet."""
    prefix = "" if section is None else f"{section}."
    members = {path[len(prefix) :]: why for path, why in gaps.items() if path.startswith(prefix)}
    return {member: why for member, why in members.items() if "." not in member}


def _section(
    top: Fields,
    key: str,
    read: Callable[[Fields, Collection[str]], S],
    gaps: Mapping[str, str],
) -> S:
    """A section of the package, one that is not written at all read as an empty object."""
    unwritten = _within(gaps, key)
    section = top.maybe_item(key, lambda fields: read(fields, unwritten))
    if section is None:
        if not unwritten:
            raise PackageError(f"{key} is missing")
        section = read(Fields({}, key), unwritten)
    return held_back(section, unwritten)


def reads_version(version: str) -> bool:
    """Whether a contract_version is three numbers of a minor this dramakit reads."""
    match = _VERSION.fullmatch(version)
    return match is not None and (int(match["major"]), int(match["minor"])) in SUPPORTED_CONTRACTS


def _require_supported(version: str) -> None:
    if _VERSION.fullmatch(version) is None:
        raise PackageError(f"contract_version must be three numbers such as 0.1.0, got {version!r}")
    if not reads_version(version):
        known = and_list([f"{major}.{minor}.x" for major, minor in SUPPORTED_CONTRACTS])
        raise PackageError(
            f"contract_version {version} is not one this dramakit reads: it reads {known}; "
            "update the plugin, or write the package again"
        )


def _brief(fields: Fields) -> Brief:
    if fields.has("lyrics_file"):
        raise PackageError(
            f"{fields.place('lyrics_file')} is no member of the brief: the words belong to the "
            f"song, as {fields.place('song')}.lyrics_file, and a brief without a song has none"
        )
    return Brief(
        mode=fields.choice("mode", Mode),
        family=fields.text("family"),
        runtime_s=fields.number("runtime_s"),
        aspect_ratio=fields.text("aspect_ratio"),
        resolution=fields.text("resolution"),
        platform=fields.text("platform"),
        audience=fields.maybe_text("audience"),
        youngest_viewer_age=fields.maybe_whole("youngest_viewer_age"),
        idea=fields.maybe_text("idea"),
        outcome=fields.maybe_text("outcome"),
        keywords=fields.texts("keywords"),
        tone=fields.maybe_text("tone"),
        register=fields.maybe_choice("register", Register),
        language=fields.text("language"),
        style_line=fields.maybe_text("style_line"),
        palette=fields.maybe_choice("palette", Palette) or Palette.COLOUR,
        style_family=fields.maybe_choice("style_family", StyleFamily),
        text_mode=fields.choice("text_mode", TextMode),
        wordless=fields.maybe_flag("wordless") is True,
        inserts=fields.maybe_choice("inserts", Inserts) or Inserts.KEY_MOMENTS,
        structure_template=fields.maybe_text("structure_template"),
        generator_profile=fields.maybe_text("generator_profile"),
        voice_profile=fields.maybe_text("voice_profile"),
        image_profile=fields.maybe_text("image_profile"),
        music_profile=fields.maybe_text("music_profile"),
        source_script=fields.maybe_item("source_script", _source_script),
        song=fields.maybe_item("song", _song),
        claims=fields.texts("claims"),
        constraints=fields.texts("constraints"),
        assumptions=fields.texts("assumptions"),
        allowances=fields.items("allowances", read_allowance),
        disclosure=fields.maybe_text("disclosure"),
        call_to_action=fields.maybe_item("call_to_action", _call_to_action),
        legal=fields.items("legal", _legal_line),
        brand=fields.maybe_item("brand", _brand),
        versions=fields.items("versions", _version_ask),
        aspects=fields.texts("aspects"),
        film_folder=fields.maybe_text("film_folder"),
        series=fields.maybe_item("series", read_series_link),
    )


def _call_to_action(fields: Fields) -> CallToAction:
    return CallToAction(text=fields.text("text"), link=fields.maybe_text("link"))


def _legal_line(fields: Fields) -> LegalLine:
    return LegalLine(id=fields.text("id"), text=fields.text("text"))


def _brand(fields: Fields) -> Brand:
    return Brand(
        name=fields.text("name"),
        logo=fields.maybe_text("logo"),
        colours=fields.texts("colours"),
        font=fields.maybe_text("font"),
        clear_zone=fields.maybe_number("clear_zone"),
    )


def _version_ask(fields: Fields) -> VersionAsk:
    return VersionAsk(id=fields.text("id"), runtime_s=fields.number("runtime_s"))


def _version_cut(fields: Fields) -> VersionCut:
    return VersionCut(id=fields.text("id"), shots=fields.items("shots", _version_shot))


def _version_shot(fields: Fields) -> VersionShot:
    return VersionShot(
        shot_id=fields.text("shot_id"),
        in_s=fields.maybe_number("in_s"),
        out_s=fields.maybe_number("out_s"),
    )


def read_series_link(fields: Fields) -> SeriesLink:
    """The series link of a brief, which `dramakit series cast` reads before the brief is whole."""
    return SeriesLink(
        series_id=fields.text("series_id"),
        episode=fields.whole("episode"),
        bible=fields.text("bible"),
        story_time=fields.item("story_time", _story_span),
        bible_sha=fields.text("bible_sha"),
    )


def _story_span(fields: Fields) -> StorySpan:
    return StorySpan(start=fields.item("start", _story_time), end=fields.item("end", _story_time))


def _story_time(fields: Fields) -> StoryTime:
    return StoryTime(day=fields.whole("day"), order=fields.maybe_whole("order") or 0)


def _source_script(fields: Fields) -> SourceScript:
    return SourceScript(file=fields.text("file"), sha256=fields.text("sha256"))


def _song(fields: Fields) -> Song:
    length_s = fields.number("length_s")
    return Song(
        file=fields.text("file"),
        length_s=length_s,
        sections=fields.items("sections", _song_section),
        bpm=fields.maybe_number("bpm"),
        beats_per_bar=_bar_beats(fields),
        vocal_stem=fields.maybe_item("vocal_stem", _vocal_stem),
        vocal_activity=_vocal_activity(fields, length_s),
        downbeats_s=_rising(fields, "downbeats_s", "downbeats"),
        hits_s=_rising(fields, "hits_s", "hits"),
        lyrics_file=fields.maybe_item("lyrics_file", _lyrics_file),
    )


def _lyrics_file(fields: Fields) -> LyricsFile:
    return LyricsFile(file=fields.text("file"), sha256=fields.text("sha256"))


def _vocal_stem(fields: Fields) -> VocalStem:
    return VocalStem(file=fields.text("file"), sha256=fields.text("sha256"))


def _vocal_activity(song: Fields, length_s: float) -> tuple[VocalSpan, ...] | None:
    """Where the voice sings, None when nobody measured it. A measure out of playing order,
    overlapping or past the end of the song is refused, since every check would misread it.
    """
    if not song.has("vocal_activity"):
        return None
    place = song.place("vocal_activity")
    spans = song.items("vocal_activity", _vocal_span)
    for index, span in enumerate(spans):
        at = f"{place}[{index}]"
        if span.to_s <= span.from_s:
            raise PackageError(
                f"{at}.to_s must be after its from_s {span.from_s:g}, got {span.to_s:g}"
            )
        if index and span.from_s <= spans[index - 1].to_s:
            raise PackageError(
                f"{at}.from_s must be after {place}[{index - 1}].to_s {spans[index - 1].to_s:g}, "
                f"got {span.from_s:g}: the spans go in playing order and apart"
            )
        if span.to_s > length_s + EPSILON:
            raise PackageError(
                f"{at}.to_s must be inside the {length_s:g} s of the song, got {span.to_s:g}"
            )
    return spans


def _vocal_span(fields: Fields) -> VocalSpan:
    return VocalSpan(from_s=fields.number("from_s"), to_s=fields.number("to_s"))


def _rising(song: Fields, key: str, noun: str) -> tuple[float, ...]:
    """Measured seconds of the song, each later than the one before, or the package is refused."""
    place = song.place(key)
    seconds = song.numbers(key)
    for index in range(1, len(seconds)):
        if seconds[index] <= seconds[index - 1]:
            raise PackageError(
                f"{place}[{index}] must be after {place}[{index - 1}] {seconds[index - 1]:g}, "
                f"got {seconds[index]:g}: the {noun} rise"
            )
    return seconds


def _bar_beats(fields: Fields) -> int:
    """The beats in a bar; four where the brief gives none, as in the contract."""
    beats = fields.maybe_whole("beats_per_bar")
    return DEFAULT_BEATS_PER_BAR if beats is None else beats


def _song_section(fields: Fields) -> SongSection:
    return SongSection(
        name=fields.text("name"),
        start_s=fields.number("start_s"),
        silent=fields.maybe_flag("silent") is True,
    )


def _script(fields: Fields, unwritten: Collection[str] = ()) -> ScriptMap:
    def text(key: str) -> str:
        # A member not written yet is left empty here; the model refuses a read of it.
        return "" if key in unwritten else fields.text(key)

    return ScriptMap(
        format=text("format"),
        file=text("file"),
        sha256=text("sha256"),
        words=fields.maybe_whole("words"),
        beats=fields.items("beats", _beat),
        facts=fields.items("facts", read_fact),
    )


def _beat(fields: Fields) -> Beat:
    return Beat(
        id=fields.text("id"),
        start_s=fields.number("start_s"),
        end_s=fields.number("end_s"),
        function=fields.maybe_text("function"),
        state_change=fields.maybe_text("state_change"),
        carried_by=fields.maybe_choice("carried_by", CarriedBy),
        anchor=fields.maybe_text("anchor"),
        act=fields.maybe_whole("act"),
        location_id=fields.maybe_text("location_id"),
        plants=fields.texts("plants"),
        pays_off=fields.texts("pays_off"),
    )


def read_character(fields: Fields) -> Character:
    """A character in the package shape, which a series bible shares."""
    return Character(
        id=fields.text("id"),
        name=fields.text("name"),
        role=fields.maybe_text("role"),
        identity_anchors=fields.maybe_item("identity_anchors", _identity_anchors),
        silhouette_hook=fields.maybe_text("silhouette_hook"),
        voice=fields.maybe_item("voice", _character_voice),
        looks=fields.items("looks", _look),
        height_cm=fields.maybe_number("height_cm"),
        rig=fields.maybe_item("rig", _rig),
    )


def _rig(fields: Fields) -> Rig:
    return Rig(palette=fields.texts("palette"), mouths=fields.maybe_choice("mouths", MouthChart))


def _animation(fields: Fields) -> Animation:
    return Animation(technique=fields.choice("technique", Technique))


def _identity_anchors(fields: Fields) -> IdentityAnchors:
    return IdentityAnchors(
        sex=fields.maybe_text("sex"),
        age_range=fields.maybe_text("age_range"),
        hair=fields.maybe_text("hair"),
        outfit=fields.maybe_text("outfit"),
        base_expression=fields.maybe_text("base_expression"),
        build=fields.maybe_text("build"),
    )


def _look(fields: Fields) -> Look:
    return Look(id=fields.text("id"), outfit=fields.text("outfit"), hair=fields.maybe_text("hair"))


def _character_voice(fields: Fields) -> CharacterVoice:
    return CharacterVoice(
        profile=fields.maybe_text("profile"),
        voice_id=fields.maybe_text("voice_id"),
        description=fields.maybe_text("description"),
        embedding=fields.maybe_item("embedding", read_kept_file),
        reference_line=fields.maybe_item("reference_line", read_kept_file),
    )


def read_kept_file(fields: Fields) -> KeptFile:
    return KeptFile(file=fields.text("file"), sha256=fields.text("sha256"))


def read_location(fields: Fields) -> Location:
    """A location in the package shape, which a series bible shares."""
    return Location(
        id=fields.text("id"),
        name=fields.text("name"),
        spec=fields.maybe_text("spec"),
        time_of_day=fields.maybe_text("time_of_day"),
        lighting=fields.maybe_text("lighting"),
        # A light written twice is kept for PKG-001 to report, as the schema asks each once.
        light=fields.items("light", _light),
        close_spec=fields.maybe_text("close_spec"),
        keep_out=fields.items("keep_out", read_keep_out),
        floor_plan=fields.maybe_item("floor_plan", read_floor_plan),
    )


def read_keep_out(fields: Fields) -> KeepOut:
    return KeepOut(what=fields.text("what"), instead=fields.text("instead"))


def _light(fields: Fields) -> Light:
    return Light(source=fields.text("source"), side=fields.choice("side", LightSide))


def read_prop(fields: Fields) -> Prop:
    """A prop in the package shape, which a series bible shares."""
    return Prop(
        id=fields.text("id"),
        name=fields.text("name"),
        spec=fields.maybe_text("spec"),
        independent=fields.maybe_flag("independent"),
        reason=fields.maybe_text("reason"),
        size_cm=fields.maybe_number("size_cm"),
        size_axis=fields.maybe_choice("size_axis", SizeAxis),
        product=fields.maybe_flag("product") is True,
    )


def _asset(fields: Fields) -> Asset:
    return Asset(
        id=fields.text("id"),
        kind=fields.text("kind"),
        subject_id=fields.maybe_text("subject_id"),
        brief=fields.maybe_text("brief"),
        priority=fields.maybe_whole("priority"),
        depends_on=fields.texts("depends_on"),
        source=fields.choice("source", Provision),
        file=fields.maybe_text("file"),
        generated=fields.maybe_flag("generated") is True,
        view=fields.maybe_choice("view", View),
        plate_id=fields.maybe_text("plate_id"),
        place_view=fields.maybe_item("place_view", read_place_view),
    )


def _clip(fields: Fields) -> Clip:
    return Clip(
        id=fields.text("id"),
        file=fields.text("file"),
        duration_s=fields.number("duration_s"),
        fps=fields.maybe_number("fps"),
        has_audio=fields.maybe_flag("has_audio"),
        graded=fields.maybe_flag("graded"),
        transcript_ref=fields.maybe_text("transcript_ref"),
        tags=fields.texts("tags"),
        library_id=fields.maybe_text("library_id"),
    )


def _scene(fields: Fields) -> Scene:
    return Scene(
        id=fields.text("id"),
        title=fields.maybe_text("title"),
        location_id=fields.maybe_text("location_id"),
        beat_ids=fields.texts("beat_ids"),
        duration_s=fields.maybe_number("duration_s"),
        keep_out=fields.items("keep_out", read_keep_out),
    )


def _camera(fields: Fields) -> Camera:
    return Camera(
        size=fields.maybe_text("size"),
        angle=fields.maybe_text("angle"),
        movement=fields.maybe_text("movement"),
        note=fields.maybe_text("note"),
        hold_required=bool(fields.maybe_flag("hold_required")),
    )


def _staging(fields: Fields) -> Staging:
    return Staging(
        camera_side=fields.choice("camera_side", CameraSide),
        subjects=fields.items("subjects", _staged_subject),
        reason=fields.maybe_text("reason"),
    )


def _staged_subject(fields: Fields) -> StagedSubject:
    return StagedSubject(
        id=fields.text("id"),
        screen=fields.choice("screen", Screen),
        facing=fields.choice("facing", Facing),
        turn=fields.maybe_choice("turn", Turn),
        face=fields.maybe_choice("face", Face),
        seen_in=fields.maybe_text("seen_in"),
        eyes=fields.maybe_choice("eyes", Eyes),
        looks_at=fields.maybe_text("looks_at"),
    )


def _shot_fill(fields: Fields) -> ShotFill:
    return ShotFill(
        after=fields.text("after"),
        kind=fields.choice("kind", FillKind),
        seconds=fields.seconds("seconds"),
    )


def _position(fields: Fields) -> Position:
    return Position(
        id=fields.text("id"),
        at=fields.text("at"),
        by=fields.maybe_text("by"),
        clears=fields.maybe_flag("clears") is True,
    )


def _tracked_state(fields: Fields) -> TrackedState:
    return TrackedState(
        id=fields.text("id"),
        state=fields.text("state"),
        level=fields.whole("level"),
        scope=fields.maybe_choice("scope", StateScope),
    )


def _shots(top: Fields) -> tuple[Shot, ...]:
    """The shots, refused when two of them carry the same key: a piece has one opening image,
    one turn and one ending image, and every check of a key shot reads the one it names.
    """
    shots = top.items("shots", _shot)
    place = top.place("shots")
    first: dict[ShotKey, int] = {}
    for index, shot in enumerate(shots):
        if shot.key is None:
            continue
        if shot.key in first:
            earlier = f"{place}[{first[shot.key]}].key"
            raise PackageError(
                f"{place}[{index}].key is {shot.key.value}, and so is {earlier}: a piece has at "
                "most one shot of each key"
            )
        first[shot.key] = index
    return shots


def _shot(fields: Fields) -> Shot:
    return Shot(
        id=fields.text("id"),
        scene_id=fields.text("scene_id"),
        order=fields.whole("order"),
        beat_id=fields.maybe_text("beat_id"),
        key=fields.maybe_choice("key", ShotKey),
        planned_s=fields.seconds("planned_s"),
        transition=fields.maybe_choice("transition", Transition),
        origin=fields.choice("origin", Origin),
        clip_id=fields.maybe_text("clip_id"),
        in_s=fields.maybe_number("in_s"),
        out_s=fields.maybe_number("out_s"),
        take_s=fields.maybe_whole("take_s"),
        take_from=fields.maybe_text("take_from"),
        song_sync=fields.maybe_flag("song_sync") is True,
        insert_over=fields.maybe_text("insert_over"),
        at_s=fields.maybe_number("at_s"),
        insert_sound=fields.maybe_choice("insert_sound", InsertSound) or InsertSound.UNDER,
        fills=fields.maybe_item("fills", _shot_fill),
        base_sync=fields.maybe_flag("base_sync") is True,
        first_frame=fields.maybe_text("first_frame"),
        first_frame_source=fields.maybe_choice("first_frame_source", FirstFrameSource),
        last_frame=fields.maybe_text("last_frame"),
        camera=fields.maybe_item("camera", _camera),
        place_view=fields.maybe_text("place_view"),
        staging=fields.maybe_item("staging", _staging),
        positions=fields.items("positions", _position),
        action=fields.maybe_text("action"),
        start_state=fields.maybe_text("start_state"),
        end_state=fields.maybe_text("end_state"),
        tracked=fields.items("tracked", _tracked_state),
        causal_beats=fields.texts("causal_beats"),
        characters=fields.texts("characters"),
        looks=fields.texts("looks"),
        props=fields.texts("props"),
        audio_content=fields.choice("audio_content", AudioContent),
        event_s=fields.maybe_number("event_s"),
        speech_ref=fields.maybe_text("speech_ref"),
        continuity_from=fields.maybe_text("continuity_from"),
        criticality=fields.choice("criticality", Criticality),
        fallback=fields.choice("fallback", Fallback),
        risks=fields.texts("risks"),
        premise=fields.choices("premise", Premise),
        keep_out=fields.items("keep_out", read_keep_out),
        packshot=fields.maybe_flag("packshot") is True,
        engine=fields.maybe_choice("engine", Engine) or Engine.FAL,
        animation=fields.maybe_item("animation", _animation),
    )


def _narration_line(fields: Fields) -> NarrationLine:
    return NarrationLine(
        id=fields.text("id"),
        shot_id=fields.text("shot_id"),
        scene_id=fields.maybe_text("scene_id"),
        speaker_ref=fields.maybe_text("speaker_ref"),
        text=fields.text("text"),
        tts_text=fields.maybe_text("tts_text"),
        delivery_mode=fields.choice("delivery_mode", DeliveryMode),
        est_duration_s=fields.maybe_number("est_duration_s"),
        measured_duration_s=fields.maybe_number("measured_duration_s"),
        start_s=fields.maybe_number("start_s"),
    )


def _time_range(fields: Fields) -> TimeRange:
    return TimeRange(start_s=fields.number("start_s"), end_s=fields.number("end_s"))


def _audio_cue(fields: Fields) -> AudioCue:
    return AudioCue(
        id=fields.text("id"),
        kind=fields.choice("kind", CueKind),
        shot_id=fields.maybe_text("shot_id"),
        range_s=fields.maybe_item("range_s", _time_range),
        intent=fields.maybe_text("intent"),
        intensity=fields.maybe_whole("intensity"),
        duck_priority=fields.maybe_whole("duck_priority"),
        source=fields.maybe_choice("source", Provision),
        file=fields.maybe_text("file"),
        bed=fields.maybe_text("bed"),
        library_id=fields.maybe_text("library_id"),
    )


def _overlay(fields: Fields) -> Overlay:
    return Overlay(
        id=fields.text("id"),
        kind=fields.choice("kind", OverlayKind),
        text=fields.maybe_text("text") or "",
        shot_id=fields.maybe_text("shot_id"),
        range_s=fields.maybe_item("range_s", _time_range),
        rendered_in=fields.maybe_text("rendered_in"),
        template=fields.maybe_item("template", _overlay_template),
        logo=fields.maybe_item("logo", _overlay_logo),
        legal_id=fields.maybe_text("legal_id"),
        version=fields.maybe_text("version"),
    )


def _overlay_template(fields: Fields) -> OverlayTemplate:
    return OverlayTemplate(library_id=fields.text("library_id"), fields=fields.text_map("fields"))


def _overlay_logo(fields: Fields) -> OverlayLogo:
    return OverlayLogo(
        library_id=fields.maybe_text("library_id"),
        brand=fields.maybe_flag("brand") is True,
        position=fields.choice("position", LogoPosition),
        size=fields.number("size"),
        fade=fields.maybe_item("fade", _logo_fade),
    )


def _logo_fade(fields: Fields) -> LogoFade:
    return LogoFade(in_s=fields.maybe_number("in_s"), out_s=fields.maybe_number("out_s"))


def _series_delta(fields: Fields) -> SeriesDelta:
    return SeriesDelta(
        facts_established=fields.items("facts_established", _fact_established),
        facts_superseded=fields.items("facts_superseded", _fact_superseded),
        loops_opened=fields.items("loops_opened", _loop_opened),
        loops_closed=fields.items("loops_closed", _loop_closed),
        secrets_revealed=fields.items("secrets_revealed", _secret_revealed),
        states_started=fields.items("states_started", _state_started),
        exits=fields.items("exits", _series_exit),
        returns=fields.items("returns", _series_return),
    )


def _fact_established(fields: Fields) -> FactEstablished:
    return FactEstablished(fact=fields.text("fact"), at=fields.text("at"))


def _fact_superseded(fields: Fields) -> FactSuperseded:
    return FactSuperseded(fact=fields.text("fact"), by=fields.text("by"), at=fields.text("at"))


def _loop_opened(fields: Fields) -> LoopOpened:
    return LoopOpened(
        loop=fields.text("loop"),
        text=fields.text("text"),
        weight=fields.choice("weight", LoopWeight),
        window=fields.item("window", _episode_range),
        at=fields.text("at"),
    )


def _episode_range(fields: Fields) -> EpisodeRange:
    return EpisodeRange(first=fields.whole("first"), last=fields.whole("last"))


def _loop_closed(fields: Fields) -> LoopClosed:
    return LoopClosed(loop=fields.text("loop"), at=fields.text("at"))


def _secret_revealed(fields: Fields) -> SecretRevealed:
    return SecretRevealed(secret=fields.text("secret"), to=fields.texts("to"), at=fields.text("at"))


def _state_started(fields: Fields) -> StateStarted:
    return StateStarted(
        subject=fields.text("subject"),
        state=fields.text("state"),
        parent=fields.maybe_text("parent"),
        changes=fields.maybe_item("changes", _state_changes),
        until=fields.maybe_item("until", _story_time),
        reason=fields.maybe_text("reason"),
        plate=fields.maybe_text("plate"),
        at=fields.text("at"),
    )


def _state_changes(fields: Fields) -> StateChanges:
    return StateChanges(
        outfit=fields.maybe_text("outfit"),
        hair=fields.maybe_text("hair"),
        base_expression=fields.maybe_text("base_expression"),
        build=fields.maybe_text("build"),
        marks=fields.maybe_text("marks"),
        condition=fields.maybe_text("condition"),
        drops=fields.texts("drops"),
    )


def _series_exit(fields: Fields) -> SeriesExit:
    return SeriesExit(
        subject=fields.text("subject"),
        status=fields.choice("status", ExitStatus),
        fact=fields.maybe_text("fact"),
        at=fields.text("at"),
    )


def _series_return(fields: Fields) -> SeriesReturn:
    return SeriesReturn(
        subject=fields.text("subject"), fact=fields.maybe_text("fact"), at=fields.text("at")
    )


def _tail(fields: Fields, unwritten: Collection[str] = ()) -> Tail:
    return Tail(
        findings=fields.items("findings", _recorded_finding),
        provenance=(
            Provenance() if "provenance" in unwritten else fields.item("provenance", _provenance)
        ),
        canon=fields.maybe_item("canon", _canon_stamp),
    )


def _canon_stamp(fields: Fields) -> CanonStamp:
    return CanonStamp(
        bible_sha=fields.text("bible_sha"),
        script_sha256=fields.text("script_sha256"),
        at=fields.text("at"),
    )


def _recorded_finding(fields: Fields) -> RecordedFinding:
    return RecordedFinding(
        rule=fields.text("rule"),
        tier=fields.maybe_text("tier"),
        severity=fields.maybe_choice("severity", Severity),
        message=fields.text("message"),
        quote=fields.maybe_text("quote"),
        skill=fields.maybe_text("skill"),
        path=fields.maybe_text("path"),
        fix_kind=fields.maybe_choice("fix_kind", FixKind),
        suggested_fix=fields.maybe_text("suggested_fix"),
        status=fields.maybe_choice("status", Status),
        refs=fields.texts("refs"),
        waiver=fields.maybe_item("waiver", _waiver),
        resolution=fields.maybe_item("resolution", _resolution),
        judged_sha256=fields.maybe_text("judged_sha256"),
    )


def _resolution(fields: Fields) -> Resolution:
    return Resolution(fields.text("note"), fields.text("on"))


def _waiver(fields: Fields) -> Waiver:
    by = fields.maybe_choice("by", WaiverBy)
    if by is None:
        LOG.debug("%s names no decider, so it is read as the waiver of an agent", fields.path)
    return Waiver(fields.text("reason"), fields.text("on"), by or WaiverBy.AGENT)


def _provenance(fields: Fields) -> Provenance:
    return Provenance(
        doctrine_hash=fields.maybe_text("doctrine_hash"),
        profile_revs=fields.text_map("profile_revs"),
        tool_versions=fields.text_map("tool_versions"),
        input_hashes=fields.text_map("input_hashes"),
    )
