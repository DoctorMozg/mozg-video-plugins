# The gate and the run

<!-- toc:start -->

## Contents

- The order of a run
- Which gate
- Collecting what the earlier skills left
- The gate message
- Sketches
- The question
- Run state
- Reject, revise, show again
- Revision runs
- When the takes come back
- Moving a film started before the film folder
- Hand-over

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## The order of a run

```text
dramakit check --stage audio -> exit 0   (the earlier stages hold; exit 2 names the skill to go back to)
        |
        v
collect the open items -> dramakit package seal -> dramakit check --stage package -> exit 0
                                  ^                          |  an error: the owner skill repairs it
                                  +--------------------------+  (every repair stales the seal)
        |
        v
drama-review, whole package, at most two rounds -> repairs by the owners -> seal, check again
        |
        v
export into export/r1 -> falkit plan check, falkit estimate, dvr-manifest check (where installed)
        |
        v
the gate message -> AskUserQuestion: Approve -> run state, hand-over
                                     Reject  -> reason -> owner skill -> back to the seal, export/r2
```

The seal comes before the review round because `drama-review` runs `dramakit check <package> --stage package` as its scripted half, and that command stops with exit 2 while `tail.provenance` is missing. Its record step (`dramakit review record`) writes `tail.findings` and keeps a `tail.provenance` that exists: run on a sealed scratch copy of the contract example with an empty answer, it printed `record: 1 earlier finding kept, 0 judged findings written`, left the provenance as it was, and the package group of the check still printed no findings (2026-10-29). The export comes after the last repair, so a revision folder is never older than the package it describes.

## Which gate

`dramakit gates <package>` prints the row of the runtime (`brief.runtime_s`; a runtime between two rows takes the next longer row) and, for each gate of the row, the skill that asks it and the skills that ask nothing. The first line names the row. The line that holds G5 is this skill's:

```text
harbour-morning: 16 s, generated; the row up to 30 s asks <n> questions
    G1+G2     asked by drama-bible; drama-brief and drama-story ask nothing
    G3+G4+G5  asked by drama-package; drama-script, drama-shots and drama-audio ask nothing
```

| The line that holds G5 says              | This skill asks                                           |
| ---------------------------------------- | --------------------------------------------------------- |
| `G3+G4+G5  asked by drama-package`       | G3, G4 and G5 in one question                             |
| `G4+G5  asked by drama-package`          | G4 and G5 in one question                                 |
| `G5  asked by drama-package`             | G5 alone                                                  |
| `G2+G3+G4+G5  asked by drama-package`    | G2 to G5 in one question (run contract `brief-and-final`) |
| `G1+G2+G3+G4+G5  asked by drama-package` | every gate in one question (run contract `final-only`)    |

The other lines say which skill asked the earlier gates, which the next step needs. A merged gate is asked once, by the last skill of its set that runs in the project, and for the merged sets of the table that is this skill. The skills before it asked nothing at those gates: they showed their artifact, wrote `G3: merged into G3+G4+G5 (runtime_s N)` (or the `G4` form) into their run state, and left their open items there. Footage mode changes nothing in the rows: `dramakit gates` on `kitchen-recap` (15 s, footage) prints the same two lines as above.

Say the row in the first message of the run, and say which gate set is asked here.

## Collecting what the earlier skills left

An open item is a finding, a skipped check or a human check that nobody fixed and the user has not decided. Five sources, read in this order; every item goes into the gate message as it was written, tagged with the gate that left it, and none is dropped, merged or reworded.

1. The gate lines of the newest run of each skill of the project:

   ```bash
   grep -lx 'Project: <slug>' .mz/task/*_<task_slug>*/state.md | sort -V
   grep -nE '^(G[0-9]|Verdict:|Open:|Queue:|Project:)' .mz/task/<task>/state.md
   ```

   The first command lists the run states of the project, oldest first and a `_v2` run included; of the runs of one skill only the last counts (of `drama-review`, the last of each `Stage:`), because a newer run replaces the gates of an older one. The second reads each run that counts, `<task>` being its folder.

   It prints, per run state, lines such as `G3: merged into G3+G4+G5 (runtime_s 30)`, `G2 open: <rule>, <quoted beat or path>, <why it stands>` (written by `drama-story` when `drama-bible` holds the gate), `G3 open: <rule>, <quoted line or path>, <why it stands>`, `G3 kept: <rule>, <quoted line or path>, <the user's reason>, <date>`, `G2: waiting for drama-bible`, `G4 act 2: waiting for drama-audio (shots ready)` and the `Verdict:` and `Open:` lines of a review run. A `waiting for` line is answered by the `approved` line of the skill it names (the `G2:` line in the state of `drama-bible`, `G4 act 2: approved` in the state of `drama-audio`); one with no answer is a gate that nobody asked, and the run goes back to that skill. A glob with no match (an error in zsh, `No such file` in bash) means that no earlier run left a state; the gate message says so.

