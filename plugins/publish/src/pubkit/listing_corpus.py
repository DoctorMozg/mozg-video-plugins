"""The words a listing may rest on, gathered from a production package and its script."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Final

from pubkit.contract_schema import bundled_contract, pinned_version, version_problem
from pubkit.errors import PackageError
from pubkit.listing_subject import Corpus
from pubkit.strict_json import StrictJsonError, read_json_file
from pubkit.textfile import decode_utf8, read_capped

LOG = logging.getLogger(__name__)

CONTRACT: Final = "production-package"
MAX_SCRIPT_BYTES: Final = 1_000_000
_SHOWN_BREAKS: Final = 3
_BRIEF_WORDS: Final = ("idea", "outcome", "audience", "tone", "language")


def read_package(path: Path) -> Mapping[str, object]:
    """The package file at `path`, held to the production-package contract. An older minor is held
    to the pinned schema as it stands, since a minor only adds fields."""
    try:
        document = read_json_file(path, "the package file")
    except (StrictJsonError, OSError) as error:
        raise PackageError(str(error)) from error
    if not isinstance(document, dict):
        raise PackageError(f"{path} holds no package: its JSON is not an object")
    problem = version_problem(document.get("contract_version"), CONTRACT)
    if problem:
        raise PackageError(f"{path} breaks the {CONTRACT} contract: {problem}")
    breaks = bundled_contract(CONTRACT).validate(
        {**document, "contract_version": pinned_version(CONTRACT)}
    )
    if breaks:
        shown = "; ".join(f"{each.path or '$'} {each.message}" for each in breaks[:_SHOWN_BREAKS])
        raise PackageError(f"the package {path} breaks the {CONTRACT} contract: {shown}")
    return document


def read_film(path: Path, script: Path | None = None) -> Corpus:
    """The corpus of the film whose package is at `path`, with the script file it names or, when
    given, `script` in its place."""
    package = read_package(path)
    return corpus_of(package, _chosen_script(path, package, script))


def read_film_lines(path: Path, script: Path | None = None) -> list[str]:
    """The lines of `film_lines` for the package file at `path`, with the script file it names or,
    when given, `script` in its place."""
    package = read_package(path)
    return film_lines(package, _chosen_script(path, package, script))


def _chosen_script(
    package_file: Path, package: Mapping[str, object], script: Path | None
) -> str | None:
    if script is None:
        return _script_text(package_file, package)
    return _read_script(script)


def corpus_of(package: Mapping[str, object], script_text: str | None = None) -> Corpus:
    """Everything the film states: the brief's own words, the story, the cast, the narration and
    the script, with the ids a listing may cite and the numbers the film itself gives."""
    if not isinstance(package, Mapping):
        raise ValueError(f"package must be a mapping, got {package!r}")
    link = _section(_section(package, "brief"), "call_to_action").get("link")
    episode = _section(_section(package, "brief"), "series").get("episode")
    return Corpus.of_texts(
        _texts(package, script_text),
        _ids(package),
        link.strip() if isinstance(link, str) else "",
        episode if isinstance(episode, int) else None,
    )


def _script_text(package_file: Path, package: Mapping[str, object]) -> str | None:
    script = _section(package, "script")
    name = script.get("file")
    if not isinstance(name, str) or not name.strip():
        return None
    named = Path(name)
    if named.is_absolute() or ".." in named.parts:
        raise PackageError(f"the script of {package_file} is named {name!r}, which is not below it")
    return _read_script(package_file.parent / named)


def _read_script(path: Path) -> str:
    data = read_capped(path, "script file", MAX_SCRIPT_BYTES, PackageError)
    return decode_utf8(data, "script file", path, PackageError)


def _section(node: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = node.get(key)
    return value if isinstance(value, Mapping) else {}


def _items(node: Mapping[str, object], key: str) -> Iterator[Mapping[str, object]]:
    value = node.get(key)
    if isinstance(value, list):
        yield from (each for each in value if isinstance(each, Mapping))


def _strings(item: Mapping[str, object], *keys: str) -> Iterator[str]:
    for key in keys:
        value = item.get(key)
        if isinstance(value, str) and value:
            yield value


def _texts(package: Mapping[str, object], script_text: str | None) -> Iterator[str]:
    brief = _section(package, "brief")
    yield from _strings(brief, "idea", "outcome", "audience", "tone")
    for key in ("keywords", "claims"):
        yield from (each for each in brief.get(key, []) if isinstance(each, str))  # type: ignore[attr-defined]
    runtime = brief.get("runtime_s")
    if isinstance(runtime, int | float):
        yield f"{runtime:g}"
    yield from _ad_words(brief)
    series = _section(brief, "series")
    if series:
        yield from (each.replace("-", " ") for each in _strings(series, "series_id"))
        if "episode" in series:
            yield str(series["episode"])
    script = _section(package, "script")
    for beat in _items(script, "beats"):
        yield from _strings(beat, "state_change", "function")
    for fact in _items(script, "facts"):
        yield from _strings(fact, "subject", "value")
    for character in _items(package, "characters"):
        yield from _strings(character, "name", "role")
    for key in ("locations", "props"):
        for item in _items(package, key):
            yield from _strings(item, "name")
    for scene in _items(package, "scenes"):
        yield from _strings(scene, "title")
    for line in _items(package, "narration"):
        yield from _strings(line, "text")
    if script_text is not None:
        yield script_text


def _ad_words(brief: Mapping[str, object]) -> Iterator[str]:
    """What an ad's brief makes the film say: the call to action and its link, the brand's name
    and the legal lines, which the end card and the supers show."""
    yield from _strings(_section(brief, "call_to_action"), "text", "link")
    yield from _strings(_section(brief, "brand"), "name")
    for line in _items(brief, "legal"):
        yield from _strings(line, "text")


def _ids(package: Mapping[str, object]) -> Iterator[str]:
    script = _section(package, "script")
    for items in (
        _items(script, "beats"),
        _items(script, "facts"),
        _items(package, "narration"),
        _items(package, "shots"),
        _items(package, "scenes"),
    ):
        yield from (each for item in items for each in _strings(item, "id"))


def film_lines(package: Mapping[str, object], script_text: str | None = None) -> list[str]:
    """What the film holds, one sentence to a line behind the id that holds it, for the facts a
    text is held to and for a judge to read. The script follows with numbered lines."""
    brief = _section(package, "brief")
    lines = [
        f"brief.{key}: {value}" for key, value in brief.items() if key in _BRIEF_WORDS and value
    ]
    series = _section(brief, "series")
    if series:
        lines.append(f"brief.series: {series.get('series_id')}, episode {series.get('episode')}")
    action = _section(brief, "call_to_action")
    if action:
        lines.append(f"brief.call_to_action: {' - '.join(_strings(action, 'text', 'link'))}")
    for line in _items(brief, "legal"):
        lines.append(f"{line.get('id')} (legal): {line.get('text')}")
    script = _section(package, "script")
    for beat in _items(script, "beats"):
        said = "; ".join(_strings(beat, "function", "state_change"))
        lines.append(f"{beat.get('id')} (beat): {said}")
    for fact in _items(script, "facts"):
        lines.append(f"{fact.get('id')} (fact): {fact.get('subject')} - {fact.get('value')}")
    for line in _items(package, "narration"):
        lines.append(f"{line.get('id')} (narration): {line.get('text')}")
    for scene in _items(package, "scenes"):
        lines.append(f"{scene.get('id')} (scene): {scene.get('title')}")
    for shot in _items(package, "shots"):
        lines.append(f"{shot.get('id')} (shot): {shot.get('action')}")
    if script_text:
        lines.append("script:")
        lines.extend(
            f"{number:4d}  {text}" for number, text in enumerate(script_text.splitlines(), 1)
        )
    return lines
