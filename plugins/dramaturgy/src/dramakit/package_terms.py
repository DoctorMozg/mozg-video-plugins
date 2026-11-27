"""The words the production package contract fixes, one enum for each list its schema closes."""

from __future__ import annotations

from enum import StrEnum


class TextMode(StrEnum):
    """How much of the piece the words carry, from the picture alone to the speech."""

    VISUAL_FIRST = "visual_first"
    BALANCED = "balanced"
    SPEECH_FIRST = "speech_first"


class Register(StrEnum):
    """The register a piece plays in, which sets the band of seconds its shots hold."""

    ELEGIAC = "elegiac"
    REVERENT = "reverent"
    DREAMLIKE = "dreamlike"
    WRY = "wry"
    URGENT = "urgent"


class Inserts(StrEnum):
    """How many inserts a piece holds, as its brief asks."""

    NONE = "none"
    KEY_MOMENTS = "key_moments"
    DENSE = "dense"


class Palette(StrEnum):
    """Whether the pictures keep their colour; monochrome is a choice of the film."""

    COLOUR = "colour"
    MONOCHROME = "monochrome"


class StyleFamily(StrEnum):
    """What the pictures of a film are made to look like, which the judge of the medium reads."""

    LIVE_ACTION = "live_action"
    ANIMATION_2D = "animation_2d"
    ANIMATION_3D = "animation_3d"
    STOP_MOTION = "stop_motion"
    PAINTERLY = "painterly"
    MIXED = "mixed"


class CarriedBy(StrEnum):
    VISUAL = "visual"
    DIALOGUE = "dialogue"
    SOUND = "sound"
    NARRATION = "narration"


class ShotKey(StrEnum):
    """The key shots of a piece, at most one of each."""

    OPENING = "opening"
    TURN = "turn"
    ENDING = "ending"


class Transition(StrEnum):
    CUT = "cut"
    CONTINUOUS = "continuous"


class InsertSound(StrEnum):
    UNDER = "under"
    ADD = "add"
    OWN = "own"
    DUCK = "duck"


class FillKind(StrEnum):
    """How a shot that fills a gap opens: on the last kept frame of its parent, or on an earlier
    shot's picture."""

    CONTINUE = "continue"
    CUTBACK = "cutback"


class Origin(StrEnum):
    GENERATED = "generated"
    FOOTAGE = "footage"
    TITLE = "title"
    STILL = "still"


class Engine(StrEnum):
    """What makes the take of a generated shot: a model on fal, or animkit on this machine."""

    FAL = "fal"
    ANIMATED = "animated"


class Technique(StrEnum):
    CUTOUT = "cutout"
    MOTION = "motion"
    MULTIPLANE = "multiplane"
    DRAWN = "drawn"


class MouthChart(StrEnum):
    """The mouth drawings of a puppet: A to F, or A to F with G, H and X."""

    BASIC = "basic"
    EXTENDED = "extended"


class AudioContent(StrEnum):
    NONE = "none"
    AMBIENCE = "ambience"
    SPEECH_LIPSYNC = "speech_lipsync"
    # The take's own sound of an event on screen, kept in sync with the picture.
    SYNC_SFX = "sync_sfx"


class FactKind(StrEnum):
    """What a story fact says of its subject."""

    ALIVE = "alive"
    EXITED = "exited"
    HOLDS = "holds"
    KNOWS = "knows"
    AT = "at"
    RELATION = "relation"
    COUNTER = "counter"
    FREE = "free"


class Criticality(StrEnum):
    MUST = "must"
    SHOULD = "should"
    MAY = "may"


class Fallback(StrEnum):
    BLACK = "black"
    HOLD = "hold"
    TITLE = "title"
    SKIP = "skip"


class CameraSide(StrEnum):
    """The two sides of a scene's line of action the camera can stand on."""

    A = "a"
    B = "b"


class LightSide(StrEnum):
    """Where a light comes from, named as camera side a of the scene's line of action sees it."""

    LEFT = "left"
    RIGHT = "right"
    FRONT = "front"
    BACK = "back"
    ABOVE = "above"