1. The scripted findings of the final run, `dramakit check <package> --stage package`. A finding with a `waived on <date>: <reason>` line under it is a waiver, and one that reads `waived on <date> by the agent: <reason>` is a waiver the agent gave, which never stands for an error: copy the finding line and the waiver line together. A warning or info line without one stands, and is an open item even when no earlier run state lists it; say that it was not listed. An error cannot stand here, because the check must exit 0.

1. The judged findings: `<film>/drama/review.md` (the verdict, the findings by severity, 'Withdrawn by the gate', 'No rule').

1. The human checks: `dramakit queue list <film>/drama/review_queue.md --open` prints each item that waits for a person (exit 2, `queue file not found`, means none was queued).

1. The skipped checks of the final run: every `skipped <rule> ...` line of `dramakit check <package> --stage package`. A skipped check is a measurement that did not happen, and its reason says why (no song, no cue file, no lip-sync line: nothing to measure).

Deciding an item is not this skill's job. A fix goes to the owner skill; a waiver or a kept finding goes through `drama-review` (its triage dialog, then `dramakit review decide`) with the user's own reason. The gate question has two options only, so the user answers item by item in chat before it, or Rejects with the reason.

## The gate message

It goes into the message file and onto the review page, and the chat carries the summary (hard rules); then ask. The page is `<film>/review.html`, and the plugin's hook rebuilds its drama section after a change to the package; `dramakit review page <package> --refresh` does the same by hand with no gate and no browser, keeps an open gate, and `--refresh --close-gate` drops one the user has answered. The parts in angle brackets are filled from the commands named in `SKILL.md`; a part that does not apply to the row is left out.

```text
<set> - package for <slug> (<runtime_s> s, <family>, <mode>)

<script.fountain in full>                 only when G3 is merged into this gate
<shot list>                               only when G4 is merged into this gate
<sound plan>                              only when G4 is merged into this gate
Package: <slug>, script sha256 <sha12>; the seal is the one of this run.
Checks: <summary line>; skipped: <ids and reasons>.
Review: round <n> of 2 by drama-review, verdict <verdict>; <W> warning, <I> info stand; audition <audition>.
Exports (export/r1): <wrote line>; <wrote line>.
Left out: <left out lines>.
Consumers: <consumer lines>.
Price: <price lines>.
Uploads: <n> @tail: and <n> @file: forms in the plan; fal-plan and fal-run make the files, and each upload is the user's decision.
Must shots: <ids>; the Resolve chain stops when one is missing or refused.
Open items: <open items>.
Waivers and kept findings: <waivers>.
Assumptions: <assumptions>.
Approve commits to: package <slug> at script sha256 <sha12> and the two files in export/r1. A later change reopens this gate and stales both exports and every take made from them.
Next: fal-plan, then fal-run (plan.json); resolve-entry, then resolve-assemble-ai-media (manifest.json), after the takes exist.
```

What each part is for:

