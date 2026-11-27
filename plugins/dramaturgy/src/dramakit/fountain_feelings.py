"""SCR-003: an action line shows what a camera could record, so a feeling is not named in it."""

from __future__ import annotations

import re

from dramakit.findings import Issue
from dramakit.fountain import Script
from dramakit.fountain_craft import Lexicon, caseless

FIX = "Show the feeling as something a camera records: what the hands, the eyes or the body do."

# Verbs of the mind in the third person, and the progressive forms of the commonest ones.
_MIND = (
    "thinks|wonders|realizes|realises|remembers|recalls|knows|believes|suspects|imagines"
    "|understands|decides|assumes|regrets|resents|yearns|longs|doubts|wants|hopes|fears|wishes"
    "|(?:is|are|was|were) (?:thinking|wondering|remembering|realizing|realising|imagining"
    "|hoping|fearing|worrying)"
)
_LINKING = (
    "feels?|feeling|seems?|looks?|sounds?|appears?|is|are|was|were|becomes?|turns?|grows?|gets?"
    "|stays?|remains?"
)
_INTENSIFIER = (
    "(?:(?:very|so|too|quite|rather|really|still|just|almost|a little|a bit|slightly|visibly"
    "|deeply|extremely|clearly|completely|utterly|obviously) )?"
)
_ADJECTIVES = (
    "sad|happy|angry|afraid|scared|frightened|terrified|nervous|anxious|worried|guilty|ashamed"
    "|embarrassed|jealous|lonely|relieved|proud|hopeful|hopeless|confused|uneasy|upset|furious"
    "|excited|bored|heartbroken|devastated|miserable|grateful|resentful|depressed|delighted"
    "|disappointed|disgusted|horrified|irritated|annoyed|panicked|overwhelmed|conflicted"
    "|nostalgic|wistful|sorry|glad|shy|suspicious"
)
_ADVERBS = (
    "sadly|angrily|nervously|anxiously|happily|proudly|guiltily|jealously|wistfully|resentfully"
    "|fearfully|miserably|lovingly|joyfully|gloomily|sullenly|uneasily|sheepishly|longingly"
)
_NOUNS = (
    "guilt|shame|grief|sorrow|sadness|happiness|anger|rage|fury|fear|terror|dread|anxiety|worry"
    "|relief|pride|jealousy|envy|loneliness|despair|hopelessness|regret|longing|nostalgia|hatred"
    "|disgust|embarrassment|confusion|suspicion|excitement|boredom|contempt|resentment"
    "|bitterness|joy"
)
_PREPOSITIONS = "of|with|in|from|by"
_DETERMINERS = "an?|the|his|her|their|its"
_NAMED = caseless(
    _MIND,
    f"(?:{_LINKING}) {_INTENSIFIER}(?:{_ADJECTIVES})",
    _ADVERBS,
    "emotions?|emotional(?:ly)?|feelings",
)
# A noun is matched in lower case only, so that a person called Joy or Hope is not a feeling.
_AFTER_PREPOSITION = (
    rf"{caseless(_PREPOSITIONS)} (?:{caseless(_DETERMINERS)} )?(?:\w+ )?(?:{_NOUNS})"
)
_FEELINGS = re.compile(rf"\b(?:{_NAMED}|{_AFTER_PREPOSITION})\b")

_LEXICON = Lexicon(
    _FEELINGS,
    "An action line names an inner state",
    "an action line names no feeling or thought",
    FIX,
)


def inner_states(script: Script) -> list[Issue]:
    """One issue for each action row that names a feeling or a thought, saying which words."""
    return _LEXICON.issues(script)
