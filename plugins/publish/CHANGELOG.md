# Changelog

## Unreleased

## 0.49.1 - 2026-12-19

### Fixes

- Reject missing or incompatible package and manifest versions. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19))
- Count hashtags in upload text and check each title separately. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19))
- Reject duplicate, unexpected and out-of-order chapter lines. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19))

## 0.49.0 - 2026-12-03

- No change of its own.

## 0.48.3 - 2026-11-30

- No change of its own.

## 0.48.2 - 2026-11-28

- No change of its own.

## 0.48.1 - 2026-11-28

- No change of its own.

## 0.48.0 - 2026-11-28

- No change of its own.

## 0.47.0 - 2026-11-28

- No change of its own.

## 0.46.0 - 2026-11-28

- Reads production-package 0.27.0.

## 0.45.0 - 2026-11-28

- No change of its own.

## 0.44.2 - 2026-11-27

- No change of its own.

## 0.44.1 - 2026-11-27

- No change of its own.

## 0.44.0 - 2026-11-27

- No change of its own.

## 0.43.3 - 2026-11-27

- No change of its own.

## 0.43.2 - 2026-11-27

- No change of its own.

## 0.43.1 - 2026-11-27

- No change of its own.

## 0.43.0 - 2026-11-25

- No change of its own.

## 0.42.6 - 2026-11-25

- No change of its own.

## 0.42.5 - 2026-11-24

- No change of its own.

## 0.42.4 - 2026-11-24

- No change of its own.

## 0.42.3 - 2026-11-24

- No change of its own.

## 0.42.2 - 2026-11-24

- No change of its own.

## 0.42.1 - 2026-11-24

- No change of its own.

## 0.42.0 - 2026-11-24

- No change of its own.

## 0.41.2 - 2026-11-23

- No change of its own.

## 0.41.1 - 2026-11-23

- No change of its own.

## 0.41.0 - 2026-11-23

- No change of its own.

## 0.40.0 - 2026-11-23

- No change of its own.

## 0.39.0 - 2026-11-23

- No change of its own.

## 0.38.1 - 2026-11-23

- No change of its own.

## 0.38.0 - 2026-11-22

- No change of its own.

## 0.37.1 - 2026-11-22

- No change of its own.

## 0.37.0 - 2026-11-22

- No change of its own.

## 0.36.2 - 2026-11-21

- No change of its own.

## 0.36.1 - 2026-11-21

- No change of its own.

## 0.36.0 - 2026-11-21

- Live check of a declared series line (2026-11-21, claude-opus-5-5, n=1 per language): one episode's English and Arabic listings, whose series line LST-015 had kept as a finding before, both held with no finding; `listing check` dropped the LST-012 "7, 10" warning in both. The flip rate over a series is UNTESTED.
- New agent `listing-pick`: the skill dispatches it once for each order of a pair, with a pair-file template in `references/judging.md`.
- `listing view` prints the tags of a Short and the category id of a video and a Short; LST-003 holds the tags of a Short to the 500-character limit as well (the vendor page, read 2026-11-21, states it for `snippet.tags[]` and does not mention Shorts: the Short case is UNTESTED).
- LST-012 grounds a text against the declared `series` (title, episode, count) and flags an episode that differs from the package or exceeds the count; film.txt of a judge round carries the series line, and the judge reads it as packaging.
- upload-listing 0.2.0: an optional `series` (`title`, `episode`, `episodes`), `tags` on a Short and `category_id` on a video and a Short. A listing of an older minor is read; a newer minor or another major is refused with the remedy.
- `listing check --earlier` takes one or more files after one flag.
- `--script FILE` on `listing facts`, `sheet` and `check` replaces the package's script text, for a listing in another language.
- film.txt carries a `brief.series` line when the package is in a series.
- Its copy of the production-package schema is 0.26.0 (adds `brief.brand.clear_zone`); no change of its own.

## 0.35.0 - 2026-11-21

- No change of its own.

## 0.34.0 - 2026-11-20

- No change of its own; reads the assembly-manifest 1.7.0 copy.

## 0.33.0 - 2026-11-20

- No change of its own; moves with the suite.

## 0.32.0 - 2026-11-20

- No change of its own; moves with the suite.

