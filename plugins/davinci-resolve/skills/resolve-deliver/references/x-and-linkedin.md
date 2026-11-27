# X and LinkedIn: a 1080x1920 file outside their strict rows

<!-- toc:start -->

## Contents

- What happens
- Why the rows only warn
- What to do today
- The second delivery for X
- The second delivery for LinkedIn
- Proving a second delivery
- Not covered

<!-- toc:end -->

Provenance: `dvr-deliver --platform x` and `--platform linkedin` ran for real on 2026-10-21 and `dvr-verify` on their files again on 2026-10-24 (ffmpeg 6.1.1-3ubuntu5, a 3 s ProRes master of 1080x1920 at 30 fps, no Resolve); the `video` check failed and the exit status was 1. On 2026-10-30 the strict row of each platform was flagged warn-only in the data and both tools ran again on a 3.4 s grey master of the same format: exit 0 and one `warn video` line each. The same day the X API page (S22) and the two LinkedIn pages (S23, S24) were read again and state what the rows quote; the X help page (S21) answered 403 and was not read. Both second-delivery scripts below ran on 2026-10-21 and again on 2026-10-24 from the files in this reference; each exited 0 and passed `dvr-verify`, and on 2026-10-30 both passed again with no warning (the size and rate claims only). The rows come from `<plugin>/data/platform-specs.json` (`<plugin>` is the plugin root as `SKILL.md` expands it); their text is in `references/platform-specs.md`. Whether either platform accepts or rejects the files was never tried (`deliver-platform-ingest-not-run`, UNTESTED). The ledger entry for this case is `deliver-vertical-master-warns-x-and-linkedin` (QUIRK).

## What happens

`dvr-deliver MASTER OUT --platform x` and `--platform linkedin` deliver the 1080x1920, 30 fps master as it is and then judge the file. The `video` check warns:

```text
warn video: size 1080x1920, wanted at most 1024x1280, either way round; only warn-only rows (S22) ask for it; 7 other rule(s) hold; not stated for x: video_codecs, pix_fmt, frame_rate_mode, level_max, and 3 more
warn video: frame rate 30 fps, wanted 10 to under 30 fps; only warn-only rows (S23) ask for it; 4 other rule(s) hold; not stated for linkedin: video_profile, pix_fmt, scan_type, pixel_aspect_ratio, and 6 more
result: ok, 8 checks (4 pass, 1 warn, 0 FAIL, 3 skip)
outcome   ok
```

Exit status 0, the MP4 and the cover are written, the QC of the delivery itself says `QC ok`. The warned rows are `size_max` for X (code `size_max`, sources S21 and S22) and `fps_range` for LinkedIn (code `fps`, sources S23 and S24). `dvr-verify` gives the same verdict on the file, and with `--strict` the warning turns into `result: FAILED` and exit 1. On 2026-10-21 and 2026-10-24, before the rows were flagged, the same two lines read `FAIL video` and the run ended `outcome   FAILED: failed check(s): video; the files are kept`. The other four presets raise no warning for this master.

## Why the rows only warn

The data keeps every row and merges them by the strictest reading (`references/presets-and-age.md`); the rows and their notes are in `references/platform-x.md` and `references/platform-linkedin.md`. In both cases a second row accepts the file, so the strict row carries `warn_only: true` and a note that says why:

| Platform   | Warn-only row                                 | What the data says about it                                                                                                                                                                                                           |
| ---------- | --------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `x`        | `size_max` 1280x1024 px, S22, confidence `l`  | A landscape bounding box that contradicts the 720x1280 and 1080p statements of the same page, which still reads that way on 2026-10-30. The other row, 1920x1200 px (S21, from a report that was not re-read), would pass this master |
| `linkedin` | `fps_range` below 30 fps, S23, confidence `h` | An ads page whose wording excludes exactly 30 fps, unchanged on 2026-10-30. The other row, 10 to 60 fps (S24, confidence `l`, a company-page video page marked as updated 4 years ago), would pass                                    |

A warn-only row can only soften a failure that no other row of its field asks for. A file that nothing accepts still fails: an X file wider than 1200 px in portrait (1201x1920 failed), a LinkedIn file at 9 fps or 61 fps. A LinkedIn file at 59.94 fps or 60 fps only warns, like 30 fps, because S24 takes up to 60 (MEASURED on 2026-10-30: the shipped rows run through the gate on stated numbers, no file made).

So the `warn` is real as a verdict of the tool and unproven as a rejection by the platform. For X the strict row is the weaker evidence. For LinkedIn it is the better-rated row, but it comes from an ads page, and the page for company videos says otherwise. Both statements go to the user. The size the same X page recommends is 720x1280 px (row `size_recommended`, S22, confidence `h`). LinkedIn's vertical ads size limit is 1080x1920 px (row `size_max`, S23).

## What to do today

Whether `dvr-deliver` should make a second size or rate by itself is an open decision; today it does not. The reader does this, in this order:

1. Run the delivery and keep the file, warning or not. Never delete it: deleting is the user's job.
1. Tell the user in one message: the exit status, the warned row with its source ids and confidence (the table above), and that the platform's own behaviour was not tried.
1. Paste the warned row, its sources and the script below with the output name filled in, then ask with AskUserQuestion: header `Second file`, options **Keep one file** (the 1080x1920 file only) and **Make second file** (run the script shown). Any other reply changes the script and shows it again. With no answer, keep the first file, make nothing, and say so.
1. On **Make second file**, run the script as shown, then prove it as in 'Proving a second delivery'.

