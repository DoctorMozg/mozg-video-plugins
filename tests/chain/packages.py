"""Pieces made from the harbour example by a few edits: the cases the examples do not show."""

from __future__ import annotations

import copy

from .workshop import Json, example

LIP_SYNC_SHOT = "s02"
LIP_SYNC_LINE = "narration_s02"
SONG_FILE = "song.flac"
SONG_LENGTH_S = 16
# The music cue of the harbour example; in the song piece it says where the song plays.
MUSIC_CUE = "cue_bed"

TALK_SHOT = "s01"
TALK_LINE = "narration_s01"
TALK_FRAME = "frame-talk"
CLOSING_SHOT = "s02"
ROOM = "room"
KETTLE = "kettle"
MOUTH = "mouth"
MOUTH_FRAME = "frame-mouth"
# The inserts show nobody, so on H3 Max only a first frame drawn over the plate carries the set.
ROOM_FRAME = "frame-room"
KETTLE_FRAME = "frame-kettle"
# Seconds after the start of the talking shot where each insert starts.
ROOM_AT_S = 2.5
KETTLE_AT_S = 5.0
MOUTH_AT_S = 7.0
# H3 Max makes whole seconds, 2 at the least: the room is one whole take, the kettle shows 1 s of
# a take of 2 s, and the mouth shows 1.5 s of a take of 2 s that starts a quarter second in.
ROOM_S = 2
KETTLE_S = 1
MOUTH_S = 1.5
MOUTH_TAKE_S = 2
MOUTH_IN_S = 0.25
MOUTH_OUT_S = 1.75
TALK_S = 10
CLOSING_S = 2
MAIN_LINE_S = TALK_S + CLOSING_S


def lip_sync_package() -> Json:
    """The harbour piece where the fisherman says a line to the camera in lip-sync delivery."""
    package = example("harbour-morning")
    package["package_id"] = "harbour-talk"
    fisherman = next(each for each in package["characters"] if each["id"] == "fisherman")
    fisherman["voice"] = {
        "profile": "eleven_v3@1",
        "voice_id": "Adam",
        "description": "gruff and warm",
    }
    shot = next(each for each in package["shots"] if each["id"] == LIP_SYNC_SHOT)
    shot["audio_content"] = "speech_lipsync"
    shot["speech_ref"] = LIP_SYNC_LINE
    package["narration"].append(
        {
            "id": LIP_SYNC_LINE,
            "shot_id": LIP_SYNC_SHOT,
            "scene_id": shot["scene_id"],
            "speaker_ref": "fisherman",
            "text": "Morning, old girl.",
            "tts_text": "[low] Morning, old girl.",
            "delivery_mode": "lip_sync",
            "est_duration_s": 3.0,
        }
    )
    return package


def song_package() -> Json:
    """The harbour piece cut to a song of the user, which plays where the music cue says."""
    package = example("harbour-morning")
    package["package_id"] = "harbour-song"
    package["brief"]["song"] = {"file": SONG_FILE, "length_s": SONG_LENGTH_S}
    cue = next(each for each in package["audio_cues"] if each["id"] == MUSIC_CUE)
    cue["source"] = "user"
    cue["intent"] = "the song plays under the whole piece"
    return package


def insert_package() -> Json:
    """The fisherman talks to the camera for 10 s on H3 Max, and three inserts cover his picture."""
    package = example("harbour-morning")
    package["package_id"] = "harbour-inserts"
    brief = package["brief"]
    brief.update(
        runtime_s=MAIN_LINE_S,
        generator_profile="h3-max@1",
        resolution="768p",
        idea="A fisherman tells the camera about his morning; the hut and a kettle show it.",
        constraints=["The fisherman is the only voice."],
    )
    del brief["music_profile"]
    fisherman = next(each for each in package["characters"] if each["id"] == "fisherman")
    package["characters"] = [_with_voice(fisherman)]
    package["narration"] = [_spoken_line()]
    package["audio_cues"] = []
    package["overlays"] = []
    package["assets"] += [
        _frame(TALK_FRAME, "The fisherman on the pier, looking at the camera.", "harbour-plate"),
        _frame(MOUTH_FRAME, "A close view of the fisherman's mouth as he starts a word."),
        _set_frame(ROOM_FRAME, "The harbour hut inside: a table, an empty chair, grey dawn."),
        _set_frame(KETTLE_FRAME, "A blackened kettle on a small stove in the harbour hut."),
    ]
    package["scenes"][0]["duration_s"] = TALK_S
    package["scenes"][1]["duration_s"] = CLOSING_S
    beats = package["script"]["beats"]
    beats[0]["end_s"], beats[1]["start_s"], beats[1]["end_s"] = TALK_S, TALK_S, MAIN_LINE_S
    package["shots"] = [_talk(), _room(), _kettle(), _mouth(), _closing(package["shots"][3])]
    package["tail"]["findings"] = []
    revisions = package["tail"]["provenance"]["profile_revs"]
    revisions["generator_profile"] = "h3-max@1"
    del revisions["music_profile"]
    return package


