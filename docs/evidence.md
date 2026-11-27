# Evidence

What was measured, on what, and when, and how the suite marks what was not. Back to the [documentation index](README.md).

## The rule

Every number a plugin ships carries a source, a population and a date, and goes stale after 90 days. A claim that no person has checked stays marked UNTESTED. Vendor facts such as prices, limits and model names are re-fetched from the vendor's page on the day they are written into a skill or a data file.

A number without those three parts is not evidence. Read the bullets below with that in mind: each states what it covers and stops there. Most rest on one film, one song or one machine, and the limits set from them hold only for those.

## How the marks work

UNTESTED is a status. It means the code or text exists and nobody has confirmed it against the real thing. A mark is lifted only after a check that is recorded.

| Where                        | How a claim is marked                                                                                                                                                                                                        | How age is checked                                                                                                                           |
| ---------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| dramaturgy rules and data    | Each rule, rate, family and fact carries evidence entries: `kind` (`measured`, `vendor`, `theory`, `definition`, `community`), `source`, `population` and `verified_on`. An entry never checked is shown as UNTESTED         | `dramakit health` reports each data file as fresh, stale (older than 90 days), UNTESTED or future-dated, and `--strict` exits 1 on a warning |
| fal-media prices             | Each price fact in `data/models.json` has a value, a population, a `source_url`, the day it was read (`verified_on`) and, when read from a page, the quote. Derived or assumed rows say so in a note and are marked UNTESTED | `falkit estimate` warns on stderr about a row older than 90 days and still prints. `falkit doctor` checks prices, schemas and tool rows      |
| davinci-resolve traps ledger | `data/traps.json` records what Resolve really does, with its evidence and a status. Behaviour not seen on a build is listed                                                                                                  | `dvr-doctor probe-build` lists the entries not verified on the running build                                                                 |
| Skills and READMEs           | The word UNTESTED sits in the sentence that makes the claim                                                                                                                                                                  | Read by people, with the plugin's `CHANGELOG.md` for history                                                                                 |

Where a number changed, its changelog entry names the date and the population of the new measure. The suite-level release notes are in [CHANGELOG.md](../CHANGELOG.md), and each plugin has its own `CHANGELOG.md` under `plugins/`.

## What was measured

All figures below were taken while the plugins were at the versions named. Dates are days of the run.

### Checked offline

The marketplace, the six plugins and the suite bundle pass `claude plugin validate --strict`. `make check` runs ruff, `mypy --strict`, the test suites, contract drift, validation and pre-commit. Tests that call the real `claude` CLI carry the `live_claude` marker, tests that run a real model on fetched weights carry `live_ml`, and both stay out of `make check`.

### One 3-minute music film

| What                                                                                                                                            | Population              | Date                    |
| ----------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------- | ----------------------- |
| 103 takes, three judge calibration rounds and a fresh one on the 0.11.0 sheet                                                                   | one 3-minute music film | 2026-11-04              |
| 64 takes adopted in a dry run, and 11 of 14 close-up retakes held their framing                                                                 | the same film           | not dated in the source |
| The 0.12.0 export and a dry-run adoption changed no request, input or price                                                                     | the same film           | 2026-11-05              |
| The 0.12.1 export changed only the prompts of its seven takes made against the song, and with no key shot it adopted and priced as under 0.12.0 | the same film           | 2026-11-05              |

### The judge's limit

On 13 faults a reviewer saw in the finished cut, the 0.9.0 judge caught the named fault in one and stopped eight more for other faults. The 0.11.0 judge, in the fresh round with one isolated judge per take, caught it in four. A judge pass is not a quality claim.

The cut pass of 0.12.1 ships uncalibrated. A pilot of two isolated judge runs on one film's bound cut (2026-11-05, about $0.8 a run) found its real late hook and showed that the planted boards need a redesign before a calibration round.

### A series

Three episodes of one fixture series, made end to end on fal and in Resolve on 2026-11-05 and 06 for about $16. The run covered:

- plates made once and reused, and a state edit from its parent plate
- a planted canon break refused at export before any take
- canon closed after each episode, the series look, and intro and outro conformed
- the speech a generator had put into six of 13 takes found and removed

Five blockers needed the user's word, and the pilot left the queue rows of 0.13.0.

### fal.ai spend guard

The guard ran in live `claude -p` sessions against a stub fal server in eight scenarios (2026-10-28). A billed call through a user-scope server with a key header, under the guard, is UNTESTED. The browser sign-in of a plugin-shipped server is UNTESTED as well.

### Resolve

- The guard was probed headless on Claude Code 2.1.303, with a decoy server and a fake Resolve class, in default and `bypassPermissions` modes. A hook costs about 0.12 s when Python runs.
- A sandbox session on Resolve Studio 21.1.1.10 (2026-11-04, a scratch project only) measured audio track subtypes, item ids through `DuplicateTimeline`, a mono clip on a stereo track, a volume above +6 dB, a one-sided fade and the page a render leaves. Those facts are in the traps ledger.
- A second sandbox session (2026-11-05) ran Demucs, Beat This! and faster-whisper on a real song and its voice lines, the skin and cut checks on real takes and `dvr-tracks apply` on a copy. It measured that a DRX applied to the timeline graph changes nothing.
- The limits of the cut, skin, speech and vocal checks were set from that one film and song, and are UNTESTED beyond them.
- `dvr-analyze-music --vocals` ran on one sung song (2026-11-05) and on a second whose span starts lay within 0.07 s of timed lyrics (2026-11-19).
- Headless Chrome 155 opened the Resolve review page and redrew it after `--refresh` in 3.4 s (2026-11-19, one film). A desktop browser and the hook-driven refresh are UNTESTED.
- Not run on a live Resolve in the rounds recorded in the plugin README: `dvr-project`, `dvr-doctor launch` and the start in `dvr-doctor recover`. They stay UNTESTED there.

### Render

One synthetic 100-shot 1080p film (100 s, 100 inputs) took 285 s and 15.6 GB peak memory in `ffkit`, nearly all in one ffmpeg process at about 150 MB per input (2026-11-19, loaded machine, ffmpeg 6.1.1). Real takes and 4K are UNTESTED.

### Prompt writers

One paid comparison of first drafts tied: 4 of 10 first looks passed for each arm over 20 H3 Max takes on 5 shots. For that reason `fal-plan` does not dispatch a first-draft writer by default and keeps the redraw writer. Whether the writers' prompts pass more often than the code's is UNTESTED, and `falkit write stats` counts it.

## What stays UNTESTED

Claims no person has checked yet are marked UNTESTED in each plugin's changelog and skills. Examples that recur in the docs:

- whether claude.ai and Cowork load the `dramaturgy` hook, and whether they load a plugin with a `bin/` folder
- how the guards behave on macOS and Windows
- an `ask` of the Resolve guard answered by a person
- the `SessionStart` lines of the fal guard after a live compaction
- whether `FAL_MEDIA_HOME` in a project's settings reaches the hooks of a live session
- position data in HEIC, WebP, TIFF, XMP and IPTC in uploads
