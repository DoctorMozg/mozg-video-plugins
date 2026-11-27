# Proving a delivered file with dvr-verify

<!-- toc:start -->

## Contents

- Order of work
- The eight checks
- Reading the levels
- Claims
- A master file
- Episodes of a series
- Exit statuses
- Refusals seen for real
- Limits of the checks
- Not covered

<!-- toc:end -->

Provenance: `dvr-verify` is committed in the plugin (`<plugin>/src/dvrkit/verify_cli.py`, `verify_run.py`, `verify_checks.py`, `verify_picture.py`, `verify_claims.py`; `<plugin>` is the plugin root as `SKILL.md` expands it) and never touches Resolve. Every output below came from real runs on 2026-10-21 on files made by `dvr-deliver` from a 3 s ffmpeg master, with ffmpeg 6.1.1-3ubuntu5. The refusals and the claim examples were run again on 2026-10-24 with the same results. The rows the checks read are dated: the preset was verified on 2026-10-19, and `references/presets-and-age.md` says how that ages. No platform accepted or refused any file here (`deliver-platform-ingest-not-run`, UNTESTED).

## Order of work

```bash
dvr-verify /abs/delivery/NAME.mp4 --platform instagram_reels
dvr-verify /abs/delivery/NAME.mp4 --platform instagram_reels --expect fps=30 --expect size=1080x1920
```

Each line is its own Bash call. `--platform ID` is required: one of `instagram_reels`, `facebook_reels`, `tiktok`, `youtube_shorts`, `x`, `linkedin`, `delivery` (the H.264 and AAC recipe the platform files are made to) or `master` (a finished ProRes or DNx master, see "A master file"). The file decides, never the render settings or the report of the tool that made it. Repeat `--expect KEY=VALUE` for each statement to prove, or put them in `--claims FILE.json` (a JSON object of the same pairs). `--json` prints the result as one JSON object, `--strict` also fails on a warning and an unverified claim, `-v` logs every step to stderr.

1. Run the checks on the file as it will be handed over, after the last step that touched it.
1. Read every `FAIL` and `warn` line, then every `skip`. A `skip` says the preset states nothing for that check: the check proved nothing.
1. For anything a `skip` leaves open and the user cares about, add an `--expect` claim (loudness: `--expect lufs=-14`).
1. Write the verdict with the table of `resolve-verify` (`| Claim | Evidence | Verdict |`), quoting the lines of this tool as the evidence.

## The eight checks

The checks run in this order. A check whose fields have no row for the platform is skipped with `not stated for ID`; the other findings of a check name the unstated fields at the end of their line (`not stated for ID: a, b, c, and N more`).

| Check       | Reads                                                                                                                                                         | Fails when                                                                                                                                                                    |
| ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `container` | The box structure, format and brand, whether `moov` comes before `mdat`, the edit lists, extra tracks, metadata keys                                          | A box claims more bytes than the file holds (a truncated file), the format is not one the row takes, a demanded faststart is missing, an edit list sits where none is allowed |
| `video`     | Codec, profile, pixel format, chroma subsampling, scan type, pixel aspect ratio, constant or variable rate, level, frame rate, width and height, aspect ratio | Any stated row is broken: `FAIL video: size 1080x1920, wanted at most 1024x1280, either way round`                                                                            |
| `gop`       | The largest keyframe gap, and open or closed GOP                                                                                                              | The gap is above the row's value, or the GOP is open. Closed GOP is read from the x264 settings text only; any other encoder gives `warn gop: closed GOP cannot be verified`  |
| `color`     | Range, primaries, matrix and transfer tags                                                                                                                    | A tag differs from a stated row, or the tag is not reported where one is demanded                                                                                             |
| `audio`     | Codec, profile, sample rate, channels, bit rate floor (2 percent slack), the gap between audio and video duration                                             | A stated row is broken, or the file has no sound. The sync check passes when the two durations differ by no more than one frame                                               |
| `decode`    | ffmpeg decodes the whole file                                                                                                                                 | Any message at all, or a bad exit status                                                                                                                                      |
| `loudness`  | Integrated loudness against the target and tolerance, and the true peak against the cap                                                                       | The reading is outside the window, the audio is silent (`FAIL`), or the peak is above the cap                                                                                 |
| `size`      | File size against the maximum and minimum, duration against the allowed range                                                                                 | A value is outside a stated limit                                                                                                                                             |