- The script, the shot list and the sound plan appear in full only where the merged gate stands for them. The shot list and the sound plan are the output of `dramakit view <package> shots` and `dramakit view <package> audio`, pasted whole. Where this skill asks G5 alone nothing is shown again: the acts were gated, and the message names any finding that only the whole piece clears.
- `Checks` and `Left out` are the printed lines, not a summary: `none` stands where the command printed no skipped line or no `left out` line. `Left out` is the report of fields the exports dropped; a message without it hides the one loss the exporter can see.
- `Consumers` quotes the `falkit plan check` and `dvr-manifest check` lines as printed, the upload note of the first included, or names the tool that is not on the PATH.
- `Uploads` counts the forms found by `grep -n '@tail:\|@file:' <plan>` and names each with its request id. A `@file:` goes out as a public upload and the user decides it, a face or a voice first; a `@tail:` is cut from a take that does not exist before `fal-run` fetches the earlier clip.
- `Must shots` is read from the manifest (`criticality`). The Resolve chain treats `must` as blocking in v1 and the user decides what `fallback` means there (`references/handoff.md`).
- `Price` is quoted only from `falkit estimate --plan`, or says that fal-media is not installed, or that the package has nothing to generate. The budget and the caps are not part of this gate: they belong to `fal-plan` and the user.
- A likeness-risk finding (SHT-022) and a content-risk finding (SHT-035, judged: it names the kind of content and the staging choices), both owned by `drama-shots`, are shown as they stand, with the `checked:` line where there is one, among the checks or the open items. No description is reworded here to get past a generator's filter.
- A lip-sync voice sent with no picture (SHT-038, owner `drama-shots`) is a warning and an open item, shown with its `checked:` line. It does not stop the export, which writes the voice alone, and the user may waive it with a reason (`references/package-checks.md`, 'The six checks').
- An episode of a series adds three things to the message: the canon round that `tail.canon` records (its bible and script hashes), the rulings the export leaned on, each with the owner's words, and the delta in full, since the owner closes the episode on it. A ruling or a retcon is never proposed here: it is the owner's word, recorded through `drama-series` (`references/exports.md`, 'An episode of a series').
- The hash in the commitment ties the approval to a text: a script that changes afterwards no longer matches it.

## Sketches

A sketch is a cheap picture of a shot for the review page, never a reference of a take or a plate. Offered before the page of a gate that shows shots:

1. With `falkit` installed, `dramakit package export <package> --sketch-plan <film>/drama/export/sketches/<gate>-<n>.json`, `n` the next free number (exit 3 means the file exists). It writes one `google/nano-banana-2.1` request at 1K for each generated shot new or changed since the newest approval in `review/approved/`, every shot before the first approval, started from the shot's plates once their files are on disk. Exit 1 with `no generated shot is new or changed since the last approval` means there is nothing to sketch: go on to the page.
1. `falkit estimate --plan <sketch plan>` prints the price, the only figure quoted. One `AskUserQuestion`: Sketch (the count and the price) or Skip.
1. On Sketch, `fal-run` runs the plan under the spend guard. A plate it starts from is a public upload, under the default consent of uploads (`fal-assets`).
1. The pictures land in `review/sketches/<shot>-tN.png`, and the page shows the newest of each shot. `falkit review-page` refuses the sketch plan, so its pictures never replace the takes.

Without `falkit` the page goes on without sketches and the summary says so. A shot that was sketched and then rejected is sketched again at the next showing, since it is still changed against the approval.

## The question

One `AskUserQuestion` call, exactly two options, header the gate set asked (`G3+G4+G5`, `G4+G5` or `G5`):

```text
header: G3+G4+G5
question: Approve the package and its two exports as shown?
options:
  Approve - the plan goes to fal-plan and the manifest to the Resolve chain
  Reject  - say what to change; the owner skill repairs it, and the package is sealed, checked and shown again
```

Silence, a subagent's summary and "looks good" typed in chat are not approvals. Only the answer Approve is. Open items listed in the message and not fixed stand as they are on Approve, and that is said in the message.

## Run state

The state lives in `.mz/task/<task>/state.md`, `<task>` named `<YYYY_MM_DD>_drama_package_<task_slug>`; on a same-day collision add `_v2` to `<task_slug>`. The first line is `schema_version: 2`.

```text
schema_version: 2
Status: running
Phase: 1
Started: <ISO timestamp>
phase_complete: false
what_remains: [open, collect, seal, check, review, export, consumers, gate, hand-over]
Project: <slug>
Package: <film>/drama/package.json
Runtime row: <row>
Gate: <set>
Export: r1
```

`Phase` is the number of the Core Process step in progress, 1 to 9. Refresh it and `what_remains` after each step. At the hand-over set `Status: complete`, `phase_complete: true`, `what_remains: []` and add, under `## Decisions`:

```text
## Decisions
Seal: script sha256 <sha12>; the package group prints no findings
Export r1: plan 8 requests, manifest 4 shots, 0 left out lines
Review: round 1 of 2, verdict ship, 0 errors stand
G3+G4+G5: approved <date>
G3+G4+G5 open: SND-007, script.beats, no beat is carried by sound - stands as the user left it
```

A rejection is `G3+G4+G5: rejected <date>: <reason>`, the form that `drama-story` and `drama-bible` use for theirs. Each accepted open item is copied under the gate name as `<gate> open: <rule>, <quoted line or path>, <why it stands>`, so that one run state holds the whole trail.

## Reject, revise, show again

