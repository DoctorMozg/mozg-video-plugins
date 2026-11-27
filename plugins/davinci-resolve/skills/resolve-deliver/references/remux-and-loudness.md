# The sound chain, the loudness target and the AAC remux

<!-- toc:start -->

## Contents

- Where the sound is decided
- The finishing chain
- The target is a convention
- Peak: oversampling, latency and the AAC encode
- Rendered masters are quiet
- Sync once the edit lists are gone
- Remuxing a Resolve render to AAC
- Filters that bite
- Not covered

<!-- toc:end -->

Provenance: the numbers of the chain were read in `<plugin>/src/dvrkit/deliver.py` on 2026-10-24, before that module was split the same day; they are now in `deliver.py`, `deliver_finish.py` and `deliver_args.py` (`<plugin>` is the plugin root as `SKILL.md` expands it) and checked by running `dvr-deliver` and `dvr-verify` on a 3 s ProRes master (1080x1920, 30 fps, -18.7 LUFS, true peak -11.7 dBTP, no Resolve), first on 2026-10-21 and again on 2026-10-24 with ffmpeg 6.1.1-3ubuntu5. The ledger entries named below hold the rest. The remux ran on an H.264 and FLAC test file made with x264, not on a Resolve render with the NVENC encoder.

## Where the sound is decided

| Step                    | Skill            | What is decided there                                                                                                    |
| ----------------------- | ---------------- | ------------------------------------------------------------------------------------------------------------------------ |
| The mix in the timeline | `resolve-audio`  | Balance, and a mix level that does not need a large lift later                                                           |
| The master render       | `resolve-render` | PCM 24-bit in a ProRes master, or FLAC in an H.264 file. Resolve cannot render AAC (`render-aac-not-selectable`, SOLVED) |
| The delivery            | this skill       | The gain, the limiter and the AAC encode, all inside one ffmpeg call of `dvr-deliver`                                    |

AAC therefore always comes from ffmpeg in this plugin.

## The finishing chain

```text
master (PCM or FLAC)
  -> measure integrated loudness and true peak of the master
  -> first gain = target - measured, capped at +-24 dB
  -> run the master through the chain, measure the result      up to 8 passes, until within 0.2 LU
       volume=GAIN -> resample to 192 kHz -> alimiter -> resample to 48 kHz
  -> encode: the same chain + AAC-LC 192k (+ the priming trim on platform files)
  -> measure the delivered file: within 1 LU of the target, true peak at most -1 dBTP
```

The resampling holds for every profile: on a pilot master a 48 kHz limiter let -0.8 dBTP through after AAC, where 192 kHz held -1.8. The trim belongs to `--platform` files only, and the plain delivery keeps the edit lists. Constants of the plain delivery (`VERTICAL_1080X1920_30`, read in the code):

| Constant                  | Value                       | Why, per the comment in the code                                                                                              |
| ------------------------- | --------------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| Target                    | -14 LUFS, window 1 LU       | Third-party guides disagree, so a whole LU passes                                                                             |
| Limiter ceiling           | -2 dBFS (`limit=0.7943`)    | A sample-peak limiter overshoots the true peak by about half a dB                                                             |
| Finishing gain cap        | 24 dB either way            | A gain over 12 dB lifts the noise floor with the speech, so the report says so; past the cap a master is left for QC to flag  |
| Finishing tolerance       | 0.2 LU, 8 passes            | The limiter makes loudness grow slower than the gain; two pilot masters needed 5 and 8 passes, 4 stopped 0.3 and 1.1 LU short |
| True peak limit of the QC | -1 dBTP                     | The delivered AAC file is measured, not the filter output                                                                     |
| Audio                     | AAC-LC 192k, 48 kHz, stereo |                                                                                                                               |

The report shows the result as `finish    +4.70 dB gain, limiter at -2 dBFS` and, on the `delivered` line, the measured loudness and true peak of the file (`-14.0 LUFS, true peak -6.8 dBTP` for the test master). The full encode line, with the audio filter, is in the `-v` log (`references/dvr-deliver.md`).

Measuring a finished file by hand is recipe 7 of `resolve-verify` (`references/ffmpeg-recipes.md`). For a platform file, `dvr-verify FILE --platform delivery` also prints a `loudness` line and passes at -14 LUFS with a true peak under -1 dBTP (MEASURED on 2026-10-24 on the Instagram test file: `pass loudness: integrated loudness -14 LUFS; true peak -6.8 dBTP`). That preset judges size, rate and GOP of the master recipe as well, so a file at another size fails it by design (the 720x1280 X file in `references/x-and-linkedin.md` failed `video` there). The platform presets have no loudness row (`references/presets-and-age.md`).