The second file gets its own name (`NAME_x.mp4`, `NAME_linkedin.mp4`); it is never written over the first. The scripts use plain ffmpeg because `dvr-deliver` takes only a 1080x1920, 30 fps master and has no option for another output size or rate.

Both scripts need the audio filter of the first delivery. Read it from the encode line of `dvr-deliver MASTER OUT --platform x -v` (stderr; the line starts `running ffmpeg -nostdin -v error -n -i`): the value after `-af`. Its gain differs per master. `finish.chain` in the JSON report lacks the last two filters (the priming trim), so copy from the log. The finish line `finish    +4.70 dB gain` gives the gain: `volume=4.70dB` is that number with two decimals.

## The second delivery for X

The size is the recommended 720x1280 (S22). Replace the first three lines: the master, a new output name, the filter of the first delivery of that master.

```bash
MASTER=src/master.mov
OUT=out/x_720x1280.mp4
AUDIO_FILTER="volume=4.70dB,aresample=192000,alimiter=limit=0.7943:attack=5:release=50:level=disabled:latency=1,aresample=48000,atrim=start_sample=1024,asetpts=PTS-STARTPTS"
ffmpeg -nostdin -v error -n -i "$MASTER" -map 0:v:0 -map 0:a:0 \
  -vf scale=720:1280:flags=lanczos \
  -c:v libx264 -preset slow -profile:v high -pix_fmt yuv420p -b:v 10M -maxrate 12M -bufsize 24M -fps_mode cfr -level:v 4.2 \
  -g 60 -keyint_min 60 -sc_threshold 0 -bf 2 -x264-params open-gop=none \
  -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv \
  -af "$AUDIO_FILTER" -c:a aac -b:a 192k -ar 48000 -ac 2 \
  -movflags +faststart+negative_cts_offsets -use_editlist 0 -write_tmcd 0 -map_metadata -1 -map_chapters -1 \
  "$OUT"
```

Result on the test master (2026-10-24): exit 0, 2,902,098 bytes, 720x1280 at 30 fps, AAC 48 kHz stereo, -14.0 LUFS, true peak -6.8 dBTP. `-n` makes ffmpeg refuse an existing output.

## The second delivery for LinkedIn

The rate is 29.97 fps (30000/1001), which is under the `<30` row and inside the other. The keyframe gap is 59 frames, just under 2 s at this rate, because the GOP rule of the recipe rounds the frame count down.

```bash
MASTER=src/master.mov
OUT=out/linkedin_29_97.mp4
AUDIO_FILTER="volume=4.70dB,aresample=192000,alimiter=limit=0.7943:attack=5:release=50:level=disabled:latency=1,aresample=48000,atrim=start_sample=1024,asetpts=PTS-STARTPTS"
ffmpeg -nostdin -v error -n -i "$MASTER" -map 0:v:0 -map 0:a:0 \
  -vf fps=30000/1001 \
  -c:v libx264 -preset slow -profile:v high -pix_fmt yuv420p -b:v 10M -maxrate 12M -bufsize 24M -fps_mode cfr -level:v 4.2 \
  -g 59 -keyint_min 59 -sc_threshold 0 -bf 2 -x264-params open-gop=none \
  -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv \
  -af "$AUDIO_FILTER" -c:a aac -b:a 192k -ar 48000 -ac 2 \
  -movflags +faststart+negative_cts_offsets -use_editlist 0 -write_tmcd 0 -map_metadata -1 -map_chapters -1 \
  "$OUT"
```

Result on the test master (2026-10-24): exit 0, 2,289,536 bytes, 1080x1920 at 29.97 fps, AAC 48 kHz stereo, -14.0 LUFS, true peak -6.8 dBTP. The `fps` filter drops or repeats frames to keep the timeline; the picture is not blended. The length stayed 3.008 s on a 3 s test; on a 120.5 s master the 29.97 fps filter gave 120.487 s of picture (3611 frames), 13 ms under the container's 120.500 s.

## Proving a second delivery

```bash
dvr-verify out/x_720x1280.mp4 --platform x --expect lufs=-14 --expect size=720x1280
dvr-verify out/linkedin_29_97.mp4 --platform linkedin --expect lufs=-14 --expect fps=29.97
```

Each line is its own Bash call. Both exited 0 on 2026-10-24: `result: ok, 8 checks (5 pass, 0 warn, 0 FAIL, 3 skip); 2 claims (2 verified, 0 contradicted, 0 unverified)`. The loudness claim stands in for a check the presets do not have. The true peak and the integrated level come from recipe 7 of `resolve-verify` (`references/ffmpeg-recipes.md`): the third command there printed `-14.0 -6.8` for each file.

The plain-ffmpeg file did not pass through the QC of `dvr-deliver` (frame count and length against the master, colour tags, peak limit). Compare the duration on the `size` line with the master's (3.008 s for both here) and say in the verdict that these checks were not made.

## Not covered

- Any other size or rate for X or LinkedIn, and the choice of one: that is the user's.
- Platform acceptance, re-encoding by the platform, and whether a subscribed X account or a LinkedIn company page takes other limits.
- A 24 fps master, which `dvr-deliver` refuses by design. Instagram's floor of 30 fps and the advice to convert 24 fps material by frame blending or optical flow are UNTESTED (`deliver-instagram-fps-floor-30`); no conversion was tried.
- A master with a different gain: the audio filter must be rebuilt from its own first delivery.
