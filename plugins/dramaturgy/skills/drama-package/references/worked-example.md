# Worked example: the harbour package

<!-- toc:start -->

## Contents

- The package and the replay
- Open, collect, seal and check
- Export and the consumers
- The gate message
- The run state at the gate
- What the replay did not run

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## The package and the replay

The contract example `harbour-morning` (16 s, 9:16, generated; two scenes, four shots, one narrator line, one music cue) was copied into a scratch project as `HarbourMorning/drama/package.json` with its Fountain file beside it (`script.file` names it `harbour-morning.fountain`). Its `tail.provenance` was taken out, so the package stands as `drama-audio` hands it over; its `tail.findings` was kept, with the waiver of SHT-011 that the example ships. The run state of `drama-script` is a stand-in in the form that skill writes. Every command below was run on 2026-10-29 and its exit status read; the `check` records were re-run 2026-10-29 once the checks for looks existed. Paths and long lines are shortened. `<package>` is `HarbourMorning/drama/package.json`.

## Open, collect, seal and check

```text
$ dramakit health | tail -1
dramakit health: <n> ok, 0 warn, 0 fail                                 exit 0

$ dramakit view <package> brief | sed -n 6,8p
- mode: generated
- family: social
- runtime_s: 16

$ dramakit gates <package>
harbour-morning: 16 s, generated; the row up to 30 s asks <n> questions
    G1+G2     asked by drama-bible; drama-brief and drama-story ask nothing
    G3+G4+G5  asked by drama-package; drama-script, drama-shots and drama-audio ask nothing
```

The line that holds G5 names this skill, so it asks the merged G3+G4+G5.

```text
$ dramakit check <package> --stage audio
script.words  warning  TIM-009  The script has 81 words in 16 s, 304 a minute; screenplays hold 161 to 262.1 a minute, which is 43 to 69 words at this runtime
script.beats  info  SND-007  No beat is carried by sound, and the text mode is visual_first.
shots  warning  SHT-011  All 4 shots are planned at the same length.
    waived on 2026-10-24 by the agent: A 16 second piece at the 4 second floor holds four shots, and no beat needs more than one.
3 findings: 0 errors, 2 warnings, 1 info (1 waived)
checks: ...; --json lists them
skipped CHR-023 package.look_plates: no character of the package has a look
...                                                                     exit 0
```

The stage before this one holds (the `checked:` and `fix` lines of each finding are left out here, and so are the other `skipped` lines). The package rules belong to this stage and are counted as left for it.

```text
$ grep -nE '^(G[0-9]|Verdict:|Open:|Queue:|Project:)' $(grep -lx 'Project: harbour-morning' .mz/task/*_harbour_morning*/state.md | sort -V)
7:Project: harbour-morning
14:G3: merged into G3+G4+G5 (runtime_s 16)
15:G3 open: SND-007, script.beats, no beat is carried by sound; the piece is a quiet visual short

$ dramakit queue list HarbourMorning/drama/review_queue.md --open
dramakit: queue file not found: HarbourMorning/drama/review_queue.md      exit 2
```

The project has one run state, the stand-in of `drama-script`, so the list names only the newest run of its skill. One open item was left by `drama-script`, no human check was queued. Both go into the message as they stand: the first as the line above, the second as "no human check queued".

```text
$ dramakit check <package> --stage package
dramakit: <package>: tail.provenance is missing: the stage package (skill drama-package) writes it with `dramakit package seal`      exit 2

$ dramakit package seal <package>
harbour-morning: sealed tail.provenance (1 input hash, 5 profile revisions, doctrine <sha12>...)      exit 0
$ dramakit package seal <package>
harbour-morning: the provenance already holds this seal (1 input hash, 5 profile revisions, doctrine <sha12>...)      exit 0

$ dramakit check <package> --stage package --group package
no findings
checks: ...; --json lists them
skipped CHR-023 package.look_plates: no character of the package has a look
...                                                                     exit 0

$ dramakit check <package> --stage package
3 findings: 0 errors, 2 warnings, 1 info (1 waived)
checks: ...; --json lists them                                          exit 0
```

