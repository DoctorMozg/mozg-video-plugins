# Scan and pick

`ffkit scan VIDEO [--out DIR] [--step S] [--top N] [--transcript FILE] [--mode auto|speech|motion] [--keywords A,B] [--keywords-file FILE]` reads a long source and writes `NAME.scan.json` (schema `ffkit-scan/1`) and `NAME.sheets/`, one contact sheet of six frames for each candidate. The video is only read, a taken name gets `-r2`, `-r3`, and the sheets carry no metadata of the source. Speech mode is described below. Other options: `--cut-threshold` (8.0), `--min-shot` (0.5 s), `--silence-db` (-40), `--timeout` (default 120 s plus the length).

## The file

| Field                 | Content                                                                                                                                                                                            |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cuts`, `cut_scores`  | Shot cuts from `scdet` on a 160 px grey copy; cuts closer than `--min-shot` to each other or an end are dropped                                                                                    |
| `samples.motion`      | Per step (0.1 s): mean change between sampled frames minus the shot's quiet level; a sample that spans a cut is zeroed. `motion_raw` and `spread` (share of the frame that changed) ride beside it |
| `samples.loudness_db` | Mean power of 10 ms frames per step, dB re full scale (not LUFS)                                                                                                                                   |
| `silences`            | `silencedetect` at `--silence-db` for 0.4 s or more; empty when there is no sound                                                                                                                  |
| `peaks`               | `t` where an action tops out, `onset_t` where it begins, `strength` 0 to 1, `kind` `motion` or `sound`                                                                                             |
| `candidates`          | Windows of 1 to 6 s around peaks, never across a cut, best first: `score`, `reasons`, `sheet`                                                                                                      |

Every threshold is a heuristic; `settings` in the file records the ones used. The score weighs peak strength (.55), motion variance (.25), sustained motion (.10) and a whole spoken phrase (.10), less up to .30 when much of the frame changes at once and .30 when the window cuts a phrase. With `--transcript`, a window edge inside a phrase moves to the phrase edge when the length and the shot allow, and is penalised when not.

The `inspect` line gives a contact-sheet path, motion onset and peak times, and the largest score contributions. Where transcript data is available it also names the speech cue or anchor to check. The scan file keeps the individual terms, any reveal adjustments and up to three overlapping transcript cues, marked when the window clips them. A repeat-adjusted rank score explains why a later mention of the same object can appear lower in the list.

On a controlled 22 s clip with five labeled local movements and two whole-frame flashes, the top five covered three labeled movement centers and both flashes. The ranks, windows and scores matched the previous output exactly. The score breakdown marked both flashes as large frame changes. This verifies the explanation against a known fixture. The quality of beat-fit cuts still needs a blind viewing comparison before any stronger default is enabled.

## Speech mode (opt-in)

For footage in which someone speaks to the camera, motion and sound peaks mark shake, breath and handling as much as content. `--mode speech` (with `--transcript`) keeps the motion candidates and adds what is said; `--mode auto` picks it when the transcript covers 40 % or more of the source (a heuristic); the default is `--mode motion`, because on the one measured clip speech mode did not beat motion ranking (below). The mode is written as `mode` at the top of the scan file and printed in the summary.

| Transcript                                        | Words                                                                                                                                                                                                    |
| ------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ffkit-words/1` (`{words: [{text, start, end}]}`) | Used as timed. Tried on a file in that shape made outside the plugin (a small recogniser on CPU); a file written by `ffkit captions transcribe` itself was read as timed (97 words, English, 2026-11-19) |
| SRT, WebVTT, segment JSON with a `text` field     | Spread over the voiced part of each cue by letter count, after the silences found in the audio are taken out; approximate                                                                                |

What it does:

1. Anchors are found in the words (the language comes from `--language`, else from the transcript when it names one, else it is detected among the shipped word lists by their stop and cue words, else no list is used and only keywords and word length count; `--language none` forces that): keyword hits (`--keywords` / `--keywords-file`: names of what is shown; a word matches when it shares all but its last two letters, for case endings) and demonstrative or presenting words ("look", "this", "here" and their equivalents in the word list) with the content word they point at (a word of 4 letters or more that is not in the stop list). A bare cue is too common to count.
1. For each anchor, the best motion candidate whose peak falls 0.5 to 3.5 s after the anchor is lifted (the reveal follows the name) and freed of the shake penalty, because holding something up to the lens looks like shake in a frame-difference measure. One reveal for each anchor, not every movement near a cue. Its `reasons` start with `peak follows 'word' by N s`.
1. Windows of phrases with a keyword or a cue that points at a word are added even without motion (a silent reveal is not found this way). Such a window starts 0.3 s before the first word and reaches up to 2.5 s past the last, 1 to 6 s in all, with both edges in a gap or on a word boundary.
1. Motion windows keep their edges out of words by moving inward; no window crosses a source cut. After the first candidate naming a word, later ones naming it are ranked at 0.7 of their score for each earlier one.

The premise, that a thing is shown a beat after it is named, holds for some footage and not for other; it is UNTESTED beyond one clip.