Reject, or any answer that is not Approve (free text, 'Other'), is a change request. If it gives no reason, ask for it in one line. Then:

1. Write the reason under `## Decisions`.
1. Route it to the owner by the path or the part it names (`references/package-checks.md`, 'Who repairs what'). A reason about the gate itself, such as more time for a text, is not a change.
1. Wait for the owner skill to finish. A part whose gate an earlier skill held reopens that gate, and the earlier skill asks it again.
1. Seal, check, review again if the repair touched what the judges read, export into the next revision folder, and consumer checks.
1. Show the whole message again, never a diff, and ask again.

The loop has no cap of its own, and neither does the user's patience: after the second Reject on the same item, say what the owner skill changed and what stayed, so that the third round does not repeat the second.

## Revision runs

A package that already holds `tail.provenance` and an `export/` folder makes the run a revision. The steps are the same, with these differences:

- The export goes to the next folder (`r2`), and the old folder stays.
- The message names what the change made stale: every request of the old plan whose input changed (`diff` of the two plans), every take made from it, a manifest that was bound to takes already, and the earlier gates that reopen.
- If any request of the old plan was paid for, the new plan must not silently replace it. Say which requests changed and hand the plan to `fal-plan`, which re-plans from the ledger (`falkit plan status` before and after the edit). The money decision stays with the user.
- With the `fal-media` plugin installed, a request that changed only in the wording of its prompt can keep the work the user already passed: the plan of the earlier export stays as it is, and `falkit plan adopt` lets its passed results stand for the same requests of the new plan, a judge's fix chain of an unchanged plate included (`fal-run`, 'After the plan is exported again').
- A package that still stands in `.mz/dramaturgy/<slug>/` is moved first, as the next section says.

## When the takes come back

Once `fal-run` has fetched and judged the takes, `falkit ledger export` writes the export (generation-ledger 0.9.0). Its kept takes carry what the judge saw at the out point of each window (`observed`) and the stretches that may be cut (`usable`). This skill reads the export back (`<file>` below; `fal-run` writes one per round as `<film>/review/ledger-takes-<n>.json`, and the observed file beside it). The gate over the takes belongs to `fal-run`, and the proposals below go to it, as text and on the review page:

```bash
dramakit takes observe <package> --ledger <file> --json > <film>/review/observed-takes-<n>.json
dramakit takes fit <package> --ledger <file>
dramakit review page <package> --observed <film>/review/observed-takes-<n>.json
```

- `takes observe` holds each kept take against its shot: who stands where and faces which way, what each hand holds, what each person wears, the tracked states, the props, the end state, the time of day and the light. A take that differs gets one proposal. `start_state`: the next shot starts from the frame the take ended on, and the text is its new start state. `carried_sentence`: a sentence carries what a hand holds into the next shot. `retake`: the take is drawn again to the plan, where no later shot can take the frame over or a difference (clothes, a tracked state, the light) would spread. Its `--json` is what `--observed` puts on the review page, each proposal `open`.
- `takes fit` places each window of a kept take inside the stretches that may be cut, keeping its planned length (`drama-shots`, `references/cutting-and-takes.md`, 'What the assembly does, and what stays for the hand').
- Both print proposals only and exit 0 whatever they find. Run on the contract examples `harbour-morning` (package and ledger, 2026-11-04), `observe` printed:

```text
s03: the take of s03 at 3.96 s
  The fisherman: screen: planned left; observed center
  The fisherman: right hand: planned nothing named; observed an oar
  propose start_state for s04: The fisherman: seated in the stern, at screen center, facing right, an oar in the right hand. Small blue boat: afloat, the coiled rope in the bow, half a body length from the pier.
not observed: s01: the kept take of s01 has no observation at 4 s
not observed: s04: the kept take of s04 has no observation at 4 s
1 take differs from the plan; 2 windows not observed. Nothing in the package changes until the person accepts a proposal.
```

A proposal stands until the user says yes; silence leaves it open. An accepted `start_state` or `carried_sentence` is an edit of the next shot by `drama-shots`, which owns its fields: the start state is replaced by the text, and the carried sentence is added to it. An accepted window is an edit of `in_s` and `out_s`. Then the loop of 'Revision runs' follows: seal, check, export into the next folder, and the hand-over names `falkit plan adopt NEW --from OLD --dry-run`, so that the takes the user passed stand for the requests whose prompts changed only in wording. An accepted `retake` changes nothing in the package when the shot was right and its take was not: it goes back to `fal-run` as it is. Whether a start state written from the frame keeps the next take in line is UNTESTED.