## The target is a convention

No platform states a short-form LUFS target. -14 LUFS is a third-party social convention, louder than EBU R 128 s1 and AES TD1004 (`deliver-loudness-no-platform-target`, UNTESTED). Tell the user so when the target is asked about, name the source ids of the `master` rows (S33, S30, S25, S27; the 'Master recipe' section of `references/platform-specs.md`) and let the user change it. `dvr-deliver` has no option for another target; a different one means a different spec in the code, which is a maintainer's change.

A series may set its own target in the manifest (`project.loudness_target`, `integrated_lufs` and an optional `true_peak_dbtp`). That target judges, it does not finish: `dvr-render run --manifest` warns `loudness_off_target` when the master lies more than 1 LU from it or peaks above its ceiling, and `dvr-verify FILE --platform master --loudness-target LUFS` judges a file by it in place of the -14 of the master rows, with their 1 LU window (`references/dvr-verify.md`). Mix the episode to the series target in the timeline (`resolve-audio`). `dvr-deliver` still finishes every platform file to -14 LUFS, so a series target other than -14 holds for the masters only; tell the user so before delivering. The 1 LU line for a master is a policy value: the check was run at known offsets (2026-11-19) and trips just past 1 LU, and 28 ffmpeg-built masters read within 0.4 LU of their target; Resolve-mixed masters are UNTESTED.

## Peak: oversampling, latency and the AAC encode

Four measured facts shape the chain:

| Fact                                                                                                                                                                                                                              | Status     | Ledger id                              |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------- | -------------------------------------- |
| A sample-peak limiter at 48 kHz does not control true peak: a tone with an exact peak of +1.2 dBFS passed unchanged, and the default auto level raised it to +2.2. Limiting at 192 kHz with `level=disabled` measured -0.999 dBFS | WORKAROUND | `deliver-alimiter-true-peak-overshoot` |
| Without `latency=1` the sound ran 239 samples (5 ms) late and lost its last 239 samples                                                                                                                                           | SOLVED     | `deliver-limiter-needs-latency`        |
| The AAC encode added 0.0 to 0.2 dB to the limiter output on three rendered masters, and the limiter itself ended up to 0.3 dB over its ceiling on a loud one                                                                      | WORKAROUND | `deliver-limiter-overshoot-after-aac`  |
| A ceiling equal to a -1.0 dBTP cap left one finished file at -0.2 dBTP                                                                                                                                                            | WORKAROUND | `deliver-limiter-overshoot-after-aac`  |

The rule that follows: the ceiling sits 1 dB under the true-peak limit, and the true peak of the finished AAC file is read with `ebur128=peak=true`, never taken from the filter. Both are done by `dvr-deliver`; a hand-made chain (the scripts in `references/x-and-linkedin.md`) copies the filter of a first delivery and then measures the file.

## Rendered masters are quiet

Resolve's masters came out at -19.3 and -18.6 LUFS in the test (`deliver-rendered-master-is-quiet`, QUIRK); the test master here measured -18.7. The gain is therefore measured per master and never a fixed number: +4.70 dB for the test master.

Limits, MEASURED on 2026-10-21 with the cap at 12 dB (details in `references/dvr-deliver.md`; `deliver-faint-master-stops-at-gain-cap`, QUIRK):

| Master     | Result                                                                                                       |
| ---------- | ------------------------------------------------------------------------------------------------------------ |
| -27.7 LUFS | Gain stopped at +12.00 dB, the file landed at -15.7 LUFS, the QC printed a `PROBLEM` line, exit 1, file kept |
| Silent     | Exit 1, the file is kept                                                                                     |
| -4.8 LUFS  | Gain -9.20 dB, exit 0                                                                                        |

The cap is 24 dB now. A 2 s master at -28.0 LUFS with a short peak took more than 12 dB, landed within 1 LU of -14 LUFS and held the true peak under the limit (real ffmpeg, 2026-11-06); a gain above 12 dB prints `the gain lifts the noise floor by as much` on the finish line. For a master that needs more than the cap, or whose noise floor matters, the remedy is upstream: raise the mix in the timeline (`resolve-audio`) and render again. How audible the noise is at +14 dB or more on real speech is UNTESTED.

## Sync once the edit lists are gone

