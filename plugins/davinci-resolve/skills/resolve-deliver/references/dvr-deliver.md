# The platform file with dvr-deliver

<!-- toc:start -->

## Contents

- Order of work
- Plain or platform
- Into the folder of a film
- Reading a platform report
- Exit statuses and what stays on disk
- Refusals seen for real
- Other findings
- Long masters and the time limit
- Not covered

<!-- toc:end -->

Provenance: `dvr-deliver` is committed in the plugin (`<plugin>/src/dvrkit/deliver.py` and `deliver_*.py`; `<plugin>` is the plugin root as `SKILL.md` expands it) and never touches Resolve. Every output below came from real runs on 2026-10-21 with ffmpeg 6.1.1-3ubuntu5, on a 3 s master made with ffmpeg: ProRes 422 HQ, 1080x1920, 30 fps, 24-bit PCM at 48 kHz stereo, -18.7 LUFS, colour tags bt709/bt470m/bt709. The refusals were run again on 2026-10-24 with the same results. On 2026-10-24 the cover case, the order of the programs and the time limit were measured again after the change of 2026-10-24, which grabs the cover before the encode; the runs of 2026-10-21 had the encode first. No master from a real Resolve render was used (UNTESTED: its loudness, tags and length). The 3 s master took 1.6 to 1.8 s on this machine. Platform acceptance of the files was never tried (`deliver-platform-ingest-not-run`, UNTESTED). `--film` ran for real on 2026-11-01 with the same ffmpeg, on a 3 s master made with ffmpeg (ProRes 422 HQ, 1080x1920, 30 fps, 48 kHz stereo) and a film folder whose name holds a space; no Resolve was involved.

## Order of work

```bash
dvr-deliver /abs/master.mov /abs/delivery/NAME.mp4 --platform tiktok
dvr-verify /abs/delivery/NAME.mp4 --platform tiktok
```

Each line is its own Bash call. Before the first one, state in words: the master file, the platform id (or "plain"), the output name. The default profile, `platforms`, makes a folder for all three vertical platforms from `--film DIR` alone (`references/delivery-folder.md`); every other call here needs `--platform ID` or `--profile simple`. Then:

1. Check the master is the finished render of `resolve-render`: 1080x1920, 30 fps, 48 kHz, two channels, one video and one audio stream. The tool refuses anything else before it writes a byte, so the check costs nothing; only `--profile review` takes another size or rate (after the table below).
1. Pick a new output name that ends in `.mp4`, in a folder that exists. The cover PNG is written next to it as `NAME_cover.png` unless `--cover FILE` names another new file. For a film with a folder, give `--film DIR` and no output name (next section).
1. Run `dvr-deliver MASTER OUT --profile simple` for the plain file or use `--platform ID` for a platform's own preset. IDs: `instagram_reels`, `facebook_reels`, `tiktok`, `youtube_shorts`, `x`, `linkedin`. `master` is not an ID here.
1. Read the report line by line (next sections) and the exit status.
1. Prove the file with `dvr-verify` (`references/dvr-verify.md`). The report of `--platform` already ends with the same eight checks, but a file proves itself again after any later step (a remux, a relabel, a copy).

`--cover-at SECONDS` picks the cover frame (default 1). In the platforms folder the TikTok cover line says which picture it is: `frame at 1 s` when the cover file is that frame, `given picture; the platform takes the frame at 1 s of the video` when `--cover` gave the file, since TikTok's API takes a frame of the video and not the file. `--min-free-gib N` sets the space that must stay free after the file (default 2, `--platform` only). `--json` prints the report as one JSON object (`--platform` only). `-v` logs every ffmpeg command line to stderr.

## Plain or platform