For `youtube_shorts`, `instagram_reels` and `tiktok` the `video` check also holds the file to the delivery recipe's rows that those platforms' pages leave open: exactly 1080x1920, square pixels (1:1), constant rate and exactly 30 fps. A single stated rate is exact, so 29.97 fails there (`FAIL video: frame rate 29.97, wanted 30 fps`), as does 1080x1914 or 720x1280. The other platforms keep the rows of their own pages. The `audio` check also holds `tiktok` to the recipe's sound (AAC-LC, 48 kHz, stereo, at least 128 kbit/s), since its page states no audio row; a platform that states a field itself keeps its own row. So a picture that outlasts its sound fails the `audio` check (`av_sync`) on all three.

Which platform states rows for which check is in `references/presets-and-age.md`. Rows, values and source ids are in `references/platform-<id>.md`, one file per platform (the index is `references/platform-specs.md`); no number of a platform is copied into this file.

A real pass and a real warn, both from files `dvr-deliver --platform` made (the warn on 2026-10-30):

```text
'out/rel_instagram_reels.mp4' against instagram_reels, preset verified 2026-10-19
pass container: format mp4 (brand iso4); moov before mdat; no edit list; metadata keys ©too; not stated for instagram_reels: extra_tracks_allowed
pass gop: largest keyframe gap 0.5 s; closed GOP (x264 wrote open_gop=0)
skip color: not stated for instagram_reels
skip loudness: not stated for instagram_reels
result: ok, 8 checks (6 pass, 0 warn, 0 FAIL, 2 skip)
```

```text
'out/rel_linkedin.mp4' against linkedin, preset verified 2026-10-19
warn video: frame rate 30 fps, wanted 10 to under 30 fps; only warn-only rows (S23) ask for it; 4 other rule(s) hold; not stated for linkedin: video_profile, pix_fmt, scan_type, pixel_aspect_ratio, and 6 more
skip gop: not stated for linkedin
result: ok, 8 checks (4 pass, 1 warn, 0 FAIL, 3 skip)
```

Both blocks leave lines out; the real output has the header and all eight check lines. The second file exits 0; with `--strict` it ends `result: FAILED` and exits 1. The same frame rate was a `FAIL video` line until the row behind it was flagged warn-only (`references/x-and-linkedin.md`).

## Reading the levels

| Level  | Means                                                                                     | Counts as                                                   |
| ------ | ----------------------------------------------------------------------------------------- | ----------------------------------------------------------- |
| `pass` | Every stated row of the check holds                                                       | Evidence for the rows named in the line, and only for those |
| `warn` | The check could not decide, a limit sits on its edge, or only a warn-only row asks for it | A finding to tell the user; exit 0 unless `--strict`        |
| `FAIL` | A stated row is broken                                                                    | A failed delivery: exit 1                                   |
| `skip` | No row is stated, or the stated rows ask nothing of the file                              | not verified                                                |

Two things pass by construction and prove less than they sound:

- The sync check compares the durations of the audio and the video within one frame. A skew of 21 ms passes. It cannot see the A/V offset on a platform's player (`deliver-av-offset-on-platform-players`, UNTESTED; `deliver-priming-trim-av-offset-measured`, WORKAROUND).
- No check reads the video bit rate (only the audio bit rate has a rule), so a file encoded at a low rate passes. The recipe's rate is a target, not a floor (`deliver-abr-bitrate-is-not-a-floor`, QUIRK).

Plain `dvr-deliver` output is judged as it is: against `instagram_reels` it failed `container` and `gop`. Against `master` a ProRes master fails five checks by design, because `master` is the H.264 and AAC delivery recipe, not a description of a ProRes file:

```text
'src/master.mov' against master, preset verified 2026-10-19
FAIL container: format mov, wanted mp4; moov at byte 22872343 after mdat at byte 28 (no faststart); 2 edit list(s): video track: 1 entry(ies), media time 0; audio track: 1 entry(ies), media time 0; 1 other rule(s) hold
FAIL video: codec prores, wanted h264; profile HQ, wanted high; pixel format yuv422p10le, wanted yuv420p; chroma subsampling 4:2:2, wanted 4:2:0; level of prores cannot be compared with 4.2; 6 other rule(s) hold; not stated for master: size_min, size_max, width_min, width_max
warn gop: closed GOP cannot be verified: the stream carries no x264 settings text to read it from; 1 other rule(s) hold
```