The platform recipe removes the edit lists (`-use_editlist 0`). Then the AAC priming (1024 samples) shows as 21.33 ms of late audio, and the recipe cuts it with `atrim=start_sample=1024,asetpts=PTS-STARTPTS` (`deliver-priming-trim-av-offset-measured`, WORKAROUND, ffmpeg's decoder only). Without it a flash-and-click test moved the click from sample 24000 to 25024. Three consequences:

- `finish.chain` in the JSON report lacks the trim. Copy the audio filter from the `-v` log when a script needs it.
- The sync check of `dvr-verify` compares the durations of the two streams within one frame, and 21 ms passes. Sync is judged by the click position in the decoded sound, not by stream start times (the first packets start at 0.0 either way).
- How apps and players treat a file with no edit list is not observed (`deliver-av-offset-on-platform-players`, UNTESTED). At the first real upload per platform, a flash-and-click clip is the test.

## Remuxing a Resolve render to AAC

The case: a finished H.264 file with FLAC sound from Resolve (`resolve-render` leaves the AAC step to this skill) where the user wants the picture kept as rendered.

```bash
RENDERED=remux/h264_flac.mp4
DELIVERED=remux/remuxed_script.mp4
ffmpeg -nostdin -v error -n -i "$RENDERED" -c:v copy -c:a aac -b:a 192k "$DELIVERED"
```

Replace the first two lines. `-n` refuses an existing output, `-nostdin` keeps ffmpeg away from the terminal. MEASURED on 2026-10-24 on the test file: exit 0; the video packets of both files hash the same (`MD5=3a59d70daf760f5b26b1004870e1ee4a`); the sound is AAC at about 180 kbps; the duration stayed 3.008 s. The hash comparison is recipe 8 of `resolve-verify`.

A remux is not a platform file (`deliver-bare-aac-remux-is-not-a-platform-file`, QUIRK). `dvr-verify remux/remuxed_script.mp4 --platform instagram_reels` on the same day (the two FAIL lines, the first one cut short, and the result line):

```text
FAIL container: moov at byte 215040 after mdat at byte 40 (no faststart); 2 edit list(s): video track: 1 entry(ies), media time 1024; audio track: 1 entry(ies), media time 1024; ...
FAIL gop: largest keyframe gap 3 s, wanted up to 0.5 s; 1 other rule(s) hold
result: FAILED, 8 checks (4 pass, 0 warn, 2 FAIL, 2 skip)
```

The picture bytes are the render's, so whatever GOP, edit lists and tags the render has stay. Flags such as `-movflags +faststart` can fix the container part of a copy; the GOP cannot be changed without a new encode. Whether a Resolve NVENC render has a GOP a platform accepts is UNTESTED.

The route that gave a platform file from the same H.264 and FLAC test file: hand it to `dvr-deliver` as the master (`dvr-deliver remux/h264_flac.mp4 out/NAME.mp4 --platform instagram_reels`). It exited 0 with `QC ok` and a verdict of 6 pass, 2 skip. The cost: the picture is encoded a second time, which loses some quality. A ProRes master followed by one delivery avoids that second generation (`SKILL.md`). The user decides between the two when the render is already H.264.

## Filters that bite

| Filter or flag                            | What happens                                                                                                                                                                        | Ledger id                                                                |
| ----------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------ |
| `loudnorm`                                | Writes 192 kHz sound unless `-ar 48000` follows; two-pass linear mode can fall back to dynamic. For clips of 60 s or less a measured static gain plus a limiter is more predictable | `deliver-loudnorm-output-192khz`, WORKAROUND                             |
| `alimiter` with the default level         | Raises the level (`level=true`); the chain uses `level=disabled`                                                                                                                    | `deliver-alimiter-true-peak-overshoot`                                   |
| ffmpeg without `-nostdin` in a shell loop | Eats the first character of the next line of the list                                                                                                                               | `deliver-ffmpeg-without-nostdin-eats-the-list`, SOLVED in the tools      |
| `-map_metadata -1`                        | Drops every tag of the master, including a provenance label                                                                                                                         | `deliver-map-metadata-drops-master-tags`; see `references/provenance.md` |

## Not covered

- Finishing to any target other than -14 LUFS (a series target is judged, not delivered), and per-platform loudness behaviour (normalisation by the player): no source states it.
- Music mixes, stems, dialogue levels and ducking: `resolve-audio`.
- A Resolve render with NVENC video: its GOP, edit lists and tags were never read here.
- Remux sync with `-use_editlist 0` on a remuxed file: not re-measured.
- HEVC and AV1 delivery (`deliver-hevc-av1-delivery-not-built`, UNTESTED).