class StateScope(StrEnum):
    """How far the level of a tracked state holds: within one scene, or across the film."""

    SCENE = "scene"
    FILM = "film"


class Screen(StrEnum):
    """Where a subject stands across the frame."""

    LEFT = "left"
    CENTER = "center"
    RIGHT = "right"


class Facing(StrEnum):
    """Which way a subject faces; left and right are those of the screen."""

    LEFT = "left"
    RIGHT = "right"
    CAMERA = "camera"
    AWAY = "away"


class Turn(StrEnum):
    """How far a subject's face is turned from the lens."""

    FRONT = "front"
    THREE_QUARTER = "three_quarter"
    PROFILE = "profile"
    BACK = "back"


class FirstFrameSource(StrEnum):
    """Where the picture that opens a take comes from when no asset draws it."""

    TAKE_END = "take_end"


class Premise(StrEnum):
    """The premise breaks a picture may hold, from the contract's closed list."""

    REFLECTION = "reflection"
    ONE_BECOMES_MANY = "one_becomes_many"
    STRIKE_BREAK = "strike_break"
    BODY_PART_CLOSEUP = "body_part_closeup"


class Eyes(StrEnum):
    """Where a character's eyes go: into the lens for a shot that addresses the viewer."""

    LENS = "lens"
    OFF_LENS = "off_lens"


class Face(StrEnum):
    """Why a staged character's face is not seen: cut off by the frame, or kept from view."""

    OUT_OF_FRAME = "out_of_frame"
    HIDDEN = "hidden"


# What a facing says of the turn when the staging names none.
TURN_OF_FACING = {
    Facing.CAMERA: Turn.FRONT,
    Facing.LEFT: Turn.THREE_QUARTER,
    Facing.RIGHT: Turn.THREE_QUARTER,
    Facing.AWAY: Turn.BACK,
}

# The turns whose eyes can meet the lens: a profile or a back cannot look into it.
TOWARD_THE_LENS = frozenset({Turn.FRONT, Turn.THREE_QUARTER})

# The facings a turn cannot go with: a face to the lens from a back, and a back toward the lens.
REFUSED_FACINGS = {Turn.FRONT: Facing.AWAY, Turn.BACK: Facing.CAMERA}


class View(StrEnum):
    """The view of a character's face that a picture shows; left and right are the screen's."""

    FRONT = "front"
    THREE_QUARTER_LEFT = "three_quarter_left"
    THREE_QUARTER_RIGHT = "three_quarter_right"
    PROFILE_LEFT = "profile_left"
    PROFILE_RIGHT = "profile_right"


class SizeAxis(StrEnum):
    """Which size of a prop its size in centimetres gives."""

    HEIGHT = "height"
    LENGTH = "length"
    WIDTH = "width"


class DeliveryMode(StrEnum):
    VOICE_OVER = "voice_over"
    LIP_SYNC = "lip_sync"


class CueKind(StrEnum):
    MUSIC = "music"
    SFX = "sfx"
    AMBIENCE = "ambience"
    SILENCE = "silence"


class OverlayKind(StrEnum):
    CAPTION = "caption"
    ON_SCREEN_TEXT = "on_screen_text"
    TITLE = "title"
    LOGO = "logo"
    END_CARD = "end_card"
    LEGAL = "legal"


class LogoPosition(StrEnum):
    """Where a logo sits in the frame."""

    TOP_LEFT = "top_left"
    TOP_RIGHT = "top_right"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM_RIGHT = "bottom_right"
    CENTER = "center"


class Provision(StrEnum):
    """Where an asset or a cue comes from."""

    GENERATE = "generate"
    USER = "user"
    LIBRARY = "library"


# The sources that bring a sound or an image of their own, as a file; a generated one has none.
SUPPLIED = (Provision.USER, Provision.LIBRARY)


class LoopWeight(StrEnum):
    """How much an open question of a series weighs."""

    MAJOR = "major"
    MINOR = "minor"


class ExitStatus(StrEnum):
    """How a character of a series leaves the story."""

    EXITED = "exited"
    DEAD = "dead"