def _with_voice(fisherman: Json) -> Json:
    talker = copy.deepcopy(fisherman)
    talker["voice"] = {"profile": "eleven_v3@1", "voice_id": "Adam", "description": "gruff, warm"}
    return talker


def _spoken_line() -> Json:
    text = (
        "I get up before the light, and the kettle is the first thing that sings. "
        "Then I walk down to the water, and it is always there, waiting."
    )
    return {
        "id": TALK_LINE,
        "shot_id": TALK_SHOT,
        "scene_id": "sc1",
        "speaker_ref": "fisherman",
        "text": text,
        "tts_text": f"[low] {text}",
        "delivery_mode": "lip_sync",
        "est_duration_s": 9.5,
    }


def _frame(frame_id: str, brief: str, *plates: str) -> Json:
    return {
        "id": frame_id,
        "kind": "first frame",
        "brief": brief,
        "depends_on": ["fisherman-ref", *plates],
        "source": "generate",
    }


def _set_frame(frame_id: str, brief: str) -> Json:
    return {**_frame(frame_id, brief, "harbour-plate"), "depends_on": ["harbour-plate"]}


def _shot(shot_id: str, order: int, planned_s: float, **more: object) -> Json:
    """A generated shot of the scene `sc1` with the fields every shot needs, and `more` on top."""
    shot: Json = {
        "id": shot_id,
        "scene_id": "sc1",
        "order": order,
        "beat_id": "b1",
        "planned_s": planned_s,
        "transition": "cut",
        "origin": "generated",
        "audio_content": "none",
        "criticality": "should",
        "fallback": "skip",
    }
    shot.update(more)
    return shot


def _talk() -> Json:
    return _shot(
        TALK_SHOT,
        1,
        TALK_S,
        camera={"size": "medium", "angle": "eye level", "movement": "static"},
        staging={
            "camera_side": "a",
            "subjects": [{"id": "fisherman", "screen": "center", "facing": "camera"}],
        },
        action="The fisherman stands on the pier and tells the camera about his mornings.",
        start_state="he looks at the camera with the rope over his shoulder",
        end_state="he looks out over the water",
        causal_beats=["he tells the camera how his day starts and looks out over the water"],
        characters=["fisherman"],
        audio_content="speech_lipsync",
        speech_ref=TALK_LINE,
        first_frame=TALK_FRAME,
        criticality="must",
        fallback="black",
    )


def _cutaway(shot_id: str, order: int, at_s: float, planned_s: float, **more: object) -> Json:
    """An insert over the talking shot: a cut in, no one staged unless `more` says so."""
    empty = {"camera_side": "a", "subjects": []}
    return _shot(
        shot_id,
        order,
        planned_s,
        **{"insert_over": TALK_SHOT, "at_s": at_s, "staging": empty, **more},
    )


def _room() -> Json:
    return _cutaway(
        ROOM,
        2,
        ROOM_AT_S,
        ROOM_S,
        camera={"size": "wide", "angle": "eye level", "movement": "static"},
        first_frame=ROOM_FRAME,
        action="Inside the harbour hut: a table, an empty chair and grey dawn at the window.",
        start_state="the hut is still and cold",
        end_state="the hut is still and cold",
        causal_beats=["the hut waits for its owner"],
    )


def _kettle() -> Json:
    return _cutaway(
        KETTLE,
        3,
        KETTLE_AT_S,
        KETTLE_S,
        insert_sound="add",
        take_s=2,
        in_s=0,
        out_s=KETTLE_S,
        camera={"size": "close-up", "angle": "eye level", "movement": "static"},
        first_frame=KETTLE_FRAME,
        action="A blackened kettle on a small stove starts to whistle, steam curling up.",
        start_state="the kettle is quiet",
        end_state="the kettle whistles",
        causal_beats=["the kettle comes to the boil"],
        audio_content="ambience",
    )


def _mouth() -> Json:
    return _cutaway(
        MOUTH,
        4,
        MOUTH_AT_S,
        MOUTH_S,
        base_sync=True,
        first_frame=MOUTH_FRAME,
        take_s=MOUTH_TAKE_S,
        in_s=MOUTH_IN_S,
        out_s=MOUTH_OUT_S,
        camera={"size": "close-up", "angle": "eye level", "movement": "static"},
        staging={
            "camera_side": "a",
            "subjects": [{"id": "fisherman", "screen": "center", "facing": "camera"}],
        },
        action="The fisherman's mouth forms the words he says.",
        start_state="his lips are about to move",
        end_state="his lips move with the words",
        causal_beats=["his lips move with the words of the line"],
        characters=["fisherman"],
    )


def _closing(boat_leaves: Json) -> Json:
    """The last shot of the harbour example, 2 s long, as the one cut of the main line."""
    shot = copy.deepcopy(boat_leaves)
    shot.update(id=CLOSING_SHOT, order=5, planned_s=CLOSING_S, scene_id="sc2")
    shot["staging"] = {
        "camera_side": "a",
        "subjects": [{"id": "boat", "screen": "center", "facing": "left"}],
    }
    return shot
