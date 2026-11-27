"""Reads a series bible, held to the series-bible contract that dramakit ships and to the
references between its parts, which the contract cannot express."""

from __future__ import annotations

import logging
import re
from collections.abc import Collection, Iterator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Final, TypeVar, cast

from dramakit.contract_schema import bundled_contract, pinned_version
from dramakit.errors import DramaError, PackageError
from dramakit.fields import Fields
from dramakit.package import EpisodeRange, StateChanges, StorySpan, StoryTime
from dramakit.package_loader import read_character, read_location, read_prop
from dramakit.package_terms import FactKind, Inserts, LoopWeight, Palette, StyleFamily, TextMode
from dramakit.place_view import read_place_view
from dramakit.series_items import (
    read_footage,
    read_graphic,
    read_music,
    read_sound,
    read_voice,
)
from dramakit.series_model import (
    Bible,
    CanonFact,
    Consent,
    Edit,
    Episode,
    Event,
    FileRecord,
    IronyGap,
    Knower,
    Library,
    LogEntry,
    Loop,
    LoudnessTarget,
    Payoff,
    Person,
    Plate,
    Retcon,
    Retirement,
    Ruling,
    RuntimeBand,
    Secret,
    SeriesCharacter,
    SeriesClip,
    SeriesFormat,
    SeriesLook,
    SeriesPlace,
    SeriesProp,
    SeriesStyle,
    SharedEntry,
    Slot,
    StatusMark,
    SubjectState,
    TrackedLevel,
    WorldRule,
    state_ids,
)
from dramakit.series_terms import (
    CastStatus,
    Continuity,
    EpisodeStatus,
    FactSource,
    GraphicKind,
    LookKind,
    SeriesKind,
    ThingStatus,
    VoiceOrigin,
)
from dramakit.strict_json import StrictJsonError, read_json_file

LOG = logging.getLogger(__name__)

# Voice models whose voice ids expire; a series keeps its voices as files instead.
_LAPSING_VOICE_MODELS = ("minimax",)

CONTRACT: Final = "series-bible"
# Before 1.0 the minor leads: 0.2 to 0.8 only added fields, so an older bible is read as it stands.
READABLE: Final = ((0, 1), (0, 2), (0, 3), (0, 4), (0, 5), (0, 6), (0, 7))
_VERSION: Final = re.compile(r"(?P<major>[0-9]+)\.(?P<minor>[0-9]+)\.(?P<patch>[0-9]+)")
# A bible with many breaks is mended in rounds; the first three say what is wrong with it.
_SHOWN_BREAKS: Final = 3

Subject = TypeVar("Subject", SeriesCharacter, SeriesPlace, SeriesProp)
AnySubject = SeriesCharacter | SeriesPlace | SeriesProp


class SeriesBibleError(DramaError):
    """A series bible cannot be read or breaks its contract; the message names the file."""


