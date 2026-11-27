# The platform presets and their age

<!-- toc:start -->

## Contents

- Where the numbers live
- What each preset checks
- How rows are merged
- Reading the age of a preset
- Rows that could not be read again
- Not covered

<!-- toc:end -->

Provenance: the data is `<plugin>/data/platform-specs.json` (`<plugin>` is the plugin root as `SKILL.md` expands it), read by `dvrkit.platform_specs`. Counts, dates and ages below were computed with that loader on 2026-10-24; the effect of age on the two tools was measured on 2026-10-21 by running their library entry points with the clock set to later days (the command lines have no option for the date). The files `references/platform-specs.md` (the index) and `references/platform-<id>.md` (one per platform) are generated from the same file and hold every value with its source id and confidence. No platform number is copied into this file: read it in them, or in the report of `dvr-deliver --platform` (the `recipe` lines carry the row ids).

## Where the numbers live

- 236 rows: 6 platforms plus `master`, and 3 sets of safe-zone margins. Each row has a field, a value, a source id (`S1` to `S34`), the date the source was fetched and a confidence (`h` platform or standard document, `m` one reputable source, `l` third party or convention).
- The file as a whole was verified on 2026-10-19. The oldest rows were fetched on 2026-10-18.
- The master recipe is the platform-neutral H.264 and AAC delivery recipe. It judges files with `dvr-verify --platform delivery` and fills the gaps of a platform preset in `dvr-deliver --platform`. It is not an ID for `dvr-deliver`.
- Where two sources disagree, both rows stay in the data. Nothing here is guessed: a gate field with no row is UNVERIFIED for that platform.

## What each preset checks

The cell `n/m` says how many of the `m` fields a check compares have a row for the preset. `0/m` means the check is skipped with `not stated for ID`. `decode` has no fields and always runs.

| Preset            | Rows | Fetched          | Sources                                                              | container | video | gop | color | audio | loudness | size |
| ----------------- | ---- | ---------------- | -------------------------------------------------------------------- | --------- | ----- | --- | ----- | ----- | -------- | ---- |
| `instagram_reels` | 50   | 2026-10-18 to 19 | S1 (report), S3, S4, S9, S10, S11                                    | 3/4       | 6/12  | 2/2 | 0/4   | 4/5   | 0/3      | 2/3  |
| `facebook_reels`  | 39   | 2026-10-19       | S6, S7, S8, S9, S10, S11                                             | 0/4       | 7/12  | 1/2 | 0/4   | 5/5   | 0/3      | 1/3  |
| `tiktok`          | 16   | 2026-10-19       | S12, S13                                                             | 1/4       | 4/12  | 0/2 | 0/4   | 0/5   | 0/3      | 2/3  |
| `youtube_shorts`  | 32   | 2026-10-19       | S15, S16a, S16b, S17, S18, S19a, S19c                                | 3/4       | 4/12  | 2/2 | 4/4   | 3/5   | 0/3      | 1/3  |
| `x`               | 25   | 2026-10-18 to 19 | S21 (report), S22                                                    | 0/4       | 7/12  | 1/2 | 0/4   | 4/5   | 0/3      | 2/3  |
| `linkedin`        | 22   | 2026-10-19       | S23, S24                                                             | 1/4       | 5/12  | 0/2 | 0/4   | 1/5   | 0/3      | 3/3  |
| `master`          | 38   | 2026-10-18 to 19 | S3, S4, S6, S7, S15, S22, S25, S26, S27, S28 (report), S30, S33, S34 | 4/4       | 10/12 | 2/2 | 4/4   | 5/5   | 3/3      | 0/3  |

What follows from the table:

- No platform states a loudness row. `dvr-verify FILE --platform tiktok` never judges the sound level: it prints `skip loudness: not stated for tiktok`. The finishing target and its peak ceiling come from the `master` rows: the target from a mastering blog (S33, confidence `l`, noted in the data as "a social-media convention, not a platform statement"), the tolerance from EBU R 128 (S30), the ceiling from EBU R 128 s1 (S25) and AES TD1004 (S27). They are conventions, not platform rules (`deliver-loudness-no-platform-target`, UNTESTED). To prove the level of a platform file, add `--expect lufs=-14` (see `references/dvr-verify.md`).
- `tiktok` has the thinnest preset: on a good file `dvr-verify` prints 4 pass and 4 skip. `youtube_shorts` is the only preset with colour rows. `facebook_reels` has no container rows. `master` has no size rows.
- A `pass` proves only the rows named in its line. A platform with few rows is checked loosely, not strictly.
- Each preset also has rows that no check reads, such as recommended sizes, bit rate limits and cover or caption formats. The `recipe` lines of `dvr-deliver --platform` show the bit rate rows; the others are information.