|             | Plain `dvr-deliver MASTER OUT --profile simple`                                                                                     | `--platform ID`                                                                                                                    |
| ----------- | ----------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| Picture     | libx264 slow, High, yuv420p, 10M with maxrate 12M and bufsize 24M, constant frame rate                                              | the same plus a keyframe gap, closed GOP, level 4.2 and the preset's bitrates, each "from preset", "from master" or "from default" |
| Sound       | gain to -14 LUFS (QC accepts 1 LU either way), limiter at -2 dBFS run at 192 kHz, AAC-LC 192k                                       | the same gain and limiter, the AAC priming trimmed                                                                                 |
| Container   | `+faststart`, no timecode track                                                                                                     | `+faststart+negative_cts_offsets`, no edit list, no timecode track, no metadata or chapters copied                                 |
| Colour tags | fixed: matrix bt709, transfer bt470m (ffmpeg word `gamma22`), primaries bt709, range tv; QC flags a master that says something else | matrix, transfer and primaries all bt709, range tv; the `colour` line says what changed                                            |
| Checks      | its own QC                                                                                                                          | the QC plus the eight checks of `dvr-verify` for that platform                                                                     |
| Refuses     | wrong size, rate or sound; an existing output; a missing folder                                                                     | the same plus a length the platform does not take, too little free space                                                           |

`--profile simple` is the plain file above; `--profile review` (never with `--platform`) is the plain recipe at the master's own size, rate, sample rate, channel count and colour tags: the plain colour when the master's matrix, transfer or primaries is missing, range tv when its range is. A master with an odd width or height, or with no sound, is refused. It is a file to review a film of another shape by, a 16:9 or 24 fps cut, never one for a platform. Ran on 2026-11-02 with real ffmpeg: a 2 s 64x36 master at 23.976 fps in bt709 tags came out at 64x36, 23.976 fps, bt709, with no QC problem; on a 3 s 64x36 master it kept the `title` tag and dropped `AIGC` (`references/provenance.md`).

Both ran for real on 2026-10-21. The plain encode line, logged by `-v` on 2026-10-24, is:

```text
-c:v libx264 -preset slow -profile:v high -pix_fmt yuv420p -b:v 10M -maxrate 12M -bufsize 24M -fps_mode cfr -colorspace bt709 -color_primaries bt709 -color_trc gamma22 -color_range tv -af volume=4.70dB,alimiter=limit=0.7943:attack=5:release=50:level=disabled:latency=1 -c:a aac -b:a 192k -ar 48000 -ac 2 -movflags +faststart -write_tmcd 0
```