Without the seal the check stops with exit 2, which is no finding. After it the package group prints no findings and no `skipped PKG-005` line: PKG-004 and PKG-005 both had something to read. No error stands, so the run goes on. The three findings are those of the stage before, which the seal does not touch: SND-007 (info, the item `drama-script` left open), SHT-011 (warning, waived on 2026-10-24 with the reason printed under it; the example's waiver names nobody, so it reads as the agent's, which may waive a warning) and TIM-009 (warning: 81 words in 16 s, over the range the finding prints for this runtime; no waiver, and no earlier run state lists it). All three go into the message, and the message says that TIM-009 was not listed by any earlier run. The package is not edited here.

## Export and the consumers

```text
$ mkdir -p HarbourMorning/drama/export/r1
$ dramakit package export <package> --generation-plan HarbourMorning/drama/export/r1/plan.json
wrote .../export/r1/plan.json: the generation plan of harbour-morning, 8 requests (4 video, 2 image, 1 speech, 1 music)      exit 0
$ dramakit package export <package> --assembly-manifest HarbourMorning/drama/export/r1/manifest.json
wrote .../export/r1/manifest.json: the assembly manifest of harbour-morning, 4 shots, 2 stems, 1 cue                         exit 0
$ dramakit package export <package> --generation-plan HarbourMorning/drama/export/r1/plan.json
dramakit package export: .../export/r1/plan.json exists, and an export never replaces a file                                 exit 3
```

No `left out` line was printed for either file. The third call is the refusal; the answer to it is the next folder, `export/r2`, if the package ever changes.

```text
$ falkit plan check .../export/r1/plan.json
.../export/r1/plan.json: ok, 8 request(s), 1 note(s)
  note: this plan uploads local media (@file:, @tail:, @slice: and @part:) to fal; anyone who has the address of an upload can download it, and fal documents no expiry for a prepared upload      exit 0
$ grep -n '@tail:\|@file:' .../export/r1/plan.json
144:          "@tail:s02:3"                                              exit 0
$ falkit estimate --plan .../export/r1/plan.json | tail -1
<price lines>                                                           exit 0
$ dvr-manifest check .../export/r1/manifest.json --strict
ok                                                                      exit 0
$ falkit media prepare .../export/r1/plan.json --step s03
.../export/r1/plan.json: 1 problem(s) in the media of request s03
  s03: input/video_urls[0] holds "@tail:s02:3", but request s02 has no fetched file yet: run falkit fetch for it      exit 1
$ falkit media prepare .../export/r1/plan.json --step s01
request s01 names no local media, so there is nothing to prepare        exit 0
```

`ok` from `falkit plan check` includes the `@tail:s02:3` of the continuation shot `s03`. The note under it says that something is uploaded, and `falkit media prepare` shows that the clip does not exist before `s02` is fetched. Both go into the message under Uploads. The per-request lines of the estimate show `s03` as the dearest request, because a video input is added to its seconds; the message says so in words and copies the total line. The figures stay in the message only because the command printed them.

The exports are fresh while `find HarbourMorning/drama -maxdepth 1 -name package.json -newer HarbourMorning/drama/export/r1/plan.json` prints nothing. After `touch` on the package it prints the package, which is how a stale export looks.

## The gate message