## How rows are merged

A preset can hold several rows for one field. They merge into one value: the intersection of ranges and lists, the lowest maximum, the highest minimum, or the rows must agree. `dvr-deliver -v` logs each merge, for example `x.size_max merged from 2 rows (lowest)`. A strict reading can therefore rest on one row that another row or page contradicts: the data file keeps a note for it, and `references/platform-<id>.md` prints the notes under its rows. A row flagged `warn_only` in the data cannot fail a file that another row of its field accepts: the gate reports that failure as a `warn`, and the line says `only warn-only rows (S22) ask for it`. Two rows carry the flag, X's `size_max` (S22) and LinkedIn's `fps_range` (S23); the merged value of their fields does not change. Quote the row and its note to the user instead of saying "X rejects the file" (`references/x-and-linkedin.md` is the worked case).

## Reading the age of a preset

The tools show the age in four places:

| Where                                                                                    | What it shows                                                                                            |
| ---------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| First line of every `dvr-verify` output, and the verdict inside `dvr-deliver --platform` | `'FILE' against ID, preset verified 2026-10-19`: the date of the data file                               |
| `warn preset_stale` in the same output                                                   | `N row(s) of the ID preset were fetched up to D days ago, more than 90: its thresholds may have changed` |
| `--json`: `preset_verified_on` and `warnings`                                            | The same facts as data                                                                                   |
| The Sources table in `references/platform-specs.md`                                      | The oldest fetch date of every source and how many rows cite it                                          |

The rule is 90 days. A row exactly 90 days old is still fresh. A stale preset is a warning, not a failure: `dvr-verify` exits 0, and `--strict` turns the warning into exit 1. The two tools count differently: `dvr-verify` counts the rows of the platform it was asked for, `dvr-deliver --platform` counts the platform and the `master` rows (88 for `instagram_reels` against 50 on the day all rows were stale).

When the preset turns stale (MEASURED with the loader, and with both tools under a set clock, on 2026-10-21; the counts re-computed on 2026-10-24):

| Day                  | Stale rows                                                                                                                                                   |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Up to 2027-01-16     | 0                                                                                                                                                            |
| 2027-01-17           | 24: `instagram_reels` 12, `x` 6, `master` 2 and the YouTube Shorts ads zone 4. These are exactly the rows of the sources marked `report` (S1, S20, S21, S28) |
| 2027-01-18 and after | All 236                                                                                                                                                      |

On a stale preset, before delivering: tell the user the date the rows were verified, say the thresholds may have changed, and ask with AskUserQuestion: header `Old preset`, options **Deliver anyway** and **Stop**. Deliver only on **Deliver anyway**; with no answer, stop and deliver nothing. Re-verifying means fetching the sources again and correcting the data file; that is a maintainer's job, and this skill never edits `data/platform-specs.json`.

## Rows that could not be read again

Four sources are marked `(evidence: report)` in the data: S1 (an Instagram help page), S20 (a Google Ads page), S21 (the X help page on videos) and S28 (an AES document). Their values come from desk research of 2026-10-18 and need a check by hand. Rows of these sources appear in three places that matter:

- `x`: all six rows of S21 (frame rate, size, aspect ratio, duration, file size, video bit rate). Five of them have an S22 row for the same field that differs; the notes in `references/platform-x.md` name the account types (free against default). `dvr-deliver --platform x` warns about 1080x1920 for the S22 size row, which is flagged warn-only, not for the S21 one (`references/x-and-linkedin.md`). The S21 page answered 403 again on 2026-10-30 and was not read.
- `instagram_reels`: 12 rows cite S1, among them the strict keyframe gap used by `dvr-deliver --platform instagram_reels`.
- The YouTube Shorts ads safe zone (`references/safe-zones-and-burn-in.md`).

Say "from a report that was not re-read" next to any such value shown to the user.

## Not covered

- Whether a platform accepts or re-encodes the file: never tried (`deliver-platform-ingest-not-run`, `deliver-meta-reencodes-and-api-size-cap`, both UNTESTED).
- Platforms outside the six, HEVC and AV1 (`deliver-hevc-av1-delivery-not-built`, UNTESTED).
- Whether any row changed after 2026-10-19: no source was fetched again for this skill, except the vendor pages of `references/provenance.md` and, on 2026-10-30, S22, S23 and S24, which still state what their rows quote.
