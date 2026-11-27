"""A long series bible made up for the speed and scale tests: one closed episode a story day."""

from __future__ import annotations

import hashlib

from document_edits import Json

CHARACTERS = 8
PROPS = 10
# Every so many episodes a character changes state, and a prop changes hands.
STATE_EVERY = 20
HANDS_EVERY = 5
SECRETS = 50
VIEWS = ("front", "profile_left")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _day(day: int) -> Json:
    return {"day": day}


def long_bible(episodes: int = 200) -> Json:
    """A fiction bible of `episodes` closed episodes, episode n on story day n, with states and
    plates per character, props that change hands, loops, secrets, events and a log.
    """
    cast = [_character(index, episodes) for index in range(CHARACTERS)]
    props = [
        {"id": f"p{index}", "name": f"prop {index}", "states": [_state("base", 1)]}
        for index in range(PROPS)
    ]
    facts, events = _facts_and_events(episodes)
    return {
        "contract_version": "0.1.0",
        "series_id": "long-run",
        "title": "Long Run",
        "kind": "fiction",
        "language": "en",
        "premise": "A long run of short episodes, made up to measure the canon index.",
        "format": {
            "runtime_band": {"min_s": 30, "max_s": 45},
            "platform": "tiktok",
            "aspect_ratio": "9:16",
        },
        "style": {"style_line": "Flat test colours."},
        "cast": cast,
        "places": [{"id": "yard", "name": "the yard", "states": [_state("base", 1)]}],
        "props": props,
        "library": {"plates": _plates(cast)},
        "episodes": [_episode(number) for number in range(1, episodes + 1)],
        "facts": facts,
        "loops": [_loop(number, episodes) for number in range(1, episodes + 1)],
        "secrets": [_secret(index, episodes) for index in range(SECRETS)],
        "events": events,
        "log": [
            {"at": "2026-11-05T09:00:00Z", "command": "dramakit series init", "words": "Start."},
            *(
                {
                    "at": "2026-11-05T10:00:00Z",
                    "command": f"dramakit series close {number}",
                    "words": f"Close {number}.",
                }
                for number in range(1, episodes + 1)
            ),
        ],
    }


def _state(name: str, day: int, parent: str | None = None) -> Json:
    state: Json = {"id": name, "from_story_time": _day(day)}
    if parent is not None:
        state |= {"parent": parent, "changes": {"outfit": f"the outfit of {name}"}}
    return state


def _character(index: int, episodes: int) -> Json:
    states = [_state("s0", 1)]
    for step in range(1, episodes // STATE_EVERY):
        states.append(_state(f"s{step}", step * STATE_EVERY + 1, parent=f"s{step - 1}"))
    character: Json = {"id": f"c{index}", "name": f"Character {index}", "states": states}
    if index == CHARACTERS - 1:
        character["status"] = [
            {"status": "active", "from_story_time": _day(1)},
            {"status": "dead", "from_story_time": _day(episodes // 2), "fact": "c-last-dies"},
        ]
    return character


def _plates(cast: list[Json]) -> list[Json]:
    plates = []
    for character in cast:
        for state in character["states"]:
            for view in VIEWS:
                plate_id = f"{character['id']}-{state['id']}-{view}"
                plate: Json = {
                    "id": plate_id,
                    "subject": character["id"],
                    "state": state["id"],
                    "view": view,
                    "file": f"../library/plates/{character['id']}/{state['id']}/{view}.png",
                    "sha256": _sha(plate_id),
                }
                if "parent" in state:
                    plate["parent_plate"] = f"{character['id']}-{state['parent']}-{view}"
                plates.append(plate)
    return plates


def _episode(number: int) -> Json:
    folder = f"../episodes/e{number:03d}"
    return {
        "number": number,
        "status": "closed",
        "story_time": {"start": _day(number), "end": _day(number)},
        "folder": folder,
        "package": {"file": f"{folder}/drama/package.json", "sha256": _sha(folder)},
    }


def _facts_and_events(episodes: int) -> tuple[list[Json], list[Json]]:
    facts: list[Json] = []
    events: list[Json] = []
    for number in range(1, episodes + 1):
        cited = [f"f{number}"]
        facts.append(_fact(f"f{number}", f"c{number % CHARACTERS}", "free", number))
        if number % HANDS_EVERY == 1:
            for prop in range(PROPS):
                fact = _fact(
                    f"h{number}-{prop}", f"c{(number + prop) % CHARACTERS}", "holds", number
                )
                fact["object_id"] = f"p{prop}"
                facts.append(fact)
                cited.append(fact["id"])
        events.append(
            {
                "id": f"ev{number}",
                "episode": number,
                "story_time": _day(number),
                "summary": f"What happens in episode {number}.",
                "facts": cited,
            }
        )
    facts.append(_fact("c-last-dies", f"c{CHARACTERS - 1}", "alive", episodes // 2))
    # Each hand-over supersedes the one before it, so one holder holds at a time.
    holds = {fact["id"]: fact for fact in facts if fact["kind"] == "holds"}
    for fact_id, fact in holds.items():
        number, prop = fact_id[1:].split("-")
        later = f"h{int(number) + HANDS_EVERY}-{prop}"
        if later in holds:
            fact["superseded_by"] = later
    return facts, events


def _fact(fact_id: str, subject: str, kind: str, number: int) -> Json:
    return {
        "id": fact_id,
        "subject": subject,
        "subject_id": subject,
        "kind": kind,
        "value": f"{kind} fact {fact_id}",
        "story_time": _day(number),
        "source": "episode",
        "episode": number,
    }


def _loop(number: int, episodes: int) -> Json:
    loop: Json = {
        "id": f"loop{number}",
        "text": f"The question episode {number} leaves open.",
        "weight": "major" if number % 10 == 0 else "minor",
        "opened_in": number,
        "window": {"first": number + 1, "last": number + 5},
    }
    # Every third loop is still open at the end of the run.
    if number % 3 and number + 3 <= episodes:
        loop["closed_in"] = number + 3
    return loop


def _secret(index: int, episodes: int) -> Json:
    first = 1 + index * episodes // SECRETS
    return {
        "id": f"secret{index}",
        "text": f"Secret number {index}.",
        "known_by": [
            {"who": f"c{index % CHARACTERS}", "since": _day(first)},
            {"who": f"c{(index + 1) % CHARACTERS}", "since": _day(first + 7)},
        ],
    }