## Moving a film started before the film folder

A film made before the film folder keeps its package and views in `.mz/dramaturgy/<slug>/`. The move is made by hand, once; `dramakit` has no command that moves files. Everything but the question of step 1 and the media step ran on a scratch copy of `harbour-morning` with a photo of the user (2026-11-01).

1. Show every move in chat as a list of from and to paths, the media of step 6 included, and ask with one `AskUserQuestion` call, header `Move`, options Approve and Reject: other tools may point at these files (the ledger of `fal-media`, a media pool in Resolve). Nothing moves without Approve. A Reject or a typed answer changes the list, which is shown again; no answer writes `Status: blocked` and `what_remains: [awaiting approval: move]` and stops.
1. Make `<film>/drama/` and `<film>/Refs/`. The user names the film folder, and the title in CamelCase is the default (`HarbourMorning`).
1. Move what stands in `.mz/dramaturgy/<slug>/` into `<film>/drama/`: `package.json`, the views (`brief.md`, `story.md`, `bible.md`, `shots.md`), `review.md`, `review_queue.md`, the file `script.file` names, `source_script.<ext>`, the transcripts beside the package and the `export/` folder. The run states in `.mz/task/` stay where they are.
1. Move the files of the user (pictures, the song, cue files, clips copied into the project) into `<film>/Refs/`. A file that the package names by an absolute path stays where it is.
1. Keep the earlier `export/rN` folders as history and hand none of them on. A plan writes its `@file:` paths from its own folder (`@file:../../assets/harbour.jpg` in the scratch copy), so after the move it points at nothing. Make a new export into the next folder (`r2` after `r1`) and hand that one on.
1. Sort the media fetched earlier by kind: plates into `media/plates/`, first frames into `media/frames/`, takes into `media/takes/<shot>/`, voice lines into `media/audio/voice/`, music into `media/audio/music/`, files made ready for upload into `media/prepared/`. The ledger of `fal-media` names a fetched file by the path it was fetched to, and what `falkit` does with the line of a moved file is UNTESTED (163 of 1,594 recorded paths of the ledger of 2026-11-19 point at files that no longer exist): tell the user, and leave the media where it is while a run is under way.
1. Fix the package. `brief.film_folder` becomes `..`. Every file name in the package counts from the package file, so a name changes only when its file now lies elsewhere relative to the package: `assets[].file`, `brief.song.file`, `audio_cues[].file`, `footage[].file` and `footage[].transcript_ref` (`assets/harbour.jpg` becomes `../Refs/harbour.jpg`). `script.file` and `brief.source_script.file` name files that moved with the package and stay as they are. `contract_version` stays too: `dramakit` reads 0.1 to 0.5, and a 0.4 package with `film_folder` passed its checks.
1. Seal again, since the provenance lists each file by the name the package gives it (`../Refs/harbour.jpg` took the place of `assets/harbour.jpg`), and prove that the files are found:

```bash
dramakit package seal <package>
dramakit check <package> --stage package --files
```

A name left unfixed is CHR-014 under `--files` (`The file 'assets/harbour.jpg' of the asset 'harbour-photo' was not found at 'HarbourMorning/drama/assets/harbour.jpg'`), and a file the provenance lists but cannot find is PKG-004. Exit 0 with neither line means every file is found. The hand-over then names the move and the new export folder.

## Hand-over

End the run with a message that holds:

```text
Package stage done for <slug>.
Package: <film>/drama/package.json (sealed; script sha256 <sha12>).
Exports: <film>/drama/export/r1/plan.json (<wrote line>), <film>/drama/export/r1/manifest.json (<wrote line>).
Checks: <summary line>. Review: <verdict>. Gate: <set> approved <date>, <n> open items carried (listed in the run state).
Next: fal-plan with plan.json (it checks and prices the plan, makes the local files ready and uploads them; the caps are the user's), then fal-run. resolve-entry with manifest.json once the takes exist.
```

For an episode of a series the `Next` line adds `drama-series` once the takes are cut and delivered: the owner releases the episode with `dramakit series release N --package <package>`, which records the sha256 of the package, and closes it with `dramakit series close N` on their words. The package is not edited between the two, or `close` refuses it. A canon fact that the delivered cut shows differently from the delta is the owner's to settle in a retcon, not a quiet edit of the delta.

The hand-over never says "approved" unless the run state holds an Approve answer. In a package with nothing to generate the `Next` line names the manifest only.
