"""Named chains of filters for the sound of a voice, kept in one place."""

from __future__ import annotations

from ffkit.errors import ManifestError

# Measured on one iPhone source, a speaker close to the lens under a music bed: the +20 dB of
# makeup is that source's own level, UNTESTED on any other microphone.
PHONE_MAKEUP_DB = 20

VOICE_CHAINS: dict[str, tuple[str, ...]] = {
    "none": (),
    "phone": (
        "highpass=f=90",
        "afftdn=nf=-45",
        "acompressor=threshold=-28dB:ratio=3:attack=5:release=120",
        f"volume={PHONE_MAKEUP_DB}dB",
    ),
}
DEFAULT_CHAIN = "none"

# The band of a telephone line as the IsThisABot mix wrote it (phone_eq.py, one production, kept
# because its null test passed): 300 to 3400 Hz, each edge at 24 dB per octave, plus 4 dB at
# 1.8 kHz. The band is the voice band of ITU-T G.711 telephony; the bump is that mix's own taste.
STEM_FILTERS: dict[str, tuple[str, ...]] = {
    "phone": (
        "highpass=f=300",
        "highpass=f=300",
        "lowpass=f=3400",
        "lowpass=f=3400",
        "equalizer=f=1800:t=q:w=1.2:g=4",
    ),
}


def voice_filters(name: str) -> tuple[str, ...]:
    if name not in VOICE_CHAINS:
        raise ManifestError(
            f"unknown voice chain {name!r}; the presets are {', '.join(VOICE_CHAINS)}"
        )
    return VOICE_CHAINS[name]


def stem_filters(name: str | None) -> tuple[str, ...]:
    if name is None:
        return ()
    if name not in STEM_FILTERS:
        raise ManifestError(
            f"unknown stem filter {name!r}; the presets are {', '.join(STEM_FILTERS)}"
        )
    return STEM_FILTERS[name]