## 0.31.0 - 2026-11-20

- No change of its own; moves with the suite.

## 0.30.0 - 2026-11-19

- Measured numbers for the listing checks in its docs; no change of behaviour.

## 0.29.0 - 2026-11-18

- No change of its own; moves with the suite.

## 0.28.1 - 2026-11-18

- No change of its own; moves with the suite.

## 0.28.0 - 2026-11-18

- No change of its own; moves with the suite (its copy of the production-package schema is 0.25.0).

## 0.27.0 - 2026-11-15

- LST-016 (`listing.call_to_action`): when the brief of an ad gives a call to action with a link, every description and caption holds that link; skipped without a package or without such a link. A call that reads as a follow ask also trips LST-009, and the reply names that reason.
- The words a listing may rest on (LST-012) and the film lines a judge reads take an ad's call to action and its link, the brand's name and the legal lines of the brief, which the end card and the supers show.
- `publish-listing` runs `pubkit` by its bare name, the launcher Claude Code puts on `PATH`, instead of spelling out `PYTHONPATH` and `python3 -P -m pubkit`.

## 0.26.0 - 2026-11-15

- No change of its own; moves with the suite (its copy of the production-package schema is 0.23.0).

## 0.25.0 - 2026-11-14

- No change of its own; moves with the suite (its copy of the production-package schema is 0.20.0).

## 0.24.0 - 2026-11-14

- No change of its own; moves with the suite (its copy of the production-package schema is 0.20.0).

## 0.23.0 - 2026-11-14

- No change of its own; moves with the suite (its copy of the production-package schema is 0.20.0).

## 0.22.1 - 2026-11-13

- The media probe is the shared module `contracts/mediaprobe`, vendored with a sync check, the same copy as in dramaturgy.
- The shared runner's `stderr_tail` is tested on CRLF, bare CR, invalid UTF-8, empty and overlong output.

## 0.22.0 - 2026-11-12

- A shared ffmpeg runner replaces the ffprobe one-shot calls; a missing program reads "is not on the PATH of this run".

## 0.21.0 - 2026-11-12

- No change of its own; moves with the suite (its copy of the production-package schema is 0.20.0).

## 0.20.0 - 2026-11-12

- No change of its own; moves with the suite (its copy of the production-package schema is 0.20.0).

## 0.19.2 - 2026-11-10

- No change of its own; moves with the suite (its copy of the production-package schema is 0.19.0).

## 0.19.1 - 2026-11-10

- No change of its own; moves with the suite.

## 0.19.0 - 2026-11-10

- No change of its own; moves with the suite.

## 0.18.2 - 2026-11-10

- No change of its own; moves with the suite.

## 0.18.1 - 2026-11-10

- No change of its own; moves with the suite.

## 0.18.0 - 2026-11-10

- No change of its own; moves with the suite. Its copy of the production-package schema is the 0.18.0 one.

## 0.17.0 - 2026-11-09

- No change of its own; moves with the suite.

## 0.16.1 - 2026-11-09

- No change of its own; moves with the suite.

## 0.16.0 - 2026-11-08

- First release. The `publish-listing` skill, rules LST-001 to LST-014, `pubkit listing check`, `view` and `targets`, the `upload-listing` contract copy and their tests and evals move here from `dramaturgy`, where they were `drama-listing`, `dramakit listing` and the LST rules. `dramaturgy` ships no listing from this release.
- LST-015 (a reviewed invariant no waiver covers): every title and caption promises only what the film has; keeping the ending back is allowed. `pubkit listing sheet` writes the round folder, the `listing-judge` agent answers it with Read and Grep alone, and `pubkit listing gate` keeps a finding only when a double-quoted part of its quote stands in the text at its path. An eval case with a title that promises a twist is `listing-trap-1`. The judge's agreement with a person is UNTESTED.
- `pubkit listing facts <package>` replaces `dramakit view` as the skill's source of facts: it prints the brief, the beats, the facts, the narration, the scenes, the shots and the numbered script behind their ids.
- The plugin shares no code with `dramaturgy`: the loaders, the schema validator and the check runner it needs are its own copies, and the package and the bound cut are read through the `production-package` and `assembly-manifest` contract copies.
