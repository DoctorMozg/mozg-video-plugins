# Stem processing

Fields of a stem in the assembly manifest (contract 1.7.0, owned by this plugin). Every one is optional; a stem without them plays as its file is. `ffkit render` applies them; `ffkit plan` prints the graph without the loudness gain, since that gain needs a measure of the file.

| Field                     | Meaning                                                                                                          |
| ------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| `trim_from_s`             | The sound begins this many seconds into the file; what comes before is never read.                               |
| `filter`                  | `phone`: the band of a telephone line, laid on the file before anything else.                                    |
| `target_lufs`             | Integrated loudness (0 or below) the stem is brought to before it is mixed. `gain_db` is added on top.           |
| `fade_in_s`, `fade_out_s` | Fades at the start and end of the stem, and of each run of a bed. A fade longer than the run is held to the run. |
| `loop`                    | The file, from `trim_from_s`, repeats to fill `duration_s`, or when there is none to the end of the film.        |

Order in the chain: filter, trim and loop, `target_lufs` and `gain_db` as one gain, the fades of a bed, the fades of the stem, the place on the timeline, the ducking. A stem trimmed past the end of its file is left out with a warning. `loop` is a hard repeat: the file's end meets its start with no crossfade, so a bed that must not click needs a second stem with `trim_from_s` and fades instead. A stem asking more than its file holds plays what the file holds and verify warns `stem_short`; music that stops more than one frame before the film ends is `music_ends_early` (information).

## Loudness

`target_lufs` is a measured gain, not the `loudnorm` filter. Before the render each such stem is measured once with ebur128 over exactly the sound the mix reads (from `trim_from_s`, to `duration_s` when it has one, through the filter), and `gain_db` rises by the distance to the target. A linear gain keeps the dynamics of the file, and `loudnorm` in its dynamic mode would compress it; its linear mode refuses when the peak would pass its ceiling. The measure leaves out fades and ducking, so a stem that dips under a voice sounds quieter in the mix than its target, as intended. A silent stem keeps its gain with a warning.

On a mix of one stem the output measures within 1 LU of the target (tested on tones through the AAC review file, 2026-11-20; speech and music are UNTESTED). `--loudness` on the whole film still fits the final mix afterwards.

## Level of a take's own sound

`--take-gain FILE` (plan, render, verify) names a JSON object of shot id to decibels, for example `{"s1": -9}`, and adds that gain to the own sound of the shot's take before the mix. It lowers an ambience under a voice-over, and it also reaches a `lip_sync` voice, which plays from the take and so has no stem to give a gain. It applies where the take plays (a take muted by `audio_content` none stays muted) and to a retimed take. There is no loudness target for a take: measure it with ebur128 and state the difference as gain. A shot id the manifest lacks stops the plan and is named. The manifest is unchanged, so the Resolve route does not see it.

## The phone filter

Two high-pass filters at 300 Hz, two low-pass filters at 3400 Hz and 4 dB at 1.8 kHz (Q 1.2). The band is the voice band of narrowband telephony (ITU-T G.711, 300 to 3400 Hz); the bump and the doubled edges are the chain of one production's mix script, which swapped dry voice lines for a filtered copy and checked by a null test that the dry voice cancelled out of the mix. The filter loses level on a voice with energy under 300 Hz: pair it with `target_lufs` to keep the line as loud as the dry one. A hand-written alternative with compression and makeup gain (320 to 3300 Hz) was used by another production; it is not a preset. `voice_chain: phone` of a reel edit is another thing: a clean-up of a close phone microphone, not a telephone line.