To prove a ProRes master, use the facts in `resolve-verify` and `dvr-probe`, and claims (below).

## Claims

A claim is a statement about the file. Each one ends VERIFIED (measured, holds), CONTRADICTED (measured, differs, or the stream does not exist) or UNVERIFIED (cannot be measured). A contradicted claim is a failure: exit 1.

| Key                            | Value               | Holds when                                                      |
| ------------------------------ | ------------------- | --------------------------------------------------------------- |
| `width`, `height`              | a whole number      | Equal to the displayed size, after rotation                     |
| `size`                         | `WIDTHxHEIGHT`      | Equal to the displayed size                                     |
| `fps`                          | a number            | Within 0.01 fps: 29.97 is not 30                                |
| `duration_s`                   | a number            | Within one frame                                                |
| `video_codec`                  | a name              | Equal, with H.264 and AVC read as `h264` and H.265 as `hevc`    |
| `pix_fmt`, `audio_codec`       | a name              | Equal to the name ffprobe prints                                |
| `audio_rate`, `audio_channels` | a whole number      | Equal                                                           |
| `audio_bitrate_kbps`           | a number            | Within 2 percent of the stream's bit rate                       |
| `edit_list`                    | `none` or `present` | The file has no `elst` box, or has one                          |
| `faststart`                    | `true` or `false`   | `moov` comes before `mdat`                                      |
| `closed_gop`                   | `true` or `false`   | The x264 settings text says so; any other encoder is UNVERIFIED |
| `lufs`                         | a number            | Integrated loudness within 0.5 LU                               |
| `true_peak_dbtp`               | a number            | True peak within 0.5 dB                                         |
| `has_audio`                    | `true` or `false`   | The file has an audio stream                                    |
| `color_tags`                   | `bt709`             | Primaries, transfer and matrix are all that tag                 |

A real run on an Instagram file:

```text
claims:
  VERIFIED      fps = 30: measured 30 (tolerance 0.01 fps)
  VERIFIED      size = 1080x1920: measured 1080x1920
  CONTRADICTED  audio_bitrate_kbps = 192: measured 183 (tolerance 2 percent)
  VERIFIED      lufs = -14: measured -14 (tolerance 0.5 LU)
  VERIFIED      faststart = true: measured true
  VERIFIED      edit_list = none: measured none
  VERIFIED      closed_gop = true: measured true (x264 wrote open_gop=0)
result: FAILED, 8 checks (6 pass, 0 warn, 0 FAIL, 2 skip); 7 claims (6 verified, 1 contradicted, 0 unverified)
```

The AAC stream encoded with `-b:a 192k` measured 183 kbps on a 3 s file. Claim `audio_codec=aac` and the checked sound format instead of a nominal bit rate; a longer file does not land nearer: a 60 s file measured 197.9 kbps (the plain one 196.6), and a `youtube_shorts` file asked for 384k measured 300.3 kbps, both CONTRADICTED at the 2 percent tolerance (2026-10-24). The loudness claim is the way to prove the level where a preset has no loudness row: the Instagram preset states none, so its `loudness` check skipped while `lufs = -14` was VERIFIED.

The other way is `dvr-verify FILE --platform delivery`: the `delivery` preset has loudness rows (target, tolerance, true-peak cap). On the same Instagram file it printed `pass loudness: integrated loudness -14 LUFS; true peak -6.8 dBTP` and exited 0 (2026-10-24). It judges size, rate, GOP and container of the master recipe as well, so a file of another size fails `video` there by design: for the 720x1280 X file of `references/x-and-linkedin.md` the `video` line began `FAIL video: size 720x1280, wanted 1080x1920`, the `loudness` line still passed and the exit status was 1 (2026-10-24). For such a file the `--expect` claims above avoid that failure.

## A master file

