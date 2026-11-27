"""The fixed sentences the prompts of the exporter say, in one place so a template can change them.

They are the plugin's own words, written as what is there and not as bans; their effect is
unmeasured (UNTESTED).
"""

import re

# A plate of a person, a look or a prop stands on a plain ground whatever the style line names,
# unless its brief names a ground of its own, such as chroma green for keying.
PLAIN_GROUND = "On a seamless, flat, empty grey backdrop."
_OWN_GROUND = re.compile(
    r"\b(chroma|green[- ]?screen|blue[- ]?screen|ground|backdrop|background|backcloth)\b",
    re.IGNORECASE,
)

# Said when no table tells which clauses of the style line name a place, so none can be cut out.
STYLE_IS_LOOK_ONLY = "The style line sets the look of the drawing only; the picture holds no place."
# A take with no written line: said as what is heard and what the faces do.
NOBODY_SPEAKS = "nobody speaks and every mouth stays closed"
# An edit from a landscape picture asked for a portrait is stacked three times by some models.
ONE_CANVAS = "One single picture on one canvas, in one piece from edge to edge."
# A picture kept as designed carries its printed words and maker marks over.
PLAIN_SURFACES = (
    "Its surfaces are plain, blank and unlabelled unless this brief names a printed mark."
)


def names_a_ground(brief: str) -> bool:
    """Whether a brief says what its subject stands on, so a second ground would contradict it."""
    return _OWN_GROUND.search(brief) is not None
