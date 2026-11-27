"""The handbook of a series: one HTML page made from the bible, never edited by hand. It runs no
script and fetches nothing, and follows the reader's light or dark setting."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Sequence
from html import escape
from pathlib import Path, PurePosixPath
from typing import Final
from urllib.parse import quote

from dramakit.atomic_write import write_text_atomically
from dramakit.errors import DataFileError
from dramakit.package import CharacterVoice, IdentityAnchors, StorySpan, StoryTime
from dramakit.series_items import (
    LibraryFootage,
    LibraryGraphic,
    LibraryMusic,
    LibrarySound,
    LibraryVoice,
)
from dramakit.series_model import (
    Bible,
    CanonFact,
    Episode,
    LogEntry,
    Plate,
    SeriesCharacter,
    SeriesClip,
    SeriesPlace,
    SeriesProp,
    StatusMark,
    SubjectState,
    changes_told,
)
from dramakit.series_terms import CastStatus, FactSource, ThingStatus

LOG = logging.getLogger(__name__)

HANDBOOK_FILE: Final = "handbook.html"
STYLE_PATH: Final = Path(__file__).resolve().parents[2] / "data" / "series_handbook.css"
# An open-ended series grows without bound; the log shows this many episodes a page.
EPISODES_PER_PAGE: Final = 20

# A file named with a scheme or from the root would be fetched or read outside the series.
_NOT_RELATIVE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.-]*:|/|\\)")


def day_text(moment: StoryTime) -> str:
    """A story time as the handbook prints it: day 4, or day 4 · 2 for the second moment of it."""
    return f"day {moment.day}" if moment.order == 0 else f"day {moment.day} · {moment.order}"


def span_text(span: StorySpan) -> str:
    start, end = day_text(span.start), day_text(span.end)
    return start if start == end else f"{start} to {end}"


def read_style() -> str:
    try:
        return STYLE_PATH.read_text(encoding="utf-8")
    except OSError as error:
        raise DataFileError(f"cannot read the handbook style {STYLE_PATH}: {error}") from error


def write_handbook(bible: Bible, bible_path: Path) -> Path:
    """Writes the handbook beside the bible file, in one step, and gives its path."""
    path = bible_path.parent / HANDBOOK_FILE
    write_text_atomically(path, handbook_html(bible, read_style()))
    LOG.info("wrote the handbook of %s to %s", bible.series_id, path)
    return path


def handbook_html(bible: Bible, style: str) -> str:
    """The whole page; image paths stay relative to the bible's folder, where the page lies."""
    if not isinstance(bible, Bible):
        raise ValueError(f"a handbook is made from a loaded Bible, got {bible!r}")
    return _Handbook(bible).page(style)


def _text(value: object) -> str:
    return escape(str(value))


def _amount(value: float) -> str:
    """A measure as people write it: 14, not 14.0."""
    return f"{value:g}"


def _field_list(pairs: Iterable[tuple[str, object | None]]) -> str:
    rows = "".join(
        f"<dt>{_text(name)}</dt><dd>{_text(value)}</dd>"
        for name, value in pairs
        if value is not None
    )
    return f"<dl>{rows}</dl>" if rows else ""


