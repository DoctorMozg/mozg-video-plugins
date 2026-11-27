"""SND-012 to SND-014: the narration voices the script, names its speakers and keeps its words."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.speech_dialogue import Turn, turns
from dramakit.speech_lines import VoicedLine, voiced_lines, voiced_lines_to_judge
from dramakit.speech_room import spoken_lines
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted, shown

LOG = logging.getLogger(__name__)


def script_voiced(subject: Subject) -> list[Issue]:
    """SND-012: a script with spoken words has narration lines to voice them. A piece ordered
    wordless is DLG-013's, which holds script and narration to silence.
    """
    package = subject.package
    if package.brief.is_wordless:
        raise Unavailable("the brief orders a wordless piece, so the script owes no narration")
    spoken = [turn for turn in turns(subject.script) if turn.words > 0]
    if not spoken:
        raise Unavailable("the script has no spoken word, so it leaves nothing to voice")
    if package.narration:
        return []
    LOG.info("%s: the script speaks and the package has no narration", package.package_id)
    return [_unvoiced(spoken)]


def voice_over_speaker(subject: Subject) -> list[Issue]:
    """SND-013: in a package with a cast a voice-over line names who speaks it. A lip-sync line
    with no speaker is SND-002's.
    """
    package = subject.package
    voice_overs = [each for each in voiced_lines(package) if not each.is_lip_sync]
    if not voice_overs:
        raise Unavailable("the package has no voice-over line")
    if not package.characters:
        raise Unavailable("the package declares no character, so no line can be given a voice")
    nameless = [each for each in voice_overs if each.line.speaker_ref is None]
    LOG.debug("%s: %d voice-over lines name no speaker", package.package_id, len(nameless))
    return [_nameless(each) for each in nameless]


def narration_in_script(subject: Subject) -> list[Issue]:
    """SND-014: the text of a narration line is a line the script speaks, as the view of the audio
    stage reads it. A piece ordered wordless is DLG-013's, which holds narration to silence.
    """
    package = subject.package
    if package.brief.is_wordless:
        raise Unavailable("the brief orders a wordless piece, so DLG-013 holds its narration")
    lines = voiced_lines_to_judge(package, "narration text")
    spoken = spoken_lines(subject.script)
    strays = [each for each in lines if not any(line.says(each.line.text) for line in spoken)]
    if strays:
        LOG.info(
            "%s: %d of %d narration lines are no line of the script",
            package.package_id,
            len(strays),
            len(lines),
        )
    return [_stray(each) for each in strays]


def _unvoiced(spoken: list[Turn]) -> Issue:
    held = (
        f"{counted(sum(turn.words for turn in spoken), 'spoken word')} in "
        f"{counted(len(spoken), 'dialogue block')}"
    )
    return Issue(
        "narration",
        f"The script has {held}, and the package has no narration line, so nothing is voiced.",
        f"narration lists no line while the script holds {held}; a spoken line of the script "
        "is a narration line of the shot that carries it",
        FixKind.CREATIVE,
        "Write a narration line for each spoken line of the script, voice-over or lip-sync, on "
        "the shot that carries it, or take the speech out of the script if the piece is to be "
        "silent.",
    )


def _nameless(voiced: VoicedLine) -> Issue:
    path = f"narration[{voiced.index}].speaker_ref"
    return Issue(
        path,
        f"The voice-over line {shown(voiced.line.id)} names no speaker, so it takes the default "
        "voice of the voice profile and not the voice of a character.",
        f"{path} is not set while the package declares characters; the voice of a line is the "
        "voice of its speaker",
        FixKind.CREATIVE,
        "Set speaker_ref to the character who speaks the line, the narrator included. "
        "If the default voice is meant, waive this with that reason.",
    )


def _stray(voiced: VoicedLine) -> Issue:
    path = f"narration[{voiced.index}].text"
    return Issue(
        path,
        f"The text of the narration line {shown(voiced.line.id)} is not a line that the script "
        "speaks, so the voice would say words the script does not hold.",
        f"{path} is {shown(voiced.line.text)}; no dialogue block of the script reads the same, "
        "case, spacing and apostrophes aside",
        FixKind.CREATIVE,
        "Copy the spoken line from the script into text and keep the tags and pause marks in "
        "tts_text. If the words are meant to change, change the script first and then the line.",
    )