`dvr-verify FILE --platform master` judges a ProRes or DNx master, not a platform file: a QuickTime `.mov` (`container`), codec `prores` or `dnxhd` (`video`; ffprobe prints DNxHR as `dnxhd`) and linear PCM sound, `pcm_s24le` or `pcm_s16le` (`audio`), then the decode. It states no GOP, colour, size, rate or loudness row, so `gop`, `color` and `size` print `skip` and a keyframe gap is never asked of an intraframe file. The project's size and rate are claims: give the plan's own, `--expect size=WIDTHxHEIGHT --expect fps=RATE`, and `--expect audio_rate=48000`; a loudness target is given with `--loudness-target`. The rows are `data/master-spec.json`, read on 2026-11-06 from public pages that name the codecs and containers (confidence low to medium: ProRes and DNxHR are cited through the encyclopedia pages, not the vendors' own), and age after 90 days like the platform rows (`references/presets-and-age.md`).

```text
$ dvr-verify ep.mov --platform master --expect size=768x1344 --expect fps=24 --loudness-target -16
pass container: format mov (brand qt ); not stated for master: moov_first, edit_lists_allowed, extra_tracks_allowed
pass video: codec prores; not stated for master: video_profile, pix_fmt, scan_type, pixel_aspect_ratio, and 10 more
skip gop: not stated for master
pass audio: audio codec pcm_s24le; audio and video durations differ by 0 s; ...
pass decode: decodes without a message
```

That run was on a 2 s test file made with ffmpeg (ProRes 422 HQ, 768x1344, 24 fps, 24-bit PCM), 2026-11-06, not on a file from Resolve; the `loudness` line failed there because the test tone sits at -21.8 LUFS. An H.264 and AAC file fails `container`, `video` and `audio` on it.

## Episodes of a series

Two options hold an episode to its series rather than to the preset alone:

```bash
dvr-verify /abs/masters/e02.mov --platform master --expect size=768x1344 --expect fps=24 --loudness-target -16 --look-reference /abs/masters/e01.mov
```

- `--loudness-target LUFS` replaces the preset's loudness target in the `loudness` check: give the `integrated_lufs` of the manifest's `project.loudness_target`. The window is the preset's tolerance around it, or 1 LU (the EBU R128 allowance) where the preset states none, so the check runs even for a platform without loudness rows (run on x and linkedin 2026-11-19: the check passes at the file's own level; a miss was not run). The finding cites only the tolerance row, since no page states the caller's target. A value outside -70 to 0 is a usage error (exit 2).
- `--look-reference REF` adds a ninth check, `series_look`, after the eight: 24 frames spread across each file, read at most 480 px on the long side, compared by the earth mover's distance of their luma histograms (`series_look_luma`, in code values of 0-255, limit 10) and the CIEDE2000 of their mean Lab colours (`series_look_colour`, limit 2). It warns at most, since two episodes also differ by what they show; a reference that cannot be read is `warn series_look_unmeasurable`, a missing one stops the run (exit 2). It needs numpy; without numpy only this option is refused. Without the option the run has eight checks, as before.

Measured on 1 s lossless test clips on 2026-11-05 (luma, colour): the same clip 0 and 0, an H.264 copy at CRF 18 1.3 and 0.4, a saturation raised by a fifth 0.3 and 2.9 (warns on colour), a brightness raised by 0.05 14.0 and 5.3 (warns on both). On 2 series of 5 episodes in two languages (16 runs against episode 1, 2026-11-19), same-look episodes whose scenes differ read luma 0.56 to 8.8 and colour 0.2 to 2.4, and a different look 14.7 and 3.2: the luma limit of 10 sits between them, while the colour limit warned on 4 of 8 runs of the series whose scenes change. A grade that drifts by a known amount is UNTESTED. Take the reference from the same series, a finished episode graded with its look, and read a warning as a reason to look at frames side by side (`resolve-verify`), not as a verdict.