def read_bible(path: Path) -> dict[str, object]:
    """The decoded bible at `path`, refused unless it fits the series-bible contract."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {path!r}")
    try:
        document = read_json_file(path, "the series bible")
    except (StrictJsonError, OSError) as error:
        raise SeriesBibleError(str(error)) from error
    return fitting_contract(document, str(path))


def fitting_contract(document: object, source: str) -> dict[str, object]:
    """The document itself, refused unless it fits the series-bible contract. A bible of an
    earlier version this dramakit reads is held to the current contract as if it were written in
    it, since each version only added optional fields."""
    breaks = bundled_contract(CONTRACT).validate(_as_current(document))
    if breaks:
        shown = "; ".join(f"{each.path or '$'} {each.message}" for each in breaks[:_SHOWN_BREAKS])
        raise SeriesBibleError(
            f"the series bible {source} breaks the {CONTRACT} contract: {shown}"
            + _more(len(breaks))
        )
    LOG.debug("%s fits the %s contract", source, CONTRACT)
    # The contract makes the document an object.
    return cast(dict[str, object], document)


def _as_current(document: object) -> object:
    if not isinstance(document, dict):
        return document
    version = document.get("contract_version")
    found = _VERSION.fullmatch(version) if isinstance(version, str) else None
    if found is None or (int(found["major"]), int(found["minor"])) not in READABLE:
        return document
    return {**document, "contract_version": pinned_version(CONTRACT)}


def load_bible(path: Path) -> Bible:
    """The bible at `path`, typed, once it fits the contract and every reference in it holds."""
    return bible_of(read_bible(path), str(path))


def bible_of(document: object, source: str) -> Bible:
    """The typed bible of a decoded document, refused with the place of each broken reference.
    The states and status marks of each subject come back in story order.
    """
    fitting = fitting_contract(document, source)
    try:
        bible = _bible(Fields(fitting, ""))
    except PackageError as error:
        raise SeriesBibleError(f"the series bible {source}: {error}") from error
    problems = list(_problems(bible))
    if problems:
        raise SeriesBibleError(
            f"the series bible {source} does not hold together: "
            + "; ".join(problems[:_SHOWN_BREAKS])
            + _more(len(problems))
        )
    LOG.debug(
        "%s holds together: %d facts, %d episodes", source, len(bible.facts), len(bible.episodes)
    )
    return replace(
        bible,
        cast=tuple(_in_story_order(each) for each in bible.cast),
        places=tuple(_in_story_order(each) for each in bible.places),
        props=tuple(_in_story_order(each) for each in bible.props),
    )


def _more(count: int) -> str:
    hidden = count - _SHOWN_BREAKS
    return f"; and {hidden} more" if hidden > 0 else ""


def _in_story_order(subject: Subject) -> Subject:
    return replace(
        subject,
        states=tuple(sorted(subject.states, key=lambda each: each.from_story_time)),
        status=tuple(sorted(subject.status, key=lambda each: each.from_story_time)),
    )


def _bible(fields: Fields) -> Bible:
    return Bible(
        series_id=fields.text("series_id"),
        title=fields.text("title"),
        kind=fields.choice("kind", SeriesKind),
        language=fields.text("language"),
        premise=fields.text("premise"),
        endgame=fields.maybe_text("endgame"),
        format=fields.item("format", _format),
        style=fields.item("style", _style),
        rules=fields.items("rules", _world_rule),
        cast=fields.items("cast", _character),
        places=fields.items("places", _place),
        props=fields.items("props", _prop),
        library=fields.maybe_item("library", _library) or Library(),
        episodes=fields.items("episodes", _episode),
        facts=fields.items("facts", _fact),
        loops=fields.items("loops", _loop),
        secrets=fields.items("secrets", _secret),
        irony_gaps=fields.items("irony_gaps", _irony_gap),
        payoffs=fields.items("payoffs", _payoff),
        events=fields.items("events", _event),
        window=fields.items("window", _slot),
        retcons=fields.items("retcons", _retcon),
        rulings=fields.items("rulings", _ruling),
        edits=fields.items("edits", _edit),
        log=fields.items("log", _log_entry),
    )


def _format(fields: Fields) -> SeriesFormat:
    return SeriesFormat(
        runtime_band=fields.item("runtime_band", _runtime_band),
        family=fields.maybe_text("family"),
        continuity=fields.maybe_choice("continuity", Continuity) or Continuity.SERIAL,
        structure_template=fields.maybe_text("structure_template"),
        platform=fields.text("platform"),
        aspect_ratio=fields.text("aspect_ratio"),
        resolution=fields.maybe_text("resolution"),
        next_card=bool(fields.maybe_flag("next_card")),
        wordless=fields.maybe_flag("wordless"),
        text_mode=fields.maybe_choice("text_mode", TextMode),
        youngest_viewer_age=fields.maybe_whole("youngest_viewer_age"),
        inserts=fields.maybe_choice("inserts", Inserts),
        loudness_target=fields.maybe_item("loudness_target", _loudness_target),
    )


def _runtime_band(fields: Fields) -> RuntimeBand:
    return RuntimeBand(min_s=fields.seconds("min_s"), max_s=fields.seconds("max_s"))


def _loudness_target(fields: Fields) -> LoudnessTarget:
    return LoudnessTarget(
        integrated_lufs=fields.number("integrated_lufs"),
        true_peak_dbtp=fields.maybe_number("true_peak_dbtp"),
    )


def _style(fields: Fields) -> SeriesStyle:
    return SeriesStyle(
        style_line=fields.text("style_line"),
        palette=fields.maybe_choice("palette", Palette) or Palette.COLOUR,
        style_family=fields.maybe_choice("style_family", StyleFamily),
    )


def _world_rule(fields: Fields) -> WorldRule:
    return WorldRule(
        id=fields.text("id"),
        text=fields.text("text"),
        since_episode=fields.maybe_whole("since_episode"),
        exception=fields.maybe_text("exception"),
    )


def _character(fields: Fields) -> SeriesCharacter:
    return SeriesCharacter(
        character=read_character(fields),
        states=fields.items("states", _state),
        status=fields.items("status", _cast_mark),
        person=fields.maybe_item("person", _person),
        shared=fields.maybe_item("shared", _shared),
    )


def _place(fields: Fields) -> SeriesPlace:
    return SeriesPlace(
        place=read_location(fields),
        states=fields.items("states", _state),
        status=fields.items("status", _thing_mark),
    )


def _prop(fields: Fields) -> SeriesProp:
    return SeriesProp(
        prop=read_prop(fields),
        states=fields.items("states", _state),
        status=fields.items("status", _thing_mark),
    )


def _story_time(fields: Fields) -> StoryTime:
    return StoryTime(day=fields.whole("day"), order=fields.maybe_whole("order") or 0)


def _story_span(fields: Fields) -> StorySpan:
    return StorySpan(start=fields.item("start", _story_time), end=fields.item("end", _story_time))


def _state(fields: Fields) -> SubjectState:
    return SubjectState(
        id=fields.text("id"),
        from_story_time=fields.item("from_story_time", _story_time),
        until=fields.maybe_item("until", _story_time),
        episode=fields.maybe_whole("episode"),
        parent=fields.maybe_text("parent"),
        changes=fields.maybe_item("changes", _changes),
        tracked=fields.items("tracked", _tracked),
        reason=fields.maybe_text("reason"),
    )


def _changes(fields: Fields) -> StateChanges:
    return StateChanges(
        outfit=fields.maybe_text("outfit"),
        hair=fields.maybe_text("hair"),
        base_expression=fields.maybe_text("base_expression"),
        build=fields.maybe_text("build"),
        marks=fields.maybe_text("marks"),
        condition=fields.maybe_text("condition"),
        drops=fields.texts("drops"),
    )


def _tracked(fields: Fields) -> TrackedLevel:
    return TrackedLevel(state=fields.text("state"), level=fields.whole("level"))


def _cast_mark(fields: Fields) -> StatusMark[CastStatus]:
    return StatusMark(
        status=fields.choice("status", CastStatus),
        from_story_time=fields.item("from_story_time", _story_time),
        episode=fields.maybe_whole("episode"),
        fact=fields.maybe_text("fact"),
    )


def _thing_mark(fields: Fields) -> StatusMark[ThingStatus]:
    return StatusMark(
        status=fields.choice("status", ThingStatus),
        from_story_time=fields.item("from_story_time", _story_time),
        episode=fields.maybe_whole("episode"),
        fact=fields.maybe_text("fact"),
    )


def _person(fields: Fields) -> Person:
    return Person(
        consent=fields.maybe_item("consent", _consent), sources=fields.items("sources", _file)
    )


def _consent(fields: Fields) -> Consent:
    return Consent(
        words=fields.text("words"),
        recorded_at=fields.text("recorded_at"),
        scope=fields.text("scope"),
    )


def _file(fields: Fields) -> FileRecord:
    return FileRecord(file=fields.text("file"), sha256=fields.text("sha256"))


def _shared(fields: Fields) -> SharedEntry:
    return SharedEntry(
        series_id=fields.text("series_id"),
        bible=fields.text("bible"),
        id=fields.text("id"),
        bible_sha=fields.text("bible_sha"),
    )


def _library(fields: Fields) -> Library:
    return Library(
        plates=fields.items("plates", _plate),
        look=fields.maybe_item("look", _look),
        intro=fields.maybe_item("intro", _clip),
        outro=fields.maybe_item("outro", _clip),
        music=fields.items("music", read_music),
        sounds=fields.items("sounds", read_sound),
        footage=fields.items("footage", read_footage),
        graphics=fields.items("graphics", read_graphic),
        voices=fields.items("voices", read_voice),
    )


def _plate(fields: Fields) -> Plate:
    return Plate(
        id=fields.text("id"),
        subject=fields.text("subject"),
        state=fields.text("state"),
        view=fields.text("view"),
        file=fields.text("file"),
        sha256=fields.text("sha256"),
        parent_plate=fields.maybe_text("parent_plate"),
        made_by=fields.maybe_text("made_by"),
        pending_episode=fields.maybe_whole("pending_episode"),
        place_view=fields.maybe_item("place_view", read_place_view),
        retired=fields.maybe_item("retired", _retirement),
    )


def _retirement(fields: Fields) -> Retirement:
    return Retirement(words=fields.text("words"), replaced_by=fields.maybe_text("replaced_by"))


def _look(fields: Fields) -> SeriesLook:
    return SeriesLook(
        file=fields.text("file"),
        sha256=fields.text("sha256"),
        kind=fields.choice("kind", LookKind),
        made_by=fields.maybe_text("made_by"),
    )


def _clip(fields: Fields) -> SeriesClip:
    return SeriesClip(
        file=fields.text("file"),
        sha256=fields.text("sha256"),
        length_s=fields.seconds("length_s"),
        made_by=fields.maybe_text("made_by"),
    )


def _episode(fields: Fields) -> Episode:
    return Episode(
        number=fields.whole("number"),
        status=fields.choice("status", EpisodeStatus),
        title=fields.maybe_text("title"),
        story_time=fields.maybe_item("story_time", _story_span),
        folder=fields.maybe_text("folder"),
        package=fields.maybe_item("package", _file),
    )


def _fact(fields: Fields) -> CanonFact:
    return CanonFact(
        id=fields.text("id"),
        subject=fields.text("subject"),
        subject_id=fields.maybe_text("subject_id"),
        kind=fields.choice("kind", FactKind),
        value=fields.text("value"),
        object_id=fields.maybe_text("object_id"),
        count=fields.maybe_number("count"),
        story_time=fields.item("story_time", _story_time),
        source=fields.choice("source", FactSource),
        episode=fields.maybe_whole("episode"),
        retcon=fields.maybe_text("retcon"),
        superseded_by=fields.maybe_text("superseded_by"),
    )


def _loop(fields: Fields) -> Loop:
    return Loop(
        id=fields.text("id"),
        text=fields.text("text"),
        weight=fields.choice("weight", LoopWeight),
        opened_in=fields.whole("opened_in"),
        window=fields.item("window", _episode_range),
        closed_in=fields.maybe_whole("closed_in"),
    )


def _episode_range(fields: Fields) -> EpisodeRange:
    return EpisodeRange(first=fields.whole("first"), last=fields.whole("last"))


def _secret(fields: Fields) -> Secret:
    return Secret(
        id=fields.text("id"),
        text=fields.text("text"),
        known_by=fields.items("known_by", _knower),
        revealed_in=fields.maybe_whole("revealed_in"),
    )


def _knower(fields: Fields) -> Knower:
    return Knower(who=fields.text("who"), since=fields.item("since", _story_time))


def _irony_gap(fields: Fields) -> IronyGap:
    return IronyGap(
        id=fields.text("id"),
        text=fields.text("text"),
        unaware=fields.texts("unaware"),
        secret=fields.maybe_text("secret"),
        reveal_in=fields.maybe_whole("reveal_in"),
        closed_in=fields.maybe_whole("closed_in"),
    )


def _payoff(fields: Fields) -> Payoff:
    return Payoff(
        id=fields.text("id"),
        target=fields.text("target"),
        setup_in=fields.whole("setup_in"),
        buildup=fields.maybe_text("buildup"),
        payoff=fields.text("payoff"),
        due_in=fields.maybe_whole("due_in"),
        paid_in=fields.maybe_whole("paid_in"),
    )


def _event(fields: Fields) -> Event:
    return Event(
        id=fields.text("id"),
        episode=fields.whole("episode"),
        story_time=fields.item("story_time", _story_time),
        summary=fields.text("summary"),
        facts=fields.texts("facts"),
    )


def _slot(fields: Fields) -> Slot:
    return Slot(
        episode=fields.whole("episode"),
        purpose=fields.text("purpose"),
        focus=fields.text("focus"),
        loops=fields.texts("loops"),
        secrets=fields.texts("secrets"),
        payoffs=fields.texts("payoffs"),
        tension=fields.whole("tension"),
    )


def _log_entry(fields: Fields) -> LogEntry:
    return LogEntry(
        at=fields.text("at"), command=fields.text("command"), words=fields.text("words")
    )


def _retcon(fields: Fields) -> Retcon:
    return Retcon(
        id=fields.text("id"),
        log=fields.whole("log"),
        reason=fields.text("reason"),
        from_story_time=fields.item("from_story_time", _story_time),
        # The contract holds each to a whole number.
        episodes=tuple(int(each) for each in fields.numbers("episodes")),
    )


def _ruling(fields: Fields) -> Ruling:
    return Ruling(
        id=fields.text("id"),
        log=fields.whole("log"),
        rule=fields.text("rule"),
        episode=fields.whole("episode"),
        path=fields.text("path"),
        quote=fields.text("quote"),
    )


def _edit(fields: Fields) -> Edit:
    return Edit(id=fields.text("id"), log=fields.whole("log"), diff=fields.texts("diff"))


def _problems(bible: Bible) -> Iterator[str]:
    """Every reference the contract cannot check, each named by its place in the file."""
    places = [
        *(f"cast[{index}]" for index in range(len(bible.cast))),
        *(f"places[{index}]" for index in range(len(bible.places))),
        *(f"props[{index}]" for index in range(len(bible.props))),
    ]
    subjects: tuple[AnySubject, ...] = (*bible.cast, *bible.places, *bible.props)
    # Plates and facts name a subject by id alone, so an id is unique across the three lists.
    yield from _repeats_at(places, [each.id for each in subjects])
    for place, subject in zip(places, subjects, strict=True):
        yield from _subject_problems(place, subject, bible)
    yield from _library_problems(bible)
    yield from _item_problems(bible)
    yield from _voice_model_problems(bible)
    yield from _repeats("episodes", [each.number for each in bible.episodes], "number")
    for index, episode in enumerate(bible.episodes):
        span = episode.story_time
        if span is not None and span.end < span.start:
            yield f"episodes[{index}].story_time ends before it starts"
    band = bible.format.runtime_band
    if band.max_s < band.min_s:
        yield "format.runtime_band.max_s is below min_s"
    yield from _fact_problems(bible)
    yield from _canon_problems(bible)
    yield from _log_problems(bible)


def _voice_model_problems(bible: Bible) -> Iterator[str]:
    """A voice id that lapses cannot be the voice of a series; the files of a voice do not."""
    named = [
        *(
            (f"cast[{index}].voice.profile", each.character.voice.profile)
            for index, each in enumerate(bible.cast)
            if each.character.voice is not None
        ),
        *(
            (f"library.voices[{index}].profile", each.profile)
            for index, each in enumerate(bible.library.voices)
        ),
    ]
    for place, profile in named:
        if profile is not None and profile.casefold().startswith(_LAPSING_VOICE_MODELS):
            yield (
                f"{place} names the voice model {_LAPSING_VOICE_MODELS[0]}, whose custom voice ids "
                "are said to lapse after 7 days (untested), so it cannot be the voice of a "
                "series; keep the voice as an embedding file"
            )


def _subject_problems(place: str, subject: AnySubject, bible: Bible) -> Iterator[str]:
    states = {each.id for each in subject.states}
    yield from _repeats(f"{place}.states", [each.id for each in subject.states])
    # The state or mark in force is the latest at or before a moment, so two at one moment clash.
    yield from _same_moments(f"{place}.states", [each.from_story_time for each in subject.states])
    for index, state in enumerate(subject.states):
        if state.until is not None and state.until <= state.from_story_time:
            yield f"{place}.states[{index}].until is not after its from_story_time"
        if state.parent is not None and state.parent not in states:
            yield _names_none(
                f"{place}.states[{index}].parent", f"state of {subject.id}", state.parent
            )
    marks: Sequence[StatusMark[CastStatus] | StatusMark[ThingStatus]] = subject.status
    yield from _same_moments(f"{place}.status", [each.from_story_time for each in marks])
    for index, mark in enumerate(marks):
        if mark.fact is not None and mark.fact not in bible.facts_by_id:
            yield _names_none(f"{place}.status[{index}].fact", "fact", mark.fact)


def _library_problems(bible: Bible) -> Iterator[str]:
    plates = bible.library.plates
    yield from _repeats("library.plates", [each.id for each in plates])
    by_id = {plate.id: plate for plate in plates}
    for index, plate in enumerate(plates):
        place = f"library.plates[{index}]"
        subject = bible.subjects.get(plate.subject)
        if subject is None:
            yield _names_none(f"{place}.subject", "character, place or prop", plate.subject)
        elif plate.pending_episode is not None:
            yield from _pending_problems(place, plate, bible)
        elif plate.state not in state_ids(subject):
            yield _names_none(f"{place}.state", f"state of {plate.subject}", plate.state)
        if plate.retired is not None and plate.retired.replaced_by not in {None, *by_id}:
            yield _names_none(
                f"{place}.retired.replaced_by", "plate", str(plate.retired.replaced_by)
            )
        if plate.parent_plate is None:
            continue
        parent = by_id.get(plate.parent_plate)
        if parent is None:
            yield _names_none(f"{place}.parent_plate", "plate", plate.parent_plate)
        elif parent.subject != plate.subject:
            yield (
                f"{place}.parent_plate names {parent.id!r}, a plate of {parent.subject}, "
                f"not of {plate.subject}"
            )


def _item_problems(bible: Bible) -> Iterator[str]:
    library = bible.library
    items = library.items
    # An episode names an item by its id alone, so an id is unique across the four lists.
    yield from _repeats_at(
        [
            f"library.{name}[{index}]"
            for name, kept in (
                ("music", library.music),
                ("sounds", library.sounds),
                ("footage", library.footage),
                ("graphics", library.graphics),
            )
            for index in range(len(kept))
        ],
        [each.id for each in items],
    )
    yield from _repeats("library.voices", [each.id for each in library.voices])
    places = {each.id for each in bible.places}
    for index, sound in enumerate(library.sounds):
        if sound.place is not None and sound.place not in places:
            yield _names_none(f"library.sounds[{index}].place", "place", sound.place)
    for index, footage in enumerate(library.footage):
        yield from _unknown(
            f"library.footage[{index}].shows",
            footage.shows,
            bible.subjects,
            "character, place or prop",
        )
    for index, graphic in enumerate(library.graphics):
        slots = f"library.graphics[{index}].fields"
        if graphic.kind is GraphicKind.LOGO and graphic.fields:
            yield f"{slots} lists text slots, and a logo has none"
        if graphic.kind is GraphicKind.TITLE_TEMPLATE and not graphic.fields:
            yield f"{slots} lists no text slot, and a title template has at least one"
    cast = {each.id: each for each in bible.cast}
    for index, voice in enumerate(library.voices):
        speaker = cast.get(voice.character)
        if speaker is None:
            yield _names_none(f"library.voices[{index}].character", "character", voice.character)
        elif voice.origin is VoiceOrigin.CLONED and speaker.person is None:
            yield (
                f"library.voices[{index}].origin is cloned, and {speaker.id} carries no person; "
                "a clone of a real voice needs the recorded consent of that person"
            )


def _pending_problems(place: str, plate: Plate, bible: Bible) -> Iterator[str]:
    episode = bible.episode(cast(int, plate.pending_episode))
    if episode is None or episode.status not in (EpisodeStatus.OPEN, EpisodeStatus.RELEASED):
        yield (
            f"{place}.pending_episode names episode {plate.pending_episode}, which is not open "
            "or released"
        )


def _fact_problems(bible: Bible) -> Iterator[str]:
    facts = bible.facts_by_id
    retcons = {each.id for each in bible.retcons}
    secrets = {each.id for each in bible.secrets}
    yield from _repeats("facts", [each.id for each in bible.facts])
    for index, fact in enumerate(bible.facts):
        place = f"facts[{index}]"
        if fact.superseded_by is not None and fact.superseded_by not in facts:
            yield _names_none(f"{place}.superseded_by", "fact", fact.superseded_by)
        if fact.subject_id is not None and fact.subject_id not in bible.subjects:
            yield _names_none(f"{place}.subject_id", "character, place or prop", fact.subject_id)
        named = fact.object_id
        if named is not None and named not in bible.subjects and named not in secrets:
            yield _names_none(f"{place}.object_id", "character, place, prop or secret", named)
        if fact.retcon is not None and fact.retcon not in retcons:
            yield _names_none(f"{place}.retcon", "retcon", fact.retcon)
    for index, event in enumerate(bible.events):
        yield from _unknown(f"events[{index}].facts", event.facts, facts, "fact")


def _canon_problems(bible: Bible) -> Iterator[str]:
    for name, ids in (
        ("rules", [each.id for each in bible.rules]),
        ("loops", [each.id for each in bible.loops]),
        ("secrets", [each.id for each in bible.secrets]),
        ("irony_gaps", [each.id for each in bible.irony_gaps]),
        ("payoffs", [each.id for each in bible.payoffs]),
        ("events", [each.id for each in bible.events]),
        ("retcons", [each.id for each in bible.retcons]),
        ("rulings", [each.id for each in bible.rulings]),
        ("edits", [each.id for each in bible.edits]),
    ):
        yield from _repeats(name, ids)
    cast = {each.id for each in bible.cast}
    secrets = {each.id for each in bible.secrets}
    for index, loop in enumerate(bible.loops):
        if loop.window.last < loop.window.first:
            yield f"loops[{index}].window ends before it starts"
    for index, secret in enumerate(bible.secrets):
        for at, knower in enumerate(secret.known_by):
            if knower.who not in cast:
                yield _names_none(f"secrets[{index}].known_by[{at}].who", "character", knower.who)
    for index, gap in enumerate(bible.irony_gaps):
        yield from _unknown(f"irony_gaps[{index}].unaware", gap.unaware, cast, "character")
        if gap.secret is not None and gap.secret not in secrets:
            yield _names_none(f"irony_gaps[{index}].secret", "secret", gap.secret)
    yield from _window_problems(bible, cast, secrets)


def _window_problems(
    bible: Bible, cast: Collection[str], secrets: Collection[str]
) -> Iterator[str]:
    loops = {each.id for each in bible.loops}
    payoffs = {each.id for each in bible.payoffs}
    yield from _repeats("window", [each.episode for each in bible.window], "episode")
    for index, slot in enumerate(bible.window):
        place = f"window[{index}]"
        if slot.focus not in cast:
            yield _names_none(f"{place}.focus", "character", slot.focus)
        yield from _unknown(f"{place}.loops", slot.loops, loops, "loop")
        yield from _unknown(f"{place}.secrets", slot.secrets, secrets, "secret")
        yield from _unknown(f"{place}.payoffs", slot.payoffs, payoffs, "payoff")


def _log_problems(bible: Bible) -> Iterator[str]:
    writes = len(bible.log)
    records: tuple[tuple[str, Sequence[Retcon | Ruling | Edit]], ...] = (
        ("retcons", bible.retcons),
        ("rulings", bible.rulings),
        ("edits", bible.edits),
    )
    for name, each_kind in records:
        for index, record in enumerate(each_kind):
            if record.log > writes:
                yield f"{name}[{index}].log names write {record.log}, but the log holds {writes}"


def _unknown(place: str, named: Sequence[str], known: Collection[str], what: str) -> Iterator[str]:
    for index, each in enumerate(named):
        if each not in known:
            yield _names_none(f"{place}[{index}]", what, each)


def _names_none(place: str, what: str, value: str) -> str:
    return f"{place} names no {what}: {value!r}"


def _repeats(place: str, values: Sequence[object], key: str = "id") -> Iterator[str]:
    yield from _repeats_at([f"{place}[{index}]" for index in range(len(values))], values, key)


def _repeats_at(places: Sequence[str], values: Sequence[object], key: str = "id") -> Iterator[str]:
    first: dict[object, str] = {}
    for place, value in zip(places, values, strict=True):
        if value in first:
            yield f"{place}.{key} repeats the {key} {value!r} of {first[value]}"
        else:
            first[value] = place


def _same_moments(place: str, moments: Sequence[StoryTime]) -> Iterator[str]:
    seen: dict[StoryTime, int] = {}
    for index, moment in enumerate(moments):
        if moment in seen:
            yield f"{place}[{index}] starts at the same story time as {place}[{seen[moment]}]"
        else:
            seen[moment] = index