def _table(headers: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    """A table of cells that are HTML already; the headers are plain text."""
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    if not body:
        return '<p class="quiet">None.</p>'
    head = "".join(f"<th>{_text(each)}</th>" for each in headers)
    return f'<div class="scroll"><table><tr>{head}</tr>{body}</table></div>'


def _status(word: str) -> str:
    return f'<span class="status-{_text(word)}">{_text(word)}</span>'


def _state_span(state: SubjectState) -> str:
    started = day_text(state.from_story_time)
    return started if state.until is None else f"{started}, until {day_text(state.until)}"


def _episode_ref(number: int | None) -> str:
    return "" if number is None else f"e{number:02d}"


def _image(file: str, caption: str) -> str:
    if _NOT_RELATIVE.match(file):
        caption = f"{file} (not shown: not a relative path)"
        return f"<figure><figcaption>{_text(caption)}</figcaption></figure>"
    source = quote(PurePosixPath(file).as_posix(), safe="/._-~")
    return (
        f'<figure><img src="{_text(source)}" alt="{_text(caption)}" loading="lazy">'
        f"<figcaption>{_text(caption)}</figcaption></figure>"
    )


def _pages(title: str, items: Sequence[str], label: Iterable[tuple[str, str]]) -> str:
    """Items in pages of EPISODES_PER_PAGE, each a fold of its own; the last page stands open."""
    labels = list(label)
    if not items:
        return '<p class="quiet">None.</p>'
    folds = []
    for first in range(0, len(items), EPISODES_PER_PAGE):
        last = min(first + EPISODES_PER_PAGE, len(items)) - 1
        opened = " open" if last == len(items) - 1 else ""
        name = f"{title} {labels[first][0]} to {labels[last][1]}"
        body = "".join(items[first : last + 1])
        folds.append(
            f"<details{opened}><summary>{_text(name)}</summary>"
            f'<div class="page">{body}</div></details>'
        )
    return "".join(folds)


class _Handbook:
    def __init__(self, bible: Bible) -> None:
        self._bible = bible

    def page(self, style: str) -> str:
        bible = self._bible
        sections = (
            ("world", "World", self._world()),
            ("cast", "Cast", self._subjects(bible.cast)),
            ("places", "Places", self._subjects(bible.places)),
            ("props", "Props", self._subjects(bible.props)),
            ("library", "Library", self._library()),
            ("episodes", "Episodes in release order", self._release_order()),
            ("story", "Episodes in story order", self._story_order()),
            ("loops", "Loops", self._loops()),
            ("secrets", "Secrets", self._secrets()),
            ("irony", "Irony gaps", self._irony_gaps()),
            ("payoffs", "Payoffs", self._payoffs()),
            ("window", "Window", self._window()),
            ("retcons", "Retcons", self._retcons()),
            ("rulings", "Rulings", self._rulings()),
            ("edits", "Edits", self._edits()),
        )
        nav = "".join(f'<a href="#{key}">{_text(title)}</a>' for key, title, _ in sections)
        body = "".join(
            f'<section id="{key}"><h2>{_text(title)}</h2>{html}</section>'
            for key, title, html in sections
        )
        return (
            "<!doctype html>\n"
            '<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="color-scheme" content="light dark">'
            f"<title>{_text(bible.title)}: series handbook</title>"
            f"<style>\n{style}</style></head><body>"
            f"<header><h1>{_text(bible.title)}</h1>"
            f'<p class="quiet">{_text(bible.kind.value)} series {_text(bible.series_id)}, '
            f"made from its bible; {len(bible.log)} writes in the log, the last on "
            f"{_text(bible.log[-1].at)}.</p><nav>{nav}</nav></header>"
            f"<main>{body}</main></body></html>\n"
        )

    def _world(self) -> str:
        bible = self._bible
        shape = bible.format
        band = shape.runtime_band
        loudness = shape.loudness_target
        identity = _field_list(
            (
                ("Premise", bible.premise),
                ("Endgame", bible.endgame),
                ("Runtime", f"{_amount(band.min_s)} to {_amount(band.max_s)} s"),
                ("Family", shape.family),
                ("Structure", shape.structure_template),
                ("Platform", shape.platform),
                ("Aspect", shape.aspect_ratio),
                ("Resolution", shape.resolution),
                (
                    "Loudness",
                    None
                    if loudness is None
                    else f"{_amount(loudness.integrated_lufs)} LUFS"
                    + (
                        ""
                        if loudness.true_peak_dbtp is None
                        else f", true peak {_amount(loudness.true_peak_dbtp)} dBTP"
                    ),
                ),
                ("Style", bible.style.style_line),
                ("Palette", bible.style.palette.value),
                (
                    "Style family",
                    None if bible.style.style_family is None else bible.style.style_family.value,
                ),
            )
        )
        rules = _table(
            ("Rule", "Text", "Since"),
            (
                (
                    _text(rule.id),
                    _text(rule.text),
                    _text(_episode_ref(rule.since_episode) or "the start"),
                )
                for rule in bible.rules
            ),
        )
        standing = _table(
            ("Fact", "Subject", "Kind", "From", "Value"),
            (self._fact_row(fact) for fact in bible.facts if fact.source is FactSource.BIBLE),
        )
        return (
            f'<div class="card">{identity}</div><h3>World rules</h3>{rules}'
            f"<h3>Facts the bible sets</h3>{standing}"
        )

    def _subjects(self, subjects: Sequence[SeriesCharacter | SeriesPlace | SeriesProp]) -> str:
        if not subjects:
            return '<p class="quiet">None.</p>'
        return "".join(self._subject(each) for each in subjects)

    def _subject(self, subject: SeriesCharacter | SeriesPlace | SeriesProp) -> str:
        if isinstance(subject, SeriesCharacter):
            fields = self._character_fields(subject)
            marks = self._marks(subject.status)
        elif isinstance(subject, SeriesPlace):
            place = subject.place
            fields = _field_list(
                (
                    ("Look", place.spec),
                    ("Time of day", place.time_of_day),
                    ("Lighting", place.lighting),
                    (
                        "Light",
                        "; ".join(f"{each.source} from {each.side.value}" for each in place.light)
                        or None,
                    ),
                    ("Close", place.close_spec),
                )
            )
            marks = self._marks(subject.status)
        else:
            prop = subject.prop
            size = None
            if prop.size_cm is not None and prop.size_axis is not None:
                size = f"{_amount(prop.size_cm)} cm of {prop.size_axis.value}"
            fields = _field_list(
                (("Look", prop.spec), ("Size", size), ("Why it matters", prop.reason))
            )
            marks = self._marks(subject.status)
        states = _table(
            ("State", "From", "Episode", "Parent", "What changes, and why", "Tracked", "Plates"),
            (self._state_row(subject.id, state) for state in subject.states),
        )
        return (
            f'<div class="card" id="{_text(subject.kind.value)}-{_text(subject.id)}">'
            f'<h3>{_text(subject.name)} <span class="quiet">{_text(subject.id)}</span></h3>'
            f"{fields}{marks}{states}</div>"
        )

    def _character_fields(self, entry: SeriesCharacter) -> str:
        character = entry.character
        anchors = character.identity_anchors or IdentityAnchors()
        voice = character.voice or CharacterVoice()
        shared = entry.shared
        person = entry.person
        consent = None
        if person is not None:
            consent = (
                "no consent recorded"
                if person.consent is None
                else f"given {person.consent.recorded_at} for {person.consent.scope}: "
                f"“{person.consent.words}”"
            )
        return _field_list(
            (
                ("Role", character.role),
                ("Sex", anchors.sex),
                ("Age", anchors.age_range),
                ("Hair", anchors.hair),
                ("Outfit", anchors.outfit),
                ("Expression", anchors.base_expression),
                ("Build", anchors.build),
                (
                    "Height",
                    None if character.height_cm is None else f"{_amount(character.height_cm)} cm",
                ),
                ("Silhouette", character.silhouette_hook),
                ("Voice", voice.description or voice.profile),
                (
                    "Looks",
                    "; ".join(f"{look.id}: {look.outfit}" for look in character.looks) or None,
                ),
                ("Real person", consent),
                (
                    "Sources",
                    None
                    if person is None or not person.sources
                    else f"{len(person.sources)} files by sha256",
                ),
                (
                    "Shared from",
                    None
                    if shared is None
                    else f"{shared.series_id} ({shared.id}), pinned to {shared.bible_sha[:12]}",
                ),
            )
        )

    def _marks(
        self, marks: Sequence[StatusMark[CastStatus]] | Sequence[StatusMark[ThingStatus]]
    ) -> str:
        if not marks:
            return ""
        rows = (
            (
                _status(mark.status.value),
                _text(day_text(mark.from_story_time)),
                _text(_episode_ref(mark.episode)),
                self._fact_cell(mark.fact),
            )
            for mark in marks
        )
        return _table(("Status", "From", "Episode", "Fact"), rows)

    def _state_row(self, subject_id: str, state: SubjectState) -> tuple[str, ...]:
        changes = state.changes
        what = (
            ""
            if changes is None
            else "; ".join(f"{name}: {value}" for name, value in changes_told(changes))
        )
        plates = [
            plate
            for plate in self._bible.library.plates
            if plate.subject == subject_id and plate.state == state.id
        ]
        figures = "".join(_image(plate.file, f"{plate.view} ({plate.id})") for plate in plates)
        tracked = ", ".join(f"{each.state} {each.level}" for each in state.tracked)
        why = f'<span class="quiet">{_text(state.reason)}</span>' if state.reason else ""
        return (
            _text(state.id),
            _text(_state_span(state)),
            _text(_episode_ref(state.episode)),
            _text(state.parent or ""),
            "<br>".join(part for part in (_text(what), why) if part),
            _text(tracked),
            f'<div class="plates">{figures}</div>' if figures else "",
        )

    def _library(self) -> str:
        library = self._bible.library
        plates = _table(
            ("Plate", "Subject", "State", "View", "Edit of", "Made by", "File"),
            (self._plate_row(plate) for plate in library.plates),
        )
        clips = _field_list(
            (
                (
                    "Look",
                    None
                    if library.look is None
                    else f"{library.look.kind.value} {library.look.file}",
                ),
                ("Intro", None if library.intro is None else _clip_text(library.intro)),
                ("Outro", None if library.outro is None else _clip_text(library.outro)),
            )
        )
        return (f'<div class="card">{clips}</div>' if clips else "") + plates + self._items()

    def _items(self) -> str:
        """The music, sounds, footage, graphics and voices made once, each kind a table of its own
        and none shown for a kind the library holds nothing of."""
        library = self._bible.library
        kinds = (
            (
                "Music",
                ("Id", "Role", "Length", "Loudness", "Rights", "Made by", "File"),
                [_music_row(each) for each in library.music],
            ),
            (
                "Sounds",
                ("Id", "Kind", "Length", "Place", "Made by", "File"),
                [_sound_row(each) for each in library.sounds],
            ),
            (
                "Footage",
                ("Id", "Length", "Size", "Rate", "Sound", "Shows", "Made by", "File"),
                [_footage_row(each) for each in library.footage],
            ),
            (
                "Graphics",
                ("Id", "Kind", "Size", "Alpha", "Slots", "File"),
                [_graphic_row(each) for each in library.graphics],
            ),
            (
                "Voices",
                ("Id", "Character", "Model", "Origin", "Embedding", "Reference line"),
                [_voice_row(each) for each in library.voices],
            ),
        )
        return "".join(
            f"<h3>{title}</h3>{_table(head, rows)}" for title, head, rows in kinds if rows
        )

    def _plate_row(self, plate: Plate) -> tuple[str, ...]:
        return (
            _text(plate.id),
            _text(plate.subject),
            _text(
                plate.state
                if plate.pending_episode is None
                else f"{plate.state} (waits for e{plate.pending_episode:02d})"
            ),
            _text(plate.view),
            _text(plate.parent_plate or ""),
            _text(plate.made_by or ""),
            _text(plate.file),
        )

    def _release_order(self) -> str:
        episodes = sorted(self._bible.episodes, key=lambda each: each.number)
        entries = [self._episode_entry(each) for each in episodes]
        labels = [(_episode_ref(each.number), _episode_ref(each.number)) for each in episodes]
        return _pages("Episodes", entries, labels)

    def _story_order(self) -> str:
        timed = [each for each in self._bible.episodes if each.story_time is not None]
        timed.sort(key=lambda each: (_start_of(each), each.number))
        rows = [
            f"<p><strong>{_text(span_text(_span_of(each)))}</strong>: "
            f"{_text(_episode_ref(each.number))} {_text(each.title or '')} "
            f"{_status(each.status.value)}</p>"
            for each in timed
        ]
        labels = [(day_text(_start_of(each)), day_text(_span_of(each).end)) for each in timed]
        untimed = len(self._bible.episodes) - len(timed)
        note = (
            f'<p class="quiet">{untimed} planned episodes have no story time yet.</p>'
            if untimed
            else ""
        )
        return _pages("Story", rows, labels) + note

    def _episode_entry(self, episode: Episode) -> str:
        bible = self._bible
        when = "no story time yet" if episode.story_time is None else span_text(episode.story_time)
        events = "".join(
            f"<li>{_text(day_text(event.story_time))}: {_text(event.summary)}</li>"
            for event in bible.events
            if event.episode == episode.number
        )
        established = [fact for fact in bible.facts if fact.episode == episode.number]
        facts = _table(
            ("Fact", "Subject", "Kind", "From", "Value"),
            (self._fact_row(fact) for fact in established),
        )
        folder = f' <span class="quiet">{_text(episode.folder)}</span>' if episode.folder else ""
        return (
            f'<div class="card" id="{_text(_episode_ref(episode.number))}">'
            f"<h3>{_text(_episode_ref(episode.number))} {_text(episode.title or '')} "
            f"{_status(episode.status.value)}</h3>"
            f"<p>{_text(when)}{folder}</p>"
            + (f"<ul>{events}</ul>" if events else "")
            + (facts if established else "")
            + "</div>"
        )

    def _fact_row(self, fact: CanonFact) -> tuple[str, ...]:
        value = _text(fact.value)
        if fact.superseded_by is not None:
            successor = _text(fact.superseded_by)
            value = f'<span class="superseded">{value}</span> (superseded by {successor})'
        return (
            _text(fact.id),
            _text(fact.subject),
            _text(fact.kind.value),
            _text(day_text(fact.story_time)),
            value,
        )

    def _fact_cell(self, fact_id: str | None) -> str:
        if fact_id is None:
            return ""
        fact = self._bible.facts_by_id.get(fact_id)
        return _text(fact_id if fact is None else f"{fact_id}: {fact.value}")

    def _loops(self) -> str:
        return _table(
            ("Loop", "Weight", "Question", "Opened", "Window", "Closed"),
            (
                (
                    _text(loop.id),
                    _text(loop.weight.value),
                    _text(loop.text),
                    _text(_episode_ref(loop.opened_in)),
                    _text(f"{_episode_ref(loop.window.first)} to {_episode_ref(loop.window.last)}"),
                    _status("open")
                    if loop.closed_in is None
                    else _text(_episode_ref(loop.closed_in)),
                )
                for loop in self._bible.loops
            ),
        )

    def _secrets(self) -> str:
        return _table(
            ("Secret", "What", "Who knows, since", "Revealed"),
            (
                (
                    _text(secret.id),
                    _text(secret.text),
                    "<br>".join(
                        _text(f"{self._name(each.who)} since {day_text(each.since)}")
                        for each in sorted(secret.known_by, key=lambda each: each.since)
                    ),
                    _text(_episode_ref(secret.revealed_in) or "hidden"),
                )
                for secret in self._bible.secrets
            ),
        )

    def _irony_gaps(self) -> str:
        return _table(
            ("Gap", "What the audience knows", "Unaware", "Secret", "Reveal", "Closed"),
            (
                (
                    _text(gap.id),
                    _text(gap.text),
                    _text(", ".join(self._name(each) for each in gap.unaware)),
                    _text(gap.secret or ""),
                    _text(_episode_ref(gap.reveal_in)),
                    _text(_episode_ref(gap.closed_in)),
                )
                for gap in self._bible.irony_gaps
            ),
        )

    def _payoffs(self) -> str:
        return _table(
            ("Payoff", "On", "Set up", "Buildup", "Pays off", "Due", "Paid"),
            (
                (
                    _text(payoff.id),
                    _text(payoff.target),
                    _text(_episode_ref(payoff.setup_in)),
                    _text(payoff.buildup or ""),
                    _text(payoff.payoff),
                    _text(_episode_ref(payoff.due_in)),
                    _text(_episode_ref(payoff.paid_in)),
                )
                for payoff in self._bible.payoffs
            ),
        )

    def _window(self) -> str:
        return _table(
            ("Episode", "Purpose", "Focus", "Loops", "Secrets", "Payoffs", "Tension"),
            (
                (
                    _text(_episode_ref(slot.episode)),
                    _text(slot.purpose),
                    _text(self._name(slot.focus)),
                    _text(", ".join(slot.loops)),
                    _text(", ".join(slot.secrets)),
                    _text(", ".join(slot.payoffs)),
                    _text(f"{slot.tension} of 5"),
                )
                for slot in self._bible.window
            ),
        )

    def _retcons(self) -> str:
        bible = self._bible
        cards = []
        for retcon in bible.retcons:
            added = [fact for fact in bible.facts if fact.retcon == retcon.id]
            replaced = [
                fact for fact in bible.facts if fact.superseded_by in {each.id for each in added}
            ]
            facts = _table(
                ("Fact", "Subject", "Kind", "From", "Value"),
                (self._fact_row(fact) for fact in (*replaced, *added)),
            )
            episodes = ", ".join(_episode_ref(each) for each in retcon.episodes) or "none"
            cards.append(
                f'<div class="card"><h3>{_text(retcon.id)}</h3>{self._words(retcon.log)}'
                + _field_list(
                    (
                        ("Reason", retcon.reason),
                        ("From", day_text(retcon.from_story_time)),
                        ("Episodes affected", episodes),
                    )
                )
                + facts
                + "</div>"
            )
        return "".join(cards) or '<p class="quiet">None.</p>'

    def _rulings(self) -> str:
        cards = [
            f'<div class="card"><h3>{_text(ruling.id)}: {_text(ruling.rule)} in '
            f"{_text(_episode_ref(ruling.episode))}</h3>{self._words(ruling.log)}"
            + _field_list((("At", ruling.path), ("Finding", ruling.quote)))
            + "</div>"
            for ruling in self._bible.rulings
        ]
        counts: dict[str, int] = {}
        for ruling in self._bible.rulings:
            counts[ruling.rule] = counts.get(ruling.rule, 0) + 1
        tally = ", ".join(f"{rule}: {count}" for rule, count in sorted(counts.items()))
        summary = f'<p class="quiet">Rulings per rule: {_text(tally)}.</p>' if tally else ""
        return summary + ("".join(cards) or '<p class="quiet">None.</p>')

    def _edits(self) -> str:
        cards = [
            f'<div class="card"><h3>{_text(edit.id)}</h3>{self._words(edit.log)}'
            f"<pre>{_text(chr(10).join(edit.diff))}</pre></div>"
            for edit in self._bible.edits
        ]
        return "".join(cards) or '<p class="quiet">None.</p>'

    def _words(self, write: int) -> str:
        entry: LogEntry = self._bible.log[write - 1]
        return (
            f'<p class="quiet">{_text(entry.at)}, {_text(entry.command)}</p>'
            f"<blockquote>{_text(entry.words)}</blockquote>"
        )

    def _name(self, character_id: str) -> str:
        character = self._bible.character(character_id)
        return character_id if character is None else character.name


def _music_row(item: LibraryMusic) -> tuple[str, ...]:
    return (
        _text(item.id),
        _text(item.role.value),
        _text(f"{_amount(item.length_s)} s"),
        _text(f"{_amount(item.loudness_lufs)} LUFS"),
        _text(item.rights or ""),
        _text(item.made_by or ""),
        _text(item.file),
    )


def _sound_row(item: LibrarySound) -> tuple[str, ...]:
    return (
        _text(item.id),
        _text(item.kind.value),
        _text(f"{_amount(item.length_s)} s"),
        _text(item.place or ""),
        _text(item.made_by or ""),
        _text(item.file),
    )


def _footage_row(item: LibraryFootage) -> tuple[str, ...]:
    sound = "with sound" if item.has_audio else "silent"
    return (
        _text(item.id),
        _text(f"{_amount(item.length_s)} s"),
        _text(f"{item.size.width}x{item.size.height}"),
        _text(f"{_amount(item.fps)} fps"),
        _text(f"{sound} graded" if item.graded else sound),
        _text(", ".join(item.shows)),
        _text(item.made_by or ""),
        _text(item.file),
    )


def _graphic_row(item: LibraryGraphic) -> tuple[str, ...]:
    return (
        _text(item.id),
        _text(item.kind.value.replace("_", " ")),
        _text(f"{item.size.width}x{item.size.height}"),
        _text("alpha" if item.alpha else "opaque"),
        _text(", ".join(item.fields)),
        _text(item.file),
    )


def _voice_row(item: LibraryVoice) -> tuple[str, ...]:
    return (
        _text(item.id),
        _text(item.character),
        _text(item.profile),
        _text(item.origin.value),
        _text(item.embedding.file if item.embedding else ""),
        _text(item.reference_line.file if item.reference_line else ""),
    )


def _clip_text(clip: SeriesClip) -> str:
    return f"{clip.file}, {_amount(clip.length_s)} s"


def _span_of(episode: Episode) -> StorySpan:
    if episode.story_time is None:
        raise ValueError(f"episode {episode.number} has no story time")
    return episode.story_time


def _start_of(episode: Episode) -> StoryTime:
    return _span_of(episode).start