```text
G3+G4+G5 - package for harbour-morning (16 s, social, generated)

<script.fountain in full>
<shot list>
<sound plan>
Package: harbour-morning, script sha256 051e3593fe84; the seal is the one of this run.
Checks: 3 findings: 0 errors, 2 warnings, 1 info (1 waived); skipped, nothing to measure: no lip-sync line or shot (DLG-008, SHT-038, SHT-042, SND-002, TIM-006, TIM-016); no song (PKG-013, PKG-014, PKG-015); no cue file and no cue from the user or the library (PKG-017, SND-011); no cue or overlay with both a shot and a range (TIM-014); no wordless order (DLG-013); no reviewer finding (PKG-011, PKG-018); no supplied script (SCR-035); no look in the bible or in a shot (CHR-023, SHT-040, SHT-041); a script map of two beats with no catalyst, no act, no setup or payoff and no motif (SCR-012, SCR-013, SCR-014, SCR-023, SCR-034, SCR-036); no joined shots in a scene, no moving camera on a face reference, four shots (SHT-003, SHT-017, SHT-028).
Review: not run in the replay.
Exports (export/r1): plan.json, 8 requests (4 video, 2 image, 1 speech, 1 music); manifest.json, 4 shots, 2 stems, 1 cue.
Left out: none.
Consumers: plan.json: ok, 8 request(s), 1 note(s); manifest.json: ok (--strict).
Price: <price lines>; dearest request s03, the continuation.
Uploads: 1 @tail: and 0 @file: forms in the plan (s03: @tail:s02:3); the plan check notes that the plan uploads local media, and falkit media prepare stops for s03 until s02 is fetched; fal-plan and fal-run make the files, and each upload is the user's decision.
Must shots: s01; the Resolve chain stops when one is missing or refused.
Open items: G3 open: SND-007, script.beats, no beat is carried by sound; the piece is a quiet visual short (left by drama-script). TIM-009, script.words, 81 words in 16 s against the range the finding prints (a standing warning that no earlier run listed). No human check queued.
Waivers and kept findings: SHT-011, shots, "A 16 second piece at the 4 second floor holds four shots, and no beat needs more than one.", 2026-10-24.
Assumptions: the gate set is the one `dramakit gates` printed; PKG-004 proves the script hash only; the review round was not run.
Approve commits to: package harbour-morning at script sha256 051e3593fe84 and the two files in export/r1. A later change reopens this gate and stales both exports and every take made from them.
Next: fal-plan, then fal-run (plan.json); resolve-entry, then resolve-assemble-ai-media (manifest.json), after the takes exist.
```

On the replay the three pasted parts were: the 14 lines of `harbour-morning.fountain` (two scene headings, the pier and the water), the output of `dramakit view <package> shots` (the shot list with its `Must` column, and the speech-room table) and the output of `dramakit view <package> audio` (the sound plan, the voiced lines, the cues and the overlays). Then one `AskUserQuestion` with header `G3+G4+G5` and the options Approve and Reject (`references/gate-and-run.md`, 'The question'). Nothing in this replay asked it, so nothing was approved.

## The run state at the gate

```text
schema_version: 2
Status: running
Phase: 8
what_remains: [gate, hand-over]
Project: harbour-morning
Runtime row: up to 30 s
Gate: G3+G4+G5
Export: r1

## Decisions
Seal: script sha256 051e3593fe84; the package group prints no findings
Export r1: plan 8 requests, manifest 4 shots, 0 left out lines
```

After an Approve the state gets `G3+G4+G5: approved <date>` and one `G3+G4+G5 open:` line for SND-007, then `Status: complete`; after a Reject it gets `G3+G4+G5: rejected <date>: <reason>` and the loop of `references/gate-and-run.md` starts.

## What the replay did not run

- The review round of `drama-review` (fresh subagents), the `AskUserQuestion`, `fal-plan`, `fal-run` and the Resolve chain. `falkit media prepare` ran on the fresh plan as far as the two outputs above, and `dramakit review record` once, on a sealed copy, with an empty answer (`references/gate-and-run.md`, 'The order of a run'). The hand-over claims about the consumers rest on their `SKILL.md` files and on the chain tests (`references/handoff.md`) and are UNTESTED here.
- The repair path of a failed check: `references/package-checks.md`, 'One edit, three errors', ran on a copy of this package with one word added to the Fountain file.
