# What verify checks

`ffkit verify MANIFEST FILE` plans the film from the manifest and the options given, then reads the file with `ffprobe`, `ebur128`, `blackdetect`, `freezedetect` and `signalstats`. `render` runs it on the master and the review file at the end. `--json` prints every finding with its numbers; `--target-lufs N` states a loudness to be near.

## Errors, which fail the verdict (exit 1)

Picture size, frame rate, colour tags, sound rate and channels, and a duration more than one frame from the plan, and the frame count when the container states it. A ProRes file cannot state its range, so an unstated range passes for it.

## Warnings, which never fail

| Finding                                         | Threshold (heuristic, UNTESTED against an eye)                                                                                                                           |
| ----------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Unplanned black                                 | below 0.10 level; no gap, hold, card, still or planned dip to black (`fadeblack`, `dip-black`) accounts for it                                                           |
| Unplanned freeze                                | still for 0.5 s; one finding per shot (count, seconds); a hold under a graphics overlay is planned                                                                       |
| Stem shorter than asked                         | `stem_short`: a stem without `loop` asks more than its file holds after `trim_from_s`; `music_ends_early` is information, for any gap over one frame                     |
| Flat first frame                                | `poster_solid`: luma range (YMAX minus YMIN) of frame 0 at 8 or less; UNTESTED beyond synthetic fixtures (flat colour 0, test pattern 188, soft gradient 15, 2026-11-21) |
| Clipped highlights of a shot                    | above 0.5 % of pixels                                                                                                                                                    |
| Crushed lows                                    | above 1 %                                                                                                                                                                |
| Pixels outside broadcast range                  | above 0.1 %                                                                                                                                                              |
| Saturation ratio, neighbouring shots of a scene | outside 0.9 to 1.1                                                                                                                                                       |
| Colour distance (CIE76, non-skin), same scene   | above 6 (3 to 6 is information)                                                                                                                                          |

When graphics overlays excuse freezes, one information line, `freeze check: N stretch(es), S s, under graphics overlays counted as planned`, says how many were not flagged. Neighbouring shots cut from one file within 5 s of each other are one take and are not compared for saturation or colour (measured on one handheld take, UNTESTED on other footage). A range warning whose source frames measure at least 80 % of the same share says "as shot" and is information. Scope checks read three frames of each take or still at 96x54, so clipping is approximate. Loudness and true peak are reported, and `project.loudness_target` is not applied here: delivery applies it (`dvr-deliver`).

## Reading a finding

A finding names a shot id or a time. Quote it, say whether it is expected (a noir look trips the lows warning; a planned black card is accounted for) and, when it is not, repair the cause in the side file or the bind and render under a new name. A warning is never silenced by changing a threshold.