A plain file is not a platform file. Against `instagram_reels` it failed `container` (two edit lists, media time 1024) and `gop` (largest keyframe gap 3 s, wanted up to 0.5 s), on 2026-10-21 and again on 2026-10-24. A plain delivery of a 60 s master failed `--platform master` too, on four checks (2026-10-24): two edit lists, H.264 level 5 where 4.2 is wanted, a largest keyframe gap of 8.333 s (x264's default of 250 frames) where 2 s is wanted, and the transfer tag bt470m where bt709 is wanted; the `instagram_reels` and `tiktok` files of the same master passed that preset. Use `--platform` for any file that will be uploaded. The reasons are in `deliver-elst-removal-flags-measured`, `deliver-x264-default-keyint-level` and `deliver-priming-trim-av-offset-measured`.

The plain report of the test master:

```text
master    1080x1920 30.00 fps 3.01 s prores, -18.7 LUFS, true peak -11.7 dBTP
finish    +4.70 dB gain, limiter at -2 dBFS
delivered 1080x1920 30.00 fps 3.01 s h264 + aac 48000 Hz 2 ch, 6.0 Mbps, -14.0 LUFS, true peak -6.6 dBTP
cover     /abs/delivery/plain_cover.png
QC        ok
```

`QC` checks the file against its master: size, frame rate, codecs (h264 and aac), sound format, frame count, length within 0.1 s, the promised colour tags, loudness within 1 LU of the target and a true peak of at most -1 dBTP. Each failure prints as a `PROBLEM` line instead of `QC ok`, and the exit status is 1.

## Into the folder of a film

`dvr-deliver MASTER --film DIR [--platform ID]` takes the place of `MASTER OUT`. `DIR` is the folder of the film and must exist. The tool makes `DIR/delivery/` when it is not there and names the three files after the folder of the film:

| File      | Name                                                    |
| --------- | ------------------------------------------------------- |
| Video     | `delivery/NAME.mp4`                                     |
| Cover     | `delivery/NAME_cover.png` (`--cover FILE` wins)         |
| QC report | `delivery/NAME_qc.txt`, or `NAME_qc.json` with `--json` |

`NAME` is the name of the film folder, followed by `_ID` when `--platform ID` is given, so each platform has files of its own. A name is free only when none of `.mp4`, `_cover.png`, `_qc.txt` and `_qc.json` exists for it; otherwise the tool takes `NAME_v2`, `NAME_v3` and on (99 at most, then exit 2 with the way out). The three files of one delivery always share a version, and a file of an earlier delivery is never touched. The QC report file holds exactly what went to stdout: the text report, or the JSON. The tool says where the video and the report went on stderr:

```text
dvr-deliver: no OUT given, so the video goes to /abs/film/delivery/film.mp4
dvr-deliver: QC report written to /abs/film/delivery/film_qc.txt
```

Ran on 2026-11-01: a plain delivery and a second one gave `Rehearsal Film.mp4` and `Rehearsal Film_v2.mp4`; `--platform tiktok` gave `Rehearsal Film_tiktok.mp4`, and `--platform tiktok --json` after it gave `Rehearsal Film_tiktok_v2.mp4` with `Rehearsal Film_tiktok_v2_qc.json` (exit 0 each, `QC ok`). Refusals, exit 2 and no video written: a `DIR` that is not a folder (`the film folder 'Gone' is not a folder`); `OUT` together with `--film`, or neither, is a usage error.

Things to know:

- A refusal after the folder was made (a master of the wrong size, say) leaves `delivery/` empty. The tool deletes nothing; tell the user.
- A QC report that cannot be written is a warning on stderr (`the QC report could not be written to PATH`); the video is delivered and the exit status is the delivery's. This path ran only against a stand-in that fails (UNTESTED on a real full disk).
- A failed encode or a gate that could not run keeps no report file: there is no report to keep.
- `--json` and `--min-free-gib` still need `--platform`.

## Reading a platform report

The report has five parts: `plan`, `recipe`, `colour`, the plain report above, and the verdict of the platform's eight checks. The verdict opens with the age of the preset. A real Instagram Reels report, with the lines that do not decide left out:

```text
plan      master 1080x1920 30.00 fps 3.01 s, instagram_reels takes 3 to 900 s
          video 10M + audio 192k: about 3.832 MB, instagram_reels takes up to 300 MB
          363.892 GB free in out, 2 GiB kept free
recipe    keyframe_gap_s 0.5 from preset [instagram_reels.keyframe_gap_s[S1]]
recipe    closed_gop true from preset [instagram_reels.closed_gop[S1], instagram_reels.closed_gop[S3]]
recipe    video_bitrate 10M from default
recipe    loudness_target_lufs -14 from delivery [delivery.loudness_target_lufs[S33]]
colour    transfer bt470m -> bt709, range unset -> tv (only the tags change, no tone mapping or colour conversion is applied; not yet tested at the platform's ingest)
master    1080x1920 30.00 fps 3.01 s prores, -18.7 LUFS, true peak -11.7 dBTP
finish    +4.70 dB gain, limiter at -2 dBFS
delivered 1080x1920 30.00 fps 3.01 s h264 + aac 48000 Hz 2 ch, 6.6 Mbps, -14.0 LUFS, true peak -6.8 dBTP
cover     out/rel_instagram_reels_cover.png
QC        ok
'out/rel_instagram_reels.mp4' against instagram_reels, preset verified 2026-10-19
pass container: format mp4 (brand iso4); moov before mdat; no edit list; metadata keys ©too; not stated for instagram_reels: extra_tracks_allowed
pass gop: largest keyframe gap 0.5 s; closed GOP (x264 wrote open_gop=0)
skip color: not stated for instagram_reels
skip loudness: not stated for instagram_reels
result: ok, 8 checks (6 pass, 0 warn, 0 FAIL, 2 skip)
outcome   ok
```

| Line                                      | Says                                                                                                                 | Act on it when                                                                                                                                                                           |
| ----------------------------------------- | -------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `plan`                                    | Master facts, the platform's length range, the estimated size against the platform's cap, free space and the reserve | The length or size is outside the range: the tool already refused or warned (`size_estimate_over_cap`)                                                                                   |
| `recipe NAME VALUE from SOURCE [ROW]`     | One encode value, where it came from and the row ids `scope.field[source id]`                                        | A value is `from default`: no row states it, the vertical value stays. A value the user cares about has no row: say so                                                                   |
| `colour`                                  | The tag change, or `as the master's`                                                                                 | Always quote the "not yet tested at the platform's ingest" part to the user (`deliver-bt470m-retag-at-ingest`, UNTESTED)                                                                 |
| `master`, `finish`, `delivered`           | Measured facts before and after, the gain and the limiter ceiling                                                    | `delivered` is not -14 ± 1 LUFS or its true peak is above -1 dBTP: QC prints a `PROBLEM`                                                                                                 |
| `QC` or `PROBLEM`                         | The file against its master                                                                                          | Any `PROBLEM`: exit 1, tell the user                                                                                                                                                     |
| `'FILE' against ID, preset verified DATE` | The age of the rows the checks used                                                                                  | The date is more than 90 days back: see `references/presets-and-age.md`                                                                                                                  |
| `pass`, `warn`, `FAIL`, `skip`            | One of eight checks                                                                                                  | `FAIL` is a finding for the user; a `warn` that names warn-only rows is a strict row the data does not trust (`references/x-and-linkedin.md`); `skip` means not verified, never "passed" |
| `outcome`                                 | `ok`, or `FAILED:` with the number of QC problems and the failed checks, then "the files are kept"                   | Every `FAILED`                                                                                                                                                                           |

Where the same field has a row for the platform and for the master, the platform's row wins; the master's rows fill the gaps; the defaults fill the rest. Every stderr line `X states no FIELD: the master's row is used` is that fallback. With `--json` the same facts come as one object: `platform`, `preset_verified_on`, `ok`, `master_file`, `file`, `cover`, `plan`, `master`, `finish`, `delivered`, `problems`, `checks`, `warnings`. `plan.recipe` lists `name`, `value`, `source` and `evidence` per value. `finish.chain` of the JSON has no priming trim; the full audio filter is in the `-v` log, and `references/x-and-linkedin.md` copies it from there. `ok` is the verdict: `problems` lists only the QC of the delivery, and a failed platform check sits in `checks[].findings`, so for `x` and `linkedin` at 1080x1920 30 fps `ok` is false while `problems` is empty (2026-10-24).

## Exit statuses and what stays on disk

| Exit | Meaning                                                                                                             | On disk                                                                                                                                     | Do                                                                                  |
| ---- | ------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| 0    | No QC problem and no failed check; a `warn` line can still be there                                                 | The MP4 and the cover (with `--film`, the QC report file too)                                                                               | Verify, then hand over                                                              |
| 1    | QC problems or a failed check                                                                                       | The MP4 and the cover are kept                                                                                                              | Tell the user what failed. Never delete the files; a corrected run needs a new name |
| 2    | A refusal, a failed cover grab (it runs before the encode) or a failed encode                                       | No MP4. A failed encode leaves the finished cover PNG (pinned by a unit test of the tool, not provoked here); a failed cover leaves nothing | Read the last stderr line                                                           |
| 124  | The wrapper's time limit (`DVR_DELIVER_TIMEOUT`, default 6000 s) ended the run: `dvr-deliver: no result within N s` | See 'Long masters and the time limit'                                                                                                       | Do not start a second run into the same name                                        |

`--help` says exit 2 means nothing was delivered. For the MP4 that holds in every case known since 2026-10-24. The programs run in this order (read from `-v`): probe, loudness of the master, the finish passes, cover, encode, probe, loudness of the file. So a cover time past the last frame fails before the encode (see 'Other findings'); before 2026-10-24 that one case wrote the MP4 first. A gate that cannot run on the finished file (`GateError` in the code) ends with exit 1 and a line `dvr-deliver: FILE was written, but its gate could not run`; this path was read in the code, not provoked.

## Refusals seen for real

Each ran on 2026-10-21 and again on 2026-10-24: exit 2, nothing written, one line on stderr.

| Command                                           | stderr                                                                                                                                                                               |
| ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| master missing, or a folder given as master       | `dvr-deliver: master not found: src/nothing.mov`                                                                                                                                     |
| output exists                                     | `dvr-deliver: refusing to overwrite existing file: out/plain.mp4`                                                                                                                    |
| cover exists (`--cover`)                          | `dvr-deliver: refusing to overwrite existing file: out/plain_cover.png`                                                                                                              |
| output folder missing                             | `dvr-deliver: the folder of r4.mp4 does not exist: out/nope`                                                                                                                         |
| video and cover are one file                      | `dvr-deliver: the video and its cover must be different files, got out/r13.mp4 for both`                                                                                             |
| master 720x1280                                   | `dvr-deliver: master is 720x1280 at 30.00 fps, expected 1080x1920 at 30: check the timeline and render settings in Resolve`                                                          |
| master at 24 fps                                  | the same sentence with `1080x1920 at 24.00 fps`                                                                                                                                      |
| sound 44.1 kHz mono                               | `dvr-deliver: master sound is 44100 Hz with 1 channels, expected 48000 Hz with 2: check the audio render settings in Resolve`                                                        |
| no sound                                          | `dvr-deliver: no_sound.mov has no audio stream`                                                                                                                                      |
| cover time outside the master                     | `dvr-deliver: cover time 99.0 s is outside the master's 3.01 s` (also -1 and 3.01; `nan` says `cover time must be a finite number, got nan`)                                         |
| `--json` or `--min-free-gib` without `--platform` | `dvr-deliver: error: --json works only together with --platform`                                                                                                                     |
| `--platform tiktokk`, or `--platform master`      | `dvr-deliver: error: argument --platform: invalid choice: 'tiktokk' (choose from 'instagram_reels', 'facebook_reels', 'tiktok', 'youtube_shorts', 'x', 'linkedin')`                  |
| `out` and `--film` both missing                   | `dvr-deliver: error: name the file to write (OUT), or the folder of the film (--film DIR)`                                                                                           |
| `out` and `--film` both given                     | `dvr-deliver: error: OUT and --film DIR are two ways to say where to write: give one`                                                                                                |
| master shorter than the platform takes            | `dvr-deliver: the master is 2.01 s long, but instagram_reels takes 3 to 900 s (instagram_reels.duration_s[S3], instagram_reels.duration_s[S4])`                                      |
| not enough space                                  | `dvr-deliver: only 209.305 GB are free in out: the file needs about 3.832 MB and 1e+08 GiB must stay free (--min-free-gib)`                                                          |
| `--min-free-gib -1`                               | `dvr-deliver: the space to keep free in GiB must be a number, 0 or more, got -1.0`                                                                                                   |
| wrong master with `--platform tiktok`             | the master sentence above, then `; tiktok itself takes 23 to 60 fps, at least 540x960 px, up to 4096x4096 px, but this recipe delivers only 1080x1920 at 30 fps with 48000 Hz sound` |

A 24 fps master is refused by every route. Re-render at 30 fps (`resolve-render`) or ask the user which way to go; `resolve-assemble-ai-media` owns that decision for AI clips. Nothing here converts a master.

## Other findings

Measured on 2026-10-21 with the test master, the cover case again on 2026-10-24. A ledger id follows where an entry exists.

| Case                                         | What happened                                                                                                                                                                                                                                                                                                                                                                                                            |
| -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| A master at -27.7 LUFS                       | Cap then 12 dB: the gain stopped at +12.00 dB, `finish stops at +12.00 dB after 1 pass(es), 1.7 LU from the -14.0 LUFS target`, the file was written at -15.7 LUFS with a `PROBLEM`, exit 1 (`deliver-faint-master-stops-at-gain-cap`). With the cap at 24 dB a -28 LUFS master takes +14 dB, lands within 1 LU and the finish line adds `the gain lifts the noise floor by as much, a louder mix is the cleaner remedy` |
| A silent master                              | Delivered silent (-70.0 LUFS, true peak -inf), the same `PROBLEM`, exit 1                                                                                                                                                                                                                                                                                                                                                |
| A loud master (-4.8 LUFS, peak 0.0)          | `finish -9.20 dB gain`, delivered at -14.0 LUFS, exit 0                                                                                                                                                                                                                                                                                                                                                                  |
| `--cover-at 3.0` on a 3.008 s master         | Since 2026-10-24 the cover is grabbed first: `ffmpeg wrote no cover for 3.000 s of master.mov: pick an earlier time`, exit 2, nothing written, plain and with `--platform instagram_reels`. Before it, on 2026-10-21, the MP4 was encoded and placed before the same line, exit 2, no QC ran. `--cover-at 3.01` is refused at once (see the refusals). `--cover-at 0` works. Pick a cover time well inside the master    |
| An output named `out.mov`, or with no suffix | Accepted; the file holds MP4 data under that name (`-f mp4`). Name outputs `.mp4` (`deliver-output-suffix-not-checked`)                                                                                                                                                                                                                                                                                                  |
| A `.part` file                               | `dvr-deliver` writes `NAME.mp4.<uuid>.part` and hard-links it to `NAME.mp4` when the encode ends. A filesystem without hard links gets it by rename, after a check that the name is still free (tests with a link that fails; not tried on such a filesystem)                                                                                                                                                            |

A quiet master is a mix problem first: Resolve's masters measured -19.3 and -18.6 LUFS (`deliver-rendered-master-is-quiet`, QUIRK). The finish lifts up to 24 dB and says so past 12 dB, since the noise floor rises with the speech; a louder mix (`resolve-audio`) is the cleaner remedy, and the only one for a master that stays off the target at the cap.

## Long masters and the time limit

The tool bounds each program itself: 30 s per probe, 300 s per loudness run, 1800 s for the encode, 60 s per cover. A run does one first measurement and up to four finish passes. The wrapper `bin/dvr-deliver` adds a last-resort limit, 6000 s by default, set by `DVR_DELIVER_TIMEOUT`. A foreground Bash call ends sooner than that: run a long master with the Bash tool's background mode and read the report when it exits. A 60 s master took 21.5 s plain and 22.9 to 27.3 s with `--platform` on 2026-10-24 (install machine, 16 cores); the encode with the cover grab was about 20 s of it, about 0.34 s per second of picture. A 120.5 s master took 105 s to deliver on a machine at load average 40 (2026-11-19); masters over the platform's maximum duration are refused before encoding. How long a master of several minutes takes is otherwise UNTESTED; at that rate a 5 min master needs about two minutes, around the default limit of a foreground Bash call.

A run that hits the wrapper limit prints `dvr-deliver: no result within 1 s` (measured with `DVR_DELIVER_TIMEOUT=1`, exit 124; `deliver-timeout-orphans-ffmpeg-part-file`). What was left behind:

- The final name was never created.
- A `NAME.mp4.<uuid>.part` file stayed, and the ffmpeg process kept running as an orphan and finished writing it (262,196 bytes grew to 2,476,321 within 6 s on 2026-10-24; 524,340 to 2,464,940 within seconds on 2026-10-21).
- The cover `NAME_cover.png` was complete (244,514 bytes), because the cover is grabbed before the encode since 2026-10-24. On 2026-10-21, with the encode first, nothing had placed the cover.

Which program is running at the limit depends on the machine and the limit: at 1 s it was the encode. So: look for an ffmpeg process whose command line ends in `.part`, tell the user about the `.part` file and the cover, and do not delete either without asking. Start the next run under a new MP4 name (the cover name follows it), with a longer `DVR_DELIVER_TIMEOUT`.

## Not covered

- Upload. Nothing here sends a file anywhere, and the render presets that upload are refused by the guard (`deliver-upload-presets-publish-render`, UNTESTED).
- HEVC and AV1 delivery: the recipe is H.264 High only (`deliver-hevc-av1-delivery-not-built`, UNTESTED).
- A master from a real Resolve render. The test master was made with ffmpeg.
- A master longer than 60 s (the 60 s run is under 'Long masters and the time limit').
- A platform's own re-encode of the file (`deliver-meta-reencodes-and-api-size-cap`, `deliver-platform-ingest-not-run`, both UNTESTED).
- The `GateError` path, and a real filesystem without hard links: the rename that stands in for the link there ran only in the tests.