Each candidate gets `words`, `named` (the keywords and cue objects behind it), `source` (`motion`, `motion+speech` or `speech`) and, for speech-only windows, `text` and `signals`; the file gets `keywords`. The schema stays `ffkit-scan/1` and readers that ignore unknown fields are unaffected. The word lists are one file per language, `data/speech_words/<code>.json`, with `stop`, `cues` and `emphatic` arrays (Russian `ru` and English `en` ship, small on purpose). To add a language, add a file with its two-letter code and the three lists; accents are folded, so write words as they are spelled. A language with no file is refused with that instruction unless `--language none` is given. The file's language is written as `language` in the scan file. Every number here is a heuristic (`settings.speech` in the file): the 40 % share, the 0.5 and 3.5 s reach, the .4 boost, the 0.7 discount, the 2.5 s tail, the 3.5 s phrase cap, the stem rule, and the signal weights of speech-only windows (keyword .35, content words .20, cue .15, emphasis .05, repetition .10, visual change .10, motion .05).

One measured case, UNTESTED elsewhere: 277 s of handheld talk to camera, Russian speech, top 12, scored against the eight product reveals that the edit used (a used shot counts as inside when its middle lies in a window). Keywords were the names of the things the edit showed, which makes the keyword rows an upper bound. The clip and its language are one example, not the specification.

| Ranking                         | Used shots inside | Used shots overlapped | Windows overlapping a used shot | Seconds of windows |
| ------------------------------- | ----------------- | --------------------- | ------------------------------- | ------------------ |
| Motion mode                     | 4 of 8            | 5 of 8                | 5 of 12                         | 23                 |
| Speech, SRT, no keywords        | 4 of 8            | 5 of 8                | 6 of 12                         | 29                 |
| Speech, SRT, keywords           | 3 of 8            | 4 of 8                | 5 of 12                         | 31                 |
| Speech, word-timed, no keywords | 2 of 8            | 3 of 8                | 3 of 12                         | 26                 |
| Speech, word-timed, keywords    | 2 of 8            | 3 of 8                | 3 of 12                         | 29                 |

On this clip speech mode did not beat motion ranking, and with a word-timed transcript it did worse; that is why motion is the default. The word-timed transcript came from a small recogniser on CPU and misheard several names, as the SRT did; reveals that the transcript never names (a name written down wrongly, a shot reused from later footage, a stylistic choice) are out of reach for any transcript ranking. The shake flag disappears in speech mode because lifted candidates drop it, so the flagged-shake count (10 of 12 in motion mode) is not comparable.

## What the ranking cannot do

Motion mode measures how much happens, not what. On a static phone clip of a person lifting weights, the five strongest candidates were a camera swing, a passer-by and carried plates; the repetitions of the set itself ranked 11th to 16th. Plain frame difference was kept over optical flow (correlation 0.92 on one clip, 150 times the cost). A person or pose detector as the next step is UNTESTED.

## Picking from the sheets

1. Ask the user whether the sheets may be opened (the one step that shows frames to the model).
1. Open them in score order. For each write: the sheet, the time window, what the six frames show, keep or drop, and why.
1. Check the `reasons`: a large changed share points at a camera move or something near the lens.
1. Add moments the shortlist missed by time (read them off the sheets of neighbouring candidates, or scan again with a smaller `--step` and more `--top`).
1. Hand the kept windows on as `clip`, `in` and `out`. A window never crosses a source cut unless the user asks.

Speed, measured once: 583 s of 1080x1920 HEVC 10-bit scanned in 139 s on a loaded machine, mostly decoding. Six synthetic codecs and pixel formats (HEVC 10-bit, H.264, VP9, AV1, ProRes, 4:4:4) scanned at 10 to 18 times real time on a loaded machine (2026-11-19). An idle machine and real footage in them are UNTESTED.

## Listing every item before picking

For footage that shows several items or moments in turn (a haul, an unboxing or tutorial steps are examples; most footage needs none of this), the shortlist is not enough: it ranks how much moves, and a quiet item ranks low. Before picking, write one line for each item with its time range in the source, then pick from that list.

1. A per-second sheet of 60 frames from plain `ffmpeg` (ffkit has no command for it; it is one filter on top of frame reading, so none was built). Change `-ss` for each following minute:

   ```bash
   ffmpeg -nostdin -n -ss 0 -t 60 -i VIDEO -vf "fps=1,scale=216:-2,tile=10x6" -frames:v 1 -q:v 4 NEW-sheet-000.jpg
   ```

   Tiles run left to right, then down; the tile at row R, column C (counting from 0) is second `-ss + 10*R + C`. Open the sheets only with the user's yes, as with the scan sheets.

1. Read the transcript beside them: the word that names an item gives its start, the picture gives its end.

1. Write the list (item, first and last second) in the reply before any `in_s` is chosen. A reel that leaves an item out names it and says why (too long, repeats another, the user asked to drop it); an item missing from the list without a reason is a miss.

The per-second sheets were measured once, on one multi-item clip: they found every item in four images where the scan shortlist and the transcript alone had missed one (UNTESTED on other footage).