- `--manifest MANIFEST` adds a `theme_level` check after the others, for an episode with music: each `music` stem that plays (status ok or stale) is metered in the episode file, with ffmpeg's EBU R128 meter, over the stretches of its cue that no voice covers and that last 3 s or more (a voice stem, or a `speech_lipsync` shot, covers its span). The stretches are combined by energy and length and compared with the stem's own file, metered whole, plus its `gain_db`. More than 2 LU apart warns `theme_level`, within it passes. The manifest has no library link on a stem, so every music stem is judged, a library theme or not, and the file's own level stands for the library item's recorded `loudness_lufs` (the same file by its hash). A cue a voice covers whole, or a file with no sound above the gate, is skipped and named; a manifest that fails its checks gives `theme_level_unmeasurable`. Measured only on tones made with ffmpeg, a theme left alone and one raised 6 dB (2026-11-06). The 2 LU limit separated 1.5 dB from 3 dB shifts on 7 real music tracks with voice (2026-11-19, ffmpeg mixes); it and the 3 s stretch are UNTESTED on real episodes: the episode's finishing gain and other sounds under the music move the reading, so read a warning as a reason to listen. `dvr-deliver` does not check it.

## Exit statuses

| Exit | Meaning                                                                                                              |
| ---- | -------------------------------------------------------------------------------------------------------------------- |
| 0    | No check failed and no claim is contradicted. With `--strict` also: no warning, no stale preset, no unverified claim |
| 1    | A check failed, a claim is contradicted, or (`--strict`) something is in doubt                                       |
| 2    | The command could not run: the output holds only the reason on stderr                                                |

An unreadable or non-media file is not exit 2: the checks run and fail. A text file, an empty file and a truncated MP4 all gave exit 1 with `FAIL video`, `FAIL audio` and `FAIL decode` lines (and `warn gop`). Read the lines, not just the status.

## Refusals seen for real

Run on 2026-10-21 and again on 2026-10-24. Exit 2 and one line on stderr:

| Command              | stderr                                                                                                                                                                                                                                                        |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| file missing         | `dvr-verify: 'nothing.mp4' cannot be read (No such file or directory)`                                                                                                                                                                                        |
| a folder as file     | `dvr-verify: 'bad' is not a regular file`                                                                                                                                                                                                                     |
| `--platform` unknown | `dvr-verify: unknown platform 'tiktokk'; known: instagram_reels, facebook_reels, tiktok, youtube_shorts, x, linkedin, master`                                                                                                                                 |
| `--platform` missing | `dvr-verify: error: the following arguments are required: --platform`                                                                                                                                                                                         |
| unknown claim key    | `dvr-verify: unknown claim key 'bitrate'; valid keys: width, height, size, fps, duration_s, video_codec, pix_fmt, audio_codec, audio_rate, audio_channels, audio_bitrate_kbps, edit_list, faststart, closed_gop, lufs, true_peak_dbtp, has_audio, color_tags` |
| bad claim value      | `dvr-verify: claim 'fps' (--expect) must be a positive number such as 29.97, got 'abc'`                                                                                                                                                                       |
| `--expect fps`       | `dvr-verify: --expect needs KEY=VALUE, got 'fps'`                                                                                                                                                                                                             |
| claim given twice    | `dvr-verify: claim 'fps' is given twice`                                                                                                                                                                                                                      |
| claims file missing  | `dvr-verify: claims file not found: 'bad/nothing.json'`                                                                                                                                                                                                       |
| claims file not JSON | `dvr-verify: claims file 'bad/claims_broken.json' is not JSON: Expecting value: line 1 column 9 (char 8)`                                                                                                                                                     |

## Limits of the checks

- A rule can only be as new as its row. The preset is dated; a warning `preset_stale` appears when rows are more than 90 days old (`references/presets-and-age.md`).
- `closed_gop` and the GOP check read the encoder's settings text. A file from another encoder (a Resolve NVENC render, a phone) cannot be judged closed or open: the check warns.
- Nothing checks that a platform will accept the file, only that it matches what the platform publishes (`deliver-platform-ingest-not-run`, UNTESTED).
- Loudness targets for these platforms are conventions; the platforms publish none that this table could verify (`deliver-loudness-no-platform-target`, UNTESTED).

## Not covered

- Pictures: no frame is looked at, except by `series_look`, which compares averages only. Use `resolve-verify` for a frame check.
- Burned-in text position: `references/safe-zones-and-burn-in.md` has its own check.
- A file longer than 60 s. On 2026-10-24 a 60 s H.264 file took 2.2 s, 4.6 to 5.1 s where the preset has a keyframe-gap row (`instagram_reels`, `youtube_shorts`), and a 536 MB ProRes master 8.8 s. The loudness and decode passes read the whole file, so the time grows with the length.
